"""Offline Windows crash triage from minidumps, event logs, SKSE/Papyrus evidence."""
from contextlib import suppress
import bisect, collections, datetime as dt, json, mmap, os, re, struct, subprocess
from pathlib import Path
from modops_shared import _err, active_plugins_list, read_json_or, write_json
from modops_tool_engine import NO_WINDOW
SYSTEM_DLLS = {"skyrimse.exe", "enginefixes.dll", "gameoverlayrenderer64.dll", "gameoverlayrenderer.dll", "steamclient64.dll", "steamclient.dll", "ucrtbase.dll", "kernel32.dll", "kernelbase.dll", "ntdll.dll", "user32.dll", "win32u.dll", "msvcp140.dll", "vcruntime140.dll"}
MAX_DUMP_BYTES, PROTECTED_PREFIXES = 1 << 33, ("SKSE64", "Address Library for SKSE Plugins", "SSE Engine Fixes")
class DumpError(ValueError): pass
def read_minidump(path, *, max_hits=40):
    with Path(path).open("rb") as f:
        if os.fstat(f.fileno()).st_size == 0: raise DumpError("invalid minidump header")
        blob = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    try: return _parse_minidump(blob, max_hits=max_hits)
    finally: blob.close()
def _parse_minidump(blob, *, max_hits=40):
    if not 32 <= len(blob) <= MAX_DUMP_BYTES or blob[:4] != b"MDMP": raise DumpError("invalid minidump header")
    _, _, count, directory = struct.unpack_from("<4I", blob)
    if count > 1000 or directory + 12 * count > len(blob): raise DumpError("invalid minidump directory")
    streams = {}
    for i in range(count):
        tag, length, offset = struct.unpack_from("<III", blob, directory + 12 * i)
        if offset + length > len(blob): raise DumpError("minidump stream out of bounds")
        streams[tag] = (offset, length)
    if 4 not in streams or 6 not in streams: raise DumpError("minidump lacks module or exception stream")
    def load_string(offset):
        if offset + 4 > len(blob): raise DumpError("invalid module name offset")
        cnt = struct.unpack_from("<I", blob, offset)[0]
        if cnt > 1 << 16 or offset + 4 + cnt > len(blob) or cnt % 2: raise DumpError("invalid UTF-16 module name")
        return blob[offset + 4:offset + 4 + cnt].decode("utf-16le", "replace")
    mod_pos, mod_len = streams[4]
    if mod_len < 4: raise DumpError("truncated module list")
    n = struct.unpack_from("<I", blob, mod_pos)[0]
    if n > 10000 or 4 + n * 108 > mod_len: raise DumpError("invalid module count")
    modules = sorted((b, sz, load_string(sp).replace("/", "\\").split("\\")[-1], ts) for b, sz, _, ts, sp in (struct.unpack_from("<QIIII", blob, mod_pos + 4 + i * 108) for i in range(n)))
    bases = [m[0] for m in modules]
    def where(addr):
        i = bisect.bisect_right(bases, addr) - 1
        return f"{modules[i][2]}+0x{addr - modules[i][0]:X}" if i >= 0 and addr < modules[i][0] + modules[i][1] else None
    ex_pos, ex_size = streams[6]
    if ex_size < 168: raise DumpError("truncated exception stream")
    tid, _, code, _, _, address, count_params = struct.unpack_from("<IIIIQQI", blob, ex_pos)
    if count_params > 15: raise DumpError("too many exception parameters")
    params = list(struct.unpack_from("<15Q", blob, ex_pos + 40))[:count_params]
    ctx_size, ctx_pos = struct.unpack_from("<II", blob, ex_pos + 160)
    if ctx_pos + ctx_size > len(blob) or ctx_size < 0x100: raise DumpError("faulting thread context missing")
    rsp, rip = struct.unpack_from("<Q", blob, ctx_pos + 0x98)[0], struct.unpack_from("<Q", blob, ctx_pos + 0xF8)[0]
    memory = []
    if 9 in streams:
        pos, length = streams[9]
        if length < 16: raise DumpError("truncated Memory64List")
        ranges, ptr = struct.unpack_from("<QQ", blob, pos)
        if ranges > 100000 or 16 + 16 * ranges > length: raise DumpError("bad memory64 range count")
        for i in range(ranges):
            start, amt = struct.unpack_from("<QQ", blob, pos + 16 + 16 * i)
            if ptr + amt > len(blob): raise DumpError("memory64 bytes out of file")
            memory.append((start, amt, ptr))
            ptr += amt
    elif 5 in streams:
        pos, length = streams[5]
        if length < 4: raise DumpError("truncated memory list")
        ranges = struct.unpack_from("<I", blob, pos)[0]
        if ranges > 100000 or 4 + 16 * ranges > length: raise DumpError("invalid memory count")
        for i in range(ranges):
            start, amt, ptr = struct.unpack_from("<QII", blob, pos + 4 + i * 16)
            if ptr + amt > len(blob): raise DumpError("memory range outside dump")
            memory.append((start, amt, ptr))
    memory.sort()
    starts, hits, counts, seen = [m[0] for m in memory], [], collections.Counter(), set()
    for step in range(6000):
        slot = rsp + step * 8
        idx = bisect.bisect_right(starts, slot) - 1
        if idx < 0 or slot + 8 > memory[idx][0] + memory[idx][1]: break
        val = struct.unpack_from("<Q", blob, memory[idx][2] + slot - memory[idx][0])[0]
        if (mapped := where(val)) is None: continue
        counts[mapped.split("+", 1)[0]] += 1
        if mapped not in seen and len(hits) < max_hits:
            hits.append(mapped)
            seen.add(mapped)
    return {"schema": "modops.minidump.v1", "exception_code": f"0x{code:08X}", "fail_fast_parameter": params[0] if code == 0xC0000409 and params else None, "faulting_module": where(address), "rip": where(rip), "thread_id": tid, "stack_hits": hits, "module_counts": dict(counts)}
