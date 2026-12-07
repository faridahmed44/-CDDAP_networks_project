# CDDAP - Coordinated Deadline-Driven Action Protocol
CSE361 Computer Networks Major Task, Fall 2026 | Milestone 1 
 
DEMO VIDEO: https://drive.google.com/file/d/1AmWdi_5vi-NXhythpgGUTIRkeIOF6JsR/view?usp=drive_link
 
## 1. What it does
 
A server tells 4 clients: "do the action at time T". Client clocks differ
from the server's and UDP delays vary, so each client first measures its clock
offset, then converts T to its own clock and acts at that moment.
 
Milestone 1 flow (all over UDP, binary messages):
 
  Client                          Server
    |--- JOIN -------------------->|  register client      (INIT)
    |<-- JOIN_ACK -----------------|
    |--- SYNC_REQ (t1) ----------->|  server notes t2      (DATA)
    |<-- SYNC_RESP (t2, t3) -------|  client notes t4, computes RTT + offset
    |<-- EXECUTE_AT (target) ------|  client converts target to its clock,
    |--- ACTION_CONFIRM ---------->|  waits, acts, reports its execution time
 
RTT    = (t4 - t1) - (t3 - t2)
Offset = ((t2 - t1) + (t3 - t4)) / 2        server time = client time + offset
 
## 2. Files
 
  protocol.py       message types, 14-byte header, pack/unpack (single source of truth)
  clock_sync.py     RTT and offset maths, best (lowest-RTT) sample
  server.py         time authority + coordinator (registers clients, sends EXECUTE_AT)
  client.py         joins, syncs, waits for the target time, sends ACTION_CONFIRM
  logger.py         server packet log (CSV)
  run_baseline.py   one-command baseline test (server + 4 clients)
  test_protocol.py  unit tests for protocol.py
  docs/             proposal.md, mini-rfc.md
  results/          server output of each run (created automatically)
  logs/             client output of each run (created automatically)
 
## 3. Requirements
 
- Python 3.8 or newer (tested on: Python 3.14.3; Windows and Linux)
- No extra packages (standard library only).
 
## 4. Get the code
 
  git clone https://github.com/faridahmed44/-CDDAP_networks_project.git CDDAP_networks_project
  cd CDDAP_networks_project
 
## 5. Run the baseline test (one command)
 
  python run_baseline.py                  # 4 clients, 50 commands (about 40 s)
  python run_baseline.py --commands 10    # quick demo (about 10 s)
  python run_baseline.py --runs 5         # repeat 5 times
  python run_baseline.py --repeats 3 --adaptive  # forward Milestone 2 server flags
 
The script starts the server and 4 clients (each with a different fake clock error:+2300, -1000, 0, +500 ms),
waits for the run to finish, and checks that all clients
execute within +/-5 ms of each other. The last line shows PASS or FAIL(exit code 0 = PASS).
 
## 6. Run the parts by hand
 
  # terminal 1
  python server.py --port 12000 --clients 4
  # terminals 2-5 (ids 1 to 4)
  python client.py --port 12000 --client-id 1
  python client.py --port 12000 --client-id 2
  python client.py --port 12000 --client-id 3
  python client.py --port 12000 --client-id 4
 
## 7. Fake clock offset test
 
Both clocks are the same on one machine, so we fake an error to prove the maths:
 
  python server.py --port 12000 --clients 1 --commands 3
  python client.py --port 12000 --fake-offset-ms 300
 
Expected: the client prints an offset of about -300 ms (its clock is 300 ms ahead,
so the offset is negative).
 
 
## 8. Where the logs go
 
  results/<time>_baseline/commands.csv   one row per command: target, each client's
                                         execution time and error, divergence_ms,
                                         within_tolerance
  results/<time>_baseline/packets.csv    every packet the server sent (TX) or
                                         received (RX), with microsecond timestamp
  logs/baseline/client_N_packets.csv     client packets (SEND / RECV) and events
                                         (EXECUTE_AT_CONVERTED, EXECUTED, DEADLINE_MISS)
  logs/baseline/client_N_sync.csv        t1..t4, RTT and offset of every sync round
  logs/baseline/client_N_stdout.txt      console output of each client
 
## 9. Protocol summary
 
Header (14 bytes, big-endian, struct "!B B H B B Q"):
version(1) msg_type(1) seq(2) client_id(1) flags(1) timestamp_us(8).
Messages: JOIN, JOIN_ACK, SYNC_REQ, SYNC_RESP, EXECUTE_AT, ACTION_CONFIRM.
Max packet size: 64 bytes. Full details: docs/mini-rfc.md.
 
## 10. Status
 
Milestone 1: done on main (join, sync, EXECUTE_AT, ACTION_CONFIRM, logs, baseline script).
Milestone 2 (integration in progress - B/C/D branches not yet merged into main):
  - Protocol & RFC (Member A): updated in docs/mini-rfc.md; run_baseline.py forwards --adaptive/--repeats/--repeat-gap-ms; client.py seen_exec early-arrival bug fixed on main.
  - Server (Member B): --repeats and --adaptive in server.py on main; CONFIRM_TIMEOUT & flag logging unmerged on origin/Server_MemberB.
  - Client (Member C): ClockSync rolling lowest-RTT filter & continuous sync unmerged on origin/memberC_with_join (main still uses Milestone 1 best_sample).
  - Experiments (Member D): netem scripts, run_experiments.sh, analyze.py, pcaps, and summary.csv unmerged on origin/feature/protocol-MemberD.
 
## 12. Team
 
| Member   | Name   | Role |
|----------|--------|------|
| Member A | Jana Karara | Protocol design, message formats, Mini-RFC |
| Member B | Laila Tarek | UDP server, server logging |
| Member C | Farida Ahmed | UDP client, clock synchronization |
| Member D | Natalie David | Repo setup, baseline script, proposal, README, demo video |
 
