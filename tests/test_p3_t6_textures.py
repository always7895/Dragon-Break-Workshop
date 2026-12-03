"""P3 T6: purple allowlist triage, go-visible purple gate, PGPatcher rerun token, lean safety."""
import hashlib, io, json, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
import test_smoke_textures as _x
import test_t25_lean as _lean
from fixture import FakeMO2, modops
import modops_textures
from modops_textures import PGPATCHER_RERUN_TOKEN, gate_line, pgpatcher_purple_signature, purple_gate, texture_qa

ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "texture-qa-allowlist.json"
report = lambda rows, status="COMPLETE": {"status": status, "rows": rows}
purple = lambda mod, mesh="meshes/a.nif": {"severity": "PURPLE", "mod": mod, "mesh": mesh}

class AllowlistData(unittest.TestCase):
    def test_allowlist_entries_rows_and_triaged_mods(self):
        allowed, data = modops_textures._allowed_texture_references(), json.loads(ALLOWLIST.read_text(encoding="utf-8"))
        self.assertEqual((len(data["entries"]), 6), (len(allowed), sum(1 for k in allowed if k[0] == "emissive gemstones 1.0 - subtle")))
        self.assertTrue(len(allowed) > 150 and all(len(r) > 20 for r in allowed.values()) and ("photo mode 3.0.4 1.7.99+", "meshes/photomode/fullscreen01.nif", "textures/screenshots/screenshot_0.dds") in allowed)
        mods = {k[0] for k in allowed}
        self.assertTrue(all(m in mods for m in ("sleepwalking into a nightmare - new daedric prince quest 1.0.9", "memorable bounties - witcher inspired quests 1.0.4", "lux", "azurite weathers iii")) and not any("pgpatcher" in m for m in mods))
