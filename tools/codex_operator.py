# SPDX-License-Identifier: Apache-2.0
"""Optional, host-side Codex operator. Never imported by the robot or verifier."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from lpl_g1_scout_live.bridge import atomic_json, validate_decision

SCHEMA = {"type": "object", "properties": {
    "sequence": {"type": "integer"},
    "velocity_command": {"type": "array", "items": {"type": "number"}},
    "ticks": {"type": "integer"}, "note": {"type": "string"}},
    "required": ["sequence", "velocity_command", "ticks", "note"],
    "additionalProperties": False}

MISSION = "Follow the hallway as far as possible using local observations only. " \
    "You are the live navigator, not a programmer. Return only the next command. " \
    "You may request forward speed 0–0.5 m/s, lateral speed exactly zero, yaw rate between -0.8 and 0.8 rad/s, " \
    "and 1–50 control ticks at 50 Hz. Choose based on this observation and earlier observations. " \
    "Do not assume any turn direction, use tools, inspect files, or use the evaluator. " \
    "A range value of -1 means no hit. Include a short operator note, not extended reasoning."


def parse_events(stdout):
    thread, answer, usage = None, None, None
    for line in stdout.splitlines():
        event = json.loads(line)
        kind = event.get("type")
        if kind == "thread.started":
            thread = str(uuid.UUID(event["thread_id"]))
        elif kind == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message":
                answer = item.get("text")
            elif item.get("type") != "reasoning":
                raise RuntimeError("unexpected Codex tool or file action")
        elif kind == "turn.completed":
            usage = event.get("usage")
        elif kind in ("turn.failed", "error"):
            raise RuntimeError("Codex did not complete the turn")
    if not isinstance(answer, str) or not isinstance(usage, dict):
        raise RuntimeError("missing structured output or usage receipt")
    counts = {k: usage.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
    if any(type(v) is not int or v < 0 for v in counts.values()) or counts["cached_input_tokens"] > counts["input_tokens"]:
        raise RuntimeError("invalid token usage")
    return thread, json.loads(answer), counts


AUTH_MODES = {
    "workspace-wif": {"OPENAI_FEDERATION_RULE_ID", "OPENAI_IDENTITY_TOKEN_FILE"},
    "workspace-token": {"CODEX_ACCESS_TOKEN"},
    "api-key": {"CODEX_API_KEY"},
}
AUTH_KEYS = set().union(*AUTH_MODES.values())


def isolated_auth(mode, supplied, session_root):
    """Allow only the exact approved auth mode; never read credential contents."""
    if mode not in AUTH_MODES or set(supplied) != AUTH_MODES[mode] or not all(supplied.values()):
        raise ValueError("provide only the complete environment for the selected auth mode")
    if mode == "workspace-wif":
        token = Path(supplied["OPENAI_IDENTITY_TOKEN_FILE"])
        if not token.is_absolute() or not token.is_file():
            raise ValueError("workspace identity token must be an absolute regular file")
        resolved = token.resolve()
        if resolved.is_relative_to(Path.cwd().resolve()) or resolved.is_relative_to(session_root):
            raise ValueError("identity token must be outside checkout and Codex session")
        if token.stat().st_mode & 0o077 or token.parent.stat().st_mode & 0o077:
            raise ValueError("identity token and its dedicated parent must be private")
    return dict(supplied)


class CodexSession:
    def __init__(self, root, *, model, auth_mode, credential_env=None, run=subprocess.run):
        self.root = Path(root).resolve()
        self.root.mkdir(exist_ok=True)
        self.home = self.root / "home"
        self.home.mkdir()
        self.work = self.root / "work"
        self.work.mkdir()
        self.schema = self.root / "command.schema.json"
        self.schema.write_text(json.dumps(SCHEMA), encoding="utf-8")
        self.model, self.thread, self.run = model, None, run
        # No cached personal login, broad environment forwarding, or auth fallback.
        supplied = credential_env if credential_env is not None else {k: os.environ[k] for k in AUTH_KEYS if k in os.environ}
        creds = isolated_auth(auth_mode, supplied, self.root)
        self.auth_mode = auth_mode
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.home), "CODEX_HOME": str(self.home), "LANG": "C.UTF-8", **creds}
        self.total_tokens = 0

    def decide(self, observation, *, timeout=40):
        args = ["codex", "exec", "--ignore-user-config", "--skip-git-repo-check", "--disable", "shell_tool", "--disable", "unified_exec", "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"', "-c", 'web_search="disabled"', "--model", self.model, "--json", "--output-schema", str(self.schema)]
        if self.thread:
            args += ["resume", self.thread, "-"]
            prompt = json.dumps(observation, allow_nan=False)
        else:
            args += ["-"]
            prompt = MISSION + "\nObservation:\n" + json.dumps(observation, allow_nan=False)
        result = self.run(args, input=prompt, cwd=self.work, env=self.env, text=True, capture_output=True, timeout=timeout, check=False)
        if result.returncode != 0:
            raise RuntimeError("Codex invocation failed (raw logs withheld to protect credentials)")
        thread, decision, usage = parse_events(result.stdout)
        if self.thread and thread and thread != self.thread:
            raise RuntimeError("Codex session changed unexpectedly")
        self.thread = thread or self.thread
        if self.thread is None:
            raise RuntimeError("missing Codex session identity")
        validate_decision(decision, observation["sequence"])
        self.total_tokens += usage["input_tokens"] + usage["output_tokens"]
        return decision, {"thread_id": self.thread, "model": self.model, "auth_mode": self.auth_mode, "usage": usage, "cumulative_tokens": self.total_tokens}


def operate(exchange, session, *, max_decisions=30, max_tokens=100000, max_wall=600, done=None):
    # Token threshold is based on completed turns, not a provider billing cap.
    root = Path(exchange)
    deadline = time.monotonic() + max_wall
    def remaining():
        left = deadline - time.monotonic()
        if left <= 0 or (root / "abort").exists():
            raise TimeoutError("operator wall budget or abort reached")
        return left

    if done is None:
        done = root / "done"
    log = root.parent / "agent-usage.jsonl"
    for seq in range(1, max_decisions+1):
        if session.total_tokens >= max_tokens:
            raise RuntimeError("operator token budget reached")
        path = root / f"obs-{seq:03d}.json"
        while not path.is_file():
            if Path(done).exists():
                return
            remaining()
            time.sleep(0.05)
        obs = json.loads(path.read_text(encoding="utf-8"))
        if obs.get("sequence") != seq:
            raise ValueError("invalid observation sequence")
        if Path(done).exists():
            return
        result, receipt = session.decide(obs, timeout=min(40, remaining()))
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"sequence": seq, **receipt}, allow_nan=False) + "\n")
        remaining()
        if Path(done).exists():
            return
        if session.total_tokens > max_tokens:
            raise RuntimeError("operator budget reached before applying command")
        atomic_json(root / f"cmd-{seq:03d}.json", result)
    # Wait for the verifier to finish the last bounded command. Never synthesize more motion.
    while not Path(done).exists():
        remaining()
        if (root / f"obs-{max_decisions+1:03d}.json").exists():
            raise RuntimeError("operator decision budget reached")
        time.sleep(0.05)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exchange", type=Path, required=True)
    p.add_argument("--model", required=True, help="Explicit approved Codex model; no implicit upgrade")
    p.add_argument("--auth-mode", required=True, choices=sorted(AUTH_MODES),
                   help="Explicit approved auth path; no fallback or implicit billing change")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="scout-codex-") as d:
        try:
            operate(args.exchange, CodexSession(d, model=args.model, auth_mode=args.auth_mode))
        except Exception:
            (args.exchange / "abort").touch()
            raise SystemExit("Scout live trial stopped: operator unavailable, invalid output or budget reached")


if __name__ == "__main__":
    main()
