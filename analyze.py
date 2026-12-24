"""CDDAP analysis summary table + acceptance check per scenario.

    python analyze.py                    # reads results/ and logs/, prints the table

Reads, for every run folder results/<time>_<label>/:
  commands.csv                 -> execution_divergence_ms, deadline_miss_count   
  logs/<label>/client_N_sync.csv -> calculated_clock_offset, rtt_variance       
  logs/<label>/client_N_packets.csv -> TRUE execution time (EXECUTED rows)       
"""
import argparse
import csv
import glob
import os
import re
import statistics

# (scenario, keywords found in the run label, acceptance limit in ms or None)
# Limits come from the project description.
# Bursty loss has no numeric limit: its rule is "late packets are identified and dropped", so we only report misses.
SCENARIOS = [
    ("baseline", ("baseline",), 5.0),
    ("delay50", ("delay50", "delay_50", "symmetric"), 15.0),
    ("jitter", ("jitter", "delay40", "delay_40"), 25.0),
    ("loss", ("loss", "burst", "gemodel"), None),
]

# Copy of FAKE_MS in run_baseline.py (client i uses FAKE_MS[(i-1) % 5]).
# Expected offset = -fake, so we can report the offset error. Keep in sync!
FAKE_MS = [2300, -1000, 0, 500, 1700]


# This function determines which scenario an experiment belongs to
# ben3rfha men esm el folder, el esm da byeb2a 3ala shakel YYYYMMDD_HHMMSS_<label>
def scenario_of(folder):
    name = os.path.basename(folder).lower()
    for sc, keys, _ in SCENARIOS:
        if any(k in name for k in keys):
            return sc
    return None


# This function removes: 20261201_120000_ / And returns:delay50
# Because your client logs are stored using the experiment label: logs/delay50/
def label_of(folder):
    # results folder is "<YYYYMMDD>_<HHMMSS>_<label>"
    return re.sub(r"^\d{8}_\d{6}_", "", os.path.basename(folder))


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


# Its job is to collect all the information belonging to ONE experiment run.
def load_run(folder, logs_root):

    rows = read_csv(os.path.join(folder, "commands.csv"))
    run = {"cmds": len(rows),  # Number of commands
           "divs": [],  # Divergence reported by the server
           "true_divs": [],  # Reconstructed actual execution divergence
           "no_div": 0,  # Commands with fewer than two clients executing
           "misses": 0,  # Total deadline misses
           "missing": 0,  # Total missing client confirmations
           "rtt_var": [],  # RTT variance
           "off_err": []  # Clock offset estimation error
           }
    real_exec = {}   # seq -> {client_id: real execution time us}

    # It goes through every command in commands.csv.
    # For each command, it collects:
    # - Execution divergence.
    # - Number of deadline misses.
    # - Number of missing clients.
    for r in rows:
        if r["divergence_ms"]:
            run["divs"].append(float(r["divergence_ms"]))
        else:
            run["no_div"] += 1  # fewer than 2 clients executed
        run["misses"] += int(r["misses"] or 0)
        run["missing"] += len([x for x in r["missing"].split(";") if x])

    # log_dir = os.path.join(logs_root, label_of(folder))
    if glob.glob(os.path.join(folder, "client_*_sync.csv")):
        log_dir = folder
    else:
        log_dir = os.path.join(logs_root, label_of(folder))

    run["log_dir"] = log_dir  # used by plots.py
    # TRUE divergence. DEPENDS ON Member C: client_N_packets.csv must keep INFO/EXECUTED rows
    # (column local_time_us = raw local execution time incl. the fake offset).
    for path in sorted(glob.glob(os.path.join(log_dir, "client_*_packets.csv"))):
        cid = int(re.search(r"client_(\d+)_packets", path).group(1))

        # remove the fake offset from the local execution time to get the real execution time.
        fake_us = FAKE_MS[(cid - 1) % len(FAKE_MS)] * 1000
        for r in read_csv(path):
            if r["msg_type"] == "EXECUTED":
                real_exec.setdefault(int(r["seq"]), {})[cid] = int(
                    r["local_time_us"]) - fake_us
    # actual divergence for each command.Formula:
    # Divergence = Latest_Execution - Earliest_Execution
    for times in real_exec.values():
        if len(times) >= 2:
            run["true_divs"].append(
                (max(times.values()) - min(times.values())) / 1000)

    # Cross-check / fallback: the same real time, rebuilt from commands.csv alone.
    # DEPENDS ON Member B (server.py): c<N>_exec_us (server clock) and c<N>_offset_us.
    # DEPENDS ON Member C (client.py): offset_us and timestamp_us sent in ACTION_CONFIRM.
    # Only CONFIRMED executions are here, so under loss the client logs are more complete.
    cmd_divs, gap = [], None
    for r in rows:
        times = {}
        for key, value in r.items():
            m = re.fullmatch(r"c(\d+)_offset_us", key)
            if not m or not value or not r.get(f"c{m[1]}_exec_us"):
                continue
            cid = int(m[1])
            times[cid] = (int(r[f"c{cid}_exec_us"]) - int(value)
                          - FAKE_MS[(cid - 1) % len(FAKE_MS)] * 1000)
            logged = real_exec.get(int(r["seq"]), {}).get(cid)
            if logged is not None:
                gap = max(gap or 0, abs(logged - times[cid]))
        if len(times) >= 2:
            cmd_divs.append((max(times.values()) - min(times.values())) / 1000)
    if not real_exec:
        run["true_divs"] = cmd_divs
    if gap:
        print(f"WARNING {folder}: client logs and commands.csv differ by up to {gap} us")

    # calculates RTT variance
    for path in sorted(glob.glob(os.path.join(log_dir, "client_*_sync.csv"))):
        cid = int(re.search(r"client_(\d+)_sync", path).group(1))

        sync = read_csv(path)
        rtts = [int(s["rtt_us"]) / 1000 for s in sync]
        if len(rtts) >= 2:
            run["rtt_var"].append(statistics.variance(rtts))

        expected_us = -FAKE_MS[(cid - 1) % len(FAKE_MS)] * 1000
        # offset of the best (lowest-RTT) sample, as client.py uses it
        if sync:
            # finds the synchronization sample with the lowest RTT.
            # Because lower RTT samples are generally more trustworthy for clock offset estimation.
            best = min(sync, key=lambda s: int(s["rtt_us"]))
            run["off_err"].append(
                abs(int(best["offset_us"]) - expected_us) / 1000)
    return run


