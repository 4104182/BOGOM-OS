import ast
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_FILES = (
    "BOGOM-INTELLIGENCE/body_memory.py",
    "BOGOM-INTELLIGENCE/concept_memory.py",
    "BOGOM-INTELLIGENCE/curriculum_memory.py",
    "BOGOM-INTELLIGENCE/experiment_memory.py",
    "BOGOM-INTELLIGENCE/inquiry_memory.py",
    "BOGOM-INTELLIGENCE/long_term.py",
    "BOGOM-INTELLIGENCE/skill_library.py",
    "BOGOM-INTELLIGENCE/transfer_library.py",
    "BOGOM-INTELLIGENCE/world_memory.py",
)


def _load_experiment_memory():
    path = REPO_ROOT / "BOGOM-INTELLIGENCE" / "experiment_memory.py"
    stub = types.ModuleType("causal_study")
    for name in ("Experiment", "Station", "Measurement", "SCHEMA", "FACTORS", "OUTPUTS", "RESOLUTION"):
        setattr(stub, name, object())
    prev = sys.modules.get("causal_study")
    sys.modules["causal_study"] = stub
    try:
        spec = importlib.util.spec_from_file_location("_test_experiment_memory", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if prev is None:
            sys.modules.pop("causal_study", None)
        else:
            sys.modules["causal_study"] = prev


class IntelligencePrivateFileGuardTests(unittest.TestCase):
    def test_no_path_touch_calls_in_storage_modules(self):
        offenders = []
        for rel in TARGET_FILES:
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "touch":
                    offenders.append(f"{rel}:{node.lineno}")
        self.assertEqual(offenders, [], f"Found unsafe Path.touch() calls: {offenders}")

    def test_experiment_memory_checks_symlink_before_mkdir(self):
        src = (REPO_ROOT / "BOGOM-INTELLIGENCE" / "experiment_memory.py").read_text(encoding="utf-8")
        symlink_pos = src.find("if folder.is_symlink() or path.is_symlink():")
        mkdir_pos = src.find("folder.mkdir(")
        self.assertGreater(symlink_pos, 0)
        self.assertGreater(mkdir_pos, symlink_pos)

    def test_concept_memory_checks_parent_symlink(self):
        src = (REPO_ROOT / "BOGOM-INTELLIGENCE" / "concept_memory.py").read_text(encoding="utf-8")
        self.assertIn("self.path.parent.is_symlink()", src)

    def test_ensure_private_file_enforces_mode_0600_and_rejects_symlink_and_fifo(self):
        mod = _load_experiment_memory()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Creates new file with 0o600 even under permissive umask.
            created = root / "new.sqlite3"
            old_umask = os.umask(0o000)
            try:
                mod._ensure_private_file(created, "unsafe")
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE(created.lstat().st_mode), 0o600)

            # Tightens pre-existing permissive regular file via fchmod.
            existing = root / "existing.sqlite3"
            existing.write_bytes(b"")
            os.chmod(existing, 0o644)
            mod._ensure_private_file(existing, "unsafe")
            self.assertEqual(stat.S_IMODE(existing.lstat().st_mode), 0o600)

            # Rejects symlink without modifying target mode.
            target = root / "target.txt"
            target.write_text("keep", encoding="utf-8")
            os.chmod(target, 0o644)
            link = root / "link.sqlite3"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "unsafe"):
                mod._ensure_private_file(link, "unsafe")
            self.assertEqual(stat.S_IMODE(target.lstat().st_mode), 0o644)

            # Rejects FIFO non-blocking.
            if hasattr(os, "mkfifo"):
                fifo = root / "fifo.sqlite3"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    mod._ensure_private_file(fifo, "unsafe")


if __name__ == "__main__":
    unittest.main()
