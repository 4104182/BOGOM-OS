import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "BOGOM-CORE/v2"))
sys.path.insert(0, str(REPO_ROOT / "BOGOM-INTELLIGENCE/gpu/text3d"))

import core_release
import solids


class TempAndPopenCleanupTests(unittest.TestCase):
    def test_core_release_select_unlinks_temp_on_replace_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch("core_release.os.replace", side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    core_release._select(root, {"active": "a" * 64, "previous": None})
            self.assertEqual(list(root.iterdir()), [])

    def test_solids_write_obj_unlinks_temp_on_write_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            bad_pts = [(0.0, 0.0, "not-a-float")]
            with mock.patch.object(solids, "mesh", return_value=(bad_pts, [])):
                with self.assertRaises(TypeError):
                    solids.write_obj([], folder)
            self.assertEqual(list(folder.iterdir()), [])

    def test_macos_test_scripts_cleanup_popen(self):
        for rel in ("tools/macos/test_bundle.py", "tools/macos/test_shapes.py"):
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("finally:", src, f"{rel} must clean up Popen in finally")
            self.assertIn("TimeoutExpired", src, f"{rel} must handle wait timeout")
            self.assertIn(".kill()", src, f"{rel} must kill hung child")
            self.assertIn("stdout.close()", src, f"{rel} must close stdout pipe")


if __name__ == "__main__":
    unittest.main()
