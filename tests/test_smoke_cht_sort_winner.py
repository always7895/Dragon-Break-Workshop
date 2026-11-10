import unittest

from fixture import FakeMO2, modops
from test_smoke_sort import tes4
from test_smoke_translate import group, plugin_bytes, record, sub, z
import struct
from test_smoke_cht_order import plugin


class WinningPluginMasterSmoke(FakeMO2, unittest.TestCase):
    def test_profile_sorts_masters_from_highest_priority_plugin_copy(self):
        rows = [self.entry("Translation", priority=0),
                self.entry("Base", priority=1),
                self.entry("Master", priority=2)]
        for row in rows:
            (self.mo2 / "mods" / row["name"]).mkdir()
        (self.mo2 / "mods" / "Translation" / "A.esp").write_bytes(tes4(["Z.esp"]))
        (self.mo2 / "mods" / "Base" / "A.esp").write_bytes(tes4())
        (self.mo2 / "mods" / "Master" / "Z.esp").write_bytes(tes4())

        modops.write_profile(self.ctx, rows)

        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertLess(plugins.index("*Z.esp"), plugins.index("*A.esp"))

    def assert_translation_below_base(self):
        rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        enabled = [row[1:] for row in rows if row.startswith("+")]
        # modlist.txt lists the highest priority first.
        self.assertLess(enabled.index("Base"), enabled.index("Translation"))
        report = modops.load_json(self.ctx.profile_dir / "modops-cht-stale.json")
        self.assertEqual("below Base", report["mods"]["Translation"]["action"])
        self.assertEqual("Shared.esp", report["mods"]["Translation"]["plugins"][0]["plugin"])

    def test_profile_keeps_stale_translation_below_its_original(self):
        rows = [self.entry("Translation", priority=0), self.entry("Base", priority=1)]
        for row in rows:
            (self.mo2 / "mods" / row["name"]).mkdir()
        (self.mo2 / "mods" / "Translation" / "Shared.esp").write_bytes(plugin("鐵劍", extra=True))
        (self.mo2 / "mods" / "Base" / "Shared.esp").write_bytes(plugin("Iron Sword"))
        self.ctx.profile_dir.mkdir()
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Base\n+Translation\n", encoding="utf-8")

        modops.write_profile(self.ctx, rows)
        self.assert_translation_below_base()

    def test_profile_keeps_changed_reference_translation_below_its_original(self):
        def variant(text, reference):
            records = (record("WEAP", 0x800, [sub("FULL", z(text))]) +
                       record("REFR", 0x801, [sub("RNAM", struct.pack("<I", reference))]))
            return plugin_bytes([group("WEAP", records)])

        rows = [self.entry("Translation", priority=0), self.entry("Base", priority=1)]
        for row in rows:
            (self.mo2 / "mods" / row["name"]).mkdir()
        (self.mo2 / "mods" / "Translation" / "Shared.esp").write_bytes(variant("鐵劍", 0x801))
        (self.mo2 / "mods" / "Base" / "Shared.esp").write_bytes(variant("Iron Sword", 0x800))
        self.ctx.profile_dir.mkdir()
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Base\n+Translation\n", encoding="utf-8")
        modops.write_profile(self.ctx, rows)
        self.assert_translation_below_base()


if __name__ == "__main__":
    unittest.main()
