#!/usr/bin/env bash
# Usage: ./run_experiments.sh [repeats] [commands] [base_seed]

# the file that connects almost everything
# run_baseline.py as running one experiment
# run_experiments.sh as managing the entire experiment campaign

# Run as a normal user, NOT with sudo (sudo is used only for tc and tcpdump).
# For each scenario: apply netem -> start tcpdump -> run_baseline.py -> stop tcpdump -> remove netem.
# Results go to results/<timestamp>_<scenario>_seed<N>_run<R>/
# Pcaps go to results/pcaps/<scenario>_seed<N>_run<R>.pcap (one per run,
# so 5 repeats = 5 pcaps per scenario; the spec needs at least 2).


set -uo pipefail
cd "$(dirname "$0")"

#script's input arguments
#Default values
REPEATS=${1:-5}
COMMANDS=${2:-50}
BASE_SEED=${3:-100}
# Store the base Python execution command in a variable
# to avoid repeatedly writing `python3 run_baseline.py`.
PY=python3

PORT=12000 #must match run_baseline.py --port (default 12000)
PCAP_DIR=results/pcaps
mkdir -p "$PCAP_DIR"

#acceptance limits in ms (loss has no limit in the spec; so we use 15)
# Access an associative array value using `"${TOL[$sc]}"`.
# For example, if `sc=delay50`, `"${TOL[$sc]}"` evaluates to `15`.
declare -A TOL=( [baseline]=5 [delay50]=15 [jitter]=25 [loss]=15 )
SCENARIOS=(baseline delay50 jitter loss )

TCPDUMP_PID=""

# Capturing packets with tcpdump
start_capture() {  
  # -i lo	Capture traffic on loopback.
  # -U	Write packets immediately.
  # -n	Don't resolve addresses into names.
  # -Z	Change the capture process's user after initialization.
  # -w	Save packets into a PCAP file.
  # The filter: "udp port $PORT"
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
  #if there is a tcpdump process ID stop it
  if [ -n "$TCPDUMP_PID" ]; then
    sleep 1                                  #let the last packets arrive
    #sends an interrupt signal (SIGINT) to the capture process
    sudo kill -INT "$TCPDUMP_PID" 2>/dev/null || true
    #It prevents a failed kill command from causing the script to fail
    wait "$TCPDUMP_PID" 2>/dev/null || true
    #Clear the variable because the capture has stopped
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

#Running all experiments
for sc in "${SCENARIOS[@]}"; do
  for n in $(seq 1 "$REPEATS"); do
    
    # Generate a distinct, reproducible seed per run inside the outer loop so every
    # scenario receives the exact same sequence of seeds (keeping assignments consistent):
    # - Baseline : 101–105
    # - Delay50  : 101–105
    # - Jitter   : 101–105
    # - Loss     : 101–105
    seed=$((BASE_SEED + n))

    label="${sc}_seed${seed}_run${n}"
    pcap="$PCAP_DIR/${label}.pcap"
    echo
    echo "########## $label ##########"

    #Applying the network condition
    sudo ./netem_apply.sh "$sc" "$seed"
    
    # Capturing packets with tcpdump
    start_capture "$pcap"

    # Running the actual experiment
    #example: --label "delay50_seed101_run1"
    #example: --commands 50
    #example: --tolerance-ms 25
    $PY run_baseline.py --label "$label" --commands "$COMMANDS" \
    --tolerance-ms "${TOL[$sc]}" --repeats "${SRV_REPEATS:-1}"
    rc=$?

    #Python experiment finishes, stop tcpdump
    stop_capture

    # Find the experiment folder ex: results/20261225_120000_delay50_seed101_run1/
    run_dir=$(find results -maxdepth 1 -type d -name "*_${label}" \
        -printf '%T@ %p\n' | sort -nr | head -n 1 | cut -d' ' -f2-)

    #Check whether the folder exists
    if [ -n "$run_dir" ]; then
        # Save network statistics BEFORE removing the network condition
        #The file contains statistics about the network emulation, 
        # such as packet and byte counts, and available drop/overlimit counters
        #we want evidence that the network condition was actually applied and information about how traffic was handled
        sudo tc -s qdisc show dev lo > "$PCAP_DIR/${label}.tcstats.txt"

        #Copy experiment evidence into the result folder
        #each experiment folder contains its own evidence
        cp "$pcap" "$run_dir/capture.pcap"
        cp "$PCAP_DIR/${label}.tcstats.txt" "$run_dir/tcstats.txt" 2>/dev/null || true

        echo "Complete experiment evidence saved in: $run_dir"
    else
        echo "WARNING: Could not find result folder for $label"
    fi

    # Display the experiment's result
    echo "[$label] run_baseline exit code: $rc (0 = PASS, 1 = FAIL)"
    echo "[$label] pcap: $pcap ($(stat -c %s "$pcap" 2>/dev/null || echo 0) bytes)"

    # Remove the network condition
    # sudo tc -s qdisc show dev lo > "$PCAP_DIR/${label}.tcstats.txt"
    sudo ./netem_remove.sh >/dev/null
  done
done

#prints a message telling you that the script has finished
echo
echo "All runs finished. Data is in results/ (pcaps in $PCAP_DIR) and logs/"


#This is the file that connects your netem files with the Python program