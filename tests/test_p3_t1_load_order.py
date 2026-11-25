"""P3-T1: engine-accurate effective load order, load-order validator, lstring header flags and
generator output ownership (offline)."""
import hashlib
import json
import struct
import unittest

from fixture import FakeMO2, modops
import modops_conflicts as conflicts
import modops_lstring as ls
import modops_translate as tr
import test_smoke_translate as _x

ESM = 0x1
ESL = 0x200
LOCALIZED = 0x80


def plugin(groups=(), masters=(), flags=0):
    data = bytearray(_x.plugin_bytes(list(groups), masters=masters))
    struct.pack_into("<I", data, 8, flags)
    return bytes(data)


def avif(form_id, text):
    return _x.group("AVIF", _x.record("AVIF", form_id, [_x.sub("FULL", _x.z(text))]))


class Env(FakeMO2):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def profile(self, mods_high_first, plugins, active=True):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        mark = "*" if active else ""
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# header\n" + "".join(f"{mark}{p}\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(
            "".join(f"{p}\n" for p in plugins), encoding="utf-8")

    def visible(self):
        return conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))


class EffectiveOrder(Env, unittest.TestCase):
    def test_master_flagged_esp_loads_before_plain_plugins(self):
        self.mod("Adamant", {"Adamant.esp": plugin()})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin(flags=ESM)})
        self.mod("Pack", {"Light.esl": plugin(flags=ESL), "Late.esm": plugin()})
        self.profile(["Pack", "USSEP", "Adamant"],
                     ["Adamant.esp", "unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl"])
        names = conflicts.read_plugin_list(self.ctx.profile_dir / "plugins.txt", active_only=True)
        self.assertEqual(["unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl",
                          "Adamant.esp"], conflicts.effective_load_order(names, self.visible()))

    def test_unreadable_plugin_falls_back_to_extension(self):
        self.assertTrue(conflicts.is_master_plugin("X.ESM"))
        self.assertFalse(conflicts.is_master_plugin("X.esp", self.base / "missing.esp"))

    def test_sort_plugins_puts_esm_flagged_esp_before_plain(self):
        self.mod("Adamant", {"Adamant.esp": plugin()})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin(flags=ESM)})
        entries = [self.entry("Adamant", plugins=["Adamant.esp"], priority=1),
                   self.entry("USSEP", plugins=["unofficial skyrim special edition patch.esp"], priority=2)]
        order = modops.sort_plugins(self.ctx, entries, ["Adamant", "USSEP"])
        self.assertLess(order.index("unofficial skyrim special edition patch.esp"), order.index("Adamant.esp"))


class WinnerResolution(Env, unittest.TestCase):
    """AVIF 0x45A: Adamant (plain, inline English) is listed before USSEP (ESM flag, translated)."""

    def setUp(self):
        super().setUp()
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Destruction")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp":
                           plugin([avif(0x45A, "毀滅系法術")], ["Skyrim.esm"], flags=ESM)})
        self.profile(["USSEP", "Adamant"], ["Adamant.esp", "unofficial skyrim special edition patch.esp"])

    def test_adamant_wins_so_its_inline_english_is_a_gap(self):
        sc = tr.scan_profile(self.ctx)
        loaded = [p["name"] for p in sc.parsed if p["name"] != "Skyrim.esm"]
        self.assertEqual(["unofficial skyrim special edition patch.esp", "Adamant.esp"], loaded)
        self.assertEqual(["Destruction"], [g["text"] for g in sc.gaps])
        self.assertEqual("Adamant.esp", sc.parsed[sc.gaps[0]["parsed"]]["name"])

    def test_fill_translates_the_winning_adamant_record_from_the_dictionary(self):
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Destruction": "毀滅系法術"}}), encoding="utf-8")
        result = tr.cht_pipeline(self.ctx, self.base / "o2", hand)
        self.assertEqual(1, result["coverage"]["before"]["EN"])
        self.assertEqual(1, result["fill"]["records"])
        self.assertEqual(0, result["coverage"]["after"]["EN"])

    def test_without_a_dictionary_entry_the_winner_lands_in_the_todo(self):
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Zzzz Unlisted Skill")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp":
                           plugin([avif(0x45A, "未列出")], ["Skyrim.esm"], flags=ESM)})
        sc = tr.scan_profile(self.ctx)
        self.assertEqual(["Zzzz Unlisted Skill"], [g["text"] for g in sc.gaps])


