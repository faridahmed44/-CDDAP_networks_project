import argparse # reads options men el command line (for now)
import csv #(write log files)
import os
import socket#UDP networking
import threading
import time # for waiting and setting up timestamps


import clock_sync as cs

from protocol import (ACTION_CONFIRM, EXECUTE_AT, FLAG_LATE, JOIN, JOIN_ACK,
                      MSG_NAMES, STATUS_DEADLINE_MISS, STATUS_OK,
                      SYNC_REQ, SYNC_RESP,
                      Message, ProtocolError, next_seq, now_us, unpack)


SPIN_MARGIN_US = 50_000     # sleep until this long before the target, then busy-wait
CONFIRM_COPIES = 3          # ACTION_CONFIRM is sent this many times (same seq)
CONFIRM_GAP_S = 0.005

#! writing in log the packets sent and received, and the sync samples

"""Opens the file for writing (newline="" prevents blank lines on Windows),
 creates a CSV writer, writes the column names,
 remembers the path, and creates a lock."""

class CsvLog:
    def __init__(self, path, header):
        self.file = open(path, "w", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(header)
        self.path = path
        self.lock = threading.Lock()   # execute threads write too

    def row(self, *values): #* *values accepts any number of arguments as a tuple
        with self.lock:
            self.writer.writerow(values)
            self.file.flush()

    def close(self):
        self.file.close()


class Client:
    def __init__(self, args):
        #! constructor 
        self.args = args
        self.server = (socket.gethostbyname(args.host), args.port) #server ip and port
        
        self.client_id = args.client_id 
        self.timeout = args.timeout

        self.fake_offset_us = int(args.fake_offset_ms * 1000) #fake clock error in microseconds, to test the maths on one machine

        self.seq = 0
        self.sync = cs.ClockSync(window=args.window)  # rolling average of the sync samples
        self.pending = None        # (seq, t1) of the SYNC_REQ we are waiting an answer for
        self.round = 0             # number of completed sync rounds
        self.sync_lost = 0
        self.seen_exec = set()     # EXECUTE_AT seq numbers already handled
        self.workers = []          # one thread per EXECUTE_AT (they wait for the target time)
        self.executed = 0
        self.misses = 0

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
                                "rtt_us", "offset_us", "filtered_offset_us"])
        # one row per EXECUTE_AT (executed or deadline miss)
        self.exec_log = CsvLog(base + "_exec.csv",
                               ["seq", "target_server_us", "offset_used_us",
                                "target_local_us", "recv_local_us",
                                "exec_local_us", "error_us", "status"])

    
    def clock(self):
        return now_us() + self.fake_offset_us #(fake now for testing)

    #*sending and receiving
    """msg.pack() turns the Message into bytes, and sendto(bytes, address) sends one UDP datagram.
       Then logs a "SEND" row: local time, 
       direction, message name,
       seq, client id, destination ip:port, empty detail."""

    
    def send(self, msg):
        self.sock.sendto(msg.pack(), self.server)

        self.packet_log.row(self.clock(), "SEND", MSG_NAMES[msg.msg_type], msg.seq,
                            msg.client_id, f"{self.server[0]}:{self.server[1]}", "")


    def send_confirm(self, **fields):
        """Send the same ACTION_CONFIRM several times; the server keeps the first."""
        msg = Message(ACTION_CONFIRM, client_id=self.client_id, **fields)
        for copy in range(CONFIRM_COPIES):
            if copy:
                time.sleep(CONFIRM_GAP_S)
            self.send(msg)

    """Waits for one valid packet or gives up at deadline (a time.monotonic() value)"""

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

    #? JOIN----> register with the server before syncing ma3ah                                                                                                                                                                                 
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

    
    #* sync is now continuous: send_sync_req() sends a request,
    #* handle_sync_resp() finishes the exchange when the answer arrives

    def send_sync_req(self):
        if self.pending is not None:      # the previous request was never answered
            self.sync_lost += 1
            print("  sync: no reply to the previous request (lost)")
        self.seq = next_seq(self.seq)
        t1 = self.clock()
        self.pending = (self.seq, t1)
        self.send(Message(SYNC_REQ, seq=self.seq, client_id=self.client_id, timestamp_us=t1))

    def handle_sync_resp(self, msg, t4): #* handles the SYNC_RESP when it arrives, computes the sample, and adds it to the rolling average
        if self.pending is None:
            return
        seq, t1 = self.pending
        if msg.seq != seq or msg.client_id != self.client_id or msg.t1_echo_us != t1:
            return                        # old or foreign reply
        self.pending = None

        sample = cs.SyncSample(t1=t1, t2=msg.t2_us, t3=msg.timestamp_us, t4=t4)
        self.sync.add(sample)
        self.round += 1
        self.sync_log.row(self.round, sample.t1, sample.t2, sample.t3, sample.t4,
                          sample.rtt_us, sample.offset_us, self.sync.get_offset())
        print(f"sync {self.round}: RTT {ms(sample.rtt_us)}, offset {ms(sample.offset_us)}")


    #!EXECUTE_AT: convert the master clock target time to local clock, then wait for it in its own thread
    def handle_execute_at(self, msg, t_recv):

        if msg.seq in self.seen_exec:
            print(f"  duplicate EXECUTE_AT seq {msg.seq} ignored")
            return

        offset = self.sync.get_offset()
        if offset is None:
            # not marked as seen, so a repeated copy can still be used later
            print(f"  EXECUTE_AT seq {msg.seq}: cannot convert, no sync sample yet")
            return

        self.seen_exec.add(msg.seq)
        t = threading.Thread(target=self.execute, args=(msg, t_recv, offset), daemon=True)
        self.workers.append(t)
        t.start()

    # !runs in its own thread so waiting never blocks the receiving
    def execute(self, msg, t_recv, offset):
        local_target = cs.server_to_local(msg.target_us, offset)
        remaining_ms = (local_target - t_recv) / 1000

        detail = (f"target_server_us={msg.target_us} target_local_us={local_target} "
                  f"remaining_ms={remaining_ms:.3f}")
        self.packet_log.row(t_recv, "INFO", "EXECUTE_AT_CONVERTED", msg.seq,
                            self.client_id, "", detail)
 
        if remaining_ms <= 0:
            #* deadline already passed: drop it, log the miss, tell the server
            self.misses += 1
            self.packet_log.row(t_recv, "INFO", "DEADLINE_MISS", msg.seq,
                                self.client_id, "", detail)
            self.exec_log.row(msg.seq, msg.target_us, offset, local_target,
                              t_recv, "", "", "MISS")
            print(f"  EXECUTE_AT seq {msg.seq}: DEADLINE MISS ({remaining_ms:.1f} ms), dropped")
            self.send_confirm(seq=msg.seq, flags=FLAG_LATE, timestamp_us=self.clock(),
                              status=STATUS_DEADLINE_MISS, offset_us=offset)
            return
 
        # Sleep until shortly before the target, then spin, so that a late
        # wake-up from sleep still happens before the target.
        wake_target = local_target - SPIN_MARGIN_US
        sleep_us = wake_target - self.clock()
        overshoot_us = "none"       # stays "none" if there was no time to sleep
        if sleep_us > 0:
            time.sleep(sleep_us / 1e6)
            overshoot_us = self.clock() - wake_target
        while self.clock() < local_target:
            pass

        t_exec = self.clock()   # the "action": record the raw local execution time
        self.executed += 1
        self.packet_log.row(t_exec, "INFO", "EXECUTED", msg.seq, self.client_id, "",
                            f"target_local_us={local_target} error_us={t_exec - local_target} "
                            f"sleep_overshoot_us={overshoot_us}")
        self.exec_log.row(msg.seq, msg.target_us, offset, local_target,
                          t_recv, t_exec, t_exec - local_target, "OK")
        self.send_confirm(seq=msg.seq, timestamp_us=t_exec, status=STATUS_OK,
                          offset_us=offset)
        print(f"  EXECUTE_AT seq {msg.seq}: executed {(t_exec - local_target) / 1000:+.3f} ms from target")

    #* main loop: send a SYNC_REQ now and then, handle whatever arrives
    def run(self, listen):
        a = self.args
        sent = 0
        next_sync = time.monotonic()
        # the warm-up rounds are fast, after that we sync every --sync-interval
        end = time.monotonic() + listen + a.rounds * a.interval
        while time.monotonic() < end:
            if time.monotonic() >= next_sync:
                self.send_sync_req()
                sent += 1
                gap = a.interval if sent < a.rounds else a.sync_interval
                next_sync = time.monotonic() + gap
            got = self.recv(min(next_sync, end))
            if got is None:
                continue
            msg, t = got
            if msg.msg_type == SYNC_RESP:
                self.handle_sync_resp(msg, t)
            elif msg.msg_type == EXECUTE_AT:
                self.handle_execute_at(msg, t)

    def close(self):
        for t in self.workers:
            t.join(timeout=2.0)
        self.sock.close()
        self.packet_log.close()
        self.sync_log.close()
        self.exec_log.close()


