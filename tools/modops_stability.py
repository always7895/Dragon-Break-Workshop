from modops_shared import use_shared, try_or as _try, wapi
use_shared(globals())
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
from modops_hardware import INTEL_FG_MIN_GIB as _har_INTEL_FG_MIN_GIB, vram_class_gib as _har_vram_class_gib
from modops_rules import keep_list as _rul_keep_list
def _k32(): return wdll("kernel32")
def _u32(): return wdll("user32")
def _ps_json(cmd, *, runner=None, timeout=12): return ps_json(cmd, runner=runner, timeout=timeout)
def _nvsmi_lines(query, exe=None, runner=None):
    if not (bin_ := exe or shutil.which("nvidia-smi")): return []
    r = _try(lambda: (runner or subprocess.run)([bin_, f"--query-gpu={query}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8, check=False, creationflags=NO_WINDOW), None, (OSError, ValueError, _SubErr))
    return r.stdout.splitlines() if r and r.returncode == 0 else []
def _swap_dir(staged, target, previous):
    moved = False
    try:
        if exi(target):
            target.rename(previous)
            moved = True
        staged.rename(target)
    except BaseException:
        if moved: previous.rename(target)
        raise
import csv, ctypes, datetime as dt, signal
from ctypes import wintypes as W
from ctypes.wintypes import BOOL, DWORD, HANDLE, HWND
load_consts(globals(), "stability_rx")
import modops_rules, modops_toolpins as toolpins, modops_hardware as _hw
from modops_conflicts import iter_records, ordered_mods, plugin_paths, profile_mods, read_tes4
from modops_tool_engine import NO_WINDOW, PLUGIN_SUFFIXES as PLUGIN_LIGHT_SUFFIXES, manifest, modops as _modops, require_idle, rows
_SKSE_INI, _SKYRIM_INI, _CS_C1 = (manifest(n, "settings-surface") for n in _QT35)
from modops_hardware import GIB, TUNE_FG_MIN_HZ, build_hardware_report, vrr_frame_cap
LOOT_PIN, LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN = toolpins.SOURCES["loot"], *toolpins.LISTS.values()
_plugin_list = active_plugins_list
_HEADER_MEMO = StatMemo(8192, copy_on_return=False, racy_window_ns=0, small_sha_bytes=0)
_HEADER_CACHE = _HEADER_MEMO
def _read_header(path):
    def _parse(p):
        with Path(p).open("rb") as f:
            try: sz = os.fstat(f.fileno()).st_size
            except _E_AO: sz = fsz(p)
            header = read_tes4(f, sz)
        return header["start"] - 24, header["flags"]
    return _HEADER_MEMO.get_or_compute(path, _parse)
def scan_formids(path, *, strict=True):
    size = fsz(path := Path(path))
    formids = []
    bad_idx = total_records = 0
    with path.open("rb") as f:
        header = read_tes4(f, size)
        masters = header["masters"]
        for pos, _kind, _flags, formid, _end, _dial in iter_records(f, size, header["start"]):
            if not formid: continue
            index = formid >> 24
            total_records += 1
            if llt(masters, index):
                if strict:
                    raise ValueError('MALFORMED_MASTER_INDEX: cannot safely flag {}: unresolved FormID master index {} at offset {}'.format(pn_of(path), index, pos))
                bad_idx += 1
                continue
            if leq(masters, index): formids.append(formid & 0x00ffffff)
    return {"flags": header["flags"], "masters": masters, "new_records": len(formids), "new_ids": formids, "all_records": total_records,
            "hedr_version": header["version"], **({"malformed_master_index": bad_idx} if bad_idx else {})}
def eligibility(info):
    if info.get("malformed_master_index"): return _QT1008
    if (flags := g0(info, "flags")) & 1: return _QT100
    if flags & LIGHT_FLAG: return _QT101
    if vge(info, "new_records", 4096): return _QT102
    low = 1 if (gnum(info, "hedr_version")) >= 1.705 else 0x800  # HEDR >= 1.71 allows 0x001-0xFFF; < 1.71 allows 0x800-0xFFF
    return _QT103 if any((not low <= fid <= 4095 for fid in info['new_ids'])) else _QT104
def plugin_owner_id(entry):
    modid, fileid = gg(entry, 'modid fileid')
    return f'{modid}:{fileid}' if modid is not None and fileid is not None else 'name:{}|archive:{}|sha256:{}'.format(gstr(entry, 'name'),
            gstr(entry, 'archive'), gstr(entry, 'sha256'))
def plugin_light_rules_hash(rules, entries):
    keyed = defaultdict(list)
    for entry in entries:
        scoped = _modops().install_rule_inputs(rules, {"name": "", **entry})
        if (values := pick_in(scoped, PLUGIN_LIGHT_RULE_FIELDS)): vapp(keyed, plugin_owner_id(entry), values)
    canonical = {}
    for owner, values in keyed.items():
        ordered = sk(values, lambda value: jdump(value, sort_keys=True, separators=_QT105))
        canonical[owner] = ordered[0] if leq(ordered, 1) else ordered
    return sha256_bytes(jdump(canonical, sort_keys=True, separators=_QT105).encode())
def plugin_light_path(): return Path(env("MODOPS_PLUGIN_LIGHT") or _modops().ROOT / 'config/plugin-light.json')
def _plugin_light_name(name): return (is_text(name) and bool(name) and "/" not in name and chr(92) not in name and cfin(Path(name).suffix,
        PLUGIN_LIGHT_SUFFIXES))
def load_plugin_light_table(path=None):
    if ndict((rows := og(read_json_or(Path(path or plugin_light_path())), "plugins"))): return {}
    occ = defaultdict(int)
    for name in rows:
        if _plugin_light_name(name): occ[name.casefold()] += 1
    return {name.casefold(): mkd('name light owners rules', name, v["light"], list(v["owners"]), v["rules"]) for name,
            v in rows.items() if (_plugin_light_name(name) and veq(occ, name.casefold(),
                    1) and is_dict(v) and is_bool(v.get("light")) and gt_l(v, "owners") and allm(is_text, v["owners"]) and gt_s(v, "rules"))}
def _mod_plugin_files(folder):
    if nisd(folder): return
    with os.scandir(folder) as it:
        return {ncf(e): p_ent(e) for e in it if cf_end(e.name, tuple(PLUGIN_LIGHT_SUFFIXES)) and isf(e)}
def installed_plugin_sources(ctx, entries):
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    obs = []
    for row in entries:
        if ng(row, "plugins") or not gt1(row, "enabled") or ntext(gnm(row)) or (present := _mod_plugin_files(ent_dir(ctx, row))) is None: continue
        for plugin in gl(row, "plugins"):
            if (found := present.get(plugin.casefold()) if is_text(plugin) else None) is not None:
                ap(obs, plugin, row["name"], found)
                visible.setdefault(plugin.casefold(), {"name": found.name, "path": found, "provider": row["name"]})
    if (overwrite := m2(ctx, 'overwrite')).is_dir(): visible.update({ncf(p): {"name": p.name, "path": p,
            "provider": "<overwrite>"} for p in sdir(overwrite) if p.is_file() and extl(p) in PLUGIN_LIGHT_SUFFIXES})
    return visible, obs
def _plugin_light_commit():
    with _sup(OSError, _SubErr):
        done = run_hidden(["git", "-C", str(_modops().ROOT), "rev-parse", "HEAD"], timeout=5)
        if done.returncode == 0 and _QR106.fullmatch(head := done.stdout.strip()): return head.lower()
    return "unknown"
def plugin_light_inventory(ctx, entries):
    visible, obs = installed_plugin_sources(ctx, entries)
    owners = defaultdict(list)
    names = {}
    installed = defaultdict(list)
    pend_own = {}
    for row in entries:
        if is_dict(row) and gt1(row, "enabled"):
            for name in gl(row, "plugins"):
                if _plugin_light_name(name):
                    vapp(owners, name.casefold(), row)
                    names.setdefault(name.casefold(), name)
    for name, _prov, path in obs: vapp(installed, name.casefold(), path)
    counts = mkd('light full not_found unreadable left_out', 0, 0, 0, 0, 0)
    plugins = {}
    def pending_owner(row):
        if (ident := id(row)) not in pend_own:
            name = gnm(row)
            if not (pending := ntext(name)) and isd(mp(ctx, name)):
                try:
                    if isf(receipt := mp(ctx, name, ".modops-install.json")):
                        ban(ndict(meta := _modops().load_json(receipt)), "invalid install receipt")
                        pending = not _modops().install_rule_inputs_current(meta, _modops().install_rule_inputs(ctx.rules, row))
                    pending = pending or _modops().requires_install(ctx, row)
                except _E_OV: pending = True
            pend_own[ident] = pending
        return pend_own[ident]
    for key in sorted(names):
        if (winner := visible.get(key)) is None: counts["not_found"] += 1
        elif amap(pending_owner, owners[key]): counts["left_out"] += 1
        else:
            classes = _try(lambda: {extl(p) == ".esl" or bool(_read_header(p)[1] & LIGHT_FLAG) for p in {cf(p.resolve()): p
                    for p in [winner["path"]] + installed[key]}.values()}, None, (OSError, ValueError, _serr))
            if not classes: counts["unreadable"] += 1
            elif lne(classes, 1): counts["left_out"] += 1
            else:
                light = next(iter(classes))
                plugins[names[key]] = {"light": light, "owners": sorted(map(plugin_owner_id, owners[key])), "rules": plugin_light_rules_hash(ctx.rules, owners[key])}
                counts["light" if light else "full"] += 1
    return {"__policy__": {"generated_by": "modops.py plugin-light", "commit": _plugin_light_commit(), "profile": ctx.profile}, "plugins": plugins}, counts
def measure_plugin_budget(ctx, entries, *, pre_scanned=None):
    idents = {n.casefold(): {"name": n, "light": False, "unknown": False} for n in _modops().BASE_MASTERS}
    owners = defaultdict(list)
    pending_repl = set()
    for row in entries:
        if not gt1(row, "enabled"): continue
        ml = row.get("light")
        if ctx is not None and gin(row, "kind", _QT300) and _try(lambda: _modops().requires_install(ctx, row), True,
            (OSError, ValueError)): pending_repl.add(gcf(row, "name"))
        for name in gl(row, "plugins"):
            k = name.casefold()
            vapp(owners, k, row)
            idents[k] = {"name": sub2(idents, k, "name") if k in idents else name,
                    "light": (sub2(idents, k, "light") if k in idents else True) and (ml is True), "unknown": (sub2(idents, k,
                            "unknown") if k in idents else False) or (ml is None)}
    visible = {}
    inst_obs = []
    if ctx is not None:
        for name in _modops().implicit_game_plugins(ctx): idents.setdefault(name.casefold(), {"name": name, "light": False, "unknown": False})
        visible, inst_obs = installed_plugin_sources(ctx, entries)
        for name in active_plugins_list(ctx.profile_dir): idents.setdefault(name.casefold(), {"name": name, "light": False, "unknown": True})
    recorded_table = load_plugin_light_table() if ctx is not None else {}
    result = {k: 0 for k in _QT34}
    result.update({k: [] for k in _QT33})
    result["installed_headers_observed"] = [_try(lambda p=path: {"plugin": plugin, "provider": provider,
            "light": extl(p) == ".esl" or bool(_read_header(p)[1] & LIGHT_FLAG)}, exc=(OSError, ValueError,
                    _serr), on_err=lambda e, pl=plugin, pr=provider: {"plugin": pl, "provider": pr,
                            "unreadable": ename(e)}) for plugin, provider, path in inst_obs]
    def oname(r): return cfn(r) if gt_s(r, "name") else ""
    def ptargets(r): return {t.casefold() for t in gl(r, "patch_for") if is_text(t)} if gt_l(r, "patch_for") else set()
    for key, identity in idents.items():
        item = visible.get(key)
        pending = []
        if item is not None and item["provider"]:
            prov = cfk(item, "provider")
            cands = owners[key]
            reached = {cfk(item, "provider")}
            while (desc := {oname(r) for r in cands if oname(r) and oname(r) not in reached and ptargets(r) & reached}): reached.update(desc)
            pending = [r for r in cands if oname(r) in reached - {prov} and nany((oname(r) in ptargets(o) for o in cands if oname(o) in reached))]
        if pending or any(oname(r) in pending_repl for r in owners[key]): item, pending = None, pending or owners[key]
        if item is None:
            explicit_full = any(gfl(r, "light") for r in owners[key])
            cand = recorded_table.get(key) if owners[key] and not explicit_full else None
            record = cand if cand is not None and veq(cand, "owners", sorted(map(plugin_owner_id, owners[key]))) and veq(cand, "rules",
                    plugin_light_rules_hash(ctx.rules, owners[key])) else None
            kind = "recorded" if record is not None else "assumed"
            result[kind] += 1
            light = record["light"] if record is not None else (not explicit_full and (all(gis(r, "light") for r in pending) if pending else identity["light"]))
            if record is None and (any(gno(r, "light") for r in pending) if pending else identity["unknown"]): vapp(result, "provisional_plugins",
                    identity["name"])
            result[f"{kind}_{'light' if light else 'full'}"] += 1
        else:
            try: _, flags = _read_header(path := item["path"])
            except _E_OVS as exc:
                result["unreadable"] = result["unreadable"] + 1
                light = False
                vapp(result, "unreadable_headers", {"plugin": identity["name"], "detail": str(exc)})
            else:
                result["measured"] = result["measured"] + 1
                light = extl(path) == ".esl" or bool(flags & LIGHT_FLAG)
                _c0 = identity["name"]
                vapp(result, "measured_plugin_classes", {"plugin": _c0, "light": light})
                result["measured_" + ("light" if light else "full")] += 1
                if (not light and not flags & 1 and extl(path) == ".esp"
                        and item["provider"] and not _capacity_generated_provider(ctx, item["provider"])):
                    try:
                        sc_info = og(pre_scanned, _pnc(str(path)))
                        if eligibility(scan_formids(path) if sc_info is None else sc_info)[0]:
                            result["safe_esl_candidates"] += 1
                            vapp(result, "safe_esl_plugins", _c0)
                    except (OSError, ValueError, _serr, KeyError, IndexError) as exc:
                        vapp(result, "scan_failures", {"plugin": _c0, "detail": str(exc)})
        result["light" if light else "full"] += 1
    upd_k(result, 'projected_full projected_light', result["full"] - result["safe_esl_candidates"], result["light"] + result["safe_esl_candidates"])
    return result
def plugin_light_mismatches(measurement):
    ban(ndict(measurement) or nlist(measurement.get("measured_plugin_classes")), "plugin budget measurement unavailable")
    if not (table := load_plugin_light_table()): return []
    return sk([{"plugin": r["plugin"], "recorded": "light" if saved["light"] else "full",
            "measured": "light" if r["light"] else "full"} for r in measurement["measured_plugin_classes"] if (saved := table.get(cfk(r,
                    "plugin"))) is not None and vne(saved, "light", r["light"])], kcf("plugin"))
def _capacity_generated_provider(ctx, provider):
    root = mp(ctx, provider)
    return any(exi(root / n) or (root / n).is_symlink() for n in _QT32)
def capacity(ctx, *, fix=False, snapshot_fn=None):
    from modops_compact import all_dependents, CompactSkip
    raw_active = _plugin_list(ctx.profile_dir)
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    seen_act = cfs(raw_active)
    active = [*raw_active, *(n for n in _modops().implicit_game_plugins(ctx) if cfnin(n, seen_act) and cfin(n, visible))]
    dependencies = defaultdict(set)
    details = {}
    problems = []
    notes = []
    for name in active:
        if not (item := visible.get(name.casefold())):
            ap_d(problems, 'plugin reason', name, "ACTIVE_PLUGIN_MISSING")
            continue
        p = item["path"]
        cand = extl(p) == ".esp" and bool(item["provider"])
        try:
            with p.open("rb") as f: header = read_tes4(f, fsz(p))
            hdr_light = extl(p) == ".esl" or bool(header["flags"] & LIGHT_FLAG)
            def on_scan_err(e, n=name): return ap_d(notes, 'plugin reason detail', n, "FORMID_SCAN_FAILED", str(e)) and None
            scanned = _try(lambda p=p: scan_formids(p), exc=(ValueError, _serr), on_err=on_scan_err) if cand and not hdr_light else None
            info = ({**scanned, "scanned": True} if scanned is not None else
                    mkd('flags masters new_records new_ids all_records unscannable scanned',
                        header["flags"], header["masters"], 0, [], 0, cand and not hdr_light, False,
                    ))
        except _E_OVS as exc:
            ap_d(problems, 'plugin reason detail', name, "HEADER_INVALID", str(exc))
            continue
        for master in info["masters"]: vadd(dependencies, master.casefold(), name)
        details[name] = mkd('name path provider light info', name, p, item["provider"], extl(p) == ".esl" or bool(info["flags"] & LIGHT_FLAG), info)
    dep_failed = bool(_try(lambda: [vupd(dependencies, p, d) for p, d in all_dependents(ctx, gl(_modops().load_json(ctx.catalogue),
            "entries") if ctx.catalogue.is_file() else []).items()] and False, True, (CompactSkip, OSError, ValueError)))
    totals = {"full": sum(nv(d, "light") for d in details.values()), "light": sum_p(details.values(), "light")}
    cands = []
    generated = {}
    for name, d in details.items():
        if extl(d["path"]) != ".esp" or nv(d, "provider"): continue
        ok, reason = eligibility(d["info"])
        if (prov := d["provider"]) not in generated: generated[prov] = _capacity_generated_provider(ctx, prov)
        if generated[prov]: ok, reason = _QT107
        elif vget(d, "info", "unscannable"): ok, reason = _QT108
        if reason == "NEW_FORMID_OUT_OF_RANGE" and dep_failed: reason = "DEPENDENCY_SCAN_UNVERIFIED"
        if nv(d, "light"): ap_d(cands, 'plugin mod eligible reason dependents new_records', name, prov, ok, reason, sorted(gt(dependencies,
                name.casefold())), sub2(d, "info", "new_records"))
    wanted = [c for c in cands if c["eligible"]]
    merge = [c["plugin"] for c in cands if nv(c, "eligible") and vnin(c, "reason", _QT31) and nv(c, "dependents") and vlt(c, "new_records", 4096)]
    _c0 = len(wanted)
    _c1, _c2 = gv(totals, 'full light')
    result = mkd(
            'schema limit_full limit_light implicit_included counts projected_after_fix candidates merge_candidates issues not_flaggable '
                'flagged compacted skipped snapshot archive_blocks symlink_blocks path_name_blocks unreadable_blocks', "modops.capacity.v1",
                    FULL_LIMIT, LIGHT_LIMIT, True, totals, {"full": _c1 - _c0, "light": _c2 + _c0}, cands, merge, problems, notes, [], [], [], None,
                        [], [], [], [])
    if isf(ctx.catalogue):
        try:
            pre = {_pnc(vs(d, "path")): d["info"] for d in details.values() if vget(d, "info", "scanned")}
            m = measure_plugin_budget(ctx, _modops().read_catalogue(ctx), pre_scanned=pre)
            result["budget_measurement"] = m
            for k in _QT30: result[k] = {"total": m[k], "full": m[f"{k}_full"], "light": m[f"{k}_light"]}
        except _E_OV as exc: result["budget_measurement_error"] = _err(exc)
    if fix:
        ban(problems, "cannot modify malformed/missing plugins: " + str(problems[:5]))
        import modops_relief as rel
        from modops_compact import preview_one, compact_capacity
        allow_sl = bool(gaf(ctx, "allow_save_loss"))
        potential = by_veq(cands, "reason", "NEW_FORMID_OUT_OF_RANGE")
        need_pot = bool(gaf(ctx, "compact")) or _c1 > rel.FULL_PRESSURE
        pack_est = len(gseq(rel.pack_loose_asset_packs(ctx, force=True, dry_run=True), "packs")) if gaf(ctx, "pack_assets") else 0
        may_l3 = bool(gaf(ctx, "merge_patches")) or (_c2 + len(wanted) + (len(potential) if need_pot else 0) + pack_est) > rel.LIGHT_MERGE_TRIGGER
        may_l4 = bool(gaf(ctx, "esmify"))
        raw_idx = [
            *wanted, *(potential if need_pot else ()),
            *([mkd("plugin mod", n, d["provider"]) for n, d in details.items() if d["light"] and d["provider"]] if may_l3 else ()),
            *([mkd("plugin mod", n, d["provider"]) for n, d in details.items() if d["provider"] and extl(d["path"]) == ".esp"] if may_l4 else ()),
        ]
        seen_idx = set()
        idx_cands = [c for c in raw_idx if (k := cfk(c, "plugin")) not in seen_idx and not seen_idx.add(k)]
        ref_idx = None
        if idx_cands:
            from modops_vfs_engine import build_reference_index
            ref_idx = build_reference_index(ctx, idx_cands, progress_every=0)
            result.update(pick_k(ref_idx, _QT301), reference_index={"candidates": ref_idx["candidate_count"], "files": ref_idx["scanned_files"],
                "archives": ref_idx["scanned_archives"]})
        l1_ok, l1_pre_skip, _ = rel.apply_layer1(ctx, wanted, reference_index=ref_idx, allow_save_loss=allow_sl, dry_run=True) if wanted else ([], [], None)
        _c0_real = len(l1_ok)
        pressure_l2 = (_c1 - _c0_real) > rel.FULL_PRESSURE
        allow = bool(gaf(ctx, "compact")) or pressure_l2
        proven = []
        pre_skipped = []
        if allow:
            need_l2 = max(0, (_c1 - _c0_real) - rel.FULL_PRESSURE) if pressure_l2 and not gaf(ctx, "compact") else None
            for c in sk(potential, lambda x: g0(x, "new_records")):
                if ng(c, "mod"): continue
                if need_l2 is not None and lge(proven, need_l2): break
                ok, reason = preview_one(ctx, c["plugin"], provider=c["mod"], dependents=gseq(c, "dependents"),
                                         reference_index=ref_idx, allow_hedr_upgrade=pressure_l2)
                (proven if ok else pre_skipped).append(c if ok else mkd('plugin mod status reason', c["plugin"], c["mod"], "SKIPPED", reason))
        will_l3 = bool(gaf(ctx, "merge_patches")) or (_c2 + _c0_real + len(proven) + pack_est) > rel.LIGHT_MERGE_TRIGGER
        l3_saved = (rel.estimate_layer3_savings(ctx, reference_index=ref_idx, allow_save_loss=allow_sl, force=True,
                    assumed_light=cfs(plki(l1_ok + proven, "plugin")), assumed_compacted=cfs(plki(proven, "plugin"))) if will_l3 else 0)
        forecast = {"full": _c1 - _c0_real - len(proven), "light": _c2 + _c0_real + len(proven) + pack_est - l3_saved}
        result["preflight"] = {"allow_compact": allow, "verified": plk(proven, "plugin"), "forecast": forecast}
        if vgt(forecast, "full", FULL_LIMIT) or vgt(forecast, "light",
                LIGHT_LIMIT): raise ValueError(
                        'plugin capacity still over limits BEFORE writes; projected full={}, light={}; merge candidates={}'.format(forecast['full'],
                                forecast['light'], merge[:25]))
        files = [mp(ctx, c["mod"], c["plugin"]) for c in l1_ok + proven]
        mods_root = m2(ctx, "mods")
        for c in proven:
            files.extend((mp(ctx, c["mod"], ".modops-compact"), mp(ctx, c["mod"], ".modops-relief")))
            for pfx in ("Sound/Voice/", "Meshes/Actors/Character/FaceGenData/FaceGeom/", "Textures/Actors/Character/FaceGenData/FaceTint/"):
                if isd(ad := mp(ctx, c["mod"], pfx + c["plugin"])): files.append(ad)
            for dep in gseq(c, "dependents"):
                if (dv := visible.get(dcf := dep.casefold())) and (dp := dv.get("provider")):
                    files.extend((dv["path"], mp(ctx, dp, ".modops-compact"), mp(ctx, dp, ".modops-relief")))
                elif isd(mods_root):
                    for md_d in mods_root.iterdir():
                        if isd(md_d) and isf(dp_f := nx((q for q in md_d.iterdir() if isf(q) and ncf(q) == dcf))):
                            files.extend((dp_f, md_d / ".modops-compact", md_d / ".modops-relief"))
        snap_files = uniq(files + ([mp(ctx, c["mod"], ".modops-relief") for c in l1_ok] if snapshot_fn is None else []))
        need_snap = bool(snap_files or will_l3 or may_l4 or gaf(ctx, "pack_assets"))
        snap = None
        if (snap := (snapshot_fn or (lambda paths: _modops().snapshot(ctx, mod_files=paths)))(snap_files) if need_snap else None):
            _c3 = str(snap)
            result["snapshot"] = _c3
            if proven: result["compact_snapshot"] = _c3
            ctx._extra_snapshots = [*getattr(ctx, "_extra_snapshots", ()), _c3]
        prev_tids = plks(rel._act_txs(ctx), "tx_id")
        try:
            l1_flag, l1_skip, _ = rel.apply_layer1(ctx, l1_ok, reference_index=ref_idx, allow_save_loss=allow_sl)
            for fn in l1_flag:
                if (det := details.get(fn)) is not None:
                    det["light"] = True
                    det["info"] = {**det["info"], "flags": g0(det["info"], "flags") | LIGHT_FLAG}
                vapp(result, "flagged", fn)
            result["compacted"], result["skipped"] = compact_capacity(ctx, proven, allow=allow, reference_index=ref_idx, allow_hedr_upgrade=pressure_l2)
            vext(result, "skipped", l1_pre_skip + l1_skip)
            if not allow: result["skipped"].extend(mkd('plugin mod status reason', c["plugin"], c.get("mod"), "SKIPPED",
                    "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT") for c in potential)
            seen_sk = plks(result["skipped"], "plugin")
            vext(result, "skipped", (r for r in pre_skipped if vnin(r, "plugin", seen_sk)))
            actual = cnt_veq(result["compacted"], "status", "COMPACTED")
            l1_cnt = len(l1_flag)
            result["counts"] = {"full": _c1 - l1_cnt - actual, "light": _c2 + l1_cnt + actual}
            if gaf(ctx, "pack_assets"):
                ap_r = result["asset_packs"] = rel.pack_loose_asset_packs(ctx, force=True)
                if geq(ap_r, "status", "PACKED"): result["counts"]["light"] += len(gseq(ap_r, "packs"))
            if gaf(ctx, "merge_patches") or sub2(result, "counts", "light") > rel.LIGHT_MERGE_TRIGGER:
                l3 = result["layer3"] = rel.apply_layer3(ctx, force=bool(gaf(ctx, "merge_patches")), reference_index=ref_idx, allow_save_loss=allow_sl)
                if geq(l3, "status", "MERGED"): result["counts"]["light"] -= vl(l3, "merged") - vl(l3, "created")
            if may_l4: result["layer4"] = rel.apply_layer4(ctx, force=True, reference_index=ref_idx, allow_save_loss=allow_sl)
            ban(sub2(result, "counts", "full") > FULL_LIMIT or sub2(result, "counts",
                    "light") > LIGHT_LIMIT, "post-write plugin budget differs from preflight")
        except BaseException as exc:
            rb_err = []
            for t in reversed([t for t in rel._act_txs(ctx) if vnin(t, "tx_id", prev_tids)]):
                try: rel.restore_relief(ctx, tx_id=t["tx_id"])
                except Exception as rexc:
                    rb_err.append(rexc)
                    if hasattr(exc, "add_note"): exc.add_note('relief rollback failed ({}): {}'.format(t['tx_id'], rexc))
            if snap is not None and snapshot_fn is None and not rb_err:
                _modops().restore(Path(snap))
                ctx._extra_snapshots = [v for v in ctx._extra_snapshots if str(v) != str(snap)]
            raise
    result["projected_after_compaction"] = dict(result["counts"])
    comp_set = {x["plugin"] for x in result["compacted"] if veq(x, "status", "COMPACTED")}
    result["remaining_full"] = sk([{"plugin": n, "new_records": g0(d["info"], "new_records")} for n, d in details.items() if nv(d,
            "light") and n not in result["flagged"] and n not in comp_set], lambda r: (-r["new_records"], cfk(r, "plugin")))
    result["over_capacity"] = sub2(result, "counts", "full") > FULL_LIMIT or sub2(result, "counts", "light") > LIGHT_LIMIT
    return result
def _installed_version(folder):
    if isf((meta := folder / ".modops-install.json")):
        data = read_json_or(meta, encoding="utf-8")
        return gs_o(data, "version") if is_dict(data) else ""
    if isf(meta := folder / "meta.ini"):
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        with _sup(ValueError, configparser.Error):
            cp.read(meta, encoding="utf-8-sig")
            return cp.get("General", "version", fallback="")
    return ""
def baseline_status(ctx, entries):
    rows = gl(read_json(ctx.catalogue),
            "stability_baseline")
    installed = cfs(ordered_mods(ctx.profile_dir))
    selected = by_cfn(entries)
    results = []
    for item in rows:
        name = item["name"]
        status = "READY"
        problem = ""
        expected = str(g2(selected, name.casefold(), "version") or item["version"])  # the selected row is what gets installed
        if veq(item, "install_kind", "root"):
            if (missing := [f for f in gl(item,
                    "root_files") if not ctx.game or nisf(gm(ctx, f))]): status, problem = "MISSING", "game-root files: " + jc(missing)
        elif gno(selected, name.casefold()): status, problem = _QT110
        elif nisd(mp(ctx, name)) or cfnin(name, installed): status, problem = _QT111
        else:
            seen = _installed_version(mp(ctx, name))
            if seen and seen != expected: status, problem = "VERSION_MISMATCH", 'installed {}, required {}'.format(seen, expected)
            elif not seen: status, problem = _QT112
        ap_d(results, 'name version source_page verification status detail', name, expected, item["source_page"], item.get("verification",
                "UNVERIFIED"), status, problem)
    return mkd('schema items ready blockers unverified', "modops.stability-baseline.v1", results,
            not (blockers := by_veq(results, "status", "MISSING")), blockers, [r["name"] for r in results if vin(r, "verification",
                    _QT1009) or vin(r, "status", _QT1010)])
def _section_values(text, settings):
    nl = "\r\n" if "\r\n" in text else "\n"
    wanted = {(s.casefold(), k.casefold()): (s, k, str(v)) for (s, k), v in settings.items()}
    found = set()
    section = ""
    out = []
    for line in slines(text):
        if (hdr := _QR115.match(line)): section = scf(hdr[1])
        match = _INI_KV_RE.match(line)
        if (ident := (section, scf(match[2])) if match else None) not in wanted:
            out.append(line)
            continue
        _, key, value = wanted[ident]
        _c0 = match[4]
        suffix = comment[1] if (comment := _QR116.search(_c0)) else ""
        old = _c0[:comment.start()].strip() if comment else _c0.strip()
        if ident in found and suffix: out.append(match[1] + suffix.lstrip() + (match[5] or nl))
        if ident in found: continue
        found.add(ident)
        out.append(line if old == value else '{}{} = {}{}{}'.format(match[1], key, value, suffix, match[5] or nl))
    text = j0(out)
    for ident, (sec, key, value) in wanted.items():
        if ident in found: continue
        if not sec:
            text = '{} = {}{}'.format(key, value, nl) + text
            continue
        lines = slines(text)
        if (marker := nx((i for i, l in enumerate(lines) if _rmatch(r"^\s*\[" + _resc(sec) + r"\]\s*(?:[;#].*)?$", l.rstrip("\r\n"), _RI)))) is None:
            text = (text + nl if text and new(text, _QT29) else text) + (nl if text else "") + '[{}]{}{} = {}{}'.format(sec, nl, key, value, nl)
        else:
            end = next((i for i in range(marker + 1, len(lines)) if _QR117.match(lines[i])), len(lines))
            if end and new(lines[end - 1], _QT29): lines[end - 1] += nl
            text = j0(lines[:end] + ['{} = {}{}'.format(key, value, nl)] + lines[end:])
    return text
def _tune_text(path):
    if nisf(path): return "", "utf-8", b""
    data = path.read_bytes()
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom): return data[len(bom):].decode(enc), enc, bom
    try: return data.decode(), "utf-8", b""
    except UnicodeDecodeError:
        enc = "latin-1"  # any byte, back unchanged
        return data.decode(enc), enc, b""
def _tune_values(text):
    result = {}
    section = ""
    for line in text.splitlines():
        if (hdr := _QR118.match(line)):
            section = scf(hdr[1])
            continue
        if (m := _QR9040.match(line)): push(result, (section, scf(m[1])), vstrip(_rsplit(r"(?:^|\s+)[;#]", m[2], maxsplit=1), 0))
    return result
def _toml_strip(line):
    q = ""
    esc = False
    for i, ch in enumerate(line):
        if q:
            if esc: esc = False
            elif q == '"' and ch == "\\": esc = True
            elif ch == q: q = ""
        elif ch in _QT4070: q = ch
        elif ch == "#": return line[:i].strip(), False
        elif ch == ";": return None, True
    return line.strip(), bool(q)
def parse_engine_fixes_toml(text):
    secs = {}
    seen_secs = set()
    errs = []
    raw_sec = sec = ""
    for i, line in enumerate(text.splitlines(), 1):
        s, bad = _toml_strip(line)
        if bad:
            errs.append('line {}: invalid TOML syntax: {}'.format(i, line.strip()[:80]))
            continue
        if not s: continue
        if hdr := _QR118.match(s):
            raw_sec = vstrip(hdr, 1)
            sec = raw_sec.casefold()
            if sec in seen_secs: errs.append('line {}: duplicate [{}]'.format(i, raw_sec))
            seen_secs.add(sec)
            sdd(secs, sec)
        elif m := _QR9040.match(s):
            rk = vstrip(m, 1)
            kcf = scf(m[1])
            bucket = sdd(secs, sec)
            if kcf in bucket: errs.append('line {}: duplicate {}.{}'.format(i, raw_sec, rk))
            bucket[kcf] = (raw_sec, rk, vstrip(m, 2))
        else: errs.append('line {}: {}'.format(i, s[:80]))
    p = gd(secs, "patches")
    t = qa_table("tune")
    v6_exp = any(nsw(k, _QT4069) for k in gd(secs, "experimental"))
    v6_fix = any_in(gd(secs, "fixes"), _QT4068)
    v6 = "enginefixes" in secs or any_in(t["ef_v6_keys"], p) or v6_exp or v6_fix
    v7_core = "memorymanager" in secs or any_in(t["ef_v7_keys"], p)
    v7 = v7_core or "beslcellloadbug" in gd(secs, "fixes")
    if v6 and v7: errs.append("mixed v6 and v7 EngineFixes.toml schema")
    return mkd('schema_version sections errors', "v6" if v6 and not v7_core else "v7", secs, errs)
def check_engine_fixes(ctx):
    if (path := _find_config(ctx, "SKSE/Plugins/EngineFixes.toml")) is None:
        return mkd('path schema_version ok bESLCellLoadBug missing wrong', None, "missing", False, False, ["EngineFixes.toml"], [])
    doc = parse_engine_fixes_toml(_tune_text(path)[0])
    ver, secs = gv(doc, 'schema_version sections')
    miss = []
    wrong = []
    for sec_c, key_c, want, mode in sub2(qa_table("tune"), "ef_checks", ver):
        if (row := gd(secs, sec_c.casefold()).get(key_c.casefold())) is None: miss.append(f"{sec_c}.{key_c}")
        elif vne(row, 0, sec_c) or vne(row, 1, key_c): wrong.append(f"{row[0]}.{row[1]}")
        elif (not mode and vne(row, 2, want)) or (mode and _try(lambda g=row[2]: int(g), -1, ValueError) < want): wrong.append('{}.{}={}'.format(sec_c, key_c, row[2]))
    esl_ok = ver == "v7" and not doc["errors"] and geq(gd(secs, "fixes"), "beslcellloadbug", _QT4067)
    return mkd('path schema_version ok bESLCellLoadBug missing wrong', str(path), ver, not (miss or wrong or doc["errors"]), esl_ok, miss, wrong)
def _find_config(ctx, relative):
    rel = Path(relative)
    roots = [m2(ctx, "overwrite")] + [mp(ctx, n) for n, on in profile_mods(ctx.profile_dir) if on]
    return nx((r / rel for r in roots if isf(r / rel)))
def _display_device_struct():
    return __import__("modops_win32").struct_t("DisplayDevice", "cb:D,name:WC*32,description:WC*128,flags:D,device_id:WC*128,device_key:WC*128")
def _primary_display_device():
    DisplayDevice = _display_device_struct()
    user32 = __import__("modops_win32").dll("user32")
    index = 0
    while True:
        dev = DisplayDevice()
        dev.cb = _csz(dev)
        if not user32.EnumDisplayDevicesW(None, index, _byr(dev), 0): return
        if dev.flags & 4: return dev
        index += 1
def _tune_hardware():
    facts = dict.fromkeys(_QT28)
    if not_nt(): return facts
    facts["vrr"] = _hw.nvapi_vrr()
    DevMode = __import__("modops_win32").struct_t(
        "DevMode", "device:WC*32,spec:W2*2,size:W2,extra:W2,fields:D*5,print:SH*5,form:WC*32,logpixels:W2,bpp:D,width:D,height:D,flags:D,frequency:D,tail:D*8",
    )
    with _sup(AttributeError, OSError):
        if dev := _primary_display_device():
            mode = DevMode()
            mode.size = _csz(mode)
            if __import__("modops_win32").dll("user32").EnumDisplaySettingsW(dev.name, -1, _byr(mode)):
                upd_k(facts, 'width height refresh_hz gpu', mode.width, mode.height, mode.frequency, dev.description)
    if gpu := _try(lambda: _hw.select_primary_gpu(_hw.probe_dxgi_adapters())):  # hybrid: dGPU, not display iGPU
        facts.update(gpu=gpu["description"], vram_mib=gpu["vram_bytes"] >> 20, **{k: v for k in _GPU_EXTRA_KEYS if (v := gpu.get(k)) is not None})
    rows_ = (row.rpartition(",") for row in _nvsmi_lines("name,memory.total")) if facts["gpu"] and not gpu else ()
    facts["vram_mib"] = facts["vram_mib"] or nx((int(m) for n, _, m in rows_ if scf(n) == scf(facts["gpu"]) and m.strip().isdigit()))
    return facts
def _physical_cores():
    query = _k32().GetLogicalProcessorInformationEx
    size = DWORD(0)
    query(0, None, _byr(size))
    _v1 = size.value
    if not _v1 or not query(0, buf := ctypes.create_string_buffer(_v1), _byr(size)): return
    offset = count = 0
    while offset + 8 <= _v1:
        rel, rec_size = _upf("<II", buf, offset)
        if rec_size < 8 or offset + rec_size > _v1: break
        count = count + (rel == 0)
        offset = offset + rec_size
    return count if count and offset == _v1 else None
def planning_hardware(ctx):
    facts = dict.fromkeys(_QT27)
    hw = _try(_tune_hardware, {}, (AttributeError, OSError, ValueError))
    facts.update(zip(_QT26, map(hw.get, _QT25)), vram_bytes=(gnum(hw, "vram_mib")) << 20 or None)
    facts["mo2_free_bytes"] = _try(lambda: shutil.disk_usage(ctx.mo2).free, None, (AttributeError, OSError, TypeError, ValueError))
    if not_nt(): return facts
    with _sup(ImportError, OSError):
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            if is_text(name := winreg.QueryValueEx(key, "ProcessorNameString")[0]) and name.strip(): facts["cpu_name"] = name.strip()
    facts.update({'ram_bytes': _try(lambda: int(_hw.memory_status().total_phys)), 'cpu_cores': _try(_physical_cores)})
    if not (gpu := facts["gpu_name"]): return facts
    sys_root = env("SystemRoot") or env("WINDIR")
    for exe in dict.fromkeys(filter(None, (shutil.which("nvidia-smi"), str(Path(sys_root, 'System32/nvidia-smi.exe')) if sys_root else None))):
        if leq(matches := {int(m) << 20 for row in _nvsmi_lines("name,memory.total", exe) for name, sep, m in (row.rpartition(","),
                ) if sep and cfeq(name.strip(), scf(gpu)) and m.strip().isdigit() and int(m) > 0}, 1):
            facts["vram_bytes"] = matches.pop()
            return facts
    with _sup(ImportError, AttributeError, OSError, ValueError):
        import winreg
        dev = _primary_display_device()
        prefix = "\\Registry\\Machine\\"
        if dev and scf(dev.description) == scf(gpu) and cf_start(dev.device_key, prefix.casefold()):
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, dev.device_key[len(prefix):]) as key: value, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
            if is_by(value) and leq(value, 8): value = int.from_bytes(value, "little")
            if is_int(value) and value > 0: facts["vram_bytes"] = value
    return facts
CS_FEATURE_SETTINGS = {(s, k): v for s, k, v in _CS_C1["feature_settings"]}
PROXY_DLL_NAMES = vt(_CS_C1, "proxy_dll_names")
def dxgi_proxy_report(ctx, allowlist=None, root_receipt=None):
    allowed = cfs(PROXY_ALLOWLIST if allowlist is None else allowlist)
    enabled = [name for name, on in profile_mods(ctx.profile_dir) if on]
    rows = []
    for proxy in PROXY_DLL_NAMES:
        for owner, root in [("overwrite", m2(ctx, "overwrite"))] + [(n, mp(ctx, n)) for n in enabled]:
            if (path := root / proxy).is_file(): rows.append(mkd('proxy location owner path report_only allowed', proxy,
                    "overwrite" if owner == "overwrite" else "mods", owner, str(path), True, cfin(owner, allowed)))
        if ctx.game and isf(path := gm(ctx, proxy)):
            digest = _modops().sha256(path)
            owner = nx((n for n in enabled if isf(c := mp(ctx, n, proxy)) and _modops().sha256(c) == digest))
            if owner is None and root_receipt and geq(root_receipt, proxy, digest): owner = "root-receipt"
            rows.append(mkd('proxy location owner path sha256 report_only allowed', proxy, "game_root", owner, str(path), digest, False,
                    owner is not None and (owner == "root-receipt" or cfin(owner, allowed))))
    unknown = [row for row in rows if nv(row, "report_only") and nv(row, "allowed")]
    return mkd('schema found unknown status', "modops.dxgi-proxy.v2", rows, unknown, "FAIL" if unknown else "PASS")
def _tune_snapshot(ctx, changed, snapshot_fn):
    if snapshot_fn is not None: return snapshot_fn(changed)
    mods_root = (mp(ctx)).resolve()
    ow_root = (m2(ctx, "overwrite")).resolve()
    snap = _modops().snapshot(ctx, mod_files=[p for p in changed if p.resolve().is_relative_to(mods_root)])
    if (overwrite := [p for p in changed if p.resolve().is_relative_to(ow_root)]):
        manifest = read_json(manifest_path := snap / "manifest.json")
        manifest["roots"]["mods"] = str(ctx.mo2.resolve())
        _c0 = manifest["records"]
        for record in _c0:
            if veq(record, "root", "mods"): record["rel"] = "mods/" + record["rel"]
        for path in overwrite:
            (payload := Path(snap, "payload", str(len(_c0)))).parent.mkdir(exist_ok=True)
            rec = mkd('root rel exists directory', "mods", relp(path.resolve(), ctx.mo2.resolve()), exists := isf(path), False)
            if exists:
                shutil.copy2(path, payload)
                rec["sha256"] = _modops().sha256(payload)
            _c0.append(rec)
        _modops().write_json(manifest_path, manifest)
    return snap
def _kv(sec, **kw): return {(sec, k): v for k, v in kw.items()}
def _norm(value):
    text = scf(str(int(value) if is_bool(value) else value))
    return _try(lambda: float(_QT1011.get(text, text)), text, ValueError)
def readback(ctx, presets=None, *, hardware=None):
    diffs = []
    try:
        diffs.extend('{} [{}] {}: expected {!r}, got {!r}'.format(e['path'], r['section'], r['key'], r['new'], r['old']) for e in tune(ctx,
                dry_run=True, hardware=hardware)["files"] for r in e["settings"] if (vne(r, "old", r["new"]) if isinstance(r["new"], (list,
                        dict)) else not (old := r["old"] if is_list(r["old"]) else [r["old"]]) or any(_norm(v) != _norm(r["new"]) for v in old)))
        diffs += [d for d in __import__("modops_mcm").verify_applied(ctx, presets)["differences"] if d != "no applicable preset to verify"]
    except Exception as exc: return {"status": "UNVERIFIED", "differences": diffs, "error": _err(exc)}
    return {"status": "FAIL" if diffs else "PASS", "differences": diffs}
def graphics_card(ctx): return [g2(read_json_dict(pf(ctx, "modops-hardware-report.json")), "gpu", k) for k in _QT24]
def _display_mode(ctx):
    return lmap(gmap(read_json_dict(pf(ctx, "modops-hardware-report.json")), "display").get, _QT23)
def _render_dll_hashes(ctx):
    return {n: (hash_file(p) if (p := _find_config(ctx, 'SKSE/Plugins/%s.dll' % n)) else None) for n in _QT22}
def c1_stale(ctx):
    path = pf(ctx, "modops-c1.json")
    bare = lambda p: {
        **p,
        "cs": {**gd(p, "cs"), "Upscaling": {
            k: v for k, v in gmit(gmap(p, "cs"), "Upscaling") if k != "frameGenerationMode"
        }},
    }
    rec = read_json_dict(path)
    if ndict(won := g2(rec, "winner", "preset")): return ""
    if (card := rec.get("card")) and card != graphics_card(ctx): return "another graphics card or video memory size"
    if (disp := rec.get("display")) and any(cur := _display_mode(ctx)) and disp != cur: return "display resolution or refresh rate changed"
    now = nx((p for p in gt(read_json_or(_modops().ROOT / 'config/c1-presets.json', {}), "presets") if geq(p, "name", gnm(won))))
    if now is None or bare(now) != bare(won): return 'preset %s changed since the measurement' % gnm(won)
    if is_dict(saved_dlls := rec.get("render_dlls")):
        cur_dlls = _render_dll_hashes(ctx)
        return next((f"{n}.dll changed since the measurement" for n in cur_dlls if gne(saved_dlls, n, cur_dlls[n])), "")
    dlls = [p for n in _QT22 if (p := _find_config(ctx, 'SKSE/Plugins/%s.dll' % n))]
    return next((f"{p.name} was installed after the measurement" for p in dlls if fmtime(p) > fmtime(path)), "")
def c1_winner_preset(ctx):
    if "another graphics card" in c1_stale(ctx): return {}
    won = _try(lambda: gmap(gmap(read_json(pf(ctx, 'modops-c1.json')), 'winner'), 'preset'), {}, (OSError, ValueError, AttributeError))
    presets = _try(lambda: read_json(REPO_ROOT / 'config/c1-presets.json')["presets"], [], (OSError, ValueError,
        KeyError)) if og(won, "name") else []
    if (cur := nx((p for p in presets if is_dict(p) and geq(p, "name", won["name"])))) is None: return won
    merged = {**won, **cur}
    if is_int(fgm := g2(gmap(won, "cs"), "Upscaling", "frameGenerationMode")) and fgm in _QT1012: merged.setdefault("cs",
        {}).setdefault("Upscaling", {})["frameGenerationMode"] = fgm
    return merged
def _hw_preset(ctx):  # shortcut: DXGI proxy until a measured C1 winner exists
    hw = read_json_dict(pf(ctx, "modops-hardware-report.json"))
    vram = g2(hw, "gpu", "vram_bytes")
    want = (
        _hw.graphics_preset(_hw.vram_gib(vram), gmap(hw, "display"))
        if type(vram) in (int, float) and vram > 0
        else _QT1013.get(g2(hw, "recommendations", "texture_tier"))
    )
    preset = next((p for p in gt(read_json_or(_modops().ROOT / 'config/c1-presets.json', {}), "presets") if geq(p, "name", want or "medium")), {})
    return preset if want else {**preset, "fallback": True}
def _tune_overrides(ctx, fps, vrr):
    settings = _modops().read_local_settings()
    saved = dict(old) if is_dict(old := settings.get("tune")) else {}
    if ga(ctx, "command") == "go": fps = None  # go passes the catalogue default, not an owner choice
    for k, v in (("fps", fps), ("vrr", vrr)):
        if v == "auto": saved.pop(k, None)
        elif v is not None: saved[k] = v
    return settings, saved
def tune(ctx, *, fps=None, vrr=None, snapshot_fn=None, dry_run=False, hardware=None, preset=None):
    measured = preset is not None
    preset = (c1_winner_preset(ctx) or _hw_preset(ctx)) if preset is None else preset
    explicit_hw = hardware is not None
    hardware = dict(_tune_hardware() if hardware is None else hardware)
    seen = gmap(read_json_dict(pf(ctx, "modops-tune.json")), "hardware")
    if not explicit_hw and ({**seen, "vrr": None} == hardware or (gin(hardware, "refresh_hz", _QT1014) and seen.get("refresh_hz") and geq(seen, "gpu",
            hardware.get("gpu")))): hardware = seen  # a sleeping display hides VRR/mode: keep the last answer
    _hdr_keys = _QT2000
    _has_hdr = lambda d: is_dict(d) and any_in(_hdr_keys, d)
    rep_d = gmap(read_json_dict(pf(ctx, "modops-hardware-report.json")), "display")
    _acm_k = _QT2001
    probe_d = ({} if explicit_hw or not_nt() or any(k in hardware or k in rep_d for k in _acm_k)
               else _try(_hw.probe_hdr_display, {}))
    hdr_disp = {**(rep_d if _has_hdr(rep_d) else {}), **(as_dict(probe_d)), **(hardware if _has_hdr(hardware) else {})}
    scale = gd(_modops().load_json(ctx.catalogue), "scale") if isf(ctx.catalogue) else {}
    settings, saved = _tune_overrides(ctx, fps, vrr)
    cli_vrr = vrr not in _QT122
    vrr = saved.get("vrr")
    fps = None if (fps := saved.get("fps", scale.get("frame_limit", "auto"))) == "auto" else fps
    ban(fps is not None and not 30 <= int(fps) <= 1000, "frame limit must be between 30 and 1000 fps")
    if vrr is not None:
        ban(vrr not in _QT21, "vrr must be on, off, or unknown")
        vrr_value = _QT1015[vrr]
        vrr_source = "cli" if cli_vrr else "local-settings"
    else: vrr_value, vrr_source = (hardware.get("vrr") if "vrr" in hardware else hardware.get("vrr_active")), "probe"
    refresh = int(r) if (r := hardware.get("refresh_hz")) and int(r) > 1 else None
    gpu = gs_o(hardware, "gpu")
    vendor = gcf(hardware, "vendor") or (
        "nvidia" if "nvidia" in gpu.casefold() else "amd" if _AMD_RE.search(gpu) else "intel" if _INTEL_RE.search(gpu) else ""
    )
    nvidia = vendor == "nvidia"
    nvidia_rtx = nvidia and (geq(hardware, "upscale_method", 3) or gno(hardware, "upscale_method") and rx_b(_RTX_RE, gpu))
    nvidia_dlssg = nvidia_rtx and (geq(hardware, "fg_family", "dlss_g") or gno(hardware, "fg_family") and rx_b(_DLSSG_RE, gpu))
    vram_b = int(gnum(hardware, "vram_bytes") or (gnum(hardware, "vram_mib") * (1 << 20)) or (gnum(hardware, "vram_gb") * _hw.GIB))
    tp = "SKSE/Plugins/TheosRenderPipeline"
    trp_dll = _find_config(ctx, tp + ".dll")
    if "trp_eligible" in hardware:
        trp_hw = bool(hardware.get("trp_eligible") and not gfl(hardware, "trp_enabled") and not gis(hardware, "trp_suppressed"))
    else:
        v12_ok = (_har_vram_class_gib(vram_b) >= 12) if vram_b else (
            explicit_hw and nrx(_QR9042, gpu)
        )
        trp_hw = bool(nvidia_dlssg and v12_ok)
    trp = bool(trp_dll and trp_hw)
    intel_xess = vendor == "intel" and (
        geq(hardware, "upscale_method", 1) or gno(hardware, "upscale_method") and bool(vram_b and _har_vram_class_gib(vram_b) >= _har_INTEL_FG_MIN_GIB)
    )
    engine, base, custom, cs = (_find_config(ctx, f"SKSE/Plugins/{p}") for p in _QT20)
    ban(not engine or not base, "tune requires installed EngineFixes.toml and SSEDisplayTweaks.ini")
    if (proxies := dxgi_proxy_report(ctx))["unknown"]: raise ValueError(
            "; ".join(
                'game-root DXGI/D3D proxy {} (sha256 {}, no allowlisted owner) breaks Community Shaders frame generation; delete it or add '
                    'its mod to PROXY_ALLOWLIST'.format(r['path'], r['sha256'][:12]) for r in proxies["unknown"]))
    if not cs and _find_config(ctx, "SKSE/Plugins/CommunityShaders.dll"): cs = mp(ctx,
            __import__("modops_mcm").MOD_NAME) / "SKSE/Plugins/CommunityShaders/SettingsUser.json"
    cs_text, cs_encoding, cs_bom = _tune_text(cs) if cs else ("", "utf-8", b"")
    cs_data = _jloads(cs_text.strip() or '{"Version": "2-0-6-0", "Upscaling": {}}') if cs else {}  # first run: seed the file
    upscale = og(cs_data, "Upscaling")
    ban(upscale is not None and ndict(upscale), "Community Shaders Upscaling settings are not an object")
    cs_v2 = is_dict(cs_data) and (v0 := _rsplit(r"[-.]", gs_o(cs_data, "Version"), maxsplit=1)[0]).isdigit() and int(v0) >= 2
    adv_en = hdr_disp.get("advanced_color_enabled")
    wide_enf = gb(hdr_disp, "wide_color_enforced")
    hdr10 = hdr_disp.get("hdr10_active")
    hdr = (
        (bool(hdr10 and not wide_enf) if hdr10 is not None
         else bool(adv_en and not wide_enf) if adv_en is not None
         else (False if wide_enf else hdr_disp.get("hdr_active")))
        if (cs_v2 and hdr_disp) else None
    )
    low_vram_fg = bool(vram_b and _har_vram_class_gib(vram_b) < _har_INTEL_FG_MIN_GIB)
    gpu_fg = (hardware.get("fg_supported") if gok(hardware, "fg_supported")
              else (gne(hardware, "fg_family", "none")) if gok(hardware, "fg_family")
              else bool(_hw.FG_GPU_RE.search(gpu) or _RTX23_RE.search(gpu)))
    fg_ok = bool(refresh and refresh >= TUNE_FG_MIN_HZ and gpu_fg and not low_vram_fg and ng(preset, "fallback"))
    preset_fg = g2(gmap(preset, "cs"), "Upscaling", "frameGenerationMode", 1)
    fg_opt_out = gfl(saved, "fg")
    if trp:
        c1_doc = c1_raw if is_dict(c1_raw := read_json_or(pf(ctx, "modops-c1.json"), {})) else {}
        c1_fg_off = bool(gfl(c1_doc, "fg") or (c1_doc.get("fg_ab") and preset_fg == 0) or gfl(preset, "trp_fg"))
        fg = bool(fg_ok and not fg_opt_out and not c1_fg_off) if refresh else None
    else:
        up_ok = upscale is not None if cs_v2 else bool(upscale and "frameGenerationMode" in upscale)
        fg = bool(fg_ok and not fg_opt_out and up_ok and preset_fg != 0) if refresh else None
    notes = (
        (["Community Shaders SettingsUser.json not found, upscaling and frame generation skipped"]
         if not cs and not trp else
         ["Community Shaders Upscaling settings missing or empty, skipped"]
         if cs and not trp and (upscale is None if cs_v2 else not upscale) else [])
        + (["display refresh unknown, frame limit and Community Shaders upscaling skipped"]
           if not refresh else
           [f"frame generation disabled below {TUNE_FG_MIN_HZ} Hz"]
           if refresh < TUNE_FG_MIN_HZ else [])
    )
    if refresh and refresh >= 120 and vrr_value is False and vrr_source == "probe":
        notes.append(
            "NVIDIA G-Sync/VRR probed off on >=120 Hz display, enable G-Sync for Windowed and Fullscreen or run `tune --vrr on`"
            if nvidia else
            "VRR probed off on >=120 Hz display, enable FreeSync/AdaptiveSync or run `tune --vrr on`"
        )
    if preset.get("fallback"): notes.append("hardware report missing or unusable; medium preset, frame generation off")
    frame_limit = None if not refresh else vrr_frame_cap(refresh, fg) if vrr_value is True else refresh // 2 if fg else refresh
    if refresh and fps is not None:
        frame_limit = min(int(fps), frame_limit if fg else refresh)
        if int(fps) > frame_limit: notes.append('requested {} fps is above the {} Hz display{}; capped at {}'.format(fps, refresh,
                ' with frame generation' if fg else '', frame_limit))
    _TT = qa_table("tune")
    def _flat(d): return {(s, k): v for s, m in d.items() for k, v in m.items()}
    render = _flat(_TT["render"])
    engine_values = _flat(_TT["engine"])
    if frame_limit: render[_QT123] = str(frame_limit)
    if refresh: render[_QT124] = render[_QT125] = str(refresh)
    if frame_limit: render[_QT126] = str(min(40, frame_limit))
    width, height = gg(hardware, 'width height')
    if width and height: render[_QT127] = f"{int(width)}x{int(height)}"
    else: notes.append("display resolution unknown; existing resolution retained")
    ini_set = {fn: _flat(secs) for fn, secs in vit(_TT, "ini_set")}
    if width and height: vupd(ini_set, "SkyrimPrefs.ini", {_QT128: str(int(width)), _QT129: str(int(height))})
    for fn, secs in gmit(preset, "ini"):
        upd_d(ini_set, fn, {(sec, k): str(v) for sec, keys in secs.items() for k, v in keys.items()})
    if (wide := _hw.classify_aspect_ratio(width, height))["ultrawide_patches"]:
        vupd(ini_set, "Skyrim.ini", _kv("Display", fDefaultWorldFOV=vs(wide, "fov_world"), fDefault1stPersonFOV=vs(wide, "fov_1st")))
    if (has_cs := bool(cs or _find_config(ctx, "SKSE/Plugins/CommunityShaders.dll"))):
        ini_set["SkyrimPrefs.ini"][_QT130] = "0"
    preset_cs = {(s, k): v for blk in _QT1016 if blk == "cs" or cs_v2 for s, keys in gmit(preset, blk) for k,
        v in keys.items() if cs_v2 or ng(preset, "fallback") or k in (gmap(cs_data, s))}
    updates = defaultdict(dict)
    if _find_config(ctx,
            "SKSE/Plugins/NGIO-NG.dll"): updates[_find_config(ctx, "SKSE/Plugins/GrassControl.ini") or m2(ctx,
                    'overwrite/SKSE/Plugins/GrassControl.ini')][_QT1017] = "true"
    mcm_lang = gmap(read_json_or(_modops().ROOT / 'config/cht-skse-ui.json', {}), "mcm_unlocked_en" if getattr(ctx, "lang",
        "zh") == "en" else "mcm_unlocked")
    for dll, rel, sec, k, v in (*_TT["skse_inis"], *(("MCM-Unlocked.dll", "MCM-Unlocked.ini", "Language", k, v) for k, v in mcm_lang.items())):
        if _find_config(ctx, "SKSE/Plugins/" + dll) or _find_config(ctx, "SKSE/Plugins/" + rel):
            t = _find_config(ctx, "SKSE/Plugins/" + rel) or m2(ctx, "overwrite/SKSE/Plugins", rel)
            if sec or ("", k.casefold()) in _tune_values(_tune_text(t)[0]): updates[t][(sec, k)] = v
    # VSync 1 is off: with it NVIDIA's presenter froze the game for good when a window opened over it while G-Sync was on; the frame limit below the refresh rate prevents tearing
    trp_ini = (
        (_find_config(ctx, tp + ".ini") or (trp_dll.with_suffix(".ini") if trp else None))
        if trp_dll else None
    )
    trp_user = _find_config(ctx, tp + ".User.ini") if trp_dll else None
    qm = g0(preset_cs, _QT133)
    trp_up = {"UpscaleType": "3"} if (has_cs or qm == 0) else {"UpscaleType": "0", "QualityLevel": {1: "2", 2: "1", 3: "0", 4: "3"}.get(qm, "2")}
    trp_opt = {(s, k): v for s, k, v in _TT["trp_opt"]} | ({_QT134: "2"} if has_cs or qm == 0 else {})
    trp_base = {(s, k): v for s, k, v in _TT["trp_base"]}
    if trp:
        for t in filter(None, (trp_ini, trp_user)):
            trp_vals = _tune_values(_tune_text(t)[0])
            seed_trp = not trp_vals
            vupd(updates, t, {**({_QT136: str(bool(fg)).lower()} if (fg is not None and (t == trp_ini or _QT19 in trp_vals)) else {}), **trp_base,
                **{("Settings", k): v for k, v in trp_up.items()},
                **{k: v for k, v in trp_opt.items() if seed_trp or (cfk(k, 0), cfk(k, 1)) in trp_vals},
                _QT135: "zh-TW" if getattr(ctx, "lang", "zh") != "en" and _find_config(ctx, tp + "/Lang/zh-TW.ini") else "en"})
    elif trp_dll:
        for t in filter(None, (trp_ini, trp_user)):
            if t == trp_ini or _QT19 in _tune_values(_tune_text(t)[0]):
                updates[t][_QT136] = "false"
            if has_cs or not nvidia_rtx or not trp:
                updates[t][_QT137] = "3"
                updates[t][("Settings", "Enable")] = "false"
    ef_doc = parse_engine_fixes_toml(_tune_text(engine)[0])
    if not (ef_v7 := veq(ef_doc, "schema_version", "v7")):
        engine_values = _flat(gd(_TT, "engine_v6"))
        notes.append("ENGINE_FIXES_LEGACY_V6: EngineFixes.toml uses legacy v6 schema on 1.7.104")
    for k, v in engine_values.items():
        ck = m_tup(str.casefold, k)
        row = gd(ef_doc["sections"], ck[0]).get(ck[1])
        if row is None and not (ef_v7 and ck == _QT4066 and bool(ef_doc["sections"])): continue
        updates[engine][k] = row[2] if row and ck in _QT4065 and _try(lambda g=row[2]: int(g), 0, ValueError) >= int(v) else v
    custom_values = _tune_values(_tune_text(custom)[0]) if custom else {}
    for k, v in render.items(): updates[custom if custom and m_tup(str.casefold, k) in custom_values else base][k] = v
    profile_custom = pf(ctx, "SkyrimCustom.ini")
    custom_ini_values = _tune_values(_tune_text(profile_custom)[0])
    for fn, values in ini_set.items():
        for k, v in values.items(): updates[profile_custom if fn != "settings.ini" and m_tup(str.casefold, k) in custom_ini_values else pf(ctx, fn)][k] = v
    if nisf(profile_custom): sdd(updates, profile_custom)
    outputs = {}
    changes = []
    files = []
    for path, values in updates.items():
        text, enc, bom = _tune_text(ctx.ini / path.name if (nisf(path) and path.parent == ctx.profile_dir and path.name != "settings.ini") else path)
        if ncf(path) in _QT18 and bom: enc, bom = "utf-8", b""  # BOM mangles the first [Main] header in SSEDisplayTweaks
        old = _tune_values(text)
        content = bom + _section_values(text, values).encode(enc)
        if (path.read_bytes() if isf(path) else None) != content: outputs[path] = content
        entries = [mkd('section key old new', sec, k, gl(old, (sec.casefold(), k.casefold())), v) for (sec, k), v in values.items()]
        changes.extend({"file": str(path), **row} for row in entries if vne(row, "old", [row["new"]]))
        ap_d(files, 'path settings changed', str(path), entries, path in outputs)
    if (quickloot := _find_config(ctx, "SKSE/Plugins/QuickLootIE.json")):
        target, (text, enc, bom), rows = m2(ctx, "overwrite/SKSE/Plugins/QuickLootIE.json"), _tune_text(quickloot), []
        for key in _QT17:
            text, count = re.subn('("%s"\\s*:\\s*)"trace"' % key, r'\1"info"', text)
            if count: ap_d(rows, 'section key old new', "", key, ["trace"], "info")
        if rows:
            outputs[target] = bom + text.encode(enc)
            changes.extend({"file": str(target), **r} for r in rows)
            ap_d(files, 'path settings changed', str(target), rows, True)
    cs_entries = []
    def cs_set(sec, k, new):
        block = sdd(cs_data, sec) if cs_v2 and sec not in cs_data else cs_data.get(sec)
        ban(ndict(block) or (not cs_v2
                and k not in block), 'Community Shaders {}/{} missing from SettingsUser.json; tune cannot set owned keys'.format(sec, k))
        old = block.get(k)
        new = bool(new) if is_bool(old) else new
        ap_d(cs_entries, 'section key old new', sec, k, old, new)
        if old != new or type(old) is not type(new): block[k] = new
    if cs and (upscale is not None if cs_v2 else upscale) and refresh:
        non_rtx_up = {"upscaleMethod": 1,
                "upscaleMethodNoDLSS": 1} if (cs_v2 and intel_xess) else ({"upscaleMethod": 2, "upscaleMethodNoDLSS": 2} if cs_v2 else {})
        desired = {**_TT["cs_upscale_base"],
                   **dict.fromkeys(_QT138, rfx := nvidia and not trp),
                   **({"reflexUseMarkersToOptimize": rfx} if cs_v2 or "reflexUseMarkersToOptimize" in upscale else {}),
                   **({"upscaleMethod": 3, "qualityMode": 0} if nvidia_rtx else non_rtx_up),
                   **{k: v for (s, k), v in preset_cs.items() if s == "Upscaling" and k != "upscaleMethod"}, "frameGenerationMode": int(fg and not trp)}
        if not nvidia_rtx or (not cs_v2 and "presetDLSS" not in upscale):
            desired.pop("presetDLSS", None)
        if cs_v2 and not nvidia_rtx and "presetDLSS" in upscale:
            ap_d(cs_entries, 'section key old new', "Upscaling", "presetDLSS", upscale.pop("presetDLSS"), None)
        if not cs_v2 and (missing := excl(desired, upscale)): raise ValueError(
                        "Community Shaders Upscaling keys missing from SettingsUser.json, tune cannot set owned keys: " + jc(missing))
        for k, v in desired.items(): cs_set("Upscaling", k, v)
    if cs and is_dict(cs_data):
        active_pl = active_plugins_list(ctx.profile_dir)
        has_weather = cs_v2 and amap(_WEATHER_RE.search, active_pl)
        has_big_worlds = cs_v2 and (lge(active_pl, 200) or amap(_BIG_WORLDS_RE.match, active_pl))
        has_lux = cs_v2 and amap(_LUX_ESP_RE.match, active_pl)
        boot_keys = ("Effects11", *(_QT139 if has_weather else ()),
                     *(("UnifiedWater",) if has_big_worlds else ()))
        cs_overrides = {**CS_FEATURE_SETTINGS, **{k: v for k, v in preset_cs.items() if vne(k, 0, "Upscaling")}}
        if cs_v2: cs_overrides[_QT140] = 0
        if cs_v2 and vram_b and _har_vram_class_gib(vram_b) >= 24 and gin(preset, "name", _QT16):
            cs_overrides.update({(s, k): v for s, k, v in _TT["cs_ultra_24g"]})
        if has_lux: cs_overrides.update({(s, k): v for s, k, v in _TT["cs_lux"]})
        for (sec, k), v in cs_overrides.items():
            if not (sec == "Disable at Boot" and k in boot_keys): cs_set(sec, k, v)
        boot = gd(cs_data, "Disable at Boot")
        ban(ndict(boot), "Community Shaders 'Disable at Boot' is not an object in SettingsUser.json")
        for bk in boot_keys:  # CS default packs rely on vanilla weathers; UnifiedWater hangs >820s on Vicn mega-worlds
            ap_d(cs_entries, 'section key old new', "Disable at Boot", bk, old := boot.get(bk), True)
            if old is not True: boot[bk], cs_data["Disable at Boot"] = True, boot
        if cs_v2 and hdr is True:
            pn = pn if type(pn := hdr_disp.get("peak_nits")) in (int, float) and 0 < pn < 1e9 else 1000.0
            sw = sw if type(sw := hdr_disp.get("sdr_white_nits")) in (int, float) and sw > 0 else 203
            hdr_vals = mk('dontShowHDRWarning enableHDR hdrAutoDetected hdrPaperWhite hdrPeakNits hdrUIBrightness', True, True, True, round(max(80, min(480, sw))), max(400, min(10000, round(pn))), 1.0)
            for k, v in hdr_vals.items(): cs_set("HDR Display", k, v)
        elif cs_v2 and hdr is False: cs_set("HDR Display", "enableHDR", False)
        seen = lflt(is_text, gseq(gmap(cs_data, "Presets"), "defaultPacksSeen"))
        for k, v in (_QT141, ("defaultPacksSeen", [*seen, *(x for x in _CS_PACKS if x not in seen)])) if has_weather else (): cs_set("Presets", k, v)
        if has_weather or (cs_v2 and trp) or (cs_v2 and "Theos Render Pipeline" in gseq(gmap(cs_data, "Presets"), "baselinePackIds")):
            cur = [x for x in (gseq(gmap(cs_data, "Presets"), "baselinePackIds")) if is_text(x) and not (has_weather and x in _CS_PACKS)]
            tn = "Theos Render Pipeline"
            cs_set("Presets", "baselinePackIds", [x for x in cur if trp or x != tn] + [tn] * bool(trp and tn not in cur))
    if cs_entries:
        if (dirty_cs := [e for e in cs_entries if vne(e, "old", e["new"]) or type(e["old"]) is not type(e["new"])]):
            changes.extend({"file": str(cs), **e} for e in dirty_cs)
            nl = "\r\n" if "\r\n" in cs_text else "\n"
            outputs[cs] = cs_bom + (jdump(cs_data, indent=1).replace("\n",
                    nl) + (nl if cs_text.endswith(_QT1018) else "")).encode(cs_encoding)
        ap_d(files, 'path settings changed', str(cs), cs_entries, cs in outputs)
    result = mkd('schema hardware policy frame_generation trp framerate_limit files changes notes dry_run snapshot', "modops.tune.v2", hardware,
            {"vrr": vrr_value, "vrr_source": vrr_source,
                    "fps_override": int(fps) if fps is not None else None}, fg, bool(trp), frame_limit, files, changes, notes, dry_run, None)
    if dry_run: return result
    if not measured and (why := c1_stale(ctx)):
        notes.append("C1 measurement is stale: " + why)
        write_json(c1 := pf(ctx, "modops-c1.json"), {**read_json(c1), "status": "UNVERIFIED", "reason": "C1_STALE: " + why})
    receipt = pf(ctx, "modops-tune.json")
    if outputs or nisf(receipt) or gne(prev := _modops().load_json(receipt), "hardware", hardware) or gne(prev, "policy", result["policy"]):
        result["snapshot"] = str(snap := _tune_snapshot(ctx, list(outputs), snapshot_fn))
        try:
            for path, content in outputs.items(): arb_p(path, content)
            write_json(receipt, result)
        except Exception:
            if snapshot_fn is None: _modops().restore(snap)
            raise
    if saved != (gmap(settings, "tune")):
        path = Path(env("MODOPS_LOCAL_SETTINGS") or _modops().ROOT / 'config/local-settings.json')
        write_json(path, {**{k: v for k, v in settings.items() if k != "tune"}, **({"tune": saved} if saved else {})}, sort_keys=False)
    if cs and cs_v2 and g2(cs_data, "HDR Display", "enableHDR") is True and ctx.game and isf(gexe := gm(ctx, "SkyrimSE.exe")): _try(lambda: _hw.disable_skyrim_autohdr(ctx, gexe))
    return result
def optimize_game_audit(ctx):
    try: plan = tune(ctx, dry_run=True)
    except ValueError as exc: return {"status": "UNVERIFIED", "error": str(exc)}
    sb = _find_config(ctx, "SKSE/Plugins/ScrambledBugs.json")
    scrambled = sb and {"path": str(sb), "valid_json": _try(lambda: is_dict(_jloads(_rsub(r'("(?:\\.|[^"\\])*")|/\*.*?\*/|//[^\r\n]*',
        lambda m: m[1] or "", rtext_s(sb), flags=re.S))), False, (OSError, ValueError))}
    pending = [pick_k(c, _QT15) for c in plan["changes"]]
    return mkd('status pending notes scrambled_bugs engine_fixes', "CHANGE" if pending else "OPTIMAL", pending, plan["notes"], scrambled or None, check_engine_fixes(ctx))
def hardware_report(ctx, *, execute=None, nvidia=None, dxgi=False):
    execute = execute or subprocess.run
    mem = {"free_ram_gb": None, "free_vram_gb": None}
    if (status := _try(_hw.memory_status)): mem["free_ram_gb"] = r2(status.q0 / GIB)  # q0: ullAvailPhys
    need = __import__("modops_elevate").pagefile_target(status.total_phys >> 20 if status else 0)[1] / 1024  # RAM + pagefile >= 48 GB
    if (rows := _nvsmi_lines("memory.free", nvidia or shutil.which("nvidia-smi"), runner=execute)): mem["free_vram_gb"] = [round(int(x.strip()) / 1024, 2) for x in rows if x.strip().isdigit()]
    disks = {}
    for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
        if path is None: continue
        disks[key] = {"free_gb": _try(lambda: r2(shutil.disk_usage(path).free / 2**30), None, OSError), "ssd": "UNKNOWN"}
        if is_nt() and _QR9041.fullmatch(drive := str(path.drive).rstrip(":\\").upper()) and (
                        data := _ps_json(
                                f"$d=Get-Partition -DriveLetter '{drive}' -ErrorAction Stop|Get-Disk;"
                                "$p=Get-PhysicalDisk|Where-Object{$_.FriendlyName -eq $d.FriendlyName}|"
                                "Select-Object -First 1;@{BusType=([string]$d.BusType);"
                                "MediaType=([string]$p.MediaType)}|ConvertTo-Json -Compress",
                                runner=execute)):
            medium = gcf(data, "MediaType")
            bus = gcf(data, "BusType")
            disks[key].update(ssd=True if (medium == "ssd" or bus == "nvme") else (False if medium == "hdd" else "UNKNOWN"), bus=data.get("BusType"))
    pagefile = {"allocated_gb": None, "system_managed": None, "warning": "PAGEFILE_UNKNOWN"}
    if is_nt():
        if (data := _ps_json("$a=Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue;$b=Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue;@{AllocatedMB=(@($a|Measure-Object AllocatedBaseSize -Sum)[0].Sum);Managed=$b.AutomaticManagedPagefile}|ConvertTo-Json -Compress", runner=execute)):
            alloc = data.get("AllocatedMB")
            pagefile.update(allocated_gb=r2(float(alloc) / 1024) if alloc is not None else None, system_managed=data.get("Managed"))
            if vok(pagefile, "allocated_gb"): pagefile["warning"] = "RAM_PLUS_PAGEFILE_BELOW_48GB" if vlt(pagefile, "allocated_gb",
                    need) and nv(pagefile, "system_managed") else "NONE"
            if pagefile["system_managed"] and any(gok(x, "free_gb") and vlt(x, "free_gb",
                    need) for x in disks.values()): pagefile["warning"] = "SYSTEM_MANAGED_ON_LOW_FREE_DISK"
        if (pm := _ps_json("Get-PhysicalDisk | Select-Object FriendlyName,MediaType | ConvertTo-Json -Compress", runner=execute)) is not None: disks["physical_media"] = pm
    if dxgi: mem["dxgi"] = _try(lambda: build_hardware_report(ctx)["recommendations"])
    return {"schema": "modops.hardware-report.v1", **mem, "disks": disks, "pagefile": pagefile, "windows_settings_changed": False}
def _wer_localdumps():
    if not_nt(): return
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive,
                    r"Software\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe") as h: return {n: winreg.QueryValueEx(h,
                            n)[0] for n in _QT1019 if _reg_val_exists(h, n)}
        except OSError: continue
    return
