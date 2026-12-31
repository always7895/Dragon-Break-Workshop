import ctypes, xml.etree.ElementTree as ET
from modops_gui_run import COMPLETION_DIALOGS, AutogenError, Hooks, check_terrain, guard, install_output, read_state, run_gui_tool, sha256_text, write_state
from modops_lod import _matches, _os_or, _plugins as _plugin_files, _read_json
from modops_shared import use_shared
use_shared(globals(), 'autogen_c')
import modops_hardware, modops_rules, modops_toolpins as toolpins
from modops_stability import prepare_xedit, set_grass_lod_mode, write_ini_values
from modops_tool_engine import PLUGIN_SUFFIXES, load_tool_registry, manifest, modops as _modops
from modops_win32 import dll as wdll
from modops_rules import BLAMES_INPUTS as _rul_BLAMES_INPUTS, damaged as _rul_damaged
TOOL_EXE_CANDIDATES = {t: vt(manifest(t), 'exe_candidates') for t in _QT8}
DEFAULT_TOOLS = {t: manifest(t)['defaults'] for t in _QT19}
TEXGEN_SUCCESS = sub2(DEFAULT_TOOLS, 'texgen', 'success_regex')
LOD_LOG_ERRORS = manifest('dyndolod')['log_errors']
EASYNPC_DEFAULTS = {**manifest('easynpc')['defaults'], **pick_k(manifest('easynpc'), _QT18)}
BODY_PARTS = _QT17
BODYSLIDE_TREE_PARTS = vt(manifest('bodyslide'), 'tree_parts')

def _tx(d, fn, *a, e=OSError):
    try: return fn(*a)
    except e: return d

def _abs(p):
    return Path(_op_nc(os.path.abspath(str(p))))

def stage_standalone_tool(ctx, exe):
    target = tl_p(ctx, STAGED_TOOL_DIR)
    for src in sorted(filter(isf, grglob((source := Path(exe).parent)))):
        rel = src.relative_to(source)
        old = src.stat()
        if cfin(rel.parts[0], _QT15):
            continue
        if exi((dst := (target / rel))) and (cfin(dst.suffix, _KEEP_STAGED) or ((new := dst.stat()).st_size == old.st_size
            and int(new.st_mtime) >= int(old.st_mtime))):
            continue
        mkdirp(dst)
        shutil.copy2(src, dst)
    text = _tx('', rtext, (ini := Path(target, 'Edit Scripts/DynDOLOD/DynDOLOD_SSE.ini')))
    if (fixed := j0((next((new for old, new in _QT16 if _rm(old, line.strip())), line) for line in slines(text)))) != text:
        ini.write_text(fixed, encoding='utf-8', newline='')
    return target / pn_of(exe)

def name_unresolved_formid(ctx, message):
    if not (m := _QR100.search(message)):
        return message
    try:
        from modops_translate import _implicit_plugins
        from modops_vfs_engine import _index_locations, _plugin_header, active_plugins, effective_load_order
        where = _index_locations(ctx.mo2, ctx.profile_dir, _X548(g) if (g := _X48(ctx)) else None)
        names = []
        seen = set()
        for name in [*(implicit := _implicit_plugins(ctx)), *(active_plugins(ctx.profile_dir) or [])]:
            if cfin(name, where) and cfnin(name, seen):
                names.append(name) or seen.add(cf(name))
        return '{} (slot 0x{:X} = {!r}, record 0x{})'.format(message, i16(m[1]), [n for n in effective_load_order(names, {k: {'path': v[0]} for k,
            v in where.items()}, implicit=implicit) if _X541(n) or _plugin_header(sub2(where, cf(n), 0))['flags'] & 512][i16(m[1])], m[2])
    except Exception:
        return message

def mo2_launcher(ctx):
    return lambda exe, args: subprocess.Popen([str(_X42(ctx)), '-p', ctx.profile, 'run', '--arguments', _l2c(args),
        str(exe)], cwd=ctx.mo2)

def default_hooks(ctx):
    from modops_uia import UiaPowerShell
    return Hooks(launch=mo2_launcher(ctx), uia=UiaPowerShell())

def output_row_matches(name, base):
    return _matches(str(name), base)

def hidden_outputs(tools):
    return [t['output_mod'] if is_dict(t) else sub2(DEFAULT_TOOLS, t, 'output_mod') for t in tools]

def _flip_rows(text, old, new, match):
    flipped = []
    out = []
    for line in slines(text):
        if line.startswith(old) and match((name := line[1:].rstrip(CRLF))):
            line = new + line[1:]
            flipped.append(name)
        out.append(line)
    return (j0(out), flipped)

def _disable_rows(modlist, text, keys):
    text, names = _flip_rows(text, '+', '-', lambda n: scf(n) in keys)
    if names:
        write_profile_text(modlist, text)
    return [n.strip() for n in names]

def _enable_lod_mod(profile_dir, mod_name):
    path = _X326(profile_dir)
    if not mod_name or nisf(path):
        return False
    bom = b'\xef\xbb\xbf' if (raw := rbytes(path)).startswith(b'\xef\xbb\xbf') else b''
    text, names = _flip_rows(dec_u(raw[len(bom):]), '-', '+', lambda n: cfeq(n, cf(mod_name)))
    if names:
        atomic_replace_bytes(path, bom + enc_u(text))
    return bool(names)

class LodOutputsHidden:

    def __init__(self, profile_dir, bases, deactivate=()):
        upd_k(self.__dict__, 'profile_dir bases deactivate _plugin_files _renamed hidden _files', Path(profile_dir), list(bases),
            {ncf(Path(str(n))) for n in deactivate}, [Path(n) for n in deactivate if isf(str(n))], [], [], [])

    def _unhide(self):
        err = None
        while self._renamed:
            p = self._renamed.pop()
            try:
                os.replace(_X219(p), p)
            except OSError as exc:
                err = err or exc
        if err is not None:
            raise err

    def __enter__(self):
        import modops_worldqa as wq
        owner = self
        entered = []

        class _ModList(wq.ProfileFile):

            def render(self, text):
                text, names = _flip_rows(text, '+', '-', lambda n: any((output_row_matches(n, b) for b in owner.bases)))
                owner.hidden += names
                return enc_u(text)

        class _Plugins(wq.ProfileFile):

            def render(self, text):
                return enc_u(_flip_rows(text, '*', '', lambda n: cfin(n.rstrip(), owner.deactivate))[0]) if owner.deactivate else None
        self._files = [cls(pf(self, name)) for cls, name in ((_ModList, 'modlist.txt'), (_Plugins, 'plugins.txt'), (wq.ProfileFile, 'loadorder.txt'))]
        try:
            for item in self._files:
                item.__enter__()
                entered.append(item)
            for p in self._plugin_files:
                os.replace(p, _X219(p))
                self._renamed.append(p)
        except BaseException:
            try:
                self._unhide()
            finally:
                for item in reversed(entered):
                    item.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        err = None
        for undo in (self._unhide, *(lambda item=item: item.__exit__(*exc) for item in reversed(self._files))):
            try:
                undo()
            except OSError as e:
                err = err or e
        if err is not None:
            from modops_worldqa import _sidecars
            print('[autogen] WARNING: modlist restore failed ({}); backup sidecar left for {}; the next go restores it'.format(err,
                jc([str(f.path) for f in self._files if amap(exi, _sidecars(f.path))] or ['the profile'])))
            raise err
        return False

