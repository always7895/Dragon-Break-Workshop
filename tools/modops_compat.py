"""Read-only runtime-fit evidence, with narrowly evidence-backed quarantine."""
from __future__ import annotations
import configparser, json, math, os, re, stat, struct
from collections import Counter, defaultdict
from pathlib import Path, PureWindowsPath
from modops_conflicts import PLUGIN_EXTS, profile_mods, read_tes4
def _modops(): return __import__("modops")
def _runtime(ctx, unreadable):
    try: observed = _modops().file_version(ctx.game / "SkyrimSE.exe") if ctx.game else "unknown"
    except OSError as exc: observed, _ = "unknown", _unreadable(unreadable, "<profile evidence>", ctx.game or ctx.profile_dir, exc)
    parts = tuple(int(x) for x in observed.split(".")) if re.fullmatch(r"\d+(?:\.\d+){2,3}", observed) else ()
    return observed, (parts + (0,) * (4 - len(parts))) if parts else None
def _packed(runtime): return (runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | runtime[3]
def _unreadable(errors, mod, path, exc, scope="file"):
    art = {"kind": "filesystem", "mod": mod, "name": Path(path).name, "path": str(path), "status": "UNREADABLE", "effective": True, "scope": scope, "error": f"{type(exc).__name__}: {exc}", "reason": f"{path}: {type(exc).__name__}: {exc}"}
    if not any(e["mod"] == mod and e["path"] == str(path) for e in errors): errors.append(art)
    return art
def _text(path, errors, mod="<profile evidence>"):
    try:
        path.stat()
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except FileNotFoundError: return ""
    except OSError as exc: return ("", _unreadable(errors, mod, path, exc))[0]
def _profile(ctx, errors): return [(l[1:].strip(), l[0] == "+") for l in _text(ctx.profile_dir / "modlist.txt", errors).splitlines() if l[:1] in ("+", "-") and l[1:].strip()]
def _directory_files(folder, mod, scope, inventory, suffixes):
    try:
        if not stat.S_ISDIR(folder.stat().st_mode): return []
        inventory["folders"].add(folder)
        with os.scandir(folder) as scan: paths = sorted(Path(e.path) for e in scan if Path(e.name).suffix.casefold() in suffixes)
    except FileNotFoundError: return []
    except OSError as exc:
        _unreadable(inventory["unreadable"], mod, folder, exc, scope)
        return None
    files = []
    for path in paths:
        try:
            if stat.S_ISREG(path.stat().st_mode): files.append(path)
        except OSError as exc: _unreadable(inventory["unreadable"], mod, path, exc, scope + "_file")
    return files
def _inventory(ctx):
    errors = []
    profile = _profile(ctx, errors)
    providers = [("<overwrite>", ctx.mo2 / "overwrite")] + [(n, ctx.mo2 / "mods" / n) for n, on in profile if on] + ([("<game Data>", ctx.game / "Data")] if ctx.game else [])
    res = {"skse": defaultdict(list), "plugins": {}, "mod_plugins": defaultdict(list), "unreadable": errors, "folders": set(), "profile": profile, "installed": {}, "priority": {m: i for i, (m, _) in enumerate(providers)}}
    for mod, folder in providers:
        if (files := _directory_files(folder, mod, "provider", res, set(PLUGIN_EXTS))) is None: continue
        for p in files:
            res["mod_plugins"][mod.casefold()].append(p)
            res["plugins"].setdefault(p.name.casefold(), {"name": p.name, "path": p, "provider": mod})
        for p in _directory_files(folder / "SKSE" / "Plugins", mod, "skse", res, {".dll", ".bin"}) or []: res["skse"][p.name.casefold()].append((mod, p))
        if not mod.startswith("<"): res["installed"][mod.casefold()] = _installed_versions(folder, errors)
    return res
def _winner_unknown(inventory, mod, name, skse=False):
    rank, scopes, fscopes = inventory["priority"][mod], ({"provider", "skse"} if skse else {"provider"}), ({"skse_file"} if skse else {"provider_file"})
    return any(inventory["priority"].get(e["mod"], -1) < rank and (e["scope"] in scopes or (e["scope"] in fscopes and e["name"].casefold() == name.casefold())) for e in inventory["unreadable"])
def _read_log(ctx, runtime, unreadable):
    path, res = ctx.ini / "SKSE" / "skse64.log", {"path": str(ctx.ini / "SKSE" / "skse64.log"), "mtime": None, "runtime_matches": False, "events": []}
    try: text, res["mtime"] = path.read_text(encoding="utf-8-sig", errors="replace"), path.stat().st_mtime
    except FileNotFoundError: return res
    except OSError as exc: return {**res, **_unreadable(unreadable, "<profile evidence>", path, exc)}
    if (launches := list(re.finditer(r"(?im)^SKSE64 runtime: initialize.*$", text))): text = text[launches[-1].start():]
    first, current = (text.splitlines()[0] if text else ""), None
    packed, dotted = re.search(r"version\s*=\s*[\d.]+\s+([0-9a-fA-F]{8})\b", first), re.search(r"(?im)^\s*(?:runtime|game(?: runtime)?|skyrim(?: runtime)?)(?: version)?\s*[:=]\s*(\d+\.\d+\.\d+(?:\.\d+)?)", text)
    res["runtime_line"] = first if packed else (dotted.group(0) if dotted else "")
    res["runtime_matches"] = bool(runtime and ((packed and int(packed.group(1), 16) == _packed(runtime)) or (not packed and dotted and tuple(int(x) for x in dotted.group(1).split(".")) + (0,) * (4 - len(dotted.group(1).split("."))) == runtime)))
    for line in text.splitlines():
        if (chk := re.search(r"(?i)\bchecking plugin\s+(.+?\.dll)\b", line)): current = chk.group(1).strip('" ')
        plug = re.search(r"(?i)\bplugin\s+[\"']?(.+?\.dll)\b", line)
        named, loaded = (plug.group(1).strip('" ') if plug else None), ("loaded correctly" in line.casefold())
        rejected = bool(re.search(r"(?i)disabled|incompatible|could(?:n't| not) load|failed to load|not a valid plugin|must be recompiled for new address library|no version data|LE plugin cannot be used with SE|does not appear to be an SKSE plugin|crashed during (?:post)?load", line))
        if (loaded or rejected) and (named or current): res["events"].append({"plugin_path": named or current, "status": "LOADED" if loaded else "REJECTED", "line": line.strip()})
        if not chk: current = None
    return res
def _log_path_matches(ctx, logged, dll):
    norm, base = logged.replace("\\", "/").strip('"').casefold(), PureWindowsPath(logged).name.casefold()
    if base != dll.name.casefold(): return False
    if "/" not in norm: return True
    cands = {str(dll).replace("\\", "/").casefold(), f"skse/plugins/{base}", f"data/skse/plugins/{base}"}
    if ctx.game: cands.add(str(ctx.game / "Data" / "SKSE" / "Plugins" / dll.name).replace("\\", "/").casefold())
    return norm in cands
def dll_file_version(path):
    try:
        if path.stat().st_size > 128 * 1024 * 1024 or (data := path.read_bytes())[:2] != b"MZ": return ""
        pe = struct.unpack_from("<I", data, 0x3c)[0]
        if data[pe:pe + 4] != b"PE\0\0": return ""
        count, opt_size, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0], pe + 24
        d_off = {0x20b: 112, 0x10b: 96}.get(struct.unpack_from("<H", data, opt)[0], 0)
        if not d_off or opt_size < d_off + 24 or not (rrva := struct.unpack_from("<II", data, opt + d_off + 16)[0]) or not (rsz := struct.unpack_from("<II", data, opt + d_off + 20)[0]): return ""
        from modops_stability import _rva_location
        base = (locate := lambda rva: _rva_location(data, rva, [(v, e, r, rs) for e, v, rs, r in (struct.unpack_from("<IIII", data, opt + opt_size + i * 40 + 8) for i in range(count))], struct.unpack_from("<I", data, opt + 60)[0]))(rrva)
        def entries(rel):
            if rel + 16 > rsz: raise ValueError("resource directory out of bounds")
            named, ids = struct.unpack_from("<HH", data, base + rel + 12)
            if rel + 16 + (named + ids) * 8 > rsz: raise ValueError("resource entries out of bounds")
            return [struct.unpack_from("<II", data, base + rel + 16 + i * 8) for i in range(named + ids)]
        for root in [t for i, t in entries(0) if i == 16 and t & 0x80000000]:
            for _, nt in entries(root & 0x7fffffff):
                for _, leaf in (entries(nt & 0x7fffffff) if nt & 0x80000000 else ()):
                    if leaf & 0x80000000 or leaf + 16 > rsz: continue
                    rva, sz = struct.unpack_from("<II", data, base + leaf)
                    blk, key = data[locate(rva):locate(rva) + sz], "VS_VERSION_INFO\0".encode("utf-16-le")
                    if len(blk) < 6 + len(key) or blk[6:6 + len(key)] != key: continue
                    length, vsz, kind = struct.unpack_from("<HHH", blk)
                    val = (6 + len(key) + 3) & ~3
                    if kind == 0 and vsz >= 52 and length <= len(blk) and val + 52 <= length and (hdr := struct.unpack_from("<IIII", blk, val))[0] == 0xfeef04bd:
                        return f"{hdr[2] >> 16}.{hdr[2] & 65535}.{hdr[3] >> 16}.{hdr[3] & 65535}"
    except PermissionError: raise
    except (OSError, ValueError, struct.error): pass
    return ""
