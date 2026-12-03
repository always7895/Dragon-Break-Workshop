"""Conservative, reversible ESL FormID compaction for supported TES4 layouts."""
from __future__ import annotations
import datetime as dt, io, os, re, struct, tempfile, zlib
from pathlib import Path
from modops_archive_refs import archive_reference
from modops_conflicts import COMPRESSED, PLUGIN_EXTS, decompress_record, iter_records, iter_subrecords, ordered_mods, read_tes4
from modops_reference_index import MEDIA as MEDIA_SUFFIXES
from modops_shared import atomic_replace_bytes, read_json, read_json_or, sha256_bytes, write_json
from modops_stability import LIGHT_FLAG, eligibility, scan_formids
FORMS_IN_GROUP_LABEL, MAX_RECORD = frozenset((1, 6, 7, 8, 9, 10)), 128 << 20
TEXT_SUFFIXES = frozenset((".ini", ".json", ".toml", ".txt", ".yaml", ".yml", ".xml", ".psc"))
LAYOUTS = {
    b"FLST": {b"EDID": "O", b"FULL": "O", b"LNAM": "P"}, b"KYWD": {b"EDID": "O", b"CNAM": "O", b"TNAM": "O"},
    b"STAT": {b"EDID": "O", b"OBND": "O", b"MODL": "O", b"MODT": "O", b"MODS": "U", b"WNAM": "P"},
    b"MISC": {b"EDID": "O", b"FULL": "O", b"OBND": "O", b"MODL": "O", b"DATA": "O", b"KSIZ": "O", b"KWDA": "A", b"CNAM": "P"},
    b"REFR": {b"EDID": "O", b"NAME": "P", b"DATA": "O", b"XSCL": "O", b"XOWN": "P", b"XESP": "E", b"XLCM": "O", b"XMRK": "O"},
    b"CELL": {b"EDID": "O", b"FULL": "O", b"DATA": "O", b"XCLW": "O", b"XOWN": "P", b"XCCM": "P", b"LTMP": "P", b"XCLR": "A"},
}
SUPPORTED_RECORDS = tuple(k.decode("ascii") for k in LAYOUTS)
PLUGIN_SUFFIXES = set(PLUGIN_EXTS)
class CompactSkip(ValueError):
    def __init__(self, reason, detail=""):
        self.reason, self.detail = reason, detail
        super().__init__(reason + (": " + detail if detail else ""))
def digest(blob): return sha256_bytes(blob)
def hedr_version(path):
    with (p := Path(path)).open("rb") as f: return read_tes4(f, p.stat().st_size)["version"] or 0
def allocation(info):
    if len(set(ids := info["new_ids"])) != len(ids): raise CompactSkip("DUPLICATE_NEW_FORMID")
    reserved, version = {v for v in ids if 0 <= v <= 0xFFF}, float(info.get("hedr_version") or 0)
    high_free = [i for i in range(0x800, 0x1000) if i not in reserved]
    if sum(o > 0xfff for o in ids) > len(high_free) and version < 1.71 - 1e-5: raise CompactSkip("FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS")
    lower = [i for i in range(1, 0x800) if i not in reserved] if version >= 1.71 - 1e-5 else []
    free, own_index, changed = iter(high_free + lower), len(info["masters"]), {}
    for old in ids:
        if old > 0xFFF:
            try: obj = next(free)
            except StopIteration as exc: raise CompactSkip("NO_ESL_SLOTS") from exc
            changed[(own_index << 24) | old] = (own_index << 24) | obj
    if not changed: raise CompactSkip("ALREADY_ELIGIBLE")
    return changed