def _reg_val_exists(handle, name): return _try(lambda: __import__("winreg").QueryValueEx(handle, name), None, OSError) is not None
def crash_capture_preflight(ctx, *, wer_reader=None):
    problems = []
    _b0 = problems.append
    if not (wer := (wer_reader or _wer_localdumps)()
            or {}): _b0(
                r"WER LocalDumps\SkyrimSE.exe not set: add HKCU\Software\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe "
                    r"with DumpFolder, DumpType=1, DumpCount=5")
    else:
        folder = os.path.expandvars(gs_o(wer, "DumpFolder"))
        if not folder or not _pisd(folder) or not os.access(folder,
                os.W_OK): _b0("WER DumpFolder missing or not writable: create the folder and point DumpFolder at it")
        if gi0(wer, "DumpType") < 1: _b0("WER DumpType must be 1 or 2: set DumpType=1")
        if gi0(wer, "DumpCount") < 1: _b0("WER DumpCount must be at least 1: set DumpCount=5")
    log = ini_p(ctx, 'SKSE/skse64.log')
    lines = [l for l in (rtext(log) if isf(log) else "").splitlines() if "crashlogger" in l.lower()]
    if nany(map(_QR144.search, lines)): _b0("CrashLogger load line missing in skse64.log: install CrashLogger and start the game once")
    if (errors := lflt(_QR145.search, lines)): _b0("CrashLogger init error in skse64.log: " + errors[-1][:200])
    return {"status": "WARN" if problems else "PASS", "problems": problems}
