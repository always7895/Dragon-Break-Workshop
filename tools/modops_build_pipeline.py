"""Offline build steps: BodySlide, root receipts, prerequisite probes, the stage order and BSA packing."""
from modops_stability import _swap_dir, _try
import fnmatch, json, os, re, shutil, struct, subprocess, tempfile, xml.etree.ElementTree as ET
from pathlib import Path
from modops_shared import _err, active_plugins_list, atomic_replace_bytes, enable_plugin_lines, hash_file as _hash, read_json_or, sha256_json as _digest
from modops_size import _bare, _cf, _esl_header, _linked
BODY_RECEIPT, BODY_LOG, BODY_ADDITIONS = ".modops-bodyslide.json", ".modops-bodyslide.log", ".modops-bodyslide-additions.json"
from modops_tool_engine import load_tool_registry, manifest, modops as _modops, need as _need, require_idle
BODY_PARTS = tuple(manifest("bodyslide")["tree_parts"])
def _plain(path): return (p := Path(path)).is_file() and not _linked(p)
def _plain_dir(p): return p.is_dir() and not _linked(p)
def _at(root, rel): return root.joinpath(*rel.split("/"))
def _slider_dir(ctx, mod): return ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
def _nif_count(rels): return sum(Path(rel).suffix.casefold() == ".nif" for rel in rels)
def _safe_tree(root):
    _need(_plain_dir(root), f"not a plain directory: {root}")
    files = {}
    for base, dirs, names in os.walk(root, followlinks=False):
        for n in dirs + names: _need(not _linked(p := Path(base) / n), f"linked build input/output is forbidden: {p}")
        for n in names:
            _need((p := Path(base) / n).is_file(), f"not a regular file: {p}")
            _need((folded := (rel := p.relative_to(root).as_posix()).casefold()) not in files, f"case-colliding path: {rel}")
            files[folded] = (rel, p)
    return {k: files[k] for k in sorted(files)}
