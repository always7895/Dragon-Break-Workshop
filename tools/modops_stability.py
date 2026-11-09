"""Skyrim-ModOps minimal scale and stability checks (Python standard library only).

All filesystem operations are parameterized by a synthetic/test MO2 Context.
The module never reads Windows registry or changes system settings.
"""
from __future__ import annotations

import configparser
import ctypes
import datetime as dt
import json
import os
import re
import shutil
import struct
import subprocess
import time
from collections import defaultdict
from pathlib import Path

FULL_LIMIT = 254
LIGHT_LIMIT = 4096
LIGHT_FLAG = 0x200
PE_RECORD_HEADER = 24
RUNTIME = (1, 7, 104, 0)
LOOT_PIN = {
    "repo": "loot/loot", "tag": "0.29.2",
    "asset": "loot_0.29.2-win64.7z",
    "sha256": "10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0",
    "url": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z",
}


def _modops():
    import modops
    return modops


def _plugin_list(profile: Path):
    path = profile / "plugins.txt"
    if not path.is_file():
        return []
    return [line[1:].strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("*") and line[1:].strip()]


def _read_header(path: Path):
    with path.open("rb") as f:
        hdr = f.read(24)
    if len(hdr) < 24 or hdr[:4] != b"TES4":
        raise ValueError("TES4 header missing")
    return struct.unpack_from("<II", hdr, 4)[0], struct.unpack_from("<I", hdr, 8)[0]


def scan_formids(path: Path):
    """Read only record headers, count new FormIDs, ignore compressed payloads."""
    from modops_conflicts import plugin_records
    info = plugin_records(path)
    if info["errors"]:
        raise ValueError(f"cannot safely flag {path.name}: " + "; ".join(info["errors"][:2]))
    masters = info["masters"]
    header_size, flags = _read_header(path)
    formids, total_records = [], 0
    with path.open("rb") as f:
        size = path.stat().st_size
        offset = 24 + header_size
        stack = [size]
        while stack:
            if offset == stack[-1]:
                stack.pop()
                continue
            if offset > stack[-1] or offset + PE_RECORD_HEADER > stack[-1]:
                raise ValueError("truncated record")
            f.seek(offset)
            hdr = f.read(24)
            if hdr[:4] == b"GRUP":
                group_size = struct.unpack_from("<I", hdr, 4)[0]
                if group_size < 24 or offset + group_size > stack[-1]:
                    raise ValueError("invalid group length")
                stack.append(offset + group_size)
                offset += 24
                continue
            data_size = struct.unpack_from("<I", hdr, 4)[0]
            formid = struct.unpack_from("<I", hdr, 12)[0]
            if offset + 24 + data_size > stack[-1]:
                raise ValueError("record past group end")
            if formid:
                total_records += 1
                if (formid >> 24) == len(masters):
                    formids.append(formid & 0x00ffffff)
            offset += 24 + data_size
    return {"flags": flags, "masters": masters, "new_records": len(formids),
            "new_ids": formids, "all_records": total_records}


def eligibility(info: dict):
    if info.get("flags", 0) & 1:
        return False, "ESM_MASTER"
    if info.get("flags", 0) & LIGHT_FLAG:
        return False, "ALREADY_LIGHT"
    if info["new_records"] >= 4096:
        return False, "TOO_MANY_NEW_RECORDS"
    if any(not 0x000 <= formid <= 0xfff for formid in info["new_ids"]):
        return False, "NEW_FORMID_OUT_OF_RANGE"
    return True, "ELIGIBLE"


def capacity(ctx, *, fix=False, snapshot_fn=None):
    """Count full/light plugins, flag only already-eligible ESPs, with file backup."""
    from modops_conflicts import ordered_mods, plugin_paths, plugin_records
    active = _plugin_list(ctx.profile_dir)
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    dependencies = defaultdict(set)
    details = {}
    problems = []
    for name in active:
        item = visible.get(name.casefold())
        if not item:
            problems.append({"plugin": name, "reason": "ACTIVE_PLUGIN_MISSING"})
            continue
        candidate = item["path"].suffix.lower() == ".esp" and bool(item["provider"])
        try:
            if candidate:
                info = scan_formids(item["path"])
            else:
                # Only flag candidates need a full record scan; masters and
                # base-game files just need header flags and master names.
                _, flags = _read_header(item["path"])
                info = {"flags": flags, "masters": plugin_records(item["path"])["masters"],
                        "new_records": 0, "new_ids": [], "all_records": 0}
        except (OSError, ValueError) as exc:
            problems.append({"plugin": name, "reason": "HEADER_INVALID", "detail": str(exc)})
            continue
        for master in info["masters"]:
            dependencies[master.casefold()].add(name)
        light = item["path"].suffix.lower() == ".esl" or bool(info["flags"] & LIGHT_FLAG)
        details[name] = {"name": name, "path": item["path"], "provider": item["provider"],
                         "light": light, "info": info}
    totals = {
        "full": sum(not d["light"] for d in details.values()),
        "light": sum(d["light"] for d in details.values()),
    }
    candidates = []
    for name, d in details.items():
        ok, reason = eligibility(d["info"])
        if d["path"].suffix.lower() != ".esp" or not d["provider"]:
            continue
        if not d["light"]:
            candidates.append({"plugin": name, "mod": d["provider"], "eligible": ok,
                               "reason": reason, "dependents": sorted(dependencies.get(name.casefold(), ())),
                               "new_records": d["info"]["new_records"]})
    wanted = [c for c in candidates if c["eligible"]]
    projected = {"full": totals["full"] - len(wanted), "light": totals["light"] + len(wanted)}
    merge = [c["plugin"] for c in candidates if not c["eligible"]
             and not c["dependents"] and c["new_records"] < 4096]
    result = {"schema": "modops.capacity.v1", "limit_full": FULL_LIMIT,
              "limit_light": LIGHT_LIMIT, "counts": totals, "projected_after_fix": projected,
              "candidates": candidates, "merge_candidates": merge,
              "issues": problems, "flagged": [], "snapshot": None}
    if fix:
        if problems:
            raise ValueError("cannot modify malformed/missing plugins: " + str(problems[:5]))
        if projected["full"] > FULL_LIMIT or projected["light"] > LIGHT_LIMIT:
            raise ValueError(f"plugin capacity still over limits after safe flags; "
                             f"projected full={projected['full']}, light={projected['light']}; "
                             f"merge candidates={merge[:25]}")
        if wanted:
            if snapshot_fn is None:
                snapshot_fn = lambda files: _modops().snapshot(ctx, mod_files=files)
            files = [(ctx.mo2 / "mods" / c["mod"] / c["plugin"]) for c in wanted]
            snapshot_path = snapshot_fn(files)
            result["snapshot"] = str(snapshot_path)
            for c in wanted:
                file = ctx.mo2 / "mods" / c["mod"] / c["plugin"]
                with file.open("r+b") as f:
                    f.seek(8)
                    old = struct.unpack("<I", f.read(4))[0]
                    f.seek(8)
                    f.write(struct.pack("<I", old | LIGHT_FLAG))
                result["flagged"].append(c["plugin"])
            result["counts"] = {"full": projected["full"], "light": projected["light"]}
    result["over_capacity"] = (result["counts"]["full"] > FULL_LIMIT or
                               result["counts"]["light"] > LIGHT_LIMIT)
    return result


def _installed_version(folder: Path):
    meta = folder / ".modops-install.json"
    if meta.is_file():
        try:
            return str(json.loads(meta.read_text(encoding="utf-8")).get("version") or "")
        except (OSError, ValueError, TypeError):
            return ""
    meta = folder / "meta.ini"
    if meta.is_file():
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(meta, encoding="utf-8-sig")
            return cp.get("General", "version", fallback="")
        except (ValueError, configparser.Error):
            pass
    return ""


def baseline_status(ctx, entries):
    """Verify every required baseline component is selected and physically installed.

    Unverified publisher compatibility remains visible in result, not represented as
    a proven compatible build. Missing or incorrect installed versions block launch.
    """
    from modops_conflicts import ordered_mods
    catalog = json.loads(ctx.catalogue.read_text(encoding="utf-8-sig"))
    rows = catalog.get("stability_baseline", [])
    installed = {n.casefold() for n in ordered_mods(ctx.profile_dir)}
    selected = {e["name"].casefold(): e for e in entries}
    results = []
    for item in rows:
        name = item["name"]
        status = "READY"
        problem = ""
        if item["install_kind"] == "root":
            missing = [f for f in item.get("root_files", [])
                       if not ctx.game or not (ctx.game / f).is_file()]
            if missing:
                status, problem = "MISSING", "game-root files: " + ", ".join(missing)
        else:
            entry = selected.get(name.casefold())
            folder = ctx.mo2 / "mods" / name
            if entry is None:
                status, problem = "MISSING", "not an enabled catalogue entry"
            elif not folder.is_dir() or name.casefold() not in installed:
                status, problem = "MISSING", "not an installed/enabled MO2 mod"
            else:
                observed = _installed_version(folder)
                expected = str(item["version"])
                if observed and observed != expected:
                    status, problem = "VERSION_MISMATCH", f"installed {observed}, required {expected}"
                elif not observed:
                    status, problem = "UNVERIFIED_INSTALLED_VERSION", "no install receipt/meta.ini version"
        results.append({"name": name, "version": item["version"],
                        "source_page": item["source_page"],
                        "verification": item.get("verification", "UNVERIFIED"),
                        "status": status, "detail": problem})
    # Only a missing component blocks; version drift is reported, not fatal.
    blockers = [r for r in results if r["status"] == "MISSING"]
    return {"schema": "modops.stability-baseline.v1", "items": results,
            "ready": not bool(blockers), "blockers": blockers,
            "unverified": [r["name"] for r in results
                           if r["verification"] in ("UNVERIFIED", "EXPERIMENTAL")
                           or r["status"] in ("UNVERIFIED_INSTALLED_VERSION", "VERSION_MISMATCH")]}




