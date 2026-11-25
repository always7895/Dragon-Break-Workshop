"""Offline build/deployment gaps: BodySlide, root receipts and prerequisite probes.

No MO2/game launch, no source downloads, no Git mutation. The only owned live
writes require an explicit execute/deploy operation. All fixtures use TEMP.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from modops_shared import atomic_replace_bytes

ROOT_NAMES = ("skse64_loader.exe", "skse64_1_7_104.dll", "d3dx9_42.dll")
BODY_RECEIPT = ".modops-bodyslide.json"
BODY_LOG = ".modops-bodyslide.log"
BODY_ADDITIONS = ".modops-bodyslide-additions.json"
BODY_PARTS = ("SliderSets", "SliderGroups", "SliderPresets",
              "ShapeData", "SliderCategories")


def _modops():
    import modops
    return modops


def _hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _plain(path):
    path = Path(path)
    return path.is_file() and not path.is_symlink() and not getattr(
        path, "is_junction", lambda: False)()


def _safe_tree(root):
    if not root.is_dir() or root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError(f"not a plain directory: {root}")
    files = {}
    for base, dirs, names in os.walk(root, followlinks=False):
        for name in dirs + names:
            p = Path(base) / name
            if p.is_symlink() or getattr(p, "is_junction", lambda: False)():
                raise ValueError(f"linked build input/output is forbidden: {p}")
        for name in names:
            path = Path(base) / name
            if not path.is_file():
                raise ValueError(f"not a regular file: {path}")
            relative = path.relative_to(root).as_posix()
            folded = relative.casefold()
            if folded in files:
                raise ValueError(f"case-colliding path: {relative}")
            files[folded] = (relative, path)
    return {key: files[key] for key in sorted(files)}


def _idle():
    from modops_worldqa import mo2_running
    if mo2_running() or _modops().skyrim_running():
        raise ValueError("close MO2 and Skyrim before offline build or game-root deployment")


def root_inventory(ctx, names=ROOT_NAMES):
    """On-disk activation evidence, *not* proof that SKSE loaded a DLL."""
    if ctx.game is None or not ctx.game.is_dir():
        return {"status": "NO_GAME_ROOT", "files": {}}
    results = {}
    for name in names:
        if name not in ROOT_NAMES:
            raise ValueError("unapproved game-root target")
        path = ctx.game / name
        if path.exists() and not _plain(path):
            raise ValueError(f"linked/irregular game-root file: {path}")
        results[name] = ({"exists": True, "sha256": _hash(path),
                          "size": path.stat().st_size} if path.is_file()
                         else {"exists": False, "sha256": None, "size": 0})
    return {"status": "PRESENT_ON_DISK" if all(
        item["exists"] for item in results.values()) else "INCOMPLETE",
        "runtime_loaded": "UNVERIFIED", "files": results}


def _restore_snapshot_roots_only(ctx, snapshot_dir, names):
    """Restore only the allowlisted game-root records; never rewind other INIs.

    modops.snapshot also archives user INIs by design. Deploying a DLL must not
    turn a subsequent rollback into unrelated INI rollback, so preflight the
    snapshot game records and selectively put back only the requested files.
    """
    snap = Path(snapshot_dir)
    manifest = _modops().load_json(snap / "manifest.json")
    if (manifest.get("schema") != "modops.minimal-snapshot.v1"
            or Path(manifest["roots"]["game"]).resolve() != ctx.game.resolve()
            or not isinstance(manifest.get("records"), list)):
        raise ValueError("root deployment snapshot game binding mismatch")
    wanted = set(names)
    if not wanted or wanted - set(ROOT_NAMES):
        raise ValueError("unapproved root restoration names")
    payloads = {}
    for index, row in enumerate(manifest["records"]):
        if row.get("root") != "game":
            continue
        name = row.get("rel")
        if name not in wanted or name in payloads or row.get("directory"):
            raise ValueError("snapshot contains unexpected game-root records")
        payload = snap / "payload" / str(index)
        if row.get("exists"):
            if (not _plain(payload) or not isinstance(row.get("sha256"), str)
                    or _hash(payload) != row["sha256"]):
                raise ValueError(f"snapshot root payload hash mismatch: {name}")
            payloads[name] = payload.read_bytes()
        else:
            payloads[name] = None
    if set(payloads) != wanted:
        raise ValueError("snapshot is missing one or more game-root files")
    for name in sorted(wanted):
        dest = ctx.game / name
        if dest.exists() and not _plain(dest):
            raise ValueError(f"unsafe root destination during rollback: {dest}")
        before = payloads[name]
        if before is None:
            dest.unlink(missing_ok=True)
        else:
            atomic_replace_bytes(dest, before)
    return len(payloads)


def deploy_root(ctx, sources):
    """Install only pinned SKSE/EngineFixes root files with a restorable receipt.

    sources = {"d3dx9_42.dll": {"path": ABS_PATH, "sha256": SHA256}, ...}.
    A failure after snapshot attempts the same verified 0-diff restoration.
    """
    if not isinstance(sources, dict) or not sources or set(sources) - set(ROOT_NAMES):
        raise ValueError("root deployment needs a nonempty allowlisted file mapping")
    if ctx.game is None or not ctx.game.is_dir():
        raise ValueError("game root is missing")
    _idle()
    observed = {}
    for name, spec in sources.items():
        if not isinstance(spec, dict) or set(spec) != {"path", "sha256"}:
            raise ValueError(f"invalid root file specification: {name}")
        path = Path(spec["path"])
        pin = spec["sha256"]
        if not path.is_absolute() or not _plain(path) or not re.fullmatch(r"[0-9a-f]{64}", str(pin)):
            raise ValueError(f"untrusted or unpinned root source: {name}")
        if path.resolve().is_relative_to(ctx.game.resolve()):
            raise ValueError("root deployment source must not be inside game root")
        if _hash(path) != pin:
            raise ValueError(f"root source SHA256 mismatch: {name}")
        observed[name] = path
    names = sorted(observed)
    before = root_inventory(ctx, names)
    snap = _modops().snapshot(ctx, game_files=names, include_profile=False)
    receipt_path = Path(snap) / "root-deployment.json"
    receipt = {"schema": "modops.root-deployment.v1", "game": str(ctx.game.resolve()),
               "before": before, "after": None, "sources": {
                   name: {"sha256": sources[name]["sha256"]} for name in names}}
    _modops().write_json(receipt_path, receipt)
    try:
        for name, path in observed.items():
            if _hash(path) != sources[name]["sha256"]:
                raise ValueError(f"source changed since preflight: {name}")
            atomic_replace_bytes(ctx.game / name, path.read_bytes())
        after = root_inventory(ctx, names)
        for name in names:
            if after["files"][name]["sha256"] != sources[name]["sha256"]:
                raise ValueError(f"root verification failed after deploying {name}")
        receipt["after"] = after
        _modops().write_json(receipt_path, receipt)
    except BaseException as error:
        try:
            _restore_snapshot_roots_only(ctx, snap, names)
            if root_inventory(ctx, names)["files"] != before["files"]:
                raise RuntimeError("root restore did not achieve 0-diff")
        except BaseException as restore_error:
            raise RuntimeError(f"root deployment failed ({error}); RESTORE FAILED ({restore_error})") from restore_error
        raise
    return {"status": "DEPLOYED_ON_DISK", "runtime_loaded": "UNVERIFIED",
            "snapshot": str(snap), "receipt": str(receipt_path), "files": after["files"]}


def restore_root_verified(ctx, snapshot_dir):
    """Restore a deployment's root files and prove exact pre-deploy bytes/absence."""
    path = Path(snapshot_dir)
    if not path.is_dir() or not path.resolve().is_relative_to(ctx.backup.resolve()):
        raise ValueError("root restore snapshot must live under configured backup root")
    receipt = _modops().load_json(path / "root-deployment.json")
    if (receipt.get("schema") != "modops.root-deployment.v1"
            or receipt.get("game") != str(ctx.game.resolve())
            or not isinstance(receipt.get("before"), dict)
            or not isinstance(receipt.get("after"), dict)):
        raise ValueError("missing/mismatched deployment receipt")
    names = list(receipt["sources"])
    if not names or set(names) - set(ROOT_NAMES):
        raise ValueError("unapproved root restoration targets")
    _idle()
    if root_inventory(ctx, names)["files"] != receipt["after"]["files"]:
        raise ValueError("root changed after deployment; refusing blind restoration")
    _restore_snapshot_roots_only(ctx, path, names)
    restored = root_inventory(ctx, names)
    if restored["files"] != receipt["before"]["files"]:
        raise RuntimeError("root restoration is not 0-diff")
    return {"status": "VANILLA_ROOT_0_DIFF", "restored": names,
            "snapshot": str(path), "runtime_loaded": "UNVERIFIED"}


