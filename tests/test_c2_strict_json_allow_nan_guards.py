import ast
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_FILES = (
    REPO_ROOT / Path('BOGOM-CONNECTORS', 'ROS2', 'observer.py'),
    REPO_ROOT / Path('BOGOM-CONNECTORS', 'ROS2', 'virtual_lab.py'),
    REPO_ROOT / Path('BOGOM-CONNECTORS', 'virtual_room.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'adapt_simulator.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'auto_adapt_boot.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'body_adapt_demo.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'body_diaries.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'build_neutral.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'core_release.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'corectl.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'desktop_presence.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'device_topology.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'local_core.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'local_execution.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'loopback_status.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'object_sensor_fixture.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'panel_status.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'plan_calendar.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'presence_budget.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'self_model_demo.py'),
    REPO_ROOT / Path('BOGOM-CORE', 'v2', 'stage_source.py'),
    REPO_ROOT / Path('BOGOM-INTELLIGENCE', 'body_language.py'),
)


class BogomStrictJsonAllowNanTests(unittest.TestCase):
    def test_target_files_disallow_nan(self):
        violations = []
        for path in TARGET_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "json"
                    and node.func.attr in ("dump", "dumps")
                ):
                    kws = {k.arg: k.value for k in node.keywords if k.arg is not None}
                    if "allow_nan" not in kws or not (
                        isinstance(kws["allow_nan"], ast.Constant) and kws["allow_nan"].value is False
                    ):
                        rel = path.relative_to(REPO_ROOT)
                        violations.append(f"{rel}:{node.lineno}: json.{node.func.attr}")
        self.assertEqual(violations, [], f"Missing allow_nan=False: {violations}")


if __name__ == "__main__":
    unittest.main()
