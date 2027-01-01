import ast
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _iter_non_test_py_files():
    for path in sorted(REPO_ROOT.rglob("*.py")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        parts = rel.split("/")
        name = parts[-1]
        if (
            "tests" in parts[:-1]
            or "test" in parts[:-1]
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name.endswith("_tests.py")
            or name.endswith("-tests.py")
        ):
            continue
        yield rel, path


def _is_os_call(node: ast.AST, attr: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == attr
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "os"
    )


def _block_has_unguarded_unlink(stmts) -> bool:
    for stmt in stmts:
        if isinstance(stmt, ast.Try):
            catches = any(
                h.type is None
                or (isinstance(h.type, ast.Name) and h.type.id in ("OSError", "Exception", "BaseException"))
                or (
                    isinstance(h.type, ast.Tuple)
                    and any(
                        isinstance(e, ast.Name) and e.id in ("OSError", "Exception", "BaseException")
                        for e in h.type.elts
                    )
                )
                for h in stmt.handlers
            )
            if not catches and _block_has_unguarded_unlink(stmt.body):
                return True
            if _block_has_unguarded_unlink(stmt.orelse) or _block_has_unguarded_unlink(stmt.finalbody):
                return True
            continue
        if isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)):
            if _block_has_unguarded_unlink(stmt.body) or _block_has_unguarded_unlink(getattr(stmt, "orelse", [])):
                return True
            continue
        for node in ast.walk(stmt):
            if _is_os_call(node, "unlink"):
                return True
    return False


class OsOpenFdopenUnlinkGuardTests(unittest.TestCase):
    def test_repo_os_open_uses_o_nofollow(self):
        violations = []
        for rel, path in _iter_non_test_py_files():
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
            for node in ast.walk(tree):
                if _is_os_call(node, "open") and len(node.args) >= 2:
                    if "O_NOFOLLOW" not in ast.unparse(node.args[1]):
                        violations.append(f"{rel}:{node.lineno}")
        self.assertEqual(violations, [], f"os.open missing O_NOFOLLOW: {violations}")

    def test_repo_os_unlink_in_finally_guarded(self):
        violations = []
        for rel, path in _iter_non_test_py_files():
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Try) and node.finalbody:
                    if _block_has_unguarded_unlink(node.finalbody):
                        violations.append(f"{rel}:{node.lineno}")
        self.assertEqual(violations, [], f"unguarded os.unlink in finally: {violations}")

    def test_fixed_files_guard_os_fdopen(self):
        targets = [
            "BOGOM-PACKAGES/virtual_marker_package.py",
            "BOGOM-CORE/v2/panel_status.py",
        ]
        violations = []
        for rel in targets:
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            lines = src.splitlines()
            for node in ast.walk(tree):
                if _is_os_call(node, "fdopen"):
                    win = "\n".join(lines[max(0, node.lineno - 1):min(len(lines), node.lineno + 6)])
                    if "except BaseException:" not in win or "os.close(" not in win:
                        violations.append(f"{rel}:{node.lineno}")
        self.assertEqual(violations, [], f"os.fdopen missing BaseException close-guard: {violations}")


if __name__ == "__main__":
    unittest.main()
