# CDDAP Experiment Handoff: Member D → Member A
**For RFC Sections 4–7**

## Dependencies (read first)
- **A:** confirm the netem commands in Section 2 match the RFC. Task 7 is done only when you confirm.
- **C:** the jitter result will be re-run after C pushes rolling-average and periodic sync (Milestone 2).
- **D (me):** `pcap_excerpt.py` and the pcap excerpt for the trace will be pushed with this file.

## 1. Test Setup (RFC Section 6)
- **OS:** Ubuntu on WSL2 (Windows host).
- **Python:** 3.14.4.
- **Tools:** `tc` (iproute2) for netem, `tcpdump` for pcaps, Wireshark/tshark to read them.
- Everything runs on loopback (`lo`): server and 4 clients on one machine.
- Each client fakes a clock error to test the offset maths (set by `FAKE_MS` in `run_baseline.py`):
  - Client 1: +2300 ms
  - Client 2: -1000 ms
  - Client 3: 0 ms
  - Client 4: +500 ms
- Server settings: lead time 500 ms, 200 ms between commands, default tolerance 5 ms.
- **EXECUTE_AT copies: 1 (repeats=1).** The repeat mechanism exists but was not used in these runs.
- Netem on `lo` delays packets in both directions, so `delay 50ms` gives about 100 ms RTT.

## 2. Netem Commands (match `netem_apply.sh`)

| Scenario | Command | Acceptance rule |
|---|---|---|
| baseline | none | ±5 ms |
| delay50 | `tc qdisc add dev lo root netem delay 50ms seed "$SEED"` | ±15 ms |
| jitter | `tc qdisc add dev lo root netem delay 40ms 20ms seed "$SEED"` | ±25 ms |
| loss | `tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed "$SEED"` | no ms limit; late packets must be detected and dropped |

**Why gemodel for loss.** The spec suggests `loss 5% burst 10%`, but `tc netem` has no `burst` keyword. The Gilbert-Elliott model is used instead: `loss gemodel p r`, with p = 0.53% (chance of entering the bad state) and r = 10% (chance of leaving it).
- Long-run loss = p / (p + r) = 0.0053 / 0.1053 ≈ **5%**.
- Mean burst length = 1 / r = **10 packets**.
- So it gives about 5% loss in bursts of about 10 packets. The seed makes it reproducible.

**Remove:** `tc qdisc del dev "$DEV" root 2>/dev/null || true` (the remove script clears the root qdisc after each run).
**Check:** `tc qdisc show dev lo`

## 3. Experiment Plan (RFC Section 6)
For each scenario:
1. Apply netem.
2. Start capture: `sudo tcpdump -i lo -w <file>.pcap udp port 12000`
3. Run `run_baseline.py` (server + 4 clients, 50 commands).
4. Stop capture.
5. Save qdisc statistics.
6. Remove netem.

**Repeats and seeds:** 5 repeats per scenario. `seed = BASE_SEED + run_number`, base 100, so seeds are **101–105**. The same seeds are used in all four scenarios.

**Output locations:**
- Run folders: `results/<timestamp>_<scenario>_seed<N>_run<R>/`
- Client logs: `logs/<scenario>_seed<N>_run<R>/`
- Pcaps: `results/pcaps/<scenario>_seed<N>_run<R>.pcap` (5 per scenario)
- Qdisc stats: `results/pcaps/<scenario>_seed<N>_run<R>.tcstats.txt`

**Commands:**
- Run everything: `./run_experiments.sh`
- Analyse: `python3 analyze.py` (prints min/median/max, saves `results/summary.csv`)

## 4. Metrics (RFC Section 6)

| Metric | Source |
|---|---|
| `execution_divergence_ms` | latest minus earliest client execution time per command (see 7.1) |
| `calculated_clock_offset` | `client_N_sync.csv`, column `offset_us`; error is measured against the injected fake offset |
| `deadline_miss_count` | `commands.csv`, column `misses` |
| `rtt_variance` | variance of `rtt_us` over the sync rounds of each client, in ms² |

