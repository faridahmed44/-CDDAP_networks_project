# CDDAP - Coordinated Deadline-Driven Action Protocol
CSE361 Computer Networks Major Task, Fall 2026 - Final Release (Milestone 3)

DEMO VIDEO: https://drive.google.com/file/d/1AmWdi_5vi-NXhythpgGUTIRkeIOF6JsR/view?usp=drive_link

## 1. What it does

A server tells 4 clients: "do the action at time T". Client clocks differ
from the server's and UDP delays vary, so each client first measures its clock
offset, then converts T to its own clock and acts at that moment.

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

  protocol.py           message types, 14-byte header, pack/unpack (single source of truth)
  clock_sync.py         RTT and offset maths, rolling window of the best (lowest-RTT) samples
  server.py             time authority + coordinator (EXECUTE_AT, repeats, adaptive lead, confirm timeout)
  client.py             joins, syncs periodically, waits for the target time, sends ACTION_CONFIRM
  logger.py             server packet log (CSV)
  run_baseline.py       one run: server + 4 clients (used by run_experiments.sh too)
  run_experiments.sh    4 scenarios x 5 repeats, with netem and pcaps (Linux / WSL2)
  netem_apply.sh        apply one netem scenario on lo
  netem_remove.sh       remove netem from lo
  netem_commands.txt    list of the exact tc commands used
  analyze.py            summary table (min/median/max) + acceptance check + plot trigger
  plots.py              generates the 4 evaluation plots in results/plots/ (uses matplotlib)
  pcap_excerpt.py       readable excerpt of a pcap (needs tshark)
  test_protocol.py      unit tests for protocol.py
  test_clock_sync.py    unit tests for clock_sync.py
  fake_server_test.py   fake server to test the client JOIN handling
  docs/                 Proposal.md, mini-rfc.md, report_memberA_design_and_limitations.md, Client and Server FSM.jfif
  results/, results_repeat3/
                        per-run server + client logs, capture.pcap, summary.csv, pcaps/, plots/

## 3. Requirements

Baseline, server/client, and unit tests (Windows, Linux or WSL2):
- Python 3.8 or newer (tested on Python 3.12 / 3.14)
- Standard library only for core protocol, server, client, and CSV analysis
- matplotlib for plot generation (pip install -r requirements.txt)

Experiments with netem and pcaps (Linux, or WSL2 on Windows):
- iproute2 (tc), tcpdump, sudo rights
- tshark (optional, only for pcap_excerpt.py)

  sudo apt install iproute2 tcpdump tshark

## 4. Get the code

  git clone https://github.com/faridahmed44/-CDDAP_networks_project.git CDDAP_networks_project
  cd CDDAP_networks_project

On Linux / WSL2, make the shell scripts executable once:

  chmod +x netem_apply.sh netem_remove.sh run_experiments.sh

## 5. Run the baseline test (one command, no netem needed)

  python run_baseline.py                  # 4 clients, 50 commands (about 40 s)
  python run_baseline.py --commands 10    # quick demo (about 10 s)
  python run_baseline.py --runs 5         # repeat 5 times

(On Linux use python3 if python is not found.)

Each client gets a different fake clock error (+2300, -1000, 0, +500 ms).
The last line shows PASS or FAIL (exit code 0 = PASS).

## 6. Run the parts by hand

  # terminal 1
  python server.py --port 12000 --clients 4
  # terminals 2-5 (ids 1 to 4)
  python client.py --port 12000 --client-id 1
  python client.py --port 12000 --client-id 2
  python client.py --port 12000 --client-id 3
  python client.py --port 12000 --client-id 4

Useful server options: --commands N, --lead-ms 500, --repeats K (send each
EXECUTE_AT K times with the same seq), --adaptive (adapt lead time to misses),
--tolerance-ms 5.

Fake clock offset test (expected offset: about -300 ms):

  python server.py --port 12000 --clients 1 --commands 3
  python client.py --port 12000 --fake-offset-ms 300

