"""Regression: synthetic read failures (zero-size read, PermissionError)
must not be reported as successful presence. SYNTHETIC_MOCK_ONLY:
validate_staged_path and hash_file are mocked; no fixtures, no real files,
no export read, no network. NOT real OS permission qualification."""
import contextlib
import hashlib
import importlib.util
import io
import sys
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve()
SCRIPT = HERE.parents[1] / "scripts" / "prepare_m00_exports.py"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def load():
    spec = importlib.util.spec_from_file_location(
        "prepare_m00_exports_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.__name__ != "__main__"
    return module


def run_case(module, hash_behavior):
    pairs = ["%s=synthetic.txt" % label for label in module.REQUIRED_LABELS]
    buf = io.StringIO()
    with mock.patch.object(module, "validate_staged_path",
                           return_value=(object(), None)), \
         mock.patch.object(module, "hash_file", hash_behavior):
        with contextlib.redirect_stdout(buf):
            rc = module.run_staged(pairs)
    return rc, buf.getvalue()


def check(module, name, rc, out):
    present = [l for l in out.splitlines() if l.startswith("PRESENT ")]
    if rc != module.EXIT_BLOCKED_INPUT:
        print("FAIL %s: rc=%d, expected EXIT_BLOCKED_INPUT=%d"
              % (name, rc, module.EXIT_BLOCKED_INPUT))
        return False
    if present:
        print("FAIL %s: %d PRESENT rows on synthetic read failure" % (name, len(present)))
        return False
    if "INPUT_BYTES_PRESENT_AUTHENTICITY_UNVERIFIED" in out:
        print("FAIL %s: authenticity-unverified status emitted on read failure")
        return False
    print("PASS %s: rc=3 BLOCKED_INPUT, no PRESENT rows, no UNVERIFIED status" % name)
    return True


def main():
    module = load()
    ok = check(module, "zero-size-read", *run_case(
        module, mock.Mock(return_value=(0, EMPTY_SHA))))
    ok = check(module, "permission-denied", *run_case(
        module, mock.Mock(side_effect=PermissionError("synthetic read denied")))) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
