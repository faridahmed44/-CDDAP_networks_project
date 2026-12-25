import argparse
import csv
import os
import socket
import statistics
import threading
import time
import protocol as P
from logger import PacketLog

SERVER_ID = 0
LEAD_MIN_MS, LEAD_MAX_MS = 300, 1000


class Server:
    def __init__(self, args, out_dir):
        self.args = args
        self.sock = socket.socket(
            socket.AF_INET, socket.SOCK_DGRAM)  # UDP socket
        self.sock.bind((args.host, args.port))  # ip add and port num
        # Wait for incoming data, but don't wait longer than 0.2 seconds.
        self.sock.settimeout(0.2)
        self.plog = PacketLog(os.path.join(out_dir, "packets.csv"))
        self.out_dir = out_dir
        self.lock = threading.Lock()  # lock for shared resources (clients,confirms)
        # registered client_id -> (ip, port) - this server has dict called clients
        self.clients = {}
        # seq -> {client_id: (status, exec_time_in_server_clock_us)} - Tracks execution confirmation statuses and timestamps sent back by clients for each sequence number.
        self.confirms = {}
        self.stray_confirms = 0
        self.dup_confirms = 0
        self.stop = threading.Event()
        self.started = threading.Event()   # set once the command loop begins

    # ---------- I/O ----------
    # Packs a message object into raw bytes, transmits it via UDP to a client address, and logs the transmission event with an optional rejection/status note.
    def send(self, m, addr, note=""):
        raw = m.pack()  # message to bytes
        self.sock.sendto(raw, addr)  # use UDP to send bytes to dest addr
        self.plog.log("TX", m, addr, len(raw), ts_us=m.timestamp_us, note=note)

    def recv_loop(self):
        while not self.stop.is_set():
            try:
                # Blocks until data arrives from any UDP client, returning the raw byte string and sender address.
                data, addr = self.sock.recvfrom(2048)
                t2 = P.now_us()          # stamp immediately: this is t2 in the sync math
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue                 # Windows: ICMP unreachable after a client died
            except OSError:
                break                    # socket closed
            try:
                m = P.unpack(data)
            except P.ProtocolError as e:
                # Unpacks the raw bytes into a structured Message object using protocol.py, catching and logging ProtocolError exceptions if the packet is malformed.
                print(f"[drop] malformed packet from {addr}: {e}")
                continue
            self.plog.log("RX", m, addr, len(data), ts_us=t2)
            # rutes packets to their handler func based on types of messages
            if m.msg_type == P.JOIN:
                self.on_join(m, addr)
            elif m.msg_type == P.SYNC_REQ:
                self.on_sync_req(m, addr, t2)
            elif m.msg_type == P.ACTION_CONFIRM:
                self.on_confirm(m)

    # ---------- registration ----------
    def on_join(self, m, addr):
        """JOIN -> JOIN_ACK. Rejects reserved id 0, an id already used from another
        address, or a new client that arrives after the run has started. A repeated JOIN from the
        same address is re-ACKed (the earlier JOIN_ACK may have been lost)."""
        # if the same client ID sends JOIN again from the same address, the server doesn’t register it twice and doesn’t reject it. It just sends JOIN_ACK with OK again.
        status, reason = P.STATUS_OK, "accepted"
        with self.lock:  # Locks shared state to check and update client registrations safely.
            known = self.clients.get(m.client_id)
            if m.client_id == SERVER_ID:
                status, reason = P.STATUS_JOIN_REJECTED, "reserved client_id 0"
            elif known is not None and known != addr:  # ID rej if another add is using it
                status, reason = P.STATUS_JOIN_REJECTED, "client_id already in use"
            elif known is None and self.started.is_set():  # rejected if run already started
                status, reason = P.STATUS_JOIN_REJECTED, "run already started"
            # if valid and unregistered , save clients [ip and port] into self.clients
            elif known is None:
                self.clients[m.client_id] = addr
                print(f"[join] client {m.client_id} at {addr} "
                      # log progress tracking
                      f"({len(self.clients)} joined, need {self.args.clients}+)")
        if status != P.STATUS_OK:
            print(
                f"[join] rejected client {m.client_id} from {addr}: {reason}")
        ack = P.Message(P.JOIN_ACK, seq=m.seq, client_id=m.client_id,
                        timestamp_us=P.now_us(), status=status)
        # Creates a response message of type JOIN_ACK. It echoes back the message sequence number (m.seq), the client ID, a fresh timestamp, and the final status.
        # to transmit the acknowledgment back to the client's addr, attaching the rejection reason as a note if things failed, or leaving it blank if everything succeeded.
        self.send(ack, addr, note=reason if status != P.STATUS_OK else "")

    # ---------- time authority ----------
    def on_sync_req(self, m, addr, t2):
        with self.lock:
            # Verifies that the client sending the request is actually registered in self.clients and that their IP/port match what's on file
            registered = self.clients.get(m.client_id) == addr
        if not registered:
            print(
                f"[drop] SYNC_REQ from unregistered client {m.client_id} at {addr}")
            return
        # m.timestamp_us is the client's t1; t3 goes in our header just before sending
        resp = P.Message(P.SYNC_RESP, seq=m.seq, client_id=m.client_id,
                         timestamp_us=P.now_us(),
                         t1_echo_us=m.timestamp_us, t2_us=t2)
        self.send(resp, addr)

    # ---------- verification ----------
    def on_confirm(self, m):
        # ASSUMPTION (agree with client owner): m.timestamp_us is the client's RAW
        # local execution time, and offset_us = server - client, so
        # server-clock time = local + offset.
        # Converts the client's local execution timestamp into the server's clock timeline using their calculated offset.
        exec_server_us = m.timestamp_us + m.offset_us
        with self.lock:
            # seq is for allows the server's on_confirm method to look up self.confirms[seq] and verify that the client is responding to the current command rather than an old one.
            slot = self.confirms.get(m.seq)
            if slot is None:
                self.stray_confirms += 1
            elif m.client_id in slot:
                self.dup_confirms += 1
            else:
                # If the confirmation is valid and hasn't been reported yet, the server logs the client's result (STATUS_OK or STATUS_DEADLINE_MISS) and its normalized execution time into the tracking dictionary for that sequence number.
                # CHANGE (Milestone 3): also keep the offset the client reported
                slot[m.client_id] = (m.status, exec_server_us, m.offset_us)

    # ---------- coordinator ----------
    def wait_for_clients(self):
        print(
            f"waiting for at least {self.args.clients} clients on {self.args.host}:{self.args.port} ...")
        while len(self.clients) < self.args.clients:
            time.sleep(0.1)
        time.sleep(self.args.settle_s)   # let clients finish a few sync rounds
        print("all clients registered, starting")

    def broadcast_execute_at(self, seq, lead_ms, client_ids):
        """Send EXECUTE_AT (target = now + lead_ms) to every registered client.
        Returns the target timestamp in server-clock microseconds."""
        with self.lock:
            # gather addresses in a quick lookup
            addrs = {c: self.clients[c] for c in client_ids}
            # Initializes a blank dictionary inside self.confirms for this specific sequence number (seq),getting the server ready to collect check-ins from clients when they execute the command.
            self.confirms[seq] = {}
        target = P.now_us() + lead_ms * 1000  # synchronized time stamp
        # original mechanism #2: redundant sends
        for rep in range(self.args.repeats):
            for cid, addr in addrs.items():
                m = P.Message(P.EXECUTE_AT, seq=seq, client_id=cid,
                              flags=P.FLAG_REPEAT if rep else 0,
                              timestamp_us=P.now_us(), target_us=target,
                              action=P.ACTION_FIRE, repeat_idx=rep)
                self.send(m, addr)  # transmit packet to client
            # this is to handle same message sent multiple times (if identical sent in burst and if router glitches all three are lost) add tiny pause so packeets are spread out
            if rep < self.args.repeats - 1:
                time.sleep(self.args.repeat_gap_ms / 1000)
        return target

    def run_command(self, idx, seq, lead_ms, client_ids):
        # Dispatches a command and polls the confirmation slots until all client responses are received or the confirmation grace period expires.
        target = self.broadcast_execute_at(seq, lead_ms, client_ids)

        give_up_us = target + self.args.confirm_grace_ms * 1000
        while P.now_us() < give_up_us:
            with self.lock:
                if len(self.confirms[seq]) == len(client_ids):
                    break
            time.sleep(0.005)

        with self.lock:
            got = dict(self.confirms.pop(seq))
        return target, got

    def run(self):
        self.wait_for_clients()
        with self.lock:
            self.started.set()           # no new joins from here on
            client_ids = sorted(self.clients)
        print(f"running with clients {client_ids}")
        fields = (["command_id", "seq", "lead_ms", "target_us"]
                  + [f"c{c}_exec_us" for c in client_ids]
                  + [f"c{c}_err_ms" for c in client_ids]
                  + ["divergence_ms", "misses", "missing", "within_tolerance", "flag"]
                  # >>>>>> CHANGE (Milestone 3): each client's reported offset, at the end >>>>>>
                  + [f"c{c}_offset_us" for c in client_ids])
                  # <<<<<< CHANGE END <<<<<<
        f = open(os.path.join(self.out_dir, "commands.csv"), "w", newline="")
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()

        seq, lead_ms = 1, float(self.args.lead_ms)
        divs, passed = [], 0
        # taba3 milestoen2
        confirmed = {c: 0 for c in client_ids}
        # just this

        for idx in range(self.args.commands):
            lead_ms = max(LEAD_MIN_MS, min(LEAD_MAX_MS, lead_ms))
            target, got = self.run_command(idx, seq, int(lead_ms), client_ids)

            # CHANGE (Milestone 3): confirms are now (status, time, offset) triples
            ok = {c: t for c, (st, t, _off) in got.items() if st == P.STATUS_OK}
            offs = {c: off for c, (_st, _t, off) in got.items()}
            misses = sum(1 for st, _t, _off in got.values()
                         if st == P.STATUS_DEADLINE_MISS)
            missing = [c for c in client_ids if c not in got]
            div = (max(ok.values()) - min(ok.values())) / \
                1000 if len(ok) >= 2 else None
            good = (div is not None and div <= self.args.tolerance_ms
                    and not misses and not missing)

            # milestone 2: flag problems and log them
            flags = []
            if div is not None and div > self.args.tolerance_ms:
                flags.append("TOLERANCE_EXCEEDED")
                self.plog.event("TOLERANCE_EXCEEDED", seq=seq,
                                note=f"divergence {div:.3f} ms > {self.args.tolerance_ms} ms")
            if misses:
                flags.append(f"DEADLINE_MISS:{misses}")
            for c in missing:          # a client that never confirmed: log it and carry on
                self.plog.event("CONFIRM_TIMEOUT", seq=seq, client_id=c,
                                note=f"no ACTION_CONFIRM within {self.args.confirm_grace_ms} ms of the deadline")
            if missing:
                flags.append("NO_CONFIRM:" + ",".join(map(str, missing)))
            for c in got:
                confirmed[c] += 1
            # milestone 2

            row = {"command_id": idx, "seq": seq, "lead_ms": int(lead_ms), "target_us": target,
                   "divergence_ms": "" if div is None else f"{div:.3f}",
                   "misses": misses, "missing": ";".join(map(str, missing)),
                   "within_tolerance": int(good), "flag": ";".join(flags)}
            for c in client_ids:
                row[f"c{c}_exec_us"] = ok.get(c, "")
                row[f"c{c}_err_ms"] = f"{(ok[c] - target) / 1000:.3f}" if c in ok else ""
                row[f"c{c}_offset_us"] = offs.get(c, "")   # CHANGE (Milestone 3)
            w.writerow(row)
            f.flush()

            if div is not None:
                divs.append(div)
            passed += good
            print(f"[cmd {idx:2d}] lead={int(lead_ms)}ms div="
                  f"{'n/a' if div is None else f'{div:.2f}ms'} "
                  f"miss={misses} missing={missing} {'OK' if good else 'FAIL ' + ';'.join(flags)}")

            if self.args.adaptive:   # original mechanism #1: adapt lead time to deadline misses
                lead_ms = lead_ms * \
                    1.25 if (misses or missing) else lead_ms - 10
            seq = P.next_seq(seq)
            time.sleep(self.args.interval_ms / 1000)
        f.close()

        print("\n=== summary ===")
        print(f"commands: {self.args.commands}, within tolerance "
              f"(±{self.args.tolerance_ms} ms): {passed}")
        if divs:
            print(f"divergence ms  min/median/max: {min(divs):.2f} / "
                  f"{statistics.median(divs):.2f} / {max(divs):.2f}")
        print(
            f"stray confirms: {self.stray_confirms}, duplicate confirms: {self.dup_confirms}")

        # mile stone 2 pt2
        for c in client_ids:
            print(
                f"client {c}: replied to {confirmed[c]}/{self.args.commands} commands")
        # milestoen pt 2 end

    def close(self):
        self.stop.set()
        self.sock.close()
        self.plog.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=12000)
    ap.add_argument("--clients", type=int, default=4,
                    help="MINIMUM clients to wait for (more may join before the run starts)")
    ap.add_argument("--commands", type=int, default=50)
    ap.add_argument("--lead-ms", type=int, default=500)
    ap.add_argument("--adaptive", action="store_true",
                    help="adapt lead time to deadline misses")
    ap.add_argument("--repeats", type=int, default=1,
                    help="copies of each EXECUTE_AT (same seq)")
    ap.add_argument("--repeat-gap-ms", type=int, default=5)
    ap.add_argument("--tolerance-ms", type=float, default=5.0)
    ap.add_argument("--confirm-grace-ms", type=int, default=300)
    ap.add_argument("--interval-ms", type=int, default=200)
    ap.add_argument("--settle-s", type=float, default=2.0)
    ap.add_argument("--label", default="run")
    ap.add_argument("--out-root", default="results")
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    if args.out_dir:
        out_dir = args.out_dir
    else:
        out_dir = os.path.join(
            args.out_root,
            time.strftime("%Y%m%d_%H%M%S") + "_" + args.label
        )

    os.makedirs(out_dir, exist_ok=True)

    # >>>>>> CHANGE (Milestone 3): record the exact settings and environment of this run >>>>>>
    import json
    import platform
    import sys
    info = dict(vars(args))
    info.update(out_dir=out_dir, python=sys.version.split()[0],
                platform=platform.platform(),
                started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    with open(os.path.join(out_dir, "run_info.json"), "w") as fh:
        json.dump(info, fh, indent=2)
    # <<<<<< CHANGE END <<<<<<

    srv = Server(args, out_dir)
    t = threading.Thread(target=srv.recv_loop, daemon=True)
    t.start()
    try:
        srv.run()
    # Allows you to safely stop the server at any time by pressing Ctrl + C in your terminal without crashing with an ugly traceback.
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()
    print(f"results in {out_dir}")


if __name__ == "__main__":
    main()