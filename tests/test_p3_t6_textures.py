"""P3 T6: purple allowlist triage, go-visible purple gate, PGPatcher rerun token, lean safety."""
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import test_smoke_textures as _x
import test_t25_lean as _lean
from fixture import FakeMO2, modops
import modops_textures
from modops_textures import (PGPATCHER_RERUN_TOKEN, gate_line,
                             pgpatcher_purple_signature, purple_gate, texture_qa)

ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "texture-qa-allowlist.json"


def report(rows, status="COMPLETE"):
    return {"status": status, "rows": rows}


def purple(mod, mesh="meshes/a.nif"):
    return {"severity": "PURPLE", "mod": mod, "mesh": mesh}


class AllowlistData(unittest.TestCase):
    def test_every_entry_loads_with_a_reason_and_is_unique(self):
        allowed = modops_textures._allowed_texture_references()
        data = json.loads(ALLOWLIST.read_text(encoding="utf-8"))
        self.assertEqual(len(data["entries"]), len(allowed))
        self.assertGreater(len(allowed), 150)
        self.assertTrue(all(len(reason) > 20 for reason in allowed.values()))

    def test_original_seven_rows_are_kept(self):
        allowed = modops_textures._allowed_texture_references()
        self.assertIn(("photo mode 3.0.4 1.7.99+", "meshes/photomode/fullscreen01.nif",
                       "textures/screenshots/screenshot_0.dds"), allowed)
        self.assertEqual(6, sum(1 for key in allowed
                                if key[0] == "emissive gemstones 1.0 - subtle"))

    def test_triaged_mods_are_covered_and_pgpatcher_is_not(self):
        allowed = modops_textures._allowed_texture_references()
        mods = {key[0] for key in allowed}
        for name in ("sleepwalking into a nightmare - new daedric prince quest 1.0.9",
                     "memorable bounties - witcher inspired quests 1.0.4",
                     "lux", "azurite weathers iii"):
            self.assertIn(name, mods)
        self.assertFalse(any("pgpatcher" in mod for mod in mods))


class AllowlistScan(_x.TextureSmoke):
    LUX_MESH = "meshes/dlc02/clutter/dlc2darkelflantern01love.nif"

    def test_allowlisted_diffuse_is_allowed_and_missing_normal_degrades(self):
        raw = (b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0"
               b"textures\\effects\\other_n.dds\0")
        row = self.add("Lux", mesh=self.LUX_MESH, raw=raw)
        result = texture_qa(self.ctx, [row])
        self.assertEqual(1, result["allowed_count"], result)
        self.assertEqual(0, result["purple_count"])
        self.assertEqual("PASS", purple_gate(result)["status"])

    def test_same_texture_in_another_mod_stays_purple_and_fails_gate(self):
        raw = b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0"
        row = self.add("Some Other Mod", mesh=self.LUX_MESH, raw=raw)
        result = texture_qa(self.ctx, [row])
        self.assertEqual(1, result["purple_count"])
        gate = purple_gate(result)
        self.assertEqual("FAIL", gate["status"])
        self.assertEqual(1, gate["purple_outside_allowlist"])


class GateTests(unittest.TestCase):
    def test_pass_fail_and_unverified(self):
        self.assertEqual("PASS", purple_gate(report([]))["status"])
        rows = [purple("PGPatcher Output"), purple("A"), purple("A", "meshes/b.nif"),
                {"severity": "DEGRADED", "mod": "A"}, {"severity": "UNREACHABLE", "mod": "B"}]
        gate = purple_gate(report(rows))
        self.assertEqual(("FAIL", 3, 1), (gate["status"], gate["purple_outside_allowlist"],
                                          gate["pgpatcher_purple"]))
        line = gate_line(gate)
        self.assertIn("GATE purple outside allowlist 3 FAIL", line)
        self.assertIn("PGPatcher Output 1", line)
        partial = purple_gate(report(rows, "PARTIAL_TIME_LIMIT"))
        self.assertEqual("UNVERIFIED", partial["status"])
        self.assertIn("UNVERIFIED", gate_line(partial))
        self.assertEqual("UNVERIFIED", purple_gate(None)["status"])

    def test_missing_archive_evidence_is_unverified_not_pass(self):
        base = report([])
        base["archive_unverified"] = [{"path": "x.ba2", "reason": "BA2_UNVERIFIED"}]
        self.assertEqual("UNVERIFIED", purple_gate(base)["status"])
        rows = [{"severity": "UNVERIFIED", "mod": "A", "reason": "ARCHIVE_OR_PATH_UNVERIFIED"}]
        self.assertEqual("UNVERIFIED", purple_gate(report(rows))["status"])

    def test_degraded_and_unreachable_are_report_only(self):
        rows = [{"severity": "DEGRADED", "mod": "A"}, {"severity": "UNREACHABLE", "mod": "A"}]
        self.assertEqual("PASS", purple_gate(report(rows))["status"])


