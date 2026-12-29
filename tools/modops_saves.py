import json, os, re, shutil, struct, time
from functools import cached_property, lru_cache
from pathlib import Path
import modops_vfs_engine as vfs
from modops_ready import words
from modops_shared import (
    active_plugins_list, ap, atomic_replace_bytes, cf, cf_start, cfin, cfk, dec_r, enabled_mods, extcf, file_mtime,
    fmns, fmtime, fsz, g2, ga, gaf, gb, gcf, gd, glist, gmap, gne, gnum, gok, gs, gseq, gt, hash_file, is_dict, isd,
    isf, j0, jc, leq, load_consts, m2, mk, mkdirs, mp, ncf, ndict, ng, nisd, nsw, nv, og, pf, push, rbytes,
    read_json_dict, read_json_or, rtext, stemcf, sub2, unlink_ok, veq, vget, vin, vit, vne, vnin, vs, write_json,
)
from struct import unpack as _upk
from struct import unpack_from as _upf
load_consts(globals(), "saves_c")
STATE, KEEP_LAST, KEEP_DAYS = _QT100
RECEIPT_KEYS = _QT101
def _mtime(path): return file_mtime(path) or 0.0
def _doc(ctx, name): return read_json_dict(pf(ctx, name))
def _say(ctx, key, *args): return sub2(words(ctx), "saves", key).format(*args)
def load(ctx): return _doc(ctx, STATE)
def _store(ctx, state):
    if not gaf(ctx, "dry") and state != load(ctx): write_json(pf(ctx, STATE), state, durable=True)
def _key(path): return [Path(path).name, fmns(Path(path))]
def own_saves(ctx):
    start = _doc(ctx, "modops-done.json").get("go_started") or float("inf")
    end = _mtime(pf(ctx, "modops-verify.json"))
    def pick(d): return [p for p in d.glob("*.ess") if not cf_start(p.name, "modops") and not start <= fmtime(p) <= end] if isd(d) else []
    found = pick([pf(ctx, "saves")][0])
    if not found and ga(ctx, "ini"): found = pick(Path(ctx.ini, "Saves"))
    return sorted(found, key=lambda p: (fmns(p), p.name), reverse=True)
@lru_cache(maxsize=2)
def _save_scripts(path, _stamp):
    raw = rbytes(path)
    head = 17 + _upf("<I", raw, 13)[0]
    width, height, packing = _upf("<IIH", raw, head - 10)
    start = head + width * height * 4
    size, packed = _upf("<II", raw, start)
    body = (vfs._lz4_decode if packing == 2 else vfs._inflate)(raw[start + 8:start + 8 + packed], size)
    at = _upf("<I", body, 25 + _upf("<I", body, 1)[0])[0] - start  # third table of global data
    while vne(row := _upf("<II", body, at), 0, 1001): at += 8 + row[1]
    (cur := vfs.Cursor(body)).pos = at + 10
    names = [dec_r(cur.take(cur.number("<H"))).casefold() for _ in range(cur.number("<I"))]
    out = {}
    for _ in range(cur.number("<I")):
        script, parent, count = _upk("<III", cur.take(12))
        out[names[script]] = {("", names[parent]), *((names[a], names[b]) for a, b in struct.iter_unpack("<II", cur.take(count * 8)))}
    return out
def pex_variables(data):
    _, strings, pos = vfs.pex_string_table(data)
    def text(i): return dec_r(strings[i]).casefold()
    (cur := vfs.Cursor(data)).pos = pos
    if cur.number(">B"):
        cur.take(8)
        for _ in range(cur.number(">H")): cur.take(7) and cur.take(2 * cur.number(">H"))
    cur.take(3 * cur.number(">H") + 2)
    out = {("", text(_upk(">HIHHIH", cur.take(16))[2]))}
    for _ in range(cur.number(">H")):
        name, kind, _, tag = _upk(">HHIB", cur.take(9))
        cur.take(_QT102[tag])
        out.add((text(name), text(kind)))
    return out
