"""Late-packet demo, no netem needed (works on Windows and Linux).

A UDP relay sits between the clients and the server and delays every packet
using a single worker queue (no per-packet Timer threads or silent drops).
With a lead time shorter than that delay, EXECUTE_AT arrives after its deadline,
so clients must drop it and report DEADLINE_MISS.

    python late_packet_demo.py
    python late_packet_demo.py --delay-ms 400 --lead-ms 300 --commands 6
"""
import argparse
import csv
import heapq
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay-ms", type=float, default=350, help="one-way delay added by the relay")
    ap.add_argument("--lead-ms", type=int, default=300)
    ap.add_argument("--commands", type=int, default=4)
    ap.add_argument("--client", default="client.py")
    ap.add_argument("--server", default="server.py")
    ap.add_argument("--server-port", type=int, default=12000)
    ap.add_argument("--relay-port", type=int, default=12001)
    ap.add_argument("--client-timeout", type=float, default=3.0)
    ap.add_argument("--settle-s", type=float, default=3.0)
    ap.add_argument("--confirm-grace-ms", type=int, default=1500)
    a = ap.parse_args()

    server_addr = ("127.0.0.1", a.server_port)
    delay_s = a.delay_ms / 1000.0

    front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    front.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    front.bind(("127.0.0.1", a.relay_port))
    front.settimeout(0.2)

    stop_event = threading.Event()
    backs_lock = threading.Lock()
    backs = {}          # client_addr -> server-facing UDP socket
    back_threads = []

    # Min-heap of (deliver_monotonic_s, counter, send_callable, payload, dest_addr)
    heap = []
    heap_counter = 0
    heap_cv = threading.Condition()

    def schedule_send(send_fn, data, dest):
        nonlocal heap_counter
        deliver_at = time.monotonic() + delay_s
        with heap_cv:
            heap_counter += 1
            heapq.heappush(heap, (deliver_at, heap_counter, send_fn, data, dest))
            heap_cv.notify()

    def sender_loop():
        while not stop_event.is_set():
            with heap_cv:
                while not heap and not stop_event.is_set():
                    heap_cv.wait(timeout=0.2)
                if stop_event.is_set():
                    return
                now = time.monotonic()
                if heap[0][0] > now:
                    heap_cv.wait(timeout=min(0.2, heap[0][0] - now))
                    continue
                _, _, send_fn, data, dest = heapq.heappop(heap)
            try:
                send_fn(data, dest)
            except OSError as exc:
                if not stop_event.is_set():
                    print(f"[relay send err] -> {dest}: {exc}", flush=True)

    def back_loop(caddr, bsock):
        bsock.settimeout(0.2)
        while not stop_event.is_set():
            try:
                data, _ = bsock.recvfrom(2048)
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue
            except OSError:
                return
            msg_type = data[0] if data else -1
            print(f"[relay back] {len(data)}B type={msg_type} -> {caddr}", flush=True)
            schedule_send(front.sendto, data, caddr)

    def relay_loop():
        while not stop_event.is_set():
            try:
                data, caddr = front.recvfrom(2048)
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue
            except OSError:
                return

            with backs_lock:
                bsock = backs.get(caddr)
                if bsock is None:
                    bsock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    bsock.bind(("127.0.0.1", 0))
                    backs[caddr] = bsock
                    t = threading.Thread(target=back_loop, args=(caddr, bsock), daemon=True)
                    t.start()
                    back_threads.append(t)

            schedule_send(backs[caddr].sendto, data, server_addr)

    sender_t = threading.Thread(target=sender_loop, daemon=True)
    relay_t = threading.Thread(target=relay_loop, daemon=True)
    sender_t.start()
    relay_t.start()

    run_dir = os.path.join("results", datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_latedemo")
    os.makedirs(run_dir, exist_ok=True)

    procs, files = [], []
    offsets = [2300, -1000, 0, 500]
    try:
        server = subprocess.Popen([
            sys.executable, a.server,
            "--host", "127.0.0.1",
            "--port", str(a.server_port),
            "--clients", "4",
            "--commands", str(a.commands),
            "--lead-ms", str(a.lead_ms),
            "--confirm-grace-ms", str(a.confirm_grace_ms),
            "--settle-s", str(a.settle_s),
            "--label", "latedemo",
            "--out-dir", run_dir,
        ])
        procs.append(server)
        time.sleep(1.0)

        for i in range(4):
            out = open(os.path.join(run_dir, f"client_{i + 1}_stdout.txt"), "w", encoding="utf-8")
            files.append(out)
            procs.append(subprocess.Popen([
                sys.executable, a.client,
                "--host", "127.0.0.1",
                "--port", str(a.relay_port),
                "--client-id", str(i + 1),
                "--fake-offset-ms", str(offsets[i]),
                "--timeout", str(a.client_timeout),
                "--listen", "60",
                "--log-dir", run_dir,
            ], stdout=out, stderr=subprocess.STDOUT))

        server.wait(timeout=a.commands * 4 + 60)
    finally:
        stop_event.set()
        with heap_cv:
            heap_cv.notify_all()
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        for f in files:
            f.close()
        with backs_lock:
            for bsock in backs.values():
                bsock.close()
        front.close()

    cmd_csv = os.path.join(run_dir, "commands.csv")
    print(f"\nresults in {run_dir}")
    if os.path.exists(cmd_csv):
        with open(cmd_csv, "r", newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                print(
                    f"command {r['command_id']}: lead {r['lead_ms']} ms, "
                    f"misses={r['misses']}, missing=[{r['missing']}], "
                    f"flag={r['flag'] or '-'}"
                )
    else:
        print("commands.csv was not created; check client_*_stdout.txt and packets.csv")


if __name__ == "__main__":
    main()