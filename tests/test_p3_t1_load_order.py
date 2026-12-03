"""P3-T1: engine-accurate effective load order, load-order validator, lstring header flags and"""
import hashlib, json, struct, unittest
from fixture import FakeMO2, modops
import modops_conflicts as conflicts, modops_lstring as ls, modops_translate as tr, test_smoke_translate as _x

ESM, ESL, LOCALIZED = 0x1, 0x200, 0x80
def plugin(groups=(), masters=(), flags=0):
    data = bytearray(_x.plugin_bytes(list(groups), masters=masters))
    struct.pack_into("<I", data, 8, flags)
    return bytes(data)
avif = lambda fid, text: _x.group("AVIF", _x.record("AVIF", fid, [_x.sub("FULL", _x.z(text))]))

class Env(FakeMO2):
    def mod(self, name, files):
        for rel, data in files.items():
            p = self.mo2 / "mods" / name / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    def profile(self, mods_high_first, plugins, active=True):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("# header\n" + "".join(f"{'*' if active else ''}{p}\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(f"{p}\n" for p in plugins), encoding="utf-8")
    visible = lambda self: conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))

class EffectiveOrder(Env, unittest.TestCase):
    def test_effective_order_fallback_and_sort_plugins(self):
        self.mod("Adamant", {"Adamant.esp": plugin()})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin(flags=ESM)})
        self.mod("Pack", {"Light.esl": plugin(flags=ESL), "Late.esm": plugin()})
        self.profile(["Pack", "USSEP", "Adamant"], ["Adamant.esp", "unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl"])
        names = conflicts.read_plugin_list(self.ctx.profile_dir / "plugins.txt", active_only=True)
        self.assertEqual(["unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl", "Adamant.esp"], conflicts.effective_load_order(names, self.visible()))
        self.assertTrue(conflicts.is_master_plugin("X.ESM") and not conflicts.is_master_plugin("X.esp", self.base / "missing.esp"))
        order = modops.sort_plugins(self.ctx, [self.entry("Adamant", plugins=["Adamant.esp"], priority=1), self.entry("USSEP", plugins=["unofficial skyrim special edition patch.esp"], priority=2)], ["Adamant", "USSEP"])
        self.assertLess(order.index("unofficial skyrim special edition patch.esp"), order.index("Adamant.esp"))

