"""go picks texture variants from detected hardware, in memory only."""
import io
import json
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability

GIB = 2**30


class TextureTierGo(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.entries = [
            self.entry("Tex Mod", kind="nexus", modid=7, fileid=300, archive="old.7z",
                       variants={"1K": 100, "2K": {"fileid": 200, "archive": "two.7z"},
                                 "4K": {"fileid": 300, "archive": "four.7z"}}),
            self.entry("Plain Mod"),
        ]
        self.catalog(self.entries)
        self.raw = (self.base / "catalog.json").read_bytes()

    def facts(self, vram_gib, height):
        return {"vram_bytes": None if vram_gib is None else vram_gib * GIB,
                "display_height": height}

    def run_tier(self, hardware):
        rows = modops.read_catalogue(self.ctx)
        out = io.StringIO()
        with mock.patch.object(modops_stability, "planning_hardware", return_value=hardware), \
                redirect_stdout(out):
            modops.go_texture_tier(self.ctx, rows)
        return rows, out.getvalue()

    def test_4k_machine_picks_4k(self):
        rows, out = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 300)
        self.assertIn("texture tier 4K", out)

    def test_12gib_picks_2k(self):
        rows, out = self.run_tier(self.facts(12, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual((tex["fileid"], tex["archive"]), (200, "two.7z"))
        self.assertIn("texture tier 2K", out)

    def test_1080p_picks_2k(self):
        rows, _ = self.run_tier(self.facts(32, 1080))
        self.assertEqual(next(r for r in rows if r["name"] == "Tex Mod")["fileid"], 200)

    def test_unknown_hardware_changes_nothing(self):
        before = modops.read_catalogue(self.ctx)
        rows, out = self.run_tier(self.facts(None, None))
        self.assertEqual(rows, before)
        self.assertIsNone(self.ctx._texture_tier)
        self.assertIn("unknown", out)

    def test_catalogue_file_unchanged(self):
        self.run_tier(self.facts(12, 1080))
        self.assertEqual((self.base / "catalog.json").read_bytes(), self.raw)

    def test_chosen_fileid_reaches_install_decision_and_later_reads(self):
        self.run_tier(self.facts(12, 1080))
        # read_catalogue (used by acquire/click inputs inside go) sees the choice.
        again = modops.read_catalogue(self.ctx)
        tex = next(r for r in again if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 200)
        # An install receipt with the old fileid triggers the existing reinstall check.
        folder = self.mo2 / "mods" / "Tex Mod"
        folder.mkdir(parents=True)
        (folder / ".modops-install.json").write_text(
            json.dumps({"fileid": 300, "install_rule_inputs":
                        modops.install_rule_inputs(self.ctx.rules, tex)}), encoding="utf-8")
        with mock.patch.object(modops, "missing_payload", return_value=False), \
                mock.patch.object(modops, "_install_transform_wrong", return_value=False), \
                mock.patch.object(modops, "_excluded_payload_reappeared", return_value=False), \
                mock.patch.object(modops, "flattened_install", return_value=False):
            self.assertTrue(modops.requires_install(self.ctx, tex))
            tex["fileid"] = 300
            (folder / ".modops-install.json").write_text(
                json.dumps({"fileid": 300, "install_rule_inputs":
                            modops.install_rule_inputs(self.ctx.rules, tex)}), encoding="utf-8")
            self.assertFalse(modops.requires_install(self.ctx, tex))

    def test_stale_variant_map_is_skipped(self):
        stale = self.entry("Stale Mod", kind="nexus", modid=8, fileid=999,
                           variants={"2K": 200, "4K": 300})
        self.catalog(self.entries + [stale])
        rows, out = self.run_tier(self.facts(32, 2160))
        row = next(r for r in rows if r["name"] == "Stale Mod")
        self.assertEqual(row["fileid"], 999)
        self.assertEqual(self.ctx._texture_stale, ["Stale Mod"])
        self.assertIn("1 stale_variant_map", out)

    def test_t2_catalogue_skips_only_faultier(self):
        path = Path("D:/t/dbw-plan/wt-P3-T2/config/modlist-catalog.json")
        if not path.is_file():
            self.skipTest("T2 catalogue not present")
        entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        self.ctx._texture_tier = "4K"
        changes, _ = modops.apply_texture_variants(self.ctx, entries)
        self.assertEqual(self.ctx._texture_stale,
                         ["Faultier's PBR Armors and Clothes - 4K Main"])
        self.assertEqual(len(changes), 55)

    def installed(self, fileid):
        folder = self.mo2 / "mods" / "Tex Mod"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".modops-install.json").write_text(
            json.dumps({"fileid": fileid}), encoding="utf-8")

    def test_installed_lower_keeps_when_higher_archive_missing(self):
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as probe:
            rows, out = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 200)
        self.assertEqual(tex["archive"], "two.7z")
        kwargs = probe.call_args.kwargs
        self.assertEqual((kwargs["wait_seconds"], kwargs["inventory_only"]), (0, True))
        self.assertEqual([(o["name"], o["fileid"]) for o in self.ctx._texture_optional],
                         [("Tex Mod", 300)])
        page = self.base / "click.html"
        modops.nexus_click_page([tex], page, optional=self.ctx._texture_optional)
        text = page.read_text(encoding="utf-8")
        self.assertIn("optional 4K upgrades", text)
        self.assertIn("file_id=300", text)

    def test_installed_lower_upgrades_when_higher_archive_present(self):
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus",
                               return_value={"Tex Mod": self.base / "a.7z"}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        self.assertEqual(next(r for r in rows if r["name"] == "Tex Mod")["fileid"], 300)
        self.assertEqual(self.ctx._texture_optional, [])

    def test_probe_failure_never_fails_go(self):
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", side_effect=modops.ModopsError("x")):
            rows, _ = self.run_tier(self.facts(32, 2160))
        self.assertEqual(next(r for r in rows if r["name"] == "Tex Mod")["fileid"], 200)

    def test_cold_install_requires_the_tier(self):
        with mock.patch.object(modops, "resolve_nexus") as probe:
            rows, _ = self.run_tier(self.facts(32, 2160))
        self.assertEqual(next(r for r in rows if r["name"] == "Tex Mod")["fileid"], 300)
        probe.assert_not_called()
        self.assertEqual(self.ctx._texture_optional, [])

    def marked(self):
        self.entries[0]["reinstall"] = "2026-11-25-4k-unpin"
        self.catalog(self.entries)

    def bare_folder(self, meta_fileid=None):
        folder = self.mo2 / "mods" / "Tex Mod"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "textures.dds").write_bytes(b"x")
        if meta_fileid is not None:
            (folder / "meta.ini").write_text(
                "\n".join(["[General]", "modid=7", "fileid=%d" % meta_fileid, ""]),
                encoding="utf-8")

    def test_no_receipt_meta_ini_fileid_keeps_lower_and_drops_marker(self):
        self.marked()
        self.bare_folder(200)
        with mock.patch.object(modops, "resolve_nexus", return_value={}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 200)
        self.assertNotIn("reinstall", tex)
        self.assertEqual([o["fileid"] for o in self.ctx._texture_optional], [300])

    def test_no_receipt_no_meta_keeps_installed_and_requires_no_reinstall(self):
        self.marked()
        self.bare_folder()
        with mock.patch.object(modops, "resolve_nexus", return_value={}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertNotIn("reinstall", tex)
        self.assertEqual([o["fileid"] for o in self.ctx._texture_optional], [300])
        with mock.patch.object(modops, "missing_payload", return_value=False),                 mock.patch.object(modops, "_install_transform_wrong", return_value=False),                 mock.patch.object(modops, "_excluded_payload_reappeared", return_value=False),                 mock.patch.object(modops, "flattened_install", return_value=False):
            self.assertFalse(modops.requires_install(self.ctx, tex))

    def test_no_receipt_upgrades_when_archive_present_and_marker_stays(self):
        self.marked()
        self.bare_folder()
        with mock.patch.object(modops, "resolve_nexus",
                               return_value={"Tex Mod": self.base / "a.7z"}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 300)
        self.assertIn("reinstall", tex)

    def test_receipt_kept_lower_drops_marker(self):
        self.marked()
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", return_value={}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual(tex["fileid"], 200)
        self.assertNotIn("reinstall", tex)

    def test_probe_restores_verified_md5(self):
        self.installed(200)
        self.ctx.verified_nexus_md5 = {"Other": "abc"}

        def clobber(ctx, *a, **k):
            ctx.verified_nexus_md5 = {}
            return {}
        with mock.patch.object(modops, "resolve_nexus", side_effect=clobber):
            self.run_tier(self.facts(32, 2160))
        self.assertEqual(self.ctx.verified_nexus_md5, {"Other": "abc"})

    def test_unexpected_error_gives_tier_none(self):
        out = io.StringIO()
        with mock.patch.object(modops_stability, "planning_hardware",
                               side_effect=RuntimeError("boom")), redirect_stdout(out):
            tier = modops.go_texture_tier(self.ctx, modops.read_catalogue(self.ctx))
        self.assertIsNone(tier)
        self.assertIsNone(self.ctx._texture_tier)
        self.assertIn("unavailable", out.getvalue())

    def test_installed_fileid_outside_map_is_kept_and_listed(self):
        self.marked()
        self.installed(999)
        with mock.patch.object(modops, "resolve_nexus", return_value={}):
            rows, _ = self.run_tier(self.facts(32, 2160))
        tex = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertNotIn("reinstall", tex)
        self.assertEqual([o["fileid"] for o in self.ctx._texture_optional], [300])


if __name__ == "__main__":
    unittest.main()
