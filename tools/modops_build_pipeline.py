from modops_stability import _swap_dir, _try
import os, re, shutil, subprocess, tempfile, xml.etree.ElementTree as ET
from pathlib import Path
from modops_shared import (
    hash_file as _hash, is_dict, is_text, mkdirs, qa_table, read_json_or, sha256_json as _digest, unlink_ok, cf, gseq,
    is_list, is_int, pf, read_json_dict, load_consts, gl, gt, m2, mp, exi, extcf, gs, isd, isf, relp, fsz, cfeq, cfin, cfk,
    cfnin, gb, geq, gf, gfl, gne, gv, jc, mk, ng, rm_tree, sl, sub2, veq, vin, vne, wtext, leq, lne, nany, ndict, nexi,
    nisd, ntext, vit, vgt, vt,
)
from modops_size import _cf, _linked
load_consts(globals(), "build_pipeline_c")
from modops_tool_engine import load_tool_registry, manifest, modops as _modops, need as _need, require_idle
BODY_PARTS = vt(manifest("bodyslide"), "tree_parts")
def _plain(path): return isf(p := Path(path)) and not _linked(p)
def _plain_dir(p): return isd(p) and not _linked(p)
def _at(root, rel): return root.joinpath(*rel.split("/"))
def _slider_dir(ctx, mod): return mp(ctx, mod) / 'CalienteTools/BodySlide'
def _nif_count(rels): return sum(extcf(Path(rel)) == ".nif" for rel in rels)
def _safe_tree(root):
    _need(_plain_dir(root), f"not a plain directory: {root}")
    files = {}
    for base, dirs, names in os.walk(root, followlinks=False):
        for n in dirs + names: _need(not _linked(p := Path(base, n)), f"linked build input/output is forbidden: {p}")
        for n in names:
            _need(isf(p := Path(base, n)), f"not a regular file: {p}")
            _need((folded := (rel := relp(p, root)).casefold()) not in files, f"case-colliding path: {rel}")
            files[folded] = (rel, p)
    return {k: files[k] for k in sorted(files)}
def _idle(): require_idle("offline build or game-root deployment")
def _valid_groups(groups): return is_list(groups) and bool(groups) and leq(set(groups),
        len(groups)) and nany((ntext(i) or not i or any(c in i for c in "\n\r;,|") for i in groups))
def _body_config(config):
    if ndict(config) or not gf(config, "enabled"): return
    required = {"tool_mod", "source_mods", "preset", "groups", "output_mod", "tool_sha256"}
    optional = {"enabled", "timeout_seconds", "trimorphs", "merge_missing", "receipt", "cold_install_groups", "cold_install_all_groups"}
    _need(not (set(config) - (required | optional)) and required.issubset(config), "Invalid or incomplete BodySlide configuration")
    modops = _modops()
    for key in _QT1: _need(modops.simple_name(config[key]) == config[key], f"unsafe BodySlide {key}")
    src, groups = gv(config, 'source_mods groups')
    cold_groups = config.get("cold_install_groups")
    rname = config.get("receipt", BODY_ADDITIONS)
    _need(is_list(src) and src and leq({cf(x) for x in src}, len(src)) and all(modops.simple_name(n) == n for n in src),
        "BodySlide requires unique safe ordered source mods")
    _c0 = config["preset"]
    _need(is_text(_c0) and _c0 and "\n" not in _c0, "invalid BodySlide preset")
    _need(_valid_groups(groups) and (cold_groups is None or _valid_groups(cold_groups)), "BodySlide groups must be unique plain group names")
    _need(is_text(config["tool_sha256"]) and _QR100.fullmatch(config["tool_sha256"]), "BodySlide executable SHA256 pin missing")
    _need(is_text(rname) and rname == Path(rname).name and rname.startswith(".modops-bodyslide-additions") and rname.endswith(".json"),
        "invalid BodySlide receipt name")
    _need(all(isinstance(gf(config, k), bool) for k in _QT955) and is_int(t := config.get("timeout_seconds", 1800)) and 1 <= t <= 10800,
            "Invalid BodySlide boolean or timeout")
    return config
