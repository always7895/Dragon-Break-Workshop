import bisect, datetime as dt, mmap
from modops_shared import use_shared
use_shared(globals(), 'autodebug_rx')
from modops_tool_engine import NO_WINDOW
SYSTEM_DLLS = {"skyrimse.exe", "enginefixes.dll", "gameoverlayrenderer64.dll", "gameoverlayrenderer.dll", "steamclient64.dll", "steamclient.dll", "ucrtbase.dll", "kernel32.dll", "kernelbase.dll", "ntdll.dll", "user32.dll", "win32u.dll", "msvcp140.dll", "vcruntime140.dll"}
MAX_DUMP_BYTES = 1 << 33
PROTECTED_PREFIXES = _QT3
class DumpError(ValueError): pass
def _de(c, m): ban(c, m, DumpError)
def read_minidump(path, *, max_hits=40):
    with Path(path).open("rb") as f:
        _de(os.fstat(f.fileno()).st_size == 0, "invalid minidump header")
        blob = rd_mmap(f)
    try:
        _c0 = len(blob)
        _de(not 32 <= _c0 <= MAX_DUMP_BYTES or blob[:4] != b"MDMP", "invalid minidump header")
        def u(f, o): return _upf(f, blob, o)
        _, _, count, directory = u("<4I", 0)
        _de(count > 1000 or directory + 12 * count > _c0, "invalid minidump directory")
        streams = {}
        for i in range(count):
            tag, length, offset = u("<III", directory + 12 * i)
            _de(offset + length > _c0, "minidump stream out of bounds")
            streams[tag] = (offset, length)
        _de(4 not in streams or 6 not in streams, "minidump lacks module or exception stream")
        mod_pos, mod_len = streams[4]
        _de(mod_len < 4, "truncated module list")
        n = u32(blob, mod_pos)
        _de(n > 10000 or 4 + n * 108 > mod_len, "invalid module count")
        modules = []
        for i in range(n):
            b, sz, _, ts, sp = u("<QIIII", mod_pos + 4 + i * 108)
            _de(llt(blob, sp + 4), "invalid module name offset")
            cnt = u32(blob, sp)
            _de(cnt > 1 << 16 or llt(blob, sp + 4 + cnt) or cnt % 2, "invalid UTF-16 module name")
            ap(modules, b, sz, blob[sp + 4:sp + 4 + cnt].decode("utf-16le", "replace").replace("/", "\\").split("\\")[-1], ts)
        modules.sort()
        bases = plk(modules, 0)
        def where(addr):
            if (i := bisect.bisect_right(bases, addr) - 1) >= 0 and addr < (m := modules[i])[0] + m[1]: return '{}+0x{:X}'.format(m[2], addr - m[0])
        ex_pos, ex_size = streams[6]
        _de(ex_size < 168, "truncated exception stream")
        tid, _, code, _, _, address, count_params = u("<IIIIQQI", ex_pos)
        _de(count_params > 15, "too many exception parameters")
        params = list(u("<15Q", ex_pos + 40))[:count_params]
        ctx_size, ctx_pos = u("<II", ex_pos + 160)
        _de(ctx_pos + ctx_size > _c0 or ctx_size < 0x100, "faulting thread context missing")
        rsp = u64(blob, ctx_pos + 0x98)
        memory = []
        if 9 in streams:
            pos, length = streams[9]
            _de(length < 16, "truncated Memory64List")
            ranges, ptr = u("<QQ", pos)
            _de(ranges > 100000 or 16 + 16 * ranges > length, "bad memory64 range count")
            for i in range(ranges):
                start, amt = u("<QQ", pos + 16 + 16 * i)
                _de(ptr + amt > _c0, "memory64 bytes out of file")
                ap(memory, start, amt, ptr)
                ptr += amt
        elif 5 in streams:
            pos, length = streams[5]
            _de(length < 4, "truncated memory list")
            ranges = u32(blob, pos)
            _de(ranges > 100000 or 4 + 16 * ranges > length, "invalid memory count")
            for i in range(ranges):
                start, amt, ptr = u("<QII", pos + 4 + i * 16)
                _de(ptr + amt > _c0, "memory range outside dump")
                ap(memory, start, amt, ptr)
        memory.sort()
        starts = plk(memory, 0)
        hits = []
        counts = collections.Counter()
        seen = set()
        for step in range(6000):
            slot = rsp + step * 8
            idx = bisect.bisect_right(starts, slot) - 1
            if idx < 0 or slot + 8 > (m := memory[idx])[0] + m[1]: break
            if (mapped := where(u64(blob, m[2] + slot - m[0]))) is None: continue
            counts[mapped.split("+", 1)[0]] += 1
            if mapped not in seen and llt(hits, max_hits):
                hits.append(mapped)
                seen.add(mapped)
        return mk('schema exception_code fail_fast_parameter faulting_module rip thread_id stack_hits module_counts', "modops.minidump.v1",
                '0x{:08X}'.format(code), params[0] if code == 0xC0000409 and params else None, where(address), where(u64(blob, ctx_pos + 0xF8)),
                tid, hits, dict(counts))
    finally: blob.close()
