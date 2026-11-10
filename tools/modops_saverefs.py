"""Conservative Skyrim .ess plugin-reference evidence (read-only).

A save's load order is not optional: any named plugin in the header
blocks object-ID compaction, unless the owner explicitly opts into that
one exact plugin with --compact-plugin. Unverifiable headers fail closed.
"""
from __future__ import annotations

import re
from pathlib import Path

SAVE_MAGIC = b"TESV_SAVEGAME"
PLUGIN_ASCII = re.compile(rb"(?i)[a-z0-9 _+.()'\[\]-]{1,180}\.(?:esp|esm|esl)")
MAX_HEADER = 16 << 20


def save_roots(ctx):
    return [Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves"]


def parse_ess_plugins(path):
    """Return (plugin names, verified). Malformed/opaque => ([], False).

    We scan the bounded header, not the whole save, and accept both the
    native 8-bit plugin strings and UTF-16LE strings. The listed game
    plugins require a canonical TESV_SAVEGAME header; no magic is unknown.
    """
    path = Path(path)
    size = path.stat().st_size
    if size < len(SAVE_MAGIC) + 4:
        return [], False
    with path.open("rb") as f:
        raw = f.read(min(size, MAX_HEADER))
    if not raw.startswith(SAVE_MAGIC):
        return [], False
    # Validate an allocated header length even though different game builds
    # position the plugin-info section differently after the screenshot.
    n = int.from_bytes(raw[len(SAVE_MAGIC):len(SAVE_MAGIC) + 4], "little")
    if n <= 0 or n > MAX_HEADER or len(raw) < len(SAVE_MAGIC) + 4 + n:
        return [], False
    names = {m.group().decode("ascii", "replace").strip() for m in
             PLUGIN_ASCII.finditer(raw)}
    # Some older tools encode strings as UTF-16LE even inside otherwise
    # 8-bit Skyrim metadata. Extract only full plugin-like spans.
    try:
        wide = raw[::2].replace(b"\0", b" ")
        names.update(m.group().decode("ascii", "replace").strip() for m in
                     PLUGIN_ASCII.finditer(wide))
    except (IndexError, UnicodeError):
        return [], False
    # A valid header with no recognizable plugin-info list is not proof
    # there are no dependencies. A conservative UNKNOWN refuses rewrite.
    return sorted(names, key=str.casefold), bool(names)


def save_blocker(ctx, plugin, *, owner_override=False):
    """Returns a reason or None; unknown/locked saves are never ignored."""
    target = plugin.casefold()
    for root in save_roots(ctx):
        if not root.is_dir():
            continue
        try:
            files = sorted(root.glob("*.ess"))
        except OSError:
            return "SAVE_SCAN_FAILED"
        for file in files:
            try:
                names, verified = parse_ess_plugins(file)
            except (OSError, ValueError):
                return "SAVE_HEADER_UNREADABLE"
            if not verified:
                return "SAVE_PLUGIN_LIST_UNVERIFIED"
            if target in {name.casefold() for name in names} and not owner_override:
                return "SAVE_REFERENCES_PLUGIN"
    return None



def newest_save_plugin_sets(ctx):
    """SU2: inspect newest .ess in each save root once, reporting uncertainty."""
    names, unverified = set(), []
    for root in save_roots(ctx):
        if not root.is_dir():
            continue
        try:
            candidates = [p for p in root.glob("*.ess") if p.is_file()]
            if not candidates:
                continue
            newest = max(candidates, key=lambda p: p.stat().st_mtime)
            found, verified = parse_ess_plugins(newest)
        except (OSError, ValueError):
            unverified.append(str(root))
            continue
        if not verified:
            unverified.append(str(newest))
        names.update(name.casefold() for name in found)
    return names, unverified
