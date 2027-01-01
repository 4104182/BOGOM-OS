# SPDX-License-Identifier: AGPL-3.0-only
"""Run the standard CORE suite in isolated processes, one module per process."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
# Долгие учебные циклы запускаем первыми. Список задаёт только порядок.
SLOW = ("test_reasoning", "test_created_skills", "test_comparison_cycle",
        "test_execution_review", "test_independent_probe", "test_execution_dialogue",
        "test_long_term", "test_curriculum")


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def inventory():
    loader = unittest.TestLoader()
    tests = loader.discover(str(TESTS))
    if loader.errors:
        raise SystemExit("\n".join(loader.errors))
    modules = defaultdict(list)
    for case in cases(tests):
        modules[type(case).__module__].append(case.id())
    if not modules:
        raise SystemExit("No tests discovered")
    return modules


def worker(module):
    # Отдельный интерпретатор и временный каталог для каждого журнала.
    sys.path.insert(0, str(TESTS))
    suite = unittest.TestLoader().loadTestsFromName(module)
    expected = json.load(sys.stdin, parse_constant=_reject_json_constant)
    if sorted(case.id() for case in cases(suite)) != sorted(expected):
        raise SystemExit(f"{module}: isolated discovery differs from the full suite")
    result = unittest.TextTestRunner(verbosity=2, durations=3).run(suite)
    if not result.wasSuccessful() or result.testsRun != len(expected):
        raise SystemExit(1)


def run(module, expected):
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as work:
        try:
            proc = subprocess.run(
                [sys.executable, "-IB", str(Path(__file__).resolve()), "--module", module],
                cwd=ROOT, env=dict(os.environ, TMPDIR=work, TEMP=work, TMP=work),
                input=json.dumps(expected, allow_nan=False), encoding="utf-8", stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=600)
        except subprocess.TimeoutExpired as exc:
            return False, (exc.stdout or b"").decode(errors="replace") + "\nTimeout after 600 seconds", 600
    return proc.returncode == 0, proc.stdout, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--module", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.module:
        worker(args.module)
        return
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    modules = inventory()
    started = time.monotonic()
    failures = []
    order = sorted(modules, key=lambda m: (SLOW.index(m) if m in SLOW else len(SLOW), -len(modules[m])))
    total = sum(map(len, modules.values()))
    print(f"{total} tests in {len(order)} modules, {args.jobs} workers", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        pending = {pool.submit(run, name, modules[name]): name for name in order}
        for i, future in enumerate(as_completed(pending), 1):
            name = pending[future]
            ok, output, seconds = future.result()
            if not ok:
                failures.append(name)
            status = "OK" if ok else "FAILED"
            print(f"::group::{i}/{len(order)} {name} {status} {seconds:.1f}s", flush=True)
            print(output.rstrip())
            print("::endgroup::", flush=True)
    if failures:
        raise SystemExit("Failed modules: " + ", ".join(sorted(failures)))
    print(f"OK: {total} tests in {time.monotonic() - started:.1f}s")


if __name__ == "__main__":
    main()