def disk_preflight(ctx, entries, *, size_lookup=None):
    size_lookup = size_lookup or (lambda e: e.get("archive_size_bytes"))
    missing = total = 0
    for entry in entries:
        if nisd(ent_dir(ctx, entry)) and gin(entry, "kind", _QT14):
            if is_int(size := size_lookup(entry)) and size >= 0: total += size
            else: missing += 1
    free = _try(lambda: shutil.disk_usage(ctx.mo2).free, None, OSError)
    required = int(total * 2.5)
    warnings = ([f"UNKNOWN_ARCHIVE_SIZES:{missing}"] if missing else []) + (["FREE_SPACE_BELOW_ARCHIVES_2_5X"] if free is not None and free < required else [])
    return mkd('known_archive_bytes unknown_archives required_free_bytes_at_2_5x free_bytes warnings', total, missing, required, free, warnings)
def _rva_location(data, rva, sections, headers_end):
    if rva < headers_end: return rva
    for virtual, extent, raw, raw_size in sections:
        if virtual <= rva < virtual + max(extent, raw_size):
            if (delta := rva - virtual) < raw_size: return raw + delta
            break
    raise ValueError("PE RVA does not resolve to on-disk data")
def _pe_export(path, name=b"SKSEPlugin_Version", size=0):
    n_s = dec_a(name)
    ban(fsz(path) > 128 << 20, "SKSE DLL too large to inspect")
    data = path.read_bytes()
    ban(llt(data, 512) or data[:2] != b"MZ", "not a PE executable")
    pe = u32(data, 0x3c)
    ban(llt(data, pe + 24) or data[pe:pe + 4] != b"PE\0\0", "PE signature missing")
    n_sections = u16(data, pe + 6)
    opt_size = u16(data, pe + 20)
    opt = pe + 24
    ban(llt(data, opt + opt_size) or vne(_upf("<H", data, opt), 0, 0x20b), "not a PE32+ DLL")
    ban(opt_size < 120, "PE optional header too small")
    headers_end, (exports_rva, exports_size) = u32(data, opt + 60), _upf("<II", data, opt + 112)
    ban(not exports_rva or not exports_size, n_s + " export absent")
    ban(llt(data, opt + opt_size + n_sections * 40), "truncated PE section table")
    sections = [(va, vs, ra, rs) for i in range(n_sections) for vs, va, rs, ra in (_upf("<IIII", data, opt + opt_size + i * 40 + 8),)]
    def tr(addr): return _rva_location(data, addr, sections, headers_end)
    ban(llt(data, (exp := tr(exports_rva)) + 40), "truncated PE export directory")
    functions, names_n = _upf("<II", data, exp + 20)
    ban(not 0 < names_n < 65536 or not 0 < functions < 65536, "invalid export counts")
    funcs, names_at, ords = map(tr, _upf("<III", data, exp + 28))
    for i in range(names_n):
        if llt(data, names_at + i * 4 + 4): break
        start = tr(u32(data, names_at + i * 4))
        if (end := data.find(b"\x00", start, min(len(data), start + 100))) < 0 or data[start:end] != name: continue
        ban((ordinal := u16(data, ords + 2 * i)) >= functions, "invalid exported ordinal")
        export_rva = u32(data, funcs + 4 * ordinal)
        ban(exports_rva <= export_rva < exports_rva + exports_size, "forwarded %s export" % n_s)
        if size <= 0: return data, tr(export_rva)
        for va, vs, ra, rs in ((0, headers_end, 0, min(headers_end, len(data))), *sections):
            if va <= export_rva < va + max(vs, rs):
                rel = export_rva - va
                end_raw = ra + min(rs, rel + size)
                ban((vs or rs) - rel < size or (rel < rs and end_raw > len(data)), n_s + " truncated")
                return data, (data[ra + rel:end_raw] if rel < rs else b"").ljust(size, b"\x00")
        raise ValueError("PE RVA does not resolve to on-disk data")
    raise ValueError(n_s + " export absent")
