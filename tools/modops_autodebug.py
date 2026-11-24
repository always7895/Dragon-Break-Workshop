"""Offline Windows crash triage from minidumps, event logs, SKSE/Papyrus evidence.

No debugger, upload, game launch or Nexus automation. A probable mod is
reported only from a named provider, a plugincheck finding or a probable
Crash Logger frame. Stack-only and system-module hits are evidence, not blame.
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import json
import os
import re
import struct
import subprocess
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # console children never open a window
import time
from pathlib import Path

SYSTEM_DLLS = {"skyrimse.exe", "enginefixes.dll", "gameoverlayrenderer64.dll",
               "gameoverlayrenderer.dll", "steamclient64.dll", "steamclient.dll",
               "ucrtbase.dll", "kernel32.dll", "kernelbase.dll", "ntdll.dll",
               "user32.dll", "win32u.dll", "msvcp140.dll", "vcruntime140.dll"}
MAX_DUMP_BYTES = 1 << 33


class DumpError(ValueError):
    pass


def read_minidump(path, *, max_hits=40):
    """Parse validated minidump ranges, the faulting context and module stack."""
    blob = Path(path).read_bytes()
    if not 32 <= len(blob) <= MAX_DUMP_BYTES or blob[:4] != b"MDMP":
        raise DumpError("invalid minidump header")
    sig, version, count, directory = struct.unpack_from("<4I", blob)
    if count > 1000 or directory + 12 * count > len(blob):
        raise DumpError("invalid minidump directory")
    streams = {}
    for i in range(count):
        tag, length, offset = struct.unpack_from("<III", blob, directory + 12 * i)
        if offset + length > len(blob):
            raise DumpError("minidump stream out of bounds")
        streams[tag] = (offset, length)
    if 4 not in streams or 6 not in streams:
        raise DumpError("minidump lacks module or exception stream")

    def load_string(offset):
        if offset + 4 > len(blob):
            raise DumpError("invalid module name offset")
        count = struct.unpack_from("<I", blob, offset)[0]
        if count > 1 << 16 or offset + 4 + count > len(blob) or count % 2:
            raise DumpError("invalid UTF-16 module name")
        return blob[offset + 4:offset + 4 + count].decode("utf-16le", "replace")

    mod_pos, mod_length = streams[4]
    if mod_length < 4:
        raise DumpError("truncated module list")
    n = struct.unpack_from("<I", blob, mod_pos)[0]
    if n > 10000 or 4 + n * 108 > mod_length:
        raise DumpError("invalid module count")
    modules = []
    for i in range(n):
        at = mod_pos + 4 + i * 108
        base, size, _, timestamp, str_pos = struct.unpack_from("<QIIII", blob, at)
        name = load_string(str_pos).replace("/", "\\").split("\\")[-1]
        modules.append((base, size, name, timestamp))
    modules.sort()
    bases = [m[0] for m in modules]

    def where(address):
        i = bisect.bisect_right(bases, address) - 1
        if i >= 0 and address < modules[i][0] + modules[i][1]:
            return f"{modules[i][2]}+0x{address - modules[i][0]:X}"
        return None

    ex_pos, ex_size = streams[6]
    if ex_size < 168:
        raise DumpError("truncated exception stream")
    tid, _, code, flags, parent, address, count_params = struct.unpack_from(
        "<IIIIQQI", blob, ex_pos)
    if count_params > 15:
        raise DumpError("too many exception parameters")
    parameters = list(struct.unpack_from("<15Q", blob, ex_pos + 40))[:count_params]
    ctx_size, ctx_pos = struct.unpack_from("<II", blob, ex_pos + 160)
    if ctx_pos + ctx_size > len(blob) or ctx_size < 0x100:
        raise DumpError("faulting thread context missing")
    rsp = struct.unpack_from("<Q", blob, ctx_pos + 0x98)[0]
    rip = struct.unpack_from("<Q", blob, ctx_pos + 0xF8)[0]

    memory = []
    if 9 in streams:
        pos, length = streams[9]
        if length < 16:
            raise DumpError("truncated Memory64List")
        ranges, base = struct.unpack_from("<QQ", blob, pos)
        if ranges > 100000 or 16 + 16 * ranges > length:
            raise DumpError("bad memory64 range count")
        pointer = base
        for i in range(ranges):
            start, amount = struct.unpack_from("<QQ", blob, pos + 16 + 16 * i)
            if pointer + amount > len(blob):
                raise DumpError("memory64 bytes out of file")
            memory.append((start, amount, pointer))
            pointer += amount
    elif 5 in streams:
        pos, length = streams[5]
        if length < 4:
            raise DumpError("truncated memory list")
        ranges = struct.unpack_from("<I", blob, pos)[0]
        if ranges > 100000 or 4 + 16 * ranges > length:
            raise DumpError("invalid memory count")
        for i in range(ranges):
            start, amount, pointer = struct.unpack_from("<QII", blob, pos + 4 + i * 16)
            if pointer + amount > len(blob):
                raise DumpError("memory range outside dump")
            memory.append((start, amount, pointer))
    memory.sort()
    starts = [item[0] for item in memory]
    hits = []
    counts = collections.Counter()
    seen = set()
    for step in range(6000):
        slot = rsp + step * 8
        index = bisect.bisect_right(starts, slot) - 1
        if index < 0:
            break
        start, length, offset = memory[index]
        if slot + 8 > start + length:
            break
        value = struct.unpack_from("<Q", blob, offset + slot - start)[0]
        mapped = where(value)
        if mapped is None:
            continue
        counts[mapped.split("+", 1)[0]] += 1
        if mapped not in seen and len(hits) < max_hits:
            hits.append(mapped)
            seen.add(mapped)
    return {"schema": "modops.minidump.v1", "exception_code": f"0x{code:08X}",
            "fail_fast_parameter": parameters[0] if code == 0xC0000409 and parameters else None,
            "faulting_module": where(address), "rip": where(rip),
            "thread_id": tid, "stack_hits": hits, "module_counts": dict(counts)}


def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else Path(
        os.environ.get("LOCALAPPDATA", "")) / "CrashDumps"
    try:
        files = [p for p in root.glob("SkyrimSE.exe.*.dmp")
                 if p.is_file() and p.stat().st_mtime >= after]
    except OSError:
        return None
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def event_evidence(after, *, runner=subprocess.run):
    """Read the Windows Application event log only; never change the log."""
    if os.name != "nt":
        return None
    stamp = dt.datetime.fromtimestamp(after).strftime("%Y-%m-%dT%H:%M:%S")
    ps = ("$t=[datetime]::Parse('" + stamp + "'); "
          "Get-WinEvent -FilterHashtable @{LogName='Application';StartTime=$t;"
          "ProviderName=@('Application Error','Windows Error Reporting')} "
          "-ErrorAction SilentlyContinue | "
          "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | "
          "Select-Object -First 1 TimeCreated,Id,ProviderName,Message | "
          "ConvertTo-Json -Compress -Depth 3")
    try:
        output = runner(["powershell.exe", "-NoProfile", "-NonInteractive",
                         "-Command", ps], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        if output.returncode == 0 and output.stdout.strip():
            return json.loads(output.stdout)
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _safe_lines(path, n):
    try:
        return [repr(line) for line in Path(path).read_bytes().splitlines()[-n:]]
    except OSError:
        return []


def _skse_logs(ctx, since):
    base = Path(ctx.ini) / "SKSE"
    try:
        files = [p for p in base.glob("*.log")
                 if p.is_file() and p.stat().st_mtime >= since]
    except OSError:
        return []
    out = []
    for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)[:5]:
        tail = _safe_lines(p, 1)
        out.append({"file": p.name, "last_line": tail[-1] if tail else None})
    return out


def _providers(ctx):
    """Only enabled mods; highest MO2 priority is the winning DLL provider."""
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(Path(ctx.profile_dir)):
        folder = Path(ctx.mo2) / "mods" / mod / "SKSE" / "Plugins"
        if folder.is_dir():
            for path in folder.glob("*.dll"):
                lookup[path.name.casefold()] = mod
    return lookup


def select_evidence_culprit(ctx, triage, *, gate_report=None, crash_mapping=None):
    """Ignore base game/system DLLs and never blame a heuristic stack-only hit."""
    reasons = []
    providers = _providers(ctx)
    ignored = []
    for module in triage.get("stack_hits", []):
        dll = module.split("+", 1)[0].casefold()
        if dll in SYSTEM_DLLS or dll.startswith(("api-ms-", "ext-ms-")):
            ignored.append(module)
    triage["ignored_modules"] = ignored
    fault = (triage.get("faulting_module") or "").split("+", 1)[0].casefold()
    if fault in providers and fault not in SYSTEM_DLLS:
        reasons.append(("SKSE_DLL_FAULT", providers[fault]))
    # A plugin the gate already deactivated cannot have caused this crash.
    gate_report = gate_report or {}
    deactivated = {str(name).casefold() for name in gate_report.get("disabled", [])}
    active = {name.casefold() for name in _active_plugin_names(ctx)}
    for row in gate_report.get("scanned", []):
        plugin = str(row.get("plugin", "")).casefold()
        if (row.get("status") == "MALFORMED" and row.get("provider")
                and plugin in active and plugin not in deactivated):
            reasons.append(("MALFORMED_PLUGIN", row["provider"]))
    mapping = (crash_mapping or {}).get("mapping") or crash_mapping or {}
    # Only an explicitly [P]robable call-stack frame is attribution.
    # Loaded-plugin tables, FormIDs, and [S]tack-scan frames are context,
    # never sufficient reason to disable a played-save dependency.
    if mapping.get("probable_mod") and mapping.get("stack_source") == "P":
        reasons.append(("CRASHLOGGER_PROBABLE", mapping["probable_mod"]))
    names = set(name for _, name in reasons)
    triage["probable_mod"] = next(iter(names)) if len(names) == 1 else "unknown"
    triage["probable_reasons"] = [{"type": typ, "mod": mod} for typ, mod in reasons]
    return triage["probable_mod"]


def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run,
            gate_report=None, crash_mapping=None, event_reader=None,
            dump_finder=None, dump_reader=None, papyrus_reader=None,
            skse_reader=None):
    """All evidence sources are injectable for offline, game-free tests."""
    event_reader = event_evidence if event_reader is None else event_reader
    dump_finder = newest_dump if dump_finder is None else dump_finder
    dump_reader = read_minidump if dump_reader is None else dump_reader
    papyrus_reader = _safe_lines if papyrus_reader is None else papyrus_reader
    skse_reader = _skse_logs if skse_reader is None else skse_reader
    """Gather evidence without creating a game, a dump, or any external upload."""
    out = {"schema": "modops.triage.v1", "after": launched_at,
           "dump": None, "event": None, "papyrus_tail": [], "skse_logs": [],
           "probable_mod": "unknown", "stack_hits": [], "ignored_modules": []}
    dump = dump_finder(launched_at, root=dump_root)
    if dump:
        try:
            info = dump_reader(dump)
            out.update(info)
            out["dump"] = str(dump)
        except (DumpError, OSError, struct.error) as exc:
            out["dump_error"] = f"{type(exc).__name__}: {exc}"
    out["event"] = event_reader(launched_at, runner=runner)
    out["papyrus_tail"] = papyrus_reader(
        Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log", 5)
    out["skse_logs"] = skse_reader(ctx, launched_at)
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping)
    print(f"[triage] dump: {out.get('exception_code', 'unavailable')} "
          f"fault {out.get('faulting_module') or 'unknown'}")
    print(f"[triage] stack modules: {len(out['stack_hits'])}; "
          f"Application event: {'found' if out['event'] else 'unavailable'}")
    print(f"[triage] probable mod: {out['probable_mod']}; "
          f"SKSE logs: {len(out['skse_logs'])}; Papyrus lines: {len(out['papyrus_tail'])}")
    return out


PROTECTED_PREFIXES = ("SKSE64", "Address Library for SKSE Plugins",
                      "SSE Engine Fixes")


def protected_framework(name):
    lower = name.casefold()
    if any(lower.startswith(prefix.casefold()) for prefix in PROTECTED_PREFIXES):
        return True
    # The actual official entry is "SkyUI". Its versioned names are
    # protected, but an unrelated "SkyUI - XYZ Integration" is not.
    return lower == "skyui" or (
        lower.startswith("skyui ") and not lower.startswith("skyui -"))


def _active_plugin_names(ctx):
    path = Path(ctx.profile_dir) / "plugins.txt"
    try:
        return [line[1:].strip() for line in
                path.read_text(encoding="utf-8-sig").splitlines()
                if line.startswith("*") and line[1:].strip()]
    except OSError:
        return []


def _active_plugin_masters(ctx, culprit, match):
    """Fail closed if another ACTIVE plugin masters the culprit's plugin."""
    from modops_plugincheck import profile_winners
    from modops_conflicts import read_tes4
    own = {str(name).casefold() for name in match.get("plugins", [])}
    folder = Path(ctx.mo2) / "mods" / culprit
    if folder.is_dir():
        own.update(file.name.casefold() for file in folder.glob("*")
                   if file.suffix.casefold() in (".esp", ".esm", ".esl"))
    if not own:
        return False, "NO_PLUGIN_MASTERS"
    active, visible = profile_winners(ctx)
    for plugin in active:
        if plugin.casefold() in own:
            continue
        item = visible.get(plugin.casefold())
        if item is None:
            return True, "DEPENDENCY_UNVERIFIED"
        try:
            path = Path(item["path"])
            with path.open("rb") as stream:
                header = read_tes4(stream, path.stat().st_size)
        except (OSError, ValueError):
            return True, "DEPENDENCY_UNVERIFIED"
        if any(master.casefold() in own for master in header.get("masters", ())):
            return True, "MASTER_OF_ACTIVE_PLUGIN"
    return False, "NO_ACTIVE_PLUGIN_DEPENDENT"


