# CDDAP Final Report — Member A Sections: Protocol Design & Limitations

**Course:** CSE361 Computer Networks Major Task — Fall 2026 (Milestone 3)  
**Author (Member A):** Jana Haytham Karara (24P0200) — Protocol Architect & Documentation  
**Scope:** Protocol Design (architecture, wire format, reliability mechanisms, NTP/PTP justification) and Limitations & Future Work.

---

## 1. Protocol Design

### 1.1 Design Goals and Architectural Rationale

The **Coordinated Deadline-Driven Action Protocol (CDDAP)** enables a central time authority (one server) to instruct a group of distributed clients to execute a scheduled action at the same physical instant, despite unsynchronized client clocks and unpredictable network impairments (delay, jitter, and bursty packet loss).

Two foundational architectural decisions govern CDDAP:

1. **UDP instead of TCP:** Coordinated actions are strictly deadline-sensitive. TCP's reliable byte-stream semantics introduce head-of-line blocking, exponential retransmission backoff, and Nagle/delayed-ACK buffering, which can delay a time-critical packet well past its deadline and distort round-trip time (RTT) measurements. Running directly over UDP gives CDDAP full control over packet framing, timestamping, selective redundancy, and immediate dropping of expired commands.
2. **Application-Level Clock Offset instead of OS Clock Discipline:** Rather than stepping or slewing the host operating system clock (which requires root/administrator privileges and affects unrelated processes), each client continuously estimates its offset relative to the server (`ServerTime = ClientTime + Offset`) using four microsecond timestamps \((t_1, t_2, t_3, t_4)\) and converts each server deadline into its own local clock domain (`ClientTarget = ServerTarget - Offset`).

### 1.2 Wire Format and Field-Sizing Rationale

All protocol encoding and validation live in a single authoritative module, `protocol.py`, ensuring the server and clients never drift out of sync on packet structure. Every CDDAP datagram uses **network byte order (big-endian)** and consists of a fixed **14-byte header** followed by a message-specific payload (`0` to `16` bytes):

```python
HEADER = struct.Struct("!B B H B B Q")  # 14 bytes
MAX_PACKET = 64                         # well below the 256-byte spec cap
```

| Field | Format | Size | Offset | Design Rationale |
|---|---|---:|---:|---|
| `version` | `uint8` (`B`) | 1 byte | 0 | Supports future protocol evolution; receivers immediately drop packets where `version != 1`. |
| `msg_type` | `uint8` (`B`) | 1 byte | 1 | Identifies one of six message types (`1`–`6`) with room for up to 255 message types. |
| `seq` | `uint16` (`H`) | 2 bytes | 2–3 | Matches `SYNC_RESP` to `SYNC_REQ`, identifies scheduled commands, and keys duplicate suppression. Range `0`–`65535` (wrapping explicitly via `next_seq()`), which easily covers thousands of commands per session. |
| `client_id` | `uint8` (`B`) | 1 byte | 4 | Uniquely identifies up to 255 clients (`1`–`255`); `0` is reserved for the server/unassigned sender. |
| `flags` | `uint8` (`B`) | 1 byte | 5 | Bitmask carrying lightweight metadata (`FLAG_REPEAT = 0x01` for redundant `EXECUTE_AT` copies, `FLAG_LATE = 0x02` for missed-deadline confirmations) with 6 bits reserved for future extensions. |
| `timestamp_us` | `uint64` (`Q`) | 8 bytes | 6–13 | Unsigned 64-bit Unix epoch timestamp in microseconds (`time.time_ns() // 1000`). Microsecond granularity provides sub-millisecond precision without floating-point rounding errors, and 64 bits avoids overflow for over 500,000 years. |

#### Message Types and Compact Packet Sizes

| Message | Type ID | Direction | Payload Struct & Fields | Total Size |
|---|---:|---|---|---:|
| `JOIN` | 5 | Client → Server | None (`!`) | 14 bytes |
| `JOIN_ACK` | 6 | Server → Client | `!B`: `status` (0 = OK, 1 = rejected) | 15 bytes |
| `SYNC_REQ` | 1 | Client → Server | None (`!`) | 14 bytes |
| `SYNC_RESP` | 2 | Server → Client | `!QQ`: `t1_echo_us`, `t2_us` (`t3` in header) | 30 bytes |
| `EXECUTE_AT` | 3 | Server → Clients | `!QBB`: `target_us`, `action`, `repeat_idx` | 24 bytes |
| `ACTION_CONFIRM` | 4 | Client → Server | `!Bq`: `status`, signed `offset_us` | 23 bytes |

