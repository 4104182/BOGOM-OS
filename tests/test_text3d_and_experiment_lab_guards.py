# SPDX-License-Identifier: AGPL-3.0-only
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(root / "BOGOM-INTELLIGENCE/gpu/text3d"),
    str(root / "BOGOM-CONNECTORS/ROS2"),
]

import experiment_lab
import text3d


def _sample_xyz(count=128):
    buf = bytearray()
    for i in range(count):
        buf.extend(struct.pack("<fff", (i % 8) * 0.01, ((i // 8) % 8) * 0.01, (i // 64) * 0.01))
    return bytes(buf)


class Text3dAndExperimentLabGuardTests(unittest.TestCase):
    def test_text3d_load_name_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "shape.json"
            target.write_text(json.dumps({"seed": 0, "parts": []}), encoding="utf-8")
            link = base / "shape-link.json"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "Локальная форма"):
                text3d.load_name(link)

            if hasattr(os, "mkfifo"):
                fifo = base / "shape.fifo"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "Локальная форма"):
                    text3d.load_name(fifo)

    def test_text3d_remember_creates_private_file_and_rejects_symlink_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_umask = os.umask(0o000)
            try:
                text3d.remember(base, "тест", '{"seed":0,"parts":[]}')
            finally:
                os.umask(old_umask)
            saved = text3d.named(base, "тест")
            self.assertEqual(stat.S_IMODE(saved.lstat().st_mode), 0o600)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_dir = base / "real_names"
            real_dir.mkdir()
            (base / "names").symlink_to(real_dir)
            with self.assertRaisesRegex(ValueError, "Недопустимый каталог"):
                text3d.remember(base, "тест", '{"seed":0,"parts":[]}')

    def test_experiment_lab_load_points_bounded_and_nofollow(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            valid = base / "object.xyz"
            valid.write_bytes(_sample_xyz(128))
            pts = experiment_lab.load_points(valid)
            self.assertEqual(len(pts), 128)

            big = base / "big.xyz"
            big.write_bytes(b"\x00" * (65536 * 12 + 12))
            with self.assertRaisesRegex(ValueError, "bad scan"):
                experiment_lab.load_points(big)

            link = base / "link.xyz"
            link.symlink_to(valid)
            with self.assertRaises((OSError, ValueError)):
                experiment_lab.load_points(link)

            if hasattr(os, "mkfifo"):
                fifo = base / "pipe.xyz"
                os.mkfifo(fifo)
                with self.assertRaises((OSError, ValueError)):
                    experiment_lab.load_points(fifo)


if __name__ == "__main__":
    unittest.main()
