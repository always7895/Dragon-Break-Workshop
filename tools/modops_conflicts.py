"""Offline MO2 conflicts and the shared TES4/GRUP/subrecord walkers.

Conflict and capacity scans seek over record bodies; translation maps files and
enters only relevant groups. Entered group/subrecord boundaries and XXXX ownership
are strict. Report consumers retain explicit parse errors, never silent truncation.
Skipped groups and compressed payload validity are outside header-only validation.
"""

# Adapted from https://github.com/WingedGuardian/skyrim-ai-assistant-toolkit, tools/esp_records.py
# at 206de466b50f9ddc7d00f0e805e14d092f184db5: PluginError, subrecs, masters,
# and parse.walk boundary/depth checks. MIT; upstream notice retained below.
# Changes: lazy stream/mmap traversal, selective payload reads, cp1252 masters,
# iterative group stack and DIAL context; no eager plugin materialization.
#
# MIT License
# Copyright (c) 2026 WingedGuardian
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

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


MAX_GROUP_DEPTH = 64
COMPRESSED = 0x00040000


class PluginError(ValueError):
    """Malformed plugin structure, with an offset rather than silent truncation."""


def iter_subrecords(source, end=None, *, wanted=None):
    """Yield (tag, payload), strictly bounding XXXX to one ordinary subrecord.

    Bytes/bytearrays are record bodies and use direct buffer unpacking; yielded
    payloads are always bytes. Streams start at their current position and end at
    the supplied absolute boundary. Unwanted stream payloads are sought over.
    """
    buffered = isinstance(source, (bytes, bytearray))
    if buffered:
        buffer = memoryview(source) if isinstance(source, bytearray) else source
        pos = 0
        if end is None:
            end = len(buffer)
    else:
        pos = source.tell()
        if end is None:
            source.seek(0, 2)
            end = source.tell()
            source.seek(pos)
    big = None
    while pos < end:
        if pos + 6 > end:
            raise PluginError(f"truncated subrecord header at offset {pos}")
        if buffered:
            if pos + 6 > len(buffer):
                raise PluginError(f"truncated subrecord header at offset {pos}")
            kind, count = struct.unpack_from("<4sH", buffer, pos)
        else:
            source.seek(pos)
            header = source.read(6)
            if len(header) != 6:
                raise PluginError(f"truncated subrecord header at offset {pos}")
            kind, count = struct.unpack("<4sH", header)
        if kind == b"XXXX":
            if count != 4 or big is not None or pos + 10 > end:
                raise PluginError(f"malformed XXXX at offset {pos}")
            if buffered:
                if pos + 10 > len(buffer):
                    raise PluginError(f"truncated XXXX at offset {pos}")
                big = struct.unpack_from("<I", buffer, pos + 6)[0]
            else:
                payload = source.read(4)
                if len(payload) != 4:
                    raise PluginError(f"truncated XXXX at offset {pos}")
                big = struct.unpack("<I", payload)[0]
            pos += 10
            continue
        if big is not None:
            count, big = big, None
        following = pos + 6 + count
        if following > end:
            raise PluginError(f"subrecord payload exceeds containing record at offset {pos}")
        if wanted is None or kind in wanted:
            payload = bytes(buffer[pos + 6:following]) if buffered else source.read(count)
            if len(payload) != count:
                raise PluginError(f"truncated subrecord payload at offset {pos}")
            yield kind, payload
        pos = following
    if big is not None:
        raise PluginError(f"dangling XXXX at offset {pos}")


def read_tes4(stream, size):
    """Read TES4 metadata; preserve raw MAST bytes alongside decoded master names."""
    stream.seek(0)
    header = stream.read(24)
    if size < 24 or len(header) != 24:
        raise PluginError("plugin smaller than TES4 record header")
    if header[:4] != b"TES4":
        raise PluginError("plugin does not start with TES4")
    count, flags = struct.unpack_from("<II", header, 4)
    end = 24 + count
    if end > size:
        raise PluginError("TES4 header exceeds file")
    result = {"masters": [], "raw_masters": [], "flags": flags, "start": end,
              "version": None, "records": None}
    for kind, payload in iter_subrecords(stream, end, wanted={b"MAST", b"HEDR"}):
        if kind == b"MAST":
            result["raw_masters"].append(payload)
            result["masters"].append(payload.rstrip(b"\0").decode("cp1252", "replace"))
        elif len(payload) >= 8:
            result["version"], result["records"] = struct.unpack_from("<fI", payload)
    return result


