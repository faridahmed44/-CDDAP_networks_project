import struct
import time
from dataclasses import dataclass

VERSION = 1

# Message types
SYNC_REQ = 1
SYNC_RESP = 2
EXECUTE_AT = 3
ACTION_CONFIRM = 4
JOIN = 5          # client -> server: "register me" (INIT step)
JOIN_ACK = 6      # server -> client: accepted or rejected
MSG_NAMES = {1: "SYNC_REQ", 2: "SYNC_RESP", 3: "EXECUTE_AT", 4: "ACTION_CONFIRM",
             5: "JOIN", 6: "JOIN_ACK"}

# Flags (bit mask)
FLAG_REPEAT = 0x01      # this EXECUTE_AT is a redundant copy (same seq)
FLAG_LATE = 0x02        # ACTION_CONFIRM: client missed the deadline

# Actions
ACTION_NOP = 0
ACTION_FIRE = 1

# ACTION_CONFIRM / JOIN_ACK status (the meaning depends on the message type)
STATUS_OK = 0                # ACTION_CONFIRM: on time    | JOIN_ACK: accepted
STATUS_DEADLINE_MISS = 1     # ACTION_CONFIRM: missed deadline
STATUS_JOIN_REJECTED = 1     # JOIN_ACK: rejected (for example client_id in use or session full)

HEADER = struct.Struct("!B B H B B Q")  # 14 bytes
PAYLOADS = {
    SYNC_REQ: struct.Struct("!"),
    SYNC_RESP: struct.Struct("!QQ"),         # t1_echo, t2
    EXECUTE_AT: struct.Struct("!QBB"),       # target_us, action, repeat_idx
    ACTION_CONFIRM: struct.Struct("!Bq"),    # status, offset_us
    JOIN: struct.Struct("!"),                # no payload; client_id is in the header
    JOIN_ACK: struct.Struct("!B"),           # status
}
HEADER_SIZE = HEADER.size
MAX_PACKET = 64
SEQ_MOD = 1 << 16       # seq is a 16-bit field; use next_seq() to wrap

# Allowed (min, max) for each field, checked before packing
_U8 = (0, 0xFF)
_U16 = (0, 0xFFFF)
_U64 = (0, 2**64 - 1)
_I64 = (-(2**63), 2**63 - 1)
_HEADER_FIELDS = {"seq": _U16, "client_id": _U8, "flags": _U8, "timestamp_us": _U64}
_PAYLOAD_FIELDS = {
    SYNC_REQ: {},
    SYNC_RESP: {"t1_echo_us": _U64, "t2_us": _U64},
    EXECUTE_AT: {"target_us": _U64, "action": _U8, "repeat_idx": _U8},
    ACTION_CONFIRM: {"status": _U8, "offset_us": _I64},
    JOIN: {},
    JOIN_ACK: {"status": _U8},
}

# Every message type must fit in a single datagram of MAX_PACKET bytes
assert all(HEADER_SIZE + s.size <= MAX_PACKET for s in PAYLOADS.values())


class ProtocolError(ValueError):
    """Raised for malformed packets (bad size, version, type or field value)."""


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
    status: int = STATUS_OK  # ACTION_CONFIRM, JOIN_ACK
    offset_us: int = 0       # ACTION_CONFIRM

    def pack(self) -> bytes:
        return pack(self)


def now_us() -> int:
    return time.time_ns() // 1000


def next_seq(seq: int) -> int:
    """Return the sequence number after seq, wrapping explicitly at 16 bits."""
    return (seq + 1) % SEQ_MOD


def _check_fields(m: Message) -> None:
    fields = {**_HEADER_FIELDS, **_PAYLOAD_FIELDS[m.msg_type]}
    for name, (lo, hi) in fields.items():
        val = getattr(m, name)
        if not isinstance(val, int) or isinstance(val, bool):
            raise ProtocolError(f"{name} must be int, got {type(val).__name__}")
        if not lo <= val <= hi:
            raise ProtocolError(f"{name}={val} out of range [{lo}, {hi}]")


def pack(m: Message) -> bytes:
    if m.msg_type not in PAYLOADS:
        raise ProtocolError(f"unknown msg_type {m.msg_type}")
    _check_fields(m)
    head = HEADER.pack(VERSION, m.msg_type, m.seq, m.client_id,
                       m.flags, m.timestamp_us)
    if m.msg_type in (SYNC_REQ, JOIN):
        body = b""
    elif m.msg_type == SYNC_RESP:
        body = PAYLOADS[SYNC_RESP].pack(m.t1_echo_us, m.t2_us)
    elif m.msg_type == EXECUTE_AT:
        body = PAYLOADS[EXECUTE_AT].pack(m.target_us, m.action, m.repeat_idx)
    elif m.msg_type == JOIN_ACK:
        body = PAYLOADS[JOIN_ACK].pack(m.status)
    else:  # ACTION_CONFIRM
        body = PAYLOADS[ACTION_CONFIRM].pack(m.status, m.offset_us)
    raw = head + body
    if len(raw) > MAX_PACKET:
        raise ProtocolError(f"packet is {len(raw)} bytes, exceeds MAX_PACKET={MAX_PACKET}")
    return raw


def unpack(data: bytes) -> Message:
    if len(data) > MAX_PACKET:
        raise ProtocolError(f"packet is {len(data)} bytes, exceeds MAX_PACKET={MAX_PACKET}")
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
    elif mtype == JOIN_ACK:
        (m.status,) = PAYLOADS[mtype].unpack(body)
    return m


if __name__ == "__main__":
    # Self-test + sample message for the Mini-RFC
    samples = [
        Message(JOIN, seq=0, client_id=2, timestamp_us=900_000),
        Message(JOIN_ACK, seq=0, client_id=2, timestamp_us=910_000,
                status=STATUS_OK),
        Message(JOIN_ACK, seq=0, client_id=2, timestamp_us=910_000,
                status=STATUS_JOIN_REJECTED),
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
    for bad in (b"", b"\x01" * 5, HEADER.pack(9, 1, 0, 0, 0, 0),
                b"\x01" * (MAX_PACKET + 1),
                HEADER.pack(VERSION, JOIN_ACK, 0, 0, 0, 0)):  # JOIN_ACK missing its status byte
        try:
            unpack(bad)
            raise SystemExit("should have failed")
        except ProtocolError:
            pass
    for bad_msg in (Message(SYNC_REQ, seq=SEQ_MOD), Message(SYNC_REQ, client_id=256),
                    Message(JOIN_ACK, status=256)):
        try:
            pack(bad_msg)
            raise SystemExit("should have failed")
        except ProtocolError:
            pass
    assert next_seq(0xFFFF) == 0
    print("OK")