def parse_skse_version(path, runtime=RUNTIME):
    path = Path(path)
    info = (
        mkd('name plugin_version runtime_versions address_library_independent signature_independent exact_runtime_match skse_required '
            'compatible status source', path.stem, None, [], False, False, False, None, None, "UNKNOWN", str(path))
    )
    _b0 = info.update
    if runtime is None: return {**info, 'reason': "installed game runtime is unavailable"}
    try: data, blob = _pe_export(path, size=848)
    except PermissionError as exc: return {**info, 'status': "UNREADABLE", 'reason': _err(exc)}
    except _E_OVS as exc:
        info["reason"] = str(exc)
        if str(exc) == "SKSEPlugin_Version export absent":
            try: _pe_export(path, b"SKSEPlugin_Query")
            except PermissionError as denied: _b0(status="UNREADABLE", reason=_err(denied))
            except _E_OVS as qerr:
                if str(qerr) == "SKSEPlugin_Query export absent": info["skse_exports_absent"] = True
            else: _b0(status="LEGACY_QUERY", reason="not loadable by SKSE64 2.x (no SKSEPlugin_Version)")
        return info
    version, plugin_version = _upf("<II", blob, 0)
    info["data_version"] = version
    if version != 1: return {**info, 'reason': "unsupported SKSEPlugin_Version data version"}
    name, (indep_ex, indep), raw_vers = dec_a(blob[8:264].split(b"\0", 1)[0]), _upf("<II", blob, 772), _upf("<16I", blob, 780)
    versions = raw_vers[:raw_vers.index(0)] if 0 in raw_vers else raw_vers
    exact = ((runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | (runtime[3] if lgt(runtime, 3) else 0)) in versions
    _b0(name=name, plugin_version=plugin_version, runtime_versions=lmap('0x{:08X}'.format, versions), version_independence_ex=indep_ex,
            version_independence=indep, build_timestamp=u32(data, u32(data, 0x3c) + 8), exact_runtime_match=exact, skse_required=u32(blob, 844))
    if not name or (indep & ~7) or (indep_ex & ~3):
        return {**info, **({"status": "HEADER_BAD", "compatible": False} if bool((indep & ~7) or (indep_ex & ~3)) else {}),
                'reason': "SKSEPlugin_Version has no plugin name" if not name else "unknown version independence flags"}
    if vgt(info, "skse_required", 0x02030010):
        return {**info, 'status': "HEADER_BAD", 'compatible': False, 'reason': 'requires newer SKSE64 0x{:08X} (> 2.3.1)'.format(info['skse_required'])}
    ng_minor6_bad = bool(indep & 1) and tuple(runtime[:3]) >= _QT1020 and b"Data/SKSE/Plugins/versionlib-{}.bin" in data and bool(
            _rsearch(rb"\x66[\x40-\x4f]?\x83[\xf8-\xff]\x06([\x40-\x4f]?)\x0f\x95([\xc0-\xc7])\1\xfe\2", data))  # pre-1.7 CommonLibSSE-NG setne: minor != 6 -> SE
    addr_bad = bool(indep & 1) and tuple(runtime[:3]) >= _QT1020 and not (indep_ex & 2)
    independent = bool(indep & 3) and not (addr_bad or ng_minor6_bad)
    struct_bad = independent and tuple(runtime[:3]) >= _QT13 and not (indep & 4 or indep_ex & 1)
    _b0(address_library_independent=bool(independent and indep & 1 and not struct_bad),
            signature_independent=bool(independent and indep & 2 and not struct_bad))
    if ng_minor6_bad: _b0(status="HEADER_BAD", compatible=False, reason="pre-1.7 CommonLibSSE-NG minor!=6 check crashes on 1.7+")
    elif struct_bad: _b0(status="HEADER_BAD", compatible=False, reason="independence flags only support pre-1.6.629 structures")
    elif exact or independent: _b0(status="HEADER_OK", compatible=True, reason="exact runtime listed" if exact else "valid runtime independence declaration")
    elif versions or addr_bad: _b0(status="HEADER_BAD", compatible=False,
            reason="old Address Library encoding excludes this runtime" if addr_bad else "declared runtimes exclude the installed runtime")
    else: info["reason"] = "no declared runtimes or valid independence evidence"
    return info
def skse_scan(ctx, *, fix=False, snapshot_fn=None, parser=None, exempt_mods=()):
    from modops_vfs_engine import disable_mods, inspect_dlls
    inspection = inspect_dlls(ctx, parser=parser)
    unreadable = inspection["unreadable"]
    denied_mods = set(inspection["unreadable_mods"])
    problems = [mkd('mod dll status reason', r["mod"], r["dll"], r["status"], r["reason"]) for r in inspection["dlls"] if r["effective"] and vin(r,
            "status", {"HEADER_BAD", "REJECTED"})]
    to_disable = sorted({r["mod"] for r in problems if veq(r, "status", "REJECTED") and nsw(r["mod"], "<") and vnin(r, "mod",
            denied_mods) and nany((veq(e, "mod", "<profile evidence>") for e in unreadable))})
    report = mkd('schema runtime dlls incompatible duplicates disabled would_disable unreadable unreadable_count counts unreadable_mods',
            "modops.skse-scan.v1", inspection["runtime"], inspection["dlls"], problems, inspection["duplicates"], [
                    ], to_disable, unreadable, len(unreadable), {"UNVERIFIED_UNREADABLE": len(denied_mods)}, [{"name": n,
                            "verdict": "UNVERIFIED_UNREADABLE", "reason": "; ".join(e["reason"] for e in unreadable if veq(e, "mod",
                                    n))} for n in sorted(denied_mods)])
    if fix and to_disable:
        if (snap := disable_mods(ctx, to_disable, snapshot_fn=snapshot_fn)) is not None: report["snapshot"] = str(snap)
        report["disabled"] = to_disable
    return report
def ensure_loot_data(ctx, game_path=None, local_path=None):
    ban(ctx.game is None or nisf(gm(ctx, "SkyrimSE.exe")), "LOOT requires a configured Skyrim Special Edition game path")
    data = ctx.tools / "loot-data"
    for pin in (LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN):
        if isf(target := data / pin["path"]) and hash_file(target) != pin["sha256"]: target.unlink()  # the list of an earlier pin
        _modops().download_verified(pin["url"], target, pin["sha256"])
        ban(nisf(target) or hash_file(target) != pin["sha256"], 'LOOT pinned %s: SHA256 mismatch; refusing launch' % target.name)
    settings = enc_u(jn([
            "enableDebugLogging = true", "enableLootUpdateCheck = false",
            "game = 'Skyrim Special Edition'", "language = 'en'",
            f"lastVersion = {_jdumps(LOOT_PIN['tag'])}",
            f"preludeSource = {_jdumps(LOOT_PRELUDE_PIN['url'])}",
            "updateMasterlist = false", "useNoSortingChangesDialog = false", "", "[[games]]",
            "folder = 'Skyrim Special Edition'", "gameId = 'Skyrim Special Edition'",
            "master = 'Skyrim.esm'",
            f"masterlistSource = {_jdumps(LOOT_MASTERLIST_PIN['url'])}",
            "minimumHeaderVersion = 1.7", "name = 'TES V: Skyrim Special Edition'",
            f"path = {_jdumps(str(game_path or ctx.game), ensure_ascii=False)}",
    ]) + "\n" + (f"local_path = {_jdumps(str(local_path), ensure_ascii=False)}\n" if local_path else ""))
    for path, want in ((data / "settings.toml", settings), (data / "games/Skyrim Special Edition/userlist.yaml", LOOT_USERLIST.encode())):
        if nisf(path) or path.read_bytes() != want: atomic_replace_bytes(path, want, make_parents=True, durable=True)
    return data
def _loot_log_evidence(data):
    if nisf(log := data / "LOOTDebugLog.txt"): return {"log_tail": [], "log_errors": []}
    try: lines = dec_sr(_loot_tail_bytes(log, 256 * 1024)[2]).splitlines()
    except OSError as exc: return {"log_tail": [f"LOOT log unreadable: {ename(exc)}"], "log_errors": []}
    return {"log_tail": lines[-60:], "log_errors": [l for l in lines if "[error]" in l.casefold()][-60:]}
def _loot_qt_dialog(win):
    title = strip_s(gs(win, "title"))
    klass = gcf(win, "class")
    return gis(win, "visible") and title and cfne(title, "loot") and gcf(win, "exe") == "loot.exe" and klass.startswith("qt") and "qwindow" in klass
def _loot_tail_bytes(log, nbytes):
    with log.open("rb") as s:
        size = s.seek(0, 2)
        s.seek(start := max(0, size - nbytes))
        return size, start, s.read()
def _loot_stop_signal(data, windows, state=None):
    log = data / "LOOTDebugLog.txt"
    ambig = None
    tail = _try(lambda: _loot_tail_bytes(log, 512 * 1024), None, OSError) if isf(log) else None
    lines = dec_sr(tail[2]).splitlines() if tail else []
    for l in reversed(lines):
        if LOOT_CANCEL_TEXT in l.casefold(): return {"source": "log", "message": l[:500]}
    for win in windows:
        if LOOT_CANCEL_TEXT in (title := gs_o(win, "title")).casefold(): return {"source": "window", "message": title[:500]}
        _c0 = win.get
        if _c0("visible") and (_c0("modal") or _loot_qt_dialog(win)):
            sig = mkd('source message pid class', "blocking_modal", title[:500], _c0("pid"), _c0("class"))
            if scf(title) != "ambiguous load order detected": return sig
            ambig = ambig or sig  # LOOT 0.29 --auto-sort sorts behind it, applies, quits
    if state is not None and (tail or ambig):  # LOOT 0.29 cancels silently: a quiet log is a stall
        checked = gb(state, "checked") or any(cfin(LOOT_INSTALL_CHECK, l.casefold()) for l in lines)  # latched: a 512 KB tail can roll past it
        done = gb(state, "sorted") or any(m in l for m in LOOT_SORT_COMPLETE_MARKERS for l in lines)
        upd_k(state, 'checked sorted', checked, done)
        tag = (sz := tail[0] if tail else -1, checked and not done)
        upd_k(state, 'idle size tag', (g0(state, "idle") + 1 if geq(state, "tag", tag) else 1) if (tag[1] or ambig) else 0, sz, tag)
        if vge(state, "idle", LOOT_STALL_POLLS): return ambig or {"source": "log_no_sort",
                "message": "LOOT stopped after install checks without sorting (auto-sort cancelled; see old_messages.json)"}
    return
def _loot_order_digest(path): return hash_file(path) if isf(path) else None
def _enum_windows(fn):
    u = _u32()
    cb_t = ctypes.WINFUNCTYPE(BOOL, HWND, W.LPARAM)
    @cb_t
    def visit(hwnd, _): return bool(fn(u, hwnd) is not False)
    wapi(u, "EnumWindows", BOOL, cb_t, W.LPARAM)(visit, 0)
def _hwnd_text(u, hwnd, api, size):
    _apis(u, f"{api}:I H W I")[0](hwnd, buf := _cub(size), size)
    return buf.value
def close_mo2_error_dialogs(mo2_pid, *, mo2_start=None, user32=None, enum_fn=None, pid_fn=None, verify_proc=None):
    if nint(mo2_pid) or mo2_pid <= 0 or (not_nt() and enum_fn is None): return 0
    closed = []
    def visit(u, hwnd):
        u = user32 or u
        if (pid_fn or _window_pid)(hwnd) != mo2_pid: return True
        if not _apis(u, "IsWindowVisible:B H")[0](hwnd): return True
        t = _hwnd_text(u, hwnd, "GetWindowTextW", 256)
        c = _hwnd_text(u, hwnd, "GetClassNameW", 256)
        if (((cl := cf(c)) == "#32770" or ("qt" in cl and "qwindow" in cl))
                and cf(t.strip()) in MO2_ERR_TITLES and _apis(u, "PostMessageW:B H U Z Z")[0](hwnd, 0x0010, 0, 0)):
            closed.append(hwnd)
        return True
    def scan():
        _try(lambda: (enum_fn or _enum_windows)(visit), None, Exception)
        return len(closed)
    if verify_proc is not None: return scan() if verify_proc(mo2_pid, mo2_start) else 0
    if not (k32 := _try(_windows_process_api, None, Exception)) or not (h := k32.OpenProcess(0x101000, False, mo2_pid)): return 0
    try:  # held handle: PID cannot be recycled
        mine = _try(lambda: k32.WaitForSingleObject(h, 0) == 0x102 and cfeq(_process_image_path(k32, h).name,
                "modorganizer.exe") and (mo2_start is None or _process_start_time(k32, h) == mo2_start), False, Exception)
        return scan() if mine else 0
    finally: k32.CloseHandle(h)
@_ctxmgr
def mo2_dialog_guard(proc, *, interval=0.25, close_fn=None):
    if not ((isinstance(subprocess.Popen, type) and isinstance(proc, subprocess.Popen) and is_nt()) or close_fn is not None):
        yield
        return
    stop = _Event()
    closer = close_fn or (lambda pid: lmap(close_mo2_error_dialogs, {pid, *_tasklist_pids(("ModOrganizer.exe",))}))
    def loop():
        while not stop.wait(interval) and (proc.poll() is None or close_fn is None): _try(lambda: closer(proc.pid), None, Exception)
    (t := threading.Thread(target=loop, daemon=True)).start()
    try: yield
    finally:
        stop.set()
        t.join()
        if close_fn is None: _try(lambda: closer(proc.pid))
def _loot_windows(mo2_pid):
    if not_nt(): return []
    try:
        processes = _toolhelp_processes(strict=True)
        owned = {int(mo2_pid)}
        for _ in range(len(processes)):
            if (new := {pid for pid, (parent, _) in processes.items() if parent in owned}) <= owned: break
            owned.update(new)
        watched = {pid for pid in owned if pid == int(mo2_pid) or cf(processes.get(pid, _QT148)[1]) == "loot.exe"}
        result = []
        def visit(u, hwnd):
            pid = DWORD()
            _apis(u, "GetWindowThreadProcessId:D H P")[0](hwnd, _byr(pid))
            if pid.value in watched:
                title = _hwnd_text(u, hwnd, "GetWindowTextW", 512)
                klass = _hwnd_text(u, hwnd, "GetClassNameW", 128)
                if title or klass == "#32770":
                    vis = _apis(u, "IsWindowVisible:B H")[0]
                    win = mkd('pid exe title class modal visible',
                        pid.value, processes.get(pid.value, _QT1021)[1], title[:300], klass, klass == "#32770", bool(vis(hwnd)),
                    )
                    win["modal"] = win["modal"] or _loot_qt_dialog(win)
                    result.append(win)
        _enum_windows(visit)
        return result[:60]
    except _E_AOV as exc: return [{"inspection_error": ename(exc)}]
class LootCleanupError(RuntimeError): pass
def _loot_cleanup_owned(proc):
    if proc is None: return
    try:
        if proc.poll() is None:
            if (killed := terminate_tree(proc.pid, runner=subprocess.run)).returncode: raise LootCleanupError('LOOT owned tree kill failed (exit %s); aborting go' % killed.returncode)
            proc.wait(timeout=20)
        if proc.poll() is None: raise LootCleanupError("LOOT process still alive after cleanup; aborting go")
    except _E_OSUB as exc: raise LootCleanupError('LOOT owned process cleanup unverified: %s; aborting go' % ename(exc)) from exc
def _loot_view_root(ctx): return ctx.tools / "loot-view"
def _loot_plugin_lines(path, encoding="utf-8-sig"):
    return [] if nisf(path) else [(t.startswith("*"),
        t.lstrip("*").strip()) for l in path.read_text(encoding=encoding).splitlines() if (t := l.strip()) and nsw(t, "#")]
def _loot_remove_view(root):
    if exi(root): _modops()._rmtree(root)
def _loot_link(source, target):
    with _sup(OSError):
        mode = os.lstat(source).st_mode
        if not stat.S_ISLNK(mode) and mode & _S_IWRITE:
            os.link(source, target)
            return 0
    shutil.copy2(source, target)
    _chmod(target, _S_IREAD | _S_IWRITE)
    return 1
def _loot_link_requirement_files(ctx, game, data):
    def plain(p): return isf(p) and nsym(p)
    copied = 0
    _c0 = ctx.game
    if _c0 and isd(_c0):
        for p in sdir(_c0):
            if plain(p) and exi(game / p.name) is False: copied += _loot_link(p, game / p.name)
    sources = ([_c0 / "Data/SKSE/Plugins"] if _c0 else []) + [mp(ctx, n, "SKSE/Plugins") for n in ordered_mods(ctx.profile_dir)] + [m2(ctx,
            'overwrite/SKSE/Plugins')]
    target = data / 'SKSE/Plugins'
    for folder in sources:
        if nisd(folder): continue
        for p in sdir(folder):
            if plain(p) and extl(p) in _QT12:
                mkdirs(target)
                if exi(dest := target / p.name) or dest.is_symlink():
                    try: dest.unlink()
                    except PermissionError:
                        _chmod(dest, _S_IREAD | _S_IWRITE)
                        dest.unlink()
                copied += _loot_link(p, dest)
    return copied
def _loot_seed(ctx):
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    listed = _loot_plugin_lines(pf(ctx, "plugins.txt"))
    active = {n.casefold() for on, n in listed if on}
    order = [n for _, n in _loot_plugin_lines(pf(ctx, "loadorder.txt"))] + [n for _, n in listed]
    implicit = cf_keep(_modops().implicit_game_plugins(ctx), visible)
    seen = cfs(implicit) | {"dyndolod.esm", "dyndolod.esp", "occlusion.esp"}
    names = []
    for n in order:
        if (k := n.casefold()) in visible and k not in seen and nsw(k, "modops - "):
            seen.add(k)
            names.append(sub2(visible, k, "name"))
    return visible, active, implicit, names
def _loot_build_view(ctx, root):
    _loot_remove_view(root)
    game = root / "game"
    data = root / 'game/Data'
    appdata = root / "appdata"
    data.mkdir(parents=True)
    appdata.mkdir(parents=True)
    visible, active, implicit, names = _loot_seed(ctx)
    copied = sum(_loot_link((f := visible[n.casefold()])["path"], data / f["name"]) for n in [*implicit, *names])
    for fn in _QT11:
        if ctx.game and isf(src := gm(ctx, fn)): _loot_link(src, game / fn)
    copied += _loot_link_requirement_files(ctx, game, data)
    seed = j0((("*" if cfin(n, active) else "") + n + "\r\n" for n in names)).encode("cp1252", "replace")
    atomic_replace_bytes(appdata / "plugins.txt", seed, durable=True)
    return mkd('root game appdata names seed implicit copied_instead_of_linked', root, game, appdata, names, seed, implicit, copied)
def _loot_apply_order(ctx, view):
    implicit = cfs(view["implicit"])
    result = [n for _, n in _loot_plugin_lines(view["appdata"] / "plugins.txt", "cp1252") if cfnin(n, implicit)]
    ban(lne(result,
            vl(view, "names")) or cfs(result) != cfs(view["names"]), "LOOT plugins.txt readback does not match the seeded plugin set")
    return _loot_write_order(ctx, *_loot_order_texts(ctx, view["implicit"], result))
def _loot_is_tail(name): return (k := name.casefold()) in _LOOT_TAIL_EXCL or k.startswith("modops - ")
def _loot_order_texts(ctx, implicit_names, result, *, skip_tail=False):
    profile = ctx.profile_dir
    rows = _loot_plugin_lines(profile / "plugins.txt")
    flags = {n.casefold(): on for on, n in rows}
    placed = cfs(result) | cfs(implicit_names)
    rest = [(on, n) for on, n in rows if cfnin(n, placed) and not (skip_tail and _loot_is_tail(n))]
    seen_rest = placed | {n.casefold() for _, n in rest}
    tail_rows = [*rest, *[(False, n) for _, n in _loot_plugin_lines(profile / "loadorder.txt") if cfnin(n, seen_rest) and not (skip_tail and _loot_is_tail(n))]]
    plug_text = "# Generated by Dragon Break Workshop\n" + j0((("*" if gt1(flags,
            n.casefold()) else "") + n + "\n" for n in implicit_names)) + j0((("*" if flags.get(n.casefold()) else "") + n + "\n"
                    for n in result)) + j0((("*" if on else "") + n + "\n" for on, n in tail_rows))
    return plug_text, j0((n + "\n" for n in [*implicit_names, *result, *(n for _, n in tail_rows)]))
def _loot_write_order(ctx, plugins_text, order_text):
    ord_file = pf(ctx, "loadorder.txt")
    plug_file = pf(ctx, "plugins.txt")
    if ord_file.is_file() and ord_file.read_bytes() == enc_u(order_text) and plug_file.is_file() and plug_file.read_bytes() == enc_u(plugins_text): return False
    before = plug_file.read_bytes() if isf(plug_file) else None
    _modops().write_text(plug_file, plugins_text)
    try: _modops().write_text(ord_file, order_text)
    except OSError:
        unlink_ok(plug_file) if before is None else atomic_replace_bytes(plug_file, before)
        raise
    return True
def _loot_real_plugins_file(): return Path(local, 'Skyrim Special Edition/plugins.txt') if (local := env("LOCALAPPDATA")) else None
def _loot_restore_real(real_file, real_before):
    if real_file is None: return False
    exists = isf(real_file)
    if real_before is None: return bool(exists and (real_file.unlink() or True))
    if not exists or real_file.read_bytes() != real_before:
        atomic_replace_bytes(real_file, real_before, durable=True)
        return True
    return False
def _loot_receipt_entries(ctx):
    data = read_json_or(pf(ctx, LOOT_RECEIPT), encoding="utf-8")
    return data["entries"] if is_dict(data) and geq(data, "schema", LOOT_RECEIPT_SCHEMA) and gt_d(data, "entries") else {}
def _loot_inputs(ctx, visible, active, names):
    inactive = sorted([n.casefold(), hash_file(sub2(visible, n.casefold(), "path"))] for n in names if cfnin(n, active) and cfin(n, visible))
    return modops_rules.inputs(ctx, "loot", data=[LOOT_MASTERLIST_PIN["sha256"], LOOT_PRELUDE_PIN["sha256"], LOOT_USERLIST, LOOT_RECEIPT_SCHEMA, inactive])
def loot_reuse(ctx):
    (visible, active, implicit, names), entries = _loot_seed(ctx), _loot_receipt_entries(ctx)
    rows_ = _loot_inputs(ctx, visible, active, names)
    known = modops_rules.listed(ctx, "loot")
    last = nx(reversed(entries))
    state = {"fingerprint": modops_rules.digest(rows_), "names": cfs(names)}
    cands = [k for k in entries if gt_d(known, k)]
    ref = min(cands, key=lambda k: sum(gne(known[k], x, rows_.get(x)) for x in {**known[k], **rows_})) if cands else last
    _rul_keep_list(ctx, "loot", known, ref, rows_)
    if ndict(entry := entries.get(state["fingerprint"])):
        state["reason"] = modops_rules.why_changed(known, ref, rows_)
        return None, state
    _c0 = entry.get
    order = _c0("order")
    if nlist(order) or ndict(_c0("result")) or lne(order, len(names)) or smap(cf, order) != state["names"]:
        state["reason"] = "receipt order does not fit the plugin set"
        return None, state
    plug_text, order_text = _loot_order_texts(ctx, implicit, order)
    core_plug, core_order = _loot_order_texts(ctx, implicit, order, skip_tail=True)
    def h(s): return sha256_bytes(s.encode())
    core_ok = h(core_plug) == _c0("plugins_sha256") and h(core_order) == _c0("loadorder_sha256")
    full_ok = h(plug_text) == _c0("plugins_sha256") and h(order_text) == _c0("loadorder_sha256")
    if not (core_ok or full_ok):
        state["reason"] = "profile rows differ from the receipted output"
        return None, state
    _loot_write_order(ctx, plug_text, order_text)
    return {**entry["result"], "status": "PASS", "reused_receipt": state["fingerprint"]}, state
def loot_remember(ctx, state, result):
    profile = ctx.profile_dir
    with _sup(OSError, ValueError):
        if lne((order := [n for _on, n in _loot_plugin_lines(profile / "loadorder.txt") if cfin(n, state["names"])]), vl(state, "names")): return
        vis, act, imp, nms = _loot_seed(ctx)
        core_plug, core_order = _loot_order_texts(ctx, imp, order, skip_tail=True)
        rec = mkd('order plugins_sha256 loadorder_sha256 result',
            order, sha256_bytes(core_plug.encode()), sha256_bytes(core_order.encode()),
            {k: v for k, v in result.items() if k != "reused_receipt"},
        )
        entries = _loot_receipt_entries(ctx)
        fps = [state["fingerprint"]]
        with _sup(OSError, ValueError, TypeError):
            if (post_fp := modops_rules.digest(post_rows := _loot_inputs(ctx, vis, act, nms))) not in fps:
                fps.append(post_fp)
                _rul_keep_list(ctx, "loot", modops_rules.listed(ctx, "loot"), state["fingerprint"], post_rows)
        for fp in fps:
            entries.pop(fp, None)
            entries[fp] = rec
        write_json(profile / LOOT_RECEIPT, {"schema": LOOT_RECEIPT_SCHEMA, "entries": dict(list(entries.items())[-LOOT_RECEIPT_KEEP:])})
def loot_sort(ctx, *, exe=None, runner=None, provision=True, order_digest=None, clock=None):
    if exe is None:
        if not provision: return st_r("UNAVAILABLE", "LOOT executable not provisioned")
        exe = _modops().ensure_registry_tool(ctx, "loot")
    root = _loot_view_root(ctx)
    real_file = _loot_real_plugins_file()
    real_before = real_file.read_bytes() if real_file is not None and isf(real_file) else None
    try: return _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root, real_file, real_before)
    finally:
        for fn, label, arg in ((lambda: _loot_restore_real(real_file, real_before), "real AppData restore", real_file), (lambda: _loot_remove_view(root), "view cleanup", root)):
            _try(fn, exc=OSError, on_err=lambda e, l=label, a=arg: pfm('[loot] {} failed ({}): {}', l, ename(e), a))
