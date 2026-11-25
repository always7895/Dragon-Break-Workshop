"""Read-only runtime-fit evidence, with narrowly evidence-backed quarantine."""
from __future__ import annotations

import configparser
import json
import math
import os
import re
import stat
import struct
from collections import Counter, defaultdict
from pathlib import Path, PureWindowsPath

from modops_conflicts import profile_mods


def _modops():
    import modops
    return modops


def _runtime(ctx, unreadable):
    try:
        observed = _modops().file_version(ctx.game / "SkyrimSE.exe") if ctx.game else "unknown"
    except OSError as exc:
        _unreadable(unreadable, "<profile evidence>", ctx.game or ctx.profile_dir, exc)
        observed = "unknown"
    parts = tuple(int(x) for x in observed.split(".")) if re.fullmatch(r"\d+(?:\.\d+){2,3}", observed) else ()
    return observed, (parts + (0,) * (4 - len(parts))) if parts else None


def _packed(runtime):
    return (runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | runtime[3]


def _unreadable(errors, mod, path, exc, scope="file"):
    artifact = {"kind": "filesystem", "mod": mod, "name": Path(path).name,
                "path": str(path), "status": "UNREADABLE", "effective": True,
                "scope": scope, "error": f"{type(exc).__name__}: {exc}",
                "reason": f"{path}: {type(exc).__name__}: {exc}"}
    if not any(e["mod"] == mod and e["path"] == str(path) for e in errors):
        errors.append(artifact)
    return artifact


def _text(path, errors, mod="<profile evidence>"):
    try:
        path.stat()
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except FileNotFoundError:
        return ""
    except OSError as exc:
        _unreadable(errors, mod, path, exc)
        return ""


def _profile(ctx, errors):
    return [(line[1:].strip(), line[0] == "+")
            for line in _text(ctx.profile_dir / "modlist.txt", errors).splitlines()
            if line[:1] in ("+", "-") and line[1:].strip()]


def _directory_files(folder, mod, scope, inventory, suffixes):
    """Keep failed scans distinct from an empty directory; never hide denied stat."""
    try:
        if not stat.S_ISDIR(folder.stat().st_mode):
            return []
        inventory["folders"].add(folder)
        with os.scandir(folder) as scan:
            paths = sorted(Path(entry.path) for entry in scan
                           if Path(entry.name).suffix.casefold() in suffixes)
    except FileNotFoundError:
        return []
    except OSError as exc:
        _unreadable(inventory["unreadable"], mod, folder, exc, scope)
        return None
    files = []
    for path in paths:
        try:
            if stat.S_ISREG(path.stat().st_mode):
                files.append(path)
        except OSError as exc:
            _unreadable(inventory["unreadable"], mod, path, exc, scope + "_file")
    return files


def _inventory(ctx):
    errors = []
    profile = _profile(ctx, errors)
    providers = [("<overwrite>", ctx.mo2 / "overwrite")]
    providers.extend((name, ctx.mo2 / "mods" / name) for name, on in profile if on)
    if ctx.game:
        providers.append(("<game Data>", ctx.game / "Data"))
    result = {"skse": defaultdict(list), "plugins": {}, "mod_plugins": defaultdict(list),
              "unreadable": errors, "folders": set(), "profile": profile, "installed": {},
              "priority": {mod: i for i, (mod, _) in enumerate(providers)}}
    for mod, folder in providers:
        files = _directory_files(folder, mod, "provider", result, {".esp", ".esm", ".esl"})
        if files is None:
            continue
        for path in files:
            result["mod_plugins"][mod.casefold()].append(path)
            result["plugins"].setdefault(path.name.casefold(),
                                        {"name": path.name, "path": path, "provider": mod})
        for path in _directory_files(folder / "SKSE" / "Plugins", mod, "skse", result,
                                     {".dll", ".bin"}) or []:
            result["skse"][path.name.casefold()].append((mod, path))
        if not mod.startswith("<"):
            result["installed"][mod.casefold()] = _installed_versions(folder, errors)
    return result


def _winner_unknown(inventory, mod, name, skse=False):
    rank = inventory["priority"][mod]
    scopes = {"provider", "skse"} if skse else {"provider"}
    file_scopes = {"skse_file"} if skse else {"provider_file"}
    return any(inventory["priority"].get(e["mod"], -1) < rank and
               (e["scope"] in scopes or (e["scope"] in file_scopes and e["name"].casefold() == name.casefold()))
               for e in inventory["unreadable"])


def _read_log(ctx, runtime, unreadable):
    path = ctx.ini / "SKSE" / "skse64.log"
    result = {"path": str(path), "mtime": None, "runtime_matches": False, "events": []}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        result["mtime"] = path.stat().st_mtime
    except FileNotFoundError:
        return result
    except OSError as exc:
        result.update(_unreadable(unreadable, "<profile evidence>", path, exc))
        return result
    # If an appended log contains multiple launches, only the last is evidence.
    launches = list(re.finditer(r"(?im)^SKSE64 runtime: initialize.*$", text))
    if launches:
        text = text[launches[-1].start():]
    first = text.splitlines()[0] if text else ""
    packed = re.search(r"version\s*=\s*[\d.]+\s+([0-9a-fA-F]{8})\b", first)
    dotted = re.search(r"(?im)^\s*(?:runtime|game(?: runtime)?|skyrim(?: runtime)?)(?: version)?\s*[:=]\s*(\d+\.\d+\.\d+(?:\.\d+)?)", text)
    result["runtime_line"] = first if packed else (dotted.group(0) if dotted else "")
    result["runtime_matches"] = bool(runtime and ((packed and int(packed.group(1), 16) == _packed(runtime)) or
        (not packed and dotted and tuple(int(x) for x in dotted.group(1).split(".")) + (0,) * (4 - len(dotted.group(1).split("."))) == runtime)))
    current = None
    for line in text.splitlines():
        checking = re.search(r"(?i)\bchecking plugin\s+(.+?\.dll)\b", line)
        if checking:
            current = checking.group(1).strip('" ')
        plugin = re.search(r"(?i)\bplugin\s+[\"']?(.+?\.dll)\b", line)
        # Named paths are evidence, not the display name in '(version name ...)'.
        named = plugin.group(1).strip('" ') if plugin else None
        loaded = "loaded correctly" in line.casefold()
        rejected = bool(re.search(
            r"(?i)disabled|incompatible|could(?:n't| not) load|failed to load|not a valid plugin|"
            r"must be recompiled for new address library|no version data|LE plugin cannot be used with SE|"
            r"does not appear to be an SKSE plugin|crashed during (?:post)?load", line))
        if (loaded or rejected) and (named or current):
            result["events"].append({"plugin_path": named or current,
                                     "status": "LOADED" if loaded else "REJECTED", "line": line.strip()})
        if not checking:
            current = None
    return result


def _log_path_matches(ctx, logged, dll):
    normalized = logged.replace("\\", "/").strip('"').casefold()
    basename = PureWindowsPath(logged).name.casefold()
    if basename != dll.name.casefold():
        return False
    if "/" not in normalized:
        return True
    candidates = {str(dll).replace("\\", "/").casefold(),
                  "skse/plugins/" + basename, "data/skse/plugins/" + basename}
    if ctx.game:
        candidates.add(str(ctx.game / "Data" / "SKSE" / "Plugins" / dll.name).replace("\\", "/").casefold())
    return normalized in candidates


def dll_file_version(path):
    """Read VS_FIXEDFILEINFO from PE RT_VERSION, never execute a DLL or guess bytes."""
    try:
        if path.stat().st_size > 128 * 1024 * 1024:
            return ""
        data = path.read_bytes()
        if data[:2] != b"MZ":
            return ""
        pe = struct.unpack_from("<I", data, 0x3c)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            return ""
        count = struct.unpack_from("<H", data, pe + 6)[0]
        opt_size = struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        directory = 112 if magic == 0x20b else 96 if magic == 0x10b else 0
        if not directory or opt_size < directory + 24:
            return ""
        resource_rva, resource_size = struct.unpack_from("<II", data, opt + directory + 16)
        if not resource_rva or not resource_size:
            return ""
        from modops_stability import _rva_location
        sections = []
        for i in range(count):
            extent, virtual, raw_size, raw = struct.unpack_from("<IIII", data, opt + opt_size + i * 40 + 8)
            sections.append((virtual, extent, raw, raw_size))
        headers = struct.unpack_from("<I", data, opt + 60)[0]
        locate = lambda rva: _rva_location(data, rva, sections, headers)
        base = locate(resource_rva)

        def entries(relative):
            if relative + 16 > resource_size:
                raise ValueError("resource directory out of bounds")
            named, ids = struct.unpack_from("<HH", data, base + relative + 12)
            if relative + 16 + (named + ids) * 8 > resource_size:
                raise ValueError("resource entries out of bounds")
            return [struct.unpack_from("<II", data, base + relative + 16 + i * 8) for i in range(named + ids)]

        roots = [target for ident, target in entries(0) if ident == 16 and target & 0x80000000]
        for root in roots:
            for _, name_target in entries(root & 0x7fffffff):
                if not name_target & 0x80000000:
                    continue
                for _, leaf in entries(name_target & 0x7fffffff):
                    if leaf & 0x80000000 or leaf + 16 > resource_size:
                        continue
                    rva, size = struct.unpack_from("<II", data, base + leaf)
                    start = locate(rva)
                    block = data[start:start + size]
                    key = "VS_VERSION_INFO\0".encode("utf-16-le")
                    if len(block) < 6 + len(key) or block[6:6 + len(key)] != key:
                        continue
                    length, value_size, kind = struct.unpack_from("<HHH", block)
                    value = (6 + len(key) + 3) & ~3
                    if kind != 0 or value_size < 52 or length > len(block) or value + 52 > length:
                        continue
                    signature, _, hi, lo = struct.unpack_from("<IIII", block, value)
                    if signature == 0xfeef04bd:
                        return f"{hi >> 16}.{hi & 65535}.{lo >> 16}.{lo & 65535}"
    except PermissionError:
        raise
    except (OSError, ValueError, struct.error):
        pass
    return ""


def _freshness_reference(ctx, mod, dll):
    observed = dll.stat()
    reference = observed.st_mtime
    if mod in ("<overwrite>", "<game Data>"):
        # Extraction can preserve old mtimes; creation records the new file.
        return max(reference, observed.st_ctime, getattr(observed, "st_birthtime", 0))
    receipt = ctx.mo2 / "mods" / mod / ".modops-install.json"
    try:
        return max(reference, receipt.stat().st_mtime)
    except FileNotFoundError:
        return reference


def inspect_dlls(ctx, *, parser=None, inventory=None):
    from modops_stability import parse_skse_version
    inventory = inventory if inventory is not None else _inventory(ctx)
    unreadable = inventory["unreadable"]
    observed, runtime = _runtime(ctx, unreadable)
    log = _read_log(ctx, runtime, unreadable)
    records, duplicates = [], []
    for key, providers in inventory["skse"].items():
        if not key.endswith(".dll"):
            continue
        uncertain_winner = _winner_unknown(inventory, providers[0][0], key, skse=True)
        if len(providers) > 1:
            duplicates.append({"dll": providers[0][1].name, "providers": [m for m, _ in providers],
                               "winner": None if uncertain_winner else providers[0][0]})
        for index, (mod, dll) in enumerate(providers):
            evidence, file_version = None, ""
            effective = index == 0 and not uncertain_winner
            try:
                reference = _freshness_reference(ctx, mod, dll)
                file_version = dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status = header.get("status", "HEADER_OK" if header.get("compatible") else "UNKNOWN")
                reason = header.get("reason", status)
                if header.get("status") == "UNREADABLE":
                    _unreadable(unreadable, mod, dll, PermissionError(reason), "skse_file")
                if status != "UNREADABLE" and effective and log["runtime_matches"] and log["mtime"] > reference:
                    matching = [event for event in log["events"]
                                if _log_path_matches(ctx, event["plugin_path"], dll)]
                    if matching:
                        no_version = lambda event: bool(re.search(
                            r"(?i)\bno version data\b", event["line"]))
                        if header.get("skse_exports_absent") and all(map(no_version, matching)):
                            evidence = matching[-1]
                            status, reason = "NON_PLUGIN", evidence["line"]
                        else:
                            decisive = [event for event in matching if not no_version(event)]
                            evidence = (decisive[-1] if header.get("skse_exports_absent") and decisive
                                        else matching[-1])
                            status, reason = evidence["status"], evidence["line"]
                if status != "UNREADABLE" and uncertain_winner:
                    status, reason = "UNKNOWN", "higher-priority provider unreadable; winning DLL unverified"
            except PermissionError as exc:
                error = _unreadable(unreadable, mod, dll, exc, "skse_file")
                status, reason = "UNREADABLE", error["reason"]
                header = {"status": status, "compatible": None, "reason": reason}
            except (OSError, ValueError, struct.error) as exc:
                status, reason = "UNKNOWN", str(exc)
                header = {"status": status, "compatible": None, "reason": reason}
            records.append({"kind": "skse_dll", "dll": dll.name, "mod": mod, "path": str(dll),
                            "source": str(dll), "name": header.get("name", dll.stem),
                            "status": status, "effective": effective,
                            "winner": None if uncertain_winner else providers[0][0],
                            "reason": reason, "header": header, "log_evidence": evidence,
                            "compatible": status in ("LOADED", "HEADER_OK"), "file_version": file_version})
    return {"runtime": observed, "dlls": records, "duplicates": duplicates, "log": log,
            "unreadable": unreadable,
            "unreadable_mods": sorted({e["mod"] for e in unreadable if not e["mod"].startswith("<")})}


def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    names = {name.casefold() for name in mods}
    enabled = [name for name, on in profile_mods(ctx.profile_dir) if on]
    selected = [name for name in enabled if name.casefold() in names]
    if not selected:
        return None
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, [name for name in enabled if name not in selected])
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)