class LoadOrderValidator(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod("A", {"A.esp": plugin(masters=["B.esp"])})
        self.mod("B", {"B.esp": plugin()})
        self.mod("M", {"M.esp": plugin(flags=ESM)})

    def problems(self, order):
        self.profile(["M", "B", "A"], order)
        return conflicts.load_order_problems(self.ctx.profile_dir, self.visible())

    def test_valid_order_has_no_problem(self):
        self.assertEqual([], self.problems(["M.esp", "B.esp", "A.esp"]))

    def test_master_flagged_after_non_master_is_reported(self):
        problems = self.problems(["B.esp", "M.esp", "A.esp"])
        self.assertEqual(1, len(problems))
        self.assertIn("M.esp is master-flagged but listed after non-master B.esp", problems[0])

    def test_plugin_before_its_master_is_reported(self):
        problems = self.problems(["M.esp", "A.esp", "B.esp"])
        self.assertEqual(["A.esp loads before its master B.esp in the effective load order"], problems)

    def test_inactive_plugins_are_ignored(self):
        self.profile(["M", "B", "A"], ["B.esp", "M.esp"], active=False)
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))

    def test_go_validator_raises_and_writes_report(self):
        self.profile(["M", "B", "A"], ["B.esp", "M.esp", "A.esp"])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.require_valid_load_order(self.ctx)
        self.assertIn("invalid load order", str(caught.exception))
        report = json.loads((self.ctx.profile_dir / "modops-load-order.json").read_text(encoding="utf-8"))
        self.assertFalse(report["valid"])
        self.profile(["M", "B", "A"], ["M.esp", "B.esp", "A.esp"])
        modops.require_valid_load_order(self.ctx)


class LstringHeaderFlags(Env, unittest.TestCase):
    def flags_of(self, data):
        return struct.unpack_from("<I", data, 8)[0]

    def test_all_inline_repair_keeps_esm_and_esl(self):
        src = plugin([avif(0x800, "Hello")], flags=ESM | ESL | LOCALIZED)
        self.mod("CHT Pack", {"X.esp": src})
        rows = ls.find_defects(self.mo2, ["CHT Pack"])
        self.assertEqual(["all_inline_localized"], [r["class"] for r in rows])
        out = ls.repair_row(self.mo2, ["CHT Pack"], rows[0])["X.esp"]
        self.assertEqual(ESM | ESL, self.flags_of(out))

    def test_inline_in_localized_repair_keeps_esm_and_esl(self):
        body = (_x.record("AVIF", 0x800, [_x.sub("FULL", _x.z("Hello"))]) +
                _x.record("AVIF", 0x801, [_x.sub("FULL", struct.pack("<I", 5))]))
        src = plugin([_x.group("AVIF", body)], flags=ESM | ESL | LOCALIZED)
        self.mod("CHT Pack", {"X.esp": src,
                              "Strings/X_english.STRINGS": _x.strings_file([(5, "Existing")])})
        rows = ls.find_defects(self.mo2, ["CHT Pack"])
        self.assertEqual(["inline_in_localized"], [r["class"] for r in rows])
        out = ls.repair_row(self.mo2, ["CHT Pack"], rows[0])["X.esp"]
        self.assertEqual(ESM | ESL | LOCALIZED, self.flags_of(out))