def _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root, real_file, real_before):
    view = _loot_build_view(ctx, root)
    data = ensure_loot_data(ctx, game_path=view["game"], local_path=view["appdata"])
    command = [str(exe), f"--loot-data-path={data}", f"--game-path={view['game']}", "--game", "Skyrim Special Edition", "--auto-sort"]
    digest = order_digest or _loot_order_digest
    ord_file = pf(ctx, "loadorder.txt")
    before = digest(ord_file)
    hint = "LOOT cancels auto-sort on any error message; inspect the isolated LOOT log"
    meta = mkd('version args timeout_seconds view masterlist prelude loadorder_sha256_before dirty_plugins missing_requirements diagnostics_available',
            LOOT_PIN["tag"], command, LOOT_TIMEOUT_SECONDS, {"plugins": vl(view, "names") + vl(view, "implicit"),
                    "copied_instead_of_linked": view["copied_instead_of_linked"]}, {"commit": LOOT_MASTERLIST_PIN["commit"],
                            "sha256": LOOT_MASTERLIST_PIN["sha256"]}, {"commit": LOOT_PRELUDE_PIN["commit"],
                                    "sha256": LOOT_PRELUDE_PIN["sha256"]}, before, [], [], False)
    proc, windows, stdout, stderr, failure, signal, poll_state, monotonic = None, [], "", "", None, None, {}, clock or time.monotonic
    arb_d(data / "LOOTDebugLog.txt", b"")
    require_desktop_lease("loot_launch")
    try:
        proc = (runner or subprocess.Popen)(command, cwd=view["root"], stdout=_PIPE, stderr=_PIPE, text=True, creationflags=NO_WINDOW)
        deadline = monotonic() + LOOT_TIMEOUT_SECONDS
        while True:
            if (left := deadline - monotonic()) <= 0:
                windows = _loot_windows(proc.pid)
                failure = 'LOOT TimeoutExpired after {}s; {}'.format(LOOT_TIMEOUT_SECONDS, hint)
                _loot_cleanup_owned(proc)
                break
            try:
                stdout, stderr = proc.communicate(timeout=min(LOOT_POLL_SECONDS, left))
                break
            except _SubTimeout:
                if (signal := _loot_stop_signal(data, windows := _loot_windows(proc.pid), poll_state)):
                    _loot_cleanup_owned(proc)
                    failure = 'LOOT stopped early ({}): {}; {}'.format(signal['source'], signal['message'], hint)
                    break
    except _E_OSUB as exc:
        windows = _loot_windows(proc.pid) if proc is not None else []
        failure = 'LOOT failed: {}; {}'.format(ename(exc), hint)
        _loot_cleanup_owned(proc)
    ev = _loot_log_evidence(data)
    if signal is None: signal = _loot_stop_signal(data, windows)
    if signal and not failure: failure = 'LOOT auto-sort completion cancelled/blocked ({}): {}'.format(signal['source'], signal['message'])
    result = {**meta, **ev, "windows": windows, "stdout_tail": (stdout or "")[-1000:], "stderr_tail": (stderr or "")[-1000:], **({"stop_signal": signal} if signal else {})}
    if _loot_restore_real(real_file, real_before): result["real_appdata_plugins_restored"], failure = True, failure or "LOOT wrote the real AppData plugins.txt (restored); local_path not honoured"
    if failure or proc.returncode != 0: return {**result, "status": "FALLBACK", "reason": failure or 'LOOT exited {}; {}'.format(proc.returncode, hint)}
    markers = [m for m in LOOT_SORT_COMPLETE_MARKERS if any(m in l for l in ev["log_tail"])]
    out_file = view["appdata"] / "plugins.txt"
    unverified = lambda why: {**result, "status": "FALLBACK", "reason_code": "UNCHANGED_UNVERIFIED", "reason": f"LOOT exited 0: load order unchanged ({why}); LOOT completion unverified"}
    sorted_ok = {**result, "status": "PASS", "completion_evidence": "verified_loot_debug_marker"}
    if nisf(out_file): return unverified("view plugins.txt missing")
    if out_file.read_bytes() == view["seed"]: return sorted_ok if markers else unverified("view plugins.txt unchanged")
    try: applied = _loot_apply_order(ctx, view)
    except _E_OV as exc: return {**result, "status": "FALLBACK", "reason": str(exc)}
    if not applied: return sorted_ok if markers else unverified("profile left as it was")
    result["loadorder_sha256_after"] = after = digest(ord_file)
    if before is not None and after is not None and before != after: result["completion_evidence"] = "loadorder_sha256_changed"
    elif markers: result["completion_evidence"] = "verified_loot_debug_marker"
    else: return unverified("no confirmed sort marker")
    return {**result, "status": "PASS"}
class GrassSafetyError(OSError): """Grass backup or rollback failed; recover manually."""
def _grass_config(ctx):
    config = gd(_modops().load_json(ctx.catalogue), "grass_generator")
    ban(gne(config, "backend", "fasterngio"), "grass_generator requires FasterNGIO")
    ban(gne(config, "output_mod", "Grass Cache") or gne(config, "reject", "cpu") or gne(config, "placement", "vanilla") or gne(config, "empty_cells",
            "write") or gnin(config, "seasons",
                    _QT1022), "grass_generator requires Grass Cache, CPU, vanilla and explicit empty/season policy")
    worlds = config.get("worlds")
    ban(nlist(worlds) or not worlds or (worlds != ["all"] and (any(ntext(w) or nfm(_QR9043, w) for w in worlds) or lne({int(w,
        16) for w in worlds}, len(worlds)))), "grass_generator worlds must be ['all'] or unique hex FormIDs")
    return config
def _grass_roots(ctx, *, replacement=None):
    roots = [("<game>", gm(ctx, "Data"))]
    roots.extend((n, mp(ctx, n)) for n in ordered_mods(ctx.profile_dir) if replacement is None or cfne(n, "grass cache"))
    if replacement is not None: ap(roots, "Grass Cache", replacement)
    return roots + [("<overwrite>", m2(ctx, "overwrite"))]
GRASS_CONSUMER = vt(_SKSE_INI, "grass_consumer")
GRASS_POLICY_KEYS = rows(_SKSE_INI["grass_policy_keys"])
GRASS_CONSUMER_EDIT = _SKSE_INI["grass_consumer_edit"]
GRASS_FADE = _SKYRIM_INI["grass_fade"]
def _grass_ini_values(text): return {k: v[-1] for k, v in _tune_values(text).items()}
def _grass_set_flag(text, section, key, value): return _section_values(text, {(section, key): value})
def _grass_winner(ctx, relative):
    path = _find_config(ctx, relative)
    return gm(ctx, 'Data', relative) if path is None and ctx.game is not None and isf(gm(ctx, 'Data', relative)) else path
def _grass_consumer(ctx):
    sec, key = GRASS_CONSUMER
    path = _grass_winner(ctx, "SKSE/Plugins/GrassControl.ini")
    val = _grass_ini_values(_tune_text(path)[0]).get((sec.casefold(), key.casefold())) if path is not None else None
    return mkd('file target key value enabled',
        str(path) if path else None, str(path or m2(ctx, "overwrite/SKSE/Plugins/GrassControl.ini")), GRASS_CONSUMER_EDIT, val,
        val is not None and cfin(val, _QT302),
    )
def _grass_enable_consumer(ctx, consumer):
    path = vp(consumer, "target")
    if ctx.game is not None and path.resolve().is_relative_to((gm(ctx, "Data")).resolve()): raise ValueError(
            'NGIO cache loading is off; edit by hand ({}): {}'.format(GRASS_CONSUMER_EDIT, path))
    text, enc, bom = _tune_text(path)
    orig = path.read_bytes() if isf(path) else None
    _tune_snapshot(ctx, [path], None)
    mkdirp(path)
    atomic_replace_bytes(path, bom + _grass_set_flag(text, *GRASS_CONSUMER, "true").encode(enc))
    return path, orig
GRASS_FADE_KEYS = rows(_SKYRIM_INI["grass_fade_keys"])
GRASS_LOD_KEY = _QT152
def write_ini_values(path, section, values):
    text, enc, bom = _tune_text(path)
    arb_p(path, bom + _section_values(text, {(section, k): v for k, v in values.items()}).encode(enc))
def prepare_xedit(path=None, today=None):
    if not (path := Path(path or Path(env("LOCALAPPDATA", ""), 'Skyrim Special Edition/Plugins.sseviewsettings'))).is_absolute(): return path
    for section, values in (*_XEDIT_INI, ("DeveloperMessage", {"Version": 99999999, "LastShownOn": ((today or _date_cls.today()) - _date_cls(1899, 12, 30)).days})):
        _try(lambda: write_ini_values(path, section, values), None, OSError)
    return path
def set_grass_lod_mode(ctx, mode):
    path, (section, key) = vp(_grass_consumer(ctx), "target"), GRASS_LOD_KEY
    if nisf(path): return
    if geq(_grass_ini_values(_tune_text(path)[0]), (section.casefold(), key.casefold()), str(mode)): return
    _tune_snapshot(ctx, [path], None)
    write_ini_values(path, section, {key: mode})
def _grass_apply_fade(ctx, value):
    changed = []
    for name, sec, key in GRASS_FADE_KEYS:
        path = pf(ctx, name)
        text, enc, bom = _tune_text(path if isf(path) else ctx.ini / name)
        if geq(_tune_values(text), (sec.casefold(), key.casefold()), [value]): continue
        _tune_snapshot(ctx, [path], None)
        atomic_replace_bytes(path, bom + _section_values(text, {(sec, key): value}).encode(enc))
        changed.append(name)
    return changed
def grass_apply_policy(ctx, status):
    ready = gin(status or {}, "status", _QT10)
    wanted = list(GRASS_POLICY_KEYS) if ready else [_QT9]
    try:
        path = vp(_grass_consumer(ctx), "target")
        if ctx.game is not None and path.resolve().is_relative_to((gm(ctx, "Data")).resolve()): return {"applied": False, "reason": "GrassControl.ini lives in game Data"}
        text, enc, bom = _tune_text(path)
        have = _grass_ini_values(text)
        cached = ready or any(nx((Path(root, "Grass")).glob("*.cgid")) for _,
            root in _grass_roots(ctx))  # a stale cache still draws far grass; only no cache at all needs the short fade
        fade = _grass_apply_fade(ctx, GRASS_FADE if cached else "7000")
        todo = [(s, k, v) for s, k, v in wanted if cfne(gstr(have, (s.casefold(), k.casefold())), v)]
        if not todo: return mkd('applied ready changed fade', True, ready, [], fade)
        for s, k, v in todo: text = _grass_set_flag(text, s, k, v)
        _tune_snapshot(ctx, [path], None)
        mkdirp(path)
        atomic_replace_bytes(path, bom + text.encode(enc))
        return mkd('applied ready changed fade', True, ready, [k for _, k, _ in todo], fade)
    except (OSError, ValueError, KeyError, RuntimeError) as exc: return {"applied": False, "reason": _err(exc)[:200]}
def _grass_restore_consumer(path, original): unlink_ok(path) if original is None else path.write_bytes(original)
def _grass_consumer_gate(ctx, execute, report):
    if nv(consumer := _grass_consumer(ctx), "enabled"):
        if not execute: return mkd('status cache_status receipt cgid_count consumer_config runtime_evidence note', "NEEDS_CONSUMER_CONFIG",
                report["status"], report["receipt"], report["cgid_count"], consumer, "UNVERIFIED", f"NGIO ignores the cache until {
                        GRASS_CONSUMER_EDIT}; run grass --execute to set it")
        _grass_idle(ctx)
        _grass_enable_consumer(ctx, consumer)
        ban(nv(consumer := _grass_consumer(ctx), "enabled"), f"could not enable NGIO cache loading ({GRASS_CONSUMER_EDIT})")
    return {**report, "consumer_config": consumer}
def _grass_inputs(ctx, config, stored=None, start="DUE"):
    ban(ctx.game is None or nisd(gm(ctx, "Data")), "grass precache requires game Data")
    ban(missing := nx((n for n in _QT8 if nisf(pf(ctx, n)))), f"grass precache requires profile {missing}")
    ini_dir = ctx.profile_dir if cfin(_tune_values(_tune_text(pf(ctx, "settings.ini"))[0]).get(_QT153, [""])[-1], _QT7) else ctx.ini
    fades = {k.casefold() for _, _, k in GRASS_FADE_KEYS}
    policy = {(s.casefold(), k.casefold()) for s, k, *_ in (*GRASS_POLICY_KEYS, GRASS_LOD_KEY)}
    engine = [sorted([list(k), v] for k, v in _grass_ini_values(_tune_text(p)[0]).items() if veq(k, 0, "grass") and vnin(k, 1,
            fades) or k == _QT1023) for p in (ini_dir / "Skyrim.ini", ini_dir / "SkyrimCustom.ini", gm(ctx, "Skyrim.ini"))]
    plugin_inis = {}
    for _, root in _grass_roots(ctx):
        if isd(root):
            for p in sdir(Path(root)):
                if isf(p) and extcf(p) == ".ini": plugin_inis[stemcf(p)] = p
    for pname in _plugin_list(ctx.profile_dir):
        if (pin := plugin_inis.get(stcf(pname))) is not None:
            if gv := sorted([list(k), v] for k, v in _grass_ini_values(_tune_text(pin)[0]).items() if veq(k, 0, "grass") and vnin(k, 1, fades)):
                engine.append([ncf(pin), gv])
    control = _grass_winner(ctx, "SKSE/Plugins/GrassControl.ini")
    settings = __import__("modops_ngio").settings(_grass_ini_values(_tune_text(control)[0]) if control else {}, policy)
    return (*modops_rules.decide(ctx, "grass", stored, start=start, generator=config, engine=engine, settings=settings), ini_dir)
_CGID_MEMO = {}
register_cache(_CGID_MEMO.clear)
def _grass_files(root):
    cands = {}
    todo = [root := Path(root)]
    if nisd(root): return {}
    def _np(s): return _pnc(_op_np(s))
    for cur in todo:
        with os.scandir(cur) as it: entries = sk(it, ag('name'))
        for e in entries:
            st = stat_ns(e)
            ban(e.is_symlink() or (getattr(st, "st_file_attributes", 0) & 0x400 and p_ent(e).is_junction()), f"linked grass cache is not supported: {e.path}")
            if isd_ns(e): todo.append(p_ent(e))
            elif isf_ns(e) and (name := ncf(e)).endswith(".cgid") and name != ".cgid":
                ban(cur != root or name in cands, "grass cache must have unique flat filenames")
                cands[name] = (_np(e.path), st.st_size, st.st_mtime_ns, st.st_ino)
    store = (mo2 / 'modops/grass-cgid-hashes.marshal') if lge(root.parents, 3) and isf((mo2 := root.parents[2]) / "ModOrganizer.exe") else None
    store_key = _np(str(store)) if store else None
    if store and store_key not in _CGID_MEMO:
        _CGID_MEMO[store_key] = True
        with _sup(OSError, ValueError, TypeError, EOFError):
            if isf(store) and is_dict(raw := __import__("marshal").loads(store.read_bytes())):
                for rk, rv in raw.items():
                    if is_tup(rk) and rk and is_text(rk[0]):
                        _CGID_MEMO[(_np(rk[0]), *rk[1:])] = rv
    cutoff = time.time_ns() - 60_000_000_000
    cached = {}
    fresh = {}
    dirty = False
    for name, (path, sz, mt, ino) in cands.items():
        if mt <= cutoff and sz >= 4 and (hit := _CGID_MEMO.get((path, sz, mt, ino))): cached[name] = {"sha256": hit, "size": sz}
        else: fresh[name] = (path, sz, mt, ino)
    def one(item):
        nm, (p, _sz, mt, ino) = item
        raw = rbytes(p)
        _c0 = len(raw)
        ban(_c0 < 4 or ((raw[:4] == b"\0" * 4) != (_c0 == 4)), f"truncated or invalid empty grass cache: {nm}")
        return nm, {"sha256": sha256_bytes(raw), "size": _c0}, (p, _c0, mt, ino)
    if llt(fresh, 256): ran = lmap(one, fresh.items())
    else:
        from concurrent.futures import ThreadPoolExecutor
        items = tuple(fresh.items())
        step = (len(fresh) + 15) // 16
        with ThreadPoolExecutor(max_workers=16) as pool: ran = [x for b in pool.map(lambda s: lmap(one, s), (items[i:i + step] for i in range(0, len(items), step))) for x in b]
    for nm, val, key in ran:
        cached[nm] = val
        if vle(key, 2, cutoff):
            _CGID_MEMO[key] = val["sha256"]
            dirty = True
    pfx = _np(str(root)).rstrip(_osep) + _osep
    live = set(cands.values())
    dir_ok = {}
    root_drv = _op_splitdrive(pfx)[0]
    for k in lflt(is_tup, _CGID_MEMO):
        if not (k and is_text(k[0])):
            del _CGID_MEMO[k]
            dirty = True
        elif (kp := _np(k[0])).startswith(pfx):
            if (nk := (kp, *k[1:])) not in live:
                del _CGID_MEMO[k]
                dirty = True
            elif k != nk:
                val = _CGID_MEMO.pop(k)
                if nk not in _CGID_MEMO: _CGID_MEMO[nk] = val
                dirty = True
        elif veq(_op_splitdrive(d := _op_dir(kp)), 0, root_drv):
            if (ok := dir_ok.get(d)) is None: ok = dir_ok[d] = _pisd(d)
            if not ok:
                del _CGID_MEMO[k]
                dirty = True
    if dirty and store:
        with _sup(OSError, ValueError): arb_p(store, __import__("marshal").dumps({k: v for k, v in _CGID_MEMO.items() if is_tup(k)}))
    return pick_k(cached, cands)
