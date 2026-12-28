"""Kiểm thử logic thuần (không cần model/camera):  python -m unittest tests.test_logic -v"""
import unittest

from traffic_monitor import config
from traffic_monitor.aggregator import Aggregator
from traffic_monitor.signal_advisor import advise
from traffic_monitor.signal_controller import GREEN, RED, YELLOW, SignalController


class AdvisorTest(unittest.TestCase):
    def test_trigger_and_green_split(self):
        a = advise(60, 30)
        self.assertTrue(a.triggered)
        self.assertEqual(a.heavier_route, 1)
        self.assertEqual(round(a.imbalance_pct), 100)
        self.assertEqual((a.green_1, a.green_2), (45, 25))     # 46.7 bị chặn ở MAX_GREEN
        self.assertEqual(a.green_1 + a.green_2, config.GREEN_DEFAULT_1 + config.GREEN_DEFAULT_2)

    def test_heavier_route_2(self):
        a = advise(20, 40)
        self.assertEqual(a.heavier_route, 2)
        self.assertGreater(a.green_2, a.green_1)

    def test_balanced_not_triggered(self):
        a = advise(50, 45)
        self.assertTrue(a.ready)
        self.assertFalse(a.triggered)
        self.assertEqual((a.green_1, a.green_2), (config.GREEN_DEFAULT_1, config.GREEN_DEFAULT_2))

    def test_low_volume_not_triggered(self):
        a = advise(2, 1)          # chênh 100% nhưng lưu lượng quá nhỏ
        self.assertFalse(a.triggered)

    def test_one_route_empty(self):
        a = advise(30, 0)
        self.assertTrue(a.triggered)
        self.assertEqual(a.green_1 + a.green_2, config.GREEN_DEFAULT_1 + config.GREEN_DEFAULT_2)


class AggregatorTest(unittest.TestCase):
    def test_window_average(self):
        agg = Aggregator(bucket_seconds=10, window_buckets=3)
        agg.tick(0)
        for t, n in ((1, 2), (11, 4), (21, 6)):          # PCU 2, 4, 6 mỗi mốc 10s
            for _ in range(n):
                agg.add_vehicle("motorbike", 1.0, t)
        self.assertFalse(agg.is_ready)
        agg.tick(31)
        self.assertTrue(agg.is_ready)
        self.assertAlmostEqual(agg.avg_pcu_per_min(), 12 / (30 / 60))   # 12 PCU / 0.5 phút = 24

    def test_window_slides(self):
        agg = Aggregator(bucket_seconds=10, window_buckets=2)
        agg.tick(0)
        agg.add_vehicle("car", 3.0, 1)
        agg.tick(10)
        agg.tick(20)       # mốc 2 rỗng
        agg.tick(30)       # mốc 3 rỗng, mốc 1 bị đẩy ra
        self.assertEqual(agg.avg_pcu_per_min(), 0.0)


class SignalControllerTest(unittest.TestCase):
    def setUp(self):
        self.c = SignalController()
        self.c.start(now=0)

    def test_cycle_length(self):
        self.assertEqual(self.c.cycle, 2 * (35 + 3 + 2))
        self.assertEqual(self.c.info()["cycle_seconds"], 80)
        self.assertNotIn("extra_red_seconds", self.c.info())

    def test_start_of_cycle(self):
        self.assertEqual(self.c.get_display(1, 0), (GREEN, 35))
        self.assertEqual(self.c.get_display(2, 0), (RED, 40))

    def test_yellow_then_red(self):
        self.assertEqual(self.c.get_display(1, 36), (YELLOW, 2))
        self.assertEqual(self.c.get_display(1, 38), (RED, 42))
        self.assertEqual(self.c.get_display(2, 40), (GREEN, 35))

    def test_red_ends_at_cycle_end(self):
        self.assertEqual(self.c.get_display(1, 79), (RED, 1))
        self.assertEqual(self.c.get_display(1, 80), (GREEN, 35))      # sang chu kỳ mới
        self.assertEqual(self.c.get_display(2, 79), (RED, 41))        # đỏ của cung 2 kéo qua mốc đầu chu kỳ mới

    def test_never_both_green(self):
        for t in range(0, 300):
            c1, _ = self.c.get_display(1, t)
            c2, _ = self.c.get_display(2, t)
            self.assertFalse(c1 == GREEN and c2 == GREEN)


if __name__ == "__main__":
    unittest.main()