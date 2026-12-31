from modops_stability import _process_image_path, _try, _windows_process_api, mo2_dialog_guard
from modops_tool_engine import manifest
import ctypes, filecmp
from modops_shared import use_shared, wapi
use_shared(globals(), 'gui_run_c')
from modops_win32 import dll as wdll

class AutogenError(RuntimeError):
    ui_tree = None
sha256_text = sha256_json

def _ae(cond, msg):
    ban(cond, msg, AutogenError)

def default_fetch_json(url, timeout=3):
    import modops_net
    return _jl(dec_u(modops_net.loopback_get(url, timeout=timeout)))

def _re_m(pattern):
    return _rc(pattern, _RM) if pattern else None

class Hooks:

    def __init__(self, *, now=mono, sleep=time.sleep, fetch_json=default_fetch_json, lease=None, launch=None, uia=None, terminate=None,
        read_text=None, pick=None, finish=None):
        upd_k(self.__dict__, 'now sleep fetch_json finish lease launch uia pick terminate read_text', now, sleep, fetch_json, finish
            or close_finished, lease or require_desktop_lease, launch, uia, pick or (lambda exe, what,
            timeout, **kw: (set_grass_lod if is_dict(what) else pick_worldspaces)(exe, what, timeout, **kw)), terminate or (lambda pid: terminate_tree(pid,
            runner=subprocess.run)), read_text or (lambda path: _try(lambda: rtext(Path(path)), '', OSError)))

def comfy_idle(fetch_json, url=COMFY_QUEUE_URL):
    try:
        queue = fetch_json(url)
    except _E_OV:
        return _QT100
    if ndict(queue):
        return _QT101
    pending = glist(queue, 'queue_pending')
    return (False, 'ComfyUI busy: {} running, {} pending'.format(len(running), len(pending))) if (running := glist(queue,
            'queue_running')) or pending else _QT102

def guard(hooks, label, *, idle_wait_seconds=0, poll_seconds=15):
    hooks.lease(label)
    deadline = hooks.now() + max(0, idle_wait_seconds)
    while True:
        idle, reason = comfy_idle(hooks.fetch_json)
        if idle:
            return reason
        _ae(hooks.now() >= deadline, 'GPU_BUSY: {}: {}'.format(label, reason))
        hooks.sleep(poll_seconds)
        hooks.lease(label)

def _read_log_candidate(hooks, log_path):
    return '' if not (target := (log_path() if callable(log_path) else log_path)) else jn((hooks.read_text(p)
            for p in target if p)) if is_seq(target) else hooks.read_text(target)

def wait_for_log(hooks, log_path, success, failure, deadline, *, poll_seconds=5, process=None, dialog=None):
    ok = _re_m(success)
    bad = _re_m(failure)
    next_dialog = hooks.now()
    while True:
        text = _read_log_candidate(hooks, log_path)
        if bad is not None and bad.search(text):
            return 'FAILURE'
        if ok is not None and ok.search(text):
            return 'SUCCESS'
        if process is not None and process.poll() is not None:
            return 'EXITED'
        if dialog is not None and hooks.now() >= next_dialog:
            next_dialog = hooks.now() + DIALOG_POLL_SECONDS
            if dialog():
                return 'DIALOG'
        if hooks.now() >= deadline:
            return 'TIMEOUT'
        hooks.sleep(poll_seconds)
COMPLETION_DIALOGS = {t: {k: tuple(v) if k == 'buttons' else v for k, v in vit(manifest(t), 'completion_dialog')} for t in _QT2}

def completion_button(tool, text):
    if not (spec := tool.get('completion_dialog')) or not text:
        return ''
    head, _, tail = str(text).partition(' [buttons: ')
    if new(tail, ']') or not _rsearch(spec['instruction_regex'], head.split(' | ')[0]):
        return ''
    present = {scf(n): n.strip() for n in tail[:-1].split(', ')}
    return next((present[cf(w)] for w in spec['buttons'] if nrx(_UNSAFE_BUTTON, w) and cfin(w, present)), '')