def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else Path(os.environ.get("LOCALAPPDATA", "")) / "CrashDumps"
    try: files = [p for p in root.glob("SkyrimSE.exe.*.dmp") if p.is_file() and p.stat().st_mtime >= after]
    except OSError: return None
    return max(files, key=lambda p: p.stat().st_mtime) if files else None
def event_evidence(after, *, runner=subprocess.run):
    if os.name != "nt": return None
    stamp = dt.datetime.fromtimestamp(after).strftime("%Y-%m-%dT%H:%M:%S")
    ps = (f"$t=[datetime]::Parse('{stamp}'); Get-WinEvent -FilterHashtable @{{LogName='Application';StartTime=$t;" "ProviderName=@('Application Error','Windows Error Reporting')} -ErrorAction SilentlyContinue | " "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | Select-Object -First 1 TimeCreated,Id,ProviderName,Message | ConvertTo-Json -Compress -Depth 3")
    with suppress(OSError, TypeError, ValueError, subprocess.SubprocessError):
        out = runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        if out.returncode == 0 and out.stdout.strip(): return json.loads(out.stdout)
    return None
def _safe_lines(path, n):
    try: return [repr(line) for line in Path(path).read_bytes().splitlines()[-n:]]
    except OSError: return []
def _skse_logs(ctx, since):
    try: files = [p for p in (Path(ctx.ini) / "SKSE").glob("*.log") if p.is_file() and p.stat().st_mtime >= since]
    except OSError: return []
    return [{"file": p.name, "last_line": (t[-1] if (t := _safe_lines(p, 1)) else None)} for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)[:5]]
def _providers(ctx):
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(Path(ctx.profile_dir)):
        folder = Path(ctx.mo2) / "mods" / mod / "SKSE" / "Plugins"
        if folder.is_dir():
            for path in folder.glob("*.dll"): lookup[path.name.casefold()] = mod
    return lookup
def vmad_script_names(p):  # scripts a VMAD attaches (quest scripts missing from Papyrus); stops where the layout diverges, as quest fragments follow
    from modops_translate import _VMAD_ARRAY as arr, _VMAD_FIXED as fix
    names, pos = [], 0
    def num(f, n=None):
        nonlocal pos
        if (pos := pos + (k := struct.calcsize(f) if n is None else n)) > len(p): raise ValueError("truncated VMAD")
        return p[pos - k:pos] if n is not None else struct.unpack_from(f, p, pos - k)[0]
    with suppress(ValueError, struct.error):
        ver, _fmt, count = num("<h"), num("<h"), num("<H")
        for _ in range(count if ver >= 4 else 0):  # VMAD v4+ (every SE plugin) adds a status byte after each name
            names.append(num("", num("<H")).decode("latin-1"))
            for _ in range(num("<xH")):
                num("", num("<H"))
                if (kind := num("<Bx")) in (2, 12): [num("", num("<H")) for _ in range(num("<I") if kind == 12 else 1)]
                elif kind in fix or kind in arr: num("", fix[kind] if kind in fix else arr[kind] * num("<I"))
                else: return names
    return names