def _body_files(ctx, config):
    tool = _slider_dir(ctx, config["tool_mod"])
    exe = tool / "BodySlide.exe"
    _need(_plain(exe) and _hash(exe) in (config["tool_sha256"], *sub2(_modops().toolpins.TOOL_PINS, "bodyslide", "sha256")),
            "BodySlide.exe is missing or differs from its pinned SHA256")
    _need("bodyslide.exe" in (tool_files := _safe_tree(tool)), "BodySlide tool tree has no executable")
    data = {}
    manifest = {"tool": {rel: _hash(p) for rel, p in tool_files.values()}, "sources": {}, "config": config}
    for mod in config["source_mods"]:
        root = _slider_dir(ctx, mod)
        rows = {}
        for part in BODY_PARTS:
            if isd(directory := root / part):
                for rel, p in _safe_tree(directory).values():
                    dest = part + "/" + rel
                    rows[dest] = {"sha256": _hash(p), "path": str(p)}
                    data[dest.casefold()] = (dest, p)
        _need(bool(rows), f"BodySlide source has no slider files: {mod}")
        manifest["sources"][mod] = {k: r["sha256"] for k, r in sorted(rows.items())}
    from modops_shared import generator_modlist_sha256
    _need(_plain(order := pf(ctx, "modlist.txt")), "BodySlide requires a current MO2 modlist.txt")
    manifest["modlist_sha256"] = generator_modlist_sha256(order, config["output_mod"])
    return tool, tool_files, data, manifest, _digest(manifest)
def _xml_names(folder, tag): return {n.attrib["name"] for f in folder.glob("*.xml") for n in ET.parse(f).getroot().iter(tag) if n.attrib.get("name")}
def _body_xml_names(stage): return _xml_names(stage / "SliderPresets", "Preset"), _xml_names(stage / "SliderGroups", "Group")
def _prepare_body_config(stage, game_data, output):
    config = stage / "Config.xml"
    _need(_plain(config), "BodySlide Config.xml is missing")
    tree = ET.parse(config)
    root = tree.getroot()
    def put(node, key, value): (ET.SubElement(node, key) if (child := node.find(key)) is None else child).text = value
    for key, value in mk('TargetGame WarnMissingGamePath GameDataPath OutputDataPath ProjectPath', "4", "false", str(game_data), str(output),
            str(stage)).items(): put(root, key, value)
    if (paths := root.find("GameDataPaths")) is not None: put(paths, "SkyrimSpecialEdition", str(game_data))
    tree.write(config, encoding="utf-8", xml_declaration=True)
def _body_output_files(output):
    files = {}
    for rel, path in _safe_tree(output).values():  # _safe_tree already refuses case collisions
        if rel in (BODY_RECEIPT, BODY_LOG): continue
        _need(extcf(Path(rel)) in _QT0, f"unexpected BodySlide output file: {rel}")
        _need(fsz(path) > 0, f"empty BodySlide output: {rel}")
        files[rel] = _hash(path)
    _need(_nif_count(files), "BodySlide output has 0 .nif meshes")
    return dict(sorted(files.items()))
def _body_existing(target):
    if nexi(target): return
    _need(_plain_dir(target), "BodySlide output target is not a plain directory")
    if nany(target.iterdir()): return
    receipt = target / BODY_RECEIPT
    _need(_plain(receipt), "BodySlide output is owner-managed, not receipt-owned; refusing overwrite")
    old = _modops().load_json(receipt)
    _need(geq(old, "schema", "modops.bodyslide-receipt.v1") and is_int(old.get("mesh_count")) and vgt(old, "mesh_count", 0) and geq(old, "files",
            _body_output_files(target)) and _plain(target / BODY_LOG) and geq(old, "log_sha256",
                    _hash(target / BODY_LOG)), "BodySlide output/receipt mismatch; refusing overwrite")
    return old
