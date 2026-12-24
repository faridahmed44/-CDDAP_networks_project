import csv
import glob
import os
import re
import statistics

import matplotlib
matplotlib.use("Agg")  # draw to files, no window needed (works in WSL)
import matplotlib.pyplot as plt

NAMES = {"baseline": "Baseline", "delay50": "Delay 50 ms",
         "jitter": "Jitter 40±20 ms", "loss": "Bursty loss"}


def sync_files(run):
    """[(client_id, rows)] for one run."""
    out = []
    for path in sorted(glob.glob(os.path.join(run["log_dir"], "client_*_sync.csv"))):
        cid = int(re.search(r"client_(\d+)_sync", path).group(1))
        with open(path, newline="") as f:
            # DEPENDS ON Member C (client.py): sync CSV column names
            out.append((cid, list(csv.DictReader(f))))
    return out


def scenario_name(sc, runs):
    """Random-loss runs share the 'loss' group, so name them by their folder."""
    if sc == "loss" and any("lossrand" in r["log_dir"] for r in runs):
        return "Random loss 5%"
    return NAMES[sc]


def save(fig, out_dir, name):
    path = os.path.join(out_dir, name)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"saved {path}")


def divergence_vs_jitter(groups, out_dir):
    """One point per run. Jitter = std dev of the RTT measured by the clients."""
    fig, ax = plt.subplots(figsize=(8, 5))
    for sc, runs in groups.items():
        xs, ys = [], []
        for run in runs:
            # DEPENDS ON Member C (client.py): rtt_us
            stds = [statistics.stdev(int(r["rtt_us"]) / 1000 for r in rows)
                    for _, rows in sync_files(run) if len(rows) >= 2]
            if stds and run["true_divs"]:
                xs.append(statistics.median(stds))  # median: one bad client can't dominate
                ys.append(statistics.median(run["true_divs"]))
        if xs:
            ax.scatter(xs, ys, s=60, label=scenario_name(sc, runs))
    ax.set(xscale="log", xlabel="Measured jitter: RTT std dev (ms, log scale)",
           ylabel="Median execution divergence per run (ms)",
           title="Execution divergence vs network jitter")
    ax.grid(alpha=0.3)
    ax.legend()
    save(fig, out_dir, "divergence_vs_jitter.png")


def divergence_per_scenario(groups, limits, out_dir):
    scs = [sc for sc, runs in groups.items() if any(r["true_divs"] for r in runs)]
    if not scs:
        return
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.boxplot([[d for r in groups[sc] for d in r["true_divs"]] for sc in scs])
    for i, sc in enumerate(scs, 1):
        if limits[sc] is not None:
            ax.hlines(limits[sc], i - 0.35, i + 0.35, colors="red", linestyles="--")
            ax.text(i, limits[sc], f"limit {limits[sc]:g} ms", ha="center", va="bottom")
    ax.set_xticks(range(1, len(scs) + 1), [scenario_name(s, groups[s]) for s in scs])
    ax.set_yscale("log")
    ax.set(ylabel="Execution divergence (ms, log scale)",
           title="Execution divergence per scenario")
    ax.grid(axis="y", alpha=0.3)
    save(fig, out_dir, "divergence_per_scenario.png")


def misses_per_scenario(groups, out_dir):
    """Deadline misses (late packets) next to missing confirms (mostly lost packets)."""
    scs = [sc for sc, runs in groups.items() if runs]
    fig, ax = plt.subplots(figsize=(8, 5))
    # DEPENDS ON Member B (server.py): 'misses' and 'missing' in commands.csv
    for shift, key, label in ((-0.2, "misses", "Deadline misses"),
                              (0.2, "missing", "Missing confirmations")):
        bars = ax.bar([i + shift for i in range(len(scs))],
                      [sum(r[key] for r in groups[s]) for s in scs], 0.4, label=label)
        ax.bar_label(bars)
    ax.set_xticks(range(len(scs)), [scenario_name(s, groups[s]) for s in scs])
    ax.set(ylabel="Total over all runs", title="Deadline misses and missing confirmations")
    ax.legend()
    save(fig, out_dir, "deadline_misses.png")


def offset_over_time(groups, fake_ms, out_dir):
    """Offset error of the filtered offset, first selected run of each scenario."""
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True)
    for ax, (sc, runs) in zip(axes.flat, groups.items()):
        ax.set_title(scenario_name(sc, runs))
        ax.grid(alpha=0.3)
        if not runs:
            continue
        for cid, rows in sync_files(runs[0]):
            if not rows:
                continue
            # expected offset = -fake error set by run_baseline.py (my script)
            expected = -fake_ms[(cid - 1) % len(fake_ms)] * 1000
            t0 = int(rows[0]["t1_us"])
            # DEPENDS ON Member C (client.py): t1_us, filtered_offset_us
            ax.plot([(int(r["t1_us"]) - t0) / 1e6 for r in rows],
                    [(int(r["filtered_offset_us"]) - expected) / 1000 for r in rows],
                    label=f"client {cid}")
    for ax in axes[:, 0]:
        ax.set_ylabel("Offset error (ms)")
    for ax in axes[1]:
        ax.set_xlabel("Time since first sync (s)")
    if axes[0, 0].lines:
        axes[0, 0].legend()
    fig.suptitle("Filtered clock offset error over time (one run per scenario)")
    save(fig, out_dir, "offset_over_time.png")


def make_all(groups, limits, fake_ms, results_dir):
    out_dir = os.path.join(results_dir, "plots")
    os.makedirs(out_dir, exist_ok=True)
    divergence_vs_jitter(groups, out_dir)
    divergence_per_scenario(groups, limits, out_dir)
    misses_per_scenario(groups, out_dir)
    offset_over_time(groups, fake_ms, out_dir)
