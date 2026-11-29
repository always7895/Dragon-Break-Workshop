import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from fixture import FakeMO2, modops
import modops_translate as tr
from modops_conflicts import iter_subrecords

EN, CHT_TEXT, CHS_TEXT = "Iron Sword", "鐵劍", "铁剑"


def sub(kind, data):
    return kind.encode() + struct.pack("<H", len(data)) + data


def z(text):
    return text.encode("utf-8") + b"\0"


def record(kind, form_id, subs, flags=0, compress=False):
    body = b"".join(subs)
    if compress:
        body = struct.pack("<I", len(body)) + zlib.compress(body)
        flags |= 0x00040000
    return kind.encode() + struct.pack("<IIIIHH", len(body), flags, form_id, 0, 44, 0) + body


def group(label, content, group_type=0):
    label = label if isinstance(label, bytes) else label.encode()
    return b"GRUP" + struct.pack("<I", 24 + len(content)) + label + struct.pack("<IHHHH", group_type, 0, 0, 0, 0) + content


def plugin_bytes(groups, masters=(), localized=False):
    header = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x800))
    for master in masters:
        header += sub("MAST", master.encode() + b"\0") + sub("DATA", b"\0" * 8)
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(header), 0x80 if localized else 0, 0, 0, 44, 0) + header
    return tes4 + b"".join(groups)


def strings_file(entries, kind="strings"):
    directory, data = b"", b""
    for sid, text in entries:
        directory += struct.pack("<II", sid, len(data))
        raw = z(text)
        data += raw if kind == "strings" else struct.pack("<I", len(raw)) + raw
    return struct.pack("<II", len(entries), len(data)) + directory + data