class GeneratorOwnership(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"

    def easynpc(self, data=None, receipt=True):
        data = data or plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("EasyNPC Output", {self.NAME: data})
        if receipt:
            (self.mo2 / "mods/EasyNPC Output/.modops-autogen.json").write_text(json.dumps(
                {"schema": "modops.easynpc-auto.v1",
                 "files": {self.NAME: hashlib.sha256(data).hexdigest()}}), encoding="utf-8")
        return data

    def stale(self):
        self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x900, "Old")], ["Skyrim.esm"])})

    def test_find_defects_skips_stale_generator_copy_but_not_other_plugins(self):
        self.easynpc()
        bad = plugin([avif(0x800, "Hello")], flags=LOCALIZED)
        self.mod("zz - Stale CHT Overlay", {self.NAME: bad, "Other.esp": bad})
        rows = ls.find_defects(self.mo2, ["EasyNPC Output", "zz - Stale CHT Overlay"])
        self.assertEqual(["Other.esp"], [r["plugin"] for r in rows])

    def test_find_defects_skips_generator_name_even_before_the_generator_ran(self):
        self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x800, "Hello")], flags=LOCALIZED)})
        self.assertEqual([], ls.find_defects(self.mo2, ["zz - Stale CHT Overlay"]))

    def test_fill_skips_stale_winner_and_translates_the_generator_output(self):
        self.easynpc()
        self.stale()
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Fresh": "新鮮", "Old": "舊的"}}), encoding="utf-8")
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        stale_run = tr.cht_pipeline(self.ctx, self.base / "o1", hand)
        self.assertEqual(0, stale_run["fill"]["records"])
        self.assertEqual({"generator_output_not_owned": 1}, stale_run["fill"]["skipped"]["by_reason"])
        self.profile(["EasyNPC Output", "zz - Stale CHT Overlay"], [self.NAME])
        fresh_run = tr.cht_pipeline(self.ctx, self.base / "o2", hand)
        self.assertEqual(1, fresh_run["fill"]["records"])

    def test_guard_fails_when_a_stale_copy_wins_and_passes_after_hide(self):
        self.easynpc()
        self.stale()
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.require_generator_ownership(self.ctx)
        self.assertIn("not by its generator", str(caught.exception))
        rows = modops.hide_stale_generator_copies(self.ctx)
        self.assertEqual([("zz - Stale CHT Overlay", self.NAME)], [(r["mod"], r["plugin"]) for r in rows])
        stale = self.mo2 / "mods/zz - Stale CHT Overlay"
        self.assertFalse((stale / self.NAME).exists())
        self.assertTrue((stale / (self.NAME + ".mohidden")).is_file())
        modops.require_generator_ownership(self.ctx)
        self.assertEqual([], modops.hide_stale_generator_copies(self.ctx))

    def test_guard_fails_on_receipt_hash_mismatch(self):
        self.easynpc()
        (self.mo2 / "mods/EasyNPC Output" / self.NAME).write_bytes(b"tampered")
        self.profile(["EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.require_generator_ownership(self.ctx)
        self.assertIn("differs from its receipt", str(caught.exception))



class HoistingAndImplicitOrder(Env, unittest.TestCase):
    def test_non_master_master_of_an_esm_flagged_plugin_is_hoisted(self):
        self.mod("A", {"A.esp": plugin()})
        self.mod("M", {"M.esp": plugin(masters=["A.esp"], flags=ESM)})
        self.mod("B", {"B.esp": plugin()})
        self.profile(["B", "M", "A"], ["A.esp", "B.esp", "M.esp"])
        visible = self.visible()
        self.assertEqual({"a.esp"}, conflicts.hoisted_plugins(["A.esp", "B.esp", "M.esp"], visible))
        self.assertEqual(["A.esp", "M.esp", "B.esp"],
                         conflicts.effective_load_order(["A.esp", "B.esp", "M.esp"], visible))
        # plugins.txt A, M, B: the engine accepts it (A is hoisted, so check 1 does not fire).
        self.profile(["B", "M", "A"], ["A.esp", "M.esp", "B.esp"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, visible))

    def test_hoisted_plugin_listed_after_its_dependant_is_still_reported(self):
        self.mod("A", {"A.esp": plugin()})
        self.mod("M", {"M.esp": plugin(masters=["A.esp"], flags=ESM)})
        self.profile(["M", "A"], ["M.esp", "A.esp"])
        self.assertEqual(["M.esp loads before its master A.esp in the effective load order"],
                         conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))

    def test_implicit_plugins_are_pinned_in_engine_order(self):
        names = ["Dragonborn.esm", "Embers XD.esm", "HearthFires.esm", "ccCurios.esm", "Skyrim.esm", "ccFish.esm"]
        implicit = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm",
                    "ccFish.esm", "ccCurios.esm"]
        self.assertEqual(["Skyrim.esm", "HearthFires.esm", "Dragonborn.esm", "ccFish.esm", "ccCurios.esm",
                          "Embers XD.esm"], conflicts.effective_load_order(names, {}, implicit=implicit))


