"""Unified Verification Runner for HydraDesk Control (WP-5).

Usage:
    python tests/run_all.py --all
    python tests/run_all.py --unit
    python tests/run_all.py --integration
    python tests/run_all.py --e2e
    python tests/run_all.py --unit --integration -v
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
import time
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = PROJECT_ROOT / "tests"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@dataclass
class SuiteSummary:
    name: str
    tests_run: int
    passed: int
    failed: int
    errors: int
    skipped: int
    duration_s: float

    @property
    def ok(self) -> bool:
        return self.failed == 0 and self.errors == 0


def run_suite(name: str, directory: Path, verbosity: int = 2, failfast: bool = False) -> SuiteSummary:
    print(f"\n{'=' * 78}")
    print(f"  RUNNING SUITE: {name.upper()} ({directory.relative_to(PROJECT_ROOT)})")
    print(f"{'=' * 78}")
    start = time.perf_counter()

    if not directory.is_dir():
        print(f"[WARN] Suite directory missing: {directory}")
        return SuiteSummary(name=name, tests_run=0, passed=0, failed=0, errors=1, skipped=0, duration_s=0.0)

    loader = unittest.TestLoader()
    suite = loader.discover(
        start_dir=str(directory),
        pattern="test_*.py",
        top_level_dir=str(PROJECT_ROOT),
    )

    runner = unittest.TextTestRunner(
        stream=sys.stdout,
        verbosity=verbosity,
        failfast=failfast,
    )
    result = runner.run(suite)
    elapsed = time.perf_counter() - start

    run_cnt = result.testsRun
    fail_cnt = len(result.failures)
    err_cnt = len(result.errors)
    skip_cnt = len(result.skipped)
    pass_cnt = max(0, run_cnt - fail_cnt - err_cnt - skip_cnt)

    return SuiteSummary(
        name=name,
        tests_run=run_cnt,
        passed=pass_cnt,
        failed=fail_cnt,
        errors=err_cnt,
        skipped=skip_cnt,
        duration_s=elapsed,
    )


def print_summary_table(summaries: list[SuiteSummary]) -> None:
    print(f"\n{'=' * 78}")
    print("  HydraDesk CONTROL AUTOMATED VERIFICATION SUMMARY")
    print(f"{'=' * 78}")
    header = f"{'SUITE':<16} {'RUN':>6} {'PASS':>6} {'FAIL':>6} {'ERR':>6} {'SKIP':>6} {'TIME(s)':>9}  {'STATUS'}"
    print(header)
    print("-" * len(header))

    tot_run = tot_pass = tot_fail = tot_err = tot_skip = 0
    tot_time = 0.0
    for s in summaries:
        tot_run += s.tests_run
        tot_pass += s.passed
        tot_fail += s.failed
        tot_err += s.errors
        tot_skip += s.skipped
        tot_time += s.duration_s
        status = "PASS" if s.ok else "FAIL"
        print(
            f"{s.name:<16} {s.tests_run:>6} {s.passed:>6} {s.failed:>6} "
            f"{s.errors:>6} {s.skipped:>6} {s.duration_s:>9.2f}  {status}"
        )

    print("-" * len(header))
    overall = "PASS" if (tot_fail == 0 and tot_err == 0 and tot_run > 0) else "FAIL"
    print(
        f"{'TOTAL':<16} {tot_run:>6} {tot_pass:>6} {tot_fail:>6} "
        f"{tot_err:>6} {tot_skip:>6} {tot_time:>9.2f}  {overall}"
    )
    print(f"{'=' * 78}\n")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(description="HydraDesk Control Unified Test Runner")
    parser.add_argument("--unit", action="store_true", help="Run unit test suite (tests/unit)")
    parser.add_argument("--integration", action="store_true", help="Run live integration suite (tests/integration)")
    parser.add_argument("--e2e", action="store_true", help="Run Playwright GUI E2E suite (tests/e2e)")
    parser.add_argument("--all", action="store_true", help="Run all suites (default if no flag given)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose unittest output")
    parser.add_argument("--failfast", action="store_true", help="Stop on first failure")
    args = parser.parse_args(argv)

    run_all = args.all or not (args.unit or args.integration or args.e2e)
    targets: list[tuple[str, Path]] = []
    if run_all or args.unit:
        targets.append(("unit", TESTS_DIR / "unit"))
    if run_all or args.integration:
        targets.append(("integration", TESTS_DIR / "integration"))
    if run_all or args.e2e:
        targets.append(("e2e", TESTS_DIR / "e2e"))

    verbosity = 2 if args.verbose else 2
    summaries: list[SuiteSummary] = []
    for name, path in targets:
        summary = run_suite(name, path, verbosity=verbosity, failfast=args.failfast)
        summaries.append(summary)
        if args.failfast and not summary.ok:
            break

    print_summary_table(summaries)

    any_failed = any(not s.ok for s in summaries) or sum(s.tests_run for s in summaries) == 0
    return 1 if any_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