## 7. Run all experiments (Linux / WSL2)

One command runs 4 scenarios x 5 repeats, 50 commands each. For every run it
applies netem, starts tcpdump, runs run_baseline.py, stops tcpdump, removes netem.

  ./run_experiments.sh 5 50 300                # [repeats] [commands] [base_seed] -> seeds 301..305
  ./run_experiments.sh 1 10                    # quick test (about 4 x 15 s)
  SRV_REPEATS=3 ./run_experiments.sh 5 50 300  # send each EXECUTE_AT 3 times (loss scenario)

Run it as a normal user, not with sudo (it calls sudo itself for tc and tcpdump
and asks for the password once). Full set takes about 15 to 20 minutes.
Passing base seed 300 uses seeds 301 to 305 for every scenario (default base seed is 100).

Then print the table and generate plots:

  python3 analyze.py                   # writes results/summary.csv and results/plots/*.png

## 8. netem command list

Interface: lo. Replace $SEED with 301..305.

  Scenario   Script call                       tc command used
  --------   -------------------------------   ------------------------------------------------
  baseline   sudo ./netem_apply.sh baseline    (no rule)
  delay50    sudo ./netem_apply.sh delay50 N   tc qdisc add dev lo root netem delay 50ms seed $SEED
  jitter     sudo ./netem_apply.sh jitter N    tc qdisc add dev lo root netem delay 40ms 20ms seed $SEED
  loss       sudo ./netem_apply.sh loss N      tc qdisc add dev lo root netem loss gemodel 0.53% 10% seed $SEED

  Show the active rule:   tc qdisc show dev lo
  Remove it:              sudo ./netem_remove.sh      (= tc qdisc del dev lo root)
  Packet capture:         sudo tcpdump -i lo -U -n -w FILE.pcap udp port 12000

Note on "loss 5% burst 10%": tc has no "burst" option. We use the
Gilbert-Elliott model "loss gemodel 0.53% 10%" (average loss about 5%,
mean burst about 10 packets).

Run one scenario by hand (example: jitter, seed 301):

  sudo ./netem_apply.sh jitter 301
  python3 run_baseline.py --label jitter_seed301_run1 --tolerance-ms 25
  sudo ./netem_remove.sh

The run label must contain the scenario name (baseline, delay50, jitter, loss),
because analyze.py finds the scenario from the folder name.

Windows without WSL2: use Clumsy (GUI) for development only. The graded
experiments use tc netem on Linux.

