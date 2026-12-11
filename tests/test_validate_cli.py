#!/usr/bin/env python3
"""validate.py takes no options but -h/--help, and rejects anything else before it checks.

    python3 tests/test_validate_cli.py
"""

import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "validate.py")


def run(*argv):
    return subprocess.run([sys.executable, TOOL, *argv], cwd=REPO, capture_output=True, text=True)


class Arguments(unittest.TestCase):
    def test_help_prints_usage_runs_no_check_and_exits_0(self):
        for flag in ("--help", "-h"):
            done = run(flag)
            self.assertEqual(done.returncode, 0, flag)
            self.assertIn("usage:", done.stdout)
            self.assertNotIn("OK", done.stdout.splitlines()[0] if done.stdout else "")
            self.assertFalse([line for line in done.stdout.splitlines() if line.startswith("OK")])

    def test_an_unknown_argument_exits_2_before_any_check(self):
        for argv in (("--nope",), ("plugins",), ("--check",)):
            done = run(*argv)
            self.assertEqual(done.returncode, 2, argv)
            self.assertIn("usage:", done.stderr)
            self.assertEqual(done.stdout, "")

    def test_no_argument_still_runs_the_whole_validation(self):
        done = run()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r"(?m)^OK")


if __name__ == "__main__":
    unittest.main()