## 5. Results (7 December, 5 runs × 50 commands)

| Scenario | True divergence min / median / max (ms) | Limit (ms) | Result |
|---|---|---|---|
| baseline | 0.02 / 0.08 / 0.93 | 5 | PASS |
| delay50 | 0.05 / 0.14 / 0.57 | 15 | PASS |
| jitter | 8.2 / 14.4 / 26.4 | 25 | FAIL (max 26.4 ms) |
| loss | 0.02 / 0.37 / 0.75 | none | INFO |

**Loss verification.** Across the 5 loss runs, 3,465 packets were sent and 173 were dropped by netem, about **4.99%**. Drops are confirmed in every run.

**Loss and deadline misses.** There were 0 deadline misses in the loss runs. This is expected, because with 1 copy of EXECUTE_AT, a lost EXECUTE_AT does not arrive late. The client never receives it, and the server records that client as `missing`. Missing clients in the loss runs: missing confirms: 103 **. Deadline misses (late arrivals) are mainly a delay/jitter effect. The loss scenario shows the cost of having no redundant EXECUTE_AT copies.

**Jitter.** The jitter scenario currently fails by 1.4 ms. The likely cause is that the client uses only the lowest-RTT sample from the 5 startup sync rounds, which is weak when delay varies. This is a hypothesis to confirm after C's rolling average and periodic sync are merged. Jitter will then be re-run.

## 6. Worked Trace (RFC Section 7)
Source: baseline run `20261102_154414_baseline` (2 November run, **not** part of the 7 December experiment set). Client 1, fake offset +2300 ms, first command.

### Sync round 1 (best sample, lowest RTT)

| Step | Event | Clock | Value (µs) |
|---|---|---|---:|
| t1 | Client sends SYNC_REQ | Client | 1793627057365292 |
| t2 | Server receives | Server | 1793627055065375 |
| t3 | Server sends SYNC_RESP | Server | 1793627055065437 |
| t4 | Client receives | Client | 1793627057365504 |

- RTT = (t4 − t1) − (t3 − t2) = 212 − 62 = **150 µs**
- Offset = ((t2 − t1) + (t3 − t4)) / 2 = (−2299917 − 2300067) / 2 = **−2299992 µs**
- Injected offset was +2300000 µs, so the estimation error is **8 µs**.

### Command 1

| Event | Clock | Value (µs) |
|---|---|---:|
| Server sends EXECUTE_AT, target = now + 500 ms | Server | 1793627057607083 |
| Client converts: target − offset | Client | 1793627059907075 |
| Client executes (error 0 µs), sends ACTION_CONFIRM | Client | 1793627059907075 |
| Server converts back: local + offset | Server | 1793627057607083 (= target) |

A pcap excerpt will be added with `pcap_excerpt.py` (D to push).

## 7. Notes for Member A

### 7.1 Two divergence values
- **Server-computed divergence:** the client reports its own `offset_est`, and the server computes `local + offset_est`. This always cancels back to the target, so the value is near zero **by design**, whatever the offset error is. It cannot detect offset error.
- **True divergence:** uses the known injected fake offsets. All clients share one real clock on this machine, so the real difference between execution times can be measured.

The RFC should say that the acceptance check uses **true divergence**, for this reason.

### 7.2 Message types
RFC Section 3 lists four message types, but the implementation has six. Please add:
- JOIN = 5 (14 bytes)
- JOIN_ACK = 6 (15 bytes)

### 7.3 Other RFC and repo fixes
- `mini-rfc.md` expands CDDAP as "Clock Distribution and Distributed Action Protocol". It should be **Coordinated Deadline-Driven Action Protocol**.
- The RFC says repeated EXECUTE_AT copies reduce the effect of loss. The default is 1 copy, and these experiments used 1. State this.
- README links `docs/proposal.md`, but the file is `docs/Proposal.md`. This breaks on Linux (case-sensitive).

### 7.4 Please confirm
Please confirm the RFC uses the commands in Section 2, including the gemodel replacement for burst loss. I will mark Task 7 done after that.