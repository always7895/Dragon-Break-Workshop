"""Owner terminology layer (T6c): Aedra 聖靈, Daedra 魔神, Daedric 魔神. Synthetic data only."""
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_closure as cl
import modops_model_translate as mt
import modops_owner_terms as ot
import modops_translate as tr

REAL = Path(fixture.ROOT) / "config" / "cht-owner-terms.json"

def strings_table(kind, entries):
    """A STRINGS (kind "strings") or DLSTRINGS/ILSTRINGS table from {id: text}."""
    directory, body = bytearray(), bytearray()
    for sid, text in entries.items():
        directory += struct.pack("<II", sid, len(body))
        raw = (text if isinstance(text, bytes) else text.encode("utf-8")) + b"\0"
        if kind != "strings":
            body += struct.pack("<I", len(raw))
        body += raw
    return struct.pack("<II", len(entries), len(body)) + bytes(directory) + bytes(body)

def txt(lines):
    return b"\xff\xfe" + "".join(f"{k}\t{v}\r\n" for k, v in lines).encode("utf-16-le")

class RuleLoading(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="owner-terms-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, rules, schema=ot.SCHEMA):
        path = self.root / "terms.json"
        path.write_text(json.dumps({"schema": schema, "rules": rules}), encoding="utf-8")
        return path

    def test_shipped_rules(self):
        rules = {r.id: r for r in ot.load_rules(REAL)}
        self.assertEqual({"aedra", "aedric", "daedra", "daedric"}, set(rules))
        for rid in ("aedra", "aedric", "daedra", "daedric"):
            self.assertEqual((), rules[rid].pairs)
            self.assertTrue(rules[rid].scope and rules[rid].reason)
        self.assertTrue({"伊德拉", "聖靈", "創世神"} <= set(rules["aedra"].accept))
        self.assertTrue({"伊德拉", "聖靈", "創世神"} <= set(rules["aedric"].accept))
        self.assertTrue({"迪德拉", "魔神", "魔族", "魔侯", "外來神"} <= set(rules["daedra"].accept))
        self.assertTrue({"迪德拉", "魔神", "魔族", "魔侯", "外來神"} <= set(rules["daedric"].accept))
        # Context-appropriate forms are preserved untouched (no mechanical rewrite)
        self.assertEqual("伊德拉與迪德拉", ot.apply("Aedra and Daedra", "伊德拉與迪德拉", tuple(rules.values())))
        self.assertEqual("創世神與魔族", ot.apply("Aedra and Daedra", "創世神與魔族", tuple(rules.values())))
        self.assertEqual("聖靈與魔神", ot.apply("Aedra and Daedra", "聖靈與魔神", tuple(rules.values())))
    def test_trigger_is_a_word_boundary(self):
        rules = ot.load_rules(REAL)
        by_id = {r.id: r for r in rules}
        self.assertTrue(by_id["daedra"].matches("The Daedra attack."))
        self.assertTrue(by_id["daedra"].matches("a daedra lord"))
        self.assertFalse(by_id["daedra"].matches("DaedraFont"))
        self.assertFalse(by_id["daedra"].matches("Daedric Prince"))
        self.assertTrue(by_id["daedric"].matches("Daedric artifact"))
        self.assertFalse(by_id["daedric"].matches("DaedricFont"))
        self.assertTrue(by_id["aedra"].matches("Aedra and Daedra"))
        self.assertFalse(by_id["aedra"].matches("Daedra"))

    def test_malformed_files_fail_closed(self):
        good = {"id": "x", "trigger": "\\bx\\b", "replace": [["甲", "乙"]], "scope": "s", "reason": "r"}
        self.assertEqual(1, len(ot.load_rules(self.write([good]))))
        for bad in ({**good, "trigger": "("}, {**good, "replace": []}, {**good, "replace": [["甲", "甲"]]},
                    {**good, "replace": [["甲", "乙"], ["乙", "丙"]]}, {**good, "scope": ""},
                    {**good, "flags": "x"}, {**good, "id": ""}):
            with self.assertRaises(ValueError):
                ot.load_rules(self.write([bad]))
        with self.assertRaises(ValueError):
            ot.load_rules(self.write([good], schema="other"))
        with self.assertRaises(ValueError):
            ot.load_rules(self.write([good, good]))
        self.assertEqual((), ot.load_rules(self.root / "missing.json"))

    def test_apply(self):
        rules = ot.load_rules(self.write([
            {"id": "aedra", "trigger": r"(?<![>A-Za-z])Aedra\b", "flags": "i", "replace": [["創世神", "聖靈"]], "scope": "s", "reason": "r"},
            {"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"], ["外來神", "魔神"]], "scope": "s", "reason": "r"},
            {"id": "daedric", "trigger": r"\bDaedric\b", "flags": "i", "replace": [["魔族", "魔神"]], "scope": "s", "reason": "r"},
        ]))
        self.assertEqual("聖靈與魔神", ot.apply("Aedra and Daedra", "創世神與外來神", rules))
        self.assertEqual("魔神王子", ot.apply("Daedric Prince", "魔族王子", rules))
        self.assertEqual("魔神神器", ot.apply("A daedric artifact", "魔族神器", rules))
        self.assertEqual("魔族", ot.apply("Dragon", "魔族", rules))  # trigger absent: untouched
        self.assertEqual("魔神護甲", ot.apply("Daedric Armor", "魔神護甲", rules))  # idempotent
        self.assertEqual({"Daedra": "魔神", "Elf": "魔族"},
                         ot.apply_table({"Daedra": "魔族", "Elf": "魔族"}, rules))
        self.assertEqual([("daedra", "魔族", "魔神")], ot.old_forms("Daedra", "魔族", rules))
        self.assertEqual([], ot.old_forms("Daedra", "魔神", rules))

