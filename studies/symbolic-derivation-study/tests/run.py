"""Stdlib test runner (pytest is not installable here, PEP 668).

Discovers test_*.py in this directory, runs every top-level `test_*` function,
prints a summary, and exits non-zero on any failure. Test files also work under
pytest unchanged.

Usage:  python3 tests/run.py [substring-filter]
"""
import importlib.util
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_module(path):
    name = "logistest_" + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    filt = sys.argv[1] if len(sys.argv) > 1 else ""
    files = sorted(
        os.path.join(HERE, f)
        for f in os.listdir(HERE)
        if f.startswith("test_") and f.endswith(".py")
    )
    passed = failed = 0
    failures = []
    for path in files:
        mod = load_module(path)
        for attr in sorted(dir(mod)):
            if not attr.startswith("test_"):
                continue
            if filt and filt not in attr and filt not in os.path.basename(path):
                continue
            fn = getattr(mod, attr)
            if not callable(fn):
                continue
            label = f"{os.path.basename(path)}::{attr}"
            try:
                fn()
                passed += 1
                print(f"  PASS  {label}")
            except Exception:
                failed += 1
                failures.append((label, traceback.format_exc()))
                print(f"  FAIL  {label}")
    print()
    for label, tb in failures:
        print("=" * 70)
        print("FAILURE:", label)
        print(tb)
    print(f"{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
