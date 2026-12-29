# SPDX-License-Identifier: Apache-2.0
"""Range-only navigation. No simulator, network, map, pose, or scenario inputs."""

from collections.abc import Mapping
import math
from numbers import Real

RANGE_NAMES = ("range_front", "range_front_left", "range_front_right", "range_left", "range_right")
STOP = (0.0, 0.0, 0.0)


def _number(value):
    if not isinstance(value, Real) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError("expected a finite real number")
    return float(value)


def _clearance(rays, name):
    (raw,) = rays[name]
    distance = _number(raw)
    if distance == -1.0:
        return 3.0  # The G1 range API's documented no-hit convention.
    if distance < 0.0:
        raise ValueError("invalid range")
    return min(distance, 3.0)


class Scout:
    """Select a steering command from first-person ranges at one control tick.

    For straight-forward motion, select the opening only when it is unambiguous,
    then retain that choice until clear ahead. Never choose a scripted turn.
    Explicit lateral/yaw commands and reverse are outside the first prototype.
    """

    def __init__(self):
        self._corner = 0

    def steer(self, rays, command):
        try:
            if not isinstance(rays, Mapping) or not isinstance(command, (list, tuple)):
                return self._stop()
            vx, vy, yaw = map(_number, command)
            front, fl, fr, left, right = (_clearance(rays, name) for name in RANGE_NAMES)
        except (KeyError, TypeError, ValueError, OverflowError):
            return self._stop()
        if vx <= 0.0 or vy != 0.0 or yaw != 0.0:
            return self._stop()

        speed = min(vx, 0.5)
        if self._corner and front >= 2.1:
            self._corner = 0
        if not self._corner and front < 1.72:
            opening_delta = min(fl, 2.5) + 0.35 * min(left, 2.0) - (
                min(fr, 2.5) + 0.35 * min(right, 2.0)
            )
            if abs(opening_delta) <= 0.4:
                return self._stop()
            self._corner = 1 if opening_delta > 0.0 else -1
        if self._corner:
            # Progress only as the new direction clears, and avoid pivoting at speed.
            advance = min(1.0, max(0.0, (front - 1.16) / 0.56))
            outside = right if self._corner > 0 else left
            edge = min(1.0, max(0.0, (outside - 0.32) / 0.32))
            return (speed * advance * edge, 0.0, 0.80 * self._corner)

        centering = 0.28 * (min(left, 1.25) - min(right, 1.25))
        lookahead = 0.12 * (min(fl, 1.6) - min(fr, 1.6))
        return (speed, 0.0, max(-0.32, min(0.32, centering + lookahead)))

    def _stop(self):
        self._corner = 0
        return STOP
