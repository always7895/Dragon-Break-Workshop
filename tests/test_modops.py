"""Unit tests for tools/modops.py (standard library only; run with python -m unittest discover -s tests)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402

OLD_BUILD = 1700000000   # 2023-11, inside SKSE 2.3.1's "must be recompiled" window
NEW_BUILD = 1790000000   # 2026-09, after the 2025-05-26 cut-off
AL, SIG, S629 = modops.AL_POST_AE, modops.SIGNATURES, modops.STRUCTS_POST_629
V5, NOSTRUCT = modops.EX_ADDRESS_LIBRARY_V5, modops.EX_NO_STRUCT_USE
RT = modops.RUNTIME_1_7_104


class SkseVerdictTests(unittest.TestCase):
    def verdict(self, ind, ind_ex=0, compat=(), build=NEW_BUILD, se=0):
        return modops.skse_verdict(ind, ind_ex, list(compat) + [0] * (16 - len(compat)), se, build)

    def test_old_address_library_build_must_be_recompiled(self):
        self.assertEqual(self.verdict(AL | S629, build=OLD_BUILD), ("REJECT", "must be recompiled for new address library"))

    def test_v5_flag_bypasses_build_date_gate(self):
        self.assertEqual(self.verdict(AL | S629, V5, build=OLD_BUILD)[0], "LOADS")

    def test_old_build_that_lists_runtime_loads(self):
        self.assertEqual(self.verdict(AL | S629, compat=[RT], build=OLD_BUILD)[0], "LOADS_LISTED")

    def test_new_build_without_v5_passes_but_is_unverified(self):
        self.assertEqual(self.verdict(AL | S629)[0], "LOADS_UNVERIFIED")

    def test_version_specific_plugin_for_other_runtime_is_incompatible(self):
        self.assertEqual(self.verdict(0, compat=[modops.exe_version(1, 6, 1170)]), ("REJECT", "disabled, incompatible with current version of the game"))

    def test_missing_struct_flag_rejected_after_629(self):
        self.assertEqual(self.verdict(SIG)[1], "disabled, only compatible with versions earlier than 1.6.629")
        self.assertEqual(self.verdict(SIG, NOSTRUCT)[0], "LOADS")

    def test_unknown_flags_rejected(self):
        self.assertEqual(self.verdict(1 << 5)[1], "disabled, unsupported version independence method")

    def test_newer_script_extender_required(self):
        self.assertEqual(self.verdict(SIG | S629, se=modops.exe_version(2, 4, 0))[1], "disabled, requires newer script extender")


class PeTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "needs a Windows system DLL")
    def test_reads_exports_of_system_dll(self):
        dll = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "kernel32.dll"
        pe = modops.PEFile(dll.read_bytes())
        self.assertIn("CreateFileW", pe.exports())
        self.assertGreater(pe.timestamp, 0)

    def test_rejects_non_pe(self):
        with self.assertRaises(ValueError):
            modops.PEFile(b"not a pe file at all")


class VersionTests(unittest.TestCase):
    def test_ordering(self):
        key = modops.version_key
        self.assertLess(key("1.0"), key("1.0.1"))
        self.assertLess(key("1.9.3"), key("1.9.5"))
        self.assertLess(key("0.5.16"), key("0.5.25"))
        self.assertLess(key("1.0u"), key("1.0v"))
        self.assertFalse(key("2.0") < key("2.0"))


FOMOD = """<?xml version="1.0" encoding="utf-8"?>
<config>
  <moduleName>Example</moduleName>
  <requiredInstallFiles><file source="readme.txt" destination="docs\\readme.txt"/></requiredInstallFiles>
  <installSteps order="Explicit">
    <installStep name="Game">
      <optionalFileGroups order="Explicit">
        <group name="Runtime" type="SelectExactlyOne">
          <plugins order="Explicit">
            <plugin name="SE 1.5.97"><description/><files><folder source="SE" destination=""/></files>
              <conditionFlags><flag name="rt">se</flag></conditionFlags><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>
            <plugin name="SE/AE 1.7.99+"><description/><files><folder source="AE17" destination=""/></files>
              <conditionFlags><flag name="rt">ae17</flag></conditionFlags><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
  <conditionalFileInstalls><patterns>
    <pattern><dependencies operator="And"><flagDependency flag="rt" value="ae17"/></dependencies>
      <files><file source="extra\\ae17.ini" destination="SKSE\\Plugins\\extra.ini"/></files></pattern>
  </patterns></conditionalFileInstalls>
