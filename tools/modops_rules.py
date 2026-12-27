"""config/tool-rules.json says what each tool, generator and expensive pass reads; this module decides when one must start."""
import contextlib, fnmatch, io, json, marshal, os, re, struct, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modops_shared import _err, atomic_replace_bytes, active_plugins_list, hash_file, read_json, read_json_or, sha256_bytes, sha256_json, write_json
from modops_vfs_engine import BASE_PLUGINS, PLUGIN_EXTS, bsa_inventory, ordered_mods, read_tes4
ROOT, SCHEMA, HASH_MAX, MARKS = Path(__file__).resolve().parents[1], "modops.tool-inputs.v2", 1 << 20, "modops-tool-marks.json"
TABLE = read_json(ROOT / "config" / "tool-rules.json")
RULES, TEXT, NEVER, RUNTIME, BLAMES_INPUTS = TABLE["tools"], tuple(TABLE["by_content"]), *(re.compile(TABLE[k]) for k in ("never", "runtime", "blames_inputs"))
_MO2_UI = re.compile(rb"^\[(?:Geometry|Widgets|recentDirectories|Servers|DialogChoices)\][^\n]*(?:\n(?!\[)[^\n]*)*\n?", re.M)  # window state and download statistics MO2 rewrites on every close
_LOD_SWAP = re.compile(rb"(?i)~(?:dyndolod|occlusion)\.es[mp]")
_PARSED, _SUMS, _POOL, _DISK_LOADED, _DISK_DIRTY = {}, {}, ThreadPoolExecutor(12), set(), {}
_CACHE_SIG = sha256_json([SCHEMA, "v3-wrld-land", sorted({t for rule in RULES.values() for t in rule.get("types", ())})])[:12]
def _disk_path(ctx): return Path(ctx.mo2) / "modops" / f"rules-parsed-{_CACHE_SIG}.marshal" if getattr(ctx, "mo2", None) else None
def _disk_load(ctx):
    if not (p := _disk_path(ctx)) or str(p) in _DISK_LOADED: return
    _DISK_LOADED.add(str(p))
    if not p.is_file(): return
    with contextlib.suppress(OSError, ValueError, TypeError, EOFError):
        if isinstance(raw := marshal.loads(p.read_bytes()), dict): _PARSED.update(raw)
def _disk_save(ctx):
    if not (p := _disk_path(ctx)) or not _DISK_DIRTY.pop(str(p), False) or getattr(ctx, "dry", False): return
    with contextlib.suppress(OSError, ValueError, TypeError): atomic_replace_bytes(p, marshal.dumps(_PARSED), make_parents=True)
def _once(kind, path, size, mtime, parse, ctx=None, ino=0):
    if time.time_ns() - mtime < 60_000_000_000: return parse(path)
    if ctx is not None: _disk_load(ctx)
    if (key := (kind, path, size, mtime, ino)) not in _PARSED:
        _PARSED[key] = parse(path)
        if ctx is not None and (p := _disk_path(ctx)): _DISK_DIRTY[str(p)] = True
    return _PARSED[key]
_NEVER_END = (".log", ".dmp", ".tmp", ".mohidden", "/meta.ini")
def _tree(root, overwrite):
    rows, todo, never_end = [], [(str(root), "")], _NEVER_END
    while todo:
        folder, rel = todo.pop()
        try: entries = os.scandir(folder)
        except FileNotFoundError: continue
        with entries:
            for e in entries:
                name = rel + e.name.casefold()
                if e.is_dir(follow_symlinks=False): todo.append((e.path, name + "/"))
                elif e.is_symlink(): raise OSError(f"linked file or folder cannot be tracked: {e.path}")
                elif name != "meta.ini" and not name.startswith(".modops-") and not name.endswith(never_end):
                    if not (overwrite and RUNTIME.fullmatch(name)):
                        st = e.stat(follow_symlinks=False)
                        rows.append((name, e.path, st.st_size, st.st_mtime_ns, st.st_ino))
    return rows
