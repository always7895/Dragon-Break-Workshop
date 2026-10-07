"""S3-1a fact-layer tests: synthetic bytes only, no admission.

R2 A/F and R3 P2-A/B/C/E/F, P3-C/E. Catalogue rules and their exact-evidence
assertions are tested in test_modops_autonomy_synth_rules.py.
"""
import copy
import hashlib
import io
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mo2fixture import modops
from test_modops_packed import synthetic_bsa
from test_modops_zhtw import packed_bsa

s = modops.toolkit_sibling("autonomy_supply")
codec = modops.toolkit_sibling("localization_binary")
a = modops.toolkit_sibling("autonomy")
ROOT = Path(__file__).resolve().parents[1]
_, POLICY = a.load_policy(ROOT / a.POLICY_PATH)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def subrecord(tag, body, large=False):
    return ((b"XXXX\x04\x00" + struct.pack("<I", len(body))) if large else b"") + tag + struct.pack(
        "<H", 0 if large else len(body)) + body


def group(label=b"WRLD", body=b"", span=None, kind=0):
    return struct.pack("<4sI4sI8s", b"GRUP", len(body) + 24 if span is None else span, label, kind, b"\0" * 8) + body


def plugin(*, hedr=0x3FD9999A, form=44, flags=0, masters=(), groups=(), large=False, data=None):
    if data is None:
        data = subrecord(b"HEDR", struct.pack("<III", hedr, 0, 0), large)
        for name in masters:
            data += subrecord(b"MAST", name.encode("ascii") + b"\0", large) + subrecord(b"DATA", b"\0" * 8)
    return struct.pack("<4sIIIIHH", b"TES4", len(data), flags, 0, 0, form, 0) + data + b"".join(groups)


def nif(stream=100, version=0x14020007, endian=1, user=12):
    return s.NIF_LINE + struct.pack("<IBIII", version, endian, user, 123, stream)


def hkx(pointer=8):
    return b"\x57\xe0\xe0\x57\x10\xc0\xc0\x10" + b"\0" * 8 + bytes([pointer]) + b"\0" * 3


def option(name="A", kind="Optional", source="a.dds", destination="textures/a.dds"):
    return ('<plugin name="' + name + '"><typeDescriptor><type name="' + kind + '"/></typeDescriptor>'
            '<files><file source="' + source + '" destination="' + destination + '"/></files></plugin>')


def fomod(kind="SelectExactlyOne", options=None, *, extra="", required="", steps=None):
    if steps is None:
        steps = ('<installStep name="S"><optionalFileGroups><group name="G" type="' + kind + '"><plugins>'
                 + (option() if options is None else options) + '</plugins></group></optionalFileGroups></installStep>')
    return ('<config>' + extra + '<requiredInstallFiles>' + required + '</requiredInstallFiles>'
            '<installSteps order="Explicit">' + steps + '</installSteps></config>').encode()


