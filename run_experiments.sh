#!/usr/bin/env bash
# Usage: ./run_experiments.sh [repeats] [commands] [base_seed]
# Run as a normal user, NOT with sudo (sudo is used only for tc and tcpdump).
# For each scenario: apply netem -> start tcpdump -> run_baseline.py -> stop tcpdump -> remove netem.
# Results go to results/<timestamp>_<scenario>_seed<N>_run<R>/
# Pcaps go to results/pcaps/<scenario>_seed<N>_run<R>.pcap (one per run,
# so 5 repeats = 5 pcaps per scenario; the spec needs at least 2).
#
# DEPENDS ON C: the jitter limit (+/-25 ms) needs C's rolling-average offset.
# DEPENDS ON B: the loss scenario needs B's EXECUTE_AT repeats.
#   run_baseline.py does not pass --repeats to server.py yet.
#   Until then, loss runs may FAIL. That is expected.
# DEPENDS ON A (Task 7): A needs one pcap excerpt from results/pcaps/ for the
#   RFC worked trace. Tell A which file to use.
set -uo pipefail
cd "$(dirname "$0")"

#Default values
REPEATS=${1:-5}
COMMANDS=${2:-50}
BASE_SEED=${3:-100}
# Store the base Python execution command in a variable
# to avoid repeatedly writing `python3 run_baseline.py`.
PY=python3

PORT=12000                      #must match run_baseline.py --port (default 12000)
PCAP_DIR=results/pcaps
mkdir -p "$PCAP_DIR"

#acceptance limits in ms (loss has no limit in the spec; we use 15)
# Access an associative array value using `"${TOL[$sc]}"`.
# For example, if `sc=delay50`, `"${TOL[$sc]}"` evaluates to `15`.
declare -A TOL=( [baseline]=5 [delay50]=15 [jitter]=25 [loss]=15 )
SCENARIOS=(baseline delay50 jitter loss)

TCPDUMP_PID=""

start_capture() {   # $1 = pcap file
  # -U: write each packet immediately, so nothing is lost when we stop.
  # -Z: file owner is you, not root (otherwise you cannot open it later).
  sudo tcpdump -i lo -U -n -Z "$(id -un)" -w "$1" "udp port $PORT" \
      2> "$1.log" &
  TCPDUMP_PID=$!
  # wait (max ~5 s) until tcpdump says it is listening, so the first packets are not missed
  for _ in $(seq 1 50); do
    grep -q "listening on" "$1.log" 2>/dev/null && return 0
    sleep 0.1
  done
  echo "WARNING: tcpdump did not start; check $1.log" >&2
}

stop_capture() {
  if [ -n "$TCPDUMP_PID" ]; then
    sleep 1                                   # let the last packets arrive
    sudo kill -INT "$TCPDUMP_PID" 2>/dev/null || true
    wait "$TCPDUMP_PID" 2>/dev/null || true
    TCPDUMP_PID=""
  fi
}

# Ensure cleanup on script exit: automatically runs `sudo ./netem_remove.sh`
# to remove active network emulation rules whenever the experiment finishes.
cleanup() {
    stop_capture
    sudo ./netem_remove.sh >/dev/null 2>&1
}

trap cleanup EXIT

sudo -v   #ask for the password once

for sc in "${SCENARIOS[@]}"; do
  for n in $(seq 1 "$REPEATS"); do
    
     # Generate a distinct, reproducible seed per run inside the outer loop so every
    # scenario receives the exact same sequence of seeds (keeping assignments consistent):
    #   - Baseline : 101–105
    #   - Delay50  : 101–105
    #   - Jitter   : 101–105
    #   - Loss     : 101–105
    seed=$((BASE_SEED + n))

    label="${sc}_seed${seed}_run${n}"
    pcap="$PCAP_DIR/${label}.pcap"
    echo
    echo "########## $label ##########"

    #Applying the network condition
    sudo ./netem_apply.sh "$sc" "$seed"

    start_capture "$pcap"

    #example: --label "delay50_seed101_run1"
    #example: --commands 50
    #example: --tolerance-ms 25
    $PY run_baseline.py --label "$label" --commands "$COMMANDS" \
    --tolerance-ms "${TOL[$sc]}" --repeats "${SRV_REPEATS:-1}"
    rc=$?

    stop_capture

    # Find the exact result folder created by this experiment
    run_dir=$(find results -maxdepth 1 -type d -name "*_${label}" \
        -printf '%T@ %p\n' | sort -nr | head -n 1 | cut -d' ' -f2-)

    if [ -n "$run_dir" ]; then
        cp "$pcap" "$run_dir/capture.pcap"
        cp "$PCAP_DIR/${label}.tcstats.txt" "$run_dir/tcstats.txt" 2>/dev/null || true
        echo "Complete experiment evidence saved in: $run_dir"
    else
        echo "WARNING: Could not find result folder for $label"
    fi

    #displays the experiment's exit code
    echo "[$label] run_baseline exit code: $rc (0 = PASS, 1 = FAIL)"
    echo "[$label] pcap: $pcap ($(stat -c %s "$pcap" 2>/dev/null || echo 0) bytes)"
    #Removing the network condition
    sudo tc -s qdisc show dev lo > "$PCAP_DIR/${label}.tcstats.txt"
    sudo ./netem_remove.sh >/dev/null
  done
done

#prints a message telling you that the script has finished
echo
echo "All runs finished. Data is in results/ (pcaps in $PCAP_DIR) and logs/"


#This is the file that connects your netem files with the Python program