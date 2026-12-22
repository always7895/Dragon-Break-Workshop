"""Scale and stability checks (stdlib only)."""
from __future__ import annotations
def _k32(): return ctypes.WinDLL("kernel32", use_last_error=True)
def _u32(): return ctypes.WinDLL("user32", use_last_error=True)
def _try(fn, default=None, exc=Exception, *, on_err=None):
    try: return fn()
    except exc as err: return on_err(err) if on_err else default
def _ps_json(cmd, *, runner=None, timeout=12):
    r = _try(lambda: (runner or subprocess.run)(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True, timeout=timeout, check=False, creationflags=NO_WINDOW), None, (OSError, ValueError, subprocess.SubprocessError))
    return _try(lambda: json.loads(r.stdout), None, ValueError) if r and r.returncode == 0 and (r.stdout or "").strip() else None
def _nvsmi_lines(query, exe=None, runner=None):
    if not (bin_ := exe or shutil.which("nvidia-smi")): return []
    r = _try(lambda: (runner or subprocess.run)([bin_, f"--query-gpu={query}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8, check=False, creationflags=NO_WINDOW), None, (OSError, ValueError, subprocess.SubprocessError))
    return r.stdout.splitlines() if r and r.returncode == 0 else []
def _swap_dir(staged, target, previous):
    moved = False
    try:
        if target.exists():
            target.rename(previous)
            moved = True
        staged.rename(target)
    except BaseException:
        if moved: previous.rename(target)
        raise
import configparser, contextlib, csv, ctypes, datetime as dt, hashlib, json, os, re, shutil, signal, stat, struct, subprocess, threading, time
from collections import defaultdict
from ctypes import wintypes as W
from ctypes.wintypes import BOOL, DWORD, HANDLE, HWND
from pathlib import Path
from modops_shared import DesktopLeaseError, active_plugins_list, atomic_replace_bytes, game_launch_env, hash_file, inherited_temp_dir, read_json_or, require_desktop_lease, run_hidden, sha256_bytes, sha256_json, terminate_tree, wapi, write_json
import modops_toolpins as toolpins, modops_hardware as _hw
from modops_conflicts import iter_records, ordered_mods, plugin_paths, profile_mods, read_tes4
from modops_tool_engine import NO_WINDOW, PLUGIN_SUFFIXES as PLUGIN_LIGHT_SUFFIXES, manifest, modops as _modops, require_idle, rows
_SKSE_INI, _SKYRIM_INI, _CS_C1 = (manifest(n, "settings-surface") for n in ("skse_plugin_ini", "skyrim_ini", "community_shaders_c1"))
from modops_hardware import GIB, TUNE_FG_MIN_HZ, build_hardware_report, vrr_frame_cap
FULL_LIMIT, LIGHT_LIMIT, LIGHT_FLAG, RUNTIME = 254, 4096, 0x200, (1, 7, 104, 0)
LOOT_PIN = {"repo": "loot/loot", "tag": "0.29.2", "asset": "loot_0.29.2-win64.7z", "sha256": "10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0", "url": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z",}
LOOT_MASTERLIST_PIN = {"commit": "86055b8651fe6b17ef10e641172f6a75434a4d60", "pinned": "2026-11-12", "sha256": "143506305430371d0ae8ed9694884a772dc7a7056bf78b0aec8b653f084bae94", "url": "https://raw.githubusercontent.com/loot/skyrimse/86055b8651fe6b17ef10e641172f6a75434a4d60/masterlist.yaml",}
LOOT_PRELUDE_PIN = {"commit": "3ae09f060500468d937f38bf23ffc40b2c950d13", "sha256": "d766b2d98565c2147bfeedf8df8385aae1c32731fc0b14b1bdb1ee54d1729711", "url": "https://raw.githubusercontent.com/loot/prelude/3ae09f060500468d937f38bf23ffc40b2c950d13/prelude.yaml",}
LOOT_TIMEOUT_SECONDS, LOOT_POLL_SECONDS, LOOT_CANCEL_TEXT, LOOT_SORT_COMPLETE_MARKERS = 1800, 2, "auto-sort has been cancelled", ("Sorting operation complete.",)
LOOT_INSTALL_CHECK, LOOT_STALL_POLLS = "Checking that the current install is valid", 12  # ~22s of an unchanged log; sorting 4000 plugins buffers spdlog
_plugin_list = active_plugins_list
_HEADER_CACHE = {}
def _read_header(path: Path):  # keyed by path, mtime_ns, size; files under 2 s old are not cached
    if (hit := _HEADER_CACHE.get(key := (str(path), (st := path.stat()).st_mtime_ns, st.st_size))) is not None: return hit
    with path.open("rb") as f: header = read_tes4(f, st.st_size)
    hit = header["start"] - 24, header["flags"]
    if time.time_ns() - st.st_mtime_ns > 2_000_000_000:
        if len(_HEADER_CACHE) >= 8192: _HEADER_CACHE.clear()
        _HEADER_CACHE[key] = hit
    return hit
def scan_formids(path: Path):
    size, formids, total_records = (path := Path(path)).stat().st_size, [], 0
    with path.open("rb") as f:
        header = read_tes4(f, size)
        masters = header["masters"]
        for pos, _kind, _flags, formid, _end, _dial in iter_records(f, size, header["start"]):
            if not formid: continue
            index = formid >> 24
            if index > len(masters): raise ValueError(f"cannot safely flag {Path(path).name}: unresolved FormID master index {index} at offset {pos}")
            total_records += 1
            if index == len(masters): formids.append(formid & 0x00ffffff)
    return {"flags": header["flags"], "masters": masters, "new_records": len(formids), "new_ids": formids, "all_records": total_records, "hedr_version": header["version"]}
def eligibility(info: dict):
    flags = info.get("flags", 0)
    if flags & 1: return False, "ESM_MASTER"
    if flags & LIGHT_FLAG: return False, "ALREADY_LIGHT"
    if info["new_records"] >= 4096: return False, "TOO_MANY_NEW_RECORDS"
    low = 0 if (info.get("hedr_version") or 0) >= 1.705 else 0x800  # HEDR < 1.71 allows only 0x800-0xFFF, as modops_audit.ESL_LIMITS
    return (False, 'NEW_FORMID_OUT_OF_RANGE') if any((not low <= fid <= 4095 for fid in info['new_ids'])) else (True, 'ELIGIBLE')
PLUGIN_LIGHT_RULE_FIELDS = ("clear_esl_flags", "variant_subdir", "fomod_choices", "fomod_preferences")
def plugin_owner_id(entry):
    """Bind a catalogue entry to its exact archive."""
    modid, fileid = entry.get("modid"), entry.get("fileid")
    return f'{modid}:{fileid}' if modid is not None and fileid is not None else f"name:{entry.get('name') or ''}|archive:{entry.get('archive') or ''}|sha256:{entry.get('sha256') or ''}"
def plugin_light_rules_hash(rules, entries):
    """Hash the install-byte rule inputs of the plugin's owners."""
    keyed = defaultdict(list)
    for entry in entries:
        scoped = _modops().install_rule_inputs(rules, {"name": "", **entry})
        values = {name: scoped[name] for name in PLUGIN_LIGHT_RULE_FIELDS if name in scoped}
        if values: keyed[plugin_owner_id(entry)].append(values)
    canonical = {}
    for owner, values in keyed.items():
        ordered = sorted(values, key=lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
        canonical[owner] = ordered[0] if len(ordered) == 1 else ordered
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
def plugin_light_path(): return Path(os.environ.get("MODOPS_PLUGIN_LIGHT") or _modops().ROOT / "config" / "plugin-light.json")
def _plugin_light_name(name): return (isinstance(name, str) and bool(name) and "/" not in name and chr(92) not in name and Path(name).suffix.casefold() in PLUGIN_LIGHT_SUFFIXES)
def load_plugin_light_table(path=None):
    """Never trust a missing or ambiguous class table."""
    data = read_json_or(Path(path or plugin_light_path()))
    rows = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(rows, dict): return {}
    occ = defaultdict(int)
    for name in rows:
        if _plugin_light_name(name): occ[name.casefold()] += 1
    return {name.casefold(): {"name": name, "light": v["light"], "owners": list(v["owners"]), "rules": v["rules"]} for name, v in rows.items() if (_plugin_light_name(name) and occ[name.casefold()] == 1 and isinstance(v, dict) and type(v.get("light")) is bool and isinstance(v.get("owners"), list) and all(isinstance(o, str) for o in v["owners"]) and isinstance(v.get("rules"), str))}
def _mod_plugin_files(folder: Path):
    if not folder.is_dir(): return None
    with os.scandir(folder) as it:
        return {e.name.casefold(): Path(e.path) for e in it if e.name.casefold().endswith(tuple(PLUGIN_LIGHT_SUFFIXES)) and e.is_file()}
def installed_plugin_sources(ctx, entries):
    visible, observations = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir)), []
    for row in entries:
        if not row.get("plugins") or not row.get("enabled", True) or not isinstance(row.get("name"), str) or (present := _mod_plugin_files(ctx.mo2 / "mods" / row["name"])) is None: continue
        for plugin in row.get("plugins", []):
            if (found := present.get(plugin.casefold()) if isinstance(plugin, str) else None) is not None:
                observations.append((plugin, row["name"], found))
                visible.setdefault(plugin.casefold(), {"name": found.name, "path": found, "provider": row["name"]})
    if (overwrite := ctx.mo2 / "overwrite").is_dir(): visible.update({p.name.casefold(): {"name": p.name, "path": p, "provider": "<overwrite>"} for p in sorted(overwrite.iterdir()) if p.is_file() and p.suffix.lower() in PLUGIN_LIGHT_SUFFIXES})
    return visible, observations
def _plugin_light_commit():
    try:
        done = run_hidden(["git", "-C", str(_modops().ROOT), "rev-parse", "HEAD"], timeout=5)
        if done.returncode == 0 and re.fullmatch(r"[0-9a-fA-F]{40}", head := done.stdout.strip()): return head.lower()
    except (OSError, subprocess.SubprocessError): pass
    return "unknown"
def plugin_light_inventory(ctx, entries):
    visible, observations = installed_plugin_sources(ctx, entries)
    owners, names, installed, pending_owners = defaultdict(list), {}, defaultdict(list), {}
    for row in entries:
        if isinstance(row, dict) and row.get("enabled", True):
            for name in row.get("plugins", []):
                if _plugin_light_name(name):
                    owners[name.casefold()].append(row)
                    names.setdefault(name.casefold(), name)
    for name, _prov, path in observations: installed[name.casefold()].append(path)
    counts = {"light": 0, "full": 0, "not_found": 0, "unreadable": 0, "left_out": 0}
    plugins = {}
    def pending_owner(row):
        if (ident := id(row)) not in pending_owners:
            name = row.get("name")
            pending = not isinstance(name, str)
            if not pending and (ctx.mo2 / "mods" / name).is_dir():
                try:
                    if (receipt := ctx.mo2 / "mods" / name / ".modops-install.json").is_file():
                        if not isinstance(meta := _modops().load_json(receipt), dict): raise ValueError("invalid install receipt")
                        pending = not _modops().install_rule_inputs_current(meta, _modops().install_rule_inputs(ctx.rules, row))
                    pending = pending or _modops().requires_install(ctx, row)
                except (OSError, ValueError): pending = True
            pending_owners[ident] = pending
        return pending_owners[ident]
    for key in sorted(names):
        if (winner := visible.get(key)) is None: counts["not_found"] += 1
        elif any(pending_owner(row) for row in owners[key]): counts["left_out"] += 1
        else:
            classes = _try(lambda: {p.suffix.lower() == ".esl" or bool(_read_header(p)[1] & LIGHT_FLAG) for p in {str(p.resolve()).casefold(): p for p in [winner["path"]] + installed[key]}.values()}, None, (OSError, ValueError, struct.error))
            if not classes: counts["unreadable"] += 1
            elif len(classes) != 1: counts["left_out"] += 1
            else:
                light = next(iter(classes))
                plugins[names[key]] = {"light": light, "owners": sorted(plugin_owner_id(r) for r in owners[key]), "rules": plugin_light_rules_hash(ctx.rules, owners[key])}
                counts["light" if light else "full"] += 1
    return {"__policy__": {"generated_by": "modops.py plugin-light", "commit": _plugin_light_commit(), "profile": ctx.profile}, "plugins": plugins}, counts
def measure_plugin_budget(ctx, entries):
    identities = {n.casefold(): {"name": n, "light": False, "unknown": False} for n in _modops().BASE_MASTERS}
    owners, pending_replacements = defaultdict(list), set()
    for row in entries:
        if not row.get("enabled", True): continue
        ml = row.get("light")
        if ctx is not None and row.get("kind") in ("nexus", "github", "https", "direct") and _try(lambda: _modops().requires_install(ctx, row), True, (OSError, ValueError)): pending_replacements.add(str(row.get("name", "")).casefold())
        for name in row.get("plugins", []):
            k = name.casefold()
            owners[k].append(row)
            identities[k] = {"name": identities[k]["name"] if k in identities else name, "light": (identities[k]["light"] if k in identities else True) and (ml is True), "unknown": (identities[k]["unknown"] if k in identities else False) or (ml is None)}
    visible, installed_observations = {}, []
    if ctx is not None:
        for name in _modops().implicit_game_plugins(ctx): identities.setdefault(name.casefold(), {"name": name, "light": False, "unknown": False})
        visible, installed_observations = installed_plugin_sources(ctx, entries)
        for name in active_plugins_list(ctx.profile_dir): identities.setdefault(name.casefold(), {"name": name, "light": False, "unknown": True})
    recorded_table = load_plugin_light_table() if ctx is not None else {}
    result = {k: 0 for k in ("full", "light", "measured", "recorded", "assumed", "measured_full", "measured_light", "recorded_full", "recorded_light", "assumed_full", "assumed_light", "unreadable", "safe_esl_candidates")}
    result.update({k: [] for k in ("installed_headers_observed", "measured_plugin_classes", "scan_failures", "unreadable_headers", "safe_esl_plugins", "provisional_plugins")})
    result["installed_headers_observed"] = [_try(lambda p=path: {"plugin": plugin, "provider": provider, "light": p.suffix.lower() == ".esl" or bool(_read_header(p)[1] & LIGHT_FLAG)}, exc=(OSError, ValueError, struct.error), on_err=lambda e, pl=plugin, pr=provider: {"plugin": pl, "provider": pr, "unreadable": type(e).__name__}) for plugin, provider, path in installed_observations]
    oname = lambda r: r["name"].casefold() if isinstance(r.get("name"), str) else ""
    ptargets = lambda r: {t.casefold() for t in r.get("patch_for", []) if isinstance(t, str)} if isinstance(r.get("patch_for"), list) else set()
    for key, identity in identities.items():
        item, pending = visible.get(key), []
        if item is not None and item["provider"]:
            prov, cands, reached = item["provider"].casefold(), owners[key], {item["provider"].casefold()}
            while (desc := {oname(r) for r in cands if oname(r) and oname(r) not in reached and ptargets(r) & reached}): reached.update(desc)
            pending = [r for r in cands if oname(r) in reached - {prov} and not any(oname(r) in ptargets(o) for o in cands if oname(o) in reached)]
        if pending or any(oname(r) in pending_replacements for r in owners[key]): item, pending = None, pending or owners[key]
        if item is None:
            explicit_full = any(r.get("light") is False for r in owners[key])
            cand = recorded_table.get(key) if owners[key] and not explicit_full else None
            record = cand if cand is not None and cand["owners"] == sorted(plugin_owner_id(r) for r in owners[key]) and cand["rules"] == plugin_light_rules_hash(ctx.rules, owners[key]) else None
            kind = "recorded" if record is not None else "assumed"
            result[kind] += 1
            light = record["light"] if record is not None else (not explicit_full and (all(r.get("light") is True for r in pending) if pending else identity["light"]))
            if record is None and (any(r.get("light") is None for r in pending) if pending else identity["unknown"]): result["provisional_plugins"].append(identity["name"])
            result[f"{kind}_{'light' if light else 'full'}"] += 1
        else:
            try: _, flags = _read_header(path := item["path"])
            except (OSError, ValueError, struct.error) as exc:
                result["unreadable"], light = result["unreadable"] + 1, False
                result["unreadable_headers"].append({"plugin": identity["name"], "detail": str(exc)})
            else:
                result["measured"], light = result["measured"] + 1, path.suffix.lower() == ".esl" or bool(flags & LIGHT_FLAG)
                result["measured_plugin_classes"].append({"plugin": identity["name"], "light": light})
                result["measured_" + ("light" if light else "full")] += 1
                if not light and not flags & 1 and path.suffix.lower() == ".esp" and item["provider"] and not _capacity_generated_provider(ctx, item["provider"]):
                    try:
                        if eligibility(scan_formids(path))[0]:
                            result["safe_esl_candidates"] += 1
                            result["safe_esl_plugins"].append(identity["name"])
                    except (OSError, ValueError, struct.error, KeyError, IndexError) as exc: result["scan_failures"].append({"plugin": identity["name"], "detail": str(exc)})
        result["light" if light else "full"] += 1
    result["projected_full"], result["projected_light"] = result["full"] - result["safe_esl_candidates"], result["light"] + result["safe_esl_candidates"]
    return result
def plugin_light_mismatches(measurement):
    if not isinstance(measurement, dict) or not isinstance(measurement.get("measured_plugin_classes"), list): raise ValueError("plugin budget measurement unavailable")
    if not (table := load_plugin_light_table()): return []
    diffs = [{"plugin": r["plugin"], "recorded": "light" if saved["light"] else "full", "measured": "light" if r["light"] else "full"} for r in measurement["measured_plugin_classes"] if (saved := table.get(r["plugin"].casefold())) is not None and saved["light"] != r["light"]]
    return sorted(diffs, key=lambda r: r["plugin"].casefold())
def _capacity_generated_provider(ctx, provider):
    root = ctx.mo2 / "mods" / provider
    return any((root / n).exists() or (root / n).is_symlink() for n in (".modops-synthesis.json", ".modops-cht-fill.json", ".modops-grass.json", ".modops-autogen.json", ".modops-generate.json"))
def capacity(ctx, *, fix=False, snapshot_fn=None):
    from modops_compact import all_dependents, CompactSkip
    active, visible = _plugin_list(ctx.profile_dir), plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    dependencies, details, problems, notes = defaultdict(set), {}, [], []
    for name in active:
        if not (item := visible.get(name.casefold())):
            problems.append({"plugin": name, "reason": "ACTIVE_PLUGIN_MISSING"})
            continue
        cand = item["path"].suffix.lower() == ".esp" and bool(item["provider"])
        try:
            info = _try(lambda p=item["path"]: scan_formids(p), exc=ValueError, on_err=lambda e, n=name: notes.append({"plugin": n, "reason": "FORMID_SCAN_FAILED", "detail": str(e)}) and None) if cand else None
            if info is None:
                with item["path"].open("rb") as f: header = read_tes4(f, item["path"].stat().st_size)
                info = {"flags": header["flags"], "masters": header["masters"], "new_records": 0, "new_ids": [], "all_records": 0, "unscannable": cand}
        except (OSError, ValueError) as exc:
            problems.append({"plugin": name, "reason": "HEADER_INVALID", "detail": str(exc)})
            continue
        for master in info["masters"]: dependencies[master.casefold()].add(name)
        details[name] = {"name": name, "path": item["path"], "provider": item["provider"], "light": item["path"].suffix.lower() == ".esl" or bool(info["flags"] & LIGHT_FLAG), "info": info}
    dep_failed = bool(_try(lambda: [dependencies[p].update(d) for p, d in all_dependents(ctx, _modops().load_json(ctx.catalogue).get("entries", []) if ctx.catalogue.is_file() else []).items()] and False, True, (CompactSkip, OSError, ValueError)))
    totals = {"full": sum(not d["light"] for d in details.values()), "light": sum(d["light"] for d in details.values())}
    candidates, generated = [], {}
    for name, d in details.items():
        if d["path"].suffix.lower() != ".esp" or not d["provider"]: continue
        ok, reason = eligibility(d["info"])
        if (prov := d["provider"]) not in generated: generated[prov] = _capacity_generated_provider(ctx, prov)
        if generated[prov]: ok, reason = False, "GENERATED_OUTPUT"
        elif d["info"].get("unscannable"): ok, reason = False, "FORMID_SCAN_FAILED"
        if reason == "NEW_FORMID_OUT_OF_RANGE" and dep_failed: reason = "DEPENDENCY_SCAN_UNVERIFIED"
        if not d["light"]: candidates.append({"plugin": name, "mod": prov, "eligible": ok, "reason": reason, "dependents": sorted(dependencies.get(name.casefold(), ())), "new_records": d["info"]["new_records"]})
    wanted = [c for c in candidates if c["eligible"]]
    merge = [c["plugin"] for c in candidates if not c["eligible"] and c["reason"] not in ("GENERATED_OUTPUT", "FORMID_SCAN_FAILED") and not c["dependents"] and c["new_records"] < 4096]
    result = {"schema": "modops.capacity.v1", "limit_full": FULL_LIMIT, "limit_light": LIGHT_LIMIT, "counts": totals, "projected_after_fix": {"full": totals["full"] - len(wanted), "light": totals["light"] + len(wanted)}, "candidates": candidates, "merge_candidates": merge, "issues": problems, "not_flaggable": notes, "flagged": [], "compacted": [], "skipped": [], "snapshot": None, "archive_blocks": [], "symlink_blocks": [], "path_name_blocks": [], "unreadable_blocks": []}
    if ctx.catalogue.is_file():
        try:
            m = measure_plugin_budget(ctx, _modops().read_catalogue(ctx))
            result["budget_measurement"] = m
            for k in ("measured", "assumed", "recorded"): result[k] = {"total": m[k], "full": m[f"{k}_full"], "light": m[f"{k}_light"]}
        except (OSError, ValueError) as exc: result["budget_measurement_error"] = f"{type(exc).__name__}: {exc}"
    if fix:
        if problems: raise ValueError("cannot modify malformed/missing plugins: " + str(problems[:5]))
        from modops_compact import preview_one, compact_capacity
        allow, potential, proven, preflight_skipped, ref_idx = bool(getattr(ctx, "compact", False)), [c for c in candidates if c["reason"] == "NEW_FORMID_OUT_OF_RANGE"], [], [], None
        if allow and potential:
            from modops_reference_index import build_reference_index
            ref_idx = build_reference_index(ctx, potential)
            result.update({k: ref_idx[k] for k in ("symlink_blocks", "path_name_blocks", "archive_blocks", "unreadable_blocks")}, reference_index={"candidates": ref_idx["candidate_count"], "files": ref_idx["scanned_files"], "archives": ref_idx["scanned_archives"]})
        if allow:
            for c in potential:
                if not c.get("mod"): continue
                ok, reason = preview_one(ctx, c["plugin"], provider=c["mod"], dependents=c.get("dependents") or (), reference_index=ref_idx)
                (proven if ok else preflight_skipped).append(c if ok else {"plugin": c["plugin"], "mod": c["mod"], "status": "SKIPPED", "reason": reason})
        forecast = {"full": totals["full"] - len(wanted) - len(proven), "light": totals["light"] + len(wanted) + len(proven)}
        result["preflight"] = {"allow_compact": allow, "verified": [c["plugin"] for c in proven], "forecast": forecast}
        if forecast["full"] > FULL_LIMIT or forecast["light"] > LIGHT_LIMIT: raise ValueError(f"plugin capacity still over limits BEFORE writes; projected full={forecast['full']}, light={forecast['light']}; merge candidates={merge[:25]}")
        files, snap = [ctx.mo2 / "mods" / c["mod"] / c["plugin"] for c in wanted + proven] + [ctx.mo2 / "mods" / c["mod"] / ".modops-compact" for c in proven], None
        if (snap := (snapshot_fn or (lambda paths: _modops().snapshot(ctx, mod_files=paths)))(files) if files else None):
            result["snapshot"] = str(snap)
            if proven: result["compact_snapshot"] = str(snap)
            ctx._extra_snapshots = [*getattr(ctx, "_extra_snapshots", ()), str(snap)]
        try:
            for c in wanted:
                with (ctx.mo2 / "mods" / c["mod"] / c["plugin"]).open("r+b") as f:
                    f.seek(8)
                    old = struct.unpack("<I", f.read(4))[0]
                    f.seek(8)
                    f.write(struct.pack("<I", old | LIGHT_FLAG))
                result["flagged"].append(c["plugin"])
            result["compacted"], result["skipped"] = compact_capacity(ctx, proven, allow=allow, reference_index=ref_idx)
            if not allow: result["skipped"].extend({"plugin": c["plugin"], "mod": c.get("mod"), "status": "SKIPPED", "reason": "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"} for c in potential)
            seen_sk = {x["plugin"] for x in result["skipped"]}
            result["skipped"].extend(r for r in preflight_skipped if r["plugin"] not in seen_sk)
            actual = sum(x["status"] == "COMPACTED" for x in result["compacted"])
            result["counts"] = {"full": totals["full"] - len(wanted) - actual, "light": totals["light"] + len(wanted) + actual}
            if result["counts"]["full"] > FULL_LIMIT or result["counts"]["light"] > LIGHT_LIMIT: raise ValueError("post-write plugin budget differs from preflight")
        except BaseException:
            if snap is not None: _modops().restore(Path(snap))
            if snap is not None: ctx._extra_snapshots = [v for v in ctx._extra_snapshots if str(v) != str(snap)]
            raise
    result["projected_after_compaction"] = dict(result["counts"])
    comp_set = {x["plugin"] for x in result["compacted"] if x["status"] == "COMPACTED"}
    result["remaining_full"] = sorted([{"plugin": n, "new_records": d["info"].get("new_records", 0)} for n, d in details.items() if not d["light"] and n not in result["flagged"] and n not in comp_set], key=lambda r: (-r["new_records"], r["plugin"].casefold()))
    result["over_capacity"] = result["counts"]["full"] > FULL_LIMIT or result["counts"]["light"] > LIGHT_LIMIT
    return result
def _installed_version(folder: Path):
    meta = folder / ".modops-install.json"
    if meta.is_file():
        data = read_json_or(meta, encoding="utf-8")
        return str(data.get("version") or "") if isinstance(data, dict) else ""
    if (meta := folder / "meta.ini").is_file():
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(meta, encoding="utf-8-sig")
            return cp.get("General", "version", fallback="")
        except (ValueError, configparser.Error): pass
    return ""
def baseline_status(ctx, entries):
    """Every required baseline component is selected and installed."""
    rows, installed, selected, results = json.loads(ctx.catalogue.read_text(encoding="utf-8-sig")).get("stability_baseline", []), {n.casefold() for n in ordered_mods(ctx.profile_dir)}, {e["name"].casefold(): e for e in entries}, []
    for item in rows:
        name, status, problem = item["name"], "READY", ""
        if item["install_kind"] == "root":
            if (missing := [f for f in item.get("root_files", []) if not ctx.game or not (ctx.game / f).is_file()]): status, problem = "MISSING", "game-root files: " + ", ".join(missing)
        elif selected.get(name.casefold()) is None: status, problem = "MISSING", "not an enabled catalogue entry"
        elif not (ctx.mo2 / "mods" / name).is_dir() or name.casefold() not in installed: status, problem = "MISSING", "not an installed/enabled MO2 mod"
        else:
            observed, expected = _installed_version(ctx.mo2 / "mods" / name), str(item["version"])
            if observed and observed != expected: status, problem = "VERSION_MISMATCH", f"installed {observed}, required {expected}"
            elif not observed: status, problem = "UNVERIFIED_INSTALLED_VERSION", "no install receipt/meta.ini version"
        results.append({"name": name, "version": item["version"], "source_page": item["source_page"], "verification": item.get("verification", "UNVERIFIED"), "status": status, "detail": problem})
    return {"schema": "modops.stability-baseline.v1", "items": results, "ready": not (blockers := [r for r in results if r["status"] == "MISSING"]), "blockers": blockers, "unverified": [r["name"] for r in results if r["verification"] in ("UNVERIFIED", "EXPERIMENTAL") or r["status"] in ("UNVERIFIED_INSTALLED_VERSION", "VERSION_MISMATCH")]}
_INI_KV_RE = re.compile(r"^([ \t]*)([^=;#\[\s][^=;#\[]*?)([ \t]*=[ \t]*)(.*?)(\r?\n)?$")
def _section_values(text, settings):
    nl, wanted, found, section, out = "\r\n" if "\r\n" in text else "\n", {(s.casefold(), k.casefold()): (s, k, str(v)) for (s, k), v in settings.items()}, set(), "", []
    for line in text.splitlines(keepends=True):
        if (hdr := re.match(r"^\s*\[([^]]+)\]\s*(?:[;#].*)?(?:\r?\n)?$", line)): section = hdr.group(1).strip().casefold()
        match = _INI_KV_RE.match(line)
        if (ident := (section, match.group(2).strip().casefold()) if match else None) not in wanted:
            out.append(line)
            continue
        _, key, value = wanted[ident]
        suffix = comment.group(1) if (comment := re.search(r"(\s+[;#].*)$", match.group(4))) else ""
        old = match.group(4)[:comment.start()].strip() if comment else match.group(4).strip()
        if ident in found and suffix: out.append(match.group(1) + suffix.lstrip() + (match.group(5) or nl))
        if ident in found: continue
        found.add(ident)
        out.append(line if old == value else f"{match.group(1)}{key} = {value}{suffix}{match.group(5) or nl}")
    text = "".join(out)
    for ident, (sec, key, value) in wanted.items():
        if ident in found: continue
        lines = text.splitlines(keepends=True)
        if (marker := next((i for i, l in enumerate(lines) if re.match(r"^\s*\[" + re.escape(sec) + r"\]\s*(?:[;#].*)?$", l.rstrip("\r\n"), re.I)), None)) is None:
            text = (text + nl if text and not text.endswith(("\n", "\r")) else text) + (nl if text else "") + f"[{sec}]{nl}{key} = {value}{nl}"
        else:
            end = next((i for i in range(marker + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
            if end and not lines[end - 1].endswith(("\n", "\r")): lines[end - 1] += nl
            text = "".join(lines[:end] + [f"{key} = {value}{nl}"] + lines[end:])
    return text
def _tune_text(path):
    if not path.is_file(): return "", "utf-8", b""
    data = path.read_bytes()
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom): return data[len(bom):].decode(enc), enc, bom
    try: return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        enc = "mbcs" if os.name == "nt" else "latin-1"
        return data.decode(enc), enc, b""
def _tune_values(text):
    result, section = {}, ""
    for line in text.splitlines():
        if (hdr := re.match(r"^\s*\[([^]]+)\]", line)):
            section = hdr.group(1).strip().casefold()
            continue
        if (m := re.match(r"^\s*([^=;#\[\s][^=;#\[]*?)\s*=\s*(.*)$", line)): result.setdefault((section, m.group(1).strip().casefold()), []).append(re.split(r"\s+[;#]", m.group(2), maxsplit=1)[0].strip())
    return result
def _find_config(ctx, relative):
    rel = Path(relative)
    roots = [ctx.mo2 / "overwrite"] + [ctx.mo2 / "mods" / n for n, on in profile_mods(ctx.profile_dir) if on]
    return next((r / rel for r in roots if (r / rel).is_file()), None)
def _display_device_struct():
    return type("DisplayDevice", (ctypes.Structure,), {"_fields_": [("cb", DWORD), ("name", W.WCHAR * 32), ("description", W.WCHAR * 128), ("flags", DWORD), ("device_id", W.WCHAR * 128), ("device_key", W.WCHAR * 128)]})
def _primary_display_device():
    DisplayDevice, user32, index = _display_device_struct(), ctypes.windll.user32, 0
    while True:
        dev = DisplayDevice()
        dev.cb = ctypes.sizeof(dev)
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(dev), 0): return None
        if dev.flags & 4: return dev
        index += 1
def _tune_hardware():
    facts = dict.fromkeys(("width", "height", "refresh_hz", "vrr", "gpu", "vram_mib"))
    if os.name != "nt": return facts
    facts["vrr"] = _hw.nvapi_vrr()
    DevMode = type("DevMode", (ctypes.Structure,), {"_fields_": [("device", W.WCHAR * 32), ("spec", W.WORD * 2), ("size", W.WORD), ("extra", W.WORD), ("fields", DWORD * 5), ("print", W.SHORT * 5), ("form", W.WCHAR * 32), ("logpixels", W.WORD), ("bpp", DWORD), ("width", DWORD), ("height", DWORD), ("flags", DWORD), ("frequency", DWORD), ("tail", DWORD * 8)]})
    try:
        if dev := _primary_display_device():
            mode = DevMode()
            mode.size = ctypes.sizeof(mode)
            if ctypes.windll.user32.EnumDisplaySettingsW(dev.name, -1, ctypes.byref(mode)): facts.update(width=mode.width, height=mode.height, refresh_hz=mode.frequency, gpu=dev.description)
    except (AttributeError, OSError): pass
    if gpu := _try(lambda: _hw.select_primary_gpu(_hw.probe_dxgi_adapters())):  # hybrid: dGPU, not display iGPU
        facts.update(gpu=gpu["description"], vram_mib=gpu["vram_bytes"] >> 20)
    rows_ = (row.rpartition(",") for row in _nvsmi_lines("name,memory.total")) if facts["gpu"] and not gpu else ()
    facts["vram_mib"] = facts["vram_mib"] or next((int(m) for n, _, m in rows_ if n.strip().casefold() == facts["gpu"].strip().casefold() and m.strip().isdigit()), None)
    return facts
def _physical_cores():
    query, size = _k32().GetLogicalProcessorInformationEx, DWORD(0)
    query(0, None, ctypes.byref(size))
    if not size.value or not query(0, buf := ctypes.create_string_buffer(size.value), ctypes.byref(size)): return None
    offset = count = 0
    while offset + 8 <= size.value:
        rel, rec_size = struct.unpack_from("<II", buf, offset)
        if rec_size < 8 or offset + rec_size > size.value: break
        count, offset = count + (rel == 0), offset + rec_size
    return count if count and offset == size.value else None
def planning_hardware(ctx):
    """Hardware capacity; unavailable facts stay unknown."""
    facts = dict.fromkeys(("cpu_name", "cpu_cores", "ram_bytes"))
    hw = _try(_tune_hardware, {}, (AttributeError, OSError, ValueError))
    facts.update(zip(("gpu_name", "display_width", "display_height", "refresh_hz"), map(hw.get, ("gpu", "width", "height", "refresh_hz"))), vram_bytes=(hw.get("vram_mib") or 0) << 20 or None)
    facts["mo2_free_bytes"] = _try(lambda: shutil.disk_usage(ctx.mo2).free, None, (AttributeError, OSError, TypeError, ValueError))
    if os.name != "nt": return facts
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            if isinstance(name := winreg.QueryValueEx(key, "ProcessorNameString")[0], str) and name.strip(): facts["cpu_name"] = name.strip()
    except (ImportError, OSError): pass
    facts["ram_bytes"] = _try(lambda: int(_hw.memory_status().total_phys))
    facts["cpu_cores"] = _try(_physical_cores)
    if not (gpu := facts["gpu_name"]): return facts
    sys_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    for exe in dict.fromkeys(e for e in (shutil.which("nvidia-smi"), str(Path(sys_root) / "System32" / "nvidia-smi.exe") if sys_root else None) if e):
        if len(matches := {int(m) << 20 for row in _nvsmi_lines("name,memory.total", exe) for name, sep, m in (row.rpartition(","),) if sep and name.strip().casefold() == gpu.strip().casefold() and m.strip().isdigit() and int(m) > 0}) == 1:
            facts["vram_bytes"] = matches.pop()
            return facts
    try:
        import winreg
        dev, prefix = _primary_display_device(), "\\Registry\\Machine\\"
        if dev and dev.description.strip().casefold() == gpu.strip().casefold() and dev.device_key.casefold().startswith(prefix.casefold()):
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, dev.device_key[len(prefix):]) as key: value, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
            if isinstance(value, bytes) and len(value) == 8: value = int.from_bytes(value, "little")
            if isinstance(value, int) and value > 0: facts["vram_bytes"] = value
    except (ImportError, AttributeError, OSError, ValueError): pass
    return facts
CS_FEATURE_SETTINGS, PROXY_DLL_NAMES = {(s, k): v for s, k, v in _CS_C1["feature_settings"]}, tuple(_CS_C1["proxy_dll_names"])
PROXY_ALLOWLIST, _CS_PACKS = {}, ("Default Physical Sky", "Default Post Processing")
_WEATHER_RE = re.compile(r"^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\.esp)", re.I)
def dxgi_proxy_report(ctx, allowlist=None, root_receipt=None):
    allowed = {name.casefold() for name in (PROXY_ALLOWLIST if allowlist is None else allowlist)}
    enabled = [name for name, on in profile_mods(ctx.profile_dir) if on]
    rows = []
    for proxy in PROXY_DLL_NAMES:
        for owner, root in [("overwrite", ctx.mo2 / "overwrite")] + [(n, ctx.mo2 / "mods" / n) for n in enabled]:
            if (path := root / proxy).is_file(): rows.append({"proxy": proxy, "location": "overwrite" if owner == "overwrite" else "mods", "owner": owner, "path": str(path), "report_only": True, "allowed": owner.casefold() in allowed})
        if ctx.game and (path := ctx.game / proxy).is_file():
            digest = _modops().sha256(path)
            owner = next((n for n in enabled if (c := ctx.mo2 / "mods" / n / proxy).is_file() and _modops().sha256(c) == digest), None)
            if owner is None and root_receipt and root_receipt.get(proxy) == digest: owner = "root-receipt"
            rows.append({"proxy": proxy, "location": "game_root", "owner": owner, "path": str(path), "sha256": digest, "report_only": False, "allowed": owner is not None and (owner == "root-receipt" or owner.casefold() in allowed)})
    unknown = [row for row in rows if not row["report_only"] and not row["allowed"]]
    return {"schema": "modops.dxgi-proxy.v2", "found": rows, "unknown": unknown, "status": "FAIL" if unknown else "PASS"}
def _tune_snapshot(ctx, changed, snapshot_fn):
    if snapshot_fn is not None: return snapshot_fn(changed)
    mods_root, ow_root = (ctx.mo2 / "mods").resolve(), (ctx.mo2 / "overwrite").resolve()
    snap = _modops().snapshot(ctx, mod_files=[p for p in changed if p.resolve().is_relative_to(mods_root)])
    if (overwrite := [p for p in changed if p.resolve().is_relative_to(ow_root)]):
        manifest = json.loads((manifest_path := snap / "manifest.json").read_text(encoding="utf-8"))
        manifest["roots"]["mods"] = str(ctx.mo2.resolve())
        for record in manifest["records"]:
            if record["root"] == "mods": record["rel"] = "mods/" + record["rel"]
        for path in overwrite:
            (payload := snap / "payload" / str(len(manifest["records"]))).parent.mkdir(exist_ok=True)
            rec = {"root": "mods", "rel": path.resolve().relative_to(ctx.mo2.resolve()).as_posix(), "exists": (exists := path.is_file()), "directory": False}
            if exists:
                shutil.copy2(path, payload)
                rec["sha256"] = _modops().sha256(payload)
            manifest["records"].append(rec)
        _modops().write_json(manifest_path, manifest)
    return snap
def _kv(sec, **kw): return {(sec, k): v for k, v in kw.items()}
def _norm(value):
    text = str(int(value) if isinstance(value, bool) else value).strip().casefold()
    return _try(lambda: float({"true": "1", "false": "0"}.get(text, text)), text, ValueError)
def readback(ctx, presets=None, *, hardware=None):
    diffs = []
    try:
        diffs.extend(f"{e['path']} [{r['section']}] {r['key']}: expected {r['new']!r}, got {r['old']!r}" for e in tune(ctx, dry_run=True, hardware=hardware)["files"] for r in e["settings"] if (r["old"] != r["new"] if isinstance(r["new"], (list, dict)) else not (old := r["old"] if isinstance(r["old"], list) else [r["old"]]) or any(_norm(v) != _norm(r["new"]) for v in old)))
        diffs += [d for d in __import__("modops_mcm").verify_applied(ctx, presets)["differences"] if d != "no applicable preset to verify"]
    except Exception as exc: return {"status": "UNVERIFIED", "differences": diffs, "error": f"{type(exc).__name__}: {exc}"}
    return {"status": "FAIL" if diffs else "PASS", "differences": diffs}
def c1_winner_preset(ctx):
    won = _try(lambda: (json.loads((ctx.profile_dir / 'modops-c1.json').read_text(encoding='utf-8')).get('winner') or {}).get('preset') or {}, {}, (OSError, ValueError, AttributeError))
    presets = _try(lambda: json.loads((Path(__file__).resolve().parents[1] / "config" / "c1-presets.json").read_text(encoding="utf-8"))["presets"], [], (OSError, ValueError, KeyError)) if isinstance(won, dict) and won.get("name") else []
    if (cur := next((p for p in presets if isinstance(p, dict) and p.get("name") == won["name"]), None)) is None: return won
    merged = {**won, **cur}
    if type(fgm := ((won.get("cs") or {}).get("Upscaling") or {}).get("frameGenerationMode")) is int and fgm in (0, 1): merged.setdefault("cs", {}).setdefault("Upscaling", {})["frameGenerationMode"] = fgm
    return merged
def _hw_preset(ctx):  # shortcut: DXGI proxy until a measured C1 winner exists
    hw = read_json_or(ctx.profile_dir / "modops-hardware-report.json", {}) or {}
    vram, tex = (hw.get("gpu") or {}).get("vram_bytes"), (hw.get("recommendations") or {}).get("texture_tier")
    want = next(n for n, g in (("ultra", 16), ("ultra-gi", 12), ("high", 8), ("medium", 6), ("low", 0)) if _hw.vram_gib(vram) >= g) if type(vram) in (int, float) and vram > 0 else {"4K": "ultra", "2K": "high", "1K": "low"}.get(tex)
    preset = next((p for p in read_json_or(_modops().ROOT / "config" / "c1-presets.json", {}).get("presets", ()) if p.get("name") == (want or "medium")), {})
    return preset if want else {**preset, "fallback": True}
def _tune_overrides(ctx, fps, vrr):
    """Explicit --fps/--vrr over the saved local-settings "tune" block; "auto" clears one."""
    settings = _modops().read_local_settings()
    saved = dict(old) if isinstance(old := settings.get("tune"), dict) else {}
    if getattr(ctx, "command", None) == "go": fps = None  # go passes the catalogue default, not an owner choice
    for k, v in (("fps", fps), ("vrr", vrr)):
        if v == "auto": saved.pop(k, None)
        elif v is not None: saved[k] = v
    return settings, saved
def tune(ctx, *, fps=None, vrr=None, snapshot_fn=None, dry_run=False, hardware=None, preset=None):
    """Plan or apply game-local settings to the effective MO2 files."""
    preset = (c1_winner_preset(ctx) or _hw_preset(ctx)) if preset is None else preset
    explicit_hw, hardware = hardware is not None, dict(_tune_hardware() if hardware is None else hardware)
    seen = (read_json_or(ctx.profile_dir / "modops-tune.json", {}) or {}).get("hardware") or {}
    if not explicit_hw and {**seen, "vrr": None} == hardware: hardware = seen  # a sleeping display hides VRR: keep the last answer
    hdr_disp = hardware if "hdr_active" in hardware else rep_d if isinstance(rep_d := (read_json_or(ctx.profile_dir / "modops-hardware-report.json", {}) or {}).get("display"), dict) and "hdr_active" in rep_d else _try(_hw.probe_hdr_display, {}) if not explicit_hw and os.name == "nt" else {}
    scale = _modops().load_json(ctx.catalogue).get("scale", {}) if ctx.catalogue.is_file() else {}
    settings, saved = _tune_overrides(ctx, fps, vrr)
    cli_vrr, vrr = vrr not in (None, "auto"), saved.get("vrr")
    fps = None if (fps := saved.get("fps", scale.get("frame_limit", "auto"))) == "auto" else fps
    if fps is not None and not 30 <= int(fps) <= 1000: raise ValueError("frame limit must be between 30 and 1000 fps")
    if vrr is not None:
        if vrr not in ("on", "off", "unknown"): raise ValueError("vrr must be on, off, or unknown")
        vrr_value, vrr_source = {"on": True, "off": False, "unknown": None}[vrr], "cli" if cli_vrr else "local-settings"
    else: vrr_value, vrr_source = hardware.get("vrr"), "probe"  # never catalogue scale.vrr: it cannot know this monitor
    refresh = int(r) if (r := hardware.get("refresh_hz")) and int(r) > 1 else None
    gpu = str(hardware.get("gpu") or "")
    nvidia_rtx = (nvidia := "nvidia" in gpu.casefold()) and bool(re.search(r"\bRTX\b", gpu, re.I))
    trp = nvidia_rtx and _find_config(ctx, (tp := "SKSE/Plugins/TheosRenderPipeline") + ".dll")
    engine, base, custom, cs = (_find_config(ctx, f"SKSE/Plugins/{p}") for p in ("EngineFixes.toml", "SSEDisplayTweaks.ini", "SSEDisplayTweaks_Custom.ini", "CommunityShaders/SettingsUser.json"))
    if not engine or not base: raise ValueError("tune requires installed EngineFixes.toml and SSEDisplayTweaks.ini")
    if (proxies := dxgi_proxy_report(ctx))["unknown"]: raise ValueError("; ".join(f"game-root DXGI/D3D proxy {r['path']} (sha256 {r['sha256'][:12]}, no allowlisted owner) breaks Community Shaders frame generation; delete it or add its mod to PROXY_ALLOWLIST" for r in proxies["unknown"]))
    if not cs and _find_config(ctx, "SKSE/Plugins/CommunityShaders.dll"): cs = ctx.mo2 / "mods" / __import__("modops_mcm").MOD_NAME / "SKSE/Plugins/CommunityShaders/SettingsUser.json"
    cs_text, cs_encoding, cs_bom = _tune_text(cs) if cs else ("", "utf-8", b"")
    cs_data = json.loads(cs_text or '{"Version": "2-0-6-0", "Upscaling": {}}') if cs else {}  # first run: seed the file
    upscale = cs_data.get("Upscaling") if isinstance(cs_data, dict) else None
    if upscale is not None and not isinstance(upscale, dict): raise ValueError("Community Shaders Upscaling settings are not an object")
    cs_v2 = isinstance(cs_data, dict) and (v0 := re.split(r"[-.]", str(cs_data.get("Version") or ""), 1)[0]).isdigit() and int(v0) >= 2
    hdr = hdr_disp.get("hdr_active") if cs_v2 else None
    fg_ok = bool(refresh and refresh >= TUNE_FG_MIN_HZ and _hw.FG_GPU_RE.search(gpu) and not preset.get("fallback"))
    fg = bool(fg_ok and (upscale is not None if cs_v2 else (upscale and "frameGenerationMode" in upscale)) and ((preset.get("cs") or {}).get("Upscaling") or {}).get("frameGenerationMode", 1) != 0) if refresh else None
    if trp and refresh: fg = fg_ok
    notes = (["Community Shaders SettingsUser.json not found; upscaling and frame generation skipped"] if not cs else ["Community Shaders Upscaling settings missing or empty; skipped"] if (upscale is None if cs_v2 else not upscale) else []) + (["display refresh unknown; frame limit and Community Shaders upscaling skipped"] if not refresh else ["frame generation disabled below 200 Hz"] if 120 <= refresh < 200 else [])
    if preset.get("fallback"): notes.append("hardware report missing or unusable; medium preset, frame generation off")
    if refresh and fps is not None and int(fps) > refresh: notes.append(f"requested {fps} fps is above the {refresh} Hz display; capped at {refresh}")
    frame_limit = None if not refresh else min(int(fps), refresh) if fps is not None else vrr_frame_cap(refresh, fg) if vrr_value is True else refresh // 2 if fg else refresh
    render = {("Main", "LogLevel"): "message", **_kv("Render", Fullscreen="false", Borderless="true", BorderlessUpscale="false", EnableVSync="true", VSyncPresentInterval="1", EnableTearing="false", SwapEffect="flip_discard", SwapBufferCount="3", MaxFrameLatency="1", FramerateLimitMode="0", UIFramerateLimitMain="60", LoadingScreenFramerateLimit="60"), **{("Render", k): "120" for k in ("UIFramerateLimit", "UIFramerateLimitMap", "UIFramerateLimitInventory")}, **_kv("HAVOK", Enabled="true", DynamicMaxTimeScaling="true", MinimumFramerate="40", PhysicsDamagePatch="true", PerformanceMode="false")}
    if frame_limit: render[("Render", "FramerateLimit")] = str(frame_limit)
    if refresh: render[("Render", "MaximumRefreshRate")] = render[("HAVOK", "MaximumFramerate")] = str(refresh)
    if frame_limit: render[("HAVOK", "MinimumFramerate")] = str(min(40, frame_limit))
    width, height = hardware.get("width"), hardware.get("height")
    if width and height: render[("Render", "Resolution")] = f"{int(width)}x{int(height)}"
    else: notes.append("display resolution unknown; existing resolution retained")
    engine_values = {**_kv("Patches", bFormCaching="true", bTreeLodReferenceCaching="true", bINISettingCollection="true", bMaxStdIO="true", iMaxStdIO="8192", iSaveGameMaxSize="128", bRegularQuicksaves="true"), ("Debug", "bDisableTBB"): "false", **{("MemoryManager", k): "true" for k in ("bOverrideMemoryManager", "bOverrideScrapHeap", "bOverrideScaleformAllocator", "bOverrideRenderPassCache", "bOverrideHavokMemorySystem", "bReplaceImports")}}
    ini_settings = {"settings.ini": {("General", "LocalSettings"): "true", ("General", "LocalSaves"): "true"},
        "Skyrim.ini": {**_kv("General", bUseCombinedObjects="1", bAlwaysActive="1", uGridsToLoad="5"), ("General", "uExterior Cell Buffer"): "36", ("Display", "iShadowMapResolutionPrimary"): "4096", ("Decals", "uMaxSkinDecalPerActor"): "100",
        **_kv("Papyrus", fUpdateBudgetMS="1.2", fExtraTaskletBudgetMS="1.2", fPostLoadUpdateTimeMS="500", bEnableLogging="0", bEnableTrace="0")},
        "SkyrimPrefs.ini": {("Display", "bFull Screen"): "0", **_kv("Display", iMaxAnisotropy="16", bBorderless="1", iVSyncPresentInterval="0", iShadowMapResolution="4096", fShadowDistance="10000",
        bDrawLandShadows="1", iReflectionResolutionDivider="1"), ("Particles", "iMaxDesired"): "2000", ("Decals", "uMaxDecals"): "2000", ("Display", "fInteriorShadowDistance"): "3000", ("Display", "bFXAAEnabled"): "0",
        **_kv("Display", bUse64bitsHDRRenderTarget="1", bUsePrecipitationOcclusion="1", bEnableImprovedSnow="1", bEnableProjecteUVDiffuseNormals="1", bToggleSparkles="1", bUseTAA="0", bSAOEnable="0", bScreenSpaceReflectionEnabled="0"),
        **_kv("LOD", fLODFadeOutMultObjects="15", fLODFadeOutMultItems="10", fLODFadeOutMultActors="10")}}
    if width and height: ini_settings["SkyrimPrefs.ini"].update({("Display", "iSize W"): str(int(width)), ("Display", "iSize H"): str(int(height))})
    if (wide := _hw.classify_aspect_ratio(width, height))["ultrawide_patches"]: ini_settings["Skyrim.ini"].update(_kv("Display", fDefaultWorldFOV=str(wide["fov_world"]), fDefault1stPersonFOV=str(wide["fov_1st"])))
    for fn, secs in (preset.get("ini") or {}).items(): ini_settings.setdefault(fn, {}).update({(sec, k): str(v) for sec, keys in secs.items() for k, v in keys.items()})
    preset_cs, updates = {(s, k): v for blk in ("cs", "cs2") if blk == "cs" or cs_v2 for s, keys in (preset.get(blk) or {}).items() for k, v in keys.items() if cs_v2 or not preset.get("fallback") or k in (cs_data.get(s) or {})}, defaultdict(dict)
    if _find_config(ctx, "SKSE/Plugins/NGIO-NG.dll"): updates[_find_config(ctx, "SKSE/Plugins/GrassControl.ini") or ctx.mo2 / "overwrite/SKSE/Plugins/GrassControl.ini"][("Debug", "Asked-Enable-Raycast-Warning")] = "true"
    for dll, rel, sec, k, v in (("ImmersiveEquipmentDisplays.dll", "ImmersiveEquipmentDisplays.ini", "GUI", "DisableIntroBanner", "true"), ("OpenAnimationReplacer.dll", "OpenAnimationReplacer.ini", "UI", "bShowWelcomeBanner", "false"), ("ImmersiveEquipmentDisplays.dll", "ImmersiveEquipmentDisplays.ini", "General", "LogLevel", "message"), ("AnimationMotionRevolution.dll", "AnimationMotionRevolution.ini", "Debug", "uLogLevel", "2"), ("CBPCSystem.ini", "CBPCSystem.ini", "", "SkipFramesPelvis", "0"), ("CBPCSystem.ini", "CBPCSystem.ini", "", "ActorBounceDistance", "4096"), ("MCM-Unlocked.dll", "MCM-Unlocked.ini", "General", "bOverwriteInvalidScripts", "0"),
                             *(("MCM-Unlocked.dll", "MCM-Unlocked.ini", "Language", k, v) for k, v in
                               (read_json_or(_modops().ROOT / "config" / "cht-skse-ui.json", {}).get("mcm_unlocked_en" if getattr(ctx, "lang", "zh") == "en" else "mcm_unlocked") or {}).items())):  # sLanguage=ENGLISH reads *_English
        if _find_config(ctx, "SKSE/Plugins/" + dll) or _find_config(ctx, "SKSE/Plugins/" + rel):
            t = _find_config(ctx, "SKSE/Plugins/" + rel) or ctx.mo2 / "overwrite/SKSE/Plugins" / rel
            if sec or ("", k.casefold()) in _tune_values(_tune_text(t)[0]): updates[t][(sec, k)] = v
    inis = (_find_config(ctx, tp + ".ini") or trp.with_suffix(".ini"), _find_config(ctx, tp + ".User.ini")) if trp else ()
    for t in filter(None, inis):
        updates[t].update({("FrameGeneration", "Enabled"): str(fg is not False).lower(), ("FrameGeneration", "Provider"): "0", ("SourceDLSSG", "ReflexMode"): "2",
            ("Settings", "UpscaleType"): "3", ("Settings", "Sharpening"): "false", ("Settings", "Sharpness"): "0.0",
            ("SourceDLSSG", "NeuralRenderingEnabled"): "true", ("Experimental", "NeuralRenderingRuntimePath"): "Automatic",
            ("Hotkeys", "ToggleOverlay"): "0x79", ("Overlay", "Language"): "zh-TW" if getattr(ctx, "lang", "zh") != "en" and _find_config(ctx, tp + "/Lang/zh-TW.ini") else "en"})  # F10, not CS End
    existing_engine = _tune_values(_tune_text(engine)[0])
    updates[engine].update({k: v for k, v in engine_values.items() if tuple(map(str.casefold, k)) in existing_engine})
    custom_values = _tune_values(_tune_text(custom)[0]) if custom else {}
    for k, v in render.items(): updates[custom if custom and tuple(map(str.casefold, k)) in custom_values else base][k] = v
    profile_custom = ctx.profile_dir / "SkyrimCustom.ini"
    custom_ini_values = _tune_values(_tune_text(profile_custom)[0])
    for fn, values in ini_settings.items():
        for k, v in values.items(): updates[profile_custom if fn != "settings.ini" and tuple(map(str.casefold, k)) in custom_ini_values else ctx.profile_dir / fn][k] = v
    if not profile_custom.is_file(): updates.setdefault(profile_custom, {})
    outputs, changes, files = {}, [], []
    for path, values in updates.items():
        text, enc, bom = _tune_text(ctx.ini / path.name if (not path.is_file() and path.parent == ctx.profile_dir and path.name != "settings.ini") else path)
        old, content = _tune_values(text), bom + _section_values(text, values).encode(enc)
        if (path.read_bytes() if path.is_file() else None) != content: outputs[path] = content
        entries = [{"section": sec, "key": k, "old": old.get((sec.casefold(), k.casefold()), []), "new": v} for (sec, k), v in values.items()]
        changes.extend({"file": str(path), **row} for row in entries if row["old"] != [row["new"]])
        files.append({"path": str(path), "settings": entries, "changed": path in outputs})
    if (quickloot := _find_config(ctx, "SKSE/Plugins/QuickLootIE.json")):
        target, (text, enc, bom), rows = ctx.mo2 / "overwrite/SKSE/Plugins/QuickLootIE.json", _tune_text(quickloot), []
        for key in ("logLevel", "logFlush"):
            text, count = re.subn(rf'("{key}"\s*:\s*)"trace"', r'\1"info"', text)
            if count: rows.append({"section": "", "key": key, "old": ["trace"], "new": "info"})
        if rows:
            outputs[target] = bom + text.encode(enc)
            changes.extend({"file": str(target), **r} for r in rows)
            files.append({"path": str(target), "settings": rows, "changed": True})
    cs_entries = []
    def cs_set(sec, k, new):
        block = cs_data.setdefault(sec, {}) if cs_v2 and sec not in cs_data else cs_data.get(sec)
        if not isinstance(block, dict) or (not cs_v2 and k not in block): raise ValueError(f"Community Shaders {sec}/{k} missing from SettingsUser.json; tune cannot set owned keys")
        old = block.get(k)
        new = bool(new) if isinstance(old, bool) else new
        cs_entries.append({"section": sec, "key": k, "old": old, "new": new})
        if old != new or type(old) is not type(new): block[k] = new
    if cs and (upscale is not None if cs_v2 else upscale) and refresh:
        desired = {"frameGenerationForceEnable": 0, "frameGenerationAllowInMenus": False, "frameLimitMode": 0, "presetDLSS": 0, "sharpnessEnabledDLSS": False, "reflexUseFPSLimit": False,
                   **dict.fromkeys(("reflexLowLatencyMode", "reflexLowLatencyBoost"), rfx := nvidia and not trp),
                   **({"reflexUseMarkersToOptimize": rfx} if cs_v2 or "reflexUseMarkersToOptimize" in upscale else {}),
                   **({"upscaleMethod": 3, "qualityMode": 0} if nvidia_rtx else {"upscaleMethodNoDLSS": 2} if cs_v2 else {}),  # CS 2.0.6: 0 None, 1 TAA, 2 FSR, 3 DLSS
                   **{k: v for (s, k), v in preset_cs.items() if s == "Upscaling" and k != "upscaleMethod"}, "frameGenerationMode": int(fg and not trp)}  # fg folds in the preset; off below 200 Hz
        if not cs_v2 and (missing := [k for k in desired if k not in upscale]): raise ValueError("Community Shaders Upscaling keys missing from SettingsUser.json, tune cannot set owned keys: " + ", ".join(missing))
        for k, v in desired.items(): cs_set("Upscaling", k, v)
    if cs and isinstance(cs_data, dict):
        for (sec, k), v in {**CS_FEATURE_SETTINGS, **{k: v for k, v in preset_cs.items() if k[0] != "Upscaling"}}.items(): cs_set(sec, k, v)
        boot = cs_data.get("Disable at Boot", {})
        if not isinstance(boot, dict): raise ValueError("Community Shaders 'Disable at Boot' is not an object in SettingsUser.json")
        has_weather = cs_v2 and any(_WEATHER_RE.search(p) for p in active_plugins_list(ctx.profile_dir))
        for bk in ("Effects11", *(("PhysicalSky", "PostProcessing") if has_weather else ())):  # CS default packs rely on vanilla weathers
            cs_entries.append({"section": "Disable at Boot", "key": bk, "old": (old := boot.get(bk)), "new": True})
            if old is not True: boot[bk], cs_data["Disable at Boot"] = True, boot
        if hdr is True:
            pn = pn if type(pn := hdr_disp.get("peak_nits")) in (int, float) and 0 < pn < 1e9 else 1000.0
            for k, v in dict(dontShowHDRWarning=True, enableHDR=True, hdrAutoDetected=True, hdrPaperWhite=203, hdrPeakNits=max(400, min(10000, round(pn))), hdrUIBrightness=1.0).items(): cs_set("HDR Display", k, v)
        elif hdr is False: cs_set("HDR Display", "enableHDR", False)
        seen = [x for x in ((cs_data.get("Presets") or {}).get("defaultPacksSeen") or ()) if isinstance(x, str)]
        for k, v in (("activePackId", ""), ("defaultPacksSeen", [*seen, *(x for x in _CS_PACKS if x not in seen)])) if has_weather else (): cs_set("Presets", k, v)
        if has_weather or (cs_v2 and trp):
            cur, tn = [x for x in ((cs_data.get("Presets") or {}).get("baselinePackIds") or ()) if isinstance(x, str) and not (has_weather and x in _CS_PACKS)], "Theos Render Pipeline"
            cs_set("Presets", "baselinePackIds", [x for x in cur if trp or x != tn] + [tn] * bool(trp and tn not in cur))
    if cs_entries:
        if (dirty_cs := [e for e in cs_entries if e["old"] != e["new"] or type(e["old"]) is not type(e["new"])]):
            changes.extend({"file": str(cs), **e} for e in dirty_cs)
            nl = "\r\n" if "\r\n" in cs_text else "\n"
            outputs[cs] = cs_bom + (json.dumps(cs_data, indent=1, ensure_ascii=False).replace("\n", nl) + (nl if cs_text.endswith(("\n", "\r")) else "")).encode(cs_encoding)
        files.append({"path": str(cs), "settings": cs_entries, "changed": cs in outputs})
    result = {"schema": "modops.tune.v2", "hardware": hardware, "policy": {"vrr": vrr_value, "vrr_source": vrr_source, "fps_override": int(fps) if fps is not None else None}, "frame_generation": fg, "framerate_limit": frame_limit, "files": files, "changes": changes, "notes": notes, "dry_run": dry_run, "snapshot": None}
    if dry_run: return result
    receipt = ctx.profile_dir / "modops-tune.json"
    if outputs or not receipt.is_file() or (prev := _modops().load_json(receipt)).get("hardware") != hardware or prev.get("policy") != result["policy"]:
        result["snapshot"] = str(snap := _tune_snapshot(ctx, list(outputs), snapshot_fn))
        try:
            for path, content in outputs.items(): atomic_replace_bytes(path, content, make_parents=True)
            write_json(receipt, result)
        except Exception:
            if snapshot_fn is None: _modops().restore(snap)
            raise
    if saved != (settings.get("tune") or {}):
        path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or _modops().ROOT / "config" / "local-settings.json")
        write_json(path, {**{k: v for k, v in settings.items() if k != "tune"}, **({"tune": saved} if saved else {})}, sort_keys=False)
    if cs and cs_v2 and (cs_data.get("HDR Display") or {}).get("enableHDR") is True and ctx.game and (gexe := Path(ctx.game) / "SkyrimSE.exe").is_file(): _try(lambda: _hw.disable_skyrim_autohdr(ctx, gexe))
    return result
def optimize_game_audit(ctx):
    try: plan = tune(ctx, dry_run=True)
    except ValueError as exc: return {"status": "UNVERIFIED", "error": str(exc)}
    sb = _find_config(ctx, "SKSE/Plugins/ScrambledBugs.json")
    scrambled = sb and {"path": str(sb), "valid_json": _try(lambda: isinstance(json.loads(re.sub(r'("(?:\\.|[^"\\])*")|/\*.*?\*/|//[^\r\n]*', lambda m: m[1] or "", sb.read_text(encoding="utf-8-sig"), flags=re.S)), dict), False, (OSError, ValueError))}
    pending = [{k: c[k] for k in ("file", "section", "key", "old", "new")} for c in plan["changes"]]
    return {"status": "CHANGE" if pending else "OPTIMAL", "pending": pending, "notes": plan["notes"], "scrambled_bugs": scrambled or None}
def hardware_report(ctx, *, execute=None, nvidia=None, dxgi=False):
    """Report only: no registry write, pagefile change or OS tune."""
    execute, mem = execute or subprocess.run, {"free_ram_gb": None, "free_vram_gb": None}
    if (status := _try(_hw.memory_status)): mem["free_ram_gb"] = round(status.q0 / GIB, 2)  # q0: ullAvailPhys
    need = __import__("modops_elevate").pagefile_target(status.total_phys >> 20 if status else 0)[1] / 1024  # RAM + pagefile >= 48 GB
    if (rows := _nvsmi_lines("memory.free", nvidia or shutil.which("nvidia-smi"), runner=execute)): mem["free_vram_gb"] = [round(int(x.strip()) / 1024, 2) for x in rows if x.strip().isdigit()]
    disks = {}
    for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
        if path is None: continue
        disks[key] = {"free_gb": _try(lambda: round(shutil.disk_usage(path).free / 2**30, 2), None, OSError), "ssd": "UNKNOWN"}
        if os.name == "nt" and re.fullmatch(r"[A-Z]", drive := str(path.drive).rstrip(":\\").upper()) and (data := _ps_json(f"$d=Get-Partition -DriveLetter '{drive}' -ErrorAction Stop|Get-Disk;$p=Get-PhysicalDisk|Where-Object{{$_.FriendlyName -eq $d.FriendlyName}}|Select-Object -First 1;@{{BusType=([string]$d.BusType);MediaType=([string]$p.MediaType)}}|ConvertTo-Json -Compress", runner=execute)):
            medium, bus = str(data.get("MediaType", "")).casefold(), str(data.get("BusType", "")).casefold()
            disks[key].update(ssd=True if (medium == "ssd" or bus == "nvme") else (False if medium == "hdd" else "UNKNOWN"), bus=data.get("BusType"))
    pagefile = {"allocated_gb": None, "system_managed": None, "warning": "PAGEFILE_UNKNOWN"}
    if os.name == "nt":
        if (data := _ps_json("$a=Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue;$b=Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue;@{AllocatedMB=(@($a|Measure-Object AllocatedBaseSize -Sum)[0].Sum);Managed=$b.AutomaticManagedPagefile}|ConvertTo-Json -Compress", runner=execute)):
            alloc = data.get("AllocatedMB")
            pagefile.update(allocated_gb=round(float(alloc) / 1024, 2) if alloc is not None else None, system_managed=data.get("Managed"))
            if pagefile["allocated_gb"] is not None: pagefile["warning"] = "RAM_PLUS_PAGEFILE_BELOW_48GB" if pagefile["allocated_gb"] < need and not pagefile["system_managed"] else "NONE"
            if pagefile["system_managed"] and any(x.get("free_gb") is not None and x["free_gb"] < need for x in disks.values()): pagefile["warning"] = "SYSTEM_MANAGED_ON_LOW_FREE_DISK"
        if (pm := _ps_json("Get-PhysicalDisk | Select-Object FriendlyName,MediaType | ConvertTo-Json -Compress", runner=execute)) is not None: disks["physical_media"] = pm
    if dxgi: mem["dxgi"] = _try(lambda: build_hardware_report(ctx)["recommendations"])
    return {"schema": "modops.hardware-report.v1", **mem, "disks": disks, "pagefile": pagefile, "windows_settings_changed": False}
def _wer_localdumps():
    if os.name != "nt": return None
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe") as h: return {n: winreg.QueryValueEx(h, n)[0] for n in ("DumpFolder", "DumpType", "DumpCount") if _reg_val_exists(h, n)}
        except OSError: continue
    return None
def _reg_val_exists(handle, name): return _try(lambda: __import__("winreg").QueryValueEx(handle, name), None, OSError) is not None
def crash_capture_preflight(ctx, *, wer_reader=None):
    """Report only: can a SkyrimSE.exe crash be captured?"""
    problems, wer = [], (wer_reader or _wer_localdumps)() or {}
    if not wer: problems.append(r"WER LocalDumps\SkyrimSE.exe not set: add HKCU\Software\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe with DumpFolder, DumpType=1, DumpCount=5")
    else:
        folder = os.path.expandvars(str(wer.get("DumpFolder") or ""))
        if not folder or not os.path.isdir(folder) or not os.access(folder, os.W_OK): problems.append("WER DumpFolder missing or not writable: create the folder and point DumpFolder at it")
        if int(wer.get("DumpType") or 0) < 1: problems.append("WER DumpType must be 1 or 2: set DumpType=1")
        if int(wer.get("DumpCount") or 0) < 1: problems.append("WER DumpCount must be at least 1: set DumpCount=5")
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    lines = [l for l in (log.read_text(encoding="utf-8", errors="replace") if log.is_file() else "").splitlines() if "crashlogger" in l.lower()]
    if not any(re.search(r"plugin CrashLogger(SSE)?\.dll .*loaded correctly", l, re.I) for l in lines): problems.append("CrashLogger load line missing in skse64.log: install CrashLogger and start the game once")
    if (errors := [l for l in lines if re.search(r"error|fail", l, re.I)]): problems.append("CrashLogger init error in skse64.log: " + errors[-1][:200])
    return {"status": "WARN" if problems else "PASS", "problems": problems}
def disk_preflight(ctx, entries, *, size_lookup=None):
    """Never treat an unknown archive size as zero."""
    size_lookup, missing, total = size_lookup or (lambda e: e.get("archive_size_bytes")), 0, 0
    for entry in entries:
        if not (ctx.mo2 / "mods" / entry["name"]).is_dir() and entry.get("kind") in ("nexus", "github", "https", "direct"):
            if isinstance(size := size_lookup(entry), int) and size >= 0: total += size
            else: missing += 1
    free, required = _try(lambda: shutil.disk_usage(ctx.mo2).free, None, OSError), int(total * 2.5)
    warnings = ([f"UNKNOWN_ARCHIVE_SIZES:{missing}"] if missing else []) + (["FREE_SPACE_BELOW_ARCHIVES_2_5X"] if free is not None and free < required else [])
    return {"known_archive_bytes": total, "unknown_archives": missing, "required_free_bytes_at_2_5x": required, "free_bytes": free, "warnings": warnings}
def _rva_location(data, rva, sections, headers_end):
    if rva < headers_end: return rva
    for virtual, extent, raw, raw_size in sections:
        if virtual <= rva < virtual + max(extent, raw_size):
            delta = rva - virtual
            if delta < raw_size: return raw + delta
            break
    raise ValueError("PE RVA does not resolve to on-disk data")
def _pe_export(path, name=b"SKSEPlugin_Version"):
    if path.stat().st_size > 128 << 20: raise ValueError("SKSE DLL too large to inspect")
    data = path.read_bytes()
    if len(data) < 512 or data[:2] != b"MZ": raise ValueError("not a PE executable")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0": raise ValueError("PE signature missing")
    sections_count, opt_size, opt = *struct.unpack_from("<H", data, pe + 6), *struct.unpack_from("<H", data, pe + 20), pe + 24
    if opt + opt_size > len(data) or struct.unpack_from("<H", data, opt)[0] != 0x20b: raise ValueError("not a PE32+ DLL")
    if opt_size < 120: raise ValueError("PE optional header too small")
    headers_end, (exports_rva, exports_size) = struct.unpack_from("<I", data, opt + 60)[0], struct.unpack_from("<II", data, opt + 112)
    if not exports_rva or not exports_size: raise ValueError(f"{name.decode('ascii')} export absent")
    if opt + opt_size + sections_count * 40 > len(data): raise ValueError("truncated PE section table")
    sections = [(va, vs, ra, rs) for i in range(sections_count) for vs, va, rs, ra in (struct.unpack_from("<IIII", data, opt + opt_size + i * 40 + 8),)]
    tr = lambda addr: _rva_location(data, addr, sections, headers_end)
    if (exp := tr(exports_rva)) + 40 > len(data): raise ValueError("truncated PE export directory")
    functions, names = struct.unpack_from("<II", data, exp + 20)
    if not 0 < names < 65536 or not 0 < functions < 65536: raise ValueError("invalid export counts")
    funcs, names_at, ords = (tr(x) for x in struct.unpack_from("<III", data, exp + 28))
    for i in range(names):
        if names_at + i * 4 + 4 > len(data): break
        start = tr(struct.unpack_from("<I", data, names_at + i * 4)[0])
        if (end := data.find(b"\x00", start, min(len(data), start + 100))) < 0 or data[start:end] != name: continue
        if (ordinal := struct.unpack_from("<H", data, ords + 2 * i)[0]) >= functions: raise ValueError("invalid exported ordinal")
        export_rva = struct.unpack_from("<I", data, funcs + 4 * ordinal)[0]
        if exports_rva <= export_rva < exports_rva + exports_size: raise ValueError(f"forwarded {name.decode('ascii')} export")
        return data, tr(export_rva)
    raise ValueError(f"{name.decode('ascii')} export absent")
def parse_skse_version(path: Path, runtime=RUNTIME):
    """Read official PluginVersionData without executing the plugin."""
    path = Path(path)
    info = {"name": path.stem, "plugin_version": None, "runtime_versions": [], "address_library_independent": False, "signature_independent": False, "exact_runtime_match": False, "skse_required": None, "compatible": None, "status": "UNKNOWN", "source": str(path)}
    if runtime is None: return dict(info, reason="installed game runtime is unavailable")
    try: data, offset = _pe_export(path)
    except PermissionError as exc: return dict(info, status="UNREADABLE", reason=f"{type(exc).__name__}: {exc}")
    except (OSError, ValueError, struct.error) as exc:
        info["reason"] = str(exc)
        if str(exc) == "SKSEPlugin_Version export absent":
            try: _pe_export(path, b"SKSEPlugin_Query")
            except PermissionError as denied: info.update(status="UNREADABLE", reason=f"{type(denied).__name__}: {denied}")
            except (OSError, ValueError, struct.error) as qerr:
                if str(qerr) == "SKSEPlugin_Query export absent": info["skse_exports_absent"] = True
            else: info.update(status="LEGACY_QUERY", reason="not loadable by SKSE64 2.x (no SKSEPlugin_Version)")
        return info
    if offset + 848 > len(data): return dict(info, reason="SKSEPlugin_Version truncated")
    version, plugin_version = struct.unpack_from("<II", data, offset)
    info["data_version"] = version
    if version != 1: return dict(info, reason="unsupported SKSEPlugin_Version data version")
    name, (independence_ex, independence), raw_vers = data[offset + 8:offset + 264].split(b"\0", 1)[0].decode("ascii", "replace"), struct.unpack_from("<II", data, offset + 772), struct.unpack_from("<16I", data, offset + 780)
    versions = raw_vers[:raw_vers.index(0)] if 0 in raw_vers else raw_vers
    skse_required, exact, build_time = struct.unpack_from("<I", data, offset + 844)[0], ((runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | (runtime[3] if len(runtime) > 3 else 0)) in versions, struct.unpack_from("<I", data, struct.unpack_from("<I", data, 0x3c)[0] + 8)[0]
    info.update(name=name, plugin_version=plugin_version, runtime_versions=[f"0x{x:08X}" for x in versions], version_independence_ex=independence_ex, version_independence=independence, build_timestamp=build_time, exact_runtime_match=exact, skse_required=skse_required)
    if not name or independence & ~7: return dict(info, reason="SKSEPlugin_Version has no plugin name" if not name else "unknown version independence flags")
    addr_bad = bool(independence & 1) and tuple(runtime[:3]) >= (1, 7, 99) and (not (independence_ex & 2) and 520128000 <= build_time < 1748217600 or b"Data/SKSE/Plugins/versionlib-{}.bin" in data and bool(re.search(rb"\x66[\x40-\x4f]?\x83[\xf8-\xff]\x06([\x40-\x4f]?)\x0f\x95([\xc0-\xc7])\1\xfe\2", data)))  # pre-1.7 CommonLibSSE-NG setne: minor != 6 -> SE
    independent = bool(independence & 3) and not addr_bad
    struct_bad = independent and tuple(runtime[:3]) >= (1, 6, 629) and not (independence & 4 or independence_ex & 1)
    info.update(address_library_independent=bool(independent and independence & 1 and not struct_bad), signature_independent=bool(independent and independence & 2 and not struct_bad))
    if struct_bad: info.update(status="HEADER_BAD", compatible=False, reason="independence flags only support pre-1.6.629 structures")
    elif exact or independent: info.update(status="HEADER_OK", compatible=True, reason="exact runtime listed" if exact else "valid runtime independence declaration")
    elif versions or addr_bad: info.update(status="HEADER_BAD", compatible=False, reason="declared runtimes exclude the installed runtime" if versions else "old Address Library encoding excludes this runtime")
    else: info["reason"] = "no declared runtimes or valid independence evidence"
    return info
def skse_scan(ctx, *, fix=False, snapshot_fn=None, parser=None, exempt_mods=()):
    from modops_compat import disable_mods, inspect_dlls
    inspection = inspect_dlls(ctx, parser=parser)
    unreadable, denied_mods = inspection["unreadable"], set(inspection["unreadable_mods"])
    problems = [{"mod": r["mod"], "dll": r["dll"], "status": r["status"], "reason": r["reason"]} for r in inspection["dlls"] if r["effective"] and r["status"] in {"HEADER_BAD", "REJECTED"}]
    to_disable = sorted({r["mod"] for r in problems if r["status"] == "REJECTED" and not r["mod"].startswith("<") and r["mod"] not in denied_mods and not any(e["mod"] == "<profile evidence>" for e in unreadable)})
    report = {"schema": "modops.skse-scan.v1", "runtime": inspection["runtime"], "dlls": inspection["dlls"], "incompatible": problems, "duplicates": inspection["duplicates"], "disabled": [], "would_disable": to_disable, "unreadable": unreadable, "unreadable_count": len(unreadable), "counts": {"UNVERIFIED_UNREADABLE": len(denied_mods)}, "unreadable_mods": [{"name": n, "verdict": "UNVERIFIED_UNREADABLE", "reason": "; ".join(e["reason"] for e in unreadable if e["mod"] == n)} for n in sorted(denied_mods)]}
    if fix and to_disable:
        if (snap := disable_mods(ctx, to_disable, snapshot_fn=snapshot_fn)) is not None: report["snapshot"] = str(snap)
        report["disabled"] = to_disable
    return report
def ensure_loot(ctx):
    if (env := toolpins.env_override("loot")): return env
    root = ctx.tools / "loot"
    if len(found := list(root.rglob("LOOT.exe")) if root.is_dir() else []) == 1: return toolpins.require("loot", found[0])
    if not ctx.seven_zip: ctx.seven_zip = _modops().ensure_7zip(ctx)
    raw = ctx.tools / "downloads" / LOOT_PIN["asset"]
    _modops().download_verified(LOOT_PIN["url"], raw, LOOT_PIN["sha256"])
    _modops().extract(raw, root, ctx.seven_zip)
    if len(matches := list(root.rglob("LOOT.exe"))) != 1: raise ValueError("pinned LOOT archive missing unique LOOT.exe")
    return toolpins.require("loot", matches[0])
def ensure_loot_data(ctx, game_path=None, local_path=None):
    if ctx.game is None or not (ctx.game / "SkyrimSE.exe").is_file(): raise ValueError("LOOT requires a configured Skyrim Special Edition game path")
    data = ctx.tools / "loot-data"
    for pin, rel in ((LOOT_MASTERLIST_PIN, Path("games/Skyrim Special Edition/masterlist.yaml")), (LOOT_PRELUDE_PIN, Path("prelude/prelude.yaml"))):
        _modops().download_verified(pin["url"], target := data / rel, pin["sha256"])
        if not target.is_file() or hash_file(target) != pin["sha256"]: raise ValueError(f"LOOT pinned {rel.name}: SHA256 mismatch; refusing launch")
    settings = ("\n".join(["enableDebugLogging = true", "enableLootUpdateCheck = false", "game = 'Skyrim Special Edition'", "language = 'en'", f"lastVersion = {json.dumps(LOOT_PIN['tag'])}", f"preludeSource = {json.dumps(LOOT_PRELUDE_PIN['url'])}", "updateMasterlist = false", "useNoSortingChangesDialog = false", "", "[[games]]", "folder = 'Skyrim Special Edition'", "gameId = 'Skyrim Special Edition'", "master = 'Skyrim.esm'", f"masterlistSource = {json.dumps(LOOT_MASTERLIST_PIN['url'])}", "minimumHeaderVersion = 1.7", "name = 'TES V: Skyrim Special Edition'", f"path = {json.dumps(str(game_path or ctx.game), ensure_ascii=False)}",]) + "\n" + (f"local_path = {json.dumps(str(local_path), ensure_ascii=False)}\n" if local_path else "")).encode("utf-8")
    if not (sf := data / "settings.toml").is_file() or sf.read_bytes() != settings: atomic_replace_bytes(sf, settings, make_parents=True, durable=True)
    return data
def _loot_log_evidence(data):
    if not (log := data / "LOOTDebugLog.txt").is_file(): return {"log_tail": [], "log_errors": []}
    try: lines = _loot_tail_bytes(log, 256 * 1024)[2].decode("utf-8-sig", "replace").splitlines()
    except OSError as exc: return {"log_tail": [f"LOOT log unreadable: {type(exc).__name__}"], "log_errors": []}
    return {"log_tail": lines[-60:], "log_errors": [l for l in lines if "[error]" in l.casefold()][-60:]}
def _loot_qt_dialog(win):
    title, klass = str(win.get("title", "")).strip(), str(win.get("class", "")).casefold()
    return win.get("visible") is True and title and title.casefold() != "loot" and str(win.get("exe", "")).casefold() == "loot.exe" and klass.startswith("qt") and "qwindow" in klass
def _loot_tail_bytes(log, nbytes):
    with log.open("rb") as s:
        size = s.seek(0, 2)
        s.seek(start := max(0, size - nbytes))
        return size, start, s.read()
def _loot_stop_signal(data, windows, state=None):
    log, ambig = data / "LOOTDebugLog.txt", None
    tail = _try(lambda: _loot_tail_bytes(log, 512 * 1024), None, OSError) if log.is_file() else None
    lines = tail[2].decode("utf-8-sig", "replace").splitlines() if tail else []
    for l in reversed(lines):
        if LOOT_CANCEL_TEXT in l.casefold(): return {"source": "log", "message": l[:500]}
    for win in windows:
        title = str(win.get("title", ""))
        if LOOT_CANCEL_TEXT in title.casefold(): return {"source": "window", "message": title[:500]}
        if win.get("visible") and (win.get("modal") or _loot_qt_dialog(win)):
            sig = {"source": "blocking_modal", "message": title[:500], "pid": win.get("pid"), "class": win.get("class")}
            if title.strip().casefold() != "ambiguous load order detected": return sig
            ambig = ambig or sig  # LOOT 0.29 --auto-sort keeps sorting behind it, then applies and quits
    if state is not None and (tail or ambig):  # LOOT 0.29 cancels silently after install checks: a quiet log there is a stall
        checked = bool(state.get("checked")) or any(LOOT_INSTALL_CHECK.casefold() in l.casefold() for l in lines)  # latched: a 512 KB tail can roll past it
        done = bool(state.get("sorted")) or any(m in l for m in LOOT_SORT_COMPLETE_MARKERS for l in lines)
        state["checked"], state["sorted"] = checked, done
        tag = (sz := tail[0] if tail else -1, checked and not done)
        state["idle"], state["size"], state["tag"] = (state.get("idle", 0) + 1 if state.get("tag") == tag else 1) if (tag[1] or ambig) else 0, sz, tag
        if state["idle"] >= LOOT_STALL_POLLS: return ambig or {"source": "log_no_sort", "message": "LOOT stopped after install checks without sorting (auto-sort cancelled; see old_messages.json)"}
    return None
def _loot_order_digest(path): return hash_file(path) if path.is_file() else None
def _enum_windows(fn):
    u, cb_t = _u32(), ctypes.WINFUNCTYPE(BOOL, HWND, W.LPARAM)
    @cb_t
    def visit(hwnd, _): return bool(fn(u, hwnd) is not False)
    wapi(u, "EnumWindows", BOOL, cb_t, W.LPARAM)(visit, 0)
MO2_ERR_TITLES = frozenset({"error", "錯誤", "错误", "erreur", "fehler", "errore"})
def close_mo2_error_dialogs(mo2_pid, *, mo2_start=None, user32=None, enum_fn=None, pid_fn=None, verify_proc=None):
    if type(mo2_pid) is not int or mo2_pid <= 0 or (os.name != "nt" and enum_fn is None): return 0
    closed = []
    def visit(u, hwnd):
        if (pid_fn or _window_pid)(hwnd) != mo2_pid or not wapi(u := user32 or u, "IsWindowVisible", BOOL, HWND)(hwnd): return True
        t, c = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        wapi(u, "GetWindowTextW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, t, 256)
        wapi(u, "GetClassNameW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, c, 256)
        if ((cl := c.value.casefold()) == "#32770" or ("qt" in cl and "qwindow" in cl)) and t.value.strip().casefold() in MO2_ERR_TITLES and wapi(u, "PostMessageW", BOOL, HWND, W.UINT, W.WPARAM, W.LPARAM)(hwnd, 0x0010, 0, 0): closed.append(hwnd)
        return True
    def scan():
        _try(lambda: (enum_fn or _enum_windows)(visit), None, Exception)
        return len(closed)
    if verify_proc is not None: return scan() if verify_proc(mo2_pid, mo2_start) else 0
    if not (k32 := _try(_windows_process_api, None, Exception)) or not (h := k32.OpenProcess(0x101000, False, mo2_pid)): return 0
    try:  # held handle: PID cannot be recycled
        mine = _try(lambda: k32.WaitForSingleObject(h, 0) == 0x102 and _process_image_path(k32, h).name.casefold() == "modorganizer.exe" and (mo2_start is None or _process_start_time(k32, h) == mo2_start), False, Exception)
        return scan() if mine else 0
    finally: k32.CloseHandle(h)
@contextlib.contextmanager
def mo2_dialog_guard(proc, *, interval=0.25, close_fn=None):
    if not ((isinstance(subprocess.Popen, type) and isinstance(proc, subprocess.Popen) and os.name == "nt") or close_fn is not None):
        yield
        return
    stop = threading.Event()
    closer = close_fn or (lambda pid: [close_mo2_error_dialogs(p) for p in {pid, *_tasklist_pids(("ModOrganizer.exe",))}])
    def loop():
        while not stop.wait(interval) and (proc.poll() is None or close_fn is None): _try(lambda: closer(proc.pid), None, Exception)
    (t := threading.Thread(target=loop, daemon=True)).start()
    try: yield
    finally:
        stop.set()
        t.join()
        if close_fn is None: _try(lambda: closer(proc.pid))
def _loot_windows(mo2_pid):
    if os.name != "nt": return []
    try:
        processes, owned = _toolhelp_processes(strict=True), {int(mo2_pid)}
        for _ in range(len(processes)):
            if (new := {pid for pid, (parent, _) in processes.items() if parent in owned}) <= owned: break
            owned.update(new)
        watched, result = {pid for pid in owned if pid == int(mo2_pid) or processes.get(pid, (0, ""))[1].casefold() == "loot.exe"}, []
        def visit(u, hwnd):
            pid = DWORD()
            wapi(u, "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD))(hwnd, ctypes.byref(pid))
            if pid.value in watched:
                title, klass = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(128)
                wapi(u, "GetWindowTextW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, title, len(title))
                wapi(u, "GetClassNameW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, klass, len(klass))
                if title.value or klass.value == "#32770":
                    win = {"pid": pid.value, "exe": processes.get(pid.value, (0, ""))[1], "title": title.value[:300], "class": klass.value, "modal": klass.value == "#32770", "visible": bool(wapi(u, "IsWindowVisible", BOOL, HWND)(hwnd))}
                    win["modal"] = win["modal"] or _loot_qt_dialog(win)
                    result.append(win)
        _enum_windows(visit)
        return result[:60]
    except (OSError, AttributeError, ValueError) as exc: return [{"inspection_error": type(exc).__name__}]
class LootCleanupError(RuntimeError): pass
def _loot_cleanup_owned(proc):
    if proc is None: return
    try:
        if proc.poll() is None:
            if (killed := terminate_tree(proc.pid, runner=subprocess.run)).returncode: raise LootCleanupError(f"LOOT owned tree kill failed (exit {killed.returncode}); aborting go")
            proc.wait(timeout=20)
        if proc.poll() is None: raise LootCleanupError("LOOT process still alive after cleanup; aborting go")
    except (OSError, subprocess.SubprocessError) as exc: raise LootCleanupError(f"LOOT owned process cleanup unverified: {type(exc).__name__}; aborting go") from exc
def _loot_view_root(ctx): return ctx.tools / "loot-view"
def _loot_plugin_lines(path, encoding="utf-8-sig"):
    if not path.is_file(): return []
    return [(t.startswith("*"), t.lstrip("*").strip()) for l in path.read_text(encoding=encoding).splitlines() if (t := l.strip()) and not t.startswith("#")]
def _loot_remove_view(root):
    if root.exists(): _modops()._rmtree(root)
def _loot_link(source, target):
    try:
        mode = os.lstat(source).st_mode
        if not stat.S_ISLNK(mode) and mode & stat.S_IWRITE:
            os.link(source, target)
            return 0
    except OSError: pass
    shutil.copy2(source, target)
    os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
    return 1
def _loot_link_requirement_files(ctx, game, data):
    plain = lambda p: p.is_file() and not p.is_symlink()
    copied = 0
    if ctx.game and ctx.game.is_dir():
        for p in sorted(ctx.game.iterdir()):
            if plain(p) and (game / p.name).exists() is False: copied += _loot_link(p, game / p.name)
    sources, target = ([ctx.game / "Data/SKSE/Plugins"] if ctx.game else []) + [ctx.mo2 / "mods" / n / "SKSE/Plugins" for n in ordered_mods(ctx.profile_dir)] + [ctx.mo2 / "overwrite/SKSE/Plugins"], data / "SKSE" / "Plugins"
    for folder in sources:
        if not folder.is_dir(): continue
        for p in sorted(folder.iterdir()):
            if plain(p) and p.suffix.lower() in (".dll", ".ini"):
                target.mkdir(parents=True, exist_ok=True)
                if (dest := target / p.name).exists() or dest.is_symlink():
                    try: dest.unlink()
                    except PermissionError:
                        os.chmod(dest, stat.S_IREAD | stat.S_IWRITE)
                        dest.unlink()
                copied += _loot_link(p, dest)
    return copied
def _loot_seed(ctx):
    visible, listed = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir)), _loot_plugin_lines(ctx.profile_dir / "plugins.txt")
    active, order, implicit = {n.casefold() for on, n in listed if on}, [n for _, n in _loot_plugin_lines(ctx.profile_dir / "loadorder.txt")] + [n for _, n in listed], [n for n in _modops().implicit_game_plugins(ctx) if n.casefold() in visible]
    seen, names = {n.casefold() for n in implicit}, []
    for n in order:
        if (k := n.casefold()) in visible and k not in seen and not k.startswith("modops - "):
            seen.add(k)
            names.append(visible[k]["name"])
    return visible, active, implicit, names
def _loot_build_view(ctx, root):
    _loot_remove_view(root)
    game, data, appdata = root / "game", root / "game" / "Data", root / "appdata"
    data.mkdir(parents=True)
    appdata.mkdir(parents=True)
    visible, active, implicit, names = _loot_seed(ctx)
    copied = sum(_loot_link((f := visible[n.casefold()])["path"], data / f["name"]) for n in [*implicit, *names])
    for fn in ("SkyrimSE.exe", "Skyrim.ccc"):
        if ctx.game and (src := ctx.game / fn).is_file(): _loot_link(src, game / fn)
    copied += _loot_link_requirement_files(ctx, game, data)
    seed = "".join(("*" if n.casefold() in active else "") + n + "\r\n" for n in names).encode("cp1252", "replace")
    atomic_replace_bytes(appdata / "plugins.txt", seed, durable=True)
    return {"root": root, "game": game, "appdata": appdata, "names": names, "seed": seed, "implicit": implicit, "copied_instead_of_linked": copied}
def _loot_apply_order(ctx, view):
    implicit = {n.casefold() for n in view["implicit"]}
    result = [n for _, n in _loot_plugin_lines(view["appdata"] / "plugins.txt", "cp1252") if n.casefold() not in implicit]
    if len(result) != len(view["names"]) or {n.casefold() for n in result} != {n.casefold() for n in view["names"]}: raise ValueError("LOOT plugins.txt readback does not match the seeded plugin set")
    return _loot_write_order(ctx, *_loot_order_texts(ctx, view["implicit"], result))
def _loot_order_texts(ctx, implicit_names, result):
    implicit, profile = {n.casefold() for n in implicit_names}, ctx.profile_dir
    rows = _loot_plugin_lines(profile / "plugins.txt")
    flags = {n.casefold(): on for on, n in rows}
    placed = {n.casefold() for n in result} | implicit
    rest = [(on, n) for on, n in rows if n.casefold() not in placed]
    tail = [n for n in [n for _, n in _loot_plugin_lines(profile / "loadorder.txt")] if n.casefold() not in placed]
    plugins_text = "# Generated by Dragon Break Workshop\n" + "".join(("*" if flags.get(n.casefold(), True) else "") + n + "\n" for n in implicit_names) + "".join(("*" if flags.get(n.casefold()) else "") + n + "\n" for n in result) + "".join(("*" if on else "") + n + "\n" for on, n in rest)
    return plugins_text, "".join(n + "\n" for n in [*implicit_names, *result, *tail])
def _loot_write_order(ctx, plugins_text, order_text):
    profile, order_file, plugins_file = ctx.profile_dir, ctx.profile_dir / "loadorder.txt", ctx.profile_dir / "plugins.txt"
    if order_file.is_file() and order_file.read_bytes() == order_text.encode("utf-8"): return False
    before = plugins_file.read_bytes() if plugins_file.is_file() else None
    _modops().write_text(plugins_file, plugins_text)
    try: _modops().write_text(order_file, order_text)
    except OSError:
        plugins_file.unlink(missing_ok=True) if before is None else atomic_replace_bytes(plugins_file, before)
        raise
    return True
def _loot_real_plugins_file(): return Path(local) / "Skyrim Special Edition" / "plugins.txt" if (local := os.environ.get("LOCALAPPDATA")) else None
def _loot_restore_real(real_file, real_before):
    if real_file is None: return False
    exists = real_file.is_file()
    if real_before is None: return bool(exists and (real_file.unlink() or True))
    if not exists or real_file.read_bytes() != real_before:
        atomic_replace_bytes(real_file, real_before, durable=True)
        return True
    return False
LOOT_RECEIPT, LOOT_RECEIPT_SCHEMA, LOOT_RECEIPT_KEEP = "modops-loot-receipt.json", "modops.loot-receipt.v1", 4
_GAME_ROOT_LOOT_EXTS = frozenset((".exe", ".dll", ".ccc", ".esm", ".esp", ".esl", ".ini", ".bsa"))
_digest = sha256_json
def _loot_inputs(ctx):
    import modops_leveled as lv
    visible, active, implicit, names = _loot_seed(ctx)
    cache_file = ctx.profile_dir / "modops-loot-hashes.json"
    cache = c if isinstance(c := read_json_or(cache_file, {}, encoding="utf-8"), dict) else {}
    before, rows, used = json.dumps(cache, sort_keys=True), [[n, lv.stat_sha256(visible[n.casefold()]["path"], cache)] for n in [*implicit, *names]], {str(visible[n.casefold()]["path"]) for n in [*implicit, *names]}
    folders, found, identity = ([ctx.game / "Data/SKSE/Plugins"] if ctx.game else []) + [ctx.mo2 / "mods" / m / "SKSE/Plugins" for m in ordered_mods(ctx.profile_dir)] + [ctx.mo2 / "overwrite/SKSE/Plugins"], ([ctx.game] if ctx.game else []), []
    for folder in found + folders:
        if not folder.is_dir(): continue
        for path in sorted(folder.iterdir()):
            if not path.is_file() or (path.suffix.lower() not in (_GAME_ROOT_LOOT_EXTS if folder in found else (".dll", ".ini"))): continue
            if path.suffix.lower() == ".ini":
                used.add(str(path))
                identity.append([str(path), lv.stat_sha256(path, cache)])
            elif (info := _try(path.stat, None, OSError)) is not None: identity.append([str(path), info.st_size, info.st_mtime_ns])
    for stale in [k for k in cache if k not in used]: del cache[stale]
    if json.dumps(cache, sort_keys=True) != before: write_json(cache_file, cache)
    return {"seed": _digest([[n, n.casefold() in active] for n in [*implicit, *names]]), "plugins": _digest(rows), "files": _digest(identity), "pins": _digest([LOOT_PIN["sha256"], LOOT_MASTERLIST_PIN["sha256"], LOOT_PRELUDE_PIN["sha256"], LOOT_RECEIPT_SCHEMA])}, implicit, names
def _loot_receipt_entries(ctx):
    data = read_json_or(ctx.profile_dir / LOOT_RECEIPT, encoding="utf-8")
    return data["entries"] if isinstance(data, dict) and data.get("schema") == LOOT_RECEIPT_SCHEMA and isinstance(data.get("entries"), dict) else {}
def loot_reuse(ctx):
    """Reuse the stored PASS when every LOOT input is unchanged."""
    parts, implicit, names = _loot_inputs(ctx)
    state = {"fingerprint": _digest(parts), "parts": parts, "names": {n.casefold() for n in names}}
    entries = _loot_receipt_entries(ctx)
    entry = entries.get(state["fingerprint"])
    if not isinstance(entry, dict):
        last = next(reversed(entries.values()), None) if entries else None
        old = last.get("parts") if isinstance(last, dict) and isinstance(last.get("parts"), dict) else {}
        state["reason"] = "changed: " + ", ".join(k for k in parts if parts[k] != old.get(k)) if old else "no receipt"
        return None, state
    order = entry.get("order")
    if not isinstance(order, list) or not isinstance(entry.get("result"), dict) or len(order) != len(names) or {str(n).casefold() for n in order} != state["names"]:
        state["reason"] = "receipt order does not fit the plugin set"
        return None, state
    plugins_text, order_text = _loot_order_texts(ctx, implicit, order)
    if hashlib.sha256(plugins_text.encode("utf-8")).hexdigest() != entry.get("plugins_sha256") or hashlib.sha256(order_text.encode("utf-8")).hexdigest() != entry.get("loadorder_sha256"):
        state["reason"] = "profile rows differ from the receipted output"
        return None, state
    _loot_write_order(ctx, plugins_text, order_text)
    return {**entry["result"], "status": "PASS", "reused_receipt": state["fingerprint"]}, state
def loot_remember(ctx, state, result):
    """Store a verified PASS; a failed receipt write is not fatal."""
    profile = ctx.profile_dir
    try:
        order = [n for _on, n in _loot_plugin_lines(profile / "loadorder.txt") if n.casefold() in state["names"]]
        if len(order) != len(state["names"]): return
        entries = _loot_receipt_entries(ctx)
        entries.pop(state["fingerprint"], None)
        entries[state["fingerprint"]] = {"parts": state["parts"], "order": order, "plugins_sha256": hash_file(profile / "plugins.txt"), "loadorder_sha256": hash_file(profile / "loadorder.txt"), "result": {k: v for k, v in result.items() if k != "reused_receipt"}}
        write_json(profile / LOOT_RECEIPT, {"schema": LOOT_RECEIPT_SCHEMA, "entries": dict(list(entries.items())[-LOOT_RECEIPT_KEEP:])})
    except (OSError, ValueError): pass
def loot_sort(ctx, *, exe=None, runner=None, provision=True, order_digest=None, clock=None):
    if exe is None:
        if not provision: return {"status": "UNAVAILABLE", "reason": "LOOT executable not provisioned"}
        exe = ensure_loot(ctx)
    root = _loot_view_root(ctx)
    real_file = _loot_real_plugins_file()
    real_before = real_file.read_bytes() if real_file is not None and real_file.is_file() else None
    try: return _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root, real_file, real_before)
    finally:
        for fn, label, arg in ((lambda: _loot_restore_real(real_file, real_before), "real AppData restore", real_file), (lambda: _loot_remove_view(root), "view cleanup", root)):
            _try(fn, exc=OSError, on_err=lambda e, l=label, a=arg: print(f"[loot] {l} failed ({type(e).__name__}): {a}"))
def _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root, real_file, real_before):
    view = _loot_build_view(ctx, root)
    data = ensure_loot_data(ctx, game_path=view["game"], local_path=view["appdata"])
    command, digest, order_file = [str(exe), f"--loot-data-path={data}", f"--game-path={view['game']}", "--game", "Skyrim Special Edition", "--auto-sort"], order_digest or _loot_order_digest, ctx.profile_dir / "loadorder.txt"
    before, hint = digest(order_file), "LOOT cancels auto-sort on any error message; inspect the isolated LOOT log"
    meta = {"version": LOOT_PIN["tag"], "args": command, "timeout_seconds": LOOT_TIMEOUT_SECONDS, "view": {"plugins": len(view["names"]) + len(view["implicit"]), "copied_instead_of_linked": view["copied_instead_of_linked"]}, "masterlist": {"commit": LOOT_MASTERLIST_PIN["commit"], "sha256": LOOT_MASTERLIST_PIN["sha256"]}, "prelude": {"commit": LOOT_PRELUDE_PIN["commit"], "sha256": LOOT_PRELUDE_PIN["sha256"]}, "loadorder_sha256_before": before, "dirty_plugins": [], "missing_requirements": [], "diagnostics_available": False}
    proc, windows, stdout, stderr, failure, signal, poll_state, monotonic = None, [], "", "", None, None, {}, clock or time.monotonic
    atomic_replace_bytes(data / "LOOTDebugLog.txt", b"", make_parents=True, durable=True)
    require_desktop_lease("loot_launch")
    try:
        proc, deadline = (runner or subprocess.Popen)(command, cwd=view["root"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=NO_WINDOW), monotonic() + LOOT_TIMEOUT_SECONDS
        while True:
            if (remaining := deadline - monotonic()) <= 0:
                windows, failure = _loot_windows(proc.pid), f"LOOT TimeoutExpired after {LOOT_TIMEOUT_SECONDS}s; {hint}"
                _loot_cleanup_owned(proc)
                break
            try:
                stdout, stderr = proc.communicate(timeout=min(LOOT_POLL_SECONDS, remaining))
                break
            except subprocess.TimeoutExpired:
                if (signal := _loot_stop_signal(data, windows := _loot_windows(proc.pid), poll_state)):
                    _loot_cleanup_owned(proc)
                    failure = f"LOOT stopped early ({signal['source']}): {signal['message']}; {hint}"
                    break
    except (OSError, subprocess.SubprocessError) as exc:
        windows, failure = (_loot_windows(proc.pid) if proc is not None else []), f"LOOT failed: {type(exc).__name__}; {hint}"
        _loot_cleanup_owned(proc)
    evidence = _loot_log_evidence(data)
    if signal is None: signal = _loot_stop_signal(data, windows)
    if signal and not failure: failure = f"LOOT auto-sort completion cancelled/blocked ({signal['source']}): {signal['message']}"
    result = {**meta, **evidence, "windows": windows, "stdout_tail": (stdout or "")[-1000:], "stderr_tail": (stderr or "")[-1000:], **({"stop_signal": signal} if signal else {})}
    if _loot_restore_real(real_file, real_before): result["real_appdata_plugins_restored"], failure = True, failure or "LOOT wrote the real AppData plugins.txt (restored); local_path not honoured"
    if failure or proc.returncode != 0: return {**result, "status": "FALLBACK", "reason": failure or f"LOOT exited {proc.returncode}; {hint}"}
    markers, out_file = [m for m in LOOT_SORT_COMPLETE_MARKERS if any(m in l for l in evidence["log_tail"])], view["appdata"] / "plugins.txt"
    unverified = lambda why: {**result, "status": "FALLBACK", "reason_code": "UNCHANGED_UNVERIFIED", "reason": f"LOOT exited 0: load order unchanged ({why}); LOOT completion unverified"}
    sorted_ok = {**result, "status": "PASS", "completion_evidence": "verified_loot_debug_marker"}
    if not out_file.is_file(): return unverified("view plugins.txt missing")
    if out_file.read_bytes() == view["seed"]: return sorted_ok if markers else unverified("view plugins.txt unchanged")
    try: applied = _loot_apply_order(ctx, view)
    except (ValueError, OSError) as exc: return {**result, "status": "FALLBACK", "reason": str(exc)}
    if not applied: return sorted_ok if markers else unverified("profile left as it was")
    result["loadorder_sha256_after"] = after = digest(order_file)
    if before is not None and after is not None and before != after: result["completion_evidence"] = "loadorder_sha256_changed"
    elif markers: result["completion_evidence"] = "verified_loot_debug_marker"
    else: return unverified("no confirmed sort marker")
    return {**result, "status": "PASS"}
class GrassSafetyError(OSError): """Grass backup or rollback failed; recover manually."""
def _grass_config(ctx):
    config = _modops().load_json(ctx.catalogue).get("grass_generator", {})
    if config.get("backend") != "fasterngio" or config.get("version") != "1.6": raise ValueError("grass_generator requires the pinned FasterNGIO 1.6 contract")
    for key in ("sha256", "exe_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", config.get(key, "")): raise ValueError(f"grass_generator requires {key}")
    if config.get("url") != "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip": raise ValueError("grass_generator requires the qualified GitHub release URL")
    if config.get("output_mod") != "Grass Cache" or config.get("reject") != "cpu" or config.get("placement") != "vanilla" or config.get("empty_cells") != "write" or config.get("seasons") not in ("auto", "on", "off"): raise ValueError("grass_generator requires Grass Cache, CPU, vanilla and explicit empty/season policy")
    worlds = config.get("worlds")
    if not isinstance(worlds, list) or not worlds or (worlds != ["all"] and (any(not isinstance(w, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,8}", w) for w in worlds) or len({int(w, 16) for w in worlds}) != len(worlds))): raise ValueError("grass_generator worlds must be ['all'] or unique hex FormIDs")
    return config
def _grass_roots(ctx, *, replacement=None):
    roots = [("<game>", ctx.game / "Data")]
    roots.extend((n, ctx.mo2 / "mods" / n) for n in ordered_mods(ctx.profile_dir) if replacement is None or n.casefold() != "grass cache")
    if replacement is not None: roots.append(("Grass Cache", replacement))
    return roots + [("<overwrite>", ctx.mo2 / "overwrite")]
GRASS_HASH_MAX = 64 * 1024
GRASS_ALWAYS_HASH, GRASS_TEXT_ONLY = ("pgpatcher output", "easynpc output", "modops - conflict patch"), ("modops - cht", "modops - face forward", "xlodgen", "texgen", "dyndolod")
def _grass_skip(owner): return owner.casefold().startswith(GRASS_TEXT_ONLY)  # GAP-12: text, face or LOD output never moves GRAS/LAND placement
_GRASS_HASH_CACHE = {}
GRASS_CONSUMER, GRASS_POLICY_KEYS, GRASS_CONSUMER_EDIT, _GRASS_CONFIG_REL = tuple(_SKSE_INI["grass_consumer"]), rows(_SKSE_INI["grass_policy_keys"]), _SKSE_INI["grass_consumer_edit"], _SKSE_INI["grass_config_rel"]
GRASS_FADE, _GRASS_SKSE_FILES = _SKYRIM_INI["grass_fade"], set(_SKSE_INI["grass_skse_files"])
def _grass_ini_values(text): return {k: v[-1] for k, v in _tune_values(text).items()}
def _grass_set_flag(text, section, key, value): return _section_values(text, {(section, key): value})
def _grass_winner(ctx, relative):
    path = _find_config(ctx, relative)
    return ctx.game / 'Data' / relative if path is None and ctx.game is not None and (ctx.game / 'Data' / relative).is_file() else path
def _grass_consumer(ctx):
    sec, key = GRASS_CONSUMER
    path = _grass_winner(ctx, "SKSE/Plugins/GrassControl.ini")
    val = _grass_ini_values(_tune_text(path)[0]).get((sec.casefold(), key.casefold())) if path is not None else None
    return {"file": str(path) if path else None, "target": str(path or ctx.mo2 / "overwrite/SKSE/Plugins/GrassControl.ini"), "key": GRASS_CONSUMER_EDIT, "value": val, "enabled": val is not None and val.casefold() in ("true", "1", "yes", "on")}
def _grass_enable_consumer(ctx, consumer):
    path = Path(consumer["target"])
    if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()): raise ValueError(f"NGIO cache loading is off; edit by hand ({GRASS_CONSUMER_EDIT}): {path}")
    text, enc, bom = _tune_text(path)
    orig = path.read_bytes() if path.is_file() else None
    _tune_snapshot(ctx, [path], None)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_bytes(path, bom + _grass_set_flag(text, *GRASS_CONSUMER, "true").encode(enc))
    return path, orig
GRASS_FADE_KEYS = rows(_SKYRIM_INI["grass_fade_keys"])
def _grass_apply_fade(ctx, value):
    changed = []
    for name, sec, key in GRASS_FADE_KEYS:
        path = ctx.profile_dir / name
        text, enc, bom = _tune_text(path if path.is_file() else ctx.ini / name)
        if _tune_values(text).get((sec.casefold(), key.casefold())) == [value]: continue
        _tune_snapshot(ctx, [path], None)
        atomic_replace_bytes(path, bom + _section_values(text, {(sec, key): value}).encode(enc))
        changed.append(name)
    return changed
def grass_apply_policy(ctx, status):
    """D3: consume the NGIO cache only when it is current; never raises."""
    ready = (status or {}).get("status") in ("PASS", "ALREADY_DONE", "PREGENERATED", "NEEDS_CONSUMER_CONFIG")
    wanted = list(GRASS_POLICY_KEYS) if ready else [("GrassConfig", "Only-load-from-cache", "false")]
    try:
        path = Path(_grass_consumer(ctx)["target"])
        if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()): return {"applied": False, "reason": "GrassControl.ini lives in game Data"}
        text, enc, bom = _tune_text(path)
        have = _grass_ini_values(text)
        fade = _grass_apply_fade(ctx, GRASS_FADE if ready else "7000")
        todo = [(s, k, v) for s, k, v in wanted if (have.get((s.casefold(), k.casefold())) or "").casefold() != v]
        if not todo: return {"applied": True, "ready": ready, "changed": [], "fade": fade}
        for s, k, v in todo: text = _grass_set_flag(text, s, k, v)
        _tune_snapshot(ctx, [path], None)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_replace_bytes(path, bom + text.encode(enc))
        return {"applied": True, "ready": ready, "changed": [k for _, k, _ in todo], "fade": fade}
    except (OSError, ValueError, KeyError, RuntimeError) as exc: return {"applied": False, "reason": f"{type(exc).__name__}: {exc}"[:200]}
def _grass_restore_consumer(path, original): path.unlink(missing_ok=True) if original is None else path.write_bytes(original)
def _grass_consumer_gate(ctx, execute, report):
    if not (consumer := _grass_consumer(ctx))["enabled"]:
        if not execute: return {"status": "NEEDS_CONSUMER_CONFIG", "cache_status": report["status"], "receipt": report["receipt"], "cgid_count": report["cgid_count"], "consumer_config": consumer, "runtime_evidence": "UNVERIFIED", "note": f"NGIO ignores the cache until {GRASS_CONSUMER_EDIT}; run grass --execute to set it"}
        _grass_idle(ctx)
        _grass_enable_consumer(ctx, consumer)
        if not (consumer := _grass_consumer(ctx))["enabled"]: raise ValueError(f"could not enable NGIO cache loading ({GRASS_CONSUMER_EDIT})")
    return {**report, "consumer_config": consumer}
def _grass_walk(root):
    for folder, dirs, files in os.walk(root, followlinks=False):
        here = tuple(p.casefold() for p in Path(folder).relative_to(root).parts)
        keep = {"meshes", "seasons", "skse"} if not here else {"plugins"} if here == ("skse",) else None if here[0] in ("meshes", "seasons") else set()
        dirs[:] = [d for d in dirs if keep is None or d.casefold() in keep]
        for name in dirs:
            if (p := Path(folder) / name).is_symlink() or p.is_junction(): raise ValueError(f"linked grass input directory is not supported: {p}")
        for name in files:
            p, parts = Path(folder) / name, here + (name.casefold(),)
            rel, suf = "/".join(parts), p.suffix.casefold()
            if (suf in (".esp", ".esm", ".esl", ".bsa", ".ini")) if len(parts) == 1 else (suf == ".nif") if parts[0] == "meshes" else (suf == ".ini" and rel != "seasons/serialization.ini") if parts[0] == "seasons" else (rel in _GRASS_SKSE_FILES or rel.endswith("_ngio.ini")): yield rel, p
def _grass_text_sha256(path: Path, *, strip_comments: bool = False, ini: bool = False, drop=()):
    if not path.is_file(): return None
    raw = path.read_bytes()
    if ini:
        text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", "replace")
        fades = {k.casefold() for _, _, k in GRASS_FADE_KEYS}
        vals = sorted([list(k), v] for k, v in _grass_ini_values(text).items() if (k[0] == "grass" and k[1] not in fades) or k == ("general", "ugridstoload"))
        return sha256_json(vals) if vals else None
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")): return sha256_bytes(raw.replace(b"\r\x00\n\x00", b"\n\x00").replace(b"\x00\r\x00\n", b"\x00\n"))
    raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if strip_comments:
        raw = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
        lines = [ln.strip().decode("utf-8", "replace").casefold().encode() for ln in raw.split(b"\n") if ln.strip().startswith(b"*") and ln.strip().lstrip(b"*").decode("utf-8", "replace").casefold() not in drop]
        raw = b"\n".join(lines) + (b"\n" if lines else b"")
    return sha256_bytes(raw)
def _grass_modlist_rows(path: Path):
    if not path.is_file(): return None
    raw = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
    return [r for r in (ln.strip() for ln in raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")) if r[:1] == b"+" and r[1:].strip().lower() != b"grass cache"]
def _grass_modlist_diff(before, after):
    old, new = set(before or ()), set(after or ())
    parts = [sign + row.decode("utf-8", "replace") for sign, rows in (("added ", [r for r in (after or ()) if r not in old]), ("removed ", [r for r in (before or ()) if r not in new])) for row in rows[:5]]
    return "; modlist rows " + ", ".join(f"[{p}]" for p in parts) if parts else ""
def _grass_inputs(ctx, config):
    if ctx.game is None or not (ctx.game / "Data").is_dir(): raise ValueError("grass precache requires game Data")
    if missing := next((n for n in ("modlist.txt", "plugins.txt") if not (ctx.profile_dir / n).is_file()), None): raise ValueError(f"grass precache requires profile {missing}")
    visible, skipped = {}, set()
    for owner, root in _grass_roots(ctx):
        if _grass_skip(owner) and root.is_dir(): skipped |= {p.name.casefold() for p in root.glob("*.es[pml]")}
        if owner.casefold() == "grass cache" or _grass_skip(owner): continue
        if not root.is_dir() and not owner.startswith("<"): raise ValueError(f"enabled grass input mod is missing: {owner}")
        if not root.is_dir(): continue
        for rel, path in _grass_walk(root):
            if path.is_symlink(): raise ValueError(f"linked grass input file is not supported: {path}")
            visible[rel] = (owner, path)
    plugins, files, ckeys = {k.rsplit(".", 1)[0] for k in visible if "/" not in k and k.endswith((".esp", ".esm", ".esl"))}, {}, {(s.casefold(), k.casefold()) for s, k, _ in GRASS_POLICY_KEYS}
    for rel, (owner, path) in sorted(visible.items()):
        if rel == _GRASS_CONFIG_REL:
            if (settings := sorted([list(k), v] for k, v in _grass_ini_values(_tune_text(path)[0]).items() if k not in ckeys)): files[rel] = {"provider": owner.casefold(), "settings": settings}
        elif "/" in rel or not rel.endswith(".ini") or rel[:-4] in plugins or rel.endswith("_ngio.ini"):
            st = path.stat()
            row = {"provider": owner.casefold(), "size": st.st_size}
            if st.st_size <= GRASS_HASH_MAX: row["sha256"] = _modops().sha256(path)
            elif owner.casefold() in GRASS_ALWAYS_HASH:
                stamp = (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino, st.st_dev)
                if (cached := _GRASS_HASH_CACHE.get(str(path))) is None or cached[0] != stamp: cached = _GRASS_HASH_CACHE[str(path)] = (stamp, _modops().sha256(path))
                row["sha256"] = cached[1]
            else: row["mtime_ns"] = st.st_mtime_ns
            files[rel] = row
    sp, implicit = ctx.profile_dir / "settings.ini", {n.casefold() for n in _modops().implicit_game_plugins(ctx)}
    ini_dir = ctx.profile_dir if re.search(r"(?im)^\s*LocalSettings\s*=\s*(true|1)\s*$", sp.read_text(encoding="utf-8-sig") if sp.is_file() else "") else ctx.ini
    profiles = {f"{lbl}/{n}": _grass_text_sha256(root / n, strip_comments=sc, ini=n.endswith(".ini"), drop=implicit | skipped if n == "plugins.txt" else ()) for lbl, root, names, sc in (("profile", ctx.profile_dir, ("plugins.txt",), True), ("ini", ini_dir, ("Skyrim.ini", "SkyrimCustom.ini"), False), ("game", ctx.game, ("Skyrim.ccc", "Skyrim.ini"), False)) for n in names}
    data = {"schema": "modops.grass-inputs.v2", "profile": ctx.profile, "hash_max": GRASS_HASH_MAX, "game": str(ctx.game.resolve()), "ini_dir": str(ini_dir.resolve()), "mods": [m.casefold() for m in ordered_mods(ctx.profile_dir) if m.casefold() != "grass cache" and not _grass_skip(m)], "files": files, "profile_files": profiles, "generator": config}
    return sha256_json(data), data, ini_dir
def _grass_files(root):
    cands, todo = {}, [root := Path(root)]
    if not root.is_dir(): return {}
    for cur in todo:
        with os.scandir(cur) as it: entries = sorted(it, key=lambda x: x.name)
        for e in entries:
            if e.is_symlink() or (getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400 and Path(e.path).is_junction()): raise ValueError(f"linked grass cache is not supported: {e.path}")
            if e.is_dir(follow_symlinks=False): todo.append(Path(e.path))
            elif e.is_file(follow_symlinks=False) and (name := e.name.casefold()).endswith(".cgid") and Path(name).suffix == ".cgid":
                if cur != root or name in cands: raise ValueError("grass cache must have unique flat filenames")
                cands[name] = e.path
    def one(item):
        raw = Path(item[1]).read_bytes()
        if len(raw) < 4 or ((raw[:4] == b"\0" * 4) != (len(raw) == 4)): raise ValueError(f"truncated or invalid empty grass cache: {item[0]}")
        return item[0], {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    if len(cands) < 256: return dict(map(one, cands.items()))
    from concurrent.futures import ThreadPoolExecutor
    items, step = tuple(cands.items()), (len(cands) + 15) // 16
    with ThreadPoolExecutor(max_workers=16) as pool: return {k: v for b in pool.map(lambda s: [one(x) for x in s], (items[i:i + step] for i in range(0, len(items), step))) for k, v in b}
def _grass_completion(folder, log, config):
    worlds, selected, current, final = {}, None, None, None
    for line in log.splitlines():
        if m := re.search(r"\b(\d+) worldspace\(s\) with LAND records", line): selected = int(m[1])
        if m := re.search(r"\bworld (.+?) \(([0-9A-Fa-f]{8})\): (\d+) cell\(s\) -> ", line):
            if (key := m[1].casefold()) in worlds: raise ValueError("duplicate grass world completion")
            current = worlds[key] = {"editor_id": m[1], "formid": int(m[2], 16), "cells": int(m[3]), "passes": [], "pass_count": 0}
        if m := re.search(r"seasons: pass (\d+) of (\d+): (.+?)(?: \(|$)", line):
            if current is None or int(m[1]) != len(current["passes"]) + 1 or current["pass_count"] not in (0, int(m[2])): raise ValueError("inconsistent or incomplete grass season pass list")
            current["pass_count"], _ = int(m[2]), current["passes"].append(m[3].split(", "))
        if m := re.search(r"(?:all (\d+) worldspace\(s\): )?wrote (\d+) file\(s\), skipped (\d+), empty (\d+), failed (\d+),", line):
            if final is not None: raise ValueError("duplicate grass final summary")
            final = tuple(int(x or 1) for x in m.groups())
    if not worlds or final is None: raise ValueError("grass output lacks world/completion evidence")
    if final[0] != len(worlds) or final[2] or final[4]: raise ValueError("grass run skipped or failed files/worlds")
    if (selected != len(worlds)) if config["worlds"] == ["all"] else ({w["formid"] for w in worlds.values()} != {int(w, 16) for w in config["worlds"]}): raise ValueError("grass run did not complete all requested worlds")
    outputs, cells, expected = _grass_files(folder), defaultdict(set), 0
    for name in outputs:
        if not (m := re.fullmatch(r"(.+)x(-?\d+)y(-?\d+)(?:\.(win|spr|sum|aut))?\.cgid", name)) or m[1] not in worlds: raise ValueError(f"unexpected grass cache filename: {name}")
        if (coord := (int(m[2]), int(m[3]))) in cells[(key := (m[1], m[4] or "plain"))]: raise ValueError("duplicate grass cell coordinates")
        cells[key].add(coord)
    for key, world in worlds.items():
        passes = world.pop("passes")
        if len(passes) != world.pop("pass_count"): raise ValueError("missing grass season pass")
        seasons = [s.casefold() for p in passes for s in p] if passes else ["plain"]
        if "plain" not in seasons or len(seasons) != len(set(seasons)) or set(seasons) - {"plain", "win", "spr", "sum", "aut"} or (config["seasons"] == "off" and seasons != ["plain"]): raise ValueError("invalid grass season coverage")
        world["seasons"], base = seasons, cells.get((key, "plain"), set())
        if len(base) != world["cells"] or any(cells.get((key, s), set()) != base for s in seasons): raise ValueError(f"incomplete grass cell/season coverage: {world['editor_id']}")
        if {s for w, s in cells if w == key} - set(seasons): raise ValueError("unexpected grass season files")
        expected += world["cells"] * len(seasons)
    if len(outputs) != expected or final[1] != expected: raise ValueError("grass file count disagrees with world/season coverage")
    return {"worlds": worlds, "files": outputs, "empty_cells": "write", "coverage_source": "pinned generator world/cell and season-pass log"}
def _grass_visible(ctx, replacement=None, known=()):
    visible, seen = {}, dict(known)  # known: (root, files) already hashed by _grass_completion
    for _, root in _grass_roots(ctx, replacement=replacement): visible.update(seen[root] if root in seen else _grass_files(root / "Grass"))
    return visible
def _grass_tool(ctx, config, destination):
    archive = ctx.tools / "downloads" / "FasterNGIO-Windows-1.6.zip"
    _modops().download_verified(config["url"], archive, config["sha256"])
    _modops().extract(archive, destination)
    exe = destination / "FasterNGIO.exe"
    _modops().check_hash(exe, config["exe_sha256"])
    return exe
def _grass_idle(ctx): require_idle("offline grass generation/publication")
_GRASS_SHIM = 'import subprocess, sys\nlog, status, program = sys.argv[1:4]\ntry:\n    with open(log, "wb") as out: code = subprocess.run([program] + sys.argv[4:], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT).returncode\nexcept OSError as error:\n    with open(log, "ab") as out: out.write(("shim could not start the program: %s\\n" % error).encode("utf-8", "replace"))\n    code = 127\nwith open(status, "w") as out: out.write(str(code))\n'
def _toolhelp_processes(*, strict=False):
    table = {}
    if os.name != "nt": return table
    class PE(ctypes.Structure): _fields_ = [("dwSize", DWORD), ("cntUsage", DWORD), ("th32ProcessID", DWORD), ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", DWORD), ("cntThreads", DWORD), ("th32ParentProcessID", DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", DWORD), ("szExeFile", W.WCHAR * 260)]
    try:
        k = _k32()
        snap = wapi(k, "CreateToolhelp32Snapshot", HANDLE, DWORD, DWORD)(0x2, 0)
        if not snap or snap == ctypes.c_void_p(-1).value:
            if strict: raise ctypes.WinError(ctypes.get_last_error())
            return table
        first, nxt = wapi(k, "Process32FirstW", BOOL, HANDLE, ctypes.POINTER(PE)), wapi(k, "Process32NextW", BOOL, HANDLE, ctypes.POINTER(PE))
        try:
            entry = PE(dwSize=ctypes.sizeof(PE))
            ctypes.set_last_error(0)
            ok = first(snap, ctypes.byref(entry))
            while ok:
                table[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID), str(entry.szExeFile))
                ok = nxt(snap, ctypes.byref(entry))
            if strict and ctypes.get_last_error() != 18: raise ctypes.WinError(ctypes.get_last_error())
        finally: wapi(k, "CloseHandle", BOOL, HANDLE)(snap)
    except (OSError, ValueError, AttributeError, TypeError):
        if strict: raise
    return table
def _windows_process_parents(): return {pid: ppid for pid, (ppid, _) in _toolhelp_processes(strict=True).items()}
def _windows_process_api():
    k, h, dw, b = _k32(), HANDLE, DWORD, BOOL
    for name, res, args in (("OpenProcess", h, (dw, b, dw)), ("CloseHandle", b, (h,)), ("WaitForSingleObject", dw, (h, dw)), ("TerminateProcess", b, (h, W.UINT)), ("GetProcessTimes", b, (h,) + (ctypes.POINTER(W.FILETIME),) * 4), ("QueryFullProcessImageNameW", b, (h, dw, W.LPWSTR, ctypes.POINTER(dw)))): wapi(k, name, res, *args)
    return k
def _process_times(kernel, handle):
    times = [W.FILETIME() for _ in range(4)]
    if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)): raise ctypes.WinError(ctypes.get_last_error())
    return tuple((s.dwHighDateTime << 32) | s.dwLowDateTime for s in times)
def _process_lifetime(kernel, handle): return _process_times(kernel, handle)[:2]
def _process_start_time(kernel, handle): return _process_lifetime(kernel, handle)[0]
def _process_image_path(kernel, handle):
    name = ctypes.create_unicode_buffer(32768)
    size = DWORD(len(name))
    if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)): raise ctypes.WinError(ctypes.get_last_error())
    return Path(name.value).resolve()
class ManagedSkyrimProcess:
    """Bind cleanup to a Skyrim process descended from the MO2 Popen."""
    def __init__(self, mo2, game_dir):
        self.mo2, self._game = mo2, (Path(game_dir) / "SkyrimSE.exe").resolve()
        self.pid, self._handle, self._kernel, self._descendants = None, None, _windows_process_api(), {}
        self._lock, self._watch_stop = threading.Lock(), threading.Event()
        self._watcher = threading.Thread(target=self._watch_lineage, daemon=True)
        self._watcher.start()
    def _watch_lineage(self):
        while not self._watch_stop.is_set():
            try:
                with self._lock:
                    if self._watch_stop.is_set(): return
                    self._capture_lineage()
            except OSError: pass
            self._watch_stop.wait(0.025)
    def _capture_lineage(self):
        children = defaultdict(list)
        for pid, parent in _windows_process_parents().items():
            if pid != self.mo2.pid and pid not in self._descendants: children[parent].append(pid)
        pending = [(self.mo2.pid, int(self.mo2._handle)), *self._descendants.items()]
        while pending:
            parent, parent_handle = pending.pop()
            for pid in children.get(parent, ()):
                if not (handle := self._kernel.OpenProcess(0x101000, False, pid)): continue
                try:
                    if _windows_process_parents().get(pid) != parent or (parent_state := self._kernel.WaitForSingleObject(parent_handle, 0)) not in (0, 0x102): continue
                    child_time, (parent_time, parent_exit) = _process_start_time(self._kernel, handle), _process_lifetime(self._kernel, parent_handle)
                    if parent_time < child_time and (parent_state == 0x102 or child_time <= parent_exit):
                        self._descendants[pid], handle = handle, None
                        pending.append((pid, self._descendants[pid]))
                except OSError: continue
                finally:
                    if handle is not None: self._kernel.CloseHandle(handle)
    def observe(self, pids):
        if not pids: return
        with self._lock:
            if self._watch_stop.is_set(): return
            if not pids <= self._descendants.keys(): self._capture_lineage()
            for pid in sorted(pids & self._descendants.keys()):
                if not (handle := self._kernel.OpenProcess(0x101001, False, pid)): continue
                try:
                    if _process_start_time(self._kernel, handle) == _process_start_time(self._kernel, self._descendants[pid]) and _process_image_path(self._kernel, handle) == self._game and self._kernel.WaitForSingleObject(handle, 0) == 0x102:
                        self.pid, self._handle, handle = pid, handle, None
                        return self._watch_stop.set()
                except OSError: continue
                finally:
                    if handle is not None: self._kernel.CloseHandle(handle)
    def launch_identities(self): return {"mo2": {"pid": self.mo2.pid, "start_filetime": _process_start_time(self._kernel, int(self.mo2._handle))}, "game": {"pid": self.pid, "start_filetime": _process_start_time(self._kernel, self._handle)} if self._handle is not None else None}
    def diagnostic_identity(self, pids):
        if self._handle is None or pids != {self.pid} or self._kernel.WaitForSingleObject(self._handle, 0) != 0x102: raise SkyrimOwnershipError("Owned Skyrim process no longer uniquely available for diagnostics")
        return self.pid, _process_start_time(self._kernel, self._handle)
    def stop(self):
        if self._handle is None: return
        if self._kernel.WaitForSingleObject(self._handle, 0) == 0x102 and not self._kernel.TerminateProcess(self._handle, 1) and self._kernel.WaitForSingleObject(self._handle, 0) != 0: raise ctypes.WinError(ctypes.get_last_error())
        if self._kernel.WaitForSingleObject(self._handle, 10000) != 0: raise OSError("Owned Skyrim process did not exit")
    def close(self):
        self._watch_stop.set()
        self._watcher.join()
        with self._lock:
            for handle in [*self._descendants.values(), *([self._handle] if self._handle is not None else ())]: self._kernel.CloseHandle(handle)
            self._descendants.clear()
            self._handle = None
def _grass_windows_descendant_handles(root_pid):
    kernel, parents, handles, times, seen = _windows_process_api(), _windows_process_parents(), [], {}, set()
    if root := kernel.OpenProcess(0x1000, False, root_pid):
        if (t := _try(lambda: _process_start_time(kernel, root)), kernel.CloseHandle(root))[0] is not None: times[root_pid] = t
    try:
        while todo := [(i, q) for i, q in parents.items() if q in times and i not in seen and not seen.add(i)]:
            for pid, p in todo:
                if not (h := kernel.OpenProcess(0x00101001, False, pid)) and ctypes.get_last_error() not in (5, 87): raise ctypes.WinError(ctypes.get_last_error())
                try:
                    if h and _windows_process_parents().get(pid) == p and (t := _process_start_time(kernel, h)) >= times[p]: times[pid], _, h = t, handles.append(h), None
                finally: h and kernel.CloseHandle(h)
    except BaseException:
        for h in handles: kernel.CloseHandle(h)
        raise
    return kernel, handles
def stop_windows_tree(proc, *, drain=False, descendants_fn=None, terminate_fn=None):
    """Return once the owned process and captured children exit."""
    wait_fn, term_fn, alive = ((lambda: proc.communicate(timeout=30)) if drain else (lambda: proc.wait(timeout=30))), (terminate_fn or terminate_tree), proc.poll() is None
    try: kernel, children = (descendants_fn or _grass_windows_descendant_handles)(proc.pid)
    except BaseException:
        if alive:
            term_fn(proc.pid, runner=subprocess.run, timeout=20)
            wait_fn()
        raise
    try:
        if alive: proc.kill()
        if alive and type(proc).__name__ == "Popen": children += (descendants_fn or _grass_windows_descendant_handles)(proc.pid)[1]
        for child in children:
            if (res := kernel.WaitForSingleObject(child, 0)) == 0x102:
                if not kernel.TerminateProcess(child, 1) and ctypes.get_last_error() != 5: raise ctypes.WinError(ctypes.get_last_error())
            elif res != 0: raise RuntimeError("cannot inspect timed-out descendant")
        if alive: _try(lambda: term_fn(proc.pid, runner=subprocess.run, timeout=20), None, (OSError, subprocess.TimeoutExpired))
        wait_fn()
        deadline = time.monotonic() + 30
        for child in children:
            if kernel.WaitForSingleObject(child, max(0, int((deadline - time.monotonic()) * 1000))) != 0: raise RuntimeError("timed-out descendant did not exit")
    finally:
        for child in children: kernel.CloseHandle(child)
def _grass_stop_windows_tree(proc): return stop_windows_tree(proc, drain=True)
def _grass_run(ctx, exe, arguments, timeout_seconds, run):
    import contextlib
    from modops_worldqa import ProfileFile, RestoreFailed
    try:
        with contextlib.ExitStack() as stack:
            for name in ("modlist.txt", "plugins.txt", "loadorder.txt", "Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini"): stack.enter_context(ProfileFile(ctx.profile_dir / name))
            return _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run)
    except RestoreFailed as exc: raise GrassSafetyError(str(exc)) from exc
_GRASS_STALL_S, _GRASS_POLL_S, _GRASS_RESTARTS, _GrassStall = 300.0, 30.0, 5, type("_GrassStall", (ValueError,), {})
def _grass_wait(proc, out, deadline):
    last, since = -1, time.monotonic()
    while True:
        try: return proc.communicate(timeout=max(0.1, min(_GRASS_POLL_S if out else deadline, deadline - time.monotonic())))[0]
        except subprocess.TimeoutExpired:
            if (now := time.monotonic()) >= deadline or out is None: raise
            if (n := sum(len(f) for _, _, f in os.walk(out))) != last: last, since = n, now
            elif now - since >= _GRASS_STALL_S: raise _GrassStall(f"FasterNGIO hung {_GRASS_STALL_S:.0f}s at {n} file(s)")
def _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run):
    import sys
    shim, log, status = run / "grass-shim.py", run / "fasterngio.log", run / "fasterngio.exit"
    shim.write_text(_GRASS_SHIM, encoding="utf-8", newline="\n")
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline([str(shim), str(log), str(status), str(exe), *arguments]), sys.executable]
    options, deadline, out = ({} if os.name == "nt" else {"start_new_session": True}), time.monotonic() + timeout_seconds, Path(arguments[arguments.index("--out") + 1]) if "--out" in arguments else None
    for attempt in range(_GRASS_RESTARTS + 1):
        status.unlink(missing_ok=True), require_desktop_lease("grass_run_launch")
        proc = subprocess.Popen(command, cwd=ctx.mo2, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **options)
        try:
            with mo2_dialog_guard(proc): stdout = _grass_wait(proc, out, deadline)
            break
        except BaseException as exc:
            if os.name == "nt": _grass_stop_windows_tree(proc)
            else: _try(lambda: os.killpg(proc.pid, signal.SIGKILL), None, ProcessLookupError), proc.communicate(timeout=30)
            if not isinstance(exc, _GrassStall) or attempt == _GRASS_RESTARTS: raise
            await_helpers_exit(), print(f"[grass] {exc}; retry {attempt + 1}/{_GRASS_RESTARTS}", flush=True), shutil.rmtree(out), out.mkdir()
            if time.monotonic() >= deadline: raise
    if proc.returncode: raise ValueError(f"MO2 run failed {proc.returncode}: {stdout[-500:]}")
    output = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    try: code = int(status.read_text(encoding="ascii").strip())
    except (OSError, ValueError) as exc: raise ValueError("FasterNGIO via MO2 left no exit receipt; " f"MO2 said: {stdout[-300:]!r}; log tail: {output[-300:]!r}") from exc
    if code: raise ValueError(f"FasterNGIO exited {code}: {output[-500:]}")
    return output
