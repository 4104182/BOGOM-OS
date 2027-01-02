# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-CORE/v2")]

import device_topology


class DeviceTopologyGuardTests(unittest.TestCase):
    def test_linux_usb_reads_valid_and_rejects_oversized_or_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            port = base / "1-1"
            port.mkdir()
            (port / "devnum").write_text("42\n", encoding="ascii")
            self.assertEqual(device_topology._linux_usb(base), [("1-1", "42")])

            (port / "devnum").write_text("1" * 128, encoding="ascii")
            with self.assertRaises(ValueError):
                device_topology._linux_usb(base)

            real = base / "real_devnum"
            real.write_text("7\n", encoding="ascii")
            (port / "devnum").unlink()
            (port / "devnum").symlink_to(real)
            with self.assertRaises((OSError, ValueError)):
                device_topology._linux_usb(base)

    def test_linux_displays_reads_valid_and_rejects_symlink_edid(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            conn = base / "card0-DP-1"
            conn.mkdir()
            (conn / "status").write_text("connected\n", encoding="ascii")
            edid_bytes = b"\x00" * 128
            (conn / "edid").write_bytes(edid_bytes)
            rows = device_topology._linux_displays(base)
            self.assertEqual(rows, [("card0-DP-1", hashlib.sha256(edid_bytes).hexdigest())])

            real = base / "real_edid"
            real.write_bytes(b"\x01" * 128)
            (conn / "edid").unlink()
            (conn / "edid").symlink_to(real)
            with self.assertRaises((OSError, ValueError)):
                device_topology._linux_displays(base)

            (conn / "edid").unlink()
            if hasattr(os, "mkfifo"):
                os.mkfifo(conn / "edid")
                with self.assertRaises((OSError, ValueError)):
                    device_topology._linux_displays(base)


if __name__ == "__main__":
    unittest.main()