def engine_stdio_probe(ctx):
    """bMaxStdIO=true is Engine Fixes' 8192-handle switch, not a numeric TOML key."""
    from modops_stability import _find_config
    path = _find_config(ctx, "SKSE/Plugins/EngineFixes.toml")
    if path is None or not _plain(path):
        return {"status": "MISSING", "expected_handles": 8192,
                "setting": "Patches.bMaxStdIO"}
    section = None
    value = None
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        row = line.split("#", 1)[0].strip()
        if row.startswith("[") and row.endswith("]"):
            section = row[1:-1].strip().casefold()
        elif section == "patches":
            match = re.fullmatch(r"(?i)bMaxStdIO\s*=\s*(true|false)", row)
            if match:
                if value is not None:
                    return {"status": "DUPLICATE", "file": str(path),
                            "setting": "Patches.bMaxStdIO"}
                value = match[1].lower()
    return {"status": "ENABLED_8192_EXPECTED" if value == "true" else "DISABLED_OR_MISSING",
            "file": str(path), "sha256": _hash(path),
            "setting": "Patches.bMaxStdIO", "value": value,
            "expected_handles": 8192, "runtime_confirmed": False}


def address_library_probe(ctx, mod_name="Address Library for SKSE Plugins"):
    """Check matching 1.7.104 database; a 24-byte placeholder cannot pass."""
    root = ctx.mo2 / "mods" / _modops().simple_name(mod_name)
    expected = "versionlib-1-7-104-0.bin"
    if not root.is_dir() or root.is_symlink():
        return {"status": "MISSING_MOD", "expected": expected}
    matches = list(root.rglob(expected))
    if len(matches) != 1 or not _plain(matches[0]):
        return {"status": "MISSING_OR_AMBIGUOUS", "expected": expected,
                "matches": len(matches)}
    path = matches[0]
    size = path.stat().st_size
    return {"status": "PRESENT" if size >= 1024 else "SUSPICIOUS_TRUNCATED",
            "expected": expected, "file": str(path), "size": size,
            "sha256": _hash(path)}


