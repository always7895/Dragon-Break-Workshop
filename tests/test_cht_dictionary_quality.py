"""Offline quality checks for the shipped hand dictionary (canon names, glossary leaks, harvest filter)."""
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import modops_translate as tr  # noqa: E402

# (English term, known non-canon rendering, max key length or None).
# config/cht-glossary-overrides.json holds the official form of every term.
NON_CANON = (
    ("Cyrodiil", "西羅帝爾|賽洛迪爾", None),
    ("Skeever", "斯基弗", None),
    ("Draugr", "屍鬼", None),
    ("Forsworn", "背誓者", None),
    ("Falkreath", "法克瑞斯|弗克瑞斯|福克瑞斯", None),
    ("Morthal", "莫薩爾", None),
    ("Winterhold", "凜冬城", None),
    ("Miraak", "米拉克", None),
    ("Dawnguard", "黎明守衛", None),
    ("Helgen", "赫爾根", None),
    ("Kynareth", "凱娜瑞(?!絲)", None),
    ("Chaurus", "鉗蟲", None),
    ("Mammoth", "猛瑪象|猛獁象", None),
    ("Atronach", "亞創", None),
    ("Magicka", "魔力", 400),
    ("Stamina", "耐力|體力", 400),
    (r"\bGreat War\b", "(?<!浩)大戰(?!爭)", None),  # official and owner 2026-11-26: Great War is 浩大戰爭
    ("Whiterun", "雪漫|白漆", None),  # official and owner 2026-11-26: Whiterun is 白漫城
    ("Dragonhide", "龍皮術重甲|龍皮術輕甲", None),
    ("Morthal", "莫薩|莫索", None),
    ("Falkreath", "法克里斯|福克雷斯", None),
    ("Helgen", "海爾根", None),
    ("Kynareth", "凱納瑞斯", None),
    ("Dawnguard", "曙光守衛|破曉守衛", None),
    ("Sovngarde", "索加德", None),
    ("Argonian", "阿爾戈尼亞|阿格尼安", None),
    ("Dunmer", "敦墨", None),
)


# Override terms that are ordinary words, skill/school/spell names or effect words; their
# rendering varies with the sentence (Skyrim -> 天際, Fear -> 恐懼 ...), so they are not enforced here.
SOFT_TERMS = frozenset((
    "Skyrim", "Follower", "Dragonhide", "Fear", "Fury", "Calm", "Flames", "Invisibility", "Courage",
    "Alchemy", "Archery", "Conjuration", "Destruction", "Illusion", "Restoration", "Alteration",
    "Smithing", "Perk", "Rage", "Stagger", "Terror", "Seeker", "Oblivion", "Dungeon",
    "Speech", "One-handed", "Poison Resistance", "Shock Resistance", "Frost Resistance",
    "Debilitation"))
# Reviewed per-key exemptions (term, sha1 of the key [:12]): a spell or ability name inside a school
# description, a generic "companions" (King Edward), "Blades" as the Nine Divines' blades, Cabbage,
# (3 Blades keys are base debt: 刀鋒隊/刀鋒會 instead of 刀鋒衛士), and 4 texts whose translation legitimately leaves a place name out.
EXEMPT_KEYS = frozenset((
    ('Feather', 'da51757be4ce'),  # Kyne's Feather is an item, not the Feather spell (羽落術)
    ('Feather', 'a73ee0a24b41'),
    ('Feather', 'e98b0317e2cb'),
    ('Feather', '3b7b20ec2ef5'),
    ('Feather', 'ad8a9948f331'),
    ('Feather', '2c76f3299162'),
    ('Harmony', 'a64c51d5242c'),  # a handwritten note, the word is not the spell
    ('Rout', 'edc99cb676da'),  # the word in a book's structure outline, not the spell
    ('Blades', '6a488e32cb96'),
    ('Blades', '06de63f3f9ac'),
    ('Blades', 'bc095c6d5a19'),
    ('Blades', '263a3b4fff35'),
    ('Blades', '0186603ad4d9'),
    ('Blades', 'f9c153a21d06'),
    ('Blades', '94e8a8e6e6bc'),
    ('Blades', '0dfa60ed5868'),
    ('Rally', '7fd8e51951d2'),
    ('Cabbage', '8199c74b4158'),
    ('Conjure Seeker', '3c4e2ded85c0'),
    ('Flaming Familiar', 'a579f066e3bd'),  # the official spell name Conjure Flaming Familiar is 召喚火焰魔寵
    ('Health', 'eb01e2eb9843'),  # a greeting (健康), not the Health attribute
    ('Fast Healing', 'f13661097e77'),
    ('Feather', 'b510ef97c868'),
    ('Flaming Familiar', 'bb1fadd3780e'),
    ('Flaming Familiar', '95e59f59b03e'),
    ('Frost Rune', '04f9d04a8d9c'),
    ('Grelod', 'bb6e45716003'),
    ('Healing Hands', '8334219770f7'),
    ('Ironflesh', 'b510ef97c868'),
    ("Khalbad's Rest", 'a9ad98d32d9b'),
    ('Soul Trap', '62f680e17e85'),
    ('Soul Trap', 'ceccaa674fb4'),
    ("Stendarr's Aura", 'a4eb59fcc6d4'),
    ('The Companions', '1e6c87533f8e'),
    ('The Companions', '73705e4fff4e'),
    ('The Companions', '677b0057a55c'),
    ('The Companions', '5db51f4ef89b'),
    ('Turn Undead', 'f13661097e77'),
))
OMITTED = ("Wearable Lanterns Warning", "I have met Molag Bal", "I've convinced Grelod",
           "The mother of Aventus Aretino")