def _run_logged(args, runner, timeout, **opts):
    if os.name == "nt": opts["creationflags"] = subprocess.CREATE_NO_WINDOW
    return runner(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout, check=False, **opts)
def _body_workdir(ctx):
    mkdirs(work := m2(ctx, "modops"))
    return tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work)
def _run_bodyslide_stage(temp, tool, data, config, runner=None):
    stage = temp / 'CalienteTools/BodySlide'
    game_data = temp / "Data"
    output = temp / "output"
    shutil.copytree(tool, stage)
    for relative, source in data.values():
        dest = stage / relative
        mkdirs(dest.parent)
        shutil.copy2(source, dest)
    presets, groups = _body_xml_names(stage)
    _need(vin(config, "preset", presets), f"BodySlide preset not found: {config['preset']}")
    _need(not (absent := set(config["groups"]) - groups), "BodySlide group missing: " + jc(sorted(absent)))
    game_data.mkdir()
    output.mkdir()
    _prepare_body_config(stage, game_data, output)
    args = [str(stage / "BodySlide.exe"), "--groupbuild", ",".join(config["groups"]), "--preset", config["preset"], "--targetdir", str(output), "--quiet"]
    if config.get("trimorphs"): args.append("--trimorphs")
    result = _run_logged(args, runner or subprocess.run, config.get("timeout_seconds", 1800), cwd=str(stage))
    _need(result.returncode == 0, f"BodySlide CLI returned {result.returncode}; output rejected")
    return output, result
def run_bodyslide(ctx, config, *, execute=False, publish=True, runner=None, evidence_path=None):
    if (config := _body_config(config)) is None: return {"status": "NOT_CONFIGURED"}
    if config.get("merge_missing"): return _run_bodyslide_merge(ctx, config, execute=execute, runner=runner)
    tool, _, data, manifest, fingerprint = _body_files(ctx, config)
    target = mp(ctx, config["output_mod"])
    try: old = _body_existing(target) if publish else None
    except ValueError as exc:
        if execute: raise
        return {"status": "UNOWNED_OR_TAMPERED_OUTPUT", "note": str(exc), "modlist_sha256": manifest["modlist_sha256"]}
    mark_bs = read_json_or(pf(ctx, "modops-tool-marks.json"), {})
    stale_mark = is_dict(mark_bs) and bool(mark_bs) and ng(mark_bs, "bodyslide")
    if old is not None and not stale_mark and geq(old, "input_fingerprint", fingerprint):
        return mk('status receipt mesh_count modlist_sha256', "CURRENT", str(target / BODY_RECEIPT), old["mesh_count"], manifest["modlist_sha256"])
    if not execute: return {"status": "NEEDS_BUILD", "modlist_sha256": manifest["modlist_sha256"], "input_fingerprint": fingerprint}
    _idle()
    with _body_workdir(ctx) as tmp:
        temp = Path(tmp)
        output, result = _run_bodyslide_stage(temp, tool, data, config, runner=runner)
        wtext(output / BODY_LOG, "command: BodySlide.exe --groupbuild (pinned; --quiet)\n" f"exit_code: {result.returncode}\n" + (result.stdout or ""))
        files = _body_output_files(output)
        count = _nif_count(files)
        _need(_body_files(ctx, config)[-1] == fingerprint, "BodySlide source inputs changed during generation")
        _idle()
        shared = mk('mesh_count modlist_sha256 input_fingerprint files', count, manifest["modlist_sha256"], fingerprint, files)
        report = {"status": "GENERATED" if publish else "VERIFIED_NO_PUBLISH", "exit_code": result.returncode, **shared}
        if not publish:
            if evidence_path is not None: _modops().write_json(Path(evidence_path), report)
            return report
        snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
        _modops().write_json(output / BODY_RECEIPT, {"schema": "modops.bodyslide-receipt.v1", **shared,
            "log_sha256": _hash(output / BODY_LOG), "tool_sha256": config["tool_sha256"], "snapshot": str(snapshot)})
        _need(old is None or _body_existing(target) == old, "BodySlide output changed before publication")
        _swap_dir(output, target, temp / "previous")
        return {**report, "receipt": str(target / BODY_RECEIPT), "snapshot": str(snapshot)}
