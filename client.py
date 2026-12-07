import argparse # reads options men el command line (for now)
import csv #(write log files)
import os
import socket#UDP networking
import statistics
import time # for waiting and setting up timestamps


import clock_sync as cs

# >>>>>> CHANGE 1 START: import also ACTION_CONFIRM, FLAG_LATE, STATUS_DEADLINE_MISS >>>>>>
from protocol import (ACTION_CONFIRM, EXECUTE_AT, FLAG_LATE, JOIN, JOIN_ACK,
                      MAX_PACKET, MSG_NAMES, STATUS_DEADLINE_MISS, STATUS_OK,
                      SYNC_REQ, SYNC_RESP,
                      Message, ProtocolError, next_seq, now_us, unpack)
# <<<<<< CHANGE 1 END <<<<<<



#! writing in log the packets sent and received, and the sync samples
class CsvLog:
    def __init__(self, path, header):
        self.file = open(path, "w", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(header)
        self.path = path

    def row(self, *values):
        self.writer.writerow(values)
        self.file.flush()

    def close(self):
        self.file.close()


class Client:
    def __init__(self, args):
        #! constructor 
        self.server = (socket.gethostbyname(args.host), args.port) #server ip and port
        
        self.client_id = args.client_id 
        self.timeout = args.timeout

        self.fake_offset_us = int(args.fake_offset_ms * 1000) #fake clock error in microseconds, to test the maths on one machine

        self.seq = 0
        self.samples = []          # completed SyncSample objects
        self.seen_exec = set()     # EXECUTE_AT seq numbers already handled

        #IPv4 and UDP socket for sending and receiving packets
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        os.makedirs(args.log_dir, exist_ok=True)
        base = os.path.join(args.log_dir, f"client_{self.client_id}")

        #write in log the packets sent and received, and the sync samples
        self.packet_log = CsvLog(base + "_packets.csv",
                                 ["local_time_us", "direction", "msg_type", "seq",
                                  "client_id", "peer", "detail"])
        self.sync_log = CsvLog(base + "_sync.csv",
                               ["round", "t1_us", "t2_us", "t3_us", "t4_us",
                                "rtt_us", "offset_us"])

    
    def clock(self):
        return now_us() + self.fake_offset_us #(fake now for testing)

    #sending and receiving
    def send(self, msg):
        self.sock.sendto(msg.pack(), self.server)

        self.packet_log.row(self.clock(), "SEND", MSG_NAMES[msg.msg_type], msg.seq,
                            msg.client_id, f"{self.server[0]}:{self.server[1]}", "")

    def recv(self, deadline): #! waits for one valid packet from the server 
                              #! or givesup  at the deadline
        while True:
            remaining = deadline - time.monotonic() #! men el wa2t el hastanah fadel ad eh
            if remaining <= 0:
                return None
            self.sock.settimeout(remaining)

            try:
                data, addr = self.sock.recvfrom(2048)
            except socket.timeout:
                return None
            except ConnectionResetError:
                # reports "port unreachable" this way when the server is not running
                print("  (no server listening yet, waiting...)")
                time.sleep(0.2)
                continue
            t_recv = self.clock()

            if addr != self.server:      # ignore packets that are not from our server
                continue
            try:
                msg = unpack(data)
            except ProtocolError as e:
                self.packet_log.row(t_recv, "RECV", "BAD_PACKET", "", "", addr[0], str(e))
                print(f"  dropped bad packet: {e}")
                continue
            self.packet_log.row(t_recv, "RECV", MSG_NAMES[msg.msg_type], msg.seq,
                                msg.client_id, f"{addr[0]}:{addr[1]}", "")
            return msg, t_recv

    # JOIN----> register with the server before syncing ma3ah                                                                                                                                                                                 
    def join(self, tries=3):#! true if acceted ad false if rejected, None if no reply
        #! 3 join attempts before failure
       
        for attempt in range(1, tries + 1):
            self.send(Message(JOIN, seq=self.seq, client_id=self.client_id,
                              timestamp_us=self.clock()))
            deadline = time.monotonic() + self.timeout

            while True:
                got = self.recv(deadline)
                if got is None:
                    print(f"  join attempt {attempt}/{tries}: no reply")
                    break
                msg, _ = got
                if msg.msg_type == JOIN_ACK and msg.client_id == self.client_id:
                    return msg.status == STATUS_OK
                print(f"  ignored unexpected {MSG_NAMES[msg.msg_type]} seq {msg.seq}")


        return None

    #one sync exchange
    def sync_once(self, round_no):

        self.seq = next_seq(self.seq)
        t1 = self.clock()
        self.send(Message(SYNC_REQ, seq=self.seq, client_id=self.client_id, timestamp_us=t1))
        deadline = time.monotonic() + self.timeout


        while True:
            got = self.recv(deadline)
            if got is None:
                return None
            msg, t4 = got

            if (msg.msg_type == SYNC_RESP and msg.seq == self.seq
                    and msg.client_id == self.client_id and msg.t1_echo_us == t1):
                sample = cs.SyncSample(t1=t1, t2=msg.t2_us, t3=msg.timestamp_us, t4=t4)
                self.samples.append(sample)
                self.sync_log.row(round_no, sample.t1, sample.t2, sample.t3, sample.t4,
                                  sample.rtt_us, sample.offset_us)
                return sample

            
            if msg.msg_type == EXECUTE_AT:
                self.handle_execute_at(msg, t4)
            else:
                print(f"  ignored unexpected {MSG_NAMES[msg.msg_type]} seq {msg.seq}")


    #EXECUTE_AT: convert the master clock target time to local clock and log it
    def handle_execute_at(self, msg, t_recv):

        if msg.seq in self.seen_exec:
            print(f"  duplicate EXECUTE_AT seq {msg.seq} ignored")
            return

        best = cs.best_sample(self.samples)
        if best is None:
            # not marked as seen, so a repeated copy can still be used later
            print(f"  EXECUTE_AT seq {msg.seq}: cannot convert, no sync sample yet")
            return

        self.seen_exec.add(msg.seq)
        local_target = cs.server_to_local(msg.target_us, best.offset_us)
        remaining_ms = (local_target - t_recv) / 1000


           #change 3
        # note = ("target already passed (4YL FYH F MILESTONE 2)"
        #         if remaining_ms <= 0 else "Milestone 2 wait until then")
        
        # detail = (f"target_server_us={msg.target_us} target_local_us={local_target} "
        #           f"remaining_ms={remaining_ms:.3f}")
        
        # self.packet_log.row(t_recv, "INFO", "EXECUTE_AT_CONVERTED", msg.seq,
        #                     self.client_id, "", detail)
        
        # print(f"  EXECUTE_AT seq {msg.seq}: server target {msg.target_us} us -> "
        #       f"my clock {local_target} us, {remaining_ms:.1f} ms from now ({note})")


        # >>>>>> CHANGE 2 START: wait for the target, execute, send ACTION_CONFIRM >>>>>>
        # (in handle_execute_at, DELETE the old lines from "note = (" down to the
        #  final print(...) of this method, and paste everything up to CHANGE 2 END)
        detail = (f"target_server_us={msg.target_us} target_local_us={local_target} "
                  f"remaining_ms={remaining_ms:.3f}")
        self.packet_log.row(t_recv, "INFO", "EXECUTE_AT_CONVERTED", msg.seq,
                            self.client_id, "", detail)
 
        if remaining_ms <= 0:
            # deadline already passed: drop it, log the miss, tell the server
            self.packet_log.row(t_recv, "INFO", "DEADLINE_MISS", msg.seq,
                                self.client_id, "", detail)
            print(f"  EXECUTE_AT seq {msg.seq}: DEADLINE MISS ({remaining_ms:.1f} ms), dropped")
            self.send(Message(ACTION_CONFIRM, seq=msg.seq, client_id=self.client_id,
                              flags=FLAG_LATE, timestamp_us=self.clock(),
                              status=STATUS_DEADLINE_MISS, offset_us=best.offset_us))
            return
 
        # wait until our offset-adjusted clock reaches the target (sleep, then spin)
        while True:
            gap_us = local_target - self.clock()
            if gap_us <= 0:
                break
            if gap_us > 2000:
                time.sleep((gap_us - 1500) / 1e6)
 
        t_exec = self.clock()   # the "action": record the raw local execution time
        self.packet_log.row(t_exec, "INFO", "EXECUTED", msg.seq, self.client_id, "",
                            f"target_local_us={local_target} error_us={t_exec - local_target}")
        self.send(Message(ACTION_CONFIRM, seq=msg.seq, client_id=self.client_id,
                          timestamp_us=t_exec, status=STATUS_OK, offset_us=best.offset_us))
        print(f"  EXECUTE_AT seq {msg.seq}: executed {(t_exec - local_target) / 1000:+.3f} ms from target")
        # <<<<<< CHANGE 2 END <<<<<< 

    def close(self):
        self.sock.close()
        self.packet_log.close()
        self.sync_log.close()


def ms(us):
    return f"{us / 1000:.3f} ms"


def main():


    ap = argparse.ArgumentParser(description="milestone 1")

    ap.add_argument("--host", default="127.0.0.1", help="server address")
    ap.add_argument("--port", type=int, default=12000)
    ap.add_argument("--client-id", type=int, default=1, help="1 to 255")
    ap.add_argument("--rounds", type=int, default=5, help="number of sync exchanges")
    ap.add_argument("--interval", type=float, default=0.2, help="seconds between syncs")
    ap.add_argument("--timeout", type=float, default=1.0, help="seconds to wait for each reply")
    ap.add_argument("--fake-offset-ms", type=float, default=0.0,
                    help="pretend this client's clock is this many ms ahead (negative = behind)")
    ap.add_argument("--listen", type=float, default=5.0,
                    help="seconds to keep listening for EXECUTE_AT after syncing")
    ap.add_argument("--log-dir", default="logs")



    args = ap.parse_args()
    if not 1 <= args.client_id <= 255:
        ap.error("--client-id must be between 1 and 255")


    c = Client(args)
    print(f"[client {c.client_id}] server {args.host}:{args.port}, fake clock error "
          f"{args.fake_offset_ms:+.1f} ms")
    lost = 0
    
    try:
        # register with the server first
        ok = c.join()
        if ok is None:
            print("No JOIN_ACK. Is the server running (python stub_server.py)?")
            return 1
        if not ok:
            print(f"JOIN rejected (client id {c.client_id} in use or session full)")
            return 1
        print(f"[client {c.client_id}] joined")

        for r in range(1, args.rounds + 1):
            s = c.sync_once(r)
            if s is None:
                lost += 1
                print(f"sync {r}/{args.rounds}: no reply within {args.timeout}s (lost)")
            else:
                print(f"sync {r}/{args.rounds}: RTT {ms(s.rtt_us)}, offset {ms(s.offset_us)}")
            time.sleep(args.interval)

        if not c.samples:
            print("\nNo replies at all. Is the server running (python stub_server.py)?")
            return 1

        best = cs.best_sample(c.samples)
        offsets = [s.offset_us for s in c.samples]
        print(f"\nSummary: {len(c.samples)} ok, {lost} lost")
        print(f"  best sample (lowest RTT {ms(best.rtt_us)}): offset {ms(best.offset_us)}")
        print(f"  offsets: mean {ms(cs.mean_offset(c.samples))}, "
              f"min {ms(min(offsets))}, median {ms(int(statistics.median(offsets)))}, "
              f"max {ms(max(offsets))}")
        print(f"  (offset = server clock - my clock, so server time = my time + offset)")

        print(f"\nListening {args.listen}s for EXECUTE_AT ...")
        end = time.monotonic() + args.listen
        while True:
            got = c.recv(end)
            if got is None:
                break
            msg, t_recv = got
            if msg.msg_type == EXECUTE_AT:
                c.handle_execute_at(msg, t_recv)
        print(f"\nLogs written to {c.packet_log.path} and {c.sync_log.path}")
        return 0
    except KeyboardInterrupt:
        print("\nstopped")
        return 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())