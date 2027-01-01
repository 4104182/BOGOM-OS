import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class PopenCleanupGuardTests(unittest.TestCase):
    def test_pilot_reaps_killed_process(self):
        src = (REPO_ROOT / "tools/behavior/pilot.py").read_text(encoding="utf-8")
        self.assertIn("proc.kill()", src)
        after_kill = src.split("proc.kill()", 1)[1].split("if proc.returncode", 1)[0]
        self.assertIn("proc.wait(", after_kill, "pilot.py must reap process with proc.wait() after proc.kill()")

    def test_behavior_run_waits_with_timeout_and_kills_on_hang(self):
        src = (REPO_ROOT / "tools/behavior/run.py").read_text(encoding="utf-8")
        measure_src = src.split("def measure(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("finally:", measure_src, "tools/behavior/run.py measure() must have finally cleanup")
        self.assertIn("wait(timeout=", measure_src, "tools/behavior/run.py measure() must call wait(timeout=...)")
        self.assertIn("proc.kill()", measure_src, "tools/behavior/run.py measure() must kill hung process")


if __name__ == "__main__":
    unittest.main()