def _target_has_nifs(target): return _plain_dir(target) and _nif_count(rel for rel, _ in _safe_tree(target).values()) > 0
def _cold_config(ctx, config, *, cold=True):
    if "himbo" in config.get("receipt", BODY_ADDITIONS).casefold(): return config
    if cold and config.get("cold_install_groups"): return {**config, "groups": list(config["cold_install_groups"])}
    if cold and gfl(config, "cold_install_all_groups"): return config
    from modops_conflicts import ordered_mods
    _c0 = config["source_mods"]
    base = _cf(_c0)
    sources = list(_c0)
    found = set(config["groups"] if not cold else ())
    for mod in ordered_mods(ctx.profile_dir):  # lowest priority first: later files win, as in MO2
        root = _slider_dir(ctx, mod)
        extra = cfnin(mod, base)
        if (not cold and not extra) or (extra and cfin(mod, _cf((config["tool_mod"],
                config["output_mod"])))) or not (root / "SliderSets" if extra else root).is_dir(): continue
        try: files, groups = _safe_tree(root), _body_xml_names(root)[1]
        except (ValueError, OSError, ET.ParseError) as exc:
            if not extra: raise
            print('[generate] BodySlide: {} skipped, unreadable slider files: {}'.format(mod, exc))
            continue
        if extra and nany((k.startswith("slidersets/") for k in files)): continue
        sources += [mod] * extra
        found.update(g for g in groups if _valid_groups([g]) and "himbo" not in g.casefold())  # HIMBO runs with its own preset
    return {**config, "source_mods": sources, "groups": sorted(found) if (cold or sources != _c0) and found else list(config["groups"])}
def _merge_current(target, receipt, fingerprint):
    files = receipt.get("files")
    if gne(receipt, "schema", "modops.bodyslide-additions.v1") or gne(receipt, "input_fingerprint", fingerprint): return False
    return False if ndict(files) or receipt.get("owner_stale") or not _target_has_nifs(target) else all(_plain(p := _at(target,
        rel)) and _hash(p) == d for rel, d in files.items())
