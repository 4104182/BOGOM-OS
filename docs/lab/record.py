# SPDX-License-Identifier: AGPL-3.0-only
"""Export the public alpha.3 simulation as JSON. No user state is read.

From this repository, point the exporter at a clean, extracted alpha.3:
python3 -IB docs/lab/record.py path/to/BOGOM-OS > replay.json
Use CPython 3.12. All measurements are in millimetres.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

SEED = 1_000_000_000
VERSION = "2.1.0-alpha.3"


def record(root):
    if json.loads((root / "versions.json").read_text(), parse_constant=_reject_json_constant)["version"] != VERSION:
        raise ValueError("This replay requires BOGOM OS " + VERSION)
    sys.path.insert(0, str(root / "tools"))
    from compare_samples import prepare
    from comparison_cycle import Comparison
    from inquiry_fixture import ContactCell
    from reasoning_bench import UNITS
    from skill_composition import LIMIT

    with tempfile.TemporaryDirectory() as work:
        journal = Path(work)
        prepare(journal)
        session = Comparison(journal)
        compression = session.run(SEED, 3, "compression")
        if Comparison(journal).latest() != compression:
            raise RuntimeError("The simulation did not survive a restart")
        shift = session.revisit(compression["series"], "shift")
        # Export just the geometry and measurements behind the two answers.
        event = session._read()
        preview = event["preview"]
        order = preview["order"]
        samples = []
        for i, obj in enumerate(preview["objects"]):
            cloud = ContactCell(order[0], SEED + i, "display").points
            # The public fixture places 32 vertices around each elliptical ring.
            rings = [[round(1000 * p[k], 6) for p, k in
                      ((cloud[j], 0), (cloud[j + 8], 1), (cloud[j], 2))]
                     for j in range(0, len(cloud), 32)]
            samples.append(dict(id=obj["id"], size_mm=obj["size_mm"], rings_mm=rings))

        result = dict(version=VERSION, seed=SEED, bodies=order, samples=samples, trials={})
        for report in (compression, shift):
            key = report["criterion"]
            if report["command_ready"] or report["hardware"] or report["objects"] != preview["objects"]:
                raise RuntimeError("Expected the same virtual samples")
            rows = {}
            for body in order:
                proposals = preview["models"][body]
                pairs = event["facts"][body]
                rows[body] = [
                    [abs(model["values"][key]), *(abs(check["values"][key]) for check in pair)]
                    for model, pair in zip(proposals, pairs, strict=True)
                ]
            fields = ("proposal", "observed", "choice", "reason", "status")
            result["trials"][key] = dict(
                margin_mm=UNITS[key] * LIMIT,
                readings_mm=rows,
                result={field: report[field] for field in fields},
            )
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Extracted public alpha.3 root")
    print(json.dumps(record(parser.parse_args().source.resolve()), indent=2, allow_nan=False))
