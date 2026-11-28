"""Modern Web Guidance stays wired into the frontend path: design names guides, tdd and build workers
retrieve them, review checks for them, and the profile template carries the browser policy.

Run: python -I -m unittest discover tests
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = "npx -y modern-web-guidance@latest"


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as f:
        return f.read()


class ModernWebGuidance(unittest.TestCase):
    def test_each_frontend_step_calls_the_cli(self):
        for skill, command in (("ckore-design", "search"), ("ckore-tdd", "retrieve"),
                               ("ckore-build", "retrieve"), ("ckore-review", "legacy-scan")):
            self.assertRegex(read(f"skills/{skill}/SKILL.md"), re.escape(CLI) + r"[^\n]*\b" + command, skill)

    def test_the_worker_brief_carries_the_guides(self):
        brief = read("skills/ckore-build/SKILL.md").split("```")[1]
        self.assertIn("Guides", brief)
        self.assertIn(CLI + " retrieve", brief)

    def test_review_keeps_its_two_agent_budget(self):
        self.assertIn("two subagents, one pass", read("skills/ckore-review/SKILL.md"))

    def test_prototype_and_the_profile_template_mention_it(self):
        self.assertIn("Modern Web Guidance", read("skills/ckore-prototype/SKILL.md"))
        self.assertIn("## Browser support", read("profiles/TEMPLATE.md"))
        self.assertIn("Baseline Widely available", read("profiles/TEMPLATE.md"))

    def test_the_documented_permission_rule_is_scoped(self):
        self.assertIn(f"Bash({CLI} *)", read("README.md"))
        out = subprocess.run(["git", "-C", REPO, "grep", "-nIE", r"(Bash|PowerShell)\(npx( -y)? ?\*\)", "--", ".", ":!tests"],
                             capture_output=True, text=True)
        # 1 is git grep's "no match"; anything else means a hit or that the check didn't run
        self.assertEqual((out.returncode, out.stdout), (1, ""), "a bare npx permission rule is documented")


if __name__ == "__main__":
    unittest.main()
