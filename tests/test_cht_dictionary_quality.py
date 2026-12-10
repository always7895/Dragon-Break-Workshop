"""Offline quality checks for the shipped hand dictionary (canon names, glossary leaks, harvest filter)."""
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
import modops_translate as tr  # noqa: E402

NON_CANON = (
    ("Cyrodiil", "西羅帝爾|賽洛迪爾", None), ("Skeever", "斯基弗", None), ("Draugr", "屍鬼", None), ("Forsworn", "背誓者", None),
    ("Falkreath", "法克瑞斯|弗克瑞斯|福克瑞斯", None), ("Morthal", "莫薩爾", None), ("Winterhold", "凜冬城", None), ("Miraak", "米拉克", None),
    ("Dawnguard", "黎明守衛", None), ("Helgen", "赫爾根", None), ("Kynareth", "凱娜瑞(?!絲)", None), ("Chaurus", "鉗蟲", None),
    ("Mammoth", "猛瑪象|猛獁象", None), ("Atronach", "亞創", None), ("Magicka", "魔力", 400), ("Stamina", "耐力|體力", 400),
    (r"\bGreat War\b", "(?<!浩)大戰(?!爭)", None), ("Whiterun", "雪漫|白漆", None), ("Dragonhide", "龍皮術重甲|龍皮術輕甲", None),
    ("Morthal", "莫薩|莫索", None), ("Falkreath", "法克里斯|福克雷斯", None), ("Helgen", "海爾根", None), ("Kynareth", "凱納瑞斯", None),
    ("Dawnguard", "曙光守衛|破曉守衛", None), ("Sovngarde", "索加德", None), ("Argonian", "阿爾戈尼亞|阿格尼安", None), ("Dunmer", "敦墨", None))
NON_CANON_RE = tuple((t, re.compile(t, re.I), re.compile(bad), lim) for t, bad, lim in NON_CANON)
ALREADY_RE = re.compile(r"\balready\b")
SOFT_TERMS = frozenset(("Skyrim", "Follower", "Dragonhide", "Fear", "Fury", "Calm", "Flames", "Invisibility", "Courage",
    "Alchemy", "Archery", "Conjuration", "Destruction", "Illusion", "Restoration", "Alteration", "Smithing", "Perk",
    "Rage", "Stagger", "Terror", "Seeker", "Oblivion", "Dungeon", "Speech", "One-handed", "Poison Resistance",
    "Shock Resistance", "Frost Resistance", "Debilitation"))
EXEMPT_KEYS = frozenset((
    ("Feather", "da51757be4ce"), ("Feather", "a73ee0a24b41"), ("Feather", "e98b0317e2cb"), ("Feather", "3b7b20ec2ef5"),
    ("Feather", "ad8a9948f331"), ("Feather", "2c76f3299162"), ("Harmony", "a64c51d5242c"), ("Rout", "edc99cb676da"),
    ("Blades", "6a488e32cb96"), ("Blades", "06de63f3f9ac"), ("Blades", "bc095c6d5a19"), ("Blades", "263a3b4fff35"),
    ("Blades", "0186603ad4d9"), ("Blades", "f9c153a21d06"), ("Blades", "94e8a8e6e6bc"), ("Blades", "0dfa60ed5868"), ("Blades", "d7c3c1c6315b"), ("Blades", "6293b493bab7"),
    ("Rally", "7fd8e51951d2"), ("Cabbage", "8199c74b4158"), ("Conjure Seeker", "3c4e2ded85c0"), ("Flaming Familiar", "a579f066e3bd"),
    ("Health", "eb01e2eb9843"), ("Fast Healing", "f13661097e77"), ("Feather", "b510ef97c868"), ("Flaming Familiar", "bb1fadd3780e"),
    ("Flaming Familiar", "95e59f59b03e"), ("Frost Rune", "04f9d04a8d9c"), ("Frostbite", "ae8b9c575ad6"), ("Frostbite", "89fd3a066702"), ("Grelod", "bb6e45716003"), ("Healing Hands", "8334219770f7"),
    ("Ironflesh", "b510ef97c868"), ("Khalbad's Rest", "a9ad98d32d9b"), ("Soul Trap", "62f680e17e85"), ("Soul Trap", "ceccaa674fb4"),
    ("Stendarr's Aura", "a4eb59fcc6d4"), ("The Companions", "1e6c87533f8e"), ("The Companions", "73705e4fff4e"),
    ("The Companions", "677b0057a55c"), ("The Companions", "5db51f4ef89b"), ("Turn Undead", "f13661097e77")))