def _owned(owner, patterns): return any(fnmatch.fnmatchcase(owner.casefold(), p.casefold()) for p in patterns)
@contextlib.contextmanager
def shared_scan(ctx):
    had = hasattr(ctx, "_scan_trees")
    if not had: ctx._scan_trees = None
    try: yield ctx
    finally:
        if not had and hasattr(ctx, "_scan_trees"): delattr(ctx, "_scan_trees")
def scan(ctx):
    """[(owner, files)] from the lowest to the highest MO2 priority: the whole install, read afresh."""
    if getattr(ctx, "_scan_trees", None) is not None: return ctx._scan_trees
    roots = [("<game>", Path(game) / "Data")] if (game := getattr(ctx, "game", None)) else []
    roots += [(n, Path(ctx.mo2) / "mods" / n) for n in ordered_mods(ctx.profile_dir) if not _owned(n, TABLE["ignore"])] + [("<overwrite>", Path(ctx.mo2) / "overwrite")]
    res = [(n, rows) for (n, _), rows in zip(roots, _POOL.map(lambda r: _tree(r[1], r[0] == "<overwrite>"), roots))]
    if hasattr(ctx, "_scan_trees"): ctx._scan_trees = res
    return res
def winners(rule, trees):
    """{Data path: (path, size, mtime_ns)} of the winning files; a mod in `ignore` never hides the file below it."""
    pat, bsa, ignore, found = rule.get("files", "(?!)"), rule.get("bsa"), rule.get("ignore", ()), {}
    all_files = pat == "."
    wanted = None if all_files else re.compile(pat).match
    for owner, rows in trees:
        if ignore and _owned(owner, ignore): continue
        if all_files: found.update((r[0], r[1:]) for r in rows)
        else: found.update((r[0], r[1:]) for r in rows if wanted(r[0]) or "/" not in r[0] and (r[0].endswith(PLUGIN_EXTS) or bsa and r[0].endswith(".bsa")))
    return found
_TYPES = {t for rule in RULES.values() for t in rule.get("types", ())}
def _wrld_sig(body, flags):
    """Digest of a WRLD record body excluding MHDT/OFST max-height caches, so identical ITM WRLD containers match."""
    import zlib
    if flags & 0x40000:
        if len(body) < 4: return sha256_bytes(body)
        try: body = zlib.decompress(body[4:])
        except zlib.error: return sha256_bytes(body)
    parts, pos, end, big = [], 0, len(body), None
    while pos + 6 <= end:
        sub, slen = struct.unpack_from("<4sH", body, pos)
        pos += 6
        if sub == b"XXXX" and slen == 4 and pos + 4 <= end:
            big = struct.unpack_from("<I", body, pos)[0]
            pos += 4
            continue
        if big is not None: slen, big = big, None
        val = body[pos:pos + slen]
        pos += slen
        if sub not in (b"MHDT", b"OFST"): parts.append(sub + struct.pack("<I", len(val)) + val)
    return sha256_bytes(b"".join(parts))
def _overrides(data, pos, end, names, *, want_land=False):
    """(overrides, land_overrides, wrld_sigs): records of other plugins this group changes, plus LAND inside GRUP type 6."""
    found, land, wrld_sigs, own = set(), set(), {}, len(names) - 1
    while pos < end:
        tag, size, flags, what = struct.unpack_from("<4sIII", data, pos)  # what: the group's kind or the record's form
        if tag == b"GRUP":
            skip = what in (7, 8, 9, 10) if want_land else what in (6, 7)
            pos += size if skip and size >= 24 else 24
        else:
            if what >> 24 < own:
                key = f"{names[what >> 24]}:{what & 0xFFFFFF:x}"
                if tag == b"LAND": land.add(key)
                else:
                    found.add(key)
                    if tag == b"WRLD": wrld_sigs[key] = _wrld_sig(data[pos + 24:pos + 24 + size], flags)
            pos += 24 + size
    return found, land, wrld_sigs
