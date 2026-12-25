"""T32: Completionist and other player-visible Papyrus notification literals are localised."""
import json, struct, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture  # noqa: F401  a quiet PC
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

class MenuTabsAndLists(unittest.TestCase):
    def literals(self, *code, names=(), function=b"OnConfigInit"):
        """code: (op, args) with the texts themselves; a str is a name, bytes a literal, an int a number."""
        table = [b"MyMCM", function, *names]
        def arg(a): return (3, a) if isinstance(a, int) else (1 if isinstance(a, str) else 2, table.index(raw) if (raw := a.encode() if isinstance(a, str) else a) in table else table.append(raw) or len(table) - 1)
        instrs = [(op, [arg(a) for a in args]) for op, args in code]
        return set(tr.pex_literals("MyMCM", make_pex(table, functions=[(1, instrs)])))

    def call(self, name, *args): return (23, [name, "self", "::nonevar", len(args), *args])

    def test_the_tabs_of_a_menu(self):
        tabs = [(28, ["Pages", "self", "::temp1"]), (33, ["::temp1", 0, b"Main Menu"]), (28, ["Pages", "self", "::temp1"]), (33, ["::temp1", 1, b"General"]), self.call("AddHeaderOption", b"Hi there")]
        self.assertEqual({"Main Menu", "General", "Hi there"}, self.literals(*tabs))
        self.assertEqual({"Main Menu", "Hi there"}, self.literals(*tabs, names=[b"general"], function=b"General"))  # the script has a function of that name
        page = [(15, ["::temp0", "a_page", b"Combat"]), (28, ["CurrentPage", "self", "::temp2"]), (15, ["::temp3", "::temp2", b"Magic"]), (15, ["::temp4", "::temp5", b"Key"]), self.call("SetInfoText", b"Hi there")]
        self.assertEqual({"Combat", "Magic", "Hi there"}, self.literals(*page, function=b"OnPageReset"))
        self.assertEqual({"Magic", "Hi there"}, self.literals(*page, function=b"Other"))

    def test_the_entries_of_a_list(self):
        filled = [(30, ["::temp1", 2]), (13, ["speeds", "::temp1"]), (33, ["speeds", 0, b"Slow"]), (33, ["speeds", 1, b"Very fast"])]
        self.assertEqual({"Slow", "Very fast"}, self.literals(*filled, self.call("SetMenuDialogOptions", "speeds")))
        self.assertEqual({"Slow", "Very fast"}, self.literals(*filled, (32, ["::temp2", "speeds", 1]), self.call("AddMenuOption", b"$Speed", "::temp2", 0)))
        self.assertEqual(set(), self.literals(*filled, self.call("SetMenuDialogOptions", "speeds"), self.call("Save", "speeds")))  # another script gets the list
        self.assertEqual({"On"}, self.literals(self.call("SetTextOptionValueST", b"On", 0, b"STATE_Name"), self.call("AddTextOption", b"fTreeLoadDistance", b"1", 0)))  # a state and an INI setting stay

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
        v_raw = make_pex([b"::notificationText_var", b"Completionist: Entry Complete - "], variables=[(0, 1)])
        self.assertEqual([("::notificationText_var", "Completionist: Entry Complete - ")], tr._pex_parse(v_raw)[1])
        d_raw = (ROOT / "config/cht-dictionary.json").read_bytes()
        self.assertTrue(b"\r" not in d_raw and "Completionist: Entry Complete - " in json.loads(d_raw)["entries"])
