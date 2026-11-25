"""P3-T12a: LOOT masterlist reader, condition evaluation and {{BASH:...}} description tags."""
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
from modops_bashtags import UNKNOWN

FIXTURE = """\
# header comment
prelude:
  common:
    - &patchProvided
      type: say
      content: 'A patch for {0} is available: {1}'
    - &alreadyInX
      type: error
      content: 'Delete. Already included in {0}.'
bash_tags:
  - Delev
  - Relev
  - Names
plugins:
  - name: 'Base.esm'
    tag:
      - Delev
      - -Names
      - name: Stats
        condition: 'active("Extra.esp")'
      - name: Text
        condition: 'version("Extra.esp", >=, "9.0")'
  - name: 'Mod A.esp'
    tag: [ Relev, Names ]
    req: [ 'Base.esm' ]
    inc:
      - name: 'Mod B.esp'
        display: '[Mod B](https://www.nexusmods.com/skyrimspecialedition/mods/4242/)'
    after:
      - 'Base.esm'
    msg:
      - <<: *patchProvided
        subs:
          - 'Mod A'
          - '[Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)'
        condition: 'active("Mod B.esp") and not active("Mod A - Mod B Patch.esp")'
      - *alreadyInX
  - name: 'Mod C(Fix)?\\.esp'
    tag:
      - Invent.Add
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
    hedr = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800)
    body = hedr + desc
    return b"TES4" + struct.pack("<IIIII", len(body), 0x80 if localized else 0, 0, 0, 0) + body


class YamlSubset(unittest.TestCase):
    def setUp(self):
        self.ml = bt.Masterlist(bt.parse_yaml(FIXTURE))

    def test_counts_and_names(self):
        self.assertEqual(self.ml.bash_tags, ["Delev", "Relev", "Names"])
        self.assertEqual([p.name for p in self.ml.plugins],
                         ["Base.esm", "Mod A.esp", "Mod C(Fix)?\\.esp", "Mod C.esp"])
        self.assertEqual([p.regex for p in self.ml.plugins], [False, False, True, False])

    def test_tag_forms(self):
        tags = {t.name: t for t in self.ml.plugins[0].tags}
        self.assertTrue(tags["Names"].remove)
        self.assertFalse(tags["Delev"].remove)
        self.assertEqual(tags["Stats"].condition, 'active("Extra.esp")')
        self.assertEqual([t.name for t in self.ml.plugins[1].tags], ["Relev", "Names"])

    def test_messages_alias_merge_and_subs(self):
        a = self.ml.plugins[1]
        first, second = a.messages
        self.assertEqual(first.kind, "say")
        self.assertEqual(first.text, "A patch for Mod A is available: "
                         "[Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)")
        self.assertEqual(second.kind, "error")
        self.assertEqual(second.text, "Delete. Already included in {0}.")  # no subs: left as written
        urls = bt.message_urls(first.text)
        self.assertEqual(len(urls), 1)
        self.assertEqual(urls[0]["nexus_mod_id"], 777)
        self.assertEqual(urls[0]["nexus_game"], "skyrimspecialedition")

    def test_inc_req_after(self):
        a = self.ml.plugins[1]
        self.assertEqual(a.req[0]["name"], "Base.esm")
        self.assertEqual(a.after[0]["name"], "Base.esm")
        self.assertEqual(a.inc[0]["name"], "Mod B.esp")
        self.assertIn("nexusmods.com", a.inc[0]["display"])

    def test_multiline_quoted_scalar_folds(self):
        msg = self.ml.plugins[2].messages[0]
        self.assertEqual(msg.content, "a long message that continues on the next line")

    def test_regex_and_exact_matching(self):
        def names(n):
            return [e.name for e in self.ml.entries_for(n)]
        self.assertEqual(names("mod c.esp"), ["Mod C(Fix)?\\.esp", "Mod C.esp"])
        self.assertEqual(names("Mod CFix.esp"), ["Mod C(Fix)?\\.esp"])
        self.assertEqual(names("Mod CFix.esp.bak"), [])
        self.assertEqual(names("BASE.ESM"), ["Base.esm"])

    def test_tags_for_applies_removal_after_add(self):
        ctx = bt.ConditionContext(active=["Extra.esp"], files=lambda p: False)
        got = bt.tags_for(self.ml, "Mod C.esp", ctx)
        # the regex entry adds Invent.Add, the exact entry removes it
        self.assertEqual(got["add"], {"Keywords"})
        self.assertEqual(got["remove"], {"Invent.Add"})

    def test_conditional_tag_true_false_unknown(self):
        on = bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=["Extra.esp"]))
        self.assertEqual(on["add"], {"Delev", "Stats"})
        self.assertEqual(on["remove"], {"Names"})
        self.assertEqual(on["unknown"], {"Text"})  # version() has no source: UNKNOWN, not guessed
        off = bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=[]))
        self.assertEqual(off["add"], {"Delev"})
        self.assertNotIn("Stats", off["unknown"])

    def test_unknown_removal_keeps_tag_out_of_add(self):
        text = '''plugins:
  - name: 'O.esp'
    tag:
      - Names
      - Text
      - name: -Names
        condition: 'version("X.esp", >=, "9")'
'''
        ml = bt.Masterlist(bt.parse_yaml(text))
        got = bt.tags_for(ml, "O.esp", bt.ConditionContext(active=[]))
        self.assertEqual(got["add"], {"Text"})
        self.assertEqual(got["unknown"], {"Names"})
        self.assertEqual(got["remove"], set())

    def test_active_messages_skip_false_keep_unknown(self):
        ctx = bt.ConditionContext(active=["Mod B.esp"])
        rows = bt.active_messages(self.ml, "Mod A.esp", ctx)
        self.assertEqual([m.kind for m, _ in rows], ["say", "error"])
        ctx = bt.ConditionContext(active=["Mod B.esp", "Mod A - Mod B Patch.esp"])
        self.assertEqual([m.kind for m, _ in bt.active_messages(self.ml, "Mod A.esp", ctx)], ["error"])
        rows = bt.active_messages(self.ml, "Mod CFix.esp", bt.ConditionContext(active=[]))
        self.assertIs(rows[0][1], UNKNOWN)  # file() with no resolver

    def test_flow_mapping_and_plain_scalars(self):
        data = bt.parse_yaml("a: { x: 1, y: 'two', z: [ 'p', q ] }\nb: true\nc:\n  - 1\n  - ~\n")
        self.assertEqual(data, {"a": {"x": 1, "y": "two", "z": ["p", "q"]}, "b": True, "c": [1, None]})

    def test_unsupported_yaml_is_an_error(self):
        with self.assertRaises(bt.MasterlistError):
            bt.parse_yaml("a: |\n  text\n")
        with self.assertRaises(bt.MasterlistError):
            bt.parse_yaml("a: 'open\n")


class Conditions(unittest.TestCase):
    def ctx(self, **kw):
        return bt.ConditionContext(active=kw.pop("active", ["A.esp", "B.esp", "ccXYZ001.esl"]), **kw)

    def test_boolean_logic_and_precedence(self):
        c = self.ctx()

        def e(s):
            return bt.evaluate(s, c)
        self.assertIs(e('active("a.esp")'), True)
        self.assertIs(e('not active("zz.esp")'), True)
        self.assertIs(e('active("zz.esp") or active("b.esp") and active("a.esp")'), True)
        self.assertIs(e('(active("zz.esp") or active("b.esp")) and active("zz.esp")'), False)
        self.assertIs(e(""), True)
        self.assertIs(e(None), True)

    def test_regex_active_and_many_active(self):
        c = self.ctx()
        self.assertIs(bt.evaluate('active("cc[A-Z]{3}\\d{3}\\.es[lm]")', c), True)
        self.assertIs(bt.evaluate('many_active("[AB]\\.esp")', c), True)
        self.assertIs(bt.evaluate('many_active("ccXYZ.*")', c), False)

    def test_unknown_is_never_a_guess(self):
        c = self.ctx()
        self.assertIs(bt.evaluate('file("x.dll")', c), UNKNOWN)
        self.assertIs(bt.evaluate('frobnicate("x")', c), UNKNOWN)
        self.assertIs(bt.evaluate('active("a.esp" and', c), UNKNOWN)
        self.assertIs(bt.evaluate('checksum("a.esp", ABCD1234)', c), UNKNOWN)
        self.assertIs(bt.evaluate('is_master("a.esp")', c), UNKNOWN)
        # Kleene: a False operand decides an and, a True operand decides an or
        self.assertIs(bt.evaluate('file("x.dll") and active("zz.esp")', c), False)
        self.assertIs(bt.evaluate('file("x.dll") or active("a.esp")', c), True)
        self.assertIs(bt.evaluate('file("x.dll") and active("a.esp")', c), UNKNOWN)
        self.assertIs(bt.evaluate('not file("x.dll")', c), UNKNOWN)
        self.assertFalse(UNKNOWN)

    def test_file_readable_and_missing_version(self):
        present = {"skse/plugins/a.dll", "../skse64_loader.exe"}
        c = self.ctx(files=lambda p: p.casefold() in present)
        self.assertIs(bt.evaluate('file("SKSE/Plugins/A.dll")', c), True)
        self.assertIs(bt.evaluate('readable("../skse64_loader.exe")', c), True)
        self.assertIs(bt.evaluate('file("nope.dll")', c), False)
        self.assertIs(bt.evaluate('file("A.esp")', c), True)  # an active plugin is a file
        # missing file: only !=, < and <= hold; the version source is not needed
        self.assertIs(bt.evaluate('version("nope.esp", >=, "1.0")', c), False)
        self.assertIs(bt.evaluate('version("nope.esp", <, "1.0")', c), True)

    def test_version_checksum_is_master(self):
        c = self.ctx(files=lambda p: True, versions=lambda p: "4.3.1",
                     checksums=lambda p: 0xABCD1234, is_master=lambda n: n == "A.esp",
                     product_versions=lambda p: "1.6.1130.0")

        def e(s):
            return bt.evaluate(s, c)
        self.assertIs(e('version("A.esp", >=, "4.3")'), True)
        self.assertIs(e('version("A.esp", <, "4.3.1")'), False)
        self.assertIs(e('version("A.esp", ==, "4.3.1")'), True)
        self.assertIs(e('checksum("A.esp", ABCD1234)'), True)
        self.assertIs(e('checksum("A.esp", 11111111)'), False)
        self.assertIs(e('is_master("A.esp")'), True)
        self.assertIs(e('is_master("B.esp")'), False)
        self.assertIs(e('product_version("../SkyrimSE.exe", >=, "1.6.640.0")'), True)

    def test_regex_file_uses_listing(self):
        c = self.ctx(files=lambda p: None,
                     list_dir=lambda d: ["Bashed Patch, 0.esp", "x.esp"] if d == "" else None)
        self.assertIs(bt.evaluate('file("Bashed Patch.*\\.esp")', c), True)
        self.assertIs(bt.evaluate('file("Other.*\\.esp")', c), False)
        self.assertIs(bt.evaluate('file("sub/Other.*\\.esp")', c), UNKNOWN)
        self.assertIs(bt.evaluate('many("[a-z]\\.esp|Bashed.*")', c), True)

    def test_version_compare(self):
        cmp = bt.compare_versions
        self.assertEqual(cmp("1.10", "1.9"), 1)
        self.assertEqual(cmp("4.3.1", "4.3.1"), 0)
        self.assertEqual(cmp("4.3", "4.3.0"), 0)
        self.assertEqual(cmp("4.3.1", "4.3"), 1)
        self.assertEqual(cmp("1.0a", "1.0"), -1)  # trailing text is a pre-release marker
        self.assertEqual(cmp("2", "10"), -1)


class DescriptionTags(unittest.TestCase):
    def test_parse_markers(self):
        self.assertEqual(bt.parse_bash_tags("x {{BASH:Names, Stats}} y {{bash:Delev,Names}}"),
                         ["Names", "Stats", "Delev"])
        self.assertEqual(bt.parse_bash_tags("no tags"), [])

    def test_read_from_tes4_snam(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.esp"
            path.write_bytes(tes4_with_snam("Patch for X. {{BASH:Invent.Add,Relev}}"))
            self.assertEqual(bt.read_description_tags(path), ["Invent.Add", "Relev"])
            path.write_bytes(tes4_with_snam("plain description"))
            self.assertEqual(bt.read_description_tags(path), [])
            path.write_bytes(tes4_with_snam("A mod.\r\n\r\nVersion: 4.3.8a\r\nRequires 1.6"))
            self.assertEqual(bt.description_version(path), "4.3.8a")
            path.write_bytes(tes4_with_snam("no number here {{BASH:Names}}"))
            self.assertIsNone(bt.description_version(path))
            path.write_bytes(b"NOPE" + b"\0" * 40)
            with self.assertRaises(ValueError):
                bt.read_description_tags(path)


class Coverage(unittest.TestCase):
    def test_tags_covering(self):
        cover = bt.tags_covering
        self.assertEqual(cover(b"NPC_", b"SPLO", ["Actors.Spells", "Names", "Relev"]), ["Actors.Spells"])
        self.assertEqual(cover("LVLI", "LVLO", ["Relev", "Delev", "Keywords"]), ["Relev", "Delev"])
        self.assertEqual(cover("WEAP", "FULL", ["Names"]), ["Names"])
        self.assertEqual(cover("WEAP", "KWDA", ["Names", "NoMerge", "Unknown.Tag"]), [])
        self.assertEqual(cover("CELL", "XCLL", ["C.Light", "C.Water"]), ["C.Light"])
        # legacy spellings resolve as Wrye Bash resolves them
        three = ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"]
        self.assertEqual(cover("NPC_", "SNAM", ["Actors.Factions"]), three)
        self.assertEqual(cover("NPC_", "SNAM", ["Factions"]), three)
        self.assertEqual(cover("CONT", "CNTO", ["Invent"]), ["Invent.Add", "Invent.Remove"])
        self.assertEqual(cover("NPC_", "PRKR", ["Actors.Perks.Add"]), ["NPC.Perks.Add"])
        self.assertEqual(cover("CELL", "XCLC", ["C.GridFlags"]), ["C.ForceHideLand"])
        self.assertEqual(cover("FACT", "XNAM", ["Relations"]), ["Relations.Add", "Relations.Change"])

    def test_corrected_suspect_entries(self):
        cover = bt.tags_covering
        # C.SkyLighting is a DATA flag byte, not XCLL; C.RecordFlags is the header, not DATA
        self.assertEqual(cover("CELL", "XCLL", ["C.SkyLighting"]), [])
        self.assertEqual(cover("CELL", "DATA", ["C.SkyLighting"]), ["C.SkyLighting"])
        self.assertEqual(cover("CELL", "DATA", ["C.RecordFlags"]), [])
        self.assertEqual(cover("CELL", bt.HEADER_FLAGS, ["C.RecordFlags"]), ["C.RecordFlags"])
        # C.Owner, C.Climate, C.Water and C.MiscFlags share the CELL DATA flags
        self.assertEqual(cover("CELL", "DATA", ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"]),
                         ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"])
        # LNAM is not carried by C.Light; the light template is
        self.assertEqual(cover("CELL", "LNAM", ["C.Light"]), [])
        self.assertEqual(cover("CELL", "LTMP", ["C.Light"]), ["C.Light"])
        # Sound is not a whole record: SNDR carries no CTDA, CNAM, SNAM or FNAM
        for sub in ("CTDA", "CNAM", "SNAM", "FNAM"):
            self.assertEqual(cover("SNDR", sub, ["Sound"]), [], sub)
        self.assertEqual(cover("SNDR", "GNAM", ["Sound"]), ["Sound"])
        self.assertEqual(cover("MUSC", "SNAM", ["Sound"]), [])
        # Stats cover only the stats record types, not COBJ or FLOR
        self.assertEqual(cover("COBJ", "DATA", ["Stats"]), [])
        self.assertEqual(cover("WEAP", "DATA", ["Stats"]), ["Stats"])
        # Scripts has no Skyrim SE patcher, so VMAD is never carried by any tag
        self.assertNotIn("Scripts", bt.TAG_COVERAGE)
        self.assertIn("Scripts", bt.INACTIVE_FOR_SSE)
        self.assertEqual(cover("NPC_", "VMAD", list(bt.TAG_COVERAGE)), [])
        # inventory belongs to NPC_, CONT and COBJ; outfits to OTFT only
        self.assertEqual(cover("COBJ", "CNTO", ["Invent.Add"]), ["Invent.Add"])
        self.assertEqual(cover("OTFT", "INAM", ["Invent.Add", "Outfits.Add"]), ["Outfits.Add"])
        # the sleeping outfit is not carried by NPC.DefaultOutfit
        self.assertEqual(cover("NPC_", "SOFT", ["NPC.DefaultOutfit"]), [])
        # face tags and head race tags are inactive for Skyrim SE
        for tag in ("NPC.Eyes", "NPC.Hair", "R.Eyes", "R.Head", "NpcFacesForceFullImport"):
            self.assertNotIn(tag, bt.TAG_COVERAGE)
        # LOOT-only spellings Wrye Bash drops carry nothing
        for tag in bt.UNKNOWN_TO_WB:
            self.assertEqual(bt.tags_covering("CELL", "XCLR", [tag]), [])

    def test_partial_subrecord_flags(self):
        partial = {t for t, f in bt.TAG_FACTS.items() if f["partial_subrecord"]}
        for tag in ("Stats", "Sound", "Graphics", "EffectStats", "EnchantmentStats",
                    "Actors.ACBS", "Actors.AIData", "Actors.Stats", "C.Owner", "C.Climate",
                    "C.Water", "C.SkyLighting", "C.MiscFlags", "C.ForceHideLand",
                    "R.Stats", "R.Skills", "R.Body-Size-F", "R.Body-Size-M",
                    "R.Voice-F", "R.Voice-M"):
            self.assertIn(tag, partial, tag)
        # header-flag tags and whole-subrecord tags are not partial
        for tag in ("C.RecordFlags", "Actors.RecordFlags", "Keywords", "ObjectBounds",
                    "C.Light", "C.Regions", "C.ImageSpace", "Outfits.Add"):
            self.assertNotIn(tag, partial, tag)

    def test_facts_cover_every_tag_and_shape(self):
        self.assertEqual(set(bt.TAG_COVERAGE), set(bt.TAG_FACTS))
        for tag, facts in bt.TAG_FACTS.items():
            self.assertIn(facts["merge"], ("attr", "entries", "cell"), tag)
            self.assertIn(facts["phase1"], (None, "SAFE", "SAFE_IF", "UNSAFE"), tag)
            self.assertIsInstance(facts["partial_subrecord"], bool, tag)
            self.assertTrue(facts["note"], tag)
        for alias, targets in bt.TAG_ALIASES.items():
            self.assertTrue(all(t in bt.TAG_COVERAGE for t in targets), alias)

    def test_every_tag_has_a_source_citation(self):
        for tag, facts in bt.TAG_FACTS.items():
            self.assertTrue(facts["src"], tag)
            for cite in facts["src"]:
                self.assertTrue(bt.check_citation(cite), (tag, cite))
        self.assertEqual(len(bt.WB_COMMIT), 40)
        int(bt.WB_COMMIT, 16)
        self.assertFalse(bt.check_citation("XX:1-2"))
        self.assertFalse(bt.check_citation("SK:5-2"))
        self.assertFalse(bt.check_citation("SK:0"))

    def test_phase1_tags_are_sourced_and_graded(self):
        wanted = {"Keywords", "C.ImageSpace", "C.Acoustic", "C.Encounter", "C.Location", "C.Music",
                  "C.LockList", "C.Regions", "C.Water", "C.Climate", "C.Light", "Invent.Add",
                  "Invent.Remove", "Actors.Spells", "Actors.AIPackages", "Factions", "Outfits",
                  "Relev", "Delev", "ObjectBounds"}
        self.assertEqual(set(bt.PHASE1_TAGS), wanted)
        for name, current in bt.PHASE1_TAGS.items():
            for tag in current:
                facts = bt.TAG_FACTS[tag]
                self.assertIn(facts["phase1"], ("SAFE", "SAFE_IF", "UNSAFE"), tag)
                self.assertTrue(facts["src"], tag)
                self.assertTrue(all(bt.check_citation(c) for c in facts["src"]), tag)
        # every graded tag is on the whitelist
        graded = {t for t, f in bt.TAG_FACTS.items() if f["phase1"]}
        listed = {t for tags in bt.PHASE1_TAGS.values() for t in tags}
        self.assertEqual(graded, listed)
        self.assertEqual(bt.TAG_FACTS["C.Water"]["phase1"], "UNSAFE")
        self.assertEqual(bt.TAG_FACTS["Keywords"]["phase1"], "SAFE")
        # a SAFE tag carries no partial subrecord and only subrecords with a known layout
        for tag, facts in bt.TAG_FACTS.items():
            if facts["phase1"] == "SAFE":
                self.assertFalse(facts["partial_subrecord"], tag)
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for sub in subs:
                        keys = [(t, sub) for t in sorted(types or [])] + [("*", sub)]
                        self.assertTrue(any(k in bt.FORMID_LAYOUT for k in keys), (tag, sub))

    def test_formid_layout_offsets(self):
        lay = bt.FORMID_LAYOUT
        self.assertEqual(lay[("LVLI", "LVLO")]["fids"], (4,))
        self.assertEqual(lay[("LVLI", "LVLO")]["size"], 12)
        self.assertEqual(lay[("NPC_", "SNAM")]["fids"], (0,))
        self.assertEqual(lay[("*", "COED")]["conditional_fids"], (4,))
        self.assertEqual(lay[("*", "OBND")]["fids"], ())
        self.assertEqual(lay[("CELL", "XCLL")]["fids"], ())
        for key, item in lay.items():
            self.assertTrue(item["src"], key)
            self.assertTrue(all(bt.check_citation(c) for c in item["src"]), key)
            for off in item["fids"]:
                self.assertEqual(off % 4, 0, key)
            if "element" in item:
                self.assertEqual(item["element"], 4, key)

    def test_tag_facts_resolves_aliases(self):
        self.assertEqual(len(bt.tag_facts("Factions")), 3)
        self.assertEqual(bt.tag_facts("Unknown.Tag"), [])


class LoadAndResolver(unittest.TestCase):
    def test_pin_mismatch_and_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "masterlist.yaml"
            path.write_text(FIXTURE, encoding="utf-8", newline="\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(len(bt.load_masterlist(path, digest).plugins), 4)
            with self.assertRaises(bt.MasterlistError):
                bt.load_masterlist(path, "0" * 64)

    def test_data_file_resolver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mod" / "SKSE" / "Plugins").mkdir(parents=True)
            (root / "mod" / "SKSE" / "Plugins" / "A.DLL").write_bytes(b"abc")
            (root / "mod" / "B.esp").write_bytes(b"x")
            (root / "game").mkdir()
            (root / "game" / "skse64_loader.exe").write_bytes(b"x")
            res = bt.DataFileResolver([root / "mod"], root / "game")
            c = bt.ConditionContext(files=res.files, list_dir=res.list_dir, checksums=res.checksums)
            self.assertIs(bt.evaluate('file("skse/plugins/a.dll")', c), True)
            self.assertIs(bt.evaluate('file("../skse64_loader.exe")', c), True)
            self.assertIs(bt.evaluate('file("SKSE/Plugins/([^\\.]+\\.dll)")', c), True)
            self.assertIs(bt.evaluate('file("missing.dll")', c), False)
            self.assertIs(bt.evaluate('checksum("SKSE/Plugins/A.dll", 352441C2)', c), True)  # crc32(b"abc")


if __name__ == "__main__":
    unittest.main()