class RunTextureQa(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def run_with(self, value):
        out = io.StringIO()
        with mock.patch("modops_textures.texture_qa", return_value=value), redirect_stdout(out):
            result = modops.run_texture_qa(self.ctx, [])
        return result, out.getvalue()

    def test_go_prints_gate_and_persists_fields(self):
        value = {"schema": "modops.textures.v2", "status": "COMPLETE", "purple_count": 1,
                 "degraded_count": 0, "unreachable_count": 0, "scanned_meshes": 1,
                 "rows": [purple("PGPatcher Output")]}
        _result, text = self.run_with(value)
        self.assertIn("GATE purple outside allowlist 1 FAIL", text)
        saved = json.loads((self.ctx.profile_dir / "modops-textures.json").read_text(encoding="utf-8"))
        self.assertEqual(("FAIL", 1, 1), (saved["purple_gate"], saved["purple_outside_allowlist"],
                                          saved["purple_pgpatcher"]))

    def test_clean_report_passes_and_error_report_is_unverified(self):
        value = {"schema": "modops.textures.v2", "status": "COMPLETE", "purple_count": 0,
                 "degraded_count": 3, "unreachable_count": 9, "scanned_meshes": 1, "rows": []}
        result, text = self.run_with(value)
        self.assertEqual("PASS", result["purple_gate"])
        self.assertIn("GATE purple outside allowlist 0 PASS", text)
        out = io.StringIO()
        with mock.patch("modops_textures.texture_qa", side_effect=OSError("x")), redirect_stdout(out):
            err = modops.run_texture_qa(self.ctx, [])
        self.assertEqual("UNVERIFIED", err["purple_gate"])


class CatalogueAndOrder(unittest.TestCase):
    def test_cozy_campfire_woodfire_meshes_are_excluded_and_not_allowlisted(self):
        root = Path(__file__).resolve().parents[1]
        entries = json.loads((root / "config" / "modlist-catalog.json")
                             .read_text(encoding="utf-8"))["entries"]
        cozy = next(e for e in entries if e["name"] == "Cozy Campfires 1.0")
        self.assertEqual(8, len(cozy["exclude_files"]))
        self.assertEqual(8, len(modops.normalized_exclusions(cozy)))
        mods = {key[0] for key in modops_textures._allowed_texture_references()}
        self.assertNotIn("cozy campfires 1.0", mods)
        self.assertFalse(any("torch permanent" in m for m in mods))

    def test_kagouti_stray_jiub_facegen_is_excluded(self):
        root = Path(__file__).resolve().parents[1]
        entries = json.loads((root / "config" / "modlist-catalog.json")
                             .read_text(encoding="utf-8"))["entries"]
        kagouti = next(e for e in entries if e["name"].startswith("Kagoutis and Guars- Mihail"))
        self.assertEqual({"meshes/actors/character/facegendata/facegeom/dawnguard.esm/000093a1.nif",
                          "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.dds",
                          "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.tga"},
                         set(modops.normalized_exclusions(kagouti)))

    def test_xocco3_mead_is_dropped_not_allowlisted(self):
        root = Path(__file__).resolve().parents[1]
        entries = json.loads((root / "config" / "modlist-catalog.json")
                             .read_text(encoding="utf-8"))["entries"]
        mead = next(e for e in entries if e["name"].startswith("Xocco3's Mead"))
        self.assertIs(False, mead["enabled"])
        self.assertIs(True, mead["keep_installed"])
        self.assertTrue(mead["disabled_reason"])
        self.assertFalse(any(k[0].startswith("xocco3") for k in modops_textures._allowed_texture_references()))

    def test_vanilla_placement_rows_are_marked_unverified(self):
        allowed = modops_textures._allowed_texture_references()
        key = next(k for k in allowed if k[0].startswith("get on with it"))
        self.assertTrue(allowed[key].startswith("unverified, vanilla placement"))

    def test_pgpatcher_output_ranks_above_ordinary_mods_below_outputs(self):
        from modops_sort import pgpatcher_priority
        names = ["ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "A", "B",
                 "DynDOLOD Output - E115", "Mid", "EasyNPC Output", "Z", "PGPatcher Output"]
        got = pgpatcher_priority(names)
        self.assertEqual(["ModOps - CHT Fill", "ModOps - CHT Lstring Repair",
                          "DynDOLOD Output - E115", "EasyNPC Output", "PGPatcher Output",
                          "A", "B", "Mid", "Z"], got)
        self.assertEqual(["A", "B"], pgpatcher_priority(["A", "B"]))
        self.assertEqual(got, pgpatcher_priority(got))


class LocalExclusion(FakeMO2, unittest.TestCase):
    def test_local_exclude_files_are_hidden_reversibly_and_idempotently(self):
        mod = "Local Torch"
        folder = self.mo2 / "mods" / mod
        broken = folder / "meshes" / "torch.nif"
        kept = folder / "meshes" / "off.nif"
        for path in (broken, kept):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"nif")
        entry = {"name": mod, "kind": "local", "enabled": True,
                 "exclude_files": ["meshes/torch.nif"]}
        with mock.patch.object(modops, "snapshot") as snap:
            hidden = modops.hide_excluded_local_files(self.ctx, [entry])
            self.assertEqual(1, len(hidden))
            snap.assert_called_once()
            self.assertEqual([broken], snap.call_args.kwargs["mod_files"])
            self.assertEqual([], modops.hide_excluded_local_files(self.ctx, [entry]))
        self.assertFalse(broken.exists())
        self.assertEqual(b"nif", (folder / "meshes" / "torch.nif.mohidden").read_bytes())
        self.assertTrue(kept.is_file())

    def test_non_local_and_dry_runs_are_untouched(self):
        folder = self.mo2 / "mods" / "Nexus Mod" / "meshes"
        folder.mkdir(parents=True)
        (folder / "a.nif").write_bytes(b"x")
        entry = {"name": "Nexus Mod", "kind": "nexus", "exclude_files": ["meshes/a.nif"]}
        self.assertEqual([], modops.hide_excluded_local_files(self.ctx, [entry]))
        self.assertTrue((folder / "a.nif").is_file())

    def test_v68_torch_is_excluded_in_the_catalogue(self):
        root = Path(__file__).resolve().parents[1]
        entries = json.loads((root / "config" / "modlist-catalog.json")
                             .read_text(encoding="utf-8"))["entries"]
        v68 = next(e for e in entries if e["name"].startswith("V68 T0 - Torch Permanent"))
        self.assertEqual(["meshes/clutter/common/torchpermanent01.nif"],
                         modops.normalized_exclusions(v68))


