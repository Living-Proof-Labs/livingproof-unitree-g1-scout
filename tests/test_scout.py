# SPDX-License-Identifier: Apache-2.0
import json
from math import inf, nan
from pathlib import Path
import unittest

from lpl_g1_scout.scout import Scout, STOP, RANGE_NAMES


def scan(*values):
    return {name: [value] for name, value in zip(RANGE_NAMES, values, strict=True)}


class TestScout(unittest.TestCase):
    def test_straight_motion_without_heading_bias(self):
        self.assertEqual(Scout().steer(scan(-1, 1.06, 1.06, 0.75, 0.75), [0.5, 0, 0]), (0.5, 0, 0))

    def test_centering_moves_away_from_closer_wall(self):
        self.assertGreater(Scout().steer(scan(3, 1.2, 0.5, 0.9, 0.4), [0.5, 0, 0])[2], 0)

    def test_sensor_driven_turns_are_mirrored(self):
        a = Scout().steer(scan(1.0, -1, 0.5, 0.8, 0.6), [0.5, 0, 0])
        b = Scout().steer(scan(1.0, 0.5, -1, 0.6, 0.8), [0.5, 0, 0])
        self.assertGreater(a[2], 0)
        self.assertEqual(a, (b[0], 0, -b[2]))

    def test_turn_is_committed_until_clear_ahead(self):
        scout = Scout()
        command = [0.5, 0, 0]
        self.assertGreater(scout.steer(scan(1.0, -1, 0.4, 0.7, 0.7), command)[2], 0)
        self.assertGreater(scout.steer(scan(1.6, 0.4, -1, 0.8, 0.8), command)[2], 0)
        self.assertEqual(scout.steer(scan(-1, 1.0, 1.0, 0.8, 0.8), command), (0.5, 0, 0))

    def test_starts_turning_before_too_close_and_stops_advancing_near_wall(self):
        scout = Scout()
        advance, _, yaw = scout.steer(scan(1.60, 2.1, 0.5, 0.8, 0.6), [0.5, 0, 0])
        self.assertGreater(yaw, 0)
        self.assertLess(advance, 0.5)
        self.assertEqual(scout.steer(scan(1.10, 2.2, 0.5, 0.8, 0.6), [0.5, 0, 0])[0], 0.0)
        self.assertEqual(scout.steer(scan(1.50, 2.2, 0.4, 0.8, 0.30), [0.5, 0, 0])[0], 0.0)

    def test_example_config_explicitly_requests_forward_motion(self):
        path = Path(__file__).resolve().parents[1] / ".github/livingproof/verify.json"
        command = json.loads(path.read_text())["trial"]["command"]["velocity_command"]
        self.assertEqual(Scout().steer(scan(-1, 1, 1, 1, 1), command), (0.5, 0, 0))

    def test_uncertain_opening_comes_to_stop(self):
        self.assertEqual(Scout().steer(scan(0.8, 1, 1, 0.75, 0.75), [0.5, 0, 0]), STOP)

    def test_invalid_ranges_stop_and_reset_turn(self):
        for front in (nan, inf, -0.5, True, "1"):
            with self.subTest(front=front):
                scout = Scout()
                self.assertGreater(scout.steer(scan(1, -1, 0.4, 1, 1), [0.5, 0, 0])[2], 0)
                self.assertEqual(scout.steer(scan(front, 1, 1, 1, 1), [0.5, 0, 0]), STOP)
                self.assertLess(scout.steer(scan(1, 0.4, -1, 1, 1), [0.5, 0, 0])[2], 0)
        self.assertEqual(Scout().steer({}, [0.5, 0, 0]), STOP)

    def test_invalid_or_unsupported_commands_stop(self):
        for command in (None, "123", [0.5, 0], [nan, 0, 0], [-0.5, 0, 0], [0.5, 1, 0]):
            with self.subTest(command=command):
                self.assertEqual(Scout().steer(scan(-1, 1, 1, 1, 1), command), STOP)

    def test_cap_forward_speed_to_demonstrated_limit(self):
        self.assertEqual(Scout().steer(scan(-1, 1, 1, 1, 1), [4, 0, 0]), (0.5, 0, 0))


if __name__ == "__main__":
    unittest.main()
