# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-CORE/v2")]

from body_diaries import BodyDiaries
from local_execution import OperationJournal


class CoreSqlitePrivate0600Tests(unittest.TestCase):
    def test_operation_journal_enforces_0600_and_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ops.sqlite3"
            old_umask = os.umask(0o000)
            try:
                OperationJournal(db_path)
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            os.chmod(db_path, 0o644)
            OperationJournal(db_path)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            link = Path(tmp) / "ops-link.sqlite3"
            link.symlink_to(db_path)
            with self.assertRaisesRegex(ValueError, "unsafe operation journal path"):
                OperationJournal(link)

            if hasattr(os, "mkfifo"):
                fifo = Path(tmp) / "ops.fifo"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "unsafe operation journal path"):
                    OperationJournal(fifo)

    def test_body_diaries_enforces_0600_and_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "diaries.sqlite3"
            old_umask = os.umask(0o000)
            try:
                BodyDiaries(db_path)
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            os.chmod(db_path, 0o644)
            BodyDiaries(db_path)
            self.assertEqual(stat.S_IMODE(db_path.lstat().st_mode), 0o600)

            link = Path(tmp) / "diaries-link.sqlite3"
            link.symlink_to(db_path)
            with self.assertRaisesRegex(ValueError, "unsafe diary path"):
                BodyDiaries(link)

            if hasattr(os, "mkfifo"):
                fifo = Path(tmp) / "diaries.fifo"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "unsafe diary path"):
                    BodyDiaries(fifo)


if __name__ == "__main__":
    unittest.main()
