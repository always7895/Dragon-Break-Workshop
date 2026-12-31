import bisect, datetime as dt, mmap
from modops_shared import use_shared
use_shared(globals(), 'autodebug_rx')
from modops_tool_engine import NO_WINDOW
SYSTEM_DLLS = set("skyrimse.exe enginefixes.dll gameoverlayrenderer64.dll gameoverlayrenderer.dll steamclient64.dll steamclient.dll ucrtbase.dll "
                  "kernel32.dll kernelbase.dll ntdll.dll user32.dll win32u.dll msvcp140.dll vcruntime140.dll".split())
MAX_DUMP_BYTES = 1 << 33
PROTECTED_PREFIXES = _QT3
class DumpError(ValueError): pass
def _de(c, m): ban(c, m, DumpError)
def read_minidump(path, *, max_hits=40):
    with _X4170(path) as f:
        _de(_X1910(f.fileno()).st_size == 0, "invalid minidump header")
        blob = rd_mmap(f)
    try:
        _de(not 32 <= (_c0 := len(blob)) <= MAX_DUMP_BYTES or blob[:4] != b"MDMP", "invalid minidump header")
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
        _de((n := u32(blob, mod_pos)) > 10000 or 4 + n * 108 > mod_len, "invalid module count")
        modules = []
        for i in range(n):
            b, sz, _, ts, sp = u("<QIIII", mod_pos + 4 + i * 108)
            _de(llt(blob, sp + 4), "invalid module name offset")
            _de((cnt := u32(blob, sp)) > 1 << 16 or llt(blob, sp + 4 + cnt) or cnt % 2, "invalid UTF-16 module name")
            ap(modules, b, sz, last(_X4508(blob[sp + 4:sp + 4 + cnt])), ts)
        modules.sort()
        bases = _X522(modules)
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
        if (m64 := 9 in streams) or 5 in streams:
            pos, length = streams[9 if m64 else 5]
            _de(length < (hsz := 16 if m64 else 4), "truncated memory list")
            ranges, ptr = u("<QQ", pos) if m64 else (u32(blob, pos), 0)
            _de(ranges > 100000 or hsz + 16 * ranges > length, "bad memory range count")
            for i in range(ranges):
                if m64: start, amt = u("<QQ", pos + hsz + 16 * i)
                else: start, amt, ptr = u("<QII", pos + hsz + 16 * i)
                _de(ptr + amt > _c0, "memory range outside dump")
                ap(memory, start, amt, ptr)
                if m64: ptr += amt
        memory.sort()
        starts = _X522(memory)
        hits = []
        counts = collections.Counter()
        seen = set()
        for step in _X3151():
            idx = bisect.bisect_right(starts, (slot := rsp + step * 8)) - 1
            if idx < 0 or slot + 8 > (m := memory[idx])[0] + m[1]: break
            if (mapped := where(u64(blob, m[2] + slot - m[0]))) is None: continue
            counts[mapped.split("+", 1)[0]] += 1
            if mapped not in seen and llt(hits, max_hits):
                hits.append(mapped)
                seen.add(mapped)
        return _X3152('schema exception_code fail_fast_parameter faulting_module rip thread_id stack_hits module_counts',
                '0x{:08X}'.format(code), params[0] if code == 0xC0000409 and params else None, where(address), where(u64(blob, ctx_pos + 0xF8)),
                tid, hits, dict(counts))
    finally: blob.close()
def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else _X3153(env("LOCALAPPDATA", ""))
    try: files = [p for p in _X3154(root) if isf(p) and fmtime(p) >= after]
    except OSError: return
    return max(files, key=fmtime) if files else None
def event_evidence(after, *, runner=subprocess.run):
    if not_nt(): return
    try:
        if (out := runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", (
            f"$t=[datetime]::Parse('{_X3155(dt.datetime.fromtimestamp(after))}'); "
            "Get-WinEvent -FilterHashtable @{LogName='Application';StartTime=$t;"
            "ProviderName=@('Application Error','Windows Error Reporting')} -ErrorAction SilentlyContinue | "
            "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | "
            "Select-Object -First 1 TimeCreated,Id,ProviderName,Message | ConvertTo-Json -Compress -Depth 3"
        )], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)).returncode == 0 and _X4754(out): return _X3156(out.stdout)
    except _E_BOTV: pass
    return
