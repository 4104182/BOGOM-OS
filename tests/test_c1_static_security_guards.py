"""Permanent C1/C2 static AST security guards for BOGOM-OS."""

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_PARTS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", ".pytest_cache"}
HTTP_FUNCS = {"urlopen", "get", "post", "put", "delete", "patch", "head", "request", "options"}
SUBP_FUNCS = {"run", "call", "check_call", "check_output"}
UNSAFE_CALLS = {
    "eval",
    "exec",
    "pickle.loads",
    "pickle.load",
    "marshal.loads",
    "marshal.load",
    "yaml.load",
    "yaml.unsafe_load",
}
HARDENED_FILES = (
    # C1
    "BOGOM-ADAPT/cell/learner.py",
    "tools/behavior/run.py",
    "tools/ci_scope.py",
    "tools/learning_demo.py",
    "tools/public_check.py",
    # C2
    "tools/showcase.py",
    "BOGOM-CORE/v2/body_diaries.py",
    "BOGOM-INTELLIGENCE/transfer_library.py",
    "BOGOM-CORE/v2/desktop_dialogue.py",
    "BOGOM-INTELLIGENCE/execution_memory.py",
    "BOGOM-MEMORY/v2/object_memory.py",
    "BOGOM-INTELLIGENCE/comparison_cycle.py",
    "BOGOM-INTELLIGENCE/curriculum_memory.py",
    "BOGOM-INTELLIGENCE/gpu/text3d/text3d.py",
    "BOGOM-INTELLIGENCE/inner_goals.py",
    "BOGOM-INTELLIGENCE/inquiry_memory.py",
    "BOGOM-INTELLIGENCE/object_profiles.py",
    "BOGOM-CONNECTORS/ROS2/inquiry_lab.py",
    "BOGOM-CORE/v2/core_release.py",
    "BOGOM-INTELLIGENCE/concept_memory.py",
)


def _call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parts = []
        cur = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _active_python_files():
    files = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_PARTS for part in rel.parts):
            continue
        if "tests" in rel.parts or path.name.startswith("test_") or path.name.endswith("_test.py"):
            continue
        files.append(path)
    return files


class TestC1StaticSecurityGuards(unittest.TestCase):
    def test_hardened_files_have_bounded_subprocess_and_json_parse_constant(self):
        missing = []
        for rel in HARDENED_FILES:
            path = ROOT / rel
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = _call_name(node.func)
                kws = {kw.arg for kw in node.keywords if kw.arg}
                if fn in {f"subprocess.{x}" for x in SUBP_FUNCS} and "timeout" not in kws:
                    missing.append(f"{rel}:{node.lineno}:{fn} missing timeout")
                if fn in {"json.loads", "json.load"} and "parse_constant" not in kws:
                    missing.append(f"{rel}:{node.lineno}:{fn} missing parse_constant")
        self.assertEqual(missing, [], f"Hardened file regression: {missing}")

    def test_repo_wide_no_unbounded_subprocess_http_or_unsafe_dynamic_calls(self):
        subp_no_to = []
        http_no_to = []
        unsafe_hits = []
        for path in _active_python_files():
            rel = path.relative_to(ROOT)
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(rel))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = _call_name(node.func)
                kws = {kw.arg for kw in node.keywords if kw.arg}
                if fn in {f"subprocess.{x}" for x in SUBP_FUNCS} and "timeout" not in kws:
                    subp_no_to.append(f"{rel}:{node.lineno}:{fn}")
                if (
                    fn.startswith("urllib.request.urlopen")
                    or (fn.startswith("requests.") and fn.split(".")[-1] in HTTP_FUNCS)
                    or (fn.startswith("httpx.") and fn.split(".")[-1] in HTTP_FUNCS)
                ) and "timeout" not in kws:
                    http_no_to.append(f"{rel}:{node.lineno}:{fn}")
                if fn in UNSAFE_CALLS and not (fn == "yaml.load" and "Loader" in kws):
                    unsafe_hits.append(f"{rel}:{node.lineno}:{fn}")
        self.assertEqual(subp_no_to, [], f"subprocess call missing timeout: {subp_no_to}")
        self.assertEqual(http_no_to, [], f"HTTP call missing timeout: {http_no_to}")
        self.assertEqual(unsafe_hits, [], f"Unsafe call found: {unsafe_hits}")