def mmm(values):
    """min / median / max, or None when there is no data."""
    return (min(values), statistics.median(values), max(values)) if values else None


def fmt(t, digits=3):
    return "n/a" if t is None else " / ".join(f"{v:.{digits}f}" for v in t)


def main():
    ap = argparse.ArgumentParser(description="CDDAP summary table")
    ap.add_argument("--results", default="results")
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--commands", type=int, default=50,
                    help="only use runs with exactly this many commands (drops old short tests)")
    ap.add_argument("--last", type=int, default=5,
                    help="use only the newest N runs per scenario (spec: 5 repeats)")
    args = ap.parse_args()

    groups = {sc: [] for sc, _, _ in SCENARIOS}

    # searches for every commands.csv inside the results folder.
    # For every experiment:
    # 1. Identifies its scenario.
    # 2. Loads its CSV files using load_run().
    # 3. Checks whether it has exactly 50 commands.
    # 4. Adds it to the corresponding scenario group.
    for folder in sorted(glob.glob(os.path.join(args.results, "*", "commands.csv"))):
        folder = os.path.dirname(folder)
        sc = scenario_of(folder)
        if sc is None:
            print(f"[skip] cannot tell the scenario of {folder}")
            continue

        run = load_run(folder, args.logs)
        if run["cmds"] != args.commands:
            print(
                f"[skip] {folder}: {run['cmds']} commands, expected {args.commands}")
            continue
        groups[sc].append(run)

    # Keeps only the newest five runs per scenario
    for sc in groups:
        groups[sc] = groups[sc][-args.last:]

    out_rows, all_ok = [], True
    print(f"\n{'scenario':9s} {'runs':>4s} {'cmds':>5s}  {'reported div ms (min/med/max)':30s} "
          f"{'TRUE div ms (min/med/max)':30s} {'misses/run':12s} {'rtt var ms^2':26s} {'offset err ms':24s} rule")

    for sc, _, limit in SCENARIOS:
        runs = groups[sc]
        if not runs:
            print(f"{sc:9s} {0:4d}  no data")
            all_ok = False
            continue
        divs = [d for r in runs for d in r["divs"]]
        tdivs = [d for r in runs for d in r["true_divs"]]
        check = tdivs or divs               # fall back if client logs are missing
        miss = [r["misses"] for r in runs]
        rtt = [v for r in runs for v in r["rtt_var"]]
        off = [v for r in runs for v in r["off_err"]]
        cmds = sum(r["cmds"] for r in runs)
        no_div = sum(r["no_div"] for r in runs)
        missing = sum(r["missing"] for r in runs)

        if limit is None:
            verdict = f"INFO (missing confirms: {missing}, late drops: {sum(miss)})"
        else:
            # There must be divergence measurements : bool(check) is True
            # The maximum divergence must be less than or equal to the limit : max(check) <= limit
            # Every command must have at least two executing clients : no_div == 0
            # No client confirmations should be missing : missing == 0
            reasons = []
            if not check:
                reasons.append("no data")
            elif max(check) > limit:
                reasons.append(f"max {max(check):.1f} ms > {limit:g}")
            if no_div:
                reasons.append(f"{no_div} cmds with <2 executions")
            if missing:
                reasons.append(f"{missing} missing confirms")
            ok = not reasons
            all_ok = all_ok and ok
            verdict = f"{'PASS' if ok else 'FAIL'} ({'; '.join(reasons) or f'<= {limit:g} ms'})"

        print(f"{sc:9s} {len(runs):4d} {cmds:5d}  {fmt(mmm(divs)):30s} "
              f"{fmt(mmm(tdivs)):30s} {fmt(mmm(miss), 0):12s} {fmt(mmm(rtt), 4):26s} {fmt(mmm(off)):24s} {verdict}")
        out_rows.append({"scenario": sc, "runs": len(runs), "commands": cmds,
                         "div_min": min(divs, default=""), "div_median": statistics.median(divs) if divs else "",
                         "div_max": max(divs, default=""),
                         "true_div_min": min(tdivs, default=""),
                         "true_div_median": statistics.median(tdivs) if tdivs else "",
                         "true_div_max": max(tdivs, default=""), "misses_total": sum(miss),
                         "missing_total": missing, "commands_without_divergence": no_div,
                         "rtt_var_median": statistics.median(rtt) if rtt else "",
                         "offset_err_max_ms": max(off, default=""), "rule": verdict})

    out_path = os.path.join(args.results, "summary.csv")

    if out_rows:
        with open(out_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
            w.writeheader()
            w.writerows(out_rows)
        print(f"\nsaved {out_path}")
    try:
        import plots
    except ImportError as e:
        print(f"plots skipped: {e}  (pip install matplotlib)")
    else:
        limits = {sc: limit for sc, _, limit in SCENARIOS}
        plots.make_all(groups, limits, FAKE_MS, args.results)

    print("overall:", "PASS" if all_ok else "FAIL / incomplete")
    raise SystemExit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