def _freshness_reference(ctx, mod, dll):
    obs = dll.stat()
    if mod in ("<overwrite>", "<game Data>"): return max(obs.st_mtime, obs.st_ctime, getattr(obs, "st_birthtime", 0))
    try: return max(obs.st_mtime, (ctx.mo2 / "mods" / mod / ".modops-install.json").stat().st_mtime)
    except FileNotFoundError: return obs.st_mtime
def inspect_dlls(ctx, *, parser=None, inventory=None):
    from modops_stability import parse_skse_version
    inventory = _inventory(ctx) if inventory is None else inventory
    unreadable, (observed, runtime) = inventory["unreadable"], _runtime(ctx, inventory["unreadable"])
    log, records, duplicates = _read_log(ctx, runtime, unreadable), [], []
    for key, providers in inventory["skse"].items():
        if not key.endswith(".dll"): continue
        uncertain = _winner_unknown(inventory, providers[0][0], key, skse=True)
        if len(providers) > 1: duplicates.append({"dll": providers[0][1].name, "providers": [m for m, _ in providers], "winner": None if uncertain else providers[0][0]})
        for index, (mod, dll) in enumerate(providers):
            evidence, file_version, effective = None, "", index == 0 and not uncertain
            try:
                ref, file_version = _freshness_reference(ctx, mod, dll), dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status, reason = header.get("status", "HEADER_OK" if header.get("compatible") else "UNKNOWN"), header.get("reason", "") or header.get("status", "")
                if header.get("status") == "UNREADABLE": _unreadable(unreadable, mod, dll, PermissionError(reason), "skse_file")
                if status != "UNREADABLE" and effective and log["runtime_matches"] and log["mtime"] > ref and (matching := [e for e in log["events"] if _log_path_matches(ctx, e["plugin_path"], dll)]):
                    no_ver = lambda e: bool(re.search(r"(?i)\bno version data\b", e["line"]))
                    decisive = [e for e in matching if not no_ver(e)]
                    if header.get("skse_exports_absent") and all(map(no_ver, matching)): evidence, status, reason = matching[-1], "NON_PLUGIN", matching[-1]["line"]
                    else:
                        evidence = decisive[-1] if header.get("skse_exports_absent") and decisive else matching[-1]
                        status, reason = evidence["status"], evidence["line"]
                if status != "UNREADABLE" and uncertain: status, reason = "UNKNOWN", "higher-priority provider unreadable; winning DLL unverified"
            except PermissionError as exc:
                err = _unreadable(unreadable, mod, dll, exc, "skse_file")
                status, reason, header = "UNREADABLE", err["reason"], {"status": "UNREADABLE", "compatible": None, "reason": err["reason"]}
            except (OSError, ValueError, struct.error) as exc: status, reason, header = "UNKNOWN", str(exc), {"status": "UNKNOWN", "compatible": None, "reason": str(exc)}
            records.append({"kind": "skse_dll", "dll": dll.name, "mod": mod, "path": str(dll), "source": str(dll), "name": header.get("name", dll.stem), "status": status, "effective": effective, "winner": None if uncertain else providers[0][0], "reason": reason, "header": header, "log_evidence": evidence, "compatible": status in ("LOADED", "HEADER_OK"), "file_version": file_version})
    return {"runtime": observed, "dlls": records, "duplicates": duplicates, "log": log, "unreadable": unreadable, "unreadable_mods": sorted({e["mod"] for e in unreadable if not e["mod"].startswith("<")})}