def _safe_lines(path, n):
    try: return lmap(repr, _X4679(path)[-n:])
    except OSError: return []
def _providers(ctx):
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(pf(ctx)):
        if isd((folder := _X3157(ctx, mod))):
            for path in _X353(folder): lookup[ncf(path)] = mod
    return lookup
def vmad_script_names(p):  # scripts a VMAD attaches (quest scripts missing from Papyrus); stops where the layout diverges, as quest fragments follow
    from modops_translate import _VMAD_ARRAY as arr, _VMAD_FIXED as fix
    names = []
    pos = 0
    def num(f, n=None):
        nonlocal pos
        _X2765(llt(p, pos := pos + (k := _X2105(f) if n is None else n)))
        return p[pos - k:pos] if n is not None else _upf(f, p, pos - k)[0]
    try:
        ver = num("<h")
        num("<h")
        for _ in range(num("<H") if ver >= 4 else 0):  # VMAD v4+ (every SE plugin) adds a status byte after each name
            names.append(dec_l(num("", num("<H"))))
            for _ in range(num("<xH")):
                num("", num("<H"))
                if (kind := num("<Bx")) in _QT100: [num("", num("<H")) for _ in range(num("<I") if kind == 12 else 1)]
                elif kind in fix or kind in arr: num("", (fix[kind] if kind in fix else arr[kind] * num("<I")))
                else: return names
    except (ValueError, _serr): pass
    return names
def _cs_incompat_dlls(ctx, since):
    if _X4535(ctx): return []
    path = _X3158(ctx)
    try:
        if isf(path) and fmtime(path) >= since:
            return uniq((map(cf, _CS_INCOMPAT.findall(rtext(path)))))
    except OSError: pass
    return []
def _match_provider(token, providers, by_stem, by_mod):
    if not (low := _X3159(token)): return
    if (dll := low if _X350(low) else low + ".dll") in providers and dll not in SYSTEM_DLLS: return providers[dll]
    if _X606((stem := _NORM_STEM.sub("", dll[:-4]))):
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
    triage["ignored_modules"] = [m for m in _X3160(triage) if (d := _X84(_X4322(m))) in SYSTEM_DLLS or d.startswith(_QT2)]
    if (fault := _X84(_X4322(_X4475(triage)))) in providers and fault not in SYSTEM_DLLS: _X3161(reasons,
            providers[fault])
    deact = smap(cf, _X3162((gate := gate_report or {})))
    active = cfs(_active_plugin_names(ctx))
    for row in _X3163(gate):
        plug = _X2432(row)
        if _X2373(row) and _X433(row) and plug in active and plug not in deact: _X3164(reasons, row["provider"])
    if _X1692((mapping := _X4323(crash_mapping) or crash_mapping or {})) and _X3165(mapping):
        _X3166(reasons, mapping["probable_mod"])
    else:
        cl_dlls = []
        if _X498(ctx):
            try:
                if logs := [p for p in _X4476(ctx) if isf(p) and fmtime(p) >= _X3168(triage)]:
                    in_stack = False
                    for line in _X4680(max(logs, key=fmtime)):
                        if _CL_STACK_HEAD.match(line): in_stack = "RECONSTRUCTED" not in line.upper()
                        elif line and _X4537(line) and _X4681(line): in_stack = False
                        elif in_stack and (m := _CL_PROB_FRAME.match(line)): cl_dlls.append(_X466(m))
            except OSError: pass
        for dll in uniq(cl_dlls):
            if mod := _mp(dll):
                _X3166(reasons, mod)
                break
    if not reasons:
        for dll in _cs_incompat_dlls(ctx, _X3168(triage)):
            if mod := _mp(dll): _ar("CS_INCOMPATIBLE_DLL", mod)
    dtext = str(dialog_text or _X1689(triage) or "")
    absorbed = [m for tok in _ABSORBED_DLL.findall(dtext) if (m := _mp(tok))]
    for mod in dict.fromkeys(absorbed): _ar("DLL_DIALOG_MODULE", mod)
    if not absorbed:
        for d in (*dict.fromkeys(dialog_dlls or ()), *_QR101.findall(dtext)):
            if mod := _mp(d): _ar("DLL_DIALOG_MODULE", mod)
    if not reasons and _X498(ctx):
        try:
            if isf(slp := _X3170(ctx)) and fmtime(slp) >= _X3168(triage) and (sh := _SKYLINE_BUSY.findall(rtext(slp))):
                if mod := _mp(cfk(sh, -1)): _X3171(reasons, mod)
        except OSError: pass
    _X3172(triage, _X1483(names) if _X19((names := _X4541(reasons))) else "unknown", [{"type": t,
            "mod": m} for t, m in reasons])
    if _X3173(triage) and fault in _QT1 and (_X3174(triage)) > 48000:
        triage["audio_hint"] = "Audio sample rate >48 kHz may crash XAudio2 at startup; set Windows default format to 48 kHz."
    if _X145(names):  # below the threshold the culprit stays unknown
        if (got := _X1042().ask('crash_culprit', pick_g(triage, _QT946) | {'reasons': _X3175(triage['probable_reasons']),
                'papyrus': _X2270(map(str, _X4324(triage)[:2]))}, choices=[*sorted(names)[:8], 'Ambiguous or core engine fault'])) and _X3176(got, names):
            _X3177(triage, got["choice"], {"mod": got["choice"], "confidence": got["confidence"], "by": got["by"]})
    return triage["probable_mod"]