def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else Path(env("LOCALAPPDATA", ""), "CrashDumps")
    try: files = [p for p in root.glob("SkyrimSE.exe.*.dmp") if isf(p) and fmtime(p) >= after]
    except OSError: return
    return max(files, key=lambda p: fmtime(p)) if files else None
def event_evidence(after, *, runner=subprocess.run):
    if not_nt(): return
    ps = (
        f"$t=[datetime]::Parse('{dt.datetime.fromtimestamp(after).strftime('%Y-%m-%dT%H:%M:%S')}'); "
        "Get-WinEvent -FilterHashtable @{LogName='Application';StartTime=$t;"
        "ProviderName=@('Application Error','Windows Error Reporting')} -ErrorAction SilentlyContinue | "
        "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | "
        "Select-Object -First 1 TimeCreated,Id,ProviderName,Message | ConvertTo-Json -Compress -Depth 3"
    )
    try:
        if (out := runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=20,
                creationflags=NO_WINDOW)).returncode == 0 and out.stdout.strip(): return json.loads(out.stdout)
    except (OSError, TypeError, ValueError, subprocess.SubprocessError): pass
    return
def _safe_lines(path, n):
    try: return lmap(repr, rbytes(path).splitlines()[-n:])
    except OSError: return []
def _skse_logs(ctx, since):
    try: files = [p for p in (ini_p(ctx, "SKSE")).glob("*.log") if isf(p) and fmtime(p) >= since]
    except OSError: return []
    return [{"file": p.name, "last_line": (t[-1] if (t := _safe_lines(p, 1)) else None)} for p in sk(files, lambda x: fmtime(x), rev=True)[:5]]
def _providers(ctx):
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(pf(ctx)):
        if isd((folder := mp(ctx, mod, 'SKSE/Plugins'))):
            for path in folder.glob("*.dll"): lookup[ncf(path)] = mod
    return lookup
def vmad_script_names(p):  # scripts a VMAD attaches (quest scripts missing from Papyrus); stops where the layout diverges, as quest fragments follow
    from modops_translate import _VMAD_ARRAY as arr, _VMAD_FIXED as fix
    names = []
    pos = 0
    def num(f, n=None):
        nonlocal pos
        ban(llt(p, pos := pos + (k := struct.calcsize(f) if n is None else n)), "truncated VMAD")
        return p[pos - k:pos] if n is not None else _upf(f, p, pos - k)[0]
    try:
        ver = num("<h")
        _fmt = num("<h")
        count = num("<H")
        for _ in range(count if ver >= 4 else 0):  # VMAD v4+ (every SE plugin) adds a status byte after each name
            names.append(dec_l(num("", num("<H"))))
            for _ in range(num("<xH")):
                num("", num("<H"))
                if (kind := num("<Bx")) in _QT100: [num("", num("<H")) for _ in range(num("<I") if kind == 12 else 1)]
                elif kind in fix or kind in arr: num("", (fix[kind] if kind in fix else arr[kind] * num("<I")))
                else: return names
    except (ValueError, _serr): pass
    return names
def _cs_incompat_dlls(ctx, since):
    if not ga(ctx, "ini"): return []
    path = ini_p(ctx, 'SKSE/CommunityShaders.log')
    try:
        if isf(path) and fmtime(path) >= since:
            return uniq((map(cf, _CS_INCOMPAT.findall(rtext(path)))))
    except OSError: pass
    return []