def _grass_completion(folder, log, config, empty=()):
    worlds = {}
    selected = current = final = None
    for line in log.splitlines():
        if m := _QR155.search(line): selected = vi(m, 1)
        if m := _QR156.search(line):
            ban((key := cfk(m, 1)) in worlds, "duplicate grass world completion")
            current = worlds[key] = mkd('editor_id formid cells passes pass_count', m[1], i16(m[2]), vi(m, 3), [], 0)
        if m := _QR157.search(line):
            ban(current is None or vi(m, 1) != vl(current, "passes") + 1 or vnin(current, "pass_count",
                    (0, vi(m, 2))), "inconsistent or incomplete grass season pass list")
            current["pass_count"], _ = vi(m, 2), vapp(current, "passes", m[3].split(", "))
        if m := _QR158.search(line):
            ban(final is not None, "duplicate grass final summary")
            final = tuple(int(x or 1) for x in m.groups())
    ban(not worlds or final is None, "grass output lacks world/completion evidence")
    ban(vne(final, 0, len(worlds)) or final[2] or final[4], "grass run skipped or failed files/worlds")
    ban((lne(worlds, selected)) if veq(config, "worlds",
            ["all"]) else (plks(worlds.values(), "formid") != smap(i16, config["worlds"])), "grass run did not complete all requested worlds")
    outputs = {**dict.fromkeys(empty, {"size": 4}), **_grass_files(folder)}
    cells = defaultdict(set)
    expected = 0
    for name in outputs:
        ban(not (m := _QR159.fullmatch(name)) or vnin(m, 1, worlds), f"unexpected grass cache filename: {name}")
        ban((coord := (vi(m, 2), vi(m, 3))) in cells[(key := (m[1], m[4] or "plain"))], "duplicate grass cell coordinates")
        vadd(cells, key, coord)
    for key, world in worlds.items():
        passes = world.pop("passes")
        ban(lne(passes, world.pop("pass_count")), "missing grass season pass")
        seasons = [s.casefold() for p in passes for s in p] if passes else ["plain"]
        ban("plain" not in seasons or lne(seasons, len(set(seasons))) or set(seasons) - {"plain", "win", "spr", "sum",
                "aut"} or (veq(config, "seasons", "off") and seasons != ["plain"]), "invalid grass season coverage")
        world["seasons"] = seasons
        base = cells.get((key, "plain"), set())
        if lne(base, world["cells"]) or any(cells.get((key, s),
                set()) != base for s in seasons): raise ValueError(f"incomplete grass cell/season coverage: {world['editor_id']}")
        ban({s for w, s in cells if w == key} - set(seasons), "unexpected grass season files")
        expected += world["cells"] * len(seasons)
    ban(lne(outputs, expected) or vne(final, 1, expected), "grass file count disagrees with world/season coverage")
    full = {n: r for n, r in outputs.items() if vgt(r, "size", 4)}
    bare = sorted(set(outputs) - set(full))
    return mkd('worlds files empty empty_cells coverage_source', worlds, full, bare, "removed", "pinned generator world/cell and season-pass log")
def _grass_visible(ctx, replacement=None, known=()):
    visible = {}
    seen = dict(known)  # known: (root, files) already hashed by _grass_completion
    for _, root in _grass_roots(ctx, replacement=replacement): visible.update((seen[root] if root in seen else _grass_files(root / "Grass")))
    return visible
def _grass_idle(ctx): require_idle("offline grass generation/publication")
_GRASS_SHIM = 'import subprocess, sys\nlog, status, program = sys.argv[1:4]\ntry:\n    with open(log, "wb") as out: code = subprocess.run([program] + sys.argv[4:], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT).returncode\nexcept OSError as error:\n    with open(log, "ab") as out: out.write(("shim could not start the program: %s\\n" % error).encode("utf-8", "replace"))\n    code = 127\nwith open(status, "w") as out: out.write(str(code))\n'
def _toolhelp_processes(*, strict=False):
    table = {}
    if not_nt(): return table
    PE = __import__("modops_win32").struct_t(
        "PE", "dwSize:D,cntUsage:D,th32ProcessID:D,th32DefaultHeapID:Z,th32ModuleID:D,cntThreads:D,"
        "th32ParentProcessID:D,pcPriClassBase:L,dwFlags:D,szExeFile:WC*260",
    )
    try:
        snap_fn, cl_fn, first, nxt = _apis(
            _k32(), "CreateToolhelp32Snapshot:H D D,CloseHandle:B H,Process32FirstW:B H V,Process32NextW:B H V",
        )
        if not (snap := snap_fn(0x2, 0)) or snap == _cvp(-1).value:
            if strict: raise win_err()
            return table
        try:
            entry = PE(dwSize=_csz(PE))
            ctypes.set_last_error(0)
            ok = first(snap, _byr(entry))
            while ok:
                table[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID), str(entry.szExeFile))
                ok = nxt(snap, _byr(entry))
            if strict and _gle() != 18: raise win_err()
        finally: cl_fn(snap)
    except _E_OVTA:
        if strict: raise
    return table
def _windows_process_parents(): return {pid: ppid for pid, (ppid, _) in _toolhelp_processes(strict=True).items()}
def _windows_process_api():
    k = _k32()
    _apis(
        k, "OpenProcess:H D B D,CloseHandle:B H,WaitForSingleObject:D H D,"
        "TerminateProcess:B H U,GetProcessTimes:B H F F F F,QueryFullProcessImageNameW:B H D W P",
    )
    return k
def _process_times(kernel, handle):
    if not kernel.GetProcessTimes(handle, *map(_byr, (times := [W.FILETIME() for _ in range(4)]))): raise win_err()
    return tuple((s.dwHighDateTime << 32) | s.dwLowDateTime for s in times)
def _process_lifetime(kernel, handle): return _process_times(kernel, handle)[:2]
def _process_start_time(kernel, handle): return _process_lifetime(kernel, handle)[0]
def _process_image_path(kernel, handle):
    name = _cub(32768)
    if not kernel.QueryFullProcessImageNameW(handle, 0, name, _byr(DWORD(len(name)))): raise win_err()
    return pres(name.value)
class ManagedSkyrimProcess:
    def __init__(self, mo2, game_dir):
        self.mo2 = mo2
        self._game = (Path(game_dir, "SkyrimSE.exe")).resolve()
        self.pid = None
        self._handle = None
        self._kernel = _windows_process_api()
        self._descendants = {}
        self._lock = threading.Lock()
        self._watch_stop = _Event()
        self._watcher = threading.Thread(target=self._watch_lineage, daemon=True)
        self._watcher.start()
    def _watch_lineage(self):
        while not self._watch_stop.is_set():
            with _sup(OSError):
                with self._lock:
                    if self._watch_stop.is_set(): return
                    self._capture_lineage()
            self._watch_stop.wait(0.025)
    def _capture_lineage(self):
        children = defaultdict(list)
        for pid, parent in _windows_process_parents().items():
            if pid != self.mo2.pid and pid not in self._descendants: vapp(children, parent, pid)
        pending = [(self.mo2.pid, int(self.mo2._handle)), *self._descendants.items()]
        while pending:
            parent, parent_handle = pending.pop()
            for pid in gt(children, parent):
                if not (handle := self._kernel.OpenProcess(0x101000, False, pid)): continue
                try:
                    if gne(_windows_process_parents(), pid,
                            parent) or (parent_state := self._kernel.WaitForSingleObject(parent_handle, 0)) not in _QT1024: continue
                    child_time, (parent_time, parent_exit) = _process_start_time(self._kernel, handle), _process_lifetime(self._kernel, parent_handle)
                    if parent_time < child_time and (parent_state == 0x102 or child_time <= parent_exit):
                        self._descendants[pid], handle = handle, None
                        ap(pending, pid, self._descendants[pid])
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
                        self.pid = pid
                        self._handle = handle
                        handle = None
                        return self._watch_stop.set()
                except OSError: continue
                finally:
                    if handle is not None: self._kernel.CloseHandle(handle)
    def stop(self):
        if (_v2 := self._handle) is None: return
        if self._kernel.WaitForSingleObject(_v2, 0) == 0x102 and not self._kernel.TerminateProcess(_v2, 1) and self._kernel.WaitForSingleObject(_v2, 0) != 0: raise ctypes.WinError(_gle())
        if self._kernel.WaitForSingleObject(_v2, 10000) != 0: raise OSError("Owned Skyrim process did not exit")
    def close(self):
        self._watch_stop.set()
        self._watcher.join()
        with self._lock:
            for handle in [*self._descendants.values(), *([self._handle] if self._handle is not None else ())]: self._kernel.CloseHandle(handle)
            self._descendants.clear()
            self._handle = None
def _grass_windows_descendant_handles(root_pid):
    kernel = _windows_process_api()
    parents = _windows_process_parents()
    handles = []
    times = {}
    seen = set()
    if root := kernel.OpenProcess(0x1000, False, root_pid):
        if vok((t := _try(lambda: _process_start_time(kernel, root)), kernel.CloseHandle(root)), 0): times[root_pid] = t
    try:
        while todo := [(i, q) for i, q in parents.items() if q in times and i not in seen and not seen.add(i)]:
            for pid, p in todo:
                if not (h := kernel.OpenProcess(0x00101001, False,
                        pid)) and _gle() not in _QT1025: raise ctypes.WinError(_gle())
                try:
                    if h and geq(_windows_process_parents(), pid,
                            p) and (t := _process_start_time(kernel, h)) >= times[p]: times[pid], _, h = t, handles.append(h), None
                finally: h and kernel.CloseHandle(h)
    except BaseException:
        for h in handles: kernel.CloseHandle(h)
        raise
    return kernel, handles
def stop_windows_tree(proc, *, drain=False, descendants_fn=None, terminate_fn=None):
    wait_fn = (lambda: proc.communicate(timeout=30)) if drain else (lambda: proc.wait(timeout=30))
    term_fn = terminate_fn or terminate_tree
    alive = proc.poll() is None
    try: kernel, children = (descendants_fn or _grass_windows_descendant_handles)(proc.pid)
    except BaseException:
        if alive:
            term_fn(proc.pid, runner=subprocess.run, timeout=20)
            wait_fn()
        raise
    try:
        if alive: proc.kill()
        if alive and ename(proc) == "Popen": children += (descendants_fn or _grass_windows_descendant_handles)(proc.pid)[1]
        for child in children:
            if (res := kernel.WaitForSingleObject(child, 0)) == 0x102:
                if not kernel.TerminateProcess(child, 1) and _gle() != 5: raise ctypes.WinError(_gle())
            elif res != 0: raise RuntimeError("cannot inspect timed-out descendant")
        if alive: _try(lambda: term_fn(proc.pid, runner=subprocess.run, timeout=20), None, (OSError, _SubTimeout))
        wait_fn()
        deadline = mono() + 30
        for child in children:
            if kernel.WaitForSingleObject(child, max(0, int((deadline - mono()) * 1000))) != 0: raise RuntimeError("timed-out descendant did not exit")
    finally:
        for child in children: kernel.CloseHandle(child)
def _grass_stop_windows_tree(proc): return stop_windows_tree(proc, drain=True)
def _grass_run(ctx, exe, arguments, timeout_seconds, run):
    from modops_worldqa import ProfileFile, RestoreFailed
    try:
        with contextlib.ExitStack() as stack:
            for name in _QT6: stack.enter_context(ProfileFile(pf(ctx, name)))
            return _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run)
    except RestoreFailed as exc: raise GrassSafetyError(str(exc)) from exc
_GRASS_STALL_S = 300.0
_GRASS_POLL_S = 30.0
_GRASS_RESTARTS = 5
_GrassStall = type("_GrassStall", (ValueError,), {})
def _grass_wait(proc, out, deadline):
    last = -1
    since = mono()
    while True:
        try: return proc.communicate(timeout=max(0.1, min(_GRASS_POLL_S if out else deadline, deadline - mono())))[0]
        except _SubTimeout:
            if (now := mono()) >= deadline or out is None: raise
            if (n := sum(len(f) for _, _, f in os.walk(out))) != last: last, since = n, now
            elif now - since >= (limit := _GRASS_STALL_S if n <= 0
                    else _GRASS_STALL_S * .4): raise _GrassStall('FasterNGIO hung {:.0f}s at {} file(s)'.format(limit,
                            n))  # it writes hundreds of files a second once it has begun
def _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run):
    import sys
    shim = run / "grass-shim.py"
    log = run / "fasterngio.log"
    status = run / "fasterngio.exit"
    wtext(shim, _GRASS_SHIM)
    command = [str(m2(ctx, 'ModOrganizer.exe')), "-p", ctx.profile, "run", "--arguments",
            subprocess.list2cmdline([str(shim), str(log), str(status), str(exe), *arguments]), sys.executable]
    options = {} if is_nt() else {"start_new_session": True}
    deadline = mono() + timeout_seconds
    out = vp(arguments, arguments.index("--out") + 1) if "--out" in arguments else None
    for attempt in range(_GRASS_RESTARTS + 1):
        unlink_ok(status), require_desktop_lease("grass_run_launch")
        proc = subprocess.Popen(command, cwd=ctx.mo2, stdin=subprocess.DEVNULL, stdout=_PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **options)
        try:
            with mo2_dialog_guard(proc): stdout = _grass_wait(proc, out, deadline)
            break
        except BaseException as exc:
            if is_nt(): _grass_stop_windows_tree(proc)
            else: _try(lambda: os.killpg(proc.pid, signal.SIGKILL), None, ProcessLookupError), proc.communicate(timeout=30)
            if nis(exc, _GrassStall) or attempt == _GRASS_RESTARTS: raise
            await_helpers_exit(), pfm('[grass] {}; retry {}/{}', exc, attempt + 1, _GRASS_RESTARTS, flush=True), shutil.rmtree(out), out.mkdir()
            if mono() >= deadline: raise
    ban(proc.returncode, 'MO2 run failed {}: {}'.format(proc.returncode, stdout[-500:]))
    output = rtext(log) if isf(log) else ""
    try: code = int(status.read_text(encoding="ascii").strip())
    except _E_OV as exc: raise ValueError('FasterNGIO via MO2 left no exit receipt; MO2 said: {!r}; log tail: {!r}'.format(stdout[-300:],
            output[-300:])) from exc
    ban(code, 'FasterNGIO exited {}: {}'.format(code, output[-500:]))
    return output
def _grass_insert_modlist(before):
    raw_lines = slines(dec_s(before))
    kept = [l for l in raw_lines if not (l[:1] in _QT5 and scf(l[1:]) == "grass cache")]
    gen_rx = r"^(?:modops - |(?:dyndolod|texgen|xlodgen(?:[ _]terrain)?|pgpatcher|easynpc|pandora|bodyslide)[ _]output)"
    at = 0
    seen_gen = False
    for i, l in enumerate(kept):
        s = l.strip()
        if not s or s.startswith("#") or (l[:1] in _QT5 and s[1:].strip().endswith("_separator")): continue
        if l[:1] in _QT5 and _rmatch(gen_rx, l[1:].strip(), _RI): seen_gen, at = True, i + 1
        else: break
    kept.insert(at if seen_gen else 0, "+Grass Cache\n")
    return j0(kept)
def _grass_stamp_path(ctx): return m2(ctx, "modops", _GRASS_STAMP)
def _grass_dir_entry_count(grass_dir):
    count = 0
    with os.scandir(grass_dir) as it:
        for e in it:
            if e.is_symlink() or isd_ns(e): return
            if new(nm := ncf(e), ".cgid") or nm == ".cgid": return
            count += 1
    return count
def _grass_other_cgids(ctx, skip_root):
    skip_cf = cf(skip_root.resolve())
    for _, root in _grass_roots(ctx):
        if nisd(gd := Path(root, "Grass")): continue
        if cf(pres(root)) == skip_cf: continue
        with os.scandir(gd) as it:
            for e in it:
                if isd_ns(e) or cf_end(e.name, ".cgid"): return True
    return False
def _grass_save_stamp(ctx, root, fingerprint, config, cgid_count):
    if cgid_count < _GRASS_FAST_MIN: return
    with _sup(OSError, ValueError):
        rec_st = (root / ".modops-grass.json").stat()
        log_st = (root / ".modops-grass.log").stat()
        gd_st = (root / "Grass").stat()
        write_json(_grass_stamp_path(ctx), mk('schema root fingerprint config cgid_count receipt_mtime_ns receipt_size log_mtime_ns log_size grass_dir_mtime_ns', "modops.grass-verified.v1", str(root), fingerprint, config, cgid_count, rec_st.st_mtime_ns, rec_st.st_size, log_st.st_mtime_ns, log_st.st_size, gd_st.st_mtime_ns))
def _grass_fast_valid(ctx, root, old, fingerprint, config):
    files = g2(old, "completeness", "files")
    if ndict(files) or llt(files, _GRASS_FAST_MIN): return False
    stamp = read_json_or(_grass_stamp_path(ctx))
    if ndict(stamp) or gne(stamp, "schema", "modops.grass-verified.v1"): return False
    if (gne(stamp, "root", str(root)) or gne(stamp, "fingerprint", fingerprint)
            or gne(stamp, "config", config) or gne(stamp, "cgid_count", len(files))): return False
    gd = root / "Grass"
    if gd.is_symlink() or (gaf(gd_st := gd.lstat(), "st_file_attributes") & 0x400 and gd.is_junction()): return False
    rec_st = (root / ".modops-grass.json").lstat()
    log_st = (root / ".modops-grass.log").lstat()
    _c0 = stamp.get
    if (rec_st.st_mtime_ns != _c0("receipt_mtime_ns") or rec_st.st_size != _c0("receipt_size")
            or log_st.st_mtime_ns != _c0("log_mtime_ns") or log_st.st_size != _c0("log_size")
            or gd_st.st_mtime_ns != _c0("grass_dir_mtime_ns") or gd_st.st_mtime_ns > time.time_ns() - 60_000_000_000): return False
    return leq(files, _grass_dir_entry_count(gd)) and not _grass_other_cgids(ctx, root)
def grass_precache(ctx, *, execute=False, timeout_seconds=3600):
    if execute:
        from modops_worldqa import restore_stale_overrides
        try: restore_stale_overrides(ctx.profile_dir)
        except OSError as exc: raise GrassSafetyError(f"stale override not restored: {exc}") from exc
    try:
        config = _grass_config(ctx)
        stored = nx((r["input_fingerprint"] for n in reversed(ordered_mods(ctx.profile_dir)) if is_dict(r := read_json_or(mp(ctx,
                n) / ".modops-grass.json")) and r.get("input_fingerprint")))
        fingerprint, _, ini_dir = _grass_inputs(ctx, config, stored, "RAN" if execute else "DUE")
        if fingerprint is None: raise OSError("a grass input is unreadable")
    except _E_OV as exc:
        if execute: raise ValueError(f"grass precache unavailable: {exc}") from exc
        return {"status": "NEEDS_PRECACHE", "note": str(exc)}
    for name in reversed(ordered_mods(ctx.profile_dir)):
        root = mp(ctx, name)
        receipt = root / ".modops-grass.json"
        try:
            old = _modops().load_json(receipt)
            if gne(old, "schema", "modops.grass-cache.v1") or gne(old, "status", "COMPLETE") or gne(old, "input_fingerprint", fingerprint): continue
            if _grass_fast_valid(ctx, root, old, fingerprint, config):
                cgid_count = lg(gmap(old, "completeness"), "files")
            else:
                actual = _grass_completion(root / "Grass", rtext(root / ".modops-grass.log"), config, gt(gmap(old, "completeness"), "empty"))
                if actual != old.get("completeness") or _grass_visible(ctx, known=((root, actual["files"]),)) != actual["files"]: continue
                cgid_count = vl(actual, "files")
                _grass_save_stamp(ctx, root, fingerprint, config, cgid_count)
            st_lbl = "ALREADY_DONE" if cfeq(name, "grass cache") else "PREGENERATED"
            report = mkd('status receipt cgid_count runtime_evidence', st_lbl, str(receipt), cgid_count, "UNVERIFIED")
        except _E_OVKT: continue
        return _grass_consumer_gate(ctx, execute, report)
    if not execute: return {"status": "NEEDS_PRECACHE", "note": "No enabled cache matches current inputs and completeness evidence; run grass --execute."}
    ban(timeout_seconds <= 0, "grass timeout must be positive")
    _grass_idle(ctx)
    mkdirs(work := m2(ctx, "modops"))
    lock = work / ".grass-generation.lock"
    try: lock.open("x").close()
    except FileExistsError as exc: raise ValueError("grass generation already owned; inspect stale lock before retrying") from exc
    try:
        with inherited_temp_dir(work, "grass-") as run:
            staged = run / "Grass Cache"
            out = run / 'Grass Cache/Grass'
            out.mkdir(parents=True)
            try: snapshot = _modops().snapshot(ctx, mods=["Grass Cache"])
            except Exception as exc: raise GrassSafetyError(f"grass snapshot failed: {exc}") from exc
            exe = _modops().ensure_registry_tool(ctx, "fasterngio")
            args = ["--data", str(gm(ctx, "Data")), "--plugins", str(pf(ctx, "plugins.txt")), "--out", str(out), "--world", ",".join(config["worlds"]),
                "--reject", "cpu", "--placement", "vanilla", "--game-ini-dir", str(ini_dir), "--write-empty-cells", "--seasons", config["seasons"]]
            log = _grass_run(ctx, exe, args, timeout_seconds, run)
            await_helpers_exit(timeout_s=30.0)
            complete = _grass_completion(out, log, config)
            # NGIO 2.0.3 Hooks.cpp:628: with Only-load-from-cache a missing cell is an empty cell
            for name in complete["empty"]: (out / name).unlink()
            _, moved, _ = _grass_inputs(ctx, config, fingerprint)
            ban(moved, f"grass inputs changed during generation; old cache retained ({moved})")
            _grass_idle(ctx)
            _c0 = complete["files"]
            ban(_grass_visible(ctx, replacement=staged,
                    known=((staged, _c0),)) != _c0, "other enabled/Overwrite caches would pollute the generated cache")
            _modops().write_text(staged / ".modops-grass.log", log)
            consumer = _grass_consumer(ctx)
            _modops().write_json(staged / ".modops-grass.json",
                    mkd('schema status at input_fingerprint completeness runtime_evidence consumer_config', "modops.grass-cache.v1", "COMPLETE",
                            _dt_cls.now(_tz_cls.utc).isoformat(), fingerprint, complete, "UNVERIFIED", mkd(
                                    'requires file target previous enabled_by_publication', GRASS_CONSUMER_EDIT, consumer["file"], consumer[
                                            "target"], consumer["value"], nv(consumer, "enabled"))))
            target = m2(ctx, 'mods/Grass Cache')
            previous = run / "previous"
            modlist = pf(ctx, "modlist.txt")
            before = modlist.read_bytes()
            config_undo = None
            try:
                _swap_dir(staged, target, previous)
                _modops().write_text(modlist, _grass_insert_modlist(before))
                if nv(consumer, "enabled"): config_undo = _grass_enable_consumer(ctx, consumer)
            except BaseException as publication_error:
                try:
                    if exi(staged.parent) and exi(target) and nexi(staged): shutil.rmtree(target)
                    if exi(previous): previous.rename(target)
                    if config_undo is not None: _grass_restore_consumer(*config_undo)
                    if modlist.read_bytes() != before: modlist.write_bytes(before)
                except Exception as rollback_error: raise GrassSafetyError('grass publication failed: {}; rollback failed: {}'.format(publication_error,
                        rollback_error)) from rollback_error
                raise
            _grass_save_stamp(ctx, target, fingerprint, config, len(_c0))
            return mkd('status receipt cgid_count snapshot consumer_config runtime_evidence', "PASS", str(target / ".modops-grass.json"), len(_c0),
                    str(snapshot), _grass_consumer(ctx), "UNVERIFIED")
    finally: lock.unlink()
def crash_suspects(text):
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if _QR162.search(l)), 0)
    result = {"modules": [], "plugins": [], "first_module": None}
    skip = {"skyrimse.exe", "kernel32.dll", "ntdll.dll", "kernelbase.dll", "ucrtbase.dll", "vcruntime140.dll"}
    for line in lines[start:start + 180]:
        vext(result, 'modules', (dll for dll in _QR163.findall(line) if cfnin(dll, skip) and dll not in result['modules']))
        for plugin in _QR164.findall(line):
            if (p := plugin.strip()) not in result["plugins"]: vapp(result, "plugins", p)
    result["first_module"] = nx(iter(result["modules"]))
    return result
def _crash_roots(ctx):
    return ([vp(_env, "MODOPS_CRASH_DIR")] if env("MODOPS_CRASH_DIR") else []) + [ctx.ini / "SKSE", m2(ctx, 'overwrite/SKSE')]
def latest_crash(ctx, *, after=None):
    paths = [p for root in _crash_roots(ctx) if isd(root) for p in root.glob("crash-*.log") if isf(p) and (after is None or fmtime(p) >= after)]
    if not paths: return
    newest = max(paths, key=lambda p: fmtime(p))
    return {"log": str(newest), "mtime": fmtime(newest), "suspects": crash_suspects(rtext(newest))}
def _enabled_mod_names(profile):
    return ordered_mods(profile)
def _set_mods(ctx, enabled):
    keep = cfs(enabled)
    items = profile_mods(ctx.profile_dir)
    _modops().write_text(pf(ctx, "modlist.txt"),
        "# Dragon Break Workshop QA isolation\n" + j0((("+" if cfin(name, keep) else "-") + name + "\n" for name, _ in items)))
