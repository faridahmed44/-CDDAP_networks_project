import unittest

import protocol as p


class RoundTrip(unittest.TestCase):
    def test_all_types_roundtrip(self):
        msgs = [
            p.Message(p.SYNC_REQ, seq=1, client_id=2, timestamp_us=1_000_000),
            p.Message(p.SYNC_RESP, seq=1, client_id=2, timestamp_us=5,
                      t1_echo_us=1_000_000, t2_us=740_000),
            p.Message(p.EXECUTE_AT, seq=7, target_us=1_245_000,
                      action=p.ACTION_NOP, repeat_idx=3, flags=p.FLAG_REPEAT),
            p.Message(p.ACTION_CONFIRM, seq=7, client_id=2, flags=p.FLAG_LATE,
                      status=p.STATUS_DEADLINE_MISS, offset_us=-300_000),
        ]
        for m in msgs:
            with self.subTest(m=p.MSG_NAMES[m.msg_type]):
                self.assertEqual(p.unpack(m.pack()), m)

    def test_sizes(self):
        self.assertEqual(p.HEADER_SIZE, 14)
        expected = {p.SYNC_REQ: 14, p.SYNC_RESP: 30, p.EXECUTE_AT: 24, p.ACTION_CONFIRM: 23}
        for t, size in expected.items():
            raw = p.pack(p.Message(t))
            self.assertEqual(len(raw), size)
            self.assertLessEqual(len(raw), p.MAX_PACKET)

    def test_field_limits(self):
        m = p.Message(p.ACTION_CONFIRM, seq=0xFFFF, client_id=255, flags=0xFF,
                      timestamp_us=2**64 - 1, status=255, offset_us=-(2**63))
        self.assertEqual(p.unpack(m.pack()), m)
        m = p.Message(p.EXECUTE_AT, target_us=2**64 - 1, action=255, repeat_idx=255)
        self.assertEqual(p.unpack(m.pack()), m)

    def test_seq_out_of_range_rejected(self):
        for seq in (p.SEQ_MOD, 0x10005, -1):
            with self.assertRaises(p.ProtocolError):
                p.pack(p.Message(p.SYNC_REQ, seq=seq))

    def test_next_seq_wraps(self):
        self.assertEqual(p.next_seq(0), 1)
        self.assertEqual(p.next_seq(0xFFFF), 0)

    def test_network_byte_order(self):
        raw = p.pack(p.Message(p.SYNC_REQ, seq=0x0102, timestamp_us=1))
        self.assertEqual(raw[:4], b"\x01\x01\x01\x02")
        self.assertEqual(raw[-1], 1)

    def test_now_us(self):
        a = p.now_us()
        self.assertIsInstance(a, int)
        self.assertGreater(a, 1_600_000_000 * 10**6)
        self.assertGreaterEqual(p.now_us(), a)


class Malformed(unittest.TestCase):
    def assertBad(self, data):
        with self.assertRaises(p.ProtocolError):
            p.unpack(data)

    def test_short(self):
        self.assertBad(b"")
        self.assertBad(b"\x01" * (p.HEADER_SIZE - 1))

    def test_bad_version(self):
        self.assertBad(p.HEADER.pack(9, p.SYNC_REQ, 0, 0, 0, 0))

    def test_unknown_type(self):
        self.assertBad(p.HEADER.pack(p.VERSION, 99, 0, 0, 0, 0))
        with self.assertRaises(p.ProtocolError):
            p.pack(p.Message(99))

    def test_wrong_payload_size(self):
        for t in p.PAYLOADS:
            raw = p.pack(p.Message(t))
            with self.subTest(t=p.MSG_NAMES[t]):
                self.assertBad(raw + b"\x00")          # trailing byte
                if len(raw) > p.HEADER_SIZE:
                    self.assertBad(raw[:-1])           # truncated

    def test_protocol_error_is_value_error(self):
        self.assertTrue(issubclass(p.ProtocolError, ValueError))

    def test_out_of_range_fields_raise_protocol_error(self):
        for m in (p.Message(p.SYNC_REQ, client_id=256),
                  p.Message(p.SYNC_REQ, flags=-1),
                  p.Message(p.SYNC_REQ, timestamp_us=-1),
                  p.Message(p.SYNC_RESP, t2_us=2**64),
                  p.Message(p.EXECUTE_AT, action=256),
                  p.Message(p.EXECUTE_AT, repeat_idx=-1),
                  p.Message(p.ACTION_CONFIRM, offset_us=2**63),
                  p.Message(p.ACTION_CONFIRM, status=1.5)):
            with self.subTest(m=m), self.assertRaises(p.ProtocolError):
                p.pack(m)

    def test_oversized_packet_rejected(self):
        self.assertBad(b"\x01" * (p.MAX_PACKET + 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
