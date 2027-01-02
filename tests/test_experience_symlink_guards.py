"""Regression tests for symlinked directories/files in experience.snapshot."""
from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD_PATH = ROOT / "BOGOM-INTELLIGENCE" / "experience.py"
SPEC = importlib.util.spec_from_file_location("bogom_experience", MOD_PATH)
assert SPEC and SPEC.loader
experience = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(experience)


def _create_sqlite(path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE t (k INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO t (k) VALUES (1)")


class ExperienceSymlinkGuardTests(unittest.TestCase):
    def test_snapshot_rejects_symlinked_parent_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "outside"
            _create_sqlite(outside / "experience-v1.sqlite3")
            desktop = base / "desktop"
            desktop.mkdir()
            (desktop / "intelligence").symlink_to(outside)
            with self.assertRaises(ValueError):
                experience.snapshot(desktop, base / "backups")

    def test_snapshot_rejects_symlinked_desktop_and_backups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "real"
            real.mkdir()
            link = base / "link"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                experience.snapshot(link, base / "backups")
            with self.assertRaises(ValueError):
                experience.snapshot(real, link)

    def test_snapshot_backs_up_regular_experience_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            desktop = base / "desktop"
            _create_sqlite(desktop / "intelligence" / "experience-v1.sqlite3")
            target = experience.snapshot(desktop, base / "backups")
            self.assertIsNotNone(target)
            self.assertTrue((target / "manifest.json").is_file())
            self.assertTrue((target / "intelligence" / "experience-v1.sqlite3").is_file())


if __name__ == "__main__":
    unittest.main()
