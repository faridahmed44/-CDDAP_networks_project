"""Baseline (LAN) scenario for CDDAP: no netem, 4 clients, 50 commands.

    python run_baseline.py                       # uses client.py
    python run_baseline.py --commands 10         # quicker run for a demo
    python run_baseline.py --runs 5              # repeat 5 times (spec: at least 5 for reports)

Starts the server and the clients, waits for the server to finish, then checks
the acceptance criterion: all clients execute within +/-5 ms of each other.
Exit code 0 = PASS, 1 = FAIL.
"""
import argparse
import csv
import glob
import os
import statistics
import subprocess
import sys
import time

ap = argparse.ArgumentParser(description="CDDAP baseline scenario")
ap.add_argument("--client", default="client.py", help="client script to run")
ap.add_argument("--server", default="server.py", help="server script to run")
ap.add_argument("--clients", type=int, default=4)
ap.add_argument("--commands", type=int, default=50)
ap.add_argument("--port", type=int, default=12000)
ap.add_argument("--lead-ms", type=int, default=500)
ap.add_argument("--tolerance-ms", type=float, default=5.0)
ap.add_argument("--runs", type=int, default=1, help="repeat the scenario this many times")
ap.add_argument("--label", default="baseline")
args = ap.parse_args()

# Fake clock errors (ms), so the clock-sync maths is really tested on one machine.
FAKE_MS = [2300, -1000, 0, 500, 1700]


def run_once(label):
    """Run one baseline run. Returns (rows of commands.csv, results folder) or None."""
    log_dir = os.path.join("logs", label)
    os.makedirs(log_dir, exist_ok=True)
    procs, files = [], []
    try:
        server = subprocess.Popen([
            sys.executable, args.server, "--port", str(args.port),
            "--clients", str(args.clients), "--commands", str(args.commands),
            "--lead-ms", str(args.lead_ms), "--tolerance-ms", str(args.tolerance_ms),
            "--label", label])
        procs.append(server)
        time.sleep(0.5)                                  # let the server bind first
        listen = args.commands * 1.2 + 8                 # clients must outlast the run
        for i in range(args.clients):
            out = open(os.path.join(log_dir, f"client_{i + 1}_stdout.txt"), "w")
            files.append(out)
            procs.append(subprocess.Popen(
                [sys.executable, args.client, "--port", str(args.port),
                 "--client-id", str(i + 1),
                 "--fake-offset-ms", str(FAKE_MS[i % len(FAKE_MS)]),
                 "--listen", str(listen), "--log-dir", log_dir],
                stdout=out, stderr=subprocess.STDOUT))
        try:
            server.wait(timeout=args.commands * 2 + 30)  # wait for the server to finish
        except subprocess.TimeoutExpired:
            print("server did not finish in time")
            return None
    finally:
        for p in procs:                                  # always clean up child processes
            if p.poll() is None:
                p.terminate()
        for f in files:
            f.close()

    folders = sorted(glob.glob(os.path.join("results", f"*_{label}")))
    if not folders:
        return None
    with open(os.path.join(folders[-1], "commands.csv")) as f:
        return list(csv.DictReader(f)), folders[-1]


all_divs, all_ok = [], True
for n in range(1, args.runs + 1):
    label = args.label if args.runs == 1 else f"{args.label}_run{n}"
    print(f"\n===== baseline run {n}/{args.runs} ({label}) =====")
    res = run_once(label)
    if res is None:
        all_ok = False
        continue
    rows, folder = res
    passed = sum(int(r["within_tolerance"]) for r in rows)
    divs = [float(r["divergence_ms"]) for r in rows if r["divergence_ms"]]
    all_divs += divs
    ok = bool(rows) and passed == len(rows) == args.commands
    all_ok = all_ok and ok
    print(f"run {n}: {passed}/{len(rows)} commands within +/-{args.tolerance_ms} ms"
          f"  -> {'PASS' if ok else 'FAIL'}   (data: {folder})")

print("\n===== BASELINE SUMMARY =====")
if all_divs:
    print(f"execution divergence over {args.runs} run(s), ms:  "
          f"min {min(all_divs):.2f} / median {statistics.median(all_divs):.2f} / "
          f"max {max(all_divs):.2f}")
print(f"acceptance (all clients within +/-{args.tolerance_ms} ms): "
      f"{'PASS' if all_ok else 'FAIL'}")
sys.exit(0 if all_ok else 1)