def _plugins(folder):
    return sorted(_plugin_files(folder))

def lod_output_dependents(ctx):
    from modops_conflicts import _plugin_masters
    found = []

    def depends(name, path):
        return cfnin(name, LOD_OUTPUT_PLUGIN_NAMES) and any((cfin(m, LOD_OUTPUT_PLUGIN_NAMES) for m in _plugin_masters({'path': path})))
    for mod in enabled_mods(ctx.profile_dir):
        for stale in folder.glob('*.mohidden') if isd((folder := m2(ctx, 'mods', mod))) else ():
            if extcf((orig := stale.with_name(stale.name[:-len('.mohidden')]))) in PLUGIN_SUFFIXES and nexi(orig) and depends(orig.name, stale):
                os.replace(stale, orig)
        found += [p for p in _plugins(folder) if depends(p.name, p)]
    return found

def enabled_mods(profile_dir):
    return [l[1:] for l in _tx('', rtext_s, profile_dir / 'modlist.txt').splitlines() if _X268(l)]

def register_fresh_output(ctx, mod, kind, state_path, fingerprint):
    if (rows := _X246(ctx)) is None:
        rows = []
        try:
            ctx._autogen_fresh = rows
        except AttributeError:
            return
    rows[:] = [r for r in rows if _X243(r) != cf(mod)]
    ap_d(rows, 'mod kind state_path fingerprint', mod, kind, str(state_path), fingerprint)

def disable_output(ctx, mod):
    return bool(_disable_rows((ml := _X293(ctx)), _tx('', rtext_s, ml), {cf(mod)}))

def quarantine_digest(folder):
    folder = Path(folder)
    return hit if (hit := next((hash_file(r) for name in _QT14 if isf((r := (folder / name)))),
        '')) else sha256_text(_jd(dlls)) if (dlls := (sorted(((cf(relp(p, folder)),
        hash_file(p)) for p in folder.rglob('*.dll') if isf(p))) if isd(folder) else [])) else ''

def update_quarantine_file(path, mutator):
    try:
        data = read_json(path)
    except FileNotFoundError:
        data = {}
    ban(ndict(data), f'quarantine file is not a JSON object: {path}')
    before = dict(data)
    mutator(data)
    if data != before:
        write_json(path, data, durable=True)
    return data

def quarantine_outputs(ctx, mods):
    digests = {mod: quarantine_digest(m2(ctx, 'mods', mod)) for mod in mods}
    update_quarantine_file(_X702(ctx), lambda data: data.update(digests))

def unquarantine_outputs(ctx, mods):
    keys = smap(cf, mods)
    update_quarantine_file(_X702(ctx), lambda d: [d.pop(k, None) for k in list(d) if cfin(k, keys)])
_BSOD_QUERY = "*[System[Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and (EventID=1001 or EventID=1019) and TimeCreated[timediff(@SystemTime) <= %d]]]"

def _wevt_xml(q, limit=40):
    (api := wdll('wevtapi')).EvtQuery.restype = _cvp
    if not (query := _cvp(api.EvtQuery(None, 'System', q, 513))):
        raise ctypes.WinError(_gle())
    raw_ev, ev_h, sz, txt_b = [], _cvp(), _culong(), _cub(8192)
    try:
        while llt(raw_ev, limit) and api.EvtNext(query, 1, _byr(ev_h), 1500, 0, _byr(sz)):
            done = api.EvtRender(None, ev_h, 1, _csz(txt_b), txt_b, _byr(sz), _byr(_culong()))
            err = _gle()
            api.EvtClose(ev_h)
            if not done: raise ctypes.WinError(err)
            raw_ev.append(txt_b.value)
        if llt(raw_ev, limit) and (err := _gle()) != 259: raise ctypes.WinError(err)
    finally: api.EvtClose(query)
    return raw_ev

def bsod_preflight_warning(days=7, *, read=None, scan=None):
    try:
        crashes = []
        blamed = {}
        for event in map(ET.fromstring, (_wevt_xml(_BSOD_QUERY % (int(days) * 86400000), 40) if read is None else read(int(days)))):
            at = _dt_cls.fromisoformat(event.find('.//{*}TimeCreated').get('SystemTime')).astimezone().replace(microsecond=0)
            value = (event.findtext('.//{*}EventData/{*}Data') or '').strip()
            if event.findtext('.//{*}EventID') == '1019':
                blamed[at] = value
            else:
                ap(crashes, at, value.split(' ')[0])
        events = [(at, nx((d for t, d in blamed.items() if d and abs((t - at).total_seconds()) <= 5)) or code) for at, code in crashes]
    except (OSError, ValueError, TypeError, AttributeError, ET.ParseError) as exc:
        return _unverified(_err(exc), message='讀不到 Windows 的藍屏紀錄，這次無法判斷是否反覆藍屏；不影響安裝。')
    top = max(dict.fromkeys((names := plk(events, 1))), key=names.count, default=None)
    result = mk('status bucket count wfp_drivers message', 'OK', top, (count := names.count(top)), [], '最近 %s 天沒有反覆藍屏。' % days)
    if count < 2:
        return result
    drivers = []
    try:
        if cfin(top, _NETWORK_SYS):
            if scan is not None:
                drivers = scan()
            else:
                import winreg
                qv = winreg.QueryValueEx
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SYSTEM\\CurrentControlSet\\Services') as svcs:
                    for i in range(winreg.QueryInfoKey(svcs)[0]):
                        try:
                            with winreg.OpenKey(svcs, (nm := winreg.EnumKey(svcs, i))) as key:
                                if _X70(qv(key, 'Type'), 1) or vgt(qv(key, 'Start'), 0, 2):
                                    continue
                                image = qv(key, 'ImagePath')[0]
                            if fsz((path := Path(_env['SystemRoot'], _QR101.sub('', image)))) > 4 << 20:
                                continue
                            data = rbytes(path)
                        except OSError:
                            continue
                        if b'fwpkclnt.sys' in data.lower() and _X631('Microsoft') not in data:
                            drivers.append(nm)
    except OSError:
        drivers = []
    return mku(result, 'status wfp_drivers message', 'WARN', drivers, '最近 {} 天電腦藍屏 {} 次（最近一次 {:%m-%d %H:%M}），Windows 記錄的相關驅動或代碼是 {}；{}。'.format(
        days, count, next((at for at, driver in events if driver == top)), top,
        '最可能是 AdGuard 的網路驅動 adgnetworkwfpdrv 造成，請在 AdGuard 把網路驅動改成 SockFilter 或解除安裝 AdGuard，再重新開機（只關閉保護沒有用）'
        if any((cf_start(d, 'adgnetworkwfp') for d in drivers))
        else '可能與網路過濾驅動 %s 有關，請更新或解除安裝它所屬的軟體，再重新開機' % '、'.join(drivers) if drivers
        else '請更新網路卡驅動和 VPN、防毒、防火牆這類網路軟體，再重新開機' if cfin(top, _NETWORK_SYS)
        else '請更新這個驅動程式所屬的軟體或硬體驅動，再重新開機'))

def write_pending_lod(ctx, rows):
    write_state(pf(ctx, PENDING_LOD_FILE), {'schema': 'modops.autogen-fresh.v1', 'rows': lmap(dict, rows)})

def clear_pending_lod(ctx):
    _tx(None, unlink_ok, pf(ctx, PENDING_LOD_FILE))
    if (rows := _X246(ctx)) is not None:
        rows[:] = [r for r in rows if gne(r, 'kind', 'lod')]

