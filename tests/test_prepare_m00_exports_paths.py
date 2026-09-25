"""Lexical-only refusal checks for validate_staged_path. SYNTHETIC_LEXICAL_ONLY."""
import importlib.util
import sys
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve()
REPO = HERE.parents[1]
SCRIPT = REPO / "scripts" / "prepare_m00_exports.py"

CASES = [
    "../escape.txt",
    "/absolute.txt",
    "C:\\escape.txt",
    "\\\\server\\share\\x.txt",
    "folder/x.txt:stream",
    "bad\x00.txt",
    "bad\n.txt",
]


def main():
    spec = importlib.util.spec_from_file_location(
        "prepare_m00_exports_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.__name__ != "__main__"
    repo = REPO
    print("cases_checked=%d" % len(CASES))
    for raw in CASES:
        with mock.patch.object(
                module.os, "lstat",
                side_effect=AssertionError("unexpected metadata access")):
            path, error = module.validate_staged_path(raw, repo, repo)
        assert path is None, "not refused: %r -> %r" % (raw, path)
        assert error, "empty error for %r" % raw
    print("SYNTHETIC_LEXICAL_ONLY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
