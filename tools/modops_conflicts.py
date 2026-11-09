"""Minimal offline MO2 file/plugin conflict analysis. No third-party packages."""

from __future__ import annotations

import struct
from collections import defaultdict
from pathlib import Path


def profile_mods(profile: Path):
    """Read modlist file order, highest priority first; '+' means enabled."""
    path = profile / "modlist.txt"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [(line[1:].strip(), line.startswith("+")) for line in lines
            if line and line[0] in "+-" and line[1:].strip()]


def ordered_mods(profile: Path):
    """Return enabled mods lowest-first for last-wins resolvers."""
    return [name for name, enabled in reversed(profile_mods(profile)) if enabled]


def priority_order(names, rules):
    """Apply after/before constraints to lowest-first priority order."""
    names = list(names)
    identities = {name.casefold(): name for name in names}
    if len(identities) != len(names):
        raise ValueError("duplicate modlist names")
    predecessors = {name: set() for name in names}
    skipped = []
    for row in rules:
        target = identities.get(str(row.get("name", "")).casefold())
        if target is None:
            continue
        for key in ("after", "before"):
            declared = row.get(key) or []
            if isinstance(declared, str):
                raise ValueError("after/before must be a list")
            for neighbor in declared:
                reference = identities.get(str(neighbor).casefold())
                if reference is None:
                    skipped.append({"name": target, "reference": neighbor, "rule": key})
                elif key == "after":
                    predecessors[target].add(reference)
                else:
                    predecessors[reference].add(target)
    out, position = [], {n: i for i, n in enumerate(names)}
    while predecessors:
        ready = [n for n, needs in predecessors.items() if not needs]
        if not ready:
            raise ValueError("catalogue after/before priority cycle")
        item = min(ready, key=lambda n: position[n])
        out.append(item)
        del predecessors[item]
        for req in predecessors.values():
            req.discard(item)
    return out, skipped


def scan_files(mods: Path, ordered, expected_winners=None):
    """Locate loose-file collisions; ordered is lowest-first, so last wins.

    BA2/BSA internals and game-Data files are not loose-file mod overrides.
    """
    expected_winners = {str(k).replace("\\", "/").casefold(): v
                        for k, v in (expected_winners or {}).items()}
    seen = defaultdict(list)
    for name in ordered:
        folder = mods / name
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(folder).as_posix()
            if relative in (".modops-install.json", ".modops-generate.json"):
                continue
            key = relative.casefold()
            seen[key].append((name, relative))
    conflicts = []
    for key, owners in sorted(seen.items()):
        distinct = list(dict.fromkeys(n for n, _ in owners))
        if len(distinct) < 2:
            continue
        expected = expected_winners.get(key)
        winner = distinct[-1]
        conflicts.append({"file": owners[-1][1], "winner": winner,
                          "losers": distinct[:-1], "expected_winner": expected,
                          "unexpected": bool(expected and str(expected).casefold() != winner.casefold())})
    return conflicts


def _header_masters(handle, content_size):
    """Parse only TES4 header subrecords, including extended XXXX sizes."""
    data = handle.read(min(content_size, 16 * 1024 * 1024))
    result = []
    offset, big_size = 0, None
    while offset + 6 <= len(data):
        kind = data[offset:offset + 4]
        size = int.from_bytes(data[offset + 4:offset + 6], "little")
        offset += 6
        if kind == b"XXXX":
            if size != 4 or offset + 4 > len(data):
                break
            big_size = int.from_bytes(data[offset:offset + 4], "little")
            offset += 4
            continue
        if big_size is not None:
            size = big_size
            big_size = None
        if offset + size > len(data):
            break
        if kind == b"MAST":
            result.append(data[offset:offset + size].rstrip(b"\0").decode("cp1252", "replace"))
        offset += size
    return result