def recover_killed_lod(ctx):
    if gne((state := read_state((path := pf(ctx, 'modops-lod-auto.json')))), 'status', 'RUNNING'):
        return []
    disabled = disable_partial_lod_chain(ctx)
    write_state(path, {**state, 'status': 'INTERRUPTED'})
    return disabled

def load_pending_lod(ctx):
    if (rows := [r for r in glist(read_state(pf(ctx, PENDING_LOD_FILE)), 'rows') if _X245(r)]) and nv(lod_chain_state(ctx), 'complete'):
        disable_partial_lod_chain(ctx)
        clear_pending_lod(ctx)
        return []
    for r in rows:
        register_fresh_output(ctx, r['mod'], r.get('kind', 'lod'), gs(r, 'state_path'), r.get('fingerprint'))
    return rows

def rollback_fresh_outputs(ctx, reason, *, keep=()):
    rows = list(_X246(ctx) or [])
    done = []
    kept = {cf(m) for m in keep or () if strip_s(m)}
    for row in (bad := [r for r in rows if cfnin(r['mod'], kept)]):
        disable_output(ctx, row['mod'])
    if bad:
        quarantine_outputs(ctx, plk(bad, 'mod'))
    for row in bad:
        write_state((sp := vp(row, 'state_path')), mku((st := read_state(sp)), 'status reason input_fingerprint', 'ROLLED_BACK', reason,
            row.get('fingerprint') or _X238(st)))
        ap_d(done, 'mod kind status reason', row['mod'], _X122(row), 'ROLLED_BACK', reason)
    if rows:
        ctx._autogen_fresh = [r for r in rows if cfin(r['mod'], kept)]
    if by_geq(done, 'kind', 'lod'):
        clear_pending_lod(ctx)
    return done

def lod_fingerprint(ctx, trees=None):
    trees = trees or modops_rules.scan(ctx)
    return sha256_text([modops_rules.digest(modops_rules.inputs(ctx, k, trees)) for k in LOD_TOOL_ORDER])

def resolve_output_mod(mods_dir, base):
    return next((n for n in sorted((p.name for p in _tx((), lambda: list(mods_dir.iterdir())) if isd(p))) if output_row_matches(n, base)), base)

def _read_install_receipt(folder):
    return _read_json(folder / '.modops-install.json')

def _entry_name(entry):
    return _X45(entry)

def _entry_version(entry):
    return _version_key(_X129(entry), _X47(entry))

def _entry_on(entry):
    return _X46(entry) is not False and _X789(entry)

def _resource_entries(entries):
    return sk((e for e in entries if _entry_on(e) and _is_dyndolod_resources_entry(e)), _entry_version, rev=True)

def _owns_resources(folder):
    return _X169(_read_install_receipt(folder), DYNDOLOD_RESOURCES_MODID)

def _mod_dirs(mods_dir):
    return [p for p in mods_dir.iterdir() if isd(p) and nsym(p) and nrm(OUTPUT_RE, p.name)]

def _is_dyndolod_resources_entry(entry):
    return _X169(entry, DYNDOLOD_RESOURCES_MODID) or 'dyndolod resources' in _entry_name(entry)

def _version_key(version_str, name_str=''):
    text = text_of(version_str)
    name = text_of(name_str)
    if not text:
        text = m[1] if (m := _QR102.search(name.strip())) else name
    return (key := tuple(((1, int(s), '') if s.isdigit() else (-1 if s in _QT12 else 0, 0, s) for s in _QR103.findall(cf(text))))) and (*key, _QT11)

def _match_mod_folders(mods_dir, entries, *, modid=None, name_pred=None):
    versions = {_entry_name(e): _entry_version(e) for e in entries if gnm(e) and (modid is not None and _X169(e, modid) or (name_pred
        and name_pred(e)))}
    cands = []
    for folder in _tx((), _mod_dirs, mods_dir):
        folded = ncf(folder)
        rec = _read_install_receipt(folder)
        if folded in versions:
            ap(cands, versions[folded] or _version_key(_X129(rec), folder.name), 1, folder)
        elif modid is not None and _X169(rec, modid) or _entry_name(rec) in versions:
            ap(cands, _version_key(_X129(rec), gnm(rec) or folder.name), 0, folder)
    return [f for _, _, f in sk(cands, lambda i: (i[0], i[1], ncf(i[2])), rev=True)]