class Files:
    def __init__(self, folders): self.folders = [f for f in map(Path, folders) if isd(f)]
    def _table(self, rows):
        found = {}
        for folder in self.folders:
            for key, item in rows(folder): push(found, key, (folder, item))
        return found
    @cached_property
    def plugins(self): return self._table(lambda f: [(ncf(p), p) for p in f.iterdir() if extcf(p) in vfs.PLUGIN_EXTS and isf(p)])
    @cached_property
    def loose(self): return self._table(lambda f: [(stemcf(p), p) for p in (f / "scripts").glob("*.pex")])
    @cached_property
    def packed(self):
        def rows(bsa): return ((m[1], (bsa, r)) for r in vfs.bsa_inventory(bsa) if (m := _QR103.fullmatch(cfk(r, "name"))))
        return self._table(lambda f: [row for bsa in sorted(f.glob("*.bsa")) for row in rows(bsa)])
    def winner(self, key, leaving=()):
        for table in ("plugins",) if key.endswith(vfs.PLUGIN_EXTS) else _QT104:
            for folder, item in reversed(gt(getattr(self, table), key)):
                if ncf(folder) not in leaving: return item
def _bytes(item):
    if isinstance(item, Path): return item.read_bytes()
    with item[0].open("rb") as f: return vfs.bsa_member_data(f, item[1], fsz(item[0]))
def _keeps(before, after, held):
    if held is None:
        from modops_size import own_records
        (was_light, was), (light, now) = own_records(_bytes(before)), own_records(_bytes(after))
        return was_light == light and was <= now
    need = held if before is None else held & pex_variables(_bytes(before))  # a variable the old file lacks too is not lost now
    return need <= pex_variables(_bytes(after))
def unsafe(save, old, new, active, leaving=()):
    if nv(save, "plugins"): return ["SAVE_UNREADABLE"]
    why, was, now, leaving = [], Files(old), Files(new), {*leaving, *(ncf(Path(f)) for f in old)}
    try:
        have = {k for files in (was, now) for table in (files.loose, files.packed) for k in table}
        scripts = _save_scripts(vs(save, "path"), sub2(save, "key", 1)) if have else {}
        for key in sorted((was.plugins.keys() | now.plugins.keys()) & save["plugins"]) + sorted(have & scripts.keys()):
            before = active.winner(key)
            mine = was.winner(key)
            if None not in (before, mine) and before != mine: continue  # another mod's copy is in use, before and after
            after = now.winner(key) or active.winner(key, leaving)
            if after is None: why.append(key)
            elif before != after and (before or key in have) and not _keeps(before, after, scripts.get(key)): why.append(key)
    except (*vfs.READ_ERRORS, IndexError) as exc: why.append(type(exc).__name__)  # not proven safe
    return why
def playthrough(ctx):
    if not hasattr(ctx, "_playthrough"): ctx._playthrough = _playthrough(ctx, load(ctx))
    return ctx._playthrough
def _playthrough(ctx, state):
    import modops, modops_audit
    for path in (saves := own_saves(ctx)):
        if (detail := vfs.save_details(path))["verified"]: break  # a damaged newest save: the one before it counts
    else:
        if not saves: return
        path, detail = saves[0], {"full": [], "light": []}  # none can be read: nothing about them is known, so every change waits
    key = _key(path)
    plugins = {n.casefold() for n in detail["full"] + detail["light"]}
    missing = plugins - {n.casefold() for n in (*modops.implicit_game_plugins(ctx), *active_plugins_list(ctx.profile_dir))}
    tested = modops_audit._last_clean_run(ctx)
    if key == state.get("accepted") or missing and key != state.get("playing") and not (tested and fmtime(path) >= tested): return
    ours = Files(mp(ctx, n) for n in _installed(ctx)).plugins.keys() & plugins - missing  # not what the owner installed or a tool generates
    return mk('path key plugins missing ours', path, key, plugins, missing, ours)