_NORM_STEM = re.compile(r"[^a-z0-9]+")
_ABSORBED_DLL = re.compile(r"([A-Za-z0-9_.-]+\.dll)\s+is\s+already\s+part\s+of", re.I)
_SKYLINE_BUSY = re.compile(r"main thread busy in:\s*([^\s,;]+\.dll)", re.I)
_CS_INCOMPAT = re.compile(r"Incompatible DLL\s+(?:[^\r\n/\\]*[/\\])*([A-Za-z0-9_.-]+\.dll)\s+detected", re.I)
_CL_STACK_HEAD = re.compile(r"^[A-Z ]*CALL STACK\b.*:\s*$", re.I)
_CL_PROB_FRAME = re.compile(r"^\s*\[\s*\d+\s*\]\[P\]\s+(?:0x[0-9A-Fa-f]+\s+)?([A-Za-z0-9_.-]+\.dll)\+", re.I)
def _cs_incompat_dlls(ctx, since):
    if not getattr(ctx, "ini", None): return []
    path = Path(ctx.ini) / "SKSE" / "CommunityShaders.log"
    with suppress(OSError):
        if path.is_file() and path.stat().st_mtime >= since:
            return list(dict.fromkeys(d.casefold() for d in _CS_INCOMPAT.findall(path.read_text(encoding="utf-8", errors="replace"))))
    return []