class WinnerResolution(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Destruction")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin([avif(0x45A, "毀滅系法術")], ["Skyrim.esm"], flags=ESM)})
        self.profile(["USSEP", "Adamant"], ["Adamant.esp", "unofficial skyrim special edition patch.esp"])
    def test_winner_resolution_fill_and_unlisted_gap(self):
        sc = tr.scan_profile(self.ctx)
        self.assertEqual((["unofficial skyrim special edition patch.esp", "Adamant.esp"], ["Destruction"], "Adamant.esp"), ([p["name"] for p in sc.parsed if p["name"] != "Skyrim.esm"], [g["text"] for g in sc.gaps], sc.parsed[sc.gaps[0]["parsed"]]["name"]))
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Destruction": "毀滅系法術"}}), encoding="utf-8")
        res = tr.cht_pipeline(self.ctx, self.base / "o2", hand)
        self.assertEqual((1, 1, 0), (res["coverage"]["before"]["EN"], res["fill"]["records"], res["coverage"]["after"]["EN"]))
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Zzzz Unlisted Skill")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin([avif(0x45A, "未列出")], ["Skyrim.esm"], flags=ESM)})
        self.assertEqual(["Zzzz Unlisted Skill"], [g["text"] for g in tr.scan_profile(self.ctx).gaps])

class LoadOrderValidator(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for m, kw in (("A", {"masters": ["B.esp"]}), ("B", {}), ("M", {"flags": ESM})): self.mod(m, {f"{m}.esp": plugin(**kw)})
    def problems(self, order):
        self.profile(["M", "B", "A"], order)
        return conflicts.load_order_problems(self.ctx.profile_dir, self.visible())
    def test_validator_cases(self):
        self.assertEqual([], self.problems(["M.esp", "B.esp", "A.esp"]))
        p_m = self.problems(["B.esp", "M.esp", "A.esp"])
        self.assertTrue(len(p_m) == 1 and "M.esp is master-flagged but listed after non-master B.esp" in p_m[0])
        self.assertEqual(["A.esp loads before its master B.esp in the effective load order"], self.problems(["M.esp", "A.esp", "B.esp"]))
        self.profile(["M", "B", "A"], ["B.esp", "M.esp"], active=False)
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        self.profile(["M", "B", "A"], ["B.esp", "M.esp", "A.esp"])
        with self.assertRaises(modops.ModopsError) as caught: modops.require_valid_load_order(self.ctx)
        self.assertTrue("invalid load order" in str(caught.exception) and not json.loads((self.ctx.profile_dir / "modops-load-order.json").read_text(encoding="utf-8"))["valid"])
        self.profile(["M", "B", "A"], ["M.esp", "B.esp", "A.esp"])
        modops.require_valid_load_order(self.ctx)

class LstringHeaderFlags(Env, unittest.TestCase):
    flags_of = lambda self, data: struct.unpack_from("<I", data, 8)[0]
    def test_repair_keeps_esm_and_esl(self):
        self.mod("CHT Pack", {"X.esp": plugin([avif(0x800, "Hello")], flags=ESM | ESL | LOCALIZED)})
        r1 = ls.find_defects(self.mo2, ["CHT Pack"])
        self.assertEqual((["all_inline_localized"], ESM | ESL), ([r["class"] for r in r1], self.flags_of(ls.repair_row(self.mo2, ["CHT Pack"], r1[0])["X.esp"])))
        body = _x.record("AVIF", 0x800, [_x.sub("FULL", _x.z("Hello"))]) + _x.record("AVIF", 0x801, [_x.sub("FULL", struct.pack("<I", 5))])
        self.mod("CHT Pack", {"X.esp": plugin([_x.group("AVIF", body)], flags=ESM | ESL | LOCALIZED), "Strings/X_english.STRINGS": _x.strings_file([(5, "Existing")])})
        r2 = ls.find_defects(self.mo2, ["CHT Pack"])
        self.assertEqual((["inline_in_localized"], ESM | ESL | LOCALIZED), ([r["class"] for r in r2], self.flags_of(ls.repair_row(self.mo2, ["CHT Pack"], r2[0])["X.esp"])))

class GeneratorOwnership(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"
    def easynpc(self, data=None):
        data = data or plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("EasyNPC Output", {self.NAME: data, ".modops-autogen.json": json.dumps({"schema": "modops.easynpc-auto.v1", "files": {self.NAME: hashlib.sha256(data).hexdigest()}})})
    stale = lambda self: self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x900, "Old")], ["Skyrim.esm"])})
    def test_generator_ownership_and_stale_hiding(self):
        self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x800, "Hello")], flags=LOCALIZED)})
        self.assertEqual([], ls.find_defects(self.mo2, ["zz - Stale CHT Overlay"]))
        self.easynpc()
        bad = plugin([avif(0x800, "Hello")], flags=LOCALIZED)
        self.mod("zz - Stale CHT Overlay", {self.NAME: bad, "Other.esp": bad})
        self.assertEqual(["Other.esp"], [r["plugin"] for r in ls.find_defects(self.mo2, ["EasyNPC Output", "zz - Stale CHT Overlay"])])
        self.stale()
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Fresh": "新鮮", "Old": "舊的"}}), encoding="utf-8")
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        sr = tr.cht_pipeline(self.ctx, self.base / "o1", hand)
        self.assertEqual((0, {"generator_output_not_owned": 1}), (sr["fill"]["records"], sr["fill"]["skipped"]["by_reason"]))
        self.profile(["EasyNPC Output", "zz - Stale CHT Overlay"], [self.NAME])
        self.assertEqual(1, tr.cht_pipeline(self.ctx, self.base / "o2", hand)["fill"]["records"])
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as c1: modops.require_generator_ownership(self.ctx)
        self.assertIn("not by its generator", str(c1.exception))
        rows, stale_dir = modops.hide_stale_generator_copies(self.ctx), self.mo2 / "mods/zz - Stale CHT Overlay"
        self.assertEqual(([("zz - Stale CHT Overlay", self.NAME)], False, True), ([(r["mod"], r["plugin"]) for r in rows], (stale_dir / self.NAME).exists(), (stale_dir / (self.NAME + ".mohidden")).is_file()))
        modops.require_generator_ownership(self.ctx)
        self.assertEqual([], modops.hide_stale_generator_copies(self.ctx))
        (self.mo2 / "mods/EasyNPC Output" / self.NAME).write_bytes(b"tampered")
        self.profile(["EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as c2: modops.require_generator_ownership(self.ctx)
        self.assertIn("differs from its receipt", str(c2.exception))

class HoistingFirstGoAndDynDolod(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"
    def test_hoisting_implicit_and_sort_invisible(self):
        self.mod("A", {"A.esp": plugin()})
        self.mod("M", {"M.esp": plugin(masters=["A.esp"], flags=ESM)})
        self.mod("B", {"B.esp": plugin()})
        self.profile(["B", "M", "A"], ["A.esp", "B.esp", "M.esp"])
        vis = self.visible()
        self.assertEqual(({"a.esp"}, ["A.esp", "M.esp", "B.esp"]), (conflicts.hoisted_plugins(["A.esp", "B.esp", "M.esp"], vis), conflicts.effective_load_order(["A.esp", "B.esp", "M.esp"], vis)))
        self.profile(["B", "M", "A"], ["A.esp", "M.esp", "B.esp"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, vis))
        self.profile(["M", "A"], ["M.esp", "A.esp"])
        self.assertEqual(["M.esp loads before its master A.esp in the effective load order"], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        order = modops.sort_plugins(self.ctx, [self.entry(n, plugins=[f"{n}.esp"]) for n in ("B", "A", "M")], ["B", "A", "M"])
        self.assertTrue(order.index("A.esp") < order.index("M.esp") < order.index("B.esp"))
        self.profile(["B", "A", "M"], order)
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        self.profile(["B"], ["B.esp", "Missing.esm"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        self.assertEqual(["Skyrim.esm", "HearthFires.esm", "Dragonborn.esm", "ccFish.esm", "ccCurios.esm", "Embers XD.esm"],
                         conflicts.effective_load_order(["Dragonborn.esm", "Embers XD.esm", "HearthFires.esm", "ccCurios.esm", "Skyrim.esm", "ccFish.esm"], {}, implicit=["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm", "ccFish.esm", "ccCurios.esm"]))
    def test_first_go_sequence_and_dyndolod_ownership(self):
        stale, fresh = plugin([avif(0x900, "Old")], ["Skyrim.esm"], flags=ESL), plugin([avif(0x900, "Fresh")], ["Skyrim.esm", "Inigo.esp"])
        self.mod("zz - Stale CHT Overlay", {self.NAME: stale})
        self.mod("EasyNPC Output", {self.NAME: fresh, ".modops-autogen.json": json.dumps({"files": {self.NAME: hashlib.sha256(fresh).hexdigest()}})})
        self.mod("Inigo", {"Inigo.esp": plugin(masters=["Skyrim.esm"])})
        mods = ["zz - Stale CHT Overlay", "EasyNPC Output", "Inigo"]
        self.profile(mods, [self.NAME, "Inigo.esp"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        modops.hide_stale_generator_copies(self.ctx)
        self.assertEqual(1, len(conflicts.load_order_problems(self.ctx.profile_dir, self.visible())))
        order = modops.sort_plugins(self.ctx, [self.entry(m, plugins=[]) for m in reversed(mods)], mods)
        self.assertLess(order.index("Inigo.esp"), order.index(self.NAME))
        self.profile(mods, order)
        modops.require_valid_load_order(self.ctx)
        modops.require_generator_ownership(self.ctx)
        self.setUp()
        out = plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("DynDOLOD Output - E115", {"DynDOLOD.esp": out, "Other.esp": out})
        self.mod("zz - FastLean", {"DynDOLOD.esp": plugin([avif(0x900, "Old")], ["Skyrim.esm"])})
        self.assertEqual({"dyndolod.esp"}, set(conflicts.generator_owners(self.mo2 / "mods")))
        self.profile(["zz - FastLean", "DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        self.assertEqual([("zz - FastLean", "DynDOLOD.esp")], [(r["mod"], r["plugin"]) for r in modops.hide_stale_generator_copies(self.ctx)])
        modops.require_generator_ownership(self.ctx)
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Fresh": "新鮮"}}), encoding="utf-8")
        self.profile(["DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        self.assertEqual(1, tr.cht_pipeline(self.ctx, self.base / "o", hand)["fill"]["records"])
        self.setUp()
        self.mod("My Generated", {"PGPatcher.esp": plugin(), "Plain.esp": plugin()})
        self.assertEqual(({}, {"pgpatcher.esp"}), (conflicts.generator_owners(self.mo2 / "mods"), set(conflicts.generator_owners(self.mo2 / "mods", generated=["My Generated"]))))

if __name__ == "__main__":
    unittest.main()