def _groups(path):
    data, sums, over, wrld_sigs = Path(path).read_bytes(), {}, {}, {}
    try:
        head = read_tes4(io.BytesIO(data), len(data))
        pos, names = head["start"], [m.casefold() for m in (*head["masters"], Path(path).name)]
        while pos < len(data):
            tag, size, label = struct.unpack_from("<4sI4s", data, pos)
            if tag != b"GRUP" or size < 24 or pos + size > len(data): raise ValueError("not a top-level group")
            sums[key] = sums.get(key := label.decode("latin-1"), "") + sha256_bytes(memoryview(data)[pos + 24:pos + size])
            if head["masters"] and key in _TYPES:
                ov, land, ws = _overrides(data, pos + 24, pos + size, names, want_land=(key == "WRLD" and "LAND" in _TYPES))
                over.setdefault(key, set()).update(ov)
                if land: over.setdefault("LAND", set()).update(land)
                wrld_sigs.update(ws)
            pos += size
        return [head["flags"], head["masters"], sha256_bytes(memoryview(data)[:head["start"]])], sums, over, wrld_sigs
    except (ValueError, struct.error): return [sha256_bytes(data)], None, {}, {}
def _sums(ctx, files, trees):
    """Content hashes in the order of `files`: same bytes = same input. Kept on disk by path, size, time and inode."""
    if (store := Path(ctx.mo2) / "modops" / "tool-inputs" / "content.json") not in _SUMS: _SUMS[store] = k if isinstance(k := read_json_or(store, {}), dict) else {}
    known, old = _SUMS[store], time.time_ns() - 60_000_000_000  # a younger file may change again in the same clock tick
    fresh = [f for f in files if (known.get(f[0]) or [])[:3] != [f[1], f[2], f[3]]]
    sums = dict(zip([f[0] for f in fresh], _POOL.map(lambda f: hash_file(f[0]), fresh)))
    known.update(settled := {path: [size, mtime, ino, sums[path]] for path, size, mtime, ino in fresh if mtime <= old})
    if settled and not getattr(ctx, "dry", False):
        alive = {row[1] for _, rows in trees for row in rows}
        with contextlib.suppress(OSError): atomic_replace_bytes(store, json.dumps({p: v for p, v in known.items() if p in alive}).encode("utf-8", "surrogatepass"), make_parents=True)
    return [sums.get(f[0]) or known[f[0]][3] for f in files]
def _archive_names(path):
    try: return "\n".join(sorted(r["name"].casefold() for r in bsa_inventory(path)))
    except (OSError, ValueError, struct.error): return None
def code_files(names):
    """The named tools modules plus everything they import at top level."""
    seen, todo = {}, list(names)
    for name in todo:
        if name in seen or not (path := ROOT / "tools" / (name + ".py")).is_file(): continue
        seen[name], text = hash_file(path), path.read_text(encoding="utf-8")
        todo += re.findall(r"(?m)^from (modops\w*)", text) + [m for line in re.findall(r"(?m)^import (.*)", text) for m in re.findall(r"modops\w*", line)]
    return {f"~tools/{n}.py": seen[n] for n in sorted(seen)}