SYNTH_RULES = [
    {"id": "aedra", "trigger": r"(?<![>A-Za-z])Aedra\b", "flags": "i", "replace": [["創世神", "聖靈"]], "scope": "s", "reason": "r"},
    {"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"], ["外來神", "魔神"]], "scope": "s", "reason": "r"},
    {"id": "daedric", "trigger": r"\bDaedric\b", "flags": "i", "replace": [["魔族", "魔神"]], "scope": "s", "reason": "r"},
]


class ApplicationOrder(unittest.TestCase):
    def _with_synth(self):
        td = tempfile.TemporaryDirectory(prefix="owner-terms-")
        self.addCleanup(td.cleanup)
        p = Path(td.name) / "terms.json"
        p.write_text(json.dumps({"schema": ot.SCHEMA, "rules": SYNTH_RULES}, ensure_ascii=False), encoding="utf-8")
        return mock.patch.object(ot, "DEFAULT_PATH", p)

    def test_owner_beats_official_hand_override_and_model(self):
        official = {"Daedra": "魔族", "Aedra and Daedra": "創世神與外來神", "Daedric Prince": "魔族王子"}
        hand = {"The Daedra": "魔族們"}
        overrides = {"Daedric Forge": "魔族熔爐"}
        learned = {"Daedra Cult": "魔族教團", "Plain": "魔族"}
        with self._with_synth():
            table = mt._authority_tables(official, hand, overrides, learned)
        self.assertEqual("魔神", table["Daedra"])
        self.assertEqual("聖靈與魔神", table["Aedra and Daedra"])
        self.assertEqual("魔神王子", table["Daedric Prince"])
        self.assertEqual("魔神們", table["The Daedra"])
        self.assertEqual("魔神熔爐", table["Daedric Forge"])
        self.assertEqual("魔神教團", table["Daedra Cult"])
        self.assertEqual("魔族", table["Plain"])

    def test_fill_dictionary_applies_layer_last(self):
        sc = type("S", (), {"gaps": [], "refill_gaps": []})()
        with self._with_synth():
            usable, _rejected = tr._usable_fill_dictionary(sc, {"Daedra": "魔族", "Aedra": "創世神"})
        self.assertEqual({"Daedra": "魔神", "Aedra": "聖靈"}, usable)

    def test_rules_digest_changes_with_rule_file(self):
        base = mt._rules_digest({}, {}, {}, {}, (), ())
        self.assertEqual(base, mt._rules_digest({}, {}, {}, {}, (), ()))
        temp = tempfile.TemporaryDirectory(prefix="owner-terms-")
        self.addCleanup(temp.cleanup)
        copy = Path(temp.name) / "cht-owner-terms.json"
        copy.write_bytes(REAL.read_bytes())
        self.assertEqual(ot.digest(REAL), ot.digest(copy))
        data = json.loads(copy.read_text(encoding="utf-8"))
        data["rules"][0]["replace"] = [["創世神", "聖靈們"]]
        copy.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertNotEqual(ot.digest(REAL), ot.digest(copy))
        with mock.patch.object(ot, "DEFAULT_PATH", copy):
            self.assertNotEqual(base, mt._rules_digest({}, {}, {}, {}, (), ()))

