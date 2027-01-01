#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Argent test harness.

Runs the full suite in one command:

    python3 run_tests.py            # core unit tests + UI compile check
    python3 run_tests.py --core     # core unit tests only
    python3 run_tests.py --ui       # UI compile check only

The core tests are stdlib-only unittest. The suite includes offscreen UI
smoke tests (tests/test_ui_smoke.py) that skip cleanly where PySide6 is
missing and construct every window/dialog where it is installed (CI).
The second phase only BYTE-COMPILES every source file: it catches syntax
errors without PySide6 but is NOT a UI test.
"""

from __future__ import annotations

import faulthandler
import py_compile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# On a hard crash (SIGSEGV & co) print the Python traceback so the CI log
# shows which test was running instead of a bare exit-code 139.
faulthandler.enable(all_threads=True)


def run_core() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py")
    count = suite.countTestCases()
    if count == 0:
        print("CORE  FAIL: zero tests discovered — refusing to report success")
        return 1
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


def run_ui() -> int:
    print("-" * 70)
    print("Compile check: all argent sources")
    print("-" * 70)
    failed = []
    count = 0
    for path in sorted((ROOT / "argent").rglob("*.py")):
        count += 1
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as e:
            failed.append((path.name, str(e)))
            print(f"FAIL  {path.relative_to(ROOT)}")
    if not failed:
        print(f"OK    {count} files compile cleanly")
        return 0
    for name, err in failed:
        print(f"  {name}: {err}")
    return 1


def main() -> int:
    args = set(sys.argv[1:])
    unknown = args - {"--core", "--ui"}
    if unknown:
        print(f"Unknown option(s): {' '.join(sorted(unknown))}")
        print("Usage: python3 run_tests.py [--core | --ui]")
        return 2
    if "--core" in args and "--ui" in args:
        print("Nothing to run: --core and --ui together disable both phases.")
        return 2
    results = []
    if "--ui" not in args:
        results.append(("core", run_core()))
    if "--core" not in args:
        results.append(("compile", run_ui()))
    print("=" * 70)
    for name, code in results:
        print(f"{name.upper():8}  {'PASS' if code == 0 else 'FAIL'}")
    return 1 if any(c for _, c in results) else 0


if __name__ == "__main__":
    sys.exit(main())
