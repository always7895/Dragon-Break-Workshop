from __future__ import annotations
import hashlib, hmac, json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import CHILD_LIMIT, TOOLS as TOOLS_DIR, pm, pn, po, put, rbytes, rtxt, wjson, md, ae, af, at
import modops, modops_shared, modops_stability, modops_worldqa
from modops_shared import gv, mk
_f0 = modops_shared.DesktopLeaseError
_f1 = modops.prune
_PD = mock.patch.dict
_MM = mock.Mock
_MP = mock.patch
_TD = tempfile.TemporaryDirectory
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

class _LiveLoopbackLease:

    def __init__(self, root, *, run_id='run-rc20', attempt_id='att-rc20'):
        self.root, self.run_id, self.attempt_id, self._native_process_info = (root, run_id, attempt_id, modops_shared._lease_process_info)
        native_session, self.start_filetime, self.user, alive = self._native_process_info(os.getpid())
        assert alive, 'Current process must be alive'
        self.session_id, self.key = (native_session or 1, os.urandom(32).hex())
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(8)
        self.sock.settimeout(0.05)
        self.port, now = (self.sock.getsockname()[1], time.time())
        self.state = mk('run_id attempt_id user session_id pid start_filetime issued_at expires_at ttl_seconds port key', run_id, attempt_id, self.user,
            self.session_id, os.getpid(), self.start_filetime, now - 1.0, now + 300.0, 301.0, self.port, self.key)
        self.state_path, self.fence_path = (root / 'lease-state.json', root / 'lease-fence.json')
        self.write_state(self.state, self.state)
        self._stop, self._revoked, self.bad_mac = (threading.Event(), threading.Event(), False)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def write_state(self, state, fence):
        self.state = state
        for p, d in ((self.state_path, state), (self.fence_path, fence)):
            wjson(p, d)
    env = lambda self: mk('DBW_LEASE_STATE_PATH DBW_LEASE_RUN_ID DBW_LEASE_ATTEMPT_ID DBW_LEASE_SESSION_ID DBW_LEASE_FENCE_PATH DBW_LEASE_HOLDER_PID DBW_LEASE_START_FI'
        'LETIME', str(self.state_path), self.run_id, self.attempt_id, str(self.session_id), str(self.fence_path), str(os.getpid()), str(self.start_filetime))
    revoke = lambda self: self._revoked.set()

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                if self._revoked.is_set():
                    continue
                try:
                    data = bytearray()
                    while len(data) < 64:
                        chunk = conn.recv(64 - len(data))
                        if not chunk:
                            break
                        data.extend(chunk)
                    if len(data) != 64:
                        continue
                    if self.bad_mac:
                        conn.sendall(b'0' * 64)
                    else:
                        enc = json.dumps([bytes(data).decode('ascii'), {k: v for k, v in self.state.items() if k != 'key'}], sort_keys=True,
                            separators=(',', ':')).encode('ascii')
                        conn.sendall(hmac.new(bytes.fromhex(self.key), enc, hashlib.sha256).hexdigest().encode('ascii'))
                except OSError:
                    continue

    def _process_info(self, pid):
        session, created, user, alive = self._native_process_info(pid)
        return (self.session_id if session == 0 and pid == os.getpid() else session, created, user, alive)

    def __enter__(self):
        self._overrides = ExitStack()
        self._overrides.enter_context(po(modops_shared, '_desktop_fence_path', self.fence_path))
        self._overrides.enter_context(po(modops_shared, '_lease_process_info', se=self._process_info))
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self._thread.join(2.0)
        self._overrides.close()
_clear_dbw_env = lambda: {k: v for k, v in os.environ.items() if not k.startswith('DBW_')}

def _patch_many(stack, pairs):
    for mod, attr, kw in pairs:
        stack.enter_context(_MP.object(mod, attr, **kw) if isinstance(kw, dict) else pn(mod, attr, kw))