def mode(ctx): return "active_save" if playthrough(ctx) else "new_game"
def _wanted(row): return [row.get("fileid"), row.get("sha256"), row.get("version")]
def _same(a, b): return all(None in (x, y) or str(x) == str(y) for x, y in zip(a, b))
def _wait(ctx, name, change, why, row):
    state = load(ctx)
    state.setdefault("waiting", {})[name] = {"change": change, "why": why[:5], "wanted": _wanted(row)}
    _store(ctx, state)
    print(f"[saves] {name}: " + _say(ctx, "held", jc(why[:3])))
def _active(ctx):
    return Files(([Path(ctx.game, "Data")] if ga(ctx, "game") else []) + [mp(ctx, n) for n in vfs.ordered_mods(ctx.profile_dir)])
def _receipt(ctx, name): return read_json_or(mp(ctx, name, ".modops-install.json"), {})
def _as_installed(ctx, name, row):
    meta = _receipt(ctx, name)
    old = {k: v for k, v in row.items() if k not in ("profile_disabled", "evicted", "md5", *RECEIPT_KEYS)}
    kept = {k: meta[k] for k in RECEIPT_KEYS if gok(meta, k)}
    if "modid" not in kept and gok(row, "modid"): kept["modid"] = row["modid"]
    return {"priority": 0, **old, **kept, "name": name, "enabled": True, "save_held": True, "requires": [], "patch_for": []}
def _installed(ctx): return [n for n in enabled_mods(ctx.profile_dir) if isf(mp(ctx, n, ".modops-install.json"))]
def hold(ctx, rows, entries):
    import modops
    from modops_add import exclusive_conflicts
    state = load(ctx)
    saves = own_saves(ctx)
    if gaf(ctx, "allow_save_loss"):  # the settings row; a new character never releases them, its save began with the old set
        state, ctx._playthrough = {**state, "playing": None, "accepted": _key(saves[0]) if saves else None}, None
    save = playthrough(ctx)
    mods = mp(ctx)
    waiting = {}
    old = {n: w for n, w in (gmap(state, "waiting")).items() if save}
    by = {cfk(r, "name"): r for r in rows}
    raw = {gcf(e, "name"): e for e in entries}
    def absent(row): return nisd(mods / row["name"])
    def leave_out(key, why):
        row = by.pop(key)
        waiting[row["name"]] = {"change": "add", "why": why, "wanted": _wanted(row)}
    used = _installed(ctx)
    leaving = [n for n in used if by.get(n.casefold(), {"profile_disabled": True}).get("profile_disabled")] if save else []
    active = _active(ctx)
    gone = {n.casefold() for n in leaving}
    for name in leaving:
        if not (why := unsafe(save, [mods / name], [], active, gone)): continue
        row, waiting[name] = gd(raw, name.casefold()), {"change": "remove", "why": why[:5], "wanted": []}
        by[name.casefold()] = _as_installed(ctx, name, row)
        for new in (k for k in map(str.casefold, gseq(row, "superseded_by")) if k in by and absent(by[k])):  # both together would be a duplicate
            if not set(why) <= {p.casefold() for p in gseq(by[new], "plugins")}: leave_out(new, [name])
    for name, item in old.items():
        row = by.get(name.casefold())
        change = item["change"]
        if change == "renew" and row is None: waiting[name] = item
        if row is None or change == "remove" or not _same(item["wanted"], _wanted(row)): continue
        if change == "add" or absent(row): del by[name.casefold()]
        else: by[name.casefold()] = _as_installed(ctx, name, row)
        waiting[name] = item
    undone = _held(ctx)  # taken back after failed tests: any other version may come
    for row in [r for r in by.values() if vin(r, "name", undone) and veq(undone, r["name"], modops._row_version(r))]:
        if by.pop(cfk(row, "name")) and vin(row, "name", used): by[cfk(row, "name")] = _as_installed(ctx, row["name"], row)
    for key in [k for k, row in by.items() if save and row.get("new_game") and absent(row)]: leave_out(key, ["new_game"])
    rules = ga(ctx, "rules")
    if rules and (waiting or any(r.get("save_held") for r in by.values())):
        for _, _, names in exclusive_conflicts(rules, list(by.values())):
            keys = [n.casefold() for n in names if cfin(n, by)]
            has_held = any(vget(by, k, "save_held") for k in keys)
            for key in keys:
                if has_held and ng(by[key], "save_held") or (waiting and absent(by[key])):
                    leave_out(key, ["exclusive"])
    if save: state["playing"] = save["key"]
    if getattr(ctx, "command", "go") in _QT105 and (state or waiting): _store(ctx, {**state, "waiting": waiting})
    return list(by.values())
