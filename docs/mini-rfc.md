# CDDAP Mini-RFC
## Clock Distribution and Distributed Action Protocol

**Protocol Version:** 1  
**Transport Protocol:** UDP  
**Time Unit:** Microseconds (µs)  
**Byte Order:** Big-endian

## 1. Introduction

### 1.1 Project Overview

CDDAP is a communication protocol designed to help a server and multiple clients synchronize their clocks and execute scheduled actions at nearly the same time.

The main challenge is that the clients communicate over a network, where packets may be delayed or lost. This can cause clients to execute an action at different times.

To solve this problem, CDDAP uses clock synchronization messages to help clients estimate the difference between their clocks and the server's clock. The server can then send scheduled actions, and clients can report whether they executed them successfully.

### 1.2 Main Goals

The protocol is designed to:

- Synchronize all client clocks with the server.
- Allow the server to schedule actions for a specific time.
- Reduce the effect of packet loss by sending repeated action messages.
- Prevent clients from executing the same action more than once.
- Allow clients to send confirmation messages after execution.

### 1.3 Communication Overview

The server acts as the main reference for time and controls the scheduled actions. Clients first synchronize their clocks with the server, then wait for scheduled commands.

The communication uses UDP because it has low overhead and is suitable for fast communication. However, since UDP does not guarantee that packets will arrive, the protocol uses additional mechanisms to improve reliability.

---

## 2. Packet Structure

Every CDDAP message consists of two parts:

1. **Header:** Contains general information about the message.
2. **Payload:** Contains additional information depending on the message type.

### 2.1 Header Format

The header has a fixed size of **14 bytes**.

| Field | Data Type | Size | Offset | Description |
|---|---|---:|---:|---|
| `version` | uint8 | 1 byte | 0 | Protocol version (currently 1). |
| `msg_type` | uint8 | 1 byte | 1 | Defines the type of message. |
| `seq` | uint16 | 2 bytes | 2 | Message sequence number. |
| `client_id` | uint8 | 1 byte | 4 | Identifies the client. 0 is used for the server or an unassigned client. |
| `flags` | uint8 | 1 byte | 5 | Contains extra information about the message. |
| `timestamp_us` | uint64 | 8 bytes | 6 | Timestamp in microseconds. |

**Total size: 14 bytes.**

### 2.2 Header Encoding

The header is encoded using Python's `struct` module:

```python
HEADER = struct.Struct("!B B H B B Q")
```

The `!` means that all values are stored in big-endian order (network byte order).

| Symbol | Meaning | Size |
|---|---|---:|
| `B` | Unsigned 8-bit integer | 1 byte |
| `H` | Unsigned 16-bit integer | 2 bytes |
| `Q` | Unsigned 64-bit integer | 8 bytes |

### 2.3 Flags

The flags field is used to indicate additional information about a message.

| Flag | Value | Description |
|---|---|---|
| `FLAG_REPEAT` | `0x01` | Indicates that an `EXECUTE_AT` message is a repeated copy of the same command. |
| `FLAG_LATE` | `0x02` | Indicates that the client missed the execution deadline. |

### 2.4 Sequence Number

The sequence number (`seq`) is used to identify messages.

For example, when the server sends multiple copies of the same scheduled action, all copies use the same sequence number. This helps the client recognize that they belong to the same command and avoid executing it multiple times.

The sequence number is a 16-bit unsigned integer, so its range is 0 to 65535.

### 2.5 Timestamp

All timestamps are stored as unsigned 64-bit integers and measured in microseconds.

The timestamp field has a different meaning depending on the message:

- `JOIN`: Time when the client sends the registration request.
- `JOIN_ACK`: Time when the server sends the registration acknowledgment.
- `SYNC_REQ`: Time when the client sends the request.
- `SYNC_RESP`: Time when the server sends the response.
- `EXECUTE_AT`: Time when the server sends the command.
- `ACTION_CONFIRM`: Actual time when the client executes the action (or detects the miss).

The timestamps are generated using:

```python
time.time_ns() // 1000
```

---

## 3. Message Types

CDDAP uses **six message types** covering registration (INIT), clock synchronization, scheduled command dispatch, and execution confirmation.