def catalogue_for_quarantine(ctx):
    """Read actual dependency metadata; missing catalogue is not an empty catalogue."""
    import modops
    try:
        return modops.read_catalogue(ctx)
    except FileNotFoundError:
        # There is no proof that an apparently safe mod is not required.
        return None


def can_quarantine(ctx, culprit, entries):
    """Only a unique, non-framework, no-enabled-dependent provider is safe."""
    if not culprit or culprit == "unknown":
        return False, "NO_EVIDENCE"
    if (Path(ctx.mo2) / "mods" / culprit / ".modops-autogen.json").is_file():
        # Generated outputs hold no hand-picked state; their dependents regenerate.
        return True, "AUTOGEN_OUTPUT"
    if protected_framework(culprit):
        return False, "PROTECTED_FRAMEWORK"
    if entries is None:
        return False, "CATALOGUE_REQUIRES_UNVERIFIED"
    entries = list(entries)
    match = next((row for row in entries
                  if row.get("name", "").casefold() == culprit.casefold()), None)
    if match is None:
        return False, "NOT_A_CATALOGUE_MOD"
    if match.get("framework") is True:
        return False, "PROTECTED_FRAMEWORK"
    if any(culprit.casefold() in {str(x).casefold() for x in e.get("requires", [])}
           for e in entries if e is not match and e.get("enabled", True)):
        return False, "REQUIRED_BY_ENABLED_MOD"
    depends, detail = _active_plugin_masters(ctx, culprit, match)
    if depends:
        return False, detail
    return True, "EVIDENCE_SINGLE_MOD"

