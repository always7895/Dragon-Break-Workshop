"""Offline grass tests execute only a locally authored fake generator in TEMP."""
import concurrent.futures, contextlib, hashlib, io, os, shlex, subprocess, sys, tempfile, threading, unittest, zipfile
from types import SimpleNamespace
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability as stability

FAKE_GENERATOR = r'''import argparse, os, sys, time
from pathlib import Path
p = argparse.ArgumentParser()
for n in ('data', 'plugins', 'out', 'world', 'reject', 'placement', 'game-ini-dir', 'seasons'): p.add_argument('--' + n, required=True)
p.add_argument('--write-empty-cells', action='store_true', required=True)
a = p.parse_args()
if a.reject != 'cpu' or a.placement != 'vanilla': sys.exit(9)
out = Path(a.out)
if list(out.iterdir()): sys.exit(8)
mf = Path(a.data) / 'fake-grass-mode.txt'
mode = mf.read_text() if mf.exists() else 'ok'
worlds = [('Tamriel', '0000003C', [(0, 0), (-1, 2)]), ('RiftenWorld', '00016BB4', [(0, 0)])]
if a.world != 'all': worlds = [w for w in worlds if int(w[1], 16) in {int(x, 16) for x in a.world.split(',')}]
else: print(f'{len(worlds)} worldspace(s) with LAND records')
if mode == 'missing_world': worlds = worlds[:1]
count = 0
for world, fid, cells in worlds:
    print(f'world {world} ({fid}): {len(cells)} cell(s) -> {out}')
    seasons = ['plain', 'WIN'] if a.seasons == 'on' else ['plain']
    if len(seasons) > 1: print('seasons: pass 1 of 1: plain, WIN')
    for x, y in cells:
        for s in seasons:
            if (mode == 'missing_cell' and x == -1) or (mode == 'missing_season' and s == 'WIN' and x == -1): continue
            (out / f'{world}x{x:04}y{y:04}{"" if s == "plain" else "." + s}.cgid').write_bytes(b'\0' if mode == 'truncated' else b'\0' * 4)
            count += 1
if mode == 'changed_input': (Path(a.data) / 'meshes' / 'terrain.nif').write_bytes(b'changed in generator')
if mode == 'timeout': (Path(a.data) / 'fake-grass-child.pid').write_text(str(os.getpid()), encoding='ascii'), time.sleep(60)
if mode == 'nonzero': sys.exit(7)
if mode != 'no_summary': print(f'{"all " + str(len(worlds)) + " worldspace(s): " if len(worlds) > 1 else ""}wrote {count} file(s), skipped {int(mode == "skipped")}, empty 0, failed {int(mode == "failed")}, blades=0 rejected=0 in 0.01s')'''
_REAL_POPEN = subprocess.Popen

