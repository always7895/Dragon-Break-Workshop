"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist."""
import hashlib, json, os, shutil, struct
from pathlib import Path
import modops_conflict_patch as cp, modops_easynpc_check as chk
from modops_conflicts import iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord, read_tes4, stat_sha256
from modops_decision_engine import compact_masters, read_record
from modops_shared import read_json_or, sha256_bytes, write_json
MOD, PLUGIN, SCHEMA, RECEIPT, STATE = "ModOps - Face Forward", "ModOps - Face Forward.esp", "modops.face-forward-receipt.v1", ".modops-generate.json", "modops-face-forward.json"
FACE_TAGS, HEAD_GROUP = frozenset(chk.FACE_SUBS), (b"PNAM", b"HCLF")
SKIN_GROUP = (b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"TIND")
SKIN_ANCHORS = frozenset((b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSCR", b"DOFT", b"SOFT", b"DPLT", b"CRIF"))
FILL_PREFIX, PATCH_PREFIX = "modops - cht fill", "modops - conflict patch"
# NPC_ subrecords the conflict patch does not lay out: size (None = any) and FormID offsets.
EXTRA_LAYOUT = {"ATKD": (44, (8, 28)), "ATKE": (None, ()), "CSDT": (4, ()), "CSDI": (4, (0,)), "CSDC": (1, ())}
def _sha(path, cache=None): return stat_sha256(path, cache)
def _sub(tag, payload): return pack_subrecord(tag, payload)
def _header(path):
    with (p := Path(path)).open("rb") as s: tes4 = read_tes4(s, p.stat().st_size)
    return tes4["masters"], tes4["start"]
def _localized(path):
    with open(path, "rb") as s: return bool(struct.unpack_from("<I", s.read(24), 8)[0] & 0x80)
def _raw_npcs(path, keys):
    size = (p := Path(path)).stat().st_size
    with p.open("rb") as f:
        (tes4 := (read_tes4(f, size)), names := (tes4["masters"] + [p.name]))
        folded, found = [n.casefold() for n in names], {}
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)):
            if tag != b"NPC_": continue
            key = (folded[min(form >> 24, len(folded) - 1)], f"{form & 0xFFFFFF:08x}")
            if key not in keys: continue
            header, body = read_record(f, pos, end, flags)
            found[key] = (header, list(iter_subrecords(body)), names)
    return found
def _load_order(ctx_like):
    (mods), (names) = ([m for m in ctx_like["mods_lowest_first"] if m.casefold() != MOD.casefold()]), ([n for n in (ctx_like.get("plugin_names") or ()) if n.casefold() != PLUGIN.casefold()])
    model = chk.FaceModel(ctx_like["mods_dir"], mods, ctx_like.get("game_data"), names or None, wanted=None, implicit=ctx_like.get("implicit_plugins"))
    model.roots = [Path(ctx_like["mods_dir"]) / m for m in reversed(mods)]
    return model
def _strings(model, win):
    """None: inline text; False: localized without loose tables; else the resolver of the highest-priority mod's tables."""
    if not _localized(path := Path(model.plugins[win])): return None
    root = next((d for d in (*model.roots, path.parent) if cp.string_files(d / path.name)), None)
    return cp.StringTables(root / path.name).resolve if root else False
def _raw_by_plugin(model, pairs):
    wanted = {}
    for plugin, key in pairs: wanted.setdefault(plugin, set()).add(key)
    return {plugin: _raw_npcs(model.plugins[plugin], keys) for plugin, keys in wanted.items()}
def _decode(model, names, subs, strings=None):
    owner = lambda k: "NPC_" if k and any((k[0], f"{k[1]:08x}") in rows for rows in model.records.values()) else None
    out = []
    for raw_tag, payload in subs:
        tag = raw_tag.decode("latin-1")
        if (extra := EXTRA_LAYOUT.get(tag)) is None: parts = cp.decode_sub("ACTI" if tag in cp._DEST else "NPC_", tag, payload, names[:-1], names[-1], owner, strings)
        elif extra[0] not in (None, len(payload)): raise cp.Skip(f"LAYOUT_SIZE NPC_.{tag}")
        else: parts = cp._split(payload, extra[1], names[:-1], names[-1], 0)
        out.append((raw_tag, parts))
    return out
