"""Tests for red_first_guard.py. Run: python -I hooks/test_red_first_guard.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "red_first_guard.py")


class RedFirstGuard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def run_hook(self, payload):
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        env = dict(os.environ, CLAUDE_RED_FIRST_GUARD_STATE=self.dir.name)
        done = subprocess.run([sys.executable, "-I", HOOK], input=raw, capture_output=True,
                              text=True, encoding="utf-8", env=env)
        return done.returncode, done.stderr

    def edit(self, path, agent="a1", tool="Edit", cwd="C:\\r"):
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
                 "tool_input": {"file_path": path}, "cwd": cwd}
        if agent:
            event["agent_id"] = agent
        return event

    def failed(self, command, agent="a1"):
        return {"session_id": "s1", "hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                "tool_input": {"command": command}, "agent_id": agent, "cwd": "C:\\r",
                "error": "Exit code 1\nF\r\n=====\r\nFAIL: test_y (test_fail.T.test_y)\r\n",
                "is_interrupt": False}

    def passed(self, command, agent="a1"):
        return {"session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Bash",
                "tool_input": {"command": command}, "agent_id": agent, "cwd": "C:\\r",
                "tool_response": {"stdout": "OK\n", "stderr": "", "interrupted": False,
                                  "isImage": False, "noOutputExpected": False}}

    def log(self):
        try:
            with open(os.path.join(self.dir.name, "runs.jsonl"), encoding="utf-8") as f:
                return [json.loads(line) for line in f]
        except OSError:
            return []

    def state(self, agent="a1"):
        with open(os.path.join(self.dir.name, "s1", agent + ".json"), encoding="utf-8") as f:
            return json.load(f)

    def test_source_edit_before_any_test_is_blocked_once(self):
        code, err = self.run_hook(self.edit("src/a.ts"))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Blocked (L38): "))
        self.assertIn("see it fail first", err)
        self.assertEqual(self.run_hook(self.edit("src/a.ts"))[0], 0)
        self.assertEqual([r["fired"] for r in self.log()], ["block", "resend"])
        self.assertEqual(self.log()[0]["path"], "c:/r/src/a.ts")

    def test_test_file_edit_arms_and_passes(self):
        self.assertEqual(self.run_hook(self.edit("src/a.spec.ts"))[0], 0)
        self.assertTrue(self.state()["armed"])

    def test_main_thread_passes(self):
        self.assertEqual(self.run_hook(self.edit("src/a.ts", agent=None))[0], 0)

    def test_non_code_and_exempt_pass(self):
        for path in ["README.md", "x.scss", "vite.config.ts", "types.d.ts", "tests/helpers/make.ts",
                     "fixtures/a.ts", "scripts/seed-demo.ts", "migrations/0061_x.ts"]:
            with self.subTest(path=path):
                self.assertEqual(self.run_hook(self.edit(path))[0], 0)
        self.assertEqual(self.log(), [])

    def test_source_named_like_an_exemption_is_still_source(self):
        for path in ["src/utils/helpers/price.ts", "src/seedRandom.ts", "lib/reseed.py", "src/mocks.ts"]:
            with self.subTest(path=path):
                self.assertEqual(self.run_hook(self.edit(path))[0], 2)

    def test_parent_folder_names_above_cwd_do_not_count(self):
        # a repo checked out under C:\tests\helpers\ is still a repo: its src/ is source
        cwd = "C:\\tests\\helpers\\repo"
        self.assertEqual(self.run_hook(self.edit("src/a.ts", cwd=cwd))[0], 2)
        self.assertEqual(self.run_hook(self.edit("C:\\tests\\helpers\\repo\\src\\b.ts", cwd=cwd))[0], 2)

    def test_same_file_two_spellings_is_one_block(self):
        self.assertEqual(self.run_hook(self.edit("C:\\r\\src\\a.ts"))[0], 2)
        self.assertEqual(self.run_hook(self.edit("c:/r/src/a.ts"))[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/a.ts"))[0], 0)
        self.assertEqual([r["fired"] for r in self.log()], ["block", "resend"])

    def test_agents_do_not_share_state(self):
        self.assertEqual(self.run_hook(self.edit("src/a.ts", agent="a1"))[0], 2)
        self.assertEqual(self.run_hook(self.edit("src/a.ts", agent="a2"))[0], 2)

    def test_red_run_lets_source_edit_pass(self):
        self.assertEqual(self.run_hook(self.edit("tests/test_a.py"))[0], 0)
        self.assertEqual(self.run_hook(self.failed("python -m pytest tests"))[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 0)
        self.assertEqual([r["fired"] for r in self.log()], [None])

    def test_failure_before_any_test_edit_is_not_red(self):
        self.assertEqual(self.run_hook(self.failed("pytest"))[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 2)

    def test_passing_run_clears_red(self):
        self.run_hook(self.edit("tests/test_a.py"))
        self.run_hook(self.failed("pytest"))
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 0)
        self.assertEqual(self.run_hook(self.passed("pytest"))[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/b.py"))[0], 2)

    def test_non_test_command_changes_nothing(self):
        self.run_hook(self.edit("tests/test_a.py"))
        self.run_hook(self.failed("npm run build"))
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 2)
        self.run_hook(self.failed("pytest"))
        self.run_hook(self.passed("npm run build"))
        self.assertEqual(self.run_hook(self.edit("src/b.py"))[0], 0)

    def test_unknown_runner_blocks_then_resend(self):
        self.run_hook(self.edit("tests/test_a.py"))
        self.assertEqual(self.run_hook(self.failed("make check"))[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 2)
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 0)
        self.assertEqual([r["fired"] for r in self.log()], ["block", "resend"])

    def test_malformed_shell_results_never_crash(self):
        self.run_hook(self.edit("tests/test_a.py"))
        event = self.passed("pytest")
        event["tool_response"] = "3 failed"
        self.assertEqual(self.run_hook(event)[0], 0)
        self.assertEqual(self.run_hook(self.edit("src/a.py"))[0], 0)
        del event["tool_response"]
        self.assertEqual(self.run_hook(event)[0], 0)
        event["tool_input"] = "x"
        self.assertEqual(self.run_hook(event)[0], 0)

    def test_bad_input_passes(self):
        self.assertEqual(self.run_hook("not json")[0], 0)
        self.assertEqual(self.run_hook({"agent_id": "a1", "tool_name": "Edit"})[0], 0)
        self.assertEqual(self.run_hook({"agent_id": "a1", "hook_event_name": "PreToolUse",
                                        "tool_name": "Edit", "tool_input": "x"})[0], 0)
        os.makedirs(os.path.join(self.dir.name, "s1"))
        with open(os.path.join(self.dir.name, "s1", "a1.json"), "w") as f:
            f.write("{corrupt")
        self.assertEqual(self.run_hook(self.edit("src/a.ts"))[0], 0)


if __name__ == "__main__":
    unittest.main()