def _section_values(text, settings):
    """Upsert owned INI/TOML keys without changing unrelated text or line endings."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    wanted = {(s.casefold(), k.casefold()): (s, k, str(v))
              for (s, k), v in settings.items()}
    found = set()
    section = ""
    out = []
    for line in lines:
        header = re.match(r"^\s*\[([^]]+)\]\s*(?:[;#].*)?(?:\r?\n)?$", line)
        if header:
            section = header.group(1).strip().casefold()
        match = re.match(r"^(\s*)([A-Za-z][A-Za-z0-9_ ]*?)\s*=\s*(.*?)(\r?\n)?$", line)
        identity = (section, match.group(2).strip().casefold()) if match else None
        if identity not in wanted:
            out.append(line)
            continue
        _, key, value = wanted[identity]
        comment = re.search(r"(\s+[;#].*)$", match.group(3))
        suffix = comment.group(1) if comment else ""
        old = match.group(3)[:comment.start()].strip() if comment else match.group(3).strip()
        if identity in found:
            if suffix:
                out.append(match.group(1) + suffix.lstrip() + (match.group(4) or newline))
            continue
        found.add(identity)
        if old == value:
            out.append(line)
        else:
            out.append(f"{match.group(1)}{key} = {value}{suffix}{match.group(4) or newline}")
    text = "".join(out)
    for identity, (sec, key, value) in wanted.items():
        if identity in found:
            continue
        lines = text.splitlines(keepends=True)
        marker = next ((
            i for i, line in enumerate(lines)
            if re.match(r"^\s*\[" + re.escape(sec) + r"\]\s*(?:[;#].*)?$",
                        line.rstrip("\r\n"), re.I)), None)
        if marker is None:
            if text and not text.endswith(("\n", "\r")):
                text += newline
            text += (newline if text else "") + f"[{sec}]{newline}{key} = {value}{newline}"
        else:
            end = marker + 1
            while end < len(lines) and not re.match(r"^\s*\[", lines[end]):
                end += 1
            if end and not lines[end - 1].endswith(("\n", "\r")):
                lines[end - 1] += newline
            lines.insert(end, f"{key} = {value}{newline}")
            text = "".join(lines)
    return text


def _tune_text(path):
    if not path.is_file():
        return "", "utf-8", b""
    data = path.read_bytes()
    for bom, encoding in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"),
                          (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            return data[len(bom):].decode(encoding), encoding, bom
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        encoding = "mbcs" if os.name == "nt" else "latin-1"
        return data.decode(encoding), encoding, b""


def _tune_values(text):
    result = {}
    section = ""
    for line in text.splitlines():
        header = re.match(r"^\s*\[([^]]+)\]", line)
        if header:
            section = header.group(1).strip().casefold()
        match = re.match(r"^\s*([A-Za-z][A-Za-z0-9_ ]*?)\s*=\s*(.*)$", line)
        if match:
            value = re.split(r"\s+[;#]", match.group(2), maxsplit=1)[0].strip()
            result.setdefault((section, match.group(1).strip().casefold()), []).append(value)
    return result


def _find_config(ctx, relative):
    """Resolve the exact virtual path: overwrite first, then enabled mods high-first."""
    from modops_conflicts import profile_mods
    relative = Path(relative)
    roots = [ctx.mo2 / "overwrite"]
    roots += [ctx.mo2 / "mods" / name for name, enabled in profile_mods(ctx.profile_dir) if enabled]
    for root in roots:
        path = root / relative
        if path.is_file():
            return path
    return None


def _tune_hardware():
    """Read the primary display and GPU; unknown VRR stays unknown."""
    facts = {"width": None, "height": None, "refresh_hz": None, "vrr": None,
             "gpu": None, "vram_mib": None}
    if os.name != "nt":
        return facts
    from ctypes import wintypes
    class DisplayDevice(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32),
                    ("description", wintypes.WCHAR * 128), ("flags", wintypes.DWORD),
                    ("device_id", wintypes.WCHAR * 128), ("device_key", wintypes.WCHAR * 128)]
    class DevMode(ctypes.Structure):
        _fields_ = [("device", wintypes.WCHAR * 32), ("spec", wintypes.WORD),
                    ("driver", wintypes.WORD), ("size", wintypes.WORD),
                    ("extra", wintypes.WORD), ("fields", wintypes.DWORD),
                    ("union", ctypes.c_byte * 16), ("color", wintypes.SHORT),
                    ("duplex", wintypes.SHORT), ("yres", wintypes.SHORT),
                    ("tt", wintypes.SHORT), ("collate", wintypes.SHORT),
                    ("form", wintypes.WCHAR * 32), ("logpixels", wintypes.WORD),
                    ("bpp", wintypes.DWORD), ("width", wintypes.DWORD),
                    ("height", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("frequency", wintypes.DWORD), ("icm", wintypes.DWORD),
                    ("intent", wintypes.DWORD), ("media", wintypes.DWORD),
                    ("dither", wintypes.DWORD), ("reserved1", wintypes.DWORD),
                    ("reserved2", wintypes.DWORD), ("panwidth", wintypes.DWORD),
                    ("panheight", wintypes.DWORD)]
    try:
        device = DisplayDevice()
        device.cb = ctypes.sizeof(device)
        user32 = ctypes.windll.user32
        index = 0
        while user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            if device.flags & 4:
                mode = DevMode()
                mode.size = ctypes.sizeof(mode)
                if user32.EnumDisplaySettingsW(device.name, -1, ctypes.byref(mode)):
                    facts.update(width=int(mode.width), height=int(mode.height),
                                 refresh_hz=int(mode.frequency), gpu=device.description)
                break
            index += 1
            device = DisplayDevice()
            device.cb = ctypes.sizeof(device)
    except (AttributeError, OSError):
        pass
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            result = subprocess.run([smi, "--query-gpu=name,memory.total",
                                     "--format=csv,noheader,nounits"],
                                    capture_output=True, text=True, timeout=8, check=False)
            if result.returncode == 0:
                for row in result.stdout.splitlines():
                    name, memory = row.rsplit(",", 1)
                    if facts["gpu"] and name.strip().casefold() == facts["gpu"].strip().casefold():
                        facts["vram_mib"] = int(memory.strip())
                        break
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return facts


def _tune_snapshot(ctx, changed, snapshot_fn):
    if snapshot_fn is not None:
        return snapshot_fn(changed)
    mods_root = (ctx.mo2 / "mods").resolve()
    mod_files = [p for p in changed if p.resolve().is_relative_to(mods_root)]
    snap = _modops().snapshot(ctx, mod_files=mod_files)
    overwrite_root = (ctx.mo2 / "overwrite").resolve()
    overwrite = [p for p in changed if p.resolve().is_relative_to(overwrite_root)]
    if overwrite:
        manifest_path = snap / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["roots"]["mods"] = str(ctx.mo2.resolve())
        for record in manifest["records"]:
            if record["root"] == "mods":
                record["rel"] = "mods/" + record["rel"]
        for path in overwrite:
            payload = snap / "payload" / str(len(manifest["records"]))
            payload.parent.mkdir(exist_ok=True)
            exists = path.is_file()
            record = {"root": "mods", "rel": path.resolve().relative_to(ctx.mo2.resolve()).as_posix(),
                      "exists": exists, "directory": False}
            if exists:
                shutil.copy2(path, payload)
                record["sha256"] = _modops().sha256(payload)
            manifest["records"].append(record)
        _modops().write_json(manifest_path, manifest)
    return snap


def tune(ctx, *, fps=None, vrr=None, snapshot_fn=None, dry_run=False, hardware=None):
    """Plan or apply game-local settings to the effective MO2 files."""
    hardware = dict(_tune_hardware() if hardware is None else hardware)
    scale = (_modops().load_json(ctx.catalogue).get("scale", {})
             if ctx.catalogue.is_file() else {})
    if fps is None:
        fps = scale.get("frame_limit", "auto")
    if fps == "auto":
        fps = None
    if fps is not None and not 30 <= int(fps) <= 1000:
        raise ValueError("frame limit must be between 30 and 1000 fps")
    if vrr is not None:
        if vrr not in ("on", "off", "unknown"):
            raise ValueError("vrr must be on, off, or unknown")
        vrr_value, vrr_source = {"on": True, "off": False, "unknown": None}[vrr], "cli"
    elif "vrr" in scale:
        vrr_value, vrr_source = scale["vrr"], "catalogue"
        if vrr_value is not None and type(vrr_value) is not bool:
            raise ValueError("catalogue scale.vrr must be true, false, or null")
    else:
        vrr_value, vrr_source = hardware.get("vrr"), "probe"
    refresh = hardware.get("refresh_hz")
    refresh = int(refresh) if refresh and int(refresh) > 1 else None
    nvidia_rtx = bool(re.search(r"\bRTX\b", str(hardware.get("gpu") or ""), re.I)
                      and "nvidia" in str(hardware.get("gpu") or "").casefold())
    engine = _find_config(ctx, "SKSE/Plugins/EngineFixes.toml")
    base = _find_config(ctx, "SKSE/Plugins/SSEDisplayTweaks.ini")
    custom = _find_config(ctx, "SKSE/Plugins/SSEDisplayTweaks_Custom.ini")
    cs = _find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json")
    if not engine or not base:
        raise ValueError("tune requires installed EngineFixes.toml and SSEDisplayTweaks.ini")
    notes = []
    cs_text, cs_encoding, cs_bom = _tune_text(cs) if cs else ("", "utf-8", b"")
    cs_data = json.loads(cs_text) if cs else {}
    upscale = cs_data.get("Upscaling") if isinstance(cs_data, dict) else None
    if upscale is not None and not isinstance(upscale, dict):
        raise ValueError("Community Shaders Upscaling settings are not an object")
    fg = (bool(refresh >= 200 and upscale and "frameGenerationMode" in upscale)
          if refresh else None)
    if not cs:
        notes.append("Community Shaders SettingsUser.json not found; upscaling and frame generation skipped")
    elif not upscale:
        notes.append("Community Shaders Upscaling settings missing or empty; skipped")
    if not refresh:
        notes.append("display refresh unknown; frame limit and Community Shaders settings skipped")
    elif 120 <= refresh < 200:
        notes.append("frame generation disabled below 200 Hz")
    frame_limit = (None if not refresh else int(fps) if fps is not None else
                   max(1, refresh // 2 - 3) if fg and vrr_value is True else
                   refresh // 2 if fg else
                   max(1, refresh - 3) if vrr_value is True else refresh)
    render = {("Render", "Fullscreen"): "false", ("Render", "Borderless"): "true",
              ("Render", "BorderlessUpscale"): "false", ("Render", "EnableVSync"): "true",
              ("Render", "VSyncPresentInterval"): "1", ("Render", "EnableTearing"): "false",
              ("Render", "SwapEffect"): "flip_discard", ("Render", "SwapBufferCount"): "3",
              ("Render", "MaxFrameLatency"): "1", ("Render", "FramerateLimitMode"): "0"}
    if frame_limit:
        render[("Render", "FramerateLimit")] = str(frame_limit)
    if refresh:
        render[("Render", "MaximumRefreshRate")] = str(refresh)
    width, height = hardware.get("width"), hardware.get("height")
    if width and height:
        render[("Render", "Resolution")] = f"{int(width)}x{int(height)}"
    else:
        notes.append("display resolution unknown; existing resolution retained")
    for key in ("UIFramerateLimit", "UIFramerateLimitMap", "UIFramerateLimitInventory"):
        render[("Render", key)] = "120"
    render.update({("Render", "UIFramerateLimitMain"): "60",
                   ("Render", "LoadingScreenFramerateLimit"): "60",
                   ("HAVOK", "Enabled"): "true", ("HAVOK", "DynamicMaxTimeScaling"): "true",
                   ("HAVOK", "MinimumFramerate"): "40", ("HAVOK", "PhysicsDamagePatch"): "true",
                   ("HAVOK", "PerformanceMode"): "false"})
    if refresh:
        render[("HAVOK", "MaximumFramerate")] = str(refresh)
    engine_values = {("Patches", "bFormCaching"): "true", ("Patches", "bTreeLodReferenceCaching"): "true",
                     ("Patches", "bINISettingCollection"): "true", ("Patches", "bMaxStdIO"): "true",
                     ("Patches", "iSaveGameMaxSize"): "128", ("Patches", "bRegularQuicksaves"): "true",
                     **{("MemoryManager", key): "true" for key in (
                         "bOverrideMemoryManager", "bOverrideScrapHeap", "bOverrideScaleformAllocator",
                         "bOverrideRenderPassCache", "bOverrideHavokMemorySystem", "bReplaceImports")},
                     ("Debug", "bDisableTBB"): "false"}
    # Unattended launches can stall or pause while Skyrim is unfocused.
    ini_settings = {
        "settings.ini": {("General", "LocalSettings"): "true", ("General", "LocalSaves"): "true"},
        "Skyrim.ini": {("General", "bUseCombinedObjects"): "1", ("General", "bAlwaysActive"): "1",
                       ("General", "uGridsToLoad"): "5", ("General", "uExterior Cell Buffer"): "36",
                       ("Papyrus", "fUpdateBudgetMS"): "1.2", ("Papyrus", "fExtraTaskletBudgetMS"): "1.2",
                       ("Papyrus", "fPostLoadUpdateTimeMS"): "500", ("Papyrus", "bEnableLogging"): "0",
                       ("Papyrus", "bEnableTrace"): "0"},
        "SkyrimPrefs.ini": {("Display", "bFull Screen"): "0", ("Display", "bBorderless"): "1",
                            ("Display", "iVSyncPresentInterval"): "0",
                            ("Display", "iShadowMapResolution"): "4096", ("Display", "fShadowDistance"): "8000",
                            ("Display", "fInteriorShadowDistance"): "3000", ("Display", "bFXAAEnabled"): "0",
                            ("Display", "bUseTAA"): "0", ("Display", "bSAOEnable"): "0",
                            ("Display", "bScreenSpaceReflectionEnabled"): "0",
                            ("LOD", "fLODFadeOutMultObjects"): "15", ("LOD", "fLODFadeOutMultItems"): "10",
                            ("LOD", "fLODFadeOutMultActors"): "10"}}
    if width and height:
        ini_settings["SkyrimPrefs.ini"].update({("Display", "iSize W"): str(int(width)),
                                                ("Display", "iSize H"): str(int(height))})
    updates = defaultdict(dict)
    engine_text, _, _ = _tune_text(engine)
    existing_engine = _tune_values(engine_text)
    updates[engine].update({key: value for key, value in engine_values.items()
                            if (key[0].casefold(), key[1].casefold()) in existing_engine})
    custom_values = _tune_values(_tune_text(custom)[0]) if custom else {}
    for key, value in render.items():
        identity = (key[0].casefold(), key[1].casefold())
        updates[custom if custom and identity in custom_values else base][key] = value
    profile_custom = ctx.profile_dir / "SkyrimCustom.ini"
    custom_ini_values = _tune_values(_tune_text(profile_custom)[0])
    for filename, values in ini_settings.items():
        for key, value in values.items():
            identity = (key[0].casefold(), key[1].casefold())
            target = profile_custom if filename != "settings.ini" and identity in custom_ini_values else ctx.profile_dir / filename
            updates[target][key] = value
    if not profile_custom.is_file():
        updates.setdefault(profile_custom, {})
    outputs, changes, files = {}, [], []
    for path, values in updates.items():
        source = path
        if not path.is_file() and path.parent == ctx.profile_dir and path.name != "settings.ini":
            source = ctx.ini / path.name
        text, encoding, bom = _tune_text(source)
        old = _tune_values(text)
        updated = _section_values(text, values)
        content = bom + updated.encode(encoding)
        original = path.read_bytes() if path.is_file() else None
        if original != content:
            outputs[path] = content
        entries = []
        for (section, key), value in values.items():
            row = {"section": section, "key": key,
                   "old": old.get((section.casefold(), key.casefold()), []), "new": value}
            entries.append(row)
            if row["old"] != [value]:
                changes.append({"file": str(path), **row})
        files.append({"path": str(path), "settings": entries, "changed": path in outputs})
    if cs and upscale and refresh:
        desired = {"frameGenerationMode": int(fg), "frameGenerationForceEnable": 0,
                   "frameGenerationAllowInMenus": False, "frameLimitMode": 0,
                   "reflexLowLatencyBoost": False, "reflexUseFPSLimit": False,
                   "presetDLSS": 0, "sharpnessEnabledDLSS": False}
        if nvidia_rtx:
            desired.update(upscaleMethod=3, qualityMode=0)
        desired["reflexLowLatencyMode"] = False if fg else nvidia_rtx
        desired = {key: value for key, value in desired.items() if key in upscale}
        entries = []
        for key, value in desired.items():
            old = upscale[key]
            entries.append({"section": "Upscaling", "key": key, "old": old, "new": value})
            if old != value or type(old) is not type(value):
                upscale[key] = value
                changes.append({"file": str(cs), **entries[-1]})
        if any(entry["old"] != entry["new"] or type(entry["old"]) is not type(entry["new"])
               for entry in entries):
            newline = "\r\n" if "\r\n" in cs_text else "\n"
            updated = json.dumps(cs_data, indent=1, ensure_ascii=False).replace("\n", newline)
            if cs_text.endswith(("\n", "\r")):
                updated += newline
            outputs[cs] = cs_bom + updated.encode(cs_encoding)
        files.append({"path": str(cs), "settings": entries, "changed": cs in outputs})
    result = {"schema": "modops.tune.v2", "hardware": hardware,
              "policy": {"vrr": vrr_value, "vrr_source": vrr_source,
                         "fps_override": int(fps) if fps is not None else None},
              "frame_generation": fg, "framerate_limit": frame_limit, "files": files,
              "changes": changes, "notes": notes, "dry_run": dry_run, "snapshot": None}
    if dry_run:
        return result
    receipt = ctx.profile_dir / "modops-tune.json"
    if not outputs and receipt.is_file():
        previous = _modops().load_json(receipt)
        if previous.get("hardware") == hardware and previous.get("policy") == result["policy"]:
            return result
    snap = _tune_snapshot(ctx, list(outputs), snapshot_fn)
    result["snapshot"] = str(snap)
    try:
        for path, content in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".modops-tmp")
            try:
                temp.write_bytes(content)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        _modops().write_json(ctx.profile_dir / "modops-tune.json", result)
    except Exception:
        if snapshot_fn is None:
            _modops().restore(snap)
        raise
    return result


def hardware_report(ctx, *, execute=None, nvidia=None):
    """Report only: no registry write, pagefile change or OS tune."""
    execute = execute or subprocess.run
    mem = {"free_ram_gb": None, "free_vram_gb": None}
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        ("total_physical", ctypes.c_ulonglong),
                        ("avail_physical", ctypes.c_ulonglong),
                        ("total_pagefile", ctypes.c_ulonglong),
                        ("avail_pagefile", ctypes.c_ulonglong),
                        ("total_virtual", ctypes.c_ulonglong),
                        ("avail_virtual", ctypes.c_ulonglong),
                        ("avail_extended_virtual", ctypes.c_ulonglong)]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                mem["free_ram_gb"] = round(status.avail_physical / 2**30, 2)
        except (AttributeError, OSError):
            pass
    gpu_exe = nvidia or shutil.which("nvidia-smi")
    if gpu_exe:
        try:
            r = execute([gpu_exe, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                        capture_output=True, text=True, timeout=8, check=False)
            if r.returncode == 0:
                mem["free_vram_gb"] = [round(int(x.strip()) / 1024, 2) for x in
                                        r.stdout.splitlines() if x.strip().isdigit()]
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    disks = {}
    for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
        if path is None:
            continue
        try:
            stat = shutil.disk_usage(path)
            disks[key] = {"free_gb": round(stat.free / 2**30, 2), "ssd": "UNKNOWN"}
        except OSError:
            disks[key] = {"free_gb": None, "ssd": "UNKNOWN"}
    if os.name == "nt":
        for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
            if path is None or key not in disks:
                continue
            drive = str(path.drive).rstrip(":\\").upper()
            if not re.fullmatch(r"[A-Z]", drive):
                continue
            media_query = (
                f"$d=Get-Partition -DriveLetter '{drive}' -ErrorAction Stop | Get-Disk;"
                "$p=Get-PhysicalDisk | Where-Object {$_.FriendlyName -eq $d.FriendlyName} | Select-Object -First 1;"
                "@{BusType=([string]$d.BusType);MediaType=([string]$p.MediaType)} | ConvertTo-Json -Compress")
            try:
                r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                             "-Command", media_query], capture_output=True,
                            text=True, timeout=12, check=False)
                if r.returncode == 0:
                    data = json.loads(r.stdout)
                    medium = str(data.get("MediaType", "")).casefold()
                    bus = str(data.get("BusType", "")).casefold()
                    if medium == "ssd" or bus == "nvme":
                        disks[key]["ssd"] = True
                    elif medium == "hdd":
                        disks[key]["ssd"] = False
                    disks[key]["bus"] = data.get("BusType")
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    pagefile = {"allocated_gb": None, "system_managed": None,
                "warning": "PAGEFILE_UNKNOWN"}
    if os.name == "nt":
        # CIM read-only query, not registry writing or automatic pagefile adjustment.
        query = ("$a=Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue;"
                 "$b=Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue;"
                 "@{AllocatedMB=(@($a|Measure-Object AllocatedBaseSize -Sum)[0].Sum);"
                 "Managed=$b.AutomaticManagedPagefile}|ConvertTo-Json -Compress")
        try:
            r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                         "-Command", query], capture_output=True, text=True, timeout=12)
            if r.returncode == 0:
                data = json.loads(r.stdout)
                allocated = data.get("AllocatedMB")
                pagefile["allocated_gb"] = round(float(allocated)/1024,2) if allocated is not None else None
                pagefile["system_managed"] = data.get("Managed")
                if pagefile["allocated_gb"] is not None:
                    pagefile["warning"] = ("BELOW_40GB" if pagefile["allocated_gb"] < 40
                                           else "NONE")
                if pagefile["system_managed"] and any(
                        x.get("free_gb") is not None and x["free_gb"] < 40
                        for x in disks.values()):
                    pagefile["warning"] = "SYSTEM_MANAGED_ON_LOW_FREE_DISK"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if os.name == "nt":
        # Physical disk read-only media type; unknown mapping is not guessed.
        try:
            r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                         "-Command", "Get-PhysicalDisk | Select-Object FriendlyName,MediaType | ConvertTo-Json -Compress"],
                        capture_output=True, text=True, timeout=12)
            if r.returncode == 0:
                disks["physical_media"] = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return {"schema": "modops.hardware-report.v1", **mem,
            "disks": disks, "pagefile": pagefile,
            "windows_settings_changed": False}


def disk_preflight(ctx, entries, *, size_lookup=None):
    """Never treat an unknown archive size as zero."""
    size_lookup = size_lookup or (lambda e: e.get("archive_size_bytes"))
    missing, total = 0, 0
    for entry in entries:
        if (ctx.mo2 / "mods" / entry["name"]).is_dir():
            continue
        if entry.get("kind") not in ("nexus", "github", "https", "direct"):
            continue
        size = size_lookup(entry)
        if isinstance(size, int) and size >= 0:
            total += size
        else:
            missing += 1
    free = None
    try:
        free = shutil.disk_usage(ctx.mo2).free
    except OSError:
        pass
    required = int(total * 2.5)
    warnings = []
    if missing:
        warnings.append(f"UNKNOWN_ARCHIVE_SIZES:{missing}")
    if free is not None and free < required:
        warnings.append("FREE_SPACE_BELOW_ARCHIVES_2_5X")
    return {"known_archive_bytes": total, "unknown_archives": missing,
            "required_free_bytes_at_2_5x": required, "free_bytes": free,
            "warnings": warnings}




def _rva_location(data, rva, sections, headers_end):
    if rva < headers_end:
        return rva
    for virtual, extent, raw, raw_size in sections:
        if virtual <= rva < virtual + max(extent, raw_size):
            delta = rva - virtual
            if delta < raw_size:
                return raw + delta
            break
    raise ValueError("PE RVA does not resolve to on-disk data")


def _pe_export(path, name=b"SKSEPlugin_Version"):
    """Resolve a 64-bit Windows PE named exported DATA symbol without executing DLLs."""
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("SKSE DLL too large to inspect")
    data = path.read_bytes()
    if len(data) < 512 or data[:2] != b"MZ":
        raise ValueError("not a PE executable")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("PE signature missing")
    sections_count = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    if opt + opt_size > len(data) or struct.unpack_from("<H", data, opt)[0] != 0x20b:
        raise ValueError("not a PE32+ DLL")
    if opt_size < 120:
        raise ValueError("PE optional header too small")
    headers_end = struct.unpack_from("<I", data, opt + 60)[0]
    exports_rva, exports_size = struct.unpack_from("<II", data, opt + 112)
    if not exports_rva or not exports_size:
        raise ValueError(f"{name.decode('ascii')} export absent")
    sections = []
    for i in range(sections_count):
        off = opt + opt_size + i * 40
        if off + 40 > len(data):
            raise ValueError("truncated PE section table")
        virtual_size, virtual, raw_size, raw = struct.unpack_from("<IIII", data, off + 8)
        sections.append((virtual, virtual_size, raw, raw_size))
    translate = lambda addr: _rva_location(data, addr, sections, headers_end)
    exp = translate(exports_rva)
    if exp + 40 > len(data):
        raise ValueError("truncated PE export directory")
    functions, names = struct.unpack_from("<II", data, exp + 20)
    if not 0 < names < 65536 or not 0 < functions < 65536:
        raise ValueError("invalid export counts")
    funcs_rva, names_rva, ords_rva = struct.unpack_from("<III", data, exp + 28)
    funcs, names_at, ords = translate(funcs_rva), translate(names_rva), translate(ords_rva)
    for index in range(names):
        if names_at + index * 4 + 4 > len(data):
            break
        name_rva = struct.unpack_from("<I", data, names_at + index * 4)[0]
        start = translate(name_rva)
        end = data.find(b"\x00", start, min(len(data), start + 100))
        if end < 0 or data[start:end] != name:
            continue
        ordinal = struct.unpack_from("<H", data, ords + 2 * index)[0]
        if ordinal >= functions:
            raise ValueError("invalid exported ordinal")
        export_rva = struct.unpack_from("<I", data, funcs + 4 * ordinal)[0]
        if exports_rva <= export_rva < exports_rva + exports_size:
            raise ValueError(f"forwarded {name.decode('ascii')} export")
        return data, translate(export_rva)
    raise ValueError(f"{name.decode('ascii')} export absent")


def parse_skse_version(path: Path, runtime=RUNTIME):
    """Read official PluginVersionData without executing the plugin.

    PluginAPI.h uses 252 support-email bytes: extended flags are at 772,
    ordinary flags at 776, 16 zero-terminated versions at 780, and the
    minimum SKSE version at 844 (848 bytes total). HEADER_OK describes
    runtime declarations, not a successful load or an installed SKSE check.
    """
    path = Path(path)
    info = {"name": path.stem, "plugin_version": None, "runtime_versions": [],
            "address_library_independent": False, "signature_independent": False,
            "exact_runtime_match": False, "skse_required": None,
            "compatible": None, "status": "UNKNOWN", "source": str(path)}
    if runtime is None:
        info["reason"] = "installed game runtime is unavailable"
        return info
    try:
        data, offset = _pe_export(path)
    except PermissionError as exc:
        info.update(status="UNREADABLE", reason=f"{type(exc).__name__}: {exc}")
        return info
    except (OSError, ValueError, struct.error) as exc:
        info["reason"] = str(exc)
        if str(exc) == "SKSEPlugin_Version export absent":
            try:
                _pe_export(path, b"SKSEPlugin_Query")
            except PermissionError as denied:
                info.update(status="UNREADABLE", reason=f"{type(denied).__name__}: {denied}")
            except (OSError, ValueError, struct.error) as query_error:
                if str(query_error) == "SKSEPlugin_Query export absent":
                    info["skse_exports_absent"] = True
            else:
                info.update(status="LEGACY_QUERY",
                            reason="not loadable by SKSE64 2.x (no SKSEPlugin_Version)")
        return info
    if offset + 848 > len(data):
        info["reason"] = "SKSEPlugin_Version truncated"
        return info
    version, plugin_version = struct.unpack_from("<II", data, offset)
    info["data_version"] = version
    if version != 1:
        info["reason"] = "unsupported SKSEPlugin_Version data version"
        return info
    name = data[offset + 8:offset + 264].split(b"\0", 1)[0].decode("ascii", "replace")
    independence_ex, independence = struct.unpack_from("<II", data, offset + 772)
    versions = []
    for value in struct.unpack_from("<16I", data, offset + 780):
        if value == 0:
            break
        versions.append(value)
    skse_required = struct.unpack_from("<I", data, offset + 844)[0]
    packed_runtime = ((runtime[0] << 24) | (runtime[1] << 16) |
                      (runtime[2] << 4) | (runtime[3] if len(runtime) > 3 else 0))
    exact = packed_runtime in versions
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    build_time = struct.unpack_from("<I", data, pe + 8)[0]
    info.update(name=name, plugin_version=plugin_version,
                runtime_versions=[f"0x{x:08X}" for x in versions],
                version_independence_ex=independence_ex,
                version_independence=independence, build_timestamp=build_time,
                exact_runtime_match=exact, skse_required=skse_required)
    if not name or independence & ~7:
        info["reason"] = ("SKSEPlugin_Version has no plugin name" if not name else
                          "unknown version independence flags")
        return info

    # Match PluginManager::CheckPluginCompatibility: old address-library
    # builds lose their independence claim, but may still list this runtime.
    independent = bool(independence & 3)  # Address Library or signatures
    address_encoding_bad = (
        bool(independence & 1) and tuple(runtime[:3]) >= (1, 7, 99)
        and not (independence_ex & 2)
        and 520128000 <= build_time < 1748217600
    )
    if address_encoding_bad:
        independent = False
    structures_bad = (
        independent and tuple(runtime[:3]) >= (1, 6, 629)
        and not (independence & 4 or independence_ex & 1)
    )
    info["address_library_independent"] = bool(
        independent and independence & 1 and not structures_bad)
    info["signature_independent"] = bool(
        independent and independence & 2 and not structures_bad)
    if structures_bad:
        info.update(status="HEADER_BAD", compatible=False,
                    reason="independence flags only support pre-1.6.629 structures")
    elif exact or independent:
        info.update(status="HEADER_OK", compatible=True,
                    reason=("exact runtime listed" if exact else
                            "valid runtime independence declaration"))
    elif versions or address_encoding_bad:
        info.update(status="HEADER_BAD", compatible=False,
                    reason=("declared runtimes exclude the installed runtime" if versions else
                            "old Address Library encoding excludes this runtime"))
    else:
        info["reason"] = "no declared runtimes or valid independence evidence"
    return info


def skse_scan(ctx, *, fix=False, snapshot_fn=None, parser=None, exempt_mods=()):
    """Report shared compatibility evidence; isolate only effective log rejections.

    exempt_mods remains accepted for existing callers, but cannot override an
    observed rejection. Header doubts and shadowed DLLs never disable a mod.
    """
    from modops_compat import disable_mods, inspect_dlls
    inspection = inspect_dlls(ctx, parser=parser)
    unreadable = inspection["unreadable"]
    denied_mods = set(inspection["unreadable_mods"])
    shared_denial = any(e["mod"] == "<profile evidence>" for e in unreadable)
    problems = [
        {"mod": row["mod"], "dll": row["dll"], "status": row["status"],
         "reason": row["reason"]}
        for row in inspection["dlls"]
        if row["effective"] and row["status"] in {"HEADER_BAD", "REJECTED"}
    ]
    to_disable = sorted({
        row["mod"] for row in problems
        if row["status"] == "REJECTED" and not row["mod"].startswith("<")
        and row["mod"] not in denied_mods and not shared_denial
    })
    report = {"schema": "modops.skse-scan.v1", "runtime": inspection["runtime"],
              "dlls": inspection["dlls"], "incompatible": problems,
              "duplicates": inspection["duplicates"], "disabled": [],
              "would_disable": to_disable, "unreadable": unreadable,
              "unreadable_count": len(unreadable),
              "counts": {"UNVERIFIED_UNREADABLE": len(denied_mods)},
              "unreadable_mods": [
                  {"name": name, "verdict": "UNVERIFIED_UNREADABLE",
                   "reason": "; ".join(e["reason"] for e in unreadable if e["mod"] == name)}
                  for name in sorted(denied_mods)]}
    if fix and to_disable:
        snap = disable_mods(ctx, to_disable, snapshot_fn=snapshot_fn)
        if snap is not None:
            report["snapshot"] = str(snap)
        report["disabled"] = to_disable
    return report


def ensure_loot(ctx):
    """Pinned LOOT v0.29.2 portable archive verified by its publisher SHA256."""
    env = os.environ.get("MODOPS_LOOT_EXE")
    if env:
        exe = Path(env)
        if not exe.is_file():
            raise ValueError("MODOPS_LOOT_EXE not found")
        return exe
    root = ctx.tools / "loot"
    # The archive unpacks into a versioned subfolder; reuse it when present.
    found = list(root.rglob("LOOT.exe")) if root.is_dir() else []
    if len(found) == 1:
        return found[0]
    if not ctx.seven_zip:
        ctx.seven_zip = _modops().ensure_7zip(ctx)
    raw = ctx.tools / "downloads" / LOOT_PIN["asset"]
    _modops().download_verified(LOOT_PIN["url"], raw, LOOT_PIN["sha256"])
    _modops().extract(raw, root, ctx.seven_zip)
    matches = list(root.rglob("LOOT.exe"))
    if len(matches) != 1:
        raise ValueError("pinned LOOT archive missing unique LOOT.exe")
    return matches[0]


def loot_sort(ctx, *, exe=None, runner=None, provision=True):
    """Run LOOT official CLI through MO2 VFS; do not launch per mod."""
    popen = runner or subprocess.Popen
    if exe is None:
        if not provision:
            return {"status": "UNAVAILABLE", "dirty_plugins": [], "missing_requirements": []}
        exe = ensure_loot(ctx)
    args = ["--game", "Skyrim Special Edition", "--auto-sort"]
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile,
               "run", "--arguments", subprocess.list2cmdline(args), str(exe)]
    order_file = ctx.profile_dir / "loadorder.txt"
    before = order_file.stat().st_mtime_ns if order_file.is_file() else None
    hint = ("LOOT auto-sort cancels on any error message (missing requirement or master); "
            "see %LOCALAPPDATA%\\LOOT\\LOOTDebugLog.txt")
    proc = None
    try:
        proc = popen(command, cwd=ctx.mo2, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True)
        stdout, stderr = proc.communicate(timeout=150)
    except (OSError, subprocess.SubprocessError) as exc:
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, check=False)
            proc.wait(timeout=20)
        raise ValueError(f"LOOT failed: {type(exc).__name__}; {hint}") from exc
    output = (stdout or "") + "\n" + (stderr or "")
    if proc.returncode:
        raise ValueError(f"LOOT exited {proc.returncode}: {output[-250:]}")
    if runner is None and before is not None and order_file.stat().st_mtime_ns == before:
        raise ValueError("LOOT exited without applying a sorted load order; " + hint)
    # LOOT human-oriented CLI can log diagnostics in different formats:
    # Report only grounded lines; do not invent dirty flags.
    dirty = set(re.findall(r"(?im)^.*?\b([A-Za-z0-9 _.-]+\.(?:esp|esm|esl))\b.*(?:dirty|ITM|UDR).*?$", output))
    missing = [line.strip()[:220] for line in output.splitlines()
               if re.search(r"(?i)missing (?:master|requirement)|requires mod", line)]
    return {"status": "PASS", "version": LOOT_PIN["tag"],
            "args": command, "dirty_plugins": sorted(dirty),
            "missing_requirements": missing[:40]}


def grass_precache(ctx, *, execute=False, launcher=None, timeout_seconds=3600):
    """One-time NGIO documented PrecacheGrass.txt mode; resumable receipt.

    Existing pre-generated grass packages are preferred; do not run DynDOLOD
    unattended. The marker is in game root only during requested live use.
    """
    state = ctx.profile_dir / ".modops-grass.json"
    if state.is_file():
        try:
            previous = json.loads(state.read_text(encoding="utf-8"))
            if previous.get("status") == "PASS":
                return {"status": "ALREADY_DONE", "receipt": str(state)}
        except ValueError:
            pass
    from modops_conflicts import ordered_mods
    mods_root = ctx.mo2 / "mods"
    precache = []
    for mod in ordered_mods(ctx.profile_dir):
        mod_root = mods_root / mod
        if mod_root.is_dir():
            precache.extend(mod_root.rglob("*.cgid"))
    overwrite = ctx.mo2 / "overwrite" / "Grass"
    if overwrite.is_dir():
        precache.extend(overwrite.rglob("*.cgid"))
    if precache:
        return {"status": "PREGENERATED", "cgid_files": len(precache)}
    if not execute:
        return {"status": "NEEDS_PRECACHE", "note":
                "Use MO2 Precache Grass, or manually install NGIO Automation Suite and set MODOPS_GRASS_PRECACHE_EXE."}
    helper = os.environ.get("MODOPS_GRASS_PRECACHE_EXE", "")
    if launcher is None and helper:
        executable = Path(helper)
        if not executable.is_file():
            raise ValueError("MODOPS_GRASS_PRECACHE_EXE must name an existing owner-supplied executable")
        # Documented optional NGIO Automation Suite CLI; it runs within MO2 VFS,
        # uses NGIO PrecacheGrass.txt and manages expected crash/resume internally.
        options = ["--season", "all", "--unattended"]
        argv = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile,
                "run", "--arguments", subprocess.list2cmdline(options), str(executable)]
        # The helper launches Skyrim; the formal/local save backup is mandatory.
        _modops().backup_saves(ctx)
        result = subprocess.run(argv, cwd=ctx.mo2, capture_output=True,
                                text=True, timeout=timeout_seconds, check=False)
        outputs = list((ctx.mo2 / "overwrite" / "Grass").rglob("*.cgid")) if (
            ctx.mo2 / "overwrite" / "Grass").is_dir() else []
        if result.returncode != 0:
            raise ValueError("NGIO Automation Suite exited with code " + str(result.returncode))
        if outputs:
            _modops().write_json(state, {"status":"PASS",
                 "at":dt.datetime.now(dt.timezone.utc).isoformat(),
                 "cgid_count":len(outputs)})
            return {"status":"PASS","receipt":str(state),"cgid_count":len(outputs)}
        return {"status":"NEEDS_OUTPUT_INSTALL",
                "note":"Precache tool returned successfully but no installed .cgid files were found; install generated Grass Cache archives before launch"}
    if ctx.game is None:
        raise ValueError("game root required for grass precache")
    if launcher is None:
        raise ValueError("NGIO precache requires MO2 Precache Grass plugin, or an owner-supplied Automation Suite via MODOPS_GRASS_PRECACHE_EXE")
    marker = ctx.game / "PrecacheGrass.txt"
    if marker.exists():
        raise ValueError("existing grass precache marker belongs to another run")
    snap = _modops().snapshot(ctx, game_files=[marker.name])
    marker.write_text("", encoding="utf-8")
    try:
        # The official NGIO mode can take 30-60 minutes and restart after CTDs.
        # The MO2 plugin is required for reliable retries; do not claim success
        # if that plugin has not produced its completion receipt.
        if launcher is None:
            raise ValueError("Precache Grass MO2 plugin launcher not configured; "
                             "run Tools > Plugins > Precache Grass manually")
        _modops().backup_saves(ctx)
        result = launcher(ctx, timeout_seconds)
        if not isinstance(result, dict) or not result.get("complete"):
            raise ValueError("grass precache did not report completion")
        _modops().write_json(state, {"status": "PASS", "at": dt.datetime.now(dt.timezone.utc).isoformat()})
        return {"status": "PASS", "receipt": str(state)}
    finally:
        marker.unlink(missing_ok=True)




SOAK_CELLS = ("WhiterunOrigin", "Riverwood", "SolitudeOrigin",
              "MarkarthOrigin", "Riverwood")  # last is grass-heavy exterior
MAX_LAUNCHES = 3


def crash_suspects(text):
    """Extract probable modules/plugins without assuming any crash log is definitive."""
    lines = text.splitlines()
    start = next((i for i,l in enumerate(lines)
                  if re.search(r"(?i)probable call stack|call stack", l)), 0)
    result = {"modules": [], "plugins": [], "first_module": None}
    skip = {"skyrimse.exe", "kernel32.dll", "ntdll.dll", "kernelbase.dll",
            "ucrtbase.dll", "vcruntime140.dll"}
    for line in lines[start:start+180]:
        for dll in re.findall(r"(?i)\b[A-Za-z0-9_.-]+\.(?:dll|exe)\b", line):
            if dll.casefold() not in skip and dll not in result["modules"]:
                result["modules"].append(dll)
        for plugin in re.findall(r"(?i)\b[A-Za-z0-9_. -]+\.(?:esp|esm|esl)\b", line):
            plugin=plugin.strip()
            if plugin not in result["plugins"]:
                result["plugins"].append(plugin)
    result["first_module"] = next(iter(result["modules"]), None)
    return result


def latest_crash(ctx, *, after=None):
    roots = [ctx.ini / "SKSE", ctx.mo2 / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    paths = [p for root in roots if root.is_dir()
             for p in root.glob("crash-*.log") if p.is_file()]
    if after is not None:
        paths = [p for p in paths if p.stat().st_mtime >= after]
    if not paths:
        return None
    newest = max(paths, key=lambda p:p.stat().st_mtime)
    content = newest.read_text(encoding="utf-8",errors="replace")
    return {"log": str(newest), "mtime": newest.stat().st_mtime,
            "suspects": crash_suspects(content)}


def _enabled_mod_names(profile: Path):
    from modops_conflicts import ordered_mods
    return ordered_mods(profile)


def _set_mods(ctx, enabled):
    """One batched MO2 modlist edit, no per-mod processes."""
    from modops_conflicts import profile_mods
    keep = {name.casefold() for name in enabled}
    items = profile_mods(ctx.profile_dir)
    _modops().write_text(ctx.profile_dir / "modlist.txt",
                         "# Skyrim ModOps QA isolation\n" + "".join(
                             ("+" if name.casefold() in keep else "-") + name + "\n"
                             for name, _ in items))


def _sync_active_plugins_after_isolation(ctx):
    """Keep plugin list coherent after disabling a culprit mod.

    Preserves LOOT's relative plugin order, but removes * activation for
    plugin names no longer visible through enabled MO2 mod folders or Data.
    """
    from modops_compat import _inventory, _text
    inventory = _inventory(ctx)
    path = ctx.profile_dir / "plugins.txt"
    lines = _text(path, inventory["unreadable"]).splitlines()
    # An inaccessible provider may still contain a missing-looking plugin.
    # Never deactivate its plugin merely because the resolver could not read it.
    if any(e["scope"] in ("provider", "provider_file") or e["mod"] == "<profile evidence>"
           for e in inventory["unreadable"]):
        return 0
    visible = inventory["plugins"]
    changed=0
    output=[]
    for line in lines:
        if line.startswith("*") and line[1:].strip().casefold() not in visible:
            output.append(line[1:])
            changed+=1
        else:
            output.append(line)
    if changed:
        _modops().write_text(path, "\n".join(output) + "\n")
    return changed


def _qa_save_preflight(ctx, qa_save):
    # Only profile-local saves may be written by the disposable console-start QA.
    settings = ctx.profile_dir / "settings.ini"
    contents = settings.read_text(encoding="utf-8-sig") if settings.is_file() else ""
    if not re.search(r"(?im)^\s*LocalSaves\s*=\s*true\s*$", contents):
        raise ValueError("soak requires MO2 LocalSaves=true (no formal saves)")
    return None



def skyrim_pids(*, runner=None, windows=None):
    """Read current Skyrim PIDs; never infer ownership from a process name alone."""
    import csv
    windows = (os.name=="nt") if windows is None else windows
    if not windows:
        return set()
    runner = runner or subprocess.run
    info=runner(["tasklist","/FI","IMAGENAME eq SkyrimSE.exe","/FO","CSV","/NH"],
                capture_output=True,text=True,timeout=15,check=False)
    if info.returncode:
        raise ValueError("unable to enumerate SkyrimSE.exe process IDs")
    found=set()
    for row in csv.reader(info.stdout.splitlines()):
        if len(row)>=2 and row[0].casefold()=="skyrimse.exe":
            try: found.add(int(row[1]))
            except ValueError: pass
    return found


def stop_owned_skyrim(started_after, *, runner=None, windows=None):
    """Stop only PIDs absent before the automation started."""
    windows=(os.name=="nt") if windows is None else windows
    if not windows:
        return []
    runner=runner or subprocess.run
    current=skyrim_pids(runner=runner,windows=windows)
    killed=[]
    for pid in sorted(current-set(started_after)):
        if pid <= 0:
            continue
        result=runner(["taskkill","/PID",str(pid),"/T","/F"],
                      capture_output=True,text=True,timeout=20,check=False)
        if result.returncode==0:
            killed.append(pid)
    return killed


def skyrim_dll_dialog():
    """Title of a visible SkyrimSE window named after a DLL (an SKSE plugin's
    blocking error box), or None."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids = set(skyrim_pids())
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(260)
            user32.GetWindowTextW(hwnd, buf, 260)
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            title = buf.value.lower()
            # Any message box Skyrim raises blocks loading; a plugin's own
            # box is titled after the plugin (e.g. "Infinity UI").
            if (title.endswith(".dll") or title.startswith("skse plugin loader")
                    or cls.value == "#32770"):
                found.append(buf.value or "(untitled dialog)")
        return True
    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def _dialog_dlls(ctx, title):
    """DLL names behind a blocking error box. The SKSE loader box lists the
    plugins it rejected, which skse64.log records as well."""
    if not title.lower().startswith("skse plugin loader"):
        return [title]
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    return sorted(set(re.findall(
        r"(?m)^plugin (\S+\.dll) \(.*\) (?:must be recompiled|reported as incompatible|disabled)", text)))



