import unittest
from unittest import mock
from fixture import FakeMO2, modops
from modops_fonts import FONT_MOD, RECEIPT, owned_fonts
from test_smoke_translate import bsa_file
class FreshChtFonts(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.archive = self.game / 'Data' / 'Skyrim - Interface.bsa'
        self.config = (b'fontlib "Interface\\fonts_cn.swf"\n' b'map "$EverywhereFont" = "DFMing-B5 Otf W9" Normal\n')
        self.font = b'FWS' + b'official-test-font'
        self.archive.write_bytes(bsa_file({'interface/fontconfig_cn.txt': self.config, 'interface/fonts_cn.swf': self.font}, compressed=True, embedded=True))
        self.output = self.mo2 / 'mods' / FONT_MOD
        self.modlist = self.ctx.profile_dir / 'modlist.txt'
        self.modlist.write_text('# owner profile\n', encoding='utf-8')
    def assert_no_publish(self, before, *, snap=None):
        if snap is not None:
            snap.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.modlist.read_bytes())
    def test_fresh_localize_rerun_disable_and_prune(self):
        modops.localize(self.ctx, [])
        self.assertEqual(self.config, (self.output / 'Interface/fontconfig.txt').read_bytes())
        self.assertEqual(self.font, (self.output / 'Interface/fonts_cn.swf').read_bytes())
        self.assertTrue(owned_fonts(self.output))
        self.assertIn('+' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))
        self.assertEqual(modops.sha256(self.archive), modops.load_json(self.output / RECEIPT)['source_sha256'])
        snapshots = list(self.ctx.backup.glob('snapshot-*/manifest.json'))
        self.assertEqual(1, len(snapshots))
        records = modops.load_json(snapshots[0])['records']
        self.assertTrue(any(r['root'] == 'mods' and r['rel'] == FONT_MOD and not r['exists'] for r in records))
        self.assertTrue(any(r['root'] == 'profile' for r in records))
        before = {p.name: p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        with mock.patch.object(modops, 'snapshot') as snap:
            modops.localize(self.ctx, [])
            modops.write_profile(self.ctx, [])
        snap.assert_not_called()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.output.rglob('*') if p.is_file()})
        self.assertIn('+' + FONT_MOD, self.modlist.read_text(encoding='utf-8'))
        report = modops.prune(self.ctx, [], archives=False)
        self.assertNotIn(FONT_MOD, report['mods'])
        self.assertTrue(owned_fonts(self.output))
        self.modlist.write_text('-' + FONT_MOD + '\n', encoding='utf-8')
        modops.localize(self.ctx, [])
        modops.write_profile(self.ctx, [])
        text = self.modlist.read_text(encoding='utf-8')
        self.assertIn('-' + FONT_MOD, text)
        self.assertNotIn('+' + FONT_MOD, text)
    def test_owner_configs_preserved_and_fallback_order(self):
        self.archive.unlink()
        for owner in ('owner', '(overwrite)', '(data)'):
            with self.subTest(owner=owner):
                root = (self.game / 'Data' if owner == '(data)' else self.mo2 / 'overwrite' if owner == '(overwrite)' else self.mo2 / 'mods' / owner)
                path = root / 'Interface/fontconfig.txt'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'owner custom fonts')
                self.modlist.write_text('+owner\n', encoding='utf-8')
                modops.localize(self.ctx, [])
                self.assertEqual(b'owner custom fonts', path.read_bytes())
                self.assertFalse(self.output.exists())
                path.unlink()
        owner_dir = self.mo2 / 'mods' / 'owner'
        owner_dir.mkdir(exist_ok=True)
        arc = owner_dir / 'owner.bsa'
        arc.write_bytes(bsa_file({'interface/fontconfig.txt': b'custom'}))
        self.modlist.write_text('+owner\n', encoding='utf-8')
        before = arc.read_bytes()
        modops.localize(self.ctx, [])
        self.assertEqual(before, arc.read_bytes())
        self.assertFalse(self.output.exists())
        self.setUp()
        modops.localize(self.ctx, [])
        (self.mo2 / 'mods' / 'owner' / 'Interface').mkdir(parents=True)
        (self.mo2 / 'mods' / 'owner' / 'Interface/fontconfig.txt').write_bytes(b'custom')
        modops.write_profile(self.ctx, [self.entry('owner')])
        rows = self.modlist.read_text(encoding='utf-8').splitlines()
        self.assertLess(rows.index('+owner'), rows.index('+' + FONT_MOD))
    def test_error_and_collision_paths(self):
        modops.localize(self.ctx, [])
        path = self.output / 'Interface/fontconfig.txt'
        path.write_bytes(b'owner edit')
        before = self.modlist.read_bytes()
        for unlink in (False, True):
            if unlink:
                self.archive.unlink()
            self.assertRaisesRegex(modops.ModopsError, 'unowned/modified', lambda: modops.localize(self.ctx, []))
            self.assertEqual(b'owner edit', path.read_bytes())
            self.assertEqual(before, self.modlist.read_bytes())
        for resource, data in (('interface/fontconfig_cn.txt', self.config), ('interface/fonts_cn.swf', self.font)):
            with self.subTest(remaining_resource=resource):
                self.setUp()
                self.archive.write_bytes(bsa_file({resource: data}))
                before = self.modlist.read_bytes()
                with mock.patch.object(modops, 'snapshot') as snap,  self.assertRaisesRegex(modops.ModopsError, 'required CHT fonts unavailable'):
                    modops.localize(self.ctx, [])
                self.assert_no_publish(before, snap=snap)
        self.setUp()
        self.archive.unlink()
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot') as snap,  self.assertRaisesRegex(modops.ModopsError, 'official Interface BSA absent'):
            modops.localize(self.ctx, [])
        self.assert_no_publish(before, snap=snap)
        self.setUp()
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot', side_effect=OSError('backup failed')),  self.assertRaises(modops.ModopsError):
            modops.localize(self.ctx, [])
        self.assert_no_publish(before)
        def collision(*args, **kwargs):
            self.output.mkdir()
            (self.output / 'owner.txt').write_bytes(b'owner file')
        self.setUp()
        before = self.modlist.read_bytes()
        with mock.patch.object(modops, 'snapshot', side_effect=collision), self.assertRaises(modops.ModopsError):
            modops.localize(self.ctx, [])
        self.assertEqual(b'owner file', (self.output / 'owner.txt').read_bytes())
        self.assertEqual(before, self.modlist.read_bytes())
        self.assertFalse((self.output / RECEIPT).exists())
if __name__ == '__main__':
    unittest.main()
