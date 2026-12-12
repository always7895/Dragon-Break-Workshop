"""Offline build/deployment gaps: BodySlide, root receipts, prerequisite probes, the go impact graph and Stage 25 BSA packing."""
from __future__ import annotations
from modops_stability import _swap_dir, _try
import fnmatch, json, os, re, shutil, struct, subprocess, tempfile, xml.etree.ElementTree as ET
from pathlib import Path
from modops_shared import active_plugins_list, atomic_replace_bytes, enable_plugin_lines, hash_file, read_json_or, sha256_json
from modops_size import _bare, _esl_header
ROOT_NAMES = ("skse64_loader.exe", "skse64_1_7_104.dll", "d3dx9_42.dll")
BODY_RECEIPT, BODY_LOG, BODY_ADDITIONS = ".modops-bodyslide.json", ".modops-bodyslide.log", ".modops-bodyslide-additions.json"
from modops_tool_engine import manifest, modops as _modops, need as _need, require_idle
BODY_PARTS = tuple(manifest("bodyslide")["tree_parts"])
def _hash(path): return hash_file(path)
def _digest(obj): return sha256_json(obj)
def _plain(path): return (p := Path(path)).is_file() and not p.is_symlink() and not getattr(p, "is_junction", lambda: False)()
def _safe_tree(root):
    _need(root.is_dir() and not root.is_symlink() and not getattr(root, "is_junction", lambda: False)(), f"not a plain directory: {root}")
    files = {}
    for base, dirs, names in os.walk(root, followlinks=False):
        for n in dirs + names: _need(not (p := Path(base) / n).is_symlink() and not getattr(p, "is_junction", lambda: False)(), f"linked build input/output is forbidden: {p}")
        for n in names:
            _need((p := Path(base) / n).is_file(), f"not a regular file: {p}")
            _need((folded := (rel := p.relative_to(root).as_posix()).casefold()) not in files, f"case-colliding path: {rel}")
            files[folded] = (rel, p)
    return {k: files[k] for k in sorted(files)}
def _idle(): require_idle("offline build or game-root deployment")
def root_inventory(ctx, names=ROOT_NAMES):
    if ctx.game is None or not ctx.game.is_dir(): return {"status": "NO_GAME_ROOT", "files": {}}
    results = {}
    for name in names:
        _need(name in ROOT_NAMES, "unapproved game-root target")
        _need(not (path := ctx.game / name).exists() or _plain(path), f"linked/irregular game-root file: {path}")
        results[name] = {"exists": True, "sha256": _hash(path), "size": path.stat().st_size} if path.is_file() else {"exists": False, "sha256": None, "size": 0}
    return {"status": "PRESENT_ON_DISK" if all(i["exists"] for i in results.values()) else "INCOMPLETE", "runtime_loaded": "UNVERIFIED", "files": results}
def _restore_snapshot_roots_only(ctx, snapshot_dir, names):
    snap = Path(snapshot_dir)
    manifest = _modops().load_json(snap / "manifest.json")
    _need(manifest.get("schema") == "modops.minimal-snapshot.v1" and Path(manifest["roots"]["game"]).resolve() == ctx.game.resolve() and isinstance(manifest.get("records"), list), "root deployment snapshot game binding mismatch")
    _need(bool(wanted := set(names)) and not (wanted - set(ROOT_NAMES)), "unapproved root restoration names")
    payloads = {}
    for index, row in enumerate(manifest["records"]):
        if row.get("root") != "game": continue
        _need((name := row.get("rel")) in wanted and name not in payloads and not row.get("directory"), "snapshot contains unexpected game-root records")
        payload = snap / "payload" / str(index)
        if row.get("exists"):
            _need(_plain(payload) and isinstance(row.get("sha256"), str) and _hash(payload) == row["sha256"], f"snapshot root payload hash mismatch: {name}")
            payloads[name] = payload.read_bytes()
        else: payloads[name] = None
    _need(set(payloads) == wanted, "snapshot is missing one or more game-root files")
    for name in sorted(wanted):
        _need(not (dest := ctx.game / name).exists() or _plain(dest), f"unsafe root destination during rollback: {dest}")
        if (before := payloads[name]) is None: dest.unlink(missing_ok=True)
        else: atomic_replace_bytes(dest, before)
    return len(payloads)
def deploy_root(ctx, sources):
    _need(isinstance(sources, dict) and sources and not (set(sources) - set(ROOT_NAMES)), "root deployment needs a nonempty allowlisted file mapping")
    _need(ctx.game is not None and ctx.game.is_dir(), "game root is missing")
    _idle()
    observed = {}
    for name, spec in sources.items():
        _need(isinstance(spec, dict) and set(spec) == {"path", "sha256"}, f"invalid root file specification: {name}")
        path, pin = Path(spec["path"]), spec["sha256"]
        _need(path.is_absolute() and _plain(path) and re.fullmatch(r"[0-9a-f]{64}", str(pin)), f"untrusted or unpinned root source: {name}")
        _need(not path.resolve().is_relative_to(ctx.game.resolve()), "root deployment source must not be inside game root")
        _need(_hash(path) == pin, f"root source SHA256 mismatch: {name}")
        observed[name] = path
    names = sorted(observed)
    before = root_inventory(ctx, names)
    snap = _modops().snapshot(ctx, game_files=names, include_profile=False)
    receipt_path = Path(snap) / "root-deployment.json"
    receipt = {"schema": "modops.root-deployment.v1", "game": str(ctx.game.resolve()), "before": before, "after": None, "sources": {n: {"sha256": sources[n]["sha256"]} for n in names}}
    _modops().write_json(receipt_path, receipt)
    try:
        for name, path in observed.items():
            _need(_hash(path) == sources[name]["sha256"], f"source changed since preflight: {name}")
            atomic_replace_bytes(ctx.game / name, path.read_bytes())
        after = root_inventory(ctx, names)
        for name in names: _need(after["files"][name]["sha256"] == sources[name]["sha256"], f"root verification failed after deploying {name}")
        _modops().write_json(receipt_path, {**receipt, "after": after})
    except BaseException as error:
        try:
            _restore_snapshot_roots_only(ctx, snap, names)
            _need(root_inventory(ctx, names)["files"] == before["files"], "root restore did not achieve 0-diff", RuntimeError)
        except BaseException as restore_error: raise RuntimeError(f"root deployment failed ({error}); RESTORE FAILED ({restore_error})") from restore_error
        raise
    return {"status": "DEPLOYED_ON_DISK", "runtime_loaded": "UNVERIFIED", "snapshot": str(snap), "receipt": str(receipt_path), "files": after["files"]}
def restore_root_verified(ctx, snapshot_dir):
    path = Path(snapshot_dir)
    _need(path.is_dir() and path.resolve().is_relative_to(ctx.backup.resolve()), "root restore snapshot must live under configured backup root")
    receipt = _modops().load_json(path / "root-deployment.json")
    _need(receipt.get("schema") == "modops.root-deployment.v1" and receipt.get("game") == str(ctx.game.resolve()) and isinstance(receipt.get("before"), dict) and isinstance(receipt.get("after"), dict), "missing/mismatched deployment receipt")
    _need(bool(names := list(receipt["sources"])) and not (set(names) - set(ROOT_NAMES)), "unapproved root restoration targets")
    _idle()
    _need(root_inventory(ctx, names)["files"] == receipt["after"]["files"], "root changed after deployment; refusing blind restoration")
    _restore_snapshot_roots_only(ctx, path, names)
    _need(root_inventory(ctx, names)["files"] == receipt["before"]["files"], "root restoration is not 0-diff", RuntimeError)
    return {"status": "VANILLA_ROOT_0_DIFF", "restored": names, "snapshot": str(path), "runtime_loaded": "UNVERIFIED"}