class PluginHeaderTests(unittest.TestCase):
    def facts(self, raw):
        return s.plugin_header_facts(io.BytesIO(raw), len(raw))

    def refuses(self, raw):
        with self.assertRaises(modops.ModopsError) as caught:
            self.facts(raw)
        self.assertEqual(caught.exception.code, "PLUGIN_UNREADABLE")

    def test_raw_hedr_form_flags_masters_and_groups(self):
        for hedr in (0x3FD9999A, 0x3FDAE148, 0xDEADBEEF):
            for form in (44, 43, 99):
                with self.subTest(hedr=hedr, form=form):
                    raw = plugin(hedr=hedr, form=form, flags=0x201, masters=("Skyrim.esm", "Other.esp"),
                                 groups=(group(b"WRLD"), group(b"STAT"), group(b"WRLD")), large=True)
                    self.assertEqual(self.facts(raw), {"masters": ["Skyrim.esm", "Other.esp"], "esm": True,
                        "light": True, "hedr_version": "0x%08X" % hedr, "form_version": form, "top_groups": ["STAT", "WRLD"]})
        self.assertEqual(self.facts(plugin())["top_groups"], [])
        self.assertFalse(self.facts(plugin())["light"])
        self.assertFalse(self.facts(plugin())["esm"])

    def test_every_size_and_subrecord_refusal(self):
        good = plugin()
        cases = [b"", good[:23], b"FAIL" + good[4:], good[:-1], plugin(flags=0x40000), plugin(data=b""),
                 plugin(data=b"HEDR\x0c\0short"), plugin(data=subrecord(b"HEDR", b"short")),
                 plugin(data=subrecord(b"HEDR", b"\0" * 12) * 2), plugin(data=b"XXXX\x04\x00\0\0\0\0"),
                 plugin(data=b"XXXX\x03\x00abc"), plugin(data=b"XXXX\x04\0\xff\xff\xff\xffMAST\0\0a\0"),
                 plugin(data=(b"XXXX\x04\0\0\0\0\0" * 2)),
                 plugin(data=b"XXXX\x04\0abc"), plugin(data=subrecord(b"????", b"x"))]
        for body in (b"", b"a", b"a\0x\0", b"../a.esm\0", b"bad.dll\0", b"x\xff.esm\0", b"CON.esm\0"):
            cases.append(plugin(data=subrecord(b"HEDR", b"\0" * 12) + subrecord(b"MAST", body)))
        cases.append(plugin(masters=("Same.esm", "SAME.ESM")))
        huge = bytearray(good)
        struct.pack_into("<I", huge, 4, (1 << 20) + 1)
        cases.append(bytes(huge))
        for i, raw in enumerate(cases):
            with self.subTest(case=i):
                self.refuses(raw)
        for size in (0, -1, True, len(good) + 1, len(good) - 1):
            with self.subTest(size=size), self.assertRaises(modops.ModopsError) as caught:
                s.plugin_header_facts(io.BytesIO(good), size)
            self.assertEqual(caught.exception.code, "PLUGIN_UNREADABLE")

    def test_top_group_record_type_character_set(self):
        for label in (b"NPC_", b"A1BC", b"WRLD"):
            with self.subTest(label=label):
                self.assertEqual(self.facts(plugin(groups=(group(label),)))["top_groups"], [label.decode("ascii")])
        for label in (b"A1B?", b"npc_", b"Npc_", b"NPC\xff"):
            with self.subTest(label=label):
                self.refuses(plugin(groups=(group(label),)))

    def test_group_walker_is_bounded_and_never_recurses_or_decompresses(self):
        for g in (group(span=0), group(span=23), group(span=25), group(kind=1), group(label=b"A1B?"),
                  group()[:-1], b"NOPE" + group()[4:]):
            self.refuses(plugin(groups=(g,)))
        self.refuses(plugin(groups=(group(),) * 4097))
        self.assertEqual(self.facts(plugin(groups=(group(),) * 4096))["top_groups"], ["WRLD"])
        # A malformed nested body must be skipped, not traversed by this header-only reader.
        raw = plugin(groups=(group(body=group(span=0) + b"compressed garbage"),))
        class Reader(io.BytesIO):
            def read(self, count=-1):
                self_counts.append(count)
                if count < 0 or count > 1 << 20:
                    raise AssertionError("unbounded read")
                return super().read(count)
        self_counts = []
        with mock.patch.object(modops, "parse_plugin", side_effect=AssertionError("no recursive parser")), \
                mock.patch.object(modops, "plugin_masters", side_effect=AssertionError("no legacy parser")):
            self.assertEqual(s.plugin_header_facts(Reader(raw), len(raw))["top_groups"], ["WRLD"])
        self.assertEqual(self_counts, [24, 18, 24])

    def test_io_failure_is_plugin_unreadable(self):
        class Broken(io.BytesIO):
            def read(self, count=-1):
                raise OSError("synthetic read failure")
        with self.assertRaises(modops.ModopsError) as caught:
            s.plugin_header_facts(Broken(plugin()), len(plugin()))
        self.assertEqual(caught.exception.code, "PLUGIN_UNREADABLE")

    def test_nif_every_fixed_field_and_truncation(self):
        self.assertEqual(s._nif_format(nif()), "se_format")
        self.assertEqual(s._nif_format(nif(83)), "le_format")
        for raw in (nif(99), nif(version=1), nif(endian=0), nif(user=11), b"X" + nif()[1:],
                    nif().replace(b"\n", b"\r\n")):
            self.assertEqual(s._nif_format(raw), "other")
        for end in range(len(nif())):
            self.assertEqual(s._nif_format(nif()[:end]), "other")
        self.assertEqual(s._nif_format(nif() + b"payload"), "se_format")

    def test_havok_pointer_magic_and_truncation(self):
        self.assertEqual(s._hkx_format(hkx()), "se_format")
        self.assertEqual(s._hkx_format(hkx(4)), "le_format")
        for raw in (hkx(0), b"X" + hkx()[1:]) + tuple(hkx()[:n] for n in range(20)):
            self.assertEqual(s._hkx_format(raw), "other")