def program(): return sha256_json([hash_file(p) for p in sorted((ROOT / "tools").glob("*.py"))])
def _ini_loaded_bsas(ctx, trees, active_stems):
    """(set of casefolded .bsa filenames, whether any [Archive] list was configured) across game/profile/plugin INIs."""
    vals, ini_paths = {}, []
    if (game := getattr(ctx, "game", None)):
        ini_paths.append(Path(game) / "Skyrim_Default.ini")
    if (prof := getattr(ctx, "profile_dir", None)):
        for fn in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini"):
            ini_paths.append(Path(prof) / fn)
    if (ini_d := getattr(ctx, "ini", None)):
        for fn in ("Skyrim.ini", "SkyrimCustom.ini"):
            ini_paths.append(Path(ini_d) / fn)
    for _, rows in trees:
        for rel, path, *_ in rows:
            if "/" not in rel and rel.endswith(".ini") and rel[:-4] in active_stems:
                ini_paths.append(Path(path))
    for p in ini_paths:
        if not p.is_file(): continue
        with contextlib.suppress(OSError):
            sec = ""
            for ln in p.read_bytes().decode("utf-8-sig", "replace").splitlines():
                s = ln.strip()
                if not s or s.startswith((";", "#")): continue
                if s.startswith("[") and "]" in s: sec = s[1:s.index("]")].strip().casefold()
                elif sec == "archive" and "=" in s:
                    k, v = s.split("=", 1)
                    if (kl := k.strip().casefold()) in ("sresourcearchivelist", "sresourcearchivelist2"):
                        vals[kl] = [x.strip().casefold() for x in v.split(",") if x.strip()]
    return {a for items in vals.values() for a in items}, bool(vals)
_LOOT_DLL_CACHE, _LOOT_DLL_RE = {}, re.compile(r"skse/plugins/([^/'\"\s)]+\.dll)", re.I)
def _loot_masterlist_dlls(ctx):
    if not (mo2 := getattr(ctx, "mo2", None)): return None
    ml = Path(mo2) / "modops" / "loot-data" / "Skyrim Special Edition" / "masterlist.yaml"
    if not ml.is_file(): return None
    with contextlib.suppress(OSError):
        st = ml.stat()
        key = (str(ml), st.st_mtime_ns, st.st_size)
        if key not in _LOOT_DLL_CACHE:
            _LOOT_DLL_CACHE.clear()
            txt = ml.read_text(encoding="utf-8", errors="ignore")
            _LOOT_DLL_CACHE[key] = frozenset(m.casefold() for m in _LOOT_DLL_RE.findall(txt))
        return _LOOT_DLL_CACHE[key]
    return None
def inputs(ctx, tool, trees=None, **facts):
    """{input: signature} for one tool. Raises OSError when an input cannot be read: unknown means run. `facts` are inputs only the caller knows."""
    rule, rows = tool if isinstance(tool, dict) else RULES[tool], {}
    if rule.get("types") or rule.get("files"):
        found, names = winners(rule, trees := trees or scan(ctx)), {}
        implicit = __import__("modops").implicit_game_plugins(ctx) if getattr(ctx, "game", None) else BASE_PLUGINS
        wanted = re.compile("(?m)^(?:" + rule.get("files", "(?!)") + ")")
        active = list(dict.fromkeys(n.casefold() for n in (*implicit, *active_plugins_list(ctx.profile_dir))))
        active_set, active_stems = set(active), {n.rsplit(".", 1)[0] for n in active if "." in n}
        inactive_stems = {n.rsplit(".", 1)[0] for n in found if n.endswith(PLUGIN_EXTS) and n not in active_set and "." in n}
        ini_bsas, has_ini_arc = _ini_loaded_bsas(ctx, trees, active_stems) if rule.get("bsa") and rule.get("files") != "." else (set(), False)
        game_data = str((Path(ctx.game) / "Data").resolve()).casefold() if getattr(ctx, "game", None) else ""
        touched, touched_sigs, whole = {}, {}, rule.get("types") == ["*"]
        for name in active:
            if name in found and (types := rule.get("types")):
                p, sz, mt, ino = found[name]
                g = _once("plugin", p, sz, mt, _groups, ctx, ino)
                head, sums, over, wsigs = g if len(g) == 4 else (*g, {})
                if types == ["*"] or sums is None or (hits := [sums[t] for t in types if t in sums]): names[name] = 0
                else: continue
                whole |= sums is None
                for key in {k for t in types for k in over.get(t, ())}:
                    touched.setdefault(key, []).append(name)
                    if key in wsigs: touched_sigs.setdefault(key, []).append(wsigs[key])
                rows[name] = sha256_json([head, sorted(sums.items()) if types == ["*"] and sums else hits if sums else ""])
        order_items = [
            (k, v) for k, v in sorted(touched.items())
            if len(v) > 1 and not (len(touched_sigs.get(k, ())) == len(v) and len(set(touched_sigs[k])) == 1)
        ]
        rows["~plugin order"] = sha256_json(list(names) if whole else order_items)  # order matters only when overrides differ
        ml_dlls = _loot_masterlist_dlls(ctx) if rule is RULES.get("loot") else None
        for name, (path, size, mtime, ino) in found.items():
            if name in rows or name.endswith(PLUGIN_EXTS) and not wanted.match(name): continue
            if ml_dlls is not None and name.startswith("skse/plugins/") and name.endswith(".dll") and name.rsplit("/", 1)[-1] not in ml_dlls: continue
            if name.endswith(".bsa"):
                if rule.get("files") != ".":
                    inner = _once("bsa", path, size, mtime, _archive_names, ctx, ino)
                    if inner is not None and not wanted.search(inner): continue
                    b = name[:-4]
                    is_loaded = name in ini_bsas or any(b == s or b == s + " - textures" or b.startswith(s + " - ") for s in active_stems)
                    is_inactive = any(b == s or b == s + " - textures" or b.startswith(s + " - ") for s in inactive_stems)
                    in_game = inner is None and game_data and str(Path(path).parent.resolve()).casefold() == game_data
                    if not is_loaded and (has_ini_arc or is_inactive) and not in_game: continue
            rows[name] = f"{size}:{mtime}"
        bsa_names = [r[:-4] for r in rows if r.endswith(".bsa")]
        if rule.get("bsa"): rows["~archive order"] = sha256_json([n for n in active if (s := n.rsplit(".", 1)[0]) and any(b == s or b == s + " - textures" or b.startswith(s + " - ") for b in bsa_names)])  # an archive loads with its plugin
        read = [n for n in rows if n not in names and n in found and (not rule.get("by_time") or found[n][1] <= HASH_MAX and n.endswith(TEXT))]
        rows.update(zip(read, _sums(ctx, [found[n] for n in read], trees)))
        for name in (n for n in read if n.startswith("seasons/")):  # the game lists records of LOD's own plugins too, once there are some: no reason to make LOD again
            rows[name] = sha256_bytes(b"\n".join(l for l in Path(found[name][0]).read_bytes().splitlines() if l.strip() and l[:1] != b";" and not _LOD_SWAP.search(l)))
        for name in (n for n in read if n in ("skse/plugins/ssedisplaytweaks.ini", "skse/plugins/ssedisplaytweaks_custom.ini")):
            rows[name] = sha256_bytes(Path(found[name][0]).read_bytes().removeprefix(b"\xef\xbb\xbf"))
    for key, folder in (("root", getattr(ctx, "game", None)), ("profile", ctx.profile_dir), ("config", ROOT / "config")):
        if not (pattern := rule.get(key)): continue
        for p in [*(sorted(folder.iterdir()) if (folder := Path(folder)).is_dir() else ()), *[Path(ctx.mo2) / "ModOrganizer.ini"] * (key == "profile")]:
            if p.is_file() and re.match(pattern, p.name.casefold()): rows[f"~{key}/{p.name.casefold()}"] = sha256_bytes(_MO2_UI.sub(b"", p.read_bytes())) if p.name == "ModOrganizer.ini" else hash_file(p)
    rows.update(code_files(rule.get("code", ())))
    if pins := rule.get("pins"): rows.update({f"~pin {n}": sha256_json(__import__("modops_toolpins").TOOL_PINS[n]) for n in pins})
    for name, (file, *keys) in rule.get("facts", {}).items():  # one value from a receipt in the profile folder
        value = read_json_or(Path(ctx.profile_dir) / file, {})
        for k in keys: value = value.get(k) if isinstance(value, dict) else None
        rows[f"~{name}"] = sha256_json(value)
    if keys := rule.get("catalogue"): rows.update({f"~catalogue {k}": sha256_json((read_json_or(ctx.catalogue, {}) if getattr(ctx, "catalogue", None) else {}).get(k)) for k in keys})
    if _DISK_DIRTY and not getattr(ctx, "dry", False): _disk_save(ctx)
    return {**rows, "~rule": sha256_json([SCHEMA, rule]), **{f"~fact {k}": sha256_json(v) for k, v in facts.items()}}
