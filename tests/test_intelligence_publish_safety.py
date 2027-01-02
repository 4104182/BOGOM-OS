import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
MOD_DIR = REPO / "BOGOM-INTELLIGENCE"
if str(MOD_DIR) not in sys.path:
    sys.path.insert(0, str(MOD_DIR))
MOD_PATH = MOD_DIR / "intelligence.py"
SPEC = importlib.util.spec_from_file_location("bogom_intelligence_mod", MOD_PATH)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class _Dummy:
    def __init__(self, folder: Path, summary=None):
        self.folder = folder
        self.pid = os.getpid()
        self._summary = summary or {"state": "ready"}

    def summary(self):
        return self._summary


class IntelligencePublishSafetyTests(unittest.TestCase):
    def test_publish_writes_mode_0600_atomically(self):
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            dummy = _Dummy(folder, {"state": "ok"})
            MOD.Intelligence.publish(dummy)
            target = folder / "status.json"
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"state": "ok"})
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertFalse((folder / f".status-{dummy.pid}").exists())

    def test_publish_rejects_symlink_folder_and_target(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            real = base / "real"
            real.mkdir()
            link = base / "link"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                MOD.Intelligence.publish(_Dummy(link))

            outside = base / "outside.json"
            outside.write_text("keep", encoding="utf-8")
            (real / "status.json").symlink_to(outside)
            with self.assertRaises(ValueError):
                MOD.Intelligence.publish(_Dummy(real))
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_publish_refuses_symlink_temp_and_cleans_on_error(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            folder = base / "state"
            folder.mkdir()
            outside = base / "outside.json"
            outside.write_text("keep", encoding="utf-8")
            tmp = folder / f".status-{os.getpid()}"
            tmp.symlink_to(outside)
            with self.assertRaises(OSError):
                MOD.Intelligence.publish(_Dummy(folder))
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep")
            tmp.unlink()

            dummy = _Dummy(folder, {"bad": float("nan")})
            with self.assertRaises(ValueError):
                MOD.Intelligence.publish(dummy)
            self.assertFalse(tmp.exists())
            self.assertFalse((folder / "status.json").exists())


if __name__ == "__main__":
    unittest.main()