def log_confirms_completion(hooks, tool, *, attempts=3, pause=2, prompt=''):
    ok = _re_m(tool.get('success_regex'))
    bad = _re_m(tool.get('failure_regex'))
    for i in range(attempts):
        text = _read_log_candidate(hooks, tool['log_path'])
        if bad is not None and bad.search(text):
            return False
        if ok is not None and ok.search(text):
            return True
        if not text.strip():
            if (proof := g2(tool, 'completion_dialog', 'proof_regex')) and _rsearch(proof, str(prompt)) or (callable(tool.get('completion_ready'))
                and tool['completion_ready']()):
                return True
        if i + 1 < attempts:
            hooks.sleep(pause)
    return False

def run_ui(hooks, spec, label):
    if ndict((result := hooks.uia.run(spec))) or ng(result, 'ok'):
        err = AutogenError('UI_STEP_FAILED: {}: {}'.format(label, vget(failed, 0, 'error') if (failed := [s for s in gl(result or {}, 'steps') if ng(s,
                'ok')]) else 'no result'))
        err.ui_tree = normalize_ui_tree(og(result, 'tree'))
        raise err
    return result

def normalize_ui_tree(tree, limit=500):
    rows = []
    stack = [tree]
    while stack and llt(rows, limit):
        if is_seq((item := stack.pop(0))):
            stack = list(item) + stack
        elif is_dict(item):
            rows.append({str(k): v for k, v in item.items()})
    return rows

def _wait_process_exit(proc, timeout_seconds):
    if proc is None or proc.poll() is not None:
        return True
    if not callable((wait_fn := ga(proc, 'wait'))):
        return False
    try:
        wait_fn(timeout=max(1, int(timeout_seconds)))
    except _SubTimeout:
        return proc.poll() is not None
    return proc.poll() is not None

def set_aside_old_log(log_path):
    if nis(log_path, (str, os.PathLike)) or not str(log_path) or nisf((path := Path(log_path))):
        return ''
    aside = path.with_name(f'{path.stem}.prev{path.suffix}')
    for old in path.parent.glob(f'{path.stem}.prev*{path.suffix}'):
        if old != aside:
            _try(old.unlink, None, OSError)
    try:
        os.replace(path, aside)
        return str(aside)
    except OSError as exc:
        if exi(path):
            raise AutogenError('LOG_NOT_SET_ASIDE: {}: {}'.format(path, ename(exc))) from exc
        return ''

def check_switches(tool):
    if (allowed := tool.get('allowed_switches')) is None:
        return
    for arg in gl(tool, 'args'):
        _ae(nany((_rfull(p, str(arg)) for p in allowed)), 'UNSUPPORTED_SWITCH: {}: {}'.format(tool['label'], arg))

def check_final_log(hooks, tool, *, attempts=3, pause=2):
    if not (spec := tool.get('final_log')):
        return []
    bad = _re_m(spec.get('errors'))
    fail = _re_m(tool.get('failure_regex'))
    missing = (req := list(gt(spec, 'required')))
    for i in range(attempts):
        text = _read_log_candidate(hooks, tool['log_path'])
        _ae((hit := ((bad.search(text) if bad else None) or (fail.search(text) if fail else None))),
            'LOG_ERROR: {}: {}'.format(tool['label'], hit and _X440(hit)[:300]))
        if not (missing := [p for p in req if not _rsearch(p, text, _RM)]):
            return req
        if i + 1 < attempts:
            hooks.sleep(pause)
    raise AutogenError('LOG_INCOMPLETE: {}: missing {}'.format(tool['label'], missing[0]))