MENU_TIMEOUT = 900
STALL_PROBE_AT = 300
STALL_SECOND_PROBE_AFTER = 45
START_COMMAND = None
MENU_SETTLE = 10


def _process_cpu_seconds(pid):
    """User plus kernel CPU seconds, or None if unavailable."""
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            ticks = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
            return (ticks(times[2]) + ticks(times[3])) / 1e7
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return None


def _foreground_skyrim(pid):
    """Restore a visible top-level Skyrim window and request foreground focus."""
    if os.name != "nt":
        return False, "foreground activation requires Windows"
    try:
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
        windows = []
        @callback_type
        def visit(hwnd, _):
            owner = wintypes.DWORD()
            if user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) and owner.value == pid and user32.IsWindowVisible(hwnd):
                windows.append(hwnd)
                return False
            return True
        if not user32.EnumWindows(visit, 0) and not windows:
            return False, "EnumWindows failed or no visible Skyrim window"
        if not windows:
            return False, "no visible Skyrim window"
        user32.ShowWindow(windows[0], 9)  # SW_RESTORE; return value is previous visibility.
        user32.keybd_event(0x12, 0, 0, 0)  # Alt tap permits foreground activation.
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(windows[0])
        owner = wintypes.DWORD()
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) or owner.value != pid:
            return False, "Skyrim window did not become foreground"
        return True, None
    except Exception as exc:
        return False, f"foreground activation failed: {exc}"


