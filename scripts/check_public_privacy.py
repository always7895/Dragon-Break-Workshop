#!/usr/bin/env python3
"""Fail-closed privacy/secret scanner for a clean public export tree."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import sys
from pathlib import Path
from typing import List, Optional, Set, Tuple

DEFAULT_MAX_FILE_BYTES = 64 << 20

TEXT_RULES = (
    ("windows_absolute_path", re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/][^\r\n\"']+")),
    ("unc_absolute_path", re.compile(r"\\\\[^\\/\r\n]+[\\/][^\\/\r\n]+")),
    ("unix_user_path", re.compile(r"/(?:home|Users)/[^/\s\"']+/")),
    ("wsl_user_path", re.compile(r"/mnt/[a-zA-Z]/Users/[^/\s\"']+/")),
    ("development_commit_sha", re.compile(r"(?i)[\"']?(?:head_sha|commit_sha|base_sha|validated_implementation_head_sha|development_commit_sha)[\"']?\s*[:=]\s*[\"']?[0-9a-f]{40}\b")),
    ("development_platform_id", re.compile(r"(?i)[\"']?(?:workflow_id|job_id|check_suite_id|artifact_id|installation_id)[\"']?\s*[:=]\s*[\"']?\d{3,}\b")),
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


def decode_views(data: bytes) -> List[str]:
    views = [data.decode("utf-8", errors="ignore")]
    if b"\x00" in data:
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


def read_stable_regular_file(path: Path, max_file_bytes: int) -> Tuple[Optional[bytes], Optional[str]]:
    try:
        before = path.lstat()
    except OSError:
        return None, "file_stat_failed"
    if stat.S_ISLNK(before.st_mode):
        return None, "symlink_not_allowed"
    if not stat.S_ISREG(before.st_mode):
        return None, "special_file_not_allowed"
    if before.st_size < 0 or before.st_size > max_file_bytes:
        return None, "oversize_file_unscanned"
    try:
        with path.open("rb") as handle:
            opened = os.fstat(handle.fileno())
            if not os.path.samestat(before, opened) or not stat.S_ISREG(opened.st_mode) or opened.st_size != before.st_size:
                return None, "file_identity_changed_before_read"
            data = handle.read(max_file_bytes + 1)
            after_open = os.fstat(handle.fileno())
    except OSError:
        return None, "file_read_failed"
    if len(data) > max_file_bytes:
        return None, "oversize_file_unscanned"
    if not os.path.samestat(opened, after_open) or after_open.st_size != opened.st_size or len(data) != opened.st_size:
        return None, "file_identity_or_size_changed_during_read"
    try:
        after_path = path.lstat()
    except OSError:
        return None, "file_stat_failed_after_read"
    if not os.path.samestat(opened, after_path) or after_path.st_size != opened.st_size:
        return None, "file_path_identity_changed_after_read"
    return data, None


def scan(root: Path, forbidden_terms: List[str], max_file_bytes: int) -> List[Tuple[str, str]]:
    findings: List[Tuple[str, str]] = []
    if max_file_bytes <= 0:
        raise ValueError("max file bytes must be positive")
    if not root.exists() or not root.is_dir() or root.is_symlink():
        raise ValueError("root must be an existing non-symlink directory")

    for path in sorted(root.rglob("*"), key=lambda p: p.as_posix().casefold()):
        relative_path = path.relative_to(root)
        rel = relative_path.as_posix()
        parts_folded = [part.casefold() for part in relative_path.parts]
        name_folded = path.name.casefold()
        for code in sorted(scan_text(rel, forbidden_terms)):
            findings.append((rel, code))
        if ".git" in parts_folded:
            findings.append((rel, "inherited_git_history"))
            continue
        if name_folded == ".env" or name_folded.startswith(".env."):
            findings.append((rel, "environment_secret_file"))
            continue
        if name_folded in SENSITIVE_FILENAMES or name_folded.endswith(SENSITIVE_SUFFIXES):
            findings.append((rel, "sensitive_credential_file"))
            continue
        try:
            info = path.lstat()
        except OSError:
            findings.append((rel, "file_stat_failed"))
            continue
        if stat.S_ISLNK(info.st_mode):
            findings.append((rel, "symlink_not_allowed"))
            continue
        if stat.S_ISDIR(info.st_mode):
            continue
        data, error_code = read_stable_regular_file(path, max_file_bytes)
        if error_code is not None:
            findings.append((rel, error_code))
            continue
        if data is None:
            findings.append((rel, "file_read_failed_closed"))
            continue
        codes: Set[str] = set()
        for view in decode_views(data):
            codes.update(scan_text(view, forbidden_terms))
        for code in sorted(codes):
            findings.append((rel, code))
    return findings


def redacted_path_identity(rel: str) -> str:
    return hashlib.sha256(rel.encode("utf-8", errors="surrogatepass")).hexdigest()


def main() -> int:
    args = parse_args()
    root = Path(args.root)
    try:
        owner = resolved_required_identity(args.forbid_owner, "GITHUB_REPOSITORY_OWNER", "private owner")
        repository = resolved_required_identity(args.forbid_repository, "GITHUB_REPOSITORY", "private repository")
        forbidden_terms = normalized_forbidden_terms(owner, repository, args.forbid_term)
        findings = scan(root, forbidden_terms, args.max_file_bytes)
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
