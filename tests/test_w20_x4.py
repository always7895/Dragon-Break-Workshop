"""W20 X4: rejected translations, official menu text, script menus, conversions, model refill."""
import json, random, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops  # noqa: F401
import modops_model_translate as mt, modops_translate as tr, test_t32_pex_notifications as _pex, test_smoke_translate as _t
from _helpers import bsa_file
ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = {  # texts the game ships: none may be rejected
    "Safe": "保險箱", "The hall is down the stairs to the right.": "大廳在樓梯下方的右邊。", "I should speak with Delvin Mallory in the Ragged Flagon.": "我該到漏壺去找戴爾文．馬洛里談談。",
    "Well met. What brings you to Dawnstar?": "幸會。什麼風把你吹來晨星城？", "Divines bless your kind heart.": "聖靈保佑善良的你。", "Welcome to the College of Winterhold.": "歡迎來到冬堡學院。",
    "Kill the bandit leader located at <Alias=Dungeon>": "殺死<Alias=Dungeon>的強盜首領", "Collect 10 Fire Salts": "收集10份火鹽", "Summons a Flame Atronach for <dur> seconds wherever the caster is pointing.": "在施法者指定的位置召喚一個火焰元素，持續<dur>秒。",
    "Fortify Restoration spells are cast for 25% less magicka.": "強化恢復系法術的法力消耗降低25%。", "I'd go to Windhelm, but the road is long.": "我想前往風舵城，不過路途遙遠。", "Take 5,000 gold to the Jarl.": "把5000枚金幣交給領主。", "Wait two hours.": "等待2小時。", "Three of us left.": "只剩我們3個。"}
REJECTED = {"May I help you?": "五月安好，需要我幫忙嗎？", "Very well.": "好吧，井口邊請。", "Give me a hint.": "放置給我一點提示。", "You like?": "你讚喜歡嗎？", "Be safe out there.": "在外面要像保險箱一樣安全。", "What is it?": "我需要一點錢。",
    "(Coughing)": "以西帝斯之名，你會付出代價的！", "Hm?": "沒有什麼比燒紅的刀刃更美麗的了，不是嗎？", "I understand.": "噢，謝謝！聖靈保佑善良的你，年輕人。", "I don't know why they always want to leave this place.": "公民。",
    "One-handed weapons swing 20% faster with an empty off-hand.": "單手武器造成50%的額外傷害。", "Summoned creatures have 200 extra Health.": "召喚生物額外獲得100點生命。", "Maces deal Stamina damage.": "釘錘造成25%的額外傷害。", "Am I drunk?": "上午我醉酒了嗎？"}