| Message | Value | Direction | Purpose |
|---|---:|---|---|
| `SYNC_REQ` | 1 | Client → Server | Requests clock synchronization. |
| `SYNC_RESP` | 2 | Server → Client | Sends the timestamps needed for synchronization. |
| `EXECUTE_AT` | 3 | Server → Clients | Sends a scheduled action. |
| `ACTION_CONFIRM` | 4 | Client → Server | Reports the result of an action. |
| `JOIN` | 5 | Client → Server | Registers a client with the server (`INIT` step). |
| `JOIN_ACK` | 6 | Server → Client | Confirms or rejects a client's `JOIN` request. |

### 3.1 SYNC_REQ

The client sends this message to request synchronization with the server.

- **Direction:** Client → Server
- **Header timestamp:** `t1`, the time when the client sends the request.
- **Payload:** No payload.

```python
PAYLOADS[SYNC_REQ] = struct.Struct("!")
```

The message only contains the 14-byte header.

**Total packet size: 14 bytes.**

### 3.2 SYNC_RESP

After receiving a synchronization request, the server sends this response to the client.

- **Direction:** Server → Client
- **Header timestamp:** `t3`, the time when the server sends the response.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `t1_echo` | uint64 | 8 bytes | The original client send time received from the request. |
| `t2` | uint64 | 8 bytes | The time when the server received the request. |

The payload is encoded using:

```python
struct.Struct("!QQ")
```

The client uses four timestamps to estimate the clock difference and network delay:

- `t1`: Client sends the request.
- `t2`: Server receives the request.
- `t3`: Server sends the response.
- `t4`: Client receives the response.

**Clock offset calculation:**

\[
Offset = \frac{(t_2-t_1)+(t_3-t_4)}{2}
\]

**Round-trip time (RTT) calculation:**

\[
RTT=(t_4-t_1)-(t_3-t_2)
\]

These calculations assume that the network delay in both directions is approximately equal.

**Total packet size: 14 + 16 = 30 bytes.**

### 3.3 EXECUTE_AT

The server uses this message to tell clients when to execute a specific action.

- **Direction:** Server → Clients
- **Header timestamp:** Time when the server sends the message.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `target_us` | uint64 | 8 bytes | The scheduled execution time according to the server clock. |
| `action` | uint8 | 1 byte | The action that the client should execute. |
| `repeat_idx` | uint8 | 1 byte | Indicates which copy of the command this is. |

The payload is encoded using:

```python
struct.Struct("!QBB")
```

**Available actions:**

| Action | Value | Meaning |
|---|---:|---|
| `ACTION_NOP` | 0 | Do nothing. |
| `ACTION_FIRE` | 1 | Execute the scheduled action. |

**Handling repeated messages:**

Since UDP packets can be lost, the server can send more than one copy of the same command.

To handle this:

- All copies have the same sequence number.
- The first copy has `repeat_idx = 0`.
- Each additional copy has an increased `repeat_idx`.
- Repeated copies use `FLAG_REPEAT`.
- The client should execute the action only once, even if it receives multiple copies.

**Total packet size: 14 + 10 = 24 bytes.**

### 3.4 ACTION_CONFIRM

After receiving and executing a scheduled action, the client sends this message to inform the server about the result.

- **Direction:** Client → Server
- **Header timestamp:** Actual execution time according to the client's clock.

The payload contains:

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `status` | uint8 | 1 byte | Indicates whether the action was successful or late. |
| `offset_us` | int64 | 8 bytes | Clock offset used by the client. |

The payload is encoded using:

```python
struct.Struct("!Bq")
```

**Available status values:**

| Status | Value | Meaning |
|---|---:|---|
| `STATUS_OK` | 0 | Action was executed successfully. |
| `STATUS_DEADLINE_MISS` | 1 | The client missed the execution deadline. |

The offset is a signed value because the client clock can be either ahead of or behind the server clock.

In our implementation, the offset follows this rule:

\[
ServerTime = ClientTime + Offset
\]

For example, if the client clock is 300,000 microseconds ahead of the server clock, the offset will be -300,000 microseconds.

The server can use the reported offset to convert the client's execution time into server time:

\[
ExecutionTime_{server} = ExecutionTime_{client} + Offset
\]

**Total packet size: 14 + 9 = 23 bytes.**

### 3.5 JOIN

Before synchronizing or receiving commands, each client sends `JOIN` to register its `client_id` and UDP endpoint with the server.

