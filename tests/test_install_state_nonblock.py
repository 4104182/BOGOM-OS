import ast
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
V2_DIR = REPO_ROOT / "BOGOM-CORE" / "v2"


def _load_install_state():
    spec = importlib.util.spec_from_file_location("bogom_install_state_test", V2_DIR / "install_state.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_body_adapt_demo():
    added = False
    if str(V2_DIR) not in sys.path:
        sys.path.insert(0, str(V2_DIR))
        added = True
    try:
        import body_adapt_demo
        return body_adapt_demo
    finally:
        if added and str(V2_DIR) in sys.path:
            sys.path.remove(str(V2_DIR))


class InstallStateNonblockAndTempCleanupTests(unittest.TestCase):
    def test_install_state_lock_open_includes_o_nonblock(self):
        src = (V2_DIR / "install_state.py").read_text(encoding="utf-8")
        tree = ast.parse(src, filename="install_state.py")
        found = False
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "os"
                    and node.func.attr == "open"
                    and len(node.args) >= 2):
                flags_src = ast.unparse(node.args[1])
                self.assertIn("O_NONBLOCK", flags_src)
                self.assertIn("O_NOFOLLOW", flags_src)
                self.assertIn("O_CLOEXEC", flags_src)
                found = True
        self.assertTrue(found, "os.open call not found in install_state.py")

    def test_installation_lease_rejects_fifo_and_passes_o_nonblock(self):
        mod = _load_install_state()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.chmod(root, 0o700)
            lock_path = root / ".core.lock"
            os.mkfifo(lock_path, 0o600)
            observed_flags = []
            real_open = os.open

            def spy_open(path, flags, *args, **kwargs):
                observed_flags.append(flags)
                return real_open(path, flags, *args, **kwargs)

            with mock.patch("os.open", side_effect=spy_open):
                with self.assertRaises(mod.StateIncompatible):
                    mod.InstallationLease(root)

            self.assertEqual(len(observed_flags), 1)
            if hasattr(os, "O_NONBLOCK"):
                self.assertTrue(observed_flags[0] & os.O_NONBLOCK)

    def test_installation_lease_acquire_busy_and_close(self):
        mod = _load_install_state()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.chmod(root, 0o700)
            lease = mod.InstallationLease(root)
            try:
                with self.assertRaises(mod.InstallationBusy):
                    mod.InstallationLease(root)
            finally:
                lease.close()
            lease2 = mod.InstallationLease(root)
            lease2.close()

    def test_save_order_clears_tmp_and_guards_unlink(self):
        body_adapt_demo = _load_body_adapt_demo()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "recipe.order"
            with mock.patch.object(Path, "unlink") as spy_unlink:
                body_adapt_demo.BodyAdaptFixture._save_order(target, "RGB")
            self.assertEqual(target.read_text(encoding="ascii"), "RGB")
            spy_unlink.assert_not_called()

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "recipe.order"
            with mock.patch("os.replace", side_effect=RuntimeError("replace boom")),                  mock.patch.object(Path, "unlink", side_effect=OSError("cleanup boom")):
                with self.assertRaisesRegex(RuntimeError, "replace boom"):
                    body_adapt_demo.BodyAdaptFixture._save_order(target, "RGB")


if __name__ == "__main__":
    unittest.main()
