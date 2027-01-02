# SPDX-License-Identifier: Apache-2.0
import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from lpl_g1_scout_live.bridge import Exchange, validate_decision, atomic_json
from tools.codex_operator import CodexSession, parse_events, operate

DECISION = {"sequence":1,"velocity_command":[0.25,0,0.5],"ticks":3,"note":"test fixture only"}
THREAD = "11111111-1111-4111-8111-111111111111"

def event_stream(decision, thread=THREAD):
    return "\n".join(json.dumps(x) for x in [
        {"type":"thread.started","thread_id":thread},
        {"type":"item.completed","item":{"type":"agent_message","text":json.dumps(decision)}},
        {"type":"turn.completed","usage":{"input_tokens":10,"cached_input_tokens":0,"output_tokens":5}}])

class BridgeTests(unittest.TestCase):
    def test_exact_bounded_commands(self):
        self.assertEqual(validate_decision(DECISION,1),((0.25,0,0.5),3))
        for patch in [{"sequence":True},{"sequence":2},{"ticks":51},{"ticks":0},{"velocity_command":[1,0,0]},{"velocity_command":[0.1,0.1,0]},{"velocity_command":[0.1,0,float('nan')]},{"shell":"ls"}]:
            with self.assertRaises(ValueError): validate_decision(DECISION | patch,1)

    def test_exchange_holds_only_operator_selected_ticks(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); received=[]
            def sleep(_):
                obs=json.loads((p/'obs-001.json').read_text()); received.append(obs)
                atomic_json(p/'cmd-001.json',DECISION)
            bridge=Exchange(p,sleep=sleep)
            sensors={"sensors":{"range_front":[2.0]},"base_pose":{"position":[1,2,3]},"contacts":["private-groundtruth"]}
            for tick in range(3):self.assertEqual(bridge.requested_velocity(tick,0.02,sensors),(0.25,0,0.5))
            self.assertEqual(len(received),1);self.assertNotIn("base_pose",received[0]);self.assertNotIn("contacts",received[0]);self.assertEqual(received[0]["ranges"]["range_front"],[2.0])
            self.assertEqual(len((p/'decisions.jsonl').read_text().splitlines()),1)

    def test_abort_interrupts_held_command(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            bridge = Exchange(p, sleep=lambda _: atomic_json(p/'cmd-001.json', DECISION))
            self.assertEqual(bridge.requested_velocity(0, 0.02, {}), (0.25, 0, 0.5))
            (p/'abort').touch()
            with self.assertRaises(TimeoutError):
                bridge.requested_velocity(1, 0.02, {})

    def test_stale_exchange_and_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); (p/'cmd-001.json').touch()
            with self.assertRaises(ValueError):Exchange(p)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); bridge=Exchange(p,timeout=0)
            with self.assertRaises(TimeoutError):bridge.requested_velocity(0,0.02,{})