def _run_bodyslide_merge(ctx, config, *, execute, runner=None):
    tool, _, data, base_manifest, _ = _body_files(ctx, config)
    target = mp(ctx, config["output_mod"])
    had_target = False
    try:
        _need(nexi(target) or _plain_dir(target), "BodySlide output target is not a plain directory")
        had_target = exi(target)
        has_nifs = had_target and _target_has_nifs(target)
        receipt_path = target / config.get("receipt", BODY_ADDITIONS)
        receipt = r if _plain(receipt_path) and is_dict(r := read_json_or(receipt_path, {})) else {}
        recorded = r if is_dict(r := receipt.get("source_fingerprints")) else {}
        known = geq(receipt, "schema", "modops.bodyslide-additions.v1")
        cold = (not has_nifs) or bool(known and receipt.get("cold_install"))
        extra = {"cold_install": True} if cold else {}
        active_cfg = _cold_config(ctx, config, cold=cold)
        if vne(active_cfg, "source_mods", config["source_mods"]): _, _, data, base_manifest, _ = _body_files(ctx, active_cfg)
        manifest = {k: v for k, v in {**base_manifest, "config": active_cfg}.items() if k != "modlist_sha256"}
        fingerprint = _digest(manifest)
        source_fp = {mod: _digest(rows) for mod, rows in vit(manifest, "sources")}
        changed = sorted(mod for mod in source_fp if known and gne(recorded, mod, source_fp[mod]))
        mark_bs = read_json_or(pf(ctx, "modops-tool-marks.json"), {})
        stale_mark = is_dict(mark_bs) and bool(mark_bs) and ng(mark_bs, "bodyslide")
        if has_nifs and not stale_mark and _merge_current(target, receipt, fingerprint):
            _clear_body_failure_evidence(ctx)
            return {"status": "CURRENT", "mesh_count": 0, "added_count": 0, "receipt": str(receipt_path), **extra}
        if not execute: return {"status": "NEEDS_BUILD", "input_fingerprint": fingerprint, **extra}
        _idle()
        with _body_workdir(ctx) as tmp:
            output, _ = _run_bodyslide_stage(Path(tmp), tool, data, active_cfg, runner=runner)
            files = _body_output_files(output)
            tree = _safe_tree(target) if isd(target) else {}
            previous = r if is_dict(r := receipt.get("files")) else {}
            prev_cf = {k.casefold(): v for k, v in previous.items()}
            files_cf = _cf(files)
            added = {rel: d for rel, d in files.items() if cfnin(rel, tree)}
            def differs(rel): return _hash(sub2(tree, rel.casefold(), 1)) != files[rel]
            rebuilt = {rel: d for rel, d in files.items() if rel not in added and (k := rel.casefold()) in prev_cf and (prev_cf[k] != d or differs(rel))}
            owner_stale = [rel for rel in files if changed and rel not in added and cfnin(rel, prev_cf) and differs(rel)]
            obsolete = sorted(rel for rel in previous if cfnin(rel, files_cf) and _plain(_at(target, rel)))
            snapshot = None
            try:
                if added or rebuilt or obsolete:
                    snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
                    mkdirs(target)
                    for rel in list(added) + list(rebuilt):
                        mkdirs((dest := _at(target, rel)).parent)
                        shutil.copy2(_at(output, rel), dest)
                    for rel in obsolete: _at(target, rel).unlink()
                advanced = recorded if owner_stale else source_fp
                kept = {rel: d for rel, d in files.items() if rel in added or cfin(rel, prev_cf)}
                if isd(target): _modops().write_json(receipt_path, {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": fingerprint,
                    "preset": active_cfg["preset"], "groups": list(active_cfg["groups"]), **extra, "files": kept, "source_fingerprints": advanced,
                    "rebuilt": sorted(rebuilt), "removed": obsolete, "owner_stale": sorted(owner_stale), "snapshot": str(snapshot) if snapshot else None})
            except BaseException:
                if not had_target and isd(target): rm_tree(target)
                raise
            _clear_body_failure_evidence(ctx)
            res = {"status": "GENERATED" if (added or rebuilt or obsolete) else "CURRENT", "mesh_count": _nif_count(files), "added_count": len(added),
                "rebuilt_count": len(rebuilt), "removed_count": len(obsolete), "changed_sources": changed, "receipt": str(receipt_path), **extra}
            if owner_stale: res.update(status="UNVERIFIED", owner_stale=sorted(owner_stale),
                    reason="source changed; owner-managed outputs not rebuilt: " + jc(sorted(owner_stale)[:20]))
            return res
    except (ValueError, OSError, ET.ParseError, subprocess.SubprocessError) as exc:
        if not execute: raise
        failed = isinstance(exc, subprocess.SubprocessError)
        reason = "SUBPROCESS_TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else type(exc).__name__
        if failed: _write_body_failure_evidence(ctx, config, reason, str(exc))
        return mk('status reason mesh_count added_count', "FAILED" if failed else "UNVERIFIED", f"{reason}: {exc}", 0, 0)
def _body_failure_path(ctx): return m2(ctx, 'modops/bodyslide-merge-failed.json')
def _clear_body_failure_evidence(ctx): _try(lambda: unlink_ok(_body_failure_path(ctx)), None, OSError)
def _write_body_failure_evidence(ctx, config, reason,
        detail): _try(lambda: _modops().write_json(_body_failure_path(ctx), mk('status reason detail output_mod preset timeout_seconds', "FAILED",
                reason, detail, config.get("output_mod"), config.get("preset"), config.get("timeout_seconds", 1800))), None, OSError)
