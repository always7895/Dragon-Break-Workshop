import base64
from modops_shared import use_shared
use_shared(globals(), 'toolpins_c')
from modops_tool_engine import load_tool_registry, manifest

class ToolPinError(ValueError):
    """A tool executable or its runtime does not match the pin table."""
TOOL_PINS = {k: manifest(k)['pin'] for k in _QT100} | {'xedit': manifest('xedit_check')['pin']}
for _opt in ("bsarch", "texconv"):
    if isf(REPO_ROOT / f'config/tools/{_opt}.json') and 'pin' in (_md := manifest(_opt)):
        chk(bool(_md['pin'].get('sha256')), f'empty sha256 pin for {_opt}', ToolPinError)
        TOOL_PINS[_opt] = _md['pin']
_INLINE = {tid: {'dotnet': None, **e['pin']} for tid, e in load_tool_registry().items() if e['enabled'] and 'pin' in e}
if (clash := (set(_INLINE) & set(TOOL_PINS))):
    raise ToolPinError(f'tool registry redefines pinned tools: {sorted(clash)}')
TOOL_PINS.update(_INLINE)
_DN = _jl(
    '{"wg":{"Microsoft.NETCore.App":"Microsoft.DotNet.Runtime",'
    '"Microsoft.WindowsDesktop.App":"Microsoft.DotNet.DesktopRuntime",'
    '"Microsoft.AspNetCore.App":"Microsoft.DotNet.AspNetCore"},'
    '"pr":{"Microsoft.NETCore.App":".NET Runtime",'
    '"Microsoft.WindowsDesktop.App":".NET Desktop Runtime",'
    '"Microsoft.AspNetCore.App":"ASP.NET Core Runtime"},'
    '"rf":{"disable":5,"latestpatch":2,"minor":1,"latestminor":1,"major":0,"latestmajor":0}}'
)
_DOTNET_WINGET, _DOTNET_PRODUCT = gv(_DN, 'wg pr')
ROLL_FORWARD = _QT101

def _pin(name):
    chk(name in TOOL_PINS, f'no tool pin named {name!r}', ToolPinError)
    return TOOL_PINS[name]

def is_pinned(name, sha256):
    return sha256 in _pin(name)['sha256']

def matches(name, path):
    return isf(path) and is_pinned(name, hash_file(path))

def require(name, path, *, origin=None):
    lbl, ver, src, shas = gv(_pin(name), 'label version source sha256')
    path = Path(path)
    where = f' ({origin})' if origin else ''
    ban(nisf(path), '{}{}: {} is not a file; install {} {} from {}'.format(lbl, where, path, lbl, ver, src), ToolPinError)
    chk(is_pinned(name, (actual := hash_file(path))),
        '{}{}: {} has SHA-256 {}, which is not a pinned build; expected {} {} from {} (SHA-256 {})'.format(
            lbl, where, path, actual, lbl, ver, src, ' or '.join(shas)), ToolPinError)
    return path

def env_override(name, environ=None):
    return require(name, Path(val), origin=f'{var} override') if (var := gstr(_pin(name), 'env')) and (val := nn(environ, _env).get(var)) else None

def _version_key(text):
    core, _, pre = str(text).partition('-')
    return (*(lmap(int, _QR102.findall(core)[:3]) + [0, 0, 0])[:3], 0 if pre else 1, tuple(((0, int(i), '') if i.isdigit() else (1, 0,
        i) for i in pre.split('.'))) if pre else ())

def roll_forward_accepts(policy, requested, candidate):
    want = _version_key(requested)
    have = _version_key(candidate)
    if ('-' in str(candidate) and '-' not in str(requested)) or have < want:
        return False
    chk((width := _DN['rf'].get(cf(policy))) is not None, 'unknown rollForward {!r}; expected one of {}'.format(policy, jc(ROLL_FORWARD)), ToolPinError)
    return have[:width] == want[:width]

def registered_install_location():
    try:
        import winreg
    except ImportError:
        return
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\dotnet\\Setup\\InstalledVersions\\x64', 0, winreg.KEY_READ | view) as key:
                val, kind = winreg.QueryValueEx(key, 'InstallLocation')
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and is_text(val) and val.strip():
                return os.path.expandvars(val.strip())
        except OSError:
            continue
    return