def _sync_active_plugins_after_isolation(ctx):
    from modops_vfs_engine import _inventory, _text
    inventory = _inventory(ctx)
    path = pf(ctx, "plugins.txt")
    lines = _text(path, inventory["unreadable"]).splitlines()
    if any(vin(e, "scope", _QT4) or veq(e, "mod", "<profile evidence>") for e in inventory["unreadable"]): return 0
    visible = inventory["plugins"]
    output = []
    output = [l[1:] if l.startswith("*") and scf(l[1:]) not in visible else l for l in lines]
    if (changed := sum(a != b for a, b in zip(lines, output))): _modops().write_text(path, jn(output) + "\n")
    return changed
def _tasklist_pids(names, *, runner=None, windows=None):
    if not ((is_nt()) if windows is None else windows): return set()
    if (names := tuple(names)) and runner is None and windows is None and getattr(subprocess.run, "__module__", "") == "subprocess":
        wanted = {cf(n) for n in names if n}
        with _sup(OSError, ValueError, AttributeError, TypeError): return {pid for pid,
                (_, exe) in _toolhelp_processes(strict=True).items() if cfin(exe, wanted)}
    runner = runner or subprocess.run
    found = set()
    for name in names:
        info = runner(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15, check=False, creationflags=NO_WINDOW)
        ban(info.returncode, 'unable to enumerate %s process IDs' % name)
        for row in csv.reader((info.stdout or "").splitlines()):
            if lge(row, 2) and cfeq(row[0], name.casefold()) and row[1].isdigit(): found.add(vi(row, 1))
    return found
def skyrim_pids(*, runner=None, windows=None):
    return _tasklist_pids(("SkyrimSE.exe",), runner=runner, windows=windows)
def skyrim_process_details(pids, *, runner=None, windows=None):
    wanted = sorted({int(p) for p in pids if is_int(p) and p > 0})
    if not ((is_nt()) if windows is None else windows) or not wanted: return []
    if (rows := _ps_json("Get-CimInstance Win32_Process | Where-Object {@(" + ",".join(map(str, wanted)) + ") -contains $_.ProcessId} | Select-Object ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine | ConvertTo-Json -Compress", runner=runner, timeout=20)) is None: return [{"ProcessId": p, "detail": "UNAVAILABLE"} for p in wanted]
    found = {r.get("ProcessId"): r for r in ([rows] if is_dict(rows) else rows) if is_dict(r)}
    return [found.get(p, {"ProcessId": p, "detail": "ALREADY_EXITED"}) for p in wanted]
def helper_processes_alive(names=("FasterNGIO.exe",), *, runner=None, windows=None):
    return _tasklist_pids(names, runner=runner, windows=windows)
def await_helpers_exit(names=("FasterNGIO.exe",), *, timeout_s=20.0, runner=None, windows=None, clock=None, sleep=None):
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    deadline = clock() + timeout_s
    while (alive := helper_processes_alive(names, runner=runner, windows=windows)):
        ban(clock() >= deadline, "offline helper still running before the verify launch: " + jc(map(str, sorted(alive))))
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
    if not ((is_nt()) if windows is None else windows): return []
    live = runner is None and windows is None
    pids = sorted((skyrim_pids() if live else skyrim_pids(runner=runner, windows=True)) - set(started_after))
    run = runner or subprocess.run
    out = []
    for pid in pids:
        if pid <= 0: continue
        ok = terminate_tree(pid, runner=run, text=True, timeout=20).returncode == 0
        if live and (not ok or pid in skyrim_pids()): ok = _win_terminate_pid(pid) or pid not in skyrim_pids()
        if ok: out.append(pid)
    return out
def _skyrim_dialog_match():
    if not_nt(): return _QT165
    pids = set(skyrim_pids())
    found = []
    def visit(u, hwnd):
        pid = DWORD()
        u.GetWindowThreadProcessId(hwnd, _byr(pid))
        if not found and pid.value in pids and u.IsWindowVisible(hwnd):
            buf = _cub(260)
            cls = _cub(64)
            u.GetWindowTextW(hwnd, buf, 260)
            u.GetClassNameW(hwnd, cls, 64)
            if (low := buf.value.lower()).endswith(".dll") or low.startswith("skse plugin loader") or cls.value == "#32770": ap(found, hwnd,
                    buf.value or "(untitled dialog)")
    _enum_windows(visit)
    return found[0] if found else _QT165
def skyrim_dll_dialog():
    return _skyrim_dialog_match()[1]
def dialog_text_from_children(children):
    return jn((j1(str(t).split()) for c, t in children if cf(c) in _QT3 and strip_s(t)))
def skyrim_dll_dialog_text():
    if not_nt(): return ""
    u = __import__("modops_win32").dll("user32")
    try:
        if not (hwnd := _skyrim_dialog_match()[0]): return ""
        out = []
        @ctypes.WINFUNCTYPE(BOOL, HWND, W.LPARAM)
        def visit_child(child, _):
            cls = _cub(64)
            buf = _cub(4096)
            res = ctypes.c_size_t()
            u.GetClassNameW(child, cls, 64)
            u.SendMessageTimeoutW(child, 0x000D, 4096, buf, 0x2, 500, _byr(res))
            ap(out, cls.value, buf.value)
            return True
        u.EnumChildWindows(hwnd, visit_child, 0)
        return dialog_text_from_children(out)
    except OSError: return ""