def _plugin_header(path):
    with path.open("rb") as stream:
        top = stream.read(24)
        if len(top) != 24 or top[:4] != b"TES4":
            raise ValueError("TES4 header missing")
        size, flags = struct.unpack_from("<II", top, 4)
        if size > 16 * 1024 * 1024:
            raise ValueError("TES4 header too large")
        data = stream.read(size)
    if len(data) != size:
        raise ValueError("truncated TES4 header")
    masters, form_version = [], None
    at, extended = 0, None
    while at < len(data):
        if at + 6 > len(data):
            raise ValueError("truncated TES4 subrecord")
        tag, length = data[at:at + 4], struct.unpack_from("<H", data, at + 4)[0]
        at += 6
        if extended is not None:
            length, extended = extended, None
        if at + length > len(data):
            raise ValueError("TES4 subrecord exceeds header")
        if tag == b"XXXX":
            if length != 4:
                raise ValueError("invalid extended TES4 subrecord")
            extended = struct.unpack_from("<I", data, at)[0]
        elif tag == b"HEDR" and length >= 12:
            form_version = struct.unpack_from("<f", data, at)[0]
        elif tag == b"MAST":
            masters.append(data[at:at + length].rstrip(b"\0").decode("cp1252", "replace"))
        at += length
    return {"flags": flags, "masters": masters,
            "form_version": round(form_version, 4) if form_version is not None and math.isfinite(form_version) else None,
            "record_form_version": struct.unpack_from("<H", top, 20)[0]}


