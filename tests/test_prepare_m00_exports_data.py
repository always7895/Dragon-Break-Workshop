"""Data-contract test: prepare_m00_exports.run_staged on synthetic repo-local text.

Scope: exit-code/presence contract on one synthetic .txt only. Not a path-
attack test, not a genuine export; reusing one file for all labels tests
presence only. Hashes bind bytes only; result is never M00 acceptance.
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import secrets
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SPEC = importlib.util.spec_from_file_location(
    "prepare_m00_exports", ROOT / "scripts" / "prepare_m00_exports.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
REAL_HASH = MOD.hash_file

TMP = HERE / ("_m00_data_contract_%d_%s" % (os.getpid(), secrets.token_hex(4)))
TMP.mkdir()
FNAME = "synthetic_m00_data.txt"
F = TMP / FNAME
RAW = b"synthetic m00 data contract line; not a real export\n"
F.write_bytes(RAW)
EXP_SIZE, EXP_SHA = len(RAW), hashlib.sha256(RAW).hexdigest()
REL = "tests/%s/%s" % (TMP.name, FNAME)

def call(pairs, want_exit, substrs, use_real_hash):
    buf, calls = io.StringIO(), []
    if not use_real_hash:
        def boom(p):
            calls.append(p)
            raise AssertionError("hash_file unexpectedly called: %r" % (p,))
        MOD.hash_file = boom
    try:
        with contextlib.redirect_stdout(buf):
            code = MOD.run_staged(pairs)
    finally:
        MOD.hash_file = REAL_HASH
    out = buf.getvalue()
    assert code == want_exit, "exit %r != %r\n%s" % (code, want_exit, out)
    for s in substrs:
        assert s in out, "missing %r in\n%s" % (s, out)
    if not use_real_hash:
        assert not calls, "hash_file called: %r" % (calls,)
    return out

# 1) missing required label -> exit3 before hash
call(["modlist_txt=" + REL], 3,
     ["MISSING_REQUIRED_LABEL export_metadata",
      "MISSING_REQUIRED_LABEL same_snapshot_provenance",
      "STATUS: BLOCKED_INPUT missing=5"], use_real_hash=False)
# 2) malformed pair -> exit2 before hash
call(["no_equals_sign_here"], 2,
     ["invalid pair", "STATUS: INVALID_ARGUMENTS"], use_real_hash=False)
# 3) unknown label -> exit2 before hash
call(["no_such_label=" + REL], 2,
     ["unknown label", "STATUS: INVALID_ARGUMENTS"], use_real_hash=False)
# 4) duplicate label -> exit2 before hash
call(["modlist_txt=" + REL, "modlist_txt=" + REL], 2,
     ["duplicate label", "STATUS: INVALID_ARGUMENTS"], use_real_hash=False)
# 5) full required set (same synthetic file) -> exit0, unverified presence
pairs = ["%s=%s" % (l, REL) for l in MOD.REQUIRED_LABELS]
out = call(pairs, 0,
           ["STATUS: INPUT_BYTES_PRESENT_AUTHENTICITY_UNVERIFIED"],
           use_real_hash=True)
for l in MOD.REQUIRED_LABELS:
    line = "PRESENT %s path=%s size=%d sha256=%s" % (l, REL, EXP_SIZE, EXP_SHA)
    assert line in out, "missing %r" % line
assert out.count("PRESENT ") == len(MOD.REQUIRED_LABELS)
assert F.read_bytes() == RAW, "original bytes changed"

# Cleanup: remove exactly the created file, then the now-empty directory.
F.unlink()
TMP.rmdir()
assert not TMP.exists()

print("SYNTHETIC_SCOPE: repo-local %s (one .txt, %d bytes, sha256:%s...)" % (REL, EXP_SIZE, EXP_SHA[:16]))
print("LABEL_REUSE: all %d required labels point to the same file = presence contract only" % len(MOD.REQUIRED_LABELS))
print("CASES: missing_label=exit3_no_hash; malformed_pair=exit2_no_hash; unknown_label=exit2_no_hash; duplicate_label=exit2_no_hash; full_set=exit0")
print("RESULT: PASS exit codes (3,2,2,2,0); sha256=%s size=%d; original_bytes_unchanged=true" % (EXP_SHA, EXP_SIZE))
print("NOTE: synthetic data only; INPUT_BYTES_PRESENT_AUTHENTICITY_UNVERIFIED, never M00 acceptance; ALL_FALSE USD0")