SKELETON_REQUIRED = (SKELETON_FILES[0], SKELETON_FILES[2])
SKELETON_ALLOWED = ("XP32 Maximum Skeleton Special Extended - XPMSSE",)
BEHAVIOUR_OWNER = "Pandora Output"
BEHAVIOUR_MASTER = "0_master.hkx"
def _is_behaviour(relative): return (low := relative.casefold()).startswith("meshes/actors/") and ((low.endswith(".hkx") and "/behaviors/" in low) or low.endswith("/" + BEHAVIOUR_MASTER))
def loose_winner_check(mo2, ordered, *, skeleton_allowed=SKELETON_ALLOWED, behaviour_owner=BEHAVIOUR_OWNER):
    from modops_conflicts import scan_files
    mods = Path(mo2, "mods")
    allowed = _cf(skeleton_allowed)
    conflicts = scan_files(mods, list(ordered))
    by_key = {cfk(r, "file"): r for r in conflicts}
    skeleton = []
    for rel in SKELETON_FILES:
        owners = hit["losers"] + [hit["winner"]] if (hit := by_key.get(rel.casefold())) else [n for n in ordered if isf(mods / n / rel)]
        if owners: skeleton.append(mk('file winner owners status', rel, owners[-1], owners, "PASS" if cfin(owners[-1], allowed) else "FAIL"))
        elif rel in SKELETON_REQUIRED: skeleton.append(mk('file winner owners status reason', rel, None, [], "FAIL", "no loose provider for required skeleton"))
    behaviour = [mk('file winner losers status',
        hit["file"], hit["winner"], hit["losers"], "PASS" if cfeq(hit["winner"], behaviour_owner.casefold()) else "FAIL",
    ) for hit in conflicts if _is_behaviour(hit["file"])]
    failures = [r for r in skeleton + behaviour if veq(r, "status", "FAIL")]
    return mk('skeleton behaviour behaviour_conflicts failures status', skeleton, behaviour, len(behaviour), failures, "FAIL" if failures else "PASS")
def sliderset_coverage(ctx, body, *, himbo=None):
    from modops_conflicts import ordered_mods
    enabled = ordered_mods(ctx.profile_dir)
    sources = [str(n) for n in gl(body, "source_mods")]
    built_rec = read_json_dict(mp(ctx, str(gs(body, "output_mod"))) / str(body.get("receipt", BODY_ADDITIONS)))
    sources += [str(n) for n in (gseq(built_rec, "source_fingerprints")) if cf(n) not in _cf(sources)]
    himbo_status = None
    himbo_sources = []
    if is_dict(himbo) and himbo.get("enabled"):
        picked = __import__("modops_autogen").resolve_himbo(ctx, body, himbo)
        himbo_status = picked["status"]
        himbo_sources = list(gl(picked, "source_mods")) if veq(picked, "status", "OK") else []
    source_cf, himbo_cf, enabled_cf, rows, uncovered, groups_found, errors = _cf(sources), _cf(himbo_sources), _cf(enabled), [], [], set(), []
    for mod in enabled:
        if nisd(sets := _slider_dir(ctx, mod) / "SliderSets"): continue
        count = sum(isf(p) for p in sets.iterdir())
        low = mod.casefold()
        covered = "empty" if not count else "source_mods" if low in source_cf else "himbo" if low in himbo_cf else None
        if covered is None: uncovered.append(mod)
        rows.append({"mod": mod, "sets": count, "covered_by": covered})
    for name in sources:
        if cfin(name, enabled_cf) and isd(root := _slider_dir(ctx, name)):
            try: groups_found.update(_body_xml_names(root)[1])
            except (ET.ParseError, OSError) as exc: errors.append(f"{name}: {type(exc).__name__}")
    from modops_loggates import bodyslide_uncovered_rows
    missing_groups = sorted(set(gl(body, "groups")) - groups_found)
    not_enabled = sorted(n for n in sources if cfnin(n, enabled_cf))
    return mk('enabled_with_sets uncovered uncovered_rows missing_groups configured_not_enabled errors himbo_status status',
        rows, uncovered, bodyslide_uncovered_rows(ctx.mo2, uncovered), missing_groups, not_enabled, errors, himbo_status,
        "PASS" if not (uncovered or missing_groups or errors or not_enabled) else "UNVERIFIED",
    )