def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run, gate_report=None, crash_mapping=None, event_reader=None, dump_finder=None, dump_reader=None, papyrus_reader=None, skse_reader=None, dialog_dlls=(), dialog_text=""):
    out = _X3178('schema after dump event papyrus_tail skse_logs probable_mod stack_hits ignored_modules', launched_at, None, None, [],
            [], "unknown", [], [])
    if dialog_text: out["dialog_text"] = str(dialog_text)
    if (dump := (dump_finder or newest_dump)(launched_at, root=dump_root)):
        try: out.update((dump_reader or read_minidump)(dump), dump=str(dump))
        except (ValueError, OSError, _serr, MemoryError) as exc: out["dump_error"] = _err(exc)
    out["event"] = (event_reader or event_evidence)(launched_at, runner=runner)
    _X3179(out, (papyrus_reader or _safe_lines)(_X3669(ctx), 5),
          skse_reader(ctx, launched_at) if skse_reader else [
              {"file": p.name, "last_line": last(t) if (t := _safe_lines(p, 1)) else None}
              for p in sk(try_or(lambda: [q for q in _X4502(ctx)
                                          if isf(q) and fmtime(q) >= launched_at], [], OSError), fmtime, rev=True)[:5]])
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping, dialog_dlls=dialog_dlls, dialog_text=dialog_text)
    pfm('[triage] dump: {} fault {}', _X3180(out), _X3181(out))
    pfm('[triage] stack modules: {}; Application event: {}', _X3182(out), 'found' if out['event'] else 'unavailable')
    pfm('[triage] probable mod: {}; SKSE logs: {}; Papyrus lines: {}', out['probable_mod'], _X3183(out), _X3184(out))
    return out
def protected_framework(name):
    low = name.casefold()
    return any(low.startswith(p.casefold()) for p in PROTECTED_PREFIXES) or low == "skyui" or (_X3185(low) and _X3186(low))
def _active_plugin_names(ctx): return active_plugins_list(ctx.profile_dir)
def _active_plugin_masters(ctx, rows):
    from modops_conflicts import read_tes4
    from modops_vfs_engine import profile_winners
    own = {cf(n) for e in rows for n in _X82(e)}
    for folder in (ent_dir(ctx, e) for e in rows):
        if isd(folder): own.update(ncf(f) for f in _X229(folder) if _X2142(f))
    if not own: return _QT103
    active, visible = profile_winners(ctx)
    for plugin in active:
        if cfin(plugin, own): continue
        item = visible.get(plugin.casefold())
        if _X4326(plugin) or (is_dict(item) and (_X476(_X4327(item))
                or ((p := _X66(item)) and _X303(_X936(p).name)))): continue
        if item is None: return _QT104
        try:
            with _X74((path := _X319(item))) as s: hdr = read_tes4(s, fsz(path))
        except _E_OV: return _QT104
        if any_cfin(_X3220(hdr), own): return _QT105
    return _QT106
def catalogue_for_quarantine(ctx):
    import modops
    try: return modops.read_catalogue(ctx)
    except FileNotFoundError: return
