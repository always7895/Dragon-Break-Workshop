#!/usr/bin/env python3
"""Framework-free deterministic regressions for the public-export scanner."""

from __future__ import annotations

import tempfile
import warnings
import zipfile
from pathlib import Path

from check_public_privacy import scan, scan_zip_archive


FORBIDDEN = ["private-owner", "private-owner/private-repository"]


def finding_codes(root: Path, max_file_bytes: int = 1 << 20) -> set[str]:
    return {code for _path, code in scan(root, FORBIDDEN, max_file_bytes)}


def require_code(codes: set[str], expected: str) -> None:
    if expected not in codes:
        raise AssertionError("missing finding code: {} in {}".format(expected, sorted(codes)))


def test_windows_child_directory_identity_is_stable() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        child = root / "ordinary-child"
        child.mkdir()
        (child / "clean.txt").write_text("public content\n", encoding="utf-8")
        if finding_codes(root):
            raise AssertionError("clean child directory produced a finding")


def test_git_history_and_private_identity_fail_closed() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / ".git").mkdir()
        (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (root / "metadata.txt").write_text("private-owner/private-repository\n", encoding="utf-8")
        codes = finding_codes(root)
        require_code(codes, "inherited_git_history")
        require_code(codes, "forbidden_private_identity")
        if "directory_identity_or_type_changed_before_scan" in codes:
            raise AssertionError("Windows directory identity regression remains")


def test_clean_zip_member_is_scanned_and_accepted() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(root / "clean.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("docs/readme.txt", "public content\n")
        if finding_codes(root):
            raise AssertionError("clean ZIP produced a finding")


def test_zip_member_private_identity_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(root / "private.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("docs/readme.txt", "private-owner/private-repository\n")
        require_code(finding_codes(root), "forbidden_private_identity")


def test_unsafe_duplicate_nested_and_oversize_zip_members_fail_closed() -> None:
    cases = {
        "traversal.zip": ("../escape.txt", b"clean", "archive_member_path_unsafe"),
        "nested.zip": ("payload/archive.7z", b"clean", "nested_archive_not_allowed"),
    }
    for archive_name, (member_name, content, expected) in cases.items():
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with zipfile.ZipFile(root / archive_name, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(member_name, content)
            require_code(finding_codes(root), expected)

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(root / "collision.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Docs/Readme.txt", "first")
            archive.writestr("docs/readme.txt", "second")
        require_code(finding_codes(root), "casefold_archive_member_collision")

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(root / "duplicate.zip", "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("docs/readme.txt", "first")
                archive.writestr("docs/readme.txt", "second")
        require_code(finding_codes(root), "casefold_archive_member_collision")

    with tempfile.TemporaryDirectory() as temporary:
        archive_path = Path(temporary) / "oversize.zip"
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("payload/large.txt", b"0123456789")
        findings = scan_zip_archive(archive_path.read_bytes(), "oversize.zip", FORBIDDEN, 8, 10, 100)
        require_code({code for _path, code in findings}, "archive_member_oversize")


def test_malformed_zip_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "malformed.zip").write_bytes(b"not a zip archive")
        require_code(finding_codes(root), "invalid_zip_archive")


def test_unc_paths_fail_closed_but_source_escapes_do_not() -> None:
    real = ["\\\\fileserver\\share\\x", "\\\\192.168.1.5\\c$\\docs", "\\\\?\\UNC\\srv\\share", "\\\\.\\pipe\\x",
            "\\\\my_pc\\share", "\\\\srv/share", "\\\\NAS-01.local\\home\\user", "\\\\M\u00fcnchen\\share\\private.txt",
            "\\\\files.example.com@SSL\\DavWWWRoot\\private.txt", "\\\\host!#%&^~\\share", "\\\\srv\\c$", "\\\\O'Brien\\share\\private.txt", "\\\\NAS(1)\\share\\private.txt"]
    escapes = ['x.replace("\\\\", "/")', 'TABLE = {"\\\\n", "\\\\r"}', 're.match(r"(\\d+)[\\\\](\\w+)=", line)',
               'run("\\\\python.exe scripts/tool.py")', 'bad = \'<>:"/\\\\|?*\\x00-\\x1f\'']
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for i, text in enumerate(real):
            (root / "real.txt").write_text(text + "\n", encoding="utf-8")
            require_code(finding_codes(root), "unc_absolute_path")
        for text in escapes:
            (root / "real.txt").write_text(text + "\n", encoding="utf-8")
            codes = finding_codes(root)
            if codes:
                raise AssertionError("source escape {!r} produced {}".format(text, sorted(codes)))


def test_export_keeps_members_and_the_manifest_where_they_belong() -> None:
    import export_public

    def refused(call, *args) -> bool:
        try:
            call(*args)
        except SystemExit:
            return True
        return False

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        out = root / "export"
        out.mkdir()
        for name in ("scripts/runtime/..\\..\\outside.txt", "C:/outside.txt", "scripts/runtime/../../outside.txt",
                     "/outside.txt", "tools\\modops.py"):
            if not refused(export_public.member_target, out, name):
                raise AssertionError("unsafe member accepted: {!r}".format(name))
        if export_public.member_target(out, "scripts/runtime/SkyrimQa.ps1").resolve().parent != (out / "scripts" / "runtime").resolve():
            raise AssertionError("a normal member moved")
        for manifest in (out / "manifest.json", out, out / "README.md", out / "deep" / ".." / "m.json"):
            if not refused(export_public.manifest_path, out, str(manifest)):
                raise AssertionError("manifest inside the export accepted: {}".format(manifest))
        if export_public.manifest_path(out, str(root / "manifest.json")) is None:
            raise AssertionError("a manifest outside the export was dropped")


def main() -> int:
    tests = (
        test_windows_child_directory_identity_is_stable,
        test_unc_paths_fail_closed_but_source_escapes_do_not,
        test_export_keeps_members_and_the_manifest_where_they_belong,
        test_git_history_and_private_identity_fail_closed,
        test_clean_zip_member_is_scanned_and_accepted,
        test_zip_member_private_identity_fails_closed,
        test_unsafe_duplicate_nested_and_oversize_zip_members_fail_closed,
        test_malformed_zip_fails_closed,
    )
    for test in tests:
        test()
    print("PUBLIC_PRIVACY_REGRESSIONS=PASS tests={}".format(len(tests)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