def iter_records(stream, size, pos, *, top=None):
    """Yield (offset, tag, flags, FormID, end, dial_pos) without reading bodies.

    Both file streams and read-only mmap work. An excluded type-0 group is
    skipped as a unit; entered groups enforce their own boundaries and depth.
    DIAL context is inherited by its INFO group, then restored on group exit.
    """
    stack = [(size, None)]
    dial_pos = None
    while stack:
        boundary, previous_dial = stack[-1]
        if pos == boundary:
            stack.pop()
            dial_pos = previous_dial
            continue
        if pos + 24 > boundary:
            raise PluginError(f"truncated GRUP/record header at offset {pos}")
        stream.seek(pos)
        header = stream.read(24)
        if len(header) != 24:
            raise PluginError(f"truncated GRUP/record header at offset {pos}")
        kind, count = header[:4], struct.unpack_from("<I", header, 4)[0]
        if kind == b"GRUP":
            end = pos + count
            if count < 24 or end > boundary:
                raise PluginError(f"bad GRUP size at offset {pos}")
            if len(stack) > MAX_GROUP_DEPTH:
                raise PluginError(f"GRUP nesting exceeds {MAX_GROUP_DEPTH} at offset {pos}")
            label, group_type = header[8:12], struct.unpack_from("<I", header, 12)[0]
            if top is not None and group_type == 0 and label not in top:
                pos = end
                continue
            stack.append((end, dial_pos))
            pos += 24
            continue
        end = pos + 24 + count
        if end > boundary:
            raise PluginError(f"record extends outside containing GRUP at offset {pos}")
        flags, form_id = struct.unpack_from("<II", header, 8)
        if kind == b"DIAL":
            dial_pos = pos
        yield pos, kind, flags, form_id, end, dial_pos
        pos = end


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
            header = read_tes4(f, size)
            masters = header["masters"]
            for pos, kind, flags, form_id, _end, _dial in iter_records(f, size, header["start"]):
                if flags & COMPRESSED:
                    compressed += 1
                if kind != b"TES4" and form_id:
                    master_index, object_id = (form_id >> 24) & 0xff, form_id & 0xffffff
                    if master_index < len(masters):
                        origin = masters[master_index].casefold()
                    elif master_index == len(masters):
                        origin = path.name.casefold()
                    else:
                        errors.append(f"unresolved FormID master index {master_index} at offset {pos}")
                        continue
                    records.add((origin, object_id))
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


ESM_FLAG = 0x1
MASTER_SUFFIXES = (".esm", ".esl")


def is_master_plugin(name, path=None, cache=None):
    """True when the engine loads the plugin in the master group.

    A plugin is master-flagged by the TES4 ESM flag (0x1) or by a .esm/.esl extension. An
    unreadable or missing file falls back to the extension alone.
    """
    if str(name).casefold().endswith(MASTER_SUFFIXES):
        return True
    if path is None:
        return False
    key = str(path)
    if cache is not None and key in cache:
        return cache[key]
    flagged = False
    try:
        with Path(path).open("rb") as stream:
            head = stream.read(24)
        flagged = len(head) == 24 and head[:4] == b"TES4" and bool(
            struct.unpack_from("<I", head, 8)[0] & ESM_FLAG)
    except (OSError, struct.error):
        flagged = False
    if cache is not None:
        cache[key] = flagged
    return flagged


BASE_PLUGINS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")


def _plugin_masters(item):
    if not item:
        return []
    try:
        path = Path(item["path"])
        with path.open("rb") as stream:
            return read_tes4(stream, path.stat().st_size)["masters"]
    except (OSError, ValueError):
        return []


