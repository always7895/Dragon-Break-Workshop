from contextlib import suppress
import bisect, collections, datetime as dt, json, mmap, os, re, struct, subprocess
from pathlib import Path
from modops_shared import (
    _E_OV, _err, active_plugins_list, ap, cf, cf_start, cfeq, cfin, cfk, cfnin, cfo, env, extcf, fmtime, fsz, ga,
    gaf, gcf, geq, gin, gis, gl, glist, gnum, gs, gseq, gstr, gt, gt1, is_dict, isd, isf, jc, leq, lge, lgt, llt,
    lne, load_consts, mk, mp, ncf, ndict, nfm, nsw, nv, nx, og, rbytes, read_json_dict, read_json_or, rtext, scf,
    sub2, text_of, uniq, veq, vin, vl, write_json,
)
from struct import error as _serr
from struct import unpack_from as _upf
load_consts(globals(), "autodebug_rx")
from modops_tool_engine import NO_WINDOW
SYSTEM_DLLS = {"skyrimse.exe", "enginefixes.dll", "gameoverlayrenderer64.dll", "gameoverlayrenderer.dll", "steamclient64.dll", "steamclient.dll", "ucrtbase.dll", "kernel32.dll", "kernelbase.dll", "ntdll.dll", "user32.dll", "win32u.dll", "msvcp140.dll", "vcruntime140.dll"}
MAX_DUMP_BYTES = 1 << 33
PROTECTED_PREFIXES = _QT3
class DumpError(ValueError): pass
def read_minidump(path, *, max_hits=40):
    with Path(path).open("rb") as f:
        if os.fstat(f.fileno()).st_size == 0: raise DumpError("invalid minidump header")
        blob = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    try: return _parse_minidump(blob, max_hits=max_hits)
    finally: blob.close()
