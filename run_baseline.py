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
from datetime import datetime

# arguments used to control how i want the scenario to run, like how many clients, commands,......
ap = argparse.ArgumentParser(description="CDDAP baseline scenario")
ap.add_argument("--client", default="client.py", help="client script to run")
ap.add_argument("--server", default="server.py", help="server script to run")
ap.add_argument("--clients", type=int, default=4)
ap.add_argument("--commands", type=int, default=50)
ap.add_argument("--port", type=int, default=12000)
# command lead time(ms) so clients can prepare for the command
ap.add_argument("--lead-ms", type=int, default=500)
# max divergence allowed between clients for a command to be considered "within tolerance"
ap.add_argument("--tolerance-ms", type=float, default=5.0)
ap.add_argument("--runs", type=int, default=1,
                help="repeat the scenario this many times")
# give name for the experiment, so that the results can be stored in a folder with this name
ap.add_argument("--label", default="baseline")
ap.add_argument("--repeats", type=int, default=1,
                help="copies of each EXECUTE_AT (same seq), Member B's mechanism")
ap.add_argument("--confirm-grace-ms", type=int, default=500,
                help="confirmation grace period in ms passed to server.py")
# read the arguments from the command line and store them in the args variable
args = ap.parse_args()

# Fake clock errors (ms)
# since all clients are running on the same machine, they will have the same clock.
# To simulate clock errors, we can give each client a different fake clock error.
FAKE_MS = [2300, -1000, 0, 500, 1700]
# the values are repaeated again if there are more than 5 clients


def run_once(label):  # Run one baseline run. Returns (rows of commands.csv, results folder) or None

    # Create a unique folder for this experiment
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run_dir = os.path.join("results", f"{timestamp}_{label}")
    # creates the directory if it does not exist, and does nothing if it already exists
    os.makedirs(run_dir, exist_ok=False)

    # All client and server logs will use this folder
    log_dir = run_dir

    os.makedirs(log_dir, exist_ok=True)
    # procs: list of subprocesses (server and clients), files: stored opened clients log files
    procs, files = [], []
    try:
        # start the server as a subprocess, passing the necessary arguments to it(normally are default ones)
        server = subprocess.Popen([
            sys.executable, args.server, "--port", str(args.port),
            "--clients", str(args.clients), "--commands", str(args.commands),
            "--lead-ms", str(args.lead_ms), "--repeats", str(
                args.repeats), "--tolerance-ms", str(args.tolerance_ms),"--confirm-grace-ms", str(args.confirm_grace_ms),
            "--label", label, "--out-dir", run_dir])
        # add the server to list procs
        procs.append(server)
        # server need time to start python,create UDP socket, bind to port, and listen for clients
        time.sleep(0.5)
        # calculate the time the clients must listen for the EXCUTE_AT command from the server
        listen = args.commands * 1.2 + 8
        for i in range(args.clients):  # starting the clients
            # open a log file for the client to store its console output ex:client_1_stdout.txt, client_2_stdout.txt, etc
            out = open(os.path.join(
                log_dir, f"client_{i + 1}_stdout.txt"), "w")
            files.append(out)  # add the client log file to the list of files
            procs.append(subprocess.Popen(  # open a subprocess for the client, passing the necessary arguments to it(normally are default ones) an adding it to list of procs
                [sys.executable, args.client, "--port", str(args.port),
                 "--client-id", str(i + 1),
                 "--fake-offset-ms", str(FAKE_MS[i % len(FAKE_MS)]),
                 "--listen", str(listen), "--log-dir", log_dir],
                stdout=out, stderr=subprocess.STDOUT))
        try:
            # wait() method waits for the server process to complete, runner waits for max of (commands * 2 + 30) seconds
            server.wait(timeout=args.commands * 2 + 30)
        except subprocess.TimeoutExpired:  # if server does not finish in time print a message and return None
            print("server did not finish in time")
            return None
    finally:
        for p in procs:
            if p.poll() is None:  # check if the process is still running, if so terminate it
                p.terminate()
        for f in files:  # closing all log files
            f.close()

    commands_file = os.path.join(run_dir, "commands.csv")

    if not os.path.exists(commands_file):
        print(f"ERROR: commands.csv was not created in {run_dir}")
        return None

    with open(commands_file) as f:
        return list(csv.DictReader(f)), run_dir


# all_divs: list of all divergences from all runs, all_ok: boolean indicating if all runs passed the acceptance criterion
all_divs, all_ok = [], True
for n in range(1, args.runs + 1):
    # giving each run a different label
    label = args.label if args.runs == 1 else f"{args.label}_run{n}"
    print(f"\n===== baseline run {n}/{args.runs} ({label}) =====")

    # CALLING run_once() function to run the baseline scenario once and get the results
    res = run_once(label)
    if res is None:
        all_ok = False
        continue
    rows, folder = res  # extracting csv results
    # cal how many commands passed the tolerance check
    passed = sum(int(r["within_tolerance"]) for r in rows)
    # list containing the no empty divergence values for each command
    divs = [float(r["divergence_ms"]) for r in rows if r["divergence_ms"]]
    all_divs += divs
    # determining if the run is passed or failed
    ok = bool(rows) and passed == len(rows) == args.commands
    all_ok = all_ok and ok
    print(f"run {n}: {passed}/{len(rows)} commands within +/-{args.tolerance_ms} ms"  # printing the result of each run
          f"  -> {'PASS' if ok else 'FAIL'}   (data: {folder})")

print("\n===== BASELINE SUMMARY =====")
if all_divs:
    print(f"execution divergence over {args.runs} run(s), ms:  "
          f"min {min(all_divs):.2f} / median {statistics.median(all_divs):.2f} / "
          f"max {max(all_divs):.2f}")
print(f"acceptance (all clients within +/-{args.tolerance_ms} ms): "
      f"{'PASS' if all_ok else 'FAIL'}")
sys.exit(0 if all_ok else 1)
