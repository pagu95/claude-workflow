"""Tests for the fire logs of review_guard.py and brief_guard.py. Run: python -I hooks/test_fire_log.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class FireLog(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)

    def run_hook(self, name, tool_input, session="s1"):
        event = {"session_id": session, "tool_name": "Agent", "tool_input": tool_input}
        env = dict(os.environ, CLAUDE_HOOK_STATE_ROOT=self.root.name)
        return subprocess.run([sys.executable, "-I", os.path.join(HERE, name + "_guard.py")],
                              input=json.dumps(event), capture_output=True, text=True,
                              encoding="utf-8", env=env).returncode

    def lines(self, hook):
        try:
            with open(os.path.join(self.root.name, hook, "runs.jsonl"), encoding="utf-8") as f:
                return [json.loads(line) for line in f]
        except OSError:
            return []

    def test_review_block_and_pass_are_counted(self):
        self.assertEqual(self.run_hook("review", {"description": "review PR 12", "prompt": "diff", "model": "opus"}), 2)
        self.assertEqual(self.run_hook("review", {"description": "map the repo", "prompt": "p", "model": "sonnet"}), 0)
        self.assertEqual([l["kind"] for l in self.lines("review-guard")], ["block", "pass"])

    def test_brief_kinds_and_fields(self):
        self.assertEqual(self.run_hook("brief", {"description": "lookup", "prompt": "p"}), 2)
        self.assertEqual(self.run_hook("brief", {"description": "Hat spec: x", "prompt": "p", "model": "sonnet"}), 2)
        self.assertEqual(self.run_hook("brief", {"description": "lookup", "prompt": "p", "model": "sonnet"}), 0)
        got = self.lines("brief-guard")
        self.assertEqual([l["kind"] for l in got], ["block-model", "block-claude-md", "pass"])
        self.assertEqual((got[2]["model"], got[2]["session"], got[0]["model"]), ("sonnet", "s1", None))

    def test_no_text_is_recorded(self):
        self.run_hook("review", {"description": "secret-desc review PR", "prompt": "secret-prompt diff"})
        with open(os.path.join(self.root.name, "review-guard", "runs.jsonl"), encoding="utf-8") as f:
            raw = f.read()
        self.assertNotIn("secret", raw)

    def test_unwritable_root_does_not_change_the_decision(self):
        blocker = os.path.join(self.root.name, "file")
        open(blocker, "w").close()
        env = dict(os.environ, CLAUDE_HOOK_STATE_ROOT=blocker)
        event = {"tool_name": "Agent", "tool_input": {"description": "review PR 1", "prompt": "diff"}}
        done = subprocess.run([sys.executable, "-I", os.path.join(HERE, "review_guard.py")],
                              input=json.dumps(event), capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