class ProfileOrder(FakeMO2, unittest.TestCase):
    def test_write_profile_puts_pgpatcher_output_above_ordinary_mods(self):
        names = ["Alpha", "Beta", "DynDOLOD Output - E115", "PGPatcher Output", "Gamma"]
        entries = []
        for index, name in enumerate(names):
            (self.mo2 / "mods" / name).mkdir(parents=True)
            entries.append(self.entry(name, priority=index))
        entries[2]["kind"] = "generated"
        entries[3]["kind"] = "generated"
        modops.write_profile(self.ctx, entries)
        rows = [line[1:].strip() for line in
                (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig")
                .splitlines() if line[:1] in "+-"]
        self.assertLess(rows.index("DynDOLOD Output - E115"), rows.index("PGPatcher Output"))
        for other in ("Alpha", "Beta", "Gamma"):
            self.assertLess(rows.index("PGPatcher Output"), rows.index(other))

    def test_exact_output_names_only(self):
        from modops_sort import pgpatcher_priority
        got = pgpatcher_priority(["Alpha", "EasyNPC Output Backup", "TexGen Output - E114",
                                  "xLODGen Terrain Output - E113", "DynDOLOD Output Old",
                                  "PGPatcher Output"])
        self.assertEqual(["TexGen Output - E114", "xLODGen Terrain Output - E113",
                          "PGPatcher Output", "Alpha", "EasyNPC Output Backup",
                          "DynDOLOD Output Old"], got)


class LocalHidden(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod = "Local Torch"
        self.folder = self.mo2 / "mods" / self.mod / "meshes"
        self.folder.mkdir(parents=True)
        self.entry_row = {"name": self.mod, "kind": "local", "enabled": True,
                          "exclude_files": ["meshes/torch.nif"]}

    def test_existing_mohidden_is_snapshotted_then_replaced_and_logged(self):
        (self.folder / "torch.nif").write_bytes(b"new")
        (self.folder / "torch.nif.mohidden").write_bytes(b"old")
        out = io.StringIO()
        with mock.patch.object(modops, "snapshot") as snap, redirect_stdout(out):
            hidden = modops.hide_excluded_local_files(self.ctx, [self.entry_row])
        self.assertEqual([str(self.folder / "torch.nif")], hidden)
        saved = snap.call_args.kwargs["mod_files"]
        self.assertEqual({self.folder / "torch.nif", self.folder / "torch.nif.mohidden"},
                         set(saved))
        self.assertFalse((self.folder / "torch.nif").exists())
        self.assertEqual(b"new", (self.folder / "torch.nif.mohidden").read_bytes())
        self.assertIn("snapshotted, then replaced", out.getvalue())

    def test_hidden_files_are_listed_for_the_pgpatcher_fingerprint(self):
        self.assertEqual([], modops.hidden_local_files(self.ctx, [self.entry_row]))
        (self.folder / "torch.nif.mohidden").write_bytes(b"x")
        self.assertEqual(["Local Torch/meshes/torch.nif"],
                         modops.hidden_local_files(self.ctx, [self.entry_row]))


class PgpatcherRerun(unittest.TestCase):
    def write(self, tmp, rows):
        (Path(tmp) / "modops-textures.json").write_text(
            json.dumps({"status": "COMPLETE", "rows": rows}), encoding="utf-8")

    def test_signature_carries_the_rerun_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, [purple("PGPatcher Output", "meshes/B.nif"),
                             purple("PGPatcher Output", "meshes/a.nif"), purple("Other")])
            old = hashlib.sha256("meshes/a.nif\nmeshes/b.nif".encode()).hexdigest()
            new = hashlib.sha256(
                ("meshes/a.nif\nmeshes/b.nif\n" + PGPATCHER_RERUN_TOKEN).encode()).hexdigest()
            sig = pgpatcher_purple_signature(tmp)
            self.assertEqual(new, sig)
            self.assertNotEqual(old, sig)

    def test_no_pgpatcher_purple_means_no_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, [purple("Other")])
            self.assertIsNone(pgpatcher_purple_signature(tmp))


class LeanKeepsTextures(_lean.LeanBase, unittest.TestCase):
    def test_lean_never_removes_mod_textures_or_meshes(self):
        mods = self.mo2 / "mods"
        files = [mods / "Has Mesh" / "meshes" / "a.nif",
                 mods / "Has Mesh" / "textures" / "a.dds",
                 mods / "Unlisted Mod" / "textures" / "b.dds",
                 mods / "Unlisted Mod" / "textures" / "b_n.dds"]
        for path in files:
            _lean.touch(path, age=400 * _lean.DAY)
        self.lean()
        self.assertTrue(all(path.is_file() for path in files))
        data = json.loads((self.ctx.profile_dir / "modops-lean.json").read_text(encoding="utf-8"))
        self.assertFalse(any("mods" in item["path"].replace("\\", "/").split("/")
                             for item in data["removed"]))


if __name__ == "__main__":
    unittest.main()