SKIP_PREFIX = ("Scroll of", "Spell Tome", "Staff of")


def shipped():
    path = REPO / "config" / "cht-dictionary.json"
    return json.loads(path.read_text(encoding="utf-8"))["entries"]


class DictionaryQualityTests(unittest.TestCase):
    def test_values_use_the_official_form_of_glossary_terms(self):
        overrides = json.loads((REPO / "config" / "cht-glossary-overrides.json")
                               .read_text(encoding="utf-8"))["overrides"]
        official = {row["english"]: row["choose"] for row in overrides}
        for term, expected in (("Cyrodiil", "賽瑞迪爾"), ("Skeever", "惡鼠"),
                               ("Draugr", "諾德亡靈"), ("Forsworn", "棄誓者"),
                               ("Falkreath", "佛克瑞斯"), ("Morthal", "墨索爾"),
                               ("Winterhold", "冬堡"), ("Miraak", "秘拉克"),
                               ("Dawnguard", "暮光守衛"), ("Helgen", "聖地鎮"),
                               ("Kynareth", "凱娜瑞絲"), ("Chaurus", "巢蟻"),
                               ("Mammoth", "長毛象"), ("Atronach", "元素"),
                               ("Magicka", "法力"), ("Stamina", "精力")):
            self.assertEqual(expected, official.get(term), term)
        problems = []
        entries = shipped()
        for row in overrides:
            term, choose = row["english"], row["choose"]
            if term in SOFT_TERMS:
                continue
            pattern = re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])")
            for key, value in entries.items():
                digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
                if (not key.startswith(SKIP_PREFIX + OMITTED) and pattern.search(key)
                        and (term, digest) not in EXEMPT_KEYS and choose not in value):
                    problems.append((term, choose, key[:40]))
        self.assertEqual([], problems)
        problems = []
        for key, value in entries.items():
            for term, bad, limit in NON_CANON:
                if (re.search(term, key, re.I) and (limit is None or len(key) < limit)
                        and re.search(bad, value)):
                    problems.append((term, key[:40]))
        self.assertEqual([], problems)

    def test_every_value_keeps_the_tokens_and_line_breaks_of_its_key(self):
        bad = [k[:40] for k, v in shipped().items() if tr.batch_problems(k, v)]
        self.assertEqual([], bad)

    def test_no_glossary_placeholder_leaks_into_the_dictionary(self):
        entries = shipped()
        # A placeholder label is kept, but it must never become an enforced glossary term.
        index = tr.glossary_index({"Master ({})": "大師 ({})", "Master Wizard": "大師級巫師"})
        self.assertNotIn("master", index)
        self.assertIn("master wizard", index)
        # Skill-rank labels such as "Adept ({})" legitimately keep their placeholder.
        self.assertEqual([], [k[:40] for k, v in entries.items()
                              if "({})" in v and not k.endswith("({})")])

    def test_no_stray_english_word_already_in_values(self):
        self.assertEqual([], [k[:40] for k, v in shipped().items()
                              if re.search(r"\balready\b", v)])

    def test_traditional_script_sources_are_never_dictionary_keys_as_chs(self):
        for key in ("黑檀岩長劍", "竹筐後背包：鮮花", "薩里克"):
            self.assertEqual("CHT", tr.classify_source(key))
        self.assertEqual("CHS", tr.classify_source("我万分感激"))

    def test_harvest_rejects_an_edid_glued_to_the_chinese_value(self):
        self.assertTrue(tr.broken_cht_copy("BLABLA", "AudioTemplate奶牛"))
        self.assertTrue(tr.broken_cht_copy("Fortify Magic Resist", "AudioTemplateAtronach風暴"))
        self.assertFalse(tr.broken_cht_copy("SkyUI Settings", "SkyUI設定"))
        self.assertFalse(tr.broken_cht_copy("Iron Sword", "鐵劍"))
        self.assertFalse(tr.broken_cht_copy("NPC Name", "NPC名稱"))

    def test_the_eight_broken_harvest_keys_have_hand_entries(self):
        entries = shipped()
        for key in ("BLABLA", "Animal Strength", "Completionist: Tracker (Misc Handler)",
                    "Fortify Magic Resist", "Grahl Eyeballs", "Hirstaang Forest",
                    "Rotfiend Abilities", "SprigganFX Ability"):
            self.assertIn(key, entries)
            self.assertFalse(re.search(r"AudioTemplate|[A-Za-z]{4,}[一-鿿]", entries[key]), key)
            self.assertNotIn("奶牛", entries[key])


if __name__ == "__main__":
    unittest.main()