</config>
"""


class FomodTests(unittest.TestCase):
    def test_choose_pattern_selects_matching_plugin_and_conditional_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fomod").mkdir()
            (root / "fomod" / "ModuleConfig.xml").write_text(FOMOD, encoding="utf-8")
            picked, copies = modops.fomod_plan(root, ["1.7.99"])
            self.assertEqual(picked, ["Game / Runtime / SE/AE 1.7.99+"])
            self.assertIn(("folder", "AE17", ""), copies)
            self.assertIn(("file", "extra\\ae17.ini", "SKSE\\Plugins\\extra.ini"), copies)
            self.assertIn(("file", "readme.txt", "docs\\readme.txt"), copies)
            self.assertNotIn(("folder", "SE", ""), copies)

    def test_without_choice_select_exactly_one_is_ambiguous(self):
        # Contract tightening (plan M02, owner decision 9): an unsettled single-choice group is no longer
        # resolved to its first usable option; it needs an owner answer.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "FOMOD").mkdir()
            (root / "FOMOD" / "moduleconfig.xml").write_text(FOMOD, encoding="utf-8")
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.fomod_plan(root, [])
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("FOMOD_AMBIGUOUS", "NEEDS_HUMAN"))


class LayoutTests(unittest.TestCase):
    def test_data_root_finds_wrapped_data_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ModName v2" / "SKSE" / "Plugins").mkdir(parents=True)
            self.assertEqual(modops.data_root(root), root / "ModName v2")

    def test_data_root_unwraps_behavior_patch_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Pandora XPMSE Behavior Patch" / "Nemesis_Engine" / "mod" / "xpmse").mkdir(parents=True)
            self.assertEqual(modops.data_root(root), root / "Pandora XPMSE Behavior Patch")

    def test_find_ci_resolves_case_and_backslashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SKSE" / "Plugins").mkdir(parents=True)
            (root / "SKSE" / "Plugins" / "a.dll").write_bytes(b"x")
            self.assertEqual(modops.find_ci(root, "skse\\plugins\\A.DLL"), root / "SKSE" / "Plugins" / "a.dll")
            self.assertIsNone(modops.find_ci(root, "missing\\file"))


class DownloadMatchTests(unittest.TestCase):
    def test_matches_exact_version_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "Precision-72347-2-0-4-1674360214.7z").write_bytes(b"old")
            self.assertIsNone(modops.find_download([folder], 72347, "2.0.6"))
            (folder / "Precision 72347 2.0.6 2026-09-01T10-00Z abcd123.7z").write_bytes(b"new")
            self.assertEqual(modops.find_download([folder], 72347, "2.0.6").name, "Precision 72347 2.0.6 2026-09-01T10-00Z abcd123.7z")

    def test_old_nexus_name_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "TrueHUD-62775-1-1-10-1788000000.7z").write_bytes(b"x")
            self.assertIsNotNone(modops.find_download([folder], 62775, "1.1.10"))
            self.assertIsNone(modops.find_download([folder], 62775, "1.1.1"))

    def test_display_name_strips_research_notes(self):
        self.assertEqual(modops.display_name("Precision 2.0.6 (MAIN, Nexus file 798533, uri 60ca"), "Precision 2.0.6")
        self.assertEqual(modops.display_name("Auto Input Switch 1.3.1 (MAIN file, 2,949,788 bytes)"), "Auto Input Switch 1.3.1")
        self.assertEqual(modops.plain_version("1.5.4 (the Nexus file version field says 1)"), "1.5.4")


class ModlistTests(unittest.TestCase):
    def test_mod_states_ignore_blank_lines_and_separators(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "modlist.txt").write_text("# header\n+On\n-Off\n+Group_separator\n\n", encoding="utf-8")
            self.assertEqual(modops.mod_states(profile), {"On": True, "Off": False})

    def test_activate_keeps_lod_plugins_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = Path(tmp)
            profile = mo2 / "profiles" / "QA"
            profile.mkdir(parents=True)
            (profile / "plugins.txt").write_bytes(b"# header\r\n*A.esp\r\n*DynDOLOD.esp\r\n*Occlusion.esp\r\nB.esp\r\n")
            (profile / "loadorder.txt").write_bytes(b"A.esp\nDynDOLOD.esp\nOcclusion.esp\n")
            modops.activate_plugins(mo2, ["QA"], ["New.esp", "B.esp"])
            self.assertEqual((profile / "plugins.txt").read_bytes().decode(),
                             "# header\r\n*A.esp\r\n*B.esp\r\n*New.esp\r\n*DynDOLOD.esp\r\n*Occlusion.esp\r\n")
            self.assertEqual((profile / "loadorder.txt").read_bytes().decode(),
                             "A.esp\nNew.esp\nB.esp\nDynDOLOD.esp\nOcclusion.esp\n")

    def test_modlist_keeps_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "modlist.txt").write_bytes(b"# header\r\n+A\r\n-B\r\n")
            path, lines, nl = modops.read_modlist(profile)
            self.assertEqual((lines, nl), (["# header", "+A", "-B", ""], "\r\n"))
            modops.write_modlist(path, lines, nl)
            self.assertEqual(path.read_bytes(), b"# header\r\n+A\r\n-B\r\n")


def _sub(tag, data):
    import struct
    return tag + struct.pack("<H", len(data)) + data


def _rec(tag, form_id, body, compressed=False):
    import struct
    import zlib
    raw = struct.pack("<I", len(body)) + zlib.compress(body) if compressed else body
    return tag + struct.pack("<III", len(raw), 0x40000 if compressed else 0, form_id) + b"\0" * 8 + raw


def _plugin(records):
    import struct
    grup_body = b"".join(records)
    tes4 = _rec(b"TES4", 0, _sub(b"HEDR", b"\0" * 12) + _sub(b"MAST", b"Skyrim.esm\0"))
    return tes4 + b"GRUP" + struct.pack("<I", 24 + len(grup_body)) + b"MISC" + b"\0" * 12 + grup_body


class RetranslateTests(unittest.TestCase):
    def test_keeps_new_data_and_copies_only_text(self):
        new = _plugin([_rec(b"MISC", 0x800, _sub(b"FULL", b"Gold\0") + _sub(b"DATA", b"NEW!"), compressed=True),
                       _rec(b"MISC", 0x801, _sub(b"FULL", b"Brand new\0") + _sub(b"DATA", b"xxxx"))])
        old_cht = _plugin([_rec(b"MISC", 0x800, _sub(b"FULL", "金幣\0".encode()) + _sub(b"DATA", b"OLD!"))])
        merged, stats = modops.retranslate(new, old_cht)
        recs = {modops.record_key(n): n for n in modops.walk_records(modops.parse_plugin(merged))}
        first = dict((t, d) for t, d in modops.split_subrecords(recs[("MISC", 0x800)][2]))
        self.assertEqual(first[b"FULL"], "金幣\0".encode())
        self.assertEqual(first[b"DATA"], b"NEW!")
        self.assertTrue(recs[("MISC", 0x800)][3])  # stays compressed
        self.assertEqual(stats, {"records": 2, "matched": 1, "text_copied": 1, "untranslated_new_records": 1})
        self.assertEqual(modops.build_plugin(modops.parse_plugin(merged)), merged)  # GRUP sizes are consistent

    def test_rejects_localized_plugins(self):
        import struct
        loc = bytearray(_plugin([]))
        struct.pack_into("<I", loc, 8, 0x80)
        with self.assertRaises(ValueError):
            modops.retranslate(bytes(loc), bytes(loc))


if __name__ == "__main__":
    unittest.main()
