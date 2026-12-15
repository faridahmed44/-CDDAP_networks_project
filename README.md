# CDDAP: Coordinated Deadline-Driven Action Protocol

CSE361 Computer Networks Major Task, Fall 2026 

## 1. What it does

A server tells 4 clients: "everyone do the action at time T". Client clocks differ from the server's and UDP delays vary, so each client first measures its clock offset, then converts T to its own clock and acts at that moment.

```text
Client                          Server
  |--- JOIN -------------------->|  register client      (INIT)
  |<-- JOIN_ACK -----------------|
  |--- SYNC_REQ (t1) ----------->|  server notes t2      (DATA)
  |<-- SYNC_RESP (t2, t3) -------|  client notes t4, computes RTT + offset
  |<-- EXECUTE_AT (target) ------|  client converts target to its clock,
  |--- ACTION_CONFIRM ---------->|  waits, acts, reports its execution time
```

```text
RTT    = (t4 - t1) - (t3 - t2)
Offset = ((t2 - t1) + (t3 - t4)) / 2      server time = client time + offset
```

## 2. Files

| File | Purpose |
|---|---|
| `protocol.py` | Message types, 14-byte header, pack/unpack (single source of truth) |
| `clock_sync.py` | RTT and offset maths, rolling window of the best (lowest-RTT) samples |
| `server.py` | Time authority and coordinator (EXECUTE_AT, repeats, adaptive lead time, confirm timeout) |
| `client.py` | Joins, syncs periodically, waits for the target time, sends ACTION_CONFIRM |
| `logger.py` | Server packet log (CSV) |
| `run_baseline.py` | One run: server + 4 clients (also used by `run_experiments.sh`) |
| `run_experiments.sh` | 4 scenarios x 5 repeats with netem and pcaps (Linux / WSL2) |
| `netem_apply.sh`, `netem_remove.sh` | Apply / remove one netem scenario on `lo` |
| `netem_commands.txt` | List of the exact `tc` commands used |
| `analyze.py` | Summary table (min/median/max) and acceptance check per scenario |
| `pcap_excerpt.py` | Readable excerpt of a pcap (needs tshark) |
| `test_protocol.py`, `test_clock_sync.py` | Unit tests |
| `fake_server_test.py` | Fake server to test client JOIN handling |
| `docs/` | `Proposal.md`, `mini-rfc.md`, `Client and Server FSM.jfif` |
| `results/` | Per-run server + client logs, `capture.pcap`, `pcaps/`, and `summary.csv` (created automatically) |

## 3. Requirements

Baseline and unit tests (Windows, Linux or WSL2):
- Python 3.8 or newer (tested on Python 3.14.3)
- No extra packages (standard library only)

Experiments with netem and pcaps (Linux, or WSL2 on Windows):
- `iproute2` (tc), `tcpdump`, sudo rights
- `tshark` (optional, only for `pcap_excerpt.py`)

```bash
sudo apt install iproute2 tcpdump tshark
```

## 4. Get the code

```bash
git clone https://github.com/faridahmed44/-CDDAP_networks_project.git CDDAP_networks_project
cd CDDAP_networks_project
chmod +x netem_apply.sh netem_remove.sh run_experiments.sh   # Linux / WSL2, once
```

## 5. Baseline test (no netem, works on Windows too)

```bash
python run_baseline.py                  # 4 clients, 50 commands (about 40 s)
python run_baseline.py --commands 10    # quick demo
python run_baseline.py --runs 5         # repeat 5 times
```

Each client gets a different fake clock error (+2300, -1000, 0, +500 ms). The last line shows `PASS` or `FAIL` (exit code 0 = PASS). On Linux use `python3` if `python` is not found.

## 6. Run the parts by hand

```bash
python server.py --port 12000 --clients 4                # terminal 1
python client.py --port 12000 --client-id 1              # terminals 2-5 (ids 1 to 4)
```

Useful server options: `--commands N`, `--lead-ms 500`, `--repeats K` (send each EXECUTE_AT K times, same seq), `--adaptive` (adapt lead time to misses), `--tolerance-ms 5`.

Fake clock offset test (expected offset about -300 ms):

```bash
python server.py --port 12000 --clients 1 --commands 3
python client.py --port 12000 --fake-offset-ms 300
```

## 7. Run all experiments (Linux / WSL2)

Runs 4 scenarios x 5 repeats x 50 commands. For each run it applies netem, starts tcpdump, runs `run_baseline.py`, stops tcpdump and removes netem.

```bash
./run_experiments.sh                 # 5 repeats, 50 commands, base seed 100
./run_experiments.sh 5 50 100        # [repeats] [commands] [base_seed]
./run_experiments.sh 1 10            # quick test
SRV_REPEATS=3 ./run_experiments.sh   # send each EXECUTE_AT 3 times (loss scenario)
python3 analyze.py                   # prints the table, writes results/summary.csv
```

Run it as a normal user, not with sudo (it calls sudo itself). Full set takes about 15 to 20 minutes. Seeds are 101 to 105 for every scenario.

## 8. netem commands

Interface: `lo`. Replace `$SEED` with 101..105.

| Scenario | Script call | tc command |
|---|---|---|
| baseline | `sudo ./netem_apply.sh baseline` | (no rule) |
| delay50 | `sudo ./netem_apply.sh delay50 N` | `tc qdisc add dev lo root netem delay 50ms seed $SEED` |
| jitter | `sudo ./netem_apply.sh jitter N` | `tc qdisc add dev lo root netem delay 40ms 20ms seed $SEED` |
| loss | `sudo ./netem_apply.sh loss N` | `tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed $SEED` |

```bash
tc qdisc show dev lo            # show the active rule
sudo ./netem_remove.sh          # remove it (tc qdisc del dev lo root)
sudo tcpdump -i lo -U -n -w FILE.pcap udp port 12000
```

