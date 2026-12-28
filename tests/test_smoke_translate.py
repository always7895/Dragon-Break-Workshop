import hashlib, json, shutil, struct, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, FakeMO2, modops
import modops_finalscan as fs, modops_translate as tr
from modops_conflicts import iter_subrecords
from _helpers import U32, bsa_file, group, plugin_bytes, record, strings_file, sub, z
EN = "Iron Sword"
CHT_TEXT = "鐵劍"
CHS_TEXT = "铁剑"
_tes4_len = lambda data: data[:24 + struct.unpack_from("<I", data, 4)[0]]
def npc_nontext_payloads(path):
    return tr._open_plugin(path, lambda mm, sz: {
        row[3] & 0xFFFFFF: [(t, p) for t, p in iter_subrecords(tr._record_body(mm, row[0], row[4], row[2])) if t not in (b"FULL", b"SHRT")]
        for row, _ in tr._record_paths(mm, sz, tr.read_tes4(mm, sz)["start"]) if row[1] == b"NPC_"})
class GlossaryPolicySmoke(unittest.TestCase):
    def test_case_variants_and_conflicting_translations(self):
        variants = {"AETHERIUM": "神光水晶", "Aetherium": "神光水晶", "STALHRIM": "魔冰", "Stalhrim": "魔冰", "SOUL GEMS": "靈魂石", "Soul Gems": "靈魂石",
                    "ARMOR": "護甲", "Armor": "護甲", "SHOUTS": "龍吼", "Shouts": "龍吼", "WHITE": "白色", "White": "白色", "CREATIONS": "創作內容",
                    "Creations": "創作內容", "MISCELLANEOUS": "雜項", "Miscellaneous": "雜項", "QUICKSAVE": "快速儲存", "Quicksave": "快速儲存",
                    "Call Of The Wild": "野性呼喚", "Call of the Wild": "野性呼喚", "Wall of Flames": "火焰之牆", "Wall Of Flames": "火焰之牆"}
        idx = tr.glossary_index(variants)
        self.assertEqual((11, ["AETHERIUM", "Aetherium"], [["Aetherium", "神光水晶"]], [["AETHERIUM", "神光水晶"]], []),
                         (len(idx), idx.forms["aetherium"], tr.glossary_hits("forged from Aetherium", idx), tr.glossary_hits("FORGED FROM AETHERIUM", idx), tr.glossary_hits("a aetherium shard", idx)))
        for term, disp in [("STALHRIM", "Stalhrim"), ("SOUL GEMS", "Soul Gems"), ("ARMOR", "Armor"), ("SHOUTS", "Shouts"), ("WHITE", "White"),
                           ("CREATIONS", "Creations"), ("MISCELLANEOUS", "Miscellaneous"), ("QUICKSAVE", "Quicksave"),
                           ("Call Of The Wild", "Call of the Wild"), ("Wall of Flames", "Wall Of Flames")]:
            self.assertEqual([[disp, variants[disp]]], tr.glossary_hits(f"Inspect {disp} now.", idx))
            self.assertTrue(tr.glossary_term_occurs(f"Inspect {disp} now.", term, idx.forms[" ".join(w.casefold() for w in tr._WORD.findall(term))]))
        self.assertEqual((1, [], []), (len(tr.glossary_hits("Aetherium with AETHERIUM", idx)), tr.glossary_hits("Call <tag> of the Wild", idx), tr.glossary_hits("Call [tag] of the Wild", idx)))
        bad = tr.glossary_index({"AETHERIUM": "神光水晶", "Aetherium": "另一個中文譯名", "East Empire Company": "東帝國公司"})
        self.assertTrue("aetherium" not in bad and "aetherium" not in bad.forms and tr.glossary_hits("Meet East Empire Company representatives.", bad) == [["East Empire Company", "東帝國公司"]])
    def test_s1_v1_v2_support_and_core_fallbacks(self):
        off = {"Black": "黑色", "Imperial": "帝國人", "Optional": "其它可選材料", "Khajiit": "虎人", "Tamriel": "泰姆瑞爾大陸", "Skyrim": "天際省", "Magicka": "法力", "Kynesgrove": "凱娜之林"}
        rev = {"Reviewed Hand": "人工定稿", "Reviewed Override": "審核定稿"}
        idx = tr.glossary_index({**off, **rev})
        corpus = dict(off)
        for i, s in enumerate("abcde"):
            corpus.update({f"The Black banner {s} is visible.": "黑色旗幟可見。" if i == 0 else "旗幟已出現。", f"Imperial guards near the city {s}.": "城外有警衛。",
                           f"Optional chapter {s} is available.": "可自行選擇章節。", f"Khajiit traders visit market {s}.": "虎人商人來訪。",
                           f"Tamriel stories from chapter {s}.": "泰姆瑞爾的故事。", f"Skyrim history in chapter {s}.": "天際省的歷史。",
                           f"Magicka research in chapter {s}.": "法力研究成果。" if i < 4 else "研究成果。", f"Kynesgrove notes from chapter {s}.": "凱娜之林記錄。" if i < 4 else "記錄。"})
        counts = {"black": [158, 399], "imperial": [33, 839], "optional": [0, 69], "khajiit": [3, 150], "tamriel": [0, 449], "skyrim": [1, 1242]}
        sup, ev = tr.glossary_supported_keys(idx, corpus, authoritative_keys=rev, official_keys=off, case_counts=counts)
        self.assertTrue(not ({"black", "imperial", "optional"} & sup) and {"khajiit", "tamriel", "skyrim", "magicka", "kynesgrove", "reviewed hand", "reviewed override"} <= sup)
        self.assertEqual(("泰姆瑞爾", "combined-core", 5, 1, 5, 4), (ev["enforced_values"]["tamriel"], ev["basis"]["tamriel"], ev["total"]["black"], ev["agree"]["black"], ev["total"]["magicka"], ev["agree"]["magicka"]))
        filt = tr.glossary_filter_supported(idx, sup, ev["enforced_values"])
        self.assertEqual(([], [["Khajiit", "虎人"], ["Skyrim", "天際省"], ["Tamriel", "泰姆瑞爾"]]),
                         (tr.glossary_hits("A Black banner hangs beside Imperial guards.", filt), tr.glossary_hits("Khajiit traders visit Skyrim and Tamriel.", filt)))
        off2 = {"Khajiit": "虎人", "Argonian": "亞龍人", "Tamriel": "泰姆瑞爾大陸"}
        for c in "abcde":
            off2.update({f"Khajiit official report section {c}.": "虎人發出公告。", f"Argonian official report section {c}.": "亞龍人發出公告。", f"Tamriel official history section {c}.": "泰姆瑞爾的歷史。"})
        all_p = {**off2, **{f"Khajiit harvested rumor {i}.": "旅人在路上。" for i in range(12)}, **{f"Argonian harvested rumor {i}.": "旅人在路上。" for i in range(12)}, **{f"Tamriel harvested rumor {i}.": "大陸的故事。" for i in range(12)}}
        idx2 = tr.glossary_index({"Khajiit": "虎人", "Argonian": "亞龍人", "Tamriel": "泰姆瑞爾大陸"})
        sup2, ev2 = tr.glossary_supported_keys(idx2, all_p, official_keys=off2)
        self.assertEqual(({"khajiit", "argonian", "tamriel"}, "official-full", "official-full", "official-core", "泰姆瑞爾", 5, 0),
                         (sup2, ev2["basis"]["khajiit"], ev2["basis"]["argonian"], ev2["basis"]["tamriel"], ev2["enforced_values"]["tamriel"], ev2["official_total"]["tamriel"], ev2["official_agree"].get("tamriel", 0)))
        self.assertEqual([["Tamriel", "泰姆瑞爾"]], tr.glossary_hits("History of Tamriel.", tr.glossary_filter_supported(idx2, sup2, ev2["enforced_values"])))
        rev3 = {"Alchemy": "鍊金術", "Imperial": "帝國人", "Shock": "電擊", "Smithing": "鐵匠", "Conjuration": "召喚系", "Altrius": "艾爾崔斯"}
        c3 = {**rev3, "Alchemy-Tome is written in ink.": "鍊金書。", "Read [Alchemy] the report.": "鍊金報告。"}
        for c in "abcde":
            c3.update({f"Alchemy codex volume {c}.": "鍊金資料。", f"Imperial guard patrol {c}.": "守衛巡邏。", f"Shock staff volume {c}.": "閃電法杖。", f"Smithing handbook {c}.": "鍛造手冊。", f"Conjuration scroll {c}.": "召喚卷軸。"})
        idx3 = tr.glossary_index(rev3)
        sup3, ev3 = tr.glossary_supported_keys(idx3, c3, authoritative_keys=rev3)
        self.assertEqual(({"alchemy", "conjuration", "altrius"}, "鍊金", "召喚", "艾爾崔斯", "reviewed-no-evidence", 5),
                         (sup3, ev3["enforced_values"]["alchemy"], ev3["enforced_values"]["conjuration"], ev3["enforced_values"]["altrius"], ev3["basis"]["altrius"], ev3["total"]["alchemy"]))
        sel3 = tr.glossary_filter_supported(idx3, sup3, ev3["enforced_values"])
        self.assertEqual(([["Alchemy", "鍊金"]], []), (tr.glossary_hits("Alchemy masters gather.", sel3), tr.glossary_hits("Imperial Shock Smithing masters gather.", sel3)))
    def test_s2_s3_l1_l2_l3_cache_consistency_compounds_and_protected(self):
        sp = {"Auri": "悠璃", "Black Marsh": "黑沼死池術", "Auri gives a letter.": "悠璃帶來信件。", "Auri listens to you.": "悠璃聆聽。", "Auri returns tomorrow.": "悠璃明天回來。", "Black Marsh appears on the map.": "地圖顯示黑沼。"}
        idx = tr.glossary_index({"Auri": "悠璃", "Black Marsh": "黑沼死池術"})
        s_sup, base = tr.glossary_supported_keys(idx, sp)
        learned = {**{f"The Black Marsh item {chr(97+i)}.": "黑沼死池術" for i in range(30)}, "Auri": "錯誤名字"}
        self.assertTrue("auri" in s_sup and "black marsh" not in s_sup and (s_sup, base) == tr.glossary_supported_keys(idx, sp) and sum(k.startswith("The Black Marsh") for k in learned) == 30)
        g_c = tr.glossary_index({"Auri": "悠璃", "Khajiit": "虎人"})
        c_c = {"Auri": "悠璃", "Khajiit": "虎人", "Auri reports from city.": "悠璃回報。", "Auri finds treasure.": "悠璃找到寶物。", "Auri travels north.": "悠璃往北。",
               "Khajiit merchants trade.": "虎人商人交易。", "Khajiit guards patrol.": "虎人巡邏。", "Khajiit travelers rest.": "虎人旅人休息。"}
        first, ev = tr.glossary_supported_keys(g_c, c_c, official_keys=("Khajiit",))
        self.assertTrue({"auri", "khajiit"} <= first and len(tr._GLOSSARY_SUPPORT_CACHE) == 1)
        ev["total"]["auri"], ev["enforced_values"]["auri"] = 999, "錯誤譯名"
        with mock.patch.object(tr, "_glossary_visible_segments", side_effect=AssertionError("recomputed")):
            sec, rest = tr.glossary_supported_keys(g_c, dict(c_c), official_keys=("Khajiit",))
        self.assertEqual((first, 3, "悠璃"), (sec, rest["total"]["auri"], rest["enforced_values"]["auri"]))
        _, chg = tr.glossary_supported_keys(g_c, {**c_c, "Auri travels north.": "有人往北。"}, official_keys=("Khajiit",))
        self.assertEqual((3, 2, 1), (chg["total"]["auri"], chg["agree"]["auri"], len(tr._GLOSSARY_SUPPORT_CACHE)))
        k_idx = tr.glossary_index({"Khajiit": "虎人"})
        off = {"Khajiit": "虎人", **{f"Khajiit official notice {i}.": "虎人公告。" for i in range(5)}}
        stat = {**off, **{f"Khajiit harvested note {i}.": "有旅人。" for i in range(12)}}
        val, init = tr.glossary_supported_keys(k_idx, stat, official_keys=off)
        inv, chg2 = tr.glossary_supported_keys(k_idx, stat, official_keys={"Khajiit": "虎人"})
        self.assertTrue("khajiit" in val and init["basis"]["khajiit"] == "official-full" and "khajiit" not in inv)
        self.assertEqual((5, 17, 1), (chg2["agree"]["khajiit"], chg2["total"]["khajiit"], len(tr._GLOSSARY_SUPPORT_CACHE)))
        ents = {"Black Marsh": "黑沼死池術", "NPC": "大家", "Auri": "悠璃", "Scotti": "斯科蒂", "Shield": "盾牌", "Zyra": "紫拉", "Khajiit": "虎人", "Red Mountain": "紅山"}
        l1_idx = tr.glossary_index(ents)
        l1_c = dict(ents)
        for i in range(9):
            l1_c[f"Auri says message {i}."] = "悠璃說了這句話。" if i < 6 else "她說了這句話。"
            l1_c[f"The Shield recipe {i} is found."] = "盾牌配方在這裡。" if i < 5 else "配方在這裡。"
        for i in range(5):
            l1_c.update({f"Scotti visits village {i}.": "斯科蒂抵達村莊。" if i < 4 else "旅人到達村莊。", f"The NPC dialog {i} is available.": "請查看選項。",
                         f"An explorer reached Black Marsh {i}.": "黑沼死池術出現。" if i == 0 else "探險家到達黑沼。"})
        sup_l1, ev_l1 = tr.glossary_supported_keys(l1_idx, l1_c, authoritative_keys=("Khajiit", "Red Mountain"))
        self.assertEqual(({"khajiit", "red mountain", "auri", "scotti", "black marsh"}, "黑沼", "combined-core", 9, 6, 9, 5, 5),
                         (sup_l1, ev_l1["enforced_values"]["black marsh"], ev_l1["basis"]["black marsh"], ev_l1["total"]["auri"], ev_l1["agree"]["auri"], ev_l1["total"]["shield"], ev_l1["agree"]["shield"], ev_l1["total"]["black marsh"]))
        f_l1 = tr.glossary_filter_supported(l1_idx, sup_l1, ev_l1["enforced_values"])
        self.assertTrue(f_l1["black marsh"] == ("Black Marsh", "黑沼") and tr.glossary_hits("Auri met Khajiit merchant.", f_l1) == [["Auri", "悠璃"], ["Khajiit", "虎人"]]
                        and not ({"shield", "npc"} & set(f_l1)) and "zyra" not in tr.glossary_supported_keys(tr.glossary_index({"Zyra": "紫拉"}), {"Zyra": "紫拉"})[0])
        l2 = tr.glossary_index({"Black": "黑色", "Stone": "岩石", "Black-Briar": "黑荊", "Stone-Fire": "石焰", "Red": "紅色", "Red Mountain": "紅山"})
        for s, t in (("the Black-Briar family", "Black"), ("Stone-Fire forge", "Stone"), ("near Black-Briar", "Briar")):
            self.assertFalse(tr.glossary_term_occurs(s, t))
        for s, exp in (("The Black-Briar family appears.", [["Black-Briar", "黑荊"]]), ("A Stone-Fire forge is active.", [["Stone-Fire", "石焰"]]),
                       ("Travel to Red Mountain now.", [["Red Mountain", "紅山"]]), ("The Red banner flies.", [["Red", "紅色"]])):
            self.assertEqual(exp, tr.glossary_hits(s, l2))
        for src in ("[Invisible]", "<Alias=Player>", "$PLAYER", "%s", "[Invisible] <mag> %03d"):
            out = {}
            self.assertTrue(tr.protected_only_source(src) and tr.batch_problems(src, src) is None and tr.merge_batch([{"en": src}], {src: src}, out)["added"] == 1 and out[src] == src)
        for src in ("Invisible", "Please [Invisible]", "Visible <mag>"):
            self.assertTrue(not tr.protected_only_source(src) and tr.batch_problems(src, src) is not None)
    def test_sentence_policy_ambiguity_and_mainland_guards(self):
        idx = tr.glossary_index({"Khajiit": "虎人", "Black": "黑色", "HOUSE": "房屋", "Tail": "尾巴", "In combat": "戰鬥中", "East Empire Company": "東帝國公司"})
        for s, t in (("a khajiit with blue fur", "Khajiit"), ("a little black bird", "Black"), ("The pitter-patter of something in the house", "HOUSE"),
                     ("a wagging tail", "Tail"), ("move faster in combat", "In combat"), ("the east empire company", "East Empire Company"), ("KHAJIIT trader", "Khajiit")):
            self.assertTrue(not tr.glossary_term_occurs(s, t) and t not in [p[0] for p in tr.glossary_hits(s, idx)])
        for s, t in (("Khajiit merchant sells goods.", "Khajiit"), ("A Khajiit merchant sells goods.", "Khajiit"), ("Black Marsh", "Black"),
                     ("The HOUSE stands nearby.", "HOUSE"), ("Tail feather belongs to a raven.", "Tail"), ("In combat, move slowly.", "In combat"), ("Meet East Empire Company traders.", "East Empire Company")):
            self.assertTrue(tr.glossary_term_occurs(s, t) and t in [p[0] for p in tr.glossary_hits(s, idx)])
        tag_idx = tr.glossary_index({"MAG": "魔法", "DUR": "持續", "Khajiit": "虎人", "East Empire Company": "東帝國公司", "S": "字母S", "Health": "生命"})
        self.assertEqual([["Health", "生命"]], tr.glossary_hits("heals <mag> points of Health for <dur> seconds", tag_idx))
        for text, word in (("heals <MAG> quickly", "MAG"), ("some [Khajiit] traders", "Khajiit"), ("Value %s and %1$s today", "S"), ("<Khajiit> is a tag", "Khajiit"),
                           ("East <mag> Empire Company", "East Empire Company"), ("East [missing] Empire Company", "East Empire Company"),
                           ("East %s Empire Company", "East Empire Company"), ("$Khajiit will arrive", "Khajiit"), ("{1} Khajiit %03d", "MAG")):
            self.assertFalse(tr.glossary_term_occurs(text, word))
        self.assertTrue(tr.glossary_term_occurs("The Khajiit dealer said %s", "Khajiit"))
        vals = {"Whiterun": "白漫", "Winterhold": "冬堡", "Fortify Health": "強化生命力", "Official Ambiguous": "第一種譯文", "CREDITS": "製作人員", "credits": "開發名單"}
        off_amb = {"Whiterun": {"白漫": 12, "白漫城": 5}, "Winterhold": {"冬堡": 6, "冬堡學院": 2}, "Fortify Health": {"強化生命力": 7, "增加生命值": 3}, "Official Ambiguous": {"第一種譯文": 2, "第二種譯文": 2}}
        self.assertTrue({"whiterun", "winterhold", "fortify health", "official ambiguous", "credits"} <= tr.glossary_ambiguous_keys(vals, off_amb))
        adj = tr.glossary_ambiguous_keys(vals, off_amb, chosen_keys=("Whiterun", "Winterhold", "Fortify Health", "CREDITS", "credits"))
        k1 = tr.glossary_index(vals, ambiguous_keys=adj)
        self.assertTrue(not ({"whiterun", "winterhold", "fortify health"} & adj) and {"official ambiguous", "credits"} <= adj and not ({"official ambiguous", "credits"} & set(k1)))
        self.assertEqual((("Whiterun", "白漫"), ("Winterhold", "冬堡"), ("Fortify Health", "強化生命力"), {}),
                         (k1["whiterun"], k1["winterhold"], k1["fortify health"], tr.glossary_index({"Whiterun.": "白漫", "Winterhold": "你好啊。", "Font Size": "字體大小"}, ambiguous_keys=(), mainland_terms=("字體",))))
        for en, zh in (("Friend.", "我需要一點錢。"), ("Thrall", "我會記在心上的。"), ("Fortify Armor", "管好你自己的事。"), ("The Skyforge", "你在這幹什麼呢？"),
                       ("Probably not.", "應該吧。"), ("Oh really?", "石像鬼"), ("An alchemist", "狀況如何？"), ("Slen", "！（凍結吐息！）")):
            self.assertEqual((None, {}), (tr.glossary_term_value(en, zh), tr.glossary_index({en: zh})))
        ok = {"East Empire Company": "東帝國公司", "S'ariq": "薩里克", "Thalmor": "梭默", "Falskaar": "佛斯卡"}
        self.assertEqual({x.casefold() for x in ok}, set(tr.glossary_index(ok)))
        r2 = tr.glossary_index({"Thalmor": "梭默", "THALMOR": "另一個詞義", "Falskaar": "佛斯卡", "East Empire Company": "東帝國公司"})
        r2b = tr.glossary_index({"Thalmor": "梭默", "Falskaar": "佛斯卡"}, ambiguous_keys={"Thalmor"})
        self.assertTrue("thalmor" not in r2 and {"falskaar", "east empire company"} <= set(r2) and "thalmor" not in r2b and "falskaar" in r2b)
        self.assertEqual((None, None, "薩里克"), (tr.glossary_term_value("S'ariq", "這是超過十字且沒有句號但不合理的人名譯法", mainland_terms=()),
                                                  tr.glossary_term_value("A Short Name", "這段沒有句號但過度冗長的譯名應當受到上限排除以免產生語義錯配"), tr.glossary_term_value("S'ariq", "薩里克")))
        r3 = tr.glossary_index({"Font Size": "字體大小", "East Empire Company": "東帝國公司"}, mainland_terms=("字體",))
        self.assertTrue("font size" not in r3 and "east empire company" in r3 and tr.glossary_term_value("Font Size", "字體大小", mainland_terms=("字體",)) is None
                        and tr.glossary_term_value("Font Size", "字型大小", mainland_terms=("字體",)) == "字型大小")
