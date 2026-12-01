"""Run the whole suite in parallel, each test module in a process of its own.

    cd cli && uv run --locked python tests/run.py [-j JOBS] [-v] [MODULE ...]

`python -m unittest discover -s tests` runs the same tests one after the other.
This runs each `tests/test_*.py` in a worker process, all at once, so the run
takes as long as its slowest worker. A module of many slow tests is split into
shards (SHARDS): worker `i` of `n` runs every `n`th test of the module. Nothing a
test changes in a process (the environment, the working directory, a patched
module) reaches another worker. The output of a worker that passes is not shown;
one that fails is shown whole. The exit code is 1 when any worker failed.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import unittest
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CLI = TESTS.parent
# Modules whose tests are slow enough, in sum, to be the longest worker.
SHARDS = {
    "test_workflow_commands": 4,
    "test_repo_commands": 3,
    "test_selfupdate": 2,
    "test_migration": 2,
    "test_theme_apply": 2,
    "test_theme_local": 3,
    "test_theme_commands": 2,
}
SUMMARY = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
SKIPPED = re.compile(r"skipped=(\d+)")


def run_shard(module: str, index: int, count: int) -> int:
    """The worker: every `count`th test of `module`, from number `index`."""
    sys.path[:0] = [str(CLI), str(TESTS)]
    loaded = unittest.defaultTestLoader.loadTestsFromName(module)
    tests = list(_flatten(loaded))
    chosen = unittest.TestSuite(tests[index::count])
    result = unittest.TextTestRunner(stream=sys.stderr, buffer=False).run(chosen)
    return 0 if result.wasSuccessful() else 1


def _flatten(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _flatten(test)
        else:
            yield test


def run_module(path: Path, index: int, count: int) -> tuple[Path, int, str, float]:
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, __file__, "--shard", f"{path.stem}:{index}:{count}"],
        cwd=CLI,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    return path, done.returncode, done.stderr + done.stdout, time.monotonic() - start


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="time every module"
    )
    parser.add_argument("--shard", help=argparse.SUPPRESS)
    parser.add_argument("modules", nargs="*", help="module names, such as test_merge")
    args = parser.parse_args()
    if args.shard:
        module, index, count = args.shard.split(":")
        return run_shard(module, int(index), int(count))

    found = sorted(TESTS.glob("test_*.py"), key=lambda p: -p.stat().st_size)
    if args.modules:
        wanted = {name.removesuffix(".py") for name in args.modules}
        found = [p for p in found if p.stem in wanted]
        unknown = wanted - {p.stem for p in found}
        if unknown:
            print(f"no such test module: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2

    start = time.monotonic()
    tests = skipped = 0
    failed: list[tuple[Path, str]] = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [
            pool.submit(run_module, p, i, SHARDS.get(p.stem, 1))
            for p in found
            for i in range(SHARDS.get(p.stem, 1))
        ]
        for future in as_completed(jobs):
            path, code, output, seconds = future.result()
            if args.verbose:
                print(f"{seconds:6.2f}s {path.stem}", file=sys.stderr)
            ran = SUMMARY.search(output)
            tests += int(ran.group(1)) if ran else 0
            skips = SKIPPED.search(output)
            skipped += int(skips.group(1)) if skips else 0
            if code != 0 or not ran:
                failed.append((path, output))
    for path, output in sorted(failed):
        print(f"{'=' * 70}\n{path.name}\n{output}", file=sys.stderr)
    seconds = time.monotonic() - start
    note = f" (skipped={skipped})" if skipped else ""
    print(
        f"\nRan {tests} tests in {len(found)} modules in {seconds:.3f}s",
        file=sys.stderr,
    )
    if failed:
        print(
            f"FAILED: {', '.join(sorted(p.stem for p, _ in failed))}", file=sys.stderr
        )
        return 1
    print(f"OK{note}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
