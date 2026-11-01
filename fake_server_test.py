import argparse
import socket
 
from protocol import (JOIN, JOIN_ACK, STATUS_OK, STATUS_JOIN_REJECTED,
                      SYNC_REQ, SYNC_RESP, MSG_NAMES,
                      Message, ProtocolError, now_us, unpack)
 
ap = argparse.ArgumentParser(description="fake server to test client JOIN")
ap.add_argument("--port", type=int, default=12000)
ap.add_argument("--mode", default="accept",
                choices=["accept", "reject", "silent", "drop-first"],
                help="accept: JOIN_ACK ok | reject: JOIN_ACK rejected | "
                     "silent: never answer JOIN | drop-first: ignore the 1st JOIN, answer the 2nd")
args = ap.parse_args()
 
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("127.0.0.1", args.port))
print(f"fake server on 127.0.0.1:{args.port}, mode = {args.mode}")
 
join_count = 0
while True:
    try:
        data, addr = sock.recvfrom(2048)
    except ConnectionResetError:    # Windows: a client closed its port, just keep going
        continue
    try:
        msg = unpack(data)
    except ProtocolError as e:
        print(f"bad packet: {e}")
        continue
    print(f"got {MSG_NAMES[msg.msg_type]} seq {msg.seq} from client {msg.client_id}")
 
    if msg.msg_type == JOIN:
        join_count += 1
        if args.mode == "silent":
            print("  (silent mode: not answering)")
            continue
        if args.mode == "drop-first" and join_count == 1:
            print("  (drop-first mode: ignoring this JOIN)")
            continue
        status = STATUS_JOIN_REJECTED if args.mode == "reject" else STATUS_OK
        reply = Message(JOIN_ACK, seq=msg.seq, client_id=msg.client_id,
                        timestamp_us=now_us(), status=status)
        sock.sendto(reply.pack(), addr)
        print(f"  sent JOIN_ACK status {status}")
 
    elif msg.msg_type == SYNC_REQ:
        # simple reply so the client can finish its sync rounds after joining
        t2 = now_us()
        reply = Message(SYNC_RESP, seq=msg.seq, client_id=msg.client_id,
                        timestamp_us=now_us(), t1_echo_us=msg.timestamp_us, t2_us=t2)
        sock.sendto(reply.pack(), addr)