"""Run:  python -m unittest test_clock_sync -v"""
import unittest

import clock_sync as cs


def make_sample(rtt_us, offset_us, t1=1_000_000):
    """SyncSample with a symmetric path and zero server processing time."""
    d = rtt_us // 2
    t2 = t1 + d + offset_us
    return cs.SyncSample(t1=t1, t2=t2, t3=t2, t4=t1 + 2 * d)


class Tests(unittest.TestCase):
    def test_worked_example(self):
        s = cs.SyncSample(1_000_000, 740_000, 745_000, 1_085_000)
        self.assertEqual(s.rtt_us, 80_000)
        self.assertEqual(s.offset_us, -300_000)
        self.assertEqual(cs.server_to_local(500_000, s.offset_us), 800_000)

    def test_empty(self):
        self.assertIsNone(cs.ClockSync().get_offset())

    def test_old_samples_dropped(self):
        c = cs.ClockSync(window=3, best_k=3)
        for off in (0, 0, 1000, 2000, 3000):
            c.add(make_sample(10_000, off))
        self.assertEqual(len(c), 3)
        self.assertEqual(c.get_offset(), 2000)    # mean of the last three

    def test_slow_sample_ignored(self):
        c = cs.ClockSync(window=10, best_k=3)
        for _ in range(7):
            c.add(make_sample(10_000, -300_000))
        c.add(make_sample(200_000, -250_000))     # delayed, wrong offset
        self.assertAlmostEqual(c.get_offset(), -300_000, delta=1000)

    def test_fewer_samples_than_best_k(self):
        c = cs.ClockSync(best_k=5)
        c.add(make_sample(10_000, 100))
        c.add(make_sample(12_000, 300))
        self.assertEqual(c.get_offset(), 200)


if __name__ == "__main__":
    unittest.main()