digest = sha256_json
def changed(was, now):
    keys = sorted(k for k in {**was, **now} if was.get(k) != now.get(k))
    return f"{len(keys)} input(s) changed, first: {keys[0].lstrip('~')}" if keys else ""
def damaged(folder, files):
    """The first file of a tool's own output that no longer matches its receipt, or ""."""
    if not isinstance(files, dict) or not files: return "its receipt lists no files"
    def bad(rel):
        try: return hash_file(Path(folder).joinpath(*str(rel).split("/"))) != str(files[rel]).casefold()
        except OSError: return True
    files = {rel: d for rel, d in files.items() if not re.match(TABLE["moved_outputs"], rel.casefold())}
    return next((f"output file missing or changed: {rel}" for rel, hit in zip(files, _POOL.map(bad, files)) if hit), "")
def _lists(ctx, tool): return Path(ctx.mo2) / "modops" / "tool-inputs" / (re.sub(r"\W+", "-", tool).casefold() + ".json")
def listed(ctx, tool): return k if isinstance(k := read_json_or(_lists(ctx, tool), {}), dict) else {}
def keep_list(ctx, tool, known, stored, rows):  # the list only explains the next start, so a failed write is no failure
    with contextlib.suppress(OSError):
        if (fp := digest(rows)) not in known and not getattr(ctx, "dry", False): atomic_replace_bytes(_lists(ctx, tool), json.dumps({**{k: v for k, v in known.items() if stored in (None, k)}, fp: rows}, ensure_ascii=False).encode("utf-8", "surrogatepass"), make_parents=True)
def why_changed(known, stored, rows, drop="~none"):
    if not stored: return "no receipt"
    if stored == digest(rows): return ""
    if not isinstance(old := known.get(stored), dict): return "receipt from another rule set or toolkit version"
    kept_old = {k: v for k, v in old.items() if not (k.startswith(drop) and k not in rows)}
    kept_new = {k: v for k, v in rows.items() if not (k.startswith(drop) and k not in old)}
    return changed(kept_old, kept_new)
def decide(ctx, tool, stored, output="", *, rule=None, trees=None, start="RAN", **facts):
    """(fingerprint, reason to start or ""); prints one [tool] line with the first changed input. `stored` is the fingerprint of the tool's last good result, `output` says what is wrong with its own output."""
    known, label = listed(ctx, tool), RULES.get(tool, {}).get("label", tool)
    try: fp = digest(rows := inputs(ctx, rule or tool, trees, **facts))
    except (OSError, ValueError, TypeError, AttributeError) as exc: fp, why = None, "inputs unreadable: " + _err(exc)
    else:
        why = output if stored == fp else why_changed(known, stored, rows)
        keep_list(ctx, tool, known, stored, rows)
    status, reason = start if why else "CURRENT", why or "inputs and output unchanged"
    last = ((getattr(ctx, "_go_report", None) or {}).get("tools", {}).get(label) or [{}])[-1]
    if start and (status == "RAN" or (last.get("decision"), last.get("reason")) != (status, reason)): __import__("modops").record_tool(ctx, label, status, reason)
    return fp, why
def mark(ctx):
    """End of the offline stage: record what the tools with their own content hashes have now read, so `pending` answers for them too."""
    path, marks, trees = Path(ctx.profile_dir) / MARKS, {}, scan(ctx)
    for tool in (t for t, rule in RULES.items() if rule.get("receipt", {}).get("file") == MARKS and t not in getattr(ctx, "_tools_failed", ())):
        marks[tool] = digest(rows := inputs(ctx, tool, trees))
        keep_list(ctx, tool + "-mark", listed(ctx, tool + "-mark"), None, rows)
    write_json(path, marks)
