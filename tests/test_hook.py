import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hook.py"


def _event(payload):
    return json.dumps({"type": "event_msg", "payload": payload})


class HookTests(unittest.TestCase):
    def _run_hook(self, counts, *args, force=False):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            transcript = tmp_path / "rollout.jsonl"
            lines = [_event({"type": "task_started"})]
            for count in counts:
                lines.append(_event({
                    "type": "token_count",
                    "info": {"last_token_usage": {
                        "reasoning_output_tokens": count,
                    }},
                }))
            transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

            log = tmp_path / "hook.log"
            env = os.environ.copy()
            env["C516_HOOK_LOG"] = str(log)
            if force:
                env["C516_FORCE_EMIT"] = "1"
            else:
                env.pop("C516_FORCE_EMIT", None)

            result = subprocess.run(
                [sys.executable, str(HOOK), *args],
                input=json.dumps({
                    "session_id": "test-session",
                    "transcript_path": str(transcript),
                }),
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )
            records = [
                json.loads(line)
                for line in log.read_text(encoding="utf-8").splitlines()
            ]
            return result, records

    def test_stop_warns_user_on_exact_516(self):
        result, records = self._run_hook([1034, 516], "stop")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        output = json.loads(result.stdout)
        self.assertEqual(set(output), {"systemMessage"})
        self.assertIn("exactly 516 tokens", output["systemMessage"])
        self.assertEqual(records[0]["counts"], [1034, 516])
        self.assertTrue(records[0]["emitted"])

    def test_stop_is_silent_for_healthy_turn(self):
        result, records = self._run_hook([1034, 1552], "stop")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(records[0]["truncated"], [])
        self.assertFalse(records[0]["emitted"])

    def test_retired_submit_invocation_never_emits(self):
        result, records = self._run_hook([516])

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(records[0]["ignored"])
        self.assertFalse(records[0]["emitted"])

    def test_force_emit_cannot_reactivate_retired_submit_hook(self):
        submit_result, _ = self._run_hook([1034], force=True)
        stop_result, _ = self._run_hook([1034], "stop", force=True)

        self.assertEqual(submit_result.stdout, "")
        self.assertIn("systemMessage", json.loads(stop_result.stdout))


if __name__ == "__main__":
    unittest.main()
