# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-INTELLIGENCE/gpu/text3d"), str(root / "BOGOM-CORE/v2")]

import body_local_pilot
import object_mount
import solids


class NofollowMkdirAndFchmodTests(unittest.TestCase):
    def test_solids_write_obj_rejects_symlink_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "real_obj"
            real.mkdir()
            link = base / "link_obj"
            link.symlink_to(real)
            parts = [["box", 0, 0, 0, 1, 1, 1, 0, 0, 0]]
            with self.assertRaisesRegex(ValueError, "Недопустимый каталог"):
                solids.write_obj(parts, link)
            self.assertEqual(list(real.iterdir()), [])

    def test_body_local_pilot_uses_nofollow_fchmod_not_path_chmod(self):
        src = (root / "BOGOM-CORE/v2/body_local_pilot.py").read_text(encoding="utf-8")
        self.assertNotIn("path.chmod(0o600)", src)
        self.assertIn("O_NOFOLLOW", src)
        self.assertIn("fchmod", src)

    def test_object_mount_uses_nofollow_fchmod_not_path_chmod(self):
        src = (root / "BOGOM-CORE/v2/object_mount.py").read_text(encoding="utf-8")
        self.assertNotIn("path.chmod(0o600)", src)
        self.assertIn("O_NOFOLLOW", src)
        self.assertIn("fchmod", src)


if __name__ == "__main__":
    unittest.main()
