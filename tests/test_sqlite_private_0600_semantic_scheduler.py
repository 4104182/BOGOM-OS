# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-INTELLIGENCE"), str(root / "BOGOM-CORE/v2")]

from local_scheduler import Scheduler
from semantic_memory import Meanings


class SqlitePrivate0600Tests(unittest.TestCase):
    def test_semantic_memory_enforces_0600_and_rejects_fifo_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_umask = os.umask(0o000)
            try:
                store = Meanings(base)
                with store.transaction(write=True):
                    pass
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE(store.path.lstat().st_mode), 0o600)

            # Pre-existing permissive file is tightened to 0o600.
            os.chmod(store.path, 0o644)
            with store.transaction(write=True):
                pass
            self.assertEqual(stat.S_IMODE(store.path.lstat().st_mode), 0o600)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            if hasattr(os, "mkfifo"):
                store = Meanings(base)
                os.mkfifo(store.path)
                with self.assertRaisesRegex(ValueError, "unsafe memory path"):
                    with store.transaction(write=True):
                        pass

    def test_local_scheduler_enforces_0600_and_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "queue.sqlite3"
            old_umask = os.umask(0o000)
            try:
                Scheduler(db_path, capacity=1)
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            os.chmod(db_path, 0o644)
            Scheduler(db_path, capacity=1)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            target = Path(tmp) / "real.sqlite3"
            target.write_bytes(b"")
            link = Path(tmp) / "link.sqlite3"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "unsafe scheduler path"):
                Scheduler(link, capacity=1)


if __name__ == "__main__":
    unittest.main()
