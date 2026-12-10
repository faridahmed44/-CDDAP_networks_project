"""Fresh-clone check (Member D, Milestone 2 Task 8 and Task 14).

Clones the repo into a temporary folder, then checks that a stranger could run it:
  1. required files exist (case-sensitive, as on Linux)
  2. unit tests pass
  3. a short baseline run passes (10 commands)
  4. no hard-coded personal paths, no mixed tabs/spaces in .py files
  5. README.txt contains the demo video link

    python fresh_clone_check.py
    python fresh_clone_check.py --url <git url> --commands 10

Run it on ANOTHER machine (or a teammate runs it): that is the real fresh-clone test.
The netem experiments are not run here (they need Linux + sudo); see README section 8.

DEPENDS ON: everyone has pushed and merged to the branch that gets cloned
(A: docs/mini-rfc.md, B: server.py, logger.py, C: client.py, clock_sync.py).
If a file below is missing, ask its owner to push it.
Standard library only. Needs git on the PATH.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

DEFAULT_URL = "https://github.com/faridahmed44/-CDDAP_networks_project.git"

REQUIRED = [
    "README.txt", "requirements.txt", ".gitignore",
    "protocol.py", "clock_sync.py", "server.py", "client.py", "logger.py",  # A, C, B, C, B
    "run_baseline.py", "run_experiments.sh", "netem_apply.sh", "netem_remove.sh",  # D
    "analyze.py", "pcap_excerpt.py", "test_protocol.py", "test_clock_sync.py",
    "docs/Proposal.md", "docs/mini-rfc.md",  # D, A
]
BAD_PATHS = re.compile(r"[A-Za-z]:\\Users|/home/[a-z]|/mnt/c/|/Users/[A-Za-z]")


def run(cmd, cwd, timeout=300):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def check_tabs_spaces(root):
    bad = []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py") or name == os.path.basename(__file__):
            continue
        tabs = spaces = False
        with open(os.path.join(root, name), encoding="utf-8", errors="replace") as f:
            for line in f:
                tabs |= line.startswith("\t")
                spaces |= line.startswith("    ")
        if tabs and spaces:
            bad.append(name)
    return bad


def check_paths(root):
    bad = []
    for name in sorted(os.listdir(root)):
        if name.endswith((".py", ".sh")) and name != os.path.basename(__file__):
            with open(os.path.join(root, name), encoding="utf-8", errors="replace") as f:
                if BAD_PATHS.search(f.read()):
                    bad.append(name)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--commands", type=int, default=10)
    a = ap.parse_args()

    results = []   # (name, ok, detail)
    with tempfile.TemporaryDirectory() as tmp:
        r = run(["git", "clone", "--depth", "1", a.url, "repo"], tmp)
        results.append(("git clone", r.returncode == 0, r.stderr.strip()[-200:]))
        root = os.path.join(tmp, "repo")
        if r.returncode == 0:
            missing = [f for f in REQUIRED if not os.path.isfile(os.path.join(root, f))]
            results.append(("required files", not missing, "missing: " + ", ".join(missing)))

            r = run([sys.executable, "-m", "unittest", "test_protocol", "test_clock_sync"], root)
            results.append(("unit tests", r.returncode == 0, r.stderr.strip()[-300:]))

            r = run([sys.executable, "run_baseline.py", "--commands", str(a.commands)], root,
                    timeout=a.commands * 4 + 120)
            last = (r.stdout.strip().splitlines() or [""])[-1]
            results.append((f"baseline ({a.commands} commands)", r.returncode == 0, last))

            bad = check_tabs_spaces(root)
            results.append(("no mixed tabs/spaces", not bad, ", ".join(bad)))
            bad = check_paths(root)
            results.append(("no hard-coded paths", not bad, ", ".join(bad)))

            with open(os.path.join(root, "README.txt"), encoding="utf-8", errors="replace") as f:
                text = f.read()
            results.append(("README has video link", "drive.google.com" in text or "youtu" in text, ""))

    print()
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok or not detail else f"  -> {detail}"))
    ok_all = all(ok for _, ok, _ in results)
    print("\nOVERALL:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
