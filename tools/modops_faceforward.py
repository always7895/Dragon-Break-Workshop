"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist."""
import os, shutil
from pathlib import Path
from types import SimpleNamespace
import modops_conflict_patch as cp, modops_easynpc_check as chk
from modops_decision_engine import compact_masters, read_record
from modops_shared import read_json_or, sha256_bytes, write_json
from modops_vfs_engine import (
    GAME_FACEGEN_DIRS, _origin, _pk, _plugin, _ranks, _tes4,
    iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord as _sub, read_tes4,
)
MOD, PLUGIN, SCHEMA, RECEIPT, STATE = (
    "ModOps - Face Forward", "ModOps - Face Forward.esp",
    "modops.face-forward-receipt.v1", ".modops-generate.json", "modops-face-forward.json",
)
FACE_TAGS, HEAD_GROUP = frozenset(chk.FACE_SUBS), (b"PNAM", b"HCLF")
SKIN_GROUP = (b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"TIND")
SKIN_ANCHORS = frozenset((b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSCR", b"DOFT", b"SOFT", b"DPLT", b"CRIF"))
# NPC_ subrecords the conflict patch does not lay out: size (None = any) and FormID offsets.
EXTRA_LAYOUT = {"ATKD": (44, (8, 28)), "ATKE": (None, ()), "CSDT": (4, ()), "CSDI": (4, (0,)), "CSDC": (1, ())}
_DEST_TAGS = frozenset(("DEST", "DSTD", "DMDL", "DMDT", "DMDS", "DSTF"))
_fmt = lambda k: f"{k[0]}:{k[1]}"
def _localized(path): return bool(_tes4(path)["flags"] & 0x80)
def _raw_npcs(path, keys):
    found = {}
    with _plugin(p := Path(path)) as (f, size, tes4):
        names = tes4["masters"] + [p.name]
        folded = [n.casefold() for n in names]
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)):
            if tag == b"NPC_" and (key := (_origin(folded, form), f"{form & 0xFFFFFF:08x}")) in keys:
                hdr, body = read_record(f, pos, end, flags)
                found[key] = (hdr, list(iter_subrecords(body)), names)
    return found
def _load_order(ctx_like):
    mods = [m for m in ctx_like["mods_lowest_first"] if m.casefold() != MOD.casefold()]
    names = [n for n in (ctx_like.get("plugin_names") or ()) if n.casefold() != PLUGIN.casefold()]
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
        if (extra := EXTRA_LAYOUT.get(tag)) is None:
            parts = cp.decode_sub("ACTI" if tag in _DEST_TAGS else "NPC_", tag, payload, names[:-1], names[-1], owner, strings)
        elif extra[0] not in (None, len(payload)): raise cp.Skip(f"LAYOUT_SIZE NPC_.{tag}")
        else: parts = cp._split(payload, extra[1], names[:-1], names[-1], 0)
        out.append((raw_tag, parts))
    return out
def _in_mesh(model, key, parts, geom, plugin):
    """True when a loose face mesh from a mod without its own record of the NPC already holds every head part the winner names."""
    if geom[0] != "loose" or model.owner.get(plugin) == geom[1] or not (shapes := [e for p in parts if (e := model.tables.edids.get(p))]):
        return False
    try: mesh = (model.mods_dir / geom[1] / GAME_FACEGEN_DIRS[0][1] / key[0] / f"{key[1]}.nif").read_bytes()
    except OSError: return False
    return all(e in mesh for e in shapes)
def detect(model):
    flagged = []
    for key in sorted({k for rows in model.records.values() for k in rows}):
        if key == ("skyrim.esm", "00000007") or (win := model.winner(key)) is None or (row := model.records[win][key])["templated"]: continue
        parts = [p.decode("utf-8") for t, p in row["face"] if t == b"PNAM"]
        status, _, _, plugin, src, geom, _ = model.assess(key)
        usable = bool(src and plugin and geom and all(model.tables.exists(p.decode("utf-8")) for t, p in src["face"] if t == b"PNAM"))
        if parts and not all(model.tables.exists(p) for p in parts): flagged.append((key, win, plugin if usable else None, row))
        elif usable and status == "mismatch" and plugin != win and geom[0] != "game" and not _in_mesh(model, key, parts, geom, plugin):
            flagged.append((key, win, plugin, row))  # a later plugin clobbered the FaceGen face
    return flagged
