"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist."""
import modops_conflict_patch as cp, modops_vfs_engine as chk
from modops_decision_engine import compact_masters, read_record
from modops_shared import use_shared
use_shared(globals())
from modops_vfs_engine import (
    GAME_FACEGEN_DIRS, _origin, _pk, _plugin, _ranks, _tes4,
    iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord as _sub, read_tes4,
)
from modops_conflict_patch import MAX_MASTERS as _con_MAX_MASTERS, Skip as _con_Skip
MOD, PLUGIN, SCHEMA, RECEIPT, STATE = _QT4026
_FF = qa_table("faceforward")
FACE_TAGS = frozenset(chk.FACE_SUBS)
HEAD_GROUP = _QT4025
SKIN_GROUP = tuple(k.encode() for k in _FF["skin_group"])
SKIN_ANCHORS = frozenset(k.encode() for k in _FF["skin_anchors"])
EXTRA_LAYOUT = {k: (v[0], vt(v, 1)) for k, v in vit(_FF, "extra_layout")}
_DEST_TAGS = frozenset(_FF["dest_tags"])
def _fmt(k): return f"{k[0]}:{k[1]}"
def _raw_npcs(path, keys):
    found = {}
    with _plugin(p := Path(path)) as (f, size, tes4):
        folded = cfl((names := tes4["masters"] + [p.name]))
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)):
            if tag == b"NPC_" and (key := (_origin(folded, form), ('%08x' % (form & 0xFFFFFF)))) in keys:
                hdr, body = read_record(f, pos, end, flags)
                found[key] = (hdr, list(iter_subrecords(body)), names)
    return found
def _strings(model, win):
    return (None if not (_tes4(path := vp(model.plugins, win))["flags"] & 0x80)
            else cp.StringTables(root / path.name).resolve if (root := nx((d for d in (*model.roots,
            path.parent) if cp.string_files(d / path.name)))) else False)
def _raw_by_plugin(model, pairs):
    wanted = {}
    for plugin, key in pairs: add_s(wanted, plugin, key)
    return {plugin: _raw_npcs(model.plugins[plugin], keys) for plugin, keys in wanted.items()}
def _decode(model, names, subs, strings=None):
    def owner(k): return "NPC_" if k and any((k[0], ('%08x' % k[1])) in rows for rows in model.records.values()) else None
    out = []
    for raw_tag, payload in subs:
        if (extra := EXTRA_LAYOUT.get((tag := dec_l(raw_tag)))) is None:
            parts = cp.decode_sub("ACTI" if tag in _DEST_TAGS else "NPC_", tag, payload, names[:-1], names[-1], owner, strings)
        elif vnin(extra, 0, (None, len(payload))): raise _con_Skip(f"LAYOUT_SIZE NPC_.{tag}")
        else: parts = cp._split(payload, extra[1], names[:-1], names[-1], 0)
        ap(out, raw_tag, parts)
    return out
_FG_G = sub2(GAME_FACEGEN_DIRS, 0, 1)
def facegen_asset_paths(defining_master, form_id, *, is_esl=False):
    return ('{}/{}/{}.nif'.format(_FG_G, (m := cf(defining_master)), (h := ('%08x' % (int(form_id) & (0xFFF if is_esl else 0xFFFFFF))))),
            'textures/actors/character/facegendata/facetint/{}/{}.dds'.format(m, h))
def _fg_k(model, k):
    return facegen_asset_paths(k[0], i16(k[1]), is_esl=cf(k[0]).endswith(".esl") or bool((p := model.plugins.get(cf(k[0]))) and _tes4(p)["flags"] & 0x200))
def facegen_parity(model):
    out = []
    roots = ga(model, "roots") or ()
    prov = ga(model, "provider")
    for k in sorted({k for rows in model.records.values() for k in rows}):
        if k == _QT4024 or (w := model.winner(k)) is None or g2(model.records, w, k, {}).get("templated"): continue
        nr, dr = _fg_k(model, k)
        hn = (bool(prov("geom", k)) if callable(prov) else False) or any(isf(r / nr) for r in roots)
        if hn != (hd := (bool(prov("tint", k)) if callable(prov) else False) or any(isf(r / dr) for r in roots)): ap_d(out,
                "npc winner nif dds has_nif has_dds", _fmt(k), w, nr, dr, hn, hd)
    return out