def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    names, enabled = {n.casefold() for n in mods}, [n for n, on in profile_mods(ctx.profile_dir) if on]
    if not (selected := [n for n in enabled if n.casefold() in names]): return None
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, [n for n in enabled if n not in selected])
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)
def _plugin_header(path):
    with path.open("rb") as s:
        top = s.read(24)
        tes4 = read_tes4(s, path.stat().st_size)
    fv = tes4["version"]
    return {"flags": tes4["flags"], "masters": tes4["masters"], "form_version": round(fv, 4) if fv is not None and math.isfinite(fv) else None, "record_form_version": struct.unpack_from("<H", top, 20)[0]}
def _plugin_artifact(path, active, order, visible, runtime, unresolved_providers=False):
    from modops_stability import scan_formids
    key, row = path.name.casefold(), {"kind": "plugin", "name": path.name, "path": str(path), "active": path.name.casefold() in active, "effective": True, "status": "UNKNOWN", "missing_masters": [], "late_masters": []}
    try:
        path.stat()
        row.update(info := _plugin_header(path))
        if not row["active"]: return {**row, "status": "INACTIVE", "reason": "plugin not active in plugins.txt"}
        missing = [m for m in info["masters"] if m.casefold() not in active or (m.casefold() not in visible and not unresolved_providers)]
        unverified = [m for m in info["masters"] if m.casefold() in active and m.casefold() not in visible and unresolved_providers]
        late = [m for m in info["masters"] if m not in missing and m not in unverified and order.get(m.casefold(), len(order)) >= order.get(key, -1)]
        row.update(missing_masters=missing, late_masters=late, unverified_masters=unverified)
        problems = ([] if not missing else ["missing active masters: " + ", ".join(missing)]) + ([] if not late else ["masters must load earlier: " + ", ".join(late)]) + ([] if key in order else ["active plugin absent from loadorder.txt"])
        ver = info["form_version"]
        known_ver = ver is not None and runtime is not None
        if known_ver and (ver <= 0 or ver > (1.71 if runtime >= (1, 6, 1130, 0) else 1.70)): problems.append(f"TES4 HEDR {ver} unsupported by installed runtime")
        row["light"] = light = path.suffix.casefold() == ".esl" or bool(info["flags"] & 0x200)
        if light:
            sc, lower = scan_formids(path), (0 if runtime and runtime >= (1, 6, 1130, 0) and ver is not None and ver >= 1.71 else 0x800)
            row["esl_new_records"], row["esl_min_formid"] = sc["new_records"], lower
            if sc["new_records"] > 0x1000 - lower or any(not lower <= n <= 0xfff for n in sc["new_ids"]): problems.append("ESL new FormIDs exceed runtime/header light-plugin limits")
        row["status"] = "PLUGIN_BAD" if problems else "PLUGIN_OK" if known_ver else "UNKNOWN"
        row["reason"] = "; ".join(problems) if problems else "masters/order and TES4/ESL checked" if known_ver else "TES4 HEDR/runtime unavailable"
        if unverified and not problems: row.update(status="UNKNOWN", reason="master provider unreadable: " + ", ".join(unverified))
    except PermissionError as exc: row.update(status="UNREADABLE", error=f"{type(exc).__name__}: {exc}", reason=str(exc))
    except (OSError, ValueError, struct.error) as exc:
        row.update(status="PLUGIN_BAD", reason="missing active masters: " + ", ".join(row["missing_masters"]) + "; " + str(exc)) if row["missing_masters"] else row.update(reason=str(exc))
    return row