class ClassifyBatchAndIdSmoke(unittest.TestCase):
    def test_classify_decode_identifiers_batch_and_save_dictionary(self):
        for text, exp in {"Iron Sword": "EN", "鐵劍": "CHT", "铁剑": "CHS", "Sword 鐵劍": "CHT", "鐵劍 铁": "CHS", "<Alias=Player> %s 100": "OTHER",
                          "$KEY": "OTHER", "": "OTHER", "123 - 4": "OTHER", "Épée": "OTHER", "Hello <Alias=Player>": "EN", "龍裔": "CHT"}.items():
            self.assertEqual(exp, tr.classify(text), text)
        self.assertEqual(("鐵劍", "鐵劍"), (tr.decode_text("鐵劍".encode("utf-8") + b"\0junk"), tr.decode_text("鐵劍".encode("cp950"))))
        for t in ("EGD_Hello", "RitualReanimateBodyArtHolder", "iHP", "hk10", "FURY_Sword_Stack1", "3BBB"):
            self.assertTrue(tr.is_identifier(t) and tr.classify(t) == "ID")
        for t in ("Whiterun", "AXE", "Iron Sword", "e.g.", "Hello <Alias=Player>", "sword", "鐵劍"):
            self.assertFalse(tr.is_identifier(t) or tr.classify(t) == "ID")
        src = "Heals <mag> points of %s in 30 seconds.\nCost: {0} $KEY"
        self.assertIsNone(tr.batch_problems(src, "在 30 秒內治療 <mag> 點 %s。\n花費：{0} $KEY"))
        for bad in ("在 30 秒內治療 <mag> 點 %s。\n花費：{0}", "在 3 秒內治療 <mag> 點 %s。\n花費：{0} $KEY", "在 30 秒內治療 <mag> 點 %s。花費：{0} $KEY", "在 30 秒内治疗 <mag> 点 %s。\n花费：{0} $KEY", src):
            self.assertIsNotNone(tr.batch_problems(src, bad))
        self.assertTrue(tr.batch_problems("Absorb <mag>% of the Magicka", "吸收 <mag>% 的魔力") is None and tr.batch_problems("Deals <25>% more damage", "多造成 <25>% 傷害") is None
                        and tr.batch_problems("Deals %d damage", "造成傷害") is not None and tr._placeholders("x %.1f of y") == ["%.1f"])
        idx = tr.glossary_index({"Frost Resistance": "寒霜抵抗", "Frost": "寒霜", "Resistance": "抵抗", "Whiterun": "白漫", "Iron Sword": "鐵劍", "a" * 90: "x"})
        self.assertEqual(([["Frost Resistance", "寒霜抵抗"], ["Whiterun", "白漫"]], [["Frost", "寒霜"], ["Whiterun", "白漫"]], []),
                         (tr.glossary_hits("Frost Resistance of Whiterun!", idx), tr.glossary_hits("Frost resistance of Whiterun!", idx), tr.glossary_hits("Iron Sword", idx)))
        dct = {"Old": "舊"}
        res = tr.merge_batch([{"en": "Iron Sword"}, {"en": "Heals <mag>"}], {"Iron Sword": "鐵劍", "Heals <mag>": "治療", "Elsewhere": "別處"}, dct)
        self.assertEqual(({"Old": "舊", "Iron Sword": "鐵劍"}, 1, ["tags, placeholders, numbers or line breaks differ", "not in this batch"]),
                         (dct, res["added"], [p["reason"] for p in res["problems"]]))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "d.json"
            p.write_text(json.dumps({"notes": "keep", "entries": {}}), encoding="utf-8")
            tr.save_dictionary(p, {"b": "乙", "a": "甲"})
            raw = p.read_bytes()
            data = json.loads(p.read_bytes())
            self.assertTrue(b"\r" not in raw and "甲".encode() in raw and (list(data["entries"]), data["notes"]) == (["a", "b"], "keep"))
