#pcap_excerpt.py analyzes actual network communication
#That PCAP contains the UDP packets exchanged between the server and clients

import argparse  # Reads options that you type in the terminal
import subprocess
import sys

#he packets are transmitted as bytes, not as readable strings.
#protocol.py knows how to interpret those bytes.
import protocol as P

SERVER_PORT = 12000


#This function reads a PCAP and converts its packets into decoded CDDAP messages
def read_packets(pcap):
    # cmd -> creates a command that Python will execute
    cmd = ["tshark", "-r", pcap, "-Y", f"udp.port == {SERVER_PORT}", "-T", "fields",
           "-e", "frame.time_epoch", "-e", "udp.srcport",
           "-e", "udp.dstport", "-e", "udp.payload"]

    # executes the command we prepared
    out = subprocess.run(cmd, capture_output=True,
                         text=True, check=True).stdout

    pkts = [] #store the decoded packets here
    for line in out.splitlines():
        # parts have the timestamp, source port, destination port, and the payload in hex of each packet
        # parts[0]  # Timestamp "ts"
        # parts[1]  # Source port "sport"
        # parts[2]  # Destination port "dport"
        # parts[3]  # UDP payload "hexdata"
        parts = line.split("\t")
        if len(parts) < 4 or not parts[3]:
            continue
        ts, sport, dport, hexdata = parts[0], int(parts[1]), int(parts[2]), parts[3]
        try:
            # m is the decoded CDDAP packet, unpacked from the hex payload
            # The result m contains decoded information:
            # - msg_type (join, sync_req, sync_resp, execute_at, action_confirm)
            # - client_id (1, 2, 3, etc.)
            # - seq
            # - timestamp_us
            # - Other fields depending on the message type
            m = P.unpack(bytes.fromhex(hexdata.replace(":", "")))
        except (P.ProtocolError, ValueError):
            continue  # not a CDDAP packet
        pkts.append((float(ts), "C->S" if dport == SERVER_PORT else "S->C", m))
    return pkts


def detail(m):
    t = P.MSG_NAMES[m.msg_type]
    if t == "SYNC_REQ":
        #synchronization request contains the client's initial timestamp (t_1)
        return f"t1={m.timestamp_us}"
    if t == "SYNC_RESP":
        #client use it for
        # Estimate clock offset using the four timestamps:
        # offset = ((t2 - t1) + (t3 - t4)) / 2 
        # Where (t_4) is the client's response-receive timestamp
        return f"t1_echo={m.t1_echo_us} t2={m.t2_us} t3={m.timestamp_us}"
    if t == "EXECUTE_AT":
        # Its details include:
        # - target: the scheduled execution timestamp
        # - repeat_idx: identifies the transmission copy
        # - flags: contains protocol flags
        return f"target={m.target_us} repeat_idx={m.repeat_idx} flags={m.flags}"
    if t == "ACTION_CONFIRM":
        # The message contains:
        # - status: execution status.
        # - exec: actual execution timestamp.
        # - offset: the reported clock offset.
        return f"status={m.status} exec={m.timestamp_us} offset={m.offset_us}"
    #If the message is JOIN_ACK, it displays the status
    return f"status={m.status}" if t == "JOIN_ACK" else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcap")
    ap.add_argument("--types", default="",
                    help="comma list, e.g. SYNC_REQ,SYNC_RESP,EXECUTE_AT")
    ap.add_argument("--client", type=int, default=0,
                    help="only this client_id (0 = all)")
    # By default, it displays a maximum of 20 packets
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--md", action="store_true", help="markdown table output")
    a = ap.parse_args()

    # Preparing the message-type filter
    want = {t for t in a.types.split(",") if t}

    # First: Read the packets
    # Second: Filter by message type
    # Third: Filter by client ID
    # Finally: Limit the number of packets to display
    pkts = []

    # 1. Reads and decodes the packets
    # 2. Filters them by message type and client ID
    # 3. Keeps only the first requested number of matching packets
    for p in read_packets(a.pcap):
        msg = p[2]
        if want and P.MSG_NAMES[msg.msg_type] not in want:
            continue
        if a.client and msg.client_id != a.client:
            continue
        pkts.append(p)

    pkts = pkts[:a.max]
    if not pkts:
        sys.exit("no CDDAP packets found (check the file, tshark and the filters)")

    #This saves the timestamp of the first selected packet
    t0 = pkts[0][0]
    head = ["t (ms)", "dir", "type", "client", "seq", "details"]
    rows = [[f"{(ts - t0) * 1000:.3f}", 
             d, 
             P.MSG_NAMES[m.msg_type], 
             str(m.client_id),
             str(m.seq), 
             detail(m)] 
             for ts, d, m in pkts]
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