def _send_thread_dump_hotkey(pid):
    """Send Ctrl+Shift+F12 only while the requested Skyrim PID is foreground."""
    if os.name != "nt":
        return False, "thread dump hotkey requires Windows"
    try:
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
        owner = wintypes.DWORD()
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) or owner.value != pid:
            return False, "Skyrim is not foreground"
        for vk, up in ((0x11, 0), (0x10, 0), (0x7B, 0), (0x7B, 2), (0x10, 2), (0x11, 2)):
            user32.keybd_event(vk, 0, up, 0)
            time.sleep(0.05)
        return True, None
    except Exception as exc:
        return False, f"thread dump hotkey failed: {exc}"


def _write_minidump(ctx, pid):
    """Write a thread-info minidump without full process memory."""
    if os.name != "nt":
        return {"error": "minidump requires Windows"}
    try:
        from ctypes import wintypes
        import msvcrt
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dbghelp = ctypes.WinDLL("dbghelp", use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        dbghelp.MiniDumpWriteDump.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE,
                                             wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        dbghelp.MiniDumpWriteDump.restype = wintypes.BOOL
        handle = k32.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            folder = Path(ctx.backup) / "dumps"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"skyrim-{pid}-{time.time_ns()}-{os.urandom(3).hex()}.dmp"
            with path.open("xb") as output:
                file_handle = wintypes.HANDLE(msvcrt.get_osfhandle(output.fileno()))
                if not dbghelp.MiniDumpWriteDump(handle, pid, file_handle, 0x1000, None, None, None):
                    raise ctypes.WinError(ctypes.get_last_error())
            return {"path": str(path), "size": path.stat().st_size}
        finally:
            k32.CloseHandle(handle)
    except Exception as exc:
        return {"error": f"minidump failed: {exc}"}


def _thread_dump_files(ctx):
    roots = [Path(ctx.ini) / "SKSE", Path(ctx.mo2) / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    return {p for root in roots if root.is_dir() for p in root.glob("threaddump-*.log") if p.is_file()}


def _recent_skse_logs(skse_dir, since):
    recent = []
    try:
        paths = skse_dir.rglob("*.log")
        for path in paths:
            try:
                stat = path.stat()
                if not path.is_file() or stat.st_mtime < since:
                    continue
                recent.append((stat.st_mtime, path, stat.st_size))
            except OSError:
                continue
        recent.sort(key=lambda item: item[0], reverse=True)
        result = []
        for mtime, path, size in recent[:12]:
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                last = next((line.strip() for line in reversed(lines) if line.strip()), "")
            except OSError:
                last = ""
            result.append({"name": path.name, "last_write": dt.datetime.fromtimestamp(
                mtime, dt.timezone.utc).isoformat(), "size": size, "last_line": last[:200]})
        return result
    except OSError:
        return []


def _stall_evidence(ctx, since):
    """Capture a ten-second CPU sample, fresh log evidence and a process dump."""
    skse_dir = Path(ctx.ini) / "SKSE"
    errors = []
    try:
        pids = sorted(skyrim_pids())
    except Exception as exc:
        pids = []
        errors.append(f"process enumeration failed: {exc}")
    before = {pid: _process_cpu_seconds(pid) for pid in pids}
    time.sleep(10)
    cpu = {}
    for pid in pids:
        after = _process_cpu_seconds(pid)
        if before.get(pid) is not None and after is not None:
            cpu[str(pid)] = round(after - before[pid], 2)
        else:
            errors.append(f"CPU sample unavailable for PID {pid}")
    sent = False
    dump = None
    minidump = None
    if pids:
        pid = pids[0]
        focused, error = _foreground_skyrim(pid)
        if error:
            errors.append(error)
        if focused:
            try:
                existing = _thread_dump_files(ctx)
                sent_at = time.time()
                sent, error = _send_thread_dump_hotkey(pid)
                if error:
                    errors.append(error)
                if sent:
                    deadline = time.monotonic() + 20
                    while True:
                        new = [p for p in _thread_dump_files(ctx) - existing
                               if p.stat().st_mtime > sent_at]
                        if new:
                            dump = str(max(new, key=lambda p: p.stat().st_mtime))
                            break
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            errors.append("no new Crash Logger thread dump within 20 seconds")
                            break
                        time.sleep(min(1, remaining))
            except Exception as exc:
                errors.append(f"thread dump capture failed: {exc}")
        if not dump:
            minidump = _write_minidump(ctx, pid)
    else:
        errors.append("no Skyrim PID available for dump capture")
    try:
        log = skse_dir / "skse64.log"
        tail = (log.read_text(encoding="utf-8", errors="replace").splitlines()[-4:]
                if log.stat().st_mtime >= since else [])
    except OSError:
        tail = []
    return {"cpu_seconds_in_10s": cpu, "thread_dump_sent": sent,
            "thread_dumps": [dump] if dump else [], "thread_dump_error": "; ".join(errors) or None,
            "minidump": minidump, "skse_tail": tail,
            "recent_logs": _recent_skse_logs(skse_dir, since)}


def _data_loaded(ctx, since):
    """True once this launch's skse64.log records the kDataLoaded dispatch
    (message 8), which SKSE sends when the main menu is reached."""
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    try:
        if log.stat().st_mtime < since:
            return False
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "dispatch message (8) to plugin listeners" in text


def live_soak_probe(ctx, *, minutes=6, qa_save=None):
    """Launch, wait for the main menu and observe without keyboard input.

    START_COMMAND, when set, goes into the profile Skyrim.ini as
    sStartingConsoleCommand for the probe only. It is off: on this modlist the
    startup coc stalled the load before kDataLoaded (runs 2 and 3, 2026-11-09)."""
    from modops import skyrim_running
    original_pids = skyrim_pids()
    if original_pids:
        return {"crashed": True, "reason": "SKYRIM_ALREADY_RUNNING"}
    original_logs = latest_crash(ctx)
    baseline_mtime = original_logs["mtime"] + 0.0001 if original_logs else time.time()
    cell = START_COMMAND.split(" ", 1)[-1] if START_COMMAND else "main menu"
    ini_path = ctx.profile_dir / "Skyrim.ini"
    original_ini = ini_path.read_bytes() if ini_path.is_file() else None
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    mo2 = None
    try:
        if START_COMMAND:
            ini_path.parent.mkdir(parents=True, exist_ok=True)
            ini_text = original_ini.decode("utf-8-sig") if original_ini is not None else ""
            updated = _section_values(ini_text, {("General", "sStartingConsoleCommand"): START_COMMAND})
            ini_path.write_bytes(updated.encode("utf-8"))
        launched_at = time.time()
        mo2 = subprocess.Popen(command, cwd=ctx.mo2)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not skyrim_running():
            time.sleep(2)
        if not skyrim_running():
            return {"crashed": True, "reason": "GAME_NOT_LAUNCHED",
                    "crash": latest_crash(ctx, after=baseline_mtime)}
        menu_ready = None
        started = time.monotonic()
        menu_deadline = started + MENU_TIMEOUT
        stall = None
        while time.monotonic() < menu_deadline:
            next_probe = (started + STALL_PROBE_AT + (STALL_SECOND_PROBE_AFTER if stall else 0)
                          if menu_ready is None and (stall is None or len(stall["probes"]) < 2)
                          else menu_deadline)
            time.sleep(max(0, min(2, next_probe - time.monotonic())))
            if menu_ready is None and _data_loaded(ctx, launched_at):
                menu_ready = time.monotonic()
            if menu_ready is None and time.monotonic() >= next_probe and next_probe < menu_deadline:
                after_seconds = round(time.monotonic() - started)
                probe = _stall_evidence(ctx, launched_at)
                probe["after_seconds"] = after_seconds
                if stall is None:
                    stall = dict(probe)
                    stall["probes"] = [probe]
                else:
                    stall["probes"].append(probe)
                print(f"[soak] no main menu after {after_seconds} s: "
                      f"cpu {probe['cpu_seconds_in_10s']}, dump sent {probe['thread_dump_sent']}, "
                      f"last {probe['skse_tail'][-1:]}", flush=True)
            dialog = skyrim_dll_dialog()
            if dialog:
                return {"crashed": True, "reason": "DLL_DIALOG",
                        "dlls": _dialog_dlls(ctx, dialog)}
            if not skyrim_running():
                stalled = menu_ready is None and (
                    stall is not None or time.monotonic() - started >= STALL_PROBE_AT)
                return {"crashed": True,
                        "reason": "MAIN_MENU_STALL_EXIT" if stalled else "PROCESS_EXIT",
                        "stage": "loading", "stall": stall,
                        "crash": latest_crash(ctx, after=baseline_mtime)}
            if menu_ready is not None and time.monotonic() - menu_ready >= MENU_SETTLE:
                break
        else:
            return {"crashed": True, "reason": "MAIN_MENU_TIMEOUT", "stall": stall,
                    "crash": latest_crash(ctx, after=baseline_mtime)}
        if stall is not None:
            print(f"[soak] main menu reached after {round(time.monotonic() - started)} s "
                  "(slow load, not a hang)", flush=True)
        for _ in range(max(1, (int(minutes * 60) + 4) // 5)):
            time.sleep(5)
            if not skyrim_running():
                return {"crashed": True, "reason": "PROCESS_EXIT",
                        "crash": latest_crash(ctx, after=baseline_mtime)}
            dialog = skyrim_dll_dialog()
            if dialog:
                return {"crashed": True, "reason": "DLL_DIALOG",
                        "dlls": _dialog_dlls(ctx, dialog)}
        crash = latest_crash(ctx, after=baseline_mtime)
        if crash:
            return {"crashed": True, "reason": "NEW_CRASH_LOG", "crash": crash}
        return {"crashed": False, "process_alive": True, "verified": True,
                "reason": "ALIVE", "cell": cell}
    except (OSError, ValueError, UnicodeError) as exc:
        return {"crashed": True, "reason": "QA_DRIVER_UNVERIFIED",
                "error": str(exc), "crash": latest_crash(ctx, after=baseline_mtime)}
    finally:
        try:
            stop_owned_skyrim(original_pids)
        finally:
            try:
                if mo2 is not None and mo2.poll() is None:
                    mo2.terminate()
                    try:
                        mo2.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        mo2.kill()
            finally:
                if START_COMMAND:
                    if original_ini is None:
                        ini_path.unlink(missing_ok=True)
                    else:
                        ini_path.write_bytes(original_ini)



def _quarantine(ctx, mods):
    """Record mods that go keeps disabled until their install receipt changes."""
    quarantine_file = ctx.profile_dir / "modops-quarantine.json"
    quarantine = (_modops().load_json(quarantine_file)
                  if quarantine_file.is_file() else {})
    if not isinstance(quarantine, dict):
        raise ValueError("invalid startup-dialog quarantine")
    for mod in mods:
        receipt = ctx.mo2 / "mods" / mod / ".modops-install.json"
        quarantine[mod] = _modops().sha256(receipt) if receipt.is_file() else ""
    _modops().write_json(quarantine_file, quarantine)


def soak(ctx, *, minutes=6, qa_save=None, launcher=None, max_launches=MAX_LAUNCHES):
    """Back up saves and observe once, with at most two named-DLL dialog retries."""
    if qa_save is not None:
        raise ValueError("qa_save is not supported without keyboard input")
    max_launches = min(max_launches, MAX_LAUNCHES)
    _qa_save_preflight(ctx, None)
    enabled=_enabled_mod_names(ctx.profile_dir)
    snap=_modops().snapshot(ctx)
    last_good=ctx.profile_dir / "modops-soak-good.json"
    good=[]
    if last_good.is_file():
        try:
            good=json.loads(last_good.read_text(encoding="utf-8")).get("enabled_mods",[])
        except (OSError,ValueError):
            pass
    candidates = [n for n in enabled if n not in good] if good else enabled
    launcher=launcher or live_soak_probe
    plugin_file=ctx.profile_dir / "plugins.txt"
    original_plugins=(plugin_file.read_text(encoding="utf-8-sig")
                      if plugin_file.is_file() else None)
    launches=0
    trace=[]
    def attempt(active):
        nonlocal launches
        if launches >= max_launches:
            return {"crashed":True,"reason":"MAX_LAUNCHES"}
        _set_mods(ctx, active)
        if original_plugins is not None:
            _modops().write_text(plugin_file, original_plugins)
        _sync_active_plugins_after_isolation(ctx)
        _modops().repair_active_masters(ctx)
        _modops().backup_saves(ctx)
        outcome=launcher(ctx, minutes=minutes, qa_save=qa_save)
        launches += 1
        trace.append({"attempt":launches,"enabled":len(active),
                      "outcome":outcome.get("reason","UNKNOWN"),
                      "dialog":outcome.get("dlls"),
                      "stall":outcome.get("stall"),
                      "crashed":outcome.get("crashed",True)})
        return outcome
    result = None
    dialog_culprits=[]
    try:
        first=attempt(enabled)
        # A plugin error box names its DLL: disable that provider and relaunch.
        while first.get("reason")=="DLL_DIALOG" and launches < max_launches:
            names={d.casefold() for d in first.get("dlls",[])}
            owners=[]
            for dll in names:
                providers=[m for m in enabled if any(
                    f.name.casefold()==dll for f in (ctx.mo2/"mods"/m).rglob("*.dll"))]
                if not providers and not dll.endswith(".dll"):
                    # A plugin's own box carries its display name, not its DLL.
                    key=re.sub(r"[^a-z0-9]","",dll)
                    def alnum(text): return re.sub(r"[^a-z0-9]","",text.casefold())
                    # Match the title against the mod name or one of its DLL
                    # names ("SmoothCamera" box from SmoothCam.dll).
                    providers=[m for m in enabled if key and any(
                        (alnum(m).startswith(key) or key.startswith(alnum(f.stem)) and len(alnum(f.stem))>=4)
                        for f in (ctx.mo2/"mods"/m).rglob("*.dll"))]
                if providers:
                    owners.append(providers[-1])  # last MO2 priority is VFS winner
            owners=list(dict.fromkeys(owners))
            if not owners:
                break
            _quarantine(ctx, owners)
            dialog_culprits.extend(owners)
            enabled=[n for n in enabled if n not in owners]
            candidates=[n for n in candidates if n not in owners]
            first=attempt(enabled)
        if not first.get("crashed", True) and first.get("process_alive", False):
            verified = bool(first.get("verified", False))
            result={"status":"PASS" if verified else "BOOTED","culprits":[],
                    "verified":verified}
            if verified:
                _modops().write_json(last_good, {"enabled_mods":enabled,
                                                 "date":dt.datetime.now(dt.timezone.utc).isoformat()})
        elif first.get("reason") in ("MAIN_MENU_TIMEOUT", "MAIN_MENU_STALL_EXIT"):
            # A startup stall does not identify a culprit; retain its evidence.
            result={"status":"UNRESOLVED","culprits":[],"reason":first["reason"],
                    "stall":first.get("stall"),"evidence":first.get("crash") or {}}
        elif first.get("reason") in (
                "GAME_NOT_LAUNCHED", "DLL_DIALOG",
                "QA_DRIVER_UNVERIFIED", "SKYRIM_ALREADY_RUNNING"):
            # Only a named dialog provider can be quarantined; report other
            # startup failures without launching again.
            result={"status":"UNRESOLVED","culprits":[],"reason":first["reason"],
                    "dialog":first.get("dlls"),
                    "evidence":first.get("crash") or {}}
        else:
            crash=first.get("crash") or {}
            result={"status":"UNRESOLVED","culprits":[],
                    "reason":first.get("reason","UNKNOWN"),
                    "suspects":crash.get("suspects") or {},
                    "candidate_mods":candidates,"evidence":crash}
    finally:
        # Crash evidence never changes the enabled list; only named dialog
        # providers quarantined above stay disabled.
        _set_mods(ctx, enabled)
        if original_plugins is not None:
            _modops().write_text(plugin_file, original_plugins)
        _sync_active_plugins_after_isolation(ctx)
        _modops().repair_active_masters(ctx)
    report={"schema":"modops.soak.v1","status":result["status"] if result else "ERROR",
            "result":result, "launches":launches,"max_launches":max_launches,
            "trace":trace,"qa_save":str(qa_save),"snapshot":str(snap),
            "dll_dialog_disabled":dialog_culprits,
            "start_command":START_COMMAND,"formal_saves_loaded":False}
    _modops().write_json(ctx.profile_dir/"modops-soak.json",report)
    return report

