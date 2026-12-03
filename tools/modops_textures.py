"""Read-only, time-bounded missing-texture QA of winning SSE game meshes."""
from __future__ import annotations
import concurrent.futures, json, os, re, struct, time
from pathlib import Path
from modops_archive_refs import ArchiveUnverified, bsa_inventory
from modops_shared import read_json_or, sha256_bytes
MAX_NIF_SIZE = 32 << 20
PARSER_VERSION = 4
CACHE_SCHEMA = "modops.textures-cache.v1"
DEFAULT_BUDGET_SECONDS = 300
SEVERITY_ORDER = {"PURPLE": 0, "DEGRADED": 1, "UNREACHABLE": 2, "UNVERIFIED": 3, "ALLOWED": 4}
PGPATCHER_RERUN_TOKEN = "2026-11-25-texture-triage"
DEGRADED_SUFFIXES = ("_n", "_msn", "_e", "_em", "_m", "_p", "_g", "_s", "_b", "_sk", "_h", "_r", "_parallax", "_env", "_spec", "_glow")
FACEGEOM_FOLDER_RE = re.compile(r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")
def _allowed_texture_references():
    data = json.loads((Path(__file__).resolve().parents[1] / "config" / "texture-qa-allowlist.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != "modops.texture-allowlist.v1" or not isinstance(data.get("entries"), list):
        raise ValueError("invalid texture QA allowlist schema")
    allowed = {}
    for item in data["entries"]:
        if not isinstance(item, dict) or set(item) != {"mod", "mesh", "texture", "reason"} or any(not isinstance(item[k], str) or not item[k].strip() for k in ("mod", "mesh", "texture", "reason")):
            raise ValueError("invalid texture QA allowlist record")
        key = tuple(item[k].replace("\\", "/").casefold() for k in ("mod", "mesh", "texture"))
        if (not key[1].startswith("meshes/") or not key[1].endswith(".nif") or not key[2].startswith("textures/") or not key[2].endswith(".dds") or any(p in ("", ".", "..") for rel in key[1:] for p in rel.split("/")) or key in allowed):
            raise ValueError("unsafe or duplicate texture QA allowlist entry")
        allowed[key] = item["reason"]
    return allowed
def _texture_info(value):
    raw = (value.decode("cp1252", "replace") if isinstance(value, bytes) else str(value)).strip().strip("\x00").replace("\\", "/").casefold()
    if not raw.endswith(".dds") or "\x00" in raw or len(raw) > 1024: return None
    parts = raw.split("/")
    tails = [i + 1 for i, p in enumerate(parts[:-1]) if p == "data" and parts[i + 1] == "textures"]
    textures = [i for i, p in enumerate(parts) if p == "textures"]
    absolute = bool(re.match(r"^[a-z]:/", raw) or any(re.fullmatch(r"[a-z]:", p) for p in parts) or tails or (textures and textures[-1] != 0))
    if tails: path = "/".join(parts[tails[-1]:])
    elif textures: path = "/".join(parts[textures[-1]:])
    elif re.match(r"^[a-z]:/", raw): return None
    else: path = "textures/" + raw.lstrip("/")
    comps = path.split("/")
    if len(path) > 512 or len(comps) < 2 or comps[0] != "textures" or any(p in ("", ".", "..") for p in comps) or any(ord(c) < 32 or c == "\ufffd" for c in path): return None
    return path, absolute
def _normalize_texture(value):
    res = _texture_info(value)
    return res[0] if res is not None else None
def _source_has(folder, rel, texture):
    try:
        mesh = folder / rel
        return mesh.stat().st_size <= MAX_NIF_SIZE and any(i["path"] == texture for i in texture_slots(mesh.read_bytes()))
    except (OSError, ValueError): return False
def _is_diffuse(path): return not path.rsplit("/", 1)[-1][:-4].endswith(DEGRADED_SUFFIXES)
def _length_prefixed_dds(raw):
    folded, end = raw.lower(), 0
    while (dot := folded.find(b".dds", end)) >= 0:
        end = dot + 4
        terminated = end < len(raw) and raw[end] == 0
        for length in range(min(1024, end - 4), 3, -1):
            start = end - length
            try: declared = struct.unpack_from("<I", raw, start - 4)[0]
            except struct.error: continue
            if declared != length and not (terminated and declared == length + 1): continue
            cand = raw[start:end]
            if (b"/" not in cand and b"\\" not in cand) or any(c < 32 or c == 127 for c in cand): continue
            if (info := _texture_info(cand)) is not None:
                yield {"path": info[0], "slot": None, "method": "LENGTH_PREFIXED", "absolute": info[1]}
                break
def texture_slots(raw):
    found = {}
    if b"BSShaderTextureSet" in raw:
        table_no = 0
        for match in re.finditer(rb"[\x01-\x10]\x00\x00\x00", raw):
            count, offset, slots, valid = raw[match.start()], match.end(), [], True
            for idx in range(count):
                if offset + 4 > len(raw):
                    valid = False
                    break
                length = struct.unpack_from("<I", raw, offset)[0]
                offset += 4
                if length > 512 or offset + length > len(raw):
                    valid = False
                    break
                val = raw[offset:offset + length]
                offset += length
                if length:
                    info = _texture_info(val.rstrip(b"\x00"))
                    if info is None:
                        valid = False
                        break
                    slots.append({"path": info[0], "slot": idx, "method": "NISTRING", "texture_set": table_no, "absolute": info[1]})
            if valid and slots:
                for item in slots:
                    prev = found.get(item["path"])
                    if prev is None or (item["slot"] == 0 and prev["slot"] != 0): found[item["path"]] = item
                table_no += 1
    for item in _length_prefixed_dds(raw):
        p = item["path"]
        if p not in found: found[p] = item
        elif item["absolute"]: found[p]["absolute"] = True
    return [found[k] for k in sorted(found)]
def texture_strings(raw): return sorted({r["path"] for r in texture_slots(raw)})
def _unreachable(mesh, enabled_plugins):
    rel = mesh.casefold().replace("\\", "/")
    if not rel.startswith("meshes/"): return "OUTSIDE_GAME_MESHES"
    if "calientetools/bodyslide/shapedata/" in rel: return "BODYSLIDE_SHAPE_DATA"
    if "_pgpatcher_dups/" in rel: return "PGPATCHER_DUPLICATE"
    if rel.startswith("meshes/shadertests/"): return "SHADER_TEST"
    if rel.startswith(("meshes/dyndolod/", "meshes/lod/")) or "/lod/" in rel: return "LOD_RESOURCE"
    if (m := re.search(r"(?:^|/)creationclub/([^/]+)/", rel)):
        cc = m.group(1)
        prefix = cc if cc.startswith("cc") else "cc" + cc
        if not any(p.casefold().startswith(prefix) for p in enabled_plugins): return "CREATION_CLUB_NOT_ACTIVE"
    return None
def _facegen_not_loaded(mesh, owner_dir, memo):
    m = FACEGEOM_FOLDER_RE.match(mesh.casefold().replace("\\", "/"))
    if not m: return None
    plugin, mkey = m.group(1), (str(owner_dir), m.group(1))
    if mkey not in memo:
        memo[mkey] = None
        try:
            found = next((e for e in owner_dir.iterdir() if e.is_file() and e.name.casefold() == plugin), None)
            if found is not None:
                from modops_easynpc_check import npc_records
                memo[mkey] = {ident for origin, ident in npc_records(found) if origin == plugin}
        except (OSError, ValueError, struct.error, ImportError): memo[mkey] = None
    ids = memo[mkey]
    return None if ids is None or m.group(2) in ids else "FACEGEN_NOT_LOADED"
def _budget(ctx, explicit):
    val = explicit if explicit is not None else getattr(ctx, "textures_budget_seconds", None)
    if val is None:
        import modops
        settings = read_json_or(Path(os.environ.get("MODOPS_LOCAL_SETTINGS", modops.ROOT / "config" / "local-settings.json")), {})
        val = settings.get("textures_budget_seconds", DEFAULT_BUDGET_SECONDS) if isinstance(settings, dict) else DEFAULT_BUDGET_SECONDS
    if type(val) not in (int, float) or not 0 <= val <= 3600: raise ValueError("textures_budget_seconds must be within 0..3600")
    return float(val)
def _walk_files(folder, *, clock, deadline):
    paths, uncertain = [], []
    if folder.is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction()): return paths, [{"path": str(folder), "reason": "LINK_UNVERIFIED"}], False
    if not folder.is_dir(): return paths, uncertain, False
    for where, dirs, files in os.walk(folder, topdown=True, followlinks=False, onerror=lambda e: uncertain.append({"path": str(e.filename or folder), "reason": "DIRECTORY_UNREADABLE"})):
        if clock() >= deadline: return paths, uncertain, True
        dirs.sort(key=str.casefold)
        files.sort(key=str.casefold)
        for name in list(dirs):
            p = Path(where) / name
            if p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()):
                dirs.remove(name)
                uncertain.append({"path": str(p), "reason": "LINK_UNVERIFIED"})
        for name in files:
            if clock() >= deadline: return paths, uncertain, True
            f = Path(where) / name
            if f.is_symlink(): uncertain.append({"path": str(f), "reason": "LINK_UNVERIFIED"})
            else: paths.append((f.relative_to(folder).as_posix().casefold(), f))
    return paths, uncertain, False
def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(), progress_every=5000, clock=None, cache_path=None):
    import modops
    from modops_conflicts import profile_mods
    allowed_refs, now, budget = _allowed_texture_references(), clock or time.monotonic, _budget(ctx, budget_seconds)
    start_time = now()
    deadline = start_time + budget
    if getattr(ctx, "game", None) is None: raise ValueError("game root unavailable for texture QA")
    selected, profile = {str(e["name"]).casefold(): e for e in entries if isinstance(e, dict) and e.get("enabled", True)}, Path(ctx.profile_dir)
    rows = profile_mods(profile)
    if rows:
        order = [selected[n.casefold()]["name"] for n, en in rows if en and n.casefold() in selected]
        seen = {n.casefold() for n in order}
        order.extend(e["name"] for e in entries if isinstance(e, dict) and e.get("enabled", True) and e["name"].casefold() not in seen)
    else: order = [e["name"] for e in sorted(selected.values(), key=lambda x: (-int(x.get("priority", 0)), str(x["name"]).casefold()))]
    if len({n.casefold() for n in order}) != len(order): raise ValueError("duplicate active mesh provider")
    priority, changed, plugins = {n.casefold(): i for i, n in enumerate(order)}, {str(n).casefold() for n in changed_mods}, profile / "plugins.txt"
    if plugins.is_file():
        try: enabled_plugins = {l[1:].strip().casefold() for l in plugins.read_text(encoding="utf-8-sig").splitlines() if l.startswith("*") and l[1:].strip()}
        except (OSError, UnicodeError) as exc: raise ValueError("active plugin list unreadable: " + type(exc).__name__) from exc
    else: enabled_plugins = {str(p).casefold() for e in entries if isinstance(e, dict) and e.get("enabled", True) for p in e.get("plugins", ())}
    if cache_path is None and isinstance(ctx, modops.Context) and not getattr(ctx, "dry", False): cache_path = profile / "modops-textures-cache.json"
    cache_file = Path(cache_path) if cache_path is not None else profile / "modops-textures-cache.json"
    payload = read_json_or(cache_file, {})
    cached = payload["items"] if isinstance(payload, dict) and payload.get("schema") == CACHE_SCHEMA and payload.get("parser_version") == PARSER_VERSION and isinstance(payload.get("items"), dict) else {}
    updated_cache, used_cache_keys, cache_dirty, face_ids = dict(cached), set(), False, {}
    result = {"schema": "modops.textures.v2", "status": "COMPLETE", "limit_seconds": budget, "scanned_meshes": 0, "winner_count": 0, "loser_count": 0, "cache_hits": 0, "cache_misses": 0, "missing_count": 0, "unverified_count": 0, "allowed_count": 0, "purple_count": 0, "degraded_count": 0, "unreachable_count": 0, "mods_not_reached": [], "rows": [], "archive_unverified": [], "detection_limit": "BSShaderTextureSet NiString slots when validated; otherwise validated uint32-length-prefixed DDS strings; no runtime reachability proof"}
    def timeout_result(extra_probs=None):
        result["status"] = "PARTIAL_TIME_LIMIT"
        if extra_probs is not None: result["archive_unverified"] = extra_probs
        result["mods_not_reached"], result["elapsed_seconds"] = list(order), round(now() - start_time, 3)
        return result
    mod_root = Path(ctx.mo2) / "mods"
    sources = [("GAME_DATA", Path(ctx.game) / "Data")] + [(n, mod_root / n) for n in reversed(order)] + [("OVERWRITE", Path(ctx.mo2) / "overwrite")]
    loose, vanilla, winners, source_meshes, archives, uncertain = {}, set(), {}, {}, [], []
    for label, folder in sources:
        if now() >= deadline: return timeout_result()
        items, errs, timed_out = _walk_files(folder, clock=now, deadline=deadline)
        uncertain.extend(errs)
        for rel, file in items:
            if rel.endswith((".bsa", ".ba2")): archives.append((label, file))
            if rel.endswith((".dds", ".nif")):
                loose[rel] = label
                if label == "GAME_DATA": vanilla.add(rel)
            if rel.startswith("meshes/") and rel.endswith(".nif") and label != "GAME_DATA":
                source_meshes.setdefault(rel, []).append(label)
                if rel in winners: result["loser_count"] += 1
                winners[rel] = (label, file)
        if timed_out: return timeout_result()
    result["winner_count"] = len(winners)
    archive_resources, vanilla_archives, archive_problems, archive_owner = set(), set(), [], {}
    arank = lambda nm: 1 << 31 if nm == "GAME_DATA" else priority.get(nm.casefold(), 1 << 30)
    for label, archive in sorted(set(archives), key=lambda i: str(i[1]).casefold()):
        if now() >= deadline: return timeout_result(archive_problems)
        if archive.suffix.casefold() == ".ba2":
            archive_problems.append({"path": str(archive), "reason": "BA2_UNVERIFIED"})
            continue
        if label != "GAME_DATA":
            stem = archive.stem.casefold()
            if not any(stem == Path(p).stem.casefold() or stem.startswith(Path(p).stem.casefold() + " - ") for p in enabled_plugins): continue
        try:
            for member in bsa_inventory(archive):
                if now() >= deadline: return timeout_result(archive_problems)
                rel = member["name"].replace("\\", "/").casefold().lstrip("/")
                if rel.endswith((".dds", ".nif")):
                    archive_resources.add(rel)
                    if rel.endswith(".nif") and (rel not in archive_owner or arank(label) < arank(archive_owner[rel])): archive_owner[rel] = label
                    if label == "GAME_DATA": vanilla_archives.add(rel)
        except (ArchiveUnverified, OSError, ValueError) as exc: archive_problems.append({"path": str(archive), "reason": f"{type(exc).__name__}: {exc}"})
    archive_problems.extend(uncertain)
    result["archive_unverified"] = archive_problems
    def generated_owner(name):
        e = selected.get(name.casefold())
        return e["generated_output"] is True if e is not None and "generated_output" in e else any(p in name.casefold() for p in ("bodyslide output", "outfit studio output", "generated refit", "bodyslide - output", "himbo refit", "refits"))
    ext_tex_folders = {r.rsplit("/", 1)[0] for r, nm in loose.items() if r.endswith(".dds") and not generated_owner(nm)} | {r.rsplit("/", 1)[0] for r in archive_resources if r.endswith(".dds")}
    ordered = sorted(winners.items(), key=lambda it: (0 if it[1][0].casefold() in changed else 1, -1 if it[1][0] == "OVERWRITE" else priority.get(it[1][0].casefold(), 1 << 30), it[0]))
    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            st = file.stat()
            if st.st_size > MAX_NIF_SIZE: return mesh, owner, None, None, ValueError("NIF_EXCEEDS_32_MIB")
            ckey = json.dumps([PARSER_VERSION, mesh, owner.casefold(), st.st_size, st.st_mtime_ns], separators=(",", ":"))
            val = cached.get(ckey)
            if isinstance(val, list) and all(isinstance(r, dict) and isinstance(r.get("path"), str) and r.get("method") in ("NISTRING", "LENGTH_PREFIXED") for r in val):
                return mesh, owner, ckey, (val, True), None
            return mesh, owner, ckey, (texture_slots(file.read_bytes()), False), None
        except (OSError, ValueError) as exc: return mesh, owner, None, None, exc
    def _iter_scanned():
        if clock is None and len(ordered) > 64:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, (os.cpu_count() or 4) * 2)) as pool:
                for start in range(0, len(ordered), 512):
                    if now() >= deadline:
                        yield ("_TIMEOUT_", start)
                        return
                    yield from pool.map(_scan_nif, ordered[start:start + 512])
        else:
            for item in ordered:
                if now() >= deadline:
                    yield ("_TIMEOUT_", None)
                    return
                yield _scan_nif(item)
    entry_names = {e["name"] for e in entries if isinstance(e, dict)}
    for idx, entry in enumerate(_iter_scanned()):
        if entry[0] == "_TIMEOUT_":
            tidx = entry[1] if entry[1] is not None else idx
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["mods_not_reached"] = sorted({nm for _, (nm, _) in ordered[tidx:] if nm != "OVERWRITE"})
            break
        mesh, owner, ckey, payload_item, exc = entry
        result["scanned_meshes"] += 1
        if progress_every and result["scanned_meshes"] % progress_every == 0:
            try: print(f"[textures] scanned {result['scanned_meshes']} winning meshes", flush=True)
            except OSError: pass
        is_van, ochain = mesh in vanilla or mesh in vanilla_archives, source_meshes.get(mesh, ())
        upstream_loose = len(ochain) > 1
        upstream = (ochain[-2] if upstream_loose else archive_owner.get(mesh)) if "pgpatcher" in owner.casefold() else None
        def add_row(status, sev, textures, count_key, **extra):
            result["rows"].append({"status": status, "severity": sev, "mesh": mesh, "mod": owner, "source_mod": upstream, "textures": textures, "vanilla_mesh": mesh if is_van else None, **extra})
            result[count_key] += 1
        if exc is not None:
            add_row("UNVERIFIED", "UNVERIFIED", [], "unverified_count", reason=f"{type(exc).__name__}: {exc}")
            continue
        details, is_hit = payload_item
        used_cache_keys.add(ckey)
        if is_hit: result["cache_hits"] += 1
        else:
            result["cache_misses"] += 1
            updated_cache[ckey], cache_dirty = details, True
        missing = []
        for item in [i for i in details if i["path"] not in loose and i["path"] not in archive_resources]:
            reason = next((allowed_refs[(who.casefold(), mesh.casefold(), item["path"].casefold())] for who in (owner, upstream) if who and (who.casefold(), mesh.casefold(), item["path"].casefold()) in allowed_refs and (who == owner or not upstream_loose or _source_has(mod_root / who, mesh, item["path"]))), None)
            if reason is None: missing.append(item)
            else: add_row("ALLOWED", "ALLOWED", [item["path"]], "allowed_count", reason=reason)
        if not missing: continue
        if archive_problems:
            add_row("UNVERIFIED", "UNVERIFIED", sorted({i["path"] for i in missing}), "unverified_count", reason="ARCHIVE_OR_PATH_UNVERIFIED")
            continue
        unreach = _unreachable(mesh, enabled_plugins) or _facegen_not_loaded(mesh, mod_root / owner, face_ids)
        if not unreach and generated_owner(owner):
            if not (is_van or mesh in archive_resources or any(s.casefold() != owner.casefold() and not generated_owner(s) for s in ochain)) and not any(i["path"].rsplit("/", 1)[0] in ext_tex_folders for i in missing):
                unreach = "GENERATED_REFIT_ORPHAN"
        diffuse = any(i["slot"] == 0 if i["slot"] is not None else _is_diffuse(i["path"]) for i in missing)
        sev = "UNREACHABLE" if unreach else "PURPLE" if diffuse else "DEGRADED"
        extra = {"texture_details": missing, "method": "NISTRING" if any(i["method"] == "NISTRING" for i in missing) else "LENGTH_PREFIXED"}
        if unreach: extra["unreachable_reason"] = unreach
        if any(i.get("absolute") for i in missing): extra["note"] = "PATH_ABSOLUTE: author path normalized to Data/textures tail"
        if sev == "PURPLE" and is_van and owner in entry_names: extra["suggestion"] = "exclude_files: " + mesh
        src = selected.get(owner.casefold())
        if src and mesh.casefold() in {str(p).casefold() for p in src.get("exclude_files", ())}:
            extra["note"] = (extra.get("note", "") + "; " if extra.get("note") else "") + "catalogue exclusion awaits a verified reinstall"
        add_row("UNREACHABLE" if unreach else "MISSING_TEXTURE", sev, sorted({i["path"] for i in missing}), "missing_count", **extra)
        result[{"PURPLE": "purple_count", "DEGRADED": "degraded_count", "UNREACHABLE": "unreachable_count"}[sev]] += 1
    result["rows"].sort(key=lambda r: (SEVERITY_ORDER.get(r["severity"], 99), r["mod"].casefold(), r["mesh"]))
    if cache_path is not None:
        items = updated_cache if result["status"] != "COMPLETE" else {k: updated_cache[k] for k in used_cache_keys}
        if cache_dirty or len(items) != len(cached):
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                modops.write_json(cache_file, {"schema": CACHE_SCHEMA, "parser_version": PARSER_VERSION, "items": items})
                result["cache_status"] = "UPDATED"
            except (OSError, ValueError, TypeError) as exc: result["cache_status"], result["cache_error"] = "WRITE_UNVERIFIED", f"{type(exc).__name__}: {exc}"
        else: result["cache_status"] = "UNCHANGED"
    else: result["cache_status"] = "READ_ONLY"
    result["elapsed_seconds"] = round(now() - start_time, 3)
    return result