class Validator(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="owner-terms-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cache = self.root / "official.json"
        cache.write_text(json.dumps({"entries": {
            "Daedra": "魔族", "Daedric Prince": "魔族王子", "Aedra and Daedra": "創世神與外來神",
            "Gold": "金幣"}}), encoding="utf-8")
        self.rules = cl.Rules(official_cache=cache)

    def why(self, en, cht):
        return self.rules.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1",
                                   "plugin": "A.esp"}, cht)

    def test_owner_forms_accepted_replaced_forms_rejected(self):
        # Shipped rules (2026-12-13): all recognized community & official forms accepted contextually
        for en, cht in (("The Aedra watch over us.", "伊德拉庇佑我們。"), ("The Aedra watch over us.", "聖靈庇佑我們。"),
                        ("The Aedra watch over us.", "創世神庇佑我們。"), ("A Daedric shrine.", "一座迪德拉神殿。"),
                        ("A Daedric shrine.", "一座魔神神殿。"), ("A Daedric shrine.", "一座魔族神殿。"),
                        ("Beware the Daedra!", "小心魔族！"), ("Beware the Daedra!", "小心迪德拉！"),
                        ("A daedra lord.", "一位外來神領主。"), ("A daedra lord.", "一位魔侯領主。")):
            self.assertIsNone(self.why(en, cht), (en, cht))
        # Synthetic rewrite rule still rejects old forms when configured
        p = self.root / "synth.json"
        p.write_text(json.dumps({"schema": ot.SCHEMA, "rules": SYNTH_RULES}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ot, "DEFAULT_PATH", p):
            sr = cl.Rules(official_cache=self.root / "official.json")
            swhy = lambda en, cht: sr.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, cht)
            self.assertIn("owner term", swhy("Aedra and Daedra", "創世神與外來神"))
            self.assertIn("owner term: use 魔神 not 魔族", swhy("Daedric Prince", "魔族王子"))

    def test_trigger_absent_leaves_old_form_alone(self):
        # 魔族 for an English text without Daedra/Daedric is not this layer's business.
        self.assertIsNone(self.why("Beware the demons!", "小心魔族！"))

    def test_alt_form_is_owner_term(self):
        self.assertEqual(("迪德拉", "魔神", "魔族", "魔侯", "外來神", "魔裔", "達德拉"), cl.ALT_FORMS["Daedra"])
        self.assertEqual(("伊德拉", "聖靈", "創世神", "阿埃德拉", "眾神", "諸神"), cl.ALT_FORMS["Aedra"])
        self.assertEqual(cl.ALT_FORMS["Daedra"], cl.ALT_FORMS["Daedric"])
        self.assertEqual(cl.ALT_FORMS["Aedra"], cl.ALT_FORMS["Aedric"])