- **Direction:** Client → Server
- **Header `client_id`:** Non-zero client identifier (`1..255`; `0` is reserved for the server).
- **Header timestamp:** Client local time when `JOIN` is sent.
- **Payload:** No payload (`struct.Struct("!")`).

**Total packet size: 14 bytes.**

### 3.6 JOIN_ACK

The server replies to `JOIN` with `JOIN_ACK` indicating whether registration succeeded.

- **Direction:** Server → Client
- **Header timestamp:** Server time when `JOIN_ACK` is sent.
- **Payload:**

| Field | Data Type | Size | Description |
|---|---|---:|---|
| `status` | uint8 | 1 byte | `0` (`STATUS_OK`) if accepted, `1` (`STATUS_JOIN_REJECTED`) if rejected. |

```python
PAYLOADS[JOIN_ACK] = struct.Struct("!B")
```

A `JOIN` is rejected (`STATUS_JOIN_REJECTED = 1`) if `client_id == 0`, if `client_id` is already registered to a different `(ip, port)`, or if a new client arrives after the command run has already started. A repeated `JOIN` from the same `(ip, port)` is idempotently re-acknowledged with `STATUS_OK`.

**Total packet size: 14 + 1 = 15 bytes.**

---

## 4. Packet Size Summary

The following table shows the total size of each message, including its 14-byte header and payload.

| Message | Header | Payload | Total |
|---|---:|---:|---:|
| `SYNC_REQ` | 14 bytes | 0 bytes | 14 bytes |
| `SYNC_RESP` | 14 bytes | 16 bytes | 30 bytes |
| `EXECUTE_AT` | 14 bytes | 10 bytes | 24 bytes |
| `ACTION_CONFIRM` | 14 bytes | 9 bytes | 23 bytes |
| `JOIN` | 14 bytes | 0 bytes | 14 bytes |
| `JOIN_ACK` | 14 bytes | 1 byte | 15 bytes |

The implementation also defines:

```python
MAX_PACKET = 64
```

This sets a hard upper bound of 64 bytes per datagram, verified at import time by an assertion in `protocol.py` and checked in both `pack()` and `unpack()`.

---

## 5. Sample Packets

The following examples are taken directly from the self-test output of `protocol.py`.

### 5.1 JOIN

```python
Message(JOIN, seq=0, client_id=2, timestamp_us=900_000)
```

```text
01 05 00 00 02 00 00 00 00 00 00 0d bb a0
```

**Size: 14 bytes.**

### 5.2 JOIN_ACK (Accepted and Rejected)

```python
Message(JOIN_ACK, seq=0, client_id=2, timestamp_us=910_000, status=STATUS_OK)
Message(JOIN_ACK, seq=0, client_id=2, timestamp_us=910_000, status=STATUS_JOIN_REJECTED)
```

```text
OK:       01 06 00 00 02 00 00 00 00 00 00 0d e2 b0 00
REJECTED: 01 06 00 00 02 00 00 00 00 00 00 0d e2 b0 01
```

**Size: 15 bytes.**

### 5.3 SYNC_REQ

```python
Message(SYNC_REQ, seq=1, client_id=2, timestamp_us=1_000_000)
```

```text
01 01 00 01 02 00 00 00 00 00 00 0f 42 40
```

**Size: 14 bytes.**

### 5.4 SYNC_RESP

```python
Message(SYNC_RESP, seq=1, client_id=2, timestamp_us=745_000,
        t1_echo_us=1_000_000, t2_us=740_000)
```

```text
01 02 00 01 02 00 00 00 00 00 00 0b 5e 28
00 00 00 00 00 0f 42 40
00 00 00 00 00 0b 4a a0
```

**Size: 30 bytes.**

### 5.5 EXECUTE_AT

```python
Message(EXECUTE_AT, seq=7, timestamp_us=745_000, target_us=1_245_000,
        action=ACTION_FIRE, repeat_idx=1, flags=FLAG_REPEAT)
```

```text
01 03 00 07 00 01 00 00 00 00 00 0b 5e 28
00 00 00 00 00 12 ff 48 01 01
```

**Size: 24 bytes.**

### 5.6 ACTION_CONFIRM

```python
Message(ACTION_CONFIRM, seq=7, client_id=2, timestamp_us=1_545_000,
        status=STATUS_OK, offset_us=-300_000)
```