def summary(report):
    return "[textures] purple {purple_count}, degraded {degraded_count}, unreachable {unreachable_count} (report modops-textures.json); {status}; scanned {scanned_meshes} winners".format(**report)
def purple_gate(report):
    rows = report.get("rows") if isinstance(report, dict) else None
    if (not isinstance(rows, list) or not isinstance(report, dict) or report.get("status") != "COMPLETE" or report.get("archive_unverified") or any(isinstance(r, dict) and r.get("reason") == "ARCHIVE_OR_PATH_UNVERIFIED" for r in rows)):
        return {"status": "UNVERIFIED", "purple_outside_allowlist": None, "pgpatcher_purple": None, "mods": {}}
    mods = {}
    for r in rows:
        if isinstance(r, dict) and r.get("severity") == "PURPLE": mods[str(r.get("mod", ""))] = mods.get(str(r.get("mod", "")), 0) + 1
    total = sum(mods.values())
    return {"status": "PASS" if total == 0 else "FAIL", "purple_outside_allowlist": total, "pgpatcher_purple": sum(n for m, n in mods.items() if "pgpatcher" in m.casefold()), "mods": dict(sorted(mods.items()))}
def gate_line(gate):
    if gate["status"] == "UNVERIFIED": return "[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)"
    if gate["status"] == "PASS": return "[textures] GATE purple outside allowlist 0 PASS"
    top = ", ".join(f"{m} {n}" for m, n in sorted(gate["mods"].items(), key=lambda kv: (-kv[1], kv[0]))[:5])
    return f"[textures] GATE purple outside allowlist {gate['purple_outside_allowlist']} FAIL (PGPatcher Output {gate['pgpatcher_purple']}; top: {top}); review before sign-off"
def pgpatcher_purple_signature(profile_dir):
    report = read_json_or(Path(profile_dir) / "modops-textures.json", None)
    rows = report.get("rows") if isinstance(report, dict) else None
    if not isinstance(rows, list) or report.get("status") != "COMPLETE": return None
    meshes = sorted(str(r.get("mesh", "")).casefold() for r in rows if isinstance(r, dict) and r.get("severity") == "PURPLE" and "pgpatcher" in str(r.get("mod", "")).casefold())
    return sha256_bytes("\n".join(meshes + [PGPATCHER_RERUN_TOKEN]).encode("utf-8")) if meshes else None