def _crashlog_probable_dlls(ctx, since):
    if not getattr(ctx, "ini", None): return []
    with suppress(OSError):
        logs = [p for p in (Path(ctx.ini) / "SKSE").glob("crash-*.log") if p.is_file() and p.stat().st_mtime >= since]
        if not logs: return []
        text = max(logs, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8", errors="replace")
        in_stack, out = False, []
        for line in text.splitlines():
            if _CL_STACK_HEAD.match(line): in_stack = "RECONSTRUCTED" not in line.upper()
            elif line and not line[0].isspace() and line.rstrip().endswith(":"): in_stack = False
            elif in_stack and (m := _CL_PROB_FRAME.match(line)): out.append(m.group(1).casefold())
        return list(dict.fromkeys(out))
    return []
def _match_provider(token, providers, by_stem, by_mod):
    low = str(token or "").strip().casefold()
    if not low: return None
    dll = low if low.endswith(".dll") else low + ".dll"
    if dll in providers and dll not in SYSTEM_DLLS: return providers[dll]
    stem = _NORM_STEM.sub("", dll[:-4])
    if len(stem) >= 4:
        if stem in by_stem: return by_stem[stem]
        if stem in by_mod: return by_mod[stem]
    return None
def _skyline_busy_dll(ctx, since):
    if not getattr(ctx, "ini", None): return None
    path = Path(ctx.ini) / "SKSE" / "SkyLine.log"
    with suppress(OSError):
        if path.is_file() and path.stat().st_mtime >= since:
            hits = _SKYLINE_BUSY.findall(path.read_text(encoding="utf-8", errors="replace"))
            if hits: return hits[-1].casefold()
    return None
def select_evidence_culprit(ctx, triage, *, gate_report=None, crash_mapping=None, dialog_dlls=(), dialog_text=""):
    reasons, providers = [], _providers(ctx)
    by_stem = {_NORM_STEM.sub("", k[:-4]): m for k, m in providers.items() if k not in SYSTEM_DLLS}
    by_mod = {_NORM_STEM.sub("", m.casefold()): m for m in providers.values()}
    triage["ignored_modules"] = [m for m in triage.get("stack_hits", []) if (d := m.split("+", 1)[0].casefold()) in SYSTEM_DLLS or d.startswith(("api-ms-", "ext-ms-"))]
    fault = (triage.get("faulting_module") or "").split("+", 1)[0].casefold()
    if fault in providers and fault not in SYSTEM_DLLS: reasons.append(("SKSE_DLL_FAULT", providers[fault]))
    gate = gate_report or {}
    deact, active = {str(n).casefold() for n in gate.get("disabled", [])}, {n.casefold() for n in _active_plugin_names(ctx)}
    for row in gate.get("scanned", []):
        plug = str(row.get("plugin", "")).casefold()
        if row.get("status") == "MALFORMED" and row.get("provider") and plug in active and plug not in deact: reasons.append(("MALFORMED_PLUGIN", row["provider"]))
    mapping = (crash_mapping or {}).get("mapping") or crash_mapping or {}
    if mapping.get("probable_mod") and mapping.get("stack_source") == "P": reasons.append(("CRASHLOGGER_PROBABLE", mapping["probable_mod"]))
    else:
        for dll in _crashlog_probable_dlls(ctx, float(triage.get("after") or 0)):
            if (mod := _match_provider(dll, providers, by_stem, by_mod)):
                reasons.append(("CRASHLOGGER_PROBABLE", mod))
                break
    if not reasons:
        for dll in _cs_incompat_dlls(ctx, float(triage.get("after") or 0)):
            if (mod := _match_provider(dll, providers, by_stem, by_mod)) and ("CS_INCOMPATIBLE_DLL", mod) not in reasons:
                reasons.append(("CS_INCOMPATIBLE_DLL", mod))
    dtext = str(dialog_text or triage.get("dialog_text") or "")
    absorbed = [m for tok in _ABSORBED_DLL.findall(dtext) if (m := _match_provider(tok, providers, by_stem, by_mod))]
    for mod in dict.fromkeys(absorbed):
        if ("DLL_DIALOG_MODULE", mod) not in reasons: reasons.append(("DLL_DIALOG_MODULE", mod))
    if not absorbed:
        for d in (*dict.fromkeys(dialog_dlls or ()), *re.findall(r"[A-Za-z0-9_.-]+\.dll", dtext, re.I)):
            if (mod := _match_provider(d, providers, by_stem, by_mod)) and ("DLL_DIALOG_MODULE", mod) not in reasons:
                reasons.append(("DLL_DIALOG_MODULE", mod))
    if not reasons and (busy := _skyline_busy_dll(ctx, float(triage.get("after") or 0))) and (mod := _match_provider(busy, providers, by_stem, by_mod)):
        reasons.append(("SKYLINE_MAIN_THREAD_BUSY", mod))
    names = {n for _, n in reasons}
    triage["probable_mod"] = next(iter(names)) if len(names) == 1 else "unknown"
    triage["probable_reasons"] = [{"type": t, "mod": m} for t, m in reasons]
    if triage["probable_mod"] == "unknown" and fault in ("xaudio2_7.dll", "xaudio2_9.dll", "ucrtbase.dll") and (triage.get("audio_sample_rate_hz") or 0) > 48000:
        triage["audio_hint"] = "Audio sample rate >48 kHz may crash XAudio2 at startup; set Windows default format to 48 kHz."
    if len(names) > 1:  # below the threshold the culprit stays unknown
        state = {k: triage.get(k) for k in ("faulting_module", "rip")} | {"reasons": json.dumps(triage["probable_reasons"]), "papyrus": " | ".join(map(str, (triage.get("papyrus_tail") or [])[:2]))}
        got = __import__("modops_systemone").ask("crash_culprit", state, choices=[*sorted(names)[:8], "Ambiguous or core engine fault"])
        if got and got["choice"] in names: triage["probable_mod"], triage["decision_arbitrated"] = got["choice"], {"mod": got["choice"], "confidence": got["confidence"], "by": got["by"]}
    return triage["probable_mod"]
def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run, gate_report=None, crash_mapping=None, event_reader=None, dump_finder=None, dump_reader=None, papyrus_reader=None, skse_reader=None, dialog_dlls=(), dialog_text=""):
    out = {"schema": "modops.triage.v1", "after": launched_at, "dump": None, "event": None, "papyrus_tail": [], "skse_logs": [], "probable_mod": "unknown", "stack_hits": [], "ignored_modules": []}
    if dialog_text: out["dialog_text"] = str(dialog_text)
    if (dump := (dump_finder or newest_dump)(launched_at, root=dump_root)):
        try: out.update((dump_reader or read_minidump)(dump), dump=str(dump))
        except (ValueError, OSError, struct.error, MemoryError) as exc: out["dump_error"] = _err(exc)
    out["event"] = (event_reader or event_evidence)(launched_at, runner=runner)
    out["papyrus_tail"] = (papyrus_reader or _safe_lines)(Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log", 5)
    out["skse_logs"] = (skse_reader or _skse_logs)(ctx, launched_at)
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping, dialog_dlls=dialog_dlls, dialog_text=dialog_text)
    print(f"[triage] dump: {out.get('exception_code', 'unavailable')} fault {out.get('faulting_module') or 'unknown'}")
    print(f"[triage] stack modules: {len(out['stack_hits'])}; Application event: {'found' if out['event'] else 'unavailable'}")
    print(f"[triage] probable mod: {out['probable_mod']}; SKSE logs: {len(out['skse_logs'])}; Papyrus lines: {len(out['papyrus_tail'])}")
    return out