def find_tool(mods_dir, exe_name, *, max_depth=3, preferred_mods=(), strict=False):
    cands = [cf(c) for c in ([exe_name] if is_text(exe_name) else exe_name) if c]
    ordered = [Path(p) for p in preferred_mods if isd(p)]
    if not strict:
        try:
            all_mods = sorted((p for p in mods_dir.iterdir() if isd(p) and nrm(OUTPUT_RE, p.name)))
        except OSError:
            return
        ordered += [p for p in all_mods if ncf(p) not in smap(ncf, ordered)]
    for mod in ordered:
        found = {}
        stack = [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            for ch in _tx((), sdir, folder):
                if isf(ch) and ncf(ch) in cands:
                    found.setdefault(ncf(ch), ch)
                elif isd(ch) and depth < max_depth:
                    ap(stack, ch, depth + 1)
        if (hit := nx((found[w] for w in cands if w in found))):
            return hit
    return

def _active_entry_names(entries):
    return {_entry_name(e) for e in entries if _entry_on(e)}

def _dyndolod_resources_folders(mods_dir, entries=()):
    return [] if nisd(mods_dir) else [f for f in sorted(_mod_dirs(mods_dir)) if (_owns_resources(f) if isf(f / '.modops-install.json')
            else 'dyndolod resources' in ncf(f) and ncf(f) not in _active_entry_names(entries))]

def _canonical_resources_folder(ctx, entries, folders):
    if not folders:
        return
    by_name = {ncf(f): f for f in folders}
    return picked if (picked := nx((by_name[n]
            for e in _resource_entries(entries) if (n := _entry_name(e)) in by_name))) else max((owned := lflt(_owns_resources, folders)) or folders,
            key=lambda f: _version_key(_X129(_read_install_receipt(f)) if owned else '', f.name))

def _extra_resources(ctx, entries):
    keep = _canonical_resources_folder(ctx, entries, (folders := _dyndolod_resources_folders(_X432(ctx), entries)))
    active = _active_entry_names(entries)
    return [f for f in folders if f != keep and ncf(f) not in active]

def stale_dyndolod_resources(ctx, entries):
    return lflt(_owns_resources, _extra_resources(ctx, entries))

def disable_extra_dyndolod_resources(ctx, entries):
    if gaf(ctx, 'dry'):
        return []
    extra = {ncf(f) for f in _extra_resources(ctx, entries) if nisf(f / '.modops-install.json')}
    modlist = _X293(ctx)
    return _disable_rows(modlist, rtext_s(modlist), extra) if extra and isf(modlist) else []

def choose_preset(automation, free_ram_gb, *, policy=None):
    if (preset := automation.get('preset')) in _QT949: return preset
    ram_p = ('High' if free_ram_gb >= float(automation.get('high_min_free_ram_gb', 24)) else 'Medium') if free_ram_gb is not None else None
    pol_p = 'Medium' if (dp := policy.get('dyndolod_preset') if is_dict(policy) else None) == 'Low' else dp if dp in _QT949 else None
    return 'Medium' if 'Medium' in (ram_p, pol_p) else 'High' if 'High' in (ram_p, pol_p) else 'Medium'

def ensure_xlodgen(ctx):
    if not ga(ctx, 'seven_zip'):
        _modops().ensure_7zip(ctx)
    exe = _modops().ensure_registry_tool(ctx, 'xlodgen')
    unlink_ok(tl_p(ctx, 'xlodgen/xLODGen.exe'))
    return exe

def write_terrain_options(path=None):
    write_ini_values(prepare_xedit(path), 'SSE LOD Options', {k: v for block in manifest('xlodgen')['options'] for k, v in vit(block, 'values')})

def grass_lod_plan(ctx, facts=None):
    if _X378(cache := (read_state(m2(ctx, 'mods/Grass Cache/.modops-grass.json')) if 'Grass Cache' in enabled_mods(ctx.profile_dir) else {})):
        return {}
    facts = facts or modops_hardware.pc_facts()
    vram = modops_hardware.vram_gib(g0(facts['gpu'] or {}, 'vram_bytes'))
    ram = round(facts['ram_gib'])
    return {'mode': tier['mode'], 'density': tier['density'], 'cells': sha256_text(g2(cache, 'completeness',
        'files'))} if (tier := nx((t for t in sub2(manifest('dyndolod'), 'grass_lod', 'tiers') if vram >= t['min_vram_gib']
        and ram >= t['min_ram_gib']))) else {}

def write_grass_options(tool_dir, on):
    for row in sub2(manifest('dyndolod'), 'grass_lod', 'files'):
        write_ini_values(Path(tool_dir, 'Edit Scripts/DynDOLOD', row['path']), row['section'], row['on' if on else 'off'])

def ui_steps(tool, preset, worldspaces):
    if tool == 'xlodgen':
        return mk('setup_steps start_steps finish_steps', [], [], [])
    def click(name, **kw): return {'op': 'click', 'name': name, **kw}
    setup = [dict(MODULE_SELECTION)]
    if tool == 'dyndolod':
        start = click(preset, id='Button' + preset, window='DynDOLOD Wizard', timeout=600)
        finish = click('Save and Exit', fallbacks=['Save & Exit', 'Exit DynDOLOD'])
        setup += [mk('op name state window optional timeout', 'check', w, True, 'DynDOLOD Wizard', w != worldspaces[0],
            1800 if w == worldspaces[0] else 10) for w in worldspaces]
    else:
        start = click('Start', id='Start', fallbacks=['&Start'], window='TexGen Options', timeout=1800)
        finish = click('Exit')
    return mk('setup_steps start_steps finish_steps', setup, [start], [finish])

def _has_files(folder):
    return _tx(False, lambda: isd(folder) and amap(isf, grglob(Path(folder))))

def produced_output_dir(tool):
    native = tool.get('native_output_dir')
    return Path(native) if not _has_files((out := vp(tool, 'output_dir'))) and native and _has_files(native) else out

def build_lod_tools(ctx, automation, paths, work, preset):
    worldspaces = list(gor(automation, 'worldspaces', DEFAULT_WORLDSPACES))
    tools = []
    required = {'texgen': [TEXGEN_SUCCESS], 'dyndolod': [DYNDOLOD_PLUGINS_DONE,
        *(f'(?mi)^.*\\bLODGen\\S* generated object LOD for {_resc(w)} successfully.*$' for w in worldspaces)]}
    for key in LOD_TOOL_ORDER:
        exe = vp(paths, key)
        out = work / key
        flow = ui_steps(key, preset, worldspaces)
        cfg = {'error_pane': '', 'exit_wait_seconds': 60, **(default := DEFAULT_TOOLS[key]), 'ui_timeout_seconds': 600, **(ov := gd(_X244(automation), key))}
        for name in flow:
            if gt_l(ov, 'ui_' + name):
                flow[name] = ov['ui_' + name]
        t = {**mk('key label exe args process log_path idle_wait_seconds output_dir allowed_switches final_log', key, key, str(exe), ['-sse',
            '-o:%s\\' % out, '-t:%s\\' % (work / 'tmp')], ov.get('process') or (f"{exe.stem}|{default['process']}" if stemcf(exe) != cfk(default,
            'process') else default['process']), str(exe.parent / cfg['log']), gi(automation, 'idle_wait_seconds', 1800), out, LOD_SWITCHES,
            {'required': gl(required, key), 'errors': LOD_LOG_ERRORS}), **pick_k(cfg, _QT10), **{k: vi(cfg, k) for k in _QT9}, **flow}
        if key in NATIVE_OUTPUT_DIRS:
            upd_k(t, 'native_output_dir completion_ready', (nd := (exe.parent / NATIVE_OUTPUT_DIRS[key])), lambda d=nd, o=out: _has_files(d)
                or _has_files(o))
        if key == 'xlodgen':
            upd_k(t, 'worlds args', worldspaces, [*t['args'], '-autoload', '-autoexit'])
        if key in COMPLETION_DIALOGS:
            t['completion_dialog'] = COMPLETION_DIALOGS[key]
        tools.append(t)
    return tools

def _out_mod(mods, key):
    return resolve_output_mod(mods, sub2(DEFAULT_TOOLS, key, 'output_mod'))

def _rec_p(mods, mod):
    return Path(mods, mod, '.modops-autogen.json')

def _tool_due(ctx, key, trees, start='DUE', grass=None):
    mods = _X432(ctx)

    def receipt(k):
        return read_state(_rec_p(mods, _out_mod(mods, k)))
    rec = receipt(key)
    made = {'options': manifest(key)['options']} if key == 'xlodgen' else {}
    if key == 'dyndolod':
        made = {'textures': _X586(receipt('texgen'))}
        if (ground := {n: h for n, h in gmit(receipt('xlodgen'), 'files') if cf_end(n, '.btr')}):
            made['terrain'] = ground
    if grass and key != 'xlodgen':
        made['grass'] = [sub2(manifest('dyndolod'), 'grass_lod', 'files'), grass if key == 'dyndolod' else {}]
    return modops_rules.decide(ctx, key, rec.get('tool_inputs'), _rul_damaged(mods / _out_mod(mods, key), _X586(rec), ctx=ctx), trees=trees,
        start=start, **made)

def _terrain_kept(tools):
    return g2(tools or {}, 'xlodgen', 'status') == 'KEPT'

def _failure(exc):
    return {'status': 'FAILED', 'error': str(exc), **({'ui_tree': exc.ui_tree} if ga(exc, 'ui_tree') else {})}

def autogen_lod(ctx, spec, hooks, *, snapshot, restore, free_ram_gb=None, execute=True, policy=None):
    if ng((automation := gmap(spec or {}, 'automation')), 'enabled'):
        return {'status': 'DISABLED'}
    grass = grass_lod_plan(ctx)
    fingerprint = lod_fingerprint(ctx, (trees := modops_rules.scan(ctx)))
    mods = _X432(ctx)
    state = read_state((state_path := pf(ctx, 'modops-lod-auto.json')))
    kept = gmap((st_tools := _X244(state)), 'xlodgen')
    due = {k: _tool_due(ctx, k, trees, grass=grass) for k in LOD_TOOL_ORDER}
    failed = _X120(kept) if _terrain_kept(st_tools) and geq(kept, 'tried', sub2(due, 'xlodgen', 0)) else ''
    if (same := geq(state, 'input_fingerprint', fingerprint)) and _X241(state) and nany((why for k, (_,
        why) in due.items() if k != 'xlodgen' or not failed)) and lod_chain_state(ctx)['complete']:
        return {'status': 'CURRENT', 'fingerprint': fingerprint, **({'reason': failed} if failed else {})}
    if same and _X135(state, REJECTED_STATES):
        return {"status": "REJECTED", "fingerprint": fingerprint, "reason": _X120(state)}
    all_entries = as_list(_X197(_read_json(cat)) if (cat := _X9(ctx)) else None)
    pref_standalone = _match_mod_folders(mods, lflt(_entry_on, all_entries), modid=DYNDOLOD_STANDALONE_MODID, name_pred=lambda e: _X169(e, DYNDOLOD_STANDALONE_MODID) or all_in(_QT13, _entry_name(e)))
    tool_ov = _X244(automation)
    paths = {}
    missing = []
    if (forced_mod := automation.get('standalone_mod')) and isd(mods / forced_mod):
        pref_standalone = [mods / forced_mod] + [p for p in pref_standalone if ncf(p) != cf(forced_mod)]
    for key in _QT8:
        if (found := find_tool(mods, (ov_exe,) if (ov_exe := g2(tool_ov, key, 'exe')) else TOOL_EXE_CANDIDATES[key], preferred_mods=pref_standalone,
            strict=bool(all_entries or forced_mod))):
            paths[key] = toolpins.require(key, found)
        else:
            missing.append(ov_exe or sub2(DEFAULT_TOOLS, key, 'exe'))
    _c0 = ctx.profile_dir
    if (res_entries := _resource_entries(all_entries)):
        res_folders = _match_mod_folders(mods, res_entries, modid=DYNDOLOD_RESOURCES_MODID, name_pred=_is_dyndolod_resources_entry)
        on = cfs(enabled_mods(_c0)) if isf(_X293(ctx)) else None
        if nany((on is None or ncf(f) in on for f in res_folders)):
            missing.append(vget(res_entries, 0, 'name', 'DynDOLOD Resources'))
    if missing:
        return mk('status missing note', 'WAITING_FOR_NEXUS_CLICK', missing, 'DynDOLOD Standalone and Resources are Nexus-only; the click page lists them')
    if not execute:
        return {'status': 'NEEDS_GENERATION', 'fingerprint': fingerprint}
    outside = work_base if not _abs((work_base := (tl_p(ctx) if _X416(ctx) else ctx.mo2.with_name('ModOps-Tools')))).is_relative_to(_abs(ctx.mo2)) else ctx.mo2.with_name('ModOps-LodWork')
    stage_ctx = ctx if outside == work_base else type('Ctx', (), {'tools': outside})()
    try:
        paths['xlodgen'] = (toolpins.require('xlodgen', stage_standalone_tool(stage_ctx, x_exe), origin='staged copy')
            if isf((x_exe := ensure_xlodgen(ctx))) and _abs(x_exe).is_relative_to(_abs(ctx.mo2)) else x_exe)
    except (OSError, ValueError, _modops().ModopsError) as exc:
        paths['xlodgen'] = Path(sub2(DEFAULT_TOOLS, 'xlodgen', 'exe'))
        failed = failed or '拿不到 xLODGen（%s）' % _err(exc)
    for key in _QT8:
        paths[key] = toolpins.require(key, stage_standalone_tool(stage_ctx, paths[key]), origin='staged copy')
    preset = choose_preset(automation, free_ram_gb, policy=(policy if is_dict(policy) else (modops_hardware.policy_for_ctx(ctx) if (is_dict(ga(ctx, '_hw_policy'))
        or (_X52(ctx) and isf(pf(ctx, 'modops-hardware-report.json')))) else None)))
    rm_tree((work := (outside / 'lod-work')))
    mkdirs(work / 'tmp')
    write_state(state_path, mku(state, 'status input_fingerprint', 'RUNNING', fingerprint))
    write_grass_options(vp(paths, 'texgen').parent, bool(grass))
    result = mk('status fingerprint preset tools', 'RUNNING', fingerprint, preset, (results := {}))
    installed_snaps = []
    dependents = lod_output_dependents(ctx)
    restamp = {}
    later = ['ModOps - CHT Fill', 'ModOps - Face Forward']
    seen_d = {ncf(d) if isinstance(d, Path) else cf(d) for d in dependents}
    for name in later:
        if isd(mods / name):
            for p in _plugins(mods / name):
                if (pk := ncf(p)) not in seen_d:
                    seen_d.add(pk)
                    dependents.append(p.name)
    try:
        built = build_lod_tools(ctx, automation, paths, work, preset)
        skipped = {}

        def keep_terrain(why, tried=None):
            old = _out_mod(mods, 'xlodgen')
            result['reason'] = why + ('' if '地形 LOD 維持原狀' in why else '；遠處地形 LOD 維持原狀，其他 LOD 照常')
            return mk('status reason mod tried', 'KEPT', result['reason'], old if old and isd(mods / old) else None, tried)
        if failed and sub2(due, 'xlodgen', 1):
            skipped['xlodgen'] = keep_terrain(failed, kept.get('tried'))

        def _reg(m):
            register_fresh_output(ctx, m, 'lod', state_path, fingerprint)
        for key, tool in zip(LOD_TOOL_ORDER, built):
            own, why = _tool_due(ctx, key, trees, 'RAN', grass) if key not in skipped else _QT105
            if not why:
                skipped[key] = mk('evidence mod reused', 'REUSED_CURRENT', resolve_output_mod(mods, tool['output_mod']), True)
                restamp[key] = _rec_p(mods, sub2(skipped, key, 'mod'))
            if key in skipped:
                _c2 = results[key] = skipped[key]
                was_dis = _enable_lod_mod(_c0, mod_name) if (mod_name := _c2['mod']) else False
                if 'reused' in _c2 and mod_name:
                    if was_dis:
                        _c2['was_disabled'] = True
                    act = cfs(active_plugins_list(_c0))
                    if was_dis or not (_X241(state) and same and (cfo(g2(st_tools, key, 'mod')) == cf(mod_name))) or any(
                        (ncf(p) not in act for p in _plugins(mods / mod_name))):
                        _reg(mod_name)
                continue
            tdir = vp(tool, 'exe').parent
            ev_p = work / f'{key}-evidence.json'
            mkdirs(tool['output_dir'])
            if tool.get('native_output_dir'):
                rm_tree(tool['native_output_dir'])
            cur_exe_sha = _tx('', hash_file, tool['exe'])
            prev_rec = read_state(_rec_p(mods, (out_mod := resolve_output_mod(mods, tool['output_mod']))))
            try:
                bad_st = (*REJECTED_STATES, 'FAILED', 'ROLLED_BACK')
                if key == 'dyndolod' and isd((cache := tdir / 'Edit Scripts/DynDOLOD/Cache')) and (gne(prev_rec, 'exe_sha256', cur_exe_sha)
                    or _X135(state, bad_st) or g2(st_tools, 'dyndolod', 'status') in bad_st):
                    pfm('[lod] clearing DynDOLOD cache ({} files), it is rebuilt each run', len(list(cache.iterdir())))
                    rm_tree(cache)
            except OSError as exc: pfm('[lod] WARNING: DynDOLOD cache not cleared: {}', exc)
            tfp = clean_worlds = None
            if key == 'xlodgen':
                write_terrain_options()
                tfp = _tx({}, lambda: __import__('modops_lod').terrain_world_fingerprints(ctx, trees, exe_sha256=cur_exe_sha,
                    options=manifest('xlodgen')['options']), e=(*_E_OVSZ, __import__('modops_vfs_engine').PluginError))
                if (wfps := gd(tfp, 'world_fps')) and (gfp := tfp.get('global_terrain_fp')) and geq(prev_rec, 'global_terrain_fp',
                    gfp) and isd((prev_out := mods / out_mod)):
                    pw = gd(prev_rec, 'world_fps')
                    req_prev = cfs(tool['worlds']) | {ps[2] for k in gd(prev_rec, 'files') if _X606((ps := sp_s(slcf(k)))) and _X569(ps, ('meshes', 'textures')) and _X607(ps, 'terrain')}
                    if 0 < len((dirty := {w for w, fp_w in wfps.items() if gne(pw, w, fp_w)
                        or (w in req_prev and nall((isd(prev_out / r / w) for r in ('meshes/terrain', 'textures/terrain'))))})) < len(wfps):
                        tool['only_worlds'] = dirty
                        clean_worlds = set(wfps) - dirty
            if key == 'dyndolod' and grass:
                unlink_ok(tdir / 'Edit Scripts/DynDOLOD/Presets/DynDOLOD_SSE_Default.ini')
                upd_k(tool, 'setup_steps start_steps grass', [dict(MODULE_SELECTION)], [], {'preset': preset, **grass})
            with LodOutputsHidden(_c0, hidden_outputs([t for t in built if vnin(t, 'key', {**skipped, **results})]) + later, dependents) as hidden:
                tool['hidden_outputs'] = list(hidden.hidden)
                try:
                    try:
                        ev = run_gui_tool(hooks, tool, evidence_path=ev_p)
                    except AutogenError as exc:
                        if ng(tool, 'grass'):
                            raise
                        result['reason'] = '；'.join(filter(None, (_X120(result), '草地遠景沒有做成（%s），已改做沒有草地遠景的 LOD' % exc)))
                        print('[lod] ' + result['reason'])
                        write_grass_options(tdir, False)
                        rm_tree(tool['output_dir'])
                        tool.update(ui_steps(key, preset, gor(automation, 'worldspaces', DEFAULT_WORLDSPACES)), grass=None)
                        ev = run_gui_tool(hooks, tool, evidence_path=ev_p)
                        grass = {}
                    if key == 'xlodgen':
                        if (req_w := [w for w in tool['worlds'] if ng(tool, 'only_worlds') or cfin(w, tool['only_worlds'])]):
                            ev['tiles'] = check_terrain(tool['output_dir'], req_w, tdir / 'Edit Scripts/Texconvx64.exe')
                        if clean_worlds:
                            __import__('modops_lod').reuse_clean_terrain_worlds(mods / out_mod, produced_output_dir(tool), clean_worlds)
                except AutogenError as exc:
                    exc.args = (name_unresolved_formid(ctx, str(exc)), *exc.args[1:])
                    if key != 'xlodgen':
                        raise
                    ev = None
                    results[key] = keep_terrain('xLODGen 沒有完成（%s）' % exc, None if str(exc).startswith(_QT7) else own)
            if ev is None:
                continue
            ev['hidden_outputs'] = tool['hidden_outputs']
            _enable_lod_mod(_c0, (_c1 := (inst := install_output(ctx, snapshot, restore, produced_output_dir(tool), out_mod,
                schema='modops.lod-auto.v1', fingerprint=fingerprint, extra={'tool': key, 'preset': preset, 'tool_inputs': own,
                'exe_sha256': cur_exe_sha, **(tfp if key == 'xlodgen' and tfp else {})}, move=True))['mod']))
            modops_rules.invalidate_scan_mods(ctx, [_c1])
            if key == 'xlodgen':
                _drop_plugins(ctx, {cf(_c1) + '.esp'})
            ap(installed_snaps, _c1, _X334(inst))
            results[key] = {'evidence': ev['status'], **inst}
            _reg(_c1)
        for path in restamp.values():
            write_state(path, {**read_state(path), 'input_fingerprint': fingerprint})
        if nv((chain := lod_chain_state(ctx, _terrain_kept(results))), 'complete'):
            raise AutogenError('LOD_CHAIN_INCOMPLETE: ' + ('missing ' + vjc(chain, 'missing') if chain['missing']
                    else 'outputs do not share one input fingerprint'))
        result['status'] = 'CURRENT'
        if 'reused' not in results['dyndolod']:
            set_grass_lod_mode(ctx, g0(grass, 'mode'))
    except (AutogenError, OSError) as exc:
        result.update(_failure(exc), **rollback_lod_chain(ctx, restore, installed_snaps))
    except BaseException:
        rollback_lod_chain(ctx, restore, installed_snaps)
        write_state(state_path, state)
        raise
    write_state(state_path, {**result, 'input_fingerprint': fingerprint})
    return result

def rollback_lod_chain(ctx, restore, installed_snapshots):
    done = []
    error = None
    for mod, snap in reversed(installed_snapshots):
        try:
            if snap:
                restore(Path(snap))
            done.append(mod)
        except Exception as exc:
            error = error or _err(exc)
            pfm('[autogen] WARNING: LOD rollback of {} failed: {}', mod, exc)
    if (rows := _X246(ctx)) is not None:
        rows[:] = [r for r in rows if _X243(r) not in cfs(done)]
    if done:
        modops_rules.invalidate_scan_mods(ctx, done)
    return {'rolled_back': done[::-1], **({'rollback_error': error} if error else {})}

def lod_chain_state(ctx, terrain_kept=None):
    mods = _X432(ctx)
    present = []
    missing = []
    prints = set()
    if terrain_kept is None:
        terrain_kept = _terrain_kept(read_state(pf(ctx, 'modops-lod-auto.json')).get('tools'))
    for key in LOD_TOOL_ORDER:
        if not (found := isd(mods / (name := _out_mod(mods, key)))) and key == 'xlodgen' and terrain_kept:
            continue
        (present if found else missing).append(name)
        if not found or (key == 'xlodgen' and terrain_kept):
            continue
        if _X21(rec := read_state(_rec_p(mods, name)), 'modops.lod-auto.v1'):
            prints.add(_X238(rec))
    return mk('present missing mixed complete', present, missing, (mixed := _X145(prints)), not missing and (not mixed))

def disable_partial_lod_chain(ctx):
    if not (present := (state := lod_chain_state(ctx))['present']) or state['complete']:
        return []
    for mod in present:
        disable_output(ctx, mod)
    _drop_plugins(ctx, {ncf(p) for mod in present for p in _plugins(m2(ctx, 'mods', mod))})
    quarantine_outputs(ctx, present)
    return present

def _drop_plugins(ctx, plugin_names):
    for fname in _QT6:
        target = pf(ctx, fname)
        try:
            lines = rtext_s(target).splitlines()
        except OSError:
            continue
        if (kept := [l for l in lines if scf(_X24(l)) not in plugin_names]) != lines:
            atomic_replace_bytes(target, enc_u(jn(kept) + '\n'))

def forgive_failures(ctx):
    if geq(read_state((folder := pf(ctx)) / 'modops-program.json'), 'program', (now := modops_rules.program())):
        return
    for name, inputs in _QT5:
        state = read_state((path := (folder / ('modops-%s-auto.json' % name))))
        terrain = g2(state, 'tools', 'xlodgen') if name == 'lod' else None
        if _X135(state, (*REJECTED_STATES, 'FAILED')):
            state.pop(inputs, None)
        elif ng(terrain or {}, 'tried'):
            continue
        if terrain:
            terrain['tried'] = None
        write_state(path, state)
    write_state(folder / 'modops-program.json', {'program': now})

def _face_history(app_dir):
    return _tx('', rtext_s, app_dir / 'Profile.log').splitlines() if app_dir else []

def own_faces(app_dir, state):
    return vlist((kept := gor(state, 'choices', {'own': [], 'lines': None if state else 0})), 'own') + ([] if vno(kept, 'lines') else lflt(_QR106.search,
        _face_history(app_dir)[kept['lines']:]))

def autogen_easynpc(ctx, spec, hooks, *, snapshot, restore, execute=True):
    if ng((spec := (spec or {})), 'enabled'):
        return {'status': 'DISABLED'}
    mods = _X432(ctx)
    state = read_state((state_path := pf(ctx, 'modops-easynpc-auto.json')))
    status = _X17(state)
    output_mod = resolve_output_mod(mods, (_c0 := spec.get)('output_mod', EASYNPC_DEFAULTS['output_mod']))
    receipt = read_state(_rec_p(mods, output_mod))
    app_dir = (Path(e,
        'EasyNPC') if (e := env('LOCALAPPDATA')) else None) if (la := _c0('local_appdata')) is None else base if ncf((base := Path(la))) == 'easynpc' or isf(base / 'Settings.json') else base / 'EasyNPC'
    fingerprint, why = modops_rules.decide(ctx, 'easynpc', _X238(receipt) if (status == 'CURRENT' and g2(state, 'assessment', 'complete') is True and geq(state, 'input_fingerprint', _X238(receipt))) else None, _rul_damaged(mods / output_mod,
        _X586(receipt), ctx=ctx), start='RAN' if execute else 'DUE', choices=(own := own_faces(app_dir, state)))
    if not why:
        return {'status': 'CURRENT', 'fingerprint': fingerprint}

    def _dis(rc=True):
        if nisd((folder := (mods / output_mod))) or gaf(ctx, 'dry'):
            return False
        rec = (_read_install_receipt(folder) if rc else None) or read_state(folder / '.modops-autogen.json')
        if (not rc or g2(rec, 'assessment', 'complete') is True) and receipt_files_match(folder, rec):
            return False
        disabled = disable_output(ctx, output_mod)
        quarantine_outputs(ctx, [output_mod])
        return disabled
    if fingerprint and geq(state, 'input_fingerprint', fingerprint) and (status in REJECTED_STATES or (status == 'FAILED'
        and _rul_BLAMES_INPUTS.search(gs_s(state, 'error')))):
        return mk('status fingerprint reason disabled', 'REJECTED', fingerprint, gor2(state, 'reason', 'error'), _dis())
    exe = nx((e for root in (_X288(ctx), mods) if isd(root) and (e := find_tool(root, _c0('exe', EASYNPC_DEFAULTS['exe'])))))
    note = 'EasyNPC executable not found under MO2 tools or mods'
    if exe is None and execute and ga(ctx, 'seven_zip'):
        try:
            exe = _modops().ensure_registry_tool(ctx, 'easynpc', load_tool_registry()['easynpc'])
        except (_modops().ModopsError, OSError, ValueError) as exc:
            note += f'; automatic download failed: {exc}'
    if exe is None:
        return mk('status note disabled', 'TOOL_MISSING', note, _dis(False))
    toolpins.require('easynpc', exe)
    toolpins.check_dotnet('easynpc', exe)
    if not execute:
        return mk('status fingerprint disabled', 'NEEDS_GENERATION', fingerprint, _dis(False))
    rm_tree((work := m2(ctx, 'modops/autogen/easynpc')))
    mkdirs((out := (work / 'output')))
    write_state(state_path, {**state, 'choices': {'own': own, 'lines': None}})
    if _face_history(app_dir):
        if ng(state, 'choices'):
            shutil.copy2(app_dir / 'Profile.log', app_dir / 'Profile.before-dragonbreak.log')
        atomic_replace_bytes(app_dir / 'Profile.log', enc_u(j0((l + '\n' for l in own))))
    started_wall = time.time()
    direct_log = exe.parent / (cfg := {**EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS}})['log']

    def log_resolver():
        return direct_log if isf(direct_log) or app_dir is None or nisd(app_dir) else cands[-1] if (cands := sk((p
                for p in app_dir.glob('Log_*.txt') if isf(p) and fmtime(p) >= started_wall - 2), fmtime)) else direct_log
    result = {'status': 'RUNNING', 'fingerprint': fingerprint}
    try:
        with _modops().lod_outputs_disabled(ctx):
            ev = run_gui_tool(hooks, {**mk('label exe args log_path idle_wait_seconds', 'easynpc', str(exe), vlist(cfg, 'args'), log_resolver, int(_c0('idle_wait_seconds', 1800))),
        **pick_k(cfg, _QT4), **{k: vi(cfg, k) for k in _QT3}}, evidence_path=work / 'evidence.json')
            log_text = hooks.read_text(log_resolver())
            context = _face_context(ctx, output_mod)
        ban(_rsearch(cfg['failure_regex'], log_text, _RM), 'GENERATION_FAILURE: easynpc: error or fault recorded in log', AutogenError)
        staged_src = None
        if not _has_files(out):
            roots = [mods] if isd(mods) else []
            if is_text((custom := (_read_json(app_dir / 'Settings.json').get('modRootDirectory') if app_dir is not None
                    else None))) and custom.strip() and isd((cp := Path(custom.strip()))) and cfnin(str(_abs(cp)), {cf(str(_abs(p))) for p in roots}):
                roots.append(cp)
            cands = []
            since = started_wall - 2
            for root in roots:
                for f in root.iterdir():
                    if nisd(f) or f.is_symlink() or ncf(f) == cf(output_mod):
                        continue
                    marker = info if isf((info := f / 'build_info.json')) else (esp := f / 'NPC Appearances Merged.esp')
                    if nisf(marker) or (marker is esp and not cf_start(f.name, 'npc merge ')) or (fmtime(marker) < since and fmtime(f) < since):
                        continue
                    if (fresh := [m for p in grglob(f) if isf(p) and (m := fmtime(p)) >= since]):
                        ap(cands, max(fresh), f)
            if cands:
                staged_src = max(cands, key=ig(0))[1]
                rm_tree(out)
                shutil.copytree(staged_src, out)
        ban(not _has_files(out), 'OUTPUT_EMPTY: easynpc produced no fresh output', AutogenError)
        from modops_vfs_engine import assess_and_trim, malformed_sources
        staged = staged_src is not None and isd(staged_src)
        result['assessment'] = assessment = assess_and_trim(out, log_text, context)
        write_state((as_p := (work / 'assessment.json')), assessment)
        if nv(assessment, 'complete'):
            if staged:
                rm_tree(staged_src)
            assessment['malformed_sources'] = {k: lmap(list, rows) for k, rows in malformed_sources(mods, gl(assessment, 'failed_plugins')).items()}
            write_state(as_p, assessment)
            raise AutogenError('OUTPUT_INCOMPLETE: easynpc: ' + '; '.join(assessment['problems']))
        inst = install_output(ctx, snapshot, restore, out, output_mod, schema='modops.easynpc-auto.v1', fingerprint=fingerprint,
            extra={'assessment': assessment}, move=True)
        modops_rules.invalidate_scan_mods(ctx, [output_mod])
        unquarantine_outputs(ctx, [output_mod])
        register_fresh_output(ctx, output_mod, 'easynpc', state_path, fingerprint)
        if staged and isd(mods) and _abs(staged_src.parent) == _abs(mods):
            snapshot(ctx, mods=[staged_src.name])
            rm_tree(staged_src)
        elif staged and _X312(ctx):
            mkdirp((dest := bk_p(ctx, f'easynpc-staged-{int(started_wall)}', staged_src.name)))
            shutil.move(str(staged_src), str(dest))
        result.update(status='CURRENT', evidence=ev['status'], **inst)
    except AutogenError as exc:
        result.update(_failure(exc), disabled=_dis())
    write_state(state_path, mku(result, 'input_fingerprint choices', fingerprint, {'own': own, 'lines': len(_face_history(app_dir))}))
    return result