class Form:

    def __init__(self, exe, cls, timeout, u=None, image=None):
        from ctypes import wintypes as W
        upd_k(self.__dict__, 'u W kids image', u or wdll('user32'), W, {}, image)
        end = mono() + timeout
        while not (form := self.call('FindWindowW', W.HWND, (W.LPCWSTR, W.LPCWSTR), cls, None)) or not self.call('IsWindowVisible', W.BOOL, (W.HWND,),
            form) or self.owner(form) != pres(exe):
            _ae(mono() >= end, 'UI_STEP_FAILED: {}: its window {} did not open'.format(pstem(exe), cls))
            time.sleep(1)

        def add(h, _):
            self.call('GetClassNameW', _cint, (W.HWND, W.LPWSTR, _cint), h, (buf := _cub(100)), 100)
            return push(self.kids, buf.value, h) or True
        self.top = form
        self.call('EnumChildWindows', W.BOOL, (W.HWND, (proto := ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)), W.LPARAM), form, proto(add), 0)

    def call(self, name, res, args, *values):
        return wapi(self.u, name, res, *args)(*values)

    def send(self, h, msg, w=0, l=None, name='SendMessageW'):
        return self.call(name, ctypes.c_ssize_t, (self.W.HWND, self.W.UINT, ctypes.c_size_t, _cvp), h, msg, w, l)

    def text(self, h, msg=13, w=300):
        self.send(h, msg, w, (buf := _cub(300)))
        return buf.value

    def holds(self, h, words):
        W = self.W

        def ask(msg, w, buf=None):
            self.call('SendMessageTimeoutW', ctypes.c_ssize_t, (W.HWND, W.UINT, ctypes.c_size_t, _cvp, W.UINT, W.UINT,
                _cptr(ctypes.c_size_t)), h, msg, w, buf, 2, 5000, _byref((n := ctypes.c_size_t())))
            return n.value
        ask(13, (size := (ask(14, 0) + 1)), (buf := _cub(size)))
        return any((words.encode(code) in ctypes.string_at(buf, 2 * size) for code in _QT1))

    def owner(self, h):
        self.call('GetWindowThreadProcessId', (W := self.W).DWORD, (W.HWND, _cptr(W.DWORD)), h, _byref((pid := W.DWORD())))
        if self.image:
            return self.image(pid.value)
        if not (process := (k := _windows_process_api()).OpenProcess(4096, False, pid.value)):
            return
        try:
            return _process_image_path(k, process)
        finally:
            k.CloseHandle(process)

    def find(self, caption, cls='TButton'):
        _ae(not (hits := [h for h in gt(self.kids, cls) if self.text(h).replace('&', '') == caption]) or not self.call('IsWindowEnabled', self.W.BOOL,
            (self.W.HWND,), hits[0]), f'UI_STEP_FAILED: {caption} is not offered')
        return hits[0]

    def click(self, h):
        self.send(h, 245, name='PostMessageW')

def tick_worldspaces(form, first, only=None):
    box = sub2(form.kids, 'TCheckListBox', 0)
    names = [form.text(box, 393, i) for i in range(form.send(box, 395))]
    want = None if only is None else cfs(only)
    hits = {i for i, txt in enumerate(names) if (toks := txt.split()) and cfin(toks[0], want)} if want is not None else None
    if want is not None and not hits:
        return []
    for i in range(len(names)):
        if (i >= first) if want is None else ((i in hits) != (i < first)):
            form.send(box, 390, i)
            form.send(box, 258, 32)
    return names

def pick_worldspaces(exe, worlds, timeout, *, only=None, **api):
    names = tick_worldspaces((form := Form(exe, 'TfrmLODGen', timeout, **api)), 1, only=only)
    if only is not None and not names:
        form.send(form.top, 16, name='PostMessageW')
        return []
    _ae((absent := [w for w in worlds if nany((n.startswith(w + ' ') for n in names))]),
        f'UI_STEP_FAILED: xlodgen: worldspace not listed: {jc(absent)}')
    form.click(form.find('Generate'))
    return names

def close_finished(exe, **api):
    try:
        form = Form(exe, 'TfrmMain', 0, **api)
    except AutogenError:
        return
    if any((form.holds(h, 'LOD generation done.') for h in gt(form.kids, 'TMemo'))):
        form.send(form.top, 16, name='PostMessageW')

def set_grass_lod(exe, want, timeout, *, sleep=time.sleep, **api):
    (form := Form(exe, 'TfrmDynDOLODAdvanced', max(timeout, 1800), **api)).click(form.find(want['preset']))
    sleep(5)
    tick_worldspaces(form, 0)
    if form.send((box := form.find('Grass LOD', 'TCheckBox')), 240) != 1:
        form.click(box)

    def place(h):
        form.call('GetWindowRect', form.W.BOOL, (form.W.HWND, _cvp), h, _byref((r := form.W.RECT())))
        return (r.top, r.left)
    mt, ml = sub2((combos := {h: (place(h), [form.text(h, 328, i).rstrip('%') for i in range(form.send(h, 326))]) for h in form.kids['TComboBox']}), (mode := next((h for h, (_, items) in combos.items() if items == ['1', '2']))), 0)
    for h, value in ((mode, want['mode']), (max((h for h, ((top, left), _) in combos.items() if top == mt and left < ml), key=lambda h: sub2(combos, h, 0)[1]), want['density'])):
        _ae((sv := str(value)) not in (its := sub2(combos, h, 1)), 'UI_STEP_FAILED: grass LOD value %s is not offered' % sv)
        form.send(h, 334, its.index(sv))
        form.send(form.call('GetParent', form.W.HWND, (form.W.HWND,), h), 273, 1 << 16 | form.call('GetDlgCtrlID', _cint, (form.W.HWND,), h) & 65535, h)
    form.click(form.find('OK'))