def detect(model):
    flagged = []
    for key in sorted({k for rows in model.records.values() for k in rows}):
        if key == _QT4024 or (win := model.winner(key)) is None or (row := sub2(model.records, win, key))["templated"]: continue
        parts = [dec_u(p) for t, p in row["face"] if t == b"PNAM"]
        status, _, _, plugin, src, geom, _ = model.assess(key)
        usable = bool(src and plugin and geom and all(model.tables.exists(dec_u(p)) for t, p in src["face"] if t == b"PNAM"))
        if parts and nall((model.tables.exists(p) for p in parts)): ap(flagged, key, win, plugin if usable else None, row)
        elif usable and status == "mismatch" and plugin != win and vne(geom, 0, "game"):
            in_m = False
            if veq(geom, 0, "loose") and gne(model.owner, plugin, geom[1]) and (shapes := [e for p in parts if (e := model.tables.edids.get(p))]):
                for rel in (_fg_k(model, key)[0], '{}/{}/{}.nif'.format(_FG_G, key[0], key[1])):
                    try:
                        in_m = all_in(shapes, rbytes(model.mods_dir / geom[1] / rel))
                        break
                    except OSError: pass
            if not in_m: ap(flagged, key, win, plugin, row)  # a later plugin clobbered the FaceGen face
    return flagged
def _split_face(subs, face): return [(t, p) for t, p in subs if (t in FACE_TAGS) == face]
def build(model, flagged):
    rows = [(key, win, source) for key, win, source, _ in flagged if source]
    raw = _raw_by_plugin(model, [(w, k) for k, w, _ in rows])
    src_raw = _raw_by_plugin(model, [(s, k) for k, _, s in rows])
    strings = {w: _strings(model, w) for w in raw}
    skipped = []
    plans = []
    used = set()
    rank = {}
    display = {}
    for key, win, source in rows:
        if key not in raw[win]: continue
        (header, subs, names), (_, s_subs, s_names), opaque = sub2(raw, win, key), sub2(src_raw, source, key), None
        folded = cfl(names)
        try:
            ban((_c0 := strings[win]) is False, 'LOCALIZED_WINNER', _con_Skip)
            face = _decode(model, s_names, _split_face(s_subs, True))
            try: body = _decode(model, names, _split_face(subs, False), _c0)
            except _con_Skip as exc:
                if _c0: raise
                body = [(t, [p]) for t, p in _split_face(subs, False)]
                opaque = exc.reason
            ban(lgt(used | (needs := (cp.origins_of(face + body) | {cf(win), cf(key[0])} | set(folded if opaque else ()))), _con_MAX_MASTERS),
                    ('MORE_THAN_%s_MASTERS' % _con_MAX_MASTERS), _con_Skip)
        except _con_Skip as exc:
            ap(skipped, key, exc.reason)
            continue
        used |= needs
        for source_names in (names, s_names):
            last = -1
            for name in source_names:
                last = model.position.get(low := name.casefold(), last)
                rank.setdefault(low, last)
                display.setdefault(low, name)
        ap(plans, key, win, source, header, body, face, next((i for i, (t, _) in enumerate(subs) if t in FACE_TAGS), len(body)), folded, opaque)
    for full in sk({vt(p, 7) for p in plans}, lambda ns: (-len(ns), ns)):
        if lle(used | set(full), _con_MAX_MASTERS): used |= set(full)
    masters, fid = compact_masters(used, _ranks(sk(rank, rank.get)))
    records = []
    kept = []
    for key, win, source, header, out, face, spot, folded, opaque in plans:
        if opaque and (masters[:len(folded)] != folded or (opaque.startswith("FORMID_") and lgt(masters, len(folded)))):
            ap(skipped, key, opaque)
            continue
        head_part = by_vin(face, 0, HEAD_GROUP)
        (skin := [r for r in face if vnin(r, 0, HEAD_GROUP)]).sort(key=lambda r: SKIN_GROUP.index(r[0]) if vin(r, 0, SKIN_GROUP[:4]) else 4)
        out[spot:spot] = head_part
        place = (anchors[-1] + 1) if (anchors := [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]) else spot + len(head_part)
        out[place:place] = skin
        records.append(pack_record(header, b"".join(_sub(t, cp.encode_parts(p, fid)) for t, p in out), fid((key[0], i16(key[1])))))
        ap(kept, key, win, source)
    return ((b"TES4" + _pk("<IIIIHH", len((head := _sub(b"HEDR", _pk("<fII", 1.7, len(kept), 0x800)) + _sub(b"CNAM", b"ModOps\0") + b"".join(
        _sub(b"MAST", cp.encode_master(display[m])) + _sub(b"DATA", b"\0" * 8) for m in masters))), 0x200, 0, 0, 44, 0) + head
        + pack_grup(b"NPC_", b"".join(records))) if kept else b""), kept, skipped
