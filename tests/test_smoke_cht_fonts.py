import unittest
from unittest import mock

from fixture import FakeMO2, modops
from test_smoke_translate import bsa_file
from modops_fonts import FONT_MOD, RECEIPT, owned_fonts


class FreshChtFonts(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.archive = self.game / 'Data' / 'Skyrim - Interface.bsa'
        self.config = (b'fontlib "Interface\\fonts_cn.swf"\n'
                       b'map "$EverywhereFont" = "DFMing-B5 Otf W9" Normal\n')
        self.font = b'FWS' + b'official-test-font'
        self.archive.write_bytes(bsa_file({
            'interface/fontconfig_cn.txt': self.config,
            'interface/fonts_cn.swf': self.font,
        }, compressed=True, embedded=True))
        self.output = self.mo2 / 'mods' / FONT_MOD
        self.modlist = self.ctx.profile_dir / 'modlist.txt'
        self.modlist.write_text('# owner profile\n', encoding='utf-8')

    def test_fresh_localize_publishes_exact_official_assets_and_enables(self):
        modops.localize(self.ctx, [])
        self.assertEqual(self.config, (self.output / 'Interface/fontconfig.txt').read_bytes())
        self.assertEqual(self.font, (self.output / 'Interface/fonts_cn.swf').read_bytes())
        self.assertTrue(owned_fonts(self.output))
        self.assertIn('+' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))
        receipt = modops.load_json(self.output / RECEIPT)
        self.assertEqual(modops.sha256(self.archive), receipt['source_sha256'])
        snapshots = list(self.ctx.backup.glob('snapshot-*/manifest.json'))
        self.assertEqual(1, len(snapshots))
        records = modops.load_json(snapshots[0])['records']
        self.assertTrue(any(r['root'] == 'mods' and r['rel'] == FONT_MOD
                            and not r['exists'] for r in records))
        self.assertTrue(any(r['root'] == 'profile' for r in records))

    def test_rerun_is_idempotent_and_profile_rebuild_retains_fonts(self):
        modops.localize(self.ctx, [])
        before = {p.name: p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        with mock.patch.object(modops, 'snapshot') as snap:
            modops.localize(self.ctx, [])
            modops.write_profile(self.ctx, [])
        snap.assert_not_called()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.output.rglob('*') if p.is_file()})
        self.assertIn('+' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))

    def test_explicit_owner_disable_is_retained(self):
        modops.localize(self.ctx, [])
        self.modlist.write_text('-' + FONT_MOD + '\n', encoding='utf-8')
        modops.localize(self.ctx, [])
        modops.write_profile(self.ctx, [])
        self.assertIn('-' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))
        self.assertNotIn('+' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))

    def test_existing_owner_font_config_is_preserved(self):
        self.archive.unlink()  # Owner provider satisfies fonts without official assets.
        for owner in ('owner', '(overwrite)', '(data)'):
            with self.subTest(owner=owner):
                root = (self.game / 'Data' if owner == '(data)' else
                        self.mo2 / 'overwrite' if owner == '(overwrite)' else
                        self.mo2 / 'mods' / owner)
                path = root / 'Interface/fontconfig.txt'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'owner custom fonts')
                self.modlist.write_text('+owner\n', encoding='utf-8')
                modops.localize(self.ctx, [])
                self.assertEqual(b'owner custom fonts', path.read_bytes())
                self.assertFalse(self.output.exists())
                path.unlink()

    def test_enabled_archived_owner_config_is_preserved(self):
        self.archive.unlink()
        owner = self.mo2 / 'mods' / 'owner'
        owner.mkdir()
        archive = owner / 'owner.bsa'
        archive.write_bytes(bsa_file({'interface/fontconfig.txt': b'custom'}))
        self.modlist.write_text('+owner\n', encoding='utf-8')
        before = archive.read_bytes()
        modops.localize(self.ctx, [])
        self.assertEqual(before, archive.read_bytes())
        self.assertFalse(self.output.exists())

    def test_fallback_stays_below_later_owner_fonts(self):
        modops.localize(self.ctx, [])
        owner = self.mo2 / 'mods' / 'owner'
        (owner / 'Interface').mkdir(parents=True)
        (owner / 'Interface/fontconfig.txt').write_bytes(b'custom')
        modops.write_profile(self.ctx, [self.entry('owner')])
        rows = self.modlist.read_text(encoding='utf-8').splitlines()
        self.assertLess(rows.index('+owner'), rows.index('+' + FONT_MOD))

    def test_modified_owned_fonts_are_not_overwritten(self):
        modops.localize(self.ctx, [])
        path = self.output / 'Interface/fontconfig.txt'
        path.write_bytes(b'owner edit')
        before = self.modlist.read_bytes()
        with self.assertRaisesRegex(modops.ModopsError, 'unowned/modified'):
            modops.localize(self.ctx, [])
        self.assertEqual(b'owner edit', path.read_bytes())
        self.assertEqual(before, self.modlist.read_bytes())
        self.archive.unlink()
        with self.assertRaisesRegex(modops.ModopsError, 'unowned/modified'):
            modops.localize(self.ctx, [])
        self.assertEqual(b'owner edit', path.read_bytes())
        self.assertEqual(before, self.modlist.read_bytes())

    def test_missing_official_font_is_fatal_without_publication(self):
        for resource, data in (('interface/fontconfig_cn.txt', self.config),
                               ('interface/fonts_cn.swf', self.font)):
            with self.subTest(remaining_resource=resource):
                self.archive.write_bytes(bsa_file({resource: data}))
                before = self.modlist.read_bytes()
                with mock.patch.object(modops, 'snapshot') as snap:
                    with self.assertRaisesRegex(modops.ModopsError, 'required CHT fonts unavailable'):
                        modops.localize(self.ctx, [])
                snap.assert_not_called()
                self.assertFalse(self.output.exists())
                self.assertEqual(before, self.modlist.read_bytes())

    def test_missing_official_bsa_is_fatal_without_publication(self):
        self.archive.unlink()
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot') as snap:
            with self.assertRaisesRegex(modops.ModopsError, 'official Interface BSA absent'):
                modops.localize(self.ctx, [])
        snap.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.modlist.read_bytes())

    def test_snapshot_failure_prevents_install_and_enable(self):
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot', side_effect=OSError('backup failed')):
            with self.assertRaises(modops.ModopsError):
                modops.localize(self.ctx, [])
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.modlist.read_bytes())

    def test_passing_go_prune_keeps_generated_fonts_without_catalog_entry(self):
        modops.localize(self.ctx, [])
        report = modops.prune(self.ctx, [], archives=False)
        self.assertNotIn(FONT_MOD, report['mods'])
        self.assertTrue(owned_fonts(self.output))

    def test_publish_collision_preserves_other_folder(self):
        def collision(*args, **kwargs):
            self.output.mkdir()
            (self.output / 'owner.txt').write_bytes(b'owner file')
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot', side_effect=collision):
            with self.assertRaises(modops.ModopsError):
                modops.localize(self.ctx, [])
        self.assertEqual(b'owner file', (self.output / 'owner.txt').read_bytes())
        self.assertEqual(before, self.modlist.read_bytes())
        self.assertFalse((self.output / RECEIPT).exists())


if __name__ == '__main__':
    unittest.main()