def ms(us):
    return f"{us / 1000:.3f} ms" #*  ms(us)
                                 #*   Formats µs as "12.345 ms".


def main():#* parse the command line, create a Client, join the server, run the sync loop, and print a summary


    ap = argparse.ArgumentParser(description="milestone 2")

    ap.add_argument("--host", default="127.0.0.1", help="server address")
    ap.add_argument("--port", type=int, default=12000)
    ap.add_argument("--client-id", type=int, default=1, help="1 to 255")
    ap.add_argument("--rounds", type=int, default=5, help="number of fast sync exchanges at the start")
    ap.add_argument("--interval", type=float, default=0.2, help="seconds between the fast syncs")
    ap.add_argument("--sync-interval", type=float, default=1.0, help="seconds between syncs after the start")
    ap.add_argument("--window", type=int, default=10, help="how many recent sync samples are averaged")
    ap.add_argument("--timeout", type=float, default=1.0, help="seconds to wait for each JOIN reply")
    ap.add_argument("--fake-offset-ms", type=float, default=0.0,
                    help="pretend this client's clock is this many ms ahead (negative = behind)")
    ap.add_argument("--listen", type=float, default=5.0,
                    help="seconds to keep running (syncing + waiting for EXECUTE_AT) after the first syncs")
    ap.add_argument("--log-dir", default="logs")



    args = ap.parse_args()
    if not 1 <= args.client_id <= 255:
        ap.error("--client-id must be between 1 and 255")


    c = Client(args)
    print(f"[client {c.client_id}] server {args.host}:{args.port}, fake clock error "
          f"{args.fake_offset_ms:+.1f} ms")

    try:
        # register with the server first
        ok = c.join()
        if ok is None:
            print("No JOIN_ACK. Is the server running (python server.py)?")
            return 1
        if not ok:
            print(f"JOIN rejected (client id {c.client_id} in use or session full)")
            return 1
        print(f"[client {c.client_id}] joined")

        c.run(args.listen)

        if len(c.sync) == 0:
            print("\nNo sync replies at all. Is the server running (python server.py)?")
            return 1

        print(f"\nSummary: {c.round} syncs ok, {c.sync_lost} lost; "
              f"{c.executed} executed, {c.misses} deadline misses")
        print(f"  filtered offset: {ms(c.sync.get_offset())}")
        print(f"  (offset = server clock - my clock, so server time = my time + offset)")
        print(f"\nLogs written to {c.packet_log.path}, {c.sync_log.path} and {c.exec_log.path}")
        return 0
    except KeyboardInterrupt:
        print("\nstopped")
        return 1
    finally:
        c.close()


#*   Runs main() only when executed directly, 
#*   and uses its return value as the process exit code (0 = OK, 1 = failure),
#*   which is useful for your test scripts.

if __name__ == "__main__":
    raise SystemExit(main())