import struct, unittest
from fixture import FakeMO2, modops
from test_smoke_sort import real_tes4, tes4
import modops_translate as tr


class ChtProfileRetentionSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.fill = self.mo2 / "mods" / tr.FILL_MOD
        self.fill.mkdir()
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        (self.fill / "AA-Fill.esp").write_bytes(light)
        modops.write_json(self.fill / ".modops-cht-fill.json", {"schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "plugins": ["AA-Fill.esp"]})
        (self.mo2 / "mods/Provider").mkdir()
        (self.mo2 / "mods/Provider/ZZ-Base.esp").write_bytes(real_tes4())
        self.entries = [self.entry("Provider", plugins=["ZZ-Base.esp"])]

    def _prof(self, marker):
        (self.ctx.profile_dir / "modlist.txt").write_text(f"{marker}{tr.FILL_MOD}\n+Provider\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*ZZ-Base.esp\n" + ("*" if marker == "+" else "") + "AA-Fill.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("ZZ-Base.esp\nAA-Fill.esp\n", encoding="utf-8")

    def test_cht_fill_profile_retention_deactivation_and_master_safety(self):
        self._prof("+")
        modops.write_profile(self.ctx, self.entries)
        enabled = [r for r in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines() if r.startswith("+")]
        active = [r[1:] for r in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines() if r.startswith("*")]
        self.assertTrue(enabled[0] == "+" + tr.FILL_MOD and active.index("ZZ-Base.esp") < active.index("AA-Fill.esp"))

        self._prof("-")
        modops.write_profile(self.ctx, self.entries)
        self.assertTrue("-" + tr.FILL_MOD in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
                        and "*AA-Fill.esp" not in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines())

        self._prof("+")
        (self.mo2 / "mods/Provider/ZZ-Base.esp").write_bytes(tes4(["AA-Fill.esp"]))
        before = {n: (self.ctx.profile_dir / n).read_bytes() for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}
        with self.assertRaises(modops.ModopsError):
            modops.write_profile(self.ctx, self.entries)
        self.assertEqual(before, {n: (self.ctx.profile_dir / n).read_bytes() for n in before})


if __name__ == "__main__":
    unittest.main()
