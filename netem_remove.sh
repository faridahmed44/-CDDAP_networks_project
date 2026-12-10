#!/usr/bin/env bash
# Usage: sudo ./netem_remove.sh
tc qdisc del dev lo root 2>/dev/null || true
tc qdisc show dev lo

# Example Usage:
#   1. Apply artificial network delay:
#        sudo ./netem_apply.sh delay50 123
#      (Your network now has artificial delay active.)
#
#   2. Remove the emulation rules and restore normal traffic:
#        sudo ./netem_remove.sh

#Purpose: Remove all artificial network conditions from the loopback interface