def _idle(): require_idle("offline build or game-root deployment")
def _valid_groups(groups): return isinstance(groups, list) and bool(groups) and len(set(groups)) == len(groups) and not any(not isinstance(i, str) or not i or any(c in i for c in "\n\r;,|") for i in groups)
def _body_config(config):
    if not isinstance(config, dict) or not config.get("enabled", False): return None
    required = {"tool_mod", "source_mods", "preset", "groups", "output_mod", "tool_sha256"}
    optional = {"enabled", "timeout_seconds", "trimorphs", "merge_missing", "receipt", "cold_install_groups", "cold_install_all_groups"}
    _need(not (set(config) - (required | optional)) and required.issubset(config), "Invalid or incomplete BodySlide configuration")
    modops = _modops()
    for key in ("tool_mod", "output_mod"): _need(modops.simple_name(config[key]) == config[key], f"unsafe BodySlide {key}")
    src, groups, cold_groups, rname = config["source_mods"], config["groups"], config.get("cold_install_groups"), config.get("receipt", BODY_ADDITIONS)
    _need(isinstance(src, list) and src and len({str(x).casefold() for x in src}) == len(src) and all(modops.simple_name(n) == n for n in src), "BodySlide requires unique safe ordered source mods")
    _need(isinstance(config["preset"], str) and config["preset"] and "\n" not in config["preset"], "invalid BodySlide preset")
    _need(_valid_groups(groups) and (cold_groups is None or _valid_groups(cold_groups)), "BodySlide groups must be unique plain group names")
    _need(isinstance(config["tool_sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", config["tool_sha256"]), "BodySlide executable SHA256 pin missing")
    _need(isinstance(rname, str) and rname == Path(rname).name and rname.startswith(".modops-bodyslide-additions") and rname.endswith(".json"), "invalid BodySlide receipt name")
    _need(all(isinstance(config.get(k, False), bool) for k in ("merge_missing", "trimorphs", "cold_install_all_groups")) and type(t := config.get("timeout_seconds", 1800)) is int and 1 <= t <= 10800, "Invalid BodySlide boolean or timeout")
    return config
def _body_files(ctx, config):
    tool = _slider_dir(ctx, config["tool_mod"])
    exe = tool / "BodySlide.exe"
    _need(_plain(exe) and _hash(exe) in (config["tool_sha256"], *_modops().toolpins.TOOL_PINS["bodyslide"]["sha256"]), "BodySlide.exe is missing or differs from its pinned SHA256")
    _need("bodyslide.exe" in (tool_files := _safe_tree(tool)), "BodySlide tool tree has no executable")
    data, manifest = {}, {"tool": {rel: _hash(p) for rel, p in tool_files.values()}, "sources": {}, "config": config}
    for mod in config["source_mods"]:
        root, rows = _slider_dir(ctx, mod), {}
        for part in BODY_PARTS:
            if (directory := root / part).is_dir():
                for rel, p in _safe_tree(directory).values():
                    dest = part + "/" + rel
                    rows[dest] = {"sha256": _hash(p), "path": str(p)}
                    data[dest.casefold()] = (dest, p)
        _need(bool(rows), f"BodySlide source has no slider files: {mod}")
        manifest["sources"][mod] = {k: r["sha256"] for k, r in sorted(rows.items())}
    from modops_shared import generator_modlist_sha256
    _need(_plain(order := ctx.profile_dir / "modlist.txt"), "BodySlide requires a current MO2 modlist.txt")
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
    for key, value in {"TargetGame": "4", "WarnMissingGamePath": "false", "GameDataPath": str(game_data), "OutputDataPath": str(output), "ProjectPath": str(stage)}.items(): put(root, key, value)
    if (paths := root.find("GameDataPaths")) is not None: put(paths, "SkyrimSpecialEdition", str(game_data))
    tree.write(config, encoding="utf-8", xml_declaration=True)
def _body_output_files(output):
    files = {}
    for rel, path in _safe_tree(output).values():  # _safe_tree already refuses case collisions
        if rel in (BODY_RECEIPT, BODY_LOG): continue
        _need(Path(rel).suffix.casefold() in (".nif", ".tri"), f"unexpected BodySlide output file: {rel}")
        _need(path.stat().st_size > 0, f"empty BodySlide output: {rel}")
        files[rel] = _hash(path)
    _need(_nif_count(files), "BodySlide output has 0 .nif meshes")
    return dict(sorted(files.items()))
def _body_existing(target):
    if not target.exists(): return None
    _need(_plain_dir(target), "BodySlide output target is not a plain directory")
    if not any(target.iterdir()): return None
    receipt = target / BODY_RECEIPT
    _need(_plain(receipt), "BodySlide output is owner-managed, not receipt-owned; refusing overwrite")
    old = _modops().load_json(receipt)
    _need(old.get("schema") == "modops.bodyslide-receipt.v1" and type(old.get("mesh_count")) is int and old["mesh_count"] > 0 and old.get("files") == _body_output_files(target) and _plain(target / BODY_LOG) and old.get("log_sha256") == _hash(target / BODY_LOG), "BodySlide output/receipt mismatch; refusing overwrite")
    return old
def _run_logged(args, runner, timeout, **opts):
    if os.name == "nt": opts["creationflags"] = subprocess.CREATE_NO_WINDOW
    return runner(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout, check=False, **opts)
def _body_workdir(ctx):
    (work := ctx.mo2 / "modops").mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work)