def grass_precache(ctx, *, execute=False, timeout_seconds=3600):
    from modops_worldqa import restore_stale_overrides
    try: restore_stale_overrides(ctx.profile_dir)
    except OSError as exc: raise GrassSafetyError(f"stale override not restored: {exc}") from exc
    try:
        config = _grass_config(ctx)
        fingerprint, inputs, ini_dir = _grass_inputs(ctx, config)
    except (OSError, ValueError) as exc:
        if execute: raise ValueError(f"grass precache unavailable: {exc}") from exc
        return {"status": "NEEDS_PRECACHE", "note": str(exc)}
    for name in reversed(ordered_mods(ctx.profile_dir)):
        root = ctx.mo2 / "mods" / name
        receipt = root / ".modops-grass.json"
        try:
            old = _modops().load_json(receipt)
            if old.get("schema") != "modops.grass-cache.v1" or old.get("status") != "COMPLETE" or old.get("input_fingerprint") != fingerprint: continue
            actual = _grass_completion(root / "Grass", (root / ".modops-grass.log").read_text(encoding="utf-8"), config)
            if actual != old.get("completeness") or _grass_visible(ctx, known=((root, actual["files"]),)) != actual["files"]: continue
            report = {"status": "ALREADY_DONE" if name.casefold() == "grass cache" else "PREGENERATED", "receipt": str(receipt), "cgid_count": len(actual["files"]), "runtime_evidence": "UNVERIFIED"}
        except (OSError, ValueError, TypeError, KeyError): continue
        return _grass_consumer_gate(ctx, execute, report)
    if not execute: return {"status": "NEEDS_PRECACHE", "note": "No enabled cache matches current inputs and completeness evidence; run grass --execute."}
    if timeout_seconds <= 0: raise ValueError("grass timeout must be positive")
    _grass_idle(ctx)
    (work := ctx.mo2 / "modops").mkdir(parents=True, exist_ok=True)
    lock = work / ".grass-generation.lock"
    try: lock.open("x").close()
    except FileExistsError as exc: raise ValueError("grass generation already owned; inspect stale lock before retrying") from exc
    try:
        with inherited_temp_dir(work, "grass-") as run:
            staged, out = run / "Grass Cache", run / "Grass Cache" / "Grass"
            out.mkdir(parents=True)
            try: snapshot = _modops().snapshot(ctx, mods=["Grass Cache"])
            except Exception as exc: raise GrassSafetyError(f"grass snapshot failed: {exc}") from exc
            exe = _grass_tool(ctx, config, run / "tool")
            args = ["--data", str(ctx.game / "Data"), "--plugins", str(ctx.profile_dir / "plugins.txt"), "--out", str(out), "--world", ",".join(config["worlds"]), "--reject", "cpu", "--placement", "vanilla", "--game-ini-dir", str(ini_dir), "--write-empty-cells", "--seasons", config["seasons"]]
            rows_before = _grass_modlist_rows(ctx.profile_dir / "modlist.txt")
            log = _grass_run(ctx, exe, args, timeout_seconds, run)
            await_helpers_exit(timeout_s=30.0)
            complete = _grass_completion(out, log, config)
            after, after_inputs, _ = _grass_inputs(ctx, config)
            if after != fingerprint:
                moved = sorted([k for p in ("files", "profile_files") for k in set(inputs[p]) | set(after_inputs[p]) if inputs[p].get(k) != after_inputs[p].get(k)] + [k for k in set(inputs) | set(after_inputs) if k not in ("files", "profile_files") and inputs.get(k) != after_inputs.get(k)])
                raise ValueError("grass inputs changed during generation; old cache retained" + (f" (changed: {', '.join(moved[:5])})" if moved else "") + _grass_modlist_diff(rows_before, _grass_modlist_rows(ctx.profile_dir / "modlist.txt")))
            _grass_idle(ctx)
            if _grass_visible(ctx, replacement=staged, known=((staged, complete["files"]),)) != complete["files"]: raise ValueError("other enabled/Overwrite caches would pollute the generated cache")
            _modops().write_text(staged / ".modops-grass.log", log)
            consumer = _grass_consumer(ctx)
            _modops().write_json(staged / ".modops-grass.json", {"schema": "modops.grass-cache.v1", "status": "COMPLETE", "at": dt.datetime.now(dt.timezone.utc).isoformat(), "input_fingerprint": fingerprint, "inputs": inputs, "completeness": complete, "runtime_evidence": "UNVERIFIED", "consumer_config": {"requires": GRASS_CONSUMER_EDIT, "file": consumer["file"], "target": consumer["target"], "previous": consumer["value"], "enabled_by_publication": not consumer["enabled"]}})
            target, previous, modlist = ctx.mo2 / "mods" / "Grass Cache", run / "previous", ctx.profile_dir / "modlist.txt"
            before, config_undo = modlist.read_bytes(), None
            try:
                _swap_dir(staged, target, previous)
                _modops().write_text(modlist, "+Grass Cache\n" + "".join(l for l in before.decode("utf-8-sig").splitlines(keepends=True) if not (l[:1] in ("+", "-") and l[1:].strip().casefold() == "grass cache")))
                if not consumer["enabled"]: config_undo = _grass_enable_consumer(ctx, consumer)
            except BaseException as publication_error:
                try:
                    if staged.parent.exists() and target.exists() and not staged.exists(): shutil.rmtree(target)
                    if previous.exists(): previous.rename(target)
                    if config_undo is not None: _grass_restore_consumer(*config_undo)
                    if modlist.read_bytes() != before: modlist.write_bytes(before)
                except Exception as rollback_error: raise GrassSafetyError(f"grass publication failed: {publication_error}; rollback failed: {rollback_error}") from rollback_error
                raise
            return {"status": "PASS", "receipt": str(target / ".modops-grass.json"), "cgid_count": len(complete["files"]), "snapshot": str(snapshot), "consumer_config": _grass_consumer(ctx), "runtime_evidence": "UNVERIFIED"}
    finally: lock.unlink()
