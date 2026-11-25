"""T32: Completionist and other player-visible Papyrus notification literals are localised."""
import json
import struct
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))

import modops_translate as tr


def make_pex(strings, variables=(), functions=()):
    """A minimal Skyrim .pex: string table, one object with variables and one state's functions.

    variables: [(name index, initial string index)]; functions: [(name index, [instruction])]
    where an instruction is (opcode, [(kind, value)]) and callstatic carries its call args last."""
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, 3, 2, 0, 1)) + b"\0" * 8
    for name in (b"x.psc", b"user", b"pc"):
        head += struct.pack(">H", len(name)) + name
    body = struct.pack(">H", len(strings)) + b"".join(
        struct.pack(">H", len(s)) + s for s in strings)
    body += b"\x00"  # no debug info
    body += struct.pack(">H", 0)  # user flags
    body += struct.pack(">H", 1)  # one object
    body += struct.pack(">HIHHIH", 0, 0, 0, 0, 0, 0)
    body += struct.pack(">H", len(variables))
    for name, initial in variables:
        body += struct.pack(">HHI", name, 0, 0) + b"\x02" + struct.pack(">H", initial)
    body += struct.pack(">H", 0)  # properties
    body += struct.pack(">H", 1)  # one state
    body += struct.pack(">H", 0) + struct.pack(">H", len(functions))
    for name, instrs in functions:
        body += struct.pack(">H", name) + struct.pack(">HHIB", 0, 0, 0, 0)
        body += struct.pack(">HH", 0, 0)  # parameters, locals
        body += struct.pack(">H", len(instrs))
        for op, args in instrs:
            body += struct.pack(">B", op)
            for kind, value in args:
                body += struct.pack(">B", kind)
                if kind in (1, 2):
                    body += struct.pack(">H", value)
                elif kind == 3:
                    body += struct.pack(">i", value)
    return head + body


class CompletionistNotifications(unittest.TestCase):
    dic = tr.load_dictionary(ROOT / "config" / "cht-dictionary.json")
    english = ("Completionist: Entry Complete - ", "Completionist: Entry Complete - Stone of Barenziah!",
               " Collectable Items!", " Has Collectable Items!", " Has ", "Loose Items",
               "Collectables", "Items On NPC's", "Items In Containers",
               "Completionist: Updated To Version: ", "Completionist: Update Failed",
               "Completionist: Start Up Tasks Complete", "Completionist: Running Updates...",
               "Completionist: Version: ", " - Ready To Use", " - Word 1 (", " - Word 2 (",
               ") - Learnt!", "Completionist: ")

    def test_every_player_visible_literal_is_filled_over_any_overlay(self):
        # The English original and a partly translated overlay copy both come out translated.
        strings = [b"Completionist_MCMScript", "Completionist 版本： ".encode()]
        strings += [t.encode() for t in self.english]
        raw = make_pex(strings, variables=[(0, 2 + i) for i in range(len(self.english))])
        out, changed = tr.fill_pex_notifications(raw, "Completionist_MCMScript", self.dic)
        self.assertEqual(set(self.english), set(changed))
        _, table, _ = tr._pex_string_table(out)
        text = [x.decode() for x in table]
        self.assertNotIn("Completionist: Entry Complete - ", text)
        self.assertIn("Completionist：條目完成 - ", text)
        self.assertIn("Completionist 版本： ", text)  # already Traditional: untouched
        for value in text:
            self.assertNotRegex(value, r"Entry (?:Complete|Incomplete)|Collectable|Learnt")
        again, changed2 = tr.fill_pex_notifications(out, "Completionist_MCMScript", self.dic)
        self.assertEqual({}, changed2)
        self.assertEqual(out, again)

    def test_provider_search_includes_family_prefix_scripts(self):
        self.assertTrue(tr.pex_notification_literals_for("Completionist_MCMScript"))
        self.assertTrue(tr.pex_notification_literals_for("vv02_TIF__05C39BCB"))
        self.assertEqual((), tr.pex_notification_literals_for("SomeOtherScript"))

    def test_family_prefix_fill(self):
        raw = make_pex([b"Taliesin feels safe with you.", b"Taliesin is annoyed", b"OnBegin"])
        out, changed = tr.fill_pex_notifications(raw, "vv02_TIF__05C39BCB", self.dic)
        self.assertEqual({"Taliesin feels safe with you.": "塔利辛和你在一起覺得很安心。",
                          "Taliesin is annoyed": "塔利辛感到不悅"}, changed)
        self.assertNotIn(b"Taliesin", out)

    def test_dictionary_values_are_traditional_and_listed_literals_have_entries(self):
        for script, literals in tr.PEX_NOTIFICATIONS.items():
            for literal in literals:
                with self.subTest(script=script, literal=literal):
                    value = self.dic.get(literal) or self.dic.get(literal.strip())
                    self.assertTrue(value, "missing dictionary entry")
                    self.assertNotEqual(literal, value)
                    # Bare prefixes such as "Completionist: " only gain a full-width colon.
                    self.assertTrue(tr.classify(value) == "CHT" or "：" in value)

    def test_parser_finds_notification_arguments(self):
        strings = [b"Debug", b"Notification", b"Hello there", b"::temp", b"Part A ", b"Part B", b"Trace",
                   b"Fragment_0", b"OnInit"]
        notify = [(1, 0), (1, 1), (1, 3), (3, 1), (1, 3)]  # class, function, dest, argc, argument
        instrs = [(27, [(1, 3), (2, 4), (2, 5)]),            # strcat ::temp = "Part A " + "Part B"
                  (25, notify),                              # Debug.Notification(::temp)
                  (25, [(1, 0), (1, 1), (1, 3), (3, 1), (2, 2)]),  # Debug.Notification("Hello there")
                  (25, [(1, 0), (1, 6), (1, 3), (3, 1), (2, 2)])]  # Debug.Trace: not a notification
        raw = make_pex(strings, functions=[(7, instrs)])
        found = tr.pex_notification_literals(raw)
        self.assertEqual([("Fragment_0", "notification", ["Part A ", "Part B"]),
                          ("Fragment_0", "notification", ["Hello there"])], found)
        with self.assertRaises(ValueError):
            tr.pex_notification_literals(raw + b"x")

    def test_variable_initial_values_are_parsed(self):
        raw = make_pex([b"::notificationText_var", b"Completionist: Entry Complete - "],
                       variables=[(0, 1)])
        _, variables = tr._pex_parse(raw)
        self.assertEqual([("::notificationText_var", "Completionist: Entry Complete - ")], variables)

    def test_dictionary_is_valid_json_with_lf(self):
        raw = (ROOT / "config" / "cht-dictionary.json").read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertIn("Completionist: Entry Complete - ", json.loads(raw)["entries"])


if __name__ == "__main__":
    unittest.main()
