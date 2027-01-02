# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-CONNECTORS/ROS2")]

from virtual_lab import load_object


def _sample_points(count=128):
    data = bytearray()
    for i in range(count):
        x = (i % 8) * 0.01
        y = ((i // 8) % 8) * 0.01
        z = (i // 64) * 0.01
        data.extend(struct.pack("<fff", x, y, z))
    return bytes(data)


class VirtualLabLoadObjectGuardTests(unittest.TestCase):
    def test_load_object_accepts_valid_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "obj.xyz"
            path.write_bytes(_sample_points(128))
            loaded = load_object(path, 0.1, -0.2)
            self.assertEqual(len(loaded["local"]), 128)
            self.assertEqual(loaded["center"][:2], (0.1, -0.2))

    def test_load_object_rejects_oversized_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.xyz"
            path.write_bytes(b"\x00" * (65536 * 12 + 12))
            with self.assertRaisesRegex(ValueError, "input size"):
                load_object(path, 0.0, 0.0)

    def test_load_object_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "real.xyz"
            target.write_bytes(_sample_points(128))
            link = base / "link.xyz"
            link.symlink_to(target)
            with self.assertRaises((OSError, ValueError)):
                load_object(link, 0.0, 0.0)

            if hasattr(os, "mkfifo"):
                fifo = base / "pipe.xyz"
                os.mkfifo(fifo)
                with self.assertRaises((OSError, ValueError)):
                    load_object(fifo, 0.0, 0.0)


if __name__ == "__main__":
    unittest.main()