class RejectedPairTests(unittest.TestCase):
    def test_real_pairs(self):
        self.assertEqual({}, {en: why for en, cht in OFFICIAL.items() if (why := tr.suspect_pair(en, cht))})
        self.assertEqual([], [en for en, cht in REJECTED.items() if not tr.suspect_pair(en, cht)])
        for en, cht in REJECTED.items(): self.assertTrue(mt._is_validation_rejection(mt.check_answer({"en": en, "terms": []}, cht)), en)
    def test_generated_numbers_and_lengths(self):
        rnd = random.Random(20)
        for _ in range(300):
            a, b = rnd.sample(range(11, 90000), 2)
            en = f"Restores {a:,} points of Health."
            self.assertIsNone(tr.suspect_pair(en, f"恢復{a}點生命。"))
            self.assertIn("numbers", tr.suspect_pair(en, f"恢復{b}點生命。"))
            words, han = rnd.randint(6, 60), rnd.randint(1, 60)
            why = tr.suspect_pair(" ".join(["stone"] * words), "石" * han)
            self.assertEqual(han < 0.4 * words or han > max(7, 4 * words + 4, 5 * words), bool(why), (words, han))
        for n, zh in enumerate("一二三四五六七八九十", 1): self.assertIsNone(tr.suspect_pair(f"Chapter {n}: the road", f"第{zh}章：道路"))
    def test_one_text_on_fifty_sources_is_a_failed_batch(self):
        for count, bad in ((50, True), (49, False)):
            self.assertEqual({"就是那個！幹得好。"} if bad else set(), tr.batch_texts([*["就是那個！幹得好。"] * count, *["啊！"] * 90]))
    def test_conversions_and_names(self):
        rules = json.loads(tr.TAIWAN_UNIFY_PATH.read_text(encoding="utf-8"))
        for old, new in rules["common_pairs"].items():
            for text in (old, f"他說{old}。"): self.assertEqual(text.replace(old, new), tr.taiwan_unify(text), old)
        for text in ("船隻有三艘", "那隻會飛的龍", "控制作用", "關係列在書上", "無法莫名其妙", "一隻有翼的怪物"): self.assertEqual(text, tr.taiwan_unify(text))
        self.assertEqual(("只有歷史的灰鬍子", "參數映射擴展"), (tr.taiwan_unify("隻有曆史的灰胡子"), tr.taiwan_unify("引數對映擴充套件")))
        self.assertNotIn("姓名", [v for d in rules["ui_key_overrides"].values() for v in d.values()])
    def test_dictionary_holds_no_address_and_still_translates_the_credits(self):
        entries = tr.load_dictionary(ROOT / "config/cht-dictionary.json")
        self.assertEqual([], [k for k, v in entries.items() if tr._EMAIL.search(k + " " + v)])
        source = next(k for k in entries if "{mail}" in k).replace("{mail}", "someone@example.org")
        target = tr._translation_for(source, tr.usable_dictionary({k: v for k, v in entries.items() if "{mail}" in k})[0], "plugin")
        self.assertTrue("someone@example.org" in target and "{mail}" not in target and tr.classify(target) == "CHT")
    def test_menu_pages_of_scripts_are_text_and_state_names_are_not(self):
        rnd, calls = random.Random(4), ("AddToggleOption", "AddSliderOption", "AddHeaderOption", "AddTextOption", "SetInfoText", "ShowMessage")
        for i in range(30):
            call, state, label, other = rnd.choice(calls), f"STATE {i} name", f"Label number {i}", f"Compared text {i}"
            names = ["s", "self", "::temp0", "OnPageReset", call, "AddToggleOptionST", state, label, other, "::temp1"]
            code = [(23, [(1, 4), (1, 1), (1, 2), (3, 1), (2, 7)]), (23, [(1, 5), (1, 1), (1, 2), (3, 2), (2, 6), (2, 7)]), (15, [(1, 9), (2, 8), (2, 8)])]
            self.assertEqual({label}, set(tr.pex_literals("Menu", _pex.make_pex([n.encode() for n in names], functions=[(3, code)]))))