def bsa_file(resources, version=105, compressed=False, embedded=False):
    """Small real BSA directory with literal-only LZ4 (105) or zlib (104) payloads."""
    folders = {}
    for relative, raw in resources.items():
        folder, name = relative.rsplit("/", 1)
        folders.setdefault(folder, []).append((name, raw))
    names = b"".join(name.encode() + b"\0" for rows in folders.values() for name, _ in rows)
    directory_size = sum(1 + len(folder.encode()) + 1 + 16 * len(rows) for folder, rows in folders.items())
    offset = 36 + len(folders) * (24 if version == 105 else 16) + directory_size + len(names)
    directory, payload, records = bytearray(), bytearray(), bytearray()
    for folder, rows in folders.items():
        folder_offset = 36 + len(folders) * (24 if version == 105 else 16) + len(directory)
        records.extend(struct.pack("<QIIQ", 0, len(rows), 0, folder_offset + len(names))
                       if version == 105 else struct.pack("<QII", 0, len(rows), folder_offset + len(names)))
        encoded_folder = folder.encode() + b"\0"
        directory.extend(bytes([len(encoded_folder)]) + encoded_folder)
        for name, raw in rows:
            data = raw
            if compressed:
                length = len(raw)
                if version == 105:
                    remainder = length - 15
                    extension = b"\xff" * (remainder // 255) + bytes([remainder % 255]) if length >= 15 else b""
                    packed = bytes([min(length, 15) << 4]) + extension + raw
                else:
                    packed = zlib.compress(raw)
                data = struct.pack("<I", length) + packed
            if embedded:
                full_name = (folder + "/" + name).encode()
                data = bytes([len(full_name)]) + full_name + data
            directory.extend(struct.pack("<QII", 0, len(data), offset + len(payload)))
            payload.extend(data)
    flags = 3 | (4 if compressed else 0) | (0x100 if embedded else 0)
    header = struct.pack("<4s8I", b"BSA\0", version, 36, flags, len(folders), len(resources),
                         sum(len(f.encode()) + 1 for f in folders), len(names), 0)
    return header + records + directory + names + payload


def npc_nontext_payloads(path):
    """Inspect decompressed NPC records and retain every non-text payload."""
    def collect(mm, size):
        header = tr.read_tes4(mm, size)
        result = {}
        for row, _path in tr._record_paths(mm, size, header["start"]):
            pos, kind, flags, form_id, end, _dial = row
            if kind != b"NPC_":
                continue
            body = tr._record_body(mm, pos, end, flags)
            result[form_id & 0xFFFFFF] = [
                (tag, payload) for tag, payload in iter_subrecords(body)
                if tag not in (b"FULL", b"SHRT")]
        return result
    return tr._open_plugin(path, collect)


class GlossaryCaseVariantsSmoke(unittest.TestCase):
    def test_all_approved_spellings_share_one_term_key(self):
        variants = {
            "AETHERIUM": "神光水晶", "Aetherium": "神光水晶",
            "STALHRIM": "魔冰", "Stalhrim": "魔冰",
            "SOUL GEMS": "靈魂石", "Soul Gems": "靈魂石",
            "ARMOR": "護甲", "Armor": "護甲",
            "SHOUTS": "龍吼", "Shouts": "龍吼",
            "WHITE": "白色", "White": "白色",
            "CREATIONS": "創作內容", "Creations": "創作內容",
            "MISCELLANEOUS": "雜項", "Miscellaneous": "雜項",
            "QUICKSAVE": "快速儲存", "Quicksave": "快速儲存",
            "Call Of The Wild": "野性呼喚",
            "Call of the Wild": "野性呼喚",
            "Wall of Flames": "火焰之牆",
            "Wall Of Flames": "火焰之牆",
        }
        index = tr.glossary_index(variants)
        self.assertEqual(11, len(index))
        self.assertEqual(
            ["AETHERIUM", "Aetherium"], index.forms["aetherium"])
        self.assertEqual(
            [["Aetherium", "神光水晶"]],
            tr.glossary_hits("forged from Aetherium", index))
        self.assertEqual(
            [["AETHERIUM", "神光水晶"]],
            tr.glossary_hits("FORGED FROM AETHERIUM", index))
        self.assertEqual([], tr.glossary_hits("a aetherium shard", index))
        for term, display in (
                ("STALHRIM", "Stalhrim"), ("SOUL GEMS", "Soul Gems"),
                ("ARMOR", "Armor"), ("SHOUTS", "Shouts"),
                ("WHITE", "White"), ("CREATIONS", "Creations"),
                ("MISCELLANEOUS", "Miscellaneous"),
                ("QUICKSAVE", "Quicksave"),
                ("Call Of The Wild", "Call of the Wild"),
                ("Wall of Flames", "Wall Of Flames")):
            with self.subTest(term=term, display=display):
                actual = tr.glossary_hits(f"Inspect {display} now.", index)
                self.assertEqual(
                    [[display, variants[display]]], actual)
                self.assertTrue(
                    tr.glossary_term_occurs(
                        f"Inspect {display} now.", term,
                        index.forms[" ".join(
                            word.casefold() for word in tr._WORD.findall(term))]))
        # Two spellings of the same term never produce duplicate hints.
        self.assertEqual(1, len(tr.glossary_hits(
            "Aetherium with AETHERIUM", index)))
        self.assertEqual([], tr.glossary_hits(
            "Call <tag> of the Wild", index))
        self.assertEqual([], tr.glossary_hits(
            "Call [tag] of the Wild", index))

    def test_conflicting_translation_variants_still_fail_closed(self):
        index = tr.glossary_index({
            "AETHERIUM": "神光水晶",
            "Aetherium": "另一個中文譯名",
            "East Empire Company": "東帝國公司"})
        self.assertNotIn("aetherium", index)
        self.assertNotIn("aetherium", index.forms)
        self.assertEqual(
            [["East Empire Company", "東帝國公司"]],
            tr.glossary_hits("Meet East Empire Company representatives.", index))


class LearnedGlossaryPolicySmoke(unittest.TestCase):
    def test_s1_official_support_and_core_fallback(self):
        official = {
            "Black": "黑色", "Imperial": "帝國人",
            "Optional": "其它可選材料", "Khajiit": "虎人",
            "Tamriel": "泰姆瑞爾大陸", "Skyrim": "天際省",
            "Magicka": "法力", "Kynesgrove": "凱娜之林"}
        reviewed = {"Reviewed Hand": "人工定稿",
                    "Reviewed Override": "審核定稿"}
        index = tr.glossary_index({**official, **reviewed})
        corpus = dict(official)
        for i in range(5):
            suffix = chr(97 + i)
            corpus[f"The Black banner {suffix} is visible."] = (
                "黑色旗幟可見。" if i == 0 else "旗幟已出現。")
            corpus[f"Imperial guards near the city {suffix}."] = "城外有警衛。"
            corpus[f"Optional chapter {suffix} is available."] = "可自行選擇章節。"
            corpus[f"Khajiit traders visit market {suffix}."] = "虎人商人來訪。"
            corpus[f"Tamriel stories from chapter {suffix}."] = "泰姆瑞爾的故事。"
            corpus[f"Skyrim history in chapter {suffix}."] = "天際省的歷史。"
            corpus[f"Magicka research in chapter {suffix}."] = (
                "法力研究成果。" if i < 4 else "研究成果。")
            corpus[f"Kynesgrove notes from chapter {suffix}."] = (
                "凱娜之林記錄。" if i < 4 else "記錄。")
        supported, evidence = tr.glossary_supported_keys(
            index, corpus, authoritative_keys=reviewed,
            official_keys=official,
            case_counts={"black": [158, 399],
                         "imperial": [33, 839],
                         "optional": [0, 69],
                         "khajiit": [3, 150],
                         "tamriel": [0, 449],
                         "skyrim": [1, 1242]})
        self.assertFalse({"black", "imperial", "optional"} & supported)
        self.assertTrue({"khajiit", "tamriel", "skyrim", "magicka",
                         "kynesgrove", "reviewed hand",
                         "reviewed override"} <= supported)
        self.assertEqual(
            "泰姆瑞爾", evidence["enforced_values"]["tamriel"])
        self.assertEqual("combined-core", evidence["basis"]["tamriel"])
        self.assertEqual((5, 1),
                         (evidence["total"]["black"],
                          evidence["agree"]["black"]))
        self.assertEqual((5, 4),
                         (evidence["total"]["magicka"],
                          evidence["agree"]["magicka"]))
        filtered = tr.glossary_filter_supported(
            index, supported, evidence["enforced_values"])
        self.assertEqual([], tr.glossary_hits(
            "A Black banner hangs beside Imperial guards.", filtered))
        self.assertEqual(
            [["Khajiit", "虎人"], ["Skyrim", "天際省"],
             ["Tamriel", "泰姆瑞爾"]],
            tr.glossary_hits("Khajiit traders visit Skyrim and Tamriel.",
                             filtered))

    def test_v1_official_only_value_support_overrides_bad_harvested(self):
        official = {"Khajiit": "虎人", "Argonian": "亞龍人",
                    "Tamriel": "泰姆瑞爾大陸"}
        for i in range(5):
            c = chr(97 + i)
            official[f"Khajiit official report section {c}."] = "虎人發出公告。"
            official[f"Argonian official report section {c}."] = "亞龍人發出公告。"
            official[f"Tamriel official history section {c}."] = "泰姆瑞爾的歷史。"
        all_pairs = dict(official)
        for i in range(12):
            c = str(i)
            all_pairs[f"Khajiit harvested rumor {c}."] = "旅人在路上。"
            all_pairs[f"Argonian harvested rumor {c}."] = "旅人在路上。"
            all_pairs[f"Tamriel harvested rumor {c}."] = "大陸的故事。"
        index = tr.glossary_index({
            "Khajiit": "虎人", "Argonian": "亞龍人",
            "Tamriel": "泰姆瑞爾大陸"})
        supported, evidence = tr.glossary_supported_keys(
            index, all_pairs, official_keys=official)
        self.assertEqual({"khajiit", "argonian", "tamriel"}, supported)
        self.assertEqual("official-full", evidence["basis"]["khajiit"])
        self.assertEqual("official-full", evidence["basis"]["argonian"])
        self.assertEqual("official-core", evidence["basis"]["tamriel"])
        self.assertEqual("泰姆瑞爾", evidence["enforced_values"]["tamriel"])
        self.assertEqual(5, evidence["official_total"]["tamriel"])
        self.assertEqual(0, evidence["official_agree"].get("tamriel", 0))
        selected = tr.glossary_filter_supported(
            index, supported, evidence["enforced_values"])
        self.assertEqual([["Tamriel", "泰姆瑞爾"]],
                         tr.glossary_hits("History of Tamriel.", selected))

    def test_v2_v3_v4_reviewed_values_need_support_or_no_evidence(self):
        reviewed = {"Alchemy": "鍊金術", "Imperial": "帝國人",
                    "Shock": "電擊", "Smithing": "鐵匠",
                    "Conjuration": "召喚系", "Altrius": "艾爾崔斯"}
        corpus = dict(reviewed)
        for i in range(5):
            c = chr(97 + i)
            corpus[f"Alchemy codex volume {c}."] = "鍊金資料。"
            corpus[f"Imperial guard patrol {c}."] = "守衛巡邏。"
            corpus[f"Shock staff volume {c}."] = "閃電法杖。"
            corpus[f"Smithing handbook {c}."] = "鍛造手冊。"
            corpus[f"Conjuration scroll {c}."] = "召喚卷軸。"
        corpus["Alchemy-Tome is written in ink."] = "鍊金書。"
        corpus["Read [Alchemy] the report."] = "鍊金報告。"
        index = tr.glossary_index(reviewed)
        supported, evidence = tr.glossary_supported_keys(
            index, corpus, authoritative_keys=reviewed)
        self.assertEqual({"alchemy", "conjuration", "altrius"}, supported)
        self.assertEqual("鍊金", evidence["enforced_values"]["alchemy"])
        self.assertEqual("召喚", evidence["enforced_values"]["conjuration"])
        self.assertEqual("艾爾崔斯", evidence["enforced_values"]["altrius"])
        self.assertEqual("reviewed-no-evidence", evidence["basis"]["altrius"])
        self.assertEqual(5, evidence["total"]["alchemy"])
        selected = tr.glossary_filter_supported(
            index, supported, evidence["enforced_values"])
        self.assertEqual([["Alchemy", "鍊金"]],
                         tr.glossary_hits("Alchemy masters gather.", selected))
        self.assertEqual([], tr.glossary_hits(
            "Imperial Shock Smithing masters gather.", selected))

    def test_s2_model_learned_pairs_cannot_create_own_evidence(self):
        # Only the first 4 source pairs are in independent harvested data.
        static_pairs = {
            "Auri": "悠璃", "Black Marsh": "黑沼死池術",
            "Auri gives a letter.": "悠璃帶來信件。",
            "Auri listens to you.": "悠璃聆聽。",
            "Auri returns tomorrow.": "悠璃明天回來。",
            "Black Marsh appears on the map.": "地圖顯示黑沼。"}
        index = tr.glossary_index(
            {"Auri": "悠璃", "Black Marsh": "黑沼死池術"})
        static_support, baseline = tr.glossary_supported_keys(
            index, static_pairs)
        self.assertIn("auri", static_support)
        self.assertNotIn("black marsh", static_support)
        # A model can add as many mistaken examples as it wants, but none
        # are counted in official+harvested evidence.
        learned = {
            f"The Black Marsh item {chr(97+i)}.": "黑沼死池術"
            for i in range(30)}
        learned.update({"Auri": "錯誤名字"})
        self.assertEqual(static_support,
                         tr.glossary_supported_keys(index, static_pairs)[0])
        self.assertEqual(baseline,
                         tr.glossary_supported_keys(index, static_pairs)[1])
        self.assertNotIn("black marsh", static_support)
        self.assertEqual(30, len([key for key in learned
                                  if key.startswith("The Black Marsh")]))

    def test_s3_support_cache_content_bound_and_copy_safe(self):
        from unittest import mock
        glossary = tr.glossary_index({"Auri": "悠璃",
                                      "Khajiit": "虎人"})
        corpus = {"Auri": "悠璃", "Khajiit": "虎人",
                  "Auri reports from city.": "悠璃回報。",
                  "Auri finds treasure.": "悠璃找到寶物。",
                  "Auri travels north.": "悠璃往北。",
                  "Khajiit merchants trade.": "虎人商人交易。",
                  "Khajiit guards patrol.": "虎人巡邏。",
                  "Khajiit travelers rest.": "虎人旅人休息。"}
        kwargs = {"official_keys": ("Khajiit",)}
        first, evidence = tr.glossary_supported_keys(
            glossary, corpus, **kwargs)
        self.assertIn("auri", first)
        self.assertIn("khajiit", first)
        self.assertEqual(1, len(tr._GLOSSARY_SUPPORT_CACHE))
        evidence["total"]["auri"] = 999
        evidence["enforced_values"]["auri"] = "錯誤譯名"
        # A repeat with identical corpus must hit the cache before scanning.
        with mock.patch.object(tr, "_glossary_visible_segments",
                               side_effect=AssertionError("recomputed")):
            second, restored = tr.glossary_supported_keys(
                glossary, dict(corpus), **kwargs)
        self.assertEqual(first, second)
        self.assertEqual(3, restored["total"]["auri"])
        self.assertEqual("悠璃", restored["enforced_values"]["auri"])
        # Source content changed: cache misses and the new evidence is read.
        altered = dict(corpus)
        altered["Auri travels north."] = "有人往北。"
        third, changed = tr.glossary_supported_keys(
            glossary, altered, **kwargs)
        self.assertEqual(3, changed["total"]["auri"])
        self.assertEqual(2, changed["agree"]["auri"])
        self.assertEqual(1, len(tr._GLOSSARY_SUPPORT_CACHE))

    def test_s3_official_partition_change_invalidates_static_cache(self):
        index = tr.glossary_index({"Khajiit": "虎人"})
        official = {"Khajiit": "虎人"}
        for i in range(5):
            official[f"Khajiit official notice {i}."] = "虎人公告。"
        static = dict(official)
        for i in range(12):
            static[f"Khajiit harvested note {i}."] = "有旅人。"
        valid, initial = tr.glossary_supported_keys(
            index, static, official_keys=official)
        self.assertIn("khajiit", valid)
        self.assertEqual("official-full", initial["basis"]["khajiit"])
        # Identical merged pairs but a changed official/harvested partition
        # must miss the digest cache and drop the weak combined agreement.
        invalid, changed = tr.glossary_supported_keys(
            index, static, official_keys={"Khajiit": "虎人"})
        self.assertNotIn("khajiit", invalid)
        self.assertEqual(5, changed["agree"]["khajiit"])
        self.assertEqual(17, changed["total"]["khajiit"])
        self.assertEqual(1, len(tr._GLOSSARY_SUPPORT_CACHE))

    def test_l1_corpus_consistency_and_supported_names(self):
        entries = {
            "Black Marsh": "黑沼死池術", "NPC": "大家",
            "Auri": "悠璃", "Scotti": "斯科蒂",
            "Shield": "盾牌", "Zyra": "紫拉",
            "Khajiit": "虎人", "Red Mountain": "紅山"}
        index = tr.glossary_index(entries)
        corpus = dict(entries)
        for i in range(9):
            corpus[f"Auri says message {i}."] = (
                "悠璃說了這句話。" if i < 6 else "她說了這句話。")
            corpus[f"The Shield recipe {i} is found."] = (
                "盾牌配方在這裡。" if i < 5 else "配方在這裡。")
        for i in range(5):
            corpus[f"Scotti visits village {i}."] = (
                "斯科蒂抵達村莊。" if i < 4 else "旅人到達村莊。")
            corpus[f"The NPC dialog {i} is available."] = "請查看選項。"
            corpus[f"An explorer reached Black Marsh {i}."] = (
                "黑沼死池術出現。" if i == 0 else "探險家到達黑沼。")
        supported, evidence = tr.glossary_supported_keys(
            index, corpus, authoritative_keys=("Khajiit", "Red Mountain"))
        self.assertIn("khajiit", supported)
        self.assertIn("red mountain", supported)
        self.assertIn("auri", supported)
        self.assertIn("scotti", supported)
        self.assertNotIn("shield", supported)
        self.assertIn("black marsh", supported)
        self.assertEqual("黑沼", evidence["enforced_values"]["black marsh"])
        self.assertEqual("combined-core", evidence["basis"]["black marsh"])
        self.assertNotIn("npc", supported)
        self.assertNotIn("zyra", supported)
        self.assertEqual((9, 6), (
            evidence["total"]["auri"], evidence["agree"]["auri"]))
        self.assertEqual((9, 5), (
            evidence["total"]["shield"], evidence["agree"]["shield"]))
        self.assertEqual(5, evidence["total"]["black marsh"])
        filtered = tr.glossary_filter_supported(
            index, supported, evidence["enforced_values"])
        self.assertEqual(("Black Marsh", "黑沼"), filtered["black marsh"])
        self.assertEqual(
            [["Auri", "悠璃"], ["Khajiit", "虎人"]],
            tr.glossary_hits("Auri met Khajiit merchant.", filtered))
        self.assertNotIn("shield", filtered)
        self.assertNotIn("npc", filtered)
        # No glossary entry may count its own English/Chinese pair as
        # independent proof of a new proper name.
        own = tr.glossary_index({"Zyra": "紫拉"})
        self.assertNotIn("zyra", tr.glossary_supported_keys(
            own, {"Zyra": "紫拉"})[0])

    def test_l2_hyphen_compounds_and_longest_name_first(self):
        index = tr.glossary_index({
            "Black": "黑色", "Stone": "岩石",
            "Black-Briar": "黑荊", "Stone-Fire": "石焰",
            "Red": "紅色", "Red Mountain": "紅山"})
        self.assertFalse(tr.glossary_term_occurs(
            "the Black-Briar family", "Black"))
        self.assertFalse(tr.glossary_term_occurs(
            "Stone-Fire forge", "Stone"))
        self.assertFalse(tr.glossary_term_occurs(
            "near Black-Briar", "Briar"))
        self.assertEqual(
            [["Black-Briar", "黑荊"]],
            tr.glossary_hits("The Black-Briar family appears.", index))
        self.assertEqual(
            [["Stone-Fire", "石焰"]],
            tr.glossary_hits("A Stone-Fire forge is active.", index))
        self.assertEqual(
            [["Red Mountain", "紅山"]],
            tr.glossary_hits("Travel to Red Mountain now.", index))
        self.assertEqual(
            [["Red", "紅色"]],
            tr.glossary_hits("The Red banner flies.", index))

    def test_l3_protected_only_source_allows_identical_translation(self):
        for source in (
                "[Invisible]", "<Alias=Player>",
                "$PLAYER", "%s", "[Invisible] <mag> %03d"):
            with self.subTest(source=source):
                self.assertTrue(tr.protected_only_source(source))
                self.assertIsNone(tr.batch_problems(source, source))
                learned = {}
                result = tr.merge_batch(
                    [{"en": source}], {source: source}, learned)
                self.assertEqual(1, result["added"])
                self.assertEqual(source, learned[source])
        for source in ("Invisible", "Please [Invisible]", "Visible <mag>"):
            with self.subTest(unprotected=source):
                self.assertFalse(tr.protected_only_source(source))
                self.assertIsNotNone(tr.batch_problems(source, source))


class GlossarySentencePolicySmoke(unittest.TestCase):
    def test_case_exact_names_in_glossary_and_ordinary_lowercase(self):
        entries = {
            "Khajiit": "虎人", "Black": "黑色",
            "HOUSE": "房屋", "Tail": "尾巴",
            "In combat": "戰鬥中", "East Empire Company": "東帝國公司"}
        index = tr.glossary_index(entries)
        negative = (
            ("a khajiit with blue fur", "Khajiit"),
            ("a little black bird", "Black"),
            ("The pitter-patter of something in the house", "HOUSE"),
            ("a wagging tail", "Tail"),
            ("move faster in combat", "In combat"),
            ("the east empire company", "East Empire Company"),
            ("KHAJIIT trader", "Khajiit"))
        for source, term in negative:
            with self.subTest(source=source, term=term):
                self.assertFalse(tr.glossary_term_occurs(source, term))
                self.assertNotIn(term, [pair[0] for pair in
                                        tr.glossary_hits(source, index)])
        positive = (
            ("Khajiit merchant sells goods.", "Khajiit"),
            ("A Khajiit merchant sells goods.", "Khajiit"),
            ("Black Marsh", "Black"),
            ("The HOUSE stands nearby.", "HOUSE"),
            ("Tail feather belongs to a raven.", "Tail"),
            ("In combat, move slowly.", "In combat"),
            ("Meet East Empire Company traders.", "East Empire Company"))
        for source, term in positive:
            with self.subTest(source=source, term=term):
                self.assertTrue(tr.glossary_term_occurs(source, term))
                self.assertIn(term, [pair[0] for pair in
                                     tr.glossary_hits(source, index)])

    def test_glossary_ignores_tag_brackets_printf_and_cross_boundary(self):
        index = tr.glossary_index({
            "MAG": "魔法", "DUR": "持續", "Khajiit": "虎人",
            "East Empire Company": "東帝國公司", "S": "字母S",
            "Health": "生命"})
        source = "heals <mag> points of Health for <dur> seconds"
        self.assertEqual([["Health", "生命"]], tr.glossary_hits(source, index))
        for text, word in (
                ("heals <MAG> quickly", "MAG"),
                ("some [Khajiit] traders", "Khajiit"),
                ("Value %s and %1$s today", "S"),
                ("<Khajiit> is a tag", "Khajiit"),
                ("East <mag> Empire Company", "East Empire Company"),
                ("East [missing] Empire Company", "East Empire Company"),
                ("East %s Empire Company", "East Empire Company"),
                ("$Khajiit will arrive", "Khajiit"),
                ("{1} Khajiit %03d", "MAG")):
            with self.subTest(source=text, term=word):
                self.assertFalse(tr.glossary_term_occurs(text, word))
        self.assertTrue(tr.glossary_term_occurs(
            "The Khajiit dealer said %s", "Khajiit"))


    def test_k1_hand_and_override_resolve_official_ambiguity_only(self):
        values = {
            "Whiterun": "白漫", "Winterhold": "冬堡",
            "Fortify Health": "強化生命力",
            "Official Ambiguous": "第一種譯文",
            "CREDITS": "製作人員", "credits": "開發名單"}
        official_ambiguous = {
            "Whiterun": {"白漫": 12, "白漫城": 5},
            "Winterhold": {"冬堡": 6, "冬堡學院": 2},
            "Fortify Health": {"強化生命力": 7, "增加生命值": 3},
            "Official Ambiguous": {"第一種譯文": 2, "第二種譯文": 2}}
        # Before K1, all the official ambiguous keys were blocked.
        originally = tr.glossary_ambiguous_keys(values, official_ambiguous)
        self.assertTrue({"whiterun", "winterhold", "fortify health",
                         "official ambiguous", "credits"} <= originally)
        chosen = ("Whiterun", "Winterhold", "Fortify Health", "CREDITS",
                  "credits")
        adjusted = tr.glossary_ambiguous_keys(
            values, official_ambiguous, chosen_keys=chosen)
        self.assertFalse({"whiterun", "winterhold", "fortify health"} &
                         adjusted)
        # Unresolved official variants and fixed casefold collisions remain.
        self.assertTrue({"official ambiguous", "credits"} <= adjusted)
        index = tr.glossary_index(values, ambiguous_keys=adjusted)
        self.assertEqual(("Whiterun", "白漫"), index["whiterun"])
        self.assertEqual(("Winterhold", "冬堡"), index["winterhold"])
        self.assertEqual(("Fortify Health", "強化生命力"),
                         index["fortify health"])
        self.assertNotIn("official ambiguous", index)
        self.assertNotIn("credits", index)
        # R1-R3 still trump an explicit hand or override selection.
        banned = tr.glossary_index(
            {"Whiterun.": "白漫", "Winterhold": "你好啊。",
             "Font Size": "字體大小"},
            ambiguous_keys=(), mainland_terms=("字體",))
        self.assertEqual({}, banned)

    def test_r1_sentence_pairs_are_not_enforceable_names(self):
        pairs = (
            ("Friend.", "我需要一點錢。"),
            ("Thrall", "我會記在心上的。"),
            ("Fortify Armor", "管好你自己的事。"),
            ("The Skyforge", "你在這幹什麼呢？"),
            ("Probably not.", "應該吧。"),
            ("Oh really?", "石像鬼"),
            ("An alchemist", "狀況如何？"),
            ("Slen", "！（凍結吐息！）"),
        )
        for en, zh in pairs:
            with self.subTest(source=en):
                self.assertIsNone(tr.glossary_term_value(en, zh))
                self.assertEqual({}, tr.glossary_index({en: zh}))
        # Single character punctuation must not block actual multiword names.
        correct = {"East Empire Company": "東帝國公司",
                   "S'ariq": "薩里克", "Thalmor": "梭默",
                   "Falskaar": "佛斯卡"}
        self.assertEqual(set(x.casefold() for x in correct),
                         set(tr.glossary_index(correct)))

    def test_r2_conflicting_bilingual_values_and_implausible_length(self):
        official = {"Thalmor": "梭默", "THALMOR": "另一個詞義",
                    "Falskaar": "佛斯卡",
                    "East Empire Company": "東帝國公司"}
        index = tr.glossary_index(official)
        self.assertNotIn("thalmor", index)
        self.assertIn("falskaar", index)
        self.assertIn("east empire company", index)
        # Even one otherwise unambiguous key may be identified as ambiguous
        # from the separate official bilingual variants dictionary.
        index = tr.glossary_index(
            {"Thalmor": "梭默", "Falskaar": "佛斯卡"},
            ambiguous_keys={"Thalmor"})
        self.assertNotIn("thalmor", index)
        self.assertIn("falskaar", index)
        self.assertIsNone(tr.glossary_term_value(
            "S'ariq", "這是超過十字且沒有句號但不合理的人名譯法",
            mainland_terms=()))
        self.assertIsNone(tr.glossary_term_value(
            "A Short Name", "這段沒有句號但過度冗長的譯名應當受到上限排除以免產生語義錯配"))
        self.assertEqual("薩里克", tr.glossary_term_value("S'ariq", "薩里克"))

    def test_r3_mainland_form_must_not_be_enforced(self):
        entries = {"Font Size": "字體大小",
                   "East Empire Company": "東帝國公司"}
        index = tr.glossary_index(entries, mainland_terms=("字體",))
        self.assertNotIn("font size", index)
        self.assertIn("east empire company", index)
        self.assertIsNone(tr.glossary_term_value(
            "Font Size", "字體大小", mainland_terms=("字體",)))
        self.assertEqual("字型大小", tr.glossary_term_value(
            "Font Size", "字型大小", mainland_terms=("字體",)))


class ResourceFillSmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def profile(self, mods, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("".join("+" + m + "\n" for m in mods), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("".join("*" + p + "\n" for p in plugins), encoding="utf-8")

    def test_sse_bsa_cp1252_legacy_resource_filename(self):
        resource = "interface/translations/abc_english.txt"
        raw = bsa_file({resource: b"legacy text"})
        # BSA filenames use Windows ANSI. The high byte is a valid ó in
        # CP1252 and not valid as a standalone UTF-8 character.
        self.assertIn(b"abc_english.txt", raw)
        raw = raw.replace(b"abc_english.txt", b"\xf3bc_english.txt")
        archive = self.base / "legacy-names.bsa"
        archive.write_bytes(raw)
        found = tr._bsa_resources(archive)
        self.assertIn("interface/translations/óbc_english.txt", found)
        self.assertEqual(b"legacy text",
                         found["interface/translations/óbc_english.txt"].read_bytes())

    def test_sse_bsa_filename_table_padding_is_accepted_but_count_validated(self):
        relative = "interface/translations/sample_english.txt"
        payload = b"resource text"
        raw = bytearray(bsa_file({relative: payload}))
        folder = b"interface/translations\0"
        offset_at = 36 + 24 + 1 + len(folder) + 12
        original = struct.unpack_from("<I", raw, offset_at)[0]
        end = raw.index(b"sample_english.txt\0") + len(b"sample_english.txt\0")
        raw[end:end] = b"\0\0\0"
        struct.pack_into("<I", raw, offset_at, original + 3)
        struct.pack_into("<I", raw, 28, struct.unpack_from("<I", raw, 28)[0] + 3)
        archive = self.base / "padded-names.bsa"
        archive.write_bytes(raw)
        found = tr._bsa_resources(archive)
        self.assertEqual([relative], list(found))
        self.assertEqual(payload, found[relative].read_bytes())
        # Removing one counted filename terminator must remain a hard failure.
        damaged = bytearray(raw)
        damaged[end - 1] = ord("x")
        damaged[end] = ord("y")
        damaged[end + 1] = ord("z")
        damaged[end + 2] = ord("q")
        archive.write_bytes(damaged)
        with self.assertRaises(ValueError):
            tr._bsa_resources(archive)

    def test_c1_bsa_name_decoding_invalid_cp1252_gbk_and_utf8_cjk(self):
        resource = "strings/alpha_english.strings"
        archive = self.base / "strange-names.bsa"
        payload = bsa_file({resource: strings_file([(7, "Iron Sword")])})
        for replacement, decoded in (
                (b"\x90lpha_english.strings", "\x90lpha_english.strings"),
                (b"\xd6\xd0pha_english.strings", "öðpha_english.strings")):
            # Only change member-name bytes, not the table's size or structure.
            damaged = payload.replace(b"alpha_english.strings", replacement)
            archive.write_bytes(damaged)
            found = tr._bsa_resources(archive)
            self.assertEqual(1, len(found))
            self.assertEqual("strings/" + decoded, next(iter(found)))
        utf8_name = "中文_english.strings"
        archive.write_bytes(bsa_file({
            "strings/" + utf8_name: strings_file([(9, "Iron Sword")])}))
        found = tr._bsa_resources(archive)
        self.assertIn("strings/" + utf8_name, found)
        self.mod("Translations", {"中文.esp": plugin_bytes([]),
                                  "中文.bsa": bsa_file({
                                      "strings/" + utf8_name:
                                      strings_file([(9, "Iron Sword")])})})
        self.profile(["Translations"], ["中文.esp"])
        visible, runtime = tr.runtime_resources(
            self.ctx, ["Translations"], ["中文.esp"])
        self.assertIn("strings/" + utf8_name, visible)
        self.assertEqual(strings_file([(9, "Iron Sword")]),
                         visible["strings/" + utf8_name][-1][1].read_bytes())

    def test_c2_ansi_and_big5_plugin_ini_never_abort_resources(self):
        archive = bsa_file({"strings/reader_english.strings":
                            strings_file([(1, "Iron Sword")])})
        self.mod("Reader", {
            "Reader.esp": plugin_bytes([]),
            "Reader.ini": (b"; Caf\xe9 comment\n; \xa4\xa4\xa4\xe5 Big5 comment\n"
                           b"[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n"),
            "Reader - Assets.bsa": archive})
        self.profile(["Reader"], ["Reader.esp"])
        found, settings = tr.runtime_resources(self.ctx, ["Reader"], ["Reader.esp"])
        self.assertIn("strings/reader_english.strings", found)
        self.assertEqual([], settings["ini_ignored"])
        ini = self.mo2 / "mods" / "Reader" / "Reader.ini"
        ini.write_bytes(b"; \x81\x8d\x8f\x90\x9d undecodable on CP1252\n"
                        b"[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n")
        found, settings = tr.runtime_resources(self.ctx, ["Reader"], ["Reader.esp"])
        # Undecodable optional plugin INI is not trusted as an archive source.
        self.assertNotIn("strings/reader_english.strings", found)
        self.assertEqual(["UnicodeDecodeError"],
                         [row["reason"] for row in settings["ini_ignored"]])

    def test_c3_lenient_main_ini_language_and_archive_survive_junk(self):
        path = self.ctx.profile_dir / "Skyrim.ini"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("junk before section\n[General]\nsLanguage=CHINESE\n"
                        "junk invalid line\n[Archive]\n"
                        "sResourceArchiveList=Skyrim - Textures.bsa\n",
                        encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"):
            tr._runtime_settings(self.ctx)
        path.write_text("junk before section\n[General]\nsLanguage=ENGLISH\n"
                        "junk invalid line\n[Archive]\n"
                        "sResourceArchiveList=Skyrim - Textures.bsa\n",
                        encoding="utf-8")
        runtime = tr._runtime_settings(self.ctx)
        self.assertEqual("english", runtime["language"])
        self.assertEqual(["Skyrim - Textures.bsa"], runtime["configured_archives"])
        self.assertEqual([], runtime["ini_ignored"])
        custom = self.ctx.profile_dir / "SkyrimCustom.ini"
        custom.write_text("outside section garbage\n[Archive]\n"
                          "this is a stray line\n"
                          "sResourceArchiveList2=Addon.bsa\n", encoding="utf-8")
        runtime = tr._runtime_settings(self.ctx)
        self.assertIn("Addon.bsa", runtime["configured_archives"])
        self.assertIn("Skyrim - Textures.bsa", runtime["configured_archives"])

    def test_main_ini_first_key_duplicate_section_and_trailing_header_comment(self):
        main = self.ctx.profile_dir / "Skyrim.ini"
        main.parent.mkdir(parents=True, exist_ok=True)
        main.write_text(
            "[General]\nsLanguage=CHINESE\nsLanguage=ENGLISH\n"
            "[Archive] ; lists\nsResourceArchiveList=First.bsa\n"
            "sResourceArchiveList=Last.bsa\n"
            "[Archive]\nsResourceArchiveList=Again.bsa\n"
            "sResourceArchiveList2=Second.bsa\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"):
            tr._runtime_settings(self.ctx)
        main.write_text(
            "[General]\nsLanguage=ENGLISH\nsLanguage=CHINESE\n"
            "[Archive] ; lists\nsResourceArchiveList=First.bsa\n"
            "sResourceArchiveList=Last.bsa\n"
            "[Archive]\nsResourceArchiveList=Again.bsa\n"
            "sResourceArchiveList2=Second.bsa\n", encoding="utf-8")
        runtime = tr._runtime_settings(self.ctx)
        self.assertEqual("english", runtime["language"])
        self.assertEqual(["First.bsa", "Second.bsa"],
                         runtime["configured_archives"])
        # A later file remains a separate layer, and may override an
        # earlier file's first value for the same section and key.
        custom = self.ctx.profile_dir / "SkyrimCustom.ini"
        custom.write_text("[Archive]\nsResourceArchiveList=Override.bsa\n"
                          "sResourceArchiveList=Ignored.bsa\n", encoding="utf-8")
        self.assertEqual(["Override.bsa", "Second.bsa"],
                         tr._runtime_settings(self.ctx)["configured_archives"])

    def test_main_ini_section_case_ignored_like_the_engine(self):
        main = self.ctx.profile_dir / "Skyrim.ini"
        main.parent.mkdir(parents=True, exist_ok=True)
        main.write_text("[general]\nsLanguage=CHINESE\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"):
            tr._runtime_settings(self.ctx)
        main.write_text("[General]\nsLanguage=CHINESE\n[ARCHIVE]\nsResourceArchiveList=A.bsa\n",
                        encoding="utf-8")
        custom = self.ctx.profile_dir / "SkyrimCustom.ini"
        custom.write_text("[GENERAL]\nsLanguage=ENGLISH\n", encoding="utf-8")
        runtime = tr._runtime_settings(self.ctx)
        self.assertEqual("english", runtime["language"])
        self.assertEqual(["A.bsa"], runtime["configured_archives"])

    def test_skyrim_default_ini_template_only_when_main_missing(self):
        main = self.ctx.profile_dir / "Skyrim.ini"
        main.parent.mkdir(parents=True, exist_ok=True)
        template = self.game / "Skyrim_Default.ini"
        template.write_text("[General]\nsLanguage=CHINESE\n"
                            "[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n",
                            encoding="utf-8")
        main.write_text("[General]\nsLanguage=ENGLISH\n"
                        "[Archive]\nsResourceArchiveList=Active.bsa\n",
                        encoding="utf-8")
        result = tr._runtime_settings(self.ctx)
        self.assertEqual(["Active.bsa"], result["configured_archives"])
        self.assertNotIn(str(template), result["ini_inputs"])
        main.unlink()
        with self.assertRaisesRegex(ValueError, "sLanguage=ENGLISH"):
            tr._runtime_settings(self.ctx)
        template.write_text("[General]\nsLanguage=ENGLISH\n"
                            "[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n",
                            encoding="utf-8")
        result = tr._runtime_settings(self.ctx)
        self.assertEqual(["TemplateOnly.bsa"], result["configured_archives"])
        self.assertIn(str(template), result["ini_inputs"])
        # An ini_dir Skyrim.ini is active; the game template cannot
        # override or supplement it merely because the profile lacks one.
        alternate = self.base / "ini-source"
        alternate.mkdir()
        (alternate / "Skyrim.ini").write_text(
            "[General]\nsLanguage=ENGLISH\n"
            "[Archive]\nsResourceArchiveList=Alternate.bsa\n", encoding="utf-8")
        self.ctx.ini = alternate
        result = tr._runtime_settings(self.ctx)
        self.assertEqual(["Alternate.bsa"], result["configured_archives"])
        self.assertNotIn(str(template), result["ini_inputs"])

    def test_spid_headerless_ini_is_ignored_and_cht_fill_continues(self):
        """SPID's Outfit = rows must not be parsed as plugin resource INIs."""
        self.mod("SPID", {
            "Outfits.esp": plugin_bytes([
                group("WEAP", record("WEAP", 0x800,
                                     [sub("FULL", z("Iron Sword"))]))]),
            "Outfits.ini": (b"\xef\xbb\xbf; SPID distribution\n"
                             b"Outfit = 0x123 ~ Example.esp|ActorTypeNPC\n")})
        self.profile(["SPID"], ["Outfits.esp"])
        global_ini = self.ctx.profile_dir / "SkyrimCustom.ini"
        global_ini.write_bytes(
            b"\xef\xbb\xbf; headerless user SPID-style comments\nOutfit = 0x124\n")
        providers, settings = tr.runtime_resources(
            self.ctx, ["SPID"], ["Outfits.esp"])
        ignored = settings["ini_ignored"]
        self.assertEqual(1, len(ignored))
        self.assertEqual("MissingSectionHeaderError", ignored[0]["reason"])
        self.assertIn("Outfits.ini", ignored[0]["path"])
        self.assertNotIn("SkyrimCustom.ini",
                         str(settings["ini_ignored"]))
        self.assertIn(str(global_ini), settings["ini_inputs"])
        scan = tr.scan_profile(self.ctx)
        self.assertEqual(1, len(scan.runtime["ini_ignored"]))
        built = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍"},
                                  self.base / "CHT" / "ModOps - CHT Fill.esp",
                                  scan=scan)
        self.assertEqual(1, built["strings"])
        self.assertEqual(1, len(built["files"]))

    def test_txt_value_splices_preserve_bom_keys_tabs_endings_and_untouched_lines(self):
        text = "\ufeff; keep\tcomment\r\n$A\tIron Sword\n$B\t已有\t文字\r$C\t铁剑\r\n\r\n$D\tNo entry"
        raw = text.encode("utf-16-le")
        result, changed = tr.fill_translation_txt(raw, {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
        expected = text.replace("Iron Sword", CHT_TEXT).replace(CHS_TEXT, CHT_TEXT).encode("utf-16-le")
        self.assertEqual(expected, result)
        self.assertEqual({"$a": CHT_TEXT, "$c": CHT_TEXT}, changed)
        self.assertEqual((raw, {}), tr.fill_translation_txt(raw, {}))
        with self.assertRaises(ValueError):
            tr.fill_translation_txt(raw, {EN: "鐵劍\n$NEW\t鍵"})

    def test_missing_dll_key_of_quickloot_ie_is_appended_and_translated_from_the_real_dictionary(self):
        key = "$qlie_SortRule_Enchanted"
        raw = b"\xff\xfe" + "$qlie_SortRule_Gold\tGold\r\n".encode("utf-16-le")
        full = tr.add_missing_translation_keys(raw, "QuickLootIE_english.txt")
        self.assertIn(key + "\tEnchanted Items\r\n", full[2:].decode("utf-16-le"))
        self.assertEqual(full, tr.add_missing_translation_keys(full, "quicklootie_ENGLISH.txt"))   # idempotent
        self.assertEqual(raw, tr.add_missing_translation_keys(raw, "Other_english.txt"))
        no_newline = raw[:-4]    # the last line has no line ending: one is added before the key
        self.assertIn("Gold\r\n" + key, tr.add_missing_translation_keys(no_newline, "QuickLootIE_english.txt")[2:].decode("utf-16-le"))
        dictionary = json.loads((Path(__file__).resolve().parents[1] / "config" / "cht-dictionary.json")
                                .read_text(encoding="utf-8"))["entries"]
        data, changed = tr.fill_translation_txt(full, dictionary)
        self.assertEqual("附魔物品", changed[key.casefold()])
        self.assertIn(key + "\t附魔物品", data[2:].decode("utf-16-le"))

    def test_all_string_formats_rebuild_offsets_and_retain_untouched_payloads(self):
        for kind in ("strings", "dlstrings", "ilstrings"):
            with self.subTest(kind=kind):
                raw = strings_file([(9, EN), (2, "untouched"), (18, CHS_TEXT)], kind)
                result, changed = tr.fill_strings(raw, kind, {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
                self.assertEqual(strings_file([(9, CHT_TEXT), (2, "untouched"), (18, CHT_TEXT)], kind), result)
                self.assertEqual({9: CHT_TEXT, 18: CHT_TEXT}, changed)
                count, size = struct.unpack_from("<II", result)
                self.assertEqual(len(result) - 8 - count * 8, size)
                self.assertEqual({9: CHT_TEXT.encode(), 2: b"untouched", 18: CHT_TEXT.encode()},
                                 tr.parse_strings(result, kind))
                self.assertEqual((raw, {}), tr.fill_strings(raw, kind, {}))
                bad = bytearray(raw)
                struct.pack_into("<I", bad, 12, 0xffffffff)
                with self.assertRaises(ValueError):
                    tr.fill_strings(bad, kind, {})
                with self.assertRaises(ValueError):
                    tr.parse_strings(raw[:-1], kind)

    def test_localized_ids_select_their_field_table_not_the_first_id_match(self):
        groups = [group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1)),
                                                         sub("DESC", struct.pack("<I", 1))])),
                  group("DIAL", record("DIAL", 0x801, [sub("FULL", struct.pack("<I", 1))]) +
                        group(struct.pack("<I", 0x801), record("INFO", 0x802,
                              [sub("NAM1", struct.pack("<I", 1)), sub("RNAM", struct.pack("<I", 1))]), 7)),
                  group("QUST", record("QUST", 0x803, [sub("CNAM", struct.pack("<I", 1)),
                                                         sub("NNAM", struct.pack("<I", 1))])),
                  group("BOOK", record("BOOK", 0x804, [sub("CNAM", struct.pack("<I", 1))]))]
        tables = {f"strings/L_english.{k}": strings_file([(1, text)], k) for k, text in
                  [("strings", "Name"), ("dlstrings", "Description"), ("ilstrings", "Response")]}
        self.mod("L", {"L.esm": plugin_bytes(groups, localized=True), "L.bsa": bsa_file(tables, compressed=True, embedded=True)})
        self.profile(["L"], ["L.esm"])
        scan = tr.scan_profile(self.ctx)
        actual = {(g["record"], g["subrecord"]): g["text"] for g in scan.gaps}
        self.assertEqual({("WEAP", "FULL"): "Name", ("WEAP", "DESC"): "Description",
                          ("DIAL", "FULL"): "Name", ("INFO", "NAM1"): "Response",
                          ("INFO", "RNAM"): "Name", ("QUST", "CNAM"): "Description",
                          ("QUST", "NNAM"): "Name", ("BOOK", "CNAM"): "Description"}, actual)
        # A missing ID in its correct table must not resolve from another table.
        self.mod("L", {"Strings/L_english.DLSTRINGS": strings_file([], "dlstrings")})
        self.assertEqual(3, tr.scan_profile(self.ctx).report["overall"]["unresolved"])

    def test_active_bsa_order_loose_precedence_and_inactive_archives(self):
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        rel = "strings/B_english.strings"
        self.mod("High", {"A.esp": plugin_bytes([]), "A.bsa": bsa_file({rel: strings_file([(1, "First")])}),
                          "Inactive.bsa": bsa_file({rel: strings_file([(1, "Inactive")])}),
                          "B - Unloaded.bsa": bsa_file({rel: strings_file([(1, "Must not load")])})})
        self.mod("Low", {"B.esp": loc, "B.bsa": bsa_file({rel: strings_file([(1, "Second")])}, version=104, compressed=True)})
        self.profile(["High", "Low"], ["A.esp", "B.esp"])
        self.assertEqual("Second", tr.scan_profile(self.ctx).gaps[0]["text"])
        bsa = self.mo2 / "mods/Low/B.bsa"
        saved = bsa.read_bytes()
        bsa.unlink()
        self.assertEqual("First", tr.scan_profile(self.ctx).gaps[0]["text"])
        bsa.write_bytes(saved)
        self.mod("Low", {rel: strings_file([(1, "Loose wins")])})
        self.assertEqual("Loose wins", tr.scan_profile(self.ctx).gaps[0]["text"])
        overwrite = self.mo2 / "overwrite/Strings/B_english.strings"
        overwrite.parent.mkdir(parents=True)
        overwrite.write_bytes(strings_file([(1, "Overwrite wins")]))
        self.assertEqual("Overwrite wins", tr.scan_profile(self.ctx).gaps[0]["text"])
        # A plugin's own INI can explicitly load an archive with an unrelated name.
        overwrite.unlink()
        (self.mo2 / "mods/Low" / rel).unlink()
        self.mod("High", {"A.ini": b"[Archive]\nsResourceArchiveList=Inactive.bsa\n"})
        self.profile(["High", "Low"], ["B.esp", "A.esp"])
        self.assertEqual("First", tr.scan_profile(self.ctx).gaps[0]["text"])
        (self.mo2 / "mods/High/A.bsa").unlink()
        self.assertEqual("Inactive", tr.scan_profile(self.ctx).gaps[0]["text"])

    def test_resource_only_pipeline_projects_coverage_and_fingerprints_actual_inputs(self):
        rel = "strings/L_english.strings"
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        txt = "\ufeff$Name\t铁剑\r\n$Keep\t已完成\r\n".encode("utf-16-le")
        self.mod("L", {"L.esm": loc, "L.bsa": bsa_file({rel: strings_file([(1, EN)])}),
                       "Interface/Translations/UI_english.txt": txt,
                       "Interface/Translations/UI_chinese.txt": "\ufeff$Name\t不是目前文字\r\n".encode("utf-16-le")})
        self.profile(["L"], ["L.esm"])
        dictionary = self.base / "hand.json"
        dictionary.write_text(json.dumps({"entries": {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT}}), encoding="utf-8")
        before = {str(p): p.read_bytes() for p in (self.mo2 / "mods").rglob("*") if p.is_file()}
        result = tr.cht_pipeline(self.ctx, self.base / "pipeline", dictionary)
        self.assertEqual([], result["fill"]["files"])
        self.assertEqual({"plugin_text": 0, "translation_txt": 1, "localized_strings": 1}, result["fill"]["surface_strings"])
        self.assertEqual((33.33, 100.0), (result["coverage"]["before"]["percent_cht"], result["coverage"]["after"]["percent_cht"]))
        self.assertEqual(0, result["todo"]["strings"])
        self.assertEqual(before, {str(p): p.read_bytes() for p in (self.mo2 / "mods").rglob("*") if p.is_file()})
        again = tr.cht_pipeline(self.ctx, self.base / "again", dictionary)
        self.assertEqual(result["fingerprint"], again["fingerprint"])
        self.assertEqual([Path(r["path"]).read_bytes() for r in result["fill"]["resource_files"]],
                         [Path(r["path"]).read_bytes() for r in again["fill"]["resource_files"]])
        old_inputs = tr.cht_pipeline_inputs(self.ctx, dictionary)
        self.mod("L", {"L.bsa": bsa_file({rel: strings_file([(1, "Other Sword")])})})
        self.assertNotEqual(old_inputs, tr.cht_pipeline_inputs(self.ctx, dictionary))

    def test_lz4_match_frame_and_bounds(self):
        self.assertEqual(b"a" * 10, tr._lz4_decode(b"\x15a\x01\x00", 10))
        frame = b"\x04\x22\x4d\x18\x60\x40\x82" + struct.pack("<I", 0x80000003) + b"abc" + b"\0" * 4
        self.assertEqual(b"abc", tr._lz4_decode(frame, 3))
        for data, size in [(b"\x10a\0\0", 5), (b"\x15a\x01\x00", 9), (b"\xf0", 20)]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                tr._lz4_decode(data, size)


class ClassifySmoke(unittest.TestCase):
    def test_script_classes(self):
        cases = {"Iron Sword": "EN", "鐵劍": "CHT", "铁剑": "CHS", "Sword 鐵劍": "CHT",
                 "鐵劍 铁": "CHS", "<Alias=Player> %s 100": "OTHER", "$KEY": "OTHER", "": "OTHER",
                 "123 - 4": "OTHER", "Épée": "OTHER", "Hello <Alias=Player>": "EN", "龍裔": "CHT"}
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, tr.classify(text))

    def test_decode_prefers_utf8_then_big5(self):
        self.assertEqual("鐵劍", tr.decode_text("鐵劍".encode("utf-8") + b"\0junk"))
        self.assertEqual("鐵劍", tr.decode_text("鐵劍".encode("cp950")))


class TranslateSmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")

    def report(self):
        report = tr.build_report(self.ctx)
        return report, {m["mod"]: m for m in report["mods"]}

    def test_plain_plugin_collects_listed_subrecords_only_and_skips_other_groups(self):
        weap = record("WEAP", 0x800, [sub("EDID", z("IronSword")), sub("FULL", z(EN)), sub("DESC", z(CHT_TEXT)),
                                      sub("DNAM", b"\x01\x02\x03\x04")])
        armo = record("ARMO", 0x801, [sub("FULL", z(CHS_TEXT))])
        dial = group("DIAL", record("DIAL", 0x802, [sub("FULL", z("Hello"))]) +
                     group(b"\x02\x08\x00\x80", record("INFO", 0x803, [sub("NAM1", z("Welcome, traveller")),
                                                                      sub("RNAM", z("歡迎"))]), 7))
        stat = group("STAT", b"\xff" * 40)  # skipped by size: never parsed
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", weap), group("ARMO", armo), stat, dial])})
        self.profile(["A"], ["A.esp"])
        report, mods = self.report()
        totals = mods["A"]["totals"]
        self.assertEqual((2, 1, 3, 0), (totals["CHT"], totals["CHS"], totals["EN"], totals["OTHER"]))
        self.assertEqual(4, mods["A"]["untranslated"])
        samples = {(s["record"], s["subrecord"]): s for s in mods["A"]["samples"]}
        self.assertEqual({("WEAP", "FULL"), ("ARMO", "FULL"), ("DIAL", "FULL"), ("INFO", "NAM1")}, set(samples))
        self.assertEqual("a.esp:000800", samples[("WEAP", "FULL")]["formid"])
        self.assertEqual("A.esp", samples[("WEAP", "FULL")]["plugin"])
        self.assertEqual(report["overall"]["percent_cht"], 33.33)

    def test_compressed_records_are_inflated(self):
        npc = record("NPC_", 0x800, [sub("FULL", z("Bandit")), sub("SHRT", z("盜賊"))], compress=True)
        self.mod("A", {"A.esp": plugin_bytes([group("NPC_", npc)])})
        self.profile(["A"], ["A.esp"])
        _report, mods = self.report()
        self.assertEqual((1, 1), (mods["A"]["totals"]["CHT"], mods["A"]["totals"]["EN"]))

    def test_oversized_xxxx_subrecord_is_read(self):
        text = z("鐵" * 40000)
        big = b"XXXX" + struct.pack("<HI", 4, len(text)) + b"DESC" + struct.pack("<H", 0) + text
        self.mod("A", {"A.esp": plugin_bytes([group("BOOK", record("BOOK", 0x800, [big]))])})
        self.profile(["A"], ["A.esp"])
        _report, mods = self.report()
        self.assertEqual(1, mods["A"]["totals"]["CHT"])

    def test_localized_plugin_uses_runtime_english_tables_and_counts_missing_ids(self):
        weap = record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1)), sub("DESC", struct.pack("<I", 2))])
        armo = record("ARMO", 0x801, [sub("FULL", struct.pack("<I", 3)), sub("DESC", struct.pack("<I", 99))])
        book = record("BOOK", 0x802, [sub("FULL", struct.pack("<I", 0))])  # id 0 means no text
        self.mod("A", {"L.esp": plugin_bytes([group("WEAP", weap), group("ARMO", armo), group("BOOK", book)],
                                             localized=True),
                       "Strings/L_english.STRINGS": strings_file([(1, "English name"), (3, "Plain EN")]),
                       "Strings/L_english.DLSTRINGS": strings_file([(2, "English desc")], "dlstrings")})
        self.mod("T", {"Strings/L_chinese.STRINGS": strings_file([(1, "中文名稱")])})
        self.profile(["T", "A"], ["L.esp"])
        _report, mods = self.report()
        totals = mods["A"]["totals"]
        # Chinese-suffixed tables are not read with sLanguage=ENGLISH.
        self.assertEqual((0, 3, 1), (totals["CHT"], totals["EN"], totals["unresolved"]))
        self.assertEqual({"English name", "English desc", "Plain EN"},
                         {s["text"] for s in mods["A"]["samples"]})

    def test_a_later_plugin_that_overrides_the_record_decides_the_class(self):
        a = record("WEAP", 0x800, [sub("FULL", z(EN))])
        patch = record("WEAP", 0x800, [sub("FULL", z(CHT_TEXT))])  # master index 0 -> A.esp
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", a)])})
        self.mod("P", {"P.esp": plugin_bytes([group("WEAP", patch)], masters=["A.esp"])})
        self.profile(["P", "A"], ["A.esp", "P.esp"])
        report, mods = self.report()
        self.assertEqual((0, 0, 1), (mods["A"]["totals"]["EN"], mods["A"]["untranslated"],
                                     mods["A"]["totals"]["overridden"]))
        self.assertEqual(1, mods["P"]["totals"]["CHT"])
        self.assertEqual(100.0, report["overall"]["percent_cht"])

    def test_the_winning_copy_of_a_plugin_file_is_the_one_from_the_higher_priority_mod(self):
        low = record("WEAP", 0x800, [sub("FULL", z(EN))])
        high = record("WEAP", 0x800, [sub("FULL", z(CHT_TEXT))])
        self.mod("Low", {"Same.esp": plugin_bytes([group("WEAP", low)])})
        self.mod("High", {"Same.esp": plugin_bytes([group("WEAP", high)])})
        self.profile(["High", "Low"], ["Same.esp"])
        _report, mods = self.report()
        self.assertEqual(1, mods["High"]["totals"]["CHT"])
        self.assertNotIn("Low", mods)

    def test_interface_translation_pairs_use_the_winning_files_and_compare_keys(self):
        def txt(rows):
            return ("\ufeff" + "".join(f"{k}\t{v}\r\n" for k, v in rows)).encode("utf-16-le")
        self.mod("Base", {"Interface/Translations/Mod_ENGLISH.txt":
                          txt([("$A", "Alpha"), ("$B", "Beta"), ("$C", "Gamma")]),
                          "Interface/Translations/Solo_english.txt": txt([("$X", "已經翻譯")]),
                          "Interface/Translations/Lonely_english.txt": txt([("$Y", "Only English")])})
        self.mod("Zh", {"Interface/Translations/Mod_CHINESE.txt": txt([("$A", "甲"), ("$b", "乙")]),
                        "Interface/Translations/Mod_ENGLISH.txt": txt([("$A", "Alpha"), ("$B", "Beta"), ("$C", "Gamma")])})
        self.profile(["Zh", "Base"], [])
        report, mods = self.report()
        files = {t["file"]: t for t in report["translation_files"]}
        pair = files["interface/translations/mod_english.txt"]
        self.assertEqual(("Zh", "Zh", 3, 1), (pair["english_provider"], pair["chinese_provider"],
                                              pair["keys"], pair["missing_in_chinese"]))
        self.assertEqual(["$c"], pair["missing_samples"])
        self.assertFalse(pair["same_keys_in_chinese"])
        self.assertEqual((0, 3), (mods["Zh"]["surfaces"]["translation_txt"]["CHT"],
                                 mods["Zh"]["surfaces"]["translation_txt"]["EN"]))
        self.assertEqual(("Base", None, 1), (files["interface/translations/solo_english.txt"]["english_provider"],
                                             files["interface/translations/solo_english.txt"]["chinese_provider"],
                                             files["interface/translations/solo_english.txt"]["keys"] - 0))
        self.assertIsNone(files["interface/translations/lonely_english.txt"]["missing_in_chinese"])
        self.assertEqual(1, mods["Base"]["surfaces"]["translation_txt"]["CHT"])  # Solo is already Chinese
        self.assertEqual(1, mods["Base"]["surfaces"]["translation_txt"]["EN"])  # Lonely is not

    def test_b2_skse_font_ini_overlay_uses_local_ofl_cjk_preserving_other_keys(self):
        dialogue_mod = "Dialogue History 2.5.0 1.7.99+"
        subtitle_mod = "Floating Subtitles 3.3.5"
        icons_mod = "ImGui Icons 1.2.0"
        font = tr._CHT_SKSE_FONT
        self.mod(icons_mod, {
            "Interface/ImGuiIcons/Fonts/" + font: b"synthetic-font",
            "Interface/ImGuiIcons/Fonts/OFL.txt": b"SIL OPEN FONT LICENSE"})
        dialogue = (
            "\ufeff[Settings]\r\nbLoadFontsOnce = false\r\n"
            "[ButtonFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 40\r\n"
            "[TitleFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 42\r\n"
            "[LocalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\nfSpacing = -0.5\r\n"
            "[GlobalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\niSize = 34\r\n")
        subtitles = (
            "[FuturaFont]\r\nsFont = \r\niSize = 28\r\n"
            "[PrimaryFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 31\r\n"
            "[SecondaryFont]\r\nsFont = NotoSansJP-Medium.ttf\r\niSize = 25\r\n"
            "[DragonFont]\r\nsFont = Dragon-Script.ttf\r\niSize = 15\r\n")
        a = "Interface/DialogueHistory/fonts.ini"
        b = "Interface/FloatingSubtitles/fonts.ini"
        self.mod(dialogue_mod, {a: dialogue.encode("utf-8")})
        self.mod(subtitle_mod, {b: subtitles.encode("utf-8")})
        self.profile([subtitle_mod, dialogue_mod, icons_mod], [])
        scan = tr.scan_profile(self.ctx)
        built = tr.build_cht_fill(
            self.ctx, {}, self.base / "fonts-fill" / "ModOps - CHT Fill.esp",
            scan=scan)
        self.assertEqual(2, len(built["resource_files"]))
        self.assertEqual(5, built["surface_strings"]["font_ini"])
        for rel, source, original in (
                (a, dialogue_mod, dialogue.encode("utf-8")),
                (b, subtitle_mod, subtitles.encode("utf-8"))):
            output = (self.base / "fonts-fill" / rel).read_bytes()
            self.assertTrue(output.startswith(b"\xef\xbb\xbf")
                            if rel == a else not output.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(original,
                             (self.mo2 / "mods" / source / rel).read_bytes())
        content_a = (self.base / "fonts-fill" / a).read_bytes().decode("utf-8-sig")
        content_b = (self.base / "fonts-fill" / b).read_bytes().decode("utf-8-sig")
        self.assertEqual(dialogue.lstrip("\ufeff").replace(
            "Jost-Medium.ttf", font).replace("Jost-Regular.ttf", font),
            content_a)
        self.assertEqual(subtitles.replace("Jost-Medium.ttf", font), content_b)
        self.assertIn("bLoadFontsOnce = false", content_a)
        self.assertIn("sFont = Dragon-Script.ttf", content_b)
        self.assertIn("[FuturaFont]\r\nsFont = \r\n", content_b)
        repeat = tr.build_cht_fill(
            self.ctx, {}, self.base / "fonts-fill-repeat" / "ModOps - CHT Fill.esp",
            scan=scan)
        self.assertEqual(built["surface_strings"]["font_ini"],
                         repeat["surface_strings"]["font_ini"])
        self.assertEqual(
            (self.base / "fonts-fill" / a).read_bytes(),
            (self.base / "fonts-fill-repeat" / a).read_bytes())

    def test_b2_full_cjk_font_asset_and_all_ofl_notices_ship_together(self):
        original_mod = "Dialogue History 2.5.0 1.7.99+"
        imgui_mod = "ImGui Icons 1.2.0"
        junk_mod = "Junk It - Easy Inventory Management 2.1.4"
        font_dir = "Interface/ImGuiIcons/Fonts/"
        src_dir = "Interface/JunkIt/"
        source = (
            "[Settings]\nbLoadFontsOnce = false\n"
            "[ButtonFont]\nsFont = Jost-Medium.ttf\niSize = 40\n"
            "[TitleFont]\nsFont = Jost-Medium.ttf\niSize = 41\n"
            "[LocalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 34\n"
            "[GlobalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 35\n")
        fonts_ini = "Interface/DialogueHistory/fonts.ini"
        self.mod(original_mod, {fonts_ini: source})
        self.mod(imgui_mod, {
            font_dir + "NotoSansJP-Medium.ttf": b"fallback-font",
            font_dir + "OFL.txt": b"SIL OPEN FONT LICENSE"})
        upstream = {
            "OFL.txt": b"SIL OPEN FONT LICENSE - Quicksand",
            "ResourceHanRounded-OFL.txt": b"SIL OPEN FONT LICENSE - Resource Han",
            "LICENSE.md": b"JunkItOverlay-CJK.ttf licensed under SIL OFL 1.1"}
        assets = {src_dir + "JunkItOverlay-CJK.ttf": b"synthetic-full-cjk"}
        assets.update({src_dir + k: v for k, v in upstream.items()})
        self.mod(junk_mod, assets)
        self.profile([junk_mod, original_mod, imgui_mod], [])
        scan = tr.scan_profile(self.ctx)
        out_dir = self.base / "b2-full-cjk"
        report = tr.build_cht_fill(
            self.ctx, {}, out_dir / "ModOps - CHT Fill.esp", scan=scan)
        output = (out_dir / fonts_ini).read_text(encoding="utf-8")
        self.assertEqual(
            source.replace("Jost-Medium.ttf", "JunkItOverlay-CJK.ttf")
                  .replace("Jost-Regular.ttf", "JunkItOverlay-CJK.ttf"),
            output)
        self.assertEqual(4, report["surface_strings"]["font_ini"])
        self.assertEqual(5, len(report["resource_files"]))
        self.assertEqual(0, report["surface_strings"]["font_asset"])
        self.assertEqual(0, report["surface_strings"]["font_license"])
        dest = out_dir / font_dir
        self.assertEqual(b"synthetic-full-cjk",
                         (dest / "JunkItOverlay-CJK.ttf").read_bytes())
        for original, name in (
                ("LICENSE.md", "JunkItOverlay-CJK-LICENSE.md"),
                ("OFL.txt", "JunkItOverlay-CJK-Quicksand-OFL.txt"),
                ("ResourceHanRounded-OFL.txt",
                 "JunkItOverlay-CJK-ResourceHanRounded-OFL.txt")):
            self.assertEqual(upstream[original], (dest / name).read_bytes())
        self.assertEqual(source, (
            self.mo2 / "mods" / original_mod / fonts_ini).read_text(
                encoding="utf-8"))

    def test_b2_unlicensed_cjk_falls_back_to_existing_noto(self):
        original_mod = "Dialogue History 2.5.0 1.7.99+"
        im_mod = "ImGui Icons 1.2.0"
        junk_mod = "Junk It - Easy Inventory Management 2.1.4"
        fonts_ini = "Interface/DialogueHistory/fonts.ini"
        lines = "".join(
            f"[{section}]\nsFont = Jost-Regular.ttf\n"
            for section in ("ButtonFont", "TitleFont",
                            "LocalHistoryFont", "GlobalHistoryFont"))
        self.mod(original_mod, {fonts_ini: lines})
        self.mod(im_mod, {
            "Interface/ImGuiIcons/Fonts/NotoSansJP-Medium.ttf": b"free-font",
            "Interface/ImGuiIcons/Fonts/OFL.txt": b"SIL OPEN FONT LICENSE"})
        self.mod(junk_mod, {
            "Interface/JunkIt/JunkItOverlay-CJK.ttf": b"unlicensed-font"})
        self.profile([junk_mod, original_mod, im_mod], [])
        sc = tr.scan_profile(self.ctx)
        out = self.base / "b2-fallback"
        report = tr.build_cht_fill(
            self.ctx, {}, out / "ModOps - CHT Fill.esp", scan=sc)
        self.assertEqual(1, len(report["resource_files"]))
        self.assertNotIn("JunkItOverlay-CJK",
                         (out / fonts_ini).read_text(encoding="utf-8"))
        self.assertIn("NotoSansJP-Medium.ttf",
                      (out / fonts_ini).read_text(encoding="utf-8"))

    def test_b2_font_overlay_missing_font_or_bad_ini_fails_closed(self):
        name = "Dialogue History 2.5.0 1.7.99+"
        rel = "Interface/DialogueHistory/fonts.ini"
        self.mod(name, {rel:
            "[ButtonFont]\nsFont = Jost.ttf\n[TitleFont]\nsFont = Jost.ttf\n"
            "[LocalHistoryFont]\nsFont = Jost.ttf\n"
            "[GlobalHistoryFont]\nsFont = Jost.ttf\n"})
        self.profile([name], [])
        sc = tr.scan_profile(self.ctx)
        self.assertEqual([], tr._cht_skse_font_fills(sc))
        self.mod("ImGui Icons 1.2.0", {
            "Interface/ImGuiIcons/Fonts/NotoSansJP-Medium.ttf": b"font",
            "Interface/ImGuiIcons/Fonts/OFL.txt": b"OFL"})
        self.profile([name, "ImGui Icons 1.2.0"], [])
        sc = tr.scan_profile(self.ctx)
        self.assertEqual(1, len(tr._cht_skse_font_fills(sc)))
        # Duplicate section: strict INI parsing fails before any translation.
        self.mod(name, {rel:
            "[ButtonFont]\nsFont = Jost.ttf\n[ButtonFont]\nsFont = Jost.ttf\n"})
        sc = tr.scan_profile(self.ctx)
        self.assertEqual([], tr._cht_skse_font_fills(sc))
        # An overlay in overwrite wins priority and is not silently changed.
        overwrite = self.mo2 / "overwrite" / rel
        overwrite.parent.mkdir(parents=True, exist_ok=True)
        overwrite.write_text("[ButtonFont]\nsFont = Jost.ttf\n", encoding="utf-8")
        self.mod(name, {rel:
            "[ButtonFont]\nsFont = Jost.ttf\n[TitleFont]\nsFont = Jost.ttf\n"
            "[LocalHistoryFont]\nsFont = Jost.ttf\n"
            "[GlobalHistoryFont]\nsFont = Jost.ttf\n"})
        sc = tr.scan_profile(self.ctx)
        self.assertEqual([], tr._cht_skse_font_fills(sc))

    def test_mcm_config_display_text_is_classified_and_key_references_are_not(self):
        config = {"modName": "Demo", "pages": [{"pageDisplayName": "$Page", "content": [
            {"id": "x", "type": "text", "text": "Enable the thing", "help": "選項說明"},
            {"id": "y", "type": "enum", "valueOptions": {"options": ["One", "二"]}, "text": "$Pick"}]}]}
        self.mod("M", {"MCM/Config/Demo/config.json": json.dumps(config)})
        self.profile(["M"], [])
        report, mods = self.report()
        mcm = report["mcm_configs"][0]
        self.assertEqual((6, 2, 2), (mcm["strings"], mcm["cjk"], mcm["keyed"]))
        self.assertEqual({"CHT": 2, "EN": 2}, {k: v for k, v in mods["M"]["surfaces"]["mcm_config"].items()
                                              if k in ("CHT", "EN") and v})

    def test_g1_mcm_modname_identifier_never_scanned_or_rewritten(self):
        """modName is a binding ID even when displayName shares its text."""
        config = {
            "modName": "Precision", "displayName": "Precision",
            "pages": [{"pageDisplayName": "Precision settings",
                       "content": [{"id": "Precision", "type": "toggle",
                                    "text": "Enable Precision",
                                    "help": "Precision"}]}]}
        expected_display = [
            "Precision", "Precision settings", "Enable Precision", "Precision"]
        self.assertEqual(expected_display, list(tr.mcm_display_strings(config)))
        # The duplicate display text is intentional: modName itself is not
        # part of the list or a queued term.
        rel = "MCM/Config/Precision/config.json"
        original = (json.dumps(config, ensure_ascii=False,
                               separators=(",", ":")) + "\n").encode("utf-8")
        translations = {
            "Precision": "精準",
            "Precision settings": "精準設定",
            "Enable Precision": "啟用精準"}
        self.mod("PrecisionMod", {rel: original})
        self.profile(["PrecisionMod"], [])
        scan = tr.scan_profile(self.ctx)
        matching = [row for row in scan.gaps if row["surface"] == "mcm_config"]
        self.assertEqual(4, len(matching))
        self.assertEqual(expected_display, [row["text"] for row in matching])
        self.assertEqual(4, scan.report["mcm_configs"][0]["strings"])
        result = tr.build_cht_fill(
            self.ctx, translations,
            self.base / "g1-mcm-fill" / "ModOps - CHT Fill.esp", scan=scan)
        self.assertEqual(4, result["surface_strings"]["mcm_config"])
        self.assertEqual(4, len(result["filled"]))
        output = (self.base / "g1-mcm-fill" / rel).read_bytes()
        self.assertIn(b'"modName": "Precision"', output)
        self.assertNotIn('"modName": "精準"'.encode("utf-8"), output)
        translated = json.loads(output.decode("utf-8"))
        self.assertEqual("Precision", translated["modName"])
        self.assertEqual("精準", translated["displayName"])
        self.assertEqual("精準設定", translated["pages"][0]["pageDisplayName"])
        entry = translated["pages"][0]["content"][0]
        self.assertEqual("Precision", entry["id"])
        self.assertEqual("啟用精準", entry["text"])
        self.assertEqual("精準", entry["help"])
        self.assertEqual(original,
                         (self.mo2 / "mods/PrecisionMod" / rel).read_bytes())

    def test_f3_mcm_helper_config_emits_display_values_preserving_structure(self):
        config = {
            "modName": "Demo", "displayName": "Magic Menu",
            "pages": [{
                "pageDisplayName": "Options Page",
                "content": [
                    {"id": "Magic Menu", "type": "text",
                     "text": "Enable Magic", "help": "More Help",
                     "path": "Enable Magic",
                     "valueOptions": {"options": [
                         "First Choice", "Second Choice", "$LeaveKey"]}},
                    {"id": "Hidden Field", "label": "Magic Menu",
                     "help": "已設定", "type": "toggle"}]}],
            "internal": {"id": "First Choice", "path": "Enable Magic"}}
        translations = {
            "Magic Menu": "魔法選單", "Options Page": "選項頁面",
            "Enable Magic": "啟用魔法", "More Help": "更多說明",
            "First Choice": "第一選項", "Second Choice": "第二選項",
            "Hidden Field": "隱藏欄位"}
        rel = "MCM/Config/Demo/config.json"
        for has_bom in (False, True):
            with self.subTest(has_bom=has_bom):
                raw = ((b"\xef\xbb\xbf" if has_bom else b"") +
                       (json.dumps(config, ensure_ascii=False,
                                   separators=(",", ":")) + "\n").encode("utf-8"))
                self.mod("M", {rel: raw})
                self.profile(["M"], [])
                source = self.mo2 / "mods/M" / rel
                scan = tr.scan_profile(self.ctx)
                gap_indices = [
                    i for i, item in enumerate(scan.gaps)
                    if item["surface"] == "mcm_config"]
                self.assertEqual(7, len(gap_indices))
                output = self.base / ("mcm-bom" if has_bom else "mcm-plain")
                built = tr.build_cht_fill(
                    self.ctx, translations,
                    output / "ModOps - CHT Fill.esp", scan=scan)
                self.assertEqual(1, len(built["resource_files"]))
                self.assertEqual("mcm_config", built["resource_files"][0]["surface"])
                self.assertEqual(7, built["surface_strings"]["mcm_config"])
                self.assertEqual(set(gap_indices), built["filled"])
                target = output / rel
                produced = target.read_bytes()
                self.assertEqual(has_bom, produced.startswith(b"\xef\xbb\xbf"))
                decoded = json.loads(produced.decode("utf-8-sig"))
                self.assertEqual(list(config), list(decoded))
                self.assertEqual("Demo", decoded["modName"])
                self.assertEqual("魔法選單", decoded["displayName"])
                self.assertEqual("選項頁面", decoded["pages"][0]["pageDisplayName"])
                first = decoded["pages"][0]["content"][0]
                self.assertEqual("啟用魔法", first["text"])
                self.assertEqual("更多說明", first["help"])
                self.assertEqual(["第一選項", "第二選項", "$LeaveKey"],
                                 first["valueOptions"]["options"])
                self.assertEqual("Magic Menu", first["id"])
                self.assertEqual("text", first["type"])
                self.assertEqual("Enable Magic", first["path"])
                second = decoded["pages"][0]["content"][1]
                self.assertEqual("Hidden Field", second["id"])
                self.assertEqual("魔法選單", second["label"])
                self.assertEqual("已設定", second["help"])
                self.assertEqual(config["internal"], decoded["internal"])
                self.assertEqual(raw, source.read_bytes())
                repeat = tr.build_cht_fill(
                    self.ctx, translations,
                    (output / "repeat") / "ModOps - CHT Fill.esp", scan=scan)
                self.assertEqual(1, len(repeat["resource_files"]))
                self.assertEqual(produced,
                                 (output / "repeat" / rel).read_bytes())

    def test_f3_only_scanned_display_fields_are_eligible(self):
        raw = json.dumps({
            "type": "Enable Magic",
            "id": "Enable Magic",
            "metadata": {"path": "Enable Magic"},
            "pages": [{"content": [
                {"text": "$Key", "help": "Enable Magic"},
                {"valueOptions": {"options": [
                    {"id": "Enable Magic"}, "Enable Magic"]}}]}]
        }, ensure_ascii=False).encode("utf-8")
        result, changes = tr.fill_mcm_config(
            raw, {"Enable Magic": "啟用魔法"})
        decoded = json.loads(result.decode("utf-8"))
        self.assertEqual("Enable Magic", decoded["type"])
        self.assertEqual("Enable Magic", decoded["id"])
        self.assertEqual("Enable Magic", decoded["metadata"]["path"])
        item = decoded["pages"][0]["content"][0]
        self.assertEqual("$Key", item["text"])
        self.assertEqual("啟用魔法", item["help"])
        options = decoded["pages"][0]["content"][1]["valueOptions"]["options"]
        self.assertEqual({"id": "Enable Magic"}, options[0])
        self.assertEqual("啟用魔法", options[1])
        self.assertEqual({"Enable Magic": "啟用魔法"}, changes)
        self.assertEqual((raw, {}), tr.fill_mcm_config(raw, {}))

    def test_report_is_sorted_by_untranslated_written_to_out_dir_and_leaves_plugins_alone(self):
        few = record("WEAP", 0x800, [sub("FULL", z("One"))])
        many = record("WEAP", 0x801, [sub("FULL", z("Two")), sub("DESC", z("Three"))])
        done = record("WEAP", 0x802, [sub("FULL", z("全部"))])
        self.mod("Few", {"Few.esp": plugin_bytes([group("WEAP", few)])})
        self.mod("Many", {"Many.esp": plugin_bytes([group("WEAP", many)])})
        self.mod("Done", {"Done.esp": plugin_bytes([group("WEAP", done)])})
        self.profile(["Done", "Few", "Many"], ["Few.esp", "Many.esp", "Done.esp"])
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.mo2 / "mods").rglob("*.esp")}
        out = self.base / "report"
        json_path, md_path = tr.write_report(tr.build_report(self.ctx), out)
        report = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(["Many", "Few", "Done"], [m["mod"] for m in report["mods"]])
        self.assertEqual([2, 1, 0], [m["untranslated"] for m in report["mods"]])
        self.assertEqual(25.0, report["overall"]["percent_cht"])
        text = md_path.read_text(encoding="utf-8")
        self.assertLess(text.index("| Many |"), text.index("| Few |"))
        self.assertNotIn("\r", text)
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.mo2 / "mods").rglob("*.esp")}
        self.assertEqual(before, after)
        self.assertFalse((self.ctx.profile_dir / "modops-translate.json").exists())

    def test_run_writes_into_the_profile_folder_by_default(self):
        self.mod("A", {"A.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(EN))]))])})
        self.profile(["A"], ["A.esp"])
        self.assertEqual(0, tr.run(self.args))
        self.assertEqual(1, json.loads((self.ctx.profile_dir / "modops-translate.json")
                                       .read_text(encoding="utf-8"))["overall"]["EN"])
        self.assertTrue((self.ctx.profile_dir / "modops-translate.md").is_file())

    def test_a_damaged_plugin_is_reported_and_the_rest_still_counts(self):
        good = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))]))])
        self.mod("Bad", {"Bad.esp": good[:-7]})
        self.mod("Good", {"Good.esp": good})
        self.profile(["Good", "Bad"], ["Bad.esp", "Good.esp"])
        _report, mods = self.report()
        self.assertTrue(any("Bad.esp: parse error" in p for p in mods["Bad"]["problems"]))
        self.assertEqual(1, mods["Good"]["totals"]["CHT"])

    def test_an_active_plugin_with_no_file_is_listed(self):
        self.profile([], ["Ghost.esp"])
        report, _mods = self.report()
        self.assertEqual(["Ghost.esp"], report["active_plugins_not_found"])