Keeping every datagram between **14 and 30 bytes** (`MAX_PACKET = 64`) minimizes serialization delay, reduces queueing exposure, and guarantees single-packet delivery well below the 256-byte specification limit and the standard 1500-byte Ethernet MTU (avoiding IP fragmentation). Note that `offset_us` in `ACTION_CONFIRM` uses a **signed** 64-bit integer (`q`) because a client clock may be either ahead of (negative offset) or behind (positive offset) the server clock.

Both `pack()` and `unpack()` enforce strict defensive validation via `ProtocolError` (a subclass of `ValueError`): rejecting non-integers (including booleans), out-of-range integer fields, wrong versions, unknown message types, truncated/overlong payloads, and packets exceeding `MAX_PACKET`. Receivers catch `ProtocolError`, log the event, and drop malformed datagrams without crashing. All serialization edge cases are covered by `protocol.py`'s self-test and the 14 unit tests in `test_protocol.py`.

### 1.3 Protocol Lifecycle and State Machines

CDDAP operates as a four-stage finite-state workflow (illustrated in `docs/Client and Server FSM.jfif`):

1. **Idempotent Registration (`INIT`):** Each client sends `JOIN` and retries up to 3 times (`1.0 s` timeout) until `JOIN_ACK` arrives. The server rejects `client_id == 0`, conflicting `(IP, port)` registrations, and late joins after the command loop begins, while re-acknowledging duplicate `JOIN`s from the same `(IP, port)` so lost `JOIN_ACK`s are recovered cleanly.
2. **Continuous Clock Synchronization (`DATA`):** After registration, the client performs 5 fast warm-up exchanges (`200 ms` apart) during the server's `2.0 s` settle window, then continues syncing every `1.0 s` throughout the run to keep its offset estimate fresh.
3. **Future-Deadline Dispatch (`EXECUTE_AT`):** The server broadcasts `EXECUTE_AT` with `target_us = now + lead_ms` (default `500 ms`). Each client converts `target_us` to local time. If `local_target <= now`, the client immediately drops the expired command and reports `STATUS_DEADLINE_MISS` with `FLAG_LATE`. Otherwise, it spawns a worker thread to wait for `local_target` without blocking the socket receive loop.
4. **Execution Confirmation & Auditing (`ACTION_CONFIRM`):** Upon executing, each client sends `ACTION_CONFIRM` containing its raw local execution timestamp and the `offset_us` it used. The server maps every reply back to server time (`exec_server_us = timestamp_us + offset_us`), computes `divergence_ms = max - min`, and flags `TOLERANCE_EXCEEDED`, `DEADLINE_MISS:N`, or `NO_CONFIRM:<ids>` after a `300 ms` confirmation grace period.

### 1.4 Original Reliability and Precision Mechanisms

To meet strict divergence targets over lossy, jittery UDP links, CDDAP integrates three original protocol mechanisms plus a Milestone 3 execution-precision refinement:

1. **Lowest-RTT Rolling-Window Offset Filter (`clock_sync.py`):** Under variable queuing delay, a single high-RTT sample introduces large asymmetric error into the offset calculation. `ClockSync` retains a sliding window of the 10 most recent samples (`window = 10`), sorts them by RTT, and averages the **5 lowest-RTT samples** (`best_k = 5`). In the high-jitter experiment (`40 ms ± 20 ms`, median RTT variance `270.786 ms²`), this filter bounded maximum offset error to `5.551 ms` and kept maximum true execution divergence at **18.423 ms**, comfortably passing the **25 ms** limit.
2. **Bi-Directional Redundant Delivery with Deduplication (`server.py`, `client.py`):**
   - *Forward path:* The server can transmit `--repeats K` copies of each `EXECUTE_AT` separated by `5 ms`, tagging copies `1..K-1` with `FLAG_REPEAT` and incrementing `repeat_idx` while reusing the same `seq`. Clients track handled sequence numbers in `seen_exec` and ignore duplicates, guaranteeing at-most-once execution.
   - *Return path (added in Milestone 3):* Clients transmit `CONFIRM_COPIES = 3` copies of every `ACTION_CONFIRM` spaced by `5 ms`; the server keeps the first arrival per `(seq, client_id)` and counts additional arrivals in `dup_confirms`.
   - *Empirical impact:* On identical Gilbert-Elliott bursty-loss seeds (`301–305`, 250 commands / 1,000 expected confirmations), enabling `--repeats 3` alongside `CONFIRM_COPIES = 3` reduced missing confirmations by **66.7%** (from **54** down to **18**) and cut commands without usable server-reported divergence by **75%** (from **12** down to **3**), with **zero duplicate executions** and a maximum true divergence of **2.501 ms**.
