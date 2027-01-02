# SPDX-License-Identifier: Apache-2.0
"""Robot adapter: no scripted steering; only the published G1 gait."""
import os
from lpl_g1 import ROOT, controller
from lpl_g1.robot import G1Robot
from livingproof_robot import RobotObservation, validate_observation_values, validate_targets
from .bridge import Exchange


class LiveRobot:
    def __init__(self):
        self._reference = G1Robot(ROOT)
        self._exchange = Exchange(os.environ["LIVINGPROOF_CONTROL_EXCHANGE"])
        self._runner = None
        self._actuators = None
        self._tick = 0
        self._targets = {}

    def model(self):
        return self._reference.model()

    def capabilities(self):
        return self._reference.capabilities()

    def apply(self, inputs):
        self._reference.apply(inputs)

    def observe(self):
        dt = controller.control_dt_s(ROOT)
        observation = RobotObservation(time_s=self._tick * dt,
            values={"actuator_targets": dict(self._targets), "tick": self._tick})
        validate_observation_values(observation)
        return observation

    def control(self, sensors, command):
        velocity = self._exchange.requested_velocity(self._tick, controller.control_dt_s(ROOT), sensors)
        if self._runner is None:
            self._runner = controller.runner(ROOT)
            self._actuators = controller.actuators(ROOT)
        targets = self._runner.act(sensors, velocity)
        validate_targets(targets, self._actuators)
        self._targets = dict(targets)
        self._tick += 1
        return targets


def make_robot():
    return LiveRobot()