def _parse_minidump(blob, *, max_hits=40):
    _c0 = len(blob)
    if not 32 <= _c0 <= MAX_DUMP_BYTES or blob[:4] != b"MDMP": raise DumpError("invalid minidump header")
    _, _, count, directory = _upf("<4I", blob)
    if count > 1000 or directory + 12 * count > _c0: raise DumpError("invalid minidump directory")
    streams = {}
    for i in range(count):
        tag, length, offset = _upf("<III", blob, directory + 12 * i)
        if offset + length > _c0: raise DumpError("minidump stream out of bounds")
        streams[tag] = (offset, length)
    if 4 not in streams or 6 not in streams: raise DumpError("minidump lacks module or exception stream")
    def load_string(offset):
        _c0 = offset + 4
        if _c0 > len(blob): raise DumpError("invalid module name offset")
        cnt = _upf("<I", blob, offset)[0]
        if cnt > 1 << 16 or _c0 + cnt > len(blob) or cnt % 2: raise DumpError("invalid UTF-16 module name")
        return blob[_c0:_c0 + cnt].decode("utf-16le", "replace")
    mod_pos, mod_len = streams[4]
    if mod_len < 4: raise DumpError("truncated module list")
    n = _upf("<I", blob, mod_pos)[0]
    if n > 10000 or 4 + n * 108 > mod_len: raise DumpError("invalid module count")
    modules = sorted((b, sz, load_string(sp).replace("/", "\\").split("\\")[-1], ts) for b, sz, _, ts, sp in (struct.unpack_from("<QIIII", blob, mod_pos + 4 + i * 108) for i in range(n)))
    bases = [m[0] for m in modules]
    def where(addr):
        i = bisect.bisect_right(bases, addr) - 1
        return '{}+0x{:X}'.format(sub2(modules, i, 2), addr - sub2(modules, i, 0)) if i >= 0 and addr < sub2(modules, i, 0) + sub2(modules, i, 1) else None
    ex_pos, ex_size = streams[6]
    if ex_size < 168: raise DumpError("truncated exception stream")
    tid, _, code, _, _, address, count_params = _upf("<IIIIQQI", blob, ex_pos)
    if count_params > 15: raise DumpError("too many exception parameters")
    params = list(_upf("<15Q", blob, ex_pos + 40))[:count_params]
    ctx_size, ctx_pos = _upf("<II", blob, ex_pos + 160)
    if ctx_pos + ctx_size > _c0 or ctx_size < 0x100: raise DumpError("faulting thread context missing")
    rsp = _upf("<Q", blob, ctx_pos + 0x98)[0]
    memory = []
    if 9 in streams:
        pos, length = streams[9]
        if length < 16: raise DumpError("truncated Memory64List")
        ranges, ptr = _upf("<QQ", blob, pos)
        if ranges > 100000 or 16 + 16 * ranges > length: raise DumpError("bad memory64 range count")
        for i in range(ranges):
            start, amt = _upf("<QQ", blob, pos + 16 + 16 * i)
            if ptr + amt > _c0: raise DumpError("memory64 bytes out of file")
            ap(memory, start, amt, ptr)
            ptr += amt
    elif 5 in streams:
        pos, length = streams[5]
        if length < 4: raise DumpError("truncated memory list")
        ranges = _upf("<I", blob, pos)[0]
        if ranges > 100000 or 4 + 16 * ranges > length: raise DumpError("invalid memory count")
        for i in range(ranges):
            start, amt, ptr = _upf("<QII", blob, pos + 4 + i * 16)
            if ptr + amt > _c0: raise DumpError("memory range outside dump")
            ap(memory, start, amt, ptr)
    memory.sort()
    starts = [m[0] for m in memory]
    hits = []
    counts = collections.Counter()
    seen = set()
    for step in range(6000):
        slot = rsp + step * 8
        idx = bisect.bisect_right(starts, slot) - 1
        if idx < 0 or slot + 8 > sub2(memory, idx, 0) + sub2(memory, idx, 1): break
        if (mapped := where(_upf("<Q", blob, sub2(memory, idx, 2) + slot - sub2(memory, idx, 0))[0])) is None: continue
        counts[mapped.split("+", 1)[0]] += 1
        if mapped not in seen and llt(hits, max_hits):
            hits.append(mapped)
            seen.add(mapped)
    return mk('schema exception_code fail_fast_parameter faulting_module rip thread_id stack_hits module_counts', "modops.minidump.v1",
            '0x{:08X}'.format(code), params[0] if code == 0xC0000409 and params else None, where(address), where(_upf("<Q", blob,
                    ctx_pos + 0xF8)[0]), tid, hits, dict(counts))
def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else Path(env("LOCALAPPDATA", ""), "CrashDumps")
    try: files = [p for p in root.glob("SkyrimSE.exe.*.dmp") if isf(p) and fmtime(p) >= after]
    except OSError: return
    return max(files, key=lambda p: fmtime(p)) if files else None
def event_evidence(after, *, runner=subprocess.run):
    if os.name != "nt": return
    ps = (
        f"$t=[datetime]::Parse('{dt.datetime.fromtimestamp(after).strftime('%Y-%m-%dT%H:%M:%S')}'); "
        "Get-WinEvent -FilterHashtable @{LogName='Application';StartTime=$t;"
        "ProviderName=@('Application Error','Windows Error Reporting')} -ErrorAction SilentlyContinue | "
        "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | "
        "Select-Object -First 1 TimeCreated,Id,ProviderName,Message | ConvertTo-Json -Compress -Depth 3"
    )
    with suppress(OSError, TypeError, ValueError, subprocess.SubprocessError):
        out = runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        if out.returncode == 0 and out.stdout.strip(): return json.loads(out.stdout)
    return
def _safe_lines(path, n):
    try: return [repr(line) for line in rbytes(path).splitlines()[-n:]]
    except OSError: return []
def _skse_logs(ctx, since):
    try: files = [p for p in (Path(ctx.ini, "SKSE")).glob("*.log") if isf(p) and fmtime(p) >= since]
    except OSError: return []
    return [{"file": p.name, "last_line": (t[-1] if (t := _safe_lines(p, 1)) else None)} for p in sorted(files, key=lambda x: fmtime(x), reverse=True)[:5]]
def _providers(ctx):
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(Path(ctx.profile_dir)):
        folder = mp(ctx, mod, 'SKSE/Plugins')
        if isd(folder):
            for path in folder.glob("*.dll"): lookup[ncf(path)] = mod
    return lookup
def vmad_script_names(p):  # scripts a VMAD attaches (quest scripts missing from Papyrus); stops where the layout diverges, as quest fragments follow
    from modops_translate import _VMAD_ARRAY as arr, _VMAD_FIXED as fix
    names = []
    pos = 0
    def num(f, n=None):
        nonlocal pos
        if (pos := pos + (k := struct.calcsize(f) if n is None else n)) > len(p): raise ValueError("truncated VMAD")
        return p[pos - k:pos] if n is not None else _upf(f, p, pos - k)[0]
    with suppress(ValueError, _serr):
        ver = num("<h")
        _fmt = num("<h")
        count = num("<H")
        for _ in range(count if ver >= 4 else 0):  # VMAD v4+ (every SE plugin) adds a status byte after each name
            names.append(num("", num("<H")).decode("latin-1"))
            for _ in range(num("<xH")):
                num("", num("<H"))
                if (kind := num("<Bx")) in _QT100: [num("", num("<H")) for _ in range(num("<I") if kind == 12 else 1)]
                elif kind in fix or kind in arr: num("", fix[kind] if kind in fix else arr[kind] * num("<I"))
                else: return names
    return names
def _cs_incompat_dlls(ctx, since):
    if not ga(ctx, "ini"): return []
    path = Path(ctx.ini, 'SKSE/CommunityShaders.log')
    with suppress(OSError):
        if isf(path) and fmtime(path) >= since:
            return uniq((d.casefold() for d in _CS_INCOMPAT.findall(rtext(path))))
    return []
def _crashlog_probable_dlls(ctx, since):
    if not ga(ctx, "ini"): return []
    with suppress(OSError):
        if not (logs := [p for p in (Path(ctx.ini, "SKSE")).glob("crash-*.log") if isf(p) and fmtime(p) >= since]): return []
        text = rtext(max(logs, key=lambda p: fmtime(p)))
        in_stack = False
        out = []
        for line in text.splitlines():
            if _CL_STACK_HEAD.match(line): in_stack = "RECONSTRUCTED" not in line.upper()
            elif line and not line[0].isspace() and line.rstrip().endswith(":"): in_stack = False
            elif in_stack and (m := _CL_PROB_FRAME.match(line)): out.append(m[1].casefold())
        return uniq(out)
    return []
def _match_provider(token, providers, by_stem, by_mod):
    if not (low := scf(text_of(token))): return
    dll = low if low.endswith(".dll") else low + ".dll"
    if dll in providers and dll not in SYSTEM_DLLS: return providers[dll]
    stem = _NORM_STEM.sub("", dll[:-4])
    if lge(stem, 4):
        if stem in by_stem: return by_stem[stem]
        if stem in by_mod: return by_mod[stem]
    return
def _skyline_busy_dll(ctx, since):
    if not ga(ctx, "ini"): return
    path = Path(ctx.ini, 'SKSE/SkyLine.log')
    with suppress(OSError):
        if isf(path) and fmtime(path) >= since:
            if (hits := _SKYLINE_BUSY.findall(rtext(path))): return hits[-1].casefold()
    return
def _provider_index(ctx):
    provs = _providers(ctx)
    return provs, {_NORM_STEM.sub("", k[:-4]): m for k, m in provs.items() if k not in SYSTEM_DLLS}, {_NORM_STEM.sub("", m.casefold()): m for m in provs.values()}
def match_dll_mods(ctx, tokens):
    if not (toks := tuple(tokens)): return []
    provs, by_stem, by_mod = _provider_index(ctx)
    return [m for t in toks if (m := _match_provider(t, provs, by_stem, by_mod))]