def run_gui_tool(hooks, tool, *, evidence_path):
    label = tool['label']
    deadline = (started := hooks.now()) + int((_c0 := tool.get)('timeout_seconds', 3600))
    exit_wait = int(_c0('exit_wait_seconds', 60))
    evidence = {'tool': label, 'status': 'RUNNING', 'args': list(gl(tool, 'args'))}
    proc = None
    try:
        check_switches(tool)
        evidence['guard'] = guard(hooks, label, idle_wait_seconds=gi0(tool, 'idle_wait_seconds'))
        _ae(hooks.launch is None, f'NO_LAUNCHER: {label}')
        evidence['old_log'] = set_aside_old_log(_c0('log_path'))
        proc = hooks.launch(tool['exe'], list(gl(tool, 'args')))
        with mo2_dialog_guard(proc):
            base = {'process': gs(tool, 'process'), 'title_regex': gs(tool, 'title_regex'), 'timeout': int(_c0('ui_timeout_seconds', 120))}
            if _c0('error_pane'):
                base['error_pane'] = tool['error_pane']
            if is_int(ga(proc, 'pid')) and proc.pid > 0:
                base['root_pid'] = proc.pid

            def ui(steps, tag, b=base):
                return run_ui(hooks, {**b, 'steps': steps}, f'{label} {tag}')
            ui([{'op': 'wait_window'}, *gl(tool, 'setup_steps'), *gl(tool, 'start_steps')], 'start')
            if (what := (_c0('worlds') or _c0('grass'))):
                only = _c0('only_worlds') if ndict(what) else None
                if hooks.pick(tool['exe'], what, base['timeout'], **({'only': only} if only else {})) == [] and only:
                    if callable(ga(proc, 'wait')) and not _wait_process_exit(proc, min(15, exit_wait)):
                        hooks.terminate(proc.pid)
                    upd_k(evidence, 'status skipped_worlds', 'SUCCESS', True)
                    return evidence
            seen = []
            dialog = (lambda: seen.append(t) or t if (t := _try(lambda: probe(dict(base)), '', Exception)) else '') if callable((probe := ga(hooks.uia,
                'dialog'))) else None
            outcome = wait_for_log(hooks, tool['log_path'], _c0('success_regex'), _c0('failure_regex'), deadline, process=proc,
                poll_seconds=int(_c0('poll_seconds', 5)), dialog=((lambda: (hooks.finish(tool['exe']), dialog and dialog())[1]) if _c0('worlds') else dialog))
            if outcome == 'EXITED' and _c0('worlds') and log_confirms_completion(hooks, tool):
                outcome = 'SUCCESS'
            evidence['log_outcome'] = outcome
            clicked = ''

            def answer_completion(text):
                if not (button := completion_button(tool, text)) or not log_confirms_completion(hooks, tool,
                    prompt=str(text).partition(' [buttons: ')[0].split(' | ')[0]):
                    return ''
                evidence['completion_dialog'] = {'text': text, 'clicked': button}
                hooks.lease(label + ' completion')
                ui([{'op': 'click', 'name': button, 'timeout': 30}], 'completion', {k: v for k, v in base.items() if k != 'error_pane'})
                return button
            if outcome == 'DIALOG':
                if not (clicked := answer_completion(seen[-1])):
                    evidence['dialog'] = seen[-1]
                    raise AutogenError('TOOL_DIALOG: {}: {}'.format(label, seen[-1]))
            elif outcome != 'SUCCESS':
                raise AutogenError('GENERATION_{}: {}'.format(outcome, label))
            elif callable(probe) and (late := _try(lambda: probe(dict(base)) or '', '', Exception)):
                clicked = answer_completion(late)
            if not clicked and _c0('finish_steps'):
                hooks.lease(label + ' finish')
                ui(list(gl(tool, 'finish_steps')), 'finish')
            if callable(ga(proc, 'wait')) and not _wait_process_exit(proc, exit_wait):
                hooks.terminate(proc.pid)
                _wait_process_exit(proc, min(15, exit_wait))
                raise AutogenError('EXIT_TIMEOUT: %s: process did not exit after finish' % label)
            evidence['exit_code'] = code = proc.poll() if proc is not None else None
            _ae(is_int(code) and code, 'TOOL_EXIT_CODE: {}: {}'.format(label, code))
            upd_k(evidence, 'final_log status', check_final_log(hooks, tool), 'SUCCESS')
            return evidence
    except AutogenError as exc:
        upd_k(evidence, 'status error', 'FAILED', str(exc))
        if ga(exc, 'ui_tree'):
            evidence['ui_tree'] = exc.ui_tree
        raise
    finally:
        if proc is not None and proc.poll() is None and vne(evidence, 'status', 'SUCCESS'):
            hooks.terminate(proc.pid)
            _wait_process_exit(proc, exit_wait)
        evidence['seconds'] = r1(hooks.now() - started)
        _try(lambda: write_json(Path(evidence_path), evidence, indent=1), None, OSError)

