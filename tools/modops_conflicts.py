"""Offline MO2 conflicts and the shared TES4/GRUP/subrecord walkers."""
from __future__ import annotations
import struct, zlib
from collections import defaultdict
from pathlib import Path
from modops_shared import hash_file, read_json_or, read_modlist_lines
MAX_GROUP_DEPTH, COMPRESSED, ESM_FLAG, MASTER_SUFFIXES, PLUGIN_EXTS = 64, 0x00040000, 0x1, (".esm", ".esl"), (".esp", ".esm", ".esl")
BASE_PLUGINS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
GENERATOR_PLUGIN_NAMES = frozenset(("npc appearances merged.esp", "pgpatcher.esp", "pg_1.esp", "dyndolod.esp", "dyndolod.esm", "occlusion.esp", "modops - leveled list merge.esp", "modops - face forward.esp", "modops - conflict patch.esp", *(f"modops - conflict patch {n}.esp" for n in range(2, 33))))
GENERATOR_RECEIPTS = (".modops-autogen.json", ".modops-generate.json")
class PluginError(ValueError): pass
def profile_mods(profile: Path): return [(s[1:].strip(), s[0] == "+") for s in read_modlist_lines(profile) if s[1:].strip()]
def ordered_mods(profile: Path): return [n for n, on in reversed(profile_mods(profile)) if on]
def priority_order(names, rules):
    names, skipped, out = list(names), [], []
    if len(identities := {n.casefold(): n for n in names}) != len(names): raise ValueError("duplicate modlist names")
    predecessors, pos = {n: set() for n in names}, {n: i for i, n in enumerate(names)}
    for row in rules:
        if (target := identities.get(str(row.get("name", "")).casefold())) is None: continue
        for key in ("after", "before"):
            if isinstance(declared := row.get(key) or [], str): raise ValueError("after/before must be a list")
            for nb in declared:
                if (ref := identities.get(str(nb).casefold())) is None: skipped.append({"name": target, "reference": nb, "rule": key})
                else: predecessors[target if key == "after" else ref].add(ref if key == "after" else target)
    while predecessors:
        if not (ready := [n for n, needs in predecessors.items() if not needs]): raise ValueError("catalogue after/before priority cycle")
        out.append(item := min(ready, key=pos.__getitem__))
        del predecessors[item]
        for req in predecessors.values(): req.discard(item)
    return out, skipped
def scan_files(mods: Path, ordered, expected_winners=None):
    expected_winners = {str(k).replace("\\", "/").casefold(): v for k, v in (expected_winners or {}).items()}
    seen = defaultdict(list)
    for name in ordered:
        if not (folder := mods / name).is_dir(): continue
        for path in folder.rglob("*"):
            if not path.is_symlink() and path.is_file() and (rel := path.relative_to(folder).as_posix()) not in (".modops-install.json", ".modops-generate.json"):
                seen[rel.casefold()].append((name, rel))
    conflicts = []
    for key, owners in sorted(seen.items()):
        if len(distinct := list(dict.fromkeys(n for n, _ in owners))) < 2: continue
        expected, winner = expected_winners.get(key), distinct[-1]
        conflicts.append({"file": owners[-1][1], "winner": winner, "losers": distinct[:-1], "expected_winner": expected, "unexpected": bool(expected and str(expected).casefold() != winner.casefold())})
    return conflicts
def iter_subrecords(source, end=None, *, wanted=None):
    buffered = isinstance(source, (bytes, bytearray, memoryview))
    if buffered:
        buf, pos, end = (memoryview(source) if isinstance(source, bytearray) else source), 0, (len(source) if end is None else end)
    else:
        pos = source.tell()
        if end is None:
            source.seek(0, 2)
            end = source.tell()
            source.seek(pos)
    big = None
    while pos < end:
        if pos + 6 > end or (buffered and pos + 6 > len(buf)): raise PluginError(f"truncated subrecord header at offset {pos}")
        if buffered: kind, count = struct.unpack_from("<4sH", buf, pos)
        else:
            source.seek(pos)
            if len(hdr := source.read(6)) != 6: raise PluginError(f"truncated subrecord header at offset {pos}")
            kind, count = struct.unpack("<4sH", hdr)
        if kind == b"XXXX":
            if count != 4 or big is not None or pos + 10 > end or (buffered and pos + 10 > len(buf)): raise PluginError(f"malformed XXXX at offset {pos}")
            if buffered: big = struct.unpack_from("<I", buf, pos + 6)[0]
            else:
                if len(xlen := source.read(4)) != 4: raise PluginError(f"truncated XXXX at offset {pos}")
                big = struct.unpack("<I", xlen)[0]
            pos += 10
            continue
        if big is not None: count, big = big, None
        if (nxt := pos + 6 + count) > end: raise PluginError(f"subrecord payload exceeds containing record at offset {pos}")
        if wanted is None or kind in wanted:
            if len(payload := bytes(buf[pos + 6:nxt]) if buffered else source.read(count)) != count: raise PluginError(f"truncated subrecord payload at offset {pos}")
            yield kind, payload
        pos = nxt
    if big is not None: raise PluginError(f"dangling XXXX at offset {pos}")
