import unittest
from unittest import mock
from fixture import FakeMO2, modops, po, put, rbytes, rtxt, md, ae, at
from modops_vfs_engine import FONT_MOD, FONT_RECEIPT as RECEIPT, owned_fonts
from _helpers import bsa_file
class FreshChtFonts(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.archive = self.game / 'Data/Skyrim - Interface.bsa'
        self.config = (b'fontlib "Interface\\fonts_cn.swf"\n' b'map "$EverywhereFont" = "DFMing-B5 Otf W9" Normal\n')
        self.font = b'FWS' + b'official-test-font'
        put(self.archive, bsa_file({'interface/fontconfig_cn.txt': self.config, 'interface/fonts_cn.swf': self.font}, compressed=True, embedded=True))
        self.output = self.mp(FONT_MOD)
        self.modlist = self.pf('modlist.txt')
        put(self.modlist, '# owner profile\n')
    def assert_no_publish(self, before, *, snap=None):
        if snap is not None:
            snap.assert_not_called()
        at(not (self.output.exists()) and (before) == (rbytes(self.modlist)))
    def test_fresh_localize_rerun_disable_and_prune(self):
        modops.localize(self.ctx, [])
        ae((self.config, self.font),
            (rbytes(self.output / 'Interface/fontconfig.txt'), rbytes(self.output / 'Interface/fonts_cn.swf')))
        at(
            ((owned_fonts(self.output)) and ('+' + FONT_MOD in rtxt(self.modlist)))
            and (modops.sha256(self.archive)) == (modops.load_json(self.output / RECEIPT)['source_sha256'])
        )
        snapshots = list(self.ctx.backup.glob('snapshot-*/manifest.json'))
        ae(1, len(snapshots))
        records = modops.load_json(snapshots[0])['records']
        at(
            (any((r['root'] == 'mods' and r['rel'] == FONT_MOD and (not r['exists']) for r in records)))
            and (any((r['root'] == 'profile' for r in records)))
        )
        before = {p.name: rbytes(p) for p in self.output.rglob('*') if p.is_file()}
        with po(modops, 'snapshot') as snap:
            modops.localize(self.ctx, [])
            modops.write_profile(self.ctx, [])
        snap.assert_not_called()
        at((before) == ({p.name: rbytes(p) for p in self.output.rglob('*') if p.is_file()}) and ('+' + FONT_MOD) in (rtxt(self.modlist)))
        report = modops.prune(self.ctx, [], archives=False)
        at((FONT_MOD not in report['mods']) and (owned_fonts(self.output)))
        put(self.modlist, '-' + FONT_MOD + '\n')
        modops.localize(self.ctx, [])
        modops.write_profile(self.ctx, [])
        text = rtxt(self.modlist)
        at(('-' + FONT_MOD in text) and ('+' + FONT_MOD not in text))
    def test_owner_configs_preserved_and_fallback_order(self):
        self.archive.unlink()
        for owner in ('owner', '(overwrite)', '(data)'):
            with self.subTest(owner=owner):
                root = (self.game / 'Data' if owner == '(data)' else self.mo2 / 'overwrite' if owner == '(overwrite)' else self.mp(owner))
                path = root / 'Interface/fontconfig.txt'
                put(path, b'owner custom fonts')
                put(self.modlist, '+owner\n')
                modops.localize(self.ctx, [])
                at((b'owner custom fonts') == (rbytes(path)) and not (self.output.exists()))
                path.unlink()
        owner_dir = self.mp('owner')
        md(owner_dir)
        arc = owner_dir / 'owner.bsa'
        put(arc, bsa_file({'interface/fontconfig.txt': b'custom'}))
        put(self.modlist, '+owner\n')
        before = rbytes(arc)
        modops.localize(self.ctx, [])
        at((before) == (rbytes(arc)) and not (self.output.exists()))
        self.setUp()
        modops.localize(self.ctx, [])
        md(self.mp('owner/Interface'))
        put(self.mp('owner/Interface/fontconfig.txt'), b'custom')
        modops.write_profile(self.ctx, [self.entry('owner')])
        rows = rtxt(self.modlist).splitlines()
        self.assertLess(rows.index('+owner'), rows.index('+' + FONT_MOD))
    def test_error_and_collision_paths(self):
        modops.localize(self.ctx, [])
        path = self.output / 'Interface/fontconfig.txt'
        put(path, b'owner edit')
        before = rbytes(self.modlist)
        for unlink in (False, True):
            if unlink:
                self.archive.unlink()
            self.assertRaisesRegex(modops.ModopsError, 'unowned/modified', lambda: modops.localize(self.ctx, []))
            ae((b'owner edit', before), (rbytes(path), rbytes(self.modlist)))
        for resource, data in (('interface/fontconfig_cn.txt', self.config), ('interface/fonts_cn.swf', self.font)):
            with self.subTest(remaining_resource=resource):
                self.setUp()
                put(self.archive, bsa_file({resource: data}))
                before = rbytes(self.modlist)
                with po(modops, 'snapshot') as snap,  self.assertRaisesRegex(modops.ModopsError, 'required CHT fonts unavailable'):
                    modops.localize(self.ctx, [])
                self.assert_no_publish(before, snap=snap)
        self.setUp()
        self.archive.unlink()
        before = rbytes(self.modlist)
        with po(modops, 'snapshot') as snap,  self.assertRaisesRegex(modops.ModopsError, 'official Interface BSA absent'):
            modops.localize(self.ctx, [])
        self.assert_no_publish(before, snap=snap)
        self.setUp()
        before = rbytes(self.modlist)
        with po(modops, 'snapshot', se=OSError('backup failed')),  self.assertRaises(modops.ModopsError):
            modops.localize(self.ctx, [])
        self.assert_no_publish(before)
        def collision(*args, **kwargs):
            self.output.mkdir()
            put(self.output / 'owner.txt', b'owner file')
        self.setUp()
        before = rbytes(self.modlist)
        with po(modops, 'snapshot', se=collision), self.assertRaises(modops.ModopsError):
            modops.localize(self.ctx, [])
        at(
            ((b'owner file', before)) == ((rbytes(self.output / 'owner.txt'), rbytes(self.modlist))) and not ((self.output / RECEIPT).exists())
        )