def validate(path, model, kept, flagged_rows):
    _a0 = (problems := []).append
    rows = chk.npc_records(path)
    winners = _raw_by_plugin(model, [(w, k) for k, w, _ in kept])
    donors = _raw_by_plugin(model, [(s, k) for k, _, s in kept])
    built = _raw_npcs(path, {k for k, _, _ in kept})
    strings = {w: _strings(model, w) for w in winners}
    for key, win, source in kept:
        if (row := rows.get(key)) is None:
            _a0("MISSING_RECORD " + _fmt(key))
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(dec_u(payload)): _a0("DANGLING_PNAM " + _fmt(key))
        (_, orig, o_names), (_, donor, d_names), (_, mine, m_names) = sub2(winners, win, key), sub2(donors, source, key), built[key]
        if sk(_decode(model, d_names, _split_face(donor, True)), ig(0)) != sk(_decode(model, m_names, _split_face(mine, True)), ig(0)):
            _a0("FACE_CHANGED " + _fmt(key))
        try: same = _decode(model, o_names, _split_face(orig, False), strings[win]) == _decode(model, m_names, _split_face(mine, False))
        except _con_Skip:
            same = _split_face(orig, False) == _split_face(mine, False) and cfl(m_names[:len(o_names)]) == cfl(o_names)
        if not same: _a0("NON_FACE_CHANGED " + _fmt(key))
    return problems
def fingerprint(ctx_like, mo2, profile_dir):
    import modops_rules as rules
    try: return rules.digest(rules.inputs(SimpleNamespace(mo2=Path(mo2), profile_dir=Path(profile_dir),
            game=Path(game).parent if (game := ctx_like.get("game_data")) else None), rules.RULES["face_forward"]))
    except OSError: return
def _load_order(ctx_like):
    model = chk.FaceModel(ctx_like['mods_dir'], (mods := [m for m in ctx_like["mods_lowest_first"] if cfne(m, MOD.casefold())]), ctx_like.get('game_data'),
                          [n for n in gseq(ctx_like, 'plugin_names') if cfne(n, PLUGIN.casefold())] or None,
                          wanted=None, implicit=ctx_like.get('implicit_plugins'))
    model.roots = [Path(ctx_like["mods_dir"], m) for m in reversed(mods)]
    return model
def owned(folder): return is_dict(r := read_json_or(Path(folder, RECEIPT))) and geq(r, "schema", SCHEMA) and geq(r, "mod", MOD)
def run(ctx_like, mo2, state_path, *, enabled=True):
    folder = Path(mo2, "mods", MOD)
    state = read_json_or((_c0 := Path(state_path)), {})
    def ours(n): return n == PLUGIN + ".tmp" or wraps(n, RECEIPT + ".", ".modops-tmp")
    if folder.exists() and not owned(folder) and nall((ours(p.name) for p in folder.iterdir())):
        return {"status": "FOREIGN_FOLDER", "changed": False}
    if not enabled:
        if removed := folder.is_dir(): shutil.rmtree(folder)
        return {"status": "DISABLED", "changed": removed}
    digest = fingerprint(ctx_like, mo2, _c0.parent)
    mark = read_json_or(_c0.with_name("modops-tool-marks.json"), {})
    if (digest and not (is_dict(mark) and bool(mark) and ng(mark, "face_forward"))
            and not (gb(state, "npcs") and bool(__import__("modops_rules").damaged(folder, og(read_json_or(folder / RECEIPT, {}), "files"))))
            and geq(state, "fingerprint", digest) and geq(state, "schema", SCHEMA) and (folder / PLUGIN).is_file() == gb(state, "npcs")):
        return {"status": "CURRENT", "changed": False, "npcs": gl(state, "npcs")}
    flagged = detect((model := _load_order(ctx_like)))
    data, kept, skipped = build(model, flagged)
    unfixed = [(_fmt(k), "NO_FACEGEN_SOURCE") for k, _, s, _ in flagged if not s] + [(_fmt(k), r) for k, r in skipped]
    changed = False
    if not kept:
        if folder.is_dir():
            shutil.rmtree(folder)
            changed = True
        result = mk('status changed npcs unfixed', "NONE_FLAGGED" if not flagged else "UNFIXABLE", changed, [], unfixed)
    else:
        mkdirs(folder)
        (temp := folder / (PLUGIN + ".tmp")).write_bytes(data)
        if problems := validate(temp, model, kept, flagged):
            temp.unlink()
            if not owned(folder): rm_tree(folder)
            return {"status": "VALIDATION_FAILED", "changed": False, "problems": problems[:10]}
        names = [_fmt(k) for k, _, _ in kept]
        write_json(folder / RECEIPT, mk('schema mod plugins fingerprint npcs files', SCHEMA, MOD, [PLUGIN], digest, names, {PLUGIN: sha256_bytes(data)}),
                indent=1)
        os.replace(temp, folder / PLUGIN)
        result = mk('status changed npcs unfixed', "GENERATED", True, names, unfixed)
    write_json(_c0, mk('schema fingerprint npcs status unfixed', SCHEMA, digest, result["npcs"], result["status"], unfixed), indent=1)
    return result