def played_save_evidence(ctx):
    """Protect a profile after its first played .ess, not just after a QA backup.

    The immutable minimal-profile ownership marker is the install anchor. If
    it is unavailable, any .ess conservatively counts as a played save.
    """
    profile = Path(ctx.profile_dir)
    marker = profile / ".modops-minimal-profile.json"
    try:
        installed = marker.stat().st_mtime
    except OSError:
        installed = None
    saves = profile / "saves"
    try:
        newer = sorted((p for p in saves.rglob("*")
                        if p.is_file() and p.suffix.casefold() == ".ess"
                        and (installed is None or p.stat().st_mtime > installed)),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        newer = []
    return {"played_save": bool(newer), "latest_save": str(newer[0]) if newer else None,
            "install_marker": str(marker) if installed is not None else None,
            "install_epoch": installed}


def restore_command(snapshot):
    return (f'python -B "{Path(__file__).with_name("modops.py")}" restore '
            f'--snapshot "{snapshot}"') if snapshot else None


def play_crash_advice(ctx, culprit, *, snapshot=None, triage=None):
    """Report probable culprit and non-mutating repair path for PLAY/BOOT_ONLY."""
    report = {"schema": "modops.play-crash-repair.v1", "status": "REPORT_ONLY",
              "probable_mod": culprit if culprit and culprit != "unknown" else "unknown",
              "auto_disabled": [], "save_protection": played_save_evidence(ctx),
              "snapshot": str(snapshot) if snapshot else None,
              "restore_command": restore_command(snapshot),
              "triage": triage,
              "advice": "Review crash evidence and restore the snapshot before manually changing "
                        "plugins; do not remove a master from a played save."}
    import modops
    modops.write_json(Path(ctx.profile_dir) / "modops-play-crash-repair.json", report)
    print(f"[play] crash probable mod: {report['probable_mod']}; NO plugin auto-disabled; "
          f"restore: {report['restore_command'] or 'no snapshot available'}")
    return report


def quarantine(ctx, culprit, entries):
    import modops_stability as st
    mode = (getattr(ctx, "_go_report", None) or {}).get(
        "mode", getattr(ctx, "_launch_mode", "VERIFY"))
    if mode != "VERIFY":
        return play_crash_advice(ctx, culprit,
                                 snapshot=getattr(ctx, "_go_rollback_snapshot", None))
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay:
        return {"status": "REFUSED", "reason": reason, "mod": culprit}
    enabled = st._enabled_mod_names(ctx.profile_dir)
    if culprit not in enabled:
        return {"status": "ALREADY_DISABLED", "mod": culprit}
    import modops
    snap = getattr(ctx, "_autodebug_snapshot", None)
    if snap is None:
        snap = modops.snapshot(ctx)  # before changing a played profile's active plugins
    st._quarantine(ctx, [culprit])
    st._set_mods(ctx, [x for x in enabled if x != culprit])
    st._sync_active_plugins_after_isolation(ctx)
    import modops
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)  # last-resort safety net only
    after = {p.casefold() for p in _active_plugin_names(ctx)}
    dropped = [p for p in before if p.casefold() not in after]
    if dropped:
        print("[triage] active plugins removed by master safety net: " +
              ", ".join(dropped))
    command = restore_command(snap)
    print(f"[triage] auto-disabled {culprit}; snapshot: {snap}; restore: {command}")
    return {"status": "QUARANTINED", "mod": culprit, "reason": reason,
            "dropped_plugins": dropped, "snapshot": str(snap),
            "restore_command": command}



def retry_world_after_crash(ctx, world, entries, rerun):
    """The shared 3-quarantine cap applies across soak, dialogs and world QA."""
    import modops
    import modops_worldqa
    while world.get("status") == "CRASH" and getattr(ctx, "_autodebug_retries", 0) < 3:
        triage = world.get("triage") or {}
        culprit = triage.get("probable_mod", "unknown")
        action = quarantine(ctx, culprit, entries)
        if action["status"] != "QUARANTINED":
            print(f"[triage] retry refused: {culprit} "
                  f"({action['status']}: {action.get('reason')})")
            break
        ctx._autodebug_retries = getattr(ctx, "_autodebug_retries", 0) + 1
        print(f"[triage] retry {ctx._autodebug_retries}/3: quarantine {culprit}")
        world = rerun()
    if world.get("status") == "CRASH":
        raise modops.ModopsError(modops_worldqa.crash_message(world))
    return world
