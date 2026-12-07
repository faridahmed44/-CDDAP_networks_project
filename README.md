# CDDAP: Coordinated Deadline-Driven Action Protocol

## 1. What it does

A server tells 4 clients: "everyone do the action at time T". Client clocks differ from the server's and UDP delays vary, so each client first measures its clock offset, then converts T to its own clock and acts at that moment.

Milestone 1 flow (all over UDP, binary messages):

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
| `clock_sync.py` | RTT and offset maths, best (lowest-RTT) sample |
| `server.py` | Time authority and coordinator (registers clients, sends EXECUTE_AT) |
| `client.py` | Joins, syncs, waits for the target time, sends ACTION_CONFIRM |
| `logger.py` | Server packet log (CSV) |
| `run_baseline.py` | One-command baseline test (server + 4 clients) |
| `test_protocol.py` | Unit tests for `protocol.py` |
| `docs/` | `proposal.md`, `mini-rfc.md` |
| `results/` | Server output of each run (created automatically) |
| `logs/` | Client output of each run (created automatically) |

## 3. Requirements

- Python 3.8 or newer (tested on:Python 3.14.3; Windows and Linux)
- No extra packages (standard library only).

## 4. Get the code

```bash
git clone https://github.com/faridahmed44/-CDDAP_networks_project.git CDDAP_networks_project
cd CDDAP_networks_project
```

## 5. Run the baseline test (one command)

```bash
python run_baseline.py                  # 4 clients, 50 commands (about 40 s)
python run_baseline.py --commands 10    # quick demo (about 10 s)
python run_baseline.py --runs 5         # repeat 5 times
python run_baseline.py --repeats 3 --adaptive  # forward Milestone 2 server flags
```

The script starts the server and 4 clients (each with a different fake clock error: +2300, -1000, 0, +500 ms), waits for the run to finish, and checks that all clients execute within ±5 ms of each other. The last line shows `PASS` or `FAIL` (exit code 0 = PASS).

## 6. Run the parts by hand

```bash
# terminal 1
python server.py --port 12000 --clients 4

# terminals 2-5 (ids 1 to 4)
python client.py --port 12000 --client-id 1
python client.py --port 12000 --client-id 2
python client.py --port 12000 --client-id 3
python client.py --port 12000 --client-id 4
```
## 7. Fake clock offset test

Both clocks are the same on one machine, so we fake an error to prove the maths:

```bash
python server.py --port 12000 --clients 1 --commands 3
python client.py --port 12000 --fake-offset-ms 300
```

Expected: the client prints an offset of about **-300 ms** (its clock is 300 ms ahead, so the offset is negative).

## 8. Where the logs go

| Path | Content |
|---|---|
| `results/<time>_baseline/commands.csv` | One row per command: target, each client's execution time and error, `divergence_ms`, `within_tolerance` |
| `results/<time>_baseline/packets.csv` | Every packet the server sent (TX) or received (RX), with microsecond timestamp |
| `logs/baseline/client_N_packets.csv` | Client packets (SEND / RECV) and events (`EXECUTE_AT_CONVERTED`, `EXECUTED`, `DEADLINE_MISS`) |
| `logs/baseline/client_N_sync.csv` | t1 to t4, RTT and offset of every sync round |
| `logs/baseline/client_N_stdout.txt` | Console output of each client |

## 9. Protocol summary

**Header** (14 bytes, big-endian, `struct "!B B H B B Q"`):

| Field | Size |
|---|---:|
| version | 1 byte |
| msg_type | 1 byte |
| seq | 2 bytes |
| client_id | 1 byte |
| flags | 1 byte |
| timestamp_us | 8 bytes |

Messages: `JOIN`, `JOIN_ACK`, `SYNC_REQ`, `SYNC_RESP`, `EXECUTE_AT`, `ACTION_CONFIRM`. Max packet size: 64 bytes. Full details: `docs/mini-rfc.md`.

## 10. Status

- **Milestone 1:** done on `main` (`JOIN`, `JOIN_ACK`, `SYNC_REQ`/`SYNC_RESP`, `EXECUTE_AT`, `ACTION_CONFIRM`, logs, baseline script).
- **Milestone 2 (integration in progress — not yet merged into `main`):**
  - **Protocol & Mini-RFC (Member A):** updated in `docs/mini-rfc.md` (`JOIN`/`JOIN_ACK`, procedures, FSMs, reliability/timers, `netem` experiment plan, worked trace, NTP/PTP comparison, and limitations); `run_baseline.py` now forwards `--adaptive`, `--repeats`, and `--repeat-gap-ms`; `client.py` `seen_exec` early-arrival bug fixed on `main`.
  - **Server (Member B):** `--repeats` and `--adaptive` are in `server.py` on `main`; `CONFIRM_TIMEOUT` event & `flag` column logging remain unmerged on `origin/Server_MemberB`.
  - **Client (Member C):** `ClockSync` rolling-average lowest-RTT filter & continuous background sync remain unmerged on `origin/memberC_with_join` (`main` still uses Milestone 1 `best_sample`).
  - **Experiments (Member D):** `netem_apply.sh`, `netem_remove.sh`, `run_experiments.sh`, `analyze.py`, pcaps, and `summary.csv` remain unmerged on `origin/feature/protocol-MemberD`.

## 11. Team

| Member | Name | Role |
|---|---|---|
| Member A | Jana Karara | Protocol design, message formats, Mini-RFC |
| Member B | Laila Tarek | UDP server, server logging |
| Member C | Farida Ahmed | UDP client, clock synchronization |
| Member D | Natalie David | Repo setup, baseline script, proposal, README, demo video |