def _dotnet_list(arg, runner=subprocess.run):
    try:
        outcome = runner(["dotnet", arg], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "UNAVAILABLE", "reason": type(exc).__name__, "versions": []}
    rows = [line.strip() for line in outcome.stdout.splitlines() if line.strip()]
    return {"status": "OK" if outcome.returncode == 0 else "ERROR",
            "exit_code": outcome.returncode, "versions": rows}


def _vcpp_probe():
    """Only queries the HKLM VC runtime registration; never creates/edits keys."""
    if os.name != "nt":
        return {"status": "NOT_WINDOWS"}
    try:
        import winreg
        found = []
        for arch in ("x64", "x86"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                    r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes" + "\\" + arch,
                                    0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                    installed = winreg.QueryValueEx(key, "Installed")[0]
                    version = winreg.QueryValueEx(key, "Version")[0]
                    found.append({"architecture": arch, "installed": installed == 1,
                                  "version": str(version)})
            except OSError:
                found.append({"architecture": arch, "installed": False, "version": None})
        return {"status": "OK" if all(p["installed"] for p in found) else "INCOMPLETE",
                "runtimes": found}
    except (ImportError, OSError) as exc:
        return {"status": "UNKNOWN", "reason": type(exc).__name__}


def prerequisites_probe(*, runner=subprocess.run):
    """Read-only inventory: .NET SDK is distinct from Desktop Runtime."""
    sdks = _dotnet_list("--list-sdks", runner=runner)
    runtimes = _dotnet_list("--list-runtimes", runner=runner)
    desktop = [row for row in runtimes["versions"] if row.startswith("Microsoft.WindowsDesktop.App ")]
    return {"dotnet_sdk": sdks, "dotnet_runtimes": runtimes,
            "windows_desktop_runtime": {"status": "PRESENT" if desktop else "ABSENT",
                                        "versions": desktop},
            "vcpp_redist": _vcpp_probe(), "mutations": 0}



def _body_config(config):
    if not isinstance(config, dict) or not config.get("enabled", False):
        return None
    required = {"tool_mod", "source_mods", "preset", "groups", "output_mod",
                "tool_sha256"}
    if set(config) - (required | {"enabled", "timeout_seconds", "trimorphs", "merge_missing",
                                     "receipt"}):
        raise ValueError("unrecognized BodySlide configuration key")
    if not required.issubset(config):
        raise ValueError("BodySlide needs tool, SHA pin, source mods, preset, groups and output")
    modops = _modops()
    for key in ("tool_mod", "output_mod"):
        if modops.simple_name(config[key]) != config[key]:
            raise ValueError(f"unsafe BodySlide {key}")
    src = config["source_mods"]
    if not isinstance(src, list) or not src or len(set(str(x).casefold() for x in src)) != len(src):
        raise ValueError("BodySlide requires unique ordered source mods")
    for name in src:
        if modops.simple_name(name) != name:
            raise ValueError("unsafe BodySlide source mod")
    for key in ("preset",):
        if not isinstance(config[key], str) or not config[key] or "\n" in config[key]:
            raise ValueError("invalid BodySlide preset")
    groups = config["groups"]
    if not isinstance(groups, list) or not groups or len(set(groups)) != len(groups) or any(
            not isinstance(item, str) or not item or any(c in item for c in "\n\r;,|")
            for item in groups):
        raise ValueError("BodySlide groups must be unique plain group names")
    if (not isinstance(config["tool_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", config["tool_sha256"])):
        raise ValueError("BodySlide executable SHA256 pin missing")
    receipt_name = config.get("receipt", BODY_ADDITIONS)
    if (not isinstance(receipt_name, str) or receipt_name != Path(receipt_name).name
            or not receipt_name.startswith(".modops-bodyslide-additions")
            or not receipt_name.endswith(".json")):
        raise ValueError("invalid BodySlide receipt name")
    if config.get("merge_missing", False) not in (False, True):
        raise ValueError("BodySlide merge_missing must be boolean")
    if config.get("trimorphs", False) not in (False, True):
        raise ValueError("BodySlide trimorphs must be boolean")
    timeout = config.get("timeout_seconds", 1800)
    if type(timeout) is not int or not 1 <= timeout <= 10800:
        raise ValueError("BodySlide timeout must be 1..10800 seconds")
    return config


def _body_files(ctx, config):
    """Record full executable/data tree and CBBE/3BA inputs, with ordered overrides."""
    tool = ctx.mo2 / "mods" / config["tool_mod"] / "CalienteTools" / "BodySlide"
    exe = tool / "BodySlide.exe"
    if not _plain(exe) or _hash(exe) != config["tool_sha256"]:
        raise ValueError("BodySlide.exe is missing or differs from its pinned SHA256")
    tool_files = _safe_tree(tool)
    if "bodyslide.exe" not in tool_files:
        raise ValueError("BodySlide tool tree has no executable")
    data = {}
    manifest = {"tool": {rel: _hash(path) for rel, path in tool_files.values()},
                "sources": {}, "config": config}
    for mod in config["source_mods"]:
        root = ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        rows = {}
        for part in BODY_PARTS:
            directory = root / part
            if directory.is_dir():
                for _, (relative, path) in _safe_tree(directory).items():
                    dest = part + "/" + relative
                    rows[dest] = {"sha256": _hash(path), "path": str(path)}
                    data[dest.casefold()] = (dest, path)
        if not rows:
            raise ValueError(f"BodySlide source has no slider files: {mod}")
        manifest["sources"][mod] = {key: row["sha256"]
                                    for key, row in sorted(rows.items())}
    # Exclude only our own output row so first publication can be a cache hit.
    # Every other enabled, disabled, order and comment row is part of the key.
    from modops_shared import generator_modlist_sha256
    order = ctx.profile_dir / "modlist.txt"
    if not _plain(order):
        raise ValueError("BodySlide requires a current MO2 modlist.txt")
    manifest["modlist_sha256"] = generator_modlist_sha256(order, config["output_mod"])
    return tool, tool_files, data, manifest, _digest(manifest)


def _body_xml_names(stage):
    presets = set()
    groups = set()
    for file in (stage / "SliderPresets").glob("*.xml"):
        root = ET.parse(file).getroot()
        presets.update(p.attrib["name"] for p in root.iter()
                       if p.tag == "Preset" and p.attrib.get("name"))
    for file in (stage / "SliderGroups").glob("*.xml"):
        root = ET.parse(file).getroot()
        groups.update(g.attrib["name"] for g in root.iter()
                      if g.tag == "Group" and g.attrib.get("name"))
    return presets, groups


def _prepare_body_config(stage, game_data, output):
    config = stage / "Config.xml"
    if not _plain(config):
        raise ValueError("BodySlide Config.xml is missing")
    tree = ET.parse(config)
    root = tree.getroot()
    values = {"TargetGame": "4", "WarnMissingGamePath": "false",
              "GameDataPath": str(game_data), "OutputDataPath": str(output),
              "ProjectPath": str(stage)}
    for key, value in values.items():
        child = root.find(key)
        if child is None:
            child = ET.SubElement(root, key)
        child.text = value
    paths = root.find("GameDataPaths")
    if paths is not None:
        node = paths.find("SkyrimSpecialEdition")
        if node is None:
            node = ET.SubElement(paths, "SkyrimSpecialEdition")
        node.text = str(game_data)
    tree.write(config, encoding="utf-8", xml_declaration=True)


def _body_output_files(output):
    files = {}
    seen = set()
    for _, (rel, path) in _safe_tree(output).items():
        if rel in (BODY_RECEIPT, BODY_LOG):
            continue
        if Path(rel).suffix.casefold() not in (".nif", ".tri"):
            raise ValueError(f"unexpected BodySlide output file: {rel}")
        key = rel.casefold()
        if key in seen:
            raise ValueError(f"BodySlide case collision: {rel}")
        seen.add(key)
        if path.stat().st_size == 0:
            raise ValueError(f"empty BodySlide output: {rel}")
        files[rel] = _hash(path)
    if not any(Path(rel).suffix.casefold() == ".nif" for rel in files):
        raise ValueError("BodySlide output has 0 .nif meshes")
    return dict(sorted(files.items()))


def _body_existing(target):
    if not target.exists():
        return None
    if not target.is_dir() or target.is_symlink() or getattr(target, "is_junction", lambda: False)():
        raise ValueError("BodySlide output target is not a plain directory")
    if not any(target.iterdir()):
        return None
    receipt = target / BODY_RECEIPT
    if not _plain(receipt):
        raise ValueError("BodySlide output is owner-managed, not receipt-owned; refusing overwrite")
    old = _modops().load_json(receipt)
    if (old.get("schema") != "modops.bodyslide-receipt.v1"
            or type(old.get("mesh_count")) is not int or old["mesh_count"] <= 0
            or old.get("files") != _body_output_files(target)
            or not _plain(target / BODY_LOG)
            or old.get("log_sha256") != _hash(target / BODY_LOG)):
        raise ValueError("BodySlide output/receipt mismatch; refusing overwrite")
    return old


def run_bodyslide(ctx, config, *, execute=False, publish=True,
                  runner=None, evidence_path=None):
    """Headless CLI batch build. publish=False validates the *real* binary in isolation.

    The existing unreceipted BodySlide Output belongs to the user and is never
    replaced, including when a new catalogue enables generation.
    """
    config = _body_config(config)
    if config is None:
        return {"status": "NOT_CONFIGURED"}
    if config.get("merge_missing"):
        return _run_bodyslide_merge(ctx, config, execute=execute, runner=runner)
    tool, tool_files, data, manifest, fingerprint = _body_files(ctx, config)
    target = ctx.mo2 / "mods" / config["output_mod"]
    try:
        old = _body_existing(target) if publish else None
    except ValueError as exc:
        if execute:
            raise
        return {"status": "UNOWNED_OR_TAMPERED_OUTPUT", "note": str(exc),
                "modlist_sha256": manifest["modlist_sha256"]}
    if old is not None and old.get("input_fingerprint") == fingerprint:
        return {"status": "CURRENT", "receipt": str(target / BODY_RECEIPT),
                "mesh_count": old["mesh_count"], "modlist_sha256": manifest["modlist_sha256"]}
    if not execute:
        return {"status": "NEEDS_BUILD", "modlist_sha256": manifest["modlist_sha256"],
                "input_fingerprint": fingerprint}
    _idle()
    work = ctx.mo2 / "modops"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work) as tmp:
        temp = Path(tmp)
        stage = temp / "CalienteTools" / "BodySlide"
        # Copy, never hardlink/symlink, so a GUI application's config writes
        # cannot mutate the owner's BodySlide/CBBE/3BA install.
        shutil.copytree(tool, stage)
        for relative, source in data.values():
            dest = stage / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
        presets, groups = _body_xml_names(stage)
        if config["preset"] not in presets:
            raise ValueError(f"BodySlide preset not found: {config['preset']}")
        if set(config["groups"]) - groups:
            raise ValueError("BodySlide group missing: " +
                             ", ".join(sorted(set(config["groups"]) - groups)))
        game_data = temp / "Data"
        game_data.mkdir()
        output = temp / "output"
        output.mkdir()
        _prepare_body_config(stage, game_data, output)
        args = [str(stage / "BodySlide.exe"), "--groupbuild", ",".join(config["groups"]),
                "--preset", config["preset"], "--targetdir", str(output), "--quiet"]
        if config.get("trimorphs"):
            args.append("--trimorphs")
        run = runner or subprocess.run
        options = {"cwd": str(stage), "stdin": subprocess.DEVNULL,
                   "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                   "text": True, "timeout": config.get("timeout_seconds", 1800),
                   "check": False}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = run(args, **options)
        stdout = result.stdout or ""
        (output / BODY_LOG).write_text(
            "command: BodySlide.exe --groupbuild (pinned; --quiet)\n"
            f"exit_code: {result.returncode}\n" + stdout,
            encoding="utf-8", newline="\n")
        if result.returncode != 0:
            raise ValueError(f"BodySlide CLI returned {result.returncode}; output rejected")
        files = _body_output_files(output)
        count = sum(Path(rel).suffix.casefold() == ".nif" for rel in files)
        if _body_files(ctx, config)[-1] != fingerprint:
            raise ValueError("BodySlide source inputs changed during generation")
        _idle()
        report = {"status": "VERIFIED_NO_PUBLISH" if not publish else "GENERATED",
                  "exit_code": result.returncode, "mesh_count": count,
                  "modlist_sha256": manifest["modlist_sha256"],
                  "input_fingerprint": fingerprint, "files": files}
        if not publish:
            if evidence_path is not None:
                _modops().write_json(Path(evidence_path), report)
            return report
        # Preserve the existing *owned* output and the full profile/INIs before a swap.
        snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
        receipt = {"schema": "modops.bodyslide-receipt.v1",
                   "input_fingerprint": fingerprint,
                   "modlist_sha256": manifest["modlist_sha256"],
                   "mesh_count": count, "files": files,
                   "log_sha256": _hash(output / BODY_LOG),
                   "tool_sha256": config["tool_sha256"],
                   "snapshot": str(snapshot)}
        _modops().write_json(output / BODY_RECEIPT, receipt)
        previous = temp / "previous"
        moved = False
        try:
            if old is not None and _body_existing(target) != old:
                raise ValueError("BodySlide output changed before publication")
            if target.exists():
                target.rename(previous)
                moved = True
            output.rename(target)
        except BaseException:
            if moved:
                previous.rename(target)
            raise
        report["receipt"] = str(target / BODY_RECEIPT)
        report["snapshot"] = str(snapshot)
        return report


def _merge_current(target, receipt, fingerprint):
    """True when the additions receipt matches and every added file is intact.

    A receipt that still lists owner-managed outputs as stale is never current.
    """
    if (receipt.get("schema") != "modops.bodyslide-additions.v1"
            or receipt.get("input_fingerprint") != fingerprint
            or not isinstance(receipt.get("files"), dict)
            or receipt.get("owner_stale")):
        return False
    for relative, digest in receipt["files"].items():
        path = target.joinpath(*relative.split("/"))
        if not _plain(path) or _hash(path) != digest:
            return False
    return True


def _run_bodyslide_merge(ctx, config, *, execute, runner=None):
    """Build only the configured groups; add missing files and rebuild changed ones.

    Fingerprints (stable, documented; E11's PGPatcher gate depends on them):
    - input_fingerprint = SHA256 of the canonical JSON of {tool files, per-source
      slider files, config}, without modlist.txt. Any source, tool or config change
      changes it. Written to the receipt and compared for CURRENT.
    - source_fingerprints = {source mod: SHA256 of that mod's slider files}, the
      per-source record. A source whose value differs from the receipt is "changed".

    The owner-managed BodySlide Output keeps every file it has. Files this receipt
    tracks are replaced when the CLI output for them changed and a source changed
    (the CLI builds whole groups and does not name slider sets in its outputs, so
    the rebuild granularity is the tracked file of the configured groups). An
    owner-managed file whose CLI output differs is listed in owner_stale, the status
    is UNVERIFIED, and source_fingerprints do not advance, so the next run repeats
    the check. Any build problem is reported as UNVERIFIED and never touches the owner
    outputs or fails go.
    """
    tool, tool_files, data, manifest, _ = _body_files(ctx, config)
    manifest.pop("modlist_sha256", None)  # additions must not rebuild on every modlist edit
    fingerprint = _digest(manifest)
    source_fp = {mod: _digest(rows) for mod, rows in manifest["sources"].items()}
    target = ctx.mo2 / "mods" / config["output_mod"]
    receipt_path = target / config.get("receipt", BODY_ADDITIONS)
    receipt = {}
    if _plain(receipt_path):
        try:
            receipt = _modops().load_json(receipt_path)
        except (OSError, ValueError):
            receipt = {}
    recorded = receipt.get("source_fingerprints")
    recorded = recorded if isinstance(recorded, dict) else {}
    # Only a prior toolkit receipt can show a source change; a first build has none.
    known = receipt.get("schema") == "modops.bodyslide-additions.v1"
    changed = sorted(mod for mod in source_fp
                     if known and recorded.get(mod) != source_fp[mod])
    if _merge_current(target, receipt, fingerprint):
        _clear_body_failure_evidence(ctx)
        return {"status": "CURRENT", "mesh_count": 0, "added_count": 0,
                "receipt": str(receipt_path)}
    if not execute:
        return {"status": "NEEDS_BUILD", "input_fingerprint": fingerprint}
    try:
        _idle()
        if target.exists() and (not target.is_dir() or target.is_symlink()
                                or getattr(target, "is_junction", lambda: False)()):
            raise ValueError("BodySlide output target is not a plain directory")
        work = ctx.mo2 / "modops"
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bodyslide-", dir=work) as tmp:
            temp = Path(tmp)
            stage = temp / "CalienteTools" / "BodySlide"
            shutil.copytree(tool, stage)
            for relative, source in data.values():
                dest = stage / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
            presets, groups = _body_xml_names(stage)
            if config["preset"] not in presets:
                raise ValueError(f"BodySlide preset not found: {config['preset']}")
            if set(config["groups"]) - groups:
                raise ValueError("BodySlide group missing: " +
                                 ", ".join(sorted(set(config["groups"]) - groups)))
            game_data = temp / "Data"
            game_data.mkdir()
            output = temp / "output"
            output.mkdir()
            _prepare_body_config(stage, game_data, output)
            args = [str(stage / "BodySlide.exe"), "--groupbuild", ",".join(config["groups"]),
                    "--preset", config["preset"], "--targetdir", str(output), "--quiet"]
            if config.get("trimorphs"):
                args.append("--trimorphs")
            options = {"cwd": str(stage), "stdin": subprocess.DEVNULL,
                       "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                       "text": True, "timeout": config.get("timeout_seconds", 1800),
                       "check": False}
            if os.name == "nt":
                options["creationflags"] = subprocess.CREATE_NO_WINDOW
            result = (runner or subprocess.run)(args, **options)
            if result.returncode != 0:
                raise ValueError(f"BodySlide CLI returned {result.returncode}; output rejected")
            files = _body_output_files(output)
            tree = _safe_tree(target) if target.is_dir() else {}
            previous = receipt.get("files", {}) if isinstance(receipt.get("files"), dict) else {}
            added = {rel: digest for rel, digest in files.items()
                     if rel.casefold() not in tree}
            # Tracked files are toolkit-owned: any tracked file whose disk bytes or
            # recorded digest differ from the new CLI output is rebuilt, whatever
            # changed (source, preset, groups or tool), so the receipt never records a
            # digest for bytes that were not produced by this run.
            rebuilt, owner_stale = {}, []
            for rel, digest in files.items():
                if rel in added or rel not in previous:
                    continue
                if previous[rel] != digest or _hash(tree[rel.casefold()][1]) != digest:
                    rebuilt[rel] = digest
            if changed:
                # Owner-managed files are only compared when a source changed.
                for rel, digest in files.items():
                    if rel in added or rel in previous:
                        continue
                    if _hash(tree[rel.casefold()][1]) != digest:
                        owner_stale.append(rel)
            # Tracked files the new CLI run no longer produces are removed (toolkit-owned).
            obsolete = sorted(rel for rel in previous if rel not in files
                              and _plain(target.joinpath(*rel.split("/"))))
            snapshot = None
            if added or rebuilt or obsolete:
                snapshot = _modops().snapshot(ctx, mods=[config["output_mod"]])
                target.mkdir(parents=True, exist_ok=True)
                for rel in list(added) + list(rebuilt):
                    destination = target.joinpath(*rel.split("/"))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(output.joinpath(*rel.split("/")), destination)
                for rel in obsolete:
                    target.joinpath(*rel.split("/")).unlink()
            # Advance source fingerprints only when no owner-managed output is stale.
            advanced = recorded if owner_stale else source_fp
            kept = {rel: d for rel, d in files.items() if rel in added or rel in previous}
            if target.is_dir():
                _modops().write_json(receipt_path, {
                    "schema": "modops.bodyslide-additions.v1",
                    "input_fingerprint": fingerprint, "preset": config["preset"],
                    "groups": list(config["groups"]), "files": dict(sorted(kept.items())),
                    "source_fingerprints": dict(sorted(advanced.items())),
                    "rebuilt": sorted(rebuilt), "removed": obsolete,
                    "owner_stale": sorted(owner_stale),
                    "snapshot": str(snapshot) if snapshot else None})
            _clear_body_failure_evidence(ctx)
            result = {"status": "GENERATED" if (added or rebuilt or obsolete) else "CURRENT",
                      "mesh_count": sum(Path(r).suffix.casefold() == ".nif" for r in files),
                      "added_count": len(added), "rebuilt_count": len(rebuilt),
                      "removed_count": len(obsolete),
                      "changed_sources": changed, "receipt": str(receipt_path)}
            if owner_stale:
                result.update(status="UNVERIFIED", owner_stale=sorted(owner_stale),
                              reason="source changed; owner-managed outputs not rebuilt: "
                                     + ", ".join(sorted(owner_stale)[:20]))
            return result
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.SubprocessError):
            # A hung or crashing CLI is a failed generation: keep FAILED evidence, never raise.
            reason = ("SUBPROCESS_TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired)
                      else type(exc).__name__)
            _write_body_failure_evidence(ctx, config, reason, str(exc))
            return {"status": "FAILED", "reason": reason + ": " + str(exc),
                    "mesh_count": 0, "added_count": 0}
        return {"status": "UNVERIFIED", "reason": type(exc).__name__ + ": " + str(exc),
                "mesh_count": 0, "added_count": 0}


