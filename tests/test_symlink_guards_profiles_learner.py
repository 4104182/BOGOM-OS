# SPDX-License-Identifier: AGPL-3.0-only
"""Regression tests: refuse symlinked parents/targets in object_profiles and learner."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "BOGOM-INTELLIGENCE"),
    str(ROOT / "BOGOM-ADAPT" / "cell"),
]

import object_profiles
import learner


class SymlinkGuardTests(unittest.TestCase):
    def test_object_profiles_refuses_symlink_dir_and_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            real_dir = base / "real"
            real_dir.mkdir()
            sym_dir = base / "sym"
            sym_dir.symlink_to(real_dir)

            with self.assertRaises(ValueError):
                object_profiles.save(sym_dir, [])
            with self.assertRaises(ValueError):
                object_profiles.read(sym_dir)

            target_dir = base / "target"
            target_dir.mkdir()
            outside = base / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            (target_dir / object_profiles.NAME).symlink_to(outside)

            with self.assertRaises(ValueError):
                object_profiles.save(target_dir, [])
            with self.assertRaises(ValueError):
                object_profiles.read(target_dir)

    def test_learner_refuses_symlink_parent_and_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            real_dir = base / "real"
            real_dir.mkdir()
            sym_dir = base / "sym"
            sym_dir.symlink_to(real_dir)

            with self.assertRaises(ValueError):
                learner.write_state(sym_dir / "state.json", {"k": 1})
            with self.assertRaises(ValueError):
                learner.read_state(sym_dir / "state.json", "t")

            outside = base / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            sym_file = real_dir / "state.json"
            sym_file.symlink_to(outside)

            with self.assertRaises(ValueError):
                learner.write_state(sym_file, {"k": 1})
            with self.assertRaises(ValueError):
                learner.read_state(sym_file, "t")


if __name__ == "__main__":
    unittest.main()