class BatchSmoke(unittest.TestCase):
    def test_a_translation_must_keep_tags_placeholders_numbers_and_line_breaks(self):
        source = "Heals <mag> points of %s in 30 seconds.\nCost: {0} $KEY"
        self.assertIsNone(tr.batch_problems(source, "在 30 秒內治療 <mag> 點 %s。\n花費：{0} $KEY"))
        for bad, why in (("在 30 秒內治療 <mag> 點 %s。\n花費：{0}", "tokens"),
                         ("在 3 秒內治療 <mag> 點 %s。\n花費：{0} $KEY", "number"),
                         ("在 30 秒內治療 <mag> 點 %s。花費：{0} $KEY", "line break"),
                         ("在 30 秒内治疗 <mag> 点 %s。\n花费：{0} $KEY", "Simplified"),
                         ("Heals <mag> points of %s in 30 seconds.\nCost: {0} $KEY", "English")):
            with self.subTest(why=why):
                self.assertIsNotNone(tr.batch_problems(source, bad))

    def test_a_percent_sign_before_a_word_is_text_not_a_placeholder(self):
        self.assertIsNone(tr.batch_problems("Absorb <mag>% of the Magicka", "吸收 <mag>% 的魔力"))
        self.assertIsNone(tr.batch_problems("Deals <25>% more damage", "多造成 <25>% 傷害"))
        self.assertIsNotNone(tr.batch_problems("Deals %d damage", "造成傷害"))
        self.assertEqual(["%.1f"], tr._placeholders("x %.1f of y"))

    def test_glossary_hits_prefer_the_longest_term_and_skip_the_whole_text(self):
        index = tr.glossary_index({"Frost Resistance": "寒霜抵抗", "Frost": "寒霜", "Resistance": "抵抗",
                                   "Whiterun": "白漫", "Iron Sword": "鐵劍", "a" * 90: "x"})
        self.assertEqual([["Frost Resistance", "寒霜抵抗"], ["Whiterun", "白漫"]],
                         tr.glossary_hits("Frost Resistance of Whiterun!", index))
        self.assertEqual([["Frost", "寒霜"], ["Whiterun", "白漫"]],
                         tr.glossary_hits("Frost resistance of Whiterun!", index))
        self.assertEqual([], tr.glossary_hits("Iron Sword", index))  # the whole text is no hint

    def test_merge_batch_adds_only_valid_answers_for_texts_of_the_batch(self):
        batch = [{"en": "Iron Sword"}, {"en": "Heals <mag>"}]
        dictionary = {"Old": "舊"}
        result = tr.merge_batch(batch, {"Iron Sword": "鐵劍", "Heals <mag>": "治療", "Elsewhere": "別處"}, dictionary)
        self.assertEqual({"Old": "舊", "Iron Sword": "鐵劍"}, dictionary)
        self.assertEqual(1, result["added"])
        self.assertEqual(["tags, placeholders, numbers or line breaks differ", "not in this batch"],
                         [p["reason"] for p in result["problems"]])

    def test_save_dictionary_is_sorted_utf8_lf_and_keeps_the_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.json"
            path.write_text(json.dumps({"notes": "keep", "entries": {}}), encoding="utf-8")
            tr.save_dictionary(path, {"b": "乙", "a": "甲"})
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw)
            self.assertIn("甲".encode(), raw)
            data = json.loads(raw)
            self.assertEqual(["a", "b"], list(data["entries"]))
            self.assertEqual("keep", data["notes"])