def guard(ctx, entry, staged):
    name = entry["name"]
    save = playthrough(ctx)
    item = g2(load(ctx), "waiting", name)
    folder = mp(ctx, name)
    if not (item and vne(item, "change", "remove") and _same(item["wanted"], _wanted(entry))):
        used = [folder] if cfin(name, {n.casefold() for n in enabled_mods(ctx.profile_dir)}) else []
        if not (save and (why := unsafe(save, used, [staged], _active(ctx)))): return False
        _wait(ctx, name, "update" if isd(folder) else "add", why, entry)
    if isd(folder):
        kept = _as_installed(ctx, name, entry)
        entry.clear()
        entry.update(kept)
    return True
def add_note(ctx, new_game):  # for the window, before the owner confirms a mod
    return _say(ctx, "add_later") if new_game and playthrough(ctx) else ""
def waits(ctx, name): return playthrough(ctx) is not None and name in (gmap(load(ctx), "waiting"))  # held back before: not unpacked again in every go
def renewal_loss(ctx, old_mods, staged, save_mode):
    if save_mode != "active_save" or not (save := playthrough(ctx)): return
    mods = mp(ctx)
    new = [folder for folder, _ in staged.values()]
    if not (why := unsafe(save, [mods / m for m in old_mods], new, _active(ctx))): return
    for name in staged: _wait(ctx, name, "renew", why, {})
    return {"status": "BLOCKED_ACTIVE_SAVE", "changed": why}
def lost(ctx):
    if (save := playthrough(ctx)) is None: return []
    off = Files(mp(ctx, n) for n in _doc(ctx, "modops-quarantine.json")).plugins
    return sorted(save["ours"] - {n.casefold() for n in active_plugins_list(ctx.profile_dir)} - off.keys())
def _good(ctx): return og(read_json_or(m2(ctx, "modops", vfs.LAST_GOOD)), "at")
def can_fall_back(ctx):  # once per playable set, and once more without the mods the owner added meanwhile
    return bool(vfs.snapshots_since_good(ctx)) and bool(gne(state := load(ctx), "fell_back", _good(ctx)) or state.get("own_kept"))
def _plan_file(ctx): return m2(ctx, 'modops/fall-back.json')  # outside the profile, which the restore replaces
def _held(ctx): return read_json_or(_plan_file(ctx).with_name("held-versions.json")) or {}
def switched_off(ctx): return {n.casefold() for n in _held(ctx)} - {n.casefold() for n in enabled_mods(ctx.profile_dir)}  # never deleted: their archives are gone
def plan_fall_back(ctx):
    write_json(_plan_file(ctx), {**(state := load(ctx)), "fell_back": _good(ctx), "own_kept": gne(state, "fell_back", _good(ctx))}, durable=True)
