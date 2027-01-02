# SPDX-License-Identifier: AGPL-3.0-only
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / name) for name in (
    "BOGOM-CORE/v2",
    "BOGOM-INTELLIGENCE/gpu/text3d",
    "BOGOM-MOTION",
)]

import desktop_dialogue
import stage_source


class CoreBoundedNofollowReadTests(unittest.TestCase):
    def _write_status(self, home: Path, payload: bytes) -> Path:
        status_path = home / "Library/Application Support/BOGOM/CORE-v2/health/panel-status.json"
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_bytes(payload)
        return status_path

    def test_desktop_status_accepts_valid_fresh_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            payload = json.dumps({
                "schema": "bogom.core.panel-status/v1",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "state": "ready",
                "queue": 3,
            }).encode("utf-8")
            self._write_status(home, payload)
            with mock.patch.object(Path, "home", return_value=home):
                self.assertEqual(
                    desktop_dialogue.status(),
                    "Ядро работает. Задач в очереди — 3. Оболочка работает без SOUL.",
                )

    def test_desktop_status_rejects_oversized_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            oversized = json.dumps({
                "schema": "bogom.core.panel-status/v1",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "state": "ready",
                "queue": 1,
                "pad": "x" * 4096,
            }).encode("utf-8")
            self._write_status(home, oversized)
            with mock.patch.object(Path, "home", return_value=home):
                self.assertEqual(
                    desktop_dialogue.status(),
                    "Нет свежего отчёта от службы ядра. Рабочий стол доступен.",
                )

    def test_desktop_status_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            real = home / "real.json"
            real.write_text(json.dumps({
                "schema": "bogom.core.panel-status/v1",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "state": "ready",
                "queue": 2,
            }), encoding="utf-8")
            health = home / "Library/Application Support/BOGOM/CORE-v2/health"
            health.mkdir(parents=True, exist_ok=True)
            link = health / "panel-status.json"
            link.symlink_to(real)
            with mock.patch.object(Path, "home", return_value=home):
                self.assertEqual(
                    desktop_dialogue.status(),
                    "Нет свежего отчёта от службы ядра. Рабочий стол доступен.",
                )

            link.unlink()
            if hasattr(os, "mkfifo"):
                os.mkfifo(link)
                with mock.patch.object(Path, "home", return_value=home):
                    self.assertEqual(
                        desktop_dialogue.status(),
                        "Нет свежего отчёта от службы ядра. Рабочий стол доступен.",
                    )

    def test_stage_source_bounded_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "manifest.json"
            target.write_bytes(b"{}")
            link = base / "manifest-link.json"
            link.symlink_to(target)
            with self.assertRaises((OSError, ValueError)):
                stage_source._bounded(link, 64)

            if hasattr(os, "mkfifo"):
                fifo = base / "manifest.fifo"
                os.mkfifo(fifo)
                with self.assertRaises((OSError, ValueError)):
                    stage_source._bounded(fifo, 64)


if __name__ == "__main__":
    unittest.main()