def _face_context(ctx, output_mod):
    if nisf(_X293(ctx)):
        return
    from modops_conflicts import ordered_mods, read_plugin_list
    return mk('mods_dir mods_lowest_first game_data plugin_names output_mod implicit_plugins', _X432(ctx), ordered_mods(ctx.profile_dir), _X548(game) if (game := _X48(ctx)) else None, read_plugin_list(_X264(ctx),
        active_only=True) or None, output_mod, implicit_plugins(ctx))

def implicit_plugins(ctx):
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except _E_AOT:
        from modops_conflicts import BASE_PLUGINS
        return list(BASE_PLUGINS)

def receipt_files_match(folder, receipt):
    return is_dict(receipt) and (not _rul_damaged(folder, _X586(receipt)))

def _xml_names(folder, tag, *, pattern='*.xml'):
    names = []
    for f in sorted(folder.glob(pattern)) if isd(folder) else ():
        try:
            names += [(f.name, n.attrib['name']) for n in ET.parse(f).getroot().iter() if n.tag == tag and gnm(n.attrib)]
        except (ET.ParseError, OSError):
            continue
    return names

def resolve_himbo(ctx, body, himbo):
    presets = []
    groups = []
    discovered = []
    base_keys = smap(cf, (src_mods := gt(body, 'source_mods')))

    def is_himbo(*names):
        return any(('himbo' in cf(n) for n in names))
    mods_dir = _X432(ctx)
    sources = list(src_mods)
    cands = {}
    if isf(_X293(ctx)):
        from modops_conflicts import ordered_mods
        ordered = ordered_mods(ctx.profile_dir)
        sources = [n for n in sources if cfnin(n, cfs(ordered))]
    else:
        ordered = names(sorted((p for p in mods_dir.iterdir() if isd(p) and nsym(p)))) if isd(mods_dir) else []
    skip = ('', gcf(body, 'output_mod'))
    for name in sources + [n for n in ordered if isd(mods_dir / n / 'CalienteTools/BodySlide')]:
        if (key := cf(name)) not in skip and nrm(OUTPUT_RE, name) and isd(mods_dir / name):
            cands.setdefault(key, name)
    for mod in lvals(cands):
        mp = _xml_names((root := mods_dir / mod / 'CalienteTools/BodySlide') / 'SliderPresets', 'Preset')
        mg = _xml_names(root / 'SliderGroups', 'Group')
        ms = _xml_names(root / 'SliderSets', 'SliderSet', pattern='*.osp')
        presets += mp
        groups += mg
        if cfin(mod, base_keys) or (is_himbo(mod, *(s for pair in mp + mg + ms for s in pair)) and any((isd((d := (root / part))) and any(d.iterdir()) for part in BODYSLIDE_TREE_PARTS))):
            discovered.append(mod)
    disc_cf = cfs(discovered)
    for name in src_mods:
        if cfnin(name, disc_cf):
            discovered.insert(0, name)
    pnames = plks(presets, 1)
    h_presets = [n for f, n in presets if is_himbo(f, n)]
    chosen, source = (*((_X441(m), 'config') for cfg in _QT2 if (m := _QR107.search(_tx('', rtext, mods_dir / body['tool_mod']
        / 'CalienteTools/BodySlide' / cfg))) and _X441(m) in pnames and is_himbo(m[1])), *((val['preset'],
        'output-metadata') for rec in sorted((mods_dir / body['output_mod']).glob('.modops-bodyslide-*.json')) if is_dict((val := read_json_or(rec,
        None))) and gin(val, 'preset', h_presets)), *((n, 'documented-default') for wanted in himbo.get('preset_preferences',
        ['HIMBO']) for n in h_presets if cfeq(n, cf(wanted))), *((n, 'first-himbo-preset') for n in h_presets), _QT108)[0]
    wanted_groups = sorted({n for _, n in groups if is_himbo(n)})
    named = smap(cf, gt(himbo, 'groups'))
    return st_r('NOT_APPLICABLE',
        'HIMBO ships no KSA or named group') if himbo.get('ksa_only') and (not (wanted_groups := [n for n in wanted_groups if _QR9016.search(n) or cfin(n,
        named)])) else st_r('UNRESOLVED',
        'no HIMBO preset or group in the source mods') if not chosen or not wanted_groups else mk('status preset groups source source_mods', 'OK', chosen,
        wanted_groups, source, discovered)