`tc` has no `burst` option, so "loss 5% burst 10%" is done with the Gilbert-Elliott model `loss gemodel 0.53% 10%` (about 5% average loss, mean burst about 10 packets).

Run one scenario by hand:

```bash
sudo ./netem_apply.sh jitter 101
python3 run_baseline.py --label jitter_seed101_run1 --tolerance-ms 25
sudo ./netem_remove.sh
```

The run label must contain the scenario name (`baseline`, `delay50`, `jitter`, `loss`), because `analyze.py` finds the scenario from the folder name.

Windows without WSL2: Clumsy (GUI) is for development only. Graded experiments use `tc netem` on Linux.

## 9. Where the logs go

| Path | Content |
|---|---|
| `results/<time>_<scenario>_seed<N>_run<R>/commands.csv` | One row per command: target, each client's execution time and error, `divergence_ms`, `misses`, `missing`, `within_tolerance`, `flag` |
| `results/<time>_.../packets.csv` | Every server packet (TX/RX); `EVT` rows for `TOLERANCE_EXCEEDED`, `CONFIRM_TIMEOUT` |
| `results/<time>_.../capture.pcap` | Packet capture copy for that run |
| `results/<time>_.../client_N_packets.csv` | Client packets and events (`EXECUTE_AT_CONVERTED`, `EXECUTED`, `DEADLINE_MISS`) |
| `results/<time>_.../client_N_sync.csv` | t1..t4, RTT, offset and filtered offset of every sync round |
| `results/<time>_.../client_N_exec.csv` | One row per EXECUTE_AT: target, offset used, error, status |
| `results/<time>_.../client_N_stdout.txt` | Console output |
| `results/pcaps/<scenario>_seed<N>_run<R>.pcap` | One capture per run (5 per scenario) |
| `results/pcaps/<...>.tcstats.txt` | tc statistics (packets dropped by netem) |
| `results/summary.csv`, `results/summary__repeat3.csv` | Output of `analyze.py` |

Print a readable pcap excerpt (needs tshark):

```bash
python3 pcap_excerpt.py results/pcaps/jitter_seed101_run1.pcap --max 20
python3 pcap_excerpt.py FILE.pcap --types SYNC_REQ,SYNC_RESP --client 1 --md
```

## 10. Metrics

| Metric | Source |
|---|---|
| `execution_divergence_ms` | `commands.csv` (`divergence_ms`); `analyze.py` also rebuilds the TRUE divergence from client logs |
| `calculated_clock_offset` | `client_N_sync.csv` (`offset_us`, `filtered_offset_us`) |
| `deadline_miss_count` | `commands.csv` (`misses`) |
| `rtt_variance` | `client_N_sync.csv` (`rtt_us`), variance per client |

Acceptance rules checked by `analyze.py`: baseline ±5 ms, delay50 ±15 ms, jitter ±25 ms, loss (reported only, no numeric limit).

## 11. Protocol summary

Header (14 bytes, big-endian, `struct "!B B H B B Q"`): version(1) msg_type(1) seq(2) client_id(1) flags(1) timestamp_us(8).
Messages: `JOIN`, `JOIN_ACK`, `SYNC_REQ`, `SYNC_RESP`, `EXECUTE_AT`, `ACTION_CONFIRM`. Max packet size: 64 bytes. Details: `docs/mini-rfc.md`.

Original mechanisms: lowest-RTT rolling offset filter, redundant EXECUTE_AT (same seq, duplicates ignored), adaptive lead time.

## 12. Status and results

- **Milestone 1:** done.
- **Milestone 2:** done (netem scripts, 20 main runs + 5 repeat-3 loss runs, pcaps, `analyze.py`, RFC sections 1 to 8 including NTP/PTP justification).
- **Milestone 3 (planned):** plots, final RFC polish, report, slides, final video.

True execution divergence, 5 runs x 50 commands per scenario (seeds 301–305 for `--repeats 1`; seeds 101–105 for `--repeats 3`):

| Scenario | Min (ms) | Median (ms) | Max (ms) | Missing Confirms | Limit | Result |
|---|---:|---:|---:|---:|---:|---|
| Baseline | 0.035 | 0.546 | 19.682 | 0 | 5 ms | FAIL (1 outlier; 249/250 ≤ 5 ms) |
| Delay 50 ms | 0.122 | 0.793 | 1.874 | 0 | 15 ms | PASS |
| High jitter | 0.603 | 7.175 | 17.404 | 0 | 25 ms | PASS |
| Bursty loss (`--repeats 1`) | 0.027 | 0.426 | 2.997 | 78 | none | INFO |
| Bursty loss (`--repeats 3`) | 0.021 | 0.803 | 2.459 | 72 | none | INFO |

Notes:
- Baseline had 249/250 commands well within 5 ms (median 0.546 ms), with a single OS/WSL2 scheduling stall in `baseline_seed303_run3` (`seq=11`, 19.682 ms).
- Increasing `--repeats` from 1 to 3 in the bursty-loss scenario reduced missing confirmations from 78 to 72 with zero duplicate executions; 0 deadline misses occurred under pure loss without added delay.

## 13. Team

| ID | Name | Role | Files |
|---|---|---|---|
| 24P0200 | Jana Karara | Protocol architect and documentation | protocol.py, proposal, Mini-RFC, README.txt, docs/ |
| 24P0232 | Laila Tarek | UDP server, server logging | server.py, logger.py |
| 24P0296 | Farida Ahmed | Client and clock-sync | client.py, clock_sync.py |
| 24P0125 | Natalie David | Experiments and analysis | run_experiments.sh, run_baseline.py, netem scripts, pcaps, analyze.py |