def dotnet_roots(environ=None):
    environ = nn(environ, _env)
    found = {}
    for val in (environ.get('DOTNET_ROOT'), registered_install_location(), str(Path(environ.get('ProgramFiles', 'C:\\Program Files'), 'dotnet'))):
        if val:
            found.setdefault(_op_nc(os.path.realpath(val)), Path(val))
    return lvals(found)

def _subdirs(path):
    return try_or(lambda: lflt(isd, path.iterdir()), [], OSError)

def installed_frameworks(roots):
    found = {}
    for folder in (p for root in roots for p in _subdirs(Path(root, 'shared'))):
        sdl(found, folder.name).extend(map(ag('name'), _subdirs(folder)))
    return found

def required_frameworks(runtimeconfig):
    try:
        opts = read_json(runtimeconfig)['runtimeOptions']
    except _E_OVKT as exc:
        raise ToolPinError('{}: unreadable runtimeconfig.json ({})'.format(runtimeconfig, ename(exc))) from None
    default = opts.get('rollForward', 'Minor')
    valid_rf = cfs(ROLL_FORWARD)
    out = []
    for row in [*glist(opts, 'frameworks'), *([opts['framework']] if gt_d(opts, 'framework') else ())]:
        chk(is_dict(row) and gt_s(row, 'name') and gt_s(row, 'version'), f'{runtimeconfig}: malformed framework entry', ToolPinError)
        ban(ntext((policy := row.get('rollForward', default))) or cfnin(policy, valid_rf), f'{runtimeconfig}: unknown rollForward {policy!r}', ToolPinError)
        ap(out, row['name'], row['version'], policy)
    return out

def _later(policy, version):
    major, minor = _version_key(version)[:2]
    p = cf(policy)
    return 'exactly this version' if p == 'disable' else 'or a later {}.{}.x'.format(major, minor) if p == 'latestpatch' else (
        f'or a later {major}.x' if p in ('minor', 'latestminor') else 'or any later version')

def check_dotnet(name, exe, *, environ=None):
    lbl, ver, src, need = gg(_pin(name), 'label version source dotnet')
    if not need:
        return {'tool': name, 'dotnet': 'NOT_REQUIRED'}
    base = (exe := Path(exe)).parent
    if veq(need, 'kind', 'bundled'):
        missing = [rel for rel in gl(need, 'files') if nisf(base / rel)]
        if (cfg := need.get('runtimeconfig')):
            try:
                if ng(read_json(base / cfg)['runtimeOptions'], 'includedFrameworks'):
                    missing.append(cfg + ' (not self-contained)')
            except _E_OVKT:
                missing.append(cfg)
        ban(missing, '{} {} ships its own .NET runtime, but {} is missing beside {}; reinstall {} {} from {}'.format(
            lbl, ver, jc(missing), exe, lbl, ver, src), ToolPinError)
        return {'tool': name, 'dotnet': 'BUNDLED'}
    ban(vne(need, 'kind', 'framework'), f"{name}: unknown dotnet kind {need['kind']!r}", ToolPinError)
    installed = installed_frameworks(dotnet_roots(environ))
    rows = []
    for fw, rver, policy in required_frameworks(base / need['runtimeconfig']):
        if not (fits := sk((v for v in gl(installed, fw) if roll_forward_accepts(policy, rver, v)), _version_key)):
            mj = _version_key(rver)[0]
            raise ToolPinError(f"{lbl} {ver} needs {fw} {rver} ({_later(policy, rver)}, rollForward {policy}), which is not installed; "
                f"download the {_DOTNET_PRODUCT.get(fw, fw)} {mj}.0 Windows x64 installer from https://dotnet.microsoft.com/download/dotnet/{mj}.0 and run it"
                + (f" (or: winget install {wg}.{mj})" if (wg := _DOTNET_WINGET.get(fw)) else "") + ", then run go again")
        ap_d(rows, 'framework requested roll_forward found', fw, rver, policy, fits[-1])
    return {'tool': name, 'dotnet': 'FRAMEWORK', 'frameworks': rows}
