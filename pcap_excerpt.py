"""Print a readable CDDAP excerpt from a pcap (for the RFC worked trace and the demo video).

    python3 pcap_excerpt.py results/pcaps/jitter_seed101_run1.pcap
    python3 pcap_excerpt.py FILE.pcap --types SYNC_REQ,SYNC_RESP --client 1 --max 10
    python3 pcap_excerpt.py FILE.pcap --md        # markdown table, paste into the RFC

Needs tshark (installed with Wireshark: sudo apt install tshark).
DEPENDS ON Member A: uses protocol.py (unpack, MSG_NAMES) so decoding always matches the header.
"""
import argparse
import subprocess
import sys

import protocol as P

SERVER_PORT = 12000


def read_packets(pcap):
    cmd = ["tshark", "-r", pcap, "-Y", f"udp.port == {SERVER_PORT}", "-T", "fields",
           "-e", "frame.time_epoch", "-e", "udp.srcport", "-e", "udp.dstport", "-e", "data.data"]
    out = subprocess.run(cmd, capture_output=True,
                         text=True, check=True).stdout
    pkts = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 4 or not parts[3]:
            continue
        ts, sport, dport, hexdata = parts[0], int(
            parts[1]), int(parts[2]), parts[3]
        try:
            m = P.unpack(bytes.fromhex(hexdata.replace(":", "")))
        except (P.ProtocolError, ValueError):
            continue                      # not a CDDAP packet
        pkts.append((float(ts), "C->S" if dport == SERVER_PORT else "S->C", m))
    return pkts


def detail(m):
    t = P.MSG_NAMES[m.msg_type]
    if t == "SYNC_REQ":
        return f"t1={m.timestamp_us}"
    if t == "SYNC_RESP":
        return f"t1_echo={m.t1_echo_us} t2={m.t2_us} t3={m.timestamp_us}"
    if t == "EXECUTE_AT":
        return f"target={m.target_us} repeat_idx={m.repeat_idx} flags={m.flags}"
    if t == "ACTION_CONFIRM":
        return f"status={m.status} exec={m.timestamp_us} offset={m.offset_us}"
    return f"status={m.status}" if t == "JOIN_ACK" else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcap")
    ap.add_argument("--types", default="",
                    help="comma list, e.g. SYNC_REQ,SYNC_RESP,EXECUTE_AT")
    ap.add_argument("--client", type=int, default=0,
                    help="only this client_id (0 = all)")
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--md", action="store_true", help="markdown table output")
    a = ap.parse_args()

    want = {t for t in a.types.split(",") if t}
    pkts = [p for p in read_packets(a.pcap)
            if (not want or P.MSG_NAMES[p[2].msg_type] in want)
            and (not a.client or p[2].client_id == a.client)][:a.max]
    if not pkts:
        sys.exit("no CDDAP packets found (check the file, tshark and the filters)")

    t0 = pkts[0][0]
    head = ["t (ms)", "dir", "type", "client", "seq", "details"]
    rows = [[f"{(ts - t0) * 1000:.3f}", d, P.MSG_NAMES[m.msg_type], str(m.client_id),
             str(m.seq), detail(m)] for ts, d, m in pkts]
    if a.md:
        print("| " + " | ".join(head) + " |")
        print("|" + "---|" * len(head))
        for r in rows:
            print("| " + " | ".join(r) + " |")
    else:
        for r in [head] + rows:
            print(f"{r[0]:>10} {r[1]:5} {r[2]:15} {r[3]:>6} {r[4]:>5}  {r[5]}")


if __name__ == "__main__":
    main()
