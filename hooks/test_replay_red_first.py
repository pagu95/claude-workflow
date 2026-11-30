"""Tests for replay_red_first.py. Run: python -I hooks/test_replay_red_first.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "replay_red_first.py")


def tool_use(id, name, **tool_input):
    return {"type": "assistant", "cwd": "/r", "message": {"content": [
        {"type": "tool_use", "id": id, "name": name, "input": tool_input}]}}


def tool_result(id, text, is_error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": id, "content": text, "is_error": is_error}]}}


class Replay(unittest.TestCase):
    def test_first_source_edit_of_a_builder_is_one_block(self):
        with tempfile.TemporaryDirectory() as d:
            main = os.path.join(d, "abcdef123456.jsonl")
            sub = os.path.join(d, "abcdef123456", "subagents")
            os.makedirs(sub)
            with open(main, "w") as f:
                f.write(json.dumps(tool_use("m1", "Read", file_path="x.py")) + "\n")
            lines = [tool_use("t1", "Edit", file_path="src/a.py"),
                     tool_use("t2", "Bash", command="pytest -q"),
                     tool_result("t2", "1 passed")]
            with open(os.path.join(sub, "agent-1.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(x) for x in lines) + "\n")
            with open(os.path.join(sub, "agent-1.meta.json"), "w") as f:
                json.dump({"agentType": "ckore-builder"}, f)
            done = subprocess.run([sys.executable, "-I", SCRIPT, main], capture_output=True,
                                  text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("abcdef12 ckore-builder source=1 blocks=1", done.stdout)
        self.assertIn("total ckore-builder threads=1 source=1 blocks=1", done.stdout)
        self.assertNotIn("a.py", done.stdout)


if __name__ == "__main__":
    unittest.main()
