#!/usr/bin/env python3
"""Build the public snapshot of one commit: an allow-listed file set from `git archive` (no Git history), the public
README and LICENSE from release/public/, generic profile names in the rules, then the privacy gate and the unit tests
on the export itself. Standard library only.

    python -B scripts/export_public.py --out <empty dir> --forbid-owner <owner> --forbid-repository <owner/repo> \
        [--forbid-term <term> ...] [--commit HEAD] [--manifest <file outside the export>]

Exit 0 only when the privacy scan and the tests pass; the manifest (file SHA256s, commit, results) is written outside
the export because the commit id is an internal identity the export must not carry.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
# Shipped: the toolkit, its runtime QA scripts, tests and policy docs. Everything else in the private repository (agent
# guidance, CI for the private runner, review tools bound to the owner's accounts, the owner's modlist catalog and the
# staged translations of other authors' mods) stays private.
INCLUDE = ("tools/modops.py", "tools/nexus_mcp.py", "tools/ModelPicker/", "scripts/runtime/", "scripts/development/",
           "tests/", "docs/", "config/modops-rules.json", "config/local-settings.example.json", ".gitattributes", ".gitignore")
EXCLUDE = ("tests/test_modops_chatgpt_review.py", "tests/test_modops_codex_mcp.py")
REPLACE = {"README.md": "release/public/README.md", "LICENSE": "release/public/LICENSE"}
GENERIC_PROFILES = {"qa_profile": "QA", "formal_profile": "Main"}


def shipped(path: str) -> bool:
    return path not in EXCLUDE and any(path == p or (p.endswith("/") and path.startswith(p)) for p in INCLUDE)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=True).stdout


def member_target(out: Path, name: str) -> Path:
    """Where an archive member goes inside the export; SystemExit for a name that could land anywhere else. Windows also
    reads a backslash and "C:", so scripts/runtime/..<backslash>..<backslash>x passes a POSIX check but leaves the export
    (review 2026-09-28)."""
    rel = PurePosixPath(name)
    if "\\" in name or ":" in name or rel.is_absolute() or ".." in rel.parts:
        raise SystemExit(f"unsafe archive member name: {name!r}")
    target = out.joinpath(*rel.parts)
    if out.resolve() not in target.resolve().parents:
        raise SystemExit(f"archive member outside the export: {name!r}")
    return target


def manifest_path(out: Path, manifest: str | None) -> Path | None:
    """The manifest names the commit, an internal identity: it must stay outside the export, aliases included."""
    if not manifest:
        return None
    path, root = Path(os.path.realpath(manifest)), Path(os.path.realpath(out))
    if path == root or root in path.parents:
        raise SystemExit(f"{manifest}: the manifest names the commit and must stay outside the export")
    return path


def build(commit: str, out: Path) -> list[str]:
    archive = tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", commit)))
    written = []
    for member in archive.getmembers():
        rel = PurePosixPath(member.name)
        if not member.isfile() or not shipped(str(rel)):
            continue
        target = member_target(out, member.name)
        data = archive.extractfile(member).read()
        if str(rel) == "config/modops-rules.json":
            rules = json.loads(data.decode("utf-8"))
            rules.update(GENERIC_PROFILES)
            data = (json.dumps(rules, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(str(rel))
    for dest, src in REPLACE.items():
        (out / dest).write_bytes(git("show", f"{commit}:{src}"))
        written.append(dest)
    return sorted(written)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="new or empty folder for the export")
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--forbid-owner", required=True)
    ap.add_argument("--forbid-repository", required=True)
    ap.add_argument("--forbid-term", action="append", default=[])
    ap.add_argument("--manifest", help="JSON manifest to write outside the export")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out}: not empty")
    if REPO in out.parents or out == REPO:
        sys.exit(f"{out}: inside the repository")
    manifest = manifest_path(out, args.manifest)
    commit = git("rev-parse", "--verify", f"{args.commit}^{{commit}}").decode().strip()
    out.mkdir(parents=True, exist_ok=True)
    files = build(commit, out)
    gate = [sys.executable, "-B", str(REPO / "scripts" / "check_public_privacy.py"), "--root", str(out),
            "--forbid-owner", args.forbid_owner, "--forbid-repository", args.forbid_repository]
    for term in args.forbid_term:
        gate += ["--forbid-term", term]
    privacy = subprocess.run(gate, capture_output=True, text=True)
    env = dict(os.environ, MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1")
    for name in ("MODOPS_LOCAL_SETTINGS", "MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_DECIDER_DIR",
                 "MODOPS_RULES"):
        env.pop(name, None)  # the export must pass on its own, without this machine's settings
    tests = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_modops*.py"],
                           cwd=out, env=env, capture_output=True, text=True)
    result = {"schema": "modops.public-export.v1", "commit": commit, "files": len(files),
              "sha256": {f: hashlib.sha256((out / f).read_bytes()).hexdigest() for f in files},
              "privacy": {"exit": privacy.returncode, "tail": privacy.stdout.strip().splitlines()[-1:]},
              "tests": {"exit": tests.returncode, "tail": tests.stderr.strip().splitlines()[-3:]}}
    if manifest:
        manifest.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(privacy.stdout.strip())
    print("\n".join(result["tests"]["tail"]))
    ok = privacy.returncode == 0 and tests.returncode == 0
    print(f"PUBLIC_EXPORT={'PASS' if ok else 'FAIL'} files={len(files)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