def read_tes4(stream, size):
    stream.seek(0)
    if size < 24 or len(hdr := stream.read(24)) != 24 or hdr[:4] != b"TES4": raise PluginError("plugin does not start with TES4")
    count, flags = struct.unpack_from("<II", hdr, 4)
    if (end := 24 + count) > size: raise PluginError("TES4 header exceeds file")
    out = {"masters": [], "raw_masters": [], "flags": flags, "start": end, "version": None, "records": None}
    for kind, payload in iter_subrecords(stream, end, wanted={b"MAST", b"HEDR"}):
        if kind == b"MAST":
            out["raw_masters"].append(payload)
            out["masters"].append(payload.rstrip(b"\0").decode("cp1252", "replace"))
        elif len(payload) >= 8: out["version"], out["records"] = struct.unpack_from("<fI", payload)
    return out
def iter_records(stream, size, pos, *, top=None):
    stack, dial_pos = [(size, None)], None
    while stack:
        boundary, prev_dial = stack[-1]
        if pos == boundary:
            stack.pop()
            dial_pos = prev_dial
            continue
        if pos + 24 > boundary: raise PluginError(f"truncated GRUP/record header at offset {pos}")
        stream.seek(pos)
        if len(hdr := stream.read(24)) != 24: raise PluginError(f"truncated GRUP/record header at offset {pos}")
        kind, count = hdr[:4], struct.unpack_from("<I", hdr, 4)[0]
        if kind == b"GRUP":
            if count < 24 or (end := pos + count) > boundary: raise PluginError(f"bad GRUP size at offset {pos}")
            if len(stack) > MAX_GROUP_DEPTH: raise PluginError(f"GRUP nesting exceeds {MAX_GROUP_DEPTH} at offset {pos}")
            if top is not None and struct.unpack_from("<I", hdr, 12)[0] == 0 and hdr[8:12] not in top:
                pos = end
                continue
            stack.append((end, dial_pos))
            pos += 24
            continue
        if (end := pos + 24 + count) > boundary: raise PluginError(f"record extends outside containing GRUP at offset {pos}")
        flags, form_id = struct.unpack_from("<II", hdr, 8)
        if kind == b"DIAL": dial_pos = pos
        yield pos, kind, flags, form_id, end, dial_pos
        pos = end
def resolve_formid(form_id, masters, own):
    if not form_id: return None
    idx, obj = (form_id >> 24) & 0xff, form_id & 0xffffff
    if idx < len(masters): return masters[idx].casefold(), obj
    if idx == len(masters): return own.casefold(), obj
    raise PluginError(f"unresolved FormID master index {idx}")
def decompress_record(body, max_size=128 << 20):
    if len(body) < 4: raise PluginError("compressed record lacks declared unpacked size")
    if (declared := struct.unpack_from("<I", body)[0]) > max_size: raise PluginError(f"unreasonable decompressed record size {declared}")
    z = zlib.decompressobj()
    inflated = z.decompress(body[4:], declared + 1) + z.flush()
    if not z.eof or z.unused_data or len(inflated) != declared: raise PluginError(f"compressed record length mismatch declared={declared} actual={len(inflated)}")
    return inflated
def pack_subrecord(tag, payload):
    tag = tag.encode("latin-1") if isinstance(tag, str) else tag
    return (b"XXXX" + struct.pack("<HI", 4, len(payload)) + tag + struct.pack("<H", 0) + payload) if len(payload) > 0xffff else (tag + struct.pack("<H", len(payload)) + payload)
def pack_record(header, body, form_id=None):
    return header[:4] + struct.pack("<II", len(body), struct.unpack_from("<I", header, 8)[0] & ~COMPRESSED) + (header[12:16] if form_id is None else struct.pack("<I", form_id)) + header[16:24] + body
def pack_grup(label, inner, group_type=0):
    return b"GRUP" + struct.pack("<I", 24 + len(inner)) + (label.encode("latin-1") if isinstance(label, str) else label) + struct.pack("<IHHHH", group_type, 0, 0, 0, 0) + inner
