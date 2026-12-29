# SPDX-License-Identifier: Apache-2.0
"""Living Proof adapter: stock G1 model/gait, Scout high-level command selection."""

from collections.abc import Mapping
from pathlib import Path

from livingproof_robot import RobotObservation, validate_observation_values, validate_targets
from lpl_g1 import ROOT, controller
from lpl_g1.robot import G1Robot

from .scout import Scout


class ScoutRobot:
    def __init__(self, root: Path = ROOT):
        self._root = root
        self._reference = G1Robot(root)
        self._scout = Scout()
        self._runner = None
        self._actuators = None
        self._targets = {}
        self._tick = 0

    def model(self):
        return self._reference.model()

    def capabilities(self):
        return self._reference.capabilities()

    def apply(self, inputs):
        self._reference.apply(inputs)

    def observe(self):
        observation = RobotObservation(
            time_s=self._tick * controller.control_dt_s(self._root),
            values={"actuator_targets": dict(self._targets), "tick": self._tick},
        )
        validate_observation_values(observation)
        return observation

    def control(self, sensors, command):
        rays = sensors.get("sensors", {}) if isinstance(sensors, Mapping) else {}
        requested = (
            command.get("velocity_command")
            if isinstance(command, Mapping) and command.keys() == {"velocity_command"}
            else None
        )
        velocity = self._scout.steer(rays, requested)
        if self._runner is None:
            self._runner = controller.runner(self._root)
            self._actuators = controller.actuators(self._root)
        # A neutral joystick request is not a hardware e-stop. If the gait's required
        # proprioception itself is invalid, let the runner/verifier report the error.
        targets = self._runner.act(sensors, velocity)
        validate_targets(targets, self._actuators)
        self._targets = dict(targets)
        self._tick += 1
        return targets


def make_robot():
    return ScoutRobot()