def _plugin_artifact(path, active, order, visible, runtime, unresolved_providers=False):
    from modops_stability import scan_formids
    key = path.name.casefold()
    row = {"kind": "plugin", "name": path.name, "path": str(path), "active": key in active,
           "effective": True, "status": "UNKNOWN", "missing_masters": [], "late_masters": []}
    try:
        path.stat()
        info = _plugin_header(path)
        row.update(info)
        if not row["active"]:
            row.update(status="INACTIVE", reason="plugin not active in plugins.txt")
            return row
        missing = [m for m in info["masters"] if m.casefold() not in active or
                   (m.casefold() not in visible and not unresolved_providers)]
        unverified = [m for m in info["masters"] if m.casefold() in active and
                      m.casefold() not in visible and unresolved_providers]
        late = [m for m in info["masters"] if m not in missing and m not in unverified and
                order.get(m.casefold(), len(order)) >= order.get(key, -1)]
        row.update(missing_masters=missing, late_masters=late, unverified_masters=unverified)
        problems = []
        if missing:
            problems.append("missing active masters: " + ", ".join(missing))
        if late:
            problems.append("masters must load earlier: " + ", ".join(late))
        if key not in order:
            problems.append("active plugin absent from loadorder.txt")
        version = info["form_version"]
        known_version = version is not None and runtime is not None
        if known_version and (version <= 0 or version > (1.71 if runtime >= (1, 6, 1130, 0) else 1.70)):
            problems.append(f"TES4 HEDR {version} unsupported by installed runtime")
        light = path.suffix.casefold() == ".esl" or bool(info["flags"] & 0x200)
        row["light"] = light
        if light:
            scanned = scan_formids(path)
            lower = 0 if runtime and runtime >= (1, 6, 1130, 0) and version is not None and version >= 1.71 else 0x800
            row["esl_new_records"] = scanned["new_records"]
            row["esl_min_formid"] = lower
            if scanned["new_records"] > 0x1000 - lower or any(not lower <= n <= 0xfff for n in scanned["new_ids"]):
                problems.append("ESL new FormIDs exceed runtime/header light-plugin limits")
        row["status"] = "PLUGIN_BAD" if problems else "PLUGIN_OK" if known_version else "UNKNOWN"
        row["reason"] = "; ".join(problems) if problems else "masters/order and TES4/ESL checked" if known_version else "TES4 HEDR/runtime unavailable"
        if unverified and not problems:
            row.update(status="UNKNOWN", reason="master provider unreadable: " + ", ".join(unverified))
    except PermissionError as exc:
        row.update(status="UNREADABLE", error=f"{type(exc).__name__}: {exc}", reason=str(exc))
    except (OSError, ValueError, struct.error) as exc:
        if row["missing_masters"]:
            row["status"] = "PLUGIN_BAD"
            row["reason"] = "missing active masters: " + ", ".join(row["missing_masters"]) + "; " + str(exc)
        else:
            row["reason"] = str(exc)
    return row


