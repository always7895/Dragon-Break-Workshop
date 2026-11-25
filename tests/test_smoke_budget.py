import struct
import unittest

from fixture import FakeMO2, modops
from modops_stability import measure_plugin_budget
from test_smoke_sort import real_tes4


class PluginBudgetSmoke(FakeMO2, unittest.TestCase):
    def put_plugin(self, provider, name, data):
        root = self.mo2 / "mods" / provider
        root.mkdir(parents=True, exist_ok=True)
        path = root / name
        path.write_bytes(data)
        return path

    def profile(self, lines):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")

    def assert_budget(self, result, *, full, light, measured, assumed, unreadable, safe, recorded=0):
        self.assertEqual(full, result["full"])
        self.assertEqual(light, result["light"])
        self.assertEqual(measured, result["measured"])
        self.assertEqual(recorded, result["recorded"])
        self.assertEqual(assumed, result["assumed"])
        self.assertEqual(unreadable, result["unreadable"])
        self.assertEqual(recorded, result["recorded_full"] + result["recorded_light"])
        self.assertEqual(full + light, measured + recorded + assumed + unreadable)
        self.assertEqual(safe, result["safe_esl_candidates"])
        self.assertEqual(full - safe, result["projected_full"])
        self.assertEqual(light + safe, result["projected_light"])

    def test_headers_fallback_dedup_and_safe_projections(self):
        flagged = bytearray(real_tes4(records=[(0x800, 0)]))
        struct.pack_into("<I", flagged, 8, 0x200)
        self.put_plugin("Installed", "Flagged.esp", flagged)
        self.put_plugin("Installed", "Native.esl", real_tes4())
        good = self.put_plugin("Installed", "Good.esp", real_tes4(records=[(0x800, 0)]))
        self.put_plugin("Installed", "Bad.esp", real_tes4(records=[(0x1000, 0)]))
        self.put_plugin("Installed", "ScanError.esp", real_tes4() + b"truncated")
        self.put_plugin("Installed", "Broken.esp", b"not a TES4 header")
        self.profile(["+Installed"])
        entries = [
            self.entry("Flagged", plugins=["Flagged.esp"], light=False),
            self.entry("Native", plugins=["Native.esl"], light=None),
            self.entry("Good", plugins=["Good.esp"], light=True),
            self.entry("Bad", plugins=["Bad.esp"], light=True),
            self.entry("ScanError", plugins=["ScanError.esp"], light=True),
            self.entry("Broken", plugins=["Broken.esp"], light=True),
            self.entry("Missing light", plugins=["MissingLight.esp"], light=True),
            self.entry("Missing null", plugins=["MissingNull.esp"], light=None),
            self.entry("Duplicate light", plugins=["Duplicate.esp"], light=True),
            self.entry("Duplicate full", plugins=["duplicate.ESP"], light=False),
            self.entry("Base duplicate", plugins=[modops.BASE_MASTERS[0].upper()], light=True),
            self.entry("Disabled", plugins=["Disabled.esp"], light=True, enabled=False),
        ]
        before = good.read_bytes()
        result = measure_plugin_budget(self.ctx, entries)
        self.assert_budget(result, full=11, light=3, measured=5, assumed=8,
                           unreadable=1, safe=1)
        self.assertEqual(before, good.read_bytes())

    def test_installed_but_profile_disabled_header_is_measured(self):
        flagged = bytearray(real_tes4())
        struct.pack_into("<I", flagged, 8, 0x200)
        self.put_plugin("Dormant", "Dormant.esp", flagged)
        self.profile(["-Dormant"])
        result = measure_plugin_budget(
            self.ctx, [self.entry("Dormant", plugins=["Dormant.esp"], light=False)])
        self.assertEqual(1, result["measured"])
        self.assertEqual(1, result["light"])
        self.assertEqual(1, result["measured_light"])
        self.assertEqual(0, result["assumed_light"])
        self.assertEqual("Dormant",
                         result["installed_headers_observed"][0]["provider"])

    def test_profile_priority_disabled_and_overwrite_winners(self):
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        self.put_plugin("Low", "Priority.esp", real_tes4(records=[(0x800, 0)]))
        self.put_plugin("High", "Priority.esp", light)
        self.put_plugin("Disabled", "Priority.esp", real_tes4())
        self.put_plugin("High", "Overwrite.esp", light)
        overwrite = self.mo2 / "overwrite"
        overwrite.mkdir(parents=True, exist_ok=True)
        (overwrite / "Overwrite.esp").write_bytes(real_tes4(records=[(0x1000, 0)]))
        self.profile(["-Disabled", "+High", "+Low"])
        entries = [self.entry("Candidates", plugins=["priority.ESP", "Overwrite.esp"], light=True)]
        result = measure_plugin_budget(self.ctx, entries)
        self.assert_budget(result, full=6, light=1, measured=2, assumed=5,
                           unreadable=0, safe=0)

    def test_no_context_uses_only_conservative_metadata(self):
        entries = [
            self.entry("Light", plugins=["Light.esp"], light=True),
            self.entry("Unknown", plugins=["Unknown.esl"], light=None),
            self.entry("Dup true", plugins=["Shared.esp"], light=True),
            self.entry("Dup true again", plugins=["shared.ESP"], light=True),
            self.entry("Base", plugins=[modops.BASE_MASTERS[0].lower()], light=True),
        ]
        result = measure_plugin_budget(None, entries)
        self.assert_budget(result, full=6, light=2, measured=0, assumed=8,
                           unreadable=0, safe=0)

    def test_provisional_metadata_and_case_insensitive_duplicates(self):
        entries = [
            {"plugins": ["Unknown.esp"], "light": None},
            {"plugins": ["unknown.ESP"]},
            {"plugins": ["Maybe.esp"], "light": True},
            {"plugins": ["maybe.ESP"], "light": None},
            {"name": "Original", "plugins": ["KnownFull.esp"], "light": False},
            {"name": "Replacement", "plugins": ["knownfull.ESP"], "light": None},
            {"plugins": ["KnownLight.esp"], "light": True},
            {"plugins": [modops.BASE_MASTERS[0].lower()], "light": None},
            {"plugins": ["Disabled.esp"], "enabled": False},
        ]
        result = measure_plugin_budget(None, entries)
        self.assertEqual([modops.BASE_MASTERS[0], "Unknown.esp", "Maybe.esp",
                          "KnownFull.esp"], result["provisional_plugins"])
        self.assert_budget(result, full=len(modops.BASE_MASTERS) + 3, light=1,
                           measured=0, assumed=len(modops.BASE_MASTERS) + 4,
                           unreadable=0, safe=0)

    def test_installed_headers_override_unknown_without_becoming_provisional(self):
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        self.put_plugin("Installed", "Light.esp", light)
        self.put_plugin("Installed", "Full.esp", real_tes4())
        self.put_plugin("Installed", "Broken.esp", b"not a TES4 header")
        self.profile(["+Installed"])
        entries = [
            {"plugins": ["light.ESP", "full.ESP", "broken.ESP"], "light": None},
            {"plugins": ["Missing.esp"]},
        ]
        result = measure_plugin_budget(self.ctx, entries)
        self.assertEqual(["Missing.esp"], result["provisional_plugins"])
        self.assertEqual(len(modops.BASE_MASTERS) + 3, result["full"])
        self.assertEqual(1, result["light"])
        self.assertEqual(2, result["measured"])
        self.assertEqual(len(modops.BASE_MASTERS) + 1, result["assumed"])
        self.assertEqual(1, result["unreadable"])

    def test_installed_implicit_creations_use_winning_headers_once(self):
        data = self.game / "Data"
        flagged = bytearray(real_tes4())
        struct.pack_into("<I", flagged, 8, 0x200)
        (data / "CreationFull.esm").write_bytes(real_tes4())
        (data / "CreationLight.esl").write_bytes(real_tes4())
        (data / "CreationFlagged.esm").write_bytes(flagged)
        (data / "CreationBroken.esl").write_bytes(b"broken")
        (data / "CreationWinner.esm").write_bytes(real_tes4())
        (data / modops.BASE_MASTERS[0]).write_bytes(real_tes4())
        (self.game / "Skyrim.ccc").write_text(
            "\n".join(["CreationFull.esm", "creationfull.ESM", "CreationLight.esl",
                       "CreationFlagged.esm", "CreationBroken.esl", "CreationWinner.esm",
                       "Missing.esl", modops.BASE_MASTERS[0].upper()]) + "\n",
            encoding="utf-8")
        self.put_plugin("Winner", "CreationWinner.esm", flagged)
        self.profile(["+Winner"])
        entries = [self.entry("Duplicate", plugins=["creationfull.ESM", "creationlight.ESL"],
                              light=True)]
        result = measure_plugin_budget(self.ctx, entries)
        self.assert_budget(result, full=len(modops.BASE_MASTERS) + 2, light=3,
                           measured=5, assumed=len(modops.BASE_MASTERS) - 1,
                           unreadable=1, safe=0)
        self.assertEqual("CreationBroken.esl", result["unreadable_headers"][0]["plugin"])
        self.assertEqual([], result["provisional_plugins"])

    def test_pending_replacement_does_not_use_old_winning_header(self):
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        for name in ("Unknown.esp", "Full.esp", "Installed.esp"):
            self.put_plugin("Original", name, light)
        self.put_plugin("Installed replacement", "Installed.esp", light)
        self.profile(["+Installed replacement", "+Original"])
        entries = [
            self.entry("Original", plugins=["Unknown.esp", "Full.esp", "Installed.esp"],
                       light=True),
            self.entry("Unknown replacement", plugins=["unknown.ESP"], light=None,
                       patch_for=["oRiginal"]),
            self.entry("Full replacement", plugins=["full.ESP"], light=False,
                       patch_for=["ORIGINAL"]),
            self.entry("Installed replacement", plugins=["installed.ESP"], light=None,
                       patch_for=["original"]),
        ]
        result = measure_plugin_budget(self.ctx, entries)
        self.assertEqual(["Unknown.esp"], result["provisional_plugins"])
        self.assert_budget(result, full=len(modops.BASE_MASTERS) + 2, light=1,
                           measured=1, assumed=len(modops.BASE_MASTERS) + 2,
                           unreadable=0, safe=0)

    def test_invalid_patch_reference_still_allows_partial_budget(self):
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        self.put_plugin("Original", "Shared.esp", light)
        self.profile(["+Original"])
        entries = [
            self.entry("Original", plugins=["Shared.esp"], light=True),
            self.entry("Replacement", plugins=["Shared.esp"], light=None,
                       patch_for=["Original", 42]),
        ]
        result = measure_plugin_budget(self.ctx, entries)
        self.assertIn("Shared.esp", result["provisional_plugins"])
        self.assertEqual(len(modops.BASE_MASTERS) + 1, result["full"])

    def test_grow_uses_installed_light_baseline_for_budget(self):
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        (self.game / "Data" / "Creation.esl").write_bytes(real_tes4())
        (self.game / "Skyrim.ccc").write_text("Creation.esl\n", encoding="utf-8")
        names = [f"Baseline{i:03d}.esp" for i in range(184)]
        for name in names:
            self.put_plugin("Baseline", name, light)
        self.profile(["+Baseline"])
        baseline = self.entry("Baseline", plugins=names)
        self.catalog([baseline])
        candidate = {"name": "New", "kind": "nexus", "modid": 123, "fileid": 456,
                     "version": "1", "file_name": "Main", "file_version": "1",
                     "plugins": [f"New{i:02d}.esp" for i in range(12)],
                     "light": None, "category": "2 UI, HUD, QoL", "requires": [],
                     "cht": None, "runtime_evidence": "unverified", "why": "test"}
        result, additions, _, budget = modops.grow_plan(
            {"entries": [baseline]}, {"entries": [candidate]}, ctx=self.ctx)
        self.assertEqual((17, 185, 185, 17),
                         (budget["full"], budget["light"], budget["measured"], budget["assumed"]))
        self.assertEqual("New", additions[0]["name"])
        self.assertEqual(2, len(result["entries"]))


if __name__ == "__main__":
    unittest.main()