def _clear_body_failure_evidence(ctx):
    """A successful merge makes the old failure evidence stale; remove it, never raise."""
    try:
        (ctx.mo2 / "modops" / "bodyslide-merge-failed.json").unlink(missing_ok=True)
    except OSError:
        pass


def _write_body_failure_evidence(ctx, config, reason, detail):
    """Record a failed BodySlide merge beside the MO2 work tree; never raises."""
    try:
        path = ctx.mo2 / "modops" / "bodyslide-merge-failed.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        _modops().write_json(path, {"status": "FAILED", "reason": reason, "detail": detail,
                                    "output_mod": config.get("output_mod"),
                                    "preset": config.get("preset"),
                                    "timeout_seconds": config.get("timeout_seconds", 1800)})
    except OSError:
        pass


SKELETON_FILES = (
    "meshes/actors/character/character assets/skeleton.nif",
    "meshes/actors/character/character assets/skeletonbeast.nif",
    "meshes/actors/character/character assets female/skeleton_female.nif",
    "meshes/actors/character/character assets female/skeletonbeast_female.nif",
    "meshes/actors/character/_1stperson/skeleton.nif",
)
# A missing male or female body skeleton is a FAIL; the other paths are checked when present.
SKELETON_REQUIRED = (SKELETON_FILES[0], SKELETON_FILES[2])
SKELETON_ALLOWED = ("XP32 Maximum Skeleton Special Extended - XPMSSE",)
BEHAVIOUR_OWNER = "Pandora Output"
BEHAVIOUR_MASTER = "0_master.hkx"