class _ProfileBase(FakeMO2):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")
class ResourceFillSmoke(_ProfileBase, unittest.TestCase):
    def test_bsa_names_padding_and_encodings(self):
        raw = bsa_file({"interface/translations/abc_english.txt": b"legacy text"})
        arc = self.base / "legacy-names.bsa"
        self.assertIn(b"abc_english.txt", raw)
        arc.write_bytes(raw.replace(b"abc_english.txt", b"\xf3bc_english.txt"))
        self.assertEqual(b"legacy text", tr._bsa_resources(arc)["interface/translations/óbc_english.txt"].read_bytes())
        rel = "interface/translations/sample_english.txt"
        payload = b"resource text"
        raw2 = bytearray(bsa_file({rel: payload}))
        off_at = 36 + 24 + 1 + len(b"interface/translations\0") + 12
        end = raw2.index(b"sample_english.txt\0") + len(b"sample_english.txt\0")
        raw2[end:end] = b"\0\0\0"
        struct.pack_into("<I", raw2, off_at, struct.unpack_from("<I", raw2, off_at)[0] + 3)
        struct.pack_into("<I", raw2, 28, struct.unpack_from("<I", raw2, 28)[0] + 3)
        arc2 = self.base / "padded-names.bsa"
        arc2.write_bytes(raw2)
        f2 = tr._bsa_resources(arc2)
        self.assertEqual(([rel], payload), (list(f2), f2[rel].read_bytes()))
        damaged = bytearray(raw2)
        damaged[end - 1:end + 3] = b"xyzq"
        arc2.write_bytes(damaged)
        with self.assertRaises(ValueError): tr._bsa_resources(arc2)
        arc3 = self.base / "strange-names.bsa"
        p3 = bsa_file({"strings/alpha_english.strings": strings_file([(7, "Iron Sword")])})
        for repl, dec in ((b"\x90lpha_english.strings", "\x90lpha_english.strings"), (b"\xd6\xd0pha_english.strings", "öðpha_english.strings")):
            arc3.write_bytes(p3.replace(b"alpha_english.strings", repl))
            self.assertEqual(["strings/" + dec], list(tr._bsa_resources(arc3)))
        u_name = "strings/中文_english.strings"
        u_bsa = bsa_file({"strings/中文_english.strings": strings_file([(9, "Iron Sword")])})
        arc3.write_bytes(u_bsa)
        self.assertIn(u_name, tr._bsa_resources(arc3))
        self.mod("Translations", {"中文.esp": plugin_bytes([]), "中文.bsa": u_bsa})
        self.profile(["Translations"], ["中文.esp"])
        self.assertEqual(strings_file([(9, "Iron Sword")]), tr.runtime_resources(self.ctx, ["Translations"], ["中文.esp"])[0][u_name][-1][1].read_bytes())
    def test_ini_decoding_precedence_sections_template_and_spid(self):
        arc = bsa_file({"strings/reader_english.strings": strings_file([(1, "Iron Sword")])})
        self.mod("Reader", {"Reader.esp": plugin_bytes([]), "Reader - Assets.bsa": arc, "Reader.ini": b"; Caf\xe9\n; \xa4\xa4\xa4\xe5\n[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n"})
        self.profile(["Reader"], ["Reader.esp"])
        found, settings = tr.runtime_resources(self.ctx, ["Reader"], ["Reader.esp"])
        self.assertTrue("strings/reader_english.strings" in found and settings["ini_ignored"] == [])
        (self.mo2 / "mods/Reader/Reader.ini").write_bytes(b"; \x81\x8d\x8f\x90\x9d\n[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n")
        found, settings = tr.runtime_resources(self.ctx, ["Reader"], ["Reader.esp"])
        self.assertTrue("strings/reader_english.strings" not in found and [r["reason"] for r in settings["ini_ignored"]] == ["UnicodeDecodeError"])
        main = self.ctx.profile_dir / "Skyrim.ini"
        custom = self.ctx.profile_dir / "SkyrimCustom.ini"
        main.write_text("junk\n[General]\nsLanguage=CHINESE\njunk\n[Archive]\nsResourceArchiveList=Skyrim - Textures.bsa\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"): tr._runtime_settings(self.ctx)
        main.write_text("junk\n[General]\nsLanguage=ENGLISH\njunk\n[Archive]\nsResourceArchiveList=Skyrim - Textures.bsa\n", encoding="utf-8")
        rt = tr._runtime_settings(self.ctx)
        self.assertEqual(("english", ["Skyrim - Textures.bsa"], []), (rt["language"], rt["configured_archives"], rt["ini_ignored"]))
        custom.write_text("garbage\n[Archive]\nstray\nsResourceArchiveList2=Addon.bsa\n", encoding="utf-8")
        self.assertEqual(["Skyrim - Textures.bsa", "Addon.bsa"], tr._runtime_settings(self.ctx)["configured_archives"])
        custom.unlink()
        body = "[Archive] ; lists\nsResourceArchiveList=First.bsa\nsResourceArchiveList=Last.bsa\n[Archive]\nsResourceArchiveList=Again.bsa\nsResourceArchiveList2=Second.bsa\n"
        main.write_text("[General]\nsLanguage=CHINESE\nsLanguage=ENGLISH\n" + body, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"): tr._runtime_settings(self.ctx)
        main.write_text("[General]\nsLanguage=ENGLISH\nsLanguage=CHINESE\n" + body, encoding="utf-8")
        self.assertEqual(("english", ["First.bsa", "Second.bsa"]), (tr._runtime_settings(self.ctx)["language"], tr._runtime_settings(self.ctx)["configured_archives"]))
        custom.write_text("[Archive]\nsResourceArchiveList=Override.bsa\nsResourceArchiveList=Ignored.bsa\n", encoding="utf-8")
        self.assertEqual(["Override.bsa", "Second.bsa"], tr._runtime_settings(self.ctx)["configured_archives"])
        custom.unlink()
        main.write_text("[general]\nsLanguage=CHINESE\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"): tr._runtime_settings(self.ctx)
        main.write_text("[General]\nsLanguage=CHINESE\n[ARCHIVE]\nsResourceArchiveList=A.bsa\n", encoding="utf-8")
        custom.write_text("[GENERAL]\nsLanguage=ENGLISH\n", encoding="utf-8")
        self.assertEqual(("english", ["A.bsa"]), (tr._runtime_settings(self.ctx)["language"], tr._runtime_settings(self.ctx)["configured_archives"]))
        custom.unlink()
        tmpl = self.game / "Skyrim_Default.ini"
        tmpl.write_text("[General]\nsLanguage=CHINESE\n[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n", encoding="utf-8")
        main.write_text("[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Active.bsa\n", encoding="utf-8")
        res = tr._runtime_settings(self.ctx)
        self.assertTrue(res["configured_archives"] == ["Active.bsa"] and str(tmpl) not in res["ini_inputs"])
        main.unlink()
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"): tr._runtime_settings(self.ctx)
        tmpl.write_text("[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n", encoding="utf-8")
        res = tr._runtime_settings(self.ctx)
        self.assertTrue(res["configured_archives"] == ["TemplateOnly.bsa"] and str(tmpl) in res["ini_inputs"])
        alt = self.base / "ini-source"
        old_ini = self.ctx.ini
        alt.mkdir()
        (alt / "Skyrim.ini").write_text("[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Alternate.bsa\n", encoding="utf-8")
        self.ctx.ini = alt
        res = tr._runtime_settings(self.ctx)
        self.assertTrue(res["configured_archives"] == ["Alternate.bsa"] and str(tmpl) not in res["ini_inputs"])
        self.ctx.ini = old_ini
        self.mod("SPID", {"Outfits.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))]))]), "Outfits.ini": b"\xef\xbb\xbf; SPID\nOutfit = 0x123 ~ Example.esp|ActorTypeNPC\n"})
        self.profile(["SPID"], ["Outfits.esp"])
        custom.write_bytes(b"\xef\xbb\xbf; headerless\nOutfit = 0x124\n")
        _, st = tr.runtime_resources(self.ctx, ["SPID"], ["Outfits.esp"])
        self.assertTrue((len(st["ini_ignored"]), st["ini_ignored"][0]["reason"]) == (1, "MissingSectionHeaderError")
                        and "Outfits.ini" in st["ini_ignored"][0]["path"] and "SkyrimCustom.ini" not in str(st["ini_ignored"]) and str(custom) in st["ini_inputs"])
        scan = tr.scan_profile(self.ctx)
        built = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍"}, self.base / "CHT/ModOps - CHT Fill.esp", scan=scan)
        self.assertEqual((1, 1, 1), (len(scan.runtime["ini_ignored"]), built["strings"], len(built["files"])))
    def test_txt_quickloot_strings_bsa_precedence_pipeline_and_lz4(self):
        text = "\ufeff; keep\tcomment\r\n$A\tIron Sword\n$B\t已有\t文字\r$C\t铁剑\r\n\r\n$D\tNo entry"
        raw = text.encode("utf-16-le")
        res, chg = tr.fill_translation_txt(raw, {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
        self.assertEqual((text.replace("Iron Sword", CHT_TEXT).replace(CHS_TEXT, CHT_TEXT).encode("utf-16-le"), {"$a": CHT_TEXT, "$c": CHT_TEXT}, (raw, {})),
                         (res, chg, tr.fill_translation_txt(raw, {})))
        with self.assertRaises(ValueError): tr.fill_translation_txt(raw, {EN: "鐵劍\n$NEW\t鍵"})
        key = "$qlie_SortRule_Enchanted"
        qraw = b"\xff\xfe" + "$qlie_SortRule_Gold\tGold\r\n".encode("utf-16-le")
        full = tr.add_missing_translation_keys(qraw, "QuickLootIE_english.txt")
        self.assertTrue(key + "\tEnchanted Items\r\n" in full[2:].decode("utf-16-le") and full == tr.add_missing_translation_keys(full, "quicklootie_ENGLISH.txt")
                        and qraw == tr.add_missing_translation_keys(qraw, "Other_english.txt") and "Gold\r\n" + key in tr.add_missing_translation_keys(qraw[:-4], "QuickLootIE_english.txt")[2:].decode("utf-16-le"))
        qdata, qchg = tr.fill_translation_txt(full, json.loads((Path(__file__).resolve().parents[1] / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"])
        self.assertTrue(qchg[key.casefold()] == "附魔物品" and key + "\t附魔物品" in qdata[2:].decode("utf-16-le"))
        for kind in ("strings", "dlstrings", "ilstrings"):
            sraw = strings_file([(9, EN), (2, "untouched"), (18, CHS_TEXT)], kind)
            sres, schg = tr.fill_strings(sraw, kind, {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
            cnt, sz = struct.unpack_from("<II", sres)
            self.assertEqual((strings_file([(9, CHT_TEXT), (2, "untouched"), (18, CHT_TEXT)], kind), {9: CHT_TEXT, 18: CHT_TEXT}, len(sres) - 8 - cnt * 8,
                              {9: CHT_TEXT.encode(), 2: b"untouched", 18: CHT_TEXT.encode()}, (sraw, {})),
                             (sres, schg, sz, tr.parse_strings(sres, kind), tr.fill_strings(sraw, kind, {})))
            bad = bytearray(sraw)
            struct.pack_into("<I", bad, 12, 0xffffffff)
            with self.assertRaises(ValueError): tr.fill_strings(bad, kind, {})
            with self.assertRaises(ValueError): tr.parse_strings(sraw[:-1], kind)
        groups = [group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1)), sub("DESC", U32(1))])),
                  group("DIAL", record("DIAL", 0x801, [sub("FULL", U32(1))]) + group(U32(0x801), record("INFO", 0x802, [sub("NAM1", U32(1)), sub("RNAM", U32(1))]), 7)),
                  group("QUST", record("QUST", 0x803, [sub("CNAM", U32(1)), sub("NNAM", U32(1))])), group("BOOK", record("BOOK", 0x804, [sub("CNAM", U32(1))]))]
        tables = {f"strings/L_english.{k}": strings_file([(1, t)], k) for k, t in [("strings", "Name"), ("dlstrings", "Description"), ("ilstrings", "Response")]}
        self.mod("L", {"L.esm": plugin_bytes(groups, localized=True), "L.bsa": bsa_file(tables, compressed=True, embedded=True)})
        self.profile(["L"], ["L.esm"])
        self.assertEqual({("WEAP", "FULL"): "Name", ("WEAP", "DESC"): "Description", ("DIAL", "FULL"): "Name", ("INFO", "NAM1"): "Response",
                          ("INFO", "RNAM"): "Name", ("QUST", "CNAM"): "Description", ("QUST", "NNAM"): "Name", ("BOOK", "CNAM"): "Description"},
                         {(g["record"], g["subrecord"]): g["text"] for g in tr.scan_profile(self.ctx).gaps})
        self.mod("L", {"Strings/L_english.DLSTRINGS": strings_file([], "dlstrings")})
        self.assertEqual(3, tr.scan_profile(self.ctx).report["overall"]["unresolved"])
        (self.mo2 / "mods/L/Strings/L_english.DLSTRINGS").unlink()
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1))]))], localized=True)
        brel = "strings/B_english.strings"
        self.mod("High", {"A.esp": plugin_bytes([]), "A.bsa": bsa_file({brel: strings_file([(1, "First")])}),
                          "Inactive.bsa": bsa_file({brel: strings_file([(1, "Inactive")])}), "B - Unloaded.bsa": bsa_file({brel: strings_file([(1, "Must not load")])})})
        self.mod("Low", {"B.esp": loc, "B.bsa": bsa_file({brel: strings_file([(1, "Second")])}, version=104, compressed=True)})
        self.profile(["High", "Low"], ["A.esp", "B.esp"])
        self.assertEqual("Second", tr.scan_profile(self.ctx).gaps[0]["text"])
        bsa = self.mo2 / "mods/Low/B.bsa"
        saved = bsa.read_bytes()
        bsa.unlink()
        self.assertEqual("First", tr.scan_profile(self.ctx).gaps[0]["text"])
        bsa.write_bytes(saved)
        self.mod("Low", {brel: strings_file([(1, "Loose wins")])})
        self.assertEqual("Loose wins", tr.scan_profile(self.ctx).gaps[0]["text"])
        ow = self.mo2 / "overwrite/Strings/B_english.strings"
        ow.parent.mkdir(parents=True)
        ow.write_bytes(strings_file([(1, "Overwrite wins")]))
        self.assertEqual("Overwrite wins", tr.scan_profile(self.ctx).gaps[0]["text"])
        ow.unlink()
        (self.mo2 / "mods/Low" / brel).unlink()
        self.mod("High", {"A.ini": b"[Archive]\nsResourceArchiveList=Inactive.bsa\n"})
        self.profile(["High", "Low"], ["B.esp", "A.esp"])
        self.assertEqual("First", tr.scan_profile(self.ctx).gaps[0]["text"])
        (self.mo2 / "mods/High/A.bsa").unlink()
        self.assertEqual("Inactive", tr.scan_profile(self.ctx).gaps[0]["text"])
        lrel = "strings/L_english.strings"
        hpath = self.base / "hand.json"
        self.mod("L", {"L.esm": loc, "L.bsa": bsa_file({lrel: strings_file([(1, EN)])}),
                       "Interface/Translations/UI_english.txt": "\ufeff$Name\t铁剑\r\n$Keep\t已完成\r\n".encode("utf-16-le"),
                       "Interface/Translations/UI_chinese.txt": "\ufeff$Name\t不是目前文字\r\n".encode("utf-16-le")})
        self.profile(["L"], ["L.esm"])
        hpath.write_text(json.dumps({"entries": {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT}}), encoding="utf-8")
        snap = lambda: {str(p): p.read_bytes() for p in (self.mo2 / "mods").rglob("*") if p.is_file()}
        before = snap()
        pipe = tr.cht_pipeline(self.ctx, self.base / "pipeline", hpath)
        self.assertEqual(([], {"plugin_text": 0, "translation_txt": 1, "localized_strings": 1}, 33.33, 100.0, 0, before),
                         (pipe["fill"]["files"], pipe["fill"]["surface_strings"], pipe["coverage"]["before"]["percent_cht"], pipe["coverage"]["after"]["percent_cht"], pipe["todo"]["strings"], snap()))
        again = tr.cht_pipeline(self.ctx, self.base / "again", hpath)
        old_in = tr.cht_pipeline_inputs(self.ctx, hpath)
        self.assertEqual((pipe["fingerprint"], [Path(r["path"]).read_bytes() for r in pipe["fill"]["resource_files"]]),
                         (again["fingerprint"], [Path(r["path"]).read_bytes() for r in again["fill"]["resource_files"]]))
        self.mod("L", {"L.bsa": bsa_file({lrel: strings_file([(1, "Other Sword")])})})
        self.assertNotEqual(old_in, tr.cht_pipeline_inputs(self.ctx, hpath))
        self.assertEqual((b"a" * 10, b"abc"), (tr._lz4_decode(b"\x15a\x01\x00", 10), tr._lz4_decode(b"\x04\x22\x4d\x18\x60\x40\x82" + U32(0x80000003) + b"abc" + b"\0" * 4, 3)))
        for d, sz in [(b"\x10a\0\0", 5), (b"\x15a\x01\x00", 9), (b"\xf0", 20)]:
            with self.assertRaises(ValueError): tr._lz4_decode(d, sz)