REGISTRY = load_tool_registry()
LISTS = manifest('loot')['lists']
STATE = 'tool-pins.json'
SOURCES = {t: e['source'] for t, e in REGISTRY.items() if e['enabled'] and 'asset' in e['source']} | LISTS
_SHIPPED = _deepcopy((SOURCES, TOOL_PINS))
_raised = False

def _state(tools):
    return {'raised': {}, 'refused': {}, **(d if is_dict((d := read_json_or(Path(tools, STATE), {}))) else {})}

def _save(ctx, state):
    write_json(tl_p(ctx, STATE), state)
    apply(ctx.tools)

def pin_id(tid):
    return tid if tid in TOOL_PINS else sub2(REGISTRY, tid, 'manifest') if tid in REGISTRY else 'loot'

def _name(tid):
    return sub2(REGISTRY, tid, 'label') if tid in REGISTRY else f'LOOT {tid}'

def _tag(src):
    return src.get('tag') or src['commit'][:12]

def apply(tools):
    global _raised
    if not ((rows := _state(tools)['raised']) or _raised):
        return
    newer = __import__('modops').version_newer
    _raised = bool(rows)
    for live, shipped in zip((SOURCES, TOOL_PINS), _SHIPPED):
        for key, value in shipped.items():
            live[key].clear()
            vupd(live, key, _deepcopy(value))
    for tid, row in rows.items():
        if tid in LISTS and newer(sub2(row, 'source', 'pinned'), sub2(LISTS, tid, 'pinned')):
            vupd(LISTS, tid, row['source'])
        elif tid in REGISTRY and newer(sub2(row, 'pin', 'version'), sub2(TOOL_PINS, pin_id(tid), 'version')):
            vupd(TOOL_PINS, pin_id(tid), row['pin'])
            gd(SOURCES, tid).update(gd(row, 'source'))

def _newest(src):
    import modops
    if not modops.version_newer((tag := modops.github_latest(src['repo'])), src['tag']):
        return
    asset = modops.github_asset(src['repo'], tag, src['asset'].replace((old := src['tag'].lstrip('v')), (new := tag.lstrip('v'))).replace(old.replace('.',
        ''), new.replace('.', '')))
    return mku(src, 'tag asset sha256', tag, asset['name'], asset['sha256'])

def _try_out(ctx, tid, folder, version, page):
    import modops, modops_selfupdate
    pid = pin_id(tid)
    exe_n = sub2(REGISTRY, tid, 'exe')
    ban((bad := f'{len(exes)} files named {exe_n}' if lne((exes := list(folder.rglob(exe_n))), 1) else modops_selfupdate.defender_hit(folder, _name(tid))),
        bad, ToolPinError)
    modops.with_dotnet(ctx, modops.require_tool_dotnet, pid, (_c0 := exes[0]))
    with _TempDir(prefix='modops-trial-') as tmp:
        for step in gt(manifest(pid), 'trial'):
            said = dec_r(run_hidden([str(_c0), *(a.replace('{exe}', str(_c0)) for a in step['argv'])], cwd=tmp, timeout=120,
                text=False).stdout).replace('\r', '')
            chk(_rsearch(step['says'].replace('{tag}', _resc(version)), said), 'unexpected answer to {}: {}'.format(j1(step['argv']), said[-200:]),
                ToolPinError)
    return mku(TOOL_PINS[pid], 'version source sha256', version, page, {hash_file(_c0): f'{_c0.name} {version}'})

def _rule(tid):
    return nx((n for n, rule in __import__('modops_rules').RULES.items() if pin_id(tid) in gt(rule, 'pins')))