class LeaseGuardTests(unittest.TestCase):

    @unittest.skipUnless(os.name == 'nt', 'Windows account folders')
    def test_rehearsal_profile_redirection_preserves_the_physical_session_fence(self):
        code = 'import json, sys; sys.path.insert(0, sys.argv[1]); from modops_shared import _desktop_fence_path; print(json.dumps(str(_desktop_fence_path(1))))'
        original = (fence := (lambda env: Path(_jl(subprocess.check_output([sys.executable, '-B', '-I', '-c', code, str(TOOLS_DIR)], env=env,
            encoding='utf-8', timeout=CHILD_LIMIT)))))(os.environ)
        with _TD() as directory:
            md((local := Path(directory, 'sandbox-user/AppData/Local')))
            at(fence({**os.environ, 'USERPROFILE': str(local.parents[1]), 'LOCALAPPDATA': str(local),
                'APPDATA': str(local.parent / 'Roaming')}) == original and original.parents[2] != local)

    def test_inert_partial_and_blank_lease_env(self):
        with _MP.dict(os.environ, _clear_dbw_env(), clear=True):
            at(modops_shared.require_desktop_lease('noop') is None)
        for key, val, pat in _jl('[["partial","only-one","DESKTOP_LEASE_LOST:partial"],["blank"," ","incomplete"]]'):
            with self.subTest(key=key), _MP.dict(os.environ, _clear_dbw_env() | {'DBW_LEASE_RUN_ID': val}, clear=True), self.assertRaisesRegex(_f0, pat):
                modops_shared.require_desktop_lease(key)

    def test_live_loopback_lease_and_revocation_failures(self):
        _m0 = modops_shared.require_desktop_lease
        with _TD() as tmp, _LiveLoopbackLease(Path(tmp)) as lease, _MP.dict(os.environ, _clear_dbw_env() | lease.env(), clear=True):
            ae(_m0('live_ok')['run_id'], 'run-rc20')
            with _MP.dict(os.environ, {'DBW_LEASE_SESSION_ID': '0'}), self.assertRaisesRegex(_f0, 'Invalid DBW_LEASE_SESSION_ID'):
                _m0('service_session_refused')
            lease.bad_mac = True
            self.assertRaises(_f0, _m0, 'bad_mac')
            lease.bad_mac = False
            wjson(lease.fence_path, dict(lease.state, attempt_id='other'))
            self.assertRaises(_f0, _m0, 'fence_mismatch')
            wjson(lease.fence_path, lease.state)
            put((false_fence := Path(tmp, 'other-fence.json')), rbytes(lease.fence_path))
            for env_over, ctx_name, pat in (({'DBW_LEASE_FENCE_PATH': str(false_fence)}, 'foreign_fence', 'authoritative session fence'),
                _jt('[{"DBW_LEASE_START_FILETIME":"1"},"wrong_generation","env identity mismatch"]')):
                with _MP.dict(os.environ, env_over), self.assertRaisesRegex(_f0, pat):
                    _m0(ctx_name)
            expired = dict((good := dict(lease.state)), issued_at=good['issued_at'] - 1000.0)
            expired['expires_at'] = expired['issued_at'] + expired['ttl_seconds']
            lease.write_state(expired, expired)
            with self.assertRaisesRegex(_f0, 'stale, future-dated or expired'):
                _m0('expired')
            lease.write_state(good, good)
            _m0('still_live')
            lease.revoke()
            with self.assertRaises(_f0) as failure:
                _m0('revoked')
            af('expired' in str(failure.exception))

    def test_isolated_lease_uses_the_authenticated_desktop_and_active_session(self):
        desktop = 'DBWPrivate-' + 'a' * 32
        wrong = 'DBWPrivate-' + 'b' * 32
        with _TD() as tmp, _LiveLoopbackLease(Path(tmp)) as lease:
            env = _clear_dbw_env() | lease.env()
            lease.write_state((state := dict(lease.state, input_desktop=desktop)), state)
            for names, connected, override, refusal in ((('WinSta0', desktop, desktop), True, None, None),
                (('WinSta0', desktop, 'Default'), True, None, 'no longer active'), (('WinSta0', 'Default', desktop), True, None, 'no longer active'),
                (('OtherStation', desktop, desktop), True, None, 'no longer active'), (('WinSta0', wrong, wrong), True, None, 'no longer active'),
                (('WinSta0', wrong, wrong), True, wrong, 'no longer active'), (('WinSta0', desktop, desktop), False, None, 'session is disconnected')):
                with self.subTest(names=names, override=override, connected=connected), _MP.dict(os.environ,
                    env if override is None else env | {'DBW_LEASE_INPUT_DESKTOP': override}, clear=True), po(modops_shared, '_lease_desktop_names',
                    names), po(modops_shared, '_lease_session_active', connected):
                    if refusal is None:
                        ae(modops_shared.require_desktop_lease('isolated')['input_desktop'], desktop)
                    else:
                        with self.assertRaisesRegex(_f0, refusal):
                            modops_shared.require_desktop_lease('isolated')