def _installed_versions(folder, unreadable):
    res = []
    if (text := _text(receipt := folder / ".modops-install.json", unreadable, folder.name)):
        try:
            if isinstance(rec := json.loads(text), dict) and rec.get("version"): res.append({"source": "install_receipt", "version": str(rec["version"]), "path": str(receipt)})
        except ValueError: pass
    if (text := _text(meta := folder / "meta.ini", unreadable, folder.name)):
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read_string(text)
            if (val := cp.get("General", "version", fallback="").strip()): res.append({"source": "meta.ini", "version": val, "path": str(meta)})
        except (ValueError, configparser.Error): pass
    return res
def _normalized_version(value):
    if (m := re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(value).strip().casefold())):
        parts = [int(n) for n in m.group(1).split(".")]
        while len(parts) > 1 and parts[-1] == 0: parts.pop()
        return tuple(parts)
    return str(value).strip().casefold()
def _drift(row):
    vals = [("catalogue.version", row["catalogue_version"]), ("catalogue.file_version", row["catalogue_file_version"]), *((v["source"], v["version"]) for v in row["installed_versions"]), *((a["dll"] + ".VS_FIXEDFILEINFO", a["file_version"]) for a in row["artifacts"] if a["kind"] == "skse_dll" and a["file_version"])]
    present = [(s, str(v)) for s, v in vals if v]
    return [] if len({_normalized_version(v) for _, v in present}) <= 1 else [{"source": s, "version": v} for s, v in present]
