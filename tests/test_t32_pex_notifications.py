"""T32: Completionist and other player-visible Papyrus notification literals are localised."""
import json, struct, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_translate as tr


def make_pex(strings, variables=(), functions=()):
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, 3, 2, 0, 1)) + b"\0" * 8 + b"".join(struct.pack(">H", len(n)) + n for n in (b"x.psc", b"user", b"pc"))
    body = (struct.pack(">H", len(strings)) + b"".join(struct.pack(">H", len(s)) + s for s in strings)
            + b"\x00" + struct.pack(">HHHIHHIHH", 0, 1, 0, 0, 0, 0, 0, 0, len(variables))
            + b"".join(struct.pack(">HHI", n, 0, 0) + b"\x02" + struct.pack(">H", init) for n, init in variables)
            + struct.pack(">HHHH", 0, 1, 0, len(functions)))
    for name, instrs in functions:
        body += struct.pack(">HHHIBHHH", name, 0, 0, 0, 0, 0, 0, len(instrs))
        for op, args in instrs:
            body += struct.pack(">B", op) + b"".join(
                struct.pack(">B", k) + (struct.pack(">H", v) if k in (1, 2) else struct.pack(">i", v) if k == 3 else b"")
                for k, v in args)
    return head + body


class CompletionistNotifications(unittest.TestCase):
    dic = tr.load_dictionary(ROOT / "config/cht-dictionary.json")
    english = ("Completionist: Entry Complete - ", "Completionist: Entry Complete - Stone of Barenziah!",
               " Collectable Items!", " Has Collectable Items!", " Has ", "Loose Items",
               "Collectables", "Items On NPC's", "Items In Containers",
               "Completionist: Updated To Version: ", "Completionist: Update Failed",
               "Completionist: Start Up Tasks Complete", "Completionist: Running Updates...",
               "Completionist: Version: ", " - Ready To Use", " - Word 1 (", " - Word 2 (",
               ") - Learnt!", "Completionist: ")

    def test_pex_fills_prefixes_dictionary_and_instruction_parsing(self):
        raw = make_pex([b"Completionist_MCMScript", "Completionist 版本： ".encode(), *(t.encode() for t in self.english)],
                       variables=[(0, 2 + i) for i in range(len(self.english))])
        out, chg = tr.fill_pex_notifications(raw, "Completionist_MCMScript", self.dic)
        self.assertEqual(set(self.english), set(chg))
        text = [x.decode() for x in tr._pex_string_table(out)[1]]
        self.assertTrue("Completionist: Entry Complete - " not in text and "Completionist：條目完成 - " in text and "Completionist 版本： " in text)
        for v in text:
            self.assertNotRegex(v, r"Entry (?:Complete|Incomplete)|Collectable|Learnt")
        self.assertEqual((out, {}), tr.fill_pex_notifications(out, "Completionist_MCMScript", self.dic))

        self.assertTrue(tr.pex_notification_literals_for("Completionist_MCMScript") and tr.pex_notification_literals_for("vv02_TIF__05C39BCB"))
        self.assertEqual((), tr.pex_notification_literals_for("SomeOtherScript"))
        f_out, f_chg = tr.fill_pex_notifications(make_pex([b"Taliesin feels safe with you.", b"Taliesin is annoyed", b"OnBegin"]), "vv02_TIF__05C39BCB", self.dic)
        self.assertEqual({"Taliesin feels safe with you.": "塔利辛和你在一起覺得很安心。", "Taliesin is annoyed": "塔利辛感到不悅"}, f_chg)
        self.assertNotIn(b"Taliesin", f_out)

        for script, literals in tr.PEX_NOTIFICATIONS.items():
            for lit in literals:
                val = self.dic.get(lit) or self.dic.get(lit.strip())
                self.assertTrue(val and val != lit and (tr.classify(val) == "CHT" or "：" in val), f"{script}:{lit}")

        p_raw = make_pex([b"Debug", b"Notification", b"Hello there", b"::temp", b"Part A ", b"Part B", b"Trace", b"Fragment_0", b"OnInit"],
                         functions=[(7, [(27, [(1, 3), (2, 4), (2, 5)]), (25, [(1, 0), (1, 1), (1, 3), (3, 1), (1, 3)]),
                                         (25, [(1, 0), (1, 1), (1, 3), (3, 1), (2, 2)]), (25, [(1, 0), (1, 6), (1, 3), (3, 1), (2, 2)])])])
        self.assertEqual([("Fragment_0", "notification", ["Part A ", "Part B"]), ("Fragment_0", "notification", ["Hello there"])],
                         tr.pex_notification_literals(p_raw))
        with self.assertRaises(ValueError):
            tr.pex_notification_literals(p_raw + b"x")

        v_raw = make_pex([b"::notificationText_var", b"Completionist: Entry Complete - "], variables=[(0, 1)])
        self.assertEqual([("::notificationText_var", "Completionist: Entry Complete - ")], tr._pex_parse(v_raw)[1])
        d_raw = (ROOT / "config/cht-dictionary.json").read_bytes()
        self.assertTrue(b"\r" not in d_raw and "Completionist: Entry Complete - " in json.loads(d_raw)["entries"])


if __name__ == "__main__":
    unittest.main()