def select_evidence_culprit(ctx, triage, *, gate_report=None, crash_mapping=None, dialog_dlls=(), dialog_text=""):
    reasons, (providers, by_stem, by_mod) = [], _provider_index(ctx)
    triage["ignored_modules"] = [m for m in gl(triage, "stack_hits") if (d := m.split("+", 1)[0].casefold()) in SYSTEM_DLLS or d.startswith(_QT2)]
    fault = (gstr(triage, "faulting_module")).split("+", 1)[0].casefold()
    if fault in providers and fault not in SYSTEM_DLLS: ap(reasons, "SKSE_DLL_FAULT", providers[fault])
    gate = gate_report or {}
    deact = {cf(n) for n in gl(gate, "disabled")}
    active = {n.casefold() for n in _active_plugin_names(ctx)}
    for row in gl(gate, "scanned"):
        plug = gcf(row, "plugin")
        if geq(row, "status", "MALFORMED") and row.get("provider") and plug in active and plug not in deact: ap(reasons, "MALFORMED_PLUGIN", row["provider"])
    mapping = og(crash_mapping, "mapping") or crash_mapping or {}
    if mapping.get("probable_mod") and geq(mapping, "stack_source", "P"): ap(reasons, "CRASHLOGGER_PROBABLE", mapping["probable_mod"])
    else:
        for dll in _crashlog_probable_dlls(ctx, float(gnum(triage, "after"))):
            if (mod := _match_provider(dll, providers, by_stem, by_mod)):
                ap(reasons, "CRASHLOGGER_PROBABLE", mod)
                break
    if not reasons:
        for dll in _cs_incompat_dlls(ctx, float(gnum(triage, "after"))):
            if (mod := _match_provider(dll, providers, by_stem, by_mod)) and ("CS_INCOMPATIBLE_DLL", mod) not in reasons:
                ap(reasons, "CS_INCOMPATIBLE_DLL", mod)
    dtext = str(dialog_text or triage.get("dialog_text") or "")
    absorbed = [m for tok in _ABSORBED_DLL.findall(dtext) if (m := _match_provider(tok, providers, by_stem, by_mod))]
    for mod in dict.fromkeys(absorbed):
        if ("DLL_DIALOG_MODULE", mod) not in reasons: ap(reasons, "DLL_DIALOG_MODULE", mod)
    if not absorbed:
        for d in (*dict.fromkeys(dialog_dlls or ()), *_QR101.findall(dtext)):
            if (mod := _match_provider(d, providers, by_stem, by_mod)) and ("DLL_DIALOG_MODULE", mod) not in reasons:
                ap(reasons, "DLL_DIALOG_MODULE", mod)
    if not reasons and (busy := _skyline_busy_dll(ctx, float(gnum(triage, "after")))) and (mod := _match_provider(busy, providers, by_stem, by_mod)):
        ap(reasons, "SKYLINE_MAIN_THREAD_BUSY", mod)
    names = {n for _, n in reasons}
    triage.update({'probable_mod': next(iter(names)) if leq(names, 1) else "unknown", 'probable_reasons': [{"type": t, "mod": m} for t, m in reasons]})
    if veq(triage, "probable_mod", "unknown") and fault in _QT1 and (gnum(triage, "audio_sample_rate_hz")) > 48000:
        triage["audio_hint"] = "Audio sample rate >48 kHz may crash XAudio2 at startup; set Windows default format to 48 kHz."
    if lgt(names, 1):  # below the threshold the culprit stays unknown
        state = {k: triage.get(k) for k in _QT946} | {"reasons": json.dumps(triage["probable_reasons"]), "papyrus": " | ".join(map(str,
            (glist(triage, "papyrus_tail"))[:2]))}
        got = __import__("modops_systemone").ask("crash_culprit", state, choices=[*sorted(names)[:8], "Ambiguous or core engine fault"])
        if got and vin(got, "choice", names): triage["probable_mod"], triage["decision_arbitrated"] = got["choice"], {"mod": got["choice"],
                "confidence": got["confidence"], "by": got["by"]}
    return triage["probable_mod"]