def e5_verdict(coverage, winners, merge_status=None): return "FAIL" if veq(winners, "status",
        "FAIL") else ("UNVERIFIED" if vne(coverage, "status", "PASS") or merge_status in MERGE_UNVERIFIED else "PASS")
def e5_report(ctx, body, *, himbo=None, merge_status=None, skeleton_allowed=SKELETON_ALLOWED):
    from modops_conflicts import ordered_mods
    coverage = sliderset_coverage(ctx, body, himbo=himbo)
    winners = loose_winner_check(ctx.mo2, ordered_mods(ctx.profile_dir), skeleton_allowed=skeleton_allowed)
    return {"schema": "modops.e5-build-winners.v1", "coverage": coverage, "winners": winners, "merge_status": merge_status, "status": e5_verdict(coverage, winners, merge_status)}
# Order of the go stages; what each tool reads is in config/tool-rules.json.
_BS = qa_table("build_stages")
TAGS = vt(_BS, "tags")
STAGES = {k: (vt(v, 0), vt(v, 1)) for k, v in vit(_BS, "stages")}
def norm(rel): return sl(str(rel)).strip("/").casefold()
def topo_order(stages=None):
    stages = STAGES if stages is None else stages
    if any(d not in stages for deps, _ in stages.values() for d in deps): raise ValueError("unknown upstream stage")
    order = [s for s, (deps, _) in stages.items() if not deps]
    for i, stage in enumerate(order): order += [s for s, (deps, _) in stages.items() if stage in deps and set(deps) <= set(order[:i + 1])]  # grows while walked
    if lne(order, len(stages)): raise ValueError("impact graph has a cycle")
    return order
def merge_registry_stages(stages, reg):
    dags = {tid: e["dag"] for tid, e in reg.items() if e["enabled"] and "dag" in e}
    new = {tid: (tuple(gt(dag, "after")), vt(dag, "tags")) for tid, dag in dags.items()}
    _need(not (set(new) & set(stages)) and all(t and set(t) <= set(TAGS) for _, t in new.values()), "registry stage: duplicate id or missing/unknown impact tag")
    _need({b for dag in dags.values() for b in gt(dag, "before")} <= set(out := {**stages, **new}), "registry stage: unknown downstream stage")
    out = {s: (tuple(dict.fromkeys((*deps, *(t for t, dag in dags.items() if s in gt(dag, "before"))))), tags) for s, (deps, tags) in out.items()}
    return {s: out[s] for s in topo_order(out)} if dags else stages
STAGES = merge_registry_stages(STAGES, load_tool_registry())
def plan_incremental_tools(_prev_digests, mod_deltas, **_identity):
    from modops_rules import RULES
    paths = [norm(row["path"]) for rows in (mod_deltas or {}).values() for row in rows]
    def reads(rule, path):
        if "/" not in path and path.endswith(ARCHIVE_EXTS + PLUGIN_EXTS): return gb(rule, "bsa" if path.endswith(ARCHIVE_EXTS) else "types")
        return gb(rule, "files") and re.match(rule["files"], path) is not None
    return {"run": [tool for tool, rule in RULES.items() if tool != "install" and any(reads(rule, p) for p in paths)]}
# BSA packing: ESL dummy plugins for extra chunks; loose copies are deleted only after a bsa_inventory round trip.
# A file a lower-priority mod holds loose stays loose (loose beats archived).
# Read from disk by SKSE plugins, engines or MO2 tools, never archived; matched against "/" + the normalised path.