def hoisted_plugins(names, visible, cache=None):
    """Casefolded non-master plugins that the engine hoists into the master block.

    A non-master that is (transitively) a master of a master-flagged plugin must load before it.
    """
    visible = visible or {}
    listed = {str(n).casefold(): n for n in names}
    flags, stack = {}, []
    for key, name in listed.items():
        item = visible.get(key)
        flags[key] = is_master_plugin(name, item["path"] if item else None, cache)
        if flags[key]:
            stack.append(key)
    seen = set(stack)
    hoisted = set()
    while stack:
        key = stack.pop()
        for ref in _plugin_masters(visible.get(key)):
            ref = ref.casefold()
            if ref in listed and ref not in seen:
                seen.add(ref)
                stack.append(ref)
                if not flags.get(ref):
                    hoisted.add(ref)
    return hoisted


def effective_load_order(names, visible=None, cache=None, implicit=BASE_PLUGINS):
    """The engine's plugin order.

    First the implicit game plugins (`implicit`, in engine order: the base five, then the
    Skyrim.ccc entries), then the other master-flagged plugins, then the rest. A non-master that
    masters a master-flagged plugin is hoisted into the master block. Within each group the
    plugins.txt/loadorder.txt order is kept. `visible` maps casefolded plugin names to
    {"path": ...} (see plugin_paths) so the TES4 ESM flag can be read.
    """
    visible = visible or {}
    names = list(names)
    present = {str(n).casefold(): n for n in names}
    pinned = [present[str(n).casefold()] for n in implicit if str(n).casefold() in present]
    pinned_keys = {str(n).casefold() for n in pinned}
    hoisted = hoisted_plugins(names, visible, cache)
    masters, others = [], []
    for name in names:
        key = str(name).casefold()
        if key in pinned_keys:
            continue
        item = visible.get(key)
        path = item["path"] if item else None
        if key in hoisted or is_master_plugin(name, path, cache):
            masters.append(name)
        else:
            others.append(name)
    return pinned + masters + others


def read_plugin_list(path, *, active_only=False):
    """Plugin names of plugins.txt/loadorder.txt in file order ('*' marks active)."""
    path = Path(path)
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if active_only and not text.startswith("*"):
            continue
        rows.append(text.lstrip("*").strip())
    return rows


def load_order_problems(profile, visible, implicit=BASE_PLUGINS):
    """Hard load-order violations of the profile (empty when valid).

    Checks plugins.txt (enabled rows) for a master-flagged plugin after a non-master, and the
    effective order for an enabled plugin that loads before one of its enabled masters.
    """
    profile = Path(profile)
    active = read_plugin_list(profile / "plugins.txt", active_only=True)
    cache = {}
    problems = []
    first_other = None
    hoisted = hoisted_plugins(active, visible, cache)
    skip = {str(n).casefold() for n in implicit}
    for name in active:
        item = visible.get(name.casefold())
        if item is None or name.casefold() in hoisted:
            continue  # not visible: left to the missing-plugin handling, like check 2
        if is_master_plugin(name, item["path"] if item else None, cache):
            if first_other is not None:
                problems.append(f"{name} is master-flagged but listed after non-master {first_other} in plugins.txt")
        elif first_other is None:
            first_other = name
    effective = effective_load_order(active, visible, cache, implicit=tuple(implicit) or BASE_PLUGINS)
    position = {name.casefold(): i for i, name in enumerate(effective)}
    for name in effective:
        item = visible.get(name.casefold())
        if item is None:
            continue
        try:
            with Path(item["path"]).open("rb") as stream:
                masters = read_tes4(stream, Path(item["path"]).stat().st_size)["masters"]
        except (OSError, ValueError, PluginError):
            continue
        for master in masters:
            ref = master.casefold()
            if ref in skip or ref not in position:
                continue
            if position[ref] >= position[name.casefold()]:
                problems.append(f"{name} loads before its master {master} in the effective load order")
    return problems


# Plugins the toolkit's generators write. Only the generator's own mod (the folder that carries
# its receipt) may provide them; a copy in any other mod is stale and must never win or be filled.
GENERATOR_PLUGIN_NAMES = frozenset((
    "npc appearances merged.esp",          # EasyNPC Output
    "pgpatcher.esp", "pg_1.esp",           # PGPatcher Output
    "dyndolod.esp", "dyndolod.esm", "occlusion.esp",  # DynDOLOD Output
    "modops - leveled list merge.esp",     # ModOps - Leveled List Merge (retired by the conflict patch)
    "modops - face forward.esp",           # ModOps - Face Forward
    "modops - conflict patch.esp",         # ModOps - Conflict Patch
    *(f"modops - conflict patch {n}.esp" for n in range(2, 33)),   # numbered parts of a large patch
))
GENERATOR_RECEIPTS = (".modops-autogen.json", ".modops-generate.json")


