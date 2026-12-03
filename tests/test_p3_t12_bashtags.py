"""P3-T12a: LOOT masterlist reader, condition evaluation and {{BASH:...}} description tags."""
import hashlib, struct, tempfile, unittest
from pathlib import Path
import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
from modops_bashtags import UNKNOWN

FIXTURE = """\
# header comment
prelude:
  common:
    - &patchProvided {type: say, content: 'A patch for {0} is available: {1}'}
    - &alreadyInX {type: error, content: 'Delete. Already included in {0}.'}
bash_tags: [Delev, Relev, Names]
plugins:
  - name: 'Base.esm'
    tag:
      - Delev
      - -Names
      - {name: Stats, condition: 'active("Extra.esp")'}
      - {name: Text, condition: 'version("Extra.esp", >=, "9.0")'}
  - name: 'Mod A.esp'
    tag: [ Relev, Names ]
    req: [ 'Base.esm' ]
    inc: [{name: 'Mod B.esp', display: '[Mod B](https://www.nexusmods.com/skyrimspecialedition/mods/4242/)'}]
    after: [ 'Base.esm' ]
    msg:
      - <<: *patchProvided
        subs: ['Mod A', '[Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)']
        condition: 'active("Mod B.esp") and not active("Mod A - Mod B Patch.esp")'
      - *alreadyInX
  - name: 'Mod C(Fix)?\\.esp'
    tag: [ Invent.Add ]
    msg:
      - type: warn
        content: 'a long message
          that continues on the next line'
        condition: 'file("SKSE/Plugins/c.dll")'
  - name: 'Mod C.esp'
    tag: [ -Invent.Add, Keywords ]
"""

def tes4_with_snam(text, localized=False):
    desc = b"SNAM" + struct.pack("<H", len(text) + 1) + text.encode() + b"\0"
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800) + desc
    return b"TES4" + struct.pack("<IIIII", len(body), 0x80 if localized else 0, 0, 0, 0) + body
class YamlSubset(unittest.TestCase):
    def setUp(self): self.ml = bt.Masterlist(bt.parse_yaml(FIXTURE))
    def test_plugins_tags_messages_and_metadata(self):
        self.assertEqual((["Delev", "Relev", "Names"], ["Base.esm", "Mod A.esp", "Mod C(Fix)?\\.esp", "Mod C.esp"], [False, False, True, False]),
                         (self.ml.bash_tags, [p.name for p in self.ml.plugins], [p.regex for p in self.ml.plugins]))
        tags = {t.name: t for t in self.ml.plugins[0].tags}
        self.assertTrue(tags["Names"].remove and not tags["Delev"].remove)
        self.assertEqual(('active("Extra.esp")', ["Relev", "Names"]), (tags["Stats"].condition, [t.name for t in self.ml.plugins[1].tags]))
        a = self.ml.plugins[1]
        first, second = a.messages
        urls = bt.message_urls(first.text)
        self.assertEqual(("say", "error", "Delete. Already included in {0}.", "A patch for Mod A is available: [Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)",
                          1, 777, "skyrimspecialedition", "Base.esm", "Base.esm", "Mod B.esp", "a long message that continues on the next line"),
                         (first.kind, second.kind, second.text, first.text, len(urls), urls[0]["nexus_mod_id"], urls[0]["nexus_game"], a.req[0]["name"], a.after[0]["name"], a.inc[0]["name"], self.ml.plugins[2].messages[0].content))
        self.assertIn("nexusmods.com", a.inc[0]["display"])
    def test_matching_tags_for_and_active_messages(self):
        names = lambda n: [e.name for e in self.ml.entries_for(n)]
        self.assertEqual((["Mod C(Fix)?\\.esp", "Mod C.esp"], ["Mod C(Fix)?\\.esp"], [], ["Base.esm"]), (names("mod c.esp"), names("Mod CFix.esp"), names("Mod CFix.esp.bak"), names("BASE.ESM")))
        got, on, off = bt.tags_for(self.ml, "Mod C.esp", bt.ConditionContext(active=["Extra.esp"], files=lambda _p: False)), bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=["Extra.esp"])), bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=[]))
        self.assertEqual((({"Keywords"}, {"Invent.Add"}), ({"Delev", "Stats"}, {"Names"}, {"Text"}), {"Delev"}), ((got["add"], got["remove"]), (on["add"], on["remove"], on["unknown"]), off["add"]))
        self.assertNotIn("Stats", off["unknown"])
        got2 = bt.tags_for(bt.Masterlist(bt.parse_yaml("plugins:\n  - name: 'O.esp'\n    tag:\n      - Names\n      - Text\n      - name: -Names\n        condition: 'version(\"X.esp\", >=, \"9\")'\n")), "O.esp", bt.ConditionContext(active=[]))
        self.assertEqual(({"Text"}, {"Names"}, set()), (got2["add"], got2["unknown"], got2["remove"]))
        self.assertEqual((["say", "error"], ["error"]), ([m.kind for m, _ in bt.active_messages(self.ml, "Mod A.esp", bt.ConditionContext(active=["Mod B.esp"]))], [m.kind for m, _ in bt.active_messages(self.ml, "Mod A.esp", bt.ConditionContext(active=["Mod B.esp", "Mod A - Mod B Patch.esp"]))]))
        self.assertIs(bt.active_messages(self.ml, "Mod CFix.esp", bt.ConditionContext(active=[]))[0][1], UNKNOWN)
    def test_flow_mapping_and_errors(self):
        self.assertEqual({"a": {"x": 1, "y": "two", "z": ["p", "q"]}, "b": True, "c": [1, None]}, bt.parse_yaml("a: { x: 1, y: 'two', z: [ 'p', q ] }\nb: true\nc:\n  - 1\n  - ~\n"))
        for bad in ("a: |\n  text\n", "a: 'open\n"):
            with self.assertRaises(bt.MasterlistError): bt.parse_yaml(bad)