## 9. Where the logs go

  results/<time>_<scenario>_seed<N>_run<R>/commands.csv
        one row per command: target, each client's execution time and error,
        divergence_ms, misses, missing, within_tolerance, flag
  results/<time>_<scenario>_seed<N>_run<R>/packets.csv
        every server packet (TX/RX); EVT rows for TOLERANCE_EXCEEDED, CONFIRM_TIMEOUT
  results/<time>_<scenario>_seed<N>_run<R>/capture.pcap
        packet capture copy for that run
  results/<time>_<scenario>_seed<N>_run<R>/client_N_packets.csv
        client packets (SEND / RECV) and events (EXECUTE_AT_CONVERTED, EXECUTED, DEADLINE_MISS)
  results/<time>_<scenario>_seed<N>_run<R>/client_N_sync.csv
        t1..t4, RTT, offset and filtered offset of every sync round
  results/<time>_<scenario>_seed<N>_run<R>/client_N_exec.csv
        one row per EXECUTE_AT: target, offset used, execution time, error, status
  results/<time>_<scenario>_seed<N>_run<R>/client_N_stdout.txt
        console output of each client
  results/pcaps/<scenario>_seed<N>_run<R>.pcap
        one capture per run (5 per scenario); .tcstats.txt next to it holds
        the tc statistics (packets dropped by netem)
  results/plots/*.png
        evaluation figures generated by plots.py
  results/summary.csv, results_repeat3/summary.csv
        output of analyze.py for --repeats 1 and --repeats 3 (seeds 301-305)

Print a readable pcap excerpt (needs tshark):

  python3 pcap_excerpt.py results/pcaps/jitter_seed301_run1.pcap --max 20
  python3 pcap_excerpt.py FILE.pcap --types SYNC_REQ,SYNC_RESP --client 1 --md

## 10. Metrics

  execution_divergence_ms   commands.csv (divergence_ms); analyze.py also reports the
                            TRUE divergence rebuilt from the client logs
  calculated_clock_offset   client_N_sync.csv (offset_us, filtered_offset_us)
  deadline_miss_count       commands.csv (misses)
  rtt_variance              client_N_sync.csv (rtt_us), variance per client

Acceptance rules checked by analyze.py: baseline +/-5 ms, delay50 +/-15 ms,
jitter +/-25 ms, loss (late packets are reported, no numeric limit).

## 11. Protocol summary

Header (14 bytes, big-endian, struct "!B B H B B Q"):
version(1) msg_type(1) seq(2) client_id(1) flags(1) timestamp_us(8).
Messages: JOIN, JOIN_ACK, SYNC_REQ, SYNC_RESP, EXECUTE_AT, ACTION_CONFIRM.
Max packet size: 64 bytes. Full details: docs/mini-rfc.md.

Original mechanisms: lowest-RTT rolling offset filter, redundant EXECUTE_AT
(same seq, duplicates ignored) + 3-copy ACTION_CONFIRM (CONFIRM_COPIES=3),
adaptive lead time, and 50 ms busy-wait margin (SPIN_MARGIN_US=50_000).

## 12. Status and results

Milestone 1: done.
Milestone 2: done (netem scripts, 20 main runs + repeat-3 loss runs, pcaps, analyze.py, RFC sections 1-10 including NTP/PTP justification).
Milestone 3: done (SPIN_MARGIN_US=50_000 & CONFIRM_COPIES=3 tuning, final seeds 301-305 runs, plots in results/plots/, finalized docs/mini-rfc.md, Member A report sections in docs/report_memberA_design_and_limitations.md).

True execution divergence, 5 runs x 50 commands per scenario (seeds 301-305 for both --repeats 1 in results/summary.csv and --repeats 3 in results_repeat3/summary.csv):

  Scenario                   Min (ms)   Median (ms)   Max (ms)   Missing   Limit    Result
  ------------------------   --------   -----------   --------   -------   ------   ------
  Baseline                     0.017        0.823        2.668         0    5 ms    PASS
  Delay 50 ms                  0.071        0.989        3.168         0   15 ms    PASS
  High jitter                  0.686        7.158       18.423         0   25 ms    PASS
  Bursty loss (--repeats 1)    0.324        1.110        2.810        54    none    INFO
  Bursty loss (--repeats 3)    0.041        0.974        2.501        18    none    INFO

Notes:
- Expanding SPIN_MARGIN_US from 1.5 ms to 50 ms eliminated the Phase 2 OS/WSL2
  sleep-overshoot outlier; all 250 baseline commands now execute within 2.668 ms (PASS).
- Combining --repeats 3 on EXECUTE_AT with CONFIRM_COPIES=3 on ACTION_CONFIRM
  reduced missing confirmations by 66.7% (from 54 to 18) and commands without
  server-reported divergence by 75% (from 12 to 3) on identical seeds 301-305,
  with zero duplicate executions.

## 13. Team

| ID | Name | Role | Files |
|---|---|---|---|
| 24P0200 | Jana Karara | Protocol architect and documentation | protocol.py, proposal, Mini-RFC, final report (design & limitations), README, docs/ |
| 24P0232 | Laila Tarek | UDP server, server logging | server.py, logger.py |
| 24P0296 | Farida Ahmed | Client and clock-sync | client.py, clock_sync.py |
| 24P0125 | Natalie David | Experiments and analysis | run_experiments.sh, run_baseline.py, netem scripts, pcaps, analyze.py, plots.py |