class GrassPrecacheSmoke(FakeMO2, unittest.TestCase):
    mo2_does_nothing = False
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '# Owner order\n')
        modops.write_text(self.ctx.profile_dir / 'plugins.txt', '*Skyrim.esm\n')
        (self.game / 'Data' / 'Skyrim.esm').write_bytes(b'synthetic plugin input')
        (self.game / 'Data' / 'meshes').mkdir()
        (self.game / 'Data' / 'meshes' / 'terrain.nif').write_bytes(b'original mesh')
        self.config = {'backend': 'fasterngio', 'version': '1.6', 'url': 'https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip',
                       'worlds': ['all'], 'reject': 'cpu', 'placement': 'vanilla', 'seasons': 'auto', 'empty_cells': 'write', 'output_mod': 'Grass Cache'}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('FasterNGIO.exe', FAKE_GENERATOR.encode('utf-8'))
            z.writestr('LICENSE', 'Locally authored test fixture; not upstream code.\n')
        data = buf.getvalue()
        self.config['sha256'], self.config['exe_sha256'] = hashlib.sha256(data).hexdigest(), hashlib.sha256(FAKE_GENERATOR.encode('utf-8')).hexdigest()
        arch = self.ctx.tools / 'downloads' / 'FasterNGIO-Windows-1.6.zip'
        arch.parent.mkdir(parents=True)
        arch.write_bytes(data)
        self.save_config()
        self.output, self.real_popen, self.commands = self.mo2 / 'mods' / 'Grass Cache', _REAL_POPEN, []
        for p in (mock.patch.object(stability.subprocess, 'Popen', side_effect=self.fake_mo2), mock.patch('modops_worldqa.mo2_running', return_value=False),
                  mock.patch('modops.skyrim_running', return_value=False), mock.patch('modops_stability.await_helpers_exit', return_value=True),
                  mock.patch('urllib.request.urlopen', side_effect=AssertionError('offline test attempted download'))):
            p.start()
            self.addCleanup(p.stop)

    save_config = lambda self: modops.write_json(self.ctx.catalogue, {'entries': [], 'grass_generator': self.config})
    mode = lambda self, value: (self.game / 'Data' / 'fake-grass-mode.txt').write_text(value, encoding='utf-8')
    generate = lambda self, **kwargs: stability.grass_precache(self.ctx, execute=True, **kwargs)
    accepted_bytes = lambda self: {p.relative_to(self.output).as_posix(): p.read_bytes() for p in self.output.rglob('*') if p.is_file()}

    def fake_mo2(self, command, **kwargs):
        if command[:1] == ["taskkill"]: return self.real_popen(command, **kwargs)
        self.commands.append(command)
        assert command[:4] == [str(self.mo2 / 'ModOrganizer.exe'), '-p', 'Smoke', 'run'], 'generator did not use the selected MO2 profile'
        if self.mo2_does_nothing: return self.real_popen([sys.executable, '-c', 'pass'], **kwargs)
        args = [s[1:-1] if s.startswith('"') and s.endswith('"') else s for s in shlex.split(command[5], posix=False)]
        return self.real_popen([command[6], '-B', *args[:3], sys.executable, '-B', *args[3:]], **kwargs)

    def stale(self):
        p = self.game / 'Data' / 'meshes' / 'terrain.nif'
        p.write_bytes(p.read_bytes() + b' changed')

    def overwrite_ini(self, text=None):
        p = self.mo2 / 'overwrite' / 'SKSE' / 'Plugins' / 'GrassControl.ini'
        if text is not None:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode('utf-8'))
        return p

    def test_publish_reuse_legacy_and_pregenerated_admission(self):
        rep = self.generate()
        receipt = modops.load_json(self.output / '.modops-grass.json')
        self.assertEqual(('PASS', 'UNVERIFIED', 3, {'tamriel', 'riftenworld'}, 2, True, 'ALREADY_DONE', 1, '+Grass Cache\n# Owner order\n', False, False),
                         (rep['status'], rep['runtime_evidence'], rep['cgid_count'], set(receipt['completeness']['worlds']), receipt['completeness']['worlds']['tamriel']['cells'],
                          (Path(rep['snapshot']) / 'manifest.json').is_file(), stability.grass_precache(self.ctx)['status'], len(self.commands),
                          (self.ctx.profile_dir / 'modlist.txt').read_text(), (self.game / 'PrecacheGrass.txt').exists(), (self.mo2 / 'overwrite' / 'Grass').exists()))
        self.setUp()
        modops.write_json(self.ctx.profile_dir / '.modops-grass.json', {'status': 'PASS'})
        (self.output / 'Grass').mkdir(parents=True)
        (self.output / 'Grass' / 'Tamrielx0000y0000.cgid').write_bytes(b'\0' * 4)
        for pfx in ('-', '+'):
            modops.write_text(self.ctx.profile_dir / 'modlist.txt', pfx + 'Grass Cache\n')
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.assertEqual([], self.commands)
        self.setUp()
        imported = self.mo2 / 'mods' / 'Imported Cache'
        imported.mkdir()
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+Imported Cache\n')
        self.generate()
        imported.rmdir()
        self.output.rename(imported)
        for line, expected in (('+Imported Cache\n', 'PREGENERATED'), ('-Imported Cache\n', 'NEEDS_PRECACHE')):
            modops.write_text(self.ctx.profile_dir / 'modlist.txt', line)
            self.assertEqual(expected, stability.grass_precache(self.ctx)['status'])

    def test_invalidation_inputs_shadowed_files_and_unmodified_play_files(self):
        self.generate()
        path = self.game / 'Data' / 'meshes' / 'terrain.nif'
        st = path.stat()
        path.write_bytes(b'x' * st.st_size)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        changes = [self.game / 'Data' / 'Skyrim.esm', self.game / 'Data' / 'World.bsa', self.ini / 'Skyrim.ini', self.game / 'Data' / 'Seasons' / 'Rules_WIN.ini']
        for p in changes: p.parent.mkdir(parents=True, exist_ok=True), p.write_bytes(b'[Grass]\nx=1\n')
        self.generate()
        for p in changes:
            orig = p.read_bytes()
            with self.subTest(path=p.name):
                p.write_bytes(b'[Grass]\nx=2\n')
                self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
                p.write_bytes(orig)
        self.config['seasons'] = 'off'
        self.save_config()
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        for name, payload in (('Low', b'low'), ('High', b'high')):
            (self.mo2 / 'mods' / name / 'meshes').mkdir(parents=True)
            (self.mo2 / 'mods' / name / 'meshes' / 'terrain.nif').write_bytes(payload)
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+High\n+Low\n')
        self.generate()
        (self.mo2 / 'mods' / 'Low' / 'meshes' / 'terrain.nif').write_bytes(b'new losing input')
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+Grass Cache\n+Low\n+High\n')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        self.generate()
        for rel, root in (('textures/a.dds', self.game / 'Data'), ('lodsettings/x.ini', self.game / 'Data'), ('mcm/settings/combat.ini', self.mo2 / 'overwrite'),
                          ('shadercache/info.ini', self.mo2 / 'overwrite'), ('SKSE/Plugins/crashlogger.ini', self.mo2 / 'overwrite'), ('meshes/terrain.btr', self.game / 'Data')):
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'play')
        (self.ini / 'SkyrimPrefs.ini').write_text('[Display]\nfoo=1\n')
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])

    def test_failed_modes_seasons_worlds_and_corrupt_collision(self):
        self.generate()
        prev, before = self.accepted_bytes(), (self.ctx.profile_dir / 'modlist.txt').read_bytes()
        self.stale()
        for mode in ('missing_cell', 'missing_world', 'no_summary', 'truncated', 'nonzero', 'failed', 'skipped', 'changed_input'):
            with self.subTest(mode=mode):
                self.mode(mode)
                with self.assertRaises(ValueError): self.generate()
                self.assertEqual((prev, before, False), (self.accepted_bytes(), (self.ctx.profile_dir / 'modlist.txt').read_bytes(), (self.mo2 / 'modops' / '.grass-generation.lock').exists()))
        self.setUp()
        self.config['seasons'] = 'on'
        self.save_config()
        self.assertEqual(6, self.generate()['cgid_count'])
        prev_s = self.accepted_bytes()
        self.stale()
        self.mode('missing_season')
        with self.assertRaises(ValueError): self.generate()
        self.assertEqual(prev_s, self.accepted_bytes())
        self.setUp()
        self.config['worlds'] = ['0x3C']
        self.save_config()
        self.assertEqual(2, self.generate()['cgid_count'])
        self.config['worlds'] = ['0xBAD']
        self.save_config()
        with self.assertRaises(ValueError): self.generate()
        self.setUp()
        self.generate()
        cell = next((self.output / 'Grass').glob('*.cgid'))
        orig = cell.read_bytes()
        cell.write_bytes(b'bad')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        cell.write_bytes(orig)
        (self.mo2 / 'overwrite' / 'Grass').mkdir(parents=True)
        (self.mo2 / 'overwrite' / 'Grass' / 'Unexpectedx0000y0000.cgid').write_bytes(b'\0' * 4)
        prev_c = self.accepted_bytes()
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        with self.assertRaises(ValueError): self.generate()
        self.assertEqual(prev_c, self.accepted_bytes())

    def test_timeout_terminates_owned_fake_and_preserves_previous(self):
        self.generate()
        prev = self.accepted_bytes()
        self.stale()
        self.mode('timeout')
        checked, orig_temp = [], stability.inherited_temp_dir
        @contextlib.contextmanager
        def inspect_log(*args, **kwargs):
            with orig_temp(*args, **kwargs) as run:
                try: yield run
                finally:
                    log = run / 'fasterngio.log'
                    self.assertTrue(log.is_file())
                    probe = log.with_name('fasterngio.rename-check')
                    log.rename(probe)
                    probe.rename(log)
                    checked.append(True)
        with mock.patch.object(stability, 'inherited_temp_dir', inspect_log), self.assertRaises(subprocess.TimeoutExpired): self.generate(timeout_seconds=6.0)
        pid_file = self.game / 'Data' / 'fake-grass-child.pid'
        self.assertTrue(checked == [True] and pid_file.is_file())
        child_pid = int(pid_file.read_text(encoding='ascii'))
        self.assertGreater(child_pid, 0)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL('kernel32', use_last_error=True)
            k.OpenProcess.argtypes, k.OpenProcess.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
            k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = (wintypes.HANDLE, wintypes.DWORD), wintypes.DWORD
            k.CloseHandle.argtypes = (wintypes.HANDLE,)
            h = k.OpenProcess(0x00100000, False, child_pid)
            if h:
                try: self.assertEqual(0, k.WaitForSingleObject(h, 0), 'child still holds the log after timeout')
                finally: k.CloseHandle(h)
            else: self.assertEqual(87, ctypes.get_last_error(), 'child status could not be verified')
        self.assertEqual((prev, False), (self.accepted_bytes(), (self.mo2 / 'modops' / '.grass-generation.lock').exists()))

    def test_timeout_child_exiting_access_denied_waits_for_verified_exit(self):
        """ERROR_ACCESS_DENIED during taskkill race must not replace TimeoutExpired."""
        if os.name != 'nt': self.skipTest('Windows TerminateProcess semantics')
        import ctypes
        class TimedOutProcess:
            pid, returncode, killed = 424242, None, False
            poll = lambda self: self.returncode
            def communicate(self, timeout):
                if self.returncode is None: raise subprocess.TimeoutExpired('fake MO2', timeout)
                return ('', None)
            def kill(self): self.killed, self.returncode = True, -9
        class ExitingChildKernel:
            def __init__(self, exits): self.exits, self.waits, self.terminated, self.closed = exits, [], [], []
            def WaitForSingleObject(self, handle, ms):
                self.waits.append((handle, ms))
                ctypes.set_last_error(87)
                return 0x102 if ms == 0 else (0 if self.exits else 0x102)
            def TerminateProcess(self, handle, code):
                self.terminated.append((handle, code))
                ctypes.set_last_error(5)
                return 0
            CloseHandle = lambda self, handle: self.closed.append(handle)
        for exits in (True, False):
            with self.subTest(descendant_exits=exits):
                proc, kern, run = TimedOutProcess(), ExitingChildKernel(exits), self.base / f'grass-timeout-{exits}'
                run.mkdir()
                with mock.patch.object(stability.subprocess, 'Popen', return_value=proc), mock.patch.object(stability, '_grass_windows_descendant_handles', return_value=(kern, [12345])), mock.patch.object(stability, 'terminate_tree') as tree, self.assertRaises(subprocess.TimeoutExpired if exits else RuntimeError) as raised:
                    stability._grass_run(self.ctx, self.game / 'fake.exe', [], 0.1, run)
                if not exits: self.assertIn('descendant did not exit', str(raised.exception))
                self.assertTrue((kern.terminated, kern.closed, proc.killed) == ([(12345, 1)], [12345], True) and any(ms > 0 for _, ms in kern.waits) and tree.called)

    def test_publication_rollback_safety_errors_and_guards(self):
        self.generate()
        prev, modlist, write_t = self.accepted_bytes(), self.ctx.profile_dir / 'modlist.txt', modops.write_text
        before = modlist.read_bytes()
        self.stale()
        fail_p = lambda p, c: (_ for _ in ()).throw(OSError('injected profile write failure')) if p == modlist else write_t(p, c)
        with mock.patch.object(modops, 'write_text', side_effect=fail_p), self.assertRaises(OSError): self.generate()
        self.assertEqual((prev, before), (self.accepted_bytes(), modlist.read_bytes()))
        rename, write_b = Path.rename, Path.write_bytes
        fail_pub = lambda p, c: (_ for _ in ()).throw(OSError('injected publication failure')) if p == modlist else write_t(p, c)
        fail_ren = lambda p, t: (_ for _ in ()).throw(OSError('injected target restore failure')) if p.name == 'previous' else rename(p, t)
        with mock.patch.object(modops, 'write_text', side_effect=fail_pub), mock.patch.object(Path, 'rename', fail_ren), self.assertRaises(stability.GrassSafetyError) as c1: self.generate()
        self.assertTrue(isinstance(c1.exception, OSError) and isinstance(c1.exception.__cause__, OSError) and 'injected publication failure' in str(c1.exception) and 'injected target restore failure' in str(c1.exception) and 'injected target restore failure' in str(c1.exception.__cause__))
        def fail_pub2(p, c):
            if p == modlist:
                write_b(p, b'partial profile')
                raise OSError('injected publication failure')
            return write_t(p, c)
        fail_wb = lambda p, c: (_ for _ in ()).throw(OSError('injected profile restore failure')) if p == modlist and p.read_bytes() == b'partial profile' else write_b(p, c)
        with mock.patch.object(modops, 'write_text', side_effect=fail_pub2), mock.patch.object(Path, 'write_bytes', fail_wb), self.assertRaises(stability.GrassSafetyError) as c2: self.generate()
        self.assertTrue(isinstance(c2.exception, OSError) and isinstance(c2.exception.__cause__, OSError) and 'injected publication failure' in str(c2.exception) and 'injected profile restore failure' in str(c2.exception) and 'injected profile restore failure' in str(c2.exception.__cause__))
        self.setUp()
        err = OSError('backup unavailable')
        with mock.patch.object(modops, 'snapshot', side_effect=err), self.assertRaises(stability.GrassSafetyError) as c3: self.generate()
        self.assertTrue(isinstance(c3.exception, OSError) and c3.exception.__cause__ is err and 'backup unavailable' in str(c3.exception))
        with mock.patch('modops_worldqa.mo2_running', return_value=True), self.assertRaises(ValueError): self.generate()
        for key in ('sha256', 'exe_sha256'):
            with self.subTest(key=key):
                old, self.config[key] = self.config[key], '0' * 64
                self.save_config()
                with self.assertRaises(modops.ModopsError): self.generate()
                self.config[key] = old
        self.assertEqual(([], False), (self.commands, self.output.exists()))

    def test_rebuild_consumer_config_and_exit_receipt_checks(self):
        self.generate()
        self.config['worlds'] = ['0x3C']
        self.save_config()
        rep = self.generate()
        self.assertEqual((2, {'Tamrielx0000y0000.cgid', 'Tamrielx-001y0002.cgid'}, 'ALREADY_DONE'), (rep['cgid_count'], {p.name for p in (self.output / 'Grass').glob('*.cgid')}, stability.grass_precache(self.ctx)['status']))
        self.setUp()
        self.mo2_does_nothing = True
        with self.assertRaises(ValueError) as caught: self.generate()
        self.assertTrue('no exit receipt' in str(caught.exception) and not self.output.exists() and not (self.mo2 / 'modops' / '.grass-generation.lock').exists())
        self.setUp()
        self.mo2_does_nothing = False
        ini = self.overwrite_ini('\ufeff[GrassConfig]\r\n; keep me\r\nUse-grass-cache = false ; owner note\r\nOnly-load-from-cache = false\r\n[Other]\r\nUse-grass-cache = false\r\n')
        r_cfg = self.generate()
        data = ini.read_bytes().decode('utf-8')
        self.assertTrue(('PASS', True, ['Use-grass-cache = true ; owner note', 'Use-grass-cache = false'], 'false', True) ==
                        (r_cfg['status'], r_cfg['consumer_config']['enabled'], [l for l in data.splitlines() if l.startswith('Use-grass-cache')],
                         modops.load_json(self.output / '.modops-grass.json')['consumer_config']['previous'],
                         modops.load_json(self.output / '.modops-grass.json')['consumer_config']['enabled_by_publication']) and data.startswith('\ufeff[GrassConfig]\r\n; keep me\r\n'))
        before = ini.read_bytes()
        ini.write_bytes(before.replace(b'Use-grass-cache = true', b'Use-grass-cache = false', 1))
        flipped = ini.read_bytes()
        st = stability.grass_precache(self.ctx)
        self.assertTrue((st['status'], st['cache_status'], ini.read_bytes()) == ('NEEDS_CONSUMER_CONFIG', 'ALREADY_DONE', flipped) and 'Use-grass-cache = true' in st['note'])
        self.assertEqual(('ALREADY_DONE', before, 1), (self.generate()['status'], ini.read_bytes(), len(self.commands)))
        self.setUp()
        ini2 = self.overwrite_ini()
        self.assertFalse(ini2.exists())
        self.generate()
        self.assertEqual(('[GrassConfig]\nUse-grass-cache = true\n', 'ALREADY_DONE'), (ini2.read_text(), stability.grass_precache(self.ctx)['status']))
        ini2.write_text('[GrassConfig]\nUse-grass-cache = true\nRay-cast-height = 99\n')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        g_ini = self.game / 'Data' / 'SKSE' / 'Plugins' / 'GrassControl.ini'
        g_ini.parent.mkdir(parents=True)
        g_ini.write_text('[GrassConfig]\nUse-grass-cache = false\n')
        with self.assertRaises(ValueError) as c_g: self.generate()
        self.assertTrue('Use-grass-cache = true' in str(c_g.exception) and g_ini.read_text() == '[GrassConfig]\nUse-grass-cache = false\n' and not self.output.exists() and (self.ctx.profile_dir / 'modlist.txt').read_text() == '# Owner order\n')
        self.setUp()
        self.generate()
        prev_cfg = self.accepted_bytes()
        self.overwrite_ini('[GrassConfig]\nUse-grass-cache = false\n')
        self.stale()
        with mock.patch.object(stability.os, 'replace', side_effect=OSError('injected config write failure')), self.assertRaises(OSError): self.generate()
        self.assertEqual((prev_cfg, '[GrassConfig]\nUse-grass-cache = false\n'), (self.accepted_bytes(), self.overwrite_ini().read_text()))

    def test_large_files_and_pgpatcher_hash_cache(self):
        path = self.game / 'Data' / 'meshes' / 'terrain.nif'
        path.write_bytes(b'a' * 100)
        hashed, real = [], modops.sha256
        with mock.patch.object(stability, 'GRASS_HASH_MAX', 30), mock.patch.object(modops, 'sha256', lambda t: hashed.append(Path(t).name) or real(t)):
            self.generate()
            self.assertTrue('terrain.nif' not in hashed and 'Skyrim.esm' in hashed)
            st = path.stat()
            path.write_bytes(b'b' * 100)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
            path.write_bytes(b'b' * 101)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        mod = self.mo2 / 'mods' / 'PGPatcher Output' / 'meshes'
        mod.mkdir(parents=True)
        big, small = mod / 'big.nif', mod / 'small.nif'
        big.write_bytes(b'a' * 100)
        small.write_bytes(b'b' * 10)
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+PGPatcher Output\n# Owner order\n')
        with mock.patch.object(stability, 'GRASS_HASH_MAX', 30):
            fp = lambda: stability._grass_inputs(self.ctx, stability._grass_config(self.ctx))[0]
            h2 = []
            with mock.patch.object(modops, 'sha256', lambda t: h2.append(Path(t).name) or real(t)): first, again = fp(), fp()
            self.assertEqual((first, 1), (again, h2.count('big.nif')))
            st2 = big.stat()
            for p in (big, small): os.utime(p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 5_000_000_000))
            self.assertEqual(first, fp())
            big.write_bytes(b'c' * 100)
            self.assertTrue(first != fp() and sum(k.endswith('big.nif') for k in stability._GRASS_HASH_CACHE) == 1)

    def test_c15_seasons_serialization_is_runtime_state(self):
        self.generate()
        ser = self.mo2 / 'overwrite' / 'Seasons' / 'Serialization.ini'
        ser.parent.mkdir(parents=True, exist_ok=True)
        ser.write_bytes(b'[Saves]\nuLoadOrderHash=123\n')
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        self.assertTrue(all(modops.RUNTIME_WRITTEN.fullmatch(r) for r in ('seasons/serialization.ini', 'prismaui/views/dynamicnpcs/report.html')))
        self.assertIsNone(modops.RUNTIME_WRITTEN.fullmatch('seasons/mainformswap_win.ini'))
        for path in (self.game / 'Data' / 'Seasons' / 'Rules_WIN.ini', self.mo2 / 'overwrite' / 'Seasons' / 'MainFormSwap_WIN.ini'):
            with self.subTest(path=path.name):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'[Forms]\nx=1\n')
                self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
                path.unlink()
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])


class GrassFilesScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'Grass'
        self.root.mkdir()
    def put(self, name, raw=b'\0' * 4):
        (path := self.root / name).parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
        return {'sha256': hashlib.sha256(raw).hexdigest(), 'size': len(raw)}
    def test_dotfiles_are_ignored_and_small_scans_stay_synchronous(self):
        self.assertEqual({}, stability._grass_files(self.root / 'absent'))
        for name in ('.cgid', 'note.txt', 'sub/note.txt'): self.put(name, b'x')
        want = {'..cgid': self.put('..cgid'), '.a.cgid': self.put('.a.cgid'), 'b.cgid': self.put('B.CGID', b'blades')}
        with mock.patch.object(concurrent.futures, 'ThreadPoolExecutor', side_effect=AssertionError('small scan used threads')):
            got = stability._grass_files(self.root)
        self.assertEqual((want, list(want)), (got, list(got)))
    def test_nested_cache_is_rejected(self):
        self.put('sub/x.cgid')
        with self.assertRaisesRegex(ValueError, '^grass cache must have unique flat filenames$'): stability._grass_files(self.root)
    def test_parallel_scan_reads_every_byte_and_rejects_truncation(self):
        want = {f'w{i:04}.cgid': self.put(f'W{i:04}.cgid', b'data%d' % i if i % 2 else b'\0' * 4) for i in range(260)}
        real = concurrent.futures.ThreadPoolExecutor
        with mock.patch.object(real, 'submit', autospec=True, side_effect=real.submit) as submit, mock.patch.object(concurrent.futures, 'ThreadPoolExecutor', wraps=real) as pool:
            got = stability._grass_files(self.root)
        self.assertEqual((want, sorted(want)), (got, list(got)))
        pool.assert_called_once_with(max_workers=16)
        self.assertTrue(1 < submit.call_count <= 16, submit.call_count)
        st = (path := self.root / 'W0001.cgid').stat()
        want['w0001.cgid'] = self.put(path.name, b'DATA1')
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(want, stability._grass_files(self.root))  # same size and mtime: no stat cache
        self.put('W0259.cgid', b'\0')
        with self.assertRaisesRegex(ValueError, '^truncated or invalid empty grass cache: w0259.cgid$'): stability._grass_files(self.root)