SKIP_PREFIX = ("Scroll of", "Spell Tome", "Staff of", "Wearable Lanterns Warning", "I have met Molag Bal",
               "I've convinced Grelod", "The mother of Aventus Aretino")

class DictionaryQualityTests(unittest.TestCase):
    def test_shipped_dictionary_glossary_tokens_and_harvest_guards(self):
        entries = json.loads((REPO / "config" / "cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        overrides = json.loads((REPO / "config" / "cht-glossary-overrides.json").read_text(encoding="utf-8"))["overrides"]
        official = {r["english"]: r["choose"] for r in overrides}
        for term, exp in (("Cyrodiil", "賽瑞迪爾"), ("Skeever", "惡鼠"), ("Draugr", "諾德亡靈"), ("Forsworn", "棄誓者"),
                          ("Falkreath", "佛克瑞斯"), ("Morthal", "墨索爾"), ("Winterhold", "冬堡"), ("Miraak", "秘拉克"),
                          ("Dawnguard", "暮光守衛"), ("Helgen", "聖地鎮"), ("Kynareth", "凱娜瑞絲"), ("Chaurus", "巢蟻"),
                          ("Mammoth", "長毛象"), ("Atronach", "元素"), ("Magicka", "法力"), ("Stamina", "精力")):
            self.assertEqual(exp, official.get(term), term)
        active = [
            (row["english"], row["choose"], re.compile(r"(?<![A-Za-z])" + re.escape(row["english"]) + r"(?![A-Za-z])"))
            for row in overrides
            if row["english"] not in SOFT_TERMS
        ]
        terms = sorted({term for term, _choose, _pat in active}, key=len, reverse=True)
        any_pat = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![A-Za-z])") if terms else None
        cands = (
            [
                (k, v, hashlib.sha1(k.encode("utf-8")).hexdigest()[:12])
                for k, v in entries.items()
                if not k.startswith(SKIP_PREFIX) and any_pat.search(k)
            ]
            if any_pat is not None
            else []
        )
        probs = [
            (term, choose, k[:40])
            for term, choose, pat in active
            for k, v, kh in cands
            if choose not in v and pat.search(k) and (term, kh) not in EXEMPT_KEYS
        ]
        self.assertEqual([], probs)
        self.assertEqual([], [(t, k[:40]) for k, v in entries.items() for t, t_re, bad_re, lim in NON_CANON_RE
                              if (lim is None or len(k) < lim) and t_re.search(k) and bad_re.search(v)])
        self.assertEqual([], [k[:40] for k, v in entries.items() if tr.batch_problems(k, v)])
        idx = tr.glossary_index({"Master ({})": "大師 ({})", "Master Wizard": "大師級巫師"})
        self.assertTrue("master" not in idx and "master wizard" in idx)
        self.assertEqual([], [k[:40] for k, v in entries.items() if "({})" in v and not k.endswith("({})")])
        self.assertEqual([], [k[:40] for k, v in entries.items() if ALREADY_RE.search(v)])
        for k in ("黑檀岩長劍", "竹筐後背包：鮮花", "薩里克"):
            self.assertEqual("CHT", tr.classify_source(k))
        self.assertEqual("CHS", tr.classify_source("我万分感激"))
        self.assertTrue(tr.broken_cht_copy("BLABLA", "AudioTemplate奶牛") and tr.broken_cht_copy("Fortify Magic Resist", "AudioTemplateAtronach風暴"))
        self.assertFalse(any(tr.broken_cht_copy(a, b) for a, b in (("SkyUI Settings", "SkyUI設定"), ("Iron Sword", "鐵劍"), ("NPC Name", "NPC名稱"))))
        for k in ("BLABLA", "Animal Strength", "Completionist: Tracker (Misc Handler)", "Fortify Magic Resist",
                  "Grahl Eyeballs", "Hirstaang Forest", "Rotfiend Abilities", "SprigganFX Ability"):
            self.assertTrue(k in entries and not re.search(r"AudioTemplate|[A-Za-z]{4,}[一-鿿]", entries[k]) and "奶牛" not in entries[k], k)

if __name__ == "__main__":
    unittest.main()