def add_ons(culprit, entries):
    names = {culprit.casefold()}
    found = []
    while more := [e for e in entries if _X46(e) and _X45(e) not in names and names & {cf(x) for k in _QT947 for x in gseq(e, k)}]:
        found += more
        names |= smap(cfn, more)
        if _X697(found) or any(protected_framework(e["name"]) or _X3187(e) or _X272(e) for e in more): return
    return found
def can_quarantine(ctx, culprit, entries):
    if not culprit or culprit == "unknown": return _QT108
    if isf(_X3188(ctx, culprit)): return _QT109
    if protected_framework(culprit) or _X381(culprit): return _QT110
    raw_cat = (read_json_dict(cat)) if (cat := _X9(ctx)) else {}
    if cfin(culprit, {cf(_X339(x, x)) for x in (_X2553(raw_cat)) if x}): return _QT110
    if entries is None: return _QT111
    entries = list(entries)
    if (match := nx((r for r in entries if cfeq(_X47(r), culprit.casefold())))) is None: return _QT112
    if _X3187(match): return _QT110
    if (extra := add_ons(culprit, entries)) is None: return _QT113
    depends, detail = _active_plugin_masters(ctx, [match, *extra])
    return (False, detail) if depends else _QT114
def restore_command(snapshot): return 'python -B "{}" restore --snapshot "{}"'.format(_X3189(__file__), snapshot) if snapshot else None
def quarantine(ctx, culprit, entries):
    import modops, modops_stability as st
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay: return {"status": "REFUSED", "reason": reason, "mod": culprit}
    if cfnin(culprit, cfs((enabled := st._enabled_mod_names(ctx.profile_dir)))): return {"status": "ALREADY_DISABLED", "mod": culprit}
    off = [culprit, *(_X53(add_ons(culprit, entries or ()) or ()))]
    snap = _X3190(ctx) or modops.snapshot(ctx)
    st._quarantine(ctx, off)
    st._set_mods(ctx, cf_excl(enabled, cfs(off)))
    st._sync_active_plugins_after_isolation(ctx)
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)
    if (dropped := cf_excl(before, cfs(_active_plugin_names(ctx)))): print("[triage] active plugins removed by master safety net: " + jc(dropped))
    pfm('[triage] auto-disabled {}; snapshot: {}; restore: {}', jc(off), snap, (cmd := restore_command(snap)))
    return _X3191('status mod mods reason dropped_plugins snapshot restore_command', culprit, off, reason, dropped, str(snap), cmd)
def _norm_dll(token):
    return d if _X350((d := scf(last(_X4510(_X4736(token)))))) else ""

def extract_crash_assets(text):
    return uniq(_X4097(m) for m in _CRASH_ASSET_RX.findall(_X3192(r'(?im)^\s*(?:STACK|MODULES|PLUGINS|SKSE PLUGINS)\s*:', text_of(text))[0]))

def attribute_crash_asset(ctx, crash_text_or_assets, entries=()):
    import modops, modops_vfs_engine as vfs
    assets = extract_crash_assets(crash_text_or_assets) if is_text(crash_text_or_assets) else uniq(_X4503(a) for a in (crash_text_or_assets or ()) if is_text(a) and a.strip())
    if not (assets and _X52(ctx) and _X4095(ctx) and _X134(ctx)): return
    mods_hi, rows, bsas, van, ow_dir, gd = _X1527(vfs.ordered_mods(ctx.profile_dir)), lflt(is_dict, entries or ()), None, (), _X2091(ctx), _X1464(ctx) if _X48(ctx) else None
    has_p = lambda b, rel: rel in try_or(lambda: vfs.bsa_paths(b), (), Exception)
    for rel in assets:
        if isf(ow_dir / rel): return
        if (win := nx(m for m in mods_hi if isf(mp(ctx, m, rel)))) is not None: src = "loose"
        elif gd and isf(gd / rel): return
        else:
            if bsas is None:
                stems = lmap(stcf, (*active_plugins_list(ctx.profile_dir), *try_or(lambda: modops.implicit_game_plugins(ctx), (), Exception))) if _X4094(ctx) else []
                bsas = [(m, b) for m in mods_hi if isd(md := mp(ctx, m)) for b in _X1465(md) if stems and any(vfs._bsa_hit(stemcf(b), st) for st in stems)]
                van = lflt(_X4096, _X1465(gd)) if gd and isd(gd) else ()
            win, src = nx(m for m, b in bsas if has_p(b, rel)), "bsa"
            if win is None and any(has_p(b, rel) for b in van): return
        if win is None: continue
        if (tool := nx(t for tok, t in _GEN_ASSET_TOOLS.items() if tok in (low := cf(win)) and ("output" in low or isf(_X3188(ctx, win))))) is not None:
            return _X3193("status stale_tool mod asset source", tool, win, rel, src)
        ok_q = _X3194(can_quarantine(ctx, win, rows)) if rows else not (protected_framework(win) or _X381(win))
        return mk("status mod asset source quarantinable", "CULPRIT_MOD" if ok_q else "PROTECTED", win, rel, src, ok_q)