def _subrecords(body, kind, mapping):
    if (layout := LAYOUTS.get(kind)) is None: raise CompactSkip("UNSUPPORTED_RECORD", kind.decode("ascii", "replace"))
    output, pos, big, count = bytearray(body), 0, None, 0
    while pos < len(body):
        if pos + 6 > len(body): raise CompactSkip("BAD_SUBRECORD", "truncated header")
        sub, size = struct.unpack_from("<4sH", body, pos)
        if sub == b"XXXX":
            if size != 4 or big is not None or pos + 10 > len(body): raise CompactSkip("BAD_SUBRECORD", "invalid XXXX extension")
            big = struct.unpack_from("<I", body, pos + 6)[0]
            pos += 10
            continue
        if big is not None: size, big = big, None
        if (end := pos + 6 + size) > len(body): raise CompactSkip("BAD_SUBRECORD", "payload outside record")
        if (method := layout.get(sub)) is None: raise CompactSkip("UNSUPPORTED_RECORD", f"{kind.decode('ascii', 'replace')}/{sub.decode('ascii', 'replace')}")
        if method in ("P", "E"):
            if size != (4 if method == "P" else 8): raise CompactSkip("BAD_REFERENCE_LAYOUT", f"{kind.decode()}/{sub.decode()}")
            offsets = (0,)
        elif method == "A":
            if size % 4: raise CompactSkip("BAD_REFERENCE_LAYOUT", "FormID array length")
            offsets = range(0, size, 4)
        elif method == "O": offsets = ()
        else: raise CompactSkip("UNSUPPORTED_REFERENCE_LAYOUT" if method == "U" else "UNSUPPORTED_LAYOUT", f"{kind.decode()}/{sub.decode()}" if method == "U" else str(method))
        for off in offsets:
            if (old := struct.unpack_from("<I", body, addr := pos + 6 + off)[0]) in mapping: struct.pack_into("<I", output, addr, mapping[old])
        count += 1
        pos = end
    if big is not None: raise CompactSkip("BAD_SUBRECORD", "dangling XXXX extension")
    return bytes(output), count
def transform(data, mapping, *, light):
    if len(data) < 24 or data[:4] != b"TES4": raise CompactSkip("INVALID_TES4")
    try: meta = read_tes4(io.BytesIO(data), len(data))
    except (ValueError, struct.error) as exc: raise CompactSkip("INVALID_TES4", str(exc)) from exc
    start, tes4 = meta["start"], bytearray(data[:meta["start"]])
    flags = struct.unpack_from("<I", tes4, 8)[0]
    struct.pack_into("<I", tes4, 8, (flags | LIGHT_FLAG) if light else flags & ~LIGHT_FLAG)
    counts = {"records": 0, "subrecords": 0, "compressed": 0, "groups": 0}
    def tree(at, end, depth=0):
        if depth > 64: raise CompactSkip("UNSUPPORTED_RECORD", "GRUP depth")
        built = []
        while at < end:
            if at + 24 > end: raise CompactSkip("BAD_RECORD", "truncated header")
            hdr = bytearray(data[at:at + 24])
            kind, length = struct.unpack_from("<4sI", hdr)
            if kind == b"GRUP":
                if length < 24 or at + length > end: raise CompactSkip("BAD_GROUP")
                gt, content = struct.unpack_from("<i", hdr, 12)[0], tree(at + 24, at + length, depth + 1)
                if gt in FORMS_IN_GROUP_LABEL:
                    if (old := struct.unpack_from("<I", hdr, 8)[0]) in mapping: struct.pack_into("<I", hdr, 8, mapping[old])
                elif gt not in (0, 2, 3, 4, 5): raise CompactSkip("UNSUPPORTED_GROUP", str(gt))
                struct.pack_into("<I", hdr, 4, len(content) + 24)
                built.append(bytes(hdr) + content)
                counts["groups"], at = counts["groups"] + 1, at + length
                continue
            if (last := at + 24 + length) > end: raise CompactSkip("BAD_RECORD", "record size exceeds group")
            flags, formid = struct.unpack_from("<II", hdr, 8)
            body = data[at + 24:last]
            if flags & COMPRESSED:
                try: body = decompress_record(body, MAX_RECORD)
                except (ValueError, zlib.error) as exc: raise CompactSkip("BAD_COMPRESSED_RECORD", str(exc)) from exc
            new_body, n = _subrecords(body, kind, mapping)
            counts["subrecords"] += n
            if flags & COMPRESSED: new_body, counts["compressed"] = struct.pack("<I", len(new_body)) + zlib.compress(new_body), counts["compressed"] + 1
            if formid in mapping: struct.pack_into("<I", hdr, 12, mapping[formid])
            struct.pack_into("<I", hdr, 4, len(new_body))
            built.append(bytes(hdr) + new_body)
            counts["records"], at = counts["records"] + 1, last
        if at != end: raise CompactSkip("BAD_RECORD", "group not consumed")
        return b"".join(built)
    return bytes(tes4) + tree(start, len(data)), counts