class Conditions(unittest.TestCase):
    def ctx(self, **kw): return bt.ConditionContext(active=kw.pop("active", ["A.esp", "B.esp", "ccXYZ001.esl"]), **kw)
    def test_boolean_regex_and_unknown_logic(self):
        c = self.ctx()
        for expr, exp in (('active("a.esp")', True), ('not active("zz.esp")', True), ('active("zz.esp") or active("b.esp") and active("a.esp")', True), ('(active("zz.esp") or active("b.esp")) and active("zz.esp")', False), ("", True), (None, True), ('active("cc[A-Z]{3}\\d{3}\\.es[lm]")', True), ('many_active("[AB]\\.esp")', True), ('many_active("ccXYZ.*")', False), ('file("x.dll")', UNKNOWN), ('frobnicate("x")', UNKNOWN), ('active("a.esp" and', UNKNOWN), ('checksum("a.esp", ABCD1234)', UNKNOWN), ('is_master("a.esp")', UNKNOWN), ('file("x.dll") and active("zz.esp")', False), ('file("x.dll") or active("a.esp")', True), ('file("x.dll") and active("a.esp")', UNKNOWN), ('not file("x.dll")', UNKNOWN)):
            self.assertIs(bt.evaluate(expr, c), exp, expr)
        self.assertFalse(UNKNOWN)
    def test_file_version_checksum_master_and_listing(self):
        c1 = self.ctx(files=lambda p: p.casefold() in {"skse/plugins/a.dll", "../skse64_loader.exe"})
        for expr, exp in (('file("SKSE/Plugins/A.dll")', True), ('readable("../skse64_loader.exe")', True), ('file("nope.dll")', False), ('file("A.esp")', True), ('version("nope.esp", >=, "1.0")', False), ('version("nope.esp", <, "1.0")', True)):
            self.assertIs(bt.evaluate(expr, c1), exp, expr)
        c2 = self.ctx(files=lambda _p: True, versions=lambda _p: "4.3.1", checksums=lambda _p: 0xABCD1234, is_master=lambda n: n == "A.esp", product_versions=lambda _p: "1.6.1130.0")
        for expr, exp in (('version("A.esp", >=, "4.3")', True), ('version("A.esp", <, "4.3.1")', False), ('version("A.esp", ==, "4.3.1")', True), ('checksum("A.esp", ABCD1234)', True), ('checksum("A.esp", 11111111)', False), ('is_master("A.esp")', True), ('is_master("B.esp")', False), ('product_version("../SkyrimSE.exe", >=, "1.6.640.0")', True)):
            self.assertIs(bt.evaluate(expr, c2), exp, expr)
        c3 = self.ctx(files=lambda _p: None, list_dir=lambda d: ["Bashed Patch, 0.esp", "x.esp"] if d == "" else None)
        for expr, exp in (('file("Bashed Patch.*\\.esp")', True), ('file("Other.*\\.esp")', False), ('file("sub/Other.*\\.esp")', UNKNOWN), ('many("[a-z]\\.esp|Bashed.*")', True)):
            self.assertIs(bt.evaluate(expr, c3), exp, expr)
        for a, b, exp in (("1.10", "1.9", 1), ("4.3.1", "4.3.1", 0), ("4.3", "4.3.0", 0), ("4.3.1", "4.3", 1), ("1.0a", "1.0", -1), ("2", "10", -1)):
            self.assertEqual(exp, bt.compare_versions(a, b))
