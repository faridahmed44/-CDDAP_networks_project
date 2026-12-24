#!/usr/bin/env bash
# Usage: sudo ./netem_apply.sh <baseline|delay50|jitter|loss> [seed]
#netem is a Linux tool that lets you simulate bad network conditions
# Applies one netem scenario on the loopback interface

#these exact tc commands must be copied into RFC section 6

set -euo pipefail
DEV=lo

# Assign the first argument to SCENARIO.
# The `:?` operator enforces a required value: if $1 is unset or empty,
# Bash prints the custom usage message to stderr and exits with an error.
SCENARIO=${1:?usage: sudo ./netem_apply.sh baseline|delay50|jitter|loss [seed]}

# Use the second argument if it is set and non-empty;
# otherwise, default to 1 (via `:-` parameter expansion).
SEED=${2:-1}

#This removes the root traffic-control rule from the interface stored in DEV=lo
#clear any old rule first
# Attempt to clear any existing netem rule before applying a new one:
#   - `2>/dev/null` Don't display error messages.
       #Why is that useful here?
       #If there is no previous netem rule, the deletion command will produce an error.
       #But that's completely normal when starting with a clean interface. We don't want to display that error.
#   - `|| true` forces a zero exit code so `set -e` won't abort the script.
tc qdisc del dev "$DEV" root 2>/dev/null || true

case "$SCENARIO" in
  baseline) ;;  # no impairment
# Network Emulation Rule (`tc qdisc add`): Traffic Control tool + Add a traffic-control rule
#   - `dev "$DEV"` : Targets the selected network interface (lo).
#   - `root`       : Attaches the rule at the root of the queueing hierarchy.
#   - `netem`      : Enables Linux Network Emulator.
#   - `delay 50ms` : Introduces a fixed 50 ms packet latency.
#   - `seed "$SEED"`: Sets the RNG seed for reproducible emulation behavior.
  delay50)  tc qdisc add dev "$DEV" root netem delay 50ms seed "$SEED" ;;
  jitter)   tc qdisc add dev "$DEV" root netem delay 40ms 20ms seed "$SEED" ;;
  # spec says "loss 5% burst 10%"; tc has no "burst", so we use gemodel
  # (about 5% average loss, mean burst length 10 packets). Note this in the RFC.
  loss)     tc qdisc add dev "$DEV" root netem loss gemodel 0.53% 10% seed "$SEED" ;;
  # plain random loss, no burst (asked for by Member B)
  lossrand) tc qdisc add dev "$DEV" root netem loss 5% seed "$SEED" ;;
  *) echo "unknown scenario: $SCENARIO" >&2; exit 1 ;;
esac

#Prints the scenario and seed you selected
echo "scenario=$SCENARIO seed=$SEED"
#Displays the network rule currently applied to the interface
tc qdisc show dev "$DEV"