def detect(model):
    flagged = []
    for key in sorted({k for rows in model.records.values() for k in rows}):
        if key == ("skyrim.esm", "00000007") or (win := model.winner(key)) is None or (row := model.records[win][key])["templated"]: continue
        parts = [p.decode("utf-8") for t, p in row["face"] if t == b"PNAM"]
        status, _, _, plugin, src, geom, _ = model.assess(key)
        usable = src is not None and plugin is not None and geom is not None and all(model.tables.exists(p.decode("utf-8")) for t, p in src["face"] if t == b"PNAM")
        if parts and not all(model.tables.exists(p) for p in parts): flagged.append((key, win, plugin if usable else None, row))
        elif usable and status == "mismatch" and plugin != win and geom[0] != "game": flagged.append((key, win, plugin, row))  # a later plugin clobbered the FaceGen face
    return flagged
def build(model, flagged):
    rows = [(key, win, source) for key, win, source, _ in flagged if source]
    raw, src_raw = _raw_by_plugin(model, [(w, k) for k, w, _ in rows]), _raw_by_plugin(model, [(s, k) for k, _, s in rows])
    strings, skipped, plans, used, rank, display = {w: _strings(model, w) for w in raw}, [], [], set(), {}, {}
    for key, win, source in rows:
        if key not in raw[win]: continue
        (header, subs, names), (_, s_subs, s_names), opaque = raw[win][key], src_raw[source][key], None
        folded = [n.casefold() for n in names]
        try:
            if strings[win] is False: raise cp.Skip("LOCALIZED_WINNER")
            face = _decode(model, s_names, [(t, p) for t, p in s_subs if t in FACE_TAGS])
            try: body = _decode(model, names, [(t, p) for t, p in subs if t not in FACE_TAGS], strings[win])
            except cp.Skip as exc:
                if strings[win]: raise
                body, opaque = [(t, [p]) for t, p in subs if t not in FACE_TAGS], exc.reason  # raw bytes: usable only while the winner's master indices stay put
            needs = cp.origins_of(face + body) | {win, key[0]} | set(folded if opaque else ())
            if len(used | needs) > cp.MAX_MASTERS: raise cp.Skip(f"MORE_THAN_{cp.MAX_MASTERS}_MASTERS")
        except cp.Skip as exc:
            skipped.append((key, exc.reason))
            continue
        used |= needs
        for source_names in (names, s_names):
            last = -1
            for name in source_names:
                last = model.position.get(low := name.casefold(), last)
                (rank.setdefault(low, last), display.setdefault(low, name))
        spot = next((i for i, (t, _) in enumerate(subs) if t in FACE_TAGS), len(body))
        plans.append((key, win, source, header, body, face, spot, folded, opaque))
    for full in sorted({tuple(plan[7]) for plan in plans}, key=lambda names: (-len(names), names)):
        if len(used | set(full)) <= cp.MAX_MASTERS: used |= set(full)
    masters, fid = compact_masters(used, {n: i for i, n in enumerate(sorted(rank, key=rank.get))})
    records, kept = b"", []
    for key, win, source, header, out, face, spot, folded, opaque in plans:
        if opaque and (masters[:len(folded)] != folded or (opaque.startswith("FORMID_") and len(masters) > len(folded))):
            skipped.append((key, opaque))
            continue
        head_part, skin = [], []
        for tag, parts in face: (head_part if tag in HEAD_GROUP else skin).append((tag, parts))
        skin.sort(key=lambda r: SKIN_GROUP.index(r[0]) if r[0] in SKIN_GROUP[:4] else 4)
        out[spot:spot] = head_part
        anchors = [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]
        place = (anchors[-1] + 1) if anchors else spot + len(head_part)
        out[place:place] = skin
        records += pack_record(header, b"".join(_sub(t, cp.encode_parts(p, fid)) for t, p in out), fid((key[0], int(key[1], 16))))
        kept.append((key, win, source))
    head = _sub(b"HEDR", struct.pack("<fII", 1.7, len(kept), 0x800)) + _sub(b"CNAM", b"ModOps\0")
    for name in masters: head += _sub(b"MAST", cp.encode_master(display[name])) + _sub(b"DATA", b"\0" * 8)
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(head), 0x200, 0, 0, 44, 0) + head
    return (tes4 + pack_grup(b"NPC_", records) if kept else b""), kept, skipped