def protected_framework(name):
    low = name.casefold()
    return any(low.startswith(p.casefold()) for p in PROTECTED_PREFIXES) or low == "skyui" or (low.startswith("skyui ") and not low.startswith("skyui -"))
def _active_plugin_names(ctx): return active_plugins_list(ctx.profile_dir)
def _regenerable_overlay(plugin, item):
    if str(plugin).casefold().startswith("modops - "): return True
    if isinstance(item, dict):
        if str(item.get("provider") or "").casefold().startswith("modops - "): return True
        if (p := item.get("path")) and Path(p).parent.name.casefold().startswith("modops - "): return True
    return False
def _active_plugin_masters(ctx, rows):
    from modops_conflicts import read_tes4
    from modops_plugincheck import profile_winners
    own = {str(n).casefold() for e in rows for n in e.get("plugins") or ()}
    for folder in (Path(ctx.mo2) / "mods" / e["name"] for e in rows):
        if folder.is_dir(): own.update(f.name.casefold() for f in folder.glob("*") if f.suffix.casefold() in (".esp", ".esm", ".esl"))
    if not own: return False, "NO_PLUGIN_MASTERS"
    active, visible = profile_winners(ctx)
    for plugin in active:
        if plugin.casefold() in own: continue
        item = visible.get(plugin.casefold())
        if _regenerable_overlay(plugin, item): continue
        if item is None: return True, "DEPENDENCY_UNVERIFIED"
        try:
            with (path := Path(item["path"])).open("rb") as s: hdr = read_tes4(s, path.stat().st_size)
        except (OSError, ValueError): return True, "DEPENDENCY_UNVERIFIED"
        if any(m.casefold() in own for m in hdr.get("masters", ())): return True, "MASTER_OF_ACTIVE_PLUGIN"
    return False, "NO_ACTIVE_PLUGIN_DEPENDENT"
def catalogue_for_quarantine(ctx):
    import modops
    try: return modops.read_catalogue(ctx)
    except FileNotFoundError: return None
def add_ons(culprit, entries):
    """The enabled mods made for this one, and those made for them: useless without it, so they go with it. None: more than five, or one that must stay."""
    names, found = {culprit.casefold()}, []
    while more := [e for e in entries if e.get("enabled", True) and str(e.get("name", "")).casefold() not in names and names & {str(x).casefold() for k in ("requires", "patch_for") for x in e.get(k) or ()}]:
        found, names = found + more, names | {e["name"].casefold() for e in more}
        if len(found) > 5 or any(protected_framework(e["name"]) or e.get("framework") is True or e.get("kind") == "generated" for e in more): return None
    return found
def can_quarantine(ctx, culprit, entries):
    if not culprit or culprit == "unknown": return False, "NO_EVIDENCE"
    if (Path(ctx.mo2) / "mods" / culprit / ".modops-autogen.json").is_file(): return True, "AUTOGEN_OUTPUT"
    if protected_framework(culprit) or culprit.startswith("ModOps - "): return False, "PROTECTED_FRAMEWORK"
    raw_cat = (read_json_or(cat, {}) or {}) if (cat := getattr(ctx, "catalogue", None)) else {}
    if culprit.casefold() in {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in (raw_cat.get("stability_baseline") or ()) if x}: return False, "PROTECTED_FRAMEWORK"
    if entries is None: return False, "CATALOGUE_REQUIRES_UNVERIFIED"
    entries = list(entries)
    match = next((r for r in entries if r.get("name", "").casefold() == culprit.casefold()), None)
    if match is None: return False, "NOT_A_CATALOGUE_MOD"
    if match.get("framework") is True: return False, "PROTECTED_FRAMEWORK"
    if (extra := add_ons(culprit, entries)) is None: return False, "REQUIRED_BY_ENABLED_MOD"
    depends, detail = _active_plugin_masters(ctx, [match, *extra])
    return (False, detail) if depends else (True, "EVIDENCE_SINGLE_MOD")
