import struct
import time
from dataclasses import dataclass

VERSION = 1

# Message types
SYNC_REQ = 1
SYNC_RESP = 2
EXECUTE_AT = 3
ACTION_CONFIRM = 4
MSG_NAMES = {1: "SYNC_REQ", 2: "SYNC_RESP", 3: "EXECUTE_AT", 4: "ACTION_CONFIRM"}

# Flags (bit mask)
FLAG_REPEAT = 0x01      # this EXECUTE_AT is a redundant copy (same seq)
FLAG_LATE = 0x02        # ACTION_CONFIRM: client missed the deadline

# Actions
ACTION_NOP = 0
ACTION_FIRE = 1

# ACTION_CONFIRM status
STATUS_OK = 0
STATUS_DEADLINE_MISS = 1

HEADER = struct.Struct("!B B H B B Q")  # 14 bytes
PAYLOADS = {
    SYNC_REQ: struct.Struct("!"),
    SYNC_RESP: struct.Struct("!QQ"),         # t1_echo, t2
    EXECUTE_AT: struct.Struct("!QBB"),       # target_us, action, repeat_idx
    ACTION_CONFIRM: struct.Struct("!Bq"),    # status, offset_us
}
HEADER_SIZE = HEADER.size
MAX_PACKET = 64


class ProtocolError(ValueError):
    """Raised for malformed packets (bad size, version or type)."""


@dataclass
class Message:
    msg_type: int
    seq: int = 0
    client_id: int = 0
    flags: int = 0
    timestamp_us: int = 0
    # payload fields, used depending on msg_type
    t1_echo_us: int = 0      # SYNC_RESP
    t2_us: int = 0           # SYNC_RESP
    target_us: int = 0       # EXECUTE_AT
    action: int = ACTION_FIRE  # EXECUTE_AT
    repeat_idx: int = 0      # EXECUTE_AT
    status: int = STATUS_OK  # ACTION_CONFIRM
    offset_us: int = 0       # ACTION_CONFIRM

    def pack(self) -> bytes:
        return pack(self)


def now_us() -> int:
    return time.time_ns() // 1000


def pack(m: Message) -> bytes:
    if m.msg_type not in PAYLOADS:
        raise ProtocolError(f"unknown msg_type {m.msg_type}")
    head = HEADER.pack(VERSION, m.msg_type, m.seq & 0xFFFF, m.client_id,
                       m.flags, m.timestamp_us)
    if m.msg_type == SYNC_REQ:
        body = b""
    elif m.msg_type == SYNC_RESP:
        body = PAYLOADS[SYNC_RESP].pack(m.t1_echo_us, m.t2_us)
    elif m.msg_type == EXECUTE_AT:
        body = PAYLOADS[EXECUTE_AT].pack(m.target_us, m.action, m.repeat_idx)
    else:
        body = PAYLOADS[ACTION_CONFIRM].pack(m.status, m.offset_us)
    return head + body


def unpack(data: bytes) -> Message:
    if len(data) < HEADER_SIZE:
        raise ProtocolError("packet shorter than header")
    ver, mtype, seq, cid, flags, ts = HEADER.unpack_from(data, 0)
    if ver != VERSION:
        raise ProtocolError(f"bad version {ver}")
    if mtype not in PAYLOADS:
        raise ProtocolError(f"unknown msg_type {mtype}")
    body = data[HEADER_SIZE:]
    if len(body) != PAYLOADS[mtype].size:
        raise ProtocolError(f"bad payload size {len(body)} for {MSG_NAMES[mtype]}")
    m = Message(mtype, seq, cid, flags, ts)
    if mtype == SYNC_RESP:
        m.t1_echo_us, m.t2_us = PAYLOADS[mtype].unpack(body)
    elif mtype == EXECUTE_AT:
        m.target_us, m.action, m.repeat_idx = PAYLOADS[mtype].unpack(body)
    elif mtype == ACTION_CONFIRM:
        m.status, m.offset_us = PAYLOADS[mtype].unpack(body)
    return m


if __name__ == "__main__":
    # Self-test + sample message for the Mini-RFC
    samples = [
        Message(SYNC_REQ, seq=1, client_id=2, timestamp_us=1_000_000),
        Message(SYNC_RESP, seq=1, client_id=2, timestamp_us=745_000,
                t1_echo_us=1_000_000, t2_us=740_000),
        Message(EXECUTE_AT, seq=7, timestamp_us=745_000, target_us=1_245_000,
                action=ACTION_FIRE, repeat_idx=1, flags=FLAG_REPEAT),
        Message(ACTION_CONFIRM, seq=7, client_id=2, timestamp_us=1_545_000,
                status=STATUS_OK, offset_us=-300_000),
    ]
    for s in samples:
        raw = pack(s)
        assert unpack(raw) == s, s
        print(f"{MSG_NAMES[s.msg_type]:15s} {len(raw):2d} bytes  {raw.hex(' ')}")
    for bad in (b"", b"\x01" * 5, HEADER.pack(9, 1, 0, 0, 0, 0)):
        try:
            unpack(bad)
            raise SystemExit("should have failed")
        except ProtocolError:
            pass
    print("OK")