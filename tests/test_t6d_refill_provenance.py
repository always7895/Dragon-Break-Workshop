import json
import unittest
from pathlib import Path
import fixture  # noqa: F401
import modops_translate as tr
import test_smoke_translate as _smoke
class RefillProvenanceSmoke(_smoke.FakeMO2, unittest.TestCase):
    """Refill inputs, source receipts and the rules that keep bad text from being reused."""
    mod, plugin, fill = _smoke.GapSmoke.mod, _smoke.GapSmoke.plugin, _smoke.GapSmoke.fill
    weap = staticmethod(_smoke.GapSmoke.weap)
    LOSER, WINNER = "Bawbs.esp", "Adamant.esp"
    def profile(self, mods_high_first, plugins):
        self.mod("M", {"M.esm": _smoke.plugin_bytes([])})
        _smoke.GapSmoke.profile(self, [*mods_high_first, "M"], ["M.esm", *plugins])
    def loser(self, axe_id=0x800, axe="Bound Axe"):
        return self.plugin(self.weap(axe_id, FULL=axe), self.weap(0x01000801, FULL="Own Sword"), masters=["M.esm"])
    def build_installed(self, dictionary, positional=None, loser=None, receipt=True):
        self.mod("Bawbs", {self.LOSER: loser or self.loser()})
        self.profile(["Bawbs"], [self.LOSER])
        orig = tr.harvest_positional
        tr.harvest_positional = lambda sc: dict(positional or {})
        try:
            first = self.fill(dictionary, tr.scan_profile(self.ctx))
        finally:
            tr.harvest_positional = orig
        fill = Path(first["files"][0]["path"])
        files = {fill.name: fill.read_bytes()}
        sc = fill.parent / tr.SOURCE_RECEIPT_NAME
        if receipt and sc.is_file():
            files[tr.SOURCE_RECEIPT_NAME] = sc.read_bytes()
        self.mod(tr.FILL_MOD, files)
        self.profile([tr.FILL_MOD, "Bawbs"], [self.LOSER, fill.name])
        self.fill_name = fill.name
        return first
    @staticmethod
    def axe_key(text="Bound Axe", cht="召喚斧"):
        return {("bawbs.esp", "WEAP", "m.esm", 0x800, "FULL", 0): (text, cht)}
    def texts(self, result):
        return {(i["source"], tr.decode_text(v)) for i in result["files"] for *_r, v in tr.read_plugin_text(Path(i["path"]))["texts"]}
    def rebuild(self, dictionary, scan=None):
        orig = tr.harvest_positional
        tr.harvest_positional = lambda sc: {}
        try:
            return self.fill(dictionary, scan or tr.scan_profile(self.ctx))
        finally:
            tr.harvest_positional = orig
    def install_winner(self, text):
        self.mod("Adamant", {self.WINNER: self.plugin(self.weap(0x800, FULL=text), masters=["M.esm"])})
        self.profile([tr.FILL_MOD, "Adamant", "Bawbs"], [self.LOSER, self.WINNER, self.fill_name])
        return tr.scan_profile(self.ctx)
    def test_refill_winner_missing_translation_and_record_refusal(self):
        both = {"Bound Axe": "召喚斧", "Own Sword": "自有劍"}
        self.build_installed(both)
        scan = self.install_winner("Bound Axe")
        self.assertIsNone(scan.fill_source_positions.get(("M.esm", 0x800)))
        self.assertIn(("Adamant.esp", "Bound Axe"), {(g["plugin"], g["text"]) for g in scan.refill_gaps})
        rebuilt = self.rebuild(both, scan)
        self.assertTrue(((self.WINNER, "召喚斧")) in (self.texts(rebuilt)) and ([]) == (rebuilt["skipped"]["refill"]))
        reb_miss = self.rebuild({"Own Sword": "自有劍"}, scan)
        rows = [r for r in reb_miss["skipped"]["refill"] if r["text"] == "Bound Axe"]
        self.assertTrue(((1, 1)) == ((len(rows), reb_miss["skipped"]["by_reason"][rows[0]["reason"]])) and ("no dictionary, harvested, positional or receipt translation" in rows[0]["reason"] and self.WINNER not in {s for s, _ in self.texts(reb_miss)}))
        orig = tr._fill_one
        def refuse(plugin, items, *a, **k):
            res = orig(plugin, items, *a, **k)
            if plugin["name"] == self.WINNER:
                res["skipped"].append({"plugin": plugin["name"], "record": "WEAP", "reason": "synthetic refusal"})
                res.update(data=b"", records=0, strings=0, keys=set(), filled=set(), validated_targets={})
            return res
        tr._fill_one = refuse
        try:
            reb_ref = self.rebuild({"Bound Axe": "召喚斧"}, scan)
        finally:
            tr._fill_one = orig
        self.assertEqual(["synthetic refusal"], [r["reason"] for r in reb_ref["skipped"]["refill"] if r["text"] == "Bound Axe"])
    def test_receipt_reuse_and_invalidation_cases(self):
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        data = json.loads((self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).read_text(encoding="utf-8"))
        self.assertEqual([["Bawbs.esp", "m.esm", 0x800, "FULL", 0, "Bound Axe", "召喚斧"]], data["fills"][self.fill_name]["entries"])
        reb = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue(((self.LOSER, "召喚斧")) in (self.texts(reb)) and ((1, {"Bawbs.esp": 1})) == ((reb["skipped"]["receipt_reuse"]["used"], reb["skipped"]["receipt_reuse"]["by_plugin"])))
        self.mod("Bawbs", {self.LOSER: self.loser(axe="Bound Axe of Doom")})
        reb_upd = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue((self.LOSER, "召喚斧") not in self.texts(reb_upd) and reb_upd["skipped"]["receipt_reuse"]["used"] == 0 and reb_upd["skipped"]["receipt_reuse"]["rejected"]["source English changed"] == 1 and any(r["text"] == "Bound Axe of Doom" for r in reb_upd["skipped"]["refill"]))
        self.setUp()
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        self.mod("Bawbs", {self.LOSER: self.loser(axe_id=0x802)})
        reb_ren = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue((self.LOSER, "召喚斧") not in self.texts(reb_ren) and reb_ren["skipped"]["receipt_reuse"]["used"] == 0)
        self.setUp()
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        reb_win = self.rebuild({"Own Sword": "自有劍"}, self.install_winner("Bound Axe"))
        self.assertTrue(self.WINNER not in {s for s, _ in self.texts(reb_win)} and reb_win["skipped"]["receipt_reuse"]["used"] == 0)
        self.setUp()
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key(), receipt=False)
        reb_no = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue((self.LOSER, "召喚斧") not in self.texts(reb_no) and reb_no["skipped"]["receipt_reuse"]["used"] == 0)
        self.setUp()
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key())
        rp = self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME
        d = json.loads(rp.read_text(encoding="utf-8"))
        d["fills"][self.fill_name]["sha256"] = "0" * 64
        rp.write_text(json.dumps(d), encoding="utf-8")
        reb_tamp = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue(reb_tamp["skipped"]["receipt_reuse"]["used"] == 0 and reb_tamp["skipped"]["receipt_reuse"]["rejected"])
    def test_dictionary_precedence_kana_and_owner_term_layer(self):
        self.build_installed({"Bound Axe": "召喚斧", "Own Sword": "自有劍"})
        reb_del = self.rebuild({"Own Sword": "自有劍"})
        self.assertTrue((self.LOSER, "召喚斧") not in self.texts(reb_del) and (self.LOSER, "自有劍") in self.texts(reb_del))
        reb_cor = self.rebuild({"Bound Axe": "魔法斧", "Own Sword": "自有劍"})
        self.assertTrue((self.LOSER, "魔法斧") in self.texts(reb_cor) and (self.LOSER, "召喚斧") not in self.texts(reb_cor))
        self.assertIsNone(tr.reuse_problem("Bound Axe 5", "召喚斧 5"))
        for src, tgt in (("Bound Axe", "召喚の斧"), ("我らが忘れ去られし兄弟", "我們忘卻的兄弟")):
            self.assertIn("kana", tr.reuse_problem(src, tgt))
        for src, tgt in (("Bound Axe 5", "召喚斧 6"), ("Hit <Alias=A>", "擊中"), ("Bound Axe ", "召喚斧"), ("Bound Axe", "Bound Axe")):
            self.assertIsNotNone(tr.reuse_problem(src, tgt))
        usable, rej = tr.usable_dictionary({"Bound Axe": "召喚の斧", "忘卻と夢見": "忘卻與夢見", "Sword": "劍"})
        self.assertEqual(({"Sword": "劍"}, 2), (usable, len(rej)))
        self.mod("Jp", {"Jp.esp": self.plugin(self.weap(0x01000800, FULL="我らが忘れ去られし兄弟"))})
        self.profile(["Jp"], ["Jp.esp"])
        self.assertEqual(0, self.rebuild({})["records"])
        self.setUp()
        wrong = "未裝備護甲時，防禦法術效果變為2.5倍。"
        self.build_installed({"Own Sword": "自有劍"}, self.axe_key(cht=wrong))
        self.assertNotIn((self.LOSER, wrong), self.texts(self.rebuild({"Own Sword": "自有劍"})))
        import json as _j, shutil, tempfile
        from unittest import mock as _m
        ot_p = Path(tempfile.mkdtemp(prefix="ot-t6d-")) / "terms.json"
        self.addCleanup(shutil.rmtree, ot_p.parent, True)
        ot_p.write_text(_j.dumps({"schema": tr.owner_terms.SCHEMA, "rules": [{"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"]], "scope": "s", "reason": "r"}]}, ensure_ascii=False), encoding="utf-8")
        tr._T6A.clear()
        self.addCleanup(tr._T6A.clear)
        with _m.patch.object(tr.owner_terms, "DEFAULT_PATH", ot_p):
            tr._T6A.clear()
            self.setUp()
            self.build_installed({"Own Sword": "自有劍"}, self.axe_key(text="Banish Daedra", cht="驅逐魔族"), loser=self.loser(axe="Banish Daedra"))
            self.assertIn((self.LOSER, "驅逐魔神"), self.texts(self.rebuild({"Own Sword": "自有劍"})))
            self.setUp()
            orig_app, orig_chk = tr.owner_terms.apply, tr._t6a_problem
            tr.owner_terms.apply, tr._t6a_problem = (lambda e, c, rules=None: c), (lambda *a: None)
            try:
                self.build_installed({"Own Sword": "自有劍"}, self.axe_key(text="Banish Daedra", cht="驅逐魔族"), loser=self.loser(axe="Banish Daedra"))
            finally:
                tr.owner_terms.apply, tr._t6a_problem = orig_app, orig_chk
            reb_ot = self.rebuild({"Own Sword": "自有劍"})
            self.assertTrue(reb_ot["skipped"]["receipt_reuse"]["used"] == 1 and (self.LOSER, "驅逐魔神") in self.texts(reb_ot) and (self.LOSER, "驅逐魔族") not in self.texts(reb_ot))
            self.setUp()
            self.build_installed({"Own Sword": "自有劍"}, self.axe_key(text="Bound Axe", cht="召喚の斧"))
            self.assertTrue(((self.LOSER, "召喚の斧")) not in (self.texts(self.rebuild({"Own Sword": "自有劍"}))) and ("kana (Japanese) text") == (tr._t6a_problem(self.ctx, {"text": "Bound Axe", "class": "EN"}, "召喚の斧")) and ("owner term") in (tr._t6a_problem(self.ctx, {"text": "Banish Daedra", "class": "EN"}, "驅逐魔族")))