def restore_command(snapshot): return f'python -B "{Path(__file__).with_name("modops.py")}" restore --snapshot "{snapshot}"' if snapshot else None
def quarantine(ctx, culprit, entries):
    import modops, modops_stability as st
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay: return {"status": "REFUSED", "reason": reason, "mod": culprit}
    enabled = st._enabled_mod_names(ctx.profile_dir)
    if culprit.casefold() not in {n.casefold() for n in enabled}: return {"status": "ALREADY_DISABLED", "mod": culprit}
    off = [culprit, *(e["name"] for e in add_ons(culprit, entries or ()) or ())]
    snap = getattr(ctx, "_autodebug_snapshot", None) or modops.snapshot(ctx)
    st._quarantine(ctx, off)
    st._set_mods(ctx, [x for x in enabled if x.casefold() not in {n.casefold() for n in off}])
    st._sync_active_plugins_after_isolation(ctx)
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)
    after = {p.casefold() for p in _active_plugin_names(ctx)}
    dropped = [p for p in before if p.casefold() not in after]
    if dropped: print("[triage] active plugins removed by master safety net: " + ", ".join(dropped))
    cmd = restore_command(snap)
    print(f"[triage] auto-disabled {', '.join(off)}; snapshot: {snap}; restore: {cmd}")
    return {"status": "QUARANTINED", "mod": culprit, "mods": off, "reason": reason, "dropped_plugins": dropped, "snapshot": str(snap), "restore_command": cmd}
def auto_quarantine_crash_dll(ctx, dx, entries=()):
    """Second fresh crash in one add-on's SKSE DLL: quarantine it (no baseline, ModOps, generator or depended-on mod); the next profile write keeps it off."""
    if not isinstance(dx, dict) or dx.get("stale") or getattr(ctx, "dry", False): return None
    import modops
    from modops_autogen import quarantine_digest, update_quarantine_file
    dlls = {d for n in (dx.get("faulting"), dx.get("module"), *(dx.get("stack_dlls") or ())) if (d := str(n or "").split("+", 1)[0].replace("/", "\\").rsplit("\\", 1)[-1].strip().casefold()).endswith(".dll") and d not in SYSTEM_DLLS}
    if len(mods := {prov[d] for prov in (_providers(ctx),) for d in dlls if d in prov}) != 1: return None
    culprit, rows, profile = next(iter(mods)), [e for e in entries or () if isinstance(e, dict)], Path(ctx.profile_dir)
    base = {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in modops.load_json(ctx.catalogue).get("stability_baseline", [])}
    own = next((e for e in rows if str(e.get("name", "")).casefold() == (low := culprit.casefold())), {})
    if low in base or culprit.startswith("ModOps - ") or protected_framework(culprit) or own.get("kind") in ("generated", "translation") or (Path(ctx.mo2) / "mods" / culprit / ".modops-autogen.json").is_file() or not can_quarantine(ctx, culprit, rows)[0]: return None
    if (extra := add_ons(culprit, rows)) is None: return None
    digest = quarantine_digest(Path(ctx.mo2) / "mods" / culprit)
    strikes = data if isinstance(data := read_json_or(strikes_path := profile / "modops-crash-strikes.json", {}), dict) else {}
    skey = f"{culprit}:{digest}"
    write_json(strikes_path, {**strikes, skey: (count := int(strikes.get(skey) or 0) + 1)})
    if count < 2: return None
    update_quarantine_file(profile / "modops-quarantine.json", lambda held: held.update({culprit: digest}, **{e["name"]: quarantine_digest(Path(ctx.mo2) / "mods" / e["name"]) for e in extra}))
    print(f"[crash-self-heal] auto-quarantined repeated crash DLL mod: {culprit}")
    return culprit
SECTION_RE, REGISTER_LABEL = re.compile(r"^([A-Z][A-Z ]+):\s*$"), re.compile(r"R[A-Z]{2}|R\d{1,2}[DWB]?|[ER]?FLAGS|XMM\d{1,2}|[CDEFGS]S")
def section_header(line):
    """CrashLogger section name at column 0, or None; register labels such as RAX: never open a section."""
    return m.group(1) if (m := SECTION_RE.match(line)) and not REGISTER_LABEL.fullmatch(m.group(1)) else None
