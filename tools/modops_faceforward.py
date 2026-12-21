"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist."""
import hashlib, json, os, shutil, struct
from pathlib import Path
import modops_easynpc_check as chk
from modops_conflicts import COMPRESSED, decompress_record, iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord, read_tes4, stat_sha256
from modops_decision_engine import read_record
from modops_shared import read_json_or, sha256_bytes, write_json
MOD, PLUGIN, SCHEMA, RECEIPT, STATE = "ModOps - Face Forward", "ModOps - Face Forward.esp", "modops.face-forward-receipt.v1", ".modops-generate.json", "modops-face-forward.json"
FACE_TAGS, HEAD_GROUP = frozenset(chk.FACE_SUBS), (b"PNAM", b"HCLF")
SKIN_GROUP = (b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"TIND")
SKIN_ANCHORS = frozenset((b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSCR", b"DOFT", b"SOFT", b"DPLT", b"CRIF"))
FILL_PREFIX, PATCH_PREFIX = "modops - cht fill", "modops - conflict patch"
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
    return chk.FaceModel(ctx_like["mods_dir"], mods, ctx_like.get("game_data"), names or None, wanted=None, implicit=ctx_like.get("implicit_plugins"))
def detect(model):
    flagged = []
    for key in sorted({k for rows in model.records.values() for k in rows}):
        if key == ("skyrim.esm", "00000007") or (win := model.winner(key)) is None or (row := model.records[win][key])["templated"]: continue
        parts = [p.decode("latin-1") for t, p in row["face"] if t == b"PNAM"]
        status, _, _, plugin, src, geom, _ = model.assess(key)
        usable = src is not None and plugin is not None and geom is not None and all(model.tables.exists(p.decode("latin-1")) for t, p in src["face"] if t == b"PNAM")
        if parts and not all(model.tables.exists(p) for p in parts): flagged.append((key, win, plugin if usable else None, row))
        elif usable and status == "mismatch" and plugin != win and geom[0] != "game": flagged.append((key, win, plugin, row))  # a later plugin clobbered the FaceGen face
    return flagged
def build(model, flagged):
    by_winner, by_source = {}, {}
    for key, win, source, _ in flagged:
        if source:
            (by_winner.setdefault(win, set()).add(key), by_source.setdefault(source, set()).add(key))
    (raw := ({w: _raw_npcs(model.plugins[w], ks) for w, ks in by_winner.items()}), src_raw := ({s: _raw_npcs(model.plugins[s], ks) for s, ks in by_source.items()}), lists := ({w: next(iter(r.values()))[2] for w, r in raw.items() if r}))
    skipped, base, kept_winners = [], max(lists.values(), key=len) if lists else [], {}
    for win, names in lists.items():
        if _localized(model.plugins[win]): skipped.extend((k, "LOCALIZED_WINNER") for k in by_winner[win])
        elif [n.casefold() for n in base[:len(names)]] == [n.casefold() for n in names]: kept_winners[win] = raw[win]
        else: skipped.extend((k, "MASTER_LISTS_DIFFER") for k in by_winner[win])
    masters, index = list(base), {n.casefold(): i for i, n in enumerate(base)}
    def master_index(name, source_names):
        if (folded := name.casefold()) not in index:
            ((lambda __modops_v_64: (index).__setitem__(folded, __modops_v_64))(len(masters)), masters.append(next((n for n in source_names if n.casefold() == folded), name)))
        return index[folded]
    records, kept = b"", []
    for key, win, source, _ in flagged:
        if not source or win not in kept_winners or key not in kept_winners[win]: continue
        header, subs, _ = kept_winners[win][key]
        _, s_subs, s_names = src_raw[source][key]
        head_part, skin = [], []
        for tag, payload in s_subs:
            if tag not in FACE_TAGS: continue
            if tag in chk.FORMID_FACE_SUBS and len(payload) == 4:
                (ref := (struct.unpack("<I", payload)[0]), payload := (struct.pack("<I", (master_index(s_names[min(ref >> 24, len(s_names) - 1)], s_names) << 24) | (ref & 0xFFFFFF))))
            (head_part if tag in HEAD_GROUP else skin).append((tag, payload))
        skin.sort(key=lambda r: SKIN_GROUP.index(r[0]) if r[0] in SKIN_GROUP[:4] else 4)
        out, spot = [], None
        for tag, payload in subs:
            if tag in FACE_TAGS:
                if spot is None: spot = len(out)
                continue
            out.append((tag, payload))
        spot = len(out) if spot is None else spot
        out[spot:spot] = head_part
        anchors = [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]
        place = (anchors[-1] + 1) if anchors else spot + len(head_part)
        out[place:place] = skin
        records += pack_record(header, b"".join(_sub(t, p) for t, p in out))
        kept.append((key, win, source))
    head = _sub(b"HEDR", struct.pack("<fII", 1.7, len(kept), 0x800)) + _sub(b"CNAM", b"ModOps\0")
    for name in masters: head += _sub(b"MAST", name.encode("latin-1") + b"\0") + _sub(b"DATA", b"\0" * 8)
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(head), 0x200, 0, 0, 44, 0) + head
    return (tes4 + pack_grup(b"NPC_", records) if kept else b""), kept, skipped
def validate(path, model, kept, flagged_rows):
    problems, rows = [], chk.npc_records(path)
    for key, win, _src in kept:
        if (row := rows.get(key)) is None:
            problems.append(f"MISSING_RECORD {key[0]}:{key[1]}")
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(payload.decode("latin-1")): problems.append(f"DANGLING_PNAM {key[0]}:{key[1]}")
        orig, mine = _raw_npcs(model.plugins[win], {key})[key][1], _raw_npcs(path, {key})[key][1]
        if [(t, p) for t, p in orig if t not in FACE_TAGS] != [(t, p) for t, p in mine if t not in FACE_TAGS]: problems.append(f"NON_FACE_CHANGED {key[0]}:{key[1]}")
    return problems
def fingerprint(ctx_like, mods_dir, inputs=(), cache=None):
    cache, names = ({} if cache is None else cache), list(ctx_like.get("plugin_names") or ())
    if (fills := [i for i, n in enumerate(names) if n.casefold().startswith(FILL_PREFIX)]): names = names[:fills[-1] + 1] + [n for n in names[fills[-1] + 1:] if n.casefold().startswith(PATCH_PREFIX)]
    names = [n for n in names if n.casefold() != PLUGIN.casefold()]
    kept, rows, paths = {n.casefold() for n in names}, [names], {}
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
    if folder.exists() and not owned(folder): return {"status": "FOREIGN_FOLDER", "changed": False}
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
        if folder.is_dir():
            (shutil.rmtree(folder), changed := (True))
        result = {"status": "NONE_FLAGGED" if not flagged else "UNFIXABLE", "changed": changed, "npcs": [], "unfixed": unfixed}
    else:
        (folder.mkdir(parents=True, exist_ok=True), (temp := folder / (PLUGIN + ".tmp")).write_bytes(data))
        if (problems := validate(temp, model, kept, flagged)):
            temp.unlink()
            if not owned(folder): shutil.rmtree(folder, ignore_errors=True)
            return {"status": "VALIDATION_FAILED", "changed": False, "problems": problems[:10]}
        os.replace(temp, folder / PLUGIN)
        names = [f"{k[0]}:{k[1]}" for k, _, _ in kept]
        write_json(folder / RECEIPT, {"schema": SCHEMA, "mod": MOD, "plugins": [PLUGIN], "fingerprint": digest, "npcs": names, "files": {PLUGIN: sha256_bytes(data)}}, indent=1)
        result = {"status": "GENERATED", "changed": True, "npcs": names, "unfixed": unfixed}
    write_json(Path(state_path), {"schema": SCHEMA, "fingerprint": digest, "npcs": result["npcs"], "status": result["status"], "unfixed": unfixed, "inputs": inputs, "hash_cache": cache}, indent=1)
    return result