def validate(path, model, kept, flagged_rows):
    problems, rows = [], chk.npc_records(path)
    winners, donors, built = _raw_by_plugin(model, [(w, k) for k, w, _ in kept]), _raw_by_plugin(model, [(s, k) for k, _, s in kept]), _raw_npcs(path, {k for k, _, _ in kept})
    strings, split = {w: _strings(model, w) for w in winners}, lambda subs, face: [(t, p) for t, p in subs if (t in FACE_TAGS) == face]
    for key, win, source in kept:
        if (row := rows.get(key)) is None:
            problems.append(f"MISSING_RECORD {key[0]}:{key[1]}")
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(payload.decode("utf-8")): problems.append(f"DANGLING_PNAM {key[0]}:{key[1]}")
        (_, orig, o_names), (_, donor, d_names), (_, mine, m_names) = winners[win][key], donors[source][key], built[key]
        order = lambda subs: sorted(subs, key=lambda r: r[0])  # stable: the forwarded face is regrouped by tag
        if order(_decode(model, d_names, split(donor, True))) != order(_decode(model, m_names, split(mine, True))): problems.append(f"FACE_CHANGED {key[0]}:{key[1]}")
        try: same = _decode(model, o_names, split(orig, False), strings[win]) == _decode(model, m_names, split(mine, False))
        except cp.Skip: same = split(orig, False) == split(mine, False) and [n.casefold() for n in m_names[:len(o_names)]] == [n.casefold() for n in o_names]
        if not same: problems.append(f"NON_FACE_CHANGED {key[0]}:{key[1]}")
    return problems