def _run_bodyslide_stage(temp, tool, data, config, runner=None):
    stage, game_data, output = temp / "CalienteTools" / "BodySlide", temp / "Data", temp / "output"
    shutil.copytree(tool, stage)
    for relative, source in data.values():
        dest = stage / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    presets, groups = _body_xml_names(stage)
    _need(config["preset"] in presets, f"BodySlide preset not found: {config['preset']}")
    _need(not (absent := set(config["groups"]) - groups), "BodySlide group missing: " + ", ".join(sorted(absent)))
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
    target = ctx.mo2 / "mods" / config["output_mod"]
    try: old = _body_existing(target) if publish else None
    except ValueError as exc:
        if execute: raise
        return {"status": "UNOWNED_OR_TAMPERED_OUTPUT", "note": str(exc), "modlist_sha256": manifest["modlist_sha256"]}
    mark_bs = read_json_or(Path(ctx.profile_dir) / "modops-tool-marks.json", {})
    stale_mark = isinstance(mark_bs, dict) and bool(mark_bs) and not mark_bs.get("bodyslide")
    if old is not None and not stale_mark and old.get("input_fingerprint") == fingerprint:
        return {"status": "CURRENT", "receipt": str(target / BODY_RECEIPT), "mesh_count": old["mesh_count"], "modlist_sha256": manifest["modlist_sha256"]}
    if not execute: return {"status": "NEEDS_BUILD", "modlist_sha256": manifest["modlist_sha256"], "input_fingerprint": fingerprint}
    _idle()
    with _body_workdir(ctx) as tmp:
        temp = Path(tmp)
        output, result = _run_bodyslide_stage(temp, tool, data, config, runner=runner)
        (output / BODY_LOG).write_text("command: BodySlide.exe --groupbuild (pinned; --quiet)\n" f"exit_code: {result.returncode}\n" + (result.stdout or ""), encoding="utf-8", newline="\n")
        files = _body_output_files(output)
        count = _nif_count(files)
        _need(_body_files(ctx, config)[-1] == fingerprint, "BodySlide source inputs changed during generation")
        _idle()
        shared = {"mesh_count": count, "modlist_sha256": manifest["modlist_sha256"], "input_fingerprint": fingerprint, "files": files}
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
    if cold and config.get("cold_install_all_groups") is False: return config
    from modops_conflicts import ordered_mods
    base, sources, found = _cf(config["source_mods"]), list(config["source_mods"]), set(config["groups"] if not cold else ())
    for mod in ordered_mods(ctx.profile_dir):  # lowest priority first: later files win, as in MO2
        root, extra = _slider_dir(ctx, mod), mod.casefold() not in base
        if (not cold and not extra) or (extra and mod.casefold() in _cf((config["tool_mod"], config["output_mod"]))) or not (root / "SliderSets" if extra else root).is_dir(): continue
        try: files, groups = _safe_tree(root), _body_xml_names(root)[1]
        except (ValueError, OSError, ET.ParseError) as exc:
            if not extra: raise
            print(f"[generate] BodySlide: {mod} skipped, unreadable slider files: {exc}")
            continue
        if extra and not any(k.startswith("slidersets/") for k in files): continue
        sources += [mod] * extra
        found.update(g for g in groups if _valid_groups([g]) and "himbo" not in g.casefold())  # HIMBO runs with its own preset
    return {**config, "source_mods": sources, "groups": sorted(found) if (cold or sources != config["source_mods"]) and found else list(config["groups"])}
def _merge_current(target, receipt, fingerprint):
    files = receipt.get("files")
    if receipt.get("schema") != "modops.bodyslide-additions.v1" or receipt.get("input_fingerprint") != fingerprint: return False
    if not isinstance(files, dict) or receipt.get("owner_stale") or not _target_has_nifs(target): return False
    return all(_plain(p := _at(target, rel)) and _hash(p) == d for rel, d in files.items())
