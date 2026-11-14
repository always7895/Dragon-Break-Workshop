"""Grass controller integration tests using only synthetic TEMP installations."""
import contextlib
import io
import subprocess
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_mcm
import modops_stability as stability


class GrassWiringSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.profile = self.ctx.profile_dir
        modops.write_text(self.profile / 'modlist.txt', '# synthetic\n')
        modops.write_text(self.profile / 'plugins.txt', '*Skyrim.esm\n')
        modops.write_text(self.profile / 'loadorder.txt', 'Skyrim.esm\n')
        self.args.soak_minutes = 1
        self.args.qa_save = None
        self.output = self.mo2 / 'mods' / 'Grass Cache'

    def configure(self, *, enabled=True, timeout=None, output='Grass Cache'):
        scale = {'grass_precache': enabled}
        if timeout is not None:
            scale['grass_timeout_seconds'] = timeout
        modops.write_json(self.ctx.catalogue, {
            'entries': [], 'scale': scale,
            'grass_generator': {'output_mod': output},
        })

    def test_profile_and_prune_retain_only_configured_cache_and_disabled_state(self):
        self.configure()
        self.output.mkdir()
        (self.output / 'owner.dat').write_bytes(b'keep')
        unrelated = self.mo2 / 'mods' / 'Other Cache'
        unrelated.mkdir()
        modops.write_text(self.profile / 'modlist.txt', '-Grass Cache\n+Other Cache\n')
        modops.write_profile(self.ctx, [])
        rows = (self.profile / 'modlist.txt').read_text(encoding='utf-8').splitlines()
        self.assertIn('-Grass Cache', rows)
        self.assertNotIn('+Grass Cache', rows)
        self.assertNotIn('+Other Cache', rows)
        self.assertTrue(any(row.startswith('-ModOps ') and row.endswith('_separator') for row in rows))
        modops.prune(self.ctx, [], archives=False)
        self.assertEqual(b'keep', (self.output / 'owner.dat').read_bytes())
        self.assertFalse(unrelated.exists())
        # Merely retaining files must never certify them as a current cache.
        self.assertEqual('NEEDS_PRECACHE', stability.grass_precache(self.ctx)['status'])

    def test_enabled_cache_survives_profile_and_absent_configuration_does_not_keep_it(self):
        self.configure()
        self.output.mkdir()
        modops.write_text(self.profile / 'modlist.txt', '+Grass Cache\n')
        modops.write_profile(self.ctx, [])
        self.assertIn('+Grass Cache', (self.profile / 'modlist.txt').read_text(encoding='utf-8').splitlines())
        modops.prune(self.ctx, [], archives=False)
        self.assertTrue(self.output.is_dir())
        self.catalog([])
        modops.write_profile(self.ctx, [])
        self.assertNotIn('+Grass Cache', (self.profile / 'modlist.txt').read_text(encoding='utf-8').splitlines())
        modops.prune(self.ctx, [], archives=False)
        self.assertFalse(self.output.exists())

    def test_existing_cache_keeps_priority_over_other_grass(self):
        from modops_conflicts import scan_files

        self.configure()
        other = self.mo2 / 'mods' / 'Other'
        for folder, content in ((self.output, b'cache'), (other, b'other')):
            grass = folder / 'Grass'
            grass.mkdir(parents=True)
            (grass / 'tamrielx0y0.cgid').write_bytes(content)
        modops.write_text(self.profile / 'modlist.txt', '+Grass Cache\n+Other\n')
        modops.write_profile(self.ctx, [self.entry('Other')])
        lines = (self.profile / 'modlist.txt').read_text(encoding='utf-8').splitlines()
        enabled = [line[1:] for line in lines if line.startswith('+')]
        collisions = scan_files(self.mo2 / 'mods', list(reversed(enabled)))
        grass = next(row for row in collisions if row['file'].casefold() == 'grass/tamrielx0y0.cgid')
        self.assertEqual('Grass Cache', grass['winner'])


    def test_cli_passes_catalogue_timeout_and_default(self):
        argv = ['grass', '--profile', 'Smoke', '--mo2', str(self.mo2),
                '--game-root', str(self.game), '--ini-dir', str(self.ini),
                '--catalog', str(self.ctx.catalogue), '--execute']
        for configured, expected in ((None, 10800), (237, 237)):
            with self.subTest(timeout=configured):
                self.configure(timeout=configured)
                with mock.patch.object(stability, 'grass_precache', return_value={
                    'status': 'PASS', 'runtime_evidence': 'UNVERIFIED'}) as grass:
                    self.assertEqual(0, modops.main(argv))
                self.assertTrue(grass.call_args.kwargs['execute'])
                self.assertEqual(expected, grass.call_args.kwargs['timeout_seconds'])

    def run_go_mocked(self, grass, *, cht=None, repair=None):
        patches = [
            mock.patch.object(modops.Context, 'validate_live'),
            mock.patch.object(modops, 'require_owned_profile'),
            mock.patch.object(modops, 'require_job_breakaway'),
            mock.patch.object(modops, 'repair_mod_acls'),
            mock.patch.object(modops, 'ensure_7zip', return_value=self.base / '7za.exe'),
            mock.patch.object(modops, 'ensure_skse'),
            mock.patch.object(modops, 'ensure_engine_part2'),
            mock.patch.object(modops, 'check_skse_sources', return_value=[]),
            mock.patch.object(modops, 'acquire', return_value={}),
            mock.patch.object(modops, 'go_loot', return_value={'status': 'SKIPPED'}),
            mock.patch.object(modops, 'generate', return_value=False),
            mock.patch.object(modops, 'localize'),
            mock.patch.object(modops, 'go_cht_fill', side_effect=cht),
            mock.patch.object(modops, 'repair_active_masters', side_effect=repair),
            # Grass tests concern pre-launch cache freshness; the one-game
            # stage is independently covered by test_smoke_single_launch.py.
            mock.patch.object(modops, 'run_one_game_stage', return_value=0),
            mock.patch.object(modops, 'prune',
                              side_effect=AssertionError("no prune in this mocked stage")),
            mock.patch.object(modops_mcm, 'apply', return_value={'blockers': []}),
            mock.patch.object(stability, 'capacity', return_value={'over_capacity': False}),
            mock.patch.object(stability, 'tune', return_value={}),
            mock.patch.object(stability, 'skse_scan', return_value={}),
            mock.patch.object(stability, 'grass_precache', side_effect=grass),
            mock.patch.object(stability, 'baseline_status',
                              return_value={'ready': True, 'blockers': [], 'unverified': []}),
            mock.patch.object(stability, 'soak',
                              side_effect=AssertionError("default go must not soak")),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            return modops.run_go(self.args)

    def test_go_rechecks_after_cht_and_prelaunch_master_mutations(self):
        self.configure(timeout=251)
        plugins = self.profile / 'plugins.txt'
        cached = {'value': plugins.read_text(encoding='utf-8')}
        calls = []

        def grass(ctx, *, execute=False, timeout_seconds=3600):
            current = plugins.read_text(encoding='utf-8')
            calls.append((current, execute, timeout_seconds))
            if current == cached['value']:
                return {'status': 'ALREADY_DONE', 'runtime_evidence': 'UNVERIFIED'}
            if not execute:
                return {'status': 'NEEDS_PRECACHE'}
            cached['value'] = current
            return {'status': 'PASS', 'runtime_evidence': 'UNVERIFIED'}

        def append(name):
            with plugins.open('a', encoding='utf-8') as stream:
                stream.write('*' + name + '.esp\n')

        def cht(ctx):
            append('CHT')

        repairs = iter(['Sort', 'MasterBefore'])
        def repair(ctx):
            append(next(repairs))

        self.assertEqual(0, self.run_go_mocked(grass, cht=cht, repair=repair))
        self.assertTrue(any('CHT.esp' in current and execute for current, execute, _ in calls))
        self.assertTrue(any('MasterBefore.esp' in current and execute for current, execute, _ in calls))
        # Without standalone soak there is no post-QA isolation mutation.
        # The last prelaunch master change must nevertheless be recached.
        self.assertTrue(any('MasterBefore.esp' in current and execute
                            for current, execute, _ in calls), calls)
        self.assertFalse(any('Isolated.esp' in current for current, _, _ in calls))
        self.assertTrue(all(timeout == 251 for _, execute, timeout in calls if execute))
        status = modops.load_json(self.profile / 'modops-grass-status.json')
        self.assertIn(status['status'], ('PASS', 'ALREADY_DONE'))
        self.assertEqual('UNVERIFIED', status['runtime_evidence'])
        self.assertEqual(plugins.read_text(encoding='utf-8'), cached['value'])

    def test_go_enables_consumer_for_a_current_cache(self):
        self.configure(timeout=251)
        enabled = False
        calls = []

        def grass(ctx, *, execute=False, timeout_seconds=3600):
            nonlocal enabled
            calls.append((execute, timeout_seconds))
            if execute:
                enabled = True
            return {'status': 'ALREADY_DONE' if enabled else 'NEEDS_CONSUMER_CONFIG'}

        self.assertEqual(0, self.run_go_mocked(grass))
        self.assertEqual([(True, 251)], [call for call in calls if call[0]])
        status = modops.load_json(self.profile / 'modops-grass-status.json')
        self.assertEqual('ALREADY_DONE', status['status'])
        self.assertEqual('UNVERIFIED', status['runtime_evidence'])

    def test_go_warns_when_consumer_configuration_fails(self):
        self.configure()
        attempts = []

        def grass(ctx, *, execute=False, **kwargs):
            if execute:
                attempts.append(True)
                raise ValueError('game Data config requires manual change')
            return {'status': 'NEEDS_CONSUMER_CONFIG'}

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(0, self.run_go_mocked(grass))
        self.assertEqual(1, len(attempts))
        self.assertIn('[grass] WARNING:', output.getvalue())
        status = modops.load_json(self.profile / 'modops-grass-status.json')
        self.assertEqual('SKIPPED', status['status'])
        self.assertIn('manual change', status['reason'])

    def test_advisory_generation_errors_replace_old_current_status(self):
        for error in (ValueError('bad input'), OSError('disk error'),
                      subprocess.TimeoutExpired('fake generator', 3)):
            with self.subTest(error=type(error).__name__):
                self.configure()
                modops.write_json(self.profile / 'modops-grass-status.json',
                                  {'status': 'ALREADY_DONE', 'runtime_evidence': 'UNVERIFIED'})
                attempts = []
                def grass(ctx, *, execute=False, **kwargs):
                    if execute:
                        attempts.append(True)
                        raise error
                    return {'status': 'NEEDS_PRECACHE'}
                self.assertEqual(0, self.run_go_mocked(grass))
                self.assertEqual('SKIPPED', modops.load_json(
                    self.profile / 'modops-grass-status.json')['status'])
                self.assertEqual(1, len(attempts))
                self.assertIn(str(error), modops.load_json(
                    self.profile / 'modops-grass-status.json')['reason'])

    def test_grass_safety_failure_is_not_advisory(self):
        for message in ('snapshot failed', 'rollback failed'):
            with self.subTest(message=message):
                self.configure()
                def grass(ctx, *, execute=False, **kwargs):
                    if execute:
                        raise stability.GrassSafetyError(message)
                    return {'status': 'NEEDS_PRECACHE'}
                with self.assertRaisesRegex(stability.GrassSafetyError, message):
                    self.run_go_mocked(grass)

    def test_cleanup_error_does_not_hide_failed_grass_backup(self):
        self.configure()
        def grass(ctx, *, execute=False, **kwargs):
            if execute:
                try:
                    raise stability.GrassSafetyError('snapshot failed')
                except stability.GrassSafetyError:
                    raise OSError('cleanup failed')
            return {'status': 'NEEDS_PRECACHE'}
        with self.assertRaisesRegex(OSError, 'cleanup failed') as caught:
            self.run_go_mocked(grass)
        self.assertIsInstance(caught.exception.__context__, stability.GrassSafetyError)


if __name__ == '__main__':
    unittest.main()