def renew(ctx):
    import modops
    for tid, src in [(t, dict(s)) for t, s in SOURCES.items()]:
        state = _state(ctx.tools)
        try:
            if tid in LISTS:
                import modops_bashtags
                api = f"{modops.GITHUB_API}/repos/{src['repo']}/"
                name = src['path'].rpartition('/')[2]
                if (commit := (heads := {b['name']: sub2(b, 'commit', 'sha') for b in modops.request_json(api + 'branches?per_page=100')
                    if _rfull('v[\\d.]+', b['name']) and not modops.version_newer(b['name'], sub2(SOURCES, 'loot', 'tag'))})[(branch := max(heads,
                    key=modops.version_key))]) == src['commit']: continue
                data = base64.b64decode(modops.request_json(f"{api}git/blobs/{(stated := next(f['sha']
                        for f in modops.request_json(f'{api}contents?ref={commit}') if veq(f, 'name', name)))}")['content'])
                ban(hashlib.sha1(b'blob %d\x00' % len(data) + data).hexdigest() != stated, f'{name}: hash mismatch')
                modops_bashtags.parse_yaml(dec_s(data))
                new = mku(src, 'branch commit pinned sha256 url', branch, commit, str(_date_cls.today()), sha256_bytes(data),
                    f"https://raw.githubusercontent.com/{src['repo']}/{commit}/{name}")
            else:
                new = _newest(src)
            if not new or _tag(new) in gt(state['refused'], tid):
                continue
            row = {'source': new, 'before': vget(state, 'raised', tid), 'on_trial': bool(_rule(tid))}
            if tid not in LISTS:
                row['pin'] = _try_out(ctx, tid, modops.fetch_tool(ctx, pin_id(tid), new), new['tag'],
                    'https://github.com/{}/releases/tag/{}'.format(new['repo'], new['tag']))
            else:
                unlink_ok((path := tl_p(ctx, 'loot-data', new['path'])))
                modops.download_verified(new['url'], path, new['sha256'])
        except (ToolPinError, subprocess.SubprocessError) as exc:
            push(state['refused'], tid, _tag(new))
            rm_tree(tl_p(ctx, pin_id(tid), new['sha256'][:12]))
            pfm('[tools] {} {} 試跑沒有通過，繼續用 {}：{}', _name(tid), _tag(new), _tag(src), exc)
        except (modops.ModopsError, OSError, ValueError, KeyError, StopIteration) as exc:
            pfm('[tools] {}：這次查不到或拿不到新版，下週再試（{}: {}）', _name(tid), ename(exc), exc)
        else:
            state['raised'][tid] = pfm('[tools] {}：{} -> {}', _name(tid), _tag(src), _tag(new)) or row
        _save(ctx, state)

def adopt(ctx, entry):
    folder = ent_dir(ctx, entry)
    for tid in (t for t, e in REGISTRY.items() if gmid(entry) and geq(e['source'], 'modid', entry['modid']) and 'manifest' in e and t not in SOURCES):
        pid = pin_id(tid)
        if any((matches(pid, p) for p in folder.rglob(sub2(REGISTRY, tid, 'exe')))):
            continue
        pin = _try_out(ctx, tid, folder, entry['version'], f"https://www.nexusmods.com/skyrimspecialedition/mods/{entry['modid']}")
        (state := _state(ctx.tools))['raised'][tid] = {'pin': {**pin, 'sha256': {**sub2(TOOL_PINS, pid, 'sha256'), **pin['sha256']}}}
        _save(ctx, state)

def settle(ctx):
    from modops_rules import RULES, pending
    ran = {k: sub2(v, -1, 'reason') for k, v in gmit(ga(ctx, '_go_report') or {}, 'tools') if veq(v[-1], 'decision', 'RAN')}
    raised = (state := _state(ctx.tools))['raised']
    trial = {t: r for t, row in raised.items() if row.get('on_trial') and vin(RULES[(r := _rule(t))], 'label', ran)}
    try:
        due = pending(ctx) if trial else {}
        for tid, rule in trial.items():
            row = raised.pop(tid)
            pid = pin_id(tid)
            folder = tl_p(ctx, pid)
            if (good := ('no PASS' not in ran['LOOT'] if rule == 'loot' else rule not in due)):
                raised[tid] = pick_in(row, _QT104)
            else:
                push(state['refused'], tid, _tag(row['source']))
                rm_tree(folder / sub2(row, 'source', 'sha256')[:12])
                if row['before']:
                    raised[tid] = row['before']
            print('[tools] {} {} 實際執行'.format(_name(tid), _tag(row['source'])) + ('成功，之後都用這一版' if good else '沒有成功，已換回前一版，不再使用這一版'))
            _save(ctx, state)
            for old in set(folder.glob('*/')) - used if (used := {d for d in folder.glob('*/') if tid in REGISTRY and any((matches(pid,
                p) for p in d.rglob(sub2(REGISTRY, tid, 'exe'))))}) else ():
                rm_tree(old)
    except (OSError, ValueError, KeyError, RuntimeError):
        pass