class DescriptionTags(unittest.TestCase):
    def test_markers_and_tes4_snam(self):
        self.assertEqual((["Names", "Stats", "Delev"], []), (bt.parse_bash_tags("x {{BASH:Names, Stats}} y {{bash:Delev,Names}}"), bt.parse_bash_tags("no tags")))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.esp"
            p.write_bytes(tes4_with_snam("Patch for X. {{BASH:Invent.Add,Relev}}"))
            self.assertEqual(["Invent.Add", "Relev"], bt.read_description_tags(p))
            p.write_bytes(tes4_with_snam("plain description"))
            self.assertEqual([], bt.read_description_tags(p))
            p.write_bytes(tes4_with_snam("A mod.\r\n\r\nVersion: 4.3.8a\r\nRequires 1.6"))
            self.assertEqual("4.3.8a", bt.description_version(p))
            p.write_bytes(tes4_with_snam("no number here {{BASH:Names}}"))
            self.assertIsNone(bt.description_version(p))
            p.write_bytes(b"NOPE" + b"\0" * 40)
            with self.assertRaises(ValueError): bt.read_description_tags(p)
class Coverage(unittest.TestCase):
    def test_tags_covering_and_corrected_entries(self):
        cover, three = bt.tags_covering, ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"]
        cases = ((b"NPC_", b"SPLO", ["Actors.Spells", "Names", "Relev"], ["Actors.Spells"]), ("LVLI", "LVLO", ["Relev", "Delev", "Keywords"], ["Relev", "Delev"]), ("WEAP", "FULL", ["Names"], ["Names"]), ("WEAP", "KWDA", ["Names", "NoMerge", "Unknown.Tag"], []), ("CELL", "XCLL", ["C.Light", "C.Water"], ["C.Light"]), ("NPC_", "SNAM", ["Actors.Factions"], three), ("NPC_", "SNAM", ["Factions"], three), ("CONT", "CNTO", ["Invent"], ["Invent.Add", "Invent.Remove"]), ("NPC_", "PRKR", ["Actors.Perks.Add"], ["NPC.Perks.Add"]), ("CELL", "XCLC", ["C.GridFlags"], ["C.ForceHideLand"]), ("FACT", "XNAM", ["Relations"], ["Relations.Add", "Relations.Change"]), ("CELL", "XCLL", ["C.SkyLighting"], []), ("CELL", "DATA", ["C.SkyLighting"], ["C.SkyLighting"]), ("CELL", "DATA", ["C.RecordFlags"], []), ("CELL", bt.HEADER_FLAGS, ["C.RecordFlags"], ["C.RecordFlags"]), ("CELL", "DATA", ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"], ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"]), ("CELL", "LNAM", ["C.Light"], []), ("CELL", "LTMP", ["C.Light"], ["C.Light"]), ("SNDR", "GNAM", ["Sound"], ["Sound"]), ("MUSC", "SNAM", ["Sound"], []), ("COBJ", "DATA", ["Stats"], []), ("WEAP", "DATA", ["Stats"], ["Stats"]), ("NPC_", "VMAD", list(bt.TAG_COVERAGE), []), ("COBJ", "CNTO", ["Invent.Add"], ["Invent.Add"]), ("OTFT", "INAM", ["Invent.Add", "Outfits.Add"], ["Outfits.Add"]), ("NPC_", "SOFT", ["NPC.DefaultOutfit"], []))
        for rt, sub, tags, exp in cases: self.assertEqual(exp, cover(rt, sub, tags), (rt, sub, tags))
        for sub in ("CTDA", "CNAM", "SNAM", "FNAM"): self.assertEqual([], cover("SNDR", sub, ["Sound"]), sub)
        self.assertTrue("Scripts" not in bt.TAG_COVERAGE and "Scripts" in bt.INACTIVE_FOR_SSE)
        for tag in ("NPC.Eyes", "NPC.Hair", "R.Eyes", "R.Head", "NpcFacesForceFullImport"): self.assertNotIn(tag, bt.TAG_COVERAGE)
        for tag in bt.UNKNOWN_TO_WB: self.assertEqual([], cover("CELL", "XCLR", [tag]))
    def test_partial_facts_citations_phase1_and_layout(self):
        partial = {t for t, f in bt.TAG_FACTS.items() if f["partial_subrecord"]}
        for tag in ("Stats", "Sound", "Graphics", "EffectStats", "EnchantmentStats", "Actors.ACBS", "Actors.AIData", "Actors.Stats", "C.Owner", "C.Climate", "C.Water", "C.SkyLighting", "C.MiscFlags", "C.ForceHideLand", "R.Stats", "R.Skills", "R.Body-Size-F", "R.Body-Size-M", "R.Voice-F", "R.Voice-M"): self.assertIn(tag, partial, tag)
        for tag in ("C.RecordFlags", "Actors.RecordFlags", "Keywords", "ObjectBounds", "C.Light", "C.Regions", "C.ImageSpace", "Outfits.Add"): self.assertNotIn(tag, partial, tag)
        self.assertEqual(set(bt.TAG_COVERAGE), set(bt.TAG_FACTS))
        for tag, facts in bt.TAG_FACTS.items():
            self.assertTrue(facts["merge"] in ("attr", "entries", "cell") and facts["phase1"] in (None, "SAFE", "SAFE_IF", "UNSAFE") and isinstance(facts["partial_subrecord"], bool) and facts["note"] and facts["src"] and all(bt.check_citation(c) for c in facts["src"]), tag)
            if facts["phase1"] == "SAFE":
                self.assertFalse(facts["partial_subrecord"], tag)
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for sub in subs: self.assertTrue(any(k in bt.FORMID_LAYOUT for k in [(t, sub) for t in sorted(types or [])] + [("*", sub)]), (tag, sub))
        for alias, targets in bt.TAG_ALIASES.items(): self.assertTrue(all(t in bt.TAG_COVERAGE for t in targets), alias)
        self.assertEqual((40, 0), (len(bt.WB_COMMIT), int(bt.WB_COMMIT, 16) & 0))
        for bad in ("XX:1-2", "SK:5-2", "SK:0"): self.assertFalse(bt.check_citation(bad))
        wanted = {"Keywords", "C.ImageSpace", "C.Acoustic", "C.Encounter", "C.Location", "C.Music", "C.LockList", "C.Regions", "C.Water", "C.Climate", "C.Light", "Invent.Add", "Invent.Remove", "Actors.Spells", "Actors.AIPackages", "Factions", "Outfits", "Relev", "Delev", "ObjectBounds"}
        self.assertEqual((wanted, {t for tags in bt.PHASE1_TAGS.values() for t in tags}, "UNSAFE", "SAFE"), (set(bt.PHASE1_TAGS), {t for t, f in bt.TAG_FACTS.items() if f["phase1"]}, bt.TAG_FACTS["C.Water"]["phase1"], bt.TAG_FACTS["Keywords"]["phase1"]))
        lay = bt.FORMID_LAYOUT
        self.assertEqual(((4,), 12, (0,), (4,), (), ()), (lay[("LVLI", "LVLO")]["fids"], lay[("LVLI", "LVLO")]["size"], lay[("NPC_", "SNAM")]["fids"], lay[("*", "COED")]["conditional_fids"], lay[("*", "OBND")]["fids"], lay[("CELL", "XCLL")]["fids"]))
        for key, item in lay.items():
            self.assertTrue(item["src"] and all(bt.check_citation(c) for c in item["src"]) and all(off % 4 == 0 for off in item["fids"]), key)
            if "element" in item: self.assertEqual(4, item["element"], key)
        self.assertEqual((3, []), (len(bt.tag_facts("Factions")), bt.tag_facts("Unknown.Tag")))
