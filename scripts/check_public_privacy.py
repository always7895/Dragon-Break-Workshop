#!/usr/bin/env python3
"""Fail-closed privacy/secret scanner for a clean public export tree."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import List, Optional, Set, Tuple

DEFAULT_MAX_FILE_BYTES = 64 << 20
DEFAULT_MAX_ARCHIVE_ENTRIES = 4096
DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 256 << 20
FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
ARCHIVE_SUFFIXES = (".zip",)
NESTED_ARCHIVE_SUFFIXES = (".zip", ".7z", ".rar", ".tar", ".tgz", ".gz", ".bz2", ".xz", ".zst")
NON_ZIP_CONTAINER_SUFFIXES = (".7z", ".rar", ".tar", ".tgz", ".gz", ".bz2", ".xz", ".zst", ".bsa", ".ba2")

TEXT_RULES = (
    ("windows_absolute_path", re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/][^\r\n\"']+")),
    # A UNC host is anything a Windows host or authority name can hold (Unicode letters, IPs, WebDAV "@SSL", the NetBIOS
    # punctuation ! @ # $ % ^ & ' ( ) { } ~) or the \\?\ and \\.\ prefixes. Only characters no host name may contain
    # end it (\ / : * ? " < > | whitespace and = ; , + [ ]), so string escapes in source code such as "\\", "/" or
    # "\\n", "\\r" are not paths (2026-09-28: every Python file failed the gate).
    ("unc_absolute_path", re.compile(r"\\\\(?:[?.]|[^\\/\s\"<>|*?:;,=+\[\]]+)[\\/][^\\/\r\n]+")),
    ("unix_user_path", re.compile(r"/(?:home|Users)/[^/\s\"']+/")),
    ("wsl_user_path", re.compile(r"/mnt/[a-zA-Z]/Users/[^/\s\"']+/")),
    ("development_commit_sha", re.compile(r"(?i)[\"']?(?:head_sha|commit_sha|base_sha|merge_commit_sha|validated_implementation_head_sha|development_commit_sha|validation_sha)[\"']?\s*[:=]\s*[\"']?[0-9a-f]{40}\b")),
    ("development_platform_id", re.compile(r"(?i)[\"']?(?:workflow_id|workflow_run_id|run_id|job_id|check_id|check_run_id|check_suite_id|artifact_id|installation_id)[\"']?\s*[:=]\s*[\"']?\d{3,}\b")),
    ("profile_or_account_value", re.compile(r"(?i)[\"']?(?:profile_name|os_account_name)[\"']?\s*[:=]\s*(?:[\"'][^\"']+[\"']|[A-Za-z0-9._-]{2,})")),
    ("github_token", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b")),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("credential_assignment", re.compile(r"(?i)[\"']?(?:api[_-]?key|token|password|secret|cookie|private[_-]?key)[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9+/=_-]{12,}")),
    ("authorization_bearer", re.compile(r"(?i)\bauthorization\b\s*[:=]\s*[\"']?bearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    ("private_key_block", re.compile(r"-----BEGIN(?: [A-Z0-9]+)? PRIVATE KEY-----")),
)

SENSITIVE_FILENAMES = {
    ".git-credentials",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "cookies.txt",
    "id_ed25519",
    "id_rsa",
}
SENSITIVE_SUFFIXES = (".key", ".kdbx", ".p12", ".pfx")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="clean export root to scan")
    parser.add_argument("--forbid-owner", default="", help="private development owner/account identity to reject")
    parser.add_argument("--forbid-repository", default="", help="private development repository identity to reject")
    parser.add_argument("--forbid-term", action="append", default=[], help="additional private identity term to reject; may be repeated")
    parser.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES)
    parser.add_argument("--max-archive-entries", type=int, default=DEFAULT_MAX_ARCHIVE_ENTRIES)
    parser.add_argument(
        "--max-archive-uncompressed-bytes",
        type=int,
        default=DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES,
    )
    return parser.parse_args()


def resolved_required_identity(explicit: str, env_name: str, label: str) -> str:
    value = explicit.strip() or os.environ.get(env_name, "").strip()
    if not value:
        raise ValueError("{} forbid identity is required".format(label))
    return value


def normalized_forbidden_terms(owner: str, repository: str, extra_terms: List[str]) -> List[str]:
    terms: List[str] = []
    seen: Set[str] = set()
    for raw in [owner, repository] + extra_terms:
        value = raw.strip()
        folded = value.casefold()
        if not value or folded in seen:
            continue
        seen.add(folded)
        terms.append(value)
    if len(terms) < 2:
        raise ValueError("distinct private owner and repository identities are required")
    return terms


# ---------------------------------------------------------------- G4a (DESIGN-G4 r5 7.2): machine-translated output never leaves the machine
# A localization artifact, queue, translated rows or a sidecar reply must never reach a public export, whatever it is named. The rules below look at what a
# file is (its bytes and parsed content), not at one spelling of its name, and they are parsed here, never matched as source literals of this file.
CONTAINER_MAGIC = (
    (b"7z\xbc\xaf\x27\x1c", 0), (b"Rar!", 0), (b"\x1f\x8b", 0), (b"BZh", 0), (b"\xfd7zXZ", 0), (b"\x28\xb5\x2f\xfd", 0),
    (b"ustar", 257), (b"BSA\x00", 0), (b"BTDX", 0),
)
ZIP_MAGIC = b"PK\x03\x04"
BENIGN_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"\x00\x00\x01\x00", b"GIF87a", b"GIF89a")
TRANSLATION_SCHEMA_PREFIXES = ("modops.trial-localization-", "modops.autopilot-localize-")
TRANSLATION_FILE_NAMES = (re.compile(r"queue\.jsonl"), re.compile(r"translated[^/]*\.jsonl"), re.compile(r"[^/]*\.remaining\.jsonl"),
                          re.compile(r"localize-part-[^/]*\.jsonl"))
TABLE_LINE = re.compile(r"^\$[^\t\r\n]+\t", re.M)   # the builder's grammar: any non-empty key without a tab, then a tab and any value


def strict_text(data: bytes) -> Optional[str]:
    """The text of `data` when it is decodable text (strict UTF-8, or UTF-16 with a byte order mark; no NUL in the decoded text), else None."""
    try:
        if data.startswith(b"\xff\xfe"):
            text = data[2:].decode("utf-16-le")
        elif data.startswith(b"\xfe\xff"):
            text = data[2:].decode("utf-16-be")
        else:
            text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text


def translation_path_findings(rel: str) -> Set[str]:
    """Path rules (also applied to every ZIP member name): translation tables, string tables and localization queue/translated/part files."""
    parts = [part.casefold() for part in PurePosixPath(rel.replace("\\", "/")).parts]
    name = parts[-1] if parts else ""
    findings: Set[str] = set()
    if any(a == "interface" and b == "translations" for a, b in zip(parts, parts[1:])):
        findings.add("translation_table_path")
    if len(parts) >= 2 and parts[-2] == "strings" and name.endswith((".strings", ".dlstrings", ".ilstrings")):
        findings.add("string_table_path")
    if any(pattern.fullmatch(name) for pattern in TRANSLATION_FILE_NAMES):
        findings.add("translation_artifact_name")
    return findings


def _row_objects(value):
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            yield item
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def translation_content_findings(rel: str, data: bytes, *, zip_allowed: bool) -> Set[str]:
    """Content rules for one file or ZIP member: the allowlist, container magic, localization schemas, id/target rows and the translation-table shape."""
    findings: Set[str] = set()
    for magic, offset in CONTAINER_MAGIC:
        if data[offset:offset + len(magic)] == magic:
            findings.add("container_signature")
    if data.startswith(ZIP_MAGIC) and not (zip_allowed and rel.casefold().endswith(".zip")):
        findings.add("container_signature")
    if rel.casefold().endswith(NON_ZIP_CONTAINER_SUFFIXES):
        findings.add("container_suffix")
    text = strict_text(data)
    if text is None:
        if not data.startswith(BENIGN_SIGNATURES) and not data.startswith(ZIP_MAGIC):
            findings.add("binary_not_allowlisted")
        return findings
    documents = []
    if text.lstrip("﻿ \t\r\n").startswith(("[", "{")):
        try:
            documents.append(json.loads(text.lstrip("﻿")))
        except (ValueError, RecursionError):
            for line in text.splitlines():
                line = line.strip()
                if line.startswith(("[", "{")):
                    try:
                        documents.append(json.loads(line))
                    except (ValueError, RecursionError):
                        continue
    for document in documents:
        if isinstance(document, dict) and isinstance(document.get("schema"), str) and document["schema"].startswith(TRANSLATION_SCHEMA_PREFIXES):
            findings.add("localization_schema_json")
        if any(isinstance(row.get("id"), str) and isinstance(row.get("target"), str) for row in _row_objects(document)):
            findings.add("translation_rows_json")
    if TABLE_LINE.search(text):
        findings.add("translation_table_shape")
    return findings


def decode_views(data: bytes) -> List[str]:
    views = [data.decode("utf-8", errors="ignore")]
    if b"\x00" in data or data.startswith((b"\xff\xfe", b"\xfe\xff")):
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                views.append(data.decode(encoding))
            except UnicodeDecodeError:
                pass
    return views


def scan_text(text: str, forbidden_terms: List[str]) -> Set[str]:
    findings: Set[str] = set()
    for code, pattern in TEXT_RULES:
        if pattern.search(text):
            findings.add(code)
    lowered = text.casefold()
    for term in forbidden_terms:
        if term.casefold() in lowered:
            findings.add("forbidden_private_identity")
            break
    return findings


def is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def read_stable_regular_file(path: Path, max_file_bytes: int) -> Tuple[Optional[bytes], Optional[str]]:
    try:
        before = path.lstat()
    except OSError:
        return None, "file_stat_failed"
    if stat.S_ISLNK(before.st_mode):
        return None, "symlink_not_allowed"
    if is_reparse_point(before):
        return None, "reparse_point_not_allowed"
    if not stat.S_ISREG(before.st_mode):
        return None, "special_file_not_allowed"
    if before.st_size < 0 or before.st_size > max_file_bytes:
        return None, "oversize_file_unscanned"
    try:
        with path.open("rb") as handle:
            opened = os.fstat(handle.fileno())
            if (
                not os.path.samestat(before, opened)
                or not stat.S_ISREG(opened.st_mode)
                or is_reparse_point(opened)
                or opened.st_size != before.st_size
            ):
                return None, "file_identity_changed_before_read"
            data = handle.read(max_file_bytes + 1)
            after_open = os.fstat(handle.fileno())
    except OSError:
        return None, "file_read_failed"
    if len(data) > max_file_bytes:
        return None, "oversize_file_unscanned"
    if (
        not os.path.samestat(opened, after_open)
        or is_reparse_point(after_open)
        or after_open.st_size != opened.st_size
        or len(data) != opened.st_size
    ):
        return None, "file_identity_or_size_changed_during_read"
    try:
        after_path = path.lstat()
    except OSError:
        return None, "file_stat_failed_after_read"
    if (
        not os.path.samestat(opened, after_path)
        or is_reparse_point(after_path)
        or after_path.st_size != opened.st_size
    ):
        return None, "file_path_identity_changed_after_read"
    return data, None


def scan_zip_archive(
    data: bytes,
    archive_rel: str,
    forbidden_terms: List[str],
    max_file_bytes: int,
    max_archive_entries: int,
    max_archive_uncompressed_bytes: int,
) -> List[Tuple[str, str]]:
    findings: List[Tuple[str, str]] = []
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (OSError, zipfile.BadZipFile):
        return [(archive_rel, "invalid_zip_archive")]
    with archive:
        infos = archive.infolist()
        if len(infos) > max_archive_entries:
            return [(archive_rel, "archive_entry_limit_exceeded")]
        total_uncompressed = 0
        seen_members: dict[str, str] = {}
        readable: List[Tuple[zipfile.ZipInfo, str, str]] = []
        for info in infos:
            raw_name = info.filename
            normalized = raw_name.replace("\\", "/")
            member_path = PurePosixPath(normalized)
            member_rel = "{}!/{}".format(archive_rel, normalized)
            if (
                not normalized
                or "\x00" in normalized
                or normalized.startswith("/")
                or re.match(r"(?i)^[a-z]:", normalized)
                or any(part in ("", ".", "..") for part in normalized.rstrip("/").split("/"))
            ):
                findings.append((member_rel, "archive_member_path_unsafe"))
                continue
            folded = member_path.as_posix().casefold()
            prior = seen_members.get(folded)
            if prior is not None:
                findings.append((member_rel, "casefold_archive_member_collision"))
                continue
            seen_members[folded] = member_path.as_posix()
            for code in sorted(scan_text(member_path.as_posix(), forbidden_terms) | translation_path_findings(member_path.as_posix())):
                findings.append((member_rel, code))
            if info.flag_bits & 0x1:
                findings.append((member_rel, "encrypted_archive_member_not_allowed"))
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode and stat.S_ISLNK(mode):
                findings.append((member_rel, "archive_symlink_member_not_allowed"))
                continue
            if info.is_dir():
                continue
            if member_path.suffix.casefold() in NESTED_ARCHIVE_SUFFIXES:
                findings.append((member_rel, "nested_archive_not_allowed"))
                continue
            if info.file_size < 0 or info.file_size > max_file_bytes:
                findings.append((member_rel, "archive_member_oversize"))
                continue
            total_uncompressed += info.file_size
            if total_uncompressed > max_archive_uncompressed_bytes:
                findings.append((archive_rel, "archive_uncompressed_limit_exceeded"))
                break
            readable.append((info, member_path.as_posix(), member_rel))
        else:
            for info, _normalized, member_rel in readable:
                try:
                    with archive.open(info, "r") as member:
                        member_data = member.read(max_file_bytes + 1)
                except (OSError, RuntimeError, zipfile.BadZipFile):
                    findings.append((member_rel, "archive_member_read_failed"))
                    continue
                if len(member_data) > max_file_bytes:
                    findings.append((member_rel, "archive_member_oversize"))
                    continue
                if len(member_data) != info.file_size:
                    findings.append((member_rel, "archive_member_size_mismatch"))
                    continue
                codes: Set[str] = set()
                for view in decode_views(member_data):
                    codes.update(scan_text(view, forbidden_terms))
                codes.update(translation_content_findings(_normalized, member_data, zip_allowed=False))
                for code in sorted(codes):
                    findings.append((member_rel, code))
    return findings


def scan(
    root: Path,
    forbidden_terms: List[str],
    max_file_bytes: int,
    max_archive_entries: int = DEFAULT_MAX_ARCHIVE_ENTRIES,
    max_archive_uncompressed_bytes: int = DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES,
) -> List[Tuple[str, str]]:
    findings: List[Tuple[str, str]] = []
    if max_file_bytes <= 0 or max_archive_entries <= 0 or max_archive_uncompressed_bytes <= 0:
        raise ValueError("scan limits must be positive")
    try:
        root_info = root.lstat()
    except OSError as exc:
        raise ValueError("root must be readable") from exc
    if stat.S_ISLNK(root_info.st_mode) or is_reparse_point(root_info) or not stat.S_ISDIR(root_info.st_mode):
        raise ValueError("root must be an existing non-redirection directory")

    seen_casefold_paths: dict[str, str] = {}
    pending: List[Tuple[Path, Path, os.stat_result]] = [(root, Path(), root_info)]
    while pending:
        directory, relative_directory, expected_info = pending.pop()
        directory_label = relative_directory.as_posix() if relative_directory.parts else "."
        try:
            before_directory = directory.lstat()
        except OSError:
            findings.append((directory_label, "directory_stat_failed"))
            continue
        if (
            stat.S_ISLNK(before_directory.st_mode)
            or is_reparse_point(before_directory)
            or not stat.S_ISDIR(before_directory.st_mode)
            or not os.path.samestat(expected_info, before_directory)
        ):
            findings.append((directory_label, "directory_identity_or_type_changed_before_scan"))
            continue
        try:
            with os.scandir(directory) as iterator:
                entries = list(iterator)
        except OSError:
            findings.append((directory_label, "directory_scan_failed"))
            continue
        try:
            after_directory = directory.lstat()
        except OSError:
            findings.append((directory_label, "directory_stat_failed_after_scan"))
            continue
        if (
            stat.S_ISLNK(after_directory.st_mode)
            or is_reparse_point(after_directory)
            or not os.path.samestat(before_directory, after_directory)
        ):
            findings.append((directory_label, "directory_identity_changed_during_scan"))
            continue

        entries.sort(key=lambda entry: (entry.name.casefold(), entry.name))
        child_directories: List[Tuple[Path, Path, os.stat_result]] = []
        for entry in entries:
            relative_path = relative_directory / entry.name
            rel = relative_path.as_posix()
            folded_rel = rel.casefold()
            prior = seen_casefold_paths.get(folded_rel)
            if prior is not None and prior != rel:
                findings.append((rel, "casefold_path_collision"))
            else:
                seen_casefold_paths[folded_rel] = rel
            for code in sorted(scan_text(rel, forbidden_terms) | translation_path_findings(rel)):
                findings.append((rel, code))
            parts_folded = [part.casefold() for part in relative_path.parts]
            name_folded = entry.name.casefold()
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                findings.append((rel, "file_stat_failed"))
                continue
            if ".git" in parts_folded:
                findings.append((rel, "inherited_git_history"))
                continue
            if name_folded == ".env" or name_folded.startswith(".env."):
                findings.append((rel, "environment_secret_file"))
                continue
            if name_folded in SENSITIVE_FILENAMES or name_folded.endswith(SENSITIVE_SUFFIXES):
                findings.append((rel, "sensitive_credential_file"))
                continue
            if stat.S_ISLNK(info.st_mode):
                findings.append((rel, "symlink_not_allowed"))
                continue
            if is_reparse_point(info):
                findings.append((rel, "reparse_point_not_allowed"))
                continue
            if stat.S_ISDIR(info.st_mode):
                try:
                    child_info = Path(entry.path).lstat()
                except OSError:
                    findings.append((rel, "directory_stat_failed"))
                    continue
                if stat.S_ISLNK(child_info.st_mode) or is_reparse_point(child_info) or not stat.S_ISDIR(child_info.st_mode):
                    findings.append((rel, "directory_identity_or_type_changed_before_scan"))
                    continue
                child_directories.append((Path(entry.path), relative_path, child_info))
                continue
            data, error_code = read_stable_regular_file(Path(entry.path), max_file_bytes)
            if error_code is not None:
                findings.append((rel, error_code))
                continue
            if data is None:
                findings.append((rel, "file_read_failed_closed"))
                continue
            codes: Set[str] = set()
            for view in decode_views(data):
                codes.update(scan_text(view, forbidden_terms))
            codes.update(translation_content_findings(rel, data, zip_allowed=True))
            for code in sorted(codes):
                findings.append((rel, code))
            if Path(entry.name).suffix.casefold() in ARCHIVE_SUFFIXES:
                findings.extend(
                    scan_zip_archive(
                        data,
                        rel,
                        forbidden_terms,
                        max_file_bytes,
                        max_archive_entries,
                        max_archive_uncompressed_bytes,
                    )
                )
        for child in reversed(child_directories):
            pending.append(child)

    return sorted(findings, key=lambda item: (item[0].casefold(), item[0], item[1]))


def redacted_path_identity(rel: str) -> str:
    return hashlib.sha256(rel.encode("utf-8", errors="surrogatepass")).hexdigest()


def main() -> int:
    args = parse_args()
    root = Path(args.root)
    try:
        owner = resolved_required_identity(args.forbid_owner, "GITHUB_REPOSITORY_OWNER", "private owner")
        repository = resolved_required_identity(args.forbid_repository, "GITHUB_REPOSITORY", "private repository")
        forbidden_terms = normalized_forbidden_terms(owner, repository, args.forbid_term)
        findings = scan(
            root,
            forbidden_terms,
            args.max_file_bytes,
            args.max_archive_entries,
            args.max_archive_uncompressed_bytes,
        )
    except Exception as exc:
        print("PUBLIC_PRIVACY_SCAN=ERROR type={}".format(type(exc).__name__), file=sys.stderr)
        return 3
    if findings:
        for rel, code in findings:
            print("PUBLIC_PRIVACY_FINDING path_sha256={} code={}".format(redacted_path_identity(rel), code), file=sys.stderr)
        print("PUBLIC_PRIVACY_SCAN=FAIL findings={}".format(len(findings)), file=sys.stderr)
        return 2
    print("PUBLIC_PRIVACY_SCAN=PASS findings=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
