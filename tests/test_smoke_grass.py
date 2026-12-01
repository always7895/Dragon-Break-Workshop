"""Offline grass tests execute only a locally authored fake generator in TEMP."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import unittest
from unittest import mock
import zipfile

from fixture import FakeMO2, modops
import modops_stability as stability


FAKE_GENERATOR = r'''
import argparse
import os
from pathlib import Path
import sys
import time
p = argparse.ArgumentParser()
for name in ('data', 'plugins', 'out', 'world', 'reject', 'placement', 'game-ini-dir', 'seasons'):
    p.add_argument('--' + name, required=True)
p.add_argument('--write-empty-cells', action='store_true', required=True)
a = p.parse_args()
if a.reject != 'cpu' or a.placement != 'vanilla':
    sys.exit(9)
out = Path(a.out)
if list(out.iterdir()):
    sys.exit(8)
mode_file = Path(a.data) / 'fake-grass-mode.txt'
mode = mode_file.read_text() if mode_file.exists() else 'ok'
worlds = [('Tamriel', '0000003C', [(0, 0), (-1, 2)]), ('RiftenWorld', '00016BB4', [(0, 0)])]
if a.world != 'all':
    requested = {int(x, 16) for x in a.world.split(',')}
    worlds = [w for w in worlds if int(w[1], 16) in requested]
else:
    print(f'{len(worlds)} worldspace(s) with LAND records')
if mode == 'missing_world':
    worlds = worlds[:1]
count = 0
for world, formid, cells in worlds:
    print(f'world {world} ({formid}): {len(cells)} cell(s) -> {out}')
    seasons = ['plain', 'WIN'] if a.seasons == 'on' else ['plain']
    if len(seasons) > 1:
        print('seasons: pass 1 of 1: plain, WIN')
    for x, y in cells:
        for season in seasons:
            if mode == 'missing_cell' and x == -1:
                continue
            if mode == 'missing_season' and season == 'WIN' and x == -1:
                continue
            suffix = '' if season == 'plain' else '.' + season
            name = f'{world}x{x:04}y{y:04}{suffix}.cgid'
            (out / name).write_bytes(b'\0' * 4 if mode != 'truncated' else b'\0')
            count += 1
if mode == 'changed_input':
    (Path(a.data) / 'meshes' / 'terrain.nif').write_bytes(b'changed in generator')
if mode == 'timeout':
    (Path(a.data) / 'fake-grass-child.pid').write_text(str(os.getpid()), encoding='ascii')
    time.sleep(60)
if mode == 'nonzero':
    sys.exit(7)
if mode != 'no_summary':
    prefix = f'all {len(worlds)} worldspace(s): ' if len(worlds) > 1 else ''
    skipped = 1 if mode == 'skipped' else 0
    failed = 1 if mode == 'failed' else 0
    print(f'{prefix}wrote {count} file(s), skipped {skipped}, empty 0, failed {failed}, blades=0 rejected=0 in 0.01s')
'''


class GrassPrecacheSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '# Owner order\n')
        modops.write_text(self.ctx.profile_dir / 'plugins.txt', '*Skyrim.esm\n')
        (self.game / 'Data' / 'Skyrim.esm').write_bytes(b'synthetic plugin input')
        (self.game / 'Data' / 'meshes').mkdir()
        (self.game / 'Data' / 'meshes' / 'terrain.nif').write_bytes(b'original mesh')
        self.config = {
            'backend': 'fasterngio', 'version': '1.6',
            'url': 'https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip',
            'worlds': ['all'], 'reject': 'cpu', 'placement': 'vanilla',
            'seasons': 'auto', 'empty_cells': 'write', 'output_mod': 'Grass Cache',
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('FasterNGIO.exe', FAKE_GENERATOR.encode('utf-8'))
            archive.writestr('LICENSE', 'Locally authored test fixture; not upstream code.\n')
        data = buffer.getvalue()
        self.config['sha256'] = hashlib.sha256(data).hexdigest()
        self.config['exe_sha256'] = hashlib.sha256(FAKE_GENERATOR.encode('utf-8')).hexdigest()
        archive = self.ctx.tools / 'downloads' / 'FasterNGIO-Windows-1.6.zip'
        archive.parent.mkdir(parents=True)
        archive.write_bytes(data)
        self.save_config()
        self.output = self.mo2 / 'mods' / 'Grass Cache'
        self.real_popen = subprocess.Popen
        self.commands = []
        patch = mock.patch.object(stability.subprocess, 'Popen', side_effect=self.fake_mo2)
        patch.start()
        self.addCleanup(patch.stop)
        for target, value in (('modops_worldqa.mo2_running', False), ('modops.skyrim_running', False),
                              ('modops_stability.await_helpers_exit', True)):
            patch = mock.patch(target, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch('urllib.request.urlopen', side_effect=AssertionError('offline test attempted download'))
        patch.start()
        self.addCleanup(patch.stop)

    def save_config(self):
        modops.write_json(self.ctx.catalogue, {'entries': [], 'grass_generator': self.config})

    def fake_mo2(self, command, **kwargs):
        # Model MO2 2.5.2 `run`: it starts the program but relays neither its stdout nor
        # its exit code. The real shim runs; the pinned .exe is swapped for the authored script.
        if command[:1] == ["taskkill"]:
            return self.real_popen(command, **kwargs)
        self.commands.append(command)
        if command[:4] != [str(self.mo2 / 'ModOrganizer.exe'), '-p', 'Smoke', 'run']:
            raise AssertionError('generator did not use the selected MO2 profile')
        if self.mo2_does_nothing:
            return self.real_popen([sys.executable, '-c', 'pass'], **kwargs)
        args = [s[1:-1] if s.startswith('"') and s.endswith('"') else s
               for s in shlex.split(command[5], posix=False)]
        return self.real_popen([command[6], '-B', *args[:3], sys.executable, '-B', *args[3:]], **kwargs)

    mo2_does_nothing = False

    def mode(self, value):
        (self.game / 'Data' / 'fake-grass-mode.txt').write_text(value, encoding='utf-8')

    def generate(self, **kwargs):
        return stability.grass_precache(self.ctx, execute=True, **kwargs)

    def accepted_bytes(self):
        return {p.relative_to(self.output).as_posix(): p.read_bytes()
                for p in self.output.rglob('*') if p.is_file()}

    def stale(self):
        path = self.game / 'Data' / 'meshes' / 'terrain.nif'
        path.write_bytes(path.read_bytes() + b' changed')

    def test_complete_empty_cells_publish_and_reuse_without_relaunch(self):
        report = self.generate()
        self.assertEqual('PASS', report['status'])
        self.assertEqual('UNVERIFIED', report['runtime_evidence'])
        self.assertEqual(3, report['cgid_count'])
        receipt = modops.load_json(self.output / '.modops-grass.json')
        self.assertEqual({'tamriel', 'riftenworld'}, set(receipt['completeness']['worlds']))
        self.assertEqual(2, receipt['completeness']['worlds']['tamriel']['cells'])
        self.assertTrue((Path(report['snapshot']) / 'manifest.json').is_file())
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        self.assertEqual(1, len(self.commands))
        self.assertEqual('+Grass Cache\n# Owner order\n', (self.ctx.profile_dir / 'modlist.txt').read_text())
        self.assertFalse((self.game / 'PrecacheGrass.txt').exists())
        self.assertFalse((self.mo2 / 'overwrite' / 'Grass').exists())

    def test_legacy_pass_and_bare_cache_never_admit(self):
        modops.write_json(self.ctx.profile_dir / '.modops-grass.json', {'status': 'PASS'})
        cache = self.output / 'Grass'
        cache.mkdir(parents=True)
        (cache / 'Tamrielx0000y0000.cgid').write_bytes(b'\0' * 4)
        for prefix in ('-', '+'):
            modops.write_text(self.ctx.profile_dir / 'modlist.txt', prefix + 'Grass Cache\n')
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        self.assertEqual([], self.commands)

    def test_matching_pregenerated_package_is_admitted_but_disabled_is_not(self):
        imported = self.mo2 / 'mods' / 'Imported Cache'
        imported.mkdir()
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+Imported Cache\n')
        self.generate()
        imported.rmdir()
        self.output.rename(imported)
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+Imported Cache\n')
        self.assertEqual('PREGENERATED', stability.grass_precache(self.ctx)['status'])
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '-Imported Cache\n')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_same_size_same_timestamp_mesh_change_invalidates_receipt(self):
        self.generate()
        path = self.game / 'Data' / 'meshes' / 'terrain.nif'
        stamp = path.stat()
        path.write_bytes(b'x' * stamp.st_size)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_bsa_plugin_ini_season_rules_and_pin_changes_invalidate(self):
        changes = [self.game / 'Data' / 'Skyrim.esm', self.game / 'Data' / 'World.bsa',
                   self.ini / 'Skyrim.ini', self.game / 'Data' / 'Seasons' / 'Rules_WIN.ini']
        for path in changes:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'[Grass]\nx=1\n')  # Skyrim.ini counts only [Grass] values
        self.generate()
        for path in changes:
            original = path.read_bytes()
            with self.subTest(path=path.name):
                path.write_bytes(b'[Grass]\nx=2\n')
                self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
                path.write_bytes(original)
        self.config['seasons'] = 'off'
        self.save_config()
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_shadowed_loose_file_does_not_invalidate_winning_input(self):
        for name, payload in [('Low', b'low'), ('High', b'high')]:
            folder = self.mo2 / 'mods' / name / 'meshes'
            folder.mkdir(parents=True)
            (folder / 'terrain.nif').write_bytes(payload)
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+High\n+Low\n')
        self.generate()
        (self.mo2 / 'mods' / 'Low' / 'meshes' / 'terrain.nif').write_bytes(b'new losing input')
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+Grass Cache\n+Low\n+High\n')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_incomplete_failed_or_changed_runs_preserve_prior_cache_and_profile(self):
        self.generate()
        previous = self.accepted_bytes()
        before = (self.ctx.profile_dir / 'modlist.txt').read_bytes()
        self.stale()
        for mode in ('missing_cell', 'missing_world', 'no_summary', 'truncated',
                     'nonzero', 'failed', 'skipped', 'changed_input'):
            with self.subTest(mode=mode):
                self.mode(mode)
                with self.assertRaises(ValueError):
                    self.generate()
                self.assertEqual(previous, self.accepted_bytes())
                self.assertEqual(before, (self.ctx.profile_dir / 'modlist.txt').read_bytes())
                self.assertFalse((self.mo2 / 'modops' / '.grass-generation.lock').exists())

    def test_season_files_cover_same_cells_and_missing_season_retains_prior(self):
        self.config['seasons'] = 'on'
        self.save_config()
        self.assertEqual(6, self.generate()['cgid_count'])
        previous = self.accepted_bytes()
        self.stale()
        self.mode('missing_season')
        with self.assertRaises(ValueError):
            self.generate()
        self.assertEqual(previous, self.accepted_bytes())

    def test_requested_worlds_verified_not_just_nonzero_output(self):
        self.config['worlds'] = ['0x3C']
        self.save_config()
        self.assertEqual(2, self.generate()['cgid_count'])
        self.config['worlds'] = ['0xBAD']
        self.save_config()
        with self.assertRaises(ValueError):
            self.generate()

    def test_corrupt_output_and_overwrite_collision_invalidate(self):
        self.generate()
        cell = next((self.output / 'Grass').glob('*.cgid'))
        original = cell.read_bytes()
        cell.write_bytes(b'bad')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        cell.write_bytes(original)
        overwrite = self.mo2 / 'overwrite' / 'Grass'
        overwrite.mkdir(parents=True)
        (overwrite / 'Unexpectedx0000y0000.cgid').write_bytes(b'\0' * 4)
        previous = self.accepted_bytes()
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
        with self.assertRaises(ValueError):
            self.generate()
        self.assertEqual(previous, self.accepted_bytes())

    def test_timeout_terminates_owned_fake_and_preserves_previous(self):
        self.generate()
        previous = self.accepted_bytes()
        self.stale()
        self.mode('timeout')
        checked_log = []
        original_temp = stability.inherited_temp_dir

        @contextlib.contextmanager
        def inspect_log_before_cleanup(*args, **kwargs):
            with original_temp(*args, **kwargs) as run:
                try:
                    yield run
                finally:
                    # Probe the real Windows sharing lock before TemporaryDirectory
                    # removes this file. Do not suppress a failed rename.
                    log = run / 'fasterngio.log'
                    self.assertTrue(log.is_file(), 'timeout fake did not reach its log')
                    probe = log.with_name('fasterngio.rename-check')
                    log.rename(probe)
                    probe.rename(log)
                    checked_log.append(True)

        with mock.patch.object(stability, 'inherited_temp_dir', inspect_log_before_cleanup):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.generate(timeout_seconds=1.5)
        self.assertEqual([True], checked_log)
        child_pid_file = self.game / 'Data' / 'fake-grass-child.pid'
        self.assertTrue(child_pid_file.is_file(), 'timeout fake never spawned its child')
        child_pid = int(child_pid_file.read_text(encoding='ascii'))
        self.assertGreater(child_pid, 0)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = kernel.OpenProcess(0x00100000, False, child_pid)  # SYNCHRONIZE
            if handle:
                try:
                    self.assertEqual(0, kernel.WaitForSingleObject(handle, 0),
                                     'child still holds the log after timeout')
                finally:
                    kernel.CloseHandle(handle)
            else:
                self.assertEqual(87, ctypes.get_last_error(),
                                 'child status could not be verified')
        self.assertEqual(previous, self.accepted_bytes())
        self.assertFalse((self.mo2 / 'modops' / '.grass-generation.lock').exists())

    def test_timeout_child_exiting_access_denied_waits_for_verified_exit(self):
        """ERROR_ACCESS_DENIED during taskkill race must not replace TimeoutExpired."""
        if os.name != 'nt':
            self.skipTest('Windows TerminateProcess semantics')
        import ctypes

        class TimedOutProcess:
            pid = 424242

            def __init__(self):
                self.returncode = None
                self.killed = False

            def poll(self):
                return self.returncode

            def communicate(self, timeout):
                if self.returncode is None:
                    raise subprocess.TimeoutExpired('fake MO2', timeout)
                return ('', None)

            def kill(self):
                self.killed = True
                self.returncode = -9

        class ExitingChildKernel:
            def __init__(self, exits):
                self.exits = exits
                self.waits = []
                self.terminated = []
                self.closed = []

            def WaitForSingleObject(self, handle, milliseconds):
                self.waits.append((handle, milliseconds))
                # Deliberately overwrite the thread-local Win32 error after
                # TerminateProcess, as the old buggy second poll could do.
                ctypes.set_last_error(87)
                if milliseconds == 0:
                    return 0x102  # WAIT_TIMEOUT, taskkill still terminating
                return 0 if self.exits else 0x102

            def TerminateProcess(self, handle, code):
                self.terminated.append((handle, code))
                ctypes.set_last_error(5)  # ERROR_ACCESS_DENIED (already exiting)
                return 0

            def CloseHandle(self, handle):
                self.closed.append(handle)

        for exits in (True, False):
            with self.subTest(descendant_exits=exits):
                process = TimedOutProcess()
                kernel = ExitingChildKernel(exits)
                run = self.base / ('grass-timeout-exit' if exits else 'grass-timeout-stuck')
                run.mkdir()
                with mock.patch.object(stability.subprocess, 'Popen', return_value=process), \
                     mock.patch.object(stability, '_grass_windows_descendant_handles',
                                       return_value=(kernel, [12345])), \
                     mock.patch.object(stability, 'terminate_tree') as tree:
                    expected = subprocess.TimeoutExpired if exits else RuntimeError
                    with self.assertRaises(expected) as raised:
                        stability._grass_run(self.ctx, self.game / 'fake.exe', [], 0.1, run)
                if exits:
                    self.assertIsInstance(raised.exception, subprocess.TimeoutExpired)
                else:
                    self.assertIn('descendant did not exit', str(raised.exception))
                self.assertEqual([(12345, 1)], kernel.terminated)
                self.assertEqual([12345], kernel.closed)
                self.assertTrue(any(milliseconds > 0 for _, milliseconds in kernel.waits),
                                'the bounded final wait must verify child termination')
                self.assertTrue(process.killed)
                tree.assert_called_once()

    def test_profile_publication_failure_restores_old_cache(self):
        self.generate()
        previous = self.accepted_bytes()
        modlist = self.ctx.profile_dir / 'modlist.txt'
        before = modlist.read_bytes()
        self.stale()
        write = modops.write_text
        def fail_profile(path, content):
            if path == modlist:
                raise OSError('injected profile write failure')
            return write(path, content)
        with mock.patch.object(modops, 'write_text', side_effect=fail_profile):
            with self.assertRaises(OSError):
                self.generate()
        self.assertEqual(previous, self.accepted_bytes())
        self.assertEqual(before, modlist.read_bytes())

    def test_failed_publication_rollback_is_a_safety_error(self):
        self.generate()
        self.stale()
        modlist = self.ctx.profile_dir / 'modlist.txt'
        write = modops.write_text
        rename = Path.rename

        def fail_profile(path, content):
            if path == modlist:
                raise OSError('injected publication failure')
            return write(path, content)

        def fail_restore(path, target):
            if path.name == 'previous':
                raise OSError('injected target restore failure')
            return rename(path, target)

        with mock.patch.object(modops, 'write_text', side_effect=fail_profile), \
                mock.patch.object(Path, 'rename', fail_restore):
            with self.assertRaises(stability.GrassSafetyError) as caught:
                self.generate()
        self.assertIsInstance(caught.exception, OSError)
        self.assertIn('injected publication failure', str(caught.exception))
        self.assertIn('injected target restore failure', str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertIn('injected target restore failure', str(caught.exception.__cause__))

    def test_failed_profile_rollback_is_a_safety_error(self):
        self.generate()
        self.stale()
        modlist = self.ctx.profile_dir / 'modlist.txt'
        write_text = modops.write_text
        write_bytes = Path.write_bytes

        def fail_publication(path, content):
            if path == modlist:
                write_bytes(path, b'partial profile')
                raise OSError('injected publication failure')
            return write_text(path, content)

        def fail_restore(path, content):
            if path == modlist and path.read_bytes() == b'partial profile':  # not the run-time ProfileFile restore
                raise OSError('injected profile restore failure')
            return write_bytes(path, content)

        with mock.patch.object(modops, 'write_text', side_effect=fail_publication), \
                mock.patch.object(Path, 'write_bytes', fail_restore):
            with self.assertRaises(stability.GrassSafetyError) as caught:
                self.generate()
        self.assertIsInstance(caught.exception, OSError)
        self.assertIn('injected publication failure', str(caught.exception))
        self.assertIn('injected profile restore failure', str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertIn('injected profile restore failure', str(caught.exception.__cause__))

    def test_snapshot_failure_and_busy_manager_do_not_start_generator(self):
        failure = OSError('backup unavailable')
        with mock.patch.object(modops, 'snapshot', side_effect=failure):
            with self.assertRaises(stability.GrassSafetyError) as caught:
                self.generate()
        self.assertIsInstance(caught.exception, OSError)
        self.assertIs(caught.exception.__cause__, failure)
        self.assertIn('backup unavailable', str(caught.exception))
        with mock.patch('modops_worldqa.mo2_running', return_value=True):
            with self.assertRaises(ValueError):
                self.generate()
        self.assertEqual([], self.commands)
        self.assertFalse(self.output.exists())

    def test_archive_and_executable_hash_mismatch_never_execute(self):
        for key in ('sha256', 'exe_sha256'):
            with self.subTest(key=key):
                old = self.config[key]
                self.config[key] = '0' * 64
                self.save_config()
                with self.assertRaises(modops.ModopsError):
                    self.generate()
                self.config[key] = old
        self.assertEqual([], self.commands)
        self.assertFalse(self.output.exists())

    def test_successful_rebuild_removes_obsolete_cache_cells(self):
        self.generate()
        self.config['worlds'] = ['0x3C']
        self.save_config()
        report = self.generate()
        self.assertEqual(2, report['cgid_count'])
        self.assertEqual({'Tamrielx0000y0000.cgid', 'Tamrielx-001y0002.cgid'},
                         {p.name for p in (self.output / 'Grass').glob('*.cgid')})
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])

    def overwrite_ini(self, text=None):
        path = self.mo2 / 'overwrite' / 'SKSE' / 'Plugins' / 'GrassControl.ini'
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode('utf-8'))
        return path

    def test_exit_status_and_log_come_from_files_not_mo2_relay(self):
        self.mo2_does_nothing = True
        with self.assertRaises(ValueError) as caught:
            self.generate()
        self.assertIn('no exit receipt', str(caught.exception))
        self.assertFalse(self.output.exists())
        self.assertFalse((self.mo2 / 'modops' / '.grass-generation.lock').exists())

    def test_cache_is_not_pass_while_ngio_would_ignore_it(self):
        ini = self.overwrite_ini('\ufeff[GrassConfig]\r\n; keep me\r\nUse-grass-cache = false ; owner note\r\n'
                                'Only-load-from-cache = false\r\n[Other]\r\nUse-grass-cache = false\r\n')
        report = self.generate()
        self.assertEqual('PASS', report['status'])
        self.assertTrue(report['consumer_config']['enabled'])
        data = ini.read_bytes().decode('utf-8')
        self.assertTrue(data.startswith('\ufeff[GrassConfig]\r\n; keep me\r\n'))
        self.assertEqual(['Use-grass-cache = true ; owner note', 'Use-grass-cache = false'],
                         [l for l in data.splitlines() if l.startswith('Use-grass-cache')])
        receipt = modops.load_json(self.output / '.modops-grass.json')
        self.assertEqual('false', receipt['consumer_config']['previous'])
        self.assertTrue(receipt['consumer_config']['enabled_by_publication'])
        before = ini.read_bytes()
        ini.write_bytes(before.replace(b'Use-grass-cache = true', b'Use-grass-cache = false', 1))
        flipped = ini.read_bytes()
        status = stability.grass_precache(self.ctx)
        self.assertEqual('NEEDS_CONSUMER_CONFIG', status['status'])
        self.assertEqual('ALREADY_DONE', status['cache_status'])
        self.assertIn('Use-grass-cache = true', status['note'])
        self.assertEqual(flipped, ini.read_bytes())
        fixed = self.generate()
        self.assertEqual('ALREADY_DONE', fixed['status'])
        self.assertEqual(before, ini.read_bytes())
        self.assertEqual(1, len(self.commands))

    def test_missing_grass_control_is_created_in_overwrite_and_other_values_still_invalidate(self):
        ini = self.overwrite_ini()
        self.assertFalse(ini.exists())
        self.generate()
        self.assertEqual('[GrassConfig]\nUse-grass-cache = true\n', ini.read_text())
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
        ini.write_text('[GrassConfig]\nUse-grass-cache = true\nRay-cast-height = 99\n')
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_game_data_winner_is_never_edited_and_nothing_is_published(self):
        ini = self.game / 'Data' / 'SKSE' / 'Plugins' / 'GrassControl.ini'
        ini.parent.mkdir(parents=True)
        ini.write_text('[GrassConfig]\nUse-grass-cache = false\n')
        with self.assertRaises(ValueError) as caught:
            self.generate()
        self.assertIn('Use-grass-cache = true', str(caught.exception))
        self.assertEqual('[GrassConfig]\nUse-grass-cache = false\n', ini.read_text())
        self.assertFalse(self.output.exists())
        self.assertEqual('# Owner order\n', (self.ctx.profile_dir / 'modlist.txt').read_text())

    def test_config_write_failure_rolls_the_cache_back(self):
        self.generate()
        previous = self.accepted_bytes()
        self.overwrite_ini('[GrassConfig]\nUse-grass-cache = false\n')
        self.stale()
        with mock.patch.object(stability.os, 'replace', side_effect=OSError('injected config write failure')):
            with self.assertRaises(OSError):
                self.generate()
        self.assertEqual(previous, self.accepted_bytes())
        self.assertEqual('[GrassConfig]\nUse-grass-cache = false\n', self.overwrite_ini().read_text())

    def test_ordinary_play_and_unrelated_files_do_not_invalidate(self):
        self.generate()
        for relative, root in (('textures/a.dds', self.game / 'Data'), ('lodsettings/x.ini', self.game / 'Data'),
                               ('mcm/settings/combat.ini', self.mo2 / 'overwrite'),
                               ('shadercache/info.ini', self.mo2 / 'overwrite'),
                               ('SKSE/Plugins/crashlogger.ini', self.mo2 / 'overwrite'),
                               ('meshes/terrain.btr', self.game / 'Data')):
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'play')
        (self.ini / 'SkyrimPrefs.ini').write_text('[Display]\nfoo=1\n')
        self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])

    def test_large_files_use_size_and_mtime_not_content(self):
        path = self.game / 'Data' / 'meshes' / 'terrain.nif'
        path.write_bytes(b'a' * 100)
        hashed = []
        real = modops.sha256
        def spy(target):
            hashed.append(Path(target).name)
            return real(target)
        with mock.patch.object(stability, 'GRASS_HASH_MAX', 30), mock.patch.object(modops, 'sha256', spy):
            self.generate()
            self.assertNotIn('terrain.nif', hashed)
            self.assertIn('Skyrim.esm', hashed)
            stamp = path.stat()
            path.write_bytes(b'b' * 100)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual('ALREADY_DONE', stability.grass_precache(self.ctx)['status'])
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 5_000_000_000))
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            path.write_bytes(b'b' * 101)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_regenerated_pgpatcher_output_with_same_bytes_keeps_the_fingerprint(self):
        mod = self.mo2 / 'mods' / 'PGPatcher Output' / 'meshes'
        mod.mkdir(parents=True)
        big, small = mod / 'big.nif', mod / 'small.nif'
        big.write_bytes(b'a' * 100)
        small.write_bytes(b'b' * 10)
        modops.write_text(self.ctx.profile_dir / 'modlist.txt', '+PGPatcher Output\n# Owner order\n')
        with mock.patch.object(stability, 'GRASS_HASH_MAX', 30):
            fingerprint = lambda: stability._grass_inputs(self.ctx, stability._grass_config(self.ctx))[0]
            hashed = []
            real = modops.sha256
            with mock.patch.object(modops, 'sha256', lambda t: hashed.append(Path(t).name) or real(t)):
                first, again = fingerprint(), fingerprint()
            self.assertEqual(first, again)
            self.assertEqual(1, hashed.count('big.nif'))  # unchanged large output is hashed once per process
            stamp = big.stat()
            for path in (big, small):  # go rewrote identical bytes: only the mtime moved
                os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 5_000_000_000))
            self.assertEqual(first, fingerprint())
            big.write_bytes(b'c' * 100)  # real content change at the same size
            self.assertNotEqual(first, fingerprint())
            self.assertEqual(1, sum(k.endswith('big.nif') for k in stability._GRASS_HASH_CACHE))  # entries replaced


if __name__ == '__main__':
    unittest.main()
