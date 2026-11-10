"""Shared stdlib-only file and process primitives for ModOps tools."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path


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