def _split_face(subs, face): return [(t, p) for t, p in subs if (t in FACE_TAGS) == face]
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
            face = _decode(model, s_names, _split_face(s_subs, True))
            try: body = _decode(model, names, _split_face(subs, False), strings[win])
            except cp.Skip as exc:
                if strings[win]: raise
                body, opaque = [(t, [p]) for t, p in _split_face(subs, False)], exc.reason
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
                rank.setdefault(low, last)
                display.setdefault(low, name)
        spot = next((i for i, (t, _) in enumerate(subs) if t in FACE_TAGS), len(body))
        plans.append((key, win, source, header, body, face, spot, folded, opaque))
    for full in sorted({tuple(p[7]) for p in plans}, key=lambda ns: (-len(ns), ns)):
        if len(used | set(full)) <= cp.MAX_MASTERS: used |= set(full)
    masters, fid = compact_masters(used, _ranks(sorted(rank, key=rank.get)))
    records, kept = [], []
    for key, win, source, header, out, face, spot, folded, opaque in plans:
        if opaque and (masters[:len(folded)] != folded or (opaque.startswith("FORMID_") and len(masters) > len(folded))):
            skipped.append((key, opaque))
            continue
        head_part, skin = [r for r in face if r[0] in HEAD_GROUP], [r for r in face if r[0] not in HEAD_GROUP]
        skin.sort(key=lambda r: SKIN_GROUP.index(r[0]) if r[0] in SKIN_GROUP[:4] else 4)
        out[spot:spot] = head_part
        anchors = [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]
        place = (anchors[-1] + 1) if anchors else spot + len(head_part)
        out[place:place] = skin
        records.append(pack_record(header, b"".join(_sub(t, cp.encode_parts(p, fid)) for t, p in out), fid((key[0], int(key[1], 16)))))
        kept.append((key, win, source))
    head = _sub(b"HEDR", _pk("<fII", 1.7, len(kept), 0x800)) + _sub(b"CNAM", b"ModOps\0") + b"".join(
        _sub(b"MAST", cp.encode_master(display[m])) + _sub(b"DATA", b"\0" * 8) for m in masters
    )
    tes4 = b"TES4" + _pk("<IIIIHH", len(head), 0x200, 0, 0, 44, 0) + head
    return (tes4 + pack_grup(b"NPC_", b"".join(records)) if kept else b""), kept, skipped
def validate(path, model, kept, flagged_rows):
    problems, rows = [], chk.npc_records(path)
    winners = _raw_by_plugin(model, [(w, k) for k, w, _ in kept])
    donors = _raw_by_plugin(model, [(s, k) for k, _, s in kept])
    built = _raw_npcs(path, {k for k, _, _ in kept})
    strings, order = {w: _strings(model, w) for w in winners}, lambda subs: sorted(subs, key=lambda r: r[0])
    for key, win, source in kept:
        if (row := rows.get(key)) is None:
            problems.append("MISSING_RECORD " + _fmt(key))
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(payload.decode("utf-8")): problems.append("DANGLING_PNAM " + _fmt(key))
        (_, orig, o_names), (_, donor, d_names), (_, mine, m_names) = winners[win][key], donors[source][key], built[key]
        if order(_decode(model, d_names, _split_face(donor, True))) != order(_decode(model, m_names, _split_face(mine, True))):
            problems.append("FACE_CHANGED " + _fmt(key))
        try: same = _decode(model, o_names, _split_face(orig, False), strings[win]) == _decode(model, m_names, _split_face(mine, False))
        except cp.Skip:
            same = _split_face(orig, False) == _split_face(mine, False) and [n.casefold() for n in m_names[:len(o_names)]] == [n.casefold() for n in o_names]
        if not same: problems.append("NON_FACE_CHANGED " + _fmt(key))
    return problems