MAX_LAUNCHES = 3
def crash_suspects(text):
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.search(r"(?i)probable call stack|call stack", l)), 0)
    result, skip = {"modules": [], "plugins": [], "first_module": None}, {"skyrimse.exe", "kernel32.dll", "ntdll.dll", "kernelbase.dll", "ucrtbase.dll", "vcruntime140.dll"}
    for line in lines[start:start + 180]:
        result['modules'].extend(dll for dll in re.findall('(?i)\\b[A-Za-z0-9_.-]+\\.(?:dll|exe)\\b', line) if dll.casefold() not in skip and dll not in result['modules'])
        for plugin in re.findall(r"(?i)\b[A-Za-z0-9_. -]+\.(?:esp|esm|esl)\b", line):
            if (p := plugin.strip()) not in result["plugins"]: result["plugins"].append(p)
    result["first_module"] = next(iter(result["modules"]), None)
    return result
def latest_crash(ctx, *, after=None):
    roots = ([Path(os.environ["MODOPS_CRASH_DIR"])] if os.environ.get("MODOPS_CRASH_DIR") else []) + [ctx.ini / "SKSE", ctx.mo2 / "overwrite" / "SKSE"]
    paths = [p for root in roots if root.is_dir() for p in root.glob("crash-*.log") if p.is_file() and (after is None or p.stat().st_mtime >= after)]
    if not paths: return None
    newest = max(paths, key=lambda p: p.stat().st_mtime)
    return {"log": str(newest), "mtime": newest.stat().st_mtime, "suspects": crash_suspects(newest.read_text(encoding="utf-8", errors="replace"))}