def _own(ctx, entries, keep_added):
    folder = Path(ctx.profile_dir)
    add = _doc(ctx, "modops-add.json")
    names = {n for job in gseq(add, "pending") if keep_added for n in (*job["names"], *(e["name"] for e in job["before"]))}
    files = [*folder.glob("Skyrim*.ini"), *([folder / "modops-add.json"] if names else [])]
    return {"names": sorted(names), "rows": [e for e in entries if vin(e, "name", names)], "files": {p.name: p.read_bytes().decode("latin-1") for p in files}}
def fall_back(ctx):
    if ndict(state := read_json_or(_plan_file(ctx))): return False
    import modops
    if "own" not in state: write_json(_plan_file(ctx), state := {**state, "own": _own(ctx, modops.load_json(ctx.catalogue)["entries"], state["own_kept"])}, durable=True)
    own = state.pop("own")
    def version(names): return {n: _wanted(_receipt(ctx, n)) for n in names}
    failed = version(_installed(ctx))
    records = [r for s in modops.restore_last_good(ctx) for r in modops.load_json(s / "manifest.json")["records"]]
    failed |= version(r["rel"] for r in records if veq(r, "root", "mods") and nv(r, "exists") and _receipt(ctx,
            r["rel"]))  # installed, perhaps never switched on
    now = version(_installed(ctx))
    cat = modops.load_json(ctx.catalogue)
    if (_c0 := own["names"]): modops.write_catalogue(Path(ctx.catalogue), cat := {**cat, "entries": [e for e in cat["entries"] if vnin(e, "name", _c0)] + own["rows"]})
    undone = [e for e in cat["entries"] if (n := e["name"]) in failed and not (n in now and _same(now[n], failed[n]))]  # a list changed before the snapshot still names them
    held = {**_held(ctx), **{e["name"]: modops._row_version(e) for e in undone}}
    write_json(_plan_file(ctx).with_name("held-versions.json"), {n: v for n, v in held.items() if n not in _c0})
    for name, text in vit(own, "files"): atomic_replace_bytes(pf(ctx, name), text.encode("latin-1"))
    _store(ctx, {**state, "own_kept": bool(_c0)})
    ctx._playthrough = None  # the answer belonged to the failed set; go_recover asks again
    _plan_file(ctx).unlink()
    print("[go] " + _say(ctx, "fell_back"))
    return True
def notice(ctx):
    state = load(ctx)
    saves = own_saves(ctx)
    said = []
    _b0 = said.append
    if "fell_back" in state: _b0(_say(ctx, "fell_back"))
    _c0 = state.get
    if row := _c0("repaired"):
        _b0(_say(ctx, "kept" if row.get("kept") else "repaired", row["mod"]) + _say(ctx, "urgent") * gb(row, "in_save"))
    done = _mtime(pf(ctx, "modops-done.json"))
    if saves and (key := _key(saves[0])) != _c0("playing") and (key == _c0("accepted") or _mtime(saves[0]) < done):
        _b0(_say(ctx, "new_game"))
    if waiting := _c0("waiting"): _b0(_say(ctx, "waiting", len(waiting)))
    return j0(said)
def backup(ctx):
    root = Path(ctx.backup, "played")
    today = time.time()
    index = read_json_or(root / "index.json", {})
    wanted = {}
    for path in own_saves(ctx): wanted[time.strftime("%Y%m%d-%H%M%S-", time.localtime(_mtime(path))) + path.stem] = path
    both = sorted({*index, *wanted}, reverse=True)  # the name starts with the time
    days = {name[:8]: name for name in reversed(both) if today - time.mktime(time.strptime(name[:8], "%Y%m%d")) < KEEP_DAYS * 86400}
    keep = {*both[:KEEP_LAST], *days.values()}
    new = 0
    for name in sorted(keep & wanted.keys() - index.keys()):
        mkdirs(root)
        sources = [p for p in (wanted[name], wanted[name].with_suffix(".skse")) if isf(p)]
        staged = []
        hashes = {}
        try:
            for source in sources:
                part = root / (name + source.suffix + ".part")
                shutil.copy2(source, part)
                digest = hash_file(source)
                if hash_file(part) != digest: raise OSError(f"save copy differs: {source.name}")
                ap(staged, part, root / (name + source.suffix))
                hashes[source.suffix] = digest
            for part, dest in staged: os.replace(part, dest)
        except BaseException:
            for source in sources: unlink_ok(root / (name + source.suffix + ".part"))
            raise
        index[name], new = hashes, new + 1
        write_json(root / "index.json", index, durable=True)
    for name in index.keys() - keep:
        for suffix in index[name]: unlink_ok(root / (name + suffix))
    if index.keys() - keep: write_json(root / "index.json", {k: v for k, v in index.items() if k in keep}, durable=True)
    return new