def _match_provider(token, providers, by_stem, by_mod):
    if not (low := scf(text_of(token))): return
    dll = low if low.endswith(".dll") else low + ".dll"
    if dll in providers and dll not in SYSTEM_DLLS: return providers[dll]
    if lge((stem := _NORM_STEM.sub("", dll[:-4])), 4):
        if stem in by_stem: return by_stem[stem]
        if stem in by_mod: return by_mod[stem]
    return
def _provider_index(ctx):
    return (provs := _providers(ctx)), {_NORM_STEM.sub("", k[:-4]): m for k, m in provs.items() if k not in SYSTEM_DLLS}, {_NORM_STEM.sub("",
            m.casefold()): m for m in provs.values()}
def match_dll_mods(ctx, tokens):
    if not (toks := tuple(tokens)): return []
    provs, by_stem, by_mod = _provider_index(ctx)
    return [m for t in toks if (m := _match_provider(t, provs, by_stem, by_mod))]
def select_evidence_culprit(ctx, triage, *, gate_report=None, crash_mapping=None, dialog_dlls=(), dialog_text=""):
    reasons = []
    providers, by_stem, by_mod = _provider_index(ctx)
    def _mp(tok): return _match_provider(tok, providers, by_stem, by_mod)
    def _ar(k, m): return (k, m) not in reasons and ap(reasons, k, m)
    triage["ignored_modules"] = [m for m in gl(triage, "stack_hits") if (d := cfk(m.split("+", 1), 0)) in SYSTEM_DLLS or d.startswith(_QT2)]
    fault = cfk((gstr(triage, "faulting_module")).split("+", 1), 0)
    if fault in providers and fault not in SYSTEM_DLLS: ap(reasons, "SKSE_DLL_FAULT", providers[fault])
    gate = gate_report or {}
    deact = smap(cf, gl(gate, "disabled"))
    active = cfs(_active_plugin_names(ctx))
    for row in gl(gate, "scanned"):
        plug = gcf(row, "plugin")
        if geq(row, "status", "MALFORMED") and row.get("provider") and plug in active and plug not in deact: ap(reasons, "MALFORMED_PLUGIN", row["provider"])
    if (mapping := og(crash_mapping, "mapping") or crash_mapping or {}).get("probable_mod") and geq(mapping, "stack_source", "P"):
        ap(reasons, "CRASHLOGGER_PROBABLE", mapping["probable_mod"])
    else:
        cl_dlls = []
        if ga(ctx, "ini"):
            try:
                if logs := [p for p in (ini_p(ctx, "SKSE")).glob("crash-*.log") if isf(p) and fmtime(p) >= gf0(triage, "after")]:
                    in_stack = False
                    for line in rtext(max(logs, key=lambda p: fmtime(p))).splitlines():
                        if _CL_STACK_HEAD.match(line): in_stack = "RECONSTRUCTED" not in line.upper()
                        elif line and not line[0].isspace() and line.rstrip().endswith(":"): in_stack = False
                        elif in_stack and (m := _CL_PROB_FRAME.match(line)): cl_dlls.append(cfk(m, 1))
            except OSError: pass
        for dll in uniq(cl_dlls):
            if mod := _mp(dll):
                ap(reasons, "CRASHLOGGER_PROBABLE", mod)
                break
    if not reasons:
        for dll in _cs_incompat_dlls(ctx, gf0(triage, "after")):
            if mod := _mp(dll): _ar("CS_INCOMPATIBLE_DLL", mod)
    dtext = str(dialog_text or triage.get("dialog_text") or "")
    absorbed = [m for tok in _ABSORBED_DLL.findall(dtext) if (m := _mp(tok))]
    for mod in dict.fromkeys(absorbed): _ar("DLL_DIALOG_MODULE", mod)
    if not absorbed:
        for d in (*dict.fromkeys(dialog_dlls or ()), *_QR101.findall(dtext)):
            if mod := _mp(d): _ar("DLL_DIALOG_MODULE", mod)
    if not reasons and ga(ctx, "ini"):
        try:
            if isf(slp := ini_p(ctx, 'SKSE/SkyLine.log')) and fmtime(slp) >= gf0(triage, "after") and (sh := _SKYLINE_BUSY.findall(rtext(slp))):
                if mod := _mp(cfk(sh, -1)): ap(reasons, "SKYLINE_MAIN_THREAD_BUSY", mod)
        except OSError: pass
    names = {n for _, n in reasons}
    upd_k(triage, 'probable_mod probable_reasons', next(iter(names)) if leq(names, 1) else "unknown", [{"type": t, "mod": m} for t, m in reasons])
    if veq(triage, "probable_mod", "unknown") and fault in _QT1 and (gnum(triage, "audio_sample_rate_hz")) > 48000:
        triage["audio_hint"] = "Audio sample rate >48 kHz may crash XAudio2 at startup; set Windows default format to 48 kHz."
    if lgt(names, 1):  # below the threshold the culprit stays unknown
        got = __import__('modops_systemone').ask('crash_culprit',
                pick_g(triage, _QT946) | {'reasons': json.dumps(triage['probable_reasons']),
                'papyrus': ' | '.join(map(str, glist(triage, 'papyrus_tail')[:2]))}, choices=[*sorted(names)[:8], 'Ambiguous or core engine fault'])
        if got and vin(got, "choice", names):
            upd_k(triage, 'probable_mod decision_arbitrated', got["choice"], {"mod": got["choice"], "confidence": got["confidence"], "by": got["by"]})
    return triage["probable_mod"]