def _enabled_mod_names(profile: Path):
    return ordered_mods(profile)
def _set_mods(ctx, enabled):
    keep = {name.casefold() for name in enabled}
    items = profile_mods(ctx.profile_dir)
    _modops().write_text(ctx.profile_dir / "modlist.txt", "# Dragon Break Workshop QA isolation\n" + "".join(("+" if name.casefold() in keep else "-") + name + "\n" for name, _ in items))
def _sync_active_plugins_after_isolation(ctx):
    from modops_compat import _inventory, _text
    inventory, path = _inventory(ctx), ctx.profile_dir / "plugins.txt"
    lines = _text(path, inventory["unreadable"]).splitlines()
    if any(e["scope"] in ("provider", "provider_file") or e["mod"] == "<profile evidence>" for e in inventory["unreadable"]): return 0
    visible, output = inventory["plugins"], []
    output = [l[1:] if l.startswith("*") and l[1:].strip().casefold() not in visible else l for l in lines]
    changed = sum(a != b for a, b in zip(lines, output))
    if changed: _modops().write_text(path, "\n".join(output) + "\n")
    return changed
def _qa_save_preflight(ctx, qa_save):
    settings = ctx.profile_dir / "settings.ini"
    contents = settings.read_text(encoding="utf-8-sig") if settings.is_file() else ""
    if not re.search(r"(?im)^\s*LocalSaves\s*=\s*true\s*$", contents): raise ValueError("soak requires MO2 LocalSaves=true (no formal saves)")
    return None