def fingerprint(ctx_like, mods_dir, inputs=(), cache=None):
    cache, names = ({} if cache is None else cache), list(ctx_like.get("plugin_names") or ())
    if (fills := [i for i, n in enumerate(names) if n.casefold().startswith(FILL_PREFIX)]): names = names[:fills[-1] + 1] + [n for n in names[fills[-1] + 1:] if n.casefold().startswith(PATCH_PREFIX)]
    names = [n for n in names if n.casefold() != PLUGIN.casefold()]
    kept, rows, paths = {n.casefold() for n in names}, ["remap-2", names], {}
    for mod in ctx_like["mods_lowest_first"]:
        if mod.casefold() == MOD.casefold(): continue
        folder = Path(mods_dir) / mod
        try: entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError: continue
        owns = False
        for e in entries:
            if e.is_file() and (low := e.name.casefold()).endswith(chk.PLUGIN_SUFFIXES) and low in kept:
                rows.append([mod, e.name, (st := e.stat()).st_size, st.st_mtime_ns])
                paths[low], owns = e.path, True
        if owns:
            for e in entries:
                if e.is_file() and e.name.lower().endswith(".bsa"): rows.append([mod, e.name, (st := e.stat()).st_size, st.st_mtime_ns])
        if any(e.name.casefold() == "strings" for e in entries): rows += [[mod, t.name, stat_sha256(t, cache)] for n in sorted(inputs) for t in cp.string_files(folder / n)]
        try: rows.append([mod, "facegeom", (folder / "meshes" / "actors" / "character" / "facegendata" / "facegeom").stat().st_mtime_ns])
        except OSError: pass
    if (game := ctx_like.get("game_data")) and Path(game).is_dir():
        for e in sorted(os.scandir(game), key=lambda x: x.name):
            if e.is_file() and ((low := e.name.lower()).endswith(".esm") or low.endswith(".bsa")):
                rows.append([e.name, (st := e.stat()).st_size, st.st_mtime_ns])
                if low.endswith(".esm"): paths.setdefault(low, e.path)
    for name in sorted({str(n).casefold() for n in inputs}):
        if name in paths: rows.append(["sha256", name, stat_sha256(paths[name], cache)])
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest(), cache
def owned(folder): return isinstance(r := read_json_or(Path(folder) / RECEIPT), dict) and r.get("schema") == SCHEMA and r.get("mod") == MOD
def run(ctx_like, mo2, state_path, *, enabled=True):
    folder, state = Path(mo2) / "mods" / MOD, read_json_or(Path(state_path), {})
    if folder.exists() and not owned(folder) and {p.name for p in folder.iterdir()} - {PLUGIN + ".tmp", RECEIPT + ".modops-tmp"}: return {"status": "FOREIGN_FOLDER", "changed": False}
    if not enabled:
        if (removed := folder.is_dir()): shutil.rmtree(folder)
        return {"status": "DISABLED", "changed": removed}
    cache = dict(state.get("hash_cache") or {})
    digest, cache = fingerprint(ctx_like, ctx_like["mods_dir"], state.get("inputs") or (), cache)
    if state.get("fingerprint") == digest and state.get("schema") == SCHEMA and (folder / PLUGIN).is_file() == bool(state.get("npcs")): return {"status": "CURRENT", "changed": False, "npcs": state.get("npcs", [])}
    (model := (_load_order(ctx_like)), flagged := (detect(model)), used := ({w for _, w, _, _ in flagged} | {s for _, _, s, _ in flagged if s} | {n.casefold() for n in (ctx_like.get("plugin_names") or ()) if n.casefold().startswith(FILL_PREFIX)}), inputs := (sorted(used)))
    digest, cache = fingerprint(ctx_like, ctx_like["mods_dir"], inputs, cache)
    data, kept, skipped = build(model, flagged)
    (unfixed), (changed) = ([(f"{k[0]}:{k[1]}", "NO_FACEGEN_SOURCE") for k, _, s, _ in flagged if not s] + [(f"{k[0]}:{k[1]}", r) for k, r in skipped]), (False)
    if not kept:
        if folder.is_dir(): (shutil.rmtree(folder), changed := (True))
        result = {"status": "NONE_FLAGGED" if not flagged else "UNFIXABLE", "changed": changed, "npcs": [], "unfixed": unfixed}
    else:
        (folder.mkdir(parents=True, exist_ok=True), (temp := folder / (PLUGIN + ".tmp")).write_bytes(data))
        if (problems := validate(temp, model, kept, flagged)):
            temp.unlink()
            if not owned(folder): shutil.rmtree(folder, ignore_errors=True)
            return {"status": "VALIDATION_FAILED", "changed": False, "problems": problems[:10]}
        names = [f"{k[0]}:{k[1]}" for k, _, _ in kept]
        write_json(folder / RECEIPT, {"schema": SCHEMA, "mod": MOD, "plugins": [PLUGIN], "fingerprint": digest, "npcs": names, "files": {PLUGIN: sha256_bytes(data)}}, indent=1)
        os.replace(temp, folder / PLUGIN)
        result = {"status": "GENERATED", "changed": True, "npcs": names, "unfixed": unfixed}
    write_json(Path(state_path), {"schema": SCHEMA, "fingerprint": digest, "npcs": result["npcs"], "status": result["status"], "unfixed": unfixed, "inputs": inputs, "hash_cache": cache}, indent=1)
    return result