def _is_behaviour(relative):
    """Compiled Pandora-driven behaviour: meshes/actors/**/behaviors/*.hkx or 0_master.hkx."""
    low = relative.casefold()
    if not low.startswith("meshes/actors/"):
        return False
    return (low.endswith(".hkx") and "/behaviors/" in low) or low.endswith("/" + BEHAVIOUR_MASTER)


def loose_winner_check(mo2, ordered, *, skeleton_allowed=SKELETON_ALLOWED,
                       behaviour_owner=BEHAVIOUR_OWNER):
    """Loose-file winners for skeleton and behaviour files (E5 items 3 and 4).

    ordered is lowest-priority first, as modops_conflicts.ordered_mods returns it.
    Conflicts come from modops_conflicts.scan_files; a skeleton file with a single
    loose provider takes that provider as winner. BA2 contents are not inspected.
    Any skeleton winner outside skeleton_allowed, a missing primary skeleton.nif, or
    a behaviour conflict not won by behaviour_owner is a FAIL.
    """
    from modops_conflicts import scan_files
    mods = Path(mo2) / "mods"
    conflicts = scan_files(mods, list(ordered))
    by_key = {row["file"].casefold(): row for row in conflicts}
    allowed = {name.casefold() for name in skeleton_allowed}
    skeleton, failures = [], []
    for rel in SKELETON_FILES:
        hit = by_key.get(rel.casefold())
        if hit:
            owners = hit["losers"] + [hit["winner"]]
        else:
            owners = [name for name in ordered if (mods / name / rel).is_file()]
        if not owners:
            if rel in SKELETON_REQUIRED:
                row = {"file": rel, "winner": None, "owners": [],
                       "status": "FAIL", "reason": "no loose provider for required skeleton"}
                skeleton.append(row)
                failures.append(row)
            continue
        winner = owners[-1]
        row = {"file": rel, "winner": winner, "owners": owners,
               "status": "PASS" if winner.casefold() in allowed else "FAIL"}
        skeleton.append(row)
        if row["status"] == "FAIL":
            failures.append(row)
    behaviour = []
    for hit in conflicts:
        if not _is_behaviour(hit["file"]):
            continue
        row = {"file": hit["file"], "winner": hit["winner"], "losers": hit["losers"],
               "status": "PASS" if hit["winner"].casefold() == behaviour_owner.casefold() else "FAIL"}
        behaviour.append(row)
        if row["status"] == "FAIL":
            failures.append(row)
    return {"skeleton": skeleton, "behaviour": behaviour,
            "behaviour_conflicts": len(behaviour), "failures": failures,
            "status": "FAIL" if failures else "PASS"}