def _tasklist_pids(names, *, runner=None, windows=None):
    if not ((os.name == "nt") if windows is None else windows): return set()
    if (names := tuple(names)) and runner is None and windows is None and getattr(subprocess.run, "__module__", "") == "subprocess":
        wanted = {str(n).casefold() for n in names if n}
        try: return {pid for pid, (_, exe) in _toolhelp_processes(strict=True).items() if exe.casefold() in wanted}
        except (OSError, ValueError, AttributeError, TypeError): pass
    runner, found = runner or subprocess.run, set()
    for name in names:
        info = runner(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15, check=False, creationflags=NO_WINDOW)
        if info.returncode: raise ValueError(f"unable to enumerate {name} process IDs")
        for row in csv.reader((info.stdout or "").splitlines()):
            if len(row) >= 2 and row[0].casefold() == name.casefold() and row[1].isdigit(): found.add(int(row[1]))
    return found
def skyrim_pids(*, runner=None, windows=None):
    """Current Skyrim PIDs; never infer ownership from a name."""
    return _tasklist_pids(("SkyrimSE.exe",), runner=runner, windows=windows)
def skyrim_process_details(pids, *, runner=None, windows=None):
    """Evidence for Skyrim PIDs: parent, start time, path and command line."""
    wanted = sorted({int(p) for p in pids if isinstance(p, int) and p > 0})
    if not ((os.name == "nt") if windows is None else windows) or not wanted: return []
    if (rows := _ps_json("Get-CimInstance Win32_Process | Where-Object {@(" + ",".join(map(str, wanted)) + ") -contains $_.ProcessId} | Select-Object ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine | ConvertTo-Json -Compress", runner=runner, timeout=20)) is None: return [{"ProcessId": p, "detail": "UNAVAILABLE"} for p in wanted]
    found = {r.get("ProcessId"): r for r in ([rows] if isinstance(rows, dict) else rows) if isinstance(r, dict)}
    return [found.get(p, {"ProcessId": p, "detail": "ALREADY_EXITED"}) for p in wanted]
