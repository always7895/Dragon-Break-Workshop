import json
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_translate as tr
import test_smoke_translate as _smoke


class RefillProvenanceSmoke(_smoke.FakeMO2, unittest.TestCase):
    """Refill inputs, source receipts and the rules that keep bad text from being reused."""

    mod, profile, plugin, fill = (
        _smoke.GapSmoke.mod, _smoke.GapSmoke.profile,
        _smoke.GapSmoke.plugin, _smoke.GapSmoke.fill)
    weap = staticmethod(_smoke.GapSmoke.weap)
    LOSER, WINNER = "Bawbs.esp", "Adamant.esp"

    def profile(self, mods_high_first, plugins):
        """Every plugin here masters M.esm; a fill whose master is not loaded is skipped by design."""
        self.mod("M", {"M.esm": _smoke.plugin_bytes([])})
        _smoke.GapSmoke.profile(self, [*mods_high_first, "M"], ["M.esm", *plugins])

    def loser(self, axe_id=0x00000800, axe="Bound Axe"):
        return self.plugin(self.weap(axe_id, FULL=axe),
                           self.weap(0x01000801, FULL="Own Sword"), masters=["M.esm"])

    def build_installed(self, dictionary, positional=None, loser=None, receipt=True):
        """Build a first fill, install it (with or without its receipt)."""
        self.mod("Bawbs", {self.LOSER: loser or self.loser()})
        self.profile(["Bawbs"], [self.LOSER])
        original = tr.harvest_positional
        tr.harvest_positional = lambda sc: dict(positional or {})
        try:
            first = self.fill(dictionary, tr.scan_profile(self.ctx))
        finally:
            tr.harvest_positional = original
        fill = Path(first["files"][0]["path"])
        files = {fill.name: fill.read_bytes()}
        sidecar = fill.parent / tr.SOURCE_RECEIPT_NAME
        if receipt and sidecar.is_file():
            files[tr.SOURCE_RECEIPT_NAME] = sidecar.read_bytes()
        self.mod(tr.FILL_MOD, files)
        self.profile([tr.FILL_MOD, "Bawbs"], [self.LOSER, fill.name])
        self.fill_name = fill.name
        return first

    @staticmethod
    def axe_key(text="Bound Axe", cht="召喚斧"):
        return {("bawbs.esp", "WEAP", "m.esm", 0x800, "FULL", 0): (text, cht)}

    def texts(self, result):
        return {(item["source"], tr.decode_text(value))
                for item in result["files"]
                for *_rest, value in tr.read_plugin_text(Path(item["path"]))["texts"]}

    def rebuild(self, dictionary, scan=None):
        original = tr.harvest_positional
        tr.harvest_positional = lambda sc: {}
        try:
            return self.fill(dictionary, scan or tr.scan_profile(self.ctx))
        finally:
            tr.harvest_positional = original

    # -- refill of a fill copied from a losing source ------------------------------------

    def install_winner(self, text):
        self.mod("Adamant", {self.WINNER: self.plugin(
            self.weap(0x00000800, FULL=text), masters=["M.esm"])})
        self.profile([tr.FILL_MOD, "Adamant", "Bawbs"],
                     [self.LOSER, self.WINNER, self.fill_name])
        return tr.scan_profile(self.ctx)

    def test_real_winner_under_a_fill_of_a_losing_source_is_a_refill_input(self):
        both = {"Bound Axe": "召喚斧", "Own Sword": "自有劍"}
        self.build_installed(both)
        scan = self.install_winner("Bound Axe")
        self.assertIsNone(scan.fill_source_positions.get(("M.esm", 0x800)))
        self.assertIn(("Adamant.esp", "Bound Axe"),
                      {(g["plugin"], g["text"]) for g in scan.refill_gaps})
        rebuilt = self.rebuild(both, scan)
        self.assertIn((self.WINNER, "召喚斧"), self.texts(rebuilt))
        self.assertEqual([], rebuilt["skipped"]["refill"])

    def test_refill_without_any_translation_is_skipped_with_a_reason(self):
        self.build_installed({"Bound Axe": "召喚斧", "Own Sword": "自有劍"})
        scan = self.install_winner("Bound Axe")
        rebuilt = self.rebuild({"Own Sword": "自有劍"}, scan)
        rows = [r for r in rebuilt["skipped"]["refill"] if r["text"] == "Bound Axe"]
        self.assertEqual(1, len(rows))
        self.assertIn("no dictionary, harvested, positional or receipt translation", rows[0]["reason"])
        self.assertEqual(1, rebuilt["skipped"]["by_reason"][rows[0]["reason"]])
        self.assertNotIn(self.WINNER, {s for s, _t in self.texts(rebuilt)})

    def test_unemitted_refill_record_gets_the_record_refusal_reason(self):
        self.build_installed({"Bound Axe": "召喚斧", "Own Sword": "自有劍"})
        scan = self.install_winner("Bound Axe")
        original = tr._fill_one

        def refuse(plugin, items, *args, **kwargs):
            result = original(plugin, items, *args, **kwargs)
            if plugin["name"] == self.WINNER:
                result["skipped"].append({"plugin": plugin["name"], "record": "WEAP",
                                          "reason": "synthetic refusal"})
                result.update(data=b"", records=0, strings=0, keys=set(), filled=set(),
                              validated_targets={})
            return result
        tr._fill_one = refuse
        try:
            rebuilt = self.rebuild({"Bound Axe": "召喚斧"}, scan)
        finally:
            tr._fill_one = original
        rows = [r for r in rebuilt["skipped"]["refill"] if r["text"] == "Bound Axe"]
        self.assertEqual(["synthetic refusal"], [r["reason"] for r in rows])

    # -- source receipt ------------------------------------------------------------------

    def test_receipt_records_the_english_of_a_positional_translation(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        data = json.loads((self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
                          .read_text(encoding="utf-8"))
        rows = data["fills"][self.fill_name]["entries"]
        self.assertEqual([["Bawbs.esp", "m.esm", 0x800, "FULL", 0, "Bound Axe", "召喚斧"]], rows)

    def test_same_field_and_same_english_is_reused_from_the_receipt(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertIn((self.LOSER, "召喚斧"), self.texts(rebuilt))
        self.assertEqual(1, rebuilt["skipped"]["receipt_reuse"]["used"])
        self.assertEqual({"Bawbs.esp": 1}, rebuilt["skipped"]["receipt_reuse"]["by_plugin"])

    def test_fill_built_without_a_receipt_gives_no_authority(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key(), receipt=False)
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, "召喚斧"), self.texts(rebuilt))
        self.assertEqual(0, rebuilt["skipped"]["receipt_reuse"]["used"])

    def test_source_update_in_place_does_not_reuse_the_old_translation(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        self.mod("Bawbs", {self.LOSER: self.loser(axe="Bound Axe of Doom")})
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, "召喚斧"), self.texts(rebuilt))
        reuse = rebuilt["skipped"]["receipt_reuse"]
        self.assertEqual(0, reuse["used"])
        self.assertEqual(1, reuse["rejected"]["source English changed"])
        self.assertTrue([r for r in rebuilt["skipped"]["refill"]
                         if r["text"] == "Bound Axe of Doom"])

    def test_renumbered_record_does_not_reuse_the_old_translation(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        self.mod("Bawbs", {self.LOSER: self.loser(axe_id=0x00000802)})
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, "召喚斧"), self.texts(rebuilt))
        self.assertEqual(0, rebuilt["skipped"]["receipt_reuse"]["used"])

    def test_winner_of_another_plugin_with_the_same_english_is_not_paired_by_text(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        scan = self.install_winner("Bound Axe")
        rebuilt = self.rebuild({"Own Sword": "自有劍"}, scan)
        self.assertNotIn(self.WINNER, {s for s, _t in self.texts(rebuilt)})
        self.assertEqual(0, rebuilt["skipped"]["receipt_reuse"]["used"])

    def test_tampered_receipt_is_rejected(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        path = self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["fills"][self.fill_name]["sha256"] = "0" * 64
        path.write_text(json.dumps(data), encoding="utf-8")
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertEqual(0, rebuilt["skipped"]["receipt_reuse"]["used"])
        self.assertTrue(rebuilt["skipped"]["receipt_reuse"]["rejected"])

    def test_deleted_dictionary_entry_does_not_come_back_from_an_old_fill(self):
        self.build_installed({"Bound Axe": "召喚斧", "Own Sword": "自有劍"})
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, "召喚斧"), self.texts(rebuilt))
        self.assertIn((self.LOSER, "自有劍"), self.texts(rebuilt))

    def test_corrected_dictionary_entry_wins_over_the_old_fill(self):
        self.build_installed({"Bound Axe": "召喚斧", "Own Sword": "自有劍"})
        rebuilt = self.rebuild({"Bound Axe": "魔法斧", "Own Sword": "自有劍"})
        self.assertIn((self.LOSER, "魔法斧"), self.texts(rebuilt))
        self.assertNotIn((self.LOSER, "召喚斧"), self.texts(rebuilt))

    # -- value checks --------------------------------------------------------------------

    def test_reuse_problem_rejects_kana_numbers_tokens_and_whitespace(self):
        self.assertIsNone(tr.reuse_problem("Bound Axe 5", "召喚斧 5"))
        self.assertIn("kana", tr.reuse_problem("Bound Axe", "召喚の斧"))
        self.assertIn("kana", tr.reuse_problem("我らが忘れ去られし兄弟", "我們忘卻的兄弟"))
        self.assertIsNotNone(tr.reuse_problem("Bound Axe 5", "召喚斧 6"))
        self.assertIsNotNone(tr.reuse_problem("Hit <Alias=A>", "擊中"))
        self.assertIsNotNone(tr.reuse_problem("Bound Axe ", "召喚斧"))
        self.assertIsNotNone(tr.reuse_problem("Bound Axe", "Bound Axe"))

    def test_kana_never_enters_the_dictionary_or_the_s2twp_fallback(self):
        usable, rejected = tr.usable_dictionary(
            {"Bound Axe": "召喚の斧", "忘卻と夢見": "忘卻與夢見", "Sword": "劍"})
        self.assertEqual({"Sword": "劍"}, usable)
        self.assertEqual(2, len(rejected))
        self.mod("Jp", {"Jp.esp": self.plugin(
            self.weap(0x01000800, FULL="我らが忘れ去られし兄弟"))})
        self.profile(["Jp"], ["Jp.esp"])
        rebuilt = self.rebuild({})
        self.assertEqual(0, rebuilt["records"])

    def test_wrong_match_in_the_receipt_is_not_used(self):
        # A receipt row whose Chinese belongs to another record (a perk description on a cell
        # name) is stopped by the number check.
        wrong = "未裝備護甲時，防禦法術效果變為2.5倍。"
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key(cht=wrong))
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, wrong), self.texts(rebuilt))

    # -- glue with the owner term layer (T6c) and the T6a import check ---------------------

    def test_positional_hit_goes_through_the_owner_term_layer(self):
        self.build_installed({"Own Sword": "自有劍"},
                             self.axe_key(text="Banish Daedra", cht="驅逐魔族"),
                             loser=self.loser(axe="Banish Daedra"))
        self.assertIn((self.LOSER, "驅逐魔神"), self.texts(self.rebuild({"Own Sword": "自有劍"})))

    def test_receipt_hit_goes_through_the_owner_term_layer(self):
        # An old fill (built before the owner layer) holds the 魔族 form and its receipt says so.
        original, original_check = tr.owner_terms.apply, tr._t6a_problem
        tr.owner_terms.apply = lambda english, cht, rules=None: cht
        tr._t6a_problem = lambda *args: None
        try:
            self.build_installed({"Own Sword": "自有劍"},
                                 self.axe_key(text="Banish Daedra", cht="驅逐魔族"),
                                 loser=self.loser(axe="Banish Daedra"))
        finally:
            tr.owner_terms.apply, tr._t6a_problem = original, original_check
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertEqual(1, rebuilt["skipped"]["receipt_reuse"]["used"])
        self.assertIn((self.LOSER, "驅逐魔神"), self.texts(rebuilt))
        self.assertNotIn((self.LOSER, "驅逐魔族"), self.texts(rebuilt))

    def test_positional_hit_is_checked_by_the_t6a_validator(self):
        # glossary/owner/mainland rules of modops_closure.Rules apply to reused text too
        self.build_installed({"Own Sword": "自有劍"},
                             self.axe_key(text="Bound Axe", cht="召喚の斧"))
        rebuilt = self.rebuild({"Own Sword": "自有劍"})
        self.assertNotIn((self.LOSER, "召喚の斧"), self.texts(rebuilt))
        self.assertEqual("kana (Japanese) text", tr._t6a_problem(
            self.ctx, {"text": "Bound Axe", "class": "EN"}, "召喚の斧"))
        self.assertIn("owner term", tr._t6a_problem(
            self.ctx, {"text": "Banish Daedra", "class": "EN"}, "驅逐魔族"))


if __name__ == "__main__":
    unittest.main()