def fingerprint(ctx_like, mo2, profile_dir):
    """What config/tool-rules.json says this tool reads, or None when an input cannot be read (then it runs)."""
    import modops_rules as rules
    ctx = SimpleNamespace(mo2=Path(mo2), profile_dir=Path(profile_dir), game=Path(game).parent if (game := ctx_like.get("game_data")) else None)
    try: return rules.digest(rules.inputs(ctx, rules.RULES["face_forward"]))
    except OSError: return None
def owned(folder): return isinstance(r := read_json_or(Path(folder) / RECEIPT), dict) and r.get("schema") == SCHEMA and r.get("mod") == MOD
def run(ctx_like, mo2, state_path, *, enabled=True):
    folder, state = Path(mo2) / "mods" / MOD, read_json_or(Path(state_path), {})
    ours = lambda n: n == PLUGIN + ".tmp" or n.startswith(RECEIPT + ".") and n.endswith(".modops-tmp")
    if folder.exists() and not owned(folder) and not all(ours(p.name) for p in folder.iterdir()):
        return {"status": "FOREIGN_FOLDER", "changed": False}
    if not enabled:
        if removed := folder.is_dir(): shutil.rmtree(folder)
        return {"status": "DISABLED", "changed": removed}
    digest = fingerprint(ctx_like, mo2, Path(state_path).parent)
    mark = read_json_or(Path(state_path).parent / "modops-tool-marks.json", {})
    stale_mark = isinstance(mark, dict) and bool(mark) and not mark.get("face_forward")
    rec = read_json_or(folder / RECEIPT, {})
    bad_out = bool(state.get("npcs")) and bool(__import__("modops_rules").damaged(folder, rec.get("files") if isinstance(rec, dict) else None))
    if (digest and not stale_mark and not bad_out and state.get("fingerprint") == digest
            and state.get("schema") == SCHEMA and (folder / PLUGIN).is_file() == bool(state.get("npcs"))):
        return {"status": "CURRENT", "changed": False, "npcs": state.get("npcs", [])}
    flagged = detect(model := _load_order(ctx_like))
    data, kept, skipped = build(model, flagged)
    unfixed = [(_fmt(k), "NO_FACEGEN_SOURCE") for k, _, s, _ in flagged if not s] + [(_fmt(k), r) for k, r in skipped]
    changed = False
    if not kept:
        if folder.is_dir():
            shutil.rmtree(folder)
            changed = True
        result = {"status": "NONE_FLAGGED" if not flagged else "UNFIXABLE", "changed": changed, "npcs": [], "unfixed": unfixed}
    else:
        folder.mkdir(parents=True, exist_ok=True)
        (temp := folder / (PLUGIN + ".tmp")).write_bytes(data)
        if problems := validate(temp, model, kept, flagged):
            temp.unlink()
            if not owned(folder): shutil.rmtree(folder, ignore_errors=True)
            return {"status": "VALIDATION_FAILED", "changed": False, "problems": problems[:10]}
        names = [_fmt(k) for k, _, _ in kept]
        rec_doc = {"schema": SCHEMA, "mod": MOD, "plugins": [PLUGIN], "fingerprint": digest, "npcs": names, "files": {PLUGIN: sha256_bytes(data)}}
        write_json(folder / RECEIPT, rec_doc, indent=1)
        os.replace(temp, folder / PLUGIN)
        result = {"status": "GENERATED", "changed": True, "npcs": names, "unfixed": unfixed}
    write_json(Path(state_path), {"schema": SCHEMA, "fingerprint": digest, "npcs": result["npcs"], "status": result["status"], "unfixed": unfixed}, indent=1)
    return result
