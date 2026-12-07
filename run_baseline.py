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
ap.add_argument("--adaptive", action="store_true",
                help="forward --adaptive to server.py (adapt lead time to misses)")
ap.add_argument("--repeats", type=int, default=None,
                help="forward --repeats N to server.py (redundant EXECUTE_AT copies)")
ap.add_argument("--repeat-gap-ms", type=int, default=None,
                help="forward --repeat-gap-ms N to server.py")
ap.add_argument("--runs", type=int, default=1,
                help="repeat the scenario this many times")
# give name for the experiment, so that the results can be stored in a folder with this name
ap.add_argument("--label", default="baseline")
# read the arguments from the command line and store them in the args variable
args = ap.parse_args()

# Fake clock errors (ms)
# since all clients are running on the same machine, they will have the same clock.
# To simulate clock errors, we can give each client a different fake clock error.
FAKE_MS = [2300, -1000, 0, 500, 1700]
# the values are repaeated again if there are more than 5 clients


def run_once(label):  # Run one baseline run. Returns (rows of commands.csv, results folder) or None

    # create a folder to store the logs of this run logs/[label]
    log_dir = os.path.join("logs", label)
    # creates the directory if it does not exist, and does nothing if it already exists
    os.makedirs(log_dir, exist_ok=True)
    # procs: list of subprocesses (server and clients), files: stored opened clients log files
    procs, files = [], []
    try:
        # start the server as a subprocess, passing the necessary arguments to it(normally are default ones)
        server_cmd = [
            sys.executable, args.server, "--port", str(args.port),
            "--clients", str(args.clients), "--commands", str(args.commands),
            "--lead-ms", str(args.lead_ms), "--tolerance-ms", str(args.tolerance_ms),
            "--label", label,
        ]
        if args.adaptive:
            server_cmd.append("--adaptive")
        if args.repeats is not None:
            server_cmd.extend(["--repeats", str(args.repeats)])
        if args.repeat_gap_ms is not None:
            server_cmd.extend(["--repeat-gap-ms", str(args.repeat_gap_ms)])
        server = subprocess.Popen(server_cmd)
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

    folders = sorted(glob.glob(os.path.join("results", f"*_{label}")))
    if not folders:
        return None
    # returns all rows of the commands.csv file and the last folder in the results directory for this run
    with open(os.path.join(folders[-1], "commands.csv")) as f:
        return list(csv.DictReader(f)), folders[-1]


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
