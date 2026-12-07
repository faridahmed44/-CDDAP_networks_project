"""Packet logger shared by server and client.

Writes one CSV row per packet sent (TX) or received (RX), with a microsecond
timestamp and the key header fields.
"""
import csv
import threading

import protocol as P


class PacketLog:
    def __init__(self, path):
        self._f = open(path, "w", newline="")
        self._w = csv.writer(self._f)
        self._w.writerow(["ts_us", "dir", "type", "seq", "client_id",
                          "flags", "peer", "size", "note"])
        self._lock = threading.Lock()

    def log(self, direction, m, addr, size, ts_us=None, note=""):
        """direction is "TX" or "RX"; pass ts_us if you stamped the time earlier;
        note is free text (e.g. why a JOIN was rejected)."""
        with self._lock:
            self._w.writerow([ts_us or P.now_us(), direction,
                              P.MSG_NAMES[m.msg_type], m.seq, m.client_id,
                              m.flags, f"{addr[0]}:{addr[1]}", size, note])
    
            self._f.flush()
    # milestone 2 taba3 server: log events msh fel packet 
    def event(self, kind, seq="", client_id="", note=""):
        """One row for something the server noticed, e.g. CONFIRM_TIMEOUT."""
        with self._lock:
            self._w.writerow([P.now_us(), "EVT", kind, seq, client_id, "", "", "", note])
            self._f.flush()
    #milestone 2 end

    def close(self):
        self._f.close()