def _tree_hashes(root, *, ctx=None):
    if (cp := m2(ctx, 'modops/tool-inputs/stat-hashes.marshal') if ctx is not None and _X134(ctx) else None):
        hash_cache(cp)
    paths = lflt(isf, sorted(grglob(root)))
    out = {relp(p, root): h for p, h in zip(paths, hash_files_many(paths))}
    if cp and _X358(ctx):
        hash_cache(cp, save=True)
    return out

def _retry_replace(src, dst):
    for wait in _QT0:
        try:
            return os.replace(src, dst) is None
        except OSError:
            if wait:
                time.sleep(wait)
    return False

def keep_file_times(new, old, *, new_hashes=None, old_hashes=None, old_stats=None):
    nh = new_hashes or {}
    oh = old_hashes or {}
    os_map = old_stats or {}
    for path in grglob(Path(new)):
        try:
            if not (isf(path) and isf((was := Path(old, (rel := relp(path, new)))))):
                continue
            wst = was.stat()
            rst = os_map.get(rel)
            if veq(oh, rel, nh[rel]) and wst.st_size == fsz(path) if rel in oh and rel in nh and is_seq(rst) and (list(rst) == [wst.st_size,
                    wst.st_mtime_ns]) else filecmp.cmp(path, was, shallow=False):
                os.utime(path, ns=(wst.st_atime_ns, wst.st_mtime_ns))
        except OSError:
            pass

def install_output(ctx, snapshot, restore, produced, mod_name, *, schema, fingerprint, extra=None, receipt_name='.modops-autogen.json', move=False):
    _ae(nisd(produced) or nany(map(isf, grglob(produced))), f'OUTPUT_EMPTY: {mod_name}')
    _ae((target := mp(ctx, mod_name)).is_symlink(), f'OUTPUT_TARGET_IS_LINK: {mod_name}')
    snap = snapshot(ctx, mods=[mod_name])
    stage = sfx_p(target, '.modops-new')
    moved = swapped = False
    with aside_owner(target):
        try:
            rm_tree(stage)
            if move and _try(lambda: nsym(produced) and _S_ISDIR((st := os.lstat(produced)).st_mode)
                    and not _X131(st) & 1024 and st.st_dev == os.stat(stage.parent).st_dev, False, OSError):
                try:
                    os.replace(produced, stage)
                    moved = True
                except OSError:
                    pass
            if not moved:
                shutil.copytree(produced, stage)
            if (schema == 'modops.lod-auto.v1' and (geq(extra or {}, 'tool', 'dyndolod') or cf_start(mod_name,
                    'dyndolod output'))) and (pruned := __import__('modops_lod').prune_orphan_underside_nifs(stage, ctx)):
                pfm('[lod] pruned {} orphan underside NIF(s) without LOD32 terrain: {}', len(pruned), jc(pruned[:4]))
            keep_file_times(stage, target, new_hashes=(files := _tree_hashes(stage, ctx=ctx)),
                    old_hashes=gad((old_rec := (read_json_dict(target / receipt_name) if isd(target) else {})), 'files'), old_stats=gad(old_rec, 'file_stat'))
            write_json(stage / receipt_name, {'schema': schema, 'input_fingerprint': fingerprint, 'files': files,
                    'file_stat': {rel: [(st := (stage / rel).stat()).st_size, st.st_mtime_ns] for rel in files if isf(stage / rel)}, **(extra or {})},
                    indent=1)
            if exi(target):
                rm_tree((old := sfx_p(target, '.modops-old')))
                os.replace(target, old)
                try:
                    os.replace(stage, target)
                    swapped = True
                except OSError:
                    os.replace(old, target)
                    raise
                rm_tree(old)
            else:
                os.replace(stage, target)
                swapped = True
        except BaseException:
            keep_stage = False
            if moved and nexi(produced):
                if not swapped and exi(stage):
                    _try(lambda: unlink_ok(stage / receipt_name), None, OSError)
                    keep_stage = not _retry_replace(stage, produced)
                elif swapped and exi(target) and _retry_replace(target, produced):
                    _try(lambda: unlink_ok(produced / receipt_name), None, OSError)
            if not keep_stage:
                rm_tree(stage)
            restore(snap)
            raise
        if moved:
            _try(lambda: mkdirs(produced), None, OSError)
    return {'mod': mod_name, 'files': len(files), 'snapshot': str(snap)}