class RefillTests(FakeMO2, unittest.TestCase):
    PLUGIN, HAND = "Same.esp", ROOT / "config/cht-dictionary.json"
    def setUp(self):
        super().setUp()
        load = tr.load_dictionary
        self.enterContext(mock.patch.object(tr, "load_dictionary", lambda path: {} if Path(path) == self.HAND else load(path)))
    def install(self, name, texts):
        rec = [_t.record("WEAP", 0x800 + i, [_t.sub("EDID", _t.z(f"Id{i}")), _t.sub("FULL", _t.z(text))]) for i, text in enumerate(texts)]
        path = self.mo2 / "mods" / name / self.PLUGIN
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_t.plugin_bytes([_t.group("WEAP", b"".join(rec))]))
    def profile(self, *mods):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("".join(f"+{m}\n" for m in mods), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(f"*{self.PLUGIN}\n", encoding="utf-8")
    def shown(self, summary):
        final = {p["name"]: p for p in summary["scan_after"].parsed}
        texts = {}
        for name in sorted(final, key=lambda n: n != self.PLUGIN): texts.update({t[1]: tr.decode_text(t[5]) for t in final[name]["record"]["texts"]})
        return [texts[k] for k in sorted(texts)]
    def fill(self, learned):
        path = self.ctx.profile_dir / mt.LEARNED_FILE
        if learned is not None: path.write_text(json.dumps({"entries": learned}, ensure_ascii=False), encoding="utf-8")
        return tr.cht_pipeline(self.ctx, self.ctx.profile_dir / "modops-translate", path)
    def test_a_rejected_text_stays_until_the_model_run_replaces_it(self):
        english = ["May I help you?", "What is it?", "Blade of the frozen road", "A quiet lantern"]
        self.install("Base", english)
        self.install("Overlay", [english[0], "我需要一點錢。", "沒有什麼比燒紅的刀刃更美麗的了，不是嗎？而且我知道他們去了哪裡。", english[3]])
        self.profile("Overlay", "Base")
        (self.mo2 / "mods/Base/Same_DESC.ini").write_text("0x800~Same.esp|A road that nobody walks\n", encoding="utf-8")
        report = self.ctx.profile_dir / "modops-translate/cht-todo.json"
        self.fill({})
        self.assertIn("A road that nobody walks", [r["text"] for r in json.loads(report.read_text(encoding="utf-8"))["rejected"]])
        (self.mo2 / "mods/Base/Same_DESC.ini").unlink()
        first = self.fill({english[0]: REJECTED[english[0]], english[2]: "冰封之路的刀刃", english[3]: "寂靜的提燈"})
        self.assertEqual([REJECTED[english[0]], "我需要一點錢。", "冰封之路的刀刃", "寂靜的提燈"], self.shown(first))  # the overlay line with a good entry heals at once
        todo = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(({english[0], english[1]}, 2, 0), ({r["text"] for r in todo["rejected"]}, first["todo"]["rejected"], first["todo"]["unique"]))
        answers, asked, refills = {english[0]: "需要我幫忙嗎？", english[1]: "什麼事？"}, [], []
        def runner(_job, prompt, **_kw):
            asked.extend(i["text"] for i in json.loads(prompt)["items"])
            return {"ok": True, "answer": {k: answers[k] for k in asked[-2:]}}
        listing = {"jobs": {"translate": [{"backend": "agy", "model": "m"}]}}
        def run(**kw): return mt.go_model_translation(self.ctx, refill=lambda: refills.append(1), listing=listing, official_loader=lambda *_: {"entries": {}, "ambiguous": {}}, report=lambda _m: None, **kw)
        with mock.patch.object(mt.models, "_backend_status", return_value=("UNAVAILABLE", "quota")): off = run(runner=runner)
        with mock.patch.object(mt.models, "_backend_status", return_value=("AVAILABLE", "")):
            quota = run(runner=lambda *_a, **_k: {"ok": False, "status": "QUOTA_EXHAUSTED"})
            self.assertEqual(("OFF", "PAUSED", [], [], REJECTED[english[0]]), (off["status"], quota["status"], asked, refills, tr.load_dictionary(self.ctx.profile_dir / mt.LEARNED_FILE)[english[0]]))
            self.assertEqual((2, [1]), (run(runner=runner)["accepted_strings"], refills))
        self.assertEqual(sorted(answers), sorted(asked))
        second = self.fill(None)
        self.assertEqual((["需要我幫忙嗎？", "什麼事？", "冰封之路的刀刃", "寂靜的提燈"], 0), (self.shown(second), second["todo"]["rejected"]))
        self.assertEqual("NOTHING_LEFT", run(runner=runner)["reason"])
    def test_the_shipped_menu_file_wins_unless_an_override_says_better(self):
        keys = [f"$Key{i}" for i in range(40)] + ["$Name"]
        text = lambda fn: b"\xff\xfe" + "".join(f"{k}\t{fn(k)}\r\n" for k in keys).encode("utf-16-le")
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({"interface/translate_english.txt": text(str), "interface/translate_chinese.txt": text(lambda k: "姓名" if k == "$Name" else "AXE" if k == "$Key7" else f"官方文字{k[4:]}")}))
        got = tr.fill_translation_txt(text(lambda k: f"舊譯{k[4:]}"), {}, allow_empty=True, name="interface/translate_english.txt", official=tr._official_ui("interface/translate_english.txt", self.game))[1]
        self.assertEqual({k.casefold(): "名稱" if k == "$Name" else f"官方文字{k[4:]}" for k in keys if k != "$Key7"}, got)
        self.assertEqual({}, tr._official_ui("interface/translations/skyui_se_english.txt", self.game))
    def test_an_unchanged_name_overlay_is_not_rewritten(self):
        source = self.mo2 / "mods/A/SKSE/Plugins/SkyPatcher/armor/a.ini"
        source.parent.mkdir(parents=True)
        source.write_text("filterByArmors=A.esp|800:fullName=~Iron Hat~:weight=2\n", encoding="utf-8")
        run = lambda: tr.strip_skypatcher_english_names(self.mo2 / "mods", ["A"], self.mo2 / "mods/Out")
        rows = run()
        out = next((self.mo2 / "mods/Out").rglob("a.ini"))
        with mock.patch.object(tr, "atomic_replace_bytes", side_effect=AssertionError("rewritten")): self.assertEqual((1, rows, "filterByArmors=A.esp|800:weight=2\n"), (len(rows), run(), out.read_text(encoding="utf-8")))
if __name__ == "__main__": unittest.main()