def engine_stdio_probe(ctx):
    """bMaxStdIO=true is Engine Fixes' 8192-handle switch, not a numeric TOML key."""
    from modops_stability import _find_config
    path = _find_config(ctx, "SKSE/Plugins/EngineFixes.toml")
    if path is None or not _plain(path): return {"status": "MISSING", "expected_handles": 8192, "setting": "Patches.bMaxStdIO"}
    section, value = None, None
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        row = line.split("#", 1)[0].strip()
        if row.startswith("[") and row.endswith("]"): section = row[1:-1].strip().casefold()
        elif section == "patches" and (m := re.fullmatch(r"(?i)bMaxStdIO\s*=\s*(true|false)", row)):
            if value is not None: return {"status": "DUPLICATE", "file": str(path), "setting": "Patches.bMaxStdIO"}
            value = m[1].lower()
    return {"status": "ENABLED_8192_EXPECTED" if value == "true" else "DISABLED_OR_MISSING", "file": str(path),
        "sha256": _hash(path), "setting": "Patches.bMaxStdIO", "value": value, "expected_handles": 8192,
        "runtime_confirmed": False}
def address_library_probe(ctx, mod_name="Address Library for SKSE Plugins"):
    """Check matching 1.7.104 database; a 24-byte placeholder cannot pass."""
    root, expected = ctx.mo2 / "mods" / _modops().simple_name(mod_name), "versionlib-1-7-104-0.bin"
    if not root.is_dir() or root.is_symlink(): return {"status": "MISSING_MOD", "expected": expected}
    matches = list(root.rglob(expected))
    if len(matches) != 1 or not _plain(matches[0]): return {"status": "MISSING_OR_AMBIGUOUS", "expected": expected, "matches": len(matches)}
    path, size = matches[0], matches[0].stat().st_size
    return {"status": "PRESENT" if size >= 1024 else "SUSPICIOUS_TRUNCATED", "expected": expected, "file": str(path), "size": size, "sha256": _hash(path)}
