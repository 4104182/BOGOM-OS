# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-CORE/v2")]

from adapt_inventory import _tcp_listener_count


class AdaptInventoryNofollowTests(unittest.TestCase):
    def test_tcp_listener_count_valid_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "tcp"
            p.write_bytes(
                b"  sl  local_address rem_address   st\n"
                b"   0: 0100007F:1F90 00000000:0000 0A\n"
                b"   1: 0100007F:1F91 0100007F:9999 01\n"
            )
            self.assertEqual(_tcp_listener_count(p), 1)

    def test_tcp_listener_count_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "real_tcp"
            target.write_bytes(
                b"  sl  local_address rem_address   st\n"
                b"   0: 0100007F:1F90 00000000:0000 0A\n"
            )
            link = base / "link_tcp"
            link.symlink_to(target)
            self.assertIsNone(_tcp_listener_count(link))

            if hasattr(os, "mkfifo"):
                fifo = base / "fifo_tcp"
                os.mkfifo(fifo)
                self.assertIsNone(_tcp_listener_count(fifo))


if __name__ == "__main__":
    unittest.main()