class VanillaTables(unittest.TestCase):
    """The fill never writes official CHT strings (they are not gaps); the overlay does."""

    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="owner-terms-vt-")
        self.addCleanup(td.cleanup)
        p = Path(td.name) / "terms.json"
        p.write_text(json.dumps({"schema": ot.SCHEMA, "rules": SYNTH_RULES}, ensure_ascii=False), encoding="utf-8")
        patcher = mock.patch.object(ot, "DEFAULT_PATH", p)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_strings_overlay_by_id(self):
        english = {1: "Daedric Armor", 2: "The Aedra and Daedra", 3: "Plain Sword", 4: "Daedra"}
        chinese = {1: "魔族護甲", 2: "創世神與外來神", 3: "普通劍，魔族", 4: "魔族"}
        for kind in ("strings", "dlstrings", "ilstrings"):
            base, current = strings_table(kind, english), strings_table(kind, chinese)
            data, changed = tr.owner_term_strings(base, current, kind)
            self.assertEqual({1: "魔神護甲", 2: "聖靈與魔神", 4: "魔神"}, changed)
            table = {k: tr.decode_text(v) for k, v in tr.parse_strings(data, kind).items()}
            self.assertEqual({1: "魔神護甲", 2: "聖靈與魔神", 3: "普通劍，魔族", 4: "魔神"}, table)
            again, none = tr.owner_term_strings(base, data, kind)
            self.assertEqual({}, none)
            self.assertEqual(data, again)

    def test_strings_overlay_unchanged_when_nothing_triggers(self):
        base, current = strings_table("strings", {1: "Gold"}), strings_table("strings", {1: "金幣"})
        data, changed = tr.owner_term_strings(base, current, "strings")
        self.assertEqual({}, changed)
        self.assertIs(current, data)

    def test_translation_txt_overlay(self):
        base = txt([("$A", "Daedra Lord"), ("$B", "Gold"), ("$C", "Aedra")])
        current = txt([("$A", "魔族領主"), ("$B", "魔族金幣"), ("$C", "創世神")])
        data, changed = tr.owner_term_txt(base, current)
        self.assertEqual({"$a": "魔神領主", "$c": "聖靈"}, changed)
        self.assertEqual({"$a": "魔神領主", "$b": "魔族金幣", "$c": "聖靈"},
                         tr._parse_translation_txt_data(data))
        with self.assertRaises(ValueError):
            tr.owner_term_txt(base, b"no bom")

    def test_resource_fill_end_to_end(self):
        temp = tempfile.TemporaryDirectory(prefix="owner-terms-")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        english_file, cht_file = root / "base.strings", root / "cht.strings"
        english_file.write_bytes(strings_table("strings", {1: "Daedric Armor", 2: "Gold"}))
        cht_file.write_bytes(strings_table("strings", {1: "魔族護甲", 2: "金幣"}))
        rel = "strings/skyrim_english.strings"
        sc = type("S", (), {})()
        sc.parsed = [{"name": "Skyrim.esm", "record": {"localized": True}}]
        sc.winners = {rel: ("CHT Base", cht_file)}
        sc.providers = {rel: [("(game Data)", english_file), ("CHT Base", cht_file)]}
        prepared = []
        tr._owner_term_fills(sc, prepared)
        self.assertEqual(1, len(prepared))
        out_rel, info, data, changed, raw = prepared[0]
        self.assertEqual(rel, out_rel)
        self.assertEqual({1: "魔神護甲"}, changed)
        self.assertEqual("Strings/cht.strings", info["relative"])
        self.assertEqual(1, info["strings"])
        self.assertEqual(cht_file.read_bytes(), raw)
        self.assertEqual("魔神護甲", tr.decode_text(tr.parse_strings(data, "strings")[1]))
        # the gap fill already emitted this file: the overlay builds on its output
        prior = strings_table("strings", {1: "魔族護甲", 2: "黃金"})
        slot = [(rel, {"relative": "Strings/cht.strings", "strings": 1, "sha256": "x"}, prior,
                 {2: "黃金"}, raw)]
        tr._owner_term_fills(sc, slot)
        self.assertEqual(1, len(slot))
        self.assertEqual({2: "黃金", 1: "魔神護甲"}, slot[0][3])
        self.assertEqual(2, slot[0][1]["strings"])
        table = {k: tr.decode_text(v) for k, v in tr.parse_strings(slot[0][2], "strings").items()}
        self.assertEqual({1: "魔神護甲", 2: "黃金"}, table)
        # IDs the gap fill already wrote are rewritten too (its key can be a Chinese text no owner
        # trigger sees), without being counted twice
        slot = [(rel, {"relative": "Strings/cht.strings", "strings": 1, "sha256": "x"}, prior,
                 {1: "魔族護甲"}, raw)]
        tr._owner_term_fills(sc, slot)
        self.assertEqual({1: "魔神護甲"}, slot[0][3])
        self.assertEqual(1, slot[0][1]["strings"])
        table = {k: tr.decode_text(v) for k, v in tr.parse_strings(slot[0][2], "strings").items()}
        self.assertEqual("魔神護甲", table[1])
        # a corrupt baseline or a non-UTF-8 table is skipped with a reason, never raised
        class Corrupt:
            name = "x.strings"
            def read_bytes(self):
                raise zlib.error("bad data")
        sc.providers = {rel: [("(game Data)", Corrupt()), ("CHT Base", cht_file)]}
        skipped = []
        tr._owner_term_fills(sc, skipped)
        self.assertEqual([], skipped)
        self.assertIn("bad data", sc.owner_term_skips[0]["reason"])
        # a mixed table: the cp950 entry stays byte for byte, the UTF-8 triggered entry changes
        mixed = root / "mixed.strings"
        legacy = "魔族".encode("cp950")
        mixed.write_bytes(strings_table("strings", {1: "魔族護甲", 2: legacy, 3: "金幣"}))
        base3 = root / "base3.strings"
        base3.write_bytes(strings_table("strings", {1: "Daedric Armor", 2: "Daedra", 3: "Gold"}))
        sc.providers = {rel: [("(game Data)", base3), ("CHT Base", mixed)]}
        sc.winners = {rel: ("CHT Base", mixed)}
        out = []
        tr._owner_term_fills(sc, out)
        self.assertEqual([], sc.owner_term_skips)
        self.assertEqual({1: "魔神護甲"}, out[0][3])
        table = tr.parse_strings(out[0][2], "strings")
        self.assertEqual(legacy, table[2])
        self.assertEqual("魔神護甲", table[1].decode("utf-8"))
        self.assertEqual("金幣", table[3].decode("utf-8"))
        # a structurally broken table is skipped whole, with a reason
        broken = root / "broken.strings"
        broken.write_bytes(mixed.read_bytes()[:-3])
        sc.providers = {rel: [("(game Data)", base3), ("CHT Base", broken)]}
        sc.winners = {rel: ("CHT Base", broken)}
        out = []
        tr._owner_term_fills(sc, out)
        self.assertEqual([], out)
        self.assertEqual(1, len(sc.owner_term_skips))
        # a non-localized plugin or a single provider is left alone
        sc.parsed = [{"name": "Other.esp", "record": {"localized": False}}]
        none = []
        tr._owner_term_fills(sc, none)
        self.assertEqual([], none)