def logical_structure(data):
    if len(data) < 24: raise CompactSkip("BAD_RECORD")
    meta = read_tes4(io.BytesIO(data), len(data))
    header = bytearray(data[:meta["start"]])
    struct.pack_into("<I", header, 8, struct.unpack_from("<I", header, 8)[0] & ~LIGHT_FLAG)
    out = [bytes(header)]
    def each(at, end):
        while at < end:
            typ, n = struct.unpack_from("<4sI", hdr := data[at:at + 24])
            if typ == b"GRUP":
                out.append((b"GRUP", hdr[8:24]))
                each(at + 24, at + n)
            else: out.append((typ, hdr[8:24], zlib.decompress(data[at + 28:at + 24 + n]) if struct.unpack_from("<I", hdr, 8)[0] & COMPRESSED else data[at + 24:at + 24 + n]))
            at += n if typ == b"GRUP" else 24 + n
    each(meta["start"], len(data))
    return out
def verify_no_high_own_formids(candidate):
    info = read_tes4(stream := io.BytesIO(candidate), len(candidate))
    own = len(info["masters"])
    for at, kind, flags, formid, end, _ in iter_records(stream, len(candidate), info["start"]):
        if formid and formid >> 24 == own and formid & 0xffffff > 0xfff: raise CompactSkip("VERIFY_OWN_FORMID_HIGH", f"record {kind!r} at {at}")
        body = candidate[at + 24:end]
        if flags & COMPRESSED:
            try: body = decompress_record(body, MAX_RECORD)
            except (ValueError, zlib.error) as exc: raise CompactSkip("VERIFY_UNPACK_FAILED", str(exc)) from exc
        for tag, payload in iter_subrecords(body):
            if (layout := LAYOUTS.get(kind, {}).get(tag)) not in ("P", "E", "A"): continue
            if len(payload) < (8 if layout == "E" else 4) or (layout == "P" and len(payload) != 4) or (layout == "A" and len(payload) % 4):
                raise CompactSkip("VERIFY_REFERENCE_LAYOUT", repr(tag))
            for off in (range(0, len(payload), 4) if layout == "A" else (0,)):
                ref = struct.unpack_from("<I", payload, off)[0]
                if ref >> 24 == own and ref & 0xffffff > 0xfff: raise CompactSkip("VERIFY_OWN_FORMID_HIGH", f"{kind.decode('ascii')}/{tag.decode('ascii')}")
    return True
def validate_rewrite(original, rewritten, mapping, stats):
    with tempfile.TemporaryDirectory(prefix="modops-compact-verify-") as folder:
        (target := Path(folder) / "Proposed.esp").write_bytes(rewritten)
        _ok, reason = eligibility(info := scan_formids(target))
        if reason != "ALREADY_LIGHT" or any(i > 0xFFF for i in info["new_ids"]): raise CompactSkip("VERIFY_ELIGIBILITY", reason)
    verify_no_high_own_formids(rewritten)
    restored, reverse_stats = transform(rewritten, {v: k for k, v in mapping.items()}, light=False)
    if stats != reverse_stats or logical_structure(original) != logical_structure(restored): raise CompactSkip("VERIFY_REVERSE_MISMATCH")
    return True
