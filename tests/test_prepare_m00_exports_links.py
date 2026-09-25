"""Mock-only checks for _is_link_or_reparse. SYNTHETIC_MOCK_HELPER_ONLY."""
import importlib.util
import stat as _stat
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve()
REPO = HERE.parents[1]
SCRIPT = REPO / "scripts" / "prepare_m00_exports.py"
FAKE = Path("never") / "touched.txt"  # never touched: lstat is always mocked


def main():
    spec = importlib.util.spec_from_file_location(
        "prepare_m00_exports_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.__name__ != "__main__"

    # 1) unstat-able (PermissionError) -> fail closed True
    with mock.patch.object(
            module.os, "lstat", side_effect=PermissionError("denied")):
        assert module._is_link_or_reparse(FAKE) is True

    # 2) regular file with reparse attribute -> True
    with mock.patch.object(module.os, "lstat", return_value=SimpleNamespace(
            st_mode=_stat.S_IFREG, st_file_attributes=1024)), \
         mock.patch.object(module.stat, "FILE_ATTRIBUTE_REPARSE_POINT",
                           1024, create=True):
        assert module._is_link_or_reparse(FAKE) is True

    # 3) regular file, no reparse attribute -> False
    with mock.patch.object(module.os, "lstat", return_value=SimpleNamespace(
            st_mode=_stat.S_IFREG, st_file_attributes=0)), \
         mock.patch.object(module.stat, "FILE_ATTRIBUTE_REPARSE_POINT",
                           1024, create=True):
        assert module._is_link_or_reparse(FAKE) is False

    print("3 CASES MOCK_HELPER_ONLY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