class FirstGoSequence(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"

    def test_stale_copy_sort_hide_validate(self):
        stale = plugin([avif(0x900, "Old")], ["Skyrim.esm"], flags=ESL)
        fresh = plugin([avif(0x900, "Fresh")], ["Skyrim.esm", "Inigo.esp"])
        self.mod("zz - Stale CHT Overlay", {self.NAME: stale})
        self.mod("EasyNPC Output", {self.NAME: fresh})
        (self.mo2 / "mods/EasyNPC Output/.modops-autogen.json").write_text(json.dumps(
            {"files": {self.NAME: hashlib.sha256(fresh).hexdigest()}}), encoding="utf-8")
        self.mod("Inigo", {"Inigo.esp": plugin(masters=["Skyrim.esm"])})
        mods = ["zz - Stale CHT Overlay", "EasyNPC Output", "Inigo"]
        # Order computed while the stale copy (one master) wins: NPC Appearances before Inigo.
        self.profile(mods, [self.NAME, "Inigo.esp"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        modops.hide_stale_generator_copies(self.ctx)
        self.assertEqual(1, len(conflicts.load_order_problems(self.ctx.profile_dir, self.visible())))
        entries = [self.entry(m, plugins=[]) for m in reversed(mods)]
        order = modops.sort_plugins(self.ctx, entries, mods)
        self.assertLess(order.index("Inigo.esp"), order.index(self.NAME))
        self.profile(mods, order)
        modops.require_valid_load_order(self.ctx)
        modops.require_generator_ownership(self.ctx)


class DynDolodOwnership(Env, unittest.TestCase):
    def test_dyndolod_output_folder_owns_its_plugins_without_a_receipt(self):
        out = plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("DynDOLOD Output - E115", {"DynDOLOD.esp": out, "Other.esp": out})
        self.mod("zz - FastLean", {"DynDOLOD.esp": plugin([avif(0x900, "Old")], ["Skyrim.esm"])})
        owners = conflicts.generator_owners(self.mo2 / "mods")
        self.assertEqual({"dyndolod.esp"}, set(owners))
        self.profile(["zz - FastLean", "DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        rows = modops.hide_stale_generator_copies(self.ctx)
        self.assertEqual([("zz - FastLean", "DynDOLOD.esp")], [(r["mod"], r["plugin"]) for r in rows])
        modops.require_generator_ownership(self.ctx)

    def test_fill_keeps_translating_the_dyndolod_output(self):
        out = plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("DynDOLOD Output - E115", {"DynDOLOD.esp": out})
        self.profile(["DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Fresh": "新鮮"}}), encoding="utf-8")
        self.assertEqual(1, tr.cht_pipeline(self.ctx, self.base / "o", hand)["fill"]["records"])

    def test_generated_kind_catalogue_folder_owns_generator_names(self):
        self.mod("My Generated", {"PGPatcher.esp": plugin(), "Plain.esp": plugin()})
        self.assertEqual({}, conflicts.generator_owners(self.mo2 / "mods"))
        self.assertEqual({"pgpatcher.esp"}, set(conflicts.generator_owners(
            self.mo2 / "mods", generated=["My Generated"])))



class SortHoistingAndInvisible(Env, unittest.TestCase):
    def test_sort_plugins_hoists_the_master_of_an_esm_flagged_plugin(self):
        self.mod("B", {"B.esp": plugin()})
        self.mod("A", {"A.esp": plugin()})
        self.mod("M", {"M.esp": plugin(masters=["A.esp"], flags=ESM)})
        entries = [self.entry(n, plugins=[f"{n}.esp"]) for n in ("B", "A", "M")]
        order = modops.sort_plugins(self.ctx, entries, ["B", "A", "M"])
        self.assertLess(order.index("A.esp"), order.index("M.esp"))
        self.assertLess(order.index("M.esp"), order.index("B.esp"))
        self.profile(["B", "A", "M"], order)
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))

    def test_invisible_active_rows_are_not_order_problems(self):
        self.mod("B", {"B.esp": plugin()})
        self.profile(["B"], ["B.esp", "Missing.esm"])
        self.assertEqual([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))


if __name__ == "__main__":
    unittest.main()
