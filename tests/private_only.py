"""Shared rule for tests that read a file the public export does not ship.

The public snapshot (scripts/export_public.py) carries the toolkit and its tests but not the agent guidance, CI, MCP
configuration, most of docs/ or the private README. A test that reads one of those files calls `require`; what happens when
the file is absent depends on where the tests run:

- In the private repository (AGENTS.md or scripts/export_public.py exists, and the export never ships either) a missing file is
  a FAILURE with a clear message: the test must run there, so a deleted or misplaced file cannot turn it into a skip.
- Elsewhere (the public export) it skips, with a message that says "private repository only".

This is a skip rule, never a way to loosen an assertion: a test that runs makes exactly the assertions it always made.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Files that exist in the private repository and are shipped by no export (EXCLUDE or never INCLUDEd): either one marks it.
PRIVATE_MARKERS = ("AGENTS.md", "scripts/export_public.py")


def private_repository() -> bool:
    return any((ROOT / name).exists() for name in PRIVATE_MARKERS)


def missing(*relative: str) -> list[str]:
    """The given repository-relative paths that do not exist."""
    return [name for name in relative if not (ROOT / name).exists()]


def reason(*relative: str) -> str:
    return "private repository only: " + ", ".join(relative) + " is not shipped in the public export"


def require(*relative: str) -> None:
    """Fail (private repository) or skip (public export) the running test when one of the exact paths is absent."""
    absent = missing(*relative)
    if not absent:
        return
    if private_repository():
        raise AssertionError("required file missing in the private repository: " + ", ".join(absent)
                             + " (a skip is only for the public export; restore the file)")
    raise unittest.SkipTest(reason(*absent))