def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run, gate_report=None, crash_mapping=None, event_reader=None, dump_finder=None, dump_reader=None, papyrus_reader=None, skse_reader=None, dialog_dlls=(), dialog_text=""):
    out = mk('schema after dump event papyrus_tail skse_logs probable_mod stack_hits ignored_modules', "modops.triage.v1", launched_at, None, None, [],
            [], "unknown", [], [])
    if dialog_text: out["dialog_text"] = str(dialog_text)
    if (dump := (dump_finder or newest_dump)(launched_at, root=dump_root)):
        try: out.update((dump_reader or read_minidump)(dump), dump=str(dump))
        except (ValueError, OSError, _serr, MemoryError) as exc: out["dump_error"] = _err(exc)
    out["event"] = (event_reader or event_evidence)(launched_at, runner=runner)
    upd_k(out, 'papyrus_tail skse_logs', (papyrus_reader or _safe_lines)(ini_p(ctx, 'Logs/Script/Papyrus.0.log'), 5), (skse_reader or _skse_logs)(ctx, launched_at))
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping, dialog_dlls=dialog_dlls, dialog_text=dialog_text)
    pfm('[triage] dump: {} fault {}', out.get('exception_code', 'unavailable'), gor(out, 'faulting_module', 'unknown'))
    pfm('[triage] stack modules: {}; Application event: {}', vl(out, 'stack_hits'), 'found' if out['event'] else 'unavailable')
    pfm('[triage] probable mod: {}; SKSE logs: {}; Papyrus lines: {}', out['probable_mod'], vl(out, 'skse_logs'), vl(out, 'papyrus_tail'))
    return out
def protected_framework(name):
    low = name.casefold()
    return any(low.startswith(p.casefold()) for p in PROTECTED_PREFIXES) or low == "skyui" or (low.startswith("skyui ") and nsw(low, "skyui -"))
def _active_plugin_names(ctx): return active_plugins_list(ctx.profile_dir)
def _active_plugin_masters(ctx, rows):
    from modops_conflicts import read_tes4
    from modops_vfs_engine import profile_winners
    own = {cf(n) for e in rows for n in gseq(e, "plugins")}
    for folder in (ent_dir(ctx, e) for e in rows):
        if isd(folder): own.update(ncf(f) for f in folder.glob("*") if extcf(f) in _QT0)
    if not own: return _QT103
    active, visible = profile_winners(ctx)
    for plugin in active:
        if cfin(plugin, own): continue
        item = visible.get(plugin.casefold())
        if cf(plugin).startswith("modops - ") or (is_dict(item) and (gcf(item, "provider").startswith("modops - ")
                or ((p := item.get("path")) and cf_start(Path(p).parent.name, "modops - ")))): continue
        if item is None: return _QT104
        try:
            with (path := vp(item, "path")).open("rb") as s: hdr = read_tes4(s, fsz(path))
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
        found += more
        names |= smap(cfn, more)
        if lgt(found, 5) or any(protected_framework(e["name"]) or gis(e, "framework") or geq(e, "kind", "generated") for e in more): return
    return found