class TranslateSmoke(_ProfileBase, unittest.TestCase):
    def report(self):
        rep = tr.build_report(self.ctx)
        return rep, {m["mod"]: m for m in rep["mods"]}
    def test_plugin_subrecords_compression_xxxx_localized_and_overrides(self):
        weap = record("WEAP", 0x800, [sub("EDID", z("IronSword")), sub("FULL", z(EN)), sub("DESC", z(CHT_TEXT)), sub("DNAM", b"\x01\x02\x03\x04")])
        dial = group("DIAL", record("DIAL", 0x802, [sub("FULL", z("Hello"))]) + group(b"\x02\x08\x00\x80", record("INFO", 0x803, [sub("NAM1", z("Welcome, traveller")), sub("RNAM", z("歡迎"))]), 7))
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", weap), group("ARMO", record("ARMO", 0x801, [sub("FULL", z(CHS_TEXT))])), group("STAT", b"\xff" * 40), dial])})
        self.profile(["A"], ["A.esp"])
        rep, mods = self.report()
        tot = mods["A"]["totals"]
        samples = {(s["record"], s["subrecord"]): s for s in mods["A"]["samples"]}
        self.assertEqual((2, 1, 3, 0, 4, 33.33, {("WEAP", "FULL"), ("ARMO", "FULL"), ("DIAL", "FULL"), ("INFO", "NAM1")}, "a.esp:000800", "A.esp"),
                         (tot["CHT"], tot["CHS"], tot["EN"], tot["OTHER"], mods["A"]["untranslated"], rep["overall"]["percent_cht"], set(samples), samples[("WEAP", "FULL")]["formid"], samples[("WEAP", "FULL")]["plugin"]))
        self.mod("A", {"A.esp": plugin_bytes([group("NPC_", record("NPC_", 0x800, [sub("FULL", z("Bandit")), sub("SHRT", z("盜賊"))], compress=True))])})
        self.assertEqual((1, 1), (self.report()[1]["A"]["totals"]["CHT"], self.report()[1]["A"]["totals"]["EN"]))
        txt = z("鐵" * 40000)
        self.mod("A", {"A.esp": plugin_bytes([group("BOOK", record("BOOK", 0x800, [b"XXXX" + struct.pack("<HI", 4, len(txt)) + b"DESC" + struct.pack("<H", 0) + txt]))])})
        self.assertEqual(1, self.report()[1]["A"]["totals"]["CHT"])
        self.mod("A", {"L.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1)), sub("DESC", U32(2))])),
                                              group("ARMO", record("ARMO", 0x801, [sub("FULL", U32(3)), sub("DESC", U32(99))])),
                                              group("BOOK", record("BOOK", 0x802, [sub("FULL", U32(0))]))], localized=True),
                       "Strings/L_english.STRINGS": strings_file([(1, "English name"), (3, "Plain EN")]), "Strings/L_english.DLSTRINGS": strings_file([(2, "English desc")], "dlstrings")})
        self.mod("T", {"Strings/L_chinese.STRINGS": strings_file([(1, "中文名稱")])})
        self.profile(["T", "A"], ["L.esp"])
        _, mods = self.report()
        self.assertEqual((0, 3, 1, {"English name", "English desc", "Plain EN"}), (mods["A"]["totals"]["CHT"], mods["A"]["totals"]["EN"], mods["A"]["totals"]["unresolved"], {s["text"] for s in mods["A"]["samples"]}))
        self.mod("O1", {"O1.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(EN))]))])})
        self.mod("P", {"P.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(CHT_TEXT))]))], masters=["O1.esp"])})
        self.profile(["P", "O1"], ["O1.esp", "P.esp"])
        rep, mods = self.report()
        self.assertEqual((0, 0, 1, 1, 100.0), (mods["O1"]["totals"]["EN"], mods["O1"]["untranslated"], mods["O1"]["totals"]["overridden"], mods["P"]["totals"]["CHT"], rep["overall"]["percent_cht"]))
        self.mod("Low", {"Same.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(EN))]))])})
        self.mod("High", {"Same.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(CHT_TEXT))]))])})
        self.profile(["High", "Low"], ["Same.esp"])
        _, mods = self.report()
        self.assertTrue(mods["High"]["totals"]["CHT"] == 1 and "Low" not in mods)
    def test_interface_pairs_report_sorting_run_damaged_and_ghost(self):
        txt = lambda rows: ("\ufeff" + "".join(f"{k}\t{v}\r\n" for k, v in rows)).encode("utf-16-le")
        self.mod("Base", {"Interface/Translations/Mod_ENGLISH.txt": txt([("$A", "Alpha"), ("$B", "Beta"), ("$C", "Gamma")]),
                          "Interface/Translations/Solo_english.txt": txt([("$X", "已經翻譯")]), "Interface/Translations/Lonely_english.txt": txt([("$Y", "Only English")])})
        self.mod("Zh", {"Interface/Translations/Mod_CHINESE.txt": txt([("$A", "甲"), ("$b", "乙")]),
                        "Interface/Translations/Mod_ENGLISH.txt": txt([("$A", "Alpha"), ("$B", "Beta"), ("$C", "Gamma")])})
        self.profile(["Zh", "Base"], [])
        rep, mods = self.report()
        files = {t["file"]: t for t in rep["translation_files"]}
        pair = files["interface/translations/mod_english.txt"]
        solo = files["interface/translations/solo_english.txt"]
        self.assertEqual(("Zh", "Zh", 3, 1, ["$c"], False, (0, 3), ("Base", None, 1), None, (1, 1)),
                         (pair["english_provider"], pair["chinese_provider"], pair["keys"], pair["missing_in_chinese"], pair["missing_samples"], pair["same_keys_in_chinese"],
                          (mods["Zh"]["surfaces"]["translation_txt"]["CHT"], mods["Zh"]["surfaces"]["translation_txt"]["EN"]),
                          (solo["english_provider"], solo["chinese_provider"], solo["keys"]), files["interface/translations/lonely_english.txt"]["missing_in_chinese"],
                          (mods["Base"]["surfaces"]["translation_txt"]["CHT"], mods["Base"]["surfaces"]["translation_txt"]["EN"])))
        self.mod("Few", {"Few.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("One"))]))])})
        self.mod("Many", {"Many.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("FULL", z("Two")), sub("DESC", z("Three"))]))])})
        self.mod("Done", {"Done.esp": plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("FULL", z("全部"))]))])})
        self.profile(["Done", "Few", "Many"], ["Few.esp", "Many.esp", "Done.esp"])
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.mo2 / "mods").rglob("*.esp")}
        jp, mp = tr.write_report(tr.build_report(self.ctx), self.base / "report")
        saved = json.loads(jp.read_text(encoding="utf-8"))
        md = mp.read_text(encoding="utf-8")
        self.assertEqual((["Many", "Few", "Done"], [2, 1, 0], 25.0, before, False),
                         ([m["mod"] for m in saved["mods"]], [m["untranslated"] for m in saved["mods"]], saved["overall"]["percent_cht"],
                          {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.mo2 / "mods").rglob("*.esp")}, (self.ctx.profile_dir / "modops-translate.json").exists()))
        self.assertTrue(md.index("| Many |") < md.index("| Few |") and "\r" not in md)
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(EN))]))])})
        self.profile(["A"], ["A.esp"])
        self.assertTrue(tr.run(self.args) == 0 and json.loads((self.ctx.profile_dir / "modops-translate.json").read_text(encoding="utf-8"))["overall"]["EN"] == 1 and (self.ctx.profile_dir / "modops-translate.md").is_file())
        good = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))]))])
        self.mod("Bad", {"Bad.esp": good[:-7]})
        self.mod("Good", {"Good.esp": good})
        self.profile(["Good", "Bad"], ["Bad.esp", "Good.esp"])
        _, mods = self.report()
        self.assertTrue(any("Bad.esp: parse error" in p for p in mods["Bad"]["problems"]) and mods["Good"]["totals"]["CHT"] == 1)
        self.profile([], ["Ghost.esp"])
        self.assertEqual(["Ghost.esp"], self.report()[0]["active_plugins_not_found"])
    def test_b2_skse_font_overlays_and_fail_closed_cases(self):
        d_mod, s_mod, i_mod, j_mod, font = "Dialogue History 2.5.0 1.7.99+", "Floating Subtitles 3.3.5", "ImGui Icons 1.2.0", "Junk It - Easy Inventory Management 2.1.4", tr._CHT_SKSE_FONT
        self.mod(i_mod, {"Interface/ImGuiIcons/Fonts/" + font: b"synthetic-font", "Interface/ImGuiIcons/Fonts/OFL.txt": b"SIL OPEN FONT LICENSE"})
        dialogue = "\ufeff[Settings]\r\nbLoadFontsOnce = false\r\n[ButtonFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 40\r\n[TitleFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 42\r\n[LocalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\nfSpacing = -0.5\r\n[GlobalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\niSize = 34\r\n"
        subtitles = "[FuturaFont]\r\nsFont = \r\niSize = 28\r\n[PrimaryFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 31\r\n[SecondaryFont]\r\nsFont = NotoSansJP-Medium.ttf\r\niSize = 25\r\n[DragonFont]\r\nsFont = Dragon-Script.ttf\r\niSize = 15\r\n"
        a = "Interface/DialogueHistory/fonts.ini"
        b = "Interface/FloatingSubtitles/fonts.ini"
        self.mod(d_mod, {a: dialogue.encode("utf-8")})
        self.mod(s_mod, {b: subtitles.encode("utf-8")})
        self.profile([s_mod, d_mod, i_mod], [])
        scan = tr.scan_profile(self.ctx)
        built = tr.build_cht_fill(self.ctx, {}, self.base / "fonts-fill/ModOps - CHT Fill.esp", scan=scan)
        out_a = (self.base / "fonts-fill" / a).read_bytes()
        out_b = (self.base / "fonts-fill" / b).read_bytes()
        self.assertTrue((len(built["resource_files"]), built["surface_strings"]["font_ini"]) == (2, 5) and out_a.startswith(b"\xef\xbb\xbf") and not out_b.startswith(b"\xef\xbb\xbf"))
        self.assertEqual((dialogue.encode("utf-8"), subtitles.encode("utf-8"), dialogue.lstrip("\ufeff").replace("Jost-Medium.ttf", font).replace("Jost-Regular.ttf", font), subtitles.replace("Jost-Medium.ttf", font)),
                         ((self.mo2 / "mods" / d_mod / a).read_bytes(), (self.mo2 / "mods" / s_mod / b).read_bytes(), out_a.decode("utf-8-sig"), out_b.decode("utf-8-sig")))
        repeat = tr.build_cht_fill(self.ctx, {}, self.base / "fonts-fill-repeat/ModOps - CHT Fill.esp", scan=scan)
        self.assertEqual((built["surface_strings"]["font_ini"], out_a), (repeat["surface_strings"]["font_ini"], (self.base / "fonts-fill-repeat" / a).read_bytes()))
        source = "[Settings]\nbLoadFontsOnce = false\n[ButtonFont]\nsFont = Jost-Medium.ttf\niSize = 40\n[TitleFont]\nsFont = Jost-Medium.ttf\niSize = 41\n[LocalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 34\n[GlobalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 35\n"
        upstream = {"OFL.txt": b"SIL OPEN FONT LICENSE - Quicksand", "ResourceHanRounded-OFL.txt": b"SIL OPEN FONT LICENSE - Resource Han", "LICENSE.md": b"JunkItOverlay-CJK.ttf licensed under SIL OFL 1.1"}
        self.mod(d_mod, {a: source})
        self.mod(j_mod, {"Interface/JunkIt/JunkItOverlay-CJK.ttf": b"synthetic-full-cjk", **{"Interface/JunkIt/" + k: v for k, v in upstream.items()}})
        self.profile([j_mod, d_mod, i_mod], [])
        out_dir = self.base / "b2-full-cjk"
        rep2 = tr.build_cht_fill(self.ctx, {}, out_dir / "ModOps - CHT Fill.esp", scan=tr.scan_profile(self.ctx))
        dest = out_dir / "Interface/ImGuiIcons/Fonts"
        self.assertEqual((source.replace("Jost-Medium.ttf", "JunkItOverlay-CJK.ttf").replace("Jost-Regular.ttf", "JunkItOverlay-CJK.ttf"), (4, 5, 0, 0), b"synthetic-full-cjk"),
                         ((out_dir / a).read_text(encoding="utf-8"), (rep2["surface_strings"]["font_ini"], len(rep2["resource_files"]), rep2["surface_strings"]["font_asset"], rep2["surface_strings"]["font_license"]), (dest / "JunkItOverlay-CJK.ttf").read_bytes()))
        for orig, name in (("LICENSE.md", "JunkItOverlay-CJK-LICENSE.md"), ("OFL.txt", "JunkItOverlay-CJK-Quicksand-OFL.txt"), ("ResourceHanRounded-OFL.txt", "JunkItOverlay-CJK-ResourceHanRounded-OFL.txt")):
            self.assertEqual(upstream[orig], (dest / name).read_bytes())
            (self.mo2 / "mods" / j_mod / "Interface/JunkIt" / orig).unlink()
        out_fb = self.base / "b2-fallback"
        rep3 = tr.build_cht_fill(self.ctx, {}, out_fb / "ModOps - CHT Fill.esp", scan=tr.scan_profile(self.ctx))
        fb_txt = (out_fb / a).read_text(encoding="utf-8")
        self.assertTrue(len(rep3["resource_files"]) == 1 and "JunkItOverlay-CJK" not in fb_txt and "NotoSansJP-Medium.ttf" in fb_txt)
        self.profile([d_mod], [])
        self.assertEqual([], tr._cht_skse_font_fills(tr.scan_profile(self.ctx)))
        self.profile([d_mod, i_mod], [])
        self.assertEqual(1, len(tr._cht_skse_font_fills(tr.scan_profile(self.ctx))))
        self.mod(d_mod, {a: "[ButtonFont]\nsFont = Jost.ttf\n[ButtonFont]\nsFont = Jost.ttf\n"})
        self.assertEqual([], tr._cht_skse_font_fills(tr.scan_profile(self.ctx)))
        ow = self.mo2 / "overwrite" / a
        ow.parent.mkdir(parents=True, exist_ok=True)
        ow.write_text("[ButtonFont]\nsFont = Jost.ttf\n", encoding="utf-8")
        self.mod(d_mod, {a: source})
        self.assertEqual([], tr._cht_skse_font_fills(tr.scan_profile(self.ctx)))
    def test_hud_translate_keys_and_various_book_tags_ini(self):
        raw = b"\xff\xfe" + "$SKILLS\tSkills\r\n".encode("utf-16-le")
        full = tr.add_missing_translation_keys(raw, "Translate_ENGLISH.txt")
        data, chg = tr.fill_translation_txt(full, json.loads((ROOT / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"])
        self.assertEqual((full, "自訂技能", "自訂技能", "上一頁", "下一頁", "RDO：正在初始化對話大修……"), (tr.add_missing_translation_keys(full, "translate_english.txt"), *(chg[k] for k in ("$cskills", "$hint_cskill", "$leftbumper_hint", "$rightbumper_hint", "$rdostartingupmsg"))))
        self.assertTrue("$RDOStartingUpMsg\tRDO：" in data[2:].decode("utf-16-le") and raw == tr.add_missing_translation_keys(raw, "Other_english.txt"))
        rel = "SKSE/Plugins/VariousBookTags_UserConfig.ini"
        v_mod = "Various Book Tags"
        self.mod(v_mod, {rel: "[General]\nSkillTags = true ; skill names\nModNameTags = true\nOtherTags = true\n"})
        self.profile([v_mod], [])
        fills = tr._cht_skse_font_fills(tr.scan_profile(self.ctx))
        self.assertEqual(([rel.casefold()], {"skilltags": "false", "modnametags": "false"}), ([f[0] for f in fills], fills[0][3]))
        self.assertTrue(b"SkillTags = false ; skill names\nModNameTags = false\nOtherTags = true" in fills[0][2])
        ow = self.mo2 / "overwrite" / rel  # an owner-edited overwrite copy is never replaced
        ow.parent.mkdir(parents=True, exist_ok=True)
        ow.write_text("[General]\nSkillTags = true\nModNameTags = true\n", encoding="utf-8")
        self.assertEqual([], tr._cht_skse_font_fills(tr.scan_profile(self.ctx)))
    def test_mcm_config_scanning_and_rewriting(self):
        cfg = {"modName": "Demo", "pages": [{"pageDisplayName": "$Page", "content": [{"id": "x", "type": "text", "text": "Enable the thing", "help": "選項說明"},
                                                                                       {"id": "y", "type": "enum", "valueOptions": {"options": ["One", "二"]}, "text": "$Pick"}]}]}
        self.mod("M", {"MCM/Config/Demo/config.json": json.dumps(cfg)})
        self.profile(["M"], [])
        rep, mods = self.report()
        mcm = rep["mcm_configs"][0]
        self.assertEqual(((6, 2, 2), {"CHT": 2, "EN": 2}), ((mcm["strings"], mcm["cjk"], mcm["keyed"]), {k: v for k, v in mods["M"]["surfaces"]["mcm_config"].items() if k in ("CHT", "EN") and v}))
        g1 = {"modName": "Precision", "displayName": "Precision", "pages": [{"pageDisplayName": "Precision settings", "content": [{"id": "Precision", "type": "toggle", "text": "Enable Precision", "help": "Precision"}]}]}
        exp_disp = ["Precision", "Precision settings", "Enable Precision", "Precision"]
        rel1 = "MCM/Config/Precision/config.json"
        orig1 = (json.dumps(g1, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.mod("PrecisionMod", {rel1: orig1})
        self.profile(["PrecisionMod"], [])
        scan1 = tr.scan_profile(self.ctx)
        self.assertEqual((exp_disp, exp_disp, 4), (list(tr.mcm_display_strings(g1)), [r["text"] for r in scan1.gaps if r["surface"] == "mcm_config"], scan1.report["mcm_configs"][0]["strings"]))
        res1 = tr.build_cht_fill(self.ctx, {"Precision": "精準", "Precision settings": "精準設定", "Enable Precision": "啟用精準"}, self.base / "g1-mcm-fill/ModOps - CHT Fill.esp", scan=scan1)
        out1 = (self.base / "g1-mcm-fill" / rel1).read_bytes()
        dec1 = json.loads(out1.decode("utf-8"))
        e1 = dec1["pages"][0]["content"][0]
        self.assertTrue((res1["surface_strings"]["mcm_config"], len(res1["filled"])) == (4, 4) and b'"modName": "Precision"' in out1 and '"modName": "精準"'.encode("utf-8") not in out1)
        self.assertEqual(("Precision", "精準", "精準設定", "Precision", "啟用精準", "精準", orig1),
                         (dec1["modName"], dec1["displayName"], dec1["pages"][0]["pageDisplayName"], e1["id"], e1["text"], e1["help"], (self.mo2 / "mods/PrecisionMod" / rel1).read_bytes()))
        f3 = {"modName": "Demo", "displayName": "Magic Menu", "pages": [{"pageDisplayName": "Options Page", "content": [
            {"id": "Magic Menu", "type": "text", "text": "Enable Magic", "help": "More Help", "path": "Enable Magic", "valueOptions": {"options": ["First Choice", "Second Choice", "$LeaveKey"]}},
            {"id": "Hidden Field", "label": "Magic Menu", "help": "已設定", "type": "toggle"}]}], "internal": {"id": "First Choice", "path": "Enable Magic"}}
        f3_tr = {"Magic Menu": "魔法選單", "Options Page": "選項頁面", "Enable Magic": "啟用魔法", "More Help": "更多說明", "First Choice": "第一選項", "Second Choice": "第二選項", "Hidden Field": "隱藏欄位"}
        rel3 = "MCM/Config/Demo/config.json"
        for has_bom in (False, True):
            raw3 = (b"\xef\xbb\xbf" if has_bom else b"") + (json.dumps(f3, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            self.mod("M", {rel3: raw3})
            self.profile(["M"], [])
            sc3 = tr.scan_profile(self.ctx)
            idxs = [i for i, it in enumerate(sc3.gaps) if it["surface"] == "mcm_config"]
            od = self.base / ("mcm-bom" if has_bom else "mcm-plain")
            b3 = tr.build_cht_fill(self.ctx, f3_tr, od / "ModOps - CHT Fill.esp", scan=sc3)
            prod = (od / rel3).read_bytes()
            d3 = json.loads(prod.decode("utf-8-sig"))
            c0, c1 = d3["pages"][0]["content"]
            self.assertEqual((7, 1, "mcm_config", 7, set(idxs), has_bom, (list(f3), "Demo", "魔法選單", "選項頁面", f3["internal"])),
                             (len(idxs), len(b3["resource_files"]), b3["resource_files"][0]["surface"], b3["surface_strings"]["mcm_config"], b3["filled"], prod.startswith(b"\xef\xbb\xbf"),
                              (list(d3), d3["modName"], d3["displayName"], d3["pages"][0]["pageDisplayName"], d3["internal"])))
            self.assertEqual(("啟用魔法", "更多說明", ["第一選項", "第二選項", "$LeaveKey"], "Magic Menu", "text", "Enable Magic", "Hidden Field", "魔法選單", "已設定", raw3),
                             (c0["text"], c0["help"], c0["valueOptions"]["options"], c0["id"], c0["type"], c0["path"], c1["id"], c1["label"], c1["help"], (self.mo2 / "mods/M" / rel3).read_bytes()))
            rep3 = tr.build_cht_fill(self.ctx, f3_tr, od / "repeat/ModOps - CHT Fill.esp", scan=sc3)
            self.assertEqual((1, prod), (len(rep3["resource_files"]), (od / "repeat" / rel3).read_bytes()))
        raw_elig = json.dumps({"type": "Enable Magic", "id": "Enable Magic", "metadata": {"path": "Enable Magic"},
                               "pages": [{"content": [{"text": "$Key", "help": "Enable Magic"}, {"valueOptions": {"options": [{"id": "Enable Magic"}, "Enable Magic"]}}]}]}, ensure_ascii=False).encode("utf-8")
        res_e, chg_e = tr.fill_mcm_config(raw_elig, {"Enable Magic": "啟用魔法"})
        de = json.loads(res_e.decode("utf-8"))
        self.assertEqual(("Enable Magic", "Enable Magic", "Enable Magic", "$Key", "啟用魔法", [{"id": "Enable Magic"}, "啟用魔法"], {"Enable Magic": "啟用魔法"}, (raw_elig, {})),
                         (de["type"], de["id"], de["metadata"]["path"], de["pages"][0]["content"][0]["text"], de["pages"][0]["content"][0]["help"], de["pages"][0]["content"][1]["valueOptions"]["options"], chg_e, tr.fill_mcm_config(raw_elig, {})))
class GapSmoke(_ProfileBase, unittest.TestCase):
    @staticmethod
    def weap(form_id, **texts):
        return record("WEAP", form_id, [sub("EDID", z("Id" + format(form_id, "X")))] + [sub(k, z(v)) for k, v in texts.items()] + [sub("DNAM", b"\x01\x02\x03\x04")])
    def plugin(self, *records, masters=(), localized=False):
        return plugin_bytes([group("WEAP", b"".join(records))], masters=masters, localized=localized)
    def fit(self, base, translated):
        self.mod("Base", {"Same.esp": base})
        self.mod("Tr", {"Same.esp": translated})
        return tr.translation_fit(self.mo2 / "mods/Base/Same.esp", self.mo2 / "mods/Tr/Same.esp")
    def fill(self, dictionary, scan=None): return tr.build_cht_fill(self.ctx, dictionary, self.base / "out" / tr.FILL_NAME, scan=scan)
    def _install_fill(self, fill_res, base_mods, base_plugins):
        plugins = {}
        resources = {}
        for item in fill_res["files"]:
            p = Path(item["path"])
            plugins[p.name.casefold()] = p.read_bytes()
            self.mod(tr.FILL_MOD, {p.name: plugins[p.name.casefold()]})
        for item in fill_res.get("resource_files", ()):
            resources[item["relative"].casefold()] = Path(item["path"]).read_bytes()
            self.mod(tr.FILL_MOD, {item["relative"]: resources[item["relative"].casefold()]})
        self.profile([tr.FILL_MOD, *base_mods], [*base_plugins, *(Path(i["path"]).name for i in fill_res["files"])])
        return plugins, resources
    def test_fit_rules_and_fit_table(self):
        base = plugin_bytes([group("WEAP", self.weap(0x01000800, FULL=EN) + self.weap(0x00000801, FULL="Override")), group("ARMO", record("ARMO", 0x802, [sub("FULL", z("Armor"))]))], masters=["A.esm"])
        other = plugin_bytes([group("ARMO", record("ARMO", 0x802, [sub("FULL", z("盔甲"))])), group("WEAP", self.weap(0x00000801, FULL="覆寫") + self.weap(0x01000800, FULL=CHT_TEXT))], masters=["a.esm"])
        r = self.fit(base, other)
        self.assertEqual(("MATCH", []), (r["fit"], r["reasons"]))
        b2 = self.plugin(self.weap(0x800, FULL=EN), self.weap(0x801, FULL="Two"))
        dropped = self.fit(b2, self.plugin(self.weap(0x800, FULL=CHT_TEXT)))
        added = tr.translation_fit(self.mo2 / "mods/Tr/Same.esp", self.mo2 / "mods/Base/Same.esp")
        retyped = self.fit(b2, plugin_bytes([group("ARMO", record("ARMO", 0x800, [sub("FULL", z("A"))]) + record("ARMO", 0x801, [sub("FULL", z("B"))]))]))
        self.assertEqual(("STALE", 1, 1, "STALE", 2), (dropped["fit"], dropped["counts"]["new_records"]["dropped"], added["counts"]["new_records"]["added"], added["fit"], retyped["counts"]["new_records"]["retyped"]))
        b3 = self.plugin(self.weap(0x00000800, FULL=EN), masters=["A.esm"])
        ov = self.fit(b3, self.plugin(self.weap(0x00000801, FULL=EN), masters=["A.esm"]))
        good = self.plugin(self.weap(0x800, FULL=EN))
        self.assertEqual(("STALE", (1, 1), "UNKNOWN"), (self.fit(b3, self.plugin(self.weap(0x00000800, FULL=EN), masters=["B.esm"]))["fit"], (ov["counts"]["overrides"]["dropped"], ov["counts"]["overrides"]["added"]), self.fit(good, good[:-5])["fit"]))
        self.mod("Base", {"Same.esp": b2})
        self.mod("FitsLoses", {"Same.esp": self.plugin(self.weap(0x800, FULL=CHT_TEXT), self.weap(0x801, FULL="二"))})
        self.mod("StaleWins", {"Same.esp": self.plugin(self.weap(0x800, FULL=CHT_TEXT))})
        self.mod("Other", {"Other.esp": self.plugin(self.weap(0x900, FULL="Lone"))})
        self.profile(["StaleWins", "Base", "FitsLoses"], ["Same.esp", "Other.esp"])
        by_mod = {r["translation_mod"]: r for r in tr.fit_table(tr.scan_profile(self.ctx))}
        self.assertEqual((["FitsLoses", "StaleWins"], ("MATCH", False, "Base"), ("STALE", True, "StaleWins")),
                         (sorted(by_mod), (by_mod["FitsLoses"]["fit"], by_mod["FitsLoses"]["wins"], by_mod["FitsLoses"]["base_mod"]), (by_mod["StaleWins"]["fit"], by_mod["StaleWins"]["wins"], by_mod["StaleWins"]["winner"])))
        npc = lambda race, t: plugin_bytes([group("NPC_", record("NPC_", 0x800, [sub("FULL", z(t)), sub("RNAM", U32(race))], compress=True))])
        rn = self.fit(npc(0x123, "Mistman"), npc(0x6ABAC3, "迷霧人"))
        renamed = self.mo2 / "mods/Tr/Translated.esp"
        (self.mo2 / "mods/Tr/Same.esp").rename(renamed)
        self.assertEqual(("STALE", 1, 0, "STALE"), (rn["fit"], rn["counts"]["content_differences"], rn["counts"]["new_records"]["retyped"], tr.translation_fit(self.mo2 / "mods/Base/Same.esp", renamed)["fit"]))
        for kind in ("ENCH", "AVIF", "LSCR", "RACE", "CLAS"):
            var = lambda t, d, c=False: plugin_bytes([group(kind, record(kind, 0x800, [sub("FULL", z(t)), sub("DESC", z(t)), sub("DATA", d)], compress=c))])
            rk = self.fit(var("Name", b"\x01"), var("名稱", b"\x02", True))
            self.assertEqual(("MATCH", "STALE", 1), (self.fit(var("Name", b"\x01"), var("名稱", b"\x01", True))["fit"], rk["fit"], rk["counts"]["content_differences"]))
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            self.mod("Base", {name: self.plugin(self.weap(0x800, FULL="Iron Sword"))})
            self.mod("Tr", {name: self.plugin(self.weap(0x800, FULL="鐵劍"))})
            self.assertNotEqual("MATCH", tr.translation_fit(self.mo2 / "mods/Base" / name, self.mo2 / "mods/Tr" / name)["fit"])
    def test_harvest_and_dictionary_validation(self):
        self.mod("Base", {"Same.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Axe"), self.weap(0x802, FULL="Heals <mag> points"),
                                                  self.weap(0x803, FULL="Iron_Sword_Name"), self.weap(0x804, FULL="Same name"), self.weap(0x805, FULL="Shared"))})
        self.mod("T1", {"Same.esp": self.plugin(self.weap(0x800, FULL="鐵劍"), self.weap(0x801, FULL="斧"), self.weap(0x802, FULL="治療點數"),
                                                self.weap(0x803, FULL="鐵劍名"), self.weap(0x804, FULL="Same name"), self.weap(0x805, FULL="共用")),
                        "Interface/Translations/Ui_english.txt": "\ufeff$A\tHello\r\n$B\tOK\r\n".encode("utf-16-le")})
        self.mod("T2", {"Same.esp": self.plugin(self.weap(0x801, FULL="斧頭"), self.weap(0x805, FULL="共用")),
                        "Interface/Translations/Ui_chinese.txt": "\ufeff$A\t你好\r\n$B\t確定\r\n".encode("utf-16-le")})
        self.profile(["T2", "T1", "Base"], ["Same.esp"])
        harv = tr.harvest_dictionary(tr.scan_profile(self.ctx))
        self.assertEqual(({"Iron Sword": "鐵劍", "Shared": "共用", "Hello": "你好", "OK": "確定"}, {"Axe": {"斧": 1, "斧頭": 1}}, 1),
                         (harv["entries"], harv["conflicts"], harv["sources"]["placeholder_mismatch"]))
        self.assertTrue(harv["sources"]["plugin_copies_identifier_skipped"] >= 1 and harv["sources"]["interface_pairs"] >= 2)
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.mod("P", {"P.esp": plugin_bytes([group("WEAP", record("WEAP", 0x00000800, [sub("FULL", z("鐵劍"))]))], masters=["A.esp"])})
        self.profile(["P", "A"], ["A.esp", "P.esp"])
        harv2 = tr.harvest_dictionary(tr.scan_profile(self.ctx))
        self.assertEqual(({"Iron Sword": "鐵劍"}, 1, {"a": "手", "b": "乙"}), (harv2["entries"], harv2["sources"]["load_order_pairs"], tr.merge_dictionary({"a": "手"}, {"a": "甲", "b": "乙"})))
        usable, rej = tr.usable_dictionary({"Iron Sword": "鐵劍", "Keep <mag>": "保持", "Simp": "铁剑", "Plain": "plain", "EGD_Hello": "你好"})
        u2, r2 = tr.usable_dictionary({"双手武器剑": "雙手武器劍", "铁剑": "铁剑", "拮据": "拮据"})
        self.assertEqual(({"Iron Sword": "鐵劍"}, {"Keep <mag>": "placeholders differ", "Simp": "value is not Traditional Chinese", "Plain": "value is not Traditional Chinese", "EGD_Hello": "key is not plain English or Simplified Chinese text"},
                          {"双手武器剑": "雙手武器劍"}, ["铁剑", "拮据"]), (usable, {r["en"]: r["reason"] for r in rej}, u2, [r["en"] for r in r2]))
        p = self.base / "dict.json"
        p.write_text(json.dumps({"entries": {"a": "甲"}}), encoding="utf-8")
        self.assertEqual(({"a": "甲"}, {}), (tr.load_dictionary(p), tr.load_dictionary(self.base / "absent.json")))
        p.write_text(json.dumps({"entries": {"a": 1}}), encoding="utf-8")
        with self.assertRaises(ValueError): tr.load_dictionary(p)
        self.assertEqual([], tr.usable_dictionary(tr.load_dictionary(Path(tr.__file__).resolve().parents[1] / "config/cht-dictionary.json"))[1])
    def test_fill_round_trip_determinism_masters_and_dialogue(self):
        plain = self.weap(0x01000800, FULL="Iron Sword", DESC="Not in the dictionary")
        packed = record("WEAP", 0x01000801, [sub("EDID", z("Packed")), sub("FULL", z("Steel Sword")), sub("DNAM", b"\x07\x00\x00\x00"), sub("DESC", z("Steel Sword"))], compress=True, flags=0x20)
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", plain + packed + self.weap(0x01000802, FULL="Unlisted"))], masters=["M.esm"])})
        self.mod("M", {"M.esm": plugin_bytes([])})
        self.profile(["A", "M"], ["M.esm", "A.esp"])
        res = self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        path = Path(res["files"][0]["path"])
        hdr = tr.plugin_header(path)
        self.assertEqual(((1, 2, 3), (True, False, ["M.esm", "A.esp"], 3)), ((len(res["files"]), res["records"], res["strings"]), (hdr["esl"], hdr["localized"], hdr["masters"], hdr["records"])))
        self.assertEqual({(0x800, "FULL", 0): "鐵劍".encode(), (0x800, "DESC", 0): b"Not in the dictionary", (0x801, "FULL", 0): "鋼劍".encode(), (0x801, "DESC", 0): "鋼劍".encode()},
                         {(t[1], t[3], t[4]): t[5].rstrip(b"\0") for t in tr.read_plugin_text(path)["texts"]})
        out = path.read_bytes()
        pos = len(_tes4_len(out))
        recs = {}
        while pos < len(out):
            if out[pos:pos + 4] == b"GRUP":
                pos += 24
                continue
            sz, fl, fid = struct.unpack_from("<III", out, pos + 4)
            recs[fid], pos = (fl, list(iter_subrecords(out[pos + 24:pos + 24 + sz]))), pos + 24 + sz
        self.assertEqual((0x20, [b"EDID", b"FULL", b"DNAM", b"DESC"], b"\x07\x00\x00\x00", z("Packed"), z("Not in the dictionary")),
                         (recs[0x01000801][0], [k for k, _ in recs[0x01000801][1]], dict(recs[0x01000801][1])[b"DNAM"], dict(recs[0x01000801][1])[b"EDID"], dict(recs[0x01000800][1])[b"DESC"]))
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Iron Sword"))})
        self.profile(["A"], ["A.esp"])
        f1 = self.fill({"Iron Sword": "鐵劍"}, tr.scan_profile(self.ctx))
        f2 = self.fill({"Iron Sword": "鐵劍"}, tr.scan_profile(self.ctx))
        again = tr.scan_profile(self.ctx, extra=[(tr.FILL_NAME, f1["files"][0]["path"])])
        self.assertEqual((Path(f1["files"][0]["path"]).read_bytes(), {0, 1}, (2, 0, 100.0, 2)),
                         (Path(f2["files"][0]["path"]).read_bytes(), f1["filled"], (again.report["overall"]["CHT"], again.report["overall"]["untranslated"], again.report["overall"]["percent_cht"], again.report["overall"]["overridden"])))
        self.mod("B", {"B.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        multi = self.fill({"Iron Sword": "鐵劍"})
        self.assertEqual((2, [["A.esp"], ["B.esp"]]), (len({Path(f["path"]).name for f in multi["files"]}), [f["masters"] for f in multi["files"]]))
        self.mod("A", {"A.esp": plugin_bytes([group("DIAL", record("DIAL", 0x900, [sub("FULL", z("Topic"))]) + group(U32(0x900), record("INFO", 0x901, [sub("NAM1", z("Welcome, traveller")), sub("RNAM", z("Greet"))]), 7))])})
        self.profile(["A"], ["A.esp"])
        dres = self.fill({"Welcome, traveller": "歡迎，旅人"})
        dp = Path(dres["files"][0]["path"])
        self.assertEqual((2, 1, 4, {("a.esp", 0x900): "DIAL", ("a.esp", 0x901): "INFO"}, {(0x900, "FULL"): b"Topic", (0x901, "NAM1"): "歡迎，旅人".encode(), (0x901, "RNAM"): b"Greet"}),
                         (dres["records"], dres["strings"], tr.plugin_header(dp)["records"], tr.plugin_index(dp)["overrides"], {(t[1], t[3]): t[5].rstrip(b"\0") for t in tr.read_plugin_text(dp)["texts"]}))
    def test_refill_provenance_multifill_queue_orphan_and_localized_rebuild(self):
        import modops_model_translate as mt
        s_mod, s_plug, full, desc, f_zh, d_zh = "Warden of the Coast", "Warden.esp", "The guiding crystal lantern shines.", "The traveller records the coastal journey.", "指引水晶燈籠閃耀。", "旅人記錄海岸旅程。"
        self.mod(s_mod, {s_plug: self.plugin(self.weap(0x800, FULL=full, DESC=desc))})
        self.profile([s_mod], [s_plug])
        init = tr.scan_profile(self.ctx)
        self.assertEqual({s_mod}, {g["mod"] for g in init.gaps})
        self._install_fill(self.fill({full: f_zh}, init), [s_mod], [s_plug])
        scan = tr.scan_profile(self.ctx)
        self.assertEqual(([desc], [s_mod], [s_plug], s_mod, {full, desc}, 1, 1, False),
                         ([g["text"] for g in scan.gaps], [g["mod"] for g in scan.gaps], [g["plugin"] for g in scan.gaps], scan.parsed[scan.gaps[0]["parsed"]]["mod"],
                          {g["text"] for g in scan.refill_gaps}, scan.report["overall"]["untranslated"], scan.report["overall"]["CHT"], full in tr.harvest_dictionary(scan)["entries"]))
        nxt = self.fill({full: f_zh, desc: d_zh}, scan)
        rp = Path(nxt["files"][0]["path"])
        after = tr.scan_profile(self.ctx, extra=[(rp.name, rp)])
        self.assertEqual(((2, {0}, [s_plug], s_mod, s_plug), ([], 0, 2, {f_zh, d_zh})),
                         ((nxt["strings"], nxt["filled"], tr.plugin_header(rp)["masters"], nxt["files"][0]["source_mod"], nxt["files"][0]["source"]),
                          (after.gaps, after.report["overall"]["untranslated"], after.report["overall"]["CHT"], {tr.decode_text(v) for *_, v in tr.read_plugin_text(rp)["texts"]})))
        cases = (("Warden of the Coast", "Warden.esp", "The ancient chart shows an island.", "An unread map sits on the desk.", "古老海圖描繪一座島嶼。", "未讀地圖放在桌上。"),
                 ("Remiel", "Remiel.esp", "The silver compass moves gently.", "A quiet voice echoes through the hall.", "銀色羅盤輕輕轉動。", "安靜的聲音迴盪在大廳中。"))
        for m, p, fl, ds, _, _ in cases: self.mod(m, {p: self.plugin(self.weap(0x800, FULL=fl, DESC=ds))})
        self.profile([x[0] for x in cases], [x[1] for x in cases])
        prev_d = {fl: zh for (_, _, fl, _, zh, _) in cases}
        self._install_fill(self.fill(prev_d), [x[0] for x in cases], [x[1] for x in cases])
        sc = tr.scan_profile(self.ctx)
        batches = mt._bounded_batches(mt._mod_todo(sc, known={}, index=tr.glossary_index({})))
        self.assertTrue(({g["mod"] for g in sc.gaps}, {g["text"] for g in sc.gaps}, {g["plugin"] for g in sc.gaps}, {b[0]["mod"] for b in batches})
                        == ({x[0] for x in cases}, {x[3] for x in cases}, {x[1] for x in cases}, {x[0] for x in cases}) and all(len({r["mod"] for r in b}) == 1 for b in batches))
        rebuilt = self.fill({**prev_d, **{ds: cht for (_, _, _, ds, _, cht) in cases}}, sc)
        self.assertEqual((2, 4, {x[1] for x in cases}), (len(rebuilt["files"]), rebuilt["strings"], {i["source"] for i in rebuilt["files"]}))
        for it in rebuilt["files"]: self.assertEqual([it["source"]], tr.plugin_header(Path(it["path"]))["masters"])
        proj = tr.scan_profile(self.ctx, extra=[(Path(i["path"]).name, i["path"]) for i in rebuilt["files"]])
        self.assertEqual((0, []), (proj.report["overall"]["untranslated"], proj.gaps))
        q_mod, q_plug, qf, qd, qfz, qdz = "Apothecary Plus", "Apothecary.esp", "The azure apothecary vessel shines.", "A traveller writes beside a waterfall.", "蔚藍藥劑容器閃耀。", "旅人在瀑布旁寫作。"
        self.mod(q_mod, {q_plug: self.plugin(self.weap(0x800, FULL=qf, DESC=qd))})
        self.profile([q_mod], [q_plug])
        queue = self.base / "translation-queue"
        loader = lambda _g, _p: {"schema": mt.SCHEMA, "entries": {}, "ambiguous": {}, "sources": []}
        bef = tr.scan_profile(self.ctx)
        self.assertEqual(2, mt.export_translation_queue(self.ctx, queue, scan=bef, official_loader=loader, report=lambda _: None)["strings"])
        self._install_fill(self.fill({qf: qfz}, bef), [q_mod], [q_plug])
        mt._save_profile_dictionary(self.ctx.profile_dir / mt.LEARNED_FILE, {qf: qfz})
        live = tr.scan_profile(self.ctx)
        self.assertEqual(([(qd, q_mod)], [qd]), ([(g["text"], g["mod"]) for g in live.gaps], [r["en"] for r in mt._queue_plan(self.ctx, self.ctx.profile_dir, scan=live, official_loader=loader)["todo"]]))
        (queue / "out/00001.json").write_text(json.dumps({qf: "不應覆寫已存在譯文。", qd: qdz}, ensure_ascii=False), encoding="utf-8")
        imp = mt.import_translation_answers(self.ctx, queue, scan=live, official_loader=loader, report=lambda _: None)
        lrn = tr.load_dictionary(self.ctx.profile_dir / mt.LEARNED_FILE)
        ref = self.fill(lrn, live)
        aft = tr.scan_profile(self.ctx, extra=[(Path(ref["files"][0]["path"]).name, ref["files"][0]["path"])])
        self.assertEqual(((1, 1, 0, 0, 0), (qfz, qdz), (2, [q_plug]), ([], 0)),
                         ((imp["accepted"], imp["covered"], imp["gone"], imp["malformed"], imp["rejected"]), (lrn[qf], lrn[qd]), (ref["strings"], tr.plugin_header(Path(ref["files"][0]["path"]))["masters"]), (aft.gaps, aft.report["overall"]["untranslated"])))
        src_cell = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("World"))]) + group(U32(0x800), record("CELL", 0x801, [sub("FULL", z("Room"))]) + group(U32(0x801), group(U32(0x801), record("REFR", 0x802, [sub("FULL", z("Marker"))]), 8), 6), 1))])
        self.mod("Original", {"Original.esp": src_cell})
        self.profile(["Original"], ["Original.esp"])
        fc = self.fill({"Room": "房間"})
        self.assertEqual((2, 1), (fc["records"], fc["strings"]))
        self._install_fill(fc, ["Original"], ["Original.esp"])
        sc_c = tr.scan_profile(self.ctx)
        reb_c = self.fill({"Room": "房間", "Marker": "標記"}, sc_c)
        ref_c = tr.scan_profile(self.ctx, extra=[(Path(reb_c["files"][0]["path"]).name, reb_c["files"][0]["path"])])
        self.assertEqual(("Original", self.mo2 / "mods/Original/Original.esp", True, (2, ["Original.esp"], []), ({"World"}, 2)),
                         (next(g["mod"] for g in sc_c.gaps if g["text"] == "Marker"), sc_c.fill_record_winners[("original.esp", 0x801)], "Room" in {g["text"] for g in sc_c.refill_gaps},
                          (reb_c["strings"], tr.plugin_header(Path(reb_c["files"][0]["path"]))["masters"], reb_c["skipped"]["records"]), ({g["text"] for g in ref_c.gaps}, ref_c.report["overall"]["CHT"])))
        ghost = "The abandoned silver monument shines."
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(ghost))]))], masters=["NotInstalled.esp"])})
        self.profile([tr.FILL_MOD], [tr.FILL_NAME])
        sc_o = tr.scan_profile(self.ctx)
        self.assertEqual(([], [], 1, {}, []), (sc_o.gaps, sc_o.refill_gaps, sc_o.report["overall"]["unresolved"], tr.harvest_dictionary(sc_o)["entries"], self.fill({ghost: "被遺棄的銀色紀念碑閃耀。"}, sc_o)["files"]))
        hf = "The gentle amber flower glows."
        hd = "A silver leaf falls slowly."
        htr = {hf: "溫柔琥珀色花朵發光。", hd: "銀色葉片緩緩飄落。"}
        self.mod("Herbs", {"Herbs.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(7))]) + record("WEAP", 0x801, [sub("FULL", U32(8))]))], localized=True), "Strings/Herbs_english.STRINGS": strings_file([(7, hf), (8, hd)])})
        self.profile(["Herbs"], ["Herbs.esp"])
        hprev = self.fill({hf: htr[hf]})
        self.assertEqual(([], 1), (hprev["files"], hprev["strings"]))
        self._install_fill(hprev, ["Herbs"], ["Herbs.esp"])
        hcur = tr.scan_profile(self.ctx)
        href = self.fill(htr, hcur)
        newest = href["resource_files"][0]
        haft = tr.scan_profile(self.ctx, extra_resources=[(newest["relative"], newest["path"])])
        self.assertEqual((([hd], ["Herbs"], False), (0, 2, "Herbs"), {7: z(htr[hf])[:-1], 8: z(htr[hd])[:-1]}, ([], 0)),
                         (([g["text"] for g in hcur.gaps], [g["mod"] for g in hcur.gaps], hf in tr.harvest_dictionary(hcur)["entries"]), (len(href["files"]), href["strings"], newest["source_mod"]),
                          tr.parse_strings(Path(newest["path"]).read_bytes(), "strings"), (haft.gaps, haft.report["overall"]["untranslated"])))
    def test_nested_cells_malformed_records_and_edge_cases(self):
        wid = 0x800
        pid = 0x01000800
        eid = 0x801
        rid = 0x01000804
        world = record("WRLD", wid, [sub("FULL", z("World")), sub("WNAM", U32(0x900))], compress=True)
        pers = record("CELL", pid, [sub("FULL", z("Persistent cell")), sub("DATA", b"\x00\x00")])
        ext = record("CELL", eid, [sub("FULL", z("Exterior cell")), sub("XCLC", struct.pack("<ii", -33, 65))])
        room = record("CELL", rid, [sub("FULL", z("Room")), sub("DATA", b"\x01\x00")], compress=True)
        marker = lambda fid, t: record("REFR", fid, [sub("NAME", U32(0x900)), sub("XMRK", b""), sub("FULL", z(t)), sub("DATA", b"\0" * 24)])
        stamped = lambda lbl, c, k=0: (d := group(lbl, c, k))[:16] + b"\x11\x22\x33\x44\x55\x66\x77\x88" + d[24:]
        blocks = stamped(U32(4), stamped(U32(84), room + record("CELL", 0x01000805, [sub("FULL", z("Untouched room"))]), 3), 2)
        children = pers + stamped(U32(pid), stamped(U32(pid), marker(0x01000801, "Gate") + marker(0x01000806, "Untouched marker"), 8), 6)
        ext_br = ext + stamped(U32(eid), stamped(U32(eid), marker(0x01000802, "Inn"), 9) + stamped(U32(eid), marker(0x01000803, "Tower"), 10), 6)
        source = plugin_bytes([group("STAT", b"\xff" * 40), stamped(b"CELL", blocks), stamped(b"WRLD", world + stamped(U32(wid), children + stamped(struct.pack("<hh", 2, -2), stamped(struct.pack("<hh", 8, -5), ext_br, 5), 4), 1))], masters=["Base.esm"])
        self.mod("Base", {"Base.esm": plugin_bytes([])})
        self.mod("A", {"A.esp": source})
        self.profile(["A", "Base"], ["Base.esm", "A.esp"])
        d_map = {"Room": "房間", "Persistent cell": "固定區域", "Gate": "大門", "Inn": "旅店", "Tower": "高塔"}
        res = self.fill(d_map)
        path = Path(res["files"][0]["path"])
        data, records, groups = path.read_bytes(), {}, []
        def inspect(start, end, ancestry=()):
            cur = start
            while cur < end:
                hdr = data[cur:cur + 24]
                ln = struct.unpack_from("<I", data, cur + 4)[0]
                if hdr[:4] == b"GRUP":
                    lim = cur + ln
                    cp = ancestry + ((struct.unpack_from("<I", hdr, 12)[0], hdr[8:12]),)
                    self.assertTrue(lim <= end and hdr[16:24] == b"\x11\x22\x33\x44\x55\x66\x77\x88")
                    groups.append(cp)
                    inspect(cur + 24, lim, cp)
                else:
                    lim = cur + 24 + ln
                    fid = struct.unpack_from("<I", hdr, 12)[0]
                    self.assertNotIn(fid, records)
                    records[fid] = (ancestry, data[cur:lim])
                cur = lim
            self.assertEqual(end, cur)
        inspect(len(_tes4_len(data)), len(data))
        wp = ((0, b"WRLD"), (1, U32(wid)))
        ep = wp + ((4, struct.pack("<hh", 2, -2)), (5, struct.pack("<hh", 8, -5)))
        self.assertEqual((((0, b"CELL"), (2, U32(4)), (3, U32(84))), wp, wp + ((6, U32(pid)), (8, U32(pid))), ep, ep + ((6, U32(eid)), (9, U32(eid))), ep + ((6, U32(eid)), (10, U32(eid)))),
                         (records[rid][0], records[pid][0], records[0x01000801][0], records[eid][0], records[0x01000802][0], records[0x01000803][0]))
        self.assertEqual((world, ext, 7, 5, 7 + len(groups), ["Base.esm", "A.esp"]),
                         (records[wid][1], records[eid][1], res["records"], res["strings"], tr.plugin_header(path)["records"], tr.plugin_header(path)["masters"]))
        for fid in (0x01000801, 0x01000802, 0x01000803):
            pl = dict(iter_subrecords(records[fid][1][24:]))
            self.assertEqual((U32(0x900), b"\0" * 24), (pl[b"NAME"], pl[b"DATA"]))
        aft = tr.scan_profile(self.ctx, extra=[(path.name, path)])
        self.assertEqual((source, data, 5, {"World", "Exterior cell", "Untouched room", "Untouched marker"}),
                         ((self.ctx.mo2 / "mods/A/A.esp").read_bytes(), Path(self.fill(d_map)["files"][0]["path"]).read_bytes(), aft.report["overall"]["CHT"], {g["text"] for g in aft.gaps}))
        shutil.rmtree(self.base / "out", ignore_errors=True)
        c_rec = record("CELL", 0x801, [sub("FULL", z("Cell"))])
        m_rec = record("REFR", 0x802, [sub("FULL", z("Marker"))])
        w_rec = record("WRLD", 0x800, [sub("FULL", z("World"))])
        for bad_src in (group("WRLD", group(U32(0x800), c_rec, 1)), group("WRLD", w_rec + group(U32(0x800), c_rec + group(U32(0x999), group(U32(0x999), m_rec, 9), 6), 1)),
                        group("WRLD", w_rec + group(U32(0x800), c_rec + group(U32(0x801), group(U32(0x999), m_rec, 9), 6), 1))):
            self.mod("A", {"A.esp": plugin_bytes([bad_src])})
            self.profile(["A"], ["A.esp"])
            with self.assertRaises(ValueError): self.fill({"Cell": "區域", "Marker": "標記"})
            self.assertFalse((self.base / "out").exists())
        self.mod("L", {"L.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1))]))], localized=True), "Strings/L_english.STRINGS": strings_file([(1, "Iron Sword")])})
        self.mod("C", {"C.esp": plugin_bytes([group("CELL", group(U32(0), group(U32(0), record("CELL", 0x800, [sub("FULL", z("Iron Sword"))]), 3), 2))])})
        self.mod("N", {"N.esp": self.plugin(self.weap(0x800, FULL="No entry"))})
        self.profile(["N", "C", "L"], ["L.esp", "C.esp", "N.esp"])
        r_lc = self.fill({"Iron Sword": "鐵劍"})
        self.assertEqual((1, "鐵劍".encode(), {1: z("鐵劍")[:-1]}, {}, {}, 1),
                         (len(r_lc["files"]), tr.read_plugin_text(Path(r_lc["files"][0]["path"]))["texts"][0][5].rstrip(b"\0"),
                          tr.parse_strings((self.base / "out/Strings/L_english.STRINGS").read_bytes(), "strings"), r_lc["skipped"]["localized"], r_lc["skipped"]["unsupported_record"], r_lc["skipped"]["no_dictionary_entry"]))
        shutil.rmtree(self.base / "out")
        body = sub("FULL", z("Iron Sword")) + b"\x01"
        bad = plugin_bytes([group("WEAP", b"WEAP" + struct.pack("<IIIIHH", len(body), 0, 0x800, 0, 44, 0) + body + self.weap(0x801, FULL="Steel Sword"))])
        good = self.plugin(self.weap(0x800, FULL="Steel Sword"))
        self.mod("A", {"A.esp": bad})
        self.mod("B", {"B.esp": good})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        with self.assertRaises(tr.PluginError) as caught: self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.assertTrue(all(n in str(caught.exception) for n in ("A.esp", "00000800", str(len(_tes4_len(bad)) + 24))) and not (self.base / "out").exists())
        self.assertEqual((good, bad), ((self.mo2 / "mods/B/B.esp").read_bytes(), (self.mo2 / "mods/A/A.esp").read_bytes()))
        for last_text, is_loc in (([sub("FULL", b"\0")], False), ([], False), ([sub("FULL", U32(0))], True)):
            self.mod("A", {"A.esp": self.plugin(record("WEAP", 0x800, [sub("FULL", z("Iron Sword")), sub("DESC", z("Old description")), sub("DATA", b"\x01" * 10)]))})
            self.mod("B", {"B.esp": self.plugin(record("WEAP", 0x800, [*last_text, sub("DATA", b"\x09" * 10)]), masters=["A.esp"], localized=is_loc)})
            self.profile(["B", "A"], ["A.esp", "B.esp"])
            sc = tr.scan_profile(self.ctx)
            rf = self.fill({"Iron Sword": "鐵劍", "Old description": "舊說明"}, sc)
            self.assertTrue((sc.gaps, sc.report["overall"]["overridden"], rf["files"], rf["strings"]) == ([], 2, [], 0) and b"\x09" * 10 in (self.mo2 / "mods/B/B.esp").read_bytes())
        self.mod("A", {"A.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("World")), sub("DATA", b"\x01")]) + group(U32(0x800), record("CELL", 0x801, [sub("FULL", z("Room")), sub("DATA", b"\0")]), 1)), group("WEAP", self.weap(0x802, FULL="Steel Sword"))])})
        self.mod("B", {"B.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("DATA", b"\x09")]))], masters=["A.esp"])})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        rn = self.fill({"Room": "房間", "Steel Sword": "鋼劍"})
        p_rn = Path(rn["files"][0]["path"])
        parent_data = tr._open_plugin(p_rn, lambda mm, sz: next(dict(iter_subrecords(tr._record_body(mm, pos, end, fl)))[b"DATA"] for pos, k, fl, fm, end, _ in tr.iter_records(mm, sz, tr.read_tes4(mm, sz)["start"]) if k == b"WRLD" and fm == 0x800))
        self.assertEqual(((3, 2), {("a.esp", 0x800): "WRLD", ("a.esp", 0x801): "CELL", ("a.esp", 0x802): "WEAP"}, [], b"\x09", False),
                         ((rn["records"], rn["strings"]), tr.plugin_index(p_rn)["overrides"], rn["skipped"]["records"], parent_data, "Room" in {g["text"] for g in tr.scan_profile(self.ctx, extra=[(p_rn.name, p_rn)]).gaps}))
        raw_m = b"M\xe9tal.esm\0\0"
        hdr_b = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x800)) + sub("MAST", raw_m) + sub("DATA", b"\0" * 8)
        acc_src = b"TES4" + struct.pack("<IIIIHH", len(hdr_b), 0, 0, 0, 44, 0) + hdr_b + group("WEAP", self.weap(0x01000800, FULL="Iron Sword"))
        self.mod("M", {"Métal.esm": plugin_bytes([])})
        self.mod("A", {"Mód.esp": acc_src})
        self.profile(["A", "M"], ["Métal.esm", "Mód.esp"])
        p_acc = Path(self.fill({"Iron Sword": "鐵劍"})["files"][0]["path"])
        self.assertEqual(([raw_m, b"M\xf3d.esp\0"], {("mód.esp", 0x800): "WEAP"}, acc_src),
                         ([pl for t, pl in iter_subrecords(_tes4_len(p_acc.read_bytes())[24:]) if t == b"MAST"], tr.plugin_index(p_acc)["overrides"], (self.mo2 / "mods/A/Mód.esp").read_bytes()))
        self.mod("A", {"中文.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.mod("B", {"B.esp": self.plugin(self.weap(0x800, FULL="Steel Sword"))})
        self.profile(["B", "A"], ["中文.esp", "B.esp"])
        r_un = self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        p_un = Path(r_un["files"][0]["path"])
        self.assertEqual((["B.esp"], ["中文.esp"], ["B.esp"], "鋼劍"),
                         ([f["source"] for f in r_un["files"]], [r["plugin"] for r in r_un["skipped"]["records"]], tr.plugin_header(p_un)["masters"], tr.decode_text(tr.read_plugin_text(p_un)["texts"][0][5])))
    def _final_after_fill(self, dictionary, mods, plugins):
        res = self.fill(dictionary)
        self._install_fill(res, mods, plugins)
        with mock.patch.object(tr, "load_dictionary", lambda _p: dict(dictionary)): return res, fs.verify_final_winners(self.ctx, glyphs=None)
    def test_ui_key_overrides_pass_fill_and_final_scan(self):
        rel = "Interface/Translations/skyui_se_english.txt"
        cht = {"Back": "返回", "Magnitude": "大小", "Mask": "面具"}
        rows = lambda *v: b"\xff\xfe" + "".join(f"{k}\t{x}\r\n" for k, x in zip(("$Back", "$Backpack", "$MAGNITUDE", "$Mask", "$NAME"), v)).encode("utf-16-le")
        fixed = ["返回", "背包", "強度", "面具"]
        for source in (("返回", "返回", "大小", "麵具", "姓名"), ("Back", "Back", "Magnitude", "Mask", "姓名")):
            self.mod("UI", {rel: rows(*source), "Interface/Translations/other_english.txt": rows(*source)})
            self.profile(["UI"], [])
            res, final = self._final_after_fill(cht, ["UI"], [])
            out = {Path(r["path"]).name: list(tr.parse_translation_txt(Path(r["path"])).values()) for r in res["resource_files"]}
            self.assertEqual(({'skyui_se_english.txt': [*fixed, '姓名'], 'other_english.txt': ['返回', '返回', '大小', '面具', '姓名']}, (True, [])),
                (out, (final['ok'], final['gate_problems'])))
            fill = self.mo2 / "mods" / tr.FILL_MOD / rel
            fill.write_bytes(rows("返回", "上一步", "強度", "面具", "姓名"))
            with mock.patch.object(tr, "load_dictionary", lambda _p: dict(cht)): bad = fs.verify_final_winners(self.ctx, glyphs=None)
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE: 1 " in p for p in bad["gate_problems"]), bad["gate_problems"])
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD)
    def test_camel_case_item_names_are_english_and_other_ids_stay(self):
        items = ("CONT", "DOOR", "FURN", "MISC", "WEAP")
        ids = (("QUST", "DialogueHassan"), ("ARMO", "NetchSkin"), ("NPC_", "TestActor"), ("MGEF", "FireEffect"), ("CONT", "Test_Chest"), ("CONT", "Chest01"), ("WEAP", "zzEditorID"), ("CONT", "NPC"), ("BOOK", "TestBook"))
        recs = [(rt, "TestChest") for rt in items] + list(ids)
        self.mod("Camel", {"Camel.esp": plugin_bytes([group(rt, record(rt, 0x800 + i, [sub("EDID", z(f"Id{i}")), sub("FULL", z(name))])) for i, (rt, name) in enumerate(recs)])})
        self.profile(["Camel"], ["Camel.esp"])
        scan = tr.scan_profile(self.ctx)
        self.assertEqual(({(rt, 'TestChest', 'EN') for rt in items}, {x for x in ids if x[1] != 'NPC'}),
            ({(g['record'], g['text'], g['class']) for g in scan.gaps if g['text'] != 'NPC'},
            {(r['record'], r['text']) for r in scan.plugin_nonprose['camel.esp']}))
        self.assertGreaterEqual(fs.verify_final_winners(self.ctx, glyphs=None, scan=scan)["counts"]["english_left"], len(items))
        res, final = self._final_after_fill({"TestChest": "測試箱", "NPC": "人物", "DialogueHassan": "哈桑對話"}, ["Camel"], ["Camel.esp"])
        self.assertEqual(({'測試箱', '人物'}, (0, True, [])),
            ({tr.decode_text(t[5]) for f in res['files'] for t in tr.read_plugin_text(Path(f['path']))['texts']},
            (final['counts']['english_left'], final['ok'], final['gate_problems'])))
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1))])), group("FURN", record("FURN", 0x801, [sub("FULL", U32(2))]))], localized=True)
        self.mod("LocCamel", {"LocCamel.esp": loc, "Strings/LocCamel_english.STRINGS": strings_file([(1, "FXdustDropWEP"), (2, "WriteOnTable")])})
        self.profile(["LocCamel"], ["LocCamel.esp"])
        lscan = tr.scan_profile(self.ctx)
        self.assertEqual(([], 0),
            ([g for g in lscan.gaps if g['text'] in ('FXdustDropWEP', 'WriteOnTable')],
            fs.verify_final_winners(self.ctx, glyphs=None, scan=lscan)['counts']['english_left']))
    def test_todo_and_cht_pipeline_flows(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Repeated"), self.weap(0x802, FULL="Repeated"), self.weap(0x803, FULL="Poison"))})
        self.mod("B", {"B.esp": self.plugin(self.weap(0x900, FULL="Elsewhere"))})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        res = self.fill({"Iron Sword": "鐵劍"})
        todo = tr.cht_todo(res["scan"], res["filled"], {"Iron Sword": "鐵劍"})
        a = todo["mods"][0]
        self.assertEqual(((["A", "B"], 4, 3), (3, 2), ["Repeated", "Poison"], 2, {"surface": "plugin_text", "plugin": "A.esp", "formid": "a.esp:000801", "record": "WEAP", "subrecord": "FULL"}),
                         (([m["mod"] for m in todo["mods"]], todo["strings"], todo["unique"]), (a["strings"], a["unique"]), [e["text"] for e in a["entries"]], a["entries"][0]["count"], a["entries"][0]["context"]))
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", U32(1))]))], localized=True)
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Localized text")])})
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Rare"), self.weap(0x801, FULL="Often"), self.weap(0x802, FULL="Often"), self.weap(0x803, FULL="Known"))})
        self.mod("Skipme 1.0", {"S.esp": self.plugin(self.weap(0x900, FULL="Skipped mod text"))})
        self.profile(["Skipme 1.0", "A", "L"], ["L.esp", "A.esp", "S.esp"])
        batches = tr.todo_batches(tr.scan_profile(self.ctx), known={"Known"}, skip_mods=("Skipme",), size=2, index=tr.glossary_index({"Rare": "稀有"}))
        self.assertEqual(([["Often", "Rare"], ["Localized text"]], 2, "WEAP.FULL A.esp"), ([[i["en"] for i in b] for b in batches], batches[0][0]["count"], batches[0][0]["where"]))
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Iron Sword")])})
        self.profile(["L"], ["L.esp"])
        r_loc = self.fill({"Iron Sword": "鐵劍"})
        self.assertEqual(0, tr.cht_todo(r_loc["scan"], r_loc["filled"], {"Iron Sword": "鐵劍"})["strings"])
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Debug room"), self.weap(0x801, FULL="Old Inn"), self.weap(0x802, FULL="zzEditorID")),
                       "Interface/Translations/UI_english.txt": "\ufeff$One\tDebug room\n$Two\tOld Inn\n".encode("utf-16-le")})
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Old Inn")])})
        self.profile(["L", "A"], ["A.esp", "L.esp"])
        hand = self.base / "hand.json"
        hand.write_text('{"entries":{}}', encoding="utf-8")
        p_res = tr.cht_pipeline(self.ctx, self.base / "pipeline", hand, excluded_texts={"Debug room"})
        p_todo = json.loads((self.base / "pipeline/cht-todo.json").read_text(encoding="utf-8"))
        self.assertEqual(({"strings": 2, "unique": 1}, {"localized_strings": 1, "plugin_text": 1, "translation_txt": 1}, (3, 2), {"Old Inn"}, 1, ["Debug room"], False),
                         (p_todo["excluded"], p_todo["surfaces"], (p_todo["strings"], p_todo["unique"]), {e["text"] for m in p_todo["mods"] for e in m["entries"]},
                          p_res["coverage"]["after"]["ID"], p_res["inputs"]["excluded_texts"], p_res["inputs"] == tr.cht_pipeline_inputs(self.ctx, hand)))
        d_src = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Topic"))]) + group(U32(0x800), record("INFO", 0x801, [sub("NAM1", z("干部门"))]), 7))])
        self.mod("Base", {"A.esp": d_src})
        self.mod("Patch", {"Patch.esp": plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", U32(8))]))], masters=["A.esp"], localized=True), "Strings/Patch_english.STRINGS": strings_file([(9, "主題")])})
        self.profile(["Base", "Patch"], ["A.esp", "Patch.esp"])
        lp_res = tr.cht_pipeline(self.ctx, self.base / "lp-pipe", hand)
        lp_todo = json.loads((self.base / "lp-pipe/cht-todo.json").read_text(encoding="utf-8"))
        self.assertEqual((1, 1, 1, {"winning parent localized FULL ID 8 is unavailable": 1}, [("干部门", "CHS")], d_src),
                         (lp_res["coverage"]["before"]["CHS"], lp_res["coverage"]["after"]["CHS"], lp_res["todo"]["strings"], lp_res["fill"]["skipped"]["by_reason"],
                          [(e["text"], e["class"]) for m in lp_todo["mods"] for e in m["entries"]], (self.mo2 / "mods/Base/A.esp").read_bytes()))
        npc_plug = "NPC Appearances Local.esp"
        targets = [(0x0F1A49, "矮人高级炼金术士护手", "矮人高階煉金術士護手", 101, "矮人短稱"), (0x045BE0, "精灵高级炼金术士护手", "精靈高階煉金術士護手", 102, "精靈短稱"), (0x102D63, "翠琉璃高级毁灭护甲", "玻璃岩高階毀滅護甲", 103, "琉璃短稱")]
        npc_src = plugin_bytes([group("NPC_", b"".join(record("NPC_", fid, [sub("EDID", z(f"Npc_{i}")), sub("FULL", z(src)), sub("SHRT", U32(sid)), sub("RNAM", U32(0x00000500 + i)),
                                                                             sub("ACBS", bytes((i + 1, 2, 3, 4))), sub("ZZZZ", bytes((9, 8, 7, i)))], compress=True)
                                                       for i, (fid, src, _, sid, _) in enumerate(targets)))], localized=True)
        self.mod("NPC Data", {npc_plug: npc_src, "Strings/NPC Appearances Local_english.STRINGS": strings_file([(s, sh) for _, _, _, s, sh in targets]),
                              "Strings/NPC Appearances Local_english.DLSTRINGS": strings_file([(s, f"Wrong {s}") for _, _, _, s, _ in targets], "dlstrings")})
        self.profile(["NPC Data"], [npc_plug])
        npc_hand = self.base / "npc-hand.json"
        src_path = self.mo2 / "mods/NPC Data" / npc_plug
        npc_hand.write_text(json.dumps({"entries": {s: t for _, s, t, _, _ in targets}}), encoding="utf-8")
        def check_npc(sc, path):
            parsed = tr.read_plugin_text(path)
            self.assertEqual([], parsed["errors"])
            vals = {(oid, sr, occ): tr.decode_text(v) for _, oid, k, sr, occ, v in parsed["texts"] if k == "NPC_" and sr in ("FULL", "SHRT")}
            for fid, _, tgt, _, sh in targets:
                self.assertEqual((path, tgt, sh), (sc.record_winners[(npc_plug.casefold(), fid)], vals[(fid, "FULL", 0)], vals[(fid, "SHRT", 0)]))
        n1 = tr.cht_pipeline(self.ctx, self.base / "npc-1", npc_hand)
        n1_path = Path(n1["fill"]["files"][0]["path"])
        check_npc(n1["scan_after"], n1_path)
        self.assertEqual(((3, 0, 0, {}, False), (npc_nontext_payloads(src_path), npc_src)),
                         ((n1["coverage"]["before"]["CHS"], n1["coverage"]["after"]["CHS"], n1["todo"]["strings"], n1["fill"]["skipped"]["by_reason"], tr.plugin_header(n1_path)["localized"]), (npc_nontext_payloads(n1_path), src_path.read_bytes())))
        n1_plugins, _ = self._install_fill(n1["fill"], ["NPC Data"], [npc_plug])
        n2 = tr.cht_pipeline(self.ctx, self.base / "npc-2", npc_hand)
        n2_path = Path(n2["fill"]["files"][0]["path"])
        check_npc(n2["scan_after"], n2_path)
        self.assertEqual((n1_plugins, (0, 0, 0), (npc_nontext_payloads(src_path), npc_src)),
                         ({Path(i["path"]).name.casefold(): Path(i["path"]).read_bytes() for i in n2["fill"]["files"]}, (n2["coverage"]["before"]["CHS"], n2["coverage"]["after"]["CHS"], n2["todo"]["strings"]), (npc_nontext_payloads(n2_path), src_path.read_bytes())))
        (self.mo2 / "mods/NPC Data/Strings/NPC Appearances Local_english.STRINGS").unlink()
        bad_npc = plugin_bytes([group("NPC_", record("NPC_", 0x0F1A49, [sub("FULL", z("矮人高级炼金术士护手")), sub("SHRT", U32(77)), sub("RNAM", U32(0x01000500))]))], localized=True)
        self.mod("NPC Data", {npc_plug: bad_npc})
        self.profile(["NPC Data"], [npc_plug])
        rm = tr.cht_pipeline(self.ctx, self.base / "npc-miss", npc_hand)
        self.assertEqual((1, 1, 1, [], {"SHRT ID 77: localized resource unavailable": 1}, bad_npc),
                         (rm["coverage"]["before"]["CHS"], rm["coverage"]["after"]["CHS"], rm["todo"]["strings"], rm["fill"]["files"], rm["fill"]["skipped"]["by_reason"], src_path.read_bytes()))
        w_src = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("铁剑"))]))], localized=True)
        wh = self.base / "wh.json"
        self.mod("Weapons", {"Localized Weapon.esp": w_src})
        self.profile(["Weapons"], ["Localized Weapon.esp"])
        wh.write_text(json.dumps({"entries": {"铁剑": "鐵劍"}}), encoding="utf-8")
        rw = tr.cht_pipeline(self.ctx, self.base / "unsup-loc", wh)
        self.assertEqual((1, 1, 1, [], {"localized inline record type not audited": 1}, w_src),
                         (rw["coverage"]["before"]["CHS"], rw["coverage"]["after"]["CHS"], rw["todo"]["strings"], rw["fill"]["files"], rw["fill"]["skipped"]["by_reason"], (self.mo2 / "mods/Weapons/Localized Weapon.esp").read_bytes()))
        self.mod("Base", {"A.esp": plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("干部门"))]))])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("干部门"))]))], masters=["A.esp"])})
        self.profile([tr.FILL_MOD, "Base"], ["A.esp", tr.FILL_NAME])
        sc_cp = tr.scan_profile(self.ctx)
        self.assertEqual((1, ["干部门"], ["干部门"]), (sc_cp.report["overall"]["CHS"], [g["text"] for g in sc_cp.gaps], [g["text"] for g in sc_cp.refill_gaps]))
        stxt = "Moldy Troll Fat"
        ttxt = "發霉的巨魔脂肪"
        self.assertEqual(("CHT", "CHT"), (tr.classify_source(ttxt), tr.classify(ttxt)))
        self.mod("Base", {"Base.esp": self.plugin(self.weap(0x800, FULL=stxt))})
        self.profile(["Base"], ["Base.esp"])
        hand.write_text(json.dumps({"entries": {stxt: ttxt}}), encoding="utf-8")
        p1 = tr.cht_pipeline(self.ctx, self.base / "p1", hand)
        p1_plugs, p1_res = self._install_fill(p1["fill"], ["Base"], ["Base.esp"])
        p2 = tr.cht_pipeline(self.ctx, self.base / "p2", hand)
        self.assertEqual((0, 0, p1_plugs, p1_res),
                         (p1["coverage"]["after"]["CHS"], p2["coverage"]["after"]["CHS"],
                          {Path(i["path"]).name.casefold(): Path(i["path"]).read_bytes() for i in p2["fill"]["files"]},
                          {i["relative"].casefold(): Path(i["path"]).read_bytes() for i in p2["fill"]["resource_files"]}))
        self.mod("Base", {"Same.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Todo me"))})
        self.mod("T", {"Same.esp": self.plugin(self.weap(0x800, FULL="鐵劍"))})
        self.mod("Only", {"Only.esp": self.plugin(self.weap(0x900, FULL="Iron Sword"))})
        self.profile(["Base", "Only", "T"], ["Same.esp", "Only.esp"])
        hand.write_text(json.dumps({"entries": {"Todo me": "待辦"}}), encoding="utf-8")
        out_p = self.base / "final-pipe"
        summ = tr.cht_pipeline(self.ctx, out_p, hand)
        self.assertTrue(all((out_p / fn).is_file() for fn in ("cht-fit.json", "cht-dictionary-harvested.json", "cht-fill-summary.json", "cht-todo.json")))
        self.assertEqual(((1, 1, 2), (0.0, 100.0), 0, 2, summ["coverage"]),
                         ((summ["dictionary"]["hand"], summ["dictionary"]["harvested"], summ["dictionary"]["merged"]),
                          (summ["coverage"]["before"]["percent_cht"], summ["coverage"]["after"]["percent_cht"]),
                          summ["todo"]["strings"], len(summ["fill"]["files"]), json.loads((out_p / "cht-fill-summary.json").read_text(encoding="utf-8"))["coverage"]))
    def test_corrupted_strings_repair_and_vanilla_preservation(self):
        raw_table = lambda rows, kind="strings": tr._build_strings_table([(sid, tr._encode_strings_entry(kind, b)) for sid, b in rows])
        for bad in (b"??????????!", b"???", "??\ufffd?".encode("utf-8"), b"???\x85\x85??????"): self.assertTrue(tr._is_corrupted_string(bad), bad)
        for ok in (b"What?? Really?", "真正的諾德人永不退縮！".encode("utf-8"), b"?", b""): self.assertFalse(tr._is_corrupted_string(ok), ok)
        il_corrupt = raw_table([ (0x00021E, b"??????????!"),
            (0x0001B9, b"???\x85\x85??????"), (0x01050C, "??\ufffd?".encode("utf-8")),
            (0x000300, b"????????"), (0x000301, b"???"),
            (0x000999, b"???"), (0x000998, b"???"),
            (0x000997, b"What?? Really?"), ], "ilstrings")
        en_map = { 0x00021E: b"True Nords never back down!",
            0x0001B9: b"Is there... something I can do for you?", 0x01050C: b"\xc3\xa1 \xc3\xa9",
            0x000300: b"Iron Sword", 0x000301: b"Worship the Daedra",
            0x000999: b"???", }
        cn_map = { 0x00021E: "真正的诺德人永不退缩！".encode("utf-8"),
            0x0001B9: "有什么……可以效劳的？".encode("utf-8"),
            0x01050C: "．．．".encode("utf-8"), 0x000300: "铁剑".encode("utf-8"),
            0x000301: "崇拜魔族".encode("utf-8"),
            0x000999: "？？？".encode("utf-8"),
            0x000998: "不該蓋過".encode("utf-8"),
        }
        repaired_raw, repaired = tr.repair_corrupted_strings(il_corrupt, "ilstrings", {"Iron Sword": "鐵製長劍"}, cn_map, en_map)
        parsed = tr.parse_strings(repaired_raw, "ilstrings")
        self.assertEqual({
            0x00021E: "真正的諾德人永不退縮！",
            0x0001B9: "有什麼……可以效勞的？",
            0x01050C: "．．．",
            0x000300: "鐵製長劍",
            0x000301: "崇拜魔神",
        }, repaired)
        self.assertEqual((b"???", b"???", b"What?? Really?"), (parsed[0x000999], parsed[0x000998], parsed[0x000997]))
        for v in parsed.values(): self.assertNotIn("\ufffd", v.decode("utf-8"))
        sky_il_cn = raw_table([(0x00021E, cn_map[0x00021E]), (0x0001B9, cn_map[0x0001B9]), (0x000999, cn_map[0x000999])], "ilstrings")
        sky_il_en = raw_table([(0x00021E, en_map[0x00021E]), (0x0001B9, en_map[0x0001B9]), (0x000999, en_map[0x000999])], "ilstrings")
        sky_st_cn = raw_table([(0x01050C, cn_map[0x01050C])], "strings")
        sky_st_en = raw_table([(0x01050C, en_map[0x01050C])], "strings")
        dg_st_cn = raw_table([(0x000401, "黎明守卫".encode("utf-8"))], "strings")
        dg_st_en = raw_table([(0x000401, b"Dawnguard")], "strings")
        (self.game / "Data" / "Skyrim - Interface.bsa").write_bytes(bsa_file({
            "strings/skyrim_chinese.ilstrings": sky_il_cn,
            "strings/skyrim_english.ilstrings": sky_il_en,
            "strings/skyrim_chinese.strings": sky_st_cn,
            "strings/skyrim_english.strings": sky_st_en,
            "strings/dawnguard_chinese.strings": dg_st_cn,
            "strings/dawnguard_english.strings": dg_st_en,
        }, version=105, compressed=True))
        sky_esp = plugin_bytes([group("DIAL", group(U32(0x800), record("INFO", 0x801, [sub("NAM1", U32(0x00021E))]), 7)),
                                group("WEAP", record("WEAP", 0x802, [sub("FULL", U32(0x01050C))]))], localized=True)
        dg_esp = plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("FULL", U32(0x000401))]))], localized=True)
        ap_esp = plugin_bytes([group("CELL", record("CELL", 0x820, [sub("FULL", U32(0x000501))]))], localized=True)
        self.mod("Base Game", {"Skyrim.esm": sky_esp, "Dawnguard.esm": dg_esp})
        self.mod("CHT - Base", {
            "Strings/skyrim_english.ilstrings": raw_table([(0x00021E, b"??????????!"), (0x0001B9, b"???\x85\x85??????"), (0x000999, b"???")], "ilstrings"),
            "Strings/skyrim_english.strings": raw_table([(0x01050C, "??\ufffd?".encode("utf-8"))], "strings"),
            "Strings/dawnguard_english.strings": raw_table([(0x000401, b"?????")], "strings"),
        })
        self.mod("Alternate Perspective", {
            "AlternatePerspective.esp": ap_esp,
            "Strings/AlternatePerspective_english.STRINGS": raw_table([(0x000501, b"???")], "strings"),
        })
        self.profile(["Base Game", "CHT - Base", "Alternate Perspective"], ["Skyrim.esm", "Dawnguard.esm", "AlternatePerspective.esp"])
        sc = tr.scan_profile(self.ctx)
        self.assertEqual(self.ctx.game, sc.game)
        cache = {}
        with mock.patch.object(tr._archives, "bsa_inventory", wraps=tr._archives.bsa_inventory) as inv_spy:
            c1, e1 = tr._official_bsa_strings(self.game, "skyrim", "ilstrings", cache)
            c2, e2 = tr._official_bsa_strings(self.game, "skyrim", "ilstrings", cache)
            tr._official_bsa_strings(self.game, "skyrim", "strings", cache)
            self.assertEqual((({}, {}), 1, (c1, e1)), (tr._official_bsa_strings(self.game, "alternateperspective", "strings", cache), inv_spy.call_count, (c2, e2)))
        empty_hand = self.base / "empty-hand.json"
        empty_hand.write_text('{"entries": {}}', encoding="utf-8")
        p1 = tr.cht_pipeline(self.ctx, self.base / "repair-pipe", empty_hand)
        emitted = {r["relative"]: Path(r["path"]).read_bytes() for r in p1["fill"]["resource_files"]}
        self.assertEqual({"Strings/skyrim_english.ilstrings", "Strings/skyrim_english.strings", "Strings/dawnguard_english.strings"}, set(emitted))
        il_out = tr.parse_strings(emitted["Strings/skyrim_english.ilstrings"], "ilstrings")
        st_out = tr.parse_strings(emitted["Strings/skyrim_english.strings"], "strings")
        dg_out = tr.parse_strings(emitted["Strings/dawnguard_english.strings"], "strings")
        self.assertEqual(("真正的諾德人永不退縮！".encode("utf-8"), "有什麼……可以效勞的？".encode("utf-8"), b"???", "．．．".encode("utf-8"), "暮光守衛".encode("utf-8")),
                         (il_out[0x00021E], il_out[0x0001B9], il_out[0x000999], st_out[0x01050C], dg_out[0x000401]))
        for blob, kind in ((emitted["Strings/skyrim_english.ilstrings"], "ilstrings"), (emitted["Strings/skyrim_english.strings"], "strings"), (emitted["Strings/dawnguard_english.strings"], "strings")):
            for v in tr.parse_strings(blob, kind).values(): self.assertNotIn("\ufffd", v.decode("utf-8"))
        self._install_fill(p1["fill"], ["Base Game", "CHT - Base", "Alternate Perspective"], ["Skyrim.esm", "Dawnguard.esm", "AlternatePerspective.esp"])
        p2 = tr.cht_pipeline(self.ctx, self.base / "repair-pipe-2", empty_hand)
        self.assertEqual(emitted, {r["relative"]: Path(r["path"]).read_bytes() for r in p2["fill"]["resource_files"]})