3. **Adaptive Lead Time (`--adaptive`):** An optional closed-loop controller increases `lead_ms` by 25% whenever a command experiences a deadline miss or missing confirmation, and decreases it by `10 ms` after clean commands (clamped to `300–1000 ms`).
4. **Tuned Sleep-Then-Spin Scheduling (`SPIN_MARGIN_US = 50_000`):** In Milestone 2, clients slept until `1.5 ms` before `local_target`; a single WSL2 thread-scheduling wake-up stall caused a `19.682 ms` baseline outlier. Expanding the pre-target busy-wait margin to `50 ms` in Milestone 3 absorbed OS sleep overshoots before the target timestamp, bringing Baseline maximum true divergence down to **2.668 ms** (**PASS**, ≤ 5 ms across all 250 commands).

### 1.5 Justification: How CDDAP Differs from NTP and PTP

While CDDAP adopts the classical four-timestamp round-trip exchange used in NTP/SNTP, it addresses a distinct application problem:

- **NTP (RFC 5905)** continuously disciplines host OS clocks across wide-area networks via a privileged daemon and multi-peer stratum hierarchy, but provides no mechanism to distribute future action deadlines, suppress duplicate commands, drop late actions, or audit execution divergence.
- **PTP (IEEE 1588)** achieves sub-microsecond LAN synchronization via multicast and hardware NIC/switch timestamping, which is unavailable on commodity hosts and virtualized environments such as WSL2.
- **CDDAP** runs entirely in unprivileged user space over plain UDP with 14–30 byte packets, couples time synchronization directly with future deadline scheduling (`EXECUTE_AT`) and closed-loop divergence auditing (`ACTION_CONFIRM`), and adds UDP loss resilience (`FLAG_REPEAT`, `CONFIRM_COPIES`, `--adaptive`) tailored to coordinated multi-client actions.

---

## 2. Limitations and Future Work

Although CDDAP passes all numeric acceptance criteria in the final Milestone 3 evaluation (Baseline `2.668 ms ≤ 5 ms`, Delay 50 ms `3.168 ms ≤ 15 ms`, High Jitter `18.423 ms ≤ 25 ms`) and achieves a 66.7% reduction in missing confirmations under bursty loss with `--repeats 3`, several architectural and experimental limitations remain:

### 2.1 Sensitivity to Asymmetric Path Delay

The four-timestamp offset formula,

\[
\text{Offset} = \frac{(t_2 - t_1) + (t_3 - t_4)}{2}
\]

mathematically assumes equal forward and reverse network delays (\(d_{\text{fwd}} \approx d_{\text{rev}}\)). If a link has persistent routing or queuing asymmetry \(\Delta = d_{\text{fwd}} - d_{\text{rev}}\), the estimated offset contains an unobservable systematic bias of \(\Delta / 2\) (bounded in worst case by \(\text{RTT}/2\)). Symmetric `delay 50ms` cancels out completely (max offset error `0.206 ms`), whereas random per-packet asymmetry under `delay 40ms 20ms` is the primary driver of the `5.551 ms` max offset error and `18.423 ms` max divergence in the high-jitter scenario.

### 2.2 Residual Loss Under Long Bursts

With `--repeats 3` and `CONFIRM_COPIES = 3` at `5 ms` spacing, all three copies of a message traverse the network within a `10 ms` window. Under the Gilbert-Elliott model (`gemodel 0.53% 10%`, mean burst length ≈ 10 packets), a single bad-state burst can still erase all three copies, which explains the remaining **18 missing confirmations out of 1,000** (`1.8%`) and 3 commands lacking usable divergence in `results_repeat3/`. Furthermore, lost `SYNC_REQ`/`SYNC_RESP` exchanges are not immediately retried; the client simply waits until the next `1.0 s` periodic tick. Adaptive repeat spacing (spreading copies beyond the expected burst duration, e.g., `20–50 ms` within the `500 ms` lead window) would further reduce correlated losses.

### 2.3 Lack of Clock-Drift (Frequency Skew) Modeling

`ClockSync` estimates instantaneous clock **offset** (phase) but assumes zero **frequency drift** between sync intervals. Over ~40-second experimental runs with `1.0 s` periodic synchronization, typical crystal oscillator drift (10–50 ppm, i.e., 10–50 µs/s) is negligible. In long-running deployments or when sync intervals are lengthened to save bandwidth, uncompensated drift would gradually degrade accuracy between sync rounds; a linear regression or phase-locked loop (PLL) tracking both offset and skew would address this.