def _run_bodyslide_merge(ctx, config, *, execute, runner=None):
    tool, _, data, base_manifest, _ = _body_files(ctx, config)
    target, had_target = ctx.mo2 / "mods" / config["output_mod"], False
    try:
        _need(not target.exists() or _plain_dir(target), "BodySlide output target is not a plain directory")
        had_target = target.exists()
        has_nifs, receipt_path = had_target and _target_has_nifs(target), target / config.get("receipt", BODY_ADDITIONS)
        receipt = r if _plain(receipt_path) and isinstance(r := read_json_or(receipt_path, {}), dict) else {}
        recorded, known = (r if isinstance(r := receipt.get("source_fingerprints"), dict) else {}), receipt.get("schema") == "modops.bodyslide-additions.v1"
        cold = (not has_nifs) or bool(known and receipt.get("cold_install"))
        extra, active_cfg = ({"cold_install": True} if cold else {}), _cold_config(ctx, config, cold=cold)
        if active_cfg["source_mods"] != config["source_mods"]: _, _, data, base_manifest, _ = _body_files(ctx, active_cfg)
        manifest = {k: v for k, v in {**base_manifest, "config": active_cfg}.items() if k != "modlist_sha256"}
        fingerprint, source_fp = _digest(manifest), {mod: _digest(rows) for mod, rows in manifest["sources"].items()}
        changed = sorted(mod for mod in source_fp if known and recorded.get(mod) != source_fp[mod])
        mark_bs = read_json_or(Path(ctx.profile_dir) / "modops-tool-marks.json", {})
        stale_mark = isinstance(mark_bs, dict) and bool(mark_bs) and not mark_bs.get("bodyslide")
        if has_nifs and not stale_mark and _merge_current(target, receipt, fingerprint):
            _clear_body_failure_evidence(ctx)
            return {"status": "CURRENT", "mesh_count": 0, "added_count": 0, "receipt": str(receipt_path), **extra}
        if not execute: return {"status": "NEEDS_BUILD", "input_fingerprint": fingerprint, **extra}
        _idle()
        with _body_workdir(ctx) as tmp:
            output, _ = _run_bodyslide_stage(Path(tmp), tool, data, active_cfg, runner=runner)
            files, tree = _body_output_files(output), (_safe_tree(target) if target.is_dir() else {})
            previous = r if isinstance(r := receipt.get("files"), dict) else {}
            prev_cf, files_cf = {k.casefold(): v for k, v in previous.items()}, _cf(files)
            added = {rel: d for rel, d in files.items() if rel.casefold() not in tree}
            differs = lambda rel: _hash(tree[rel.casefold()][1]) != files[rel]
            rebuilt = {rel: d for rel, d in files.items() if rel not in added and (k := rel.casefold()) in prev_cf and (prev_cf[k] != d or differs(rel))}
            owner_stale = [rel for rel in files if changed and rel not in added and rel.casefold() not in prev_cf and differs(rel)]
            obsolete = sorted(rel for rel in previous if rel.casefold() not in files_cf and _plain(_at(target, rel)))
            snapshot = None
            try:
                if added or rebuilt or obsolete:
                    snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
                    target.mkdir(parents=True, exist_ok=True)
                    for rel in list(added) + list(rebuilt):
                        (dest := _at(target, rel)).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(_at(output, rel), dest)
                    for rel in obsolete: _at(target, rel).unlink()
                advanced = recorded if owner_stale else source_fp
                kept = {rel: d for rel, d in files.items() if rel in added or rel.casefold() in prev_cf}
                if target.is_dir(): _modops().write_json(receipt_path, {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": fingerprint,
                    "preset": active_cfg["preset"], "groups": list(active_cfg["groups"]), **extra, "files": kept, "source_fingerprints": advanced,
                    "rebuilt": sorted(rebuilt), "removed": obsolete, "owner_stale": sorted(owner_stale), "snapshot": str(snapshot) if snapshot else None})
            except BaseException:
                if not had_target and target.is_dir(): shutil.rmtree(target, ignore_errors=True)
                raise
            _clear_body_failure_evidence(ctx)
            res = {"status": "GENERATED" if (added or rebuilt or obsolete) else "CURRENT", "mesh_count": _nif_count(files), "added_count": len(added),
                "rebuilt_count": len(rebuilt), "removed_count": len(obsolete), "changed_sources": changed, "receipt": str(receipt_path), **extra}
            if owner_stale: res.update(status="UNVERIFIED", owner_stale=sorted(owner_stale), reason="source changed; owner-managed outputs not rebuilt: " + ", ".join(sorted(owner_stale)[:20]))
            return res
    except (ValueError, OSError, ET.ParseError, subprocess.SubprocessError) as exc:
        if not execute: raise
        failed, reason = isinstance(exc, subprocess.SubprocessError), "SUBPROCESS_TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else type(exc).__name__
        if failed: _write_body_failure_evidence(ctx, config, reason, str(exc))
        return {"status": "FAILED" if failed else "UNVERIFIED", "reason": f"{reason}: {exc}", "mesh_count": 0, "added_count": 0}
def _body_failure_path(ctx): return ctx.mo2 / "modops" / "bodyslide-merge-failed.json"
def _clear_body_failure_evidence(ctx): _try(lambda: _body_failure_path(ctx).unlink(missing_ok=True), None, OSError)
def _write_body_failure_evidence(ctx, config, reason, detail): _try(lambda: _modops().write_json(_body_failure_path(ctx), {"status": "FAILED", "reason": reason, "detail": detail, "output_mod": config.get("output_mod"), "preset": config.get("preset"), "timeout_seconds": config.get("timeout_seconds", 1800)}), None, OSError)
SKELETON_FILES = ("meshes/actors/character/character assets/skeleton.nif",
    "meshes/actors/character/character assets/skeletonbeast.nif",
    "meshes/actors/character/character assets female/skeleton_female.nif",
    "meshes/actors/character/character assets female/skeletonbeast_female.nif",
    "meshes/actors/character/_1stperson/skeleton.nif")
