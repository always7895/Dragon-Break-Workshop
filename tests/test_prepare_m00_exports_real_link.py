"""Real-OS symlink test: validate_staged_path must refuse an owned link.

Scope: ONE actual OS symlink (os.symlink exactly once) pointing ONLY to a
new tiny synthetic .txt in the same exclusively owned, uniquely named
repo/tests temp directory. No junction/CLI fallback, no UAC, no privilege,
no external target. If the OS refuses permission/unsupported: print DEFER
with the exact reason, exit 77, clean owned target + empty dir; skip is
NOT PASS. If created, validate_staged_path is called with real metadata on
the repo-relative link; hash_file is guarded against calls; the link target
is never opened through the validator and no live collector runs. The
refusal is an owned-link check, not race-free confinement and not arbitrary
Windows reparse qualification. ALL_FALSE USD0.
"""
import importlib.util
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
assert MOD.__name__ != "__main__"

TMP = HERE / ("_m00_real_link_%d_%s" % (os.getpid(), secrets.token_hex(4)))
TMP.mkdir()
TARGET = TMP / "synthetic_link_target.txt"
LINK = TMP / "synthetic_link.txt"
RAW = b"owned tiny synthetic target; not a real export\n"
TARGET.write_bytes(RAW)

created = False
try:
    os.symlink(TARGET, LINK)  # exactly once; real OS symlink only
    created = True
except OSError as exc:
    w = getattr(exc, "winerror", None)
    if w is not None:
        reason = "WinError %d (%s): %s" % (w, getattr(exc, "winerror", w), exc.strerror or exc)
    else:
        reason = "%s: %s" % (type(exc).__name__, exc.strerror or exc)
    if LINK.exists():
        LINK.unlink()
    TARGET.unlink()
    TMP.rmdir()
    assert not TMP.exists()
    print("DEFER OS refused symlink creation: %s" % reason)
    print("CLEANUP: owned target removed, empty dir rmdir; no junction/CLI fallback attempted")
    print("NOTE: skip is NOT PASS; ALL_FALSE USD0; no game/MO2/save/browser/network access")
    sys.exit(77)
assert created

assert LINK.is_symlink(), "created path is not an OS symlink"
assert LINK.resolve() == TARGET.resolve(), "link does not point only to owned target"

calls = []
def boom(p):
    calls.append(p)
    raise AssertionError("hash_file unexpectedly called: %r" % (p,))
real_hash = MOD.hash_file
MOD.hash_file = boom
try:
    path, err = MOD.validate_staged_path(
        "tests/%s/%s" % (TMP.name, LINK.name), ROOT, ROOT.resolve())
finally:
    MOD.hash_file = real_hash
assert not calls, "hash_file called: %r" % (calls,)
assert path is None, "validator accepted symlink path: %r" % (path,)
assert isinstance(err, str) and err, "empty refusal error"
assert "symlink/reparse point" in err, "unexpected error: %r" % (err,)
assert TARGET.read_bytes() == RAW, "target bytes changed"

# Cleanup: exactly this created link, this target, then the empty dir.
LINK.unlink()
TARGET.unlink()
TMP.rmdir()
assert not TMP.exists()

print("SYMLINK: one real OS symlink (os.symlink once); points only to owned same-dir tiny .txt (%d bytes)" % len(RAW))
print("RELATIVE_PATH: tests/%s/%s" % (TMP.name, LINK.name))
print("VALIDATOR: validate_staged_path real metadata => refused, path=None, error=%r" % err)
print("HASH_GUARD: hash_file never called; target never opened via validator; no live collector")
print("CLEANUP: exact link unlink + target unlink + empty dir rmdir; no rmtree")
print("SCOPE: owned-link refusal only; not race-free, not arbitrary Windows reparse qualification")
print("RESULT: PASS real OS symlink created and refused by validator; ALL_FALSE USD0")