def sliderset_coverage(ctx, body, *, himbo=None):
    """Every enabled mod with CalienteTools/BodySlide/SliderSets must be covered.

    Covered means listed in bodyslide.source_mods, or resolved as a HIMBO source
    by modops_autogen.resolve_himbo when the himbo block is enabled. Each configured
    group must be defined by an enabled source mod's SliderGroups. Read-only.
    Any uncovered set, missing group or unreadable group file is UNVERIFIED.
    """
    from modops_conflicts import ordered_mods
    mods = ctx.mo2 / "mods"
    enabled = ordered_mods(ctx.profile_dir)
    sources = [str(name) for name in body.get("source_mods", [])]
    himbo_status, himbo_sources = None, []
    if isinstance(himbo, dict) and himbo.get("enabled"):
        from modops_autogen import resolve_himbo
        picked = resolve_himbo(ctx, body, himbo)
        himbo_status = picked["status"]
        if picked["status"] == "OK":
            himbo_sources = list(picked.get("source_mods", []))
    source_cf = {name.casefold() for name in sources}
    himbo_cf = {name.casefold() for name in himbo_sources}
    rows, uncovered, groups_found, errors = [], [], set(), []
    for mod in enabled:
        sets = mods / mod / "CalienteTools" / "BodySlide" / "SliderSets"
        if not sets.is_dir():
            continue
        count = sum(1 for path in sets.iterdir() if path.is_file())
        if count == 0:
            rows.append({"mod": mod, "sets": 0, "covered_by": "empty"})
            continue
        if mod.casefold() in source_cf:
            covered = "source_mods"
        elif mod.casefold() in himbo_cf:
            covered = "himbo"
        else:
            covered = None
            uncovered.append(mod)
        rows.append({"mod": mod, "sets": count, "covered_by": covered})
    enabled_cf = {name.casefold() for name in enabled}
    for name in sources:
        root = mods / name / "CalienteTools" / "BodySlide"
        if name.casefold() in enabled_cf and root.is_dir():
            try:
                groups_found.update(_body_xml_names(root)[1])
            except (ET.ParseError, OSError) as exc:
                errors.append(f"{name}: {type(exc).__name__}")
    missing_groups = sorted(set(body.get("groups", [])) - groups_found)
    not_enabled = sorted(name for name in sources if name.casefold() not in enabled_cf)
    clean = not (uncovered or missing_groups or errors or not_enabled)
    return {"enabled_with_sets": rows, "uncovered": uncovered,
            "missing_groups": missing_groups, "configured_not_enabled": not_enabled,
            "errors": errors, "himbo_status": himbo_status,
            "status": "PASS" if clean else "UNVERIFIED"}