def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run, gate_report=None, crash_mapping=None, event_reader=None, dump_finder=None, dump_reader=None, papyrus_reader=None, skse_reader=None, dialog_dlls=(), dialog_text=""):
    out = mk('schema after dump event papyrus_tail skse_logs probable_mod stack_hits ignored_modules', "modops.triage.v1", launched_at, None, None, [],
            [], "unknown", [], [])
    if dialog_text: out["dialog_text"] = str(dialog_text)
    if (dump := (dump_finder or newest_dump)(launched_at, root=dump_root)):
        try: out.update((dump_reader or read_minidump)(dump), dump=str(dump))
        except (ValueError, OSError, _serr, MemoryError) as exc: out["dump_error"] = _err(exc)
    out["event"] = (event_reader or event_evidence)(launched_at, runner=runner)
    out["papyrus_tail"] = (papyrus_reader or _safe_lines)(Path(ctx.ini, 'Logs/Script/Papyrus.0.log'), 5)
    out["skse_logs"] = (skse_reader or _skse_logs)(ctx, launched_at)
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping, dialog_dlls=dialog_dlls, dialog_text=dialog_text)
    print('[triage] dump: {} fault {}'.format(out.get('exception_code', 'unavailable'), out.get('faulting_module') or 'unknown'))
    print('[triage] stack modules: {}; Application event: {}'.format(vl(out, 'stack_hits'), 'found' if out['event'] else 'unavailable'))
    print('[triage] probable mod: {}; SKSE logs: {}; Papyrus lines: {}'.format(out['probable_mod'], vl(out, 'skse_logs'), vl(out, 'papyrus_tail')))
    return out
def protected_framework(name):
    low = name.casefold()
    return any(low.startswith(p.casefold()) for p in PROTECTED_PREFIXES) or low == "skyui" or (low.startswith("skyui ") and nsw(low, "skyui -"))
def _active_plugin_names(ctx): return active_plugins_list(ctx.profile_dir)
def _regenerable_overlay(plugin, item):
    if cf(plugin).startswith("modops - "): return True
    if is_dict(item):
        if gcf(item, "provider").startswith("modops - "): return True
        if (p := item.get("path")) and cf_start(Path(p).parent.name, "modops - "): return True
    return False
def _active_plugin_masters(ctx, rows):
    from modops_conflicts import read_tes4
    from modops_vfs_engine import profile_winners
    own = {cf(n) for e in rows for n in gseq(e, "plugins")}
    for folder in (mp(ctx, e["name"]) for e in rows):
        if isd(folder): own.update(ncf(f) for f in folder.glob("*") if extcf(f) in _QT0)
    if not own: return _QT103
    active, visible = profile_winners(ctx)
    for plugin in active:
        if cfin(plugin, own): continue
        item = visible.get(plugin.casefold())
        if _regenerable_overlay(plugin, item): continue
        if item is None: return _QT104
        try:
            with (path := Path(item["path"])).open("rb") as s: hdr = read_tes4(s, fsz(path))
        except _E_OV: return _QT104
        if any(cfin(m, own) for m in gt(hdr, "masters")): return _QT105
    return _QT106
def catalogue_for_quarantine(ctx):
    import modops
    try: return modops.read_catalogue(ctx)
    except FileNotFoundError: return
def add_ons(culprit, entries):
    names = {culprit.casefold()}
    found = []
    while more := [e for e in entries if gt1(e, "enabled") and gcf(e, "name") not in names and names & {cf(x) for k in _QT947 for x in gseq(e, k)}]:
        found, names = found + more, names | {cfk(e, "name") for e in more}
        if lgt(found, 5) or any(protected_framework(e["name"]) or gis(e, "framework") or geq(e, "kind", "generated") for e in more): return
    return found
def can_quarantine(ctx, culprit, entries):
    if not culprit or culprit == "unknown": return _QT108
    if isf(mp(ctx, culprit, ".modops-autogen.json")): return _QT109
    if protected_framework(culprit) or culprit.startswith("ModOps - "): return _QT110
    raw_cat = (read_json_dict(cat)) if (cat := ga(ctx, "catalogue")) else {}
    if cfin(culprit, {cf(x.get("name") if is_dict(x) else x) for x in (gseq(raw_cat, "stability_baseline")) if x}): return _QT110
    if entries is None: return _QT111
    entries = list(entries)
    match = nx((r for r in entries if cfeq(gs(r, "name"), culprit.casefold())))
    if match is None: return _QT112
    if gis(match, "framework"): return _QT110
    if (extra := add_ons(culprit, entries)) is None: return _QT113
    depends, detail = _active_plugin_masters(ctx, [match, *extra])
    return (False, detail) if depends else _QT114
