"""go picks texture variants from detected hardware, in memory only."""
import io, json, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability

GIB = 2**30

class TextureTierGo(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.entries = [self.entry("Tex Mod", kind="nexus", modid=7, fileid=300, archive="old.7z",
                                   variants={"1K": 100, "2K": {"fileid": 200, "archive": "two.7z"}, "4K": {"fileid": 300, "archive": "four.7z"}}), self.entry("Plain Mod")]
        self.catalog(self.entries)
        self.raw = (self.base / "catalog.json").read_bytes()

    facts = lambda self, vram_gib, height: {"vram_bytes": None if vram_gib is None else vram_gib * GIB, "display_height": height}

    def run_tier(self, hardware):
        rows, out = modops.read_catalogue(self.ctx), io.StringIO()
        with mock.patch.object(modops_stability, "planning_hardware", return_value=hardware), redirect_stdout(out):
            modops.go_texture_tier(self.ctx, rows)
        return rows, out.getvalue()

    def installed(self, fileid):
        f = self.mo2 / "mods" / "Tex Mod"
        f.mkdir(parents=True, exist_ok=True)
        (f / ".modops-install.json").write_text(json.dumps({"fileid": fileid}), encoding="utf-8")

    def marked(self):
        self.entries[0]["reinstall"] = "2026-11-25-4k-unpin"
        self.catalog(self.entries)

    def bare_folder(self, meta_fileid=None):
        f = self.mo2 / "mods" / "Tex Mod"
        f.mkdir(parents=True, exist_ok=True)
        (f / "textures.dds").write_bytes(b"x")
        if meta_fileid is not None: (f / "meta.ini").write_text(f"[General]\nmodid=7\nfileid={meta_fileid}\n", encoding="utf-8")

    def test_tier_selection_unknown_error_and_stale(self):
        for vram, h, fid, arch, needle in ((32, 2160, 300, None, "texture tier 4K"), (12, 2160, 200, "two.7z", "texture tier 2K"), (32, 1080, 200, "two.7z", "texture tier 2K")):
            self.setUp()
            rows, out = self.run_tier(self.facts(vram, h))
            tex = next(r for r in rows if r["name"] == "Tex Mod")
            self.assertTrue(tex["fileid"] == fid and needle in out and (arch is None or tex["archive"] == arch))
        self.assertEqual((self.base / "catalog.json").read_bytes(), self.raw)
        before = modops.read_catalogue(self.ctx)
        rows_u, out_u = self.run_tier(self.facts(None, None))
        self.assertTrue((rows_u, self.ctx._texture_tier) == (before, None) and "unknown" in out_u)
        out_err = io.StringIO()
        with mock.patch.object(modops_stability, "planning_hardware", side_effect=RuntimeError("boom")), redirect_stdout(out_err):
            tier = modops.go_texture_tier(self.ctx, modops.read_catalogue(self.ctx))
        self.assertTrue((tier, self.ctx._texture_tier) == (None, None) and "unavailable" in out_err.getvalue())
        self.catalog(self.entries + [self.entry("Stale Mod", kind="nexus", modid=8, fileid=999, variants={"2K": 200, "4K": 300})])
        rows_s, out_s = self.run_tier(self.facts(32, 2160))
        self.assertTrue((next(r for r in rows_s if r["name"] == "Stale Mod")["fileid"], self.ctx._texture_stale) == (999, ["Stale Mod"]) and "1 stale_variant_map" in out_s)
        t2_path = Path("D:/t/dbw-plan/wt-P3-T2/config/modlist-catalog.json")
        if t2_path.is_file():
            self.ctx._texture_tier = "4K"
            changes, _ = modops.apply_texture_variants(self.ctx, json.loads(t2_path.read_text(encoding="utf-8"))["entries"])
            self.assertEqual((["Faultier's PBR Armors and Clothes - 4K Main"], 55), (self.ctx._texture_stale, len(changes)))

    def test_install_decisions_optional_4k_and_reinstall_markers(self):
        self.run_tier(self.facts(12, 1080))
        tex = next(r for r in modops.read_catalogue(self.ctx) if r["name"] == "Tex Mod")
        self.assertEqual(200, tex["fileid"])
        folder = self.mo2 / "mods" / "Tex Mod"
        folder.mkdir(parents=True)
        (folder / ".modops-install.json").write_text(json.dumps({"fileid": 300, "install_rule_inputs": modops.install_rule_inputs(self.ctx.rules, tex)}), encoding="utf-8")
        with mock.patch.object(modops, "missing_payload", return_value=False), mock.patch.object(modops, "_install_transform_wrong", return_value=False), \
             mock.patch.object(modops, "_excluded_payload_reappeared", return_value=False), mock.patch.object(modops, "flattened_install", return_value=False):
            self.assertTrue(modops.requires_install(self.ctx, tex))
            tex["fileid"] = 300
            (folder / ".modops-install.json").write_text(json.dumps({"fileid": 300, "install_rule_inputs": modops.install_rule_inputs(self.ctx.rules, tex)}), encoding="utf-8")
            self.assertFalse(modops.requires_install(self.ctx, tex))
        self.setUp()
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as probe:
            rows, _ = self.run_tier(self.facts(32, 2160))
        t_keep = next(r for r in rows if r["name"] == "Tex Mod")
        self.assertEqual((200, "two.7z", 0, True, [("Tex Mod", 300)]),
                         (t_keep["fileid"], t_keep["archive"], probe.call_args.kwargs["wait_seconds"], probe.call_args.kwargs["inventory_only"], [(o["name"], o["fileid"]) for o in self.ctx._texture_optional]))
        page = self.base / "click.html"
        modops.nexus_click_page([t_keep], page, optional=self.ctx._texture_optional)
        pt = page.read_text(encoding="utf-8")
        self.assertTrue("optional 4K upgrades" in pt and "file_id=300" in pt)
        self.setUp()
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", return_value={"Tex Mod": self.base / "a.7z"}):
            rows_up, _ = self.run_tier(self.facts(32, 2160))
        self.assertEqual((300, []), (next(r for r in rows_up if r["name"] == "Tex Mod")["fileid"], self.ctx._texture_optional))
        self.setUp()
        self.installed(200)
        with mock.patch.object(modops, "resolve_nexus", side_effect=modops.ModopsError("x")):
            self.assertEqual(200, next(r for r in self.run_tier(self.facts(32, 2160))[0] if r["name"] == "Tex Mod")["fileid"])
        self.ctx.verified_nexus_md5 = {"Other": "abc"}
        with mock.patch.object(modops, "resolve_nexus", side_effect=lambda ctx, *a, **k: (setattr(ctx, "verified_nexus_md5", {}), {})[1]):
            self.run_tier(self.facts(32, 2160))
        self.assertEqual({"Other": "abc"}, self.ctx.verified_nexus_md5)
        self.setUp()
        with mock.patch.object(modops, "resolve_nexus") as probe2:
            rows_cold, _ = self.run_tier(self.facts(32, 2160))
        self.assertEqual((300, []), (next(r for r in rows_cold if r["name"] == "Tex Mod")["fileid"], self.ctx._texture_optional))
        probe2.assert_not_called()
        for setup_fn, nexus_ret, exp_fid, has_reinstall, exp_opt in (
            (lambda: self.bare_folder(200), {}, 200, False, [300]), (lambda: self.bare_folder(), {}, None, False, [300]),
            (lambda: self.bare_folder(), {"Tex Mod": self.base / "a.7z"}, 300, True, []), (lambda: self.installed(200), {}, 200, False, [300]),
            (lambda: self.installed(999), {}, None, False, [300]),
        ):
            with self.subTest(exp_fid=exp_fid, has_reinstall=has_reinstall, exp_opt=exp_opt):
                self.setUp()
                self.marked()
                setup_fn()
                with mock.patch.object(modops, "resolve_nexus", return_value=nexus_ret):
                    rows_m, _ = self.run_tier(self.facts(32, 2160))
                tm = next(r for r in rows_m if r["name"] == "Tex Mod")
                if exp_fid is not None: self.assertEqual(exp_fid, tm["fileid"])
                self.assertEqual((has_reinstall, exp_opt), ("reinstall" in tm, [o["fileid"] for o in self.ctx._texture_optional]))
                if setup_fn.__code__.co_consts == (None,) and not nexus_ret:
                    with mock.patch.object(modops, "missing_payload", return_value=False), mock.patch.object(modops, "_install_transform_wrong", return_value=False), \
                         mock.patch.object(modops, "_excluded_payload_reappeared", return_value=False), mock.patch.object(modops, "flattened_install", return_value=False):
                        self.assertFalse(modops.requires_install(self.ctx, tm))

if __name__ == "__main__":
    unittest.main()