class MemberHeaderTests(unittest.TestCase):
    def headers(self, raw, **kw):
        stream = io.BytesIO(raw)
        index = codec.scan_archive(stream, len(raw), lambda *_: None, expected_sha256=sha(raw))
        return list(codec.iter_member_headers(stream, index, **kw))

    def test_versions_compression_embedded_names_and_size_units(self):
        members = {"meshes/a.nif": nif() + b"x" * 100, "meshes/a.bto": nif(), "meshes/a.btr": nif(83),
                   "odd/a.hkx": hkx(), "textures/a.dds": b"DDS " + b"z" * 1000, "sound/a.wav": b"sound" * 100}
        for version in (104, 105):
            for compressed in (False, True):
                for embedded in (False, True):
                    with self.subTest(version=version, compressed=compressed, embedded=embedded):
                        raw = packed_bsa(members, version, compressed, embedded)
                        actual = self.headers(raw)
                        self.assertEqual(len(actual), len(members))
                        for entry in actual:
                            data = members[entry["path"].replace("\\", "/")]
                            self.assertEqual(entry["original_size"], len(data))
                            self.assertIsNone(entry["code"])
                            self.assertEqual(entry["header"], None if entry["path"].endswith("wav") else data[:64])

    def test_only_selected_extensions_decode_and_uncompressed_reads_keep_only_header(self):
        raw = packed_bsa({"sound/a.wav": b"x" * 1000}, 104, True)
        with mock.patch.object(codec, "zlib_decode", side_effect=AssertionError("do not decode unrelated payload")):
            self.assertEqual(self.headers(raw)[0]["original_size"], 1000)
        raw = synthetic_bsa({"meshes/a.nif": nif() + b"x" * 10000})
        index = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None, expected_sha256=sha(raw))
        class Reader(io.BytesIO):
            def read(self, count=-1):
                reads.append(count)
                return super().read(count)
        reads = []
        entry = next(codec.iter_member_headers(Reader(raw), index))
        self.assertEqual(reads, [64])
        self.assertEqual(entry["original_size"], len(nif()) + 10000)
        self.assertEqual(len(entry["header"]), 64)

    def test_decoded_budget_before_allocation_and_remaining_unknown(self):
        raw = packed_bsa({"meshes/a.nif": nif() + b"x" * 100, "textures/a.dds": b"x" * 500}, 104, True)
        with mock.patch.object(codec, "zlib_decode", side_effect=AssertionError("budget precedes decode")):
            rows = self.headers(raw, budget=codec.MemberHeaderBudget(decoded=1))
        self.assertEqual([r["code"] for r in rows], ["BSA_DECODE_BUDGET"] * 2)
        self.assertTrue(all(r["original_size"] == "unknown" and r["header"] is None for r in rows))
        self.assertEqual(codec.MemberHeaderBudget().decoded, 512 << 20)
        # Both stored bytes and original bytes are bounded, not just a tiny packed span.
        for data, compressed in ((nif() + b"z" * 200, False), (nif() + b"z" * 200, True)):
            with mock.patch.object(codec, "MEMBER_LIMIT", 100):
                self.assertEqual(self.headers(packed_bsa({"meshes/a.nif": data}, 104, compressed))[0]["code"], "MEMBER_BUDGET")
        for kwargs in ({"nif_members": 0}, {"nif_bytes": 1}):
            self.assertEqual(self.headers(raw, budget=codec.MemberHeaderBudget(**kwargs))[0]["code"], "NIF_BUDGET")
        for kw in ({"header_bytes": -1}, {"header_bytes": 4097}, {"header_bytes": True}):
            with self.assertRaises(codec.CodecError):
                self.headers(raw, **kw)
        with self.assertRaises(codec.CodecError):
            codec.MemberHeaderBudget(decoded=-1)

    def test_corrupt_payload_prefix_embedded_name_and_truncated_reads(self):
        for version in (104, 105):
            raw = bytearray(packed_bsa({"textures/a.dds": b"d" * 100}, version, True))
            index = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
            member = index.members[0]
            raw[member.offset + 4] ^= 255
            result = self.headers(bytes(raw))[0]
            self.assertEqual(result["original_size"], "unknown")
            self.assertEqual(result["code"], "ZLIB" if version == 104 else "LZ4_FRAME")
            struct.pack_into("<I", raw, member.offset, 0)
            self.assertEqual(self.headers(bytes(raw))[0]["code"], "MEMBER_SIZE")
        alias, original = "meshes/b.nif", "meshes/a.nif"
        raw = synthetic_bsa({original: nif(), alias: nif()}, embedded=True, aliases={alias: original})
        rows = {r["path"].replace("\\", "/"): r for r in self.headers(raw)}
        self.assertEqual(rows[alias]["code"], "MEMBER_NAME")
        self.assertEqual(rows[original]["header"], nif())
        raw = synthetic_bsa({original: nif()})
        index = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None, expected_sha256=sha(raw))
        self.assertEqual(next(codec.iter_member_headers(io.BytesIO(raw[:-1]), index))["code"], "ARCHIVE_TRUNCATED")

    def test_exact_alias_charged_per_member_and_no_change_to_table_budget(self):
        raw = synthetic_bsa({"meshes/a.nif": nif(), "meshes/b.nif": nif()}, aliases={"meshes/b.nif": "meshes/a.nif"})
        budget = codec.MemberHeaderBudget(decoded=len(nif()))
        rows = self.headers(raw, budget=budget)
        self.assertEqual(rows[0]["header"], nif())
        self.assertEqual(rows[1]["code"], "BSA_DECODE_BUDGET")
        self.assertEqual(codec.Budget().extracted, 64 << 20)
        self.assertEqual(codec.Budget().members, 256)


class ArchiveFactsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.q, self.work = self.root / "q", self.root / "work"
        self.q.mkdir()
        self.work.mkdir()
        (self.q / s.MARKER).write_bytes(b"synthetic owned quarantine")
        self.path = self.q / "a.zip"
        self.policy = copy.deepcopy(POLICY)
        self.limits = modops.ni_default_limits()
        self.limits.reserve = 0

    def archive(self, files):
        with zipfile.ZipFile(self.path, "w") as z:
            for path, data in files.items():
                z.writestr(path, data)

    def facts(self, files=None):
        if files is not None:
            self.archive(files)
        result = s.archive_facts(self.path, "zip", self.policy, work=self.work, limits=self.limits)
        self.assertEqual(list(self.work.iterdir()), [])
        return result

    def test_one_extraction_data_root_bound_identity_and_canonical_observations(self):
        files = {"Wrapper/Data/A.esp": plugin(masters=("Skyrim.esm",), groups=(group(b"STAT"),)),
                 "Wrapper/Data/meshes/a.nif": nif(), "Wrapper/Data/textures/a.dds": b"dds",
                 "Wrapper/Data/extras/NotRoot.esp": b"unreadable but not a root plugin", "readme.txt": b"not installed"}
        self.archive(files)
        with mock.patch.object(modops, "ni_extract_zip", wraps=modops.ni_extract_zip) as extract, \
                mock.patch.object(s, "_extract_member", side_effect=AssertionError("no extra extraction")):
            result = self.facts()
        extract.assert_called_once()
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["sha256"], sha(self.path.read_bytes()))
        self.assertEqual(result["size"], self.path.stat().st_size)
        self.assertEqual(result["facts_code_sha256"], sha(Path(s.__file__).read_bytes()))
        self.assertEqual(result["seven_zip_version"], "not-used")
        self.assertEqual(result["unpacked_bytes"], sum(map(len, files.values())) - len(b"not installed"))
        self.assertEqual(result["dds_bytes"], 3)
        self.assertEqual(result["non_dds_bytes"], result["unpacked_bytes"] - 3)
        self.assertEqual([p["name"] for p in result["plugins"]], ["A.esp"])
        self.assertEqual(result["installed_paths"], ["a.esp", "extras/notroot.esp", "meshes/a.nif", "textures/a.dds"])
        self.assertEqual(result["generator_inputs"], [])
        self.assertFalse(result["exterior"])
        self.assertTrue(result["lod_grass_unmodelled"])
        self.assertEqual(result["fomod"], {"present": False, "required_only": False, "answers": []})
        self.assertEqual(result, self.facts())
        self.assertEqual(result["inspection"], s.inspect_archive(self.path, self.policy, limits=self.limits, work=self.work))

    def test_light_plugins_use_installed_extension_or_header_flag(self):
        for name, flags, light in (("A.esl", 0, True), ("A.ESL", 0, True), ("A.esp", 0, False),
                                   ("A.esp", 0x200, True), ("A.esm", 0, False), ("A.esl", 0x200, True)):
            with self.subTest(name=name, flags=flags):
                result = self.facts({name: plugin(flags=flags, groups=(group(b"NPC_"),))})
                self.assertEqual(result["reasons"], [])
                self.assertEqual(len(result["plugins"]), 1)
                self.assertIs(result["plugins"][0]["light"], light)
                self.assertEqual(result["plugins"][0]["top_groups"], ["NPC_"])
        xml = fomod(steps="", required='<file source="source.ESL" destination="Installed.esl"/>')
        result = self.facts({"fomod/ModuleConfig.xml": xml, "source.ESL": plugin()})
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["plugins"][0]["name"], "Installed.esl")
        self.assertTrue(result["plugins"][0]["light"])

    def test_bsa_single_scan_resources_headers_and_paths(self):
        for version in (104, 105):
            members = {"textures/a.dds": b"x" * 1000, "meshes/a.nif": nif(), "odd/a.hkx": hkx(4),
                       "sound/a.wav": b"y" * 900, "meshes/a.btr": nif(83)}
            bsa = packed_bsa(members, version, True, True)
            with mock.patch.object(codec, "scan_archive", wraps=codec.scan_archive) as scan:
                result = self.facts({"Wrapper/Data/A.bsa": bsa, "Wrapper/Data/A.esp": plugin()})
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(result["reasons"], [])
            self.assertEqual(result["bsa"], [{"name": "A.bsa", "version": version, "files": len(members)}])
            self.assertEqual(result["unpacked_bytes"], len(bsa) + len(plugin()))
            self.assertEqual(result["dds_bytes"], 1000)
            self.assertEqual(result["non_dds_bytes"], sum(len(v) for k, v in members.items() if not k.endswith("dds")) + len(plugin()))
            self.assertEqual(result["nif"], {"checked": 2, "se_format": 1, "le_format": 1, "other": 0})
            self.assertEqual(result["hkx"], {"checked": 1, "se_format": 0, "le_format": 1, "other": 0})
            self.assertEqual(result["generator_inputs"], ["**/*.hkx"])
            self.assertEqual(set(result["installed_paths"]), set(members) | {"a.bsa", "a.esp"})

    def test_loose_headers_unknown_plugin_and_lod_gap_sources(self):
        result = self.facts({"A.esp": b"bad", "meshes/a.bto": nif(83), "meshes/a.btr": b"truncated",
                             "meshes/a.nif": nif(), "meshes/a.hkx": b"truncated"})
        self.assertEqual(result["reasons"], ["PLUGIN_UNREADABLE"])
        self.assertEqual(result["plugins"], "unknown")
        self.assertEqual(result["exterior"], "unknown")
        self.assertEqual(result["lod_grass_unmodelled"], "unknown")
        self.assertEqual(result["nif"], {"checked": 3, "se_format": 1, "le_format": 1, "other": 1})
        self.assertEqual(result["hkx"]["other"], 1)
        for label in (b"STAT", b"TREE", b"GRAS", b"LTEX"):
            self.assertTrue(self.facts({"A.esp": plugin(groups=(group(label),))})["lod_grass_unmodelled"])
        for path in ("textures/terrain/a.dds", "meshes/lod/a.nif", "lod/a.nif"):
            # A root plugin anchors Data so the asset path is preserved.
            self.assertTrue(self.facts({"A.esp": plugin(), path: nif()})["lod_grass_unmodelled"])
        result = self.facts({"A.esp": plugin(groups=(group(),))})
        self.assertTrue(result["exterior"])
        self.assertFalse(result["lod_grass_unmodelled"])
        result = self.facts({"textures/a.dds": b"x"})
        self.assertEqual((result["plugins"], result["bsa"]), ([], []))
        self.assertEqual(result["nif"], {"checked": 0, "se_format": 0, "le_format": 0, "other": 0})

    def test_generator_rules_every_pattern_and_anchoring(self):
        cases = {"meshes/actors/character/behaviors/a.hkx": "meshes/actors/**/behaviors/*.hkx",
                 "meshes/actors/animations/a.txt": "meshes/actors/**/animations/**",
                 "Nemesis_Engine/a.txt": "Nemesis_Engine/**", "Pandora_Engine/a.txt": "Pandora_Engine/**",
                 "where/FNIS_X_List.txt": "FNIS_*_List.txt", "where/FNISx.hkx": "**/FNIS*.hkx",
                 "meshes/behavior/a.hkx": "meshes/**/*.hkx with behavior component",
                 "meshes/actors/a.hkx": "meshes/actors/**/*.hkx",
                 "meshes/animationdata/a.txt": "meshes/animationdata/**",
                 "meshes/animationsetdata/a.txt": "meshes/animationsetdata/**", "a.hkx": "**/*.hkx"}
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertIn(expected, s._generator_rules([path.upper()]))
                result = self.facts({"Wrapper/Data/A.esp": plugin(), "Wrapper/Data/" + path: hkx()})
                self.assertIn(expected, result["generator_inputs"])
        self.assertEqual(s._generator_rules(["wrapper/Nemesis_Engine/a.txt", "wrapper/meshes/animationdata/a.txt",
                                             "meshes/notanimationdata/a.txt"]), [])
        result = self.facts({"A.bsa": synthetic_bsa({"meshes/animationdata/a.txt": b"x"})})
        self.assertEqual(result["generator_inputs"], ["meshes/animationdata/**"])

    def test_fomod_deterministic_classes_and_strict_derived_answers(self):
        for kind, opts, answers in (
                ("SelectAll", option() + option("B", "Recommended"), ["S / G / A", "S / G / B"]),
                ("SelectExactlyOne", option(), ["S / G / A"]),
                ("SelectAtLeastOne", option(), ["S / G / A"]),
                ("SelectAny", option(kind="Required") + option("B", "NotUsable"), ["S / G / A"]),
                ("SelectAtMostOne", option(kind="Required"), ["S / G / A"]),
                ("SelectAny", option(kind="NotUsable"), ["S / G / (none)"]),
                ("SelectAtMostOne", option(kind="NotUsable"), ["S / G / (none)"])):
            with self.subTest(kind=kind, answers=answers):
                xml = fomod(kind, opts, required='<file source="a.dds" destination="required.dds"/>')
                with mock.patch.object(modops, "fomod_plan", wraps=modops.fomod_plan) as strict:
                    result = self.facts({"fomod/ModuleConfig.xml": xml, "a.dds": b"x"})
                self.assertEqual(result["reasons"], [])
                self.assertEqual(result["fomod"], {"present": True, "required_only": False, "answers": answers})
                strict.assert_called_once()
                self.assertIs(strict.call_args.args[2]["strict"], True)
                self.assertEqual(strict.call_args.args[2]["recorded"], answers)
        xml = fomod(steps="", required='<file source="a.dds" destination="textures/a.dds"/>')
        result = self.facts({"fomod/ModuleConfig.xml": xml, "a.dds": b"abc"})
        self.assertEqual(result["fomod"], {"present": True, "required_only": True, "answers": []})
        self.assertEqual(result["installed_paths"], ["textures/a.dds"])
        self.assertEqual(result["unpacked_bytes"], 3)

    def test_fomod_choices_conditions_flags_and_optional_singletons_are_unknown(self):
        configs = [fomod("SelectExactlyOne", option() + option("B")), fomod("SelectAtLeastOne", option() + option("B")),
                   fomod("SelectAny"), fomod("SelectAtMostOne"), fomod("SelectAny", option(kind="Recommended"))]
        for tag in ("flagDependency", "moduleDependencies", "gameDependency", "fileDependency", "conditionalFileInstalls",
                    "conditionFlags", "flag", "dependencyType", "visible", "fommDependency"):
            configs.append(fomod(extra="<" + tag + "/>"))
        configs.append(b'<config xmlns="urn:ignored"><requiredInstallFiles/></config>')
        for xml in configs:
            with self.subTest(xml=xml):
                result = self.facts({"fomod/ModuleConfig.xml": xml, "a.dds": b"x"})
                self.assertEqual(result["reasons"], ["FOMOD_NONDETERMINISTIC"])
                self.assertIsNone(result["fomod"]["answers"])
                for field in s.FACT_FIELDS:
                    self.assertEqual(result[field], "unknown", field)

    def test_fomod_strict_validation_failures_do_not_emit_answers(self):
        cases = [(fomod(steps="", required='<file source="missing.dds" destination="textures/a.dds"/>'), "INSTALL_FOMOD_SOURCE_MISSING"),
                 (fomod("SelectAll", option(kind="NotUsable")), "INSTALL_FOMOD_CHOICE_INVALID"),
                 (fomod("SelectExactlyOne", option(kind="Required") + option("B", "Required")), "INSTALL_FOMOD_CHOICE_INVALID"),
                 (fomod("SelectAll", option() + option()), "INSTALL_FOMOD_CHOICE_INVALID"),
                 (fomod(steps="", required='<file source="a.dds" destination="textures/a.dds" alwaysInstall="true"/>'), "INSTALL_FOMOD_UNMODELLED"),
                 (fomod(steps="", required='<file source="a.dds" destination="textures/a.dds"/>'
                                          '<file source="b.dds" destination="textures/a.dds"/>'), "INSTALL_FOMOD_OVERLAP")]
        for xml, expected in cases:
            with self.subTest(code=expected):
                result = self.facts({"fomod/ModuleConfig.xml": xml, "a.dds": b"a", "b.dds": b"b"})
                self.assertEqual(result["reasons"], [expected])
                self.assertIsNone(result["fomod"]["answers"])
                self.assertEqual(result["installed_paths"], "unknown")

    def test_fomod_installed_provider_set_excludes_unused_plugins_and_remaps_assets(self):
        opts = (option("A", "Required", "chosen.esp", "Provider.esp") +
                option("B", "NotUsable", "notchosen.esp", "Unused.esp"))
        required = ('<file source="a.hkx" destination="elsewhere/a.hkx"/>'
                    '<file source="a.dds" destination="textures/one.dds"/>'
                    '<file source="a.dds" destination="textures/two.dds"/>')
        result = self.facts({"Wrapper/fomod/ModuleConfig.xml": fomod("SelectAny", opts, required=required),
                             "Wrapper/chosen.esp": plugin(), "Wrapper/notchosen.esp": b"invalid, not selected",
                             "Wrapper/a.hkx": hkx(), "Wrapper/a.dds": b"123"})
        self.assertEqual(result["reasons"], [])
        self.assertEqual([p["name"] for p in result["plugins"]], ["Provider.esp"])
        self.assertEqual(result["installed_paths"], ["elsewhere/a.hkx", "provider.esp", "textures/one.dds", "textures/two.dds"])
        self.assertEqual(result["unpacked_bytes"], len(plugin()) + len(hkx()) + 6)
        self.assertEqual(result["dds_bytes"], 6)
        self.assertEqual(result["generator_inputs"], ["**/*.hkx"])

    def test_repeated_bsa_placement_scans_and_decodes_once_but_counts_each_destination(self):
        bsa = packed_bsa({"textures/a.dds": b"x" * 100}, 105, True)
        required = '<file source="a.bsa" destination="A.bsa"/><file source="a.bsa" destination="B.bsa"/>'
        with mock.patch.object(codec, "scan_archive", wraps=codec.scan_archive) as scan, \
                mock.patch.object(codec, "iter_member_headers", wraps=codec.iter_member_headers) as headers:
            result = self.facts({"fomod/ModuleConfig.xml": fomod(steps="", required=required), "a.bsa": bsa})
        self.assertEqual(result["reasons"], [])
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(headers.call_count, 1)
        self.assertEqual(result["unpacked_bytes"], len(bsa) * 2)
        self.assertEqual(result["dds_bytes"], 200)
        self.assertEqual(result["non_dds_bytes"], 0)
        self.assertEqual(result["installed_paths"], ["a.bsa", "b.bsa", "textures/a.dds"])

    def test_expanded_bsa_members_are_bounded_after_repeated_placement(self):
        bsa = synthetic_bsa({"textures/a.dds": b"x", "textures/b.dds": b"y"})
        required = '<file source="a.bsa" destination="A.bsa"/><file source="a.bsa" destination="B.bsa"/>'
        # Original inspection sees four files; mapping sees two containers plus
        # four content members. Do not permit a bounded FOMOD map to multiply an
        # otherwise bounded BSA into unbounded observation work.
        self.limits.max_files = 4
        with mock.patch.object(codec, "iter_member_headers", side_effect=AssertionError("limit before decoding")):
            result = self.facts({"fomod/ModuleConfig.xml": fomod(steps="", required=required), "a.bsa": bsa})
        self.assertEqual(result["reasons"], ["INSTALL_ARCHIVE_LIMIT"])
        self.assertEqual(result["installed_paths"], "unknown")

    def test_bsa_unknown_decode_sizes_never_default_to_zero(self):
        bsa = packed_bsa({"meshes/a.nif": nif(), "textures/a.dds": b"x" * 100}, 104, True)
        with mock.patch.object(codec, "MemberHeaderBudget", return_value=codec.MemberHeaderBudget(decoded=1)):
            result = self.facts({"A.bsa": bsa})
        self.assertEqual(result["reasons"], ["BSA_DECODE_BUDGET"])
        for field in ("nif", "dds_bytes", "non_dds_bytes"):
            self.assertEqual(result[field], "unknown")
        self.assertEqual(result["unpacked_bytes"], len(bsa))
        self.assertEqual(result["installed_paths"], ["a.bsa", "meshes/a.nif", "textures/a.dds"])
        self.assertEqual(result["hkx"], {"checked": 0, "se_format": 0, "le_format": 0, "other": 0})
        with mock.patch.object(codec, "MemberHeaderBudget", return_value=codec.MemberHeaderBudget(nif_members=0)):
            result = self.facts({"A.bsa": bsa})
        self.assertEqual(result["reasons"], ["NIF_BUDGET"])
        self.assertEqual(result["nif"], "unknown")

    def test_s2_exclusion_codes_and_malformed_inputs(self):
        cases = [({"x.dll": b"x"}, "CODE_CONTENT"), ({"x.dds": b"BSA\0fake"}, "DISGUISED_ARCHIVE"),
                 ({"x.bsa": b"broken"}, "BSA_UNINSPECTABLE"), ({"x.ba2": b"x"}, "BA2_UNINSPECTABLE"),
                 ({"x.zip": b"x"}, "NESTED_ARCHIVE"), ({"a.xml": b"<x/>"}, "XML_LOCATION"),
                 ({"readme": b"x"}, "EXTENSION_NOT_ALLOWED"),
                 ({"A.bsa": synthetic_bsa({"scripts/x.pex": b"x"})}, "CODE_CONTENT"),
                 ({"fomod/ModuleConfig.xml": b"<!DOCTYPE config><config/>"}, "INSTALL_FOMOD_INVALID"),
                 ({"fomod/ModuleConfig.xml": b'<config><file source="a.dds" destination="x.pex"/></config>', "a.dds": b"x"}, "FOMOD_DESTINATION"),
                 ({"fomod/ModuleConfig.xml": b"<config/>", "other/fomod/ModuleConfig.xml": b"<config/>"}, "FOMOD_AMBIGUOUS")]
        for files, code in cases:
            with self.subTest(code=code):
                result = self.facts(files)
                self.assertEqual(result["reasons"], [code])
                self.assertEqual(result["installed_paths"], "unknown")
        for files in ({"../x.dds": b"x"}, {"a.dds": b"a", "A.dds": b"b"}, {"a.dds": b"x", "a.dds/b.dds": b"x"}):
            self.assertEqual(self.facts(files)["reasons"], ["INSTALL_ARCHIVE_UNSAFE"])
        self.path.write_bytes(b"broken")
        self.assertEqual(self.facts()["reasons"], ["INSTALL_ARCHIVE_INVALID"])
        self.archive({"x.dds": b"x"})
        (self.q / s.MARKER).unlink()
        self.assertEqual(self.facts()["reasons"], ["QUARANTINE_UNREADABLE"])

    def test_installer_limits_disk_checks_and_archive_mutation(self):
        for field, limit, expected in (("max_files", 0, "INSTALL_ARCHIVE_LIMIT"), ("max_bytes", 0, "INSTALL_ARCHIVE_LIMIT"),
                                       ("max_ratio", 0, "INSTALL_ARCHIVE_LIMIT"), ("reserve", 1 << 60, "INSTALL_DISK_SPACE")):
            old = getattr(self.limits, field)
            setattr(self.limits, field, limit)
            result = self.facts({"textures/a.dds": b"x"})
            self.assertEqual(result["reasons"], [expected])
            self.assertEqual(result["unpacked_bytes"], "unknown")
            setattr(self.limits, field, old)
        self.archive({"textures/a.dds": b"x"})
        original = modops.ni_extract_zip
        def changed(*args):
            original(*args)
            self.path.write_bytes(b"changed after extraction")
        with mock.patch.object(modops, "ni_extract_zip", side_effect=changed):
            result = self.facts()
        self.assertEqual(result["reasons"], ["ARCHIVE_CHANGED"])
        self.assertEqual(result["inspection"], "unknown")
        for field in s.FACT_FIELDS:
            self.assertEqual(result[field], "unknown")

    def test_extracted_mutation_invalidates_facts(self):
        original = s._facts_inspection
        def changed(root, *args):
            result = original(root, *args)
            (root / "textures/a.dds").write_bytes(b"different")
            return result
        with mock.patch.object(s, "_facts_inspection", side_effect=changed):
            result = self.facts({"textures/a.dds": b"x"})
        self.assertEqual(result["reasons"], ["ARCHIVE_CHANGED"])
        self.assertEqual(result["unpacked_bytes"], "unknown")
        self.assertEqual(result["inspection"], "unknown")
        self.assertIsNone(result["fomod"]["answers"])

    def test_7z_single_extract_installer_mapping_and_version(self):
        self.path = self.q / "a.7z"
        self.path.write_bytes(b"synthetic placeholder")
        raw_nif = nif()
        listing = ("--\nPath = a.7z\nType = 7z\n----------\nPath = Wrapper/Data/meshes/a.nif\nSize = " +
                   str(len(raw_nif)) + "\nAttributes = A\n\n").encode()
        seen = []
        def native(argv, deadline, work):
            seen.append(argv)
            self.assertEqual(deadline, self.limits.deadline)
            self.assertEqual(work, self.work)
            if argv[1] == "i":
                return 0, b"\n7-Zip 26.03 (x64) : synthetic\n"
            if argv[1] == "l":
                return 0, listing
            dest = Path(next(v[2:] for v in argv if v.startswith("-o")))
            target = dest / "Wrapper/Data/meshes/a.nif"
            target.parent.mkdir(parents=True)
            target.write_bytes(raw_nif)
            return 0, b""
        with mock.patch.object(modops, "ensure_seven_zip", return_value="7z.exe") as ensure, \
                mock.patch.object(modops, "newinstall_native", side_effect=native):
            result = s.archive_facts(self.path, "7z", self.policy, work=self.work, limits=self.limits)
        self.assertEqual(result["reasons"], [])
        self.assertEqual([v[1] for v in seen], ["i", "l", "x"])
        self.assertEqual(ensure.call_args_list[0], mock.call(allow_bootstrap=False))
        self.assertEqual(result["seven_zip_version"], "26.03")
        self.assertEqual(result["installed_paths"], ["meshes/a.nif"])
        self.assertEqual(result["nif"]["se_format"], 1)
        self.assertEqual(list(self.work.iterdir()), [])
        with mock.patch.object(modops, "ensure_seven_zip", return_value="7z.exe"), \
                mock.patch.object(modops, "newinstall_native", return_value=(0, b"unrecognized banner")) as native_call:
            result = s.archive_facts(self.path, "7z", self.policy, work=self.work, limits=self.limits)
        self.assertEqual(result["reasons"], ["SEVEN_ZIP_VERSION_UNKNOWN"])
        self.assertEqual(native_call.call_count, 1)
        self.assertEqual(result["installed_paths"], "unknown")
        result = s.archive_facts(self.path, "zip", self.policy, work=self.work, limits=self.limits)
        self.assertEqual(result["reasons"], ["ARCHIVE_TYPE"])


if __name__ == "__main__":
    unittest.main()