class PrePruneBarrierTests(unittest.TestCase):

    def setUp(self):
        import modops_vfs_engine as vfs_ln
        self.enterContext(pn(vfs_ln, 'backup_victims', lambda ctx: (sorted((p for p in ctx.backup.iterdir() if p.name.startswith('snapshot-')))[:2], {})))

    def _build_prune_tree(self, root):
        mo2 = root / 'mo2'
        profile_dir = mo2 / 'profiles/ModOps-Main'
        mods = mo2 / 'mods'
        states = mo2 / 'modops/states'
        downloads = mo2 / 'downloads'
        backup = root / 'backups'
        for d in (profile_dir, mods, states, downloads, backup, mods / 'KeepMod', mods / 'ExtraMod'):
            md(d)
        wjson(states / 'keep.json', {'name': 'KeepMod'})
        wjson(states / 'extra.json', {'name': 'ExtraMod'})
        put(mods / 'ExtraMod/.modops-install.json', '{}')
        put(downloads / 'extra.zip', b'zipdata')
        modops.record_provenance(mo2 / 'modops/modops-provenance.json', 'installed',
            mk('name kind repo archive sha256', 'Extra', 'github', 'a/b', 'extra.zip', hashlib.sha256(b'zipdata').hexdigest()))
        os.utime(downloads / 'extra.zip', (time.time() - 100,) * 2)
        put(downloads / 'extra.zip.meta', 'meta')
        for i in range(1, 6):
            for prefix in ('snapshot-', 'saves-'):
                d = backup / f'{prefix}2026111{i}T000000Z-a{i}'
                d.mkdir()
                put(d / 'payload.bin', f'{prefix}-{i}'.encode())
                wjson(d / 'manifest.json', {'root': d.name, 'seq': i})
        ctx = SimpleNamespace(mo2=mo2, profile_dir=profile_dir, downloads=downloads, backup=backup, catalogue=root / 'catalogue.json', download_cache=None,
            tools=root / 'tools', game=root / 'game', ini=root / 'ini')
        entries = _jl('[{"name":"KeepMod","kind":"github"}]')
        wjson(ctx.catalogue, {'entries': entries})
        wjson(profile_dir / 'modops-size.json', _jl('{"schema":"modops.size.v1","size":1000}'))
        return (ctx, entries)

    def _barrier_script(self, path, body):
        path.write_text(body, encoding='utf-8', newline='\n')
        return hashlib.sha256(rbytes(path)).hexdigest()

    def _assert_nothing_deleted(self, ctx):
        at((ctx.mo2 / 'mods/ExtraMod').is_dir() and (ctx.mo2 / 'modops/states/extra.json').is_file() and (ctx.downloads / 'extra.zip').is_file()
            and (ctx.downloads / 'extra.zip.meta').is_file() and (len([p for p in ctx.backup.iterdir() if p.name.startswith('snapshot-')]) == 5)
            and (len([p for p in ctx.backup.iterdir() if p.name.startswith('saves-')]) == 5))

    def test_managed_backup_completion_and_preserved_prune(self):
        with _TD() as tmp:
            root = Path(tmp).resolve()
            ctx, _ = self._build_prune_tree(root)
            ctx.profile = ctx.profile_dir.name
            with _LiveLoopbackLease(root) as lease:
                with _MP.dict(os.environ, (env := (_clear_dbw_env() | lease.env())), clear=True):
                    targets = (modops.snapshot(ctx), modops.backup_saves(ctx))
            ae(set(ctx._backup_completions), {t.name for t in targets})
            for t in targets:
                ae(ctx._backup_completions[t.name], {**modops_shared.backup_completion_identity(t), 'run_id': env['DBW_LEASE_RUN_ID'],
                    'attempt_id': env['DBW_LEASE_ATTEMPT_ID'], 'product_sha256': modops_shared.hash_file(Path(modops.__file__))})
        with _TD() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            (preserved := (root / 'preserved')).mkdir()
            sha = self._barrier_script((script := (root / 'barrier_ok.py')),
                f"import hashlib, json, os, sys\nfrom pathlib import Path\nreq = json.loads(Path(sys.argv[1]).read_text('utf-8'))\nassert len(req['direct_backups']) == 10 and sorted(req['victims']['backups']) == ['snapshot-20261111T000000Z-a1', 'snapshot-20261112T000000Z-a2']\ndest, src_root = Path(sys.argv[1]).parent.parent / {str(preserved)!r}, Path(req['backup_root'])\nfor name in req['direct_backups']:\n    s, t = src_root / name, dest / name\n    t.mkdir(parents=True)\n    for f in s.iterdir():\n        os.link(f, t / f.name)\nPath(sys.argv[2]).write_text(json.dumps({{'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}}), 'utf-8')\n")
            with _LiveLoopbackLease(root) as lease, _MP.dict(os.environ, _clear_dbw_env() | lease.env() | {'DBW_PRUNE_BARRIER_SCRIPT': str(script),
                'DBW_PRUNE_BARRIER_SHA256': sha, 'DBW_PRUNE_BARRIER_REQUIRED': '1'}, clear=True):
                report = _f1(ctx, entries, archives=True)
            ae(_jt('[["ExtraMod"],["extra.json"],["extra.zip"],2,10]'), (*gv(report, 'mods states archives'), len(report['backups']),
                len(list(preserved.iterdir()))))
            for name in report['backups']:
                at(not (ctx.backup / name).exists() and (preserved / name / 'payload.bin').is_file())

    def test_barrier_failure_and_drift_leave_zero_deletions(self):
        hdr = "import hashlib, json, sys\nfrom pathlib import Path\nreq = json.loads(Path(sys.argv[1]).read_text('utf-8'))\n"
        ftr = "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), 'utf-8')\n"
        for kind in _jl('["fail_exit","mutate_backup","revoke_lease","wrong_sha","missing_script","changed_state","replaced_archive","changed_catalogue","nested_'
            'victim_changed"]'):
            with self.subTest(kind=kind), _TD() as tmp:
                ctx, entries = self._build_prune_tree((root := Path(tmp)))
                if kind == 'nested_victim_changed':
                    (ctx.mo2 / 'mods/ExtraMod/nested').mkdir()
                    put(ctx.mo2 / 'mods/ExtraMod/nested/owner.txt', b'original')
                if kind == 'changed_catalogue':
                    wjson(ctx.catalogue, {'entries': entries + _jl('[{"name":"ExtraMod","kind":"nexus","enabled":0}]')})
                with _LiveLoopbackLease(root) as lease:
                    script = root / f'barrier_{kind}.py'
                    env = {'DBW_PRUNE_BARRIER_REQUIRED': '1'}
                    mutations = mk('mutate_backup changed_state replaced_archive nested_victim_changed changed_catalogue revoke_lease',
                        "(Path(req['backup_root']) / 'snapshot-20261111T000000Z-a1' / 'manifest.json').write_bytes(b'{}')\n",
                        "Path(req['prune_context']['states_dir'], 'extra.json').write_text(json.dumps({'name': 'KeepMod'}), 'utf-8')\n",
                        "a = Path(req['prune_context']['downloads_dir']) / 'extra.zip'\na.rename(a.with_suffix('.old'))\na.write_bytes(b'new zip')\n",
                        "import os\nt = Path(req['prune_context']['mods_dir']) / 'ExtraMod/nested/owner.txt'\ns = t.stat()\nt.write_bytes(b'revised!')\nos.utime(t, ns=(s.st_atime_ns, s.st_mtime_ns))\n",
                        f"""import os\nc = Path({str(ctx.catalogue)!r})\ns = c.stat()\nr = c.read_bytes()\nch = r.replace(b'"enabled": 0', b'"enabled": 1')\nassert ch != r and len(ch) == len(r)\nc.write_bytes(ch)\nos.utime(c, ns=(s.st_atime_ns, s.st_mtime_ns))\n""",
                        'import os\nPath(os.environ[\'DBW_LEASE_FENCE_PATH\']).write_text(\'{"revoked":true}\', \'utf-8\')\n')
                    if kind == 'fail_exit':
                        env |= {'DBW_PRUNE_BARRIER_SCRIPT': str(script), 'DBW_PRUNE_BARRIER_SHA256': self._barrier_script(script,
                            "import sys\nprint('blocked', file=sys.stderr)\nsys.exit(1)\n")}
                    elif kind in mutations:
                        env |= {'DBW_PRUNE_BARRIER_SCRIPT': str(script), 'DBW_PRUNE_BARRIER_SHA256': self._barrier_script(script,
                            hdr + mutations[kind] + ftr)}
                    elif kind == 'wrong_sha':
                        self._barrier_script(script, 'import sys\nsys.exit(0)\n')
                        env |= {'DBW_PRUNE_BARRIER_SCRIPT': str(script), 'DBW_PRUNE_BARRIER_SHA256': '0' * 64}
                    with _MP.dict(os.environ, _clear_dbw_env() | lease.env() | env, clear=True), self.assertRaises((RuntimeError, _f0)):
                        _f1(ctx, entries, archives=True)
                    self._assert_nothing_deleted(ctx)

    def test_pinned_victim_handshake_and_replacement_guards(self):
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim = ctx.mo2 / 'mods/ExtraMod'
            pin = modops._pinned_prune_targets
            revoked = False

            @contextmanager
            def pin_and_revoke(path, expected):
                nonlocal revoked
                with pin(path, expected) as targets:
                    if path == victim:
                        revoked = True
                    yield targets
            with po(modops, '_pinned_prune_targets', se=pin_and_revoke), po(modops, 'require_desktop_lease',
                se=lambda w: (_ for _ in ()).throw(_f0(f'{w}: revoked')) if revoked else {}), po(modops, 'run_pre_prune_barrier', {}), po(modops,
                'pre_prune_barrier_script', b'test'), self.assertRaisesRegex(_f0, 'prune_pinned_delete: revoked'):
                _f1(ctx, entries)
            self._assert_nothing_deleted(ctx)
        for context in ('prune_delete', 'prune_pinned_delete'):
            with self.subTest(context=context), _TD() as tmp:
                ctx, entries = self._build_prune_tree(Path(tmp))
                victim = ctx.mo2 / 'mods/ExtraMod'
                with po(modops, 'require_desktop_lease', se=lambda w, t=context,
                    v=victim: ((v / 'added-during-handshake.txt').write_bytes(b'owner data') if w == t else None, {})[1]), po(modops,
                    'run_pre_prune_barrier', {}), po(modops, 'pre_prune_barrier_script', b'test'), self.assertRaisesRegex(RuntimeError,
                    'Pinned prune path changed|Unpreserved file'):
                    _f1(ctx, entries)
                self._assert_nothing_deleted(ctx)
                ae(b'owner data', rbytes(victim / 'added-during-handshake.txt'))
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree((root := Path(tmp)))
            victim = ctx.mo2 / 'mods/ExtraMod'
            (victim / 'nested').mkdir()
            put(victim / 'nested/owner.txt', b'preserved contents')
            replacement = root / 'replacement.txt'
            attempts = []
            put((source := (victim / 'nested/fixture.exe')), b'disposable executable-named file')
            os.link(source, (preserved := (root / 'preserved-copy.exe')))
            os.link(source, victim / 'nested/another-approved-link.exe')
            source.chmod(256)
            put(replacement, b'owner replacement')

            def req_rep(where):
                if where == 'prune_pinned_delete' and (not attempts):
                    with self.assertRaises(PermissionError):
                        replacement.replace(victim / 'nested/owner.txt')
                    attempts.append(where)
                return {}
            with po(modops, 'require_desktop_lease', se=req_rep), po(modops, 'run_pre_prune_barrier', {}), po(modops, 'pre_prune_barrier_script', b'test'):
                report = _f1(ctx, entries)
            at((attempts, report['mods'], rbytes(replacement), rbytes(preserved), victim.exists()) == (['prune_pinned_delete'], ['ExtraMod'],
                b'owner replacement', b'disposable executable-named file', False) and preserved.stat().st_file_attributes & 1)

    def test_preserved_prune_controls_and_crt_slots_and_partial_barrier(self):
        for name in ('catalogue.json', 'modops-size.json'):
            with self.subTest(name=name), _TD() as tmp:
                root = Path(tmp)
                ctx, entries = self._build_prune_tree(root)
                (ctx.catalogue if name == 'catalogue.json' else ctx.profile_dir / name).unlink()
                with po(modops, 'pre_prune_barrier_script', root / 'barrier.py'), po(modops, 'run_pre_prune_barrier') as barrier, _MP.dict(os.environ,
                    _clear_dbw_env(), clear=True), self.assertRaisesRegex(RuntimeError, 'Cannot pin missing preserved-prune control'):
                    _f1(ctx, entries)
                barrier.assert_not_called()
                self._assert_nothing_deleted(ctx)
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim = ctx.mo2 / 'mods/ExtraMod'
            for n in range(550):
                (victim / f'{n}.txt').write_bytes(b'disposable payload')
            with po(modops, 'require_desktop_lease', {}), po(modops, 'run_pre_prune_barrier', {}), po(modops, 'pre_prune_barrier_script', b'test'):
                ae(['ExtraMod'], _f1(ctx, entries)['mods'])
            af(victim.exists())
        with _TD() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            sha = self._barrier_script((script := (root / 'barrier.py')), "raise AssertionError('must not run')")
            keys = {'DBW_PRUNE_BARRIER_REQUIRED': '1', 'DBW_PRUNE_BARRIER_SCRIPT': str(script), 'DBW_PRUNE_BARRIER_SHA256': sha}
            for values in [{k: v for k, v in keys.items() if k != m} for m in keys] + [dict(keys, DBW_PRUNE_BARRIER_REQUIRED='0'),
                {'DBW_PRUNE_BARRIER_SCRIPT': ' '}]:
                with self.subTest(keys=sorted(values)), _MP.dict(os.environ, _clear_dbw_env() | values, clear=True), po(modops,
                    'run_pre_prune_barrier') as run:
                    with self.assertRaisesRegex(RuntimeError, 'invalid DBW_PRUNE_BARRIER'):
                        _f1(ctx, entries)
                    run.assert_not_called()
                    self._assert_nothing_deleted(ctx)
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            with _MP.dict(os.environ, _clear_dbw_env(), clear=True), po(modops, 'direct_backup_manifests', se=PermissionError) as manifests:
                ae(2, len(_f1(ctx, entries)['backups']))
                manifests.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows junction')
    def test_preserved_prune_refuses_control_through_junction(self):
        import _winapi
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree((root := Path(tmp)))
            _winapi.CreateJunction(str(ctx.profile_dir), str((pj := (root / 'profile-junction'))))
            ctx.profile_dir = pj
            with po(modops, 'pre_prune_barrier_script', root / 'barrier.py'), po(modops, 'run_pre_prune_barrier'), po(modops,
                'require_desktop_lease') as lease, _MP.dict(os.environ, _clear_dbw_env(), clear=True), self.assertRaisesRegex(RuntimeError,
                'Invalid prune control directory'):
                _f1(ctx, entries)
            af(mock.call('prune_disposition') in lease.call_args_list)
            self._assert_nothing_deleted(ctx)

    def test_revocation_during_pinned_control_hash_refuses_deletion(self):
        with _TD() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            put(ctx.catalogue, '{"entries":[]}')
            pin = modops._pin_prune_controls
            identity = modops._prune_optional_identity
            controls_pinned = False
            revoked = False

            @contextmanager
            def pin_controls(inputs):
                nonlocal controls_pinned
                with pin(inputs):
                    controls_pinned = True
                    yield

            def hash_control(path):
                nonlocal revoked
                value = identity(path)
                if controls_pinned and path == ctx.catalogue:
                    self.assertRaises(PermissionError, path.write_text, 'owner edit', 'utf-8')
                    revoked = True
                return value
            with po(modops, '_pin_prune_controls', se=pin_controls), po(modops, '_prune_optional_identity', se=hash_control), po(modops,
                'require_desktop_lease', se=lambda w: (_ for _ in ()).throw(_f0(f'{w}: revoked')) if revoked else {}), po(modops, 'run_pre_prune_barrier',
                {}), po(modops, 'pre_prune_barrier_script', b'test'), self.assertRaisesRegex(_f0, 'prune_pinned_delete: revoked'):
                _f1(ctx, entries)
            self._assert_nothing_deleted(ctx)
            ae('{"entries":[]}', rtxt(ctx.catalogue))