def stat_sha256(path, cache=None):
    try: info = (path := Path(path)).stat()
    except OSError: return None
    stamp, key = [info.st_size, info.st_mtime_ns], str(path)
    if cache is not None and isinstance(hit := cache.get(key), list) and hit[:2] == stamp: return hit[2]
    digest = hash_file(path)
    if cache is not None: cache[key] = stamp + [digest]
    return digest
def plugin_records(path: Path):
    records, masters, compressed, errors = set(), [], 0, []
    try:
        with path.open("rb") as f:
            header = read_tes4(f, size := path.stat().st_size)
            masters = header["masters"]
            for pos, kind, flags, form_id, _end, _dial in iter_records(f, size, header["start"]):
                compressed += bool(flags & COMPRESSED)
                if kind != b"TES4" and form_id:
                    try: records.add(resolve_formid(form_id, masters, path.name))
                    except PluginError: errors.append(f"unresolved FormID master index {(form_id >> 24) & 0xff} at offset {pos}")
    except (OSError, ValueError, struct.error) as exc: errors.append(f"parse error: {type(exc).__name__}: {exc}")
    return {"masters": masters, "records": records, "compressed_records_skipped": compressed, "errors": errors}
def plugin_paths(mo2: Path, game: Path | None, enabled_mods):
    visible = {}
    folders = ([game / "Data"] if game is not None else []) + [mo2 / "mods" / n for n in enabled_mods]
    for base, prov in zip(folders, ([None] if game is not None else []) + list(enabled_mods)):
        if base.is_dir():
            for p in sorted(base.iterdir()):
                if p.is_file() and p.suffix.lower() in PLUGIN_EXTS: visible[p.name.casefold()] = {"name": p.name, "path": p, "provider": prov}
    return visible
def is_master_plugin(name, path=None, cache=None):
    if str(name).casefold().endswith(MASTER_SUFFIXES): return True
    if path is None: return False
    if cache is not None and (key := str(path)) in cache: return cache[key]
    flagged = False
    try:
        with Path(path).open("rb") as s: head = s.read(24)
        flagged = len(head) == 24 and head[:4] == b"TES4" and bool(struct.unpack_from("<I", head, 8)[0] & ESM_FLAG)
    except (OSError, struct.error): pass
    if cache is not None: cache[str(path)] = flagged
    return flagged
def _plugin_masters(item):
    if not item: return []
    try:
        with (p := Path(item["path"])).open("rb") as s: return read_tes4(s, p.stat().st_size)["masters"]
    except (OSError, ValueError): return []
def hoisted_plugins(names, visible, cache=None):
    visible, listed = visible or {}, {str(n).casefold(): n for n in names}
    flags = {k: is_master_plugin(n, visible[k]["path"] if k in visible else None, cache) for k, n in listed.items()}
    stack = [k for k, v in flags.items() if v]
    seen, hoisted = set(stack), set()
    while stack:
        for ref in _plugin_masters(visible.get(stack.pop())):
            if (rk := ref.casefold()) in listed and rk not in seen:
                seen.add(rk)
                stack.append(rk)
                if not flags.get(rk): hoisted.add(rk)
    return hoisted
def effective_load_order(names, visible=None, cache=None, implicit=BASE_PLUGINS):
    visible, names = visible or {}, list(names)
    present = {str(n).casefold(): n for n in names}
    pinned = [present[str(n).casefold()] for n in implicit if str(n).casefold() in present]
    pinned_keys, hoisted, masters, others = {str(n).casefold() for n in pinned}, hoisted_plugins(names, visible, cache), [], []
    for name in names:
        if (k := str(name).casefold()) not in pinned_keys:
            (masters if k in hoisted or is_master_plugin(name, visible[k]["path"] if k in visible else None, cache) else others).append(name)
    return pinned + masters + others
def read_plugin_list(path, *, active_only=False):
    if not (path := Path(path)).is_file(): return []
    return [t.lstrip("*").strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
            if (t := line.strip()) and not t.startswith("#") and (not active_only or t.startswith("*"))]
