# SPDX-License-Identifier: AGPL-3.0-only
"""Reproduce a virtual comparison with a new, temporary learning journal."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "BOGOM-INTELLIGENCE"))


def prepare(folder):
    """Run one curriculum, its plan and both skill checks on the local CPU."""
    from curriculum import MAX_GOALS
    from long_term import MAX_TRIES
    from reasoning_memory import BATCHES, BODIES, Reasoning
    from skill_library import RUNNING, Skills

    skills = Skills(folder)
    horizon = skills.horizon
    for _ in range(1 + MAX_GOALS):
        if not horizon.course.step()["queue"]:
            break
    else:
        raise RuntimeError("The curriculum did not finish within its budget")

    # One initial step, one probe per body, then compose, validate and transfer.
    for _ in range(1 + len(BODIES) + 3 * MAX_TRIES):
        plan = horizon.step()
        if plan and plan["status"] != "working":
            break
    if not plan or plan["status"] != "verified":
        raise RuntimeError("No verified comparison plan")

    for _ in range(1 + len(RUNNING)):
        skill = skills.step()
        if skill and skill["stage"] not in RUNNING:
            break
    if not skill or not skill["active"]:
        raise RuntimeError("No validated comparison skill")

    reasoning = Reasoning(folder)
    for _ in range(len(BODIES) * (1 + len(BATCHES))):
        if not reasoning.step():
            break
    _, states, _ = reasoning.history()
    if any(not states.get(body, {}).get("active") for body in BODIES):
        raise RuntimeError("Missing validated methods for a virtual body")


def main():
    parser = argparse.ArgumentParser(
        description="Learn from scratch on the CPU and print one virtual comparison as JSON.",
        epilog="Samples follow the seed in order. The choice is zero-based or null if deferred. "
               "All journals are temporary. No physical commands are issued.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--seed", type=int, default=1000000000,
                        help="First sample number, from 1000000000 through 1999999999")
    parser.add_argument("--count", type=int, choices=(2, 3), default=2,
                        help="Number of samples")
    parser.add_argument("--criterion", choices=("compression", "shift", "balanced", "planned"),
                        default="balanced", help="Response to compare under load")
    args = parser.parse_args()
    if not 10**9 <= args.seed < 2 * 10**9:
        parser.error("--seed must be between 1000000000 and 1999999999")

    from comparison_cycle import Comparison

    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        prepare(folder)
        session = Comparison(folder)
        report = session.run(args.seed, args.count, args.criterion)
        if report["command_ready"] is not False or report["status"] not in ("verified", "defer"):
            raise RuntimeError("Unexpected virtual comparison result")
        if Comparison(folder).latest() != report:
            raise RuntimeError("The reopened journal does not match the comparison")
    print(json.dumps(report, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