class Mo2ErrorDialogGuard(unittest.TestCase):
    # hwnd: (pid, visible, title, class)
    WINDOWS = {1: (77, True, '錯誤', 'Qt671QWindowIcon'), 2: (77, True, 'Error', '#32770'), 3: (77, True, 'ModOrganizer', 'Qt671QWindowIcon'),
               4: (99, True, 'Error', '#32770'), 5: (77, False, '錯誤', 'Qt671QWindowIcon'), 6: (77, True, '無法接收次要程序的資料', 'Qt671QWindowIcon')}
    def close(self, pid=77, verify=lambda pid, start: True, **kw):
        posted, w = [], self.WINDOWS
        def text(buf, value):
            buf.value = value
            return len(value)
        u = SimpleNamespace(IsWindowVisible=lambda h: w[h][1], GetWindowTextW=lambda h, b, n: text(b, w[h][2]), GetClassNameW=lambda h, b, n: text(b, w[h][3]),
                            PostMessageW=lambda h, m, wp, lp: posted.append((h, m, wp, lp)) or True)
        n = stability.close_mo2_error_dialogs(pid, user32=u, enum_fn=lambda visit: [visit(None, h) for h in w], pid_fn=lambda h: w[h][0], verify_proc=verify, **kw)
        return n, posted
    def test_closes_only_owned_visible_error_boxes(self):
        self.assertEqual((2, [(1, 0x0010, 0, 0), (2, 0x0010, 0, 0)]), self.close())
        seen = []
        self.assertEqual((0, []), self.close(verify=lambda pid, start: seen.append((pid, start)) or False, mo2_start=5))  # wrong exe or start time
        self.assertEqual([(77, 5)], seen)
        self.assertEqual((0, []), self.close(verify=lambda pid, start: start == 5, mo2_start=6))
        for pid in (True, False, 0, -1, None, 77.0):
            with self.subTest(pid=pid):
                self.assertEqual((0, []), self.close(pid=pid, verify=lambda *a: self.fail('verified a bad pid')))
    def test_guard_polls_only_real_or_injected_processes(self):
        with mock.patch.object(stability, 'close_mo2_error_dialogs', side_effect=AssertionError('fake proc touched OS windows')) as real:
            with stability.mo2_dialog_guard(SimpleNamespace(pid=77, poll=lambda: None), interval=0.001): threading.Event().wait(0.05)
        real.assert_not_called()
        calls, done, polls = [], threading.Event(), iter([None, None, None])
        def closer(pid):
            calls.append(pid)
            if len(calls) >= 2: done.set()
        proc = SimpleNamespace(pid=77, poll=lambda: next(polls, 0))
        with stability.mo2_dialog_guard(proc, interval=0.001, close_fn=closer): self.assertTrue(done.wait(5))
        self.assertTrue(2 <= len(calls) <= 3 and set(calls) == {77})
        self.assertLessEqual(stability.mo2_dialog_guard.__wrapped__.__kwdefaults__["interval"], 0.25)  # error box gone within 250 ms
    def test_guard_sweeps_sibling_mo2_pids(self):
        class Proc(subprocess.Popen):  # a real Popen type without a child process
            pid, _child_created, poll = 77, False, lambda self: 0  # secondary IPC exited before the first tick
        swept, hit = [], threading.Event()
        def close(pid):
            swept.append(pid)
            if {77, 88} <= set(swept): hit.set()
        with mock.patch.object(stability.os, "name", "nt"), mock.patch.object(stability, "_tasklist_pids", return_value={88}), mock.patch.object(stability, "close_mo2_error_dialogs", side_effect=close):
            with stability.mo2_dialog_guard(Proc.__new__(Proc), interval=0.001):  # swept while launch still waits inside the guard
                self.assertTrue(hit.wait(5))
                self.assertLessEqual({77, 88}, set(swept))

if __name__ == '__main__':
    unittest.main()