def load_order_problems(profile, visible, implicit=BASE_PLUGINS):
    active = read_plugin_list(Path(profile) / "plugins.txt", active_only=True)
    cache, problems, first_other, hoisted, skip = {}, [], None, hoisted_plugins(active, visible, {}), {str(n).casefold() for n in implicit}
    for name in active:
        if (item := visible.get(name.casefold())) is None or name.casefold() in hoisted: continue
        if is_master_plugin(name, item["path"], cache):
            if first_other is not None: problems.append(f"{name} is master-flagged but listed after non-master {first_other} in plugins.txt")
        elif first_other is None: first_other = name
    effective = effective_load_order(active, visible, cache, implicit=tuple(implicit) or BASE_PLUGINS)
    pos = {n.casefold(): i for i, n in enumerate(effective)}
    for name in effective:
        if (item := visible.get(name.casefold())) is None: continue
        for master in _plugin_masters(item):
            if (ref := master.casefold()) not in skip and ref in pos and pos[ref] >= pos[name.casefold()]:
                problems.append(f"{name} loads before its master {master} in the effective load order")
    return problems
def generator_owners(mods_dir, mods=None, generated=()):
    mods_dir, gen_keys = Path(mods_dir), {str(m).casefold() for m in generated}
    if mods is None:
        try: mods = [p.name for p in mods_dir.iterdir() if p.is_dir()]
        except OSError: return {}
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        receipt = next((read_json_or(folder / rn, {}) for rn in GENERATOR_RECEIPTS if (folder / rn).is_file()), None)
        trusted = receipt is None and (mod.casefold() in gen_keys or mod.casefold() == "dyndolod output" or mod.casefold().startswith("dyndolod output - "))
        if receipt is None and not trusted: continue
        files = (receipt or {}).get("files") if isinstance(receipt, dict) else None
        hashes = {str(k).casefold(): v for k, v in files.items()} if isinstance(files, dict) else {}
        try: children = list(folder.iterdir())
        except OSError: continue
        for item in children:
            if item.is_file() and item.suffix.casefold() in PLUGIN_EXTS and not (trusted and item.name.casefold() not in GENERATOR_PLUGIN_NAMES):
                owners.setdefault(item.name.casefold(), {})[mod] = d if isinstance(d := hashes.get(item.name.casefold()), str) else None
    return owners
def is_foreign_generator_output(plugin, mod, owners):
    key = str(plugin).casefold()
    return False if ((key not in GENERATOR_PLUGIN_NAMES and key not in owners) or mod is None) else str(mod).casefold() not in {m.casefold() for m in owners.get(key, {})}
def generator_ownership_problems(mo2, enabled_lowest_first, generated=()):
    owners, enabled_keys, problems = generator_owners(Path(mo2) / "mods", generated=generated), {m.casefold() for m in enabled_lowest_first}, []
    for key, winner in sorted(plugin_paths(Path(mo2), None, enabled_lowest_first).items()):
        if key not in owners or winner["provider"] is None or not any(m.casefold() in enabled_keys for m in owners[key]): continue
        mod = winner["provider"]
        if (match := next((m for m in owners[key] if m.casefold() == mod.casefold()), None)) is None:
            problems.append(f"{winner['name']} is won by {mod}, not by its generator ({', '.join(sorted(owners[key]))})")
        elif owners[key][match] and hash_file(Path(winner["path"])).casefold() != owners[key][match].casefold():
            problems.append(f"{winner['name']} in {mod} differs from its receipt hash")
    return problems
def scan_plugins(mo2: Path, game: Path | None, profile: Path, enabled_mods):
    active = effective_load_order(read_plugin_list(profile / "plugins.txt", active_only=True), visible := plugin_paths(mo2, game, enabled_mods))
    order, issues, owners, counts = {n.casefold(): i for i, n in enumerate(active)}, [{"plugin": n, "issue": "ACTIVE_PLUGIN_MISSING"} for n in active if n.casefold() not in visible], defaultdict(list), {}
    for name in active:
        if (key := name.casefold()) not in visible: continue
        rec = plugin_records(visible[key]["path"])
        counts[name] = {"records": len(rec["records"]), "compressed_records_skipped": rec["compressed_records_skipped"]}
        issues.extend({"plugin": name, "issue": "PARSE_WARNING", "detail": e} for e in rec["errors"][:10])
        issues.extend({"plugin": name, "issue": iss, "master": m} for m in rec["masters"] if (iss := "MISSING_MASTER" if (mk := m.casefold()) not in visible else "DISABLED_MASTER" if mk not in order else "MASTER_ORDER" if order[mk] >= order[key] else None))
        for r in rec["records"]: owners[r].append(name)
    return {"issues": issues, "record_conflicts": [{"origin": o, "formid": f"{oid:06X}", "winner": ps[-1], "losers": ps[:-1]} for (o, oid), ps in sorted(owners.items()) if len(ps) >= 2 and (ps.sort(key=lambda x: order.get(x.casefold(), -1)) or True)], "record_counts": counts}