def _implicit_masters(ctx, inventory):
    names = list(_modops().BASE_MASTERS)
    if not ctx.game: return names
    data_names = {p.name.casefold() for p in inventory["mod_plugins"]["<game data>"]}
    for line in _text(ctx.game / "Skyrim.ccc", inventory["unreadable"]).splitlines():
        if not (name := line.strip()) or name.startswith(("#", ";")): continue
        if name.casefold() in data_names: names.append(name)
        else:
            for e in tuple(inventory["unreadable"]):
                if e["mod"] == "<game Data>" and (e["scope"] == "provider" or (e["scope"] == "provider_file" and e["name"].casefold() == name.casefold())):
                    _unreadable(inventory["unreadable"], "<profile evidence>", Path(e["path"]), PermissionError(e["error"]))
    return list(dict.fromkeys(n.casefold() for n in names))
def _fixed_file_version(value): return tuple(int(p) for p in value.split(".")) if isinstance(value, str) and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", value) else None
def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    inventory = _inventory(ctx)
    unreadable = inventory["unreadable"]
    if entries is None:
        text = _text(ctx.catalogue, unreadable)
        entries = [e for e in (json.loads(text) if text else {"entries": []})["entries"] if e.get("enabled", True)]
    selected, profile = {e["name"].casefold(): e for e in entries if e.get("enabled", True)}, inventory["profile"]
    enabled, priority = [n for n, on in profile if on], {n.casefold(): i for i, (n, _) in enumerate(profile)}
    enabled_keys = {n.casefold() for n in enabled}
    for name in enabled: selected.setdefault(name.casefold(), {"name": name, "kind": "uncatalogued"})
    dll_report, intentional_overrides, unexpected_duplicates = inspect_dlls(ctx, inventory=inventory), [], []
    for dup in dll_report["duplicates"]:
        wentry = selected.get(winner.casefold()) if isinstance(winner := dup.get("winner"), str) else None
        deps = wentry.get("dependencies", []) if wentry else []
        allowed, losers = ({n.casefold() for n in deps if isinstance(n, str)} if isinstance(deps, list) else set()), [n for n in dup["providers"] if n != winner]
        rows = [a for a in dll_report["dlls"] if a["dll"].casefold() == dup["dll"].casefold()]
        loaded = next((i for i in rows if i["mod"] == winner and i["effective"] and i["status"] == "LOADED"), None)
        wver, lvers = (_fixed_file_version(loaded.get("file_version")) if loaded else None), [_fixed_file_version(i.get("file_version")) for i in rows if i["mod"] in losers]
        if wentry and losers and all(n.casefold() in allowed for n in losers) and wver is not None and len(lvers) == len(losers) and all(v is not None and wver >= v for v in lvers):
            intentional_overrides.append({**dup, "reason": "declared update overrides base dependency", "winner_file_version": loaded["file_version"]})
        else: unexpected_duplicates.append(dup)
    dll_report["duplicates"], (observed, runtime), by_mod = unexpected_duplicates, _runtime(ctx, unreadable), defaultdict(list)
    for a in dll_report["dlls"]: by_mod[a["mod"].casefold()].append(a)
    visible, implicit = inventory["plugins"], _implicit_masters(ctx, inventory)
    active_names = implicit + [l[1:].strip() for l in _text(ctx.profile_dir / "plugins.txt", unreadable).splitlines() if l.startswith("*") and l[1:].strip()]
    active, order_text = {n.casefold() for n in active_names}, _text(ctx.profile_dir / "loadorder.txt", unreadable)
    ordered, imp_keys = ([l.strip() for l in order_text.splitlines() if l.strip() and not l.startswith("#")] if order_text else active_names), {n.casefold() for n in implicit}
    order, unresolved = {n.casefold(): i for i, n in enumerate(implicit + [n for n in ordered if n.casefold() not in imp_keys])}, any(e["scope"] in ("provider", "provider_file") for e in unreadable)
    for key, item in visible.items():
        art = _plugin_artifact(item["path"], active, order, visible, runtime, unresolved)
        if art["status"] == "UNREADABLE": _unreadable(unreadable, item["provider"], item["path"], PermissionError(art["reason"]), "provider_file")
        elif _winner_unknown(inventory, item["provider"], key): art.update(effective=False, status="UNKNOWN", reason="higher-priority provider unreadable; winning plugin unverified")
        by_mod[item["provider"].casefold()].append(art)
    skse_files, addr_name = inventory["skse"], ("versionlib-" + "-".join(str(n) for n in runtime) + ".bin" if runtime else "")
    addr_win = skse_files.get(addr_name, [])
    addr_unc = _winner_unknown(inventory, addr_win[0][0], addr_name, skse=True) if addr_win else any(e["scope"] in ("provider", "skse", "skse_file") for e in unreadable)
    address = {"kind": "address_library", "name": addr_name or "unknown runtime", "status": "UNKNOWN" if addr_unc or not runtime else "PRESENT" if addr_win else "MISSING", "path": str(addr_win[0][1]) if addr_win else None, "winner": addr_win[0][0] if addr_win and not addr_unc else None, "reason": "provider unreadable; runtime database unverified" if addr_unc else "winning runtime database present" if addr_win else "runtime database not found"}
    installed = {}
    for key, entry in selected.items():
        installed[key] = inventory["installed"].get(key, []) if key in enabled_keys else _installed_versions(ctx.mo2 / "mods" / entry["name"], unreadable)
        for p in inventory["mod_plugins"][key]:
            if (winner := visible.get(p.name.casefold())) and winner["path"] != p:
                by_mod[key].append({"kind": "plugin", "name": p.name, "path": str(p), "status": "SHADOWED", "active": False, "effective": False, "winner": winner["provider"], "reason": "higher-priority provider wins"})
        if key in enabled_keys:
            for name in entry.get("plugins", []):
                if name.casefold() in active and name.casefold() not in visible: by_mod[key].append({"kind": "plugin", "name": name, "status": "UNKNOWN", "active": True, "effective": True, "reason": "active plugin file unavailable"})
            if any(any(m.casefold() == key for m, _ in provs) for n, provs in skse_files.items() if n.startswith("versionlib-") and n.endswith(".bin")) or "address library" in key or any(a["kind"] == "skse_dll" and a["effective"] and a["header"].get("address_library_independent") for a in by_mod[key]):
                by_mod[key].append(dict(address))
    for error in unreadable: by_mod[error["mod"].casefold()].append(error)
    shared_errors, mods = by_mod["<profile evidence>"], []
    for key, entry in selected.items():
        folder, artifacts = ctx.mo2 / "mods" / entry["name"], by_mod[key] + shared_errors
        denied = [a for a in artifacts if a["status"] == "UNREADABLE"]
        bad = [a for a in artifacts if a.get("effective", True) and a.get("active", True) and a["status"] in ("REJECTED", "HEADER_BAD", "PLUGIN_BAD", "MISSING")]
        uncertain = [a for a in artifacts if a["status"] == "UNKNOWN" or (a.get("effective", True) and a["status"] not in ("LOADED", "PLUGIN_OK", "PRESENT"))]
        verdict, reason = (("UNVERIFIED_UNREADABLE", "; ".join(dict.fromkeys(a["reason"] for a in denied))) if denied else
                           ("DOES_NOT_FIT", "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['reason']}" for a in bad)) if bad else
                           ("FITS_UNVERIFIED", "not enabled/installed in this profile") if (key not in enabled_keys or folder not in inventory["folders"]) else
                           ("FITS_UNVERIFIED", "data/assets only; no runtime-fit evidence") if not artifacts else
                           ("FITS_UNVERIFIED", "; ".join(sorted({a["status"] for a in uncertain})) or "all artifacts shadowed") if (uncertain or not any(a.get("effective", True) for a in artifacts)) else
                           ("FITS", "winning artifacts checked; all SKSE DLLs have current matching-runtime load evidence"))
        row = {"name": entry["name"], "source_kind": entry.get("kind", "unknown"), "catalogue_version": entry.get("version", ""), "catalogue_file_version": entry.get("file_version", ""), "installed_versions": installed[key], "artifacts": artifacts, "priority": priority.get(key), "enabled": key in enabled_keys, "verdict": verdict, "reason": reason}
        mods.append({**row, "version_drift": _drift(row)})
    mods.sort(key=lambda r: (r["priority"] is None, r["priority"] if r["priority"] is not None else 0, r["name"].casefold()))
    counts = {s: sum(r["verdict"] == s for r in mods) for s in ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")}
    eligible = [r["name"] for r in mods if r["enabled"] and r["verdict"] == "DOES_NOT_FIT" and any(a.get("effective", True) and a.get("active", True) and (a["status"] == "REJECTED" or a.get("missing_masters")) for a in r["artifacts"])]
    launch_blockers = [{"mod": r["name"], "plugin": a.get("name", ""), "reason": a.get("reason", "PLUGIN_BAD")} for r in mods if r["enabled"] for a in r["artifacts"] if a["status"] == "PLUGIN_BAD" and a.get("effective", True) and a.get("active", True)]
    for row in mods:
        if not row["enabled"]: continue
        marked = {str(n).replace("\\", "/").rsplit("/", 1)[-1].casefold() for n in selected[row["name"].casefold()].get("runtime_incompatible_dlls", []) if isinstance(n, str)}
        for a in row["artifacts"]:
            if a.get("kind") == "skse_dll" and a.get("effective") and (a["dll"].casefold() in marked or a["status"] == "LEGACY_QUERY"):
                launch_blockers.append({"mod": row["name"], "plugin": a["dll"], "reason": "catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)" if a["dll"].casefold() in marked else "RUNTIME_INCOMPATIBLE_DLL: " + a["reason"]})
    result = {"schema": "modops.compat.v1", "runtime": observed, "profile": ctx.profile, "mods": mods, "counts": counts, "duplicates": dll_report["duplicates"], "intentional_dll_overrides": intentional_overrides, "launch_blockers": launch_blockers, "dll_status_counts": dict(Counter(a["status"] for a in dll_report["dlls"] if a["effective"])), "log": dll_report["log"], "address_library": address, "unreadable": unreadable, "unreadable_count": len(unreadable), "would_disable": eligible, "disabled": [], "snapshot": None, "external_artifacts": [a for k in ("<overwrite>", "<game data>", "<profile evidence>") for a in by_mod[k]]}
    if payload is not None: result["payload"] = payload
    if fix and eligible: result["snapshot"], result["disabled"] = disable_mods(ctx, eligible, snapshot_fn=snapshot_fn), eligible
    if write_reports:
        for name in ("modops-compat.json", "modops-compat.md"):
            try: _modops().write_json(ctx.profile_dir / name, result) if name.endswith(".json") else _modops().write_text(ctx.profile_dir / name, _markdown(result))
            except PermissionError as exc:
                result.setdefault("report_write_errors", []).append(str(exc))
                print(f"[compat] UNREADABLE report destination {name}: {exc}")
    return result
def summary(report):
    c = report["counts"]
    line = f"[compat] runtime {report['runtime']}: " + ", ".join(f"{k}={c[k]}" for k in ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")) + f"; UNREADABLE paths={report['unreadable_count']}; duplicate DLLs={len(report['duplicates'])}; version drift={sum(bool(m['version_drift']) for m in report['mods'])}"
    return line + (f"\n[compat] intentional_dll_overrides: " + "; ".join(f"{i['dll']}: {i['winner']} overrides " + ", ".join(n for n in i["providers"] if n != i["winner"]) for i in overrides) if (overrides := report.get("intentional_dll_overrides", [])) else "")
def _markdown(report):
    cell = lambda v: str(v if v is not None else "-").replace("|", "\\|").replace("\n", " ")
    lines = [f"# Compatibility: {report['profile']}", "", summary(report), "", "Highest MO2 priority first. FITS is artifact evidence, not a gameplay or save-safety approval.", "Version drift is advisory: package and DLL versions may intentionally differ.", "", "| Priority | Mod | Source | Catalogue / file version | Installed evidence | Artifacts | Verdict / reason |", "|---|---|---|---|---|---|---|"]
    for row in report["mods"]:
        inst = "; ".join(v["source"] + "=" + v["version"] for v in row["installed_versions"]) or "unknown"
        arts = "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['status']}" + (" (shadowed)" if not a.get("effective", True) else "") + (f" [file {a['file_version']}]" if a.get("file_version") else "") for a in row["artifacts"])
        vals = (row["priority"], row["name"], row["source_kind"], f"{row['catalogue_version']} / {row['catalogue_file_version']}", inst, arts, row["verdict"] + ": " + row["reason"] + ("; VERSION_DRIFT" if row["version_drift"] else ""))
        lines.append("| " + " | ".join(cell(v) for v in vals) + " |")
    if report["duplicates"]: lines.extend(["", "## Duplicate DLL providers", "", *(f"- {d['dll']}: winner {d['winner']}; providers {', '.join(d['providers'])}" for d in report["duplicates"])])
    if report["disabled"]: lines.extend(["", "Quarantined: " + ", ".join(report["disabled"])])
    return "\n".join(lines) + "\n"
