"""Shared stdlib-only file and process primitives for ModOps tools."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def inherited_temp_dir(parent, prefix):
    """Stage publishable folders with the parent's DACL, not tempfile's 0o700."""
    parent = Path(parent)
    if not isinstance(prefix, str) or not prefix or "/" in prefix or "\\" in prefix:
        raise ValueError("invalid inherited temporary directory prefix")
    for _ in range(32):
        stage = parent / (prefix + secrets.token_hex(10))
        try:
            os.mkdir(stage)  # No mode: Windows inherits the parent's security descriptor.
            break
        except FileExistsError:
            continue
    else:
        raise FileExistsError("could not allocate inherited temporary directory")

    def unlock(func, path, _exc):
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        func(path)

    try:
        yield stage
    finally:
        original = sys.exc_info()[1]
        try:
            shutil.rmtree(stage, onerror=unlock)
        except Exception as exc:
            message = f"could not clean inherited staging directory {stage}: {exc}"
            if original is not None and hasattr(original, "add_note"):
                original.add_note(message)
            print(f"[temp] warning: {message}", file=sys.stderr)


def hash_file(path: Path, algorithm: str = "sha256") -> str:
    """Hash file contents in bounded chunks, without reading the entire file."""
    h = hashlib.new(algorithm)
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path, *, encoding="utf-8-sig"):
    """Read a UTF-8 JSON file; callers retain their own validation/fallbacks."""
    with Path(path).open(encoding=encoding) as handle:
        return json.load(handle)


def atomic_replace_bytes(path: Path, data: bytes, *, make_parents=False,
                         durable=False, suffix=".modops-tmp") -> None:
    """Replace a file from its adjacent temporary file.

    Durable mode uses a unique temp plus flush/fsync for MCM receipts.
    Other call sites retain their original fixed temporary name and cleanup.
    """
    path = Path(path)
    if make_parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    if durable:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return
    temp = path.with_name(path.name + suffix)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def terminate_tree(pid: int, *, runner=None, text=False, timeout=None):
    """Stop only a caller-owned Windows process tree via taskkill."""
    options = {"capture_output": True, "check": False}
    if text:
        options["text"] = True
    if timeout is not None:
        options["timeout"] = timeout
    return (runner or subprocess.run)(
        ["taskkill", "/PID", str(pid), "/T", "/F"], **options)
