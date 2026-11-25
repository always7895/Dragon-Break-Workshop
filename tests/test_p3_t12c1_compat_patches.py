"""P3-T12c-1: compatibility patch report, version resource conditions and candidates."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
import modops_compat_patches as cpp
import test_smoke_compat as _smoke

PATCH_LINK = ("Patch for Target: [Target - Other Patch]"
              "(https://www.nexusmods.com/skyrimspecialedition/mods/777/)")


def plugin(path, description="", master=False, masters=()):
    text = description.encode() + b"\0" if description else b""
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800)
    for name in masters:
        raw = name.encode("cp1252") + b"\0"
        body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + bytes(8)
    if text:
        body += b"SNAM" + struct.pack("<H", len(text)) + text
    Path(path).write_bytes(b"TES4" + struct.pack("<IIIII", len(body), 1 if master else 0, 0, 0, 0) + body)


class Facts:
    def __init__(self, files=(), game=None):
        self.index = {f.casefold(): f for f in files}
        self.game_root = game

    def files(self, path):
        norm = str(path).replace("\\", "/")
        if norm.startswith("../"):
            return (Path(self.game_root) / norm[3:]).exists()
        return norm.casefold() in self.index

    def list_dir(self, directory):
        return [n for n in self.index if "/" not in n] if not directory else []

    def checksums(self, path):
        return 0xDEADBEEF


YAML = """\
plugins:
  - name: 'Target.esp'
    msg:
      - type: say
        content: 'Patch for {0}: {1}'
        subs: [ 'Target', '[Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)' ]
        condition: 'active("Other.esp") and not active("Target - Other Patch.esp")'
      - type: warn
        content: 'A compatibility patch is on the Target mod page.'
        condition: 'active("Other2.esp") and not active("Target - Other2 Patch.esp")'
      - type: say
        content: 'Install the patch from somewhere without a link.'
        condition: 'active("Other3.esp") and not active("Target - Other3 Patch.esp")'
      - type: say
        content: 'Compatibility patch needed for the new runtime.'
        condition: 'product_version("../SkyrimSE.exe", >=, "1.6.0.0")'
      - type: say
        content: 'Compatibility patch needed for old runtime.'
        condition: 'product_version("../SkyrimSE.exe", ==, "1.5.97.0")'
      - type: say
        content: 'Patch for the loader.'
        condition: 'version("../skse64_loader.exe", <, "2.0.20.0") and file("meshes/x.nif")'
      - type: say
        content: 'Patch only for old Other.'
        condition: 'version("Other.esp", <, "2.0")'
      - type: say
        content: 'A patch is described at [the page](https://www.nexusmods.com/skyrimspecialedition/mods/999/).'
        condition: 'active("Other4.esp")'
      - type: say
        content: 'Patch needed when many.'
        condition: 'many_active("Many.*[.]esp")'
  - name: 'Extra.esp'
    msg:
      - type: say
        content: 'Patch for a checksum.'
        condition: 'checksum("Other.esp", DEADBEEF)'
      - type: say
        content: 'Patch when master.'
        condition: 'is_master("Master.esm")'
  - name: 'Patch X.esp'
    req: [ 'Missing.esp' ]
    msg:
      - type: say
        content: 'Obsolete. Already included in Y.'
        condition: 'active("Y.esp")'
  - name: 'Plain.esp'
    inc:
      - name: 'Clash.esp'
        display: 'Clash'
    req: [ 'Absent.esm' ]
    msg:
      - type: error
        content: 'Plain is incompatible with something.'
  - name: 'Unknowable.esp'
    tag:
      - name: Names
        condition: 'version("../nothing.exe", >, "1.0")'
    msg:
      - type: say
        content: 'Patch to look at.'
        condition: 'version("Unversioned.esp", <, "1.0")'
  - name: 'Scoped.esp'
    msg:
      - type: say
        content: 'Patch {0}.'
        subs: [ 'for Gone' ]
        condition: 'active("Gone.esp") and not active("Gone Patch.esp")'
  - name: 'OpulentThievesGuild.esp'
    msg:
      - type: say
        content: 'You seem to be using ELFX, but you have not enabled a compatibility patch for it.'
        condition: 'active("EnhancedLightsandFX.esp") and not active("Embers XD.esp") and not active("Ragged Flagon.esp") and not active("Opulent Thieves Guild - ELFX Patch.esp")'
  - name: 'imp_helm_legend.esp'
    msg:
      - type: say
        content: 'You seem to be using USSEP, but you have not enabled a compatibility patch. A third party patch is available here: [Helmets](https://www.nexusmods.com/skyrimspecialedition/mods/12405/)'
        condition: 'active("USSEP.esp") and not active("imp_helm_USSEP.esp") and not active("WACCF.esp") and not active("Requiem.esp") and not active("ApothecaryAnniversaryUpdate.esp")'
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="t12c1-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.game = self.base / "Game"
        (self.game / "Data").mkdir(parents=True)

    def put_exe(self, name, version):
        path = self.game / name
        path.write_bytes(_smoke.pe_dll(file_version=version))
        return path

    def report(self, order, files=(), catalogue=None, enabled=None, descriptions=None,
               masters=None, providers=None):
        visible = {}
        for name in order:
            path = self.base / name
            plugin(path, (descriptions or {}).get(name, ""), master=name.endswith(".esm"),
                   masters=(masters or {}).get(name, ()))
            visible[name.casefold()] = {"name": name, "path": path,
                                        "provider": (providers or {}).get(name)}
        facts = Facts(files, self.game)
        ctx = cpp.make_context(order, visible, facts, self.game)
        ml = bt.Masterlist(bt.parse_yaml(YAML), "abc")
        return cpp.build_report(ml, order, visible, ctx, catalogue, enabled)


