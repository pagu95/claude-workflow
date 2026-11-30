"""The red-first guard keeps its own copy of the analyzer's patterns. Run: python -I tests/test_red_first_patterns.py"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("TEST_FILE", "SOURCE_EXT", "TEST_CMD", "FAIL_TEXT")


def load(name, *parts):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *parts))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PatternParity(unittest.TestCase):
    def test_patterns_match_the_analyzer(self):
        guard = load("red_first_guard", "hooks", "red_first_guard.py")
        analyzer = load("analyze", "skills", "ckore-retro", "analyze.py")
        for name in NAMES:
            self.assertEqual(getattr(guard, name).pattern, getattr(analyzer, name).pattern, name)


if __name__ == "__main__":
    unittest.main()