def restore_command(snapshot): return 'python -B "{}" restore --snapshot "{}"'.format(Path(__file__).with_name("modops.py"), snapshot) if snapshot else None
def quarantine(ctx, culprit, entries):
    import modops, modops_stability as st
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay: return {"status": "REFUSED", "reason": reason, "mod": culprit}
    enabled = st._enabled_mod_names(ctx.profile_dir)
    if cfnin(culprit, {n.casefold() for n in enabled}): return {"status": "ALREADY_DISABLED", "mod": culprit}
    off = [culprit, *(e["name"] for e in add_ons(culprit, entries or ()) or ())]
    snap = ga(ctx, "_autodebug_snapshot") or modops.snapshot(ctx)
    st._quarantine(ctx, off)
    st._set_mods(ctx, [x for x in enabled if cfnin(x, {n.casefold() for n in off})])
    st._sync_active_plugins_after_isolation(ctx)
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)
    after = {p.casefold() for p in _active_plugin_names(ctx)}
    if (dropped := [p for p in before if cfnin(p, after)]): print("[triage] active plugins removed by master safety net: " + jc(dropped))
    cmd = restore_command(snap)
    print('[triage] auto-disabled {}; snapshot: {}; restore: {}'.format(jc(off), snap, cmd))
    return mk('status mod mods reason dropped_plugins snapshot restore_command', "QUARANTINED", culprit, off, reason, dropped, str(snap), cmd)
def auto_quarantine_crash_dll(ctx, dx, entries=()):
    if ndict(dx) or dx.get("stale") or gaf(ctx, "dry"): return
    import modops, modops_loggates as lg
    from modops_autogen import quarantine_digest, update_quarantine_file
    skip = SYSTEM_DLLS | lg.CORE_HOOK_DLLS
    raw_names = (dx.get("faulting"), dx.get("module"), *(gseq(dx, "top_frames")), *(gseq(dx, "stack_dlls")))
    dlls = {d for n in raw_names
            if (d := scf(text_of(n).split("+", 1)[0].replace("/", "\\").rsplit("\\", 1)[-1])).endswith(".dll")
            and d not in skip}
    if lne(mods := {prov[d] for prov in (_providers(ctx),) for d in dlls if d in prov}, 1): return
    culprit = next(iter(mods))
    rows = [e for e in entries or () if is_dict(e)]
    profile = Path(ctx.profile_dir)
    base = {cf(x.get("name") if is_dict(x) else x) for x in gl(modops.load_json(ctx.catalogue), "stability_baseline")}
    own = next((e for e in rows if gcf(e, "name") == (low := culprit.casefold())), {})
    if low in base or culprit.startswith("ModOps - ") or protected_framework(culprit) or gin(own, "kind", _QT948) or isf(Path(ctx.mo2,
        "mods", culprit, ".modops-autogen.json")) or nv(can_quarantine(ctx, culprit, rows), 0): return
    if (extra := add_ons(culprit, rows)) is None: return
    digest = quarantine_digest(mp(ctx, culprit))
    strikes = data if is_dict(data := read_json_or(strikes_path := profile / "modops-crash-strikes.json", {})) else {}
    skey = f"{culprit}:{digest}"
    write_json(strikes_path, {**strikes, skey: (count := int(gnum(strikes, skey)) + 1)})
    if count < 2: return
    update_quarantine_file(profile / "modops-quarantine.json", lambda held: held.update({culprit: digest}, **{e["name"]: quarantine_digest(Path(ctx.mo2,
        "mods", e["name"])) for e in extra}))
    print(f"[crash-self-heal] auto-quarantined repeated crash DLL mod: {culprit}")
    return culprit
def section_header(line):
    return m[1] if (m := SECTION_RE.match(line)) and nfm(REGISTER_LABEL, m[1]) else None