class LoadAndResolver(unittest.TestCase):
    def test_pin_and_data_file_resolver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "masterlist.yaml"
            p.write_text(FIXTURE, encoding="utf-8", newline="\n")
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(4, len(bt.load_masterlist(p, digest).plugins))
            with self.assertRaises(bt.MasterlistError): bt.load_masterlist(p, "0" * 64)
            (root / "mod" / "SKSE" / "Plugins").mkdir(parents=True)
            (root / "mod" / "SKSE" / "Plugins" / "A.DLL").write_bytes(b"abc")
            (root / "mod" / "B.esp").write_bytes(b"x")
            (root / "game").mkdir()
            (root / "game" / "skse64_loader.exe").write_bytes(b"x")
            res = bt.DataFileResolver([root / "mod"], root / "game")
            c = bt.ConditionContext(files=res.files, list_dir=res.list_dir, checksums=res.checksums)
            for expr, exp in (('file("skse/plugins/a.dll")', True), ('file("../skse64_loader.exe")', True), ('file("SKSE/Plugins/([^\\.]+\\.dll)")', True), ('file("missing.dll")', False), ('checksum("SKSE/Plugins/A.dll", 352441C2)', True)):
                self.assertIs(bt.evaluate(expr, c), exp, expr)

if __name__ == "__main__":
    unittest.main()