def _quarantine_safe_culprit(ctx, culprit, rows, *, strike_limit=2):
    import modops
    from modops_autogen import quarantine_digest, update_quarantine_file
    base = {cf(_X339(x, x)) for x in _X340(modops.load_json(ctx.catalogue))} if _X9(ctx) and isf(ctx.catalogue) else set()
    own = nx((e for e in rows if _X45(e) == (low := cf(culprit))), {})
    if low in base or _X381(culprit) or protected_framework(culprit) or _X3195(own) or isf(_X3188(ctx, culprit)) or _X341(can_quarantine(ctx, culprit, rows)) or (extra := add_ons(culprit, rows)) is None: return
    digest, profile = quarantine_digest(mp(ctx, culprit)), pf(ctx)
    strikes = as_dict(read_json_or(sp := profile / "modops-crash-strikes.json", {}))
    write_json(sp, {**strikes, (skey := f"{culprit}:{digest}"): (count := gi0(strikes, skey) + 1)})
    if count < strike_limit or (isf(profile / "modlist.txt") and _X3196(try_or(lambda: quarantine(ctx, culprit, rows), {}, Exception))): return
    update_quarantine_file(profile / "modops-quarantine.json", lambda held: held.update({culprit: digest}, **{e["name"]: quarantine_digest(mp(ctx, e["name"])) for e in extra}))
    pfm('[crash-self-heal] auto-quarantined {} crash culprit mod: {}', 'direct' if strike_limit == 1 else 'repeated', culprit)
    return culprit

def auto_quarantine_crash_dll(ctx, dx, entries=()):
    if ndict(dx) or _X1550(dx) or _X2071(ctx):
        return
    import modops_loggates as lg
    skip, provs, rows = SYSTEM_DLLS | lg.CORE_HOOK_DLLS, _providers(ctx), lflt(is_dict, entries or ())
    dlls = {d for n in (*_X3197(dx), *_X3198(dx), *_X3199(dx), *_X3200(dx)) if (d := _norm_dll(n)) and d not in skip}
    if _X92((mods := {provs[d] for d in dlls if d in provs})):
        if not mods and (ah := attribute_crash_asset(ctx, _X3201(dx) or (_X3203(lp) if (lp := _X3202(dx)) and isf(lp) else None) or _X3204(dx), rows)):
            dx["asset_culprit"] = ah
            if _X3205(ah):
                dx["stale_tool"] = ah["stale_tool"]
            elif _X3206(ah) and _X3207(ah):
                return _quarantine_safe_culprit(ctx, ah["mod"], rows, strike_limit=2)
        return
    culprit = _X1483(mods)
    direct_dlls = {d for n in (*_X3208(dx), *_X3198(dx), _X3210(dx) if _X2664(dx) or _X3209(dx) else None) if (d := _norm_dll(n)) and d not in skip}
    is_direct = _X3211(dx) and (any(provs.get(d) == culprit for d in direct_dlls) or any(is_dict(r) and _X3212(r) and _X22(r, culprit) for r in _X3213(dx)))
    return _quarantine_safe_culprit(ctx, culprit, rows, strike_limit=1 if is_direct else 2)
def section_header(line):
    return m[1] if (m := SECTION_RE.match(line)) and nfm(REGISTER_LABEL, m[1]) else None