def _installed_versions(folder, unreadable):
    result = []
    receipt = folder / ".modops-install.json"
    text = _text(receipt, unreadable, folder.name)
    if text:
        try:
            record = json.loads(text)
            if isinstance(record, dict) and record.get("version"):
                result.append({"source": "install_receipt", "version": str(record["version"]), "path": str(receipt)})
        except ValueError:
            pass
    meta = folder / "meta.ini"
    text = _text(meta, unreadable, folder.name)
    if text:
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read_string(text)
            value = cp.get("General", "version", fallback="").strip()
            if value:
                result.append({"source": "meta.ini", "version": value, "path": str(meta)})
        except (ValueError, configparser.Error):
            pass
    return result


def _normalized_version(value):
    text = str(value).strip().casefold()
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text)
    if match:
        parts = [int(n) for n in match.group(1).split(".")]
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        return tuple(parts)
    return text


def _drift(row):
    values = [("catalogue.version", row["catalogue_version"]),
              ("catalogue.file_version", row["catalogue_file_version"])]
    values.extend((v["source"], v["version"]) for v in row["installed_versions"])
    values.extend((a["dll"] + ".VS_FIXEDFILEINFO", a["file_version"]) for a in row["artifacts"]
                  if a["kind"] == "skse_dll" and a["file_version"])
    # Package and DLL versions can deliberately differ: drift is advisory, not rejection.
    present = [(source, str(value)) for source, value in values if value]
    if len({_normalized_version(v) for _, v in present}) <= 1:
        return []
    return [{"source": source, "version": value} for source, value in present]