def plugin_records(path: Path):
    """Read TES4/GRUP/record headers, never decompress or process record payloads.

    Normalize a full FormID to (originating master, 24-bit object ID), accounting
    for each plugin's own master index rather than comparing raw FormIDs.
    """
    records = set()
    masters = []
    compressed = 0
    errors = []
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            if size < 24:
                raise ValueError("plugin smaller than TES4 record header")
            top = f.read(24)
            if top[:4] != b"TES4":
                raise ValueError("plugin does not start with TES4")
            header_size = struct.unpack_from("<I", top, 4)[0]
            if header_size > size - 24:
                raise ValueError("TES4 header exceeds file")
            masters = _header_masters(f, header_size)
            f.seek(24 + header_size)
            end_stack = [size]
            while end_stack:
                pos = f.tell()
                if pos == end_stack[-1]:
                    end_stack.pop()
                    continue
                if pos > end_stack[-1] or pos + 24 > end_stack[-1]:
                    raise ValueError("truncated GRUP/record header")
                header = f.read(24)
                kind, count = header[:4], struct.unpack_from("<I", header, 4)[0]
                if kind == b"GRUP":
                    if count < 24 or pos + count > end_stack[-1]:
                        raise ValueError("bad GRUP size")
                    end_stack.append(pos + count)
                    continue
                end = pos + 24 + count
                if end > end_stack[-1]:
                    raise ValueError("record extends outside containing GRUP")
                flags, form_id = struct.unpack_from("<II", header, 8)
                if flags & 0x00040000:
                    compressed += 1  # skip compressed payload by declared size
                if kind != b"TES4" and form_id:
                    master_index, object_id = (form_id >> 24) & 0xff, form_id & 0xffffff
                    if master_index < len(masters):
                        origin = masters[master_index].casefold()
                    elif master_index == len(masters):
                        origin = path.name.casefold()
                    else:
                        errors.append(f"unresolved FormID master index {master_index} at offset {pos}")
                        f.seek(end)
                        continue
                    records.add((origin, object_id))
                f.seek(end)
    except (OSError, ValueError, struct.error) as exc:
        errors.append(f"parse error: {type(exc).__name__}: {exc}")
    return {"masters": masters, "records": records,
            "compressed_records_skipped": compressed, "errors": errors}


def plugin_paths(mo2: Path, game: Path | None, enabled_mods):
    """Build plugin winners from lowest-first enabled_mods (vanilla Data lowest)."""
    visible = {}
    if game is not None:
        base = game / "Data"
        if base.is_dir():
            for path in sorted(base.iterdir()):
                if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                    visible[path.name.casefold()] = {"name": path.name, "path": path, "provider": None}
    for name in enabled_mods:
        base = mo2 / "mods" / name
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                visible[path.name.casefold()] = {"name": path.name, "path": path, "provider": name}
    return visible


def scan_plugins(mo2: Path, game: Path | None, profile: Path, enabled_mods):
    visible = plugin_paths(mo2, game, enabled_mods)
    file = profile / "plugins.txt"
    listed = [(s.startswith("*"), s.lstrip("*").strip()) for s in
              file.read_text(encoding="utf-8-sig").splitlines()
              if s.strip() and not s.startswith("#")] if file.is_file() else []
    active = [name for enabled, name in listed if enabled]
    order = {name.casefold(): i for i, name in enumerate(active)}
    issues = []
    for name in active:
        if name.casefold() not in visible:
            issues.append({"plugin": name, "issue": "ACTIVE_PLUGIN_MISSING"})
    owners = defaultdict(list)
    counts = {}
    for name in active:
        key = name.casefold()
        if key not in visible:
            continue
        record = plugin_records(visible[key]["path"])
        counts[name] = {"records": len(record["records"]),
                        "compressed_records_skipped": record["compressed_records_skipped"]}
        issues.extend({"plugin": name, "issue": "PARSE_WARNING", "detail": e} for e in record["errors"][:10])
        for master in record["masters"]:
            mk = master.casefold()
            if mk not in visible:
                issues.append({"plugin": name, "issue": "MISSING_MASTER", "master": master})
            elif mk not in order:
                issues.append({"plugin": name, "issue": "DISABLED_MASTER", "master": master})
            elif order[mk] >= order[key]:
                issues.append({"plugin": name, "issue": "MASTER_ORDER", "master": master})
        for rec in record["records"]:
            owners[rec].append(name)
    overlaps = []
    for (origin, object_id), plugins in sorted(owners.items()):
        if len(plugins) < 2:
            continue
        plugins.sort(key=lambda x: order.get(x.casefold(), -1))
        overlaps.append({"origin": origin, "formid": f"{object_id:06X}",
                         "winner": plugins[-1], "losers": plugins[:-1]})
    return {"issues": issues, "record_conflicts": overlaps, "record_counts": counts}