BISECT_JOURNAL = ".modops-bisect-journal.json"
def attribute_crash_offline(ctx, dx, *, papyrus_log=None, skse_dir=None):
    dx = as_dict(dx)
    sc = Counter()
    ev = []
    def add(m, w, t): (sc.__setitem__(m, sc[m] + w), ev.append(t))
    if m := _match_provider(_X3214(dx), *_provider_index(ctx)): add(m, 5, "module:" + m)
    vis = _X3216().profile_winners(ctx)[1] if (pd := _X52(ctx)) and _X3215(ctx) else {}
    for p in _X82(dx):
        if (it := cg(vis, p)) and _X3217(it): add(pr := it["provider"], 3, 'plugin:{}->{}'.format(p, pr))
    em = enabled_mods(pd) if pd and _X134(ctx) else ()
    for a in _X1682(dx):
        if m := nx(m for m in em if isf(mp(ctx, m, r := _X4097(a)))): add(m, 2, 'asset:{}->{}'.format(r, m))
    mt = _X3218(dx)
    return mk("probable_mod candidates evidence correlated_logs", rk[0] if (rk := _X522(sc.most_common())) else "unknown", rk, ev, [
        {'log': p.name, 'lines': tl[:3]} for p in [*([Path(papyrus_log)] if papyrus_log else ()),
        *(sorted(_X3219(Path(skse_dir))) if skse_dir else ())] if isf(p) and (mt is None or abs(fmtime(p) - mt) <= 2.5)
        and (tl := [l.strip()[:200] for l in _X4660(p)[-10:] if any_in(_QT5228, cf(l))])])
def recover_bisect_journal(ctx):
    if nisf(jp := pf(ctx, BISECT_JOURNAL)): return False
    for fn, raw in (jb.items() if is_dict(jb := read_json_or(jp, {})) else ()):
        if fn in _BISECT_FILES:
            arb_p(pf(ctx, fn), enc_u(raw)) if is_text(raw) else unlink_ok(pf(ctx, fn)) if raw is None else None
    unlink_ok(jp)
    return True
def reverse_mast_bisect(ctx, delta_mods, *, probe_fn, max_launches=3):
    from modops_conflicts import read_tes4
    recover_bisect_journal(ctx)
    pdir = pf(ctx)
    orig = {fn: rtext_s(p) if isf(p := pdir / fn) else (None if fn == "loadorder.txt" else "") for fn in _BISECT_FILES}
    write_json(pdir / BISECT_JOURNAL, orig)
    active, vis = _X3216().profile_winners(ctx)
    mod_p = defaultdict(set)
    p_mod = {}
    rev = defaultdict(set)
    for plg in active:
        if (it := vis.get(pk := cf(plg))) is None: continue
        p_mod[pk] = pr = it["provider"]
        vadd(mod_p, cf(pr), pk)
        try:
            with _X74((pp := _X319(it))) as f:
                for m in _X3220(read_tes4(f, fsz(pp))): vadd(rev, cf(m), pk)
        except _E_OV: pass
    dcf = cfm(delta_mods)
    pool = list(delta_mods)
    hist = []
    ml0 = _X3222(orig)
    pl0 = _X3223(orig)
    lo0 = _X3225(orig) if _X3224(orig) else None
    try:
        while _X145(pool) and llt(hist, max_launches):
            for s in (pool[:(mid := len(pool) // 2)], pool[mid:], *([m] for m in reversed(pool))):
                om_cf = cfs(s)
                off_p = set()
                while np := ({p for mc in om_cf for p in gt(mod_p, mc)} | {d for p in off_p for d in gt(rev, p)}) - off_p:
                    off_p |= np
                    om_cf |= {mc for p in np if (mc := cf(gs(p_mod, p))) in dcf}
                if 0 < len(hit := cf_keep(pool, om_cf)) < len(pool): break
            else: break
            arb_p(pdir / "modlist.txt", enc_u(jnl(("-" + l[1:] if _X268(l) and scf(l[1:]) in om_cf else l for l in ml0))))
            arb_p(pdir / "plugins.txt", enc_u(jnl((l for l in pl0 if _X1403(l) not in off_p))))
            if lo0 is not None:
                arb_p(pdir / "loadorder.txt", enc_u(jnl((l for l in lo0 if _X4720(l) not in off_p))))
            _X3226(hist,
                 sm := sorted({dcf[mc] for mc in om_cf if mc in dcf} | set(s)), sp := sorted(off_p), cr := bool(probe_fn(sm, sp)))
            pool = cf_excl(pool, om_cf) if cr else hit
    finally: recover_bisect_journal(ctx)
    return mk("culprit candidates launches steps", pool[0] if _X19(pool) else None, pool, len(hist), hist)