SKELETON_REQUIRED, SKELETON_ALLOWED, BEHAVIOUR_OWNER, BEHAVIOUR_MASTER = (SKELETON_FILES[0], SKELETON_FILES[2]), ("XP32 Maximum Skeleton Special Extended - XPMSSE",), "Pandora Output", "0_master.hkx"
def _is_behaviour(relative): return (low := relative.casefold()).startswith("meshes/actors/") and ((low.endswith(".hkx") and "/behaviors/" in low) or low.endswith("/" + BEHAVIOUR_MASTER))
def loose_winner_check(mo2, ordered, *, skeleton_allowed=SKELETON_ALLOWED, behaviour_owner=BEHAVIOUR_OWNER):
    from modops_conflicts import scan_files
    mods, allowed = Path(mo2) / "mods", _cf(skeleton_allowed)
    conflicts = scan_files(mods, list(ordered))
    by_key, skeleton = {r["file"].casefold(): r for r in conflicts}, []
    for rel in SKELETON_FILES:
        owners = hit["losers"] + [hit["winner"]] if (hit := by_key.get(rel.casefold())) else [n for n in ordered if (mods / n / rel).is_file()]
        if owners: skeleton.append({"file": rel, "winner": owners[-1], "owners": owners, "status": "PASS" if owners[-1].casefold() in allowed else "FAIL"})
        elif rel in SKELETON_REQUIRED: skeleton.append({"file": rel, "winner": None, "owners": [], "status": "FAIL", "reason": "no loose provider for required skeleton"})
    behaviour = [{"file": hit["file"], "winner": hit["winner"], "losers": hit["losers"],
        "status": "PASS" if hit["winner"].casefold() == behaviour_owner.casefold() else "FAIL"} for hit in conflicts if _is_behaviour(hit["file"])]
    failures = [r for r in skeleton + behaviour if r["status"] == "FAIL"]
    return {"skeleton": skeleton, "behaviour": behaviour, "behaviour_conflicts": len(behaviour), "failures": failures, "status": "FAIL" if failures else "PASS"}
def sliderset_coverage(ctx, body, *, himbo=None):
    from modops_conflicts import ordered_mods
    enabled, sources = ordered_mods(ctx.profile_dir), [str(n) for n in body.get("source_mods", [])]
    built_rec = read_json_or(ctx.mo2 / "mods" / str(body.get("output_mod", "")) / str(body.get("receipt", BODY_ADDITIONS)), {}) or {}
    sources += [str(n) for n in (built_rec.get("source_fingerprints") or ()) if str(n).casefold() not in _cf(sources)]
    himbo_status, himbo_sources = None, []
    if isinstance(himbo, dict) and himbo.get("enabled"):
        picked = __import__("modops_autogen").resolve_himbo(ctx, body, himbo)
        himbo_status, himbo_sources = picked["status"], list(picked.get("source_mods", [])) if picked["status"] == "OK" else []
    source_cf, himbo_cf, enabled_cf, rows, uncovered, groups_found, errors = _cf(sources), _cf(himbo_sources), _cf(enabled), [], [], set(), []
    for mod in enabled:
        if not (sets := _slider_dir(ctx, mod) / "SliderSets").is_dir(): continue
        count, low = sum(p.is_file() for p in sets.iterdir()), mod.casefold()
        covered = "empty" if not count else "source_mods" if low in source_cf else "himbo" if low in himbo_cf else None
        if covered is None: uncovered.append(mod)
        rows.append({"mod": mod, "sets": count, "covered_by": covered})
    for name in sources:
        if name.casefold() in enabled_cf and (root := _slider_dir(ctx, name)).is_dir():
            try: groups_found.update(_body_xml_names(root)[1])
            except (ET.ParseError, OSError) as exc: errors.append(f"{name}: {type(exc).__name__}")
    from modops_loggates import bodyslide_uncovered_rows
    missing_groups, not_enabled = sorted(set(body.get("groups", [])) - groups_found), sorted(n for n in sources if n.casefold() not in enabled_cf)
    return {"enabled_with_sets": rows, "uncovered": uncovered, "uncovered_rows": bodyslide_uncovered_rows(ctx.mo2, uncovered),
        "missing_groups": missing_groups, "configured_not_enabled": not_enabled, "errors": errors, "himbo_status": himbo_status,
        "status": "PASS" if not (uncovered or missing_groups or errors or not_enabled) else "UNVERIFIED"}
MERGE_UNVERIFIED = ("FAILED", "UNVERIFIED", "UNOWNED_OR_TAMPERED_OUTPUT")
def e5_verdict(coverage, winners, merge_status=None): return "FAIL" if winners["status"] == "FAIL" else ("UNVERIFIED" if coverage["status"] != "PASS" or merge_status in MERGE_UNVERIFIED else "PASS")
def e5_report(ctx, body, *, himbo=None, merge_status=None, skeleton_allowed=SKELETON_ALLOWED):
    from modops_conflicts import ordered_mods
    coverage, winners = sliderset_coverage(ctx, body, himbo=himbo), loose_winner_check(ctx.mo2, ordered_mods(ctx.profile_dir), skeleton_allowed=skeleton_allowed)
    return {"schema": "modops.e5-build-winners.v1", "coverage": coverage, "winners": winners, "merge_status": merge_status, "status": e5_verdict(coverage, winners, merge_status)}
