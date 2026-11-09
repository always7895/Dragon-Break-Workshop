import struct
import unittest

from fixture import FakeMO2, modops
from test_smoke_sort import real_tes4, tes4
import modops_translate as tr


class ChtProfileRetentionSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.fill = self.mo2 / 'mods' / tr.FILL_MOD
        self.fill.mkdir()
        light = bytearray(real_tes4())
        struct.pack_into('<I', light, 8, 0x200)
        (self.fill / 'AA-Fill.esp').write_bytes(light)
        modops.write_json(self.fill / '.modops-cht-fill.json', {
            'schema': 'modops.cht-fill-receipt.v1', 'mod': tr.FILL_MOD,
            'plugins': ['AA-Fill.esp'],
        })
        provider = self.mo2 / 'mods' / 'Provider'
        provider.mkdir()
        (provider / 'ZZ-Base.esp').write_bytes(real_tes4())
        self.entries = [self.entry('Provider', plugins=['ZZ-Base.esp'])]

    def profile(self, marker):
        (self.ctx.profile_dir / 'modlist.txt').write_text(
            marker + tr.FILL_MOD + '\n+Provider\n', encoding='utf-8')
        (self.ctx.profile_dir / 'plugins.txt').write_text(
            '*ZZ-Base.esp\n' + ('*' if marker == '+' else '') + 'AA-Fill.esp\n',
            encoding='utf-8')
        (self.ctx.profile_dir / 'loadorder.txt').write_text(
            'ZZ-Base.esp\nAA-Fill.esp\n', encoding='utf-8')

    def test_active_owned_fill_stays_highest_and_loads_last_without_catalog_entry(self):
        self.profile('+')
        modops.write_profile(self.ctx, self.entries)
        mods = (self.ctx.profile_dir / 'modlist.txt').read_text(encoding='utf-8').splitlines()
        enabled = [row for row in mods if row.startswith('+')]
        plugins = (self.ctx.profile_dir / 'plugins.txt').read_text(encoding='utf-8').splitlines()
        active = [row[1:] for row in plugins if row.startswith('*')]
        self.assertEqual('+' + tr.FILL_MOD, enabled[0])
        self.assertLess(active.index('ZZ-Base.esp'), active.index('AA-Fill.esp'))

    def test_receipt_deactivated_fill_does_not_reactivate(self):
        self.profile('-')
        modops.write_profile(self.ctx, self.entries)
        mods = (self.ctx.profile_dir / 'modlist.txt').read_text(encoding='utf-8').splitlines()
        plugins = (self.ctx.profile_dir / 'plugins.txt').read_text(encoding='utf-8').splitlines()
        self.assertIn('-' + tr.FILL_MOD, mods)
        self.assertNotIn('*AA-Fill.esp', plugins)

    def test_dependent_plugin_is_not_silently_broken_by_last_loading_fill(self):
        self.profile('+')
        (self.mo2 / 'mods' / 'Provider' / 'ZZ-Base.esp').write_bytes(tes4(['AA-Fill.esp']))
        before = {name: (self.ctx.profile_dir / name).read_bytes()
                  for name in ('modlist.txt', 'plugins.txt', 'loadorder.txt')}
        with self.assertRaises(modops.ModopsError):
            modops.write_profile(self.ctx, self.entries)
        self.assertEqual(before, {name: (self.ctx.profile_dir / name).read_bytes()
                                  for name in before})


if __name__ == '__main__':
    unittest.main()