```text
01 04 00 07 02 00 00 00 00 00 00 17 93 28
00 ff ff ff ff ff fb 6c 20
```

**Size: 23 bytes.**

---

## 6. Protocol Procedures and State Machines

A CDDAP session progresses through four phases:

1. **Registration (`JOIN` / `JOIN_ACK`):**
   - Each client sends `JOIN` (retrying up to 3 times on timeout) until it receives `JOIN_ACK(STATUS_OK)`.
   - The server waits until at least `--clients` (default `4`) distinct clients register, then waits `--settle-s` (default `2.0` s) so clients complete initial warm-up sync rounds before the first command.
   - Once the command loop starts (`started` event), late `JOIN`s from unknown endpoints are rejected with `STATUS_JOIN_REJECTED`.

2. **Clock Synchronization (`SYNC_REQ` / `SYNC_RESP`):**
   - Clients perform fast warm-up sync rounds (`--rounds 5`, `--interval 0.2` s) and then continue syncing periodically (`--sync-interval 1.0` s) throughout the run.
   - The server stamps `t2` immediately upon `recvfrom()` and `t3` immediately before `sendto()`, ignoring `SYNC_REQ` from unregistered addresses.
   - The client computes `RTT = (t4 - t1) - (t3 - t2)` and `offset = ((t2 - t1) + (t3 - t4)) // 2`, feeding the sample into `ClockSync`.

3. **Scheduled Command Dispatch (`EXECUTE_AT`):**
   - For each command `idx` with sequence `seq` (wrapping modulo `65536` via `next_seq()`), the server chooses `target_us = now_us() + lead_ms * 1000` (with `lead_ms` clamped to `[300, 1000]` ms) and sends `EXECUTE_AT` to every registered client.
   - On receiving `EXECUTE_AT`, a client checks `seq in seen_exec`; duplicates (including redundant repeats) are dropped immediately.
   - Otherwise, the client converts `target_local_us = target_server_us - offset_us`. If `now >= target_local_us`, the client drops execution, logs `DEADLINE_MISS`, and sends `ACTION_CONFIRM` with `status=STATUS_DEADLINE_MISS` and `flags=FLAG_LATE`.
   - If the deadline is still in the future, the client sleeps until ~`1–2 ms` before `target_local_us` and busy-waits the final millisecond(s) for sub-millisecond precision.

4. **Verification (`ACTION_CONFIRM`):**
   - The client sends `ACTION_CONFIRM` with its local execution timestamp (`timestamp_us`), `status`, and the `offset_us` used.
   - The server converts `exec_server_us = m.timestamp_us + m.offset_us` and waits up to `target_us + confirm_grace_ms * 1000` (default `300 ms`) for all clients to reply.
   - Execution divergence for the command is `max(ok_times) - min(ok_times)` in ms. Commands exceeding `--tolerance-ms`, having deadline misses, or missing confirmations (`CONFIRM_TIMEOUT`) are flagged in `commands.csv` and `packets.csv`.

```text
Client FSM:
  [INIT] --(send JOIN / recv JOIN_ACK OK)--> [SYNCING]
  [SYNCING] --(periodic SYNC_REQ/RESP)--> [SYNCING]
  [SYNCING] --(recv new EXECUTE_AT, future)--> [WAITING_EXEC] --(busy-wait + fire + send ACTION_CONFIRM)--> [SYNCING]
  [SYNCING] --(recv new EXECUTE_AT, past)----> [SEND LATE ACTION_CONFIRM] --> [SYNCING]
  [SYNCING] --(recv duplicate seq)-----------> [DROP DUPLICATE] --> [SYNCING]

Server FSM:
  [WAIT_CLIENTS] --(N clients JOINed + settle_s)--> [RUNNING]
  [RUNNING] --(SYNC_REQ from registered)--> [send SYNC_RESP] --> [RUNNING]
  [RUNNING] --(next cmd: broadcast EXECUTE_AT x repeats)--> [WAIT_CONFIRMS]
  [WAIT_CONFIRMS] --(all confirmed OR confirm_grace_ms expired)--> [LOG & ADAPT] --> [RUNNING / DONE]
```

---

## 7. Reliability, Timers, and Original Mechanisms