MERGE_UNVERIFIED = ("FAILED", "UNVERIFIED", "UNOWNED_OR_TAMPERED_OUTPUT")


def e5_verdict(coverage, winners, merge_status=None):
    """FAIL on any winner failure; otherwise UNVERIFIED, never PASS, when coverage
    or the merge_missing result is not clean; PASS only when everything is clean."""
    if winners["status"] == "FAIL":
        return "FAIL"
    if coverage["status"] != "PASS" or merge_status in MERGE_UNVERIFIED:
        return "UNVERIFIED"
    return "PASS"


def e5_report(ctx, body, *, himbo=None, merge_status=None, skeleton_allowed=SKELETON_ALLOWED):
    """Read-only E5 report. Controller hooks: sliderset_coverage, loose_winner_check, e5_verdict."""
    coverage = sliderset_coverage(ctx, body, himbo=himbo)
    from modops_conflicts import ordered_mods
    winners = loose_winner_check(ctx.mo2, ordered_mods(ctx.profile_dir),
                                 skeleton_allowed=skeleton_allowed)
    return {"schema": "modops.e5-build-winners.v1", "coverage": coverage,
            "winners": winners, "merge_status": merge_status,
            "status": e5_verdict(coverage, winners, merge_status)}


def build_pipeline_status(ctx, config, *, execute=False, publish=True,
                          evidence_path=None):
    """Inspect independent stages; only explicitly configured stages execute."""
    config = config if isinstance(config, dict) else {}
    result = {"schema": "modops.build-pipeline.v1", "root": root_inventory(ctx),
              "address_library": address_library_probe(ctx),
              "engine_fixes": engine_stdio_probe(ctx),
              "prerequisites": prerequisites_probe()}
    result["bodyslide"] = run_bodyslide(
        ctx, config.get("bodyslide"), execute=execute, publish=publish,
        evidence_path=evidence_path)
    # Synthesis already has a pinned CLI-only runner and full TES4/slot check.
    # It is never implicitly enabled without exact patcher + pipeline locks.
    synthesis = (_modops().load_json(ctx.catalogue).get("synthesis", {})
                 if ctx.catalogue.is_file() else {})
    result["synthesis"] = {
        "status": "LOCKED_READY" if _modops()._synthesis_configured(synthesis)
        else "NOT_CONFIGURED",
        "patchers": sorted(synthesis.get("patchers", {}))
        if isinstance(synthesis, dict) else []}
    # FasterNGIO's cache validation already checks all .cgid SHA256 and the
    # complete input fingerprint; this command never starts its generator.
    result["grass"] = {"status": "SEPARATE_OFFLINE_GATE",
                       "command": "grass --execute", "runtime_loaded": "UNVERIFIED"}
    return result