def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    if ndict(himbo) or ng(himbo, 'enabled'):
        return {'status': 'DISABLED'}
    if vne((picked := resolve_himbo(ctx, body, himbo)), 'status', 'OK'):
        return {'status': 'NOT_APPLICABLE' if veq(picked, 'status', 'NOT_APPLICABLE') else 'UNVERIFIED', 'reason': picked['reason']}
    chosen = pick_k(picked, _QT1)
    try:
        res = run_bodyslide(ctx, {**body, **chosen, 'source_mods': picked['source_mods'], 'merge_missing': True, 'receipt': himbo.get('receipt', '.modops-bodyslide-additions-himbo.json')}, execute=True, publish=True, runner=runner)
    except ValueError as exc:
        return _unverified(str(exc))
    return {**res, **chosen, 'source': picked['source']}

def grass_after_verify(ctx, scale, hooks, *, grass_precache, fingerprint):
    if not gf(scale, 'grass_precache'):
        return {'status': 'DISABLED'}
    state = read_state((state_path := pf(ctx, 'modops-grass-auto.json')))
    try:
        cur = _X17(grass_precache(ctx, execute=False))
    except Exception as exc:
        return mk('status reason error', 'SKIPPED', (msg := _err(exc)), msg)
    if cur in GRASS_READY:
        return {'status': 'CURRENT', 'cache': cur}
    if cur not in _QT0:
        return {'status': 'SKIPPED', 'reason': str(cur)}
    budget = gi(scale, 'grass_timeout_seconds', 10800)
    if (previous := (_X17(state) if _X308(state, fingerprint) else None)) == 'FAILED' and gi0(state, 'budget_seconds') >= budget:
        return {'status': 'ALREADY_TRIED', 'previous': 'FAILED'}
    res = {'fingerprint': fingerprint, 'budget_seconds': budget, **({'retry_of_done': cur} if previous == 'DONE' else {})}
    try:
        guard(hooks, 'grass precache', idle_wait_seconds=gi(scale, 'grass_idle_wait_seconds', 1800))
        upd_k(res, 'status cache', 'DONE', _X17(grass_precache(ctx, execute=True, timeout_seconds=budget)))
    except Exception as exc:
        upd_k(res, 'status error', 'FAILED', _err(exc))
        if nrx(_rul_BLAMES_INPUTS, res['error']):
            return res
    write_state(state_path, res)
    return res