Because UDP provides no delivery or ordering guarantees, CDDAP combines standard timeout/deduplication logic with two original mechanisms:

1. **Redundant `EXECUTE_AT` Transmission + Sequence Deduplication (Original Mechanism #1):**
   - When `--repeats R` (`R > 1`) is enabled on `server.py`, the server sends `R` copies of each `EXECUTE_AT` carrying the **same `seq`**, `repeat_idx = 0..R-1`, and `FLAG_REPEAT` (`0x01`) on copies `1..R-1`, spaced by `--repeat-gap-ms` (default `5 ms`) so burst losses do not wipe out all copies together.
   - Clients track `seen_exec` (a set of handled `seq` numbers) and execute each command at most once.

2. **Adaptive Lead Time (`--adaptive`) (Original Mechanism #2):**
   - After each command, `server.py` adjusts `lead_ms` within `[300, 1000]` ms: if any client missed the deadline or failed to confirm (`misses` or `missing`), `lead_ms` increases (`lead_ms * 1.25`); otherwise it gradually tightens (`lead_ms - 10` ms) to keep responsiveness high under good conditions.

3. **Lowest-RTT Rolling-Window Offset Filter (`ClockSync`):**
   - Rather than trusting a single sync sample (which can be skewed by queuing jitter), `ClockSync(window=10, best_k=5)` keeps the last `window` samples in a bounded `deque` and averages the `best_k` samples with the lowest RTT. Low-RTT samples have minimal asymmetric queuing delay and yield far tighter clock estimates under jitter.

4. **Timers & Bounds Summary:**
   - `JOIN` retry timeout: `1.0 s`, up to `3` attempts.
   - `settle_s`: `2.0 s` after all clients join before the first `EXECUTE_AT`.
   - `lead_ms`: `300–1000 ms` (default `500 ms`).
   - `confirm_grace_ms`: `300 ms` past `target_us` before logging `CONFIRM_TIMEOUT`.
   - `repeat_gap_ms`: `5 ms` between redundant `EXECUTE_AT` copies.

---

## 8. Experiment Plan and `netem` Commands

Experiments run on Linux loopback (`lo`) using `tc netem` via `netem_apply.sh`, `netem_remove.sh`, and `run_experiments.sh`: **4 scenarios × 5 repeats × 50 commands** with deterministic seeds `101..105` and `tcpdump` captures in `results/pcaps/`.

| Scenario | Acceptance Limit | Exact `tc` Command (`DEV=lo`) |
|---|---|---|
| `baseline` | `<= 5 ms` | *(no `tc` rule applied; loopback only)* |
| `delay50` | `<= 15 ms` | `sudo tc qdisc add dev lo root netem delay 50ms seed <SEED>` |
| `jitter` | `<= 25 ms` | `sudo tc qdisc add dev lo root netem delay 40ms 20ms seed <SEED>` |
| `loss` | `INFO` (verify late/lost handling) | `sudo tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed <SEED>` |

> **Note on the `loss` scenario:** Linux `tc netem` does not support a `loss 5% burst 10%` syntax directly; therefore `netem_apply.sh` uses the Gilbert-Elliot model `loss gemodel 0.53% 10%` (`p = 0.53%`, `r = 10%`), which produces ≈ 5% average packet loss (`p / (p + r) ≈ 5.03%`) with a mean burst length of `1 / r = 10` packets.

Cleanup after every run (`netem_remove.sh`):

```bash
sudo tc qdisc del dev lo root 2>/dev/null || true
```

Packet capture command used during each run (`run_experiments.sh`):

```bash
sudo tcpdump -i lo -U -n -Z "$(id -un)" -w "results/pcaps/<label>.pcap" "udp port 12000"
```

---

## 9. Worked Trace (From Actual Run `loss_seed101_run1`)

The excerpt below is taken from `results/20261130_153424_loss_seed101_run1/packets.csv` and `commands.csv` (server timestamps in µs):

```text
ts_us             dir  type            seq  cid  flags  peer              size
1796045664845712  RX   JOIN              0    1      0  127.0.0.1:34495     14
1796045664846361  TX   JOIN_ACK          0    1      0  127.0.0.1:34495     15
...
1796045664848879  RX   SYNC_REQ          1    1      0  127.0.0.1:34495     14
1796045664849375  TX   SYNC_RESP         1    1      0  127.0.0.1:34495     30
...
1796045666938890  TX   EXECUTE_AT        1    1      0  127.0.0.1:34495     24
1796045666940273  TX   EXECUTE_AT        1    2      0  127.0.0.1:57516     24
1796045666941061  TX   EXECUTE_AT        1    3      0  127.0.0.1:59960     24
1796045666941873  TX   EXECUTE_AT        1    4      0  127.0.0.1:47248     24
1796045667441171  RX   ACTION_CONFIRM    1    1      0  127.0.0.1:34495     23
1796045667443181  RX   ACTION_CONFIRM    1    3      0  127.0.0.1:59960     23
1796045667444387  RX   ACTION_CONFIRM    1    2      0  127.0.0.1:57516     23
1796045667445626  RX   ACTION_CONFIRM    1    4      0  127.0.0.1:47248     23
```

For `command_id=0, seq=1`, the server scheduled `target_us = 1796045667438872` (`lead_ms = 500`). All four clients executed within `3–5 µs` of the target (`c1=1796045667438875`, `c2=1796045667438876`, `c3=1796045667438877`, `c4=1796045667438875`), giving `divergence_ms = 0.002` ms (`within_tolerance = 1`).

---

## 10. Why CDDAP Differs from NTP and PTP

| Aspect | NTP (Network Time Protocol) | PTP (IEEE 1588) | CDDAP |
|---|---|---|---|
| **Primary goal** | Continuous global wall-clock discipline across the internet | Sub-microsecond LAN clock sync via hardware timestamping | Coordinated future action execution across a small UDP group |
| **Action scheduling** | None (time sync only) | None (time sync only) | Built-in `EXECUTE_AT` + `ACTION_CONFIRM` verification |
| **Complexity & footprint** | Complex stratum hierarchy, 48-byte+ packets, PLL/FLL OS daemon | Requires PTP-aware NICs/switches for hardware timestamps | Minimal 14-byte header, max 64-byte UDP datagrams, pure Python stdlib |
| **Asymmetry / jitter handling** | Multi-peer intersection & clustering | Peer-delay / E2E hardware path measurement | Sliding window (`ClockSync`) averaging lowest-RTT samples |
| **Loss resilience** | Periodic polling | Multicast announce/sync | Redundant `EXECUTE_AT` (`FLAG_REPEAT`) + `seq` deduplication |

CDDAP borrows the standard four-timestamp `(t1, t2, t3, t4)` RTT/offset model from NTP/SNTP, but pairs it directly with deadline-driven command dispatch (`EXECUTE_AT`) and server-side divergence auditing (`ACTION_CONFIRM`), which neither NTP nor PTP provides out of the box.

---

## 11. Error Handling and Limitations

The protocol uses a custom exception called `ProtocolError` (subclass of `ValueError`) to handle invalid packets. Both `pack()` and `unpack()` enforce strict validation:

- Packet length exceeds `MAX_PACKET` (64 bytes) or is shorter than `HEADER_SIZE` (14 bytes).
- Unsupported `version` (`!= 1`) or unknown `msg_type`.
- Payload length does not match `PAYLOADS[msg_type].size`.
- Any field is non-integer (including `bool`) or outside its unsigned/signed integer range (`_check_fields()`).

**Known Limitations:**
- **Symmetric delay assumption:** `offset = ((t2 - t1) + (t3 - t4)) / 2` assumes equal forward and reverse network delays; persistent asymmetric routing introduces a constant offset error equal to half the path asymmetry.
- **Software timestamping & OS scheduling:** User-space `time.time_ns() // 1000` and OS scheduler wakeups limit precision compared to kernel/NIC hardware timestamping (mitigated by the 1–2 ms busy-wait window).
- **No authentication or encryption:** UDP packets are unauthenticated, making CDDAP suitable for controlled lab/LAN experiments rather than untrusted public networks.
- **No `ACTION_CONFIRM` retransmission:** If an `ACTION_CONFIRM` is dropped on the return path, the client already executed the action, so the server records `CONFIRM_TIMEOUT` even though the action ran.

The project includes `test_protocol.py` (14 unit tests) and `protocol.py`'s self-test to verify valid round-trips, byte order, sequence wrap-around, and rejection of malformed or out-of-range packets.