class LaunchInputAndFocusLeaseTests(unittest.TestCase):
    _revoked_env = lambda self: _clear_dbw_env() | {'DBW_LEASE_RUN_ID': 'revoked'}

    def _ctx(self, root):
        ctx = SimpleNamespace(mo2=root / 'mo2', profile='ModOps-Main', profile_dir=root / 'profile', ini=root / 'ini', backup=root / 'backup',
            game=root / 'game', downloads=root / 'downloads', catalogue=root / 'cat.json', download_cache=None, _last_game_launch={})
        for d in (ctx.mo2, ctx.profile_dir, ctx.ini, ctx.backup, ctx.game, ctx.downloads):
            md(d)
        return ctx

    def test_launch_and_input_lease_refusals(self):
        _t0 = self.assertRaises
        with _TD() as tmp:
            ctx = self._ctx((root := Path(tmp)))
            with _MP.dict(os.environ, self._revoked_env(), clear=True):
                with po(modops, 'game_save_backup'), po(modops, 'game_launch_claim') as claim, po(modops_worldqa,
                    'restore_stale_overrides'), po(modops_worldqa, 'prepare_plain_launch_qa', {}), po(modops_stability, 'skyrim_pids', set()), po(modops,
                    'skyrim_running', False), _MP('subprocess.Popen') as popen:
                    _t0(_f0, modops.launch, ctx)
                    af(claim.called or popen.called)
                with po(modops, 'game_launch_claim') as claim2, po(modops_stability, 'skyrim_pids', se=[set(), set(), {98}]), po(modops_stability,
                    'stop_owned_skyrim') as stop, po(modops_worldqa, 'await_go_skyrim_close') as close, po(modops_stability, 'latest_crash',
                    None), _MP('subprocess.Popen') as popen2:
                    ctx._go_launch_budget = _MM()
                    with _t0(_f0):
                        modops_stability._grass_run(ctx, root / 'grass.exe', [], 10, root)
                    modops_worldqa._run(ctx, modops_stability, (res := modops_worldqa._base_result()), walk_seconds=1, idle_seconds=1, screenshots=False,
                        run_dir=root)
                    at(res['reason'] == 'DESKTOP_LEASE_LOST' and (not any((m.called for m in (claim2, popen2, stop, close)))))
        sender = modops_worldqa.InputSender(99, foreground_pid=lambda: 99, send_scan=_MM(), send_button=_MM(), send_mouse=_MM())
        with _TD() as tmp, _MP.dict(os.environ, self._revoked_env(), clear=True):
            client = modops_worldqa.NativeQAControl(SimpleNamespace(ini=Path(tmp)), pid=99)
            for attempt in (lambda: sender.key('W'), lambda: sender.mouse(5, 0), lambda: sender.button('left')):
                _t0(_f0, attempt)
            af(any((m.called for m in (sender._send_scan, sender._send_mouse, sender._send_button))))
            with po(modops_worldqa, 'atomic_replace_bytes') as arb, _t0(_f0):
                client.request('state')
            arb.assert_not_called()
        front = [99]
        sent = []
        s2 = modops_worldqa.InputSender(99, foreground_pid=lambda: front[0], sleep=lambda _: None, send_scan=lambda code, up: sent.append((code, up)))
        with po(modops_worldqa, 'require_desktop_lease', se=lambda _: front.__setitem__(0, 98)), _t0(modops_worldqa.ForegroundLost):
            s2.key('W')
        ae([], sent)
        front[0] = 99
        with po(modops_worldqa, 'require_desktop_lease', se=[{}, _f0('lost')]), _t0(_f0):
            s2.chord(['W', 'A'], 100)
        ae([(modops_worldqa.SCAN['W'], False), (modops_worldqa.SCAN['W'], True)], sent)

    def test_loot_and_focus_recovery_lease_refusals(self):
        with _TD() as tmp:
            root = Path(tmp)
            (root / 'modops').mkdir()
            ctx = SimpleNamespace(mo2=root, profile_dir=root, profile='Smoke', game=root, tools=root / 'tools')
            runner = _MM()
            with _MP.dict(os.environ, self._revoked_env(), clear=True):
                with po(modops_stability, 'ensure_loot_data', root), self.assertRaisesRegex(_f0, 'loot_launch'):
                    modops.go_loot(ctx, lambda c: modops_stability.loot_sort(c, exe=root / 'LOOT.exe', runner=runner, order_digest=lambda p: ''))
                runner.assert_not_called()
        st = _MM()
        st.skyrim_pids.return_value = {99}
        with po(modops, 'game_pid_observed'):
            r = modops_worldqa.await_go_skyrim_close(SimpleNamespace(), st, set(), launched_pid=98, timeout_s=0, managed=True)
        at(_jt('[false,[99]]') == gv(r, 'game_closed remaining_pids') and (not st.stop_owned_skyrim.called))
        u32 = SimpleNamespace(ShowWindow=_MM(), SetForegroundWindow=_MM(), keybd_event=_MM(), GetForegroundWindow=_MM(return_value=123),
            GetWindowThreadProcessId=_MM(side_effect=lambda h, out: setattr(out._obj, 'value', 99) or 1))
        with _MP.dict(os.environ, self._revoked_env(), clear=True):
            with ExitStack() as stack:
                _patch_many(stack, [(modops_stability, k, {'return_value': v}) for k,
                    v in (('_skyrim_hwnd', 123), ('_window_pid', 99), ('_foreground_hwnd', 456), ('_last_input_tick', 10))])
                stack.enter_context(pm('ctypes.WinDLL', u32))
                at(modops_stability._foreground_skyrim(99, allow_alt=True) == (False, 'desktop_lease_lost')
                    and (not any((m.called for m in (u32.ShowWindow, u32.SetForegroundWindow, u32.keybd_event)))))
            af(modops_stability.FocusRecovery(99, main_hwnd=lambda p: 123, foreground=lambda: _jl('{"hwnd":456,"pid":88,"title":"other"}'),
                last_input=lambda: 10, tick_ms=lambda: 100, activate=_MM(side_effect=AssertionError('activate must not run')), alive=lambda p: True,
                clock=lambda: 1.0, sleep=lambda s: None).wait(check=lambda: True)['back'])

    def test_a_changed_window_or_a_lost_lease_stops_before_the_next_input(self):
        for windows, leases, want, shown in (_jt('[[123,124],[{}],"owned main Skyrim HWND changed; refusing activation",0]'),
            ([123] * 9, [{}, _f0('lost')], 'desktop_lease_lost', 1)):
            u32 = _MM(SwitchToThisWindow=None)
            with ExitStack() as stack:
                _patch_many(stack, [(modops_stability, '_skyrim_hwnd', {'side_effect': windows}), (modops_stability, '_window_pid', {'return_value': 99}),
                    (modops_stability, '_foreground_hwnd', {'return_value': 456}), (modops_stability, '_last_input_tick', {'return_value': 10}),
                    (modops_stability, 'require_desktop_lease', {'side_effect': leases}), (modops_stability, 'wapi', {})])
                ae((False, want), modops_stability._foreground_skyrim(99, user32=u32, allow_alt=True))
            ae((shown, 0), (u32.ShowWindow.call_count, u32.keybd_event.call_count))

    def test_no_dump_of_a_process_that_took_over_the_number(self):
        calls = {'OpenProcess': _MM(return_value=1), 'CloseHandle': _MM(), 'MiniDumpWriteDump': _MM(return_value=1)}
        with _TD() as tmp, po(modops_stability, 'wapi', se=lambda _dll, name, *_a: calls[name]), po(modops_stability, '_process_start_time',
            6), po(modops_stability, '_windows_process_api'):
            with self.assertRaises(modops_stability.SkyrimOwnershipError):
                modops_stability._write_minidump(SimpleNamespace(backup=tmp), 99, expected_start=5, authorize=_MM())
        ae((1, 0), (calls['CloseHandle'].call_count, calls['MiniDumpWriteDump'].call_count))

    def test_worldqa_finally_cleans_up_when_native_restore_hits_lease_loss(self):
        with _TD() as tmp:
            ctx = self._ctx((root := Path(tmp)))
            res = modops_worldqa._base_result()
            fake_mo2 = _MM()
            fake_native = _MM()
            fake_mo2.poll.return_value, fake_native.receipts, fake_native.cleanup.return_value = _jt('[null,[],[]]')
            fake_native.restore.side_effect = _f0('DESKTOP_LEASE_LOST:restore')
            pids_seq = iter([set(), {99}, {99}, {99}, {99}, {99}, {99}, {99}])
            fake_watch = SimpleNamespace(done=True, poll=_MM(return_value=True), evidence=_MM(return_value={}))
            with ExitStack() as stack:
                stop_game = stack.enter_context(po(modops_stability, 'stop_owned_skyrim'))
                _patch_many(stack, ((modops_stability, 'skyrim_pids', {'side_effect': lambda: next(pids_seq, {99})}),
                    (modops, 'skyrim_running', {'return_value': True}), (modops, 'game_launch_claim', {}), (modops, 'game_pid_observed', {}),
                    (modops_worldqa, 'mo2_running', {'return_value': False}), (modops_stability, 'latest_crash', {'return_value': None}),
                    (modops_stability, 'skyrim_dll_dialog', {'return_value': None}), (modops_stability, '_data_loaded', {'return_value': True}),
                    (modops_stability, 'MENU_SETTLE', 0), (modops_worldqa, 'WORLD_SETTLE', 0),
                    (modops_worldqa, 'SignalWatch', {'return_value': fake_watch}), (modops_worldqa, 'coc_plugin_evidence',
                    _jl('{"return_value":{"loaded":true,"line":"ok"}}')), (modops_worldqa, 'capture_window',
                    {'return_value': {'path': str(root / 'shot.png')}}), (modops_worldqa, 'NativeQAControl', {'return_value': fake_native}),
                    (modops_worldqa, 'protect_qa_player', {'side_effect': _f0('DESKTOP_LEASE_LOST:prepare')}),
                    (modops_worldqa, 'await_go_skyrim_close',
                    _jl('{"return_value":{"game_closed":true,"polls":1,"wait_seconds":0.0,"late_game_pids":[]}}'))))
                for p in (pm('modops_ime.GameImeGuard', _MM(last={'status': 'IME_CLOSED'})), pm('subprocess.Popen', fake_mo2), pm('time.sleep', None)):
                    stack.enter_context(p)
                modops_worldqa._run(ctx, modops_stability, res, walk_seconds=1, idle_seconds=1, screenshots=False, run_dir=root)
            at((res['reason'], res['qa_player_restore']['status']) == ('DESKTOP_LEASE_LOST', 'UNVERIFIED') and stop_game.called
                and fake_native.cleanup.called and fake_mo2.terminate.called)