def generator_owners(mods_dir, mods=None, generated=()):
    """{casefolded plugin name: {mod name: receipt sha256 or None}} for generator-owned plugins.

    A mod owns a plugin when its folder carries a generator receipt and holds that plugin at its
    root. The sha256 comes from the receipt's "files" map when the generator records one.
    """
    import json
    mods_dir = Path(mods_dir)
    generated_keys = {str(m).casefold() for m in generated}
    if mods is None:
        try:
            mods = [p.name for p in mods_dir.iterdir() if p.is_dir()]
        except OSError:
            return {}
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        receipt = None
        for receipt_name in GENERATOR_RECEIPTS:
            file = folder / receipt_name
            if file.is_file():
                try:
                    receipt = json.loads(file.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    receipt = {}
                break
        trusted = receipt is None and (
            mod.casefold() in generated_keys or mod.casefold() == "dyndolod output"
            or mod.casefold().startswith("dyndolod output - "))
        if receipt is None and not trusted:
            continue
        if receipt is None:
            receipt = {}
        files = receipt.get("files") if isinstance(receipt, dict) else None
        hashes = {str(k).casefold(): v for k, v in files.items()} if isinstance(files, dict) else {}
        try:
            children = list(folder.iterdir())
        except OSError:
            continue
        for item in children:
            if item.is_file() and item.suffix.casefold() in (".esp", ".esm", ".esl"):
                if trusted and item.name.casefold() not in GENERATOR_PLUGIN_NAMES:
                    continue
                digest = hashes.get(item.name.casefold())
                owners.setdefault(item.name.casefold(), {})[mod] = (
                    digest if isinstance(digest, str) else None)
    return owners


def is_foreign_generator_output(plugin, mod, owners):
    """True when `plugin` is a generator output name provided by a mod that is not its generator."""
    key = str(plugin).casefold()
    if key not in GENERATOR_PLUGIN_NAMES and key not in owners:
        return False
    if mod is None:
        return False
    return str(mod).casefold() not in {m.casefold() for m in owners.get(key, {})}


def generator_ownership_problems(mo2, enabled_lowest_first, generated=()):
    """Winning generator-output plugins that are not the generator's own, or differ from its receipt.

    Only names with a generator folder on disk are checked: with no generator output there is
    nothing the winner could shadow.
    """
    import hashlib
    mods_dir = Path(mo2) / "mods"
    owners = generator_owners(mods_dir, generated=generated)
    enabled_keys = {m.casefold() for m in enabled_lowest_first}
    problems = []
    for key, winner in sorted(plugin_paths(Path(mo2), None, enabled_lowest_first).items()):
        if key not in owners or winner["provider"] is None:
            continue
        if not any(m.casefold() in enabled_keys for m in owners[key]):
            continue
        mod = winner["provider"]
        match = next((m for m in owners[key] if m.casefold() == mod.casefold()), None)
        if match is None:
            problems.append(f"{winner['name']} is won by {mod}, not by its generator "
                            f"({', '.join(sorted(owners[key]))})")
            continue
        expected = owners[key][match]
        if expected:
            actual = hashlib.sha256(Path(winner["path"]).read_bytes()).hexdigest()
            if actual.casefold() != expected.casefold():
                problems.append(f"{winner['name']} in {mod} differs from its receipt hash")
    return problems


def scan_plugins(mo2: Path, game: Path | None, profile: Path, enabled_mods):
    visible = plugin_paths(mo2, game, enabled_mods)
    file = profile / "plugins.txt"
    listed = [(s.startswith("*"), s.lstrip("*").strip()) for s in
              file.read_text(encoding="utf-8-sig").splitlines()
              if s.strip() and not s.startswith("#")] if file.is_file() else []
    active = effective_load_order([name for enabled, name in listed if enabled], visible)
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