def _dialog_dlls(ctx, title, body=""):
    log = ini_p(ctx, 'SKSE/skse64.log') if ga(ctx, "ini") else None
    text = rtext(log) if log and isf(log) else ""
    if title.lower().startswith("skse plugin loader"):
        return suniq(_QR166.findall(text))
    if (body_dlls := uniq(re.findall(r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+\.dll)\b", body or "", _RI))): return body_dlls
    if new(title.lower(), ".dll") and text:
        want = _QR167.sub("", title.casefold())
        loaded = _QR168.findall(text)
        if want and (hits := [d for d in dict.fromkeys(loaded) if _QR167.sub("", stcf(d)) == want]):
            return hits
    return [title]
def _process_cpu_seconds(pid):
    if not_nt(): return
    try:
        if not (handle := (k32 := _windows_process_api()).OpenProcess(0x1000, False, int(pid))): return
        try: return sum(_process_times(k32, handle)[2:]) / 1e7
        finally: k32.CloseHandle(handle)
    except Exception: return
def _unsafe_fg(i, pid, exes=FOCUS_UNSAFE_EXES):
    if not (i and i.get("hwnd") and i.get("exe") and i.get("class")) or geq(i, "pid", pid) or veq(i, "class", "#32770"): return True
    e = cfk(i, "exe")
    return e in exes and not (e == "shellexperiencehost.exe" and veq(i, "class", "Windows.UI.Core.CoreWindow")
                              and cfin(gstr(i, "title"), _QT2))
def _window_pid(hwnd):
    if not_nt() or not hwnd: return
    owner = DWORD()
    return int(owner.value) if _apis(_u32(), "GetWindowThreadProcessId:D H P")[0](hwnd, _byr(owner)) and owner.value else None
def _foreground_hwnd():
    return (_apis(_u32(), "GetForegroundWindow:H")[0]() or None) if is_nt() else None
def _skyrim_hwnd(pid):
    if not_nt() or nint(pid) or pid <= 0: return
    found = []
    def visit(u, hwnd):
        if _window_pid(hwnd) != pid: return
        if _apis(u, "IsWindowVisible:B H")[0](hwnd):
            cls = _cub(64)
            rect = W.RECT()
            if (_apis(u, "GetClassNameW:I H W I")[0](hwnd, cls, len(cls)) and cls.value != "#32770"
                    and wapi(u, "GetWindowRect", BOOL, HWND, _cptr(W.RECT))(hwnd, _byr(rect))
                    and (area := (rect.right - rect.left) * (rect.bottom - rect.top)) > 0):
                ap(found, area, int(hwnd))
    _enum_windows(visit)
    return max(found)[1] if found else None
def _foreground_window_info():
    result = mkd('hwnd pid exe class title', hwnd := _foreground_hwnd(), None, None, None, None)
    if not_nt() or not hwnd: return result
    result["pid"] = _window_pid(hwnd)
    with _sup(OSError, ValueError, AttributeError, TypeError):
        u = _u32()
        result.update({"class": _hwnd_text(u, hwnd, "GetClassNameW", 128) or None, "title": _hwnd_text(u, hwnd, "GetWindowTextW", 260) or None})
        if result["pid"] and (h := (k32 := _windows_process_api()).OpenProcess(0x1000, False, result["pid"])):
            try: result["exe"] = ncf(_process_image_path(k32, h))
            finally: k32.CloseHandle(h)
    return result
def _process_table(): return {pid: (ppid, cf(exe)) for pid, (ppid, exe) in _toolhelp_processes().items()}
def process_ancestry(pid, *, table=None, depth=3, limit=12):
    live = table is None
    table = _process_table() if table is None else table
    info = mkd('pid ppid exe parent_exe children', pid, None, None, None, [])
    if nint(pid) or pid not in table: return info
    ppid, exe = table[pid]
    upd_k(info, 'ppid exe parent_exe', ppid, exe, (gor(table, ppid, _QT165))[1])
    frontier = [(pid, 0)]
    seen = {pid}
    while frontier and llt(info["children"], limit):
        parent, level = frontier.pop(0)
        if level >= depth: continue
        for child, (cparent, cexe) in sitems(table):
            if cparent == parent and child not in seen:
                seen.add(child)
                if llt(info["children"], limit): vapp(info, "children", {"pid": child, "ppid": cparent, "exe": cexe})
                ap(frontier, child, level + 1)
    if live:
        lines = _process_cmdlines([pid] + plk(info["children"], "pid"))
        info["cmdline"] = lines.get(pid)
        for child in info["children"]: child["cmdline"] = lines.get(child["pid"])
    return info
def _process_cmdlines(pids, timeout=6.0): return ps_cmdlines(pids, timeout=timeout, limit=500)
_LAST_INPUT_INFO = _st("LASTINPUTINFO", "cbSize:U,dwTime:D")
def _last_input_tick():
    if not_nt(): return
    info = _LAST_INPUT_INFO(_csz(_LAST_INPUT_INFO), 0)
    return int(info.dwTime) if _apis(_u32(), "GetLastInputInfo:B V")[0](_byr(info)) else None
def _tick_ms(): return int(_apis(_k32(), "GetTickCount:U")[0]()) if is_nt() else None
@_ctxmgr
def display_awake(*, kernel32=None):
    if not_nt() and kernel32 is None:
        yield False
        return
    fn = _try(lambda: _apis((kernel32 if kernel32 is not None else _k32()), "SetThreadExecutionState:U U")[0],
              None, (OSError, AttributeError, TypeError, ValueError))
    prev = _try(lambda: fn(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED), 0, (OSError, AttributeError, TypeError, ValueError)) if fn is not None else 0
    try: yield bool(prev)
    finally:
        if prev and fn is not None: _try(lambda: fn(prev | ES_CONTINUOUS), 0, (OSError, AttributeError, TypeError, ValueError))
def desktop_isolation_status(*, user32=None, kernel32=None):
    if not_nt() and user32 is None and kernel32 is None: return {"thread_desktop": None, "input_desktop": None, "isolated": None}
    td, inp, inp_h = _QT169
    with _sup(OSError, AttributeError, TypeError, ValueError):
        (tid_fn,) = _apis((kernel32 if kernel32 is not None else _k32()), "GetCurrentThreadId:D")
        td_fn, open_in, close_d, query = _apis(
            (user32 if user32 is not None else _u32()),
            "GetThreadDesktop:H D,OpenInputDesktop:H D B D,CloseDesktop:B H,GetUserObjectInformationW:B H I V D P",
        )
        def _name(handle):
            if not handle: return
            buf = _cub(128)
            needed = DWORD()
            return buf.value.strip("\x00") if query(handle, 2, buf, _csz(buf), _byr(needed)) else None
        td = _name(td_fn(tid_fn()))
        inp_h = open_in(0, False, 0x0001)
        try: inp = _name(inp_h)
        finally:
            if inp_h: _try(lambda: close_d(inp_h), False, (OSError, AttributeError, TypeError, ValueError))
    return {"thread_desktop": td, "input_desktop": inp, "isolated": (cfne(td, inp.casefold())) if (td and inp) else None}
def _foreground_skyrim(pid, *, trace=None, user32=None, allow_alt=False):
    if trace is not None: trace["activation_input"] = "none"
    if not_nt() and user32 is None: return _QT170
    try:
        if not (hwnd := _skyrim_hwnd(pid)) or _window_pid(hwnd) != pid: return _QT171
        fg_before = _foreground_hwnd()
        tick_before = _last_input_tick()
        u = (user32 if user32 is not None else _u32())
        def is_mine(h): return h == hwnd and _window_pid(hwnd) == pid
        _apis(u, "ShowWindow:B H I,SetForegroundWindow:B H,keybd_event:N Y Y D Z")
        if (managed := _try(lambda: require_desktop_lease("focus_activate") is not None, "LOST", DesktopLeaseError)) == "LOST": return _QT172
        if not is_mine(_skyrim_hwnd(pid)): return _QT173
        if managed and (_foreground_hwnd() != fg_before or _last_input_tick() != tick_before): return _QT174
        u.ShowWindow(hwnd, 9)
        u.SetForegroundWindow(hwnd)
        if is_mine(_foreground_hwnd()): return _QT175
        if switch := ga(u, "SwitchToThisWindow"):
            _try(lambda: switch(hwnd, True), None, (OSError, ValueError, TypeError, AttributeError))
            if is_mine(_foreground_hwnd()): return _QT175
        if not allow_alt: return _QT176
        if not _try(lambda: (require_desktop_lease("focus_alt_fallback"), True)[1], False, DesktopLeaseError): return _QT172
        if is_mine(_foreground_hwnd()): return _QT175
        if not fg_before or fg_before == hwnd or _foreground_hwnd() not in (None, 0,
                fg_before) or tick_before is None or _last_input_tick() != tick_before or not is_mine(_skyrim_hwnd(pid)): return _QT1026
        if trace is not None: trace["activation_input"] = "alt_tap"
        for fl in _QT178: u.keybd_event(0x12, 0, fl, 0)
        u.SetForegroundWindow(hwnd)
        return _QT175 if is_mine(_foreground_hwnd()) else _QT179
    except _E_OVTA as exc: return False, f"foreground activation failed: {exc}"
class FocusRecovery:
    RETURN_SECONDS, SETTLE_SECONDS, MAX_VERIFY_INCIDENTS = _QT180
    def __init__(self, pid, *, main_hwnd=None, foreground=None, last_input=None, tick_ms=None, activate=None, alive=None, clock=None, sleep=None):
        self.pid = int(pid)
        self.events = []
        self.disabled = False
        self._recovered_at = None
        self._main = main_hwnd or _skyrim_hwnd
        self._front = foreground or _foreground_window_info
        self._input = last_input or _last_input_tick
        self._tick = tick_ms or _tick_ms
        self._activate = activate or _foreground_skyrim
        self._alive = alive or (lambda p: p in skyrim_pids())
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
    def is_front(self): return bool((target := self._main(self.pid)) and geq(front := self._front(), "hwnd", target) and geq(front, "pid", self.pid))
    def _record(self, event):
        self.events.append(event)
        del self.events[:-50]
        return event
    def wait(self, *, check=None, limit_s=RETURN_SECONDS, stamp=None, phase="walk", owner_input_at_loss=False, injected_tick=None):
        clock = self._clock
        sleep = self._sleep
        now = clock()
        mark = stamp or clock
        target = self._main(self.pid)
        foreign = self._front()
        tick0 = self._input()
        uptime = self._tick()
        _c0 = foreign.get
        event = mkd('lost_t back_t phase thief_pid thief_exe thief_hwnd owner_input action reason activation_input', mark(), None, phase, _c0("pid"),
                _c0("exe"), _c0("hwnd"), False, "refused", None, "none")
        _b0 = event.update
        if is_int(_c0("pid")): event["thief_owner"] = _try(lambda: process_ancestry(foreign["pid"]), exc=Exception,
                on_err=lambda e: {"error": ename(e)})
        failure = None
        if self.is_front():
            _b0(back_t=mark(), action="natural", reason="already_returned")
            return {"back": True, "failure": None, "event": self._record(event)}
        age = ((uptime - tick0) & 0xffffffff if uptime is not None and tick0 is not None else None)
        owner = bool(owner_input_at_loss or age is None or (age <= 2000 and tick0 != injected_tick))
        unsafe = not target or ng(foreign, "pid") or _unsafe_fg(foreign, self.pid)
        if (rapidly_lost := self._recovered_at is not None and 0 <= now - self._recovered_at < 2.0): self.disabled = True
        over_limit = lge(self.events, self.MAX_VERIFY_INCIDENTS)
        can_fix = not (unsafe or owner or self.disabled or over_limit)
        reason = "rapid_reloss" if rapidly_lost else "focus_recovery_disabled" if self.disabled else "owner_input" if owner else "unsafe_foreground" if unsafe else "verify_incident_limit" if over_limit else None
        attempted = False
        deadline = now + max(0.0, limit_s)
        while clock() < deadline:
            if check and (failure := check()):
                reason = "health_failure"
                break
            if not self._alive(self.pid):
                reason = "game_exited"
                failure = failure or "PROCESS_EXIT"
                break
            if self.is_front():
                _b0(back_t=mark(), action="natural", reason=None)
                break
            if can_fix and not attempted and ((last := self._input()) is None
                    or (tick0 is not None and last != tick0 and last != injected_tick)): owner, can_fix, reason = _QT1027
            if can_fix and not attempted and clock() - now >= self.SETTLE_SECONDS:
                attempted = True
                if gne(self._front(), "hwnd", _c0("hwnd")) or self._main(self.pid) != target or self._input() not in (tick0,
                        injected_tick): reason, can_fix = _QT1028
                else:
                    trace = {"activation_input": "none"}
                    try:
                        if self._activate is _foreground_skyrim: accepted, error = self._activate(self.pid, trace=trace, allow_alt=True)
                        else:
                            accepted, error, *rest = self._activate(self.pid)
                            if rest: trace["activation_input"] = rest[0]
                    except Exception as exc: accepted, error = False, ename(exc)
                    event["activation_input"] = trace["activation_input"]
                    if (after_tick := self._input()) is not None: injected_tick = after_tick
                    if accepted and self.is_front():
                        self._recovered_at = clock()
                        _b0(back_t=mark(), action="recaptured", reason=None)
                        break
                    if error == "desktop_lease_lost":
                        event["reason"] = error
                        self._record(event)
                        raise DesktopLeaseError("Desktop lease lost during focus recovery")
                    reason = error or "activation_refused"
                    can_fix = False
            sleep(min(0.25, max(0, deadline - clock())))
        event["owner_input"] = owner
        if vno(event, "back_t") and self.is_front() and not failure: _b0(back_t=mark(), action="natural", reason=None)
        elif vno(event, "back_t"): event["reason"] = reason or "foreground_timeout"
        return {"back": vok(event, "back_t"), "failure": failure, "event": self._record(event)}
def _write_minidump(ctx, pid, *, expected_start=None, authorize=None):
    if not_nt(): return {"error": "minidump requires Windows"}
    try:
        import msvcrt
        k32 = _k32()
        dbg = wdll("dbghelp")
        vp = _cvp
        open_p = wapi(k32, "OpenProcess", HANDLE, DWORD, BOOL, DWORD)
        close_h = wapi(k32, "CloseHandle", BOOL, HANDLE)
        dump_fn = wapi(dbg, "MiniDumpWriteDump", BOOL, HANDLE, DWORD, HANDLE, DWORD, vp, vp, vp)
        if not (handle := open_p(0x0410, False, pid)): raise win_err()
        try:
            if expected_start is not None:
                if _process_start_time(_windows_process_api(), handle) != expected_start: raise SkyrimOwnershipError("Minidump process identity changed")
                authorize()
            mkdirs(folder := bk_p(ctx, "dumps"))
            path = folder / 'skyrim-{}-{}-{}.dmp'.format(pid, time.time_ns(), os.urandom(3).hex())
            with path.open("xb") as output:
                if not dump_fn(handle, pid, HANDLE(msvcrt.get_osfhandle(output.fileno())), 0x1000, None, None, None): raise win_err()
            return {"path": str(path), "size": fsz(path)}
        finally: close_h(handle)
    except (DesktopLeaseError, SkyrimOwnershipError): raise
    except Exception as exc: return {"error": f"minidump failed: {exc}"}
def _thread_dump_files(ctx, pattern="threaddump-*.log"):
    roots = ([vp(_env, "MODOPS_CRASH_DIR")] if env("MODOPS_CRASH_DIR") else []) + [ini_p(ctx, "SKSE"), m2(ctx, 'overwrite/SKSE')]
    return {p for root in roots if isd(root) for p in root.glob(pattern) if isf(p)}
def _recent_skse_logs(skse_dir, since):
    recent = []
    try:
        for path in skse_dir.rglob("*.log"):
            try:
                if (st := path.stat()) and isf(path) and st.st_mtime >= since: ap(recent, st.st_mtime, path, st.st_size)
            except OSError: continue
        result = []
        for mtime, path, size in sk(recent, ig(0), rev=True)[:12]:
            last = _try(lambda: next((l.strip() for l in reversed(rlines(path)) if l.strip()), ''), '', OSError)
            ap_d(result, 'name last_write size last_line', path.name, _dt_cls.fromtimestamp(mtime, _tz_cls.utc).isoformat(), size, last[:200])
        return result
    except OSError: return []
def _dispatch8(text):  # (closed, last kDataLoaded handle): SKSE64 stack automaton, factored slots
    lines = text.splitlines()
    if "init complete" in lines: lines = lines[lines.index("init complete") + 1:]  # kDataLoaded never runs inside SKSE64_Initialize
    elif lines and lines[0].startswith("SKSE64 runtime:"): return _QT183
    E, ops, rem_e, rst, live, lvt, nt, bq = frozenset(), [], 0, False, {}, {}, None, None
    def bp(q, x): return (x, q[1] + 1, q[2], q[3] + 1) if q and veq(q, 0, x) else (x, 1, q, (q[3] if q else 0) + 1)
    def bo(q): return (q[0], q[1] - 1, q[2], q[3] - 1) if q and vgt(q, 1, 1) else (q[2] if q else None)
    for ln in reversed(lines):
        kind, t, arg = _QT184
        _c0 = ln.startswith
        if _c0(_SKSE_RESET): kind, rem_e, rst, live, lvt, bq = 0, 0, True, {}, {}, None
        elif _c0("dispatch message (") and (m := _SKSE_M.match(ln)): kind, t, bq = 1, m[1], bo(bq) if nt in ("*", m[1]) else bq
        elif _c0("sending message type ") and (m := _SKSE_S.match(ln)):
            _c1 = m[1]
            kind = 2
            t = _c1
            arg = (m[2], (_c1, m[2]) in live, live, lvt)
            bq = bq if bq and veq(bq, 0, _c1) else bp(bo(bq) if bq and vno(bq, 0) else bq, _c1)
        elif _c0("dispatched message."): kind, bq = 3, bp(bq, None)
        ap(ops, kind, t, arg, rem_e, bq, rst)  # bq: RLE (type, count, parent, total) of frames still needed below
        if kind == 2: live.setdefault((t, arg[0]), rem_e), lvt.setdefault(t, rem_e)
        rem_e = rem_e + (kind == 3)
        nt = nt if kind == 4 else "*" if kind == 3 else t if kind == 2 else None
    # Slots: P (t, top8) pending; T (handles, seen) kDataLoaded; B (tag, has8, se8) buried; G (t, alts) runs (lo, hi, live, seen)
    norm_memo = {}
    fs_ord = {}
    sm_c = {}
    c0_c = {}
    def _fso(fs):
        if (s := fs_ord.get(fs)) is None: s = fs_ord[fs] = tuple(sorted(fs))
        return s
    def _sub_masks(ts, se):
        if (res := sm_c.get(k := (ts, se))) is None:
            subs = [E]
            for h in _fso(ts): subs.extend([s | {h} for s in subs])
            res = sm_c[k] = tuple((s, False) for s in subs) + (tuple((s, True) for s in subs) if se else ())
        return res
    def norm(it):
        if lle(it := tuple(dict.fromkeys(it)), 1): return it
        if (hit := norm_memo.get(it)) is not None: return hit
        dead, by_p, kd, b1, kd2 = [], {}, {}, {}, []
        for a in it:
            if a and not sub2(a, -1, 2) and not sub2(a, -1, 3): push(by_p, a[:-1], a[-1][:2])
            else: dead.append(a)
        for p, ivs in by_p.items():
            (lo, hi), *ivs = sorted(ivs)
            for a, b in ivs:
                if a > hi + 1: lo, hi, _ = a, b, dead.append(p + ((lo, hi, E, False),))
                else: hi = max(hi, b)
            dead.append(p + ((lo, hi, E, False),))
        for a in sk(dict.fromkeys(dead), lambda a: (len(a), sum_p(a, 3), sum(vl(x, 2) for x in a), sum(x[0] - x[1] for x in a))):
            if (la := len(a)) == 1 and lle(sub2(a, 0, 2), 4):
                lo0, hi0, ts0, se0 = a[0]
                if any(blo <= lo0 and hi0 <= bhi for mk in _sub_masks(ts0, se0) for blo, bhi in b1.get(mk, ())): continue
                push(b1, (ts0, se0), (lo0, hi0))
                push(kd, 1, a)
                continue
            if la == 2:
                (lo0, hi0, ts0, se0), (lo1, hi1, ts1, se1) = a
                if any(vle(b0, 0, lo0) and hi0 <= b0[1] and vle(b1x, 0, lo1) and hi1 <= b1x[1]
                       and vle(b0, 3, se0) and vle(b1x, 3, se1) and vle(b0, 2, ts0) and vle(b1x, 2, ts1) for b0, b1x in kd2): continue
                kd2.append(a)
                continue
            if nany((all(vle(y, 2, x[2]) and vle(y, 3, x[3]) and vle(y, 0, x[0]) and vle(x, 1, y[1])
                         for x, y in zip(a, b)) for b in kd.get(la, ()))):
                push(kd, la, a)
                if la == 1: push(b1, (sub2(a, 0, 2), sub2(a, 0, 3)), (sub2(a, 0, 0), sub2(a, 0, 1)))
        if kd2: kd[2] = kd2
        one = gl(kd, 0) + [a for a in gl(kd, 1) if lle(sub2(a, 0, 2), 1)]
        if lgt(mul := [a for k, v in kd.items() for a in v if k > 1 or (k and lgt(sub2(a, 0, 2), 1))], 512):
            mul = (ms := sk(mul, lambda a: (sum_p(a, 3), sum(vl(x, 2) for x in a), sum_p(a, 0),
                tuple((x[0], x[1], _fso(x[2]), x[3]) for x in a))))[:384] + ms[-128:]
        res = tuple(sk(one + mul, lambda a: (len(a), tuple((x[0], x[1], vl(x, 2), _fso(x[2]), x[3]) for x in a))))
        if llt(norm_memo, 65536): norm_memo[it] = res
        return res
    amf = lambda a, lo, hi, ts, se: a[:-1] + ((sub2(a, -1, 0) + lo, sub2(a, -1, 1) + hi, E, False),) if not ts and not se and a and not sub2(a, -1,
            2) and not sub2(a, -1, 3) else a + ((lo, hi, ts, se),)
    lc = {}
    hc = {}
    dlo_c = {}
    dhi_c = {}
    def slo(s): return 1 if vne(s, 0, "G") else (lc[s] if s in lc else lc.setdefault(s, 0 if () in s[2] else min(sum_p(a, 0) for a in s[2])))
    def shi(s): return 1 if vne(s, 0, "G") else (hc[s] if s in hc else hc.setdefault(s, max(sum_p(a, 1) for a in s[2])))
    def dlo(sh): return dlo_c[sh] if sh in dlo_c else dlo_c.setdefault(sh, sum(map(slo, sh)))
    def dhi(sh): return dhi_c[sh] if sh in dhi_c else dhi_c.setdefault(sh, sum(map(shi, sh)))
    def has8(sh): return any(veq(s, 0, "T") or (vin(s, 0, "PB") and s[2]) for s in sh)
    def se8(sh): return any((veq(s, 0, "T") and s[2]) or (veq(s, 0, "B") and s[3]) for s in sh)
    def okq(sh, q):
        if not (rc := q and q[1]) or not sh or (sub2(sh, 0, 0) != "B" and ((llt(sh, q[3]) and dhi(sh) < q[3]) or (vno(q, 0) and nv(q,
                2)))): return not q or (bool(sh) and (sub2(sh, 0, 0) == "B" or lge(sh, q[3]) or dhi(sh) >= q[3]))
        for s in reversed(sh[1:] if sub2(sh, 0, 0) == "B" else sh):
            st = "8" if veq(s, 0, "T") else s[1]
            rem = shi(s)
            while rem and (vno(q, 0) or st in (q[0], ".")):
                if not (rc := rc - (tk := min(rem, rc))) and not (q := q[2]): return True
                rem = rem - tk
                rc = rc or q[1]
        return sub2(sh, 0, 0) == "B"
    def pushg(sh, t, al):
        if not al or al == _QT1029: return sh
        if sh and sub2(sh, -1, 0) == "G" and sub2(sh, -1,
                1) == t and ((len(p := sub2(sh, -1, 2)) == 1 == len(al) and p[0] and al[0] and not sub2(p[0], -1, 2) and not sub2(p[0], -1,
                        3) and not sub2(al[0], 0, 2) and not sub2(al[0], 0, 3)) or max(map(len, p)) + max(map(len, al)) <= 2):
            return sh[:-1] + (("G", t, norm(b if not a else a if not b else amf(a, *b[0]) + b[1:] for a in p for b in al)),)
        return sh + (("G", t, al),)
    def rebuild(sh, lt, lv, r_e, full):  # drop handles and types not sent again below their frame
        if not full and lgt(sh, 8):
            if (tsh := rebuild(sh[-8:], lt, lv, r_e, True)) == sh[-8:]: return sh
            out = sh[:-8]
            for s in tsh: out = pushg(out, s[1], s[2]) if veq(s, 0, "G") else out + (s,)
            return out
        out = ()
        ab = dlo(sh)
        for s in sh:
            mx = r_e - (ab := ab - slo(s))
            if veq(s, 0, "T"): out += (("T", frozenset(h for h in s[1] if lv.get(("8", h), mx + 1) <= mx), s[2]),)
            elif veq(s, 0, "G"):
                na = []
                _c0 = s[1]
                dt = _c0 not in _QT1 and lt.get(_c0, mx + 1) > mx
                _c1 = s[2]
                for a in _c1:
                    if a and dt: a = ((sum_p(a, 0), sum_p(a, 1), E, False),)
                    elif a:
                        a, cur = (), a
                        for lo, hi, ts, se in cur: a = amf(a, lo, hi, nh := frozenset(h for h in ts if lv.get((_c0, h), mx + 1) <= mx), se)
                    na.append(a)
                out = pushg(out, "." if dt else _c0, _c1 if (tna := tuple(na)) == _c1 else norm(tna))
            else: out += (s,)
        return out
    def capsh(sh, cap):  # keep the top cap frames, fold the rest into one buried slot
        if cap is None or dlo(sh) <= cap: return sh
        rem = cap
        ksh = ()
        idx = len(sh)
        while idx > 0 and rem > 0:
            if (sl := slo(s := sh[(idx := idx - 1)])) <= rem: ksh, rem = (s,) + ksh, rem - sl
            elif veq(s, 0, "G") and vl(s, 2) == 1 == len(sub2(s, 2, 0)) and not sub2(sub2(s, 2, 0), 0, 2) and not sub2(sub2(s, 2, 0), 0, 3):
                ksh, (lo, hi) = (("G", s[1], (((rem, rem, E, False),),)),) + ksh, sub2(s[2], 0, 0)[:2]
                sh = sh[:idx] + (("G", s[1], (((lo - rem, hi - rem, E, False),),)),) + ksh
                idx += 1
                rem = 0
            else: ksh, rem = (s,) + ksh, 0
        if idx == 0: return sh
        s0 = (dsh := sh[:idx])[0]
        return (("B", "*8" if (veq(s0, 0, "B") and veq(s0, 1, "*8")) or (veq(s0, 0, "G") and veq(s0, 1, "8") and () not in s0[2]) else "*",
                has8(dsh[:1]), se8(dsh[:1])),) + ksh
    def clamp(sh, r_e):  # drop stacks deeper than a later reset can close
        if r_e is None or not sh or dhi(sh) <= r_e: return sh
        if (tl := dlo(sh)) > r_e: return
        out = ()
        for s in sh:
            if vne(s, 0, "G") and (out := out + (s,)): continue
            mx = r_e - tl + slo(s)
            na = []
            for a in s[2]:
                if sum_p(a, 0) > mx: continue
                ex = sum_p(a, 1) - mx
                ca = list(a)
                for k in range(len(ca) - 1, -1, -1):
                    if ex > 0 and (cut := min(ex, sub2(ca, k, 1) - sub2(ca, k, 0))): ca[k], ex = (sub2(ca, k, 0), sub2(ca, k, 1) - cut) + ca[k][2:], ex - cut
                na.append(tuple(ca))
            if not na: return
            if na != [()]: out += (("G", s[1], norm(na)),)
        return out
    def put(sh, meta):  # merge stacks differing only in the top G slot; defer norm() until step end
        if (slot := bk.get(meta)) is None: slot = bk[meta] = ({}, {}, {})
        S, X, G = slot
        if sh in S: return
        if (sh and sub2(sh, -1, 0) == "G"):
            if (gk := ((sh[:-1], sub2(sh, -1, 1)))) in G:
                vext(G, gk, sub2(sh, -1, 2))
                return
            alts = list(sub2(sh, -1, 2))
            if sh[:-1] in S:
                del S[sh[:-1]]
                alts.append(())
            G[gk] = alts
            X[("p", sh[:-1])] = gk
            return
        if (gk := X.get(("p", sh))) is not None:
            vapp(G, gk, ())
            return
        o = None
        if (sh and sub2(sh, 0, 0) == "T" and (o := X.get(("T", sh[1:]))) in S
                and ((le := sub2(o, 0, 1) <= sub2(sh, 0, 1) and sub2(o, 0, 2) <= sub2(sh, 0, 2)) or (sub2(sh, 0, 1) <= sub2(o, 0, 1) and sub2(sh, 0,
                        2) <= sub2(o, 0, 2)))):
            sh = o if le else sh
        else: o = None
        S[sh] = S.pop(o, None)
        if sh and sub2(sh, 0, 0) == "T": X[("T", sh[1:])] = sh
    def emit(sh, d8, l8, wt, std, dp): put(sh,
            (d8, bur.setdefault((sh, d8, wt, std, dp), l8) if sh and veq(sh[0], 0, "B") and sub2(sh, 0, 2) else l8, wt, std, dp))
    states = {_QT0: None}
    for step, (kind, t, arg, r_e, bq, has_rst) in enumerate(reversed(ops)):
        if kind == 0:
            cand = [(d8, l8, wt, 4 if std > 2 else std, dp) for (sh, d8, l8, wt, std, dp) in states if dlo(sh) == 0 or (sub2(sh, -1,
                    0) == "P" and not sub2(sh, -1, 2) and dlo(sh[:-1]) == 0)]
            nx = {}
            for want in _QT1030:
                if (sub := [c for c in cand if c[0] is want]) and (best := max((s > 0, not p, w < 2, s > 2, -w) for (_, _, w, s, p) in sub)):
                    nx.update({((), d8, l8, w if (d8 and (not l8 or not s)) else 0, s, False): None for (d8, l8, w, s, p) in sub if (s > 0, not p, w < 2, s > 2, -w) == best})
            states = nx or {_QT0: None}
            continue
        if kind == 4 and nany((sh and sub2(sh, -1, 0) == "P" for (sh, *_) in states)): continue
        (cap, R), bk, bur, okc, rbc, clc = ((None, r_e) if has_rst else (max(r_e + 2, 8), None)), {}, {}, {}, {}, {}
        def _okq(s): return okc[s] if s in okc else okc.setdefault(s, okq(s, bq))
        def _clm(s): return s if R is None else (clc[s] if s in clc else clc.setdefault(s, clamp(s, R)))
        for (sh, d8, l8, wt, std, dp) in states:
            for sh2, er in [(sh, False)] + ([(sh[:-1], sub2(sh, -1, 1))] if sh and sub2(sh, -1, 0) == "P" and not sub2(sh, -1, 2) else []):
                if not _okq(sh2) or (kind in _QT185 and (sh2 := _clm(sh2)) is None): continue
                std2 = std if er is False else 3 if std == 4 else 1 if std == 2 and er == "8" else std
                if kind == 1 and not (sh2 and sub2(sh2, -1, 0) == "P"):
                    if sh2 and dlo(sh2) == 0 and ((t == "8" and not d8) or wt == 1):
                        put((("P", t, t == "8" and not d8),), (d8, l8, 2 if t == "8" and not d8 and not std2 else 0 if wt == 1 else wt, std2, dp))
                        for j, sj in enumerate(sh2):
                            if ne := tuple(filter(None, sj[2])): emit(capsh((("G", sj[1], ne),) + sh2[j + 1:] + (("P", t, False),), cap), d8, l8, wt, std2, dp)
                    else:
                        top8 = (z := dlo(sh2) == 0) and t == "8" and not d8
                        emit(capsh(sh2 + (("P", t, top8),), cap), d8, l8, 2 if top8 and not std2 else 0 if z and wt == 1 else wt, std2, dp)
                elif kind == 2 and sh2:
                    h, hl, lv, lt = arg
                    if sub2(sh2, -1, 0) == "P":
                        if sub2(sh2, -1, 1) != t: continue
                        ns = frozenset({h}) if hl else E
                        p_sh = sh2[:-1]
                        fl = llt(sh2, 16) or (step & 15) == 0
                        bsh = rbc[rk] if (rk := (p_sh, fl)) in rbc else rbc.setdefault(rk, rebuild(p_sh, lt, lv, r_e - 1, fl))
                        std3 = ((2 if std2 > 1 and not se8(bsh[:1]) else 1) if std2 and (d8 or has8(bsh[:1])) else 0) if t == "8" else std2
                        f1 = (((1, 1, ns, False),),)
                        nl = l8
                        if sub2(sh2, -1, 2): outs, std3, nl = [bsh + (("T", ns, False),)], std2, h
                        elif bsh and sub2(bsh, -1, 0) == "G" and sub2(bsh, -1, 1) == t:
                            fit = [amf(a, 1, 1, ns, False) if a else f1[0] for a in sub2(bsh, -1, 2) if llt(a, 2) or (nv(a[-1], 2) and nv(a[-1], 3) and not ns)]
                            over = tuple(a for a in sub2(bsh, -1, 2) if lge(a, 2) and (sub2(a, -1, 2) or sub2(a, -1, 3) or ns))
                            outs = (
                                ([bsh[:-1] + (("G", t, tuple(fit) if R is None else norm(fit)),)] if fit else [])
                                + ([bsh[:-1] + (("G", t, over), ("G", t, f1))] if over else [])
                            )
                        else: outs = [bsh + (("G", t, f1),)]
                        for sh3 in filter(lambda x: x is not None, (clamp(x, R) for x in outs)): emit(sh3, d8, nl, wt, std3, dp)
                        continue
                    for idx in range(len(sh2) - 1, -1, -1):
                        if veq(sj := sh2[idx], 0, "T") and t == "8":
                            rdup = h in (ts := sj[1]) and (er == "8" or sj[2])
                            if (sh3 := clamp(sh2[:idx] + (("T", ts | {h} if hl else ts, sj[2] or er == "8"),), R)) is not None:
                                emit(sh3, d8, h, max(wt, 2 if rdup else 0), 1 if std2 == 2 and h in ts else std2, dp or rdup)
                        elif veq(sj, 0, "G") and veq(sj, 1, t):
                            grp = {}
                            h8 = has8((pre := sh2[:idx])[:1])
                            s8 = se8(pre[:1])
                            dt8 = t == "8" and bool(pre and veq(pre[0], 0,
                                    "T") and dlo(pre[1:]) == 0)
                            for a in filter(None, sj[2]):
                                lo, hi, ts, se = a[-1]
                                rdup = h in ts and (er == t or se)
                                ns = ts | {h} if hl else ts
                                dp2 = dp or (h in ts and (er == t or se))
                                nse = se or er == t
                                std3 = ((2 if std2 > 1 and er != "8" and h not in ts and not s8 else 1) if std2 and (d8 or h8) else 0) if t == "8" else std2
                                if t == "8" and er == "8" and h8 and not rdup and dt8 and leq(a,
                                        1) and lo == 1 < hi:  # one frame vs more above top8 differ in wt
                                    push(grp, (dp2, max(wt, 1), std3, True), ((1, 1, ns, nse),))
                                    push(grp, (dp2, 2, std3, False), amf(amf((), 1, hi - 1, ts, se), 1, 1, ns, nse))
                                    continue
                                g = grp.setdefault((dp2, max(wt, 2 if rdup else (1 if t == "8" and dt8 and leq(a,
                                        1) and lo == hi == 1 else 2) if er == t and h8 else 0), std3, False), [])
                                if not ts and not ns and not se and not nse: g.append(a)
                                else: g += [amf(a[:-1], 1, 1, ns, nse)] * (lo == 1) + [amf(amf(a[:-1], max(1, lo - 1), hi - 1, ts, se), 1, 1, ns, nse)] * (hi > 1)
                            for (dp2, nw, std3, only), al in grp.items():
                                sh_c = (pre[:1] if only else pre) + (("G", t, tuple(al) if R is None else norm(al)),)
                                if R is None or (sh_c := clamp(sh_c, R)) is not None: emit(sh_c, d8, l8, nw, std3, dp2)
                        if not (veq(sj, 0, "G") and () in sj[2]): break
                elif kind == 3 and sh2:
                    if sub2(sh2, -1, 0) == "P":
                        emit(sh3 := sh2[:-1], (p8 := sub2(sh2, -1, 2)) or d8, l8, max(wt, 2 if p8 or (er is not False and not d8) else 0),
                                (1 if std2 and (d8 or has8(sh3[:1])) else 0) if sub2(sh2, -1, 1) == "8" and not p8 else std2, dp)
                        continue
                    for idx in range(len(sh2) - 1, -1, -1):
                        sj = sh2[idx]
                        pre = sh2[:idx]
                        _c2 = sj[0]
                        if _c2 == "T": emit(pre, True, l8, max(wt, 2 if er is not False else 1 if sj[2] else 0), std2, dp)
                        elif _c2 == "G":
                            grp, h8 = {}, has8(pre[:1])  # T and B slots only sit at the bottom, P only on top
                            for a in filter(None, sj[2]):
                                lo, hi, ts, se = a[-1]
                                g = grp.setdefault((((1 if se else 2) if std2 > 1 else 1) if std2 and (d8 or h8) else 0) if veq(sj, 1, "8") else std2, [])
                                if lo == 1: g.append(a[:-1])
                                if hi > 1: g.append(amf(a[:-1], max(1, lo - 1), hi - 1, ts, se))
                            for std3, al in grp.items():
                                emit(pre if nany(al) else pre + (("G", sj[1], tuple(al)),),
                                     d8, l8, max(wt, 2 if er is not False and not d8 else 0), std3, dp)
                        if not (_c2 == "G" and () in sj[2]): break
                elif kind == 4 and not (sh2 and sub2(sh2, -1, 0) == "P"): put(sh2, (d8, l8, wt, std2, dp))
        if bk:
            ns_map = {}
            for meta, (S, X, G) in bk.items():
                for (pre, gt), alts in sk(G.items(), lambda kv: len(sub2(kv, 0, 0))):
                    sh = pre + (("G", gt, norm(alts)),)
                    if (gk2 := X.get(("p", sh))) is not None and gk2 in G:
                        vapp(G, gk2, ())
                        continue
                    if (sub2(sh, 0, 0) == "T" and (o := X.get(("T", sh[1:]))) in S
                            and ((le := sub2(o, 0, 1) <= sub2(sh, 0, 1) and sub2(o, 0, 2) <= sub2(sh, 0, 2))
                                 or (sub2(sh, 0, 1) <= sub2(o, 0, 1) and sub2(sh, 0, 2) <= sub2(o, 0, 2)))):
                        sh = o if le else sh
                    else: o = None
                    S[sh] = S.pop(o, None)
                    if sub2(sh, 0, 0) == "T": X[("T", sh[1:])] = sh
                for sh in S: ns_map[(sh, *meta)] = None
            states = ns_map
        if lgt(states, 192):  # shortcut: stratified beam keeps each class's cleanest and deepest stacks
            grp = {}
            def c0(s):
                if (v := c0_c.get(s)) is None:
                    v = c0_c[s] = min((sum_p(a, 0), sum_p(a, 3), sum(vl(x, 2) for x in a)) for a in s[2] if a)
                return v
            tc = lambda sh: (dlo(sh), m_tup(sum, zip(*(_QT1031, *(c0(s) for s in sh if veq(s, 0, "G") and () not in s[2])))),
                    min((c0(s) for s in sh if veq(s, 0, "G")), default=_QT1031), dhi(sh))
            for k in states: push(grp,
                    (k[1], has8(k[0][:1]), k[2], k[3], se8(k[0][:1]), k[4], k[5], min(dlo(k[0]), 2), min(slo(sub2(k, 0, -1)), 2) if k[0] else 0,
                            sub2(k, 0, -1)[:2] if k[0] else ()), k)
            states = dict.fromkeys(x for g in grp.values() for f in (lambda k: tc(k[0]), lambda k: -dhi(k[0])) for x in sk(g, f)[:max(4, 96 // len(grp))])
    pool = [k for k in states if nv(k, 5)] or list(states)
    no_hi = nany(((nv(x, 1) or veq(x, 3, 0)) and vgt(x, 4, 2) for x in pool))
    blk = any(nv(x, 1) for x in pool)
    if st0 := sorted(((has8(sh), dhi(sh), l8) for (sh, d8, l8, _, std, _) in pool if not d8 and (std == 4 or (std == 2 and no_hi))),
            key=lambda x: (x[0], x[1], vok(x, 2)), reverse=True): return False, sub2(st0, 0, 2)
    def cfmin(sh):  # shallowest stack whose bottom is not a non-top8 kDataLoaded frame
        if not blk or not sh: return dlo(sh)
        if sub2(sh, 0, 0) == "B": return None if sub2(sh, 0, 1) == "*8" else dlo(sh)
        best = []
        for i, sj in enumerate(sh):
            if vin(sj, 0, "TP"): return min(best + [1 + dlo(sh[i + 1:])])
            if vne(sj, 1, "8") and (ne := [sum_p(a, 0) for a in sj[2] if a]): best.append(min(ne) + dlo(sh[i + 1:]))
            if () not in sj[2]: return min(best, default=None)
        return 0
    if cf := sk(((md, std < 3, l8) for (sh, d8, l8, wt, std, _) in pool if d8 and wt == 0 and (md := cfmin(sh)) is not None),
            lambda x: (x[0], x[1], vno(x, 2))): return True, sub2(cf, 0, 2)
    if op := sk(((has8(k[0]), vgt(k, 4, 2), not se8(k[0]), dhi(k[0]), k[2]) for k in pool if nv(k,
            1) and (dhi(k[0]) or k[4] or nany((x[1] and x[2] for x in pool)))), lambda x: x[:4] + (vok(x, 4),
                    ), rev=True): return False, sub2(op, 0, 4)
    return (True,
            sub2(ad, 0, 3)) if (ad := sk(((wt, dlo(sh), std < 3, l8) for (sh, d8, l8, wt, std, _) in pool if d8), lambda x: (x[0], x[1], x[2],
                    vno(x, 3)))) else _QT1032
def _data_loaded(ctx, since):
    log = ini_p(ctx, 'SKSE/skse64.log')
    return _try(lambda: fmtime(log) >= since and _dispatch8(rtext(log))[0], False, OSError)
def _skse_open_message_stall(log_text):
    stack = []
    last_send = {}
    for ln in log_text.splitlines():
        s = ln.strip()
        if m := _QR187.match(s):
            stack.append(vi(m, 1))
            last_send[len(stack)] = None
        elif m := _QR188.match(s):
            if stack and veq(stack, -1, vi(m, 1)): last_send[len(stack)] = vi(m, 2)
        elif s == "dispatched message." and stack:
            last_send.pop(len(stack), None)
            stack.pop()
    if stack and (h := last_send.get(len(stack))) is not None:
        return {"plugin": ((m := _rsearch(rf"^plugin (.+?\.dll) .*\(handle {h}\)\s*$", log_text, _RM | _RI)) and m[1]), "handle": h, "message_type": stack[-1]}
    return
def _data_loaded_stall(log_text, skyline_text=""):
    if nv(r := _dispatch8(log_text), 0) and vok(r, 1):
        return {"plugin": (m := _rsearch(rf"^plugin (.+?\.dll) .*\(handle {r[1]}\)\s*$", log_text, _RM | _RI)) and m[1], "handle": vi(r, 1)}
    if nv(r, 0):
        if open_msg := _skse_open_message_stall(log_text): return open_msg
        if skyline_text and (busy := _QR189.findall(skyline_text)):
            return {"plugin": busy[-1], "handle": None, "source": "SkyLine.log"}
    return
def _skse_pre_menu_stall(ctx, since):
    skse_dir = ini_p(ctx, "SKSE")
    skse_log = skse_dir / "skse64.log"
    sky_log = skse_dir / "SkyLine.log"
    skse_txt = _try(lambda: rtext(skse_log) if fmtime(skse_log) >= since else "", "", OSError)
    sky_txt = _try(lambda: rtext(sky_log) if fmtime(sky_log) >= since else "", "", OSError)
    return _data_loaded_stall(skse_txt, sky_txt) if (skse_txt or sky_txt) else None
class SkyrimOwnershipError(RuntimeError): """A new game process could not be attributed to this launch."""
def _quarantine(ctx, mods):
    import modops_autogen
    modops_autogen.quarantine_outputs(ctx, mods)
def running_process_names():
    return [exe for _, exe in _toolhelp_processes(strict=True).values()]
def c1_blockers(processes):
    return sorted(smap(cf, processes()) & set(C1_GUARD_PROCESSES))
def _files(root, ext):
    root = Path(root)
    return sorted(p for p in grglob(root) if isf(p) and extl(p) == ext) if isd(root) else []
