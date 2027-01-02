# SPDX-License-Identifier: AGPL-3.0-only
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "BOGOM-INTELLIGENCE")]

import prior
from spatial_decoder import Decoder


class PriorAndDecoderNofollowGuardTests(unittest.TestCase):
    def _valid_prior_bytes(self):
        counts = [0] * 32768
        counts[0] = 128
        doc = {
            "schema": prior.FORMAT,
            "steps": 128,
            "episodes": 1,
            "counts": counts,
        }
        doc["checksum"] = prior.digest(doc)
        return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def test_prior_read_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "prior.json"
            target.write_bytes(self._valid_prior_bytes())
            self.assertEqual(prior.read(target)["episodes"], 1)

            link = base / "prior-link.json"
            link.symlink_to(target)
            with self.assertRaises((OSError, ValueError)):
                prior.read(link)

            if hasattr(os, "mkfifo"):
                fifo = base / "prior.fifo"
                os.mkfifo(fifo)
                with self.assertRaises((OSError, ValueError)):
                    prior.read(fifo)

    def test_decoder_init_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "model.json"
            target.write_text(json.dumps({"format": "bogom-sdf-1"}), encoding="utf-8")
            link = base / "model-link.json"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "model file|invalid|symlink|regular"):
                Decoder(link)

            if hasattr(os, "mkfifo"):
                fifo = base / "model.fifo"
                os.mkfifo(fifo)
                with self.assertRaises((OSError, ValueError)):
                    Decoder(fifo)


if __name__ == "__main__":
    unittest.main()