def read_state(path):
    return read_json_dict(path, encoding='utf-8')

def write_state(path, value):
    write_json(path, value, indent=1)

def tile_colours(files, texconv, *, size=16, runner=run_hidden):
    with _TempDir(prefix='modops-tiles-') as tmp:
        (listing := Path(tmp, 'list.txt')).write_text(jn(map(str, files)), 'utf-8')
        done = runner([str(texconv), '-nologo', '-y', '-m', '1', '-w', str(size), '-h', str(size), '-f', 'R8G8B8A8_UNORM', '-o', tmp, '-flist',
            str(listing)], timeout=1800)
        out = []
        for path in files:
            try:
                raw = rbytes(Path(tmp, pn_of(path)))[-4 * size * size:]
            except OSError as exc:
                raise AutogenError('TERRAIN_UNREADABLE: {}: {}'.format(pn_of(path), (done.stdout or '')[-200:])) from exc
            planes = [raw[c::4] for c in range(3)]
            ap(out, tuple((sum(p) / len(p) for p in planes)), max((max(p) - min(p) for p in planes)))
    return out

def _is_core_terrain_world(world):
    return (w := cf(world)) == 'tamriel' or w.startswith(_CORE_TERRAIN_PFX)

def check_terrain(out, worlds, texconv, *, runner=run_hidden):
    tiles = {}
    have = set()
    for path in [*(base := Path(out)).glob('[Tt]extures/[Tt]errain/*/*.dds'), *base.glob('[Mm]eshes/[Tt]errain/*/*.btr')]:
        if not (m := _QR103.fullmatch(path.name)):
            continue
        have.add((_X466(m), _X158(m), (kind := (cf(m[3] or '') + '.' + cfk(m, 4)))))
        if kind == '.dds':
            push(tiles, _X466(m), path)
    _ae((gaps := ['{} LOD{} {}'.format(w, n, k) for w in worlds for n in _QT300 for k in _QT973 if (cf(w), n, k) not in have]),
            'TERRAIN_INCOMPLETE: {} missing, first: {}'.format(len(gaps), gaps[0] if gaps else ''))
    colours = tile_colours((files := [p for rows in tiles.values() for p in rows]), texconv, runner=runner)
    _ae((bad := [p.name for p, ((r, g, b), _) in zip(files, colours) if min(r, b) > 128 and g < 64 or (max(r, g, b) < 3
            and _is_core_terrain_world(p.parent.name))]), 'TERRAIN_BAD_COLOUR: {} black or purple tiles, first: {}'.format(len(bad), bad[0] if bad else ''))
    lively = {w: sum((spread > 2 for (_, spread), p in zip(colours, files) if cfeq(p.parent.name, w))) for w in tiles}
    _ae((dull := ([w for w, n in lively.items() if lge(tiles[w], 400) and n * 50 < vl(tiles, w)] or [*lively] * all((n * 3 < vl(tiles, w) for w,
            n in lively.items())))), 'TERRAIN_FLAT: nearly every tile has one colour: ' + jc(('{} {} of {} with detail'.format(w, lively[w], vl(tiles,
            w)) for w in dull)))
    return {w: len(rows) for w, rows in tiles.items()}