def _session_end(ctx, state, since):
    import modops_autodebug as debug, modops_loggates as lg
    from modops_stability import latest_crash
    from modops_worldqa import map_crash_to_mods
    if (found := latest_crash(ctx, after=since)) is None:
        event = debug.event_evidence(since)
        return ("GAME_HUNG" if _QR106.search(json.dumps(event)) else "CRASH_UNCLEAR") if event else "PLAYED", None
    log = Path(found["log"])
    crash = map_crash_to_mods(ctx, rtext(log))
    name = debug.select_evidence_culprit(ctx, {"faulting_module": lg.diagnose_crash_log(log).get("module")}, crash_mapping=crash)
    mods = {m for m in (*crash["modules"].values(), *crash["plugins"].values()) if m and m != "overwrite" and nsw(m, "ModOps")}
    mods = {m for m in mods if not debug.protected_framework(m)}
    if name == "unknown":  # the one mod that this crash and an earlier one both name
        name = next((min(both) for old in gseq(state, "crashes") if leq(both := mods & set(old), 1)), "unknown")
    if name != "unknown": return "CRASH_FOUND", name
    state["crashes"] = [*(glist(state, "crashes"))[-4:], sorted(mods)]
    return _QT107
def catch_up(ctx):
    saves = own_saves(ctx)
    return after_play(ctx)["zh"] if saves and _mtime(saves[0]) > (gnum(load(ctx), "played_until")) else ""
def after_play(ctx):
    state = load(ctx)
    now = time.time()
    try: said = _say(ctx, "backed_up", new) if (new := backup(ctx)) else ""
    except (OSError, ValueError, OverflowError) as exc: return {"action": "WAIT", "reason": "BACKUP_FAILED", "zh": _say(ctx, "backup_failed", type(exc).__name__)}
    for told in _QT108: state.pop(told, None)
    reason, mod = _session_end(ctx, state, max(gnum(state, "played_until"), _mtime(pf(ctx, "modops-verify.json"))))
    if mod: state["repair"] = mod
    _store(ctx, {**state, "played_until": now})
    return {"action": "WAIT", "reason": reason, "zh": said + gs(sub2(words(ctx), "saves", "ended"), reason).format(mod)}
def repair(ctx, entries):
    if not (name := (state := load(ctx)).pop("repair", None)) or gaf(ctx, "dry"): return
    raw = read_json_or(ctx.catalogue, {}) if ga(ctx, "catalogue") and isf(ctx.catalogue) else {}
    if cfin(name, {cf(x.get("name") if is_dict(x) else x) for x in (gseq(raw, "stability_baseline")) if x}):
        _store(ctx, {**state, "repaired": {"mod": name, "in_save": False, "kept": "stability_baseline"}})
        return
    from modops_autodebug import quarantine
    save = playthrough(ctx)
    row = quarantine(ctx, name, entries)
    held = bool(save and Files([mp(ctx, name)]).plugins.keys() & save["plugins"])
    done = veq(row, "status", "QUARANTINED")
    _store(ctx, {**state, "repaired": {"mod": name, "in_save": done and held, "kept": not done and row.get("reason")}})
    return name if done else None
