"""Regression: PRESENT evidence must not pair the pre-read stat size with a
digest from a different read. SYNTHETIC_MOCK_ONLY: validate_staged_path and
hash_file are mocked; no fixtures, no real files, no network, no export read.
Models changing input; bypasses path validation intentionally. NOT real
race/confinement qualification."""
import contextlib
import hashlib
import importlib.util
import io
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve()
SCRIPT = HERE.parents[1] / "scripts" / "prepare_m00_exports.py"
EXPECTED_DIGEST = hashlib.sha256(b"ab").hexdigest()
READ_SIZE = 2   # size of the bytes the (mocked) hash_file read
STAT_SIZE = 1   # size reported by the pre-read (mocked) stat


def load():
    spec = importlib.util.spec_from_file_location(
        "prepare_m00_exports_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.__name__ != "__main__"
    return module


def main():
    module = load()
    fake = SimpleNamespace(stat=lambda: SimpleNamespace(st_size=STAT_SIZE))
    pairs = ["%s=synthetic.txt" % label for label in module.REQUIRED_LABELS]
    buf = io.StringIO()
    with mock.patch.object(module, "validate_staged_path",
                           return_value=(fake, None)), \
         mock.patch.object(module, "hash_file",
                           return_value=(READ_SIZE, EXPECTED_DIGEST)):
        with contextlib.redirect_stdout(buf):
            rc = module.run_staged(pairs)
    out = buf.getvalue()
    # Observed RED before fix: rc=0, all 6 PRESENT rows paired pre-stat
    # size1 with digest fb8e20fc2e4c3f248c60c39bd652f3c1347298bb977b8b4d5903b85055620603
    # (read-size2); tightened oracle below must fail that pairing even on
    # refusal, and rc=0 must additionally emit exactly len(REQUIRED_LABELS)
    # matching rows.
    mismatch = []
    present = 0
    for line in out.splitlines():
        if not line.startswith("PRESENT "):
            continue
        present += 1
        size = line.split(" size=", 1)[1].split(" ", 1)[0]
        digest = line.rsplit(" sha256=", 1)[1]
        if digest != EXPECTED_DIGEST or size != str(READ_SIZE):
            mismatch.append((line, size, digest))
    if mismatch:
        print("FAIL: PRESENT must pair size=%d with sha256=%s"
              % (READ_SIZE, EXPECTED_DIGEST))
        for line, size, digest in mismatch:
            print("MISMATCH: %s | size_field=%s sha256_field=%s"
                  % (line, size, digest))
        return 1
    if rc != 0:
        print("PASS: refused rc=%d; no bad size/digest pairing emitted" % rc)
        print(out.strip())
        return 0
    if present != len(module.REQUIRED_LABELS):
        print("FAIL: rc=0 with %d PRESENT lines, expected %d"
              % (present, len(module.REQUIRED_LABELS)))
        return 1
    print("PASS: %d PRESENT lines pair sha256=%s with size=%d"
          % (present, EXPECTED_DIGEST, READ_SIZE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