def can_quarantine(ctx, culprit, entries):
    if not culprit or culprit == "unknown": return _QT108
    if isf(mp(ctx, culprit, ".modops-autogen.json")): return _QT109
    if protected_framework(culprit) or culprit.startswith("ModOps - "): return _QT110
    raw_cat = (read_json_dict(cat)) if (cat := ga(ctx, "catalogue")) else {}
    if cfin(culprit, {cf(og(x, "name", x)) for x in (gseq(raw_cat, "stability_baseline")) if x}): return _QT110
    if entries is None: return _QT111
    entries = list(entries)
    if (match := nx((r for r in entries if cfeq(gs(r, "name"), culprit.casefold())))) is None: return _QT112
    if gis(match, "framework"): return _QT110
    if (extra := add_ons(culprit, entries)) is None: return _QT113
    depends, detail = _active_plugin_masters(ctx, [match, *extra])
    return (False, detail) if depends else _QT114
def restore_command(snapshot): return 'python -B "{}" restore --snapshot "{}"'.format(Path(__file__).with_name("modops.py"), snapshot) if snapshot else None
def quarantine(ctx, culprit, entries):
    import modops, modops_stability as st
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay: return {"status": "REFUSED", "reason": reason, "mod": culprit}
    if cfnin(culprit, cfs((enabled := st._enabled_mod_names(ctx.profile_dir)))): return {"status": "ALREADY_DISABLED", "mod": culprit}
    off = [culprit, *(plki(add_ons(culprit, entries or ()) or (), "name"))]
    snap = ga(ctx, "_autodebug_snapshot") or modops.snapshot(ctx)
    st._quarantine(ctx, off)
    st._set_mods(ctx, cf_excl(enabled, cfs(off)))
    st._sync_active_plugins_after_isolation(ctx)
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)
    if (dropped := cf_excl(before, cfs(_active_plugin_names(ctx)))): print("[triage] active plugins removed by master safety net: " + jc(dropped))
    cmd = restore_command(snap)
    pfm('[triage] auto-disabled {}; snapshot: {}; restore: {}', jc(off), snap, cmd)
    return mk('status mod mods reason dropped_plugins snapshot restore_command', "QUARANTINED", culprit, off, reason, dropped, str(snap), cmd)
def auto_quarantine_crash_dll(ctx, dx, entries=()):
    if ndict(dx) or dx.get("stale") or gaf(ctx, "dry"): return
    import modops, modops_loggates as lg
    from modops_autogen import quarantine_digest, update_quarantine_file
    dlls = {d for n in ((dx.get("faulting"), dx.get("module"), *(gseq(dx, "top_frames")), *(gseq(dx, "stack_dlls"))))
            if (d := scf(text_of(n).split("+", 1)[0].replace("/", "\\").rsplit("\\", 1)[-1])).endswith(".dll")
            and d not in (SYSTEM_DLLS | lg.CORE_HOOK_DLLS)}
    if lne(mods := {prov[d] for prov in (_providers(ctx),) for d in dlls if d in prov}, 1): return
    culprit = next(iter(mods))
    rows = lflt(is_dict, entries or ())
    profile = pf(ctx)
    base = {cf(og(x, "name", x)) for x in gl(modops.load_json(ctx.catalogue), "stability_baseline")}
    own = next((e for e in rows if gcf(e, "name") == (low := culprit.casefold())), {})
    if low in base or culprit.startswith("ModOps - ") or protected_framework(culprit) or gin(own, "kind", _QT948) or isf(Path(ctx.mo2,
        "mods", culprit, ".modops-autogen.json")) or nv(can_quarantine(ctx, culprit, rows), 0): return
    if (extra := add_ons(culprit, rows)) is None: return
    digest = quarantine_digest(mp(ctx, culprit))
    strikes = data if is_dict(data := read_json_or(strikes_path := profile / "modops-crash-strikes.json", {})) else {}
    write_json(strikes_path, {**strikes, (skey := f"{culprit}:{digest}"): (count := gi0(strikes, skey) + 1)})
    if count < 2: return
    update_quarantine_file(profile / "modops-quarantine.json", lambda held: held.update({culprit: digest}, **{e["name"]: quarantine_digest(m2(ctx, "mods", e["name"])) for e in extra}))
    pfm('[crash-self-heal] auto-quarantined repeated crash DLL mod: {}', culprit)
    return culprit
def section_header(line):
    return m[1] if (m := SECTION_RE.match(line)) and nfm(REGISTER_LABEL, m[1]) else None