# Order of the go stages; what each tool reads is in config/tool-rules.json.
TAGS = ("plugin", "world_exterior", "npc_visual", "behavior_graph", "oar_dar_anim", "bodyslide", "parallax_pbr", "texture_dds", "lod_asset", "skse_dll",
        "config_surface", "strings_cht", "classic_mcm", "unknown_binary")
STAGES = {  # stage -> (upstream stages, impact tags); in topological order
    "loot": ((), ("plugin",)), "conflict_patch": (("loot",), ("plugin",)), "compat_patch": (("loot",), ("plugin", "oar_dar_anim")),
    "easynpc": ((), ("npc_visual",)), "bodyslide": ((), ("bodyslide",)), "pandora": ((), ("behavior_graph",)), "pgpatcher": ((), ("parallax_pbr",)),
    "grass_cache": ((), ("world_exterior",)), "texgen": ((), ("world_exterior", "lod_asset")), "dyndolod": (("texgen", "grass_cache"), ("world_exterior", "lod_asset")),
    "cht_translate": (("conflict_patch",), ("plugin", "strings_cht")), "classic_mcm": (("loot",), ("plugin", "classic_mcm")),
    "texture_qa": (("easynpc", "bodyslide", "pgpatcher"), ("texture_dds", "parallax_pbr")), "bsa_pack": (("texture_qa", "dyndolod", "pandora"), ("texture_dds", "lod_asset", "oar_dar_anim")),
    "shader_prewarm": (("bsa_pack",), ("parallax_pbr", "skse_dll", "config_surface")), "skse_audit": ((), ("skse_dll", "config_surface"))}
ARCHIVE_EXTS, PLUGIN_EXTS = (".bsa",), (".esp", ".esm", ".esl")
def norm(rel): return str(rel).replace("\\", "/").strip("/").casefold()
def topo_order(stages=None):
    stages = STAGES if stages is None else stages
    if any(d not in stages for deps, _ in stages.values() for d in deps): raise ValueError("unknown upstream stage")
    order = [s for s, (deps, _) in stages.items() if not deps]
    for i, stage in enumerate(order): order += [s for s, (deps, _) in stages.items() if stage in deps and set(deps) <= set(order[:i + 1])]  # grows while walked
    if len(order) != len(stages): raise ValueError("impact graph has a cycle")
    return order
def merge_registry_stages(stages, reg):
    dags = {tid: e["dag"] for tid, e in reg.items() if e["enabled"] and "dag" in e}
    new = {tid: (tuple(dag.get("after", ())), tuple(dag["tags"])) for tid, dag in dags.items()}
    _need(not (set(new) & set(stages)) and all(t and set(t) <= set(TAGS) for _, t in new.values()), "registry stage: duplicate id or missing/unknown impact tag")
    _need({b for dag in dags.values() for b in dag.get("before", ())} <= set(out := {**stages, **new}), "registry stage: unknown downstream stage")
    out = {s: (tuple(dict.fromkeys((*deps, *(t for t, dag in dags.items() if s in dag.get("before", ()))))), tags) for s, (deps, tags) in out.items()}
    return {s: out[s] for s in topo_order(out)} if dags else stages
STAGES = merge_registry_stages(STAGES, load_tool_registry())
def plan_incremental_tools(_prev_digests, mod_deltas, **_identity):
    """The tools of config/tool-rules.json that read one of these new or changed files; a plugin or archive counts for every tool that reads any."""
    from modops_rules import RULES
    paths = [norm(row["path"]) for rows in (mod_deltas or {}).values() for row in rows]
    def reads(rule, path):
        if "/" not in path and path.endswith(ARCHIVE_EXTS + PLUGIN_EXTS): return bool(rule.get("bsa" if path.endswith(ARCHIVE_EXTS) else "types"))
        return bool(rule.get("files")) and re.match(rule["files"], path) is not None
    return {"run": [tool for tool, rule in RULES.items() if tool != "install" and any(reads(rule, p) for p in paths)]}
# BSA packing: ESL dummy plugins for extra chunks; loose copies are deleted only after a bsa_inventory round trip.
# A file a lower-priority mod holds loose stays loose (loose beats archived).
# Read from disk by SKSE plugins, engines or MO2 tools, never archived; matched against "/" + the normalised path.