def helper_processes_alive(names=("FasterNGIO.exe",), *, runner=None, windows=None):
    """PIDs of owned offline helpers (never Skyrim)."""
    return _tasklist_pids(names, runner=runner, windows=windows)
def await_helpers_exit(names=("FasterNGIO.exe",), *, timeout_s=20.0, runner=None, windows=None, clock=None, sleep=None):
    """Prove the offline helper has exited; raises ValueError when it has not."""
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    deadline = clock() + timeout_s
    while (alive := helper_processes_alive(names, runner=runner, windows=windows)):
        if clock() >= deadline: raise ValueError("offline helper still running before the verify launch: " + ", ".join(map(str, sorted(alive))))
        sleep(0.5)
    return True
def _win_terminate_pid(pid):
    kernel = _windows_process_api()
    if not (h := kernel.OpenProcess(0x00100001, False, pid)): return False
    try:
        if kernel.WaitForSingleObject(h, 0) == 0x102: kernel.TerminateProcess(h, 1)
        return kernel.WaitForSingleObject(h, 15000) == 0
    finally: kernel.CloseHandle(h)
def stop_owned_skyrim(started_after, *, runner=None, windows=None):
    """Stop only PIDs absent before the automation started."""
    if not ((os.name == "nt") if windows is None else windows): return []
    live = runner is None and windows is None
    pids = sorted((skyrim_pids() if live else skyrim_pids(runner=runner, windows=True)) - set(started_after))
    run, out = runner or subprocess.run, []
    for pid in pids:
        if pid <= 0: continue
        ok = terminate_tree(pid, runner=run, text=True, timeout=20).returncode == 0
        if live and (not ok or pid in skyrim_pids()): ok = _win_terminate_pid(pid) or pid not in skyrim_pids()
        if ok: out.append(pid)
    return out
def _skyrim_dialog_match():
    if os.name != "nt": return None, None
    pids, found = set(skyrim_pids()), []
    def visit(u, hwnd):
        pid = DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not found and pid.value in pids and u.IsWindowVisible(hwnd):
            buf, cls = ctypes.create_unicode_buffer(260), ctypes.create_unicode_buffer(64)
            u.GetWindowTextW(hwnd, buf, 260)
            u.GetClassNameW(hwnd, cls, 64)
            if (low := buf.value.lower()).endswith(".dll") or low.startswith("skse plugin loader") or cls.value == "#32770": found.append((hwnd, buf.value or "(untitled dialog)"))
    _enum_windows(visit)
    return found[0] if found else (None, None)
def skyrim_dll_dialog():
    """Title of a visible SkyrimSE window named after a DLL."""
    return _skyrim_dialog_match()[1]
def dialog_text_from_children(children):
    return "\n".join(" ".join(str(t).split()) for c, t in children if str(c).casefold() in ("static", "edit", "richedit20w") and str(t).strip())
def skyrim_dll_dialog_text():
    """Body text of the blocking SkyrimSE dialog, or ""."""
    if os.name != "nt": return ""
    u = ctypes.windll.user32
    try:
        if not (hwnd := _skyrim_dialog_match()[0]): return ""
        out = []
        @ctypes.WINFUNCTYPE(BOOL, HWND, W.LPARAM)
        def visit_child(child, _):
            cls, buf, res = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(4096), ctypes.c_size_t()
            u.GetClassNameW(child, cls, 64)
            u.SendMessageTimeoutW(child, 0x000D, 4096, buf, 0x2, 500, ctypes.byref(res))
            out.append((cls.value, buf.value))
            return True
        u.EnumChildWindows(hwnd, visit_child, 0)
        return dialog_text_from_children(out)
    except OSError: return ""
def _dialog_dlls(ctx, title):
    if not title.lower().startswith("skse plugin loader"): return [title]
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    return sorted(set(re.findall(r"(?m)^plugin (\S+\.dll) \(.*\) (?:must be recompiled|reported as incompatible|disabled)", text)))
MENU_TIMEOUT, STALL_PROBE_AT, STALL_SECOND_PROBE_AFTER, START_COMMAND, MENU_SETTLE = 900, 300, 45, None, 3
def _process_cpu_seconds(pid):
    if os.name != "nt": return None
    try:
        if not (handle := (k32 := _windows_process_api()).OpenProcess(0x1000, False, int(pid))): return None
        try: return sum(_process_times(k32, handle)[2:]) / 1e7
        finally: k32.CloseHandle(handle)
    except Exception: return None
FOCUS_UNSAFE_EXES = frozenset({"consent.exe", "logonui.exe", "winlogon.exe", "lockapp.exe", "taskmgr.exe", "systemsettings.exe", "shellexperiencehost.exe", "searchhost.exe", "textinputhost.exe", "smartscreen.exe", "explorer.exe", "dwm.exe", "credentialuibroker.exe", "applicationframehost.exe",})
def _window_pid(hwnd):
    if os.name != "nt" or not hwnd: return None
    owner = DWORD()
    return int(owner.value) if wapi(_u32(), "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD))(hwnd, ctypes.byref(owner)) and owner.value else None
def _foreground_hwnd():
    return (wapi(_u32(), "GetForegroundWindow", HWND)() or None) if os.name == "nt" else None
def _skyrim_hwnd(pid):
    if os.name != "nt" or not isinstance(pid, int) or pid <= 0: return None
    found = []
    def visit(u, hwnd):
        if _window_pid(hwnd) == pid and wapi(u, "IsWindowVisible", BOOL, HWND)(hwnd):
            cls, rect = ctypes.create_unicode_buffer(64), W.RECT()
            if wapi(u, "GetClassNameW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, cls, len(cls)) and cls.value != "#32770" and wapi(u, "GetWindowRect", BOOL, HWND, ctypes.POINTER(W.RECT))(hwnd, ctypes.byref(rect)) and (area := (rect.right - rect.left) * (rect.bottom - rect.top)) > 0: found.append((area, int(hwnd)))
    _enum_windows(visit)
    return max(found)[1] if found else None
def _foreground_window_info():
    result = {"hwnd": (hwnd := _foreground_hwnd()), "pid": None, "exe": None, "class": None, "title": None}
    if os.name != "nt" or not hwnd: return result
    result["pid"] = _window_pid(hwnd)
    try:
        u, cls, title = _u32(), ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(260)
        if wapi(u, "GetClassNameW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, cls, len(cls)): result["class"] = cls.value
        if wapi(u, "GetWindowTextW", ctypes.c_int, HWND, W.LPWSTR, ctypes.c_int)(hwnd, title, len(title)): result["title"] = title.value or None
        if result["pid"] and (h := (k32 := _windows_process_api()).OpenProcess(0x1000, False, result["pid"])):
            try: result["exe"] = _process_image_path(k32, h).name.casefold()
            finally: k32.CloseHandle(h)
    except (OSError, ValueError, AttributeError, TypeError): pass
    return result
def _process_table(): return {pid: (ppid, exe.casefold()) for pid, (ppid, exe) in _toolhelp_processes().items()}
def process_ancestry(pid, *, table=None, depth=3, limit=12):
    """Window owner pid, parent pid/exe and descendants."""
    live, table = table is None, (_process_table() if table is None else table)
    info = {"pid": pid, "ppid": None, "exe": None, "parent_exe": None, "children": []}
    if not isinstance(pid, int) or pid not in table: return info
    ppid, exe = table[pid]
    info.update(ppid=ppid, exe=exe, parent_exe=(table.get(ppid) or (None, None))[1])
    frontier, seen = [(pid, 0)], {pid}
    while frontier and len(info["children"]) < limit:
        parent, level = frontier.pop(0)
        if level >= depth: continue
        for child, (cparent, cexe) in sorted(table.items()):
            if cparent == parent and child not in seen:
                seen.add(child)
                if len(info["children"]) < limit: info["children"].append({"pid": child, "ppid": cparent, "exe": cexe})
                frontier.append((child, level + 1))
    if live:
        lines = _process_cmdlines([pid] + [child["pid"] for child in info["children"]])
        info["cmdline"] = lines.get(pid)
        for child in info["children"]: child["cmdline"] = lines.get(child["pid"])
    return info
def _process_cmdlines(pids, timeout=6.0):
    if not (pids := [p for p in pids if isinstance(p, int)]): return {}
    script = "Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={p}" for p in pids) + "' | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"
    r = _try(lambda: run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout=timeout), None, (OSError, subprocess.SubprocessError, ValueError))
    return {int(pid): text.strip()[:500] for line in (r.stdout or "").splitlines() for pid, _, text in (line.partition("\t"),) if pid.strip().isdigit()} if r else {}
def _last_input_tick():
    if os.name != "nt": return None
    class LASTINPUTINFO(ctypes.Structure): _fields_ = [("cbSize", W.UINT), ("dwTime", DWORD)]
    u = _u32()
    u.GetLastInputInfo.argtypes, u.GetLastInputInfo.restype = (ctypes.POINTER(LASTINPUTINFO),), BOOL
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    return int(info.dwTime) if u.GetLastInputInfo(ctypes.byref(info)) else None
def _tick_ms(): return int(wapi(_k32(), "GetTickCount", ctypes.c_uint32)()) if os.name == "nt" else None
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
@contextlib.contextmanager
def display_awake(*, kernel32=None):
    if os.name != "nt" and kernel32 is None:
        yield False
        return
    fn = _try(lambda: wapi(kernel32 if kernel32 is not None else _k32(), "SetThreadExecutionState", ctypes.c_uint32, ctypes.c_uint32), None, (OSError, AttributeError, TypeError, ValueError))
    prev = _try(lambda: fn(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED), 0, (OSError, AttributeError, TypeError, ValueError)) if fn is not None else 0
    try: yield bool(prev)
    finally:
        if prev and fn is not None: _try(lambda: fn(prev | ES_CONTINUOUS), 0, (OSError, AttributeError, TypeError, ValueError))
def desktop_isolation_status(*, user32=None, kernel32=None):
    """Thread/input desktop names; is this thread off the input desktop?"""
    if os.name != "nt" and user32 is None and kernel32 is None: return {"thread_desktop": None, "input_desktop": None, "isolated": None}
    td, inp, inp_h = None, None, None
    try:
        u, k = user32 if user32 is not None else _u32(), kernel32 if kernel32 is not None else _k32()
        dw, h_t = DWORD, HANDLE
        tid_fn, td_fn = wapi(k, "GetCurrentThreadId", dw), wapi(u, "GetThreadDesktop", h_t, dw)
        open_in, close_d = wapi(u, "OpenInputDesktop", h_t, dw, BOOL, dw), wapi(u, "CloseDesktop", BOOL, h_t)
        query = wapi(u, "GetUserObjectInformationW", BOOL, h_t, ctypes.c_int, ctypes.c_void_p, dw, ctypes.POINTER(dw))
        def _name(handle):
            if not handle: return None
            buf, needed = ctypes.create_unicode_buffer(128), dw()
            return buf.value.strip("\x00") if query(handle, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)) else None
        td = _name(td_fn(tid_fn()))
        inp_h = open_in(0, False, 0x0001)
        try: inp = _name(inp_h)
        finally:
            if inp_h: _try(lambda: close_d(inp_h), False, (OSError, AttributeError, TypeError, ValueError))
    except (OSError, AttributeError, TypeError, ValueError): pass
    return {"thread_desktop": td, "input_desktop": inp, "isolated": (td.casefold() != inp.casefold()) if (td and inp) else None}
