"""Who may win a file: translated copies of plugins and patches (the owner's old Chinese overlay had broken navmeshes, clouds and dialogue branches)."""
import contextlib, io, struct, unittest
from unittest import mock
from _helpers import U32, group, plugin_bytes, record, sub, z
from fixture import FakeMO2, modops, put
import modops_sort as true
def esp(name, *more, damage=12, masters=("Skyrim.esm",), nav=b""):
    weapon = record("WEAP", 0x01000800, [sub("EDID", z("Sword")), sub("FULL", z(name)), sub("DATA", U32(damage))])
    mesh = [group("NAVI", record("NAVM", 0x01000801, [nav]))] if nav else []
    return plugin_bytes([group("WEAP", weapon + b"".join(more)), *mesh], masters=list(masters))
BIG = struct.pack("<4sHI", b"XXXX", 4, 70000)
class TrueCopies(FakeMO2, unittest.TestCase):
    def mod(self, name, **files):
        for rel, data in files.items(): put(self.mo2 / "mods" / name / rel.replace("__", "."), data)
    def test_what_is_a_translation_and_what_is_damage(self):
        put(base := self.base / "a.esp", esp("Iron Sword", nav=BIG + b"NVNM\0\0" + b"\x0c\0\0\0" * 17500))
        for data, words in ((esp("鐵劍", nav=BIG + b"NVNM\0\0" + b"\x0c\0\0\0" * 17500), ""), (esp("鐵劍", nav=BIG + b"\x0c\0\0\0" * 17500), "record is broken"), (esp("鐵劍", damage=7, nav=BIG + b"NVNM\0\0" + b"\x0c\0\0\0" * 17500), "DATA is no text"),
                            (esp("鐵劍"), "another version (1 records"), (esp("鐵劍", masters=("Update.esm",)), "another version (masters"), (b"no plugin", "unreadable")):
            put(copy := self.base / "b.esp", data)
            self.assertIn(words or "", (why := true.damage(None, base, copy)))
            self.assertEqual(bool(words), bool(why), (words, why))
    def test_a_damaged_copy_leaves_the_game_and_keeps_its_texts(self):
        self.mod("Blades", **{"Blades__esp": esp("Iron Sword"), "Good__esp": esp("Iron Sword")})
        self.mod("Old CHT Overlay", **{"Blades__esp": esp("鐵劍", damage=1), "Good__esp": esp("鐵劍"), "Alone__esp": esp("孤本")})
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        names, snap, out = ["Old CHT Overlay", "Blades"], mock.Mock(), io.StringIO()
        with contextlib.redirect_stdout(out): order = true.guard(self.ctx, names, snapshot=snap)
        self.assertEqual([*names, true.SOURCES], order)
        mods = self.mo2 / "mods"
        self.assertEqual((["Alone.esp", "Blades.esp.mohidden", "Good.esp"], ["Blades.esp"]), tuple(sorted(p.name for p in (mods / n).iterdir()) for n in ("Old CHT Overlay", true.SOURCES)))
        self.assertIn("DATA is no text", out.getvalue())
        self.assertEqual([mods / "Old CHT Overlay" / "Blades.esp"], snap.call_args.kwargs["mod_files"])
        self.assertEqual((order, 1), (true.guard(self.ctx, order, snapshot=snap), snap.call_count))  # nothing left to do
        true.guard(self.ctx, ["Old CHT Overlay"])  # the mod is gone: its translation must not become the plugin
        self.assertEqual(["Blades.esp.mohidden"], [p.name for p in (mods / true.SOURCES).iterdir()])
        true.guard(self.ctx, names)
        self.assertEqual(["Blades.esp"], [p.name for p in (mods / true.SOURCES).iterdir()])
    def test_a_patch_wins_over_the_mod_it_is_made_for(self):
        self.mod("Zeta Ship", **{"Ship__esp": esp("Ship"), "meshes/ship__nif": b"dark", "scripts/ski__pex": b"1"})
        self.mod("Alpha Lights Patches", **{"LightsShip__esp": esp("Lamp", masters=("Skyrim.esm", "Ship.esp")), "meshes/ship__nif": b"lit"})
        self.mod("Beta Menu", **{"Menu__esp": esp("Menu", masters=("Ship.esp",)), "scripts/ski__pex": b"old copy"})
        rows = [self.entry("Alpha Lights Patches"), self.entry("Beta Menu"), self.entry("Zeta Ship")]
        for entries in (rows, rows[::-1]):
            order = modops.sort_mods(true.with_patches_above(self.ctx, entries), self.mo2)
            self.assertLess(order.index("Alpha Lights Patches"), order.index("Zeta Ship"), order)
        self.assertEqual({"Alpha Lights Patches": ["Zeta Ship"]}, self.ctx._patch_edges[1])  # an old copy of a script is no patch
        self.profile_files(modlist="+Zeta Ship\n+Alpha Lights Patches\n", plugins="*Ship.esp\n*LightsShip.esp\n")
        self.assertEqual(["Alpha Lights Patches 應該蓋過 Zeta Ship"], true.problems(self.ctx))
        self.profile_files(modlist="+Alpha Lights Patches\n+Zeta Ship\n", plugins="*Ship.esp\n*LightsShip.esp\n")
        self.assertEqual([], true.problems(self.ctx))
if __name__ == "__main__": unittest.main()