class IdentifierSmoke(unittest.TestCase):
    def test_identifiers_are_not_text(self):
        for text in ("EGD_Hello", "RitualReanimateBodyArtHolder", "iHP", "hk10", "FURY_Sword_Stack1", "3BBB"):
            with self.subTest(text=text):
                self.assertTrue(tr.is_identifier(text))
                self.assertEqual("ID", tr.classify(text))
        for text in ("Whiterun", "AXE", "Iron Sword", "e.g.", "Hello <Alias=Player>", "sword", "鐵劍"):
            with self.subTest(text=text):
                self.assertFalse(tr.is_identifier(text))
                self.assertNotEqual("ID", tr.classify(text))


def tes_group(label, body, group_type=0):
    return group(label, body, group_type)


class GapSmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")

    @staticmethod
    def weap(form_id, **texts):
        return record("WEAP", form_id, [sub("EDID", z("Id" + format(form_id, "X")))]
                      + [sub(k, z(v)) for k, v in texts.items()] + [sub("DNAM", b"\x01\x02\x03\x04")])

    def plugin(self, *records, masters=(), localized=False):
        return plugin_bytes([group("WEAP", b"".join(records))], masters=masters, localized=localized)

    # ------------------------------------------------------------ translation_fit

    def fit(self, base, translated):
        self.mod("Base", {"Same.esp": base})
        self.mod("Tr", {"Same.esp": translated})
        return tr.translation_fit(self.mo2 / "mods/Base/Same.esp", self.mo2 / "mods/Tr/Same.esp")

    def test_fit_match_ignores_text_master_order_and_record_order(self):
        base = plugin_bytes([group("WEAP", self.weap(0x01000800, FULL=EN) + self.weap(0x00000801, FULL="Override")),
                             group("ARMO", record("ARMO", 0x802, [sub("FULL", z("Armor"))]))],
                            masters=["A.esm"])
        other = plugin_bytes([group("ARMO", record("ARMO", 0x802, [sub("FULL", z("盔甲"))])),
                              group("WEAP", self.weap(0x00000801, FULL="覆寫") + self.weap(0x01000800, FULL=CHT_TEXT))],
                             masters=["a.esm"])
        result = self.fit(base, other)
        self.assertEqual(("MATCH", []), (result["fit"], result["reasons"]))

    def test_fit_is_stale_when_the_translation_drops_adds_or_retypes_records(self):
        base = self.plugin(self.weap(0x800, FULL=EN), self.weap(0x801, FULL="Two"))
        dropped = self.fit(base, self.plugin(self.weap(0x800, FULL=CHT_TEXT)))
        self.assertEqual("STALE", dropped["fit"])
        self.assertEqual(1, dropped["counts"]["new_records"]["dropped"])
        added = tr.translation_fit(self.mo2 / "mods/Tr/Same.esp", self.mo2 / "mods/Base/Same.esp")
        self.assertEqual((1, "STALE"), (added["counts"]["new_records"]["added"], added["fit"]))
        retyped = self.fit(base, plugin_bytes([group("ARMO", record("ARMO", 0x800, [sub("FULL", z("A"))])
                                                     + record("ARMO", 0x801, [sub("FULL", z("B"))]))]))
        self.assertEqual(2, retyped["counts"]["new_records"]["retyped"])

    def test_fit_is_stale_when_masters_or_overrides_differ(self):
        base = self.plugin(self.weap(0x00000800, FULL=EN), masters=["A.esm"])
        other_master = self.fit(base, self.plugin(self.weap(0x00000800, FULL=EN), masters=["B.esm"]))
        self.assertEqual("STALE", other_master["fit"])
        other_override = self.fit(base, self.plugin(self.weap(0x00000801, FULL=EN), masters=["A.esm"]))
        self.assertEqual((1, 1), (other_override["counts"]["overrides"]["dropped"],
                                  other_override["counts"]["overrides"]["added"]))

    def test_fit_is_unknown_when_a_plugin_cannot_be_read(self):
        good = self.plugin(self.weap(0x800, FULL=EN))
        result = self.fit(good, good[:-5])
        self.assertEqual("UNKNOWN", result["fit"])

    def test_fit_table_reports_who_wins_and_whether_each_translation_fits(self):
        base = self.plugin(self.weap(0x800, FULL=EN), self.weap(0x801, FULL="Two"))
        self.mod("Base", {"Same.esp": base})
        self.mod("FitsLoses", {"Same.esp": self.plugin(self.weap(0x800, FULL=CHT_TEXT), self.weap(0x801, FULL="二"))})
        self.mod("StaleWins", {"Same.esp": self.plugin(self.weap(0x800, FULL=CHT_TEXT))})
        self.mod("Other", {"Other.esp": self.plugin(self.weap(0x900, FULL="Lone"))})
        self.profile(["StaleWins", "Base", "FitsLoses"], ["Same.esp", "Other.esp"])
        rows = tr.fit_table(tr.scan_profile(self.ctx))
        by_mod = {r["translation_mod"]: r for r in rows}
        self.assertEqual(["FitsLoses", "StaleWins"], sorted(by_mod))
        self.assertEqual(("MATCH", False, "Base"), (by_mod["FitsLoses"]["fit"], by_mod["FitsLoses"]["wins"],
                                                    by_mod["FitsLoses"]["base_mod"]))
        self.assertEqual(("STALE", True, "StaleWins"), (by_mod["StaleWins"]["fit"], by_mod["StaleWins"]["wins"],
                                                        by_mod["StaleWins"]["winner"]))

    # ------------------------------------------------------------ dictionary

    def harvest_profile(self):
        self.mod("Base", {"Same.esp": self.plugin(
            self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Axe"), self.weap(0x802, FULL="Heals <mag> points"),
            self.weap(0x803, FULL="Iron_Sword_Name"), self.weap(0x804, FULL="Same name"),
            self.weap(0x805, FULL="Shared"))})
        self.mod("T1", {"Same.esp": self.plugin(
            self.weap(0x800, FULL="鐵劍"), self.weap(0x801, FULL="斧"), self.weap(0x802, FULL="治療點數"),
            self.weap(0x803, FULL="鐵劍名"), self.weap(0x804, FULL="Same name"), self.weap(0x805, FULL="共用")),
            "Interface/Translations/Ui_english.txt": ("\ufeff$A\tHello\r\n$B\tOK\r\n").encode("utf-16-le")})
        self.mod("T2", {"Same.esp": self.plugin(self.weap(0x801, FULL="斧頭"), self.weap(0x805, FULL="共用")),
                        "Interface/Translations/Ui_chinese.txt": ("\ufeff$A\t你好\r\n$B\t確定\r\n").encode("utf-16-le")})
        self.profile(["T2", "T1", "Base"], ["Same.esp"])
        return tr.scan_profile(self.ctx)

    def test_harvest_keeps_only_consistent_pairs_and_skips_identifiers_and_placeholder_mismatches(self):
        harvested = tr.harvest_dictionary(self.harvest_profile())
        self.assertEqual({"Iron Sword": "鐵劍", "Shared": "共用", "Hello": "你好", "OK": "確定"},
                         harvested["entries"])
        self.assertEqual({"Axe": {"斧": 1, "斧頭": 1}}, harvested["conflicts"])
        self.assertNotIn("Heals <mag> points", harvested["entries"])
        self.assertNotIn("Iron_Sword_Name", harvested["entries"])
        self.assertNotIn("Same name", harvested["entries"])
        self.assertEqual(1, harvested["sources"]["placeholder_mismatch"])
        self.assertGreaterEqual(harvested["sources"]["plugin_copies_identifier_skipped"], 1)
        self.assertGreaterEqual(harvested["sources"]["interface_pairs"], 2)

    def test_harvest_reads_a_later_patch_plugin_overriding_the_record(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.mod("P", {"P.esp": plugin_bytes([group("WEAP", record("WEAP", 0x00000800, [sub("FULL", z("鐵劍"))]))],
                                             masters=[])})
        # P's record 0x800 is its own, so give it A.esp as a master and override instead
        self.mod("P", {"P.esp": plugin_bytes([group("WEAP", record("WEAP", 0x00000800, [sub("FULL", z("鐵劍"))]))],
                                             masters=["A.esp"])})
        self.profile(["P", "A"], ["A.esp", "P.esp"])
        harvested = tr.harvest_dictionary(tr.scan_profile(self.ctx))
        self.assertEqual({"Iron Sword": "鐵劍"}, harvested["entries"])
        self.assertEqual(1, harvested["sources"]["load_order_pairs"])

    def test_hand_entries_win_and_unusable_entries_are_rejected_not_written(self):
        self.assertEqual({"a": "手", "b": "乙"}, tr.merge_dictionary({"a": "手"}, {"a": "甲", "b": "乙"}))
        usable, rejected = tr.usable_dictionary({
            "Iron Sword": "鐵劍", "Keep <mag>": "保持", "Simp": "铁剑", "Plain": "plain", "EGD_Hello": "你好"})
        self.assertEqual({"Iron Sword": "鐵劍"}, usable)
        self.assertEqual({"Keep <mag>": "placeholders differ", "Simp": "value is not Traditional Chinese",
                          "Plain": "value is not Traditional Chinese", "EGD_Hello": "key is not plain English or Simplified Chinese text"},
                         {r["en"]: r["reason"] for r in rejected})

    def test_a_simplified_key_is_usable_with_its_traditional_conversion(self):
        usable, rejected = tr.usable_dictionary({"双手武器剑": "雙手武器劍", "铁剑": "铁剑", "拮据": "拮据"})
        self.assertEqual({"双手武器剑": "雙手武器劍"}, usable)
        self.assertEqual(["铁剑", "拮据"], [r["en"] for r in rejected])  # a Traditional text is not a CHS key

    def test_the_dictionary_file_must_map_text_to_text(self):
        path = self.base / "dict.json"
        path.write_text(json.dumps({"entries": {"a": "甲"}}), encoding="utf-8")
        self.assertEqual({"a": "甲"}, tr.load_dictionary(path))
        self.assertEqual({}, tr.load_dictionary(self.base / "absent.json"))
        path.write_text(json.dumps({"entries": {"a": 1}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            tr.load_dictionary(path)

    def test_shipped_hand_dictionary_is_valid_and_usable(self):
        shipped = Path(tr.__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
        entries = tr.load_dictionary(shipped)
        self.assertEqual([], tr.usable_dictionary(entries)[1])

    # ------------------------------------------------------------ fill plugin

    def fill(self, dictionary, scan=None):
        return tr.build_cht_fill(self.ctx, dictionary, self.base / "out" / tr.FILL_NAME, scan=scan)

    def test_fill_round_trips_through_the_parser_and_keeps_every_other_byte(self):
        plain = self.weap(0x01000800, FULL="Iron Sword", DESC="Not in the dictionary")
        packed = record("WEAP", 0x01000801, [sub("EDID", z("Packed")), sub("FULL", z("Steel Sword")),
                                            sub("DNAM", b"\x07\x00\x00\x00"), sub("DESC", z("Steel Sword"))],
                        compress=True, flags=0x20)
        untouched = self.weap(0x01000802, FULL="Unlisted")
        source = plugin_bytes([group("WEAP", plain + packed + untouched)], masters=["M.esm"])
        self.mod("A", {"A.esp": source})
        self.mod("M", {"M.esm": plugin_bytes([])})
        self.profile(["A", "M"], ["M.esm", "A.esp"])
        result = self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.assertEqual((1, 2, 3), (len(result["files"]), result["records"], result["strings"]))
        path = Path(result["files"][0]["path"])
        header = tr.plugin_header(path)
        self.assertTrue(header["esl"])
        self.assertFalse(header["localized"])
        self.assertEqual(["M.esm", "A.esp"], header["masters"])
        self.assertEqual(1 + 2, header["records"])  # two records and the WEAP group
        text = {(t[1], t[3], t[4]): t[5] for t in tr.read_plugin_text(path)["texts"]}
        self.assertEqual({(0x800, "FULL", 0): "鐵劍".encode(), (0x800, "DESC", 0): b"Not in the dictionary",
                          (0x801, "FULL", 0): "鋼劍".encode(), (0x801, "DESC", 0): "鋼劍".encode()},
                         {k: v.rstrip(b"\0") for k, v in text.items()})
        self.assertEqual({0x800, 0x801}, {k[0] for k in text})
        self.assertNotIn(0x802, {k[0] for k in text})
        # every non-text subrecord and the record header fields survive; the record is written uncompressed
        out = path.read_bytes()
        packed_at = out.index(b"WEAP", 24 + 1)  # first record header after the group header
        records = []
        pos = len(_tes4_len(out))
        while pos < len(out):
            if out[pos:pos + 4] == b"GRUP":
                pos += 24
                continue
            size, flags, form_id = struct.unpack_from("<III", out, pos + 4)
            records.append((form_id, flags, out[pos + 24:pos + 24 + size]))
            pos += 24 + size
        by_id = dict((r[0], r) for r in records)
        self.assertEqual(0x20, by_id[0x01000801][1])  # deleted-flag kept, compressed flag cleared
        subs = list(iter_subrecords(by_id[0x01000801][2]))
        self.assertEqual([b"EDID", b"FULL", b"DNAM", b"DESC"], [k for k, _ in subs])
        self.assertEqual(b"\x07\x00\x00\x00", dict(subs)[b"DNAM"])
        self.assertEqual(z("Packed"), dict(subs)[b"EDID"])
        plain_subs = list(iter_subrecords(by_id[0x01000800][2]))
        self.assertEqual(z("Not in the dictionary"), dict(plain_subs)[b"DESC"])

    def test_installed_fill_english_gap_attributed_to_real_source_and_refilled(self):
        """Regression: a generated winner must not own the untranslated DESC."""
        source_mod, source_plugin = "Warden of the Coast", "Warden.esp"
        full = "The guiding crystal lantern shines."
        desc = "The traveller records the coastal journey."
        first_zh = "指引水晶燈籠閃耀。"
        desc_zh = "旅人記錄海岸旅程。"
        self.mod(source_mod, {source_plugin: self.plugin(
            self.weap(0x800, FULL=full, DESC=desc))})
        self.profile([source_mod], [source_plugin])
        initial = tr.scan_profile(self.ctx)
        self.assertEqual({source_mod}, {g["mod"] for g in initial.gaps})
        first = self.fill({full: first_zh}, initial)
        self.assertEqual(1, first["strings"])
        original_fill = Path(first["files"][0]["path"])
        self.assertEqual(tr.FILL_NAME, original_fill.name)
        self.mod(tr.FILL_MOD, {original_fill.name: original_fill.read_bytes()})
        self.profile([tr.FILL_MOD, source_mod],
                     [source_plugin, original_fill.name])
        scan = tr.scan_profile(self.ctx)
        self.assertEqual([desc], [g["text"] for g in scan.gaps])
        self.assertEqual([source_mod], [g["mod"] for g in scan.gaps])
        self.assertEqual([source_plugin], [g["plugin"] for g in scan.gaps])
        self.assertEqual(source_mod, scan.parsed[
            scan.gaps[0]["parsed"]]["mod"])
        self.assertEqual({full, desc}, {g["text"] for g in scan.refill_gaps})
        self.assertEqual(1, scan.report["overall"]["untranslated"])
        self.assertEqual(1, scan.report["overall"]["CHT"])
        self.assertNotIn(full, tr.harvest_dictionary(scan)["entries"],
                         "our old generated fill is not an external glossary source")

        # The next go must regenerate both old and newly learned values, not
        # build a fill whose master is the previous generated Fill plugin.
        next_fill = self.fill({full: first_zh, desc: desc_zh}, scan)
        self.assertEqual((2, {0}), (next_fill["strings"], next_fill["filled"]))
        result_plugin = Path(next_fill["files"][0]["path"])
        self.assertEqual([source_plugin],
                         tr.plugin_header(result_plugin)["masters"])
        self.assertEqual(source_mod, next_fill["files"][0]["source_mod"])
        self.assertEqual(source_plugin, next_fill["files"][0]["source"])
        after = tr.scan_profile(
            self.ctx, extra=[(result_plugin.name, result_plugin)])
        self.assertEqual([], after.gaps)
        self.assertEqual(0, after.report["overall"]["untranslated"])
        self.assertEqual(2, after.report["overall"]["CHT"])
        output_texts = [tr.decode_text(v) for *_, v in
                        tr.read_plugin_text(result_plugin)["texts"]]
        self.assertEqual({first_zh, desc_zh}, set(output_texts))

    def test_generated_multifill_sources_stay_mod_local_with_correct_masters(self):
        """Two generated ESPs must not collapse all pending text under Fill."""
        cases = (
            ("Warden of the Coast", "Warden.esp",
             "The ancient chart shows an island.", "An unread map sits on the desk.",
             "古老海圖描繪一座島嶼。", "未讀地圖放在桌上。"),
            ("Remiel", "Remiel.esp",
             "The silver compass moves gently.", "A quiet voice echoes through the hall.",
             "銀色羅盤輕輕轉動。", "安靜的聲音迴盪在大廳中。"))
        for mod, plugin, full, desc, _translated, _future in cases:
            self.mod(mod, {plugin: self.plugin(
                self.weap(0x800, FULL=full, DESC=desc))})
        self.profile([x[0] for x in cases], [x[1] for x in cases])
        previous_dictionary = {full: zh for (_mod, _p, full, _d, zh, _f) in cases}
        previous = self.fill(previous_dictionary)
        self.assertEqual(2, len(previous["files"]))
        self.mod(tr.FILL_MOD, {
            Path(item["path"]).name: Path(item["path"]).read_bytes()
            for item in previous["files"]})
        self.profile([tr.FILL_MOD, *(x[0] for x in cases)],
                     [*(x[1] for x in cases),
                      *(Path(item["path"]).name for item in previous["files"])])
        scanned = tr.scan_profile(self.ctx)
        self.assertEqual({x[0] for x in cases},
                         {g["mod"] for g in scanned.gaps})
        self.assertEqual({x[3] for x in cases},
                         {g["text"] for g in scanned.gaps})
        self.assertEqual({x[1] for x in cases},
                         {g["plugin"] for g in scanned.gaps})
        self.assertNotIn(tr.FILL_MOD, {g["mod"] for g in scanned.gaps})
        import modops_model_translate as mt
        pending = mt._mod_todo(scanned, known={}, index=tr.glossary_index({}))
        batches = mt._bounded_batches(pending)
        self.assertEqual({x[0] for x in cases},
                         {batch[0]["mod"] for batch in batches})
        self.assertTrue(all(len({row["mod"] for row in batch}) == 1
                            for batch in batches))

        rebuilt_dict = {**previous_dictionary, **{
            desc: cht for (_mod, _p, _full, desc, _zh, cht) in cases}}
        rebuilt = self.fill(rebuilt_dict, scanned)
        self.assertEqual((2, 4), (len(rebuilt["files"]), rebuilt["strings"]))
        self.assertEqual({x[1] for x in cases},
                         {item["source"] for item in rebuilt["files"]})
        for item in rebuilt["files"]:
            self.assertEqual([item["source"]],
                             tr.plugin_header(Path(item["path"]))["masters"])
            self.assertNotIn(tr.FILL_NAME,
                             tr.plugin_header(Path(item["path"]))["masters"])
        projected = tr.scan_profile(
            self.ctx, extra=[(Path(item["path"]).name, item["path"])
                             for item in rebuilt["files"]])
        self.assertEqual(0, projected.report["overall"]["untranslated"])
        self.assertEqual([], projected.gaps)

    def test_bound_import_after_generated_fill_still_matches_original_mod(self):
        """Actual ESP override + queue: old covered, new gap imported and refilled."""
        import modops_model_translate as mt
        source_mod, source_plugin = "Apothecary Plus", "Apothecary.esp"
        full = "The azure apothecary vessel shines."
        desc = "A traveller writes beside a waterfall."
        full_zh = "蔚藍藥劑容器閃耀。"
        desc_zh = "旅人在瀑布旁寫作。"
        self.mod(source_mod, {source_plugin: self.plugin(
            self.weap(0x800, FULL=full, DESC=desc))})
        self.profile([source_mod], [source_plugin])
        queue = self.base / "translation-queue"
        official = {"schema": mt.SCHEMA, "entries": {},
                    "ambiguous": {}, "sources": []}
        loader = lambda _game, _profile: official
        before = tr.scan_profile(self.ctx)
        exported = mt.export_translation_queue(
            self.ctx, queue, scan=before,
            official_loader=loader, report=lambda _line: None)
        self.assertEqual(2, exported["strings"])
        previous = self.fill({full: full_zh}, before)
        old_path = Path(previous["files"][0]["path"])
        self.mod(tr.FILL_MOD, {old_path.name: old_path.read_bytes()})
        self.profile([tr.FILL_MOD, source_mod],
                     [source_plugin, old_path.name])
        mt._save_profile_dictionary(
            self.ctx.profile_dir / mt.LEARNED_FILE, {full: full_zh})
        live = tr.scan_profile(self.ctx)
        self.assertEqual([(desc, source_mod)],
                         [(g["text"], g["mod"]) for g in live.gaps])
        plan = mt._queue_plan(self.ctx, self.ctx.profile_dir,
                              scan=live, official_loader=loader)
        self.assertEqual([desc], [row["en"] for row in plan["todo"]])
        (queue / "out" / "00001.json").write_text(
            json.dumps({full: "不應覆寫已存在譯文。",
                        desc: desc_zh}, ensure_ascii=False),
            encoding="utf-8")
        imported = mt.import_translation_answers(
            self.ctx, queue, scan=live,
            official_loader=loader, report=lambda _line: None)
        self.assertEqual((1, 1, 0, 0, 0),
                         (imported["accepted"], imported["covered"],
                          imported["gone"], imported["malformed"],
                          imported["rejected"]))
        learned = tr.load_dictionary(
            self.ctx.profile_dir / mt.LEARNED_FILE)
        self.assertEqual(full_zh, learned[full])
        self.assertEqual(desc_zh, learned[desc])
        refreshed = self.fill(learned, live)
        self.assertEqual(2, refreshed["strings"])
        self.assertEqual([source_plugin],
                         tr.plugin_header(Path(refreshed["files"][0]["path"]))["masters"])
        after = tr.scan_profile(
            self.ctx, extra=[(Path(refreshed["files"][0]["path"]).name,
                              refreshed["files"][0]["path"])])
        self.assertEqual([], after.gaps)
        self.assertEqual(0, after.report["overall"]["untranslated"])

    def test_rebuild_fill_with_previous_generated_parent_preserves_nested_child(self):
        """An old generated CELL parent must not block a new child override."""
        u32 = lambda n: struct.pack("<I", n)
        world = record("WRLD", 0x800, [sub("FULL", z("World"))])
        cell = record("CELL", 0x801, [sub("FULL", z("Room"))])
        child = record("REFR", 0x802, [sub("FULL", z("Marker"))])
        source = plugin_bytes([group("WRLD", world +
            group(u32(0x800), cell +
                  group(u32(0x801), group(u32(0x801), child, 8), 6), 1))])
        self.mod("Original", {"Original.esp": source})
        self.profile(["Original"], ["Original.esp"])
        first = self.fill({"Room": "房間"})
        self.assertEqual((2, 1), (first["records"], first["strings"]))
        old = Path(first["files"][0]["path"])
        self.mod(tr.FILL_MOD, {old.name: old.read_bytes()})
        self.profile([tr.FILL_MOD, "Original"], ["Original.esp", old.name])
        scanned = tr.scan_profile(self.ctx)
        self.assertEqual("Original",
                         next(g["mod"] for g in scanned.gaps
                              if g["text"] == "Marker"))
        self.assertEqual(
            self.mo2 / "mods" / "Original" / "Original.esp",
            scanned.fill_record_winners[("original.esp", 0x801)])
        # Room was translated in the old fill and is no longer a gap.
        self.assertIn("Room", {g["text"] for g in scanned.refill_gaps})
        rebuilt = self.fill({"Room": "房間", "Marker": "標記"}, scanned)
        self.assertEqual(2, rebuilt["strings"])
        self.assertEqual(["Original.esp"],
                         tr.plugin_header(Path(rebuilt["files"][0]["path"]))["masters"])
        self.assertEqual([], rebuilt["skipped"]["records"])
        refreshed = tr.scan_profile(
            self.ctx, extra=[(Path(rebuilt["files"][0]["path"]).name,
                              rebuilt["files"][0]["path"])])
        self.assertEqual({"World"},
                         {g["text"] for g in refreshed.gaps})
        self.assertEqual(2, refreshed.report["overall"]["CHT"])

    def test_orphan_generated_fill_does_not_create_false_mod_gap(self):
        """Do not guess owners when the generated ESP's source master is gone."""
        ghost = "The abandoned silver monument shines."
        plugin = plugin_bytes([
            group("WEAP", record("WEAP", 0x00000800,
                                 [sub("FULL", z(ghost))]))],
            masters=["NotInstalled.esp"])
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin})
        self.profile([tr.FILL_MOD], [tr.FILL_NAME])
        scan = tr.scan_profile(self.ctx)
        self.assertEqual([], scan.gaps)
        self.assertEqual([], scan.refill_gaps)
        self.assertEqual(1, scan.report["overall"]["unresolved"])
        self.assertEqual({}, tr.harvest_dictionary(scan)["entries"])
        self.assertNotIn(tr.FILL_MOD, {g["mod"] for g in scan.gaps})
        self.assertEqual([], self.fill({ghost: "被遺棄的銀色紀念碑閃耀。"},
                                       scan)["files"])

    def test_rebuild_localized_strings_from_original_not_generated_resource(self):
        """A prior loose CHT fill cannot be used as the next source table."""
        full, desc = "The gentle amber flower glows.", "A silver leaf falls slowly."
        translations = {full: "溫柔琥珀色花朵發光。", desc: "銀色葉片緩緩飄落。"}
        localized = plugin_bytes([group("WEAP",
            record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 7))]) +
            record("WEAP", 0x801, [sub("FULL", struct.pack("<I", 8))]))],
            localized=True)
        self.mod("Herbs", {
            "Herbs.esp": localized,
            "Strings/Herbs_english.STRINGS":
                strings_file([(7, full), (8, desc)])})
        self.profile(["Herbs"], ["Herbs.esp"])
        previous = self.fill({full: translations[full]})
        self.assertEqual([], previous["files"])
        self.assertEqual(1, previous["strings"])
        resource = previous["resource_files"][0]
        generated_path = Path(resource["path"])
        self.mod(tr.FILL_MOD, {
            resource["relative"]: generated_path.read_bytes()})
        self.profile([tr.FILL_MOD, "Herbs"], ["Herbs.esp"])
        current = tr.scan_profile(self.ctx)
        self.assertEqual([desc], [g["text"] for g in current.gaps])
        self.assertEqual(["Herbs"], [g["mod"] for g in current.gaps])
        # Its CHT resource was derived from this program's dictionary, not
        # harvested as a fresh independent translation provider.
        self.assertNotIn(full, tr.harvest_dictionary(current)["entries"])
        refreshed = self.fill(translations, current)
        self.assertEqual((0, 2), (len(refreshed["files"]),
                                  refreshed["strings"]))
        newest = refreshed["resource_files"][0]
        self.assertEqual("Herbs", newest["source_mod"])
        values = tr.parse_strings(
            Path(newest["path"]).read_bytes(), "strings")
        self.assertEqual({7: z(translations[full])[:-1],
                          8: z(translations[desc])[:-1]}, values)
        after = tr.scan_profile(
            self.ctx, extra_resources=[(newest["relative"], newest["path"])])
        self.assertEqual([], after.gaps)
        self.assertEqual(0, after.report["overall"]["untranslated"])

    def test_fill_is_deterministic_and_the_rescan_counts_it_as_chinese(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Iron Sword"))})
        self.profile(["A"], ["A.esp"])
        scan = tr.scan_profile(self.ctx)
        first = self.fill({"Iron Sword": "鐵劍"}, scan)
        data = Path(first["files"][0]["path"]).read_bytes()
        second = self.fill({"Iron Sword": "鐵劍"}, tr.scan_profile(self.ctx))
        self.assertEqual(data, Path(second["files"][0]["path"]).read_bytes())
        self.assertEqual({0, 1}, first["filled"])
        again = tr.scan_profile(self.ctx, extra=[(tr.FILL_NAME, first["files"][0]["path"])])
        self.assertEqual((2, 0, 100.0), (again.report["overall"]["CHT"], again.report["overall"]["untranslated"],
                                         again.report["overall"]["percent_cht"]))
        self.assertEqual(2, again.report["overall"]["overridden"])

    def test_fill_needs_one_plugin_per_source_because_master_chains_differ(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.mod("B", {"B.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        result = self.fill({"Iron Sword": "鐵劍"})
        self.assertEqual(2, len({Path(f["path"]).name for f in result["files"]}))
        self.assertEqual([["A.esp"], ["B.esp"]], [f["masters"] for f in result["files"]])

    def test_fill_dialogue_places_the_info_under_a_copy_of_its_dial(self):
        dial = record("DIAL", 0x900, [sub("FULL", z("Topic"))])
        info = record("INFO", 0x901, [sub("NAM1", z("Welcome, traveller")), sub("RNAM", z("Greet"))])
        info_group = group(struct.pack("<I", 0x900), info, 7)
        self.mod("A", {"A.esp": plugin_bytes([group("DIAL", dial + info_group)])})
        self.profile(["A"], ["A.esp"])
        result = self.fill({"Welcome, traveller": "歡迎，旅人"})
        self.assertEqual((2, 1), (result["records"], result["strings"]))
        path = Path(result["files"][0]["path"])
        self.assertEqual(2 + 2, tr.plugin_header(path)["records"])  # DIAL + INFO + two groups
        index = tr.plugin_index(path)
        self.assertEqual({("a.esp", 0x900): "DIAL", ("a.esp", 0x901): "INFO"}, index["overrides"])
        texts = {(t[1], t[3]): t[5] for t in tr.read_plugin_text(path)["texts"]}
        self.assertEqual({(0x900, "FULL"): b"Topic", (0x901, "NAM1"): "歡迎，旅人".encode(), (0x901, "RNAM"): b"Greet"},
                         {k: v.rstrip(b"\0") for k, v in texts.items()})

    def test_fill_preserves_nested_cell_branches_and_only_required_parents(self):
        u32 = lambda n: struct.pack("<I", n)
        world_id, persistent_id, exterior_id, room_id = 0x800, 0x01000800, 0x801, 0x01000804
        world = record("WRLD", world_id, [sub("FULL", z("World")), sub("WNAM", u32(0x900))], compress=True)
        persistent = record("CELL", persistent_id, [sub("FULL", z("Persistent cell")), sub("DATA", b"\x00\x00")])
        exterior = record("CELL", exterior_id, [sub("FULL", z("Exterior cell")), sub("XCLC", struct.pack("<ii", -33, 65))])
        room = record("CELL", room_id, [sub("FULL", z("Room")), sub("DATA", b"\x01\x00")], compress=True)
        def marker(form_id, text):
            return record("REFR", form_id, [sub("NAME", u32(0x900)), sub("XMRK", b""),
                                           sub("FULL", z(text)), sub("DATA", b"\0" * 24)])
        def stamped(label, content, kind=0):
            data = group(label, content, kind)
            return data[:16] + b"\x11\x22\x33\x44\x55\x66\x77\x88" + data[24:]
        blocks = stamped(u32(4), stamped(u32(84), room +
                          record("CELL", 0x01000805, [sub("FULL", z("Untouched room"))]), 3), 2)
        children = persistent + stamped(u32(persistent_id),
            stamped(u32(persistent_id), marker(0x01000801, "Gate") + marker(0x01000806, "Untouched marker"), 8), 6)
        exterior_branch = exterior + stamped(u32(exterior_id),
            stamped(u32(exterior_id), marker(0x01000802, "Inn"), 9) +
            stamped(u32(exterior_id), marker(0x01000803, "Tower"), 10), 6)
        children += stamped(struct.pack("<hh", 2, -2),
                            stamped(struct.pack("<hh", 8, -5), exterior_branch, 5), 4)
        source = plugin_bytes([group("STAT", b"\xff" * 40), stamped(b"CELL", blocks),
                               stamped(b"WRLD", world + stamped(u32(world_id), children, 1))],
                              masters=["Base.esm"])
        self.mod("Base", {"Base.esm": plugin_bytes([])})
        self.mod("A", {"A.esp": source})
        self.profile(["A", "Base"], ["Base.esm", "A.esp"])
        dictionary = {"Room": "房間", "Persistent cell": "固定區域", "Gate": "大門", "Inn": "旅店", "Tower": "高塔"}
        result = self.fill(dictionary)
        path = Path(result["files"][0]["path"])
        data = path.read_bytes()
        records, groups = {}, []
        def inspect(start, end, ancestry=()):
            cursor = start
            while cursor < end:
                header = data[cursor:cursor + 24]
                length = struct.unpack_from("<I", header, 4)[0]
                if header[:4] == b"GRUP":
                    limit = cursor + length
                    self.assertLessEqual(limit, end)
                    self.assertEqual(b"\x11\x22\x33\x44\x55\x66\x77\x88", header[16:24])
                    child_path = ancestry + ((struct.unpack_from("<I", header, 12)[0], header[8:12]),)
                    groups.append(child_path)
                    inspect(cursor + 24, limit, child_path)
                else:
                    limit = cursor + 24 + length
                    form_id = struct.unpack_from("<I", header, 12)[0]
                    self.assertNotIn(form_id, records)
                    records[form_id] = (ancestry, data[cursor:limit])
                cursor = limit
            self.assertEqual(end, cursor)
        inspect(len(_tes4_len(data)), len(data))
        world_path = ((0, b"WRLD"), (1, u32(world_id)))
        exterior_path = world_path + ((4, struct.pack("<hh", 2, -2)), (5, struct.pack("<hh", 8, -5)))
        self.assertEqual(((0, b"CELL"), (2, u32(4)), (3, u32(84))), records[room_id][0])
        self.assertEqual(world_path, records[persistent_id][0])
        self.assertEqual(world_path + ((6, u32(persistent_id)), (8, u32(persistent_id))), records[0x01000801][0])
        self.assertEqual(exterior_path, records[exterior_id][0])
        self.assertEqual(exterior_path + ((6, u32(exterior_id)), (9, u32(exterior_id))), records[0x01000802][0])
        self.assertEqual(exterior_path + ((6, u32(exterior_id)), (10, u32(exterior_id))), records[0x01000803][0])
        self.assertEqual(world, records[world_id][1])  # compressed parent stays byte-identical
        self.assertEqual(exterior, records[exterior_id][1])
        self.assertEqual((7, 5), (result["records"], result["strings"]))
        self.assertEqual(7 + len(groups), tr.plugin_header(path)["records"])
        self.assertEqual(["Base.esm", "A.esp"], tr.plugin_header(path)["masters"])
        for form_id in (0x01000801, 0x01000802, 0x01000803):
            payload = dict(iter_subrecords(records[form_id][1][24:]))
            self.assertEqual(u32(0x900), payload[b"NAME"])
            self.assertEqual(b"\0" * 24, payload[b"DATA"])
        self.assertEqual(source, (self.ctx.mo2 / "mods/A/A.esp").read_bytes())
        self.assertEqual(data, Path(self.fill(dictionary)["files"][0]["path"]).read_bytes())
        after = tr.scan_profile(self.ctx, extra=[(path.name, path)])
        self.assertEqual(5, after.report["overall"]["CHT"])
        self.assertEqual({"World", "Exterior cell", "Untouched room", "Untouched marker"},
                         {g["text"] for g in after.gaps})

    def test_fill_refuses_missing_or_mismatched_nested_parents(self):
        u32 = lambda n: struct.pack("<I", n)
        cell = record("CELL", 0x801, [sub("FULL", z("Cell"))])
        marker = record("REFR", 0x802, [sub("FULL", z("Marker"))])
        world = record("WRLD", 0x800, [sub("FULL", z("World"))])
        cases = [
            (group("WRLD", group(u32(0x800), cell, 1)), "WRLD parent"),
            (group("WRLD", world + group(u32(0x800), cell +
                group(u32(0x999), group(u32(0x999), marker, 9), 6), 1)), "CELL parent"),
            (group("WRLD", world + group(u32(0x800), cell +
                group(u32(0x801), group(u32(0x999), marker, 9), 6), 1)), "mismatched parent"),
        ]
        for source, message in cases:
            with self.subTest(message=message):
                self.mod("A", {"A.esp": plugin_bytes([source])})
                self.profile(["A"], ["A.esp"])
                with self.assertRaises(ValueError):
                    self.fill({"Cell": "區域", "Marker": "標記"})
                self.assertFalse((self.base / "out").exists())

    def test_fill_writes_localized_tables_and_plain_cells_but_not_missing_entries(self):
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        cell = plugin_bytes([group("CELL", group(struct.pack("<I", 0),
                            group(struct.pack("<I", 0), record("CELL", 0x800, [sub("FULL", z("Iron Sword"))]), 3), 2))])
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Iron Sword")])})
        self.mod("C", {"C.esp": cell})
        self.mod("N", {"N.esp": self.plugin(self.weap(0x800, FULL="No entry"))})
        self.profile(["N", "C", "L"], ["L.esp", "C.esp", "N.esp"])
        result = self.fill({"Iron Sword": "鐵劍"})
        self.assertEqual(1, len(result["files"]))
        self.assertEqual(b"\xe9\x90\xb5\xe5\x8a\x8d", tr.read_plugin_text(Path(result["files"][0]["path"]))["texts"][0][5].rstrip(b"\0"))
        self.assertEqual({1: z("鐵劍")[:-1]}, tr.parse_strings(
            (self.base / "out/Strings/L_english.STRINGS").read_bytes(), "strings"))
        self.assertEqual({}, result["skipped"]["localized"])
        self.assertEqual({}, result["skipped"]["unsupported_record"])
        self.assertEqual(1, result["skipped"]["no_dictionary_entry"])

    def test_malformed_record_aborts_before_any_plugin_is_published_with_context(self):
        body = sub("FULL", z("Iron Sword")) + b"\x01"
        broken = b"WEAP" + struct.pack("<IIIIHH", len(body), 0, 0x800, 0, 44, 0) + body
        bad = plugin_bytes([group("WEAP", broken + self.weap(0x801, FULL="Steel Sword"))])
        good = self.plugin(self.weap(0x800, FULL="Steel Sword"))
        self.mod("A", {"A.esp": bad})
        self.mod("B", {"B.esp": good})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        with self.assertRaises(tr.PluginError) as caught:
            self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        detail = str(caught.exception)
        self.assertIn("A.esp", detail)
        self.assertIn("00000800", detail)
        self.assertIn(str(len(_tes4_len(bad)) + 24), detail)
        self.assertFalse((self.base / "out").exists())
        self.assertEqual(good, (self.mo2 / "mods/B/B.esp").read_bytes())
        self.assertEqual(bad, (self.mo2 / "mods/A/A.esp").read_bytes())

    def test_last_whole_record_wins_even_when_text_is_blank_missing_or_zero(self):
        for last_text, localized in (([sub("FULL", b"\0")], False), ([], False),
                                     ([sub("FULL", struct.pack("<I", 0))], True)):
            with self.subTest(last_text=last_text, localized=localized):
                original = record("WEAP", 0x800, [sub("FULL", z("Iron Sword")),
                                                sub("DESC", z("Old description")), sub("DATA", b"\x01" * 10)])
                winner = record("WEAP", 0x800, [*last_text, sub("DATA", b"\x09" * 10)])
                self.mod("A", {"A.esp": self.plugin(original)})
                self.mod("B", {"B.esp": self.plugin(winner, masters=["A.esp"], localized=localized)})
                self.profile(["B", "A"], ["A.esp", "B.esp"])
                scan = tr.scan_profile(self.ctx)
                self.assertEqual([], scan.gaps)
                self.assertEqual(2, scan.report["overall"]["overridden"])
                result = self.fill({"Iron Sword": "鐵劍", "Old description": "舊說明"}, scan)
                self.assertEqual([], result["files"])
                self.assertEqual(0, result["strings"])
                self.assertIn(b"\x09" * 10, (self.mo2 / "mods/B/B.esp").read_bytes())

    def test_nested_child_does_not_revert_a_later_parent_override(self):
        u32 = lambda n: struct.pack("<I", n)
        world = record("WRLD", 0x800, [sub("FULL", z("World")), sub("DATA", b"\x01")])
        cell = record("CELL", 0x801, [sub("FULL", z("Room")), sub("DATA", b"\0")])
        self.mod("A", {"A.esp": plugin_bytes([group("WRLD", world + group(u32(0x800), cell, 1)),
                                              group("WEAP", self.weap(0x802, FULL="Steel Sword"))])})
        self.mod("B", {"B.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("DATA", b"\x09")]))],
                                            masters=["A.esp"])})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        result = self.fill({"Room": "房間", "Steel Sword": "鋼劍"})
        self.assertEqual((3, 2), (result["records"], result["strings"]))
        path = Path(result["files"][0]["path"])
        self.assertEqual({("a.esp", 0x800): "WRLD",
                          ("a.esp", 0x801): "CELL",
                          ("a.esp", 0x802): "WEAP"},
                         tr.plugin_index(path)["overrides"])
        self.assertEqual([], result["skipped"]["records"])
        # The override's winning DATA is retained, not replaced by A's DATA.
        def parent(mm, size):
            header = tr.read_tes4(mm, size)
            for pos, kind, flags, form, end, _dial in tr.iter_records(
                    mm, size, header["start"]):
                if kind == b"WRLD" and form == 0x800:
                    return dict(iter_subrecords(
                        tr._record_body(mm, pos, end, flags)))[b"DATA"]
        self.assertEqual(b"\x09", tr._open_plugin(path, parent))
        after = tr.scan_profile(self.ctx, extra=[(path.name, path)])
        self.assertNotIn("Room", {g["text"] for g in after.gaps})

    def test_fill_preserves_raw_accented_master_names_without_reencoding(self):
        raw_master = b"M\xe9tal.esm\0\0"
        body = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x800)) + sub("MAST", raw_master) + sub("DATA", b"\0" * 8)
        source = (b"TES4" + struct.pack("<IIIIHH", len(body), 0, 0, 0, 44, 0) + body +
                  group("WEAP", self.weap(0x01000800, FULL="Iron Sword")))
        self.mod("M", {"Métal.esm": plugin_bytes([])})
        self.mod("A", {"Mód.esp": source})
        self.profile(["A", "M"], ["Métal.esm", "Mód.esp"])
        result = self.fill({"Iron Sword": "鐵劍"})
        path = Path(result["files"][0]["path"])
        raw = path.read_bytes()
        masters = [payload for tag, payload in iter_subrecords(_tes4_len(raw)[24:]) if tag == b"MAST"]
        self.assertEqual([raw_master, b"M\xf3d.esp\0"], masters)
        self.assertEqual({("mód.esp", 0x800): "WEAP"}, tr.plugin_index(path)["overrides"])
        self.assertEqual(source, (self.mo2 / "mods/A/Mód.esp").read_bytes())

    def test_unencodable_source_name_skips_only_that_source(self):
        self.mod("A", {"中文.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"))})
        self.mod("B", {"B.esp": self.plugin(self.weap(0x800, FULL="Steel Sword"))})
        self.profile(["B", "A"], ["中文.esp", "B.esp"])
        result = self.fill({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.assertEqual(["B.esp"], [f["source"] for f in result["files"]])
        self.assertEqual(["中文.esp"], [r["plugin"] for r in result["skipped"]["records"]])
        path = Path(result["files"][0]["path"])
        self.assertEqual(["B.esp"], tr.plugin_header(path)["masters"])
        self.assertEqual("鋼劍", tr.decode_text(tr.read_plugin_text(path)["texts"][0][5]))

    def test_fit_rejects_changed_binary_reference_even_when_skeleton_and_names_match(self):
        def npc(race, text):
            return plugin_bytes([group("NPC_", record("NPC_", 0x800,
                [sub("FULL", z(text)), sub("RNAM", struct.pack("<I", race))], compress=True))])
        result = self.fit(npc(0x123, "Mistman"), npc(0x6ABAC3, "迷霧人"))
        self.assertEqual("STALE", result["fit"])
        self.assertEqual(1, result["counts"]["content_differences"])
        self.assertEqual(0, result["counts"]["new_records"]["retyped"])
        renamed = self.mo2 / "mods/Tr/Translated.esp"
        (self.mo2 / "mods/Tr/Same.esp").rename(renamed)
        self.assertEqual("STALE", tr.translation_fit(self.mo2 / "mods/Base/Same.esp", renamed)["fit"])

    def test_fit_allows_text_in_unscanned_types_but_not_their_nontext_changes(self):
        for kind in ("ENCH", "AVIF", "LSCR", "RACE", "CLAS"):
            with self.subTest(kind=kind):
                def variant(text, data, compressed=False):
                    return plugin_bytes([group(kind, record(kind, 0x800,
                        [sub("FULL", z(text)), sub("DESC", z(text)), sub("DATA", data)], compress=compressed))])
                base = variant("Name", b"\x01")
                self.assertEqual("MATCH", self.fit(base, variant("名稱", b"\x01", True))["fit"])
                result = self.fit(base, variant("名稱", b"\x02", True))
                self.assertEqual(("STALE", 1), (result["fit"], result["counts"]["content_differences"]))

    def test_fit_never_accepts_generated_lod_plugin_copies(self):
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            with self.subTest(name=name):
                self.mod("Base", {name: self.plugin(self.weap(0x800, FULL="Iron Sword"))})
                self.mod("Tr", {name: self.plugin(self.weap(0x800, FULL="鐵劍"))})
                self.assertNotEqual("MATCH", tr.translation_fit(self.mo2 / "mods/Base" / name,
                                                               self.mo2 / "mods/Tr" / name)["fit"])

    # ------------------------------------------------------------ todo and pipeline

    def test_todo_groups_unique_texts_by_mod_with_one_context_and_leaves_out_what_was_filled(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Repeated"),
                                            self.weap(0x802, FULL="Repeated"), self.weap(0x803, FULL="Poison"))})
        self.mod("B", {"B.esp": self.plugin(self.weap(0x900, FULL="Elsewhere"))})
        self.profile(["B", "A"], ["A.esp", "B.esp"])
        dictionary = {"Iron Sword": "鐵劍"}
        result = self.fill(dictionary)
        todo = tr.cht_todo(result["scan"], result["filled"], dictionary)
        self.assertEqual(["A", "B"], [m["mod"] for m in todo["mods"]])
        a = todo["mods"][0]
        self.assertEqual((3, 2), (a["strings"], a["unique"]))
        self.assertEqual(["Repeated", "Poison"], [e["text"] for e in a["entries"]])
        self.assertEqual(2, a["entries"][0]["count"])
        self.assertEqual({"surface": "plugin_text", "plugin": "A.esp", "formid": "a.esp:000801",
                          "record": "WEAP", "subrecord": "FULL"}, a["entries"][0]["context"])
        self.assertEqual((4, 3), (todo["strings"], todo["unique"]))

    def test_todo_batches_skip_known_texts_and_mods_and_put_fillable_text_first(self):
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Localized text")])})
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Rare"), self.weap(0x801, FULL="Often"),
                                            self.weap(0x802, FULL="Often"), self.weap(0x803, FULL="Known"))})
        self.mod("Skipme 1.0", {"S.esp": self.plugin(self.weap(0x900, FULL="Skipped mod text"))})
        self.profile(["Skipme 1.0", "A", "L"], ["L.esp", "A.esp", "S.esp"])
        batches = tr.todo_batches(tr.scan_profile(self.ctx), known={"Known"}, skip_mods=("Skipme",), size=2,
                                  index=tr.glossary_index({"Rare": "稀有"}))
        self.assertEqual([["Often", "Rare"], ["Localized text"]], [[i["en"] for i in b] for b in batches])
        self.assertEqual((2, "WEAP.FULL A.esp"), (batches[0][0]["count"], batches[0][0]["where"]))

    def test_localized_resource_fill_removes_the_gap_from_todo(self):
        loc = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        self.mod("L", {"L.esp": loc, "Strings/L_english.STRINGS": strings_file([(1, "Iron Sword")])})
        self.profile(["L"], ["L.esp"])
        result = self.fill({"Iron Sword": "鐵劍"})
        todo = tr.cht_todo(result["scan"], result["filled"], {"Iron Sword": "鐵劍"})
        self.assertEqual(0, todo["strings"])

    def test_todo_keeps_player_text_but_excludes_reviewed_dev_labels_across_surfaces(self):
        self.mod("A", {"A.esp": self.plugin(self.weap(0x800, FULL="Debug room"),
                                            self.weap(0x801, FULL="Old Inn"),
                                            self.weap(0x802, FULL="zzEditorID")),
                       "Interface/Translations/UI_english.txt": "\ufeff$One\tDebug room\n$Two\tOld Inn\n".encode("utf-16-le")})
        localized = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True)
        self.mod("L", {"L.esp": localized, "Strings/L_english.STRINGS": strings_file([(1, "Old Inn")])})
        self.profile(["L", "A"], ["A.esp", "L.esp"])
        hand = self.base / "hand.json"
        hand.write_text('{"entries":{}}', encoding="utf-8")
        result = tr.cht_pipeline(self.ctx, self.base / "pipeline", hand, excluded_texts={"Debug room"})
        todo = json.loads((self.base / "pipeline/cht-todo.json").read_text(encoding="utf-8"))
        self.assertEqual({"strings": 2, "unique": 1}, todo["excluded"])
        self.assertEqual({"localized_strings": 1, "plugin_text": 1, "translation_txt": 1}, todo["surfaces"])
        self.assertEqual((3, 2), (todo["strings"], todo["unique"]))
        self.assertEqual({"Old Inn"}, {e["text"] for m in todo["mods"] for e in m["entries"]})
        self.assertEqual(1, result["coverage"]["after"]["ID"])
        self.assertEqual(["Debug room"], result["inputs"]["excluded_texts"])
        self.assertNotEqual(result["inputs"], tr.cht_pipeline_inputs(self.ctx, hand))

    def test_pipeline_localized_parent_refusal_keeps_chs_and_todo(self):
        # The localized winning parent's FULL (ID 8) is missing from its STRINGS table.
        dialog = record("DIAL", 0x800, [sub("FULL", z("Topic"))])
        response = record("INFO", 0x801, [sub("NAM1", z("干部门"))])
        source = plugin_bytes([group("DIAL", dialog +
            group(struct.pack("<I", 0x800), response, 7))])
        localized_parent = plugin_bytes([group("DIAL", record(
            "DIAL", 0x800, [sub("FULL", struct.pack("<I", 8))]))],
            masters=["A.esp"], localized=True)
        self.mod("Base", {"A.esp": source})
        self.mod("Patch", {
            "Patch.esp": localized_parent,
            "Strings/Patch_english.STRINGS": strings_file([(9, "主題")])})
        self.profile(["Base", "Patch"], ["A.esp", "Patch.esp"])
        hand = self.base / "empty.json"
        hand.write_text('{"entries":{}}', encoding="utf-8")

        result = tr.cht_pipeline(self.ctx, self.base / "localized-parent-pipeline", hand)
        todo = json.loads((self.base / "localized-parent-pipeline/cht-todo.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(1, result["coverage"]["before"]["CHS"])
        self.assertEqual(1, result["coverage"]["after"]["CHS"])
        self.assertEqual(1, result["todo"]["strings"])
        self.assertEqual({"winning parent localized FULL ID 8 is unavailable": 1},
                         result["fill"]["skipped"]["by_reason"])
        entries = [entry for mod in todo["mods"] for entry in mod["entries"]]
        self.assertEqual([("干部门", "CHS")],
                         [(entry["text"], entry["class"]) for entry in entries])
        self.assertEqual(source, (self.mo2 / "mods/Base/A.esp").read_bytes())

    def test_pipeline_fills_localized_npc_full_fields_and_rebuilds_safely(self):
        plugin = "NPC Appearances Local.esp"
        source_targets = [
            (0x0F1A49, "矮人高级炼金术士护手", "矮人高階煉金術士護手", 101, "矮人短稱"),
            (0x045BE0, "精灵高级炼金术士护手", "精靈高階煉金術士護手", 102, "精靈短稱"),
            (0x102D63, "翠琉璃高级毁灭护甲", "翠琉璃高階毀滅護甲", 103, "琉璃短稱"),
        ]
        source_records = []
        for index, (form_id, source_text, _target, string_id, _short) in enumerate(source_targets):
            source_records.append(record("NPC_", form_id, [
                sub("EDID", z(f"Npc_{index}")),
                sub("FULL", z(source_text)),
                sub("SHRT", struct.pack("<I", string_id)),
                sub("RNAM", struct.pack("<I", 0x01000500 + index)),
                sub("ACBS", bytes((index + 1, 2, 3, 4))),
                sub("ZZZZ", bytes((9, 8, 7, index))),
            ], compress=True))
        source = plugin_bytes([group("NPC_", b"".join(source_records))], localized=True)
        strings = strings_file([(sid, short) for _form, _src, _dst, sid, short in source_targets])
        wrong_table = strings_file(
            [(sid, f"Wrong DLSTRINGS {sid}")
             for _form, _src, _dst, sid, _short in source_targets], "dlstrings")
        self.mod("NPC Data", {
            plugin: source,
            "Strings/NPC Appearances Local_english.STRINGS": strings,
            "Strings/NPC Appearances Local_english.DLSTRINGS": wrong_table,
        })
        self.profile(["NPC Data"], [plugin])
        source_path = self.mo2 / "mods/NPC Data" / plugin
        hand = self.base / "npc-hand.json"
        hand.write_text(json.dumps({"entries": {
            source_text: target
            for _form, source_text, target, _sid, _short in source_targets
        }}), encoding="utf-8")

        def values_by_record(path):
            values = {}
            parsed = tr.read_plugin_text(path)
            self.assertEqual([], parsed["errors"])
            for _origin, object_id, kind, subrecord, occurrence, value in parsed["texts"]:
                if kind == "NPC_" and subrecord in ("FULL", "SHRT"):
                    self.assertIsInstance(value, bytes)
                    values[(object_id, subrecord, occurrence)] = tr.decode_text(value)
            return values

        def assert_winning_values(scan, path):
            values = values_by_record(path)
            for form_id, _source_text, target, string_id, short in source_targets:
                self.assertEqual(
                    path, scan.record_winners[(plugin.casefold(), form_id)])
                self.assertEqual(target, values[(form_id, "FULL", 0)])
                self.assertEqual(short, values[(form_id, "SHRT", 0)])

        first = tr.cht_pipeline(self.ctx, self.base / "npc-first-pipeline", hand)
        self.assertEqual((3, 0), (first["coverage"]["before"]["CHS"],
                                 first["coverage"]["after"]["CHS"]))
        self.assertEqual(0, first["todo"]["strings"])
        self.assertEqual({}, first["fill"]["skipped"]["by_reason"])
        self.assertEqual(1, len(first["fill"]["files"]))
        first_item = first["fill"]["files"][0]
        first_path = Path(first_item["path"])
        self.assertFalse(tr.plugin_header(first_path)["localized"])
        assert_winning_values(first["scan_after"], first_path)
        self.assertEqual(npc_nontext_payloads(source_path),
                         npc_nontext_payloads(first_path))
        self.assertEqual(source, source_path.read_bytes())

        first_plugins = {}
        for item in first["fill"]["files"]:
            name = Path(item["path"]).name
            data = Path(item["path"]).read_bytes()
            first_plugins[name.casefold()] = data
            self.mod(tr.FILL_MOD, {name: data})
        for item in first["fill"]["resource_files"]:
            self.mod(tr.FILL_MOD, {item["relative"]: Path(item["path"]).read_bytes()})
        self.profile([tr.FILL_MOD, "NPC Data"],
                     [plugin, *[Path(item["path"]).name
                                for item in first["fill"]["files"]]])

        second = tr.cht_pipeline(self.ctx, self.base / "npc-second-pipeline", hand)
        second_plugins = {Path(item["path"]).name.casefold():
                          Path(item["path"]).read_bytes()
                          for item in second["fill"]["files"]}
        self.assertEqual(first_plugins, second_plugins)
        self.assertEqual((0, 0), (second["coverage"]["before"]["CHS"],
                                 second["coverage"]["after"]["CHS"]))
        self.assertEqual(0, second["todo"]["strings"])
        second_path = Path(second["fill"]["files"][0]["path"])
        assert_winning_values(second["scan_after"], second_path)
        self.assertEqual(npc_nontext_payloads(source_path),
                         npc_nontext_payloads(second_path))
        self.assertEqual(source, source_path.read_bytes())

    def test_localized_npc_fill_refuses_unresolved_other_string_ids(self):
        plugin = "NPC Appearances Local.esp"
        source = plugin_bytes([group("NPC_", record("NPC_", 0x0F1A49, [
            sub("FULL", z("矮人高级炼金术士护手")),
            sub("SHRT", struct.pack("<I", 77)),
            sub("RNAM", struct.pack("<I", 0x01000500)),
        ]))], localized=True)
        self.mod("NPC Data", {plugin: source})
        self.profile(["NPC Data"], [plugin])
        hand = self.base / "npc-hand.json"
        hand.write_text(json.dumps({"entries": {
            "矮人高级炼金术士护手": "矮人高階煉金術士護手"}}), encoding="utf-8")

        result = tr.cht_pipeline(self.ctx, self.base / "npc-missing-id", hand)
        self.assertEqual((1, 1), (result["coverage"]["before"]["CHS"],
                                 result["coverage"]["after"]["CHS"]))
        self.assertEqual(1, result["todo"]["strings"])
        self.assertEqual([], result["fill"]["files"])
        self.assertEqual({"SHRT ID 77: localized resource unavailable": 1},
                         result["fill"]["skipped"]["by_reason"])
        self.assertEqual(source, (self.mo2 / "mods/NPC Data" / plugin).read_bytes())

    def test_unsupported_localized_inline_layout_remains_refused(self):
        plugin = "Localized Weapon.esp"
        source = plugin_bytes([group("WEAP", record(
            "WEAP", 0x800, [sub("FULL", z("铁剑"))]))], localized=True)
        self.mod("Weapons", {plugin: source})
        self.profile(["Weapons"], [plugin])
        hand = self.base / "weapon-hand.json"
        hand.write_text(json.dumps({"entries": {"铁剑": "鐵劍"}}), encoding="utf-8")

        result = tr.cht_pipeline(self.ctx, self.base / "unsupported-localized", hand)
        self.assertEqual((1, 1), (result["coverage"]["before"]["CHS"],
                                 result["coverage"]["after"]["CHS"]))
        self.assertEqual(1, result["todo"]["strings"])
        self.assertEqual([], result["fill"]["files"])
        self.assertEqual({"localized inline record type not audited": 1},
                         result["fill"]["skipped"]["by_reason"])
        self.assertEqual(source, (self.mo2 / "mods/Weapons" / plugin).read_bytes())

    def test_generated_copied_field_without_validated_replacement_uses_source_class(self):
        source = plugin_bytes([group("DIAL", record(
            "DIAL", 0x800, [sub("FULL", z("干部门"))]))])
        copied = plugin_bytes([group("DIAL", record(
            "DIAL", 0x00000800, [sub("FULL", z("干部门"))]))],
            masters=["A.esp"])
        self.mod("Base", {"A.esp": source})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: copied})
        self.profile([tr.FILL_MOD, "Base"], ["A.esp", tr.FILL_NAME])

        scan = tr.scan_profile(self.ctx)
        self.assertEqual(1, scan.report["overall"]["CHS"])
        self.assertEqual(["干部门"], [gap["text"] for gap in scan.gaps])
        self.assertEqual(["干部门"], [gap["text"] for gap in scan.refill_gaps])

    def test_pipeline_rebuild_validates_installed_conversion_and_preserves_fill(self):
        source_text, target_text = "Moldy Troll Fat", "發霉的巨魔脂肪"
        self.assertEqual("CHT", tr.classify_source(target_text))
        self.assertEqual("CHT", tr.classify(target_text))
        self.mod("Base", {"Base.esp": self.plugin(
            self.weap(0x800, FULL=source_text))})
        self.profile(["Base"], ["Base.esp"])
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {source_text: target_text}}),
                        encoding="utf-8")

        first = tr.cht_pipeline(self.ctx, self.base / "first-pipeline", hand)
        self.assertEqual(0, first["coverage"]["after"]["CHS"])
        first_plugins = {}
        for item in first["fill"]["files"]:
            name = Path(item["path"]).name
            data = Path(item["path"]).read_bytes()
            first_plugins[name.casefold()] = data
            self.mod(tr.FILL_MOD, {name: data})
        first_resources = {}
        for item in first["fill"]["resource_files"]:
            relative = item["relative"]
            data = Path(item["path"]).read_bytes()
            first_resources[relative.casefold()] = data
            self.mod(tr.FILL_MOD, {relative: data})
        self.profile([tr.FILL_MOD, "Base"],
                     ["Base.esp", *[Path(item["path"]).name
                                    for item in first["fill"]["files"]]])

        second = tr.cht_pipeline(self.ctx, self.base / "second-pipeline", hand)
        second_plugins = {Path(item["path"]).name.casefold():
                          Path(item["path"]).read_bytes()
                          for item in second["fill"]["files"]}
        second_resources = {item["relative"].casefold():
                            Path(item["path"]).read_bytes()
                            for item in second["fill"]["resource_files"]}
        self.assertEqual(first_plugins, second_plugins)
        self.assertEqual(first_resources, second_resources)
        self.assertEqual(0, second["coverage"]["after"]["CHS"])

    def test_pipeline_writes_every_artifact_and_projects_the_new_percentage(self):
        self.mod("Base", {"Same.esp": self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Todo me"))})
        self.mod("T", {"Same.esp": self.plugin(self.weap(0x800, FULL="鐵劍"))})
        self.mod("Only", {"Only.esp": self.plugin(self.weap(0x900, FULL="Iron Sword"))})
        self.profile(["Base", "Only", "T"], ["Same.esp", "Only.esp"])
        hand = self.base / "hand.json"
        hand.write_text(json.dumps({"entries": {"Todo me": "待辦"}}), encoding="utf-8")
        out = self.base / "pipeline"
        summary = tr.cht_pipeline(self.ctx, out, hand)
        for name in ("cht-fit.json", "cht-dictionary-harvested.json", "cht-fill-summary.json", "cht-todo.json"):
            self.assertTrue((out / name).is_file(), name)
        self.assertEqual((1, 1, 2), (summary["dictionary"]["hand"], summary["dictionary"]["harvested"],
                                     summary["dictionary"]["merged"]))
        self.assertEqual((0.0, 100.0), (summary["coverage"]["before"]["percent_cht"],
                                          summary["coverage"]["after"]["percent_cht"]))
        self.assertEqual(0, summary["todo"]["strings"])
        self.assertEqual(2, len(summary["fill"]["files"]))
        saved = json.loads((out / "cht-fill-summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["coverage"], saved["coverage"])


def _tes4_len(data):
    return data[:24 + struct.unpack_from("<I", data, 4)[0]]


if __name__ == "__main__":
    unittest.main()