def _dotnet_list(arg, runner=subprocess.run):
    try: outcome = runner(["dotnet", arg], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc: return {"status": "UNAVAILABLE", "reason": type(exc).__name__, "versions": []}
    return {"status": "OK" if outcome.returncode == 0 else "ERROR", "exit_code": outcome.returncode, "versions": [ln.strip() for ln in outcome.stdout.splitlines() if ln.strip()]}
def _vcpp_probe():
    if os.name != "nt": return {"status": "NOT_WINDOWS"}
    try:
        import winreg
        found = []
        for arch in ("x64", "x86"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes" + "\\" + arch, 0,
                    winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key: found.append({"architecture": arch,
                    "installed": winreg.QueryValueEx(key, "Installed")[0] == 1,
                    "version": str(winreg.QueryValueEx(key, "Version")[0])})
            except OSError: found.append({"architecture": arch, "installed": False, "version": None})
        return {"status": "OK" if all(p["installed"] for p in found) else "INCOMPLETE", "runtimes": found}
    except (ImportError, OSError) as exc: return {"status": "UNKNOWN", "reason": type(exc).__name__}
def prerequisites_probe(*, runner=subprocess.run):
    """Read-only inventory: .NET SDK is distinct from Desktop Runtime."""
    sdks, runtimes = _dotnet_list("--list-sdks", runner=runner), _dotnet_list("--list-runtimes", runner=runner)
    desktop = [row for row in runtimes["versions"] if row.startswith("Microsoft.WindowsDesktop.App ")]
    return {"dotnet_sdk": sdks, "dotnet_runtimes": runtimes,
        "windows_desktop_runtime": {"status": "PRESENT" if desktop else "ABSENT", "versions": desktop},
        "vcpp_redist": _vcpp_probe(), "mutations": 0}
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
    tool = ctx.mo2 / "mods" / config["tool_mod"] / "CalienteTools" / "BodySlide"
    exe = tool / "BodySlide.exe"
    _need(_plain(exe) and _hash(exe) == config["tool_sha256"], "BodySlide.exe is missing or differs from its pinned SHA256")
    _need("bodyslide.exe" in (tool_files := _safe_tree(tool)), "BodySlide tool tree has no executable")
    data, manifest = {}, {"tool": {rel: _hash(p) for rel, p in tool_files.values()}, "sources": {}, "config": config}
    for mod in config["source_mods"]:
        root, rows = ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide", {}
        for part in BODY_PARTS:
            if (directory := root / part).is_dir():
                for _, (rel, p) in _safe_tree(directory).items():
                    dest = part + "/" + rel
                    rows[dest] = {"sha256": _hash(p), "path": str(p)}
                    data[dest.casefold()] = (dest, p)
        _need(bool(rows), f"BodySlide source has no slider files: {mod}")
        manifest["sources"][mod] = {k: r["sha256"] for k, r in sorted(rows.items())}
    from modops_shared import generator_modlist_sha256
    _need(_plain(order := ctx.profile_dir / "modlist.txt"), "BodySlide requires a current MO2 modlist.txt")
    manifest["modlist_sha256"] = generator_modlist_sha256(order, config["output_mod"])
    return tool, tool_files, data, manifest, _digest(manifest)
def _body_xml_names(stage): return ({p.attrib["name"] for f in (stage / "SliderPresets").glob("*.xml") for p in ET.parse(f).getroot().iter() if p.tag == "Preset" and p.attrib.get("name")}, {g.attrib["name"] for f in (stage / "SliderGroups").glob("*.xml") for g in ET.parse(f).getroot().iter() if g.tag == "Group" and g.attrib.get("name")})
def _prepare_body_config(stage, game_data, output):
    config = stage / "Config.xml"
    _need(_plain(config), "BodySlide Config.xml is missing")
    tree = ET.parse(config)
    root = tree.getroot()
    for key, value in {"TargetGame": "4", "WarnMissingGamePath": "false", "GameDataPath": str(game_data),
        "OutputDataPath": str(output),
        "ProjectPath": str(stage)}.items(): (root.find(key) if root.find(key) is not None else ET.SubElement(root, key)).text = value
    if (paths := root.find("GameDataPaths")) is not None: (paths.find("SkyrimSpecialEdition") if paths.find("SkyrimSpecialEdition") is not None else ET.SubElement(paths, "SkyrimSpecialEdition")).text = str(game_data)
    tree.write(config, encoding="utf-8", xml_declaration=True)
def _body_output_files(output):
    files, seen = {}, set()
    for _, (rel, path) in _safe_tree(output).items():
        if rel in (BODY_RECEIPT, BODY_LOG): continue
        _need(Path(rel).suffix.casefold() in (".nif", ".tri"), f"unexpected BodySlide output file: {rel}")
        _need((key := rel.casefold()) not in seen, f"BodySlide case collision: {rel}")
        seen.add(key)
        _need(path.stat().st_size > 0, f"empty BodySlide output: {rel}")
        files[rel] = _hash(path)
    _need(any(Path(rel).suffix.casefold() == ".nif" for rel in files), "BodySlide output has 0 .nif meshes")
    return dict(sorted(files.items()))
def _body_existing(target):
    if not target.exists(): return None
    _need(target.is_dir() and not target.is_symlink() and not getattr(target, "is_junction", lambda: False)(), "BodySlide output target is not a plain directory")
    if not any(target.iterdir()): return None
    receipt = target / BODY_RECEIPT
    _need(_plain(receipt), "BodySlide output is owner-managed, not receipt-owned; refusing overwrite")
    old = _modops().load_json(receipt)
    _need(old.get("schema") == "modops.bodyslide-receipt.v1" and type(old.get("mesh_count")) is int and old["mesh_count"] > 0 and old.get("files") == _body_output_files(target) and _plain(target / BODY_LOG) and old.get("log_sha256") == _hash(target / BODY_LOG), "BodySlide output/receipt mismatch; refusing overwrite")
    return old
def _run_bodyslide_stage(temp, tool, data, config, runner=None):
    stage, game_data, output = temp / "CalienteTools" / "BodySlide", temp / "Data", temp / "output"
    shutil.copytree(tool, stage)
    for relative, source in data.values():
        dest = stage / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    presets, groups = _body_xml_names(stage)
    _need(config["preset"] in presets, f"BodySlide preset not found: {config['preset']}")
    _need(not (set(config["groups"]) - groups), "BodySlide group missing: " + ", ".join(sorted(set(config["groups"]) - groups)))
    game_data.mkdir()
    output.mkdir()
    _prepare_body_config(stage, game_data, output)
    args = [str(stage / "BodySlide.exe"), "--groupbuild", ",".join(config["groups"]), "--preset", config["preset"], "--targetdir", str(output), "--quiet"]
    if config.get("trimorphs"): args.append("--trimorphs")
    opts = {"cwd": str(stage), "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True, "timeout": config.get("timeout_seconds", 1800), "check": False}
    if os.name == "nt": opts["creationflags"] = subprocess.CREATE_NO_WINDOW
    return output, (runner or subprocess.run)(args, **opts)
def run_bodyslide(ctx, config, *, execute=False, publish=True, runner=None, evidence_path=None):
    if (config := _body_config(config)) is None: return {"status": "NOT_CONFIGURED"}
    if config.get("merge_missing"): return _run_bodyslide_merge(ctx, config, execute=execute, runner=runner)
    tool, _, data, manifest, fingerprint = _body_files(ctx, config)
    target = ctx.mo2 / "mods" / config["output_mod"]
    try: old = _body_existing(target) if publish else None
    except ValueError as exc:
        if execute: raise
        return {"status": "UNOWNED_OR_TAMPERED_OUTPUT", "note": str(exc), "modlist_sha256": manifest["modlist_sha256"]}
    if old is not None and old.get("input_fingerprint") == fingerprint: return {"status": "CURRENT",
        "receipt": str(target / BODY_RECEIPT), "mesh_count": old["mesh_count"],
        "modlist_sha256": manifest["modlist_sha256"]}
    if not execute: return {"status": "NEEDS_BUILD", "modlist_sha256": manifest["modlist_sha256"], "input_fingerprint": fingerprint}
    _idle()
    work = ctx.mo2 / "modops"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work) as tmp:
        temp = Path(tmp)
        output, result = _run_bodyslide_stage(temp, tool, data, config, runner=runner)
        (output / BODY_LOG).write_text("command: BodySlide.exe --groupbuild (pinned; --quiet)\n" f"exit_code: {result.returncode}\n" + (result.stdout or ""), encoding="utf-8", newline="\n")
        _need(result.returncode == 0, f"BodySlide CLI returned {result.returncode}; output rejected")
        files = _body_output_files(output)
        count = sum(Path(rel).suffix.casefold() == ".nif" for rel in files)
        _need(_body_files(ctx, config)[-1] == fingerprint, "BodySlide source inputs changed during generation")
        _idle()
        report = {"status": "VERIFIED_NO_PUBLISH" if not publish else "GENERATED", "exit_code": result.returncode,
            "mesh_count": count, "modlist_sha256": manifest["modlist_sha256"], "input_fingerprint": fingerprint,
            "files": files}
        if not publish:
            if evidence_path is not None: _modops().write_json(Path(evidence_path), report)
            return report
        snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
        _modops().write_json(output / BODY_RECEIPT,
            {"schema": "modops.bodyslide-receipt.v1", "input_fingerprint": fingerprint,
            "modlist_sha256": manifest["modlist_sha256"], "mesh_count": count, "files": files,
            "log_sha256": _hash(output / BODY_LOG), "tool_sha256": config["tool_sha256"], "snapshot": str(snapshot)})
        _need(old is None or _body_existing(target) == old, "BodySlide output changed before publication")
        _swap_dir(output, target, temp / "previous")
        return {**report, "receipt": str(target / BODY_RECEIPT), "snapshot": str(snapshot)}
def _target_has_nifs(target):
    return target.is_dir() and not target.is_symlink() and not getattr(target, "is_junction", lambda: False)() and any(Path(rel).suffix.casefold() == ".nif" for rel, _ in _safe_tree(target).values())
def _select_cold_groups(ctx, config):
    if "himbo" in config.get("receipt", BODY_ADDITIONS).casefold(): return list(config["groups"])
    if config.get("cold_install_groups"): return list(config["cold_install_groups"])
    if not config.get("cold_install_all_groups"): return list(config["groups"])
    from modops_conflicts import ordered_mods
    enabled, found = {n.casefold() for n in ordered_mods(ctx.profile_dir)}, set()
    for mod in config["source_mods"]:
        if mod.casefold() in enabled and (root := ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide").is_dir():
            found.update(g for g in _body_xml_names(root)[1] if isinstance(g, str) and g and not any(c in g for c in "\n\r;,|"))
    return sorted(found) if found else list(config["groups"])
def _merge_current(target, receipt, fingerprint):
    return False if receipt.get('schema') != 'modops.bodyslide-additions.v1' or receipt.get('input_fingerprint') != fingerprint or (not isinstance(receipt.get('files'), dict)) or receipt.get('owner_stale') or (not _target_has_nifs(target)) else all((_plain(target.joinpath(*rel.split('/'))) and _hash(target.joinpath(*rel.split('/'))) == d for rel, d in receipt['files'].items()))
def _run_bodyslide_merge(ctx, config, *, execute, runner=None):
    tool, _, data, base_manifest, _ = _body_files(ctx, config)
    target, had_target = ctx.mo2 / "mods" / config["output_mod"], False
    try:
        _need(not target.exists() or (target.is_dir() and not target.is_symlink() and not getattr(target, "is_junction", lambda: False)()), "BodySlide output target is not a plain directory")
        had_target = target.exists()
        tree = _safe_tree(target) if had_target else {}
        has_nifs = any(Path(rel).suffix.casefold() == ".nif" for rel, _ in tree.values())
        receipt_path = target / config.get("receipt", BODY_ADDITIONS)
        receipt = r if _plain(receipt_path) and isinstance(r := read_json_or(receipt_path, {}), dict) else {}
        recorded = r if isinstance(r := receipt.get("source_fingerprints"), dict) else {}
        known = receipt.get("schema") == "modops.bodyslide-additions.v1"
        cold = (not has_nifs) or bool(known and receipt.get("cold_install"))
        active_cfg = {**config, "groups": _select_cold_groups(ctx, config)} if cold else config
        manifest = {k: v for k, v in {**base_manifest, "config": active_cfg}.items() if k != "modlist_sha256"}
        fingerprint = _digest(manifest)
        source_fp = {mod: _digest(rows) for mod, rows in manifest["sources"].items()}
        changed = sorted(mod for mod in source_fp if known and recorded.get(mod) != source_fp[mod])
        if has_nifs and _merge_current(target, receipt, fingerprint):
            _clear_body_failure_evidence(ctx)
            return {"status": "CURRENT", "mesh_count": 0, "added_count": 0, "receipt": str(receipt_path), **({"cold_install": True} if cold else {})}
        if not execute: return {"status": "NEEDS_BUILD", "input_fingerprint": fingerprint, **({"cold_install": True} if cold else {})}
        _idle()
        work = ctx.mo2 / "modops"
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work) as tmp:
            output, result = _run_bodyslide_stage(Path(tmp), tool, data, active_cfg, runner=runner)
            _need(result.returncode == 0, f"BodySlide CLI returned {result.returncode}; output rejected")
            files, tree = _body_output_files(output), (_safe_tree(target) if target.is_dir() else {})
            previous = receipt.get("files", {}) if isinstance(receipt.get("files"), dict) else {}
            prev_cf, files_cf = {k.casefold(): (k, v) for k, v in previous.items()}, {k.casefold() for k in files}
            added = {rel: d for rel, d in files.items() if rel.casefold() not in tree}
            rebuilt = {rel: d for rel, d in files.items() if rel not in added and rel.casefold() in prev_cf and (prev_cf[rel.casefold()][1] != d or _hash(tree[rel.casefold()][1]) != d)}
            owner_stale = [rel for rel, d in files.items() if changed and rel not in added and rel.casefold() not in prev_cf and _hash(tree[rel.casefold()][1]) != d]
            obsolete = sorted(rel for rel in previous if rel.casefold() not in files_cf and _plain(target.joinpath(*rel.split("/"))))
            snapshot = None
            try:
                if added or rebuilt or obsolete:
                    snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
                    target.mkdir(parents=True, exist_ok=True)
                    for rel in list(added) + list(rebuilt):
                        (dest := target.joinpath(*rel.split("/"))).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(output.joinpath(*rel.split("/")), dest)
                    for rel in obsolete: target.joinpath(*rel.split("/")).unlink()
                advanced = recorded if owner_stale else source_fp
                kept = {rel: d for rel, d in files.items() if rel in added or rel.casefold() in prev_cf}
                if target.is_dir(): _modops().write_json(receipt_path,
                    {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": fingerprint,
                    "preset": active_cfg["preset"], "groups": list(active_cfg["groups"]),
                    **({"cold_install": True} if cold else {}), "files": dict(sorted(kept.items())),
                    "source_fingerprints": dict(sorted(advanced.items())), "rebuilt": sorted(rebuilt),
                    "removed": obsolete, "owner_stale": sorted(owner_stale),
                    "snapshot": str(snapshot) if snapshot else None})
            except BaseException:
                if not had_target and target.is_dir(): shutil.rmtree(target, ignore_errors=True)
                raise
            _clear_body_failure_evidence(ctx)
            res = {"status": "GENERATED" if (added or rebuilt or obsolete) else "CURRENT",
                "mesh_count": sum(Path(r).suffix.casefold() == ".nif" for r in files), "added_count": len(added),
                "rebuilt_count": len(rebuilt), "removed_count": len(obsolete), "changed_sources": changed,
                "receipt": str(receipt_path), **({"cold_install": True} if cold else {})}
            if owner_stale: res.update(status="UNVERIFIED", owner_stale=sorted(owner_stale), reason="source changed; owner-managed outputs not rebuilt: " + ", ".join(sorted(owner_stale)[:20]))
            return res
    except (ValueError, OSError, ET.ParseError, subprocess.SubprocessError) as exc:
        if not execute: raise
        if isinstance(exc, subprocess.SubprocessError):
            reason = "SUBPROCESS_TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else type(exc).__name__
            _write_body_failure_evidence(ctx, config, reason, str(exc))
            return {"status": "FAILED", "reason": f"{reason}: {exc}", "mesh_count": 0, "added_count": 0}
        return {"status": "UNVERIFIED", "reason": f"{type(exc).__name__}: {exc}", "mesh_count": 0, "added_count": 0}
def _clear_body_failure_evidence(ctx): _try(lambda: (ctx.mo2 / 'modops' / 'bodyslide-merge-failed.json').unlink(missing_ok=True), None, OSError)
def _write_body_failure_evidence(ctx, config, reason, detail): _try(lambda: ((p := ctx.mo2 / "modops" / "bodyslide-merge-failed.json").parent.mkdir(parents=True, exist_ok=True) or _modops().write_json(p, {"status": "FAILED", "reason": reason, "detail": detail, "output_mod": config.get("output_mod"), "preset": config.get("preset"), "timeout_seconds": config.get("timeout_seconds", 1800)})), None, OSError)
SKELETON_FILES = ("meshes/actors/character/character assets/skeleton.nif",
    "meshes/actors/character/character assets/skeletonbeast.nif",
    "meshes/actors/character/character assets female/skeleton_female.nif",
    "meshes/actors/character/character assets female/skeletonbeast_female.nif",
    "meshes/actors/character/_1stperson/skeleton.nif")
SKELETON_REQUIRED, SKELETON_ALLOWED, BEHAVIOUR_OWNER, BEHAVIOUR_MASTER = (SKELETON_FILES[0], SKELETON_FILES[2]), ("XP32 Maximum Skeleton Special Extended - XPMSSE",), "Pandora Output", "0_master.hkx"
def _is_behaviour(relative): return (low := relative.casefold()).startswith("meshes/actors/") and ((low.endswith(".hkx") and "/behaviors/" in low) or low.endswith("/" + BEHAVIOUR_MASTER))
def loose_winner_check(mo2, ordered, *, skeleton_allowed=SKELETON_ALLOWED, behaviour_owner=BEHAVIOUR_OWNER):
    from modops_conflicts import scan_files
    mods, allowed, conflicts = Path(mo2) / "mods", {n.casefold() for n in skeleton_allowed}, scan_files(Path(mo2) / "mods", list(ordered))
    by_key = {r["file"].casefold(): r for r in conflicts}
    skeleton = [{"file": rel, "winner": None, "owners": [], "status": "FAIL",
        "reason": "no loose provider for required skeleton"} if not (owners := (hit["losers"] + [hit["winner"]]) if (hit := by_key.get(rel.casefold())) else [n for n in ordered if (mods / n / rel).is_file()]) else {"file": rel, "winner": owners[-1], "owners": owners, "status": "PASS" if owners[-1].casefold() in allowed else "FAIL"} for rel in SKELETON_FILES if by_key.get(rel.casefold()) or [n for n in ordered if (mods / n / rel).is_file()] or rel in SKELETON_REQUIRED]
    behaviour = [{"file": hit["file"], "winner": hit["winner"], "losers": hit["losers"],
        "status": "PASS" if hit["winner"].casefold() == behaviour_owner.casefold() else "FAIL"} for hit in conflicts if _is_behaviour(hit["file"])]
    return {"skeleton": skeleton, "behaviour": behaviour, "behaviour_conflicts": len(behaviour),
        "failures": [r for r in skeleton + behaviour if r["status"] == "FAIL"],
        "status": "FAIL" if any(r["status"] == "FAIL" for r in skeleton + behaviour) else "PASS"}
def sliderset_coverage(ctx, body, *, himbo=None):
    from modops_conflicts import ordered_mods
    mods, enabled, sources = ctx.mo2 / "mods", ordered_mods(ctx.profile_dir), [str(n) for n in body.get("source_mods", [])]
    himbo_status, himbo_sources = None, []
    if isinstance(himbo, dict) and himbo.get("enabled"):
        picked = __import__("modops_autogen").resolve_himbo(ctx, body, himbo)
        himbo_status, himbo_sources = picked["status"], list(picked.get("source_mods", [])) if picked["status"] == "OK" else []
    source_cf, himbo_cf, rows, uncovered, groups_found, errors = {n.casefold() for n in sources}, {n.casefold() for n in himbo_sources}, [], [], set(), []
    for mod in enabled:
        if not (sets := mods / mod / "CalienteTools" / "BodySlide" / "SliderSets").is_dir(): continue
        if not (count := sum(1 for p in sets.iterdir() if p.is_file())): rows.append({"mod": mod, "sets": 0, "covered_by": "empty"})
        else:
            if (covered := "source_mods" if mod.casefold() in source_cf else ("himbo" if mod.casefold() in himbo_cf else None)) is None: uncovered.append(mod)
            rows.append({"mod": mod, "sets": count, "covered_by": covered})
    enabled_cf = {n.casefold() for n in enabled}
    for name in sources:
        if name.casefold() in enabled_cf and (root := mods / name / "CalienteTools" / "BodySlide").is_dir():
            try: groups_found.update(_body_xml_names(root)[1])
            except (ET.ParseError, OSError) as exc: errors.append(f"{name}: {type(exc).__name__}")
    missing_groups, not_enabled = sorted(set(body.get("groups", [])) - groups_found), sorted(n for n in sources if n.casefold() not in enabled_cf)
    return {"enabled_with_sets": rows, "uncovered": uncovered, "missing_groups": missing_groups,
        "configured_not_enabled": not_enabled, "errors": errors, "himbo_status": himbo_status,
        "status": "PASS" if not (uncovered or missing_groups or errors or not_enabled) else "UNVERIFIED"}
MERGE_UNVERIFIED = ("FAILED", "UNVERIFIED", "UNOWNED_OR_TAMPERED_OUTPUT")
def e5_verdict(coverage, winners, merge_status=None): return "FAIL" if winners["status"] == "FAIL" else ("UNVERIFIED" if coverage["status"] != "PASS" or merge_status in MERGE_UNVERIFIED else "PASS")
def e5_report(ctx, body, *, himbo=None, merge_status=None, skeleton_allowed=SKELETON_ALLOWED):
    from modops_conflicts import ordered_mods
    coverage, winners = sliderset_coverage(ctx, body, himbo=himbo), loose_winner_check(ctx.mo2, ordered_mods(ctx.profile_dir), skeleton_allowed=skeleton_allowed)
    return {"schema": "modops.e5-build-winners.v1", "coverage": coverage, "winners": winners, "merge_status": merge_status, "status": e5_verdict(coverage, winners, merge_status)}
def build_pipeline_status(ctx, config, *, execute=False, publish=True, evidence_path=None):
    config = config if isinstance(config, dict) else {}
    synthesis = _modops().load_json(ctx.catalogue).get("synthesis", {}) if ctx.catalogue.is_file() else {}
    return {"schema": "modops.build-pipeline.v1", "root": root_inventory(ctx),
        "address_library": address_library_probe(ctx), "engine_fixes": engine_stdio_probe(ctx),
        "prerequisites": prerequisites_probe(),
        "bodyslide": run_bodyslide(ctx, config.get("bodyslide"), execute=execute, publish=publish,
        evidence_path=evidence_path),
        "synthesis": {"status": "LOCKED_READY" if _modops()._synthesis_configured(synthesis) else "NOT_CONFIGURED",
        "patchers": sorted(synthesis.get("patchers", {})) if isinstance(synthesis, dict) else []},
        "grass": {"status": "SEPARATE_OFFLINE_GATE", "command": "grass --execute", "runtime_loaded": "UNVERIFIED"}}
# Impact graph (Merkle DAG): rerun only the go stages a mod change can affect; unknown content reruns every stage (over-run, never false-skip).
TAGS = ("plugin", "world_exterior", "npc_visual", "behavior_graph", "oar_dar_anim", "bodyslide", "parallax_pbr", "texture_dds", "lod_asset", "skse_dll",
        "config_surface", "strings_cht", "classic_mcm", "unknown_binary")
STAGES = {  # stage -> (upstream stages, impact tags read directly); dict order is a valid topo order
    "loot": ((), ("plugin",)), "conflict_patch": (("loot",), ("plugin",)), "compat_patch": (("loot",), ("plugin", "oar_dar_anim")),
    "easynpc": ((), ("npc_visual",)), "bodyslide": ((), ("bodyslide",)), "pandora": ((), ("behavior_graph",)), "pgpatcher": ((), ("parallax_pbr",)),
    "grass_cache": ((), ("world_exterior",)), "texgen": ((), ("world_exterior", "lod_asset")), "dyndolod": (("texgen", "grass_cache"), ("world_exterior", "lod_asset")),
    "cht_translate": (("conflict_patch",), ("plugin", "strings_cht")), "classic_mcm": (("loot",), ("plugin", "classic_mcm")),
    "texture_qa": (("easynpc", "bodyslide", "pgpatcher"), ("texture_dds", "parallax_pbr")), "bsa_pack": (("texture_qa", "dyndolod", "pandora"), ("texture_dds", "lod_asset", "oar_dar_anim")),
    "shader_prewarm": (("bsa_pack",), ("parallax_pbr", "skse_dll", "config_surface")), "skse_audit": ((), ("skse_dll", "config_surface"))}
WORLD_SIGS, NPC_SIGS = {"WRLD", "LAND", "LTEX", "GRAS", "TREE", "STAT", "SCOL", "MSTT", "CELL_EXT"}, {"NPC_", "HDPT", "RACE", "ARMA", "TXST"}
PBR_RE, LOD_RE = re.compile(r"(_p|_rmaos|_cnr)\.dds$|^textures/pbr/"), re.compile(r"(^|/)(lod|lodsettings|terrain|dyndolod)/|_lod(_\d)?\.(nif|dds)$")
DOC_EXTS, HEX64, TOOL_KEYS = (".md", ".png", ".jpg", ".jpeg", ".url", ".html", ".pdf", ".docx"), re.compile(r"[0-9a-f]{64}"), ("tool_binary_sha256", "cli_args_hash", "engine_schema_version")
ARCHIVE_EXTS, PLUGIN_EXTS, PLUGIN_FORMATS, DLL_FORMATS = (".bsa",), (".esp", ".esm", ".esl"), {"tes4-1.7", "tes4-1.71"}, {"pe64"}
RECORD_EDGES = {"TXST": {"parallax_pbr", "texture_dds"}, "CELL": {"world_exterior", "lod_asset"},
    "WRLD": {"world_exterior", "lod_asset"}}
SKSE_DYNAMIC = ((re.compile(r"_distr\.ini$"), {"plugin", "npc_visual"}), (re.compile(r"_swap\.ini$"), {"plugin", "world_exterior"}),  # SPID, Base Object Swapper
                (re.compile(r"_kid\.ini$"), {"plugin"}), (re.compile(r"openanimationreplacer/.*\.json$"), {"oar_dar_anim"}))  # Keyword Item Distributor, OAR
def norm(rel): return str(rel).replace("\\", "/").strip("/").casefold()
def topo_order(stages=STAGES):
    """Kahn order; raises ValueError on a cycle or an unknown upstream stage."""
    if any(d not in stages for deps, _ in stages.values() for d in deps): raise ValueError("unknown upstream stage")
    indeg = {s: len(deps) for s, (deps, _) in stages.items()}
    ready, order = [s for s in stages if not indeg[s]], []
    while ready:
        order.append(stage := ready.pop(0))
        for s, (deps, _) in stages.items():
            if stage in deps:
                indeg[s] -= 1
                if not indeg[s]: ready.append(s)
    if len(order) != len(stages): raise ValueError("impact graph has a cycle")
    return order
def classify_entry(entry):
    """Impact tags of one changed file; `records=None` on a plugin means facets unknown, a BSA is classified by its file table."""
    name = (path := norm(entry["path"])).rsplit("/", 1)[-1]
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if path.startswith("fomod/") or ext in DOC_EXTS or name.startswith("readme"): return frozenset()
    if ext in ARCHIVE_EXTS: return frozenset().union(*map(classify_entry, table)) if (table := entry.get("bsa_files")) and isinstance(table, list) else frozenset({"unknown_binary"})
    if ext in PLUGIN_EXTS:
        if entry.get("format", "tes4-1.71") not in PLUGIN_FORMATS: return frozenset({"unknown_binary"})
        if (records := entry.get("records")) is None: return frozenset({"plugin", "world_exterior", "npc_visual"})
        sigs = {str(r).upper() for r in records}
        return frozenset({"plugin"} | ({"world_exterior"} if sigs & WORLD_SIGS else set()) | ({"npc_visual"} if sigs & NPC_SIGS else set()) | set().union(*(RECORD_EDGES.get(s, set()) for s in sigs)))
    if ext == ".dll" and entry.get("format") not in DLL_FORMATS: return frozenset({"unknown_binary"})
    for rule, tags in SKSE_DYNAMIC:
        if rule.search(path): return frozenset(tags)
    if "openanimationreplacer/" in path or "dynamicanimationreplacer/" in path: return frozenset({"oar_dar_anim"})
    if "/facegendata/" in path: return frozenset({"npc_visual"})
    if path.startswith("calientetools/bodyslide/"): return frozenset({"bodyslide"})
    if ext == ".hkx" or path.startswith(("pandora_engine/", "nemesis_engine/")) or re.search(r"fnis_.*_list\.txt$", path): return frozenset({"behavior_graph"})
    if path.startswith("skse/plugins/") and ext == ".dll": return frozenset({"skse_dll"})
    if path.startswith(("interface/translations/", "strings/")): return frozenset({"strings_cht"})
    if ext == ".pex" and re.search(r"mcm|config", name): return frozenset({"classic_mcm"})
    if ext in (".pex", ".psc", ".seq"): return frozenset({"plugin"})
    if ext in (".ini", ".toml", ".json", ".yaml"): return frozenset({"config_surface"})
    if LOD_RE.search(path): return frozenset({"lod_asset"})
    if ext == ".dds": return frozenset({"parallax_pbr" if PBR_RE.search(path) else "texture_dds"})
    return frozenset({"parallax_pbr" if ext in (".nif", ".tri") else "unknown_binary"})  # meshes feed PGPatcher and texture QA like PBR textures
def _content(entry):  # an archive's leaf hash covers its own bytes and its whole internal file table
    return entry.get("hash") if not isinstance(table := entry.get("bsa_files"), list) else _digest([entry.get("hash"), sorted((norm(f["path"]), f.get("hash")) for f in table)])
def _leaves(mods, manifest=()):
    """stage -> sorted rows whose tags the stage reads: changed files, then VFS winners."""
    out = {s: [] for s in STAGES}
    def route(row, tags):
        for stage, (_, reads) in STAGES.items():
            if "unknown_binary" in tags or tags & set(reads): out[stage].append(row)
    for mod in sorted(mods):
        for entry in mods[mod]: route((str(mod), norm(entry["path"]), _content(entry),
            sorted(tags := classify_entry(entry))), tags)
    for row in manifest: route(["vfs", *row], classify_entry({"path": row[0]}))
    return {s: sorted(rows, key=json.dumps) for s, rows in out.items()}
def vfs_winner_manifest(mo2, profile_dir, game=None, **kw):
    """Sorted (vfs path, winning source, size:mtime of the winning file or archive, is_loose) from modops_vfs_engine.vfs_winners, overwrite/ included."""
    from modops_vfs_engine import long_path, vfs_winners  # shortcut: a stat key, not a content hash; switch to hashes once a hashed file index exists
    def key(path):
        try: return "{0.st_size}:{0.st_mtime_ns}".format(os.stat(long_path(path)))
        except OSError as exc: return f"UNREADABLE:{type(exc).__name__}"  # a vanished or locked winner still changes the digest
    return sorted((k, r["source"], key(r["path"]), r["tier"] == "loose") for k, r in vfs_winners(mo2, profile_dir, game, **kw).items())
def _tool_key(tools, stage):
    spec = tools.get(stage) if isinstance(tools, dict) else None
    ok = isinstance(spec, dict) and all(HEX64.fullmatch(str(spec.get(k))) for k in TOOL_KEYS[:2]) and type(spec.get(TOOL_KEYS[2])) is int and spec[TOOL_KEYS[2]] >= 1
    return [spec[k] for k in TOOL_KEYS] if ok else None
def _tools_or_fail(tools):
    if (bad := [s for s in STAGES if _tool_key(tools, s) is None]): raise ValueError(f"TOOL_IDENTITY_INVALID: {bad}")
def compute_stage_digests(mods, tools, manifest=()):
    """Full-state Merkle digests: leaves, VFS winners, tool key and upstream digests."""
    _tools_or_fail(tools)
    leaves, digests = _leaves(mods, manifest), {}
    for stage in topo_order(): digests[stage] = _digest([stage, leaves[stage],
        [digests[d] for d in STAGES[stage][0]], _tool_key(tools, stage)])
    return digests
def _why(stage, old, rows, ups, force, tool_moved):
    if stage in force: return "forced"
    if old is None: return "no_prior_digest"
    if not (isinstance(old, str) and HEX64.fullmatch(old)): return "corrupt_prior_digest"
    if tool_moved: return "tool_changed"
    if rows: return "changed:" + ",".join(sorted({t for row in rows for t in row[3]}))
    return "upstream:" + ",".join(ups) if ups else None
def plan_incremental_tools(prev_digests, mod_deltas, force_stages=(), *, tools, prev_tools):
    """{run, skip, reasons, next_digests}; a skipped stage keeps its prior digest. A stage whose tool key differs from prev_tools (or has none recorded) reruns."""
    if (unknown := set(force_stages) - set(STAGES)): raise ValueError(f"unknown force stages: {sorted(unknown)}")
    _tools_or_fail(tools)
    prev = prev_digests if isinstance(prev_digests, dict) else {}
    leaves, run, skip, reasons, nxt = _leaves(mod_deltas or {}), [], [], {}, {}
    for stage in topo_order():
        deps, old, key = STAGES[stage][0], prev.get(stage), _tool_key(tools, stage)
        reasons[stage] = (why := _why(stage, old, leaves[stage], [d for d in deps if d in run],
            force_stages, key != _tool_key(prev_tools, stage))) or "unchanged"
        if why is None:
            skip.append(stage)
            nxt[stage] = old
        else:
            run.append(stage)
            nxt[stage] = _digest([stage,
                old if why not in ("no_prior_digest", "corrupt_prior_digest") else "",
                leaves[stage], [nxt[d] for d in deps], key])
    return {"run": run, "skip": skip, "reasons": reasons, "next_digests": nxt}
# Stage 25 BSA packing (tiers 2000-3000, USVFS nodes < 350,000): 1.90 GiB chunks, ESL dummy plugins for extra chunks, loose copies deleted only
# after a bsa_inventory round trip; a file a lower-priority mod holds loose stays loose (loose beats archived).
BSA_CAP, LIGHT_MAX = 1_900 * 2**30 // 1_000, 3800  # 1.90 GiB: margin under the 2 GiB SSE archive limit
PER_FILE = 64  # shortcut: record+name overhead estimate; use the packer's real size if a chunk nears BSA_CAP
# Read from disk by SKSE plugins, engines or MO2 tools, never archived; matched against "/" + the normalised path.
LOOSE_GLOBS = ("/skse/*", "/netscriptframework/*", "/nemesis_engine/*", "/pandora/*", "/pandora_behaviour_engine/*", "/calientetools/*", "/mcm/*", "/mcmrecorder/*",
               "/shaders/*", "*/openanimationreplacer/*", "*/dynamicanimationreplacer/*", "/meshes/actors/character/facegendata/*", "/textures/actors/character/facegendata/*",
               "*_distr.ini", "*_swap.ini", "*_kid.ini", "*.dll", "*.exe", "*.ini", "*.toml", "*.json", "*.esp", "*.esm", "*.esl", "*.tri", "*.hkx", "*.bsa", "*.mohidden")
UNCOMPRESSED_EXT, PACK_DIRS = (".fuz", ".xwm", ".wav", ".strings", ".dlstrings", ".ilstrings"), ("meshes/", "scripts/", "interface/", "sound/", "music/", "strings/", "seq/")
def classify(rel):
    """'loose', 'textures' or 'main' for one mod-relative path."""
    p = norm(rel)
    if any(fnmatch.fnmatchcase("/" + p, g) for g in LOOSE_GLOBS): return "loose"
    return "textures" if p.startswith("textures/") else "main" if p.startswith(PACK_DIRS) else "loose"
def needs_raw(rel): return norm(rel).endswith(UNCOMPRESSED_EXT)  # audio and string tables must be stored uncompressed or the engine reads garbage
def bin_pack(files, cap=BSA_CAP):
    """First-fit decreasing over (size desc, path); deterministic. files: [(rel, size)]."""
    bins = []
    for rel, size in sorted(files, key=lambda f: (-f[1], norm(f[0]))):
        if (cost := size + PER_FILE + len(rel)) > cap: raise ValueError(f"{rel}: {size} bytes cannot fit a 1.90 GiB archive")
        if (target := next((b for b in bins if b["bytes"] + cost <= cap), None)) is None: bins.append(target := {"bytes": 0, "files": []})
        target["bytes"] += cost
        target["files"].append(rel)
    return [sorted(b["files"], key=norm) for b in bins]
def esl_dummy(author="Dragon Break Workshop"):
    """Minimal SSE TES4 header: HEDR 1.71, 0 records, ESL flag 0x200, CNAM author."""
    cnam = author.encode("ascii") + b"\0"
    data = b"HEDR" + struct.pack("<HfiI", 12, 1.71, 0, 0x800) + b"CNAM" + struct.pack("<H", len(cnam)) + cnam
    return b"TES4" + struct.pack("<IIIIHH", len(data), 0x200, 0, 0, 44, 0) + data
def plan_mod(files, *, mod_name, current_light_count, lower_loose):
    """files: [(rel, size)]; lower_loose: loose paths of lower-priority mods as listed on disk (an MO2-hidden 'x.nif.mohidden'
    never equals 'x.nif', so it does not count). Returns PLANNED or a fail-closed reason."""
    plugins = sorted((r for r, _ in files if "/" not in norm(r) and norm(r).endswith(PLUGIN_EXTS)), key=norm)
    base, lower, groups, kept = plugins[0].rsplit(".", 1)[0] if plugins else mod_name, {norm(r) for r in lower_loose}, {"textures": [], "main": [], "loose": []}, []
    for rel, size in files:
        if (kind := classify(rel)) != "loose" and norm(rel) in lower:
            kind = "loose"
            kept.append(rel)
        groups[kind].append((rel, size))
    plan = {"status": "NOTHING_TO_PACK", "base": base, "archives": [], "dummies": [],
        "loose": sorted((r for r, _ in groups.pop("loose")), key=norm),
        "winner_kept_loose": sorted(kept, key=norm)}
    try: chunks = {k: bin_pack(v) for k, v in groups.items()}
    except ValueError as exc: return {**plan, "status": "FILE_TOO_LARGE", "reason": str(exc)}
    for kind, suffix in (("textures", " - Textures.bsa"), ("main", ".bsa")):
        for i, chunk in enumerate(chunks[kind]):
            stem = base if i == 0 else f"{base} - Pack{i}"
            plan["archives"].append({"name": stem + suffix, "files": chunk, "stem": stem,
                "compress": not any(map(needs_raw, chunk))})
    plan["dummies"] = [s + ".esp" for s in sorted({a["stem"] for a in plan["archives"]}, key=norm) if s != base or not plugins]
    if not plan["archives"]: return plan
    taken = {norm(r) for r, _ in files}
    if (clash := [n for n in [a["name"] for a in plan["archives"]] + plan["dummies"] if norm(n) in taken]): return {**plan, "status": "NAME_COLLISION", "reason": ", ".join(clash)}
    if current_light_count + len(plan["dummies"]) > LIGHT_MAX: return {**plan,
        "status": "LIGHT_LIMIT_EXCEEDED",
        "reason": f"{current_light_count} + {len(plan['dummies'])} > {LIGHT_MAX}"}
    return {**plan, "status": "PLANNED"}
def roundtrip_gaps(arch, rows):
    """Files missing from the archive, or stored compressed when they must be raw."""
    got = {norm(row["name"]): row for row in rows}
    return sorted([norm(f) for f in arch["files"] if norm(f) not in got] + [norm(f) for f in arch["files"] if norm(f) in got and needs_raw(f) and got[norm(f)].get("compressed") is not False])
def plan_and_pack(mod_dir, *, mod_name, current_light_count, lower_loose, list_files,
    require_packer, snapshot, run_packer, bsa_inventory, write_bytes, delete_file, restore):
    """Injected: require_packer() -> pinned, SHA-256-verified packer path (toolpins.require); run_packer(packer, mod_dir, name, files, compress=bool)
    -> archive path; bsa_inventory(path) -> rows with 'name' and 'compressed'; restore(token) undoes everything written since snapshot(mod_dir)."""
    if (plan := plan_mod(list_files(mod_dir), mod_name=mod_name, lower_loose=lower_loose,
        current_light_count=current_light_count))["status"] != "PLANNED": return plan
    try: packer = require_packer()
    except Exception as exc: return {**plan, "status": "PACKER_UNVERIFIED", "reason": str(exc)}
    token = snapshot(mod_dir)
    try:
        for arch in plan["archives"]:
            if (gaps := roundtrip_gaps(arch,
                bsa_inventory(run_packer(packer, mod_dir, arch["name"], arch["files"], compress=arch["compress"])))):
                restore(token)
                return {**plan, "status": "ROUNDTRIP_MISMATCH",
                    "reason": f"{arch['name']} lacks {len(gaps)}: {gaps[:5]}"}
        for name in plan["dummies"]: write_bytes(mod_dir, name, esl_dummy())
        for rel in (rel for arch in plan["archives"] for rel in arch["files"]): delete_file(mod_dir, rel)
    except Exception as exc:
        restore(token)
        return {**plan, "status": "PACK_FAILED", "reason": f"{type(exc).__name__}: {exc}"}
    return {**plan, "status": "PACKED", "snapshot": token}
def find_bsarch(ctx, *, environ=None):
    """Return pinned BSArch64.exe from MODOPS_BSARCH_EXE, ctx.tools, or ctx.mo2/tools."""
    import modops_toolpins as tp
    if (ov := tp.env_override("bsarch", environ)) is not None: return ov
    cands = ([Path(ctx.tools) / "xEdit-4.1.5f" / "BSArch64.exe"] if getattr(ctx, "tools", None) else []) + [
        Path(ctx.mo2) / "tools" / "xEdit-4.1.5f" / "BSArch64.exe"]
    return tp.require("bsarch", next((p for p in cands if p.exists()), cands[0]))
def bsa_inventory_pack(path):
    """bsa_inventory plus derived 'compressed' boolean matching TES4/TES5 BSA flags."""
    from modops_vfs_engine import bsa_inventory
    return [{**r, "compressed": bool(r["flags"] & 4) ^ bool(r["length"] & 0x40000000)} for r in bsa_inventory(path)]
def run_bsarch_pack(packer, mod_dir, archive_name, members, *, compress, runner=subprocess.run, timeout=1800):
    """Stage selected members only, pack via BSArch64.exe -sse -mt [-z], and move into mod_dir."""
    root = Path(mod_dir)
    _need(root.is_dir() and not root.is_symlink() and not getattr(root, "is_junction", lambda: False)(), f"mod folder must be plain: {root}")
    _need(_bare(archive_name), f"unsafe BSA name: {archive_name!r}")
    dest = (root := root.resolve()) / archive_name
    with tempfile.TemporaryDirectory(prefix="bsarch-stage-", dir=root.parent, ignore_cleanup_errors=True) as tmp:
        stage, out_dir = Path(tmp) / "stage", Path(tmp) / "out"
        stage.mkdir(), out_dir.mkdir()
        out_bsa = out_dir / archive_name
        for rel in members:
            src = root.joinpath(*rel.split("/"))
            _need(_plain(src) and src.resolve().is_relative_to(root), f"unsafe BSA source: {rel}")
            (dst := stage.joinpath(*rel.split("/"))).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        cmd = [str(packer), "pack", str(stage), str(out_bsa), "-sse", "-mt"] + (["-z"] if compress else [])
        opts = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": timeout, "check": False}
        if os.name == "nt": opts["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = runner(cmd, **opts)
        _need(res.returncode == 0 and out_bsa.is_file() and out_bsa.stat().st_size > 0, f"BSArch64 pack {archive_name} failed (rc={res.returncode}): {(res.stdout or '')[:200]}")
        def put():
            if dest.exists(): os.chmod(dest, 0o666)  # clears read-only; _retry_locked rides out AV scan locks
            os.replace(out_bsa, dest)
        _modops()._retry_locked(put)
    return dest
def _delete_and_prune(mod_dir, rel):
    root, target = Path(mod_dir).resolve(), Path(mod_dir).joinpath(*rel.split("/"))
    _need(_plain(target) and target.resolve().is_relative_to(root), f"unsafe loose file removal: {rel}")
    _modops()._retry_locked(lambda: (os.chmod(target, 0o666), target.unlink()))  # read-only flag, AV scan lock
    cur = target.parent
    while cur.resolve() != root:
        try: cur.rmdir()
        except OSError: break
        cur = cur.parent
def _activate_dummies(profile_dir, dummies): return enable_plugin_lines(profile_dir, dummies) if dummies else []
def execute_pack_bsa(ctx, mod_name=None, *, auto=False, min_loose=500, execute=False, runner=subprocess.run, packer_finder=None):
    """Plan or execute Stage 25 BSA packing via pinned BSArch64 with roundtrip check and rollback."""
    from modops_vfs_engine import ordered_mods, plugin_paths, scan_loose
    _need(bool(mod_name) != bool(auto), "specify either mod_name or auto=True")
    order, cap = ordered_mods(ctx.profile_dir), read_json_or(Path(ctx.profile_dir) / "modops-capacity.json") or {}
    vis = {} if (light_val := (cap.get("counts") or {}).get("light")) is not None else plugin_paths(Path(ctx.mo2), Path(ctx.game) if getattr(ctx, "game", None) else None, order)
    light = int(light_val) if light_val is not None else sum(1 for p in active_plugins_list(ctx.profile_dir) if p.casefold().endswith(".esl") or _esl_header((vis.get(p.casefold()) or {}).get("path", "")))
    finder = packer_finder or (lambda c: find_bsarch(c))
    try: pinfo = {"packer_status": "PINNED", "packer": str(finder(ctx))}
    except Exception as exc: pinfo = {"packer_status": "UNVERIFIED", "packer_error": str(exc)}
    skip = {"bodyslide output", "pandora output", "pgpatcher output", "easynpc output", "dyndolod output", "texgen output", "xlodgen terrain output", "grass cache"}
    is_plain_dir = lambda p: p.is_dir() and not p.is_symlink() and not getattr(p, "is_junction", lambda: False)()
    scanned = {}
    def mod_files(name):
        if name not in scanned:
            md = Path(ctx.mo2) / "mods" / name
            scanned[name] = [(p.relative_to(md).as_posix(), p.stat().st_size) for p in scan_loose(md).values()] if is_plain_dir(md) else []
        return scanned[name]
    if mod_name:
        _need(mod_name in order and is_plain_dir(Path(ctx.mo2) / "mods" / mod_name), f"not an enabled mod folder in the profile: {mod_name}")
        targets = [mod_name]
    else:
        targets = [r[2] for r in sorted((-sum(1 for rel, _ in mod_files(m) if classify(rel) != "loose"), m.casefold(), m)
                   for m in order if not m.casefold().endswith("_separator") and not m.casefold().startswith("modops - ") and not any(m.casefold() == s or any(m.casefold().startswith(s + sep) for sep in (" ", "-", "_")) for s in skip)
                   if sum(1 for rel, _ in mod_files(m) if classify(rel) != "loose") >= min_loose)]
    if execute: _idle()
    results = []
    for name in targets:
        mdir, lower, files = Path(ctx.mo2) / "mods" / name, [rel for m in order[:order.index(name)] for rel, _ in mod_files(m)], mod_files(name)
        if not execute: rep = plan_mod(files, mod_name=name, current_light_count=light, lower_loose=lower)
        else:
            rep = plan_and_pack(mdir, mod_name=name, current_light_count=light, lower_loose=lower, list_files=lambda _d, fl=files: fl,
                require_packer=lambda: finder(ctx), snapshot=lambda _d, nm=name: str(_modops().snapshot(ctx, mods=[nm])),
                run_packer=lambda p, d, n, m, *, compress: run_bsarch_pack(p, d, n, m, compress=compress, runner=runner), bsa_inventory=bsa_inventory_pack,
                write_bytes=lambda d, n, b: atomic_replace_bytes(Path(d) / n, b), delete_file=_delete_and_prune, restore=lambda tok: _modops().restore(Path(tok)))
            if rep.get("status") == "PACKED":
                try: rep["dummies_activated"] = _activate_dummies(ctx.profile_dir, rep.get("dummies", []))
                except OSError as exc:  # loose files are gone; without the dummy plugin the BSA never loads
                    _modops().restore(Path(rep["snapshot"]))
                    rep = {**rep, "status": "ACTIVATE_FAILED", "reason": f"{type(exc).__name__}: {exc}"}
                light += len(rep.get("dummies_activated") or [])
        results.append({"mod": name, **rep})
    if any(r.get("status") == "PACKED" for r in results) and (sp := Path(ctx.profile_dir) / "modops-size.json").is_file():
        os.utime(sp)  # new BSAs and dummy plugins: QA receipts from before the pack no longer back a tier promotion
    return {"schema": "modops.pack-bsa.v1", "executed": execute, **pinfo, "light_count": light, "results": results}
def m4_report(ctx, *, renew=None, impact=None, pack_bsa=None):
    """build-pipeline --renew/--impact/--pack-bsa: best-in-slot renewal plan with its save lock, incremental tool plan, BSA pack plan for one mod."""
    import modops_size as size
    from modops_vfs_engine import ordered_mods, scan_loose
    out, load = {}, lambda p: _modops().load_json(Path(p))
    if renew:
        from modops_vfs_engine import save_details
        spec, plugins = load(renew), active_plugins_list(ctx.profile_dir)
        now = {p.casefold() for p in plugins}
        plan = size.plan_slot_renewals(spec["slots"], soft_refs=spec.get("soft_refs"))
        for slot, row in ((s, r) for s, r in plan.items() if r["decision"] == "UPGRADE_REPLACE"):
            cands = {c["id"]: c for c in spec["slots"][slot]["candidates"]}
            gone = {p.casefold() for p in cands.get(row["current"], {}).get("plugins", ())}
            plugins = [p for p in plugins if p.casefold() not in gone] + list(cands[row["id"]].get("plugins", ()))
        # read-only: only the newest .ess of this profile, header parse in memory; no save means nothing is locked
        ess = max((p for p in (Path(ctx.profile_dir) / "saves").glob("*.ess") if p.is_file()), key=lambda p: (p.stat().st_mtime_ns, p.name), default=None)
        d = save_details(ess) if ess else {"verified": True, "full": [], "light": []}
        masters = d["full"] + d["light"] if d["verified"] else None
        out["renew"] = {"plan": plan, "save": ess and ess.name, "stale_masters": [m for m in masters or () if m.casefold() not in now],  # gone before this plan
            "save_lock": size.save_lock_check(masters and [m for m in masters if m.casefold() in now], plugins)}
    if impact:
        s = load(impact)
        out["impact"] = plan_incremental_tools(s.get("prev_digests"), s.get("mod_deltas"),
            s.get("force_stages", ()), tools=s.get("tools"), prev_tools=s.get("prev_tools"))
    if pack_bsa:  # read-only plan report; live execution uses modops.py pack-bsa --execute
        order, mod = ordered_mods(ctx.profile_dir), ctx.mo2 / "mods" / pack_bsa
        _need(pack_bsa in order and mod.is_dir(), f"not an enabled mod folder in the profile: {pack_bsa}")
        light = ((read_json_or(ctx.profile_dir / "modops-capacity.json") or {}).get("counts") or {}).get("light") or 0  # shortcut: last capacity receipt; run capacity first
        lower = [k for m in order[:order.index(pack_bsa)] for k in scan_loose(ctx.mo2 / "mods" / m)]
        out["pack_bsa"] = plan_mod([(p.relative_to(mod).as_posix(), p.stat().st_size) for p in scan_loose(mod).values()], mod_name=pack_bsa, current_light_count=int(light), lower_loose=lower)
    return out