class OperatorTests(unittest.TestCase):
    def test_isolated_and_resumes_with_only_fresh_observation(self):
        runner=Mock(side_effect=[SimpleNamespace(returncode=0,stdout=event_stream(DECISION)),SimpleNamespace(returncode=0,stdout=event_stream(DECISION|{"sequence":2}))])
        with tempfile.TemporaryDirectory() as d:
            s=CodexSession(d,model="test-fixture",auth_mode="workspace-token",credential_env={"CODEX_ACCESS_TOKEN":"fake-fixture-not-a-real-token"},run=runner)
            s.decide({"sequence":1,"ranges":{"range_front":[2.0]}})
            s.decide({"sequence":2,"ranges":{"range_front":[1.5]}})
            a,b=runner.call_args_list
            self.assertNotIn("GITHUB_TOKEN",a.kwargs["env"])
            self.assertIn("shell_tool",a.args[0]);self.assertIn("read-only",' '.join(a.args[0]));self.assertIn("resume",b.args[0]);self.assertIn(THREAD,b.args[0]);self.assertEqual(s.total_tokens,30)
    def test_workspace_federation_requires_exact_isolated_pair(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            token_dir = root/'private'
            token_dir.mkdir(mode=0o700)
            token = token_dir/'identity-token'
            token.write_text('synthetic fixture, not a credential')
            token.chmod(0o600)
            pair = {"OPENAI_FEDERATION_RULE_ID": "idpm_fixture", "OPENAI_IDENTITY_TOKEN_FILE": str(token)}
            runner = Mock(return_value=SimpleNamespace(returncode=0,stdout=event_stream(DECISION)))
            s = CodexSession(root/'session', model='test-fixture', auth_mode='workspace-wif', credential_env=pair, run=runner)
            s.decide({'sequence':1})
            forwarded = runner.call_args.kwargs['env']
            self.assertEqual({k:forwarded[k] for k in pair}, pair)
            self.assertNotIn('CODEX_API_KEY', forwarded)
            self.assertNotIn('GITHUB_TOKEN', forwarded)
            rejected = [({}, 'workspace-wif'), ({"OPENAI_FEDERATION_RULE_ID": "idpm_fixture"}, 'workspace-wif'),
                        (pair | {"CODEX_API_KEY": "fake"}, 'workspace-wif'), (pair, 'api-key'),
                        (pair | {"OPENAI_IDENTITY_TOKEN_FILE":"relative"}, 'workspace-wif')]
            for i, (creds, mode) in enumerate(rejected):
                with self.assertRaises(ValueError):
                    CodexSession(root/f'rejected-{i}', model='test-fixture', auth_mode=mode, credential_env=creds, run=runner)
            token.chmod(0o644)
            with self.assertRaises(ValueError):
                CodexSession(root/'insecure', model='test-fixture', auth_mode='workspace-wif', credential_env=pair, run=runner)
            self.assertEqual(runner.call_count, 1)

    def test_post_response_token_overshoot_is_logged_but_not_applied(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)/'exchange'
            p.mkdir()
            atomic_json(p/'obs-001.json', {'sequence': 1})
            s = Mock(total_tokens=99999)
            def overshoot(obs, *, timeout):
                s.total_tokens += 15
                return DECISION, {'usage': {'input_tokens':10, 'output_tokens':5}, 'cumulative_tokens':s.total_tokens}
            s.decide.side_effect = overshoot
            with self.assertRaises(RuntimeError):
                operate(p, s, max_tokens=100000)
            self.assertEqual(s.decide.call_count, 1)
            self.assertFalse((p/'cmd-001.json').exists())
            self.assertEqual(json.loads((p.parent/'agent-usage.jsonl').read_text())['cumulative_tokens'],100014)

    def test_preexisting_observation_does_not_bypass_limits(self):
        for abort, wall in [(True, 100), (False, 0)]:
            with tempfile.TemporaryDirectory() as d:
                p = pathlib.Path(d)/'exchange'
                p.mkdir()
                atomic_json(p/'obs-001.json', {'sequence': 1})
                if abort:
                    (p/'abort').touch()
                s = Mock(total_tokens=0)
                with self.assertRaises(TimeoutError):
                    operate(p, s, max_wall=wall)
                s.decide.assert_not_called()
                self.assertFalse((p/'cmd-001.json').exists())

    def test_cancel_during_decision_prevents_publication(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)/'exchange'
            p.mkdir()
            atomic_json(p/'obs-001.json', {'sequence': 1})
            def cancel(obs, *, timeout):
                self.assertGreater(timeout, 0)
                self.assertLessEqual(timeout, 2)
                (p/'abort').touch()
                return DECISION, {'usage': {}}
            s = Mock(total_tokens=0)
            s.decide.side_effect = cancel
            with self.assertRaises(TimeoutError):
                operate(p, s, max_wall=2)
            self.assertFalse((p/'cmd-001.json').exists())

    def test_tool_attempt_rejected(self):
        bad=json.dumps({"type":"item.completed","item":{"type":"command_execution"}})
        with self.assertRaises(RuntimeError):parse_events(event_stream(DECISION)+"\n"+bad)
    def test_missing_receipt_rejected(self):
        with self.assertRaises(RuntimeError):parse_events('{"type":"thread.started","thread_id":"'+THREAD+'"}')

if __name__ == "__main__":unittest.main()