def _foreground_skyrim(pid, *, trace=None, user32=None, allow_alt=False):
    if trace is not None: trace["activation_input"] = "none"
    if os.name != "nt" and user32 is None: return False, "foreground activation requires Windows"
    try:
        if not (hwnd := _skyrim_hwnd(pid)) or _window_pid(hwnd) != pid: return False, "owned main Skyrim HWND unavailable"
        fg_before, tick_before, u = _foreground_hwnd(), _last_input_tick(), user32 if user32 is not None else _u32()
        for fn, res, args in (("ShowWindow", BOOL, (HWND, ctypes.c_int)), ("SetForegroundWindow", BOOL, (HWND,)), ("keybd_event", None, (W.BYTE, W.BYTE, DWORD, ctypes.c_size_t))): wapi(u, fn, res, *args)
        if (managed := _try(lambda: require_desktop_lease("focus_activate") is not None, "LOST", DesktopLeaseError)) == "LOST": return False, "desktop_lease_lost"
        if _skyrim_hwnd(pid) != hwnd or _window_pid(hwnd) != pid: return False, "owned main Skyrim HWND changed; refusing activation"
        if managed and (_foreground_hwnd() != fg_before or _last_input_tick() != tick_before): return False, "foreground/input changed; refusing activation"
        u.ShowWindow(hwnd, 9)
        u.SetForegroundWindow(hwnd)
        if _foreground_hwnd() == hwnd and _window_pid(hwnd) == pid: return True, None
        if (switch := getattr(u, "SwitchToThisWindow", None)) is not None:
            _try(lambda: switch(hwnd, True), None, (OSError, ValueError, TypeError, AttributeError))
            if _foreground_hwnd() == hwnd and _window_pid(hwnd) == pid: return True, None
        if not allow_alt: return False, "SetForegroundWindow refused; Alt fallback not authorized"
        if not _try(lambda: (require_desktop_lease("focus_alt_fallback"), True)[1], False, DesktopLeaseError): return False, "desktop_lease_lost"
        if not fg_before or fg_before == hwnd or _foreground_hwnd() != fg_before or tick_before is None or _last_input_tick() != tick_before or _skyrim_hwnd(pid) != hwnd or _window_pid(hwnd) != pid: return False, "foreground/input changed; refusing Alt fallback"
        if trace is not None: trace["activation_input"] = "alt_tap"
        for fl in (0, 2): u.keybd_event(0x12, 0, fl, 0)
        u.SetForegroundWindow(hwnd)
        return (True, None) if _foreground_hwnd() == hwnd and _window_pid(hwnd) == pid else (False, "main Skyrim HWND did not become foreground")
    except (OSError, ValueError, AttributeError, TypeError) as exc: return False, f"foreground activation failed: {exc}"
class FocusRecovery:
    """One bounded focus incident at a time, never a focus fight."""
    RETURN_SECONDS, SETTLE_SECONDS, MAX_VERIFY_INCIDENTS = 10.0, 1.0, 3
    def __init__(self, pid, *, mode="verify", main_hwnd=None, foreground=None, last_input=None, tick_ms=None, activate=None, alive=None, clock=None, sleep=None):
        if mode not in ("verify", "play"): raise ValueError("focus mode must be verify or play")
        self.pid, self.mode, self.events, self.disabled, self._recovered_at = int(pid), mode, [], False, None
        self._main, self._front, self._input, self._tick = main_hwnd or _skyrim_hwnd, foreground or _foreground_window_info, last_input or _last_input_tick, tick_ms or _tick_ms
        self._activate, self._alive, self._clock, self._sleep = activate or _foreground_skyrim, alive or (lambda p: p in skyrim_pids()), clock or time.monotonic, sleep or time.sleep
    def is_front(self): return bool((target := self._main(self.pid)) and (front := self._front()).get("hwnd") == target and front.get("pid") == self.pid)
    def _record(self, event):
        self.events.append(event)
        del self.events[:-50]
        return event
    def wait(self, *, check=None, limit_s=RETURN_SECONDS, stamp=None, phase="walk", owner_input_at_loss=False, injected_tick=None):
        clock, sleep = self._clock, self._sleep
        now, mark, target, foreign, initial_tick, uptime = clock(), stamp or clock, self._main(self.pid), self._front(), self._input(), self._tick()
        event = {"lost_t": mark(), "back_t": None, "phase": phase, "thief_pid": foreign.get("pid"), "thief_exe": foreign.get("exe"), "thief_hwnd": foreign.get("hwnd"), "owner_input": False, "action": "refused", "reason": None, "activation_input": "none"}
        if isinstance(foreign.get("pid"), int): event["thief_owner"] = _try(lambda: process_ancestry(foreign["pid"]), exc=Exception, on_err=lambda e: {"error": type(e).__name__})
        failure = None
        if self.is_front():
            event.update(back_t=mark(), action="natural", reason="already_returned")
            return {"back": True, "failure": None, "event": self._record(event)}
        age = ((uptime - initial_tick) & 0xffffffff if uptime is not None and initial_tick is not None else None)
        owner = bool(owner_input_at_loss or age is None or (age <= 2000 and initial_tick != injected_tick))
        unsafe = not target or not foreign.get("hwnd") or not foreign.get("pid") or foreign.get("pid") == self.pid or not foreign.get("exe") or not foreign.get("class") or foreign.get("class") == "#32770" or foreign["exe"].casefold() in FOCUS_UNSAFE_EXES
        if (rapidly_lost := self._recovered_at is not None and 0 <= now - self._recovered_at < 2.0): self.disabled = True
        cooldown, over_limit = self.mode == "play" and self._recovered_at is not None and now - self._recovered_at < 60.0, self.mode == "verify" and len(self.events) >= self.MAX_VERIFY_INCIDENTS
        can_recover = not (unsafe or owner or self.disabled or cooldown or over_limit)
        reason = "rapid_reloss" if rapidly_lost else "focus_recovery_disabled" if self.disabled else "owner_input" if owner else "unsafe_foreground" if unsafe else "verify_incident_limit" if over_limit else "play_cooldown" if cooldown else None
        attempted, deadline = False, now + max(0.0, limit_s)
        while clock() < deadline:
            if check and (failure := check()):
                reason = "health_failure"
                break
            if not self._alive(self.pid):
                reason, failure = "game_exited", failure or "PROCESS_EXIT"
                break
            if self.is_front():
                event.update(back_t=mark(), action="natural", reason=None)
                break
            if can_recover and not attempted and ((last := self._input()) is None or (initial_tick is not None and last != initial_tick and last != injected_tick)): owner, can_recover, reason = True, False, "owner_input"
            if can_recover and not attempted and clock() - now >= self.SETTLE_SECONDS:
                attempted, current = True, self._front()
                if current.get("hwnd") != foreign.get("hwnd") or self._main(self.pid) != target or self._input() not in (initial_tick, injected_tick): reason, can_recover = "foreground_or_input_changed", False
                else:
                    trace = {"activation_input": "none"}
                    try:
                        if self._activate is _foreground_skyrim: accepted, error = self._activate(self.pid, trace=trace, allow_alt=True)
                        else:
                            accepted, error, *rest = self._activate(self.pid)
                            if rest: trace["activation_input"] = rest[0]
                    except Exception as exc: accepted, error = False, type(exc).__name__
                    event["activation_input"] = trace["activation_input"]
                    if (after_tick := self._input()) is not None: injected_tick = after_tick
                    if accepted and self.is_front():
                        self._recovered_at = clock()
                        event.update(back_t=mark(), action="recaptured", reason=None)
                        break
                    if error == "desktop_lease_lost":
                        event["reason"] = error
                        self._record(event)
                        raise DesktopLeaseError("Desktop lease lost during focus recovery")
                    reason, can_recover = error or "activation_refused", False
            sleep(min(0.25, max(0, deadline - clock())))
        event["owner_input"] = owner
        if event["back_t"] is None and self.is_front() and not failure: event.update(back_t=mark(), action="natural", reason=None)
        elif event["back_t"] is None: event["reason"] = reason or "foreground_timeout"
        return {"back": event["back_t"] is not None, "failure": failure, "event": self._record(event)}
class PlayFocusGuardian:
    """Session-bound guardian. T2 must keep go alive until play closes."""
    def __init__(self, pid, *, recovery=None, pids=None, poll_s=2.0, stamp=None):
        self.pid, self.recovery = int(pid), recovery or FocusRecovery(pid, mode="play")
        self._pids, self._poll, self._stamp, self._stop, self._thread, self._status = pids or skyrim_pids, poll_s, stamp or time.monotonic, threading.Event(), None, "NOT_STARTED"
        self._consecutive_errors, self._error_count, self._errors = 0, 0, []
    def evidence(self): return {"status": self._status, "consecutive_errors": self._consecutive_errors, "error_count": self._error_count, "errors": list(self._errors), "poll_seconds": self._poll}
    def run(self):
        seen_front, loss_active, self._status = False, False, "RUNNING"
        while not self._stop.is_set():
            try:
                require_desktop_lease("play_focus_guardian")
                if self.pid not in self._pids():
                    self._status = "GAME_EXITED"
                    break
                if self.recovery.is_front():
                    if loss_active and self.recovery.events and (inc := self.recovery.events[-1]).get("phase") == "play" and inc.get("back_t") is None: inc["back_t"], inc["returned_after_refusal"] = self._stamp(), True
                    seen_front, loss_active = True, False
                elif seen_front and not loss_active:
                    loss_active = True
                    self.recovery.wait(check=lambda: self.pid not in self._pids(), phase="play", limit_s=FocusRecovery.RETURN_SECONDS, stamp=self._stamp)
            except DesktopLeaseError:
                self._status = "STOPPED_LEASE_LOST"
                break
            except Exception as exc:
                self._consecutive_errors, self._error_count, msg = self._consecutive_errors + 1, self._error_count + 1, f"{type(exc).__name__}: {exc}"
                self._errors = (self._errors + [msg])[-5:]
                print(f"[play] guardian warning {self._consecutive_errors}/5: {msg}")
                if self._consecutive_errors >= 5:
                    self._status = "STOPPED_AFTER_ERRORS"
                    print("[play] guardian stopped after 5 errors; owner's game left running")
                    break
            else: self._consecutive_errors = 0
            self._stop.wait(self._poll)
        if self._status == "RUNNING": self._status = "STOPPED_BY_CALLER"
    def start(self):
        if self._thread is not None: raise RuntimeError("play guardian already started")
        self._thread = threading.Thread(target=self.run, name="SkyrimPlayFocus", daemon=True)
        self._thread.start()
        return self
    @property
    def lease_lost(self): return self._status == "STOPPED_LEASE_LOST"
    def stop(self):
        self._stop.set()
        if self._thread is not None and threading.current_thread() is not self._thread: self._thread.join(timeout=FocusRecovery.RETURN_SECONDS + 2)
        return list(self.recovery.events)
