# SPDX-License-Identifier: Apache-2.0
"""Bounded local observation/command exchange for simulation control."""
import json
import math
import time
from pathlib import Path

RANGES = ("range_front", "range_front_left", "range_front_right", "range_left", "range_right")


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def validate_decision(data, sequence):
    if not isinstance(data, dict) or type(data.get("sequence")) is not int or data["sequence"] != sequence:
        raise ValueError("decision sequence mismatch")
    if set(data) != {"sequence", "velocity_command", "ticks", "note"}:
        raise ValueError("unexpected decision fields")
    v, ticks = data["velocity_command"], data["ticks"]
    if not isinstance(v, list) or len(v) != 3 or any(type(x) not in (float, int) or not math.isfinite(x) for x in v):
        raise ValueError("invalid velocity command")
    vx, vy, yaw = v
    if not (0 <= vx <= 0.5 and vy == 0 and abs(yaw) <= 0.8):
        raise ValueError("command outside simulation limits")
    if type(ticks) is not int or not 1 <= ticks <= 50:
        raise ValueError("invalid command duration")
    if not isinstance(data["note"], str) or len(data["note"]) > 500:
        raise ValueError("invalid decision note")
    return tuple(v), ticks


class Exchange:
    def __init__(self, root, *, timeout=50.0, now=time.monotonic, sleep=time.sleep):
        self.root = Path(root)
        if not self.root.is_dir() or any(self.root.iterdir()):
            raise ValueError("use a new, empty exchange directory per trial")
        self.timeout = timeout
        self.now, self.sleep = now, sleep
        self.sequence, self.until = 0, 0
        self.velocity = None

    def requested_velocity(self, tick, dt, sensors):
        if (self.root / "abort").is_file():
            raise TimeoutError("live operator aborted")
        if tick < self.until:
            return self.velocity
        self.sequence += 1
        n = self.sequence
        raw = sensors.get("sensors", {})
        obs = {"sequence": n, "tick": tick, "sim_time_s": tick * dt,
               "ranges": {k: raw.get(k) for k in RANGES},
               "orientation": raw.get("orientation_pelvis"),
               "local_velocity": raw.get("local_linvel_pelvis"), "gyro": raw.get("gyro_pelvis")}
        atomic_json(self.root / f"obs-{n:03d}.json", obs)
        cmd = self.root / f"cmd-{n:03d}.json"
        start = self.now()
        while not cmd.is_file():
            if (self.root / "abort").is_file() or self.now() - start >= self.timeout:
                raise TimeoutError("live operator disconnected or timed out; trial stops")
            self.sleep(0.03)
        if (self.root / "abort").is_file():
            raise TimeoutError("live operator aborted")
        decision = json.loads(cmd.read_text(encoding="utf-8"))
        self.velocity, ticks = validate_decision(decision, n)
        self.until = tick + ticks
        with (self.root / "decisions.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"observation": obs, "decision": decision,
                                "wait_wall_s": self.now()-start}, allow_nan=False) + "\n")
        return self.velocity
