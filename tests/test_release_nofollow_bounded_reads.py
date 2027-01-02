# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-CORE/v2")]

import core_release
import signed_release


class ReleaseNofollowBoundedReadTests(unittest.TestCase):
    def test_external_policy_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "policy.json"
            target.write_text(
                json.dumps({"key": "a" * 64, "minimum": 1}),
                encoding="utf-8",
            )
            link = base / "policy-link.json"
            link.symlink_to(target)
            args = argparse.Namespace(command="status", trust_key=None, trust_floor=None)
            with self.assertRaisesRegex(ValueError, "invalid_external_policy"):
                signed_release.external_policy(link, None, args)

            if hasattr(os, "mkfifo"):
                fifo = base / "policy.fifo"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "invalid_external_policy"):
                    signed_release.external_policy(fifo, None, args)

    def test_core_release_selected_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertIsNone(core_release.selected(base))

            target = base / "real.json"
            target.write_text(
                json.dumps({"active": "a" * 64, "previous": None}),
                encoding="utf-8",
            )
            sel = base / "selection.json"
            sel.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "invalid_selection"):
                core_release.selected(base)

            sel.unlink()
            if hasattr(os, "mkfifo"):
                os.mkfifo(sel)
                with self.assertRaisesRegex(ValueError, "invalid_selection"):
                    core_release.selected(base)

    def test_core_release_selected_reads_valid_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            doc = {"active": "b" * 64, "previous": None}
            (base / "selection.json").write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(core_release.selected(base), doc)

    def test_verified_tree_rejects_oversized_source_without_unbounded_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            slot = Path(tmp) / "slot"
            src = slot / "src"
            src.mkdir(parents=True)
            data = b"print('ok')\n"
            svc = src / core_release.SERVICE
            svc.parent.mkdir(parents=True, exist_ok=True)
            svc.write_bytes(data)
            manifest = {
                "format": "bogom.core.source-stage/v1",
                "archive_sha256": "c" * 64,
                "files": {core_release.SERVICE.as_posix(): hashlib.sha256(data).hexdigest()},
            }
            mbytes = json.dumps(manifest).encode("utf-8")
            (slot / "manifest.json").write_bytes(mbytes)
            pin = hashlib.sha256(mbytes).hexdigest()
            self.assertEqual(core_release._verified_tree(slot, pin), src)


if __name__ == "__main__":
    unittest.main()