class ManagedSkyrimProcessTests(unittest.TestCase):

    def _run_lineage(self, lifetimes, game_dir, has_image):
        live = {10: 1, 20: 10}
        kernel = _MM()
        kernel.OpenProcess.side_effect = lambda access, _, pid: pid * 10 + (access & 1) if pid in live else None
        kernel.WaitForSingleObject.side_effect = lambda h, _: 0 if h == 200 and 20 not in live else 258
        with po(modops_stability, '_windows_process_api', kernel), po(modops_stability.threading, 'Thread'), po(modops_stability,
            '_windows_process_parents', se=lambda: dict(live)), po(modops_stability, '_process_lifetime', se=lambda _,
            h: lifetimes[h]), po(modops_stability, '_process_image_path') as img:
            game = modops_stability.ManagedSkyrimProcess(SimpleNamespace(pid=10, _handle=100), game_dir)
            try:
                game._capture_lineage()
                if has_image:
                    ae({20: 200}, game._descendants)
                live.pop(20)
                live[30], lifetimes[200] = (20, (2, 4))
                if has_image:
                    img.return_value = game_dir.with_name('other') / 'SkyrimSE.exe'
                    game.observe({30})
                    at(game.pid is None)
                    img.return_value = (game_dir / 'SkyrimSE.exe').resolve()
                    game.observe({30})
                    ae((30, True), (game.pid, game._watch_stop.is_set()))
                else:
                    game.observe({30})
                    at(game.pid is None and mock.call(1052673, False, 30) not in kernel.OpenProcess.call_args_list)
            finally:
                game.close()
        return kernel

    def test_lineage_ownership_and_exited_parent_rejection(self):
        self.assertCountEqual(self._run_lineage({100: (1, 1), 200: (2, 0), 300: (3, 0), 301: (3, 0)}, Path.cwd() / 'game', True).CloseHandle.call_args_list,
            [mock.call(200), mock.call(300), mock.call(301), mock.call(301)])
        self.assertCountEqual(self._run_lineage({100: (1, 0), 200: (2, 0), 300: (5, 0)}, Path.cwd(), False).CloseHandle.call_args_list,
            [mock.call(300), mock.call(200)])

class LauncherBuildSmokeTests(unittest.TestCase):

    def test_launcher_compiles_with_csharp5_and_reports_commit_sha(self):
        sha = '86aaca5ca6d69cfab7a0a9fa7b41a0bb331d46ce'
        ps = lambda f, *a, env=None: subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(f), *a], env=env,
            capture_output=True, text=True, check=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        with _TD() as tmp:
            build = ps(TOOLS_DIR / 'launcher/build.ps1', '-CommitSha', sha, '-OutputFile', str((exe := Path(tmp, 'DragonBreak.exe'))))
            self.assertEqual(build.returncode, 0, msg=build.stderr + '\n' + build.stdout)
            ae(subprocess.run([str(exe), '--version'], capture_output=True, text=True, check=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.strip(), sha)