class AllowlistScan(_x.TextureSmoke):
    LUX_MESH = "meshes/dlc02/clutter/dlc2darkelflantern01love.nif"
    def test_allowlist_mod_scoped_scan(self):
        res = texture_qa(self.ctx, [self.add("Lux", mesh=self.LUX_MESH, raw=b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0textures\\effects\\other_n.dds\0")])
        res2 = texture_qa(self.ctx, [self.add("Some Other Mod", mesh=self.LUX_MESH, raw=b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0")])
        gate = purple_gate(res2)
        self.assertEqual((1, 0, "PASS", 1, "FAIL", 1), (res["allowed_count"], res["purple_count"], purple_gate(res)["status"], res2["purple_count"], gate["status"], gate["purple_outside_allowlist"]), (res, res2))
class GateTests(unittest.TestCase):
    def test_gate_statuses_and_evidence(self):
        rows = [purple("PGPatcher Output"), purple("A"), purple("A", "meshes/b.nif"), {"severity": "DEGRADED", "mod": "A"}, {"severity": "UNREACHABLE", "mod": "B"}]
        gate, partial = purple_gate(report(rows)), purple_gate(report(rows, "PARTIAL_TIME_LIMIT"))
        line, base = gate_line(gate), {**report([]), "archive_unverified": [{"path": "x.ba2", "reason": "BA2_UNVERIFIED"}]}
        self.assertEqual(("PASS", "FAIL", 3, 1, "UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "PASS"),
                         (purple_gate(report([]))["status"], gate["status"], gate["purple_outside_allowlist"], gate["pgpatcher_purple"], partial["status"], purple_gate(None)["status"], purple_gate(base)["status"],
                          purple_gate(report([{"severity": "UNVERIFIED", "mod": "A", "reason": "ARCHIVE_OR_PATH_UNVERIFIED"}]))["status"], purple_gate(report([{"severity": "DEGRADED", "mod": "A"}, {"severity": "UNVERABLE" if False else "UNREACHABLE", "mod": "A"}]))["status"]))
        self.assertTrue("GATE purple outside allowlist 3 FAIL" in line and "PGPatcher Output 1" in line and "UNVERIFIED" in gate_line(partial))
class RunTextureQa(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def run_with(self, value):
        out = io.StringIO()
        with mock.patch("modops_textures.texture_qa", return_value=value), redirect_stdout(out): return modops.run_texture_qa(self.ctx, []), out.getvalue()
    def test_go_prints_gate_persists_and_handles_errors(self):
        _, text = self.run_with({"schema": "modops.textures.v2", "status": "COMPLETE", "purple_count": 1, "degraded_count": 0, "unreachable_count": 0, "scanned_meshes": 1, "rows": [purple("PGPatcher Output")]})
        saved = json.loads((self.ctx.profile_dir / "modops-textures.json").read_text(encoding="utf-8"))
        res, text2 = self.run_with({"schema": "modops.textures.v2", "status": "COMPLETE", "purple_count": 0, "degraded_count": 3, "unreachable_count": 9, "scanned_meshes": 1, "rows": []})
        self.assertTrue("GATE purple outside allowlist 1 FAIL" in text and "GATE purple outside allowlist 0 PASS" in text2)
        self.assertEqual(("FAIL", 1, 1, "PASS"), (saved["purple_gate"], saved["purple_outside_allowlist"], saved["purple_pgpatcher"], res["purple_gate"]))
        with mock.patch("modops_textures.texture_qa", side_effect=OSError("x")), redirect_stdout(io.StringIO()):
            self.assertEqual("UNVERIFIED", modops.run_texture_qa(self.ctx, [])["purple_gate"])
class CatalogueAndOrder(unittest.TestCase):
    def test_catalogue_exclusions_and_pgpatcher_priority(self):
        from modops_sort import pgpatcher_priority
        entries, allowed = json.loads((Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["entries"], modops_textures._allowed_texture_references()
        mods = {k[0] for k in allowed}
        cozy, kagouti, mead, v68, key = next(e for e in entries if e["name"] == "Cozy Campfires 1.0"), next(e for e in entries if e["name"].startswith("Kagoutis and Guars- Mihail")), next(e for e in entries if e["name"].startswith("Xocco3's Mead")), next(e for e in entries if e["name"].startswith("V68 T0 - Torch Permanent")), next(k for k in allowed if k[0].startswith("get on with it"))
        got = pgpatcher_priority(["ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "A", "B", "DynDOLOD Output - E115", "Mid", "EasyNPC Output", "Z", "PGPatcher Output"])
        self.assertEqual((8, 8, {"meshes/actors/character/facegendata/facegeom/dawnguard.esm/000093a1.nif", "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.dds", "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.tga"},
                          ["meshes/clutter/common/torchpermanent01.nif"], ["ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "DynDOLOD Output - E115", "EasyNPC Output", "PGPatcher Output", "A", "B", "Mid", "Z"], ["A", "B"], got,
                          ["TexGen Output - E114", "xLODGen Terrain Output - E113", "PGPatcher Output", "Alpha", "EasyNPC Output Backup", "DynDOLOD Output Old"]),
                         (len(cozy["exclude_files"]), len(modops.normalized_exclusions(cozy)), set(modops.normalized_exclusions(kagouti)), modops.normalized_exclusions(v68), got, pgpatcher_priority(["A", "B"]), pgpatcher_priority(got),
                          pgpatcher_priority(["Alpha", "EasyNPC Output Backup", "TexGen Output - E114", "xLODGen Terrain Output - E113", "DynDOLOD Output Old", "PGPatcher Output"])))
        self.assertTrue("cozy campfires 1.0" not in mods and not any("torch permanent" in m for m in mods) and mead["enabled"] is False and mead["keep_installed"] is True and mead["disabled_reason"] and not any(k[0].startswith("xocco3") for k in allowed) and allowed[key].startswith("unverified, vanilla placement"))

class LocalExclusionAndProfile(FakeMO2, unittest.TestCase):
    def test_local_exclude_files_and_non_local(self):
        mod, nexus = self.mo2 / "mods" / "Local Torch", self.mo2 / "mods" / "Nexus Mod" / "meshes"
        broken, kept = mod / "meshes" / "torch.nif", mod / "meshes" / "off.nif"
        for p in (broken, kept, nexus / "a.nif"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"nif")
        entry = {"name": "Local Torch", "kind": "local", "enabled": True, "exclude_files": ["meshes/torch.nif"]}
        with mock.patch.object(modops, "snapshot") as snap:
            self.assertEqual((1, []), (len(modops.hide_excluded_local_files(self.ctx, [entry])), modops.hide_excluded_local_files(self.ctx, [entry])))
            snap.assert_called_once()
            self.assertEqual([broken], snap.call_args.kwargs["mod_files"])
        self.assertTrue(not broken.exists() and (mod / "meshes" / "torch.nif.mohidden").read_bytes() == b"nif" and kept.is_file())
        self.assertEqual(([], True), (modops.hide_excluded_local_files(self.ctx, [{"name": "Nexus Mod", "kind": "nexus", "exclude_files": ["meshes/a.nif"]}]), (nexus / "a.nif").is_file()))

    def test_write_profile_puts_pgpatcher_output_above_ordinary_mods(self):
        names, entries = ["Alpha", "Beta", "DynDOLOD Output - E115", "PGPatcher Output", "Gamma"], []
        for i, n in enumerate(names):
            (self.mo2 / "mods" / n).mkdir(parents=True)
            entries.append(self.entry(n, priority=i, kind="generated" if "Output" in n else "local"))
        modops.write_profile(self.ctx, entries)
        rows = [l[1:].strip() for l in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if l[:1] in "+-"]
        self.assertLess(rows.index("DynDOLOD Output - E115"), rows.index("PGPatcher Output"))
        for other in ("Alpha", "Beta", "Gamma"): self.assertLess(rows.index("PGPatcher Output"), rows.index(other))

class LocalHidden(FakeMO2, unittest.TestCase):
    def test_existing_mohidden_and_fingerprint_listing(self):
        folder = self.mo2 / "mods" / "Local Torch" / "meshes"
        folder.mkdir(parents=True)
        row = {"name": "Local Torch", "kind": "local", "enabled": True, "exclude_files": ["meshes/torch.nif"]}
        self.assertEqual([], modops.hidden_local_files(self.ctx, [row]))
        (folder / "torch.nif").write_bytes(b"new")
        (folder / "torch.nif.mohidden").write_bytes(b"old")
        out = io.StringIO()
        with mock.patch.object(modops, "snapshot") as snap, redirect_stdout(out): hidden = modops.hide_excluded_local_files(self.ctx, [row])
        self.assertEqual(([str(folder / "torch.nif")], {folder / "torch.nif", folder / "torch.nif.mohidden"}, b"new", ["Local Torch/meshes/torch.nif"]),
                         (hidden, set(snap.call_args.kwargs["mod_files"]), (folder / "torch.nif.mohidden").read_bytes(), modops.hidden_local_files(self.ctx, [row])))
        self.assertTrue(not (folder / "torch.nif").exists() and "snapshotted, then replaced" in out.getvalue())

class PgpatcherRerunAndLean(_lean.LeanBase, unittest.TestCase):
    def test_signature_and_lean_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "modops-textures.json"
            p.write_text(json.dumps({"status": "COMPLETE", "rows": [purple("PGPatcher Output", "meshes/B.nif"), purple("PGPatcher Output", "meshes/a.nif"), purple("Other")]}))
            old, new = hashlib.sha256(b"meshes/a.nif\nmeshes/b.nif").hexdigest(), hashlib.sha256(("meshes/a.nif\nmeshes/b.nif\n" + PGPATCHER_RERUN_TOKEN).encode()).hexdigest()
            sig = pgpatcher_purple_signature(tmp)
            self.assertTrue(sig == new and sig != old)
            p.write_text(json.dumps({"status": "COMPLETE", "rows": [purple("Other")]}))
            self.assertIsNone(pgpatcher_purple_signature(tmp))
        mods = self.mo2 / "mods"
        files = [mods / "Has Mesh" / "meshes" / "a.nif", mods / "Has Mesh" / "textures" / "a.dds", mods / "Unlisted Mod" / "textures" / "b.dds", mods / "Unlisted Mod" / "textures" / "b_n.dds"]
        for f in files: _lean.touch(f, age=400 * _lean.DAY)
        self.lean()
        data = json.loads((self.ctx.profile_dir / "modops-lean.json").read_text(encoding="utf-8"))
        self.assertTrue(all(f.is_file() for f in files) and not any("mods" in i["path"].replace("\\", "/").split("/") for i in data["removed"]))

if __name__ == "__main__":
    unittest.main()