def _send_thread_dump_hotkey(pid):
    if os.name != "nt": return False, "thread dump hotkey requires Windows"
    try:
        u = _u32()
        get_fg, get_pid, keybd = wapi(u, "GetForegroundWindow", HWND), wapi(u, "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD)), wapi(u, "keybd_event", None, W.BYTE, W.BYTE, DWORD, ctypes.c_size_t)
        owner, hwnd = DWORD(), get_fg()
        if not hwnd or not get_pid(hwnd, ctypes.byref(owner)) or owner.value != pid: return False, "Skyrim is not foreground"
        pressed = []
        try:
            for vk in (0x11, 0x10, 0x7B):
                require_desktop_lease("thread_dump_hotkey")
                if get_fg() != hwnd or not get_pid(hwnd, ctypes.byref(owner)) or owner.value != pid: return False, "Skyrim is not foreground"
                keybd(vk, 0, 0, 0)
                pressed.append(vk)
                time.sleep(0.05)
        except DesktopLeaseError: return False, "desktop_lease_lost"
        finally:
            for vk in reversed(pressed): keybd(vk, 0, 2, 0)
        return True, None
    except Exception as exc: return False, f"thread dump hotkey failed: {exc}"
def _write_minidump(ctx, pid, *, expected_start=None, authorize=None):
    if os.name != "nt": return {"error": "minidump requires Windows"}
    try:
        import msvcrt
        k32, dbg = _k32(), ctypes.WinDLL("dbghelp", use_last_error=True)
        open_p, close_h, dump_fn = wapi(k32, "OpenProcess", HANDLE, DWORD, BOOL, DWORD), wapi(k32, "CloseHandle", BOOL, HANDLE), wapi(dbg, "MiniDumpWriteDump", BOOL, HANDLE, DWORD, HANDLE, DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        if not (handle := open_p(0x0410, False, pid)): raise ctypes.WinError(ctypes.get_last_error())
        try:
            if expected_start is not None:
                if _process_start_time(_windows_process_api(), handle) != expected_start: raise SkyrimOwnershipError("Minidump process identity changed")
                authorize()
            (folder := Path(ctx.backup) / "dumps").mkdir(parents=True, exist_ok=True)
            path = folder / f"skyrim-{pid}-{time.time_ns()}-{os.urandom(3).hex()}.dmp"
            with path.open("xb") as output:
                if not dump_fn(handle, pid, HANDLE(msvcrt.get_osfhandle(output.fileno())), 0x1000, None, None, None): raise ctypes.WinError(ctypes.get_last_error())
            return {"path": str(path), "size": path.stat().st_size}
        finally: close_h(handle)
    except (DesktopLeaseError, SkyrimOwnershipError): raise
    except Exception as exc: return {"error": f"minidump failed: {exc}"}
def _thread_dump_files(ctx):
    roots = ([Path(os.environ["MODOPS_CRASH_DIR"])] if os.environ.get("MODOPS_CRASH_DIR") else []) + [Path(ctx.ini) / "SKSE", Path(ctx.mo2) / "overwrite" / "SKSE"]
    return {p for root in roots if root.is_dir() for p in root.glob("threaddump-*.log") if p.is_file()}
def _recent_skse_logs(skse_dir, since):
    recent = []
    try:
        for path in skse_dir.rglob("*.log"):
            try:
                if (st := path.stat()) and path.is_file() and st.st_mtime >= since: recent.append((st.st_mtime, path, st.st_size))
            except OSError: continue
        result = []
        for mtime, path, size in sorted(recent, key=lambda x: x[0], reverse=True)[:12]:
            last = _try(lambda: next((l.strip() for l in reversed(path.read_text(encoding='utf-8', errors='replace').splitlines()) if l.strip()), ''), '', OSError)
            result.append({"name": path.name, "last_write": dt.datetime.fromtimestamp(mtime, dt.timezone.utc).isoformat(), "size": size, "last_line": last[:200]})
        return result
    except OSError: return []
def _stall_evidence(ctx, since, *, owned=None):
    skse_dir, errors = Path(ctx.ini) / "SKSE", []
    def authorized_identity():
        require_desktop_lease("soak_stall_diagnostics")
        return owned.diagnostic_identity(skyrim_pids())
    identity = authorized_identity() if owned is not None else None
    try: pids = [identity[0]] if owned is not None else sorted(skyrim_pids())
    except Exception as exc: pids, errors = [], errors + [f"process enumeration failed: {exc}"]
    def recheck():
        if owned is not None and authorized_identity() != identity: raise SkyrimOwnershipError("Skyrim diagnostics target changed")
    before = {pid: _process_cpu_seconds(pid) for pid in pids}
    time.sleep(10)
    recheck()
    cpu = {str(pid): round(after - before[pid], 2) for pid in pids if before.get(pid) is not None and (after := _process_cpu_seconds(pid)) is not None}
    errors.extend(f"CPU sample unavailable for PID {pid}" for pid in pids if str(pid) not in cpu)
    sent, dump, minidump = False, None, None
    if pids:
        pid, main = pids[0], _skyrim_hwnd(pids[0])
        if not (main and _foreground_hwnd() == main and _window_pid(main) == pid): errors.append("D4 focus recovery skipped during stall; not already foreground")
        else:
            try:
                existing, sent_at = _thread_dump_files(ctx), time.time()
                recheck()
                sent, error = _send_thread_dump_hotkey(pid)
                if owned is not None and error == "desktop_lease_lost": raise DesktopLeaseError("Desktop lease lost during stall diagnostics")
                if error: errors.append(error)
                if sent:
                    deadline = time.monotonic() + 20
                    while not (new := [p for p in _thread_dump_files(ctx) - existing if p.stat().st_mtime > sent_at]):
                        recheck()
                        if (rem := deadline - time.monotonic()) <= 0:
                            errors.append("no new Crash Logger thread dump within 20 seconds")
                            break
                        time.sleep(min(1, rem))
                    else: dump = str(max(new, key=lambda p: p.stat().st_mtime))
            except (DesktopLeaseError, SkyrimOwnershipError): raise
            except Exception as exc: errors.append(f"thread dump capture failed: {exc}")
        if not dump:
            if owned is not None: recheck()
            minidump = _write_minidump(ctx, pid) if owned is None else _write_minidump(ctx, pid, expected_start=identity[1], authorize=recheck)
    else: errors.append("no Skyrim PID available for dump capture")
    log = skse_dir / "skse64.log"
    tail = _try(lambda: log.read_text(encoding="utf-8", errors="replace").splitlines()[-4:] if log.stat().st_mtime >= since else [], [], OSError)
    return {"cpu_seconds_in_10s": cpu, "thread_dump_sent": sent, "thread_dumps": [dump] if dump else [], "thread_dump_error": "; ".join(errors) or None, "minidump": minidump, "skse_tail": tail, "recent_logs": _recent_skse_logs(skse_dir, since)}
_SKSE_RESET = ("init complete", "hooked dinput", "Reading translations from ")  # top-level SKSE64 hooks, outside Dispatch_Message
_SKSE_M, _SKSE_S = re.compile(r"dispatch message \((-?\d+)\)"), re.compile(r"sending message type (-?\d+) to plugin (\d+)")
def _dispatch8(text):  # (closed, last kDataLoaded handle): SKSE64 stack automaton over factored slot alternatives
    lines = text.splitlines()
    if "init complete" in lines: lines = lines[lines.index("init complete") + 1:]  # kDataLoaded never runs inside SKSE64_Initialize
    elif lines and lines[0].startswith("SKSE64 runtime:"): return False, None
    E, ops, rem_e, rst, live, lvt, nt, bq = frozenset(), [], 0, False, {}, {}, None, None
    bp, bo = (lambda q, x: (x, q[1] + 1, q[2], q[3] + 1) if q and q[0] == x else (x, 1, q, (q[3] if q else 0) + 1)), (lambda q: (q[0], q[1] - 1, q[2], q[3] - 1) if q and q[1] > 1 else (q[2] if q else None))
    for ln in reversed(lines):
        kind, t, arg = 4, None, None
        if ln.startswith(_SKSE_RESET): kind, rem_e, rst, live, lvt, bq = 0, 0, True, {}, {}, None
        elif ln.startswith("dispatch message (") and (m := _SKSE_M.match(ln)): kind, t, bq = 1, m[1], bo(bq) if nt in ("*", m[1]) else bq
        elif ln.startswith("sending message type ") and (m := _SKSE_S.match(ln)):
            kind, t, arg, bq = 2, m[1], (m[2], (m[1], m[2]) in live, live, lvt), bq if bq and bq[0] == m[1] else bp(bo(bq) if bq and bq[0] is None else bq, m[1])
        elif ln.startswith("dispatched message."): kind, bq = 3, bp(bq, None)
        ops.append((kind, t, arg, rem_e, bq, rst))  # bq: RLE (type, count, parent, total) of frames still needed below
        if kind == 2: live.setdefault((t, arg[0]), rem_e), lvt.setdefault(t, rem_e)
        rem_e, nt = rem_e + (kind == 3), nt if kind == 4 else "*" if kind == 3 else t if kind == 2 else None
    # Slots: P (t, top8) pending; T (handles, seen) kDataLoaded; B (tag, has8, se8) buried; G (t, alts) runs (lo, hi, live, seen)
    def norm(it):
        if len(it := tuple(it)) == 1: return it
        dead, by_p, kd = [], {}, {}
        for a in it: by_p.setdefault(a[:-1], []).append(a[-1][:2]) if a and not a[-1][2] and not a[-1][3] else dead.append(a)
        for p, ivs in by_p.items():
            (lo, hi), *ivs = sorted(ivs)
            for a, b in ivs:
                if a > hi + 1: lo, hi, _ = a, b, dead.append(p + ((lo, hi, E, False),))
                else: hi = max(hi, b)
            dead.append(p + ((lo, hi, E, False),))
        for a in sorted(set(dead), key=lambda a: (len(a), sum(x[3] for x in a), sum(len(x[2]) for x in a), sum(x[0] - x[1] for x in a))):
            if not (a and any(all(y[2] <= x[2] and y[3] <= x[3] and y[0] <= x[0] and x[1] <= y[1] for x, y in zip(a, b)) for b in kd.get(len(a), ()))): kd.setdefault(len(a), []).append(a)
        one = kd.get(0, []) + [a for a in kd.get(1, []) if len(a[0][2]) <= 1]
        if len(mul := [a for k, v in kd.items() for a in v if k > 1 or (k and len(a[0][2]) > 1)]) > 512:  # shortcut: keeps 384 cleanest, 128 widest; widen if fuzz finds a loss
            mul = (ms := sorted(mul, key=lambda a: (sum(x[3] for x in a), sum(len(x[2]) for x in a), sum(x[0] for x in a), tuple((x[0], x[1], sorted(x[2]), x[3]) for x in a))))[:384] + ms[-128:]
        return tuple(sorted(one + mul, key=lambda a: (len(a), tuple((x[0], x[1], len(x[2]), sorted(x[2]), x[3]) for x in a))))
    amf = lambda a, lo, hi, ts, se: a[:-1] + ((a[-1][0] + lo, a[-1][1] + hi, E, False),) if not ts and not se and a and not a[-1][2] and not a[-1][3] else a + ((lo, hi, ts, se),)
    lc, hc, slo, shi = {}, {}, (lambda s: lc[s] if s in lc else lc.setdefault(s, 1 if s[0] != "G" else 0 if () in s[2] else min(sum(x[0] for x in a) for a in s[2]))), (lambda s: hc[s] if s in hc else hc.setdefault(s, 1 if s[0] != "G" else max(sum(x[1] for x in a) for a in s[2])))
    dlo, dhi, has8, se8 = (lambda sh: sum(map(slo, sh))), (lambda sh: sum(map(shi, sh))), (lambda sh: any(s[0] == "T" or (s[0] in "PB" and s[2]) for s in sh)), (lambda sh: any((s[0] == "T" and s[2]) or (s[0] == "B" and s[3]) for s in sh))
    def okq(sh, q):
        if not (rc := q and q[1]) or not sh or (sh[0][0] != "B" and ((len(sh) < q[3] and dhi(sh) < q[3]) or (q[0] is None and not q[2]))): return not q or (bool(sh) and (sh[0][0] == "B" or len(sh) >= q[3] or dhi(sh) >= q[3]))
        for s in reversed(sh[1:] if sh[0][0] == "B" else sh):
            st, rem = "8" if s[0] == "T" else s[1], shi(s)
            while rem and (q[0] is None or st in (q[0], ".")):
                if not (rc := rc - (tk := min(rem, rc))) and not (q := q[2]): return True
                rem, rc = rem - tk, rc or q[1]
        return sh[0][0] == "B"
    def pushg(sh, t, al):
        if not al or al == ((),): return sh
        if sh and sh[-1][0] == "G" and sh[-1][1] == t and ((len(p := sh[-1][2]) == 1 == len(al) and p[0] and al[0] and not p[0][-1][2] and not p[0][-1][3] and not al[0][0][2] and not al[0][0][3]) or max(map(len, p)) + max(map(len, al)) <= 2):
            return sh[:-1] + (("G", t, norm(b if not a else a if not b else amf(a, *b[0]) + b[1:] for a in p for b in al)),)
        return sh + (("G", t, al),)
    def rebuild(sh, lt, lv, r_e, full):  # drop handles and types not sent again below their frame
        if not full and len(sh) > 8:
            if (tsh := rebuild(sh[-8:], lt, lv, r_e, True)) == sh[-8:]: return sh
            out = sh[:-8]
            for s in tsh: out = pushg(out, s[1], s[2]) if s[0] == "G" else out + (s,)
            return out
        out, ab = (), dlo(sh)
        for s in sh:
            mx = r_e - (ab := ab - slo(s))
            if s[0] == "T": out += (("T", frozenset(h for h in s[1] if lv.get(("8", h), mx + 1) <= mx), s[2]),)
            elif s[0] == "G":
                na, dt = [], s[1] not in ("8", ".") and lt.get(s[1], mx + 1) > mx
                for a in s[2]:
                    if a and dt: a = ((sum(x[0] for x in a), sum(x[1] for x in a), E, False),)
                    elif a:
                        a, cur = (), a
                        for lo, hi, ts, se in cur: a = amf(a, lo, hi, nh := frozenset(h for h in ts if lv.get((s[1], h), mx + 1) <= mx), se)
                    na.append(a)
                out = pushg(out, "." if dt else s[1], s[2] if (tna := tuple(na)) == s[2] else norm(tna))
            else: out += (s,)
        return out
    def capsh(sh, cap):  # keep the top cap frames, fold the rest into one buried slot
        if cap is None or dlo(sh) <= cap: return sh
        rem, ksh, idx = cap, (), len(sh)
        while idx > 0 and rem > 0:
            if (sl := slo(s := sh[(idx := idx - 1)])) <= rem: ksh, rem = (s,) + ksh, rem - sl
            elif s[0] == "G" and len(s[2]) == 1 == len(s[2][0]) and not s[2][0][0][2] and not s[2][0][0][3]:
                ksh, (lo, hi) = (("G", s[1], (((rem, rem, E, False),),)),) + ksh, s[2][0][0][:2]
                sh, idx, rem = sh[:idx] + (("G", s[1], (((lo - rem, hi - rem, E, False),),)),) + ksh, idx + 1, 0
            else: ksh, rem = (s,) + ksh, 0
        if idx == 0: return sh
        s0 = (dsh := sh[:idx])[0]
        return (("B", "*8" if (s0[0] == "B" and s0[1] == "*8") or (s0[0] == "G" and s0[1] == "8" and () not in s0[2]) else "*", has8(dsh[:1]), se8(dsh[:1])),) + ksh
    def clamp(sh, r_e):  # drop stacks deeper than a later reset can close
        if r_e is None or not sh or dhi(sh) <= r_e: return sh
        if (tl := dlo(sh)) > r_e: return None
        out = ()
        for s in sh:
            if s[0] != "G" and (out := out + (s,)): continue
            mx, na = r_e - tl + slo(s), []
            for a in s[2]:
                if sum(x[0] for x in a) > mx: continue
                ex, ca = sum(x[1] for x in a) - mx, list(a)
                for k in range(len(ca) - 1, -1, -1):
                    if ex > 0 and (cut := min(ex, ca[k][1] - ca[k][0])): ca[k], ex = (ca[k][0], ca[k][1] - cut) + ca[k][2:], ex - cut
                na.append(tuple(ca))
            if not na: return None
            if na != [()]: out += (("G", s[1], norm(na)),)
        return out
    def put(sh, meta):  # merge stacks differing only in the top G slot; drop dominated top8 slots
        S, X = bk.setdefault(meta, ({}, {}))
        if sh in S: return
        g, o = sh and sh[-1][0] == "G", None
        if g and (o := X.get(("G", sh[:-1], sh[-1][1]))) in S: sh = o[:-1] + (("G", sh[-1][1], norm(o[-1][2] + sh[-1][2])),)
        elif g and (o := sh[:-1]) in S: sh = o + (("G", sh[-1][1], norm(sh[-1][2] + ((),))),)
        elif (o := X.get(("p", sh))) in S: sh = sh + (("G", o[-1][1], norm(o[-1][2] + ((),))),)
        elif sh and sh[0][0] == "T" and (o := X.get(("T", sh[1:]))) in S and ((le := o[0][1] <= sh[0][1] and o[0][2] <= sh[0][2]) or (sh[0][1] <= o[0][1] and sh[0][2] <= o[0][2])): sh = o if le else sh
        else: o = None
        S[sh] = S.pop(o, None)
        if sh and sh[-1][0] == "G": X[("G", sh[:-1], sh[-1][1])] = X[("p", sh[:-1])] = sh
        if sh and sh[0][0] == "T": X[("T", sh[1:])] = sh
    def emit(sh, d8, l8, wt, std, dp): put(sh, (d8, bur.setdefault((sh, d8, wt, std, dp), l8) if sh and sh[0][0] == "B" and sh[0][2] else l8, wt, std, dp))
    states = {((), False, None, 0, 4, False): None}
    for step, (kind, t, arg, r_e, bq, has_rst) in enumerate(reversed(ops)):
        if kind == 0:
            cand, nx = [(d8, l8, wt, 4 if std > 2 else std, dp) for (sh, d8, l8, wt, std, dp) in states if dlo(sh) == 0 or (sh[-1][0] == "P" and not sh[-1][2] and dlo(sh[:-1]) == 0)], {}
            for want in (False, True):
                if (sub := [c for c in cand if c[0] is want]) and (best := max((s > 0, not p, w < 2, s > 2, -w) for (_, _, w, s, p) in sub)):
                    nx.update({((), d8, l8, w if (d8 and (not l8 or not s)) else 0, s, False): None for (d8, l8, w, s, p) in sub if (s > 0, not p, w < 2, s > 2, -w) == best})
            states = nx or {((), False, None, 0, 4, False): None}
            continue
        if kind == 4 and not any(sh and sh[-1][0] == "P" for (sh, *_) in states): continue
        (cap, R), bk, bur = ((None, r_e) if has_rst else (max(r_e + 2, 8), None)), {}, {}
        for (sh, d8, l8, wt, std, dp) in states:
            for sh2, er in [(sh, False)] + ([(sh[:-1], sh[-1][1])] if sh and sh[-1][0] == "P" and not sh[-1][2] else []):
                if not okq(sh2, bq) or (kind in (1, 2) and (sh2 := clamp(sh2, R)) is None): continue
                std2 = std if er is False else 3 if std == 4 else 1 if std == 2 and er == "8" else std
                if kind == 1 and not (sh2 and sh2[-1][0] == "P"):
                    if sh2 and dlo(sh2) == 0 and ((t == "8" and not d8) or wt == 1):
                        put((("P", t, t == "8" and not d8),), (d8, l8, 2 if t == "8" and not d8 and not std2 else 0 if wt == 1 else wt, std2, dp))
                        for j, sj in enumerate(sh2):
                            if ne := tuple(a for a in sj[2] if a): emit(capsh((("G", sj[1], ne),) + sh2[j + 1:] + (("P", t, False),), cap), d8, l8, wt, std2, dp)
                    else:
                        top8 = (z := dlo(sh2) == 0) and t == "8" and not d8
                        emit(capsh(sh2 + (("P", t, top8),), cap), d8, l8, 2 if top8 and not std2 else 0 if z and wt == 1 else wt, std2, dp)
                elif kind == 2 and sh2:
                    h, hl, lv, lt = arg
                    if sh2[-1][0] == "P":
                        if sh2[-1][1] != t: continue
                        ns, bsh = frozenset({h}) if hl else E, rebuild(sh2[:-1], lt, lv, r_e - 1, len(sh2) < 16 or (step & 15) == 0)
                        std3, f1, nl = (((2 if std2 > 1 and not se8(bsh[:1]) else 1) if std2 and (d8 or has8(bsh[:1])) else 0) if t == "8" else std2), (((1, 1, ns, False),),), l8
                        if sh2[-1][2]: outs, std3, nl = [bsh + (("T", ns, False),)], std2, h
                        elif bsh and bsh[-1][0] == "G" and bsh[-1][1] == t:
                            fit, over = [amf(a, 1, 1, ns, False) if a else f1[0] for a in bsh[-1][2] if len(a) < 2 or (not a[-1][2] and not a[-1][3] and not ns)], tuple(a for a in bsh[-1][2] if len(a) >= 2 and (a[-1][2] or a[-1][3] or ns))
                            outs = ([bsh[:-1] + (("G", t, norm(fit)),)] if fit else []) + ([bsh[:-1] + (("G", t, over), ("G", t, f1))] if over else [])
                        else: outs = [bsh + (("G", t, f1),)]
                        for sh3 in filter(lambda x: x is not None, (clamp(x, R) for x in outs)): emit(sh3, d8, nl, wt, std3, dp)
                        continue
                    for idx in range(len(sh2) - 1, -1, -1):
                        if (sj := sh2[idx])[0] == "T" and t == "8":
                            rdup = h in (ts := sj[1]) and (er == "8" or sj[2])
                            if (sh3 := clamp(sh2[:idx] + (("T", ts | {h} if hl else ts, sj[2] or er == "8"),), R)) is not None:
                                emit(sh3, d8, h, max(wt, 2 if rdup else 0), 1 if std2 == 2 and h in ts else std2, dp or rdup)
                        elif sj[0] == "G" and sj[1] == t:
                            grp, h8, s8, dt8 = {}, has8((pre := sh2[:idx])[:1]), se8(pre[:1]), t == "8" and bool(pre and pre[0][0] == "T" and dlo(pre[1:]) == 0)
                            for a in filter(None, sj[2]):
                                lo, hi, ts, se = a[-1]
                                rdup, ns, dp2 = h in ts and (er == t or se), ts | {h} if hl else ts, dp or (h in ts and (er == t or se))
                                nse, std3 = se or er == t, ((2 if std2 > 1 and er != "8" and h not in ts and not s8 else 1) if std2 and (d8 or h8) else 0) if t == "8" else std2
                                if t == "8" and er == "8" and h8 and not rdup and dt8 and len(a) == 1 and lo == 1 < hi:  # one frame vs more above top8 differ in wt
                                    grp.setdefault((dp2, max(wt, 1), std3, True), []).append(((1, 1, ns, nse),))
                                    grp.setdefault((dp2, 2, std3, False), []).append(amf(amf((), 1, hi - 1, ts, se), 1, 1, ns, nse))
                                    continue
                                g = grp.setdefault((dp2, max(wt, 2 if rdup else (1 if t == "8" and dt8 and len(a) == 1 and lo == hi == 1 else 2) if er == t and h8 else 0), std3, False), [])
                                if not ts and not ns and not se and not nse: g.append(a)
                                else: g += [amf(a[:-1], 1, 1, ns, nse)] * (lo == 1) + [amf(amf(a[:-1], max(1, lo - 1), hi - 1, ts, se), 1, 1, ns, nse)] * (hi > 1)
                            for (dp2, nw, std3, only), al in grp.items():
                                if (sh3 := clamp((pre[:1] if only else pre) + (("G", t, norm(al)),), R)) is not None: emit(sh3, d8, l8, nw, std3, dp2)
                        if not (sj[0] == "G" and () in sj[2]): break
                elif kind == 3 and sh2:
                    if sh2[-1][0] == "P":
                        emit(sh3 := sh2[:-1], (p8 := sh2[-1][2]) or d8, l8, max(wt, 2 if p8 or (er is not False and not d8) else 0), (1 if std2 and (d8 or has8(sh3[:1])) else 0) if sh2[-1][1] == "8" and not p8 else std2, dp)
                        continue
                    for idx in range(len(sh2) - 1, -1, -1):
                        sj, pre = sh2[idx], sh2[:idx]
                        if sj[0] == "T": emit(pre, True, l8, max(wt, 2 if er is not False else 1 if sj[2] else 0), std2, dp)
                        elif sj[0] == "G":
                            grp, h8 = {}, has8(pre[:1])  # T and B slots only sit at the bottom, P only on top
                            for a in filter(None, sj[2]):
                                lo, hi, ts, se = a[-1]
                                g = grp.setdefault((((1 if se else 2) if std2 > 1 else 1) if std2 and (d8 or h8) else 0) if sj[1] == "8" else std2, [])
                                if lo == 1: g.append(a[:-1])
                                if hi > 1: g.append(amf(a[:-1], max(1, lo - 1), hi - 1, ts, se))
                            for std3, al in grp.items(): emit(pre if (na := norm(al)) == ((),) else pre + (("G", sj[1], na),), d8, l8, max(wt, 2 if er is not False and not d8 else 0), std3, dp)
                        if not (sj[0] == "G" and () in sj[2]): break
                elif kind == 4 and not (sh2 and sh2[-1][0] == "P"): put(sh2, (d8, l8, wt, std2, dp))
        if bk: states = {(sh, *meta): None for meta, (S, _) in bk.items() for sh in S}
        if len(states) > 192:  # shortcut: stratified beam keeps each class's cleanest and deepest stacks
            grp, c0 = {}, lambda s: min((sum(x[0] for x in a), sum(x[3] for x in a), sum(len(x[2]) for x in a)) for a in s[2] if a)
            tc = lambda sh: (dlo(sh), tuple(map(sum, zip(*((0, 0, 0), *(c0(s) for s in sh if s[0] == "G" and () not in s[2]))))), min((c0(s) for s in sh if s[0] == "G"), default=(0, 0, 0)), dhi(sh))
            for k in states: grp.setdefault((k[1], has8(k[0][:1]), k[2], k[3], se8(k[0][:1]), k[4], k[5], min(dlo(k[0]), 2), min(slo(k[0][-1]), 2) if k[0] else 0, k[0][-1][:2] if k[0] else ()), []).append(k)
            states = dict.fromkeys(x for g in grp.values() for f in (lambda k: tc(k[0]), lambda k: -dhi(k[0])) for x in sorted(g, key=f)[:max(4, 96 // len(grp))])
    pool = [k for k in states if not k[5]] or list(states)
    no_hi, blk = not any((not x[1] or x[3] == 0) and x[4] > 2 for x in pool), any(not x[1] for x in pool)
    if st0 := sorted(((has8(sh), dhi(sh), l8) for (sh, d8, l8, _, std, _) in pool if not d8 and (std == 4 or (std == 2 and no_hi))), key=lambda x: (x[0], x[1], x[2] is not None), reverse=True): return False, st0[0][2]
    def cfmin(sh):  # shallowest stack whose bottom is not a non-top8 kDataLoaded frame
        if not blk or not sh: return dlo(sh)
        if sh[0][0] == "B": return None if sh[0][1] == "*8" else dlo(sh)
        best = []
        for i, sj in enumerate(sh):
            if sj[0] in "TP": return min(best + [1 + dlo(sh[i + 1:])])
            if sj[1] != "8" and (ne := [sum(x[0] for x in a) for a in sj[2] if a]): best.append(min(ne) + dlo(sh[i + 1:]))
            if () not in sj[2]: return min(best, default=None)
        return 0
    if cf := sorted(((md, std < 3, l8) for (sh, d8, l8, wt, std, _) in pool if d8 and wt == 0 and (md := cfmin(sh)) is not None), key=lambda x: (x[0], x[1], x[2] is None)): return True, cf[0][2]
    if op := sorted(((has8(k[0]), k[4] > 2, not se8(k[0]), dhi(k[0]), k[2]) for k in pool if not k[1] and (dhi(k[0]) or k[4] or not any(x[1] and x[2] for x in pool))), key=lambda x: x[:4] + (x[4] is not None,), reverse=True): return False, op[0][4]
    return (True, ad[0][3]) if (ad := sorted(((wt, dlo(sh), std < 3, l8) for (sh, d8, l8, wt, std, _) in pool if d8), key=lambda x: (x[0], x[1], x[2], x[3] is None))) else (False, None)
def _data_loaded(ctx, since):
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    return _try(lambda: log.stat().st_mtime >= since and _dispatch8(log.read_text(encoding="utf-8", errors="replace"))[0], False, OSError)
def _data_loaded_stall(log_text):
    if (r := _dispatch8(log_text))[0] or r[1] is None: return None
    return {"plugin": (m := re.search(rf"^plugin (.+?\.dll) .*\(handle {r[1]}\)\s*$", log_text, re.M | re.I)) and m[1], "handle": int(r[1])}
class SkyrimOwnershipError(RuntimeError): """A new game process could not be attributed to this launch."""
def live_soak_probe(ctx, *, minutes=6, qa_save=None):
    """Launch, wait for the main menu and observe without keyboard input."""
    from modops import skyrim_running
    if (original_pids := skyrim_pids()): return {"crashed": True, "reason": "SKYRIM_ALREADY_RUNNING"}
    original_logs = latest_crash(ctx)
    baseline_mtime, cell = original_logs["mtime"] + 0.0001 if original_logs else time.time(), START_COMMAND.split(" ", 1)[-1] if START_COMMAND else "main menu"
    ini_path, command = ctx.profile_dir / "Skyrim.ini", [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    original_ini, mo2, owned, guard = ini_path.read_bytes() if ini_path.is_file() else None, None, None, contextlib.ExitStack()
    def game_running():
        if owned is None: return skyrim_running()
        owned.observe(current := skyrim_pids())
        if current and current != {owned.pid}: raise SkyrimOwnershipError(f"Unattributed Skyrim PIDs: {sorted(current - {owned.pid})}")
        return owned.pid in current
    try:
        if START_COMMAND:
            ini_path.parent.mkdir(parents=True, exist_ok=True)
            ini_path.write_bytes(_section_values(original_ini.decode("utf-8-sig") if original_ini is not None else "", {("General", "sStartingConsoleCommand"): START_COMMAND}).encode("utf-8"))
        launched_at, managed = time.time(), require_desktop_lease("soak_launch") is not None
        mo2 = subprocess.Popen(command, cwd=ctx.mo2, env=game_launch_env())
        guard.enter_context(mo2_dialog_guard(mo2))
        if managed: owned = ManagedSkyrimProcess(mo2, ctx.game)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not game_running():
            require_desktop_lease("soak_wait_for_game")
            time.sleep(0.25 if managed else 2)
        if not game_running(): return {"crashed": True, "reason": "GAME_NOT_LAUNCHED", "crash": latest_crash(ctx, after=baseline_mtime)}
        menu_ready, started, stall, menu_deadline = None, time.monotonic(), None, time.monotonic() + MENU_TIMEOUT
        while time.monotonic() < menu_deadline:
            next_probe = started + STALL_PROBE_AT + (STALL_SECOND_PROBE_AFTER if stall else 0) if menu_ready is None and (stall is None or len(stall["probes"]) < 2) else menu_deadline
            time.sleep(max(0, min(2, next_probe - time.monotonic())))
            require_desktop_lease("soak_menu")
            if menu_ready is None and _data_loaded(ctx, launched_at): menu_ready = time.monotonic()
            if menu_ready is None and time.monotonic() >= next_probe and next_probe < menu_deadline:
                after_s = round(time.monotonic() - started)
                probe = _stall_evidence(ctx, launched_at) if owned is None else _stall_evidence(ctx, launched_at, owned=owned)
                probe["after_seconds"] = after_s
                stall = {**probe, "probes": [probe]} if stall is None else (stall["probes"].append(probe) or stall)
                print(f"[soak] no main menu after {after_s} s: cpu {probe['cpu_seconds_in_10s']}, dump sent {probe['thread_dump_sent']}, last {probe['skse_tail'][-1:]}", flush=True)
            if (dialog := skyrim_dll_dialog()): return {"crashed": True, "reason": "DLL_DIALOG", "dlls": _dialog_dlls(ctx, dialog), "dialog_text": skyrim_dll_dialog_text()}
            if not game_running(): return {"crashed": True, "reason": "MAIN_MENU_STALL_EXIT" if (menu_ready is None and (stall is not None or time.monotonic() - started >= STALL_PROBE_AT)) else "PROCESS_EXIT", "stage": "loading", "stall": stall, "crash": latest_crash(ctx, after=baseline_mtime)}
            if menu_ready is not None and time.monotonic() - menu_ready >= MENU_SETTLE: break
        else: return {"crashed": True, "reason": "MAIN_MENU_TIMEOUT", "stall": stall, "crash": latest_crash(ctx, after=baseline_mtime)}
        if stall is not None: print(f"[soak] main menu reached after {round(time.monotonic() - started)} s (slow load, not a hang)", flush=True)
        for _ in range(max(1, (int(minutes * 60) + 4) // 5)):
            time.sleep(5)
            require_desktop_lease("soak_observe")
            if not game_running(): return {"crashed": True, "reason": "PROCESS_EXIT", "crash": latest_crash(ctx, after=baseline_mtime)}
            if (dialog := skyrim_dll_dialog()): return {"crashed": True, "reason": "DLL_DIALOG", "dlls": _dialog_dlls(ctx, dialog), "dialog_text": skyrim_dll_dialog_text()}
        if (crash := latest_crash(ctx, after=baseline_mtime)): return {"crashed": True, "reason": "NEW_CRASH_LOG", "crash": crash}
        require_desktop_lease("soak_result")
        if owned is not None: owned.diagnostic_identity(skyrim_pids())
        return {"crashed": False, "process_alive": True, "verified": True, "reason": "ALIVE", "cell": cell}
    except SkyrimOwnershipError as exc: return {"crashed": True, "reason": "SKYRIM_OWNERSHIP_UNVERIFIED", "error": str(exc)}
    except DesktopLeaseError as exc: return {"crashed": True, "reason": "DESKTOP_LEASE_LOST", "error": str(exc)}
    except (OSError, ValueError, UnicodeError) as exc: return {"crashed": True, "reason": "QA_DRIVER_UNVERIFIED", "error": str(exc), "crash": latest_crash(ctx, after=baseline_mtime)}
    finally:
        try:
            if owned is not None:
                try: owned.stop()
                finally: owned.close()
            elif mo2 is not None and not managed: stop_owned_skyrim(original_pids)
        finally:
            if mo2 is not None and mo2.poll() is None:
                mo2.terminate()
                _try(lambda: mo2.wait(timeout=10), None, subprocess.TimeoutExpired)
                if mo2.poll() is None: mo2.kill()
            guard.close()
            if START_COMMAND: ini_path.unlink(missing_ok=True) if original_ini is None else ini_path.write_bytes(original_ini)
def _quarantine(ctx, mods):
    qf = ctx.profile_dir / "modops-quarantine.json"
    quarantine = _modops().load_json(qf) if qf.is_file() else {}
    if not isinstance(quarantine, dict): raise ValueError("invalid startup-dialog quarantine")
    import modops_autogen
    for mod in mods: quarantine[mod] = modops_autogen.quarantine_digest(ctx.mo2 / "mods" / mod)
    _modops().write_json(qf, quarantine)
def triage_missing_crashlog(ctx, launched_at):
    import modops_autodebug
    gf = ctx.profile_dir / "modops-plugincheck.json"
    gate_report = _try(lambda: _modops().load_json(gf) if gf.is_file() else None, None, (OSError, ValueError))
    return modops_autodebug.collect(ctx, launched_at, gate_report=gate_report)
def soak(ctx, *, minutes=6, qa_save=None, launcher=None, max_launches=MAX_LAUNCHES):
    if qa_save is not None: raise ValueError("qa_save is not supported without keyboard input")
    max_launches = min(max_launches, MAX_LAUNCHES)
    _qa_save_preflight(ctx, None)
    enabled, snap = _enabled_mod_names(ctx.profile_dir), _modops().snapshot(ctx)
    ctx._autodebug_snapshot = snap
    last_good = ctx.profile_dir / "modops-soak-good.json"
    good = (read_json_or(last_good, {}, encoding="utf-8") or {}).get("enabled_mods", []) if last_good.is_file() else []
    candidates = [n for n in enabled if n not in good] if good else enabled
    launcher, plugin_file = launcher or live_soak_probe, ctx.profile_dir / "plugins.txt"
    original_plugins = plugin_file.read_text(encoding="utf-8-sig") if plugin_file.is_file() else None
    launches, trace = 0, []
    def restore_order(active):
        _set_mods(ctx, active)
        if original_plugins is not None: _modops().write_text(plugin_file, original_plugins)
        _sync_active_plugins_after_isolation(ctx)
        _modops().repair_active_masters(ctx)
    def attempt(active):
        nonlocal launches
        if launches >= max_launches: return {"crashed": True, "reason": "MAX_LAUNCHES"}
        restore_order(active)
        _modops().backup_saves(ctx)
        launched_at, outcome = time.time(), launcher(ctx, minutes=minutes, qa_save=qa_save)
        if not outcome.get("crashed", True) and outcome.get("verified"): outcome = _try(lambda: (require_desktop_lease("soak_last_good"), outcome)[1], exc=DesktopLeaseError, on_err=lambda e: {"crashed": True, "reason": "DESKTOP_LEASE_LOST", "error": str(e)})
        if outcome.get("crashed") and not outcome.get("crash") and outcome.get("reason") not in ("DESKTOP_LEASE_LOST", "SKYRIM_OWNERSHIP_UNVERIFIED"): outcome["triage"] = triage_missing_crashlog(ctx, launched_at)
        launches += 1
        trace.append({"attempt": launches, "enabled": len(active), "outcome": outcome.get("reason", "UNKNOWN"), "dialog": outcome.get("dlls"), "stall": outcome.get("stall"), "crashed": outcome.get("crashed", True)})
        return outcome
    result, dialog_culprits, triage_culprits = None, [], []
    try:
        first = attempt(enabled)
        while first.get("crashed") and first.get("triage", {}).get("probable_mod", "unknown") != "unknown" and launches < max_launches and getattr(ctx, "_autodebug_retries", 0) < 3:
            import modops_autodebug
            cand = first["triage"]["probable_mod"]
            if (iso := modops_autodebug.quarantine(ctx, cand, modops_autodebug.catalogue_for_quarantine(ctx)))["status"] != "QUARANTINED":
                print(f"[triage] soak isolation refused: {cand} ({iso.get('reason')})")
                break
            ctx._autodebug_retries = getattr(ctx, "_autodebug_retries", 0) + 1
            print(f"[triage] soak retry {ctx._autodebug_retries}/3: {cand}")
            triage_culprits.append(cand)
            enabled, candidates = [m for m in enabled if m != cand], [m for m in candidates if m != cand]
            first = attempt(enabled)
        while first.get("reason") == "DLL_DIALOG" and launches < max_launches:
            owners, alnum = [], lambda t: re.sub(r"[^a-z0-9]", "", t.casefold())
            for dll in {d.casefold() for d in first.get("dlls", [])}:
                provs = [m for m in enabled if any(f.name.casefold() == dll for f in (ctx.mo2 / "mods" / m).rglob("*.dll"))]
                if not provs and not dll.endswith(".dll") and (key := re.sub(r"[^a-z0-9]", "", dll)): provs = [m for m in enabled if any((alnum(m).startswith(key) or key.startswith(alnum(f.stem)) and len(alnum(f.stem)) >= 4) for f in (ctx.mo2 / "mods" / m).rglob("*.dll"))]
                if provs: owners.append(provs[-1])
            if not (owners := list(dict.fromkeys(owners))): break
            import modops_autodebug
            allowed, cat_q = [], modops_autodebug.catalogue_for_quarantine(ctx)
            for owner in owners:
                okay, reason = modops_autodebug.can_quarantine(ctx, owner, cat_q)
                allowed.append(owner) if okay else print(f"[triage] DLL dialog quarantine refused for {owner}: {reason}")
            if not allowed or getattr(ctx, "_autodebug_retries", 0) >= 3: break
            _quarantine(ctx, allowed)
            print(f"[triage] auto-disabled DLL-dialog provider(s): {', '.join(allowed)}; snapshot: {snap}; restore: {modops_autodebug.restore_command(snap)}")
            ctx._autodebug_retries = getattr(ctx, "_autodebug_retries", 0) + 1
            dialog_culprits.extend(allowed)
            enabled, candidates = [n for n in enabled if n not in allowed], [n for n in candidates if n not in allowed]
            first = attempt(enabled)
        if not first.get("crashed", True) and first.get("process_alive", False):
            verified = bool(first.get("verified", False))
            result = {"status": "PASS" if verified else "BOOTED", "culprits": [], "verified": verified}
            if verified: write_json(last_good, {"enabled_mods": enabled, "date": dt.datetime.now(dt.timezone.utc).isoformat()})
        elif first.get("reason") in ("MAIN_MENU_TIMEOUT", "MAIN_MENU_STALL_EXIT"): result = {"status": "UNRESOLVED", "culprits": [], "reason": first["reason"], "stall": first.get("stall"), "evidence": first.get("crash") or {}}
        elif first.get("reason") in ("GAME_NOT_LAUNCHED", "DLL_DIALOG", "QA_DRIVER_UNVERIFIED", "SKYRIM_ALREADY_RUNNING", "DESKTOP_LEASE_LOST", "SKYRIM_OWNERSHIP_UNVERIFIED"): result = {"status": "UNRESOLVED", "culprits": [], "reason": first["reason"], "dialog": first.get("dlls"), "evidence": first.get("crash") or {}}
        else: result = {"status": "UNRESOLVED", "culprits": [], "reason": first.get("reason", "UNKNOWN"), "suspects": (crash := first.get("crash") or {}).get("suspects") or {}, "candidate_mods": candidates, "evidence": crash, "triage": first.get("triage")}
    finally: restore_order(enabled)
    report = {"schema": "modops.soak.v1", "status": result["status"] if result else "ERROR", "result": result, "launches": launches, "max_launches": max_launches, "trace": trace, "qa_save": str(qa_save), "snapshot": str(snap), "restore_command": __import__("modops_autodebug").restore_command(snap), "dll_dialog_disabled": dialog_culprits, "triage_disabled": triage_culprits, "start_command": START_COMMAND, "formal_saves_loaded": False, "triage": first.get("triage") if "first" in locals() else None, "automatic_retries": getattr(ctx, "_autodebug_retries", 0)}
    write_json(ctx.profile_dir / "modops-soak.json", report)
    return report
C1_GUARD_PROCESSES = ("skyrimse.exe", "modorganizer.exe", "usvfs_proxy_x64.exe", "usvfs_proxy_x86.exe")
def running_process_names():
    """Image names of every running process (Toolhelp32 snapshot)."""
    return [exe for _, exe in _toolhelp_processes(strict=True).values()]
def c1_blockers(processes):
    """Guarded processes still alive (USVFS proxies keep INI handles)."""
    return sorted({str(n).casefold() for n in processes()} & set(C1_GUARD_PROCESSES))
def _files(root, ext):
    root = Path(root)
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() == ext) if root.is_dir() else []