### 2.4 CPU Overhead and OS Preemption During Busy-Waiting

Increasing `SPIN_MARGIN_US` from `1.5 ms` to `50 ms` successfully eliminated OS sleep-overshoot outliers in Baseline (`19.682 ms → 2.668 ms`), because wake-up jitter now occurs before the spin window finishes. However, busy-waiting for `50 ms` per command consumes ~100% of one CPU core per client during that window. On heavily loaded hosts, virtualized environments, or battery-powered edge devices, high CPU usage reduces energy efficiency, limits concurrent client density, and still cannot prevent OS kernel preemption during the final milliseconds without real-time scheduling priorities (`SCHED_FIFO`).

### 2.5 Loopback Emulation vs. Physical Multi-Host Networks

All graded experiments run one server and four clients on the same Linux/WSL2 loopback interface (`lo`) using `tc netem` and synthetic offsets (`FAKE_MS = [+2300, -1000, 0, +500] ms`). While sharing one physical clock is a major experimental advantage—it allows `analyze.py` to reconstruct ground-truth `true_div` independently of each client's estimated offset—it does not capture physical NIC interrupt coalescing, Wi-Fi contention, real crystal drift, or multi-hop asymmetric routing present on physical LANs/WANs.

### 2.6 Unexercised `STATUS_DEADLINE_MISS` Under Drop-Only Loss

In the four automated `netem` scenarios, `deadline_miss_count` remained `0` even under bursty loss. This is expected behavior: `gemodel` drops packets completely rather than delaying them past the `500 ms` lead time, so a lost `EXECUTE_AT` manifests as a missing confirmation (`NO_CONFIRM`) rather than a late arrival (`STATUS_DEADLINE_MISS`). While the late-drop path is verified in `client.py` and works whenever one-way delay exceeds `lead_ms`, adding a dedicated combined high-delay/congestion test (e.g., `delay 600ms` with `lead_ms = 500`) in future suites would empirically exercise `STATUS_DEADLINE_MISS` and `--adaptive` lead-time recovery end to end.

### 2.7 Scalability, Sequence Wrap-Around, and Security

- **Group Size & Unicast Fan-Out:** `client_id` is an 8-bit field (`1–255`), capping sessions at 255 clients, and `broadcast_execute_at()` sends unicast UDP datagrams sequentially (`O(N × repeats)` packets per command). For large client populations, sequential unicast transmission introduces skew between the first and last client; IP multicast or wider client IDs would be required.
- **Unbounded `seen_exec` Set Across `seq` Wrap-Around:** The 16-bit sequence number wraps from `65535` back to `0` via `next_seq()`, but `client.py` stores all seen sequence numbers indefinitely in `self.seen_exec`. In a continuous session exceeding 65,535 commands, wrapped sequence numbers would be falsely ignored as duplicates unless `seen_exec` is replaced with a bounded sliding window (e.g., last 1,024 sequence numbers).
- **No Cryptographic Authentication or Encryption:** CDDAP transmits plaintext UDP packets and trusts the sender's source `(IP, port)`. On an untrusted network, an attacker could spoof `SYNC_RESP` to poison a client's clock offset or inject forged `EXECUTE_AT` commands. Production deployment would require per-packet MAC authentication (e.g., HMAC-SHA256 or DTLS) and replay protection.

### 2.8 Summary of Limitations and Recommended Improvements

| Limitation | Observed / Potential Impact | Recommended Future Mitigation |
|---|---|---|
| Path-delay asymmetry | Offset bias up to \(\Delta/2\) under asymmetric links | Asymmetric-delay probing or hardware timestamping where available |
| Correlated burst loss | 18/1000 missing confirms remain even with 3 copies (`5 ms` gap) | Spread repeat spacing across `20–50 ms` or add lightweight FEC |
| No drift estimation | Accuracy degrades if sync interval is long | Track offset + frequency skew with a linear estimator / PLL |
| `50 ms` busy-wait CPU cost | High CPU usage per client; still vulnerable to OS preemption | Adaptive spin margin based on measured `sleep_overshoot_us`, plus RT scheduling |
| `seen_exec` on `seq` wrap | Commands dropped after 65,535 commands in long sessions | Replace unbounded `set` with a bounded sliding-window sequence tracker |
| Unicast fan-out & no security | Skew at large `N`; vulnerable to spoofed UDP packets | IP multicast for large groups; HMAC/DTLS authentication for untrusted networks |