BISECT_JOURNAL = ".modops-bisect-journal.json"
def attribute_crash_offline(ctx, dx, *, papyrus_log=None, skse_dir=None):
    dx = as_dict(dx)
    sc = Counter()
    ev = []
    def add(m, w, t): (sc.__setitem__(m, sc[m] + w), ev.append(t))
    if m := _match_provider(gs(dx, "module"), *_provider_index(ctx)): add(m, 5, "module:" + m)
    vis = __import__("modops_vfs_engine").profile_winners(ctx)[1] if (pd := ga(ctx, "profile_dir")) and isd(pf(ctx)) else {}
    for p in gseq(dx, "plugins"):
        if (it := vis.get(cf(p))) and vne(it, "provider", "GAME_DATA"): add(pr := it["provider"], 3, f'plugin:{p}->{pr}')
    em = enabled_mods(pd) if pd and ga(ctx, "mo2") else ()
    for a in gseq(dx, "assets"):
        if m := nx(m for m in em if isf(mp(ctx, m, r := slcf(a).lstrip("/")))): add(m, 2, f'asset:{r}->{m}')
    mt = dx.get("mtime")
    corr = [{'log': p.name, 'lines': tl[:3]} for p in [*([Path(papyrus_log)] if papyrus_log else ()),
            *(sorted(pglob(Path(skse_dir), '*.log')) if skse_dir else ())] if isf(p) and (mt is None or abs(fmtime(p) - mt) <= 2.5)
            and (tl := [l.strip()[:200] for l in rtext_s(p).splitlines()[-10:] if any_in(('error', 'fatal', 'crash', 'stack'), cf(l))])]
    rk = plk(sc.most_common(), 0)
    return mk("probable_mod candidates evidence correlated_logs", rk[0] if rk else "unknown", rk, ev, corr)
def recover_bisect_journal(ctx):
    if nisf(jp := pf(ctx, BISECT_JOURNAL)): return False
    for fn, raw in read_json_or(jp, {}).items():
        if fn in ("modlist.txt", "plugins.txt") and is_text(raw): arb_p(pf(ctx, fn), enc_u(raw))
    unlink_ok(jp)
    return True
def reverse_mast_bisect(ctx, delta_mods, *, probe_fn, max_launches=3):
    from modops_conflicts import read_tes4
    pdir = pf(ctx)
    orig = {fn: rtext_s(p) if isf(p := pdir / fn) else "" for fn in ("modlist.txt", "plugins.txt")}
    write_json(pdir / BISECT_JOURNAL, orig)
    active, vis = __import__("modops_vfs_engine").profile_winners(ctx)
    mod_p = defaultdict(set)
    p_mod = {}
    rev = defaultdict(set)
    for plg in active:
        if (it := vis.get(pk := cf(plg))) is None: continue
        p_mod[pk] = pr = it["provider"]
        vadd(mod_p, pr, pk)
        try:
            with (pp := vp(it, "path")).open("rb") as f:
                for m in gt(read_tes4(f, fsz(pp)), "masters"): vadd(rev, cf(m), pk)
        except _E_OV: pass
    dset = set(delta_mods)
    pool = list(delta_mods)
    hist = []
    ml0 = orig["modlist.txt"].splitlines()
    pl0 = orig["plugins.txt"].splitlines()
    try:
        while lgt(pool, 1) and llt(hist, max_launches):
            left = pool[:(mid := len(pool) // 2)]
            stk = list(off_p := {p for m in left for p in mod_p[m]})
            while stk:
                if nx_ := rev.get(stk.pop(), set()) - off_p: (off_p.update(nx_), stk.extend(nx_))
            om_cf = cfs((off_m := (set(left) | {p_mod[p] for p in off_p if gin(p_mod, p, dset)})))
            arb_p(pdir / "modlist.txt", enc_u(jn("-" + l[1:] if l.startswith("+") and scf(l[1:]) in om_cf else l for l in ml0) + "\n"))
            arb_p(pdir / "plugins.txt", enc_u(jn(l for l in pl0 if scf(l.lstrip("*")) not in off_p) + "\n"))
            ap_d(hist, "disabled_mods disabled_plugins crashed", sm := sorted(off_m), sp := sorted(off_p), cr := bool(probe_fn(sm, sp)))
            pool = pool[mid:] if cr else left
    finally:
        for fn, raw in orig.items(): arb_p(pdir / fn, enc_u(raw))
        unlink_ok(pdir / BISECT_JOURNAL)
    return mk("culprit candidates launches steps", pool[0] if leq(pool, 1) else None, pool, len(hist), hist)
