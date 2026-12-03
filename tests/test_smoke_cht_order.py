import copy
import struct
import unittest

from fixture import FakeMO2
from modops_sort import cht_new_unsafe_winners, cht_safe_priority
from test_smoke_translate import group, plugin_bytes, record, sub, z

def plugin(text, extra=False):
    records = record("WEAP", 0x800, [sub("FULL", z(text))]) + (record("WEAP", 0x801, [sub("FULL", z(text))]) if extra else b"")
    return plugin_bytes([group("WEAP", records)])

class CHTPrioritySmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
    def pair(self, translated=None):
        self.mod("Base", {"Shared.esp": plugin("Iron Sword"), "meta.ini": "base"})
        self.mod("Translation", {"shared.ESP": translated or plugin("鐵劍"), "meta.ini": "translation"})

    def test_safe_promotion_record_types_and_unsafe_skeletons(self):
        self.pair()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        prof = self.ctx.profile_dir / "modlist.txt"
        prof.write_text("+Translation\n+Base\n", encoding="utf-8")
        order, entries = ["Base", "Translation"], [self.entry("Base"), self.entry("Translation", requires=["base"])]
        orig_ent = copy.deepcopy(entries)
        res, rows = cht_safe_priority(self.ctx, order, entries)
        self.assertEqual((["Translation", "Base"], ["Base", "Translation"], orig_ent, "+Translation\n+Base\n", 1),
                         (res, order, entries, prof.read_text(encoding="utf-8"), len(rows)))
        r0 = rows[0]
        self.assertEqual(("Shared.esp", "Base", "Translation", "MATCH", False, 0, 1, "promoted", []),
                         (r0["plugin"], r0["base_mod"], r0["translation_mod"], r0["fit"], r0["wins"], r0["base_cht"], r0["translation_cht"], r0["status"], r0["changed_paths"]))
        self.assertIn("BSA", r0["reason"])
        comp_v = lambda t, c: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(t)), sub("DATA", b"\x01\x02")], compress=c))])
        self.mod("Base", {"Shared.esp": comp_v("Iron Sword", False)})
        self.mod("Translation", {"Shared.esp": comp_v("鐵劍", True)})
        self.assertEqual((["Translation", "Base"], "promoted"), (cht_safe_priority(self.ctx, ["Base", "Translation"], [])[0], cht_safe_priority(self.ctx, ["Base", "Translation"], [])[1][0]["status"]))
        types_v = lambda t: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(t))])),
            *(group(k, record(k, idx, [sub("FULL", z(t)), sub("DESC", z(t))])) for idx, k in enumerate(("ENCH", "AVIF", "LSCR", "RACE", "CLAS"), 0x801))])
        self.mod("Base", {"Shared.esp": types_v("Iron Sword")})
        self.mod("Translation", {"Shared.esp": types_v("鐵劍")})
        self.assertEqual((["Translation", "Base"], "promoted"), (cht_safe_priority(self.ctx, ["Base", "Translation"], [])[0], cht_safe_priority(self.ctx, ["Base", "Translation"], [])[1][0]["status"]))
        for b_blob, t_blob, check in (
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("NPC_", record("NPC_", 0x801, [sub("RNAM", struct.pack("<I", 0x800))]))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("NPC_", record("NPC_", 0x801, [sub("RNAM", struct.pack("<I", 0x801))]))]),
             lambda r: True),
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("QUST", record("QUST", 0x801, [sub("NNAM", b"ABC\0")]))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("QUST", record("QUST", 0x801, [sub("NNAM", b"DEF\0")]))]),
             lambda r: r["fit"] == "UNKNOWN" and "ambiguous" in r["reason"]),
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("REFR", record("REFR", 0x801, [sub("RNAM", struct.pack("<I", 0x800))], compress=True))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("REFR", record("REFR", 0x801, [sub("RNAM", struct.pack("<I", 0x801))], compress=True))]),
             lambda r: r["fit"] != "MATCH"),
            (plugin_bytes([group("WEAP", record("WEAP", 0x02000800, [sub("FULL", z("Iron Sword"))]))], masters=["A.esm", "B.esm"]),
             plugin_bytes([group("WEAP", record("WEAP", 0x02000800, [sub("FULL", z("鐵劍"))]))], masters=["B.esm", "A.esm"]),
             lambda r: r["fit"] == "UNKNOWN" and "master ordering" in r["reason"]),
        ):
            self.mod("Base", {"Shared.esp": b_blob})
            self.mod("Translation", {"Shared.esp": t_blob})
            ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
            self.assertEqual(["Base", "Translation"], ro)
            self.assertTrue(check(rws[0]))

    def test_generated_collateral_stale_and_unknown_winners(self):
        for name in ("DynDOLOD.esp", "Occlusion.esp"):
            self.mod("Base", {name: plugin("Iron Sword")})
            self.mod("Translation", {name: plugin("鐵劍")})
            ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
            row = next(r for r in rws if r["plugin"] == name)
            self.assertTrue(ro == ["Base", "Translation"] and row["status"] == "blocked" and "load-order-generated" in row["reason"])
        import shutil
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair()
        self.mod("Base", {"Scripts/Shared.pex": "base", "Other.esp": plugin("Other")})
        self.mod("Translation", {"scripts/shared.PEX": "translation", "other.ESP": plugin("Other")})
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        row = next(r for r in rws if r["plugin"].casefold() == "shared.esp")
        self.assertEqual((["Base", "Translation"], "blocked", ["other.esp", "scripts/shared.pex"]), (ro, row["status"], row["changed_paths"]))
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair()
        self.mod("Base", {"Nested/Shared.esp": "base"})
        self.mod("Translation", {"nested/shared.ESP": "translation"})
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual((["Base", "Translation"], "blocked", ["nested/shared.esp"]), (ro, rws[0]["status"], rws[0]["changed_paths"]))
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair(plugin("鐵劍", extra=True))
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertTrue(ro == ["Base", "Translation"] and rws[0]["fit"] == "STALE" and rws[0]["status"] == "stale" and rws[0]["reasons"])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        prof = self.ctx.profile_dir / "modlist.txt"
        prof.write_text("+Base\n+Translation\n", encoding="utf-8")
        _, r_prop = cht_safe_priority(self.ctx, ["Translation", "Base"], [])
        unsafe = cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_prop)
        self.assertEqual((1, ("Shared.esp", "Base", "Translation", "STALE"), r_prop[0]["reasons"], []),
                         (len(unsafe), tuple(unsafe[0][k] for k in ("plugin", "old_provider", "new_provider", "fit")), unsafe[0]["reasons"],
                          cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], ("Translation",), r_prop)))
        prof.write_text("+Translation\n+Base\n", encoding="utf-8")
        self.assertEqual([], cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_prop))
        prof.unlink()
        unres = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))]) + record("WEAP", 0x02000801, [sub("FULL", z("鐵劍"))]))])
        self.pair(unres)
        ro_u, rws_u = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertTrue(ro_u == ["Base", "Translation"] and rws_u[0]["fit"] == "UNKNOWN" and rws_u[0]["status"] == "unknown" and rws_u[0]["reasons"])
        _, r_pu = cht_safe_priority(self.ctx, ["Translation", "Base"], [])
        uu = cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_pu)
        self.assertEqual((1, None, "Translation", "UNKNOWN"), (len(uu), uu[0]["old_provider"], uu[0]["new_provider"], uu[0]["fit"]))

    def test_constraints_retries_existing_winners_zero_cht_and_game_data(self):
        self.pair()
        self.mod("Disabled", {"Shared.esp": plugin("鐵劍", extra=True), "Scripts/X.pex": "disabled"})
        entries = [self.entry("Translation", requires=["Base"], dependencies=["Base"], patch_for=["base"], after=["Base"], before=["Top"]),
                   self.entry("Top", requires=["Translation"])]
        order = ["Top", "Base", "Disabled", "Translation"]
        ro, rws = cht_safe_priority(self.ctx, order, entries, disabled=("disabled",))
        self.assertEqual((["Top", "Translation", "Base", "Disabled"], "promoted", "MATCH"), (ro, rws[0]["status"], rws[0]["fit"]))
        entries.append(self.entry("Disabled", after=["Translation"]))
        ro2, rws2 = cht_safe_priority(self.ctx, order, entries, disabled=("Disabled",))
        self.assertTrue(ro2 == order and rws2[0]["status"] == "blocked" and "priority constraints" in rws2[0]["reason"])
        self.mod("Winner", {"SHARED.esp": plugin("鐵劍")})
        ro_w, rws_w = cht_safe_priority(self.ctx, ["Winner", "Base", "Translation"], [])
        by_p = {r["translation_mod"]: r for r in rws_w}
        self.assertEqual((["Winner", "Base", "Translation"], "already_wins", "existing_match_wins"),
                         (ro_w, by_p["Winner"]["status"], by_p["Translation"]["status"]))
        self.mod("Base B", {"B.esp": plugin("Iron Sword")})
        self.mod("Base A", {"A.esp": plugin("Iron Sword")})
        self.mod("Translation B", {"B.esp": plugin("鐵劍")})
        self.mod("Translation A", {"A.esp": plugin("鐵劍")})
        ro_r1, rws_r1 = cht_safe_priority(self.ctx, ["Base B", "Base A", "Translation B", "Translation A"], [self.entry("Translation B", requires=["Translation A"])])
        self.assertEqual((["Translation B", "Base B", "Translation A", "Base A"], ["A.esp", "B.esp"], ["promoted", "promoted"]),
                         (ro_r1, [r["plugin"] for r in rws_r1], [r["status"] for r in rws_r1]))
        self.mod("SharedTr", {"A.esp": plugin("鐵劍"), "B.esp": plugin("鐵劍")})
        ro_r2, rws_r2 = cht_safe_priority(self.ctx, ["Base A", "Base B", "SharedTr"], [])
        self.assertEqual((["SharedTr", "Base A", "Base B"], ["promoted", "promoted"]), (ro_r2, [r["status"] for r in rws_r2]))
        self.mod("ZeroTr", {"A.esp": plugin("Iron Sword")})
        ro_z1, rws_z1 = cht_safe_priority(self.ctx, ["Base A", "ZeroTr"], [self.entry("Base A"), self.entry("ZeroTr", kind="translation")])
        self.assertEqual((["ZeroTr", "Base A"], ("Base A", "ZeroTr", 0, 0, "MATCH", "promoted")),
                         (ro_z1, tuple(rws_z1[0][k] for k in ("base_mod", "translation_mod", "base_cht", "translation_cht", "fit", "status"))))
        ro_z2, rws_z2 = cht_safe_priority(self.ctx, ["ZeroTr", "Base A", "Translation A"],
                                          [self.entry("ZeroTr", kind="translation"), self.entry("Base A"), self.entry("Translation A")])
        bpz = {r["translation_mod"]: r for r in rws_z2}
        self.assertEqual((["ZeroTr", "Base A", "Translation A"], "MATCH", 0, "already_wins", "existing_match_wins"),
                         (ro_z2, bpz["ZeroTr"]["fit"], bpz["ZeroTr"]["translation_cht"], bpz["ZeroTr"]["status"], bpz["Translation A"]["status"]))
        (self.game / "Data/GameShared.esp").write_bytes(plugin("鐵劍"))
        self.mod("GBase", {"GameShared.esp": plugin("Iron Sword")})
        ro_g1, rws_g1 = cht_safe_priority(self.ctx, ["GBase"], [])
        self.assertEqual((["GBase"], "(game Data)", "blocked"), (ro_g1, rws_g1[0]["translation_mod"], rws_g1[0]["status"]))
        (self.game / "Data/GameShared.esp").write_bytes(plugin("Iron Sword"))
        self.mod("GTr", {"GameShared.esp": plugin("鐵劍")})
        ro_g2, rws_g2 = cht_safe_priority(self.ctx, ["GTr"], [])
        self.assertEqual((["GTr"], "(game Data)", "MATCH", "already_wins"), (ro_g2, rws_g2[0]["base_mod"], rws_g2[0]["fit"], rws_g2[0]["status"]))

if __name__ == "__main__":
    unittest.main()