def external_blocker(ctx, path, provider, active_mods=None):
    target = path.name.casefold()
    if not path.parent.is_dir(): return "NO_PROVIDER"
    if provider.casefold() == "generated" or any((path.parent / m).exists() or (path.parent / m).is_symlink() for m in (".modops-synthesis.json", ".modops-cht-fill.json", ".modops-generate.json", ".modops-grass.json", ".modops-autogen.json")):
        return "GENERATED_OUTPUT"
    active_mods = ordered_mods(ctx.profile_dir) if active_mods is None else active_mods
    folders = [Path(ctx.mo2) / "mods" / provider] + [Path(ctx.mo2) / "mods" / m for m in active_mods if m.casefold() != provider.casefold()] + [Path(ctx.mo2) / "overwrite"] + ([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else [])
    excluded = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png"}
    needle, wide, seen = target.encode("utf-8"), target.encode("utf-16le"), set()
    for root in folders:
        if not root.is_dir(): continue
        try:
            for file in root.rglob("*"):
                if file.is_symlink(): return "EXTERNAL_LINK_UNVERIFIED"
                if not file.is_file() or file == path or (canon := str(file).casefold()) in seen: continue
                seen.add(canon)
                rel, sfx = file.relative_to(root).as_posix().casefold(), file.suffix.casefold()
                if "facegendata" in rel and target in rel: return "FACEGEN"
                if rel.startswith("sound/voice/") and f"/{target}/" in f"/{rel}/": return "VOICE_FILES"
                if sfx == ".seq" and file.stem.casefold() == path.stem.casefold(): return "SEQ_FILE"
                if sfx in (".bsa", ".ba2"):
                    if (reason := archive_reference(file, target)): return reason
                    continue
                if sfx in excluded or file.name.startswith(".modops-") or ".modops-compact" in file.parts: continue
                if target in rel: return "PATH_FILENAME_REFERENCE"
                if file.stat().st_size > MAX_RECORD: return "CONFIG_UNREADABLE"
                low = file.read_bytes().lower()
                if needle in low or wide in low: return "PEX_GETFORMFROMFILE" if sfx == ".pex" else "DLL_PLUGIN_REFERENCE" if sfx == ".dll" else "CONFIG_FORMID_REFERENCE"
        except (OSError, ValueError, UnicodeError): return "CONFIG_UNREADABLE"
    return None
def has_cht_translation(ctx, provider):
    import modops
    try: rows = modops.load_json(ctx.catalogue).get("entries", ())
    except (OSError, ValueError): return True
    key = provider.casefold()
    return any((str(e.get("name", "")).casefold() == key and e.get("cht")) or (e.get("category") == "Translation" and any(str(r).casefold() == key for f in ("requires", "patch_for") for r in e.get(f, ()))) for e in rows if isinstance(e, dict))
def _check_compactable(ctx, path, provider, dependents, reference_index, *, for_commit=False):
    from modops_saverefs import save_blocker
    info = scan_formids(path)
    info["hedr_version"] = hedr_version(path)
    good, reason = eligibility(info)
    if good or reason != "NEW_FORMID_OUT_OF_RANGE": raise CompactSkip("ALREADY_ELIGIBLE" if good else reason)
    if for_commit and info["new_records"] >= 4096: raise CompactSkip("TOO_MANY_NEW_RECORDS")
    if dependents: raise CompactSkip("HAS_ACTIVE_DEPENDENTS", ", ".join(dependents) if for_commit else "")
    if for_commit and info.get("flags", 0) & 1: raise CompactSkip("ESM_MASTER")
    if ctx.catalogue.is_file() and has_cht_translation(ctx, provider): raise CompactSkip("CHT_TRANSLATION_DEPENDENCY")
    if (blocked := (external_blocker(ctx, path, provider) if reference_index is None else reference_index["hits"].get(path.name.casefold()))): raise CompactSkip(blocked)
    explicit = {str(v).casefold() for v in getattr(ctx, "compact_plugins", ())}
    if (saved := save_blocker(ctx, path.name, owner_override=path.name.casefold() in explicit, inventory=reference_index["saves"] if reference_index else None, all_profiles=True)):
        raise CompactSkip(saved)
    return info
def preview_one(ctx, name, *, provider, dependents=(), reference_index=None):
    path = ctx.mo2 / "mods" / provider / name
    if not path.is_file() or path.is_symlink() or path.suffix.casefold() != ".esp": return False, "NOT_REGULAR_ESP"
    try:
        info = _check_compactable(ctx, path, provider, dependents, reference_index)
        original = path.read_bytes()
        mapping = allocation(info)
        proposed, stats = transform(original, mapping, light=True)
        validate_rewrite(original, proposed, mapping, stats)
        return True, "PROVEN_COMPACTABLE"
    except (CompactSkip, OSError, ValueError, struct.error) as exc: return False, exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED"
def all_dependents(ctx, entries=()):
    deps = {}
    for root in (Path(ctx.mo2) / "mods", Path(ctx.mo2) / "overwrite"):
        if not root.is_dir(): continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.casefold() in PLUGIN_EXTS:
                try:
                    with path.open("rb") as s: hdr = read_tes4(s, path.stat().st_size)
                except (OSError, ValueError, struct.error): raise CompactSkip("DEPENDENCY_SCAN_UNVERIFIED", str(path))
                for m in hdr["masters"]: deps.setdefault(m.casefold(), set()).add(path.name)
    rows = [e for e in entries if isinstance(e, dict)]
    for child in rows:
        targets = {str(x).casefold() for f in ("requires", "patch_for") for x in child.get(f, ())}
        for parent in rows:
            if child is not parent and str(parent.get("name", "")).casefold() in targets:
                for p in parent.get("plugins", ()): deps.setdefault(p.casefold(), set()).add(str(child.get("name", "pending entry")))
    return deps
def budget_compaction_projection(ctx, entries):
    if not bool(getattr(ctx, "compact", False)): return []
    try: depends = all_dependents(ctx, entries)
    except CompactSkip: return []
    import modops
    candidates, seen = [], set()
    for row in entries:
        if not isinstance(row, dict) or not row.get("enabled", True) or not isinstance((owner := row.get("name")), str): continue
        try:
            if modops.requires_install(ctx, row): continue
        except (OSError, ValueError): continue
        for plugin in row.get("plugins", []):
            if (key := plugin.casefold()) not in seen and key not in depends:
                seen.add(key)
                if preview_one(ctx, plugin, provider=owner, dependents=depends.get(key, ()))[0]: candidates.append(plugin)
    return candidates
def archive_receipt(directory, name):
    dest = directory / ("restored-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    dest.mkdir(parents=True, exist_ok=False)
    moved = []
    for sfx in (".orig", ".json"):
        if (src := directory / (name + sfx)).exists():
            os.replace(src, dst := dest / src.name)
            moved.append(str(dst))
    return {"archive": str(dest), "files": moved}
def compact_one(ctx, name, *, provider, dependents=(), allow=True, verifier=validate_rewrite, reference_index=None):
    path = ctx.mo2 / "mods" / provider / name
    if not allow: return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"}
    if path.suffix.lower() != ".esp" or not path.is_file() or path.is_symlink(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "NOT_REGULAR_ESP"}
    rdir = path.parent / ".modops-compact"
    orig_file, receipt, before_hash = rdir / (name + ".orig"), rdir / (name + ".json"), digest(data := path.read_bytes())
    if receipt.exists() or orig_file.exists():
        if isinstance(prev := read_json_or(receipt, {}, encoding="utf-8"), dict) and orig_file.is_file():
            orig_hash = digest(orig_file.read_bytes())
            if prev.get("target_sha256") == before_hash and orig_hash == prev.get("source_sha256"): return {"plugin": name, "mod": provider, "status": "ALREADY_COMPACTED", "source_sha256": prev["source_sha256"]}
            if prev.get("source_sha256") == before_hash and orig_hash == before_hash: archive_receipt(rdir, name)
        if receipt.exists() or orig_file.exists(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "RECEIPT_CONFLICT"}
    try:
        mapping = allocation(_check_compactable(ctx, path, provider, dependents, reference_index, for_commit=True))
        candidate, stats = transform(data, mapping, light=True)
        verifier(data, candidate, mapping, stats)
    except (CompactSkip, OSError, ValueError, struct.error) as exc: return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED", "detail": str(exc)}
    rdir.mkdir(exist_ok=True)
    rec = {"schema": "modops.compact.v1", "plugin": name, "provider": provider, "source_sha256": before_hash, "target_sha256": digest(candidate), "formids": {f"{k:08X}": f"{v:08X}" for k, v in mapping.items()}, "counts": stats}
    if (temp := path.with_name(path.name + ".modops-compact-tmp")).exists(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "TEMP_FILE_EXISTS"}
    installed = False
    try:
        temp.write_bytes(candidate)
        atomic_replace_bytes(orig_file, data, make_parents=True)
        os.replace(temp, path)
        installed = True
        write_json(receipt, rec, indent=2, sort_keys=False)
    except BaseException:
        if installed: atomic_replace_bytes(path, data, make_parents=False)
        orig_file.unlink(missing_ok=True)
        receipt.unlink(missing_ok=True)
        raise
    finally: temp.unlink(missing_ok=True)
    return {"plugin": name, "mod": provider, "status": "COMPACTED", "new_records": len(mapping), "source_sha256": before_hash, "target_sha256": rec["target_sha256"]}
def restore_compacted(path):
    rdir = (path := Path(path)).parent / ".modops-compact"
    saved, receipt = rdir / (path.name + ".orig"), rdir / (path.name + ".json")
    if not saved.is_file() or not receipt.is_file(): raise CompactSkip("RESTORE_NO_RECEIPT")
    meta, source = read_json(receipt, encoding="utf-8"), saved.read_bytes()
    if digest(source) != meta.get("source_sha256"): raise CompactSkip("RESTORE_ORIGINAL_HASH_MISMATCH")
    if digest(path.read_bytes()) != meta.get("target_sha256"): raise CompactSkip("RESTORE_MODIFIED_PLUGIN")
    atomic_replace_bytes(path, source, make_parents=False)
    return {"status": "RESTORED", "plugin": path.name, "source_sha256": meta["source_sha256"], "archived": archive_receipt(rdir, path.name)["archive"]}
def compact_capacity(ctx, candidates, *, allow=False, reference_index=None):
    compacted, skipped = [], []
    for c in candidates:
        if c.get("reason") != "NEW_FORMID_OUT_OF_RANGE": continue
        res = compact_one(ctx, c["plugin"], provider=c["mod"], dependents=c.get("dependents") or (), allow=allow, reference_index=reference_index)
        print(f"[compact] {res['plugin']}: {res['status']} {res.get('reason', '')}")
        (compacted if res["status"] in ("COMPACTED", "ALREADY_COMPACTED") else skipped).append(res)
    return compacted, skipped
def prefer_pluginless_variant(entry):
    if not isinstance(options := entry.get("variants"), list): return entry, False
    ranked = []
    for opt in options:
        if not isinstance(opt, dict): continue
        lbl = " ".join(str(opt.get(k, "")) for k in ("format", "name", "description", "kind")).casefold()
        pluginless = bool(re.search(r"\b(spid|kid|skypatcher|bos|flm|pluginless|no[ -]esp)\b", lbl))
        if opt.get("fileid") and (pluginless or opt.get("light") is True): ranked.append((2 if pluginless else 1, opt))
    if not ranked: return entry, False
    best = max(ranked, key=lambda x: x[0])[1]
    return {**entry, "fileid": best["fileid"], "file_name": best.get("name", entry.get("file_name", "")), "light": best.get("light") if type(best.get("light")) is bool else None, "plugins": best.get("plugins", entry.get("plugins", [])), "pluginless_variant_chosen": True}, True
def restore_compact_cli(ctx, plugin, *, provider=None):
    from modops import ModopsError
    if Path(plugin).name != plugin or not plugin.lower().endswith(".esp"): raise ModopsError("restore-compact requires an exact ESP filename")
    root = Path(ctx.mo2) / "mods"
    cands = [p for f in (root.iterdir() if root.is_dir() else ()) if f.is_dir() and (provider is None or f.name.casefold() == provider.casefold()) for p in f.iterdir() if p.is_file() and p.name.casefold() == plugin.casefold()]
    if len(cands) != 1: raise ModopsError(f"restore-compact: expected one installed {plugin}, found {len(cands)}")
    return restore_compacted(cands[0])
