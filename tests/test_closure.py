"""Terminology rules of one translation (T6a). Synthetic data only."""
import json, tempfile, unittest
from pathlib import Path
import fixture  # noqa: F401
import modops_closure as cl

class ClosureRulesSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="closure-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_import_validators_glossary_official_and_owner_terms(self):
        rules = cl.Rules()
        why = lambda en, cht: rules.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, cht)
        for en, good, bad, needle in (("Hello there, <Alias=Player>.", "你好，<Alias=Player>。", "你好。", "tags, placeholders"), ("You have %d gold.", "你有%d金幣。", "你欠金幣。", "tags, placeholders"),
                                      ("Open $Menu at [Home].", "在[首頁]開啟$Menu。", "在首頁開啟$Menu。", "square brackets differ"), ("I like the software.", "我喜歡這個軟體。", "我喜歡软件。", "mainland"),
                                      ("Take the pen.", "拿走這支筆。", "拿走这支笔。", "simplified"), ("Go to the Alchemy Lab today.", "今天去鍊金設備。", "現在去煉金台。", "glossary term"),
                                      ("Plain English back", "純粹的英文", "Plain English back, still English", "not Traditional")):
            self.assertTrue(why(en, good) is None and needle in (why(en, bad) or "").replace("not Traditional", "simplified not Traditional"), (en, why(en, good), why(en, bad)))
        g1 = self.root / "g1.md"
        g1.write_text("| English | CHT |\n|---|---|\n| Whiterun | 白漫 |\n| Dragonborn | 龍裔 |\n| Imperial | 帝國人 |\n", encoding="utf-8")
        r1 = cl.Rules(glossary_md=g1)
        why1 = lambda en, cht, field="NAM1", **ex: r1.problem({"en": en, "class": "EN", "record": "INFO", "field": field, "plugin": "A.esp", **ex}, cht)
        for en, good, bad, needle, kw in (("Go to Whiterun.", "前往白漫城。", "前往雪漫城。", "glossary term", {}), ("The Dragonborn comes.", "龍裔來了。", "龍之子來了。", "glossary term", {}),
                                          ("Destruction", "毀滅系", "破壞系", "authoritative", {"field": "FULL"}), ("Hello there, Matthew.", "你好，Matthew。", "你好 there, Matthew。", "English words left: there", {}),
                                          ("Ends with a space. ", "結尾有空白。 ", "結尾有空白。", "whitespace", {})):
            self.assertTrue(why1(en, good, **kw) is None and needle in why1(en, bad, **kw))
        self.assertTrue(why1("Welcome to the Imperial City.", "歡迎來到帝都。") is None and why1("Json Manager", "JSON 管理員", field="FULL") is None
                        and all("mainland" in why1(e, b) for e, b in (("Install the plugin.", "安裝插件。"), ("Open the info page.", "打開信息頁。"), ("The quality is high.", "質量很高。")))
                        and "too long" in why1("Iron Helmet", "鐵製頭盔" * 5, field="FULL") and "too long" in why1("Iron Helmet", "鐵製頭盔" * 5, field="DESC", also=["A.esp|a.esp:000800|ARMO.FULL"])
                        and why1("A long description of the helmet that is quite wordy here.", "這是一段說明頭盔的很長的文字，內容相當冗長，超過十六個字。", field="DESC") is None)
        g3 = self.root / "g3.md"
        g3.write_text("| English | CHT |\n|---|---|\n| Tamriel | 泰姆瑞爾大陸 |\n| The Pale | 蒼原 |\n| Health | 生命 |\n", encoding="utf-8")
        r3 = cl.Rules(glossary_md=g3)
        r3.exact["The Pale Blade"] = "灰白之劍"
        why3 = lambda en, cht, fld="NAM1": r3.problem({"en": en, "class": "EN", "record": "INFO", "field": fld, "plugin": "A.esp"}, cht)
        self.assertTrue(all(why3(e, c, f) is None for e, c, f in (("Return to Tamriel.", "返回泰姆瑞爾。", "NAM1"), ("Return to Tamriel.", "返回泰姆瑞爾大陸。", "NAM1"),
            ("The Pale Blade", "灰白之劍", "FULL"), ("Ride to The Pale.", "前往蒼原。", "NAM1"), ("Health and happiness to you.", "祝你健康快樂。", "NAM1"),
            ("Orcish Smithing", "獸人鍛造", "FULL"), ("It is called indigo, you know.", "那叫靛藍色（indigo），你知道的。", "NAM1")))
            and "glossary term" in why3("Return to Tamriel.", "返回泰姆里爾。") and "use 灰白之劍" in why3("The Pale Blade", "蒼原之刃", "FULL") and "authoritative" in why3("Smithing", "鍛造", "FULL"))
        mk_c = lambda nm, ent: (p := self.root / nm, p.write_text(json.dumps({"entries": ent, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8"), p)[2]
        ru_off = cl.Rules(official_cache=mk_c("o1.json", {"Greater Ward": "高級結界術", "Greater Healing": "高級治癒術", "Greater Fear": "高級威懼術", "Some Sentence": "x"}))
        self.assertTrue("高級" not in ru_off.taiwan and "插件" in ru_off.taiwan
                        and ru_off.problem({"en": "Stop casting Greater Ward.", "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, "別再施放高級結界術了。") is None)
        ru_nm = cl.Rules(official_cache=mk_c("on.json", {"Merryfair Farm": "梅瑞菲爾農場", "The Ragged Flagon": "漏壺", "Agent Lorcalin": "洛卡林特使", "Leather Hood": "革製兜帽",
                                                         "Board the Katariah": "登上卡塔瑞亞", "The Pit": "地窖", "Mjoll the Lioness": "雌獅穆月爾", "Ogmund": "歐格蒙",
                                                         "Meet Ogmund today": "今天見歐格蒙", "See Ogmund now": "現在見歐格蒙"}))
        whyn = lambda en, cht, rec="QUST", fld="NNAM": ru_nm.problem({"en": en, "class": "EN", "record": rec, "field": fld, "plugin": "A.esp"}, cht)
        self.assertTrue("official name not preserved: Merryfair Farm" in whyn("Take the hidden treasure near Merryfair Farm, outside Riften.", "從歡樂集市農場附近取走寶物，就在裂谷城外。")
                        and whyn("Take the hidden treasure near Merryfair Farm, outside Riften.", "從梅瑞菲爾農場附近取走寶物，就在裂谷城外。") is None
                        and "The Ragged Flagon" in whyn("Return to Vekel in The Ragged Flagon", "回到破爛酒瓶找維克爾") and whyn("Return to Vekel in The Ragged Flagon", "回到漏壺找維克爾") is None
                        and whyn("Cyrod Leather Hood", "賽瑞迪爾皮兜帽") is None and whyn("Board the Katariah in Solitude's harbor", "登上獨孤城港口的卡塔瑞亞號") is None
                        and "Agent Lorcalin" in whyn("Agent Lorcalin,", "特務洛卡林：") and whyn("The Pit of Strife", "紛爭深坑", "BOOK", "FULL") is None
                        and whyn("[pagebreak]\r\nThe Pit of Strife:\r\n", "[pagebreak]\r\n紛爭之坑：\r\n", "BOOK", "FULL") is None
                        and "The Pit" in whyn("Meet me at The Pit tonight", "今晚在坑洞見面", "BOOK", "FULL") and whyn("Meet me at The Pit tonight", "今晚在地窖見面", "BOOK", "FULL") is None
                        and "Ogmund" in whyn("Find evidence of Ogmund's worship.", "找出奧格蒙德崇拜的證據。") and whyn("Find evidence of Ogmund's worship.", "找出歐格蒙崇拜的證據。") is None)
        g4 = self.root / "g4.md"
        g4.write_text("| English | CHT |\n|---|---|\n| Daedra | 魔族 |\n", encoding="utf-8")
        ot_synth = self.root / "synth-owner-terms.json"
        ot_synth.write_text(json.dumps({"schema": "modops.owner-terms.v1", "rules": [
            {"id": "aedra", "trigger": r"(?<![>A-Za-z])Aedra\b", "flags": "i", "replace": [["創世神", "聖靈"]], "scope": "s", "reason": "r"},
            {"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"], ["外來神", "魔神"]], "scope": "s", "reason": "r"},
        ]}, ensure_ascii=False), encoding="utf-8")
        import modops_owner_terms as _ot
        from unittest import mock as _mock
        with _mock.patch.object(_ot, "DEFAULT_PATH", ot_synth):
            ru_ow = cl.Rules(official_cache=mk_c("o2.json", {"Aedra and Daedra": "創世神與外來神"}), glossary_md=g4)
            whyo = lambda en, cht: ru_ow.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, cht)
            self.assertTrue(whyo("Aedra and Daedra.", "聖靈與魔神。") is None and whyo("The Daedra rule here.", "魔神在此統治。") is None
                            and all("owner term" in whyo(e, b) for e, b in (("Aedra and Daedra.", "創世神與外來神。"), ("The Daedra rule here.", "外來神在此統治。"), ("The Daedra rule here.", "魔族在此統治。"))))