def _at(value, keys):
    for key in keys: value = value.get(key) if isinstance(value, dict) else None
    return value
def pending(ctx):
    """{tool: reason to start}: which tools would run now, and why; {} = none. One scan, read only; raises when it cannot know."""
    out, trees, catalogue, enabled = {}, scan(ctx), read_json(ctx.catalogue), ordered_mods(ctx.profile_dir)
    for tool, rule in RULES.items():
        if not (at := rule.get("receipt")): continue
        mods = [n for n in enabled if _owned(n, [at["mod"]])] if "mod" in at else []
        if not _at(catalogue, at.get("enabled", ())) or "enabled" not in at and "mod" in at and not mods: continue
        receipt = read_json_or((Path(ctx.mo2) / "mods" / mods[-1] if mods else Path(ctx.profile_dir)) / at["file"], {}) if mods or "mod" not in at else {}
        stored = receipt.get(at["field"]) if all(receipt.get(k) == v for k, v in at.get("ok", {}).items()) else None
        extra_facts = (
            {"lang": getattr(ctx, "lang", "zh")} if tool == "final_scan"
            else {"generator": catalogue["grass_generator"]}
            if tool == "grass" and isinstance(catalogue.get("grass_generator"), dict) else {}
        )
        rows, (tried, *keys) = inputs(ctx, tool, trees, **extra_facts), at.get("failed", [""])
        failed = _at(read_json_or(Path(ctx.profile_dir) / tried, {}), keys) if tried else None
        if tool == "easynpc" and not mods:
            if ((read_json_or(Path(ctx.profile_dir) / "modops-autogen.json", {}) or {}).get("easynpc") or {}).get("status") == "DISABLED": continue
            en_auto = read_json_or(Path(ctx.profile_dir) / "modops-easynpc-auto.json", {}) or {}
            if en_auto.get("status") in ("REJECTED", "OUTPUT_INCOMPLETE", "GENERATION_FAILURE", "OUTPUT_EMPTY") or (en_auto.get("status") == "FAILED" and BLAMES_INPUTS.search(str(en_auto.get("error") or ""))): failed = en_auto.get("input_fingerprint")
        if failed and (failed == digest(rows) or not why_changed(listed(ctx, tool), failed, rows, "~fact ")): continue  # it ran on these very inputs and failed: the report says so, nothing to start
        if stored and stored == digest(rows): continue
        if why := why_changed(listed(ctx, tool + "-mark" * (at["file"] == MARKS)), stored, rows, "~fact "): out[tool] = why
    _disk_save(ctx)
    return out
def terrain_lod_stale(ctx, trees=None):
    """"" or how many winning landscape textures were installed after the terrain LOD was built."""
    trees, rule = trees or scan(ctx), RULES["xlodgen"]
    times = [row[3] for owner, rows in trees if _owned(owner, [rule["output"]]) for row in rows if row[0].endswith(".dds")]
    if not times: return ""
    times.extend(rec.stat().st_mtime_ns for owner, _ in trees if _owned(owner, [rule["output"]]) and (rec := Path(ctx.mo2) / "mods" / owner / ".modops-autogen.json").is_file() and read_json_or(rec, {}).get("tool_inputs"))
    built = max(times)
    ground = {name: max(row[2], os.stat(row[0]).st_ctime_ns) for name, row in winners(rule, trees).items() if "/" in name}  # an archive keeps old file times, so the creation time shows the install
    newer = sorted(n for n, at in ground.items() if at > built)
    return f"terrain LOD of {time.strftime('%Y-%m-%d', time.localtime(built / 1e9))} is older than {len(newer)} of {len(ground)} winning landscape textures, first: {newer[0]}" if newer else ""
