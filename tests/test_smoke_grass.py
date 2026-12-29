import concurrent.futures, contextlib, hashlib, os, shlex, subprocess, sys, tempfile, threading, time, unittest
from types import SimpleNamespace
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops, put, pm, pn, po, rbytes, rtxt, md, ae, at
import modops_rules, modops_stability as stability
import json
_jl = json.loads
FAKE_GENERATOR = 'import argparse, os, sys, time\nfrom pathlib import Path\np = argparse.ArgumentParser()\nfor n in (\'data\', \'plugins\', \'out\', \'world\', \'reject\', \'placement\', \'game-ini-dir\', \'seasons\'): p.add_argument(\'--\' + n, required=True)\np.add_argument(\'--write-empty-cells\', action=\'store_true\', required=True)\na = p.parse_args()\nif a.reject != \'cpu\' or a.placement != \'vanilla\': sys.exit(9)\nout = Path(a.out)\nif list(out.iterdir()): sys.exit(8)\nmf = Path(a.data) / \'fake-grass-mode.txt\'\nmode = mf.read_text() if mf.exists() else \'ok\'\nworlds = [(\'Tamriel\', \'0000003C\', [(0, 0), (-1, 2)]), (\'RiftenWorld\', \'00016BB4\', [(0, 0)])]\nif a.world != \'all\': worlds = [w for w in worlds if int(w[1], 16) in {int(x, 16) for x in a.world.split(\',\')}]\nelse: print(f\'{len(worlds)} worldspace(s) with LAND records\')\nif mode == \'missing_world\': worlds = worlds[:1]\ncount = 0\nfor world, fid, cells in worlds:\n    print(f\'world {world} ({fid}): {len(cells)} cell(s) -> {out}\')\n    seasons = [\'plain\', \'WIN\'] if a.seasons == \'on\' else [\'plain\']\n    if len(seasons) > 1: print(\'seasons: pass 1 of 1: plain, WIN\')\n    for x, y in cells:\n        for s in seasons:\n            if (mode == \'missing_cell\' and x == -1) or (mode == \'missing_season\' and s == \'WIN\' and x == -1): continue\n            (out / f\'{world}x{x:04}y{y:04}{"" if s == "plain" else "." + s}.cgid\').write_bytes(b\'\\0\' if mode == \'truncated\' else b\'\\0\' * 4 if mode == \'some_empty\' and x == -1 else b\'\\1\\0\\0\\0B\')\n            count += 1\nif mode == \'changed_input\': (Path(a.data) / \'meshes\' / \'terrain.nif\').write_bytes(b\'changed in generator\')\nif mode == \'timeout\': (Path(a.data) / \'fake-grass-child.pid\').write_text(str(os.getpid()), encoding=\'ascii\'), time.sleep(60)\nif mode == \'nonzero\': sys.exit(7)\nif mode != \'no_summary\': print(f\'{"all " + str(len(worlds)) + " worldspace(s): " if len(worlds) > 1 else ""}wrote {count} file(s), skipped {int(mode == "skipped")}, empty 0, failed {int(mode == "failed")}, blades=0 rejected=0 in 0.01s\')'
_REAL_POPEN = subprocess.Popen
class GrassPrecacheSmoke(FakeMO2, unittest.TestCase):
    mo2_does_nothing = False
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.pf('modlist.txt'), '# Owner order\n')
        modops.write_text(self.pf('plugins.txt'), '*Skyrim.esm\n')
        put(self.game / 'Data/Skyrim.esm', b'synthetic plugin input')
        (self.game / 'Data/meshes').mkdir()
        put(self.game / 'Data/meshes/terrain.nif', b'original mesh')
        self.config = _jl(
            '{"backend":"fasterngio","version":"1.6","url":"https://github.com/panthuncia/FasterNGIO/releases/dow'
            'nload/1.6/FasterNGIO-Windows.zip","worlds":["all"],"reject":"cpu","placement":"vanilla","seasons":"a'
            'uto","empty_cells":"write","output_mod":"Grass Cache"}'
        )
        put(self.ctx.tools / 'fasterngio/pinned/FasterNGIO.exe', FAKE_GENERATOR.encode('utf-8'))
        self.save_config()
        self.output, self.real_popen, self.commands = (self.mp('Grass Cache'), _REAL_POPEN, [])
        for p in (po(stability.subprocess, 'Popen', se=self.fake_mo2), pm('modops_worldqa.mo2_running', False), pm('modops.skyrim_running', False),
            pm('modops_stability.await_helpers_exit', True), pm('urllib.request.urlopen', se=AssertionError('offline test attempted download'))):
            p.start()
            self.addCleanup(p.stop)
    save_config = lambda self: modops.write_json(self.ctx.catalogue, {'entries': [], 'grass_generator': self.config})
    mode = lambda self, value: (self.game / 'Data/fake-grass-mode.txt').write_text(value, 'utf-8')
    generate = lambda self, **kwargs: stability.grass_precache(self.ctx, execute=True, **kwargs)
    accepted_bytes = lambda self: {p.relative_to(self.output).as_posix(): rbytes(p) for p in self.output.rglob('*') if p.is_file()}
    def fake_mo2(self, command, **kwargs):
        if command[:1] == ['taskkill']: return self.real_popen(command, **kwargs)
        self.commands.append(command)
        assert command[:4] == [str(self.mo2 / 'ModOrganizer.exe'), '-p', 'Smoke', 'run'], 'generator did not use the selected MO2 profile'
        if self.mo2_does_nothing: return self.real_popen([sys.executable, '-c', 'pass'], **kwargs)
        args = [s[1:-1] if s.startswith('"') and s.endswith('"') else s for s in shlex.split(command[5], posix=False)]
        return self.real_popen([command[6], '-B', *args[:3], sys.executable, '-B', *args[3:]], **kwargs)
    def stale(self):
        p = self.game / 'Data/meshes/terrain.nif'
        put(p, rbytes(p) + b' changed')
    def overwrite_ini(self, text=None):
        p = self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini'
        if text is not None:
            put(p, text.encode('utf-8'))
        return p
    def test_publish_reuse_legacy_and_pregenerated_admission(self):
        rep = self.generate()
        receipt = modops.load_json(self.output / '.modops-grass.json')
        self.assertEqual(('PASS', 'UNVERIFIED', 3, {'tamriel', 'riftenworld'}, 2, True, 'ALREADY_DONE', 1, '+Grass Cache\n# Owner order\n', False, False), (rep['status'], rep['runtime_evidence'], rep['cgid_count'], set(receipt['completeness']['worlds']), receipt['completeness']['worlds']['tamriel']['cells'], (Path(rep['snapshot']) / 'manifest.json').is_file(), stability.grass_precache(self.ctx)['status'], len(self.commands), (self.ctx.profile_dir / 'modlist.txt').read_text(), (self.game / 'PrecacheGrass.txt').exists(), (self.mo2 / 'overwrite' / 'Grass').exists()))
        self.setUp()
        modops.write_json(self.pf('.modops-grass.json'), {'status': 'PASS'})
        md(self.output / 'Grass')
        put(self.output / 'Grass/Tamrielx0000y0000.cgid', b'\x00' * 4)
        for pfx in ('-', '+'):
            modops.write_text(self.pf('modlist.txt'), pfx + 'Grass Cache\n')
            ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        ae([], self.commands)
        self.setUp()
        imported = self.mp('Imported Cache')
        imported.mkdir()
        modops.write_text(self.pf('modlist.txt'), '+Imported Cache\n')
        self.generate()
        imported.rmdir()
        self.output.rename(imported)
        for line, expected in (('+Imported Cache\n', 'PREGENERATED'), ('-Imported Cache\n', 'NEEDS_PRECACHE')):
            modops.write_text(self.pf('modlist.txt'), line)
            ae(expected, stability.grass_precache(self.ctx)['status'])
    def test_cells_without_grass_leave_no_file_and_change_nothing_else(self):
        self.generate()
        full = {n: b for n, b in self.accepted_bytes().items() if n.endswith('.cgid')}
        self.mode('some_empty'), self.stale(), self.generate()
        ae({n: b for n, b in full.items() if 'x-001' not in n}, {n: b for n, b in self.accepted_bytes().items() if n.endswith('.cgid')})
        receipt = modops.load_json(self.output / '.modops-grass.json')['completeness']
        ae((['tamrielx-001y0002.cgid'], 2, 'ALREADY_DONE'), (receipt['empty'], receipt['worlds']['tamriel']['cells'],
            stability.grass_precache(self.ctx)['status']))
        next((self.output / 'Grass').glob('*.cgid')).unlink()
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
    def test_invalidation_inputs_shadowed_files_and_unmodified_play_files(self):
        changes = [self.game / 'Data/Skyrim.esm', self.game / 'Data/World.bsa', self.ini / 'Skyrim.ini', self.game / 'Data/Seasons/Rules_WIN.ini']
        for p in changes: (p.parent.mkdir(parents=True, exist_ok=True), p.write_bytes(b'[Grass]\nx=1\n'))
        self.generate()
        for p in changes:
            orig = rbytes(p)
            with self.subTest(path=p.name):
                put(p, b'[Grass]\nx=2\n')
                ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
                put(p, orig)
        self.config['seasons'] = 'off'
        self.save_config()
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        for name, payload in (('Low', b'low'), ('High', b'high')):
            md(self.mp(name) / 'meshes')
            put(self.mp(name) / 'meshes/terrain.nif', payload)
        modops.write_text(self.pf('modlist.txt'), '+High\n+Low\n')
        self.generate()
        put(self.mp('Low/meshes/terrain.nif'), b'new losing input')
        ae('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        modops.write_text(self.pf('modlist.txt'), '+Grass Cache\n+Low\n+High\n')
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        self.generate()
        for rel, root in (('textures/a.dds', self.game / 'Data'), ('lodsettings/x.ini', self.game / 'Data'), ('mcm/settings/combat.ini', self.mo2 / 'overwrite'), ('shadercache/info.ini', self.mo2 / 'overwrite'), ('SKSE/Plugins/crashlogger.ini', self.mo2 / 'overwrite'), ('meshes/terrain.btr', self.game / 'Data')):
            p = root / rel
            put(p, b'play')
        put(self.ini / 'SkyrimPrefs.ini', '[Display]\nfoo=1\n')
        ae('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
    def test_failed_modes_seasons_worlds_and_corrupt_collision(self):
        self.generate()
        prev = self.accepted_bytes()
        before = rbytes(self.pf('modlist.txt'))
        self.stale()
        for mode in _jl('["missing_cell","missing_world","no_summary","truncated","nonzero","failed","skipped","changed_input"]'):
            with self.subTest(mode=mode):
                self.mode(mode)
                with self.assertRaises(ValueError): self.generate()
                ae((prev, before, False), (self.accepted_bytes(), rbytes(self.pf('modlist.txt')),
                    (self.mo2 / 'modops/.grass-generation.lock').exists()))
        self.setUp()
        self.config['seasons'] = 'on'
        self.save_config()
        ae(6, self.generate()['cgid_count'])
        prev_s = self.accepted_bytes()
        self.stale()
        self.mode('missing_season')
        with self.assertRaises(ValueError): self.generate()
        ae(prev_s, self.accepted_bytes())
        self.setUp()
        self.config['worlds'] = ['0x3C']
        self.save_config()
        ae(2, self.generate()['cgid_count'])
        self.config['worlds'] = ['0xBAD']
        self.save_config()
        with self.assertRaises(ValueError): self.generate()
        self.setUp()
        self.generate()
        cell = next((self.output / 'Grass').glob('*.cgid'))
        orig = rbytes(cell)
        put(cell, b'bad')
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        put(cell, orig)
        md(self.mo2 / 'overwrite/Grass')
        put(self.mo2 / 'overwrite/Grass/Unexpectedx0000y0000.cgid', b'\x00' * 4)
        prev_c = self.accepted_bytes()
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        with self.assertRaises(ValueError): self.generate()
        ae(prev_c, self.accepted_bytes())
    def test_timeout_terminates_owned_fake_and_preserves_previous(self):
        self.generate()
        prev = self.accepted_bytes()
        self.stale()
        self.mode('timeout')
        checked = []
        orig_temp = stability.inherited_temp_dir
        @contextlib.contextmanager
        def inspect_log(*args, **kwargs):
            with orig_temp(*args, **kwargs) as run:
                try: yield run
                finally:
                    log = run / 'fasterngio.log'
                    at(log.is_file())
                    probe = log.with_name('fasterngio.rename-check')
                    log.rename(probe)
                    probe.rename(log)
                    checked.append(True)
        pid_file = self.game / 'Data/fake-grass-child.pid'
        real_wait = stability._grass_wait
        def wait_from_its_start(proc, out, _deadline):  # a busy PC needs longer than any fixed limit to start the fake
            end = time.monotonic() + CHILD_LIMIT
            while not pid_file.is_file() and time.monotonic() < end: time.sleep(0.05)
            return real_wait(proc, out, time.monotonic() + 0.5)
        with pn(stability, 'inherited_temp_dir', inspect_log), pn(stability, '_grass_wait',
            wait_from_its_start), self.assertRaises(subprocess.TimeoutExpired): self.generate(timeout_seconds=CHILD_LIMIT)
        at(checked == [True] and pid_file.is_file())
        child_pid = int(pid_file.read_text(encoding='ascii'))
        self.assertGreater(child_pid, 0)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL('kernel32', use_last_error=True)
            k.OpenProcess.argtypes, k.OpenProcess.restype = ((wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE)
            k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = ((wintypes.HANDLE, wintypes.DWORD), wintypes.DWORD)
            k.CloseHandle.argtypes = (wintypes.HANDLE,)
            h = k.OpenProcess(1048576, False, child_pid)
            if h:
                try: ae(0, k.WaitForSingleObject(h, 0), 'child still holds the log after timeout')
                finally: k.CloseHandle(h)
            else: ae(87, ctypes.get_last_error(), 'child status could not be verified')
        ae((prev, False), (self.accepted_bytes(), (self.mo2 / 'modops/.grass-generation.lock').exists()))
    def test_timeout_child_exiting_access_denied_waits_for_verified_exit(self):
        if os.name != 'nt': self.skipTest('Windows TerminateProcess semantics')
        import ctypes
        class TimedOutProcess:
            pid = 424242
            returncode = None
            killed = False
            poll = lambda self: self.returncode
            def communicate(self, timeout):
                if self.returncode is None: raise subprocess.TimeoutExpired('fake MO2', timeout)
                return ('', None)
            def kill(self): self.killed, self.returncode = (True, -9)
        class ExitingChildKernel:
            def __init__(self, exits): self.exits, self.waits, self.terminated, self.closed = (exits, [], [], [])
            def WaitForSingleObject(self, handle, ms):
                self.waits.append((handle, ms))
                ctypes.set_last_error(87)
                return 258 if ms == 0 else 0 if self.exits else 258
            def TerminateProcess(self, handle, code):
                self.terminated.append((handle, code))
                ctypes.set_last_error(5)
                return 0
            CloseHandle = lambda self, handle: self.closed.append(handle)
        for exits in (True, False):
            with self.subTest(descendant_exits=exits):
                proc = TimedOutProcess()
                kern = ExitingChildKernel(exits)
                run = self.base / f'grass-timeout-{exits}'
                run.mkdir()
                with mock.patch.object(stability.subprocess, 'Popen', return_value=proc), mock.patch.object(stability, '_grass_windows_descendant_handles', return_value=(kern, [12345])), mock.patch.object(stability, 'terminate_tree') as tree, self.assertRaises(subprocess.TimeoutExpired if exits else RuntimeError) as raised: stability._grass_run(self.ctx, self.game / 'fake.exe', [], 0.1, run)
                if not exits: self.assertIn('descendant did not exit', str(raised.exception))
                at((kern.terminated, kern.closed, proc.killed) == ([(12345, 1)], [12345], True) and any((ms > 0 for _, ms in kern.waits)) and tree.called)
    def test_publication_rollback_safety_errors_and_guards(self):
        self.generate()
        prev, modlist, write_t = (self.accepted_bytes(), self.pf('modlist.txt'), modops.write_text)
        before = rbytes(modlist)
        self.stale()
        fail_p = lambda p, c: (_ for _ in ()).throw(OSError('injected profile write failure')) if p == modlist else write_t(p, c)
        with po(modops, 'write_text', se=fail_p), self.assertRaises(OSError): self.generate()
        ae((prev, before), (self.accepted_bytes(), rbytes(modlist)))
        rename = Path.rename
        write_b = Path.write_bytes
        fail_pub = lambda p, c: (_ for _ in ()).throw(OSError('injected publication failure')) if p == modlist else write_t(p, c)
        fail_ren = lambda p, t: (_ for _ in ()).throw(OSError('injected target restore failure')) if p.name == 'previous' else rename(p, t)
        with po(modops, 'write_text', se=fail_pub), pn(Path, 'rename', fail_ren), self.assertRaises(stability.GrassSafetyError) as c1: self.generate()
        self.assertTrue(isinstance(c1.exception, OSError) and isinstance(c1.exception.__cause__, OSError) and ('injected publication failure' in str(c1.exception)) and ('injected target restore failure' in str(c1.exception)) and ('injected target restore failure' in str(c1.exception.__cause__)))
        def fail_pub2(p, c):
            if p == modlist:
                write_b(p, b'partial profile')
                raise OSError('injected publication failure')
            return write_t(p, c)
        fail_wb = lambda p, c: (_ for _ in ()).throw(OSError('injected profile restore failure')) if p == modlist and p.read_bytes() == b'partial profile' else write_b(p, c)
        with po(modops, 'write_text', se=fail_pub2), pn(Path, 'write_bytes', fail_wb), self.assertRaises(stability.GrassSafetyError) as c2: self.generate()
        self.assertTrue(isinstance(c2.exception, OSError) and isinstance(c2.exception.__cause__, OSError) and ('injected publication failure' in str(c2.exception)) and ('injected profile restore failure' in str(c2.exception)) and ('injected profile restore failure' in str(c2.exception.__cause__)))
        self.setUp()
        err = OSError('backup unavailable')
        with po(modops, 'snapshot', se=err), self.assertRaises(stability.GrassSafetyError) as c3: self.generate()
        at(isinstance(c3.exception, OSError) and c3.exception.__cause__ is err and ('backup unavailable' in str(c3.exception)))
        with pm('modops_worldqa.mo2_running', True), self.assertRaises(ValueError): self.generate()
        ae(([], False), (self.commands, self.output.exists()))
    def test_rebuild_consumer_config_and_exit_receipt_checks(self):
        self.generate()
        self.config['worlds'] = ['0x3C']
        self.save_config()
        rep = self.generate()
        ae((2, {'Tamrielx0000y0000.cgid', 'Tamrielx-001y0002.cgid'}, 'ALREADY_DONE'), (rep['cgid_count'],
            {p.name for p in (self.output / 'Grass').glob('*.cgid')}, stability.grass_precache(self.ctx)['status']))
        self.setUp()
        self.mo2_does_nothing = True
        with self.assertRaises(ValueError) as caught: self.generate()
        at('no exit receipt' in str(caught.exception) and (not self.output.exists()) and (not (self.mo2 / 'modops' / '.grass-generation.lock').exists()))
        self.setUp()
        self.mo2_does_nothing = False
        ini = self.overwrite_ini('\ufeff[GrassConfig]\r\n; keep me\r\nUse-grass-cache = false ; owner note\r\nOnly-load-from-cache = false\r\n[Other]\r\nUse-grass-cache = false\r\n')
        r_cfg = self.generate()
        data = rbytes(ini).decode('utf-8')
        self.assertTrue(('PASS', True, ['Use-grass-cache = true ; owner note', 'Use-grass-cache = false'], 'false', True) == (r_cfg['status'], r_cfg['consumer_config']['enabled'], [l for l in data.splitlines() if l.startswith('Use-grass-cache')], modops.load_json(self.output / '.modops-grass.json')['consumer_config']['previous'], modops.load_json(self.output / '.modops-grass.json')['consumer_config']['enabled_by_publication']) and data.startswith('\ufeff[GrassConfig]\r\n; keep me\r\n'))
        before = rbytes(ini)
        put(ini, before.replace(b'Use-grass-cache = true', b'Use-grass-cache = false', 1))
        flipped = rbytes(ini)
        st = stability.grass_precache(self.ctx)
        at((st['status'], st['cache_status'], rbytes(ini)) == ('NEEDS_CONSUMER_CONFIG', 'ALREADY_DONE',
            flipped) and 'Use-grass-cache = true' in st['note'])
        ae(('ALREADY_DONE', before, 1), (self.generate()['status'], rbytes(ini), len(self.commands)))
        self.setUp()
        ini2 = self.overwrite_ini()
        self.assertFalse(ini2.exists())
        self.generate()
        ae(('[GrassConfig]\nUse-grass-cache = true\n', 'ALREADY_DONE'), (rtxt(ini2), stability.grass_precache(self.ctx)['status']))
        put(ini2, '[GrassConfig]\nUse-grass-cache = true\nRay-cast-height = 99\n')
        ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.setUp()
        g_ini = self.game / 'Data/SKSE/Plugins/GrassControl.ini'
        md(g_ini.parent)
        put(g_ini, '[GrassConfig]\nUse-grass-cache = false\n')
        with self.assertRaises(ValueError) as c_g: self.generate()
        self.assertTrue('Use-grass-cache = true' in str(c_g.exception) and g_ini.read_text() == '[GrassConfig]\nUse-grass-cache = false\n' and (not self.output.exists()) and ((self.ctx.profile_dir / 'modlist.txt').read_text() == '# Owner order\n'))
        self.setUp()
        self.generate()
        prev_cfg = self.accepted_bytes()
        self.overwrite_ini('[GrassConfig]\nUse-grass-cache = false\n')
        self.stale()
        with po(stability.os, 'replace', se=OSError('injected config write failure')), self.assertRaises(OSError): self.generate()
        ae((prev_cfg, '[GrassConfig]\nUse-grass-cache = false\n'), (self.accepted_bytes(), self.overwrite_ini().read_text()))
    def test_c15_seasons_serialization_is_runtime_state(self):
        self.generate()
        ser = self.mo2 / 'overwrite/Seasons/Serialization.ini'
        put(ser, b'[Saves]\nuLoadOrderHash=123\n')
        ae('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        for path in (self.game / 'Data/Seasons/Rules_WIN.ini', self.mo2 / 'overwrite/Seasons/MainFormSwap_WIN.ini'):
            with self.subTest(path=path.name):
                put(path, b'[Forms]\nx=1\n')
                ae('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
                path.unlink()
        ae('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        rows = lambda: modops_rules.inputs(self.ctx, 'grass')
        swaps = self.mo2 / 'overwrite/Seasons/MainFormSwap_WIN.ini'
        put(swaps, b';A|B\n0x1~Skyrim.esm|0x2~Skyrim.esm\n')
        before = rows()
        put(swaps, b';A|B\n0x1~Skyrim.esm|0x2~Skyrim.esm\n\n;C|D\n0x3~DynDOLOD.esm|0x4~DynDOLOD.esm\n')  # LOD exists now
        ae(before, rows())
        put(swaps, b'0x1~Skyrim.esm|0x5~Skyrim.esm\n')
        self.assertNotEqual(before, rows())
class GrassFilesScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'Grass'
        self.root.mkdir()
    def put(self, name, raw=b'\x00' * 4):
        (path := (self.root / name)).parent.mkdir(exist_ok=True)
        put(path, raw)
        return {'sha256': hashlib.sha256(raw).hexdigest(), 'size': len(raw)}
    def test_dotfiles_are_ignored_and_small_scans_stay_synchronous(self):
        ae({}, stability._grass_files(self.root / 'absent'))
        for name in ('.cgid', 'note.txt', 'sub/note.txt'): self.put(name, b'x')
        want = {'..cgid': self.put('..cgid'), '.a.cgid': self.put('.a.cgid'), 'b.cgid': self.put('B.CGID', b'blades')}
        with po(concurrent.futures, 'ThreadPoolExecutor', se=AssertionError('small scan used threads')): got = stability._grass_files(self.root)
        ae((want, list(want)), (got, list(got)))
    def test_nested_cache_is_rejected(self):
        self.put('sub/x.cgid')
        with self.assertRaisesRegex(ValueError, '^grass cache must have unique flat filenames$'): stability._grass_files(self.root)
    def test_parallel_scan_reads_every_byte_and_rejects_truncation(self):
        want = {f'w{i:04}.cgid': self.put(f'W{i:04}.cgid', b'data%d' % i if i % 2 else b'\x00' * 4) for i in range(260)}
        real = concurrent.futures.ThreadPoolExecutor
        with po(real, 'submit', se=real.submit, autospec=True) as submit, po(concurrent.futures, 'ThreadPoolExecutor',
            wraps=real) as pool: got = stability._grass_files(self.root)
        ae((want, sorted(want)), (got, list(got)))
        pool.assert_called_once_with(max_workers=16)
        at(1 < submit.call_count <= 16, submit.call_count)
        st = (path := (self.root / 'W0001.cgid')).stat()
        want['w0001.cgid'] = self.put(path.name, b'DATA1')
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        ae(want, stability._grass_files(self.root))
        self.put('W0259.cgid', b'\x00')
        with self.assertRaisesRegex(ValueError, '^truncated or invalid empty grass cache: w0259.cgid$'): stability._grass_files(self.root)
class Mo2ErrorDialogGuard(unittest.TestCase):
    WINDOWS = {1: (77, True, '錯誤', 'Qt671QWindowIcon'), 2: (77, True, 'Error', '#32770'), 3: (77, True, 'ModOrganizer', 'Qt671QWindowIcon'), 4: (99, True, 'Error', '#32770'), 5: (77, False, '錯誤', 'Qt671QWindowIcon'), 6: (77, True, '無法接收次要程序的資料', 'Qt671QWindowIcon')}
    def close(self, pid=77, verify=lambda pid, start: True, **kw):
        posted = []
        w = self.WINDOWS
        def text(buf, value):
            buf.value = value
            return len(value)
        u = SimpleNamespace(IsWindowVisible=lambda h: w[h][1], GetWindowTextW=lambda h, b, n: text(b, w[h][2]), GetClassNameW=lambda h, b, n: text(b, w[h][3]), PostMessageW=lambda h, m, wp, lp: posted.append((h, m, wp, lp)) or True)
        n = stability.close_mo2_error_dialogs(pid, user32=u, enum_fn=lambda visit: [visit(None, h) for h in w], pid_fn=lambda h: w[h][0], verify_proc=verify, **kw)
        return (n, posted)
    def test_closes_only_owned_visible_error_boxes(self):
        ae((2, [(1, 16, 0, 0), (2, 16, 0, 0)]), self.close())
        seen = []
        ae((((0, []), [(77, 5)]), (0, [])),
            ((self.close(verify=lambda pid, start: seen.append((pid, start)) or False, mo2_start=5), seen),
            self.close(verify=lambda pid, start: start == 5, mo2_start=6)))
        for pid in _jl('[true,false,0,-1,null,77.0]'):
            with self.subTest(pid=pid): ae((0, []), self.close(pid=pid, verify=lambda *a: self.fail('verified a bad pid')))
    def test_guard_polls_only_real_or_injected_processes(self):
        with po(stability, 'close_mo2_error_dialogs', se=AssertionError('fake proc touched OS windows')) as real:
            with stability.mo2_dialog_guard(SimpleNamespace(pid=77, poll=lambda: None), interval=0.001): threading.Event().wait(0.05)
        real.assert_not_called()
        calls, done, polls = ([], threading.Event(), iter([None, None, None]))
        def closer(pid):
            calls.append(pid)
            if len(calls) >= 2: done.set()
        proc = SimpleNamespace(pid=77, poll=lambda: next(polls, 0))
        with stability.mo2_dialog_guard(proc, interval=0.001, close_fn=closer): at(done.wait(5))
        at((2 <= len(calls) <= 3 and set(calls) == {77}) and (stability.mo2_dialog_guard.__wrapped__.__kwdefaults__['interval'] <= 0.25))
    def test_guard_sweeps_sibling_mo2_pids(self):
        class Proc(subprocess.Popen): pid, _child_created, poll = (77, False, lambda self: 0)
        swept, hit = ([], threading.Event())
        def close(pid):
            swept.append(pid)
            if {77, 88} <= set(swept): hit.set()
        with pn(stability.os, 'name', 'nt'), po(stability, '_tasklist_pids', {88}), po(stability, 'close_mo2_error_dialogs', se=close):
            with stability.mo2_dialog_guard(Proc.__new__(Proc), interval=0.001):
                at((hit.wait(5)) and ({77, 88} <= set(swept)))