def _implicit_masters(ctx, inventory):
    names = list(_modops().BASE_MASTERS)
    if not ctx.game:
        return names
    data_names = {p.name.casefold() for p in inventory["mod_plugins"]["<game data>"]}
    for line in _text(ctx.game / "Skyrim.ccc", inventory["unreadable"]).splitlines():
        name = line.strip()
        if not name or name.startswith(("#", ";")):
            continue
        if name.casefold() in data_names:
            names.append(name)
        else:
            # A denied Data scan/stat cannot prove a creation inactive.
            for error in tuple(inventory["unreadable"]):
                if error["mod"] == "<game Data>" and (
                        error["scope"] == "provider" or
                        (error["scope"] == "provider_file" and error["name"].casefold() == name.casefold())):
                    _unreadable(inventory["unreadable"], "<profile evidence>",
                                Path(error["path"]), PermissionError(error["error"]))
    return list(dict.fromkeys(name.casefold() for name in names))


def _fixed_file_version(value):
    """Parse only a verifiable four-part VS_FIXEDFILEINFO file version."""
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", value):
        return None
    return tuple(int(part) for part in value.split("."))


def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    inventory = _inventory(ctx)
    unreadable = inventory["unreadable"]
    if entries is None:
        text = _text(ctx.catalogue, unreadable)
        catalogue = json.loads(text) if text else {"entries": []}
        entries = [e for e in catalogue["entries"] if e.get("enabled", True)]
    selected = {e["name"].casefold(): e for e in entries if e.get("enabled", True)}
    profile = inventory["profile"]
    enabled = [name for name, on in profile if on]
    priority = {name.casefold(): i for i, (name, _) in enumerate(profile)}
    enabled_keys = {n.casefold() for n in enabled}
    for name in enabled:
        selected.setdefault(name.casefold(), {"name": name, "kind": "uncatalogued"})
    dll_report = inspect_dlls(ctx, inventory=inventory)
    intentional_overrides, unexpected_duplicates = [], []
    for duplicate in dll_report["duplicates"]:
        winner = duplicate.get("winner")
        winner_entry = selected.get(winner.casefold()) if isinstance(winner, str) else None
        dependencies = winner_entry.get("dependencies", []) if winner_entry else []
        allowed = {name.casefold() for name in dependencies if isinstance(name, str)} \
                  if isinstance(dependencies, list) else set()
        losers = [name for name in duplicate["providers"] if name != winner]
        rows = [artifact for artifact in dll_report["dlls"]
                if artifact["dll"].casefold() == duplicate["dll"].casefold()]
        loaded = next((item for item in rows if item["mod"] == winner and
                       item["effective"] and item["status"] == "LOADED"), None)
        winner_version = _fixed_file_version(loaded.get("file_version")) if loaded else None
        loser_versions = [
            _fixed_file_version(item.get("file_version"))
            for item in rows if item["mod"] in losers]
        if (winner_entry and losers and
                all(name.casefold() in allowed for name in losers) and
                winner_version is not None and len(loser_versions) == len(losers) and
                all(version is not None and winner_version >= version
                    for version in loser_versions)):
            intentional_overrides.append({**duplicate, "reason": "declared update overrides base dependency",
                                          "winner_file_version": loaded["file_version"]})
        else:
            unexpected_duplicates.append(duplicate)
    dll_report["duplicates"] = unexpected_duplicates
    observed, runtime = _runtime(ctx, unreadable)
    by_mod = defaultdict(list)
    for artifact in dll_report["dlls"]:
        by_mod[artifact["mod"].casefold()].append(artifact)
    visible = inventory["plugins"]
    active_names = [line[1:].strip() for line in _text(ctx.profile_dir / "plugins.txt", unreadable).splitlines()
                    if line.startswith("*") and line[1:].strip()]
    implicit = _implicit_masters(ctx, inventory)
    active_names = implicit + active_names
    active = {n.casefold() for n in active_names}
    order_text = _text(ctx.profile_dir / "loadorder.txt", unreadable)
    ordered = [line.strip() for line in order_text.splitlines()
               if line.strip() and not line.startswith("#")] if order_text else active_names
    implicit_keys = {name.casefold() for name in implicit}
    ordered = implicit + [name for name in ordered if name.casefold() not in implicit_keys]
    order = {name.casefold(): i for i, name in enumerate(ordered)}
    unresolved = any(e["scope"] in ("provider", "provider_file") for e in unreadable)
    for key, item in visible.items():
        artifact = _plugin_artifact(item["path"], active, order, visible, runtime, unresolved)
        if artifact["status"] == "UNREADABLE":
            _unreadable(unreadable, item["provider"], item["path"],
                        PermissionError(artifact["reason"]), "provider_file")
        elif _winner_unknown(inventory, item["provider"], key):
            artifact.update(effective=False, status="UNKNOWN",
                            reason="higher-priority provider unreadable; winning plugin unverified")
        by_mod[item["provider"].casefold()].append(artifact)
    skse_files = inventory["skse"]
    address_name = "versionlib-" + "-".join(str(n) for n in runtime) + ".bin" if runtime else ""
    address_winner = skse_files.get(address_name, [])
    address_uncertain = (_winner_unknown(inventory, address_winner[0][0], address_name, skse=True)
                         if address_winner else any(e["scope"] in ("provider", "skse", "skse_file") for e in unreadable))
    address = {"kind": "address_library", "name": address_name or "unknown runtime",
               "status": "UNKNOWN" if address_uncertain or not runtime else "PRESENT" if address_winner else "MISSING",
               "path": str(address_winner[0][1]) if address_winner else None,
               "winner": address_winner[0][0] if address_winner and not address_uncertain else None,
               "reason": "provider unreadable; runtime database unverified" if address_uncertain else
                         "winning runtime database present" if address_winner else "runtime database not found"}
    installed = {}
    for key, entry in selected.items():
        folder = ctx.mo2 / "mods" / entry["name"]
        installed[key] = (inventory["installed"].get(key, []) if key in enabled_keys
                          else _installed_versions(folder, unreadable))
        for path in inventory["mod_plugins"][key]:
            winner = visible.get(path.name.casefold())
            if winner and winner["path"] != path:
                by_mod[key].append({"kind": "plugin", "name": path.name, "path": str(path),
                                    "status": "SHADOWED", "active": False, "effective": False,
                                    "winner": winner["provider"], "reason": "higher-priority provider wins"})
        if key in enabled_keys:
            for name in entry.get("plugins", []):
                if name.casefold() in active and name.casefold() not in visible:
                    by_mod[key].append({"kind": "plugin", "name": name, "status": "UNKNOWN", "active": True,
                                        "effective": True, "reason": "active plugin file unavailable"})
        has_database = any(any(mod.casefold() == key for mod, _ in providers)
                           for name, providers in skse_files.items() if name.startswith("versionlib-") and name.endswith(".bin"))
        needs_database = any(a["kind"] == "skse_dll" and a["effective"] and
                             a["header"].get("address_library_independent") for a in by_mod[key])
        if key in enabled_keys and (has_database or "address library" in key or needs_database):
            by_mod[key].append(dict(address))
    for error in unreadable:
        by_mod[error["mod"].casefold()].append(error)
    shared_errors = by_mod["<profile evidence>"]
    mods = []
    for key, entry in selected.items():
        folder = ctx.mo2 / "mods" / entry["name"]
        artifacts = by_mod[key] + shared_errors
        denied = [a for a in artifacts if a["status"] == "UNREADABLE"]
        bad = [a for a in artifacts if a.get("effective", True) and a.get("active", True) and
               a["status"] in ("REJECTED", "HEADER_BAD", "PLUGIN_BAD", "MISSING")]
        uncertain = [a for a in artifacts if a["status"] == "UNKNOWN" or
                     (a.get("effective", True) and a["status"] not in ("LOADED", "PLUGIN_OK", "PRESENT"))]
        if denied:
            verdict, reason = "UNVERIFIED_UNREADABLE", "; ".join(dict.fromkeys(a["reason"] for a in denied))
        elif bad:
            verdict = "DOES_NOT_FIT"
            reason = "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['reason']}" for a in bad)
        elif key not in enabled_keys or folder not in inventory["folders"]:
            verdict, reason = "FITS_UNVERIFIED", "not enabled/installed in this profile"
        elif not artifacts:
            verdict, reason = "FITS_UNVERIFIED", "data/assets only; no runtime-fit evidence"
        elif uncertain or not any(a.get("effective", True) for a in artifacts):
            verdict, reason = "FITS_UNVERIFIED", "; ".join(sorted({a["status"] for a in uncertain})) or "all artifacts shadowed"
        else:
            verdict, reason = "FITS", "winning artifacts checked; all SKSE DLLs have current matching-runtime load evidence"
        row = {"name": entry["name"], "source_kind": entry.get("kind", "unknown"),
               "catalogue_version": entry.get("version", ""), "catalogue_file_version": entry.get("file_version", ""),
               "installed_versions": installed[key], "artifacts": artifacts,
               "priority": priority.get(key), "enabled": key in enabled_keys, "verdict": verdict, "reason": reason}
        row["version_drift"] = _drift(row)
        mods.append(row)
    mods.sort(key=lambda row: (row["priority"] is None, row["priority"] if row["priority"] is not None else 0, row["name"].casefold()))
    counts = {status: sum(row["verdict"] == status for row in mods)
              for status in ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")}
    eligible = [row["name"] for row in mods if row["enabled"] and row["verdict"] == "DOES_NOT_FIT" and
                any(a.get("effective", True) and a.get("active", True) and
                    (a["status"] == "REJECTED" or a.get("missing_masters")) for a in row["artifacts"])]
    launch_blockers = [
        {"mod": row["name"], "plugin": artifact.get("name", ""),
         "reason": artifact.get("reason", "PLUGIN_BAD")}
        for row in mods if row["enabled"] for artifact in row["artifacts"]
        if artifact["status"] == "PLUGIN_BAD" and
           artifact.get("effective", True) and artifact.get("active", True)]
    # A DLL the catalogue marks runtime-incompatible, or one with only the
    # legacy SKSEPlugin_Query export, cannot load on this runtime: stop before launch.
    for row in mods:
        if not row["enabled"]:
            continue
        marked = {str(n).replace("\\", "/").rsplit("/", 1)[-1].casefold() for n in
                  selected[row["name"].casefold()].get("runtime_incompatible_dlls", [])
                  if isinstance(n, str)}
        for artifact in row["artifacts"]:
            if artifact.get("kind") != "skse_dll" or not artifact.get("effective"):
                continue
            if artifact["dll"].casefold() in marked:
                reason = "catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)"
            elif artifact["status"] == "LEGACY_QUERY":
                reason = "RUNTIME_INCOMPATIBLE_DLL: " + artifact["reason"]
            else:
                continue
            launch_blockers.append({"mod": row["name"], "plugin": artifact["dll"],
                                    "reason": reason})
    result = {"schema": "modops.compat.v1", "runtime": observed, "profile": ctx.profile,
              "mods": mods, "counts": counts, "duplicates": dll_report["duplicates"],
              "intentional_dll_overrides": intentional_overrides,
              "launch_blockers": launch_blockers,
              "dll_status_counts": dict(Counter(a["status"] for a in dll_report["dlls"] if a["effective"])),
              "log": dll_report["log"], "address_library": address,
              "unreadable": unreadable, "unreadable_count": len(unreadable),
              "would_disable": eligible, "disabled": [], "snapshot": None,
              "external_artifacts": [a for key in ("<overwrite>", "<game data>", "<profile evidence>") for a in by_mod[key]]}
    if payload is not None:
        result["payload"] = payload
    if fix and eligible:
        result["snapshot"] = disable_mods(ctx, eligible, snapshot_fn=snapshot_fn)
        result["disabled"] = eligible
    if write_reports:
        for name in ("modops-compat.json", "modops-compat.md"):
            try:
                if name.endswith(".json"):
                    _modops().write_json(ctx.profile_dir / name, result)
                else:
                    _modops().write_text(ctx.profile_dir / name, _markdown(result))
            except PermissionError as exc:
                result.setdefault("report_write_errors", []).append(str(exc))
                print(f"[compat] UNREADABLE report destination {name}: {exc}")
    return result


def summary(report):
    counts = report["counts"]
    line = (f"[compat] runtime {report['runtime']}: " + ", ".join(f"{key}={counts[key]}" for key in
            ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")) +
            f"; UNREADABLE paths={report['unreadable_count']}; duplicate DLLs={len(report['duplicates'])}; "
            f"version drift={sum(bool(m['version_drift']) for m in report['mods'])}")
    overrides = report.get("intentional_dll_overrides", [])
    if overrides:
        line += "\n[compat] intentional_dll_overrides: " + "; ".join(
            f"{item['dll']}: {item['winner']} overrides " +
            ", ".join(name for name in item["providers"] if name != item["winner"])
            for item in overrides)
    return line


def _markdown(report):
    def cell(value):
        return str(value if value is not None else "-").replace("|", "\\|").replace("\n", " ")
    lines = [f"# Compatibility: {report['profile']}", "", summary(report), "",
             "Highest MO2 priority first. FITS is artifact evidence, not a gameplay or save-safety approval.",
             "Version drift is advisory: package and DLL versions may intentionally differ.", "",
             "| Priority | Mod | Source | Catalogue / file version | Installed evidence | Artifacts | Verdict / reason |",
             "|---|---|---|---|---|---|---|"]
    for row in report["mods"]:
        installed = "; ".join(v["source"] + "=" + v["version"] for v in row["installed_versions"]) or "unknown"
        artifacts = "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['status']}" +
                              (" (shadowed)" if not a.get("effective", True) else "") +
                              (f" [file {a['file_version']}]" if a.get("file_version") else "") for a in row["artifacts"])
        reason = row["verdict"] + ": " + row["reason"] + ("; VERSION_DRIFT" if row["version_drift"] else "")
        values = (row["priority"], row["name"], row["source_kind"],
                  f"{row['catalogue_version']} / {row['catalogue_file_version']}", installed, artifacts, reason)
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    if report["duplicates"]:
        lines.extend(["", "## Duplicate DLL providers", ""])
        lines.extend(f"- {d['dll']}: winner {d['winner']}; providers {', '.join(d['providers'])}" for d in report["duplicates"])
    if report["disabled"]:
        lines.extend(["", "Quarantined: " + ", ".join(report["disabled"])])
    return "\n".join(lines) + "\n"
