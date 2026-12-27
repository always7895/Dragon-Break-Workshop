"""Updates never break the game the owner is playing: which changes wait for a new game, and what happens after a session."""
import json, os, re, shutil, struct, time
from functools import cached_property, lru_cache
from pathlib import Path
import modops_vfs_engine as vfs
from modops_ready import words
from modops_shared import active_plugins_list, atomic_replace_bytes, enabled_mods, hash_file, read_json_or, write_json
STATE, KEEP_LAST, KEEP_DAYS = "modops-saves.json", 20, 31
RECEIPT_KEYS = ("kind", "modid", "fileid", "version", "archive", "sha256", "reinstall")
def _mtime(path): return p.stat().st_mtime if (p := Path(path)).is_file() else 0.0
def _doc(ctx, name): return d if isinstance(d := read_json_or(Path(ctx.profile_dir) / name, {}), dict) else {}
def _say(ctx, key, *args): return words(ctx)["saves"][key].format(*args)
def load(ctx): return _doc(ctx, STATE)
def _store(ctx, state):
    if not getattr(ctx, "dry", False) and state != load(ctx): write_json(Path(ctx.profile_dir) / STATE, state, durable=True)
def _key(path): return [Path(path).name, Path(path).stat().st_mtime_ns]
def own_saves(ctx):
    """The owner's saves, newest first: no QA name, and not written while the last go ran."""
    start, end = _doc(ctx, "modops-done.json").get("go_started") or float("inf"), _mtime(Path(ctx.profile_dir) / "modops-verify.json")
    dirs = [Path(ctx.profile_dir) / "saves"]
    pick = lambda d: [p for p in d.glob("*.ess") if not p.name.casefold().startswith("modops") and not start <= p.stat().st_mtime <= end] if d.is_dir() else []
    found = pick(dirs[0])
    if not found and getattr(ctx, "ini", None): found = pick(Path(ctx.ini) / "Saves")
    return sorted(found, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
@lru_cache(maxsize=2)
def _save_scripts(path, _stamp):
    """{script: its parent and variables} the save holds, in lower case."""
    raw = Path(path).read_bytes()
    head = 17 + struct.unpack_from("<I", raw, 13)[0]
    width, height, packing = struct.unpack_from("<IIH", raw, head - 10)
    start = head + width * height * 4
    size, packed = struct.unpack_from("<II", raw, start)
    body = (vfs._lz4_decode if packing == 2 else vfs._inflate)(raw[start + 8:start + 8 + packed], size)
    at = struct.unpack_from("<I", body, 25 + struct.unpack_from("<I", body, 1)[0])[0] - start  # third table of global data
    while (row := struct.unpack_from("<II", body, at))[0] != 1001: at += 8 + row[1]
    (cur := vfs.Cursor(body)).pos = at + 10
    names = [cur.take(cur.number("<H")).decode("utf-8", "replace").casefold() for _ in range(cur.number("<I"))]
    out = {}
    for _ in range(cur.number("<I")):
        script, parent, count = struct.unpack("<III", cur.take(12))
        out[names[script]] = {("", names[parent]), *((names[a], names[b]) for a, b in struct.iter_unpack("<II", cur.take(count * 8)))}
    return out
def pex_variables(data):
    """The parent and variables of a compiled script, in the form of _save_scripts."""
    _, strings, pos = vfs.pex_string_table(data)
    text = lambda i: strings[i].decode("utf-8", "replace").casefold()
    (cur := vfs.Cursor(data)).pos = pos
    if cur.number(">B"):
        cur.take(8)
        for _ in range(cur.number(">H")): cur.take(7) and cur.take(2 * cur.number(">H"))
    cur.take(3 * cur.number(">H") + 2)
    out = {("", text(struct.unpack(">HIHHIH", cur.take(16))[2]))}
    for _ in range(cur.number(">H")):
        name, kind, _, tag = struct.unpack(">HHIB", cur.take(9))
        cur.take((0, 2, 2, 4, 4, 1)[tag])
        out.add((text(name), text(kind)))
    return out
class Files:
    """Every copy of a plugin or script in these mod folders, lowest priority first; archives are read only when no loose copy answers."""
    def __init__(self, folders): self.folders = [f for f in map(Path, folders) if f.is_dir()]
    def _table(self, rows):
        found = {}
        for folder in self.folders:
            for key, item in rows(folder): found.setdefault(key, []).append((folder, item))
        return found
    @cached_property
    def plugins(self): return self._table(lambda f: [(p.name.casefold(), p) for p in f.iterdir() if p.suffix.casefold() in vfs.PLUGIN_EXTS and p.is_file()])
    @cached_property
    def loose(self): return self._table(lambda f: [(p.stem.casefold(), p) for p in (f / "scripts").glob("*.pex")])
    @cached_property
    def packed(self):
        rows = lambda bsa: ((m[1], (bsa, r)) for r in vfs.bsa_inventory(bsa) if (m := re.fullmatch(r"scripts[\\/]([^\\/]+)\.pex", r["name"].casefold())))
        return self._table(lambda f: [row for bsa in sorted(f.glob("*.bsa")) for row in rows(bsa)])
    def winner(self, key, leaving=()):
        for table in ("plugins",) if key.endswith(vfs.PLUGIN_EXTS) else ("loose", "packed"):
            for folder, item in reversed(getattr(self, table).get(key, ())):
                if folder.name.casefold() not in leaving: return item
def _bytes(item):
    if isinstance(item, Path): return item.read_bytes()
    with item[0].open("rb") as f: return vfs.bsa_member_data(f, item[1], item[0].stat().st_size)
def _keeps(before, after, held):
    """The new copy still has all that the save can hold of the old one; held: the save's own list, for a script."""
    if held is None:
        from modops_size import own_records
        (was_light, was), (light, now) = own_records(_bytes(before)), own_records(_bytes(after))
        return was_light == light and was <= now
    need = held if before is None else held & pex_variables(_bytes(before))  # a variable the old file lacks too is not lost now
    return need <= pex_variables(_bytes(after))
def unsafe(save, old, new, active, leaving=()):
    """What this save would lose when the mod folders `new` take the place of `old`; [] is the proof that the change is safe."""
    if not save["plugins"]: return ["SAVE_UNREADABLE"]
    why, was, now, leaving = [], Files(old), Files(new), {*leaving, *(Path(f).name.casefold() for f in old)}
    try:
        have = {k for files in (was, now) for table in (files.loose, files.packed) for k in table}
        scripts = _save_scripts(str(save["path"]), save["key"][1]) if have else {}
        for key in sorted((was.plugins.keys() | now.plugins.keys()) & save["plugins"]) + sorted(have & scripts.keys()):
            before, mine = active.winner(key), was.winner(key)
            if None not in (before, mine) and before != mine: continue  # another mod's copy is in use, before and after
            after = now.winner(key) or active.winner(key, leaving)
            if after is None: why.append(key)
            elif before != after and (before or key in have) and not _keeps(before, after, scripts.get(key)): why.append(key)
    except (*vfs.READ_ERRORS, IndexError) as exc: why.append(type(exc).__name__)  # not proven safe
    return why
def playthrough(ctx):
    """The newest own save when today's set still carries it, or None: nothing to protect. One answer per run."""
    if not hasattr(ctx, "_playthrough"): ctx._playthrough = _playthrough(ctx, load(ctx))
    return ctx._playthrough
def _playthrough(ctx, state):
    import modops, modops_audit
    for path in (saves := own_saves(ctx)):
        if (detail := vfs.save_details(path))["verified"]: break  # a damaged newest save: the one before it counts
    else:
        if not saves: return None
        path, detail = saves[0], {"full": [], "light": []}  # none can be read: nothing about them is known, so every change waits
    key, plugins = _key(path), {n.casefold() for n in detail["full"] + detail["light"]}
    missing = plugins - {n.casefold() for n in (*modops.implicit_game_plugins(ctx), *active_plugins_list(ctx.profile_dir))}
    tested = modops_audit._last_clean_run(ctx)
    if key == state.get("accepted") or missing and key != state.get("playing") and not (tested and path.stat().st_mtime >= tested): return None
    ours = Files(Path(ctx.mo2) / "mods" / n for n in _installed(ctx)).plugins.keys() & plugins - missing  # not what the owner installed or a tool generates
    return {"path": path, "key": key, "plugins": plugins, "missing": missing, "ours": ours}
def mode(ctx): return "active_save" if playthrough(ctx) else "new_game"
def _wanted(row): return [row.get("fileid"), row.get("sha256"), row.get("version")]
def _same(a, b): return all(None in (x, y) or str(x) == str(y) for x, y in zip(a, b))
def _wait(ctx, name, change, why, row):
    state = load(ctx)
    state.setdefault("waiting", {})[name] = {"change": change, "why": why[:5], "wanted": _wanted(row)}
    _store(ctx, state)
    print(f"[saves] {name}: " + _say(ctx, "held", ", ".join(why[:3])))
def _active(ctx):
    data = [Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else []
    return Files(data + [Path(ctx.mo2) / "mods" / n for n in vfs.ordered_mods(ctx.profile_dir)])
def _receipt(ctx, name): return read_json_or(Path(ctx.mo2) / "mods" / name / ".modops-install.json", {})
def _as_installed(ctx, name, row):
    """The catalogue row of a mod that stays as it is: the file it came from, nothing to download."""
    meta, old = _receipt(ctx, name), {k: v for k, v in row.items() if k not in ("profile_disabled", "evicted", "md5", *RECEIPT_KEYS)}
    kept = {k: meta[k] for k in RECEIPT_KEYS if meta.get(k) is not None}
    if "modid" not in kept and row.get("modid") is not None: kept["modid"] = row["modid"]
    return {"priority": 0, **old, **kept, "name": name, "enabled": True, "save_held": True, "requires": [], "patch_for": []}
def _installed(ctx): return [n for n in enabled_mods(ctx.profile_dir) if (Path(ctx.mo2) / "mods" / n / ".modops-install.json").is_file()]
def hold(ctx, rows, entries):
    """The rows of this run: a mod the save needs stays, and what waits for a new game or failed its test is left out."""
    import modops
    from modops_add import exclusive_conflicts
    state, saves = load(ctx), own_saves(ctx)
    if getattr(ctx, "allow_save_loss", False):  # the settings row; a new character never releases them, its save began with the old set
        state, ctx._playthrough = {**state, "playing": None, "accepted": _key(saves[0]) if saves else None}, None
    save, mods, waiting = playthrough(ctx), Path(ctx.mo2) / "mods", {}
    old = {n: w for n, w in (state.get("waiting") or {}).items() if save}
    by, raw = {r["name"].casefold(): r for r in rows}, {str(e.get("name", "")).casefold(): e for e in entries}
    absent = lambda row: not (mods / row["name"]).is_dir()
    def leave_out(key, why):
        row = by.pop(key)
        waiting[row["name"]] = {"change": "add", "why": why, "wanted": _wanted(row)}
    used = _installed(ctx)
    leaving = [n for n in used if by.get(n.casefold(), {"profile_disabled": True}).get("profile_disabled")] if save else []
    active, gone = _active(ctx), {n.casefold() for n in leaving}
    for name in leaving:
        if not (why := unsafe(save, [mods / name], [], active, gone)): continue
        row, waiting[name] = raw.get(name.casefold(), {}), {"change": "remove", "why": why[:5], "wanted": []}
        by[name.casefold()] = _as_installed(ctx, name, row)
        for new in (k for k in map(str.casefold, row.get("superseded_by") or ()) if k in by and absent(by[k])):  # both together would be a duplicate
            if not set(why) <= {p.casefold() for p in by[new].get("plugins") or ()}: leave_out(new, [name])
    for name, item in old.items():
        row, change = by.get(name.casefold()), item["change"]
        if change == "renew" and row is None: waiting[name] = item
        if row is None or change == "remove" or not _same(item["wanted"], _wanted(row)): continue
        if change == "add" or absent(row): del by[name.casefold()]
        else: by[name.casefold()] = _as_installed(ctx, name, row)
        waiting[name] = item
    undone = _held(ctx)  # taken back after failed tests: any other version may come
    for row in [r for r in by.values() if r["name"] in undone and undone[r["name"]] == modops._row_version(r)]:
        if by.pop(row["name"].casefold()) and row["name"] in used: by[row["name"].casefold()] = _as_installed(ctx, row["name"], row)
    for key in [k for k, row in by.items() if save and row.get("new_game") and absent(row)]: leave_out(key, ["new_game"])
    rules = getattr(ctx, "rules", None)
    if rules and (waiting or any(r.get("save_held") for r in by.values())):
        for _, _, names in exclusive_conflicts(rules, list(by.values())):
            keys = [n.casefold() for n in names if n.casefold() in by]
            has_held = any(by[k].get("save_held") for k in keys)
            for key in keys:
                if has_held and not by[key].get("save_held") or (waiting and absent(by[key])):
                    leave_out(key, ["exclusive"])
    if save: state["playing"] = save["key"]
    if getattr(ctx, "command", "go") in ("go", "update") and (state or waiting): _store(ctx, {**state, "waiting": waiting})
    return list(by.values())
def guard(ctx, entry, staged):
    """True: the unpacked archive must wait, and this run goes on with what is installed."""
    name, save = entry["name"], playthrough(ctx)
    item, folder = (load(ctx).get("waiting") or {}).get(name), Path(ctx.mo2) / "mods" / name
    if not (item and item["change"] != "remove" and _same(item["wanted"], _wanted(entry))):
        used = [folder] if name.casefold() in {n.casefold() for n in enabled_mods(ctx.profile_dir)} else []
        if not (save and (why := unsafe(save, used, [staged], _active(ctx)))): return False
        _wait(ctx, name, "update" if folder.is_dir() else "add", why, entry)
    if folder.is_dir():
        kept = _as_installed(ctx, name, entry)
        entry.clear()
        entry.update(kept)
    return True
def add_note(ctx, new_game):  # for the window, before the owner confirms a mod
    return _say(ctx, "add_later") if new_game and playthrough(ctx) else ""
def waits(ctx, name): return playthrough(ctx) is not None and name in (load(ctx).get("waiting") or {})  # held back before: not unpacked again in every go
def renewal_loss(ctx, old_mods, staged, save_mode):
    """Why a staged successor must wait for a new game, as a failed gate of the renewal; None when it may go in."""
    if save_mode != "active_save" or not (save := playthrough(ctx)): return None
    mods, new = Path(ctx.mo2) / "mods", [folder for folder, _ in staged.values()]
    if not (why := unsafe(save, [mods / m for m in old_mods], new, _active(ctx))): return None
    for name in staged: _wait(ctx, name, "renew", why, {})
    return {"status": "BLOCKED_ACTIVE_SAVE", "changed": why}
def lost(ctx):
    """Plugins of our own list that the save uses and this run took away; a crashing mod that was switched off does not count."""
    if (save := playthrough(ctx)) is None: return []
    off = Files(Path(ctx.mo2) / "mods" / n for n in _doc(ctx, "modops-quarantine.json")).plugins
    return sorted(save["ours"] - {n.casefold() for n in active_plugins_list(ctx.profile_dir)} - off.keys())
def _good(ctx): return (read_json_or(Path(ctx.mo2) / "modops" / vfs.LAST_GOOD) or {}).get("at")
def can_fall_back(ctx):  # once per playable set, and once more without the mods the owner added meanwhile
    return bool(vfs.snapshots_since_good(ctx)) and bool((state := load(ctx)).get("fell_back") != _good(ctx) or state.get("own_kept"))
def _plan_file(ctx): return Path(ctx.mo2) / "modops" / "fall-back.json"  # outside the profile, which the restore replaces
def _held(ctx): return read_json_or(_plan_file(ctx).with_name("held-versions.json")) or {}
def switched_off(ctx): return {n.casefold() for n in _held(ctx)} - {n.casefold() for n in enabled_mods(ctx.profile_dir)}  # never deleted: their archives are gone
def plan_fall_back(ctx):
    """The tries are used up: the next go starts with fall_back(), also after a power cut."""
    write_json(_plan_file(ctx), {**(state := load(ctx)), "fell_back": _good(ctx), "own_kept": state.get("fell_back") != _good(ctx)}, durable=True)
def _own(ctx, entries, keep_added):
    """What the owner did since: settings, and the rows of the added mods with those they replace."""
    folder, add = Path(ctx.profile_dir), _doc(ctx, "modops-add.json")
    names = {n for job in add.get("pending") or () if keep_added for n in (*job["names"], *(e["name"] for e in job["before"]))}
    files = [*folder.glob("Skyrim*.ini"), *([folder / "modops-add.json"] if names else [])]
    return {"names": sorted(names), "rows": [e for e in entries if e["name"] in names], "files": {p.name: p.read_bytes().decode("latin-1") for p in files}}
def fall_back(ctx):
    """Put the set of the last DONE run back; the go that called this rebuilds and tests what depends on it."""
    if not isinstance(state := read_json_or(_plan_file(ctx)), dict): return False
    import modops
    if "own" not in state: write_json(_plan_file(ctx), state := {**state, "own": _own(ctx, modops.load_json(ctx.catalogue)["entries"], state["own_kept"])}, durable=True)
    own, version = state.pop("own"), lambda names: {n: _wanted(_receipt(ctx, n)) for n in names}
    failed, records = version(_installed(ctx)), [r for s in modops.restore_last_good(ctx) for r in modops.load_json(s / "manifest.json")["records"]]
    failed |= version(r["rel"] for r in records if r["root"] == "mods" and not r["exists"] and _receipt(ctx, r["rel"]))  # installed, perhaps never switched on
    now, cat = version(_installed(ctx)), modops.load_json(ctx.catalogue)
    if own["names"]: modops.write_catalogue(Path(ctx.catalogue), cat := {**cat, "entries": [e for e in cat["entries"] if e["name"] not in own["names"]] + own["rows"]})
    undone = [e for e in cat["entries"] if (n := e["name"]) in failed and not (n in now and _same(now[n], failed[n]))]  # a list changed before the snapshot still names them
    held = {**_held(ctx), **{e["name"]: modops._row_version(e) for e in undone}}
    write_json(_plan_file(ctx).with_name("held-versions.json"), {n: v for n, v in held.items() if n not in own["names"]})
    for name, text in own["files"].items(): atomic_replace_bytes(Path(ctx.profile_dir) / name, text.encode("latin-1"))
    _store(ctx, {**state, "own_kept": bool(own["names"])})
    ctx._playthrough = None  # the answer belonged to the failed set; go_recover asks again
    _plan_file(ctx).unlink()
    print("[go] " + _say(ctx, "fell_back"))
    return True
def notice(ctx):
    """What the owner must know about saves, in one or two sentences; reads no save body."""
    state, saves, said = load(ctx), own_saves(ctx), []
    if "fell_back" in state: said.append(_say(ctx, "fell_back"))
    if row := state.get("repaired"):
        said.append(_say(ctx, "kept" if row.get("kept") else "repaired", row["mod"]) + _say(ctx, "urgent") * bool(row.get("in_save")))
    done = _mtime(Path(ctx.profile_dir) / "modops-done.json")
    if saves and (key := _key(saves[0])) != state.get("playing") and (key == state.get("accepted") or _mtime(saves[0]) < done):
        said.append(_say(ctx, "new_game"))
    if waiting := state.get("waiting"): said.append(_say(ctx, "waiting", len(waiting)))
    return "".join(said)
def backup(ctx):
    """Copy new own saves with their .skse; keep the last 20 and the newest of each day for a month. Returns how many are new."""
    root, today = Path(ctx.backup) / "played", time.time()
    index, wanted = read_json_or(root / "index.json", {}), {}
    for path in own_saves(ctx): wanted[time.strftime("%Y%m%d-%H%M%S-", time.localtime(_mtime(path))) + path.stem] = path
    both = sorted({*index, *wanted}, reverse=True)  # the name starts with the time
    days = {name[:8]: name for name in reversed(both) if today - time.mktime(time.strptime(name[:8], "%Y%m%d")) < KEEP_DAYS * 86400}
    keep, new = {*both[:KEEP_LAST], *days.values()}, 0
    for name in sorted(keep & wanted.keys() - index.keys()):
        root.mkdir(parents=True, exist_ok=True)
        sources = [p for p in (wanted[name], wanted[name].with_suffix(".skse")) if p.is_file()]
        staged, hashes = [], {}
        try:
            for source in sources:
                part = root / (name + source.suffix + ".part")
                shutil.copy2(source, part)
                digest = hash_file(source)
                if hash_file(part) != digest: raise OSError(f"save copy differs: {source.name}")
                staged.append((part, root / (name + source.suffix)))
                hashes[source.suffix] = digest
            for part, dest in staged: os.replace(part, dest)
        except BaseException:
            for source in sources: (root / (name + source.suffix + ".part")).unlink(missing_ok=True)
            raise
        index[name], new = hashes, new + 1
        write_json(root / "index.json", index, durable=True)
    for name in index.keys() - keep:
        for suffix in index[name]: (root / (name + suffix)).unlink(missing_ok=True)
    if index.keys() - keep: write_json(root / "index.json", {k: v for k, v in index.items() if k in keep}, durable=True)
    return new
def _session_end(ctx, state, since):
    """(reason, mod or None) of the session that just ended; an unclear crash is compared with the earlier ones."""
    import modops_autodebug as debug, modops_loggates as lg
    from modops_stability import latest_crash
    from modops_worldqa import map_crash_to_mods
    if (found := latest_crash(ctx, after=since)) is None:
        event = debug.event_evidence(since)
        return ("GAME_HUNG" if re.search(r"AppHang|Application Hang", json.dumps(event)) else "CRASH_UNCLEAR") if event else "PLAYED", None
    log = Path(found["log"])
    crash = map_crash_to_mods(ctx, log.read_text(encoding="utf-8", errors="replace"))
    name = debug.select_evidence_culprit(ctx, {"faulting_module": lg.diagnose_crash_log(log).get("module")}, crash_mapping=crash)
    mods = {m for m in (*crash["modules"].values(), *crash["plugins"].values()) if m and m != "overwrite" and not m.startswith("ModOps")}
    mods = {m for m in mods if not debug.protected_framework(m)}
    if name == "unknown":  # the one mod that this crash and an earlier one both name
        name = next((min(both) for old in state.get("crashes") or () if len(both := mods & set(old)) == 1), "unknown")
    if name != "unknown": return "CRASH_FOUND", name
    state["crashes"] = [*(state.get("crashes") or [])[-4:], sorted(mods)]
    return "CRASH_UNCLEAR", None
def catch_up(ctx):
    """The sentence of a session that ended without after_play: a blue screen, a shutdown, or no service."""
    saves = own_saves(ctx)
    return after_play(ctx)["zh"] if saves and _mtime(saves[0]) > (load(ctx).get("played_until") or 0) else ""
def after_play(ctx):
    """Skyrim ended outside a go. Changes no mod: Mod Organizer may still be open; the next go does the repair."""
    state, now = load(ctx), time.time()
    try: said = _say(ctx, "backed_up", new) if (new := backup(ctx)) else ""
    except (OSError, ValueError, OverflowError) as exc: return {"action": "WAIT", "reason": "BACKUP_FAILED", "zh": _say(ctx, "backup_failed", type(exc).__name__)}
    for told in ("repaired", "fell_back"): state.pop(told, None)
    reason, mod = _session_end(ctx, state, max(state.get("played_until") or 0, _mtime(Path(ctx.profile_dir) / "modops-verify.json")))
    if mod: state["repair"] = mod
    _store(ctx, {**state, "played_until": now})
    return {"action": "WAIT", "reason": reason, "zh": said + words(ctx)["saves"]["ended"].get(reason, "").format(mod)}
def repair(ctx, entries):
    """The mod that crashed the owner's own session goes off before this run builds and tests the set."""
    if not (name := (state := load(ctx)).pop("repair", None)) or getattr(ctx, "dry", False): return None
    raw = read_json_or(ctx.catalogue, {}) if getattr(ctx, "catalogue", None) and Path(ctx.catalogue).is_file() else {}
    if name.casefold() in {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in (raw.get("stability_baseline") or ()) if x}:
        _store(ctx, {**state, "repaired": {"mod": name, "in_save": False, "kept": "stability_baseline"}})
        return None
    from modops_autodebug import quarantine
    save, row = playthrough(ctx), quarantine(ctx, name, entries)
    held = bool(save and Files([Path(ctx.mo2) / "mods" / name]).plugins.keys() & save["plugins"])
    done = row["status"] == "QUARANTINED"
    _store(ctx, {**state, "repaired": {"mod": name, "in_save": done and held, "kept": not done and row.get("reason")}})
    return name if done else None