class VersionResource(Base):
    def test_reads_fixed_file_info_of_exe(self):
        exe = self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        self.assertEqual("1.5.97.0", cpp.pe_version(exe))
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        self.assertEqual("1.7.104.0", cpp.pe_version(exe))

    def test_unreadable_or_without_resource_is_none(self):
        self.assertIsNone(cpp.pe_version(self.game / "absent.exe"))
        junk = self.game / "junk.exe"
        junk.write_bytes(b"not a pe")
        self.assertIsNone(cpp.pe_version(junk))
        plain = self.game / "plain.dll"
        plain.write_bytes(_smoke.pe_dll())
        self.assertIsNone(cpp.pe_version(plain))

    def test_product_version_reads_the_string_resource(self):
        exe = self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        self.assertEqual("1.5.97.0", cpp.pe_product_version(exe))  # fixed version fallback
        exe.write_bytes(exe.read_bytes() + "ProductVersion".encode("utf-16-le") + bytes(2)
                        + bytes(2) + "1.6.1170.0".encode("utf-16-le") + bytes(2))
        self.assertEqual("1.6.1170.0", cpp.pe_product_version(exe))
        self.assertEqual("1.5.97.0", cpp.pe_version(exe))

    def test_make_versions_exe_plugin_and_unreadable(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        plugin(self.base / "A.esp", "Version: 3.1")
        plugin(self.base / "B.esp", "")
        visible = {"a.esp": {"path": self.base / "A.esp"}, "b.esp": {"path": self.base / "B.esp"}}
        versions, product = cpp.make_versions(visible, Facts(), self.game)
        self.assertEqual("1.5.97.0", versions("../SkyrimSE.exe"))
        self.assertEqual("1.5.97.0", product("../SkyrimSE.exe"))
        self.assertEqual("3.1", versions("A.esp"))
        self.assertEqual("", versions("B.esp"))  # no version string compares lower than any version
        self.assertIsNone(versions("../missing.exe"))
        self.assertIsNone(product("A.esp"))


class ConditionKinds(Base):
    def run_case(self, order, **kw):
        report = self.report(order, **kw)
        return {r["text"]: r for r in report["rows"]}, report

    def test_unknown_is_zero_with_readable_exe(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        rows, report = self.run_case(["Target.esp"])
        self.assertEqual(0, report["counts"]["unknown"])
        self.assertEqual([], report["unknown"])
        self.assertIn("Compatibility patch needed for old runtime.", rows)
        self.assertNotIn("Compatibility patch needed for the new runtime.", rows)

    def test_product_version_follows_the_exe(self):
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        rows, report = self.run_case(["Target.esp"])
        self.assertIn("Compatibility patch needed for the new runtime.", rows)
        self.assertNotIn("Compatibility patch needed for old runtime.", rows)
        self.assertEqual(0, report["counts"]["unknown"])

    def test_unreadable_exe_stays_unknown_not_guessed(self):
        (self.game / "SkyrimSE.exe").write_bytes(b"junk")
        rows, report = self.run_case(["Target.esp"])
        self.assertEqual("UNKNOWN", rows["Compatibility patch needed for the new runtime."]["state"])
        self.assertGreaterEqual(report["counts"]["unknown"], 2)

    def test_active_and_not_active(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        rows, _ = self.run_case(["Target.esp", "Other.esp"])
        self.assertIn(PATCH_LINK, rows)
        rows, _ = self.run_case(["Target.esp", "Other.esp", "Target - Other Patch.esp"])
        self.assertNotIn(PATCH_LINK, rows)

    def test_file_and_exe_file_version(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        self.put_exe("skse64_loader.exe", (2, 0, 17, 0))
        rows, _ = self.run_case(["Target.esp"], files=["meshes/x.nif"])
        self.assertIn("Patch for the loader.", rows)
        rows, _ = self.run_case(["Target.esp"], files=[])
        self.assertNotIn("Patch for the loader.", rows)
        self.put_exe("skse64_loader.exe", (2, 2, 6, 0))
        rows, _ = self.run_case(["Target.esp"], files=["meshes/x.nif"])
        self.assertNotIn("Patch for the loader.", rows)

    def test_checksum_plugin_version_many_and_is_master(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        order = ["Target.esp", "Extra.esp", "Other.esp", "Many1.esp", "Many2.esp", "Master.esm"]
        rows, _ = self.run_case(order, files=["Other.esp"], descriptions={"Other.esp": "Version: 1.0"})
        self.assertIn("Patch for a checksum.", rows)
        self.assertIn("Patch only for old Other.", rows)
        self.assertIn("Patch needed when many.", rows)
        self.assertIn("Patch when master.", rows)
        rows, _ = self.run_case(["Target.esp", "Other.esp"], descriptions={"Other.esp": "Version: 3.0"})
        self.assertNotIn("Patch only for old Other.", rows)
        self.assertNotIn("Patch needed when many.", rows)

    def test_unversioned_plugin_is_lower_not_unknown(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        rows, report = self.run_case(["Unknowable.esp", "Unversioned.esp"])
        self.assertIn("Patch to look at.", rows)
        # the tag condition reads an exe that does not exist: a missing file is not UNKNOWN
        self.assertEqual(0, report["counts"]["unknown"])

    def test_not_installed_plugin_is_not_a_master(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        rows, report = self.run_case(["Target.esp", "Extra.esp"])
        self.assertNotIn("Patch when master.", rows)
        self.assertEqual(0, report["counts"]["unknown"])

    def test_inc_and_req_classes(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        _, report = self.run_case(["Plain.esp", "Clash.esp"])
        classes = report["counts"]["by_class"]
        self.assertEqual(2, classes["INCOMPATIBLE"])  # the inc entry and the message
        self.assertEqual(1, classes["MISSING_REQUIREMENT"])
        inc = [r for r in report["rows"] if r["kind"] == "inc"][0]
        self.assertTrue(inc["both_active"])
        self.assertEqual("Clash.esp", inc["incompatible_with"])


class Removals(Base):
    def test_obsolete_message_marks_removal(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Patch X.esp", "Y.esp"])
        reasons = {(r["plugin"], r["reason"]) for r in report["removals"]}
        self.assertIn(("Patch X.esp", "MASTERLIST_OBSOLETE"), reasons)
        self.assertIn(("Patch X.esp", "REQUIREMENT_MISSING"), reasons)
        self.assertTrue(all(r["action"] == "REMOVE_REVIEW" for r in report["removals"]))

    def test_patch_with_inactive_master_is_stale(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Scoped.esp", "Gone Patch.esp"], masters={"Gone Patch.esp": ["Gone.esp"]})
        stale = [r for r in report["removals"] if r["reason"] == "MASTER_INACTIVE"]
        self.assertEqual([("Gone Patch.esp", "Gone.esp")], [(r["plugin"], r["master"]) for r in stale])

    def test_patch_with_active_master_stays(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Scoped.esp", "Gone.esp", "Gone Patch.esp"],
                             masters={"Gone Patch.esp": ["Gone.esp"]})
        self.assertEqual([], [r for r in report["removals"] if r["reason"] == "MASTER_INACTIVE"])

    def test_main_mod_with_missing_master_is_not_a_patch(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Embers XD.esp"], masters={"Embers XD.esp": ["Missing.esp"]})
        self.assertEqual([], report["removals"])

    def test_embers_xd_is_an_alternative_not_a_patch(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp"])
        row = [r for r in report["rows"] if r["plugin"] == "OpulentThievesGuild.esp"][0]
        self.assertEqual(["Opulent Thieves Guild - ELFX Patch.esp"], row["patch_plugins"])
        report = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp", "Embers XD.esp"])
        self.assertEqual([], [r for r in report["rows"] if r["plugin"] == "OpulentThievesGuild.esp"])
        self.assertEqual([], report["removals"])
        report = self.report(["OpulentThievesGuild.esp", "Embers XD.esp"])
        self.assertEqual([], report["removals"])

    def test_alternative_main_mods_never_listed_as_patches(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["imp_helm_legend.esp", "USSEP.esp"])
        row = [r for r in report["rows"] if r["plugin"] == "imp_helm_legend.esp"][0]
        self.assertEqual(["imp_helm_USSEP.esp"], row["patch_plugins"])
        cand = [c for c in report["candidates"] if c["trigger_plugin"] == "imp_helm_legend.esp"][0]
        self.assertEqual("imp_helm_USSEP.esp", cand["file_hint"])
        self.assertEqual(12405, cand["nexus_modid"])

    def test_rows_use_the_visible_provider(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        catalogue = {"entries": [
            {"name": "zz overlay", "kind": "nexus", "modid": 1, "plugins": ["Plain.esp"]},
            {"name": "Real Mod", "kind": "nexus", "modid": 2, "plugins": ["Plain.esp"]}]}
        report = self.report(["Plain.esp"], catalogue=catalogue, providers={"Plain.esp": "Real Mod"})
        self.assertEqual({"Real Mod"}, {r["mod"] for r in report["rows"]})
        report = self.report(["Plain.esp"], catalogue=catalogue)
        self.assertEqual({"Real Mod"}, {r["mod"] for r in report["rows"]})  # no provider: the owning entry, never the overlay

    def test_catalogue_patch_for_target_gone(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        catalogue = {"entries": [
            {"name": "Patch Mod", "kind": "nexus", "modid": 5, "patch_for": ["Target Mod"]},
            {"name": "Kept Patch", "kind": "nexus", "modid": 6, "patch_for": ["Live Mod"]}]}
        report = self.report(["Target.esp"], catalogue=catalogue,
                             enabled=["Patch Mod", "Kept Patch", "Live Mod"])
        gone = [r for r in report["removals"] if r["reason"] == "TARGET_NOT_ENABLED"]
        self.assertEqual(["Patch Mod"], [r["plugin"] for r in gone])


class Candidates(Base):
    CATALOGUE = {"entries": [
        {"name": "Target Mod 1.0", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]},
        {"name": "Other Patch Mod", "kind": "nexus", "modid": 9, "plugins": ["Target - Other3 Patch.esp"]}]}

    def candidates(self, order):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(order, catalogue=self.CATALOGUE)
        return {tuple(c["patch_plugins"]): c for c in report["candidates"]}, report

    def test_masterlist_url_gives_modid(self):
        cands, _ = self.candidates(["Target.esp", "Other.esp"])
        item = cands[("Target - Other Patch.esp",)]
        self.assertEqual(777, item["nexus_modid"])
        self.assertEqual("masterlist", item["modid_source"])
        self.assertEqual("https://www.nexusmods.com/skyrimspecialedition/mods/777", item["nexus_url"])
        self.assertEqual("NEEDS_FILE", item["status"])  # a file is picked by resolve_files
        self.assertEqual("Target - Other Patch.esp", item["file_hint"])
        self.assertEqual(["Other.esp"], item["target_plugins"])
        self.assertEqual(["Target Mod 1.0"], item["patch_for"])  # no owner of Other.esp: the trigger's mod

    def test_mod_page_text_uses_catalogue_modid(self):
        cands, _ = self.candidates(["Target.esp", "Other2.esp"])
        item = cands[("Target - Other2 Patch.esp",)]
        self.assertEqual(4000, item["nexus_modid"])
        self.assertTrue(item["modid_source"].startswith("catalogue:"))
        self.assertEqual("NEEDS_FILE", item["status"])
        self.assertEqual([], item["catalogue_entries"])  # the target's own page id is not coverage

    def test_patch_for_never_a_translation_overlay_or_generated_mod(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        catalogue = {"entries": [
            {"name": "zz - Overlay", "kind": "nexus", "modid": 1, "plugins": ["Target.esp"]},
            {"name": "CHT - Target", "kind": "translation", "plugins": ["Target.esp"]},
            {"name": "Target Mod (CHT) 1.0", "kind": "nexus", "modid": 3, "plugins": ["Target.esp"]},
            {"name": "ModOps - CHT Lstring Repair", "kind": "generated", "plugins": ["Target.esp"]},
            {"name": "Real Target 2.0", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]}]}
        for provider in ("zz - Overlay", "CHT - Target", "ModOps - CHT Lstring Repair"):
            report = self.report(["Target.esp", "Other.esp"], catalogue=catalogue,
                                 providers={"Target.esp": provider})
            cand = [c for c in report["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]
            self.assertEqual(["Real Target 2.0"], cand["patch_for"], provider)
            self.assertEqual({provider}, {r["mod"] for r in report["rows"] if r["plugin"] == "Target.esp"})

    def test_patch_for_empty_without_an_owning_entry(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        catalogue = {"entries": [
            {"name": "CHT - Target", "kind": "translation", "plugins": ["Target.esp"]}]}
        report = self.report(["Target.esp", "Other.esp"], catalogue=catalogue,
                             providers={"Target.esp": "ModOps - CHT Lstring Repair"})
        self.assertTrue(report["candidates"])
        self.assertTrue(all(c["patch_for"] == [] for c in report["candidates"]))

    def test_patch_for_prefers_the_target_plugin_owner(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        catalogue = {"entries": [
            {"name": "Target Mod", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]},
            {"name": "Other Mod", "kind": "nexus", "modid": 5, "plugins": ["Other.esp"]}]}
        report = self.report(["Target.esp", "Other.esp"], catalogue=catalogue)
        cand = [c for c in report["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]
        self.assertEqual(["Other Mod"], cand["patch_for"])

    def test_stem_rule_is_tight(self):
        self.assertTrue(cpp._shares_stem("imp_helm_USSEP.esp", "imp_helm_legend.esp"))
        self.assertFalse(cpp._shares_stem("imphelmx.esp", "imp_helm_legend.esp"))
        self.assertFalse(cpp._shares_stem("Imm.esp", "Immersive.esp"))
        self.assertFalse(cpp._shares_stem("ApothecaryAnniversaryUpdate.esp", "Apothecary.esp"))
        self.assertFalse(cpp._shares_stem("Immersive Foo.esp", "Other Mod.esp"))

    def test_text_only_when_no_id(self):
        cands, _ = self.candidates(["Target.esp", "Other3.esp"])
        item = cands[("Target - Other3 Patch.esp",)]
        self.assertIsNone(item["nexus_modid"])
        self.assertIsNone(item["nexus_url"])
        self.assertEqual("Install the patch from somewhere without a link.", item["masterlist_text"])
        self.assertEqual(["Other Patch Mod"], item["catalogue_entries"])
        self.assertEqual("COVERED_BY_CATALOGUE", item["status"])

    def test_text_only_status_without_catalogue(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Target.esp", "Other3.esp"])
        item = [c for c in report["candidates"] if c["patch_plugins"] == ["Target - Other3 Patch.esp"]][0]
        self.assertEqual("MASTERLIST_TEXT_ONLY", item["status"])

    def test_installed_patch_makes_no_candidate(self):
        cands, _ = self.candidates(["Target.esp", "Other.esp", "Target - Other Patch.esp"])
        self.assertNotIn(("Target - Other Patch.esp",), cands)

    FILES = [{"fileId": 11, "name": "Main file", "category": "MAIN", "version": "1.0", "date": 5},
             {"fileId": 12, "name": "Target - Other Patch", "category": "OPTIONAL", "version": "1.0", "date": 6},
             {"fileId": 13, "name": "Target - Other Patch old", "category": "OLD_VERSION", "version": "0.9", "date": 4}]

    @staticmethod
    def contents(modid, fileid):
        return {12: ["Data/Target - Other Patch.esp"], 11: ["Data/Target.esp"]}.get(fileid)

    def test_resolve_files_picks_the_patch_file(self):
        _, report = self.candidates(["Target.esp", "Other.esp", "Other3.esp", "Other4.esp"])
        self.assertEqual([], cpp.add_urls(report))  # nothing is click-ready before a file is chosen
        calls = []

        def files(modid):
            calls.append(modid)
            return self.FILES
        cpp.resolve_files(report, files=files, contents=self.contents)
        item = [c for c in report["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]
        self.assertEqual((12, "Target - Other Patch", "MATCH", "PENDING_OWNER_CLICK"),
                         (item["file_id"], item["file_name"], item["file_check"], item["status"]))
        self.assertEqual("https://www.nexusmods.com/skyrimspecialedition/mods/777?tab=files&file_id=12",
                         item["nexus_url"])
        self.assertEqual([item["nexus_url"]], cpp.add_urls(report))
        self.assertEqual([777], calls)  # only candidates that name a patch plugin hit the API
        self.assertEqual(1, report["counts"]["candidates_by_status"]["PENDING_OWNER_CLICK"])

    def test_url_only_candidates_list_the_masterlist_url(self):
        _, report = self.candidates(["Target.esp", "Other4.esp"])
        only = cpp.url_only(report)
        self.assertEqual(["https://www.nexusmods.com/skyrimspecialedition/mods/999/"], only[0]["url_text"])
        self.assertEqual(999, only[0]["nexus_modid"])
        cpp.resolve_files(report, files=lambda m: self.FILES, contents=self.contents)
        self.assertEqual("MASTERLIST_URL_ONLY", only and [c for c in report["candidates"]
                                                          if c["nexus_modid"] == 999][0]["status"])
        self.assertEqual([], cpp.add_urls(report))

    def test_choose_patch_file_kinds(self):
        hints = ["Target - Other Patch.esp"]
        row, check = cpp.choose_patch_file(777, hints, self.FILES, self.contents)
        self.assertEqual((12, "MATCH"), (row["fileId"], check))
        # a hub archive whose file name says nothing is found through the archive index
        files = [{"fileId": 21, "name": "Patches hub", "category": "MAIN", "date": 1},
                 {"fileId": 22, "name": "Other stuff", "category": "OPTIONAL", "date": 2}]
        row, check = cpp.choose_patch_file(777, hints, files, lambda m, f: {
            21: ["Data/Target - Other Patch.esp"], 22: ["Data/x.esp"]}[f])
        self.assertEqual((21, "MATCH"), (row["fileId"], check))
        # no archive index: the best name match, flagged NAME_ONLY
        row, check = cpp.choose_patch_file(777, hints, self.FILES, lambda m, f: None)
        self.assertEqual((12, "NAME_ONLY"), (row["fileId"], check))
        # the index is known and holds no hint: no file is guessed
        row, check = cpp.choose_patch_file(777, hints, self.FILES, lambda m, f: ["Data/Else.esp"])
        self.assertEqual((None, "NO_MATCH"), (row, check))
        self.assertEqual((None, "NO_MATCH"), cpp.choose_patch_file(777, hints, [], self.contents))

    def test_api_failure_leaves_the_candidate_unresolved(self):
        import modops
        _, report = self.candidates(["Target.esp", "Other.esp"])

        def files(modid):
            raise modops.ModopsError("offline")
        cpp.resolve_files(report, files=files, contents=self.contents)
        item = [c for c in report["candidates"] if c["patch_plugins"]][0]
        self.assertEqual(("NEEDS_FILE", "API_UNAVAILABLE", None), (item["status"], item["file_check"], item["file_id"]))

    def test_add_path_and_click_page(self):
        _, report = self.candidates(["Target.esp", "Other.esp"])
        cpp.resolve_files(report, files=lambda m: self.FILES, contents=self.contents)
        seen = {}

        def screen(urls, catalogue, **kw):
            seen["urls"], seen["kw"] = urls, kw
            return [{"url": urls[0], "verdict": "ACCEPT", "file_id": 12, "manifest": {
                        "known": True, "plugins": ["Target - Other Patch.esp"]},
                     "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 12,
                               "archive": "Other Patch-777-1.zip"}}]
        results = cpp.screen_candidates(report, self.CATALOGUE, screen=screen)
        self.assertTrue(seen["kw"]["additional_file"])
        self.assertEqual(1, len(seen["urls"]))
        entries = cpp.click_entries(report, results)
        self.assertEqual([("Other Patch", 777, 12)], [(e["name"], e["modid"], e["fileid"]) for e in entries])
        self.assertEqual(["Target Mod 1.0"], entries[0]["patch_for"])
        page = self.base / "click.html"
        self.assertEqual(page, cpp.write_click_page(entries, page))
        markup = page.read_text(encoding="utf-8")
        self.assertIn("mods/777", markup)
        self.assertIn("file_id=12", markup)
        self.assertIn("never initiates a Nexus website download", markup)
        # a second request keeps the pending click and adds the new one
        more = [{"name": "More", "kind": "nexus", "modid": 12, "fileid": 3, "archive": "m.zip"}]
        cpp.write_click_page(more, page)
        markup = page.read_text(encoding="utf-8")
        self.assertIn("mods/777", markup)
        self.assertIn("mods/12", markup)

    def test_publish_goes_through_the_add_path(self):
        _, report = self.candidates(["Target.esp", "Other.esp"])
        row = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55",
               "verdict": "ACCEPT", "file_id": 55, "tier": 1500,
               "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55,
                         "archive": "o.zip"}}
        calls = []

        def apply_fn(ctx, catalogue, results, **kw):
            calls.append(kw)
            return {"applied": ["Other Patch"]}
        page = self.base / "page.html"
        out = cpp.publish_candidates(object(), self.CATALOGUE, report, [row], apply_fn=apply_fn, page=page)
        self.assertEqual(1, len(calls))
        self.assertTrue(calls[0]["include_review"])
        self.assertEqual(1, len(calls[0]["selected_keys"]))
        self.assertEqual(str(page), out["page"])
        self.assertTrue(page.is_file())

    def test_patch_check_and_patch_for_in_catalogue_rows(self):
        _, report = self.candidates(["Target.esp", "Other.esp"])

        def row(plugins, known=True):
            return {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55",
                    "verdict": "ACCEPT", "file_id": 55,
                    "manifest": {"known": known, "plugins": plugins},
                    "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55,
                              "archive": "o.zip"}}
        good = cpp.prepare_rows(report, [row(["Target - Other Patch.esp"])])[0]
        self.assertEqual("MATCH", good["patch_check"])
        self.assertEqual(["Target Mod 1.0"], good["entry"]["patch_for"])
        self.assertNotIn("patch_for", row([])["entry"])  # the screened row itself is untouched
        bad = cpp.prepare_rows(report, [row(["Something Else.esp"])])[0]
        self.assertEqual("MISMATCH", bad["patch_check"])
        self.assertEqual("UNVERIFIED", cpp.prepare_rows(report, [row([], known=False)])[0]["patch_check"])
        self.assertEqual([], cpp.click_entries(report, [row(["Something Else.esp"])]))
        self.assertEqual(1, len(cpp.click_entries(report, [row([], known=False)])))
        seen = []

        def apply_fn(ctx, catalogue, results, **kw):
            seen.append((results, kw))
        out = cpp.publish_candidates(object(), self.CATALOGUE, report, [row(["Something Else.esp"])],
                                     apply_fn=apply_fn, page=self.base / "x.html")
        self.assertEqual([], seen)
        self.assertEqual([], out["selected"])
        self.assertEqual(777, out["mismatches"][0]["modid"])
        self.assertEqual(["Target - Other Patch.esp"], out["mismatches"][0]["wanted"])
        out = cpp.publish_candidates(object(), self.CATALOGUE, report, [row(["Target - Other Patch.esp"])],
                                     apply_fn=apply_fn)
        self.assertEqual(["Target Mod 1.0"], seen[0][0][0]["entry"]["patch_for"])
        self.assertEqual([], out["mismatches"])

    def test_fomod_without_a_pin_is_listed_not_applied(self):
        _, report = self.candidates(["Target.esp", "Other.esp"])
        row = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55",
               "verdict": "REVIEW", "file_id": 55,
               "manifest": {"known": True, "plugins": ["Target - Other Patch.esp"], "fomod": True},
               "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55,
                         "archive": "o.zip"}}
        calls = []

        class Ctx:
            rules = {}
        out = cpp.publish_candidates(Ctx(), self.CATALOGUE, report, [row],
                                     apply_fn=lambda *a, **k: calls.append(k), page=self.base / "p.html")
        self.assertEqual([], calls)
        self.assertEqual([], out["selected"])
        self.assertIsNone(out["page"])
        self.assertEqual([(777, 55)], [(i["modid"], i["fileid"]) for i in out["needs_fomod_pin"]])
        Ctx.rules = {"fomod_choices": {"777:55": {"option": 1}}}
        out = cpp.publish_candidates(Ctx(), self.CATALOGUE, report, [row],
                                     apply_fn=lambda *a, **k: calls.append(k), page=self.base / "p.html")
        self.assertEqual(1, len(calls))
        self.assertEqual([], out["needs_fomod_pin"])

    def test_unscreened_choice_never_reaches_page(self):
        _, report = self.candidates(["Target.esp", "Other.esp"])
        rows = [{"url": "u", "verdict": "NEEDS_CHOICE", "entry": None},
                {"url": "v", "verdict": "REJECT", "entry": {"modid": 1, "fileid": 2, "name": "x"}}]
        self.assertEqual([], cpp.click_entries(report, rows))


class ReportFile(Base):
    def test_write_report_is_atomic_json(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        report = self.report(["Target.esp", "Other.esp"])
        path = cpp.write_report(self.base / "profile", report)
        self.assertEqual("modops-compat-patches.json", path.name)
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["counts"], loaded["counts"])
        self.assertEqual(1, loaded["schema"])
        self.assertEqual([], [p.name for p in path.parent.iterdir() if p.name != path.name])

    def test_second_run_is_identical(self):
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        a = self.report(["Target.esp", "Other.esp"])
        b = self.report(["Target.esp", "Other.esp"])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
