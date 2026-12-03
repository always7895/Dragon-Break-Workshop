import json, struct, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
from test_smoke_translate import bsa_file, group, plugin_bytes, record, strings_file, sub, z
import modops_translate as tr

class ChtFillGoSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        (self.root / "config").mkdir(parents=True)
        self.dictionary = self.root / "config" / "cht-dictionary.json"
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.root_patch = mock.patch.object(modops, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.ctx.profile_dir.mkdir()
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        self.mod("A", "A.esp", "Iron Sword")
        self.mod("B", "B.esp", "Steel Sword")
        self.output = self.mo2 / "mods" / tr.FILL_MOD

    def set_dictionary(self, entries):
        self.dictionary.write_text(json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8")

    def profile(self, mods, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(mods, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")

    def mod(self, name, filename, text):
        folder = self.mo2 / "mods" / name
        folder.mkdir(exist_ok=True)
        (folder / filename).write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))]))]))

    def resource_inputs(self):
        folder = self.mo2 / "mods" / "B"
        (folder / "B.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True))
        rel, ui = "strings/b_english.strings", folder / "Interface" / "Translations" / "UI_english.txt"
        (folder / "B.bsa").write_bytes(bsa_file({rel: strings_file([(1, "Iron Sword")])}))
        ui.parent.mkdir(parents=True, exist_ok=True)
        ui.write_bytes("\ufeff$Name\tSteel Sword\r\n".encode("utf-16-le"))
        return rel, ui

    def read_profile(self):
        return {n: (self.ctx.profile_dir / n).read_bytes() for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}

    def receipt(self):
        return modops.load_json(self.output / ".modops-cht-fill.json")

    def assert_disabled(self, before, plugins):
        after, exp_plugins = self.read_profile(), before["plugins.txt"]
        for name in plugins:
            exp_plugins = exp_plugins.replace(("*" + name + "\n").encode(), (name + "\n").encode())
        self.assertEqual((before["modlist.txt"].replace(("+" + tr.FILL_MOD).encode(), ("-" + tr.FILL_MOD).encode()), exp_plugins, before["loadorder.txt"]),
                         (after["modlist.txt"], after["plugins.txt"], after["loadorder.txt"]))

    def test_real_pipeline_cache_and_exclusion(self):
        from modops_shared import inherited_temp_dir
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline, mock.patch.object(modops, "inherited_temp_dir", wraps=inherited_temp_dir) as staged:
            first = modops.generate_cht_fill(self.ctx)
            staged.assert_called_once_with(self.mo2, ".modops-cht-")
            self.assertEqual((set(first["plugins"]), (2, False, 2, 2), True),
                             ({p.name for p in self.output.iterdir() if p.suffix.lower() in (".esp", ".esm", ".esl")},
                              (len(first["plugins"]), first["cached"], len(self.receipt()["plugins"]), len(self.receipt()["inputs"]["active_plugins"])),
                              all(tr.plugin_header(self.output / p)["esl"] for p in first["plugins"])))
            prof = self.read_profile()
            mod_lines = prof["modlist.txt"].decode().splitlines()
            self.assertEqual((["+" + tr.FILL_MOD, "-ModOps Generated 001_separator"], True, ["*" + p for p in first["plugins"]], first["plugins"]),
                             (mod_lines[:2], modops._separator_managed(self.mo2 / "mods" / mod_lines[1][1:]), prof["plugins.txt"].decode().splitlines()[-2:], prof["loadorder.txt"].decode().splitlines()[-2:]))
            self.assertEqual((True, 1, prof, False, False),
                             (modops.generate_cht_fill(self.ctx)["cached"], pipeline.call_count, self.read_profile(),
                              tr.FILL_MOD in self.receipt()["inputs"]["enabled_low_first"], any(tr.FILL_MOD in p for p in self.receipt()["inputs"]["files"])))
            rep = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
            self.assertEqual(({self.output / p for p in first["plugins"]}, False), ({Path(r["path"]) for r in rep["fill"]["files"]}, (self.output / "reports").exists()))

    def test_hand_dictionary_sync_and_separators(self):
        import modops_model_translate as mt
        for auth in (False, True):
            with self.subTest(auth=auth), mock.patch.object(mt, "sync_hand_dictionary", return_value=None) as sync, mock.patch.object(mt, "go_model_translation", return_value={}) as translate:
                self.ctx._model_translation_authorized = auth
                modops.generate_cht_fill(self.ctx)
                self.assertEqual((0 if auth else 1, 1 if auth else 0), (sync.call_count, translate.call_count))
                if not auth:
                    sync.assert_called_once_with(self.ctx, self.ctx.profile_dir, self.dictionary)
        self.ctx._model_translation_authorized = False
        with mock.patch.object(mt, "sync_hand_dictionary", side_effect=OSError("locked")):
            self.assertEqual(2, len(modops.generate_cht_fill(self.ctx)["plugins"]))

        sep = self.mo2 / "mods" / "ModOps Generated 003_separator"
        sep.mkdir()
        (sep / ".modops-separator").write_text("Skyrim-ModOps separator\n", encoding="utf-8")
        (sep / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8")
        self.profile("+B\n-ModOps Generated 003_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        self.assertEqual(["+" + tr.FILL_MOD, "+B", "-ModOps Generated 003_separator", "+A"], (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines())

        other_sep = self.mo2 / "mods" / "Other_separator"
        for s in (self.mo2 / "mods").glob("ModOps Generated *_separator"):
            modops.shutil.rmtree(s)
        other_sep.mkdir()
        self.profile("+B\n-Other_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        self.assertEqual((["+" + tr.FILL_MOD, "-ModOps Generated 001_separator", "+B", "-Other_separator", "+A"], True),
                         ((self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines(), other_sep.is_dir()))

    def test_synthesis_exclusion_and_ordering(self):
        import modops_synthesis as synthesis
        self.mod("Synthesis Output", "Synthesis.esp", "Iron Sword")
        out = self.mo2 / "mods" / "Synthesis Output"
        modops.write_json(out / synthesis.RECEIPT, {"schema": "modops.synthesis-receipt.v1", "plugins": ["Synthesis.esp"], "files": synthesis._tree(out, exclude=(synthesis.RECEIPT,))})
        cfg = {"enabled": True, "output_mod": "Synthesis Output", "outputs": ["Synthesis.esp"], "patchers": {"Example": {}}}
        modops.write_json(self.ctx.catalogue, {"entries": [], "synthesis": cfg})
        self.profile("+Synthesis Output\n+B\n+A\n", "*A.esp\n*B.esp\n*Synthesis.esp\n")
        gen = modops.generate_cht_fill(self.ctx)
        self.assertEqual((2, False, False, True, True),
                         (len(gen["plugins"]), "Synthesis.esp" in self.receipt()["inputs"]["active_plugins"], "Synthesis Output" in self.receipt()["inputs"]["enabled_low_first"],
                          "+Synthesis Output" in self.read_profile()["modlist.txt"].decode(), "*Synthesis.esp" in self.read_profile()["plugins.txt"].decode()))
        (out / "Synthesis.esp").write_bytes((out / "Synthesis.esp").read_bytes() + b"changed")
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
        res = {"status": "CURRENT", "output_mod": "Synthesis Output", "plugins": ["Synthesis.esp"]}
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value={}), mock.patch.object(modops, "run_synthesis", return_value=res):
            entries, _ = modops.apply_synthesis(self.ctx, [], cfg)
            for fn in ("plugins.txt", "loadorder.txt"):
                p = self.ctx.profile_dir / fn
                rows = p.read_text(encoding="utf-8-sig").splitlines()
                pr = next(r for r in rows if r.lstrip("*") == "Synthesis.esp")
                rows.remove(pr)
                p.write_text("\n".join([pr, *rows]) + "\n", encoding="utf-8")
            sec = modops.generate_cht_fill(self.ctx)
            self.assertEqual((True, gen["plugins"]), (sec["cached"], sec["plugins"]))
            modops.apply_synthesis(self.ctx, entries, cfg)
        for fn in ("plugins.txt", "loadorder.txt"):
            rows = [r.lstrip("*") for r in (self.ctx.profile_dir / fn).read_text(encoding="utf-8-sig").splitlines()]
            self.assertTrue(all(rows.index(pl) < rows.index("Synthesis.esp") for pl in sec["plugins"]))

    def test_invalidation_inputs_prune_and_snapshot(self):
        first = modops.generate_cht_fill(self.ctx)
        for path, content in ((self.mo2 / "mods" / "A" / "Interface" / "Translations" / "A_english.txt", b"$A\tApple\n"),
                              (self.mo2 / "mods" / "A" / "MCM" / "Config" / "A" / "config.json", b'{"modName":"Apple"}'),
                              (self.mo2 / "mods" / "A" / "Strings" / "A_english.STRINGS", b"unused strings"),
                              (self.game / "Data" / "Unused.esp", plugin_bytes([])), (self.mo2 / "mods" / "B" / "A.esp", plugin_bytes([]))):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            self.assertEqual((False, True), (modops.generate_cht_fill(self.ctx)["cached"], modops.generate_cht_fill(self.ctx)["cached"]))
        (self.mo2 / "mods" / "B" / "A.esp").unlink()
        (self.game / "Data" / "Unused.esp").unlink()
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        res = modops.generate_cht_fill(self.ctx)
        self.assertFalse(res["cached"])
        plugin = self.output / res["plugins"][0]
        plugin.write_bytes(b"damaged")
        self.assertEqual((False, True), (modops.generate_cht_fill(self.ctx)["cached"], tr.plugin_header(plugin)["esl"]))
        (self.output / "stale.txt").write_text("stale", encoding="utf-8")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"] or (self.output / "stale.txt").exists())
        fit = self.ctx.profile_dir / "modops-translate" / "cht-fit.json"
        fit.unlink()
        self.assertTrue(not modops.generate_cht_fill(self.ctx)["cached"] and fit.is_file())

        old, before_files = set(first["plugins"]), {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        snap = modops.snapshot(self.ctx, mods=[tr.FILL_MOD])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        sec = modops.generate_cht_fill(self.ctx)
        self.assertEqual((False, 1, False), (sec["cached"], len(sec["plugins"]), any((self.output / p).exists() or p in (self.ctx.profile_dir / "plugins.txt").read_text() for p in old - set(sec["plugins"]))))
        (self.output / sec["plugins"][0]).unlink()
        self.assertTrue(not modops.generate_cht_fill(self.ctx)["cached"] and (self.output / sec["plugins"][0]).is_file())
        modops.restore(snap)
        self.assertEqual(before_files, {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()})
        modops.prune(self.ctx, [self.entry("A"), self.entry("B")], archives=False)
        self.assertTrue(self.output.is_dir())

    def test_failures_non_owned_capacity_and_bad_masters(self):
        self.output.mkdir()
        (self.output / "owner.txt").write_text("user", encoding="utf-8")
        self.profile("+" + tr.FILL_MOD + "\n+B\n+A\n", "*A.esp\n*B.esp\n")
        before = self.read_profile()
        self.assertEqual((None, "user", before), (modops.go_cht_fill(self.ctx), (self.output / "owner.txt").read_text(), self.read_profile()))
        (self.output / "owner.txt").unlink()
        self.output.rmdir()
        with mock.patch("modops_stability.LIGHT_LIMIT", 0):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertEqual((False, before), (self.output.exists(), self.read_profile()))

        path_b = self.mo2 / "mods" / "B" / "B.esp"
        orig_b = path_b.read_bytes()
        path_b.write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x01000800, [sub("FULL", z("Steel Sword"))]))], masters=["A.esp"]))
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        b1 = self.read_profile()
        self.assertEqual((None, False, b1), (modops.go_cht_fill(self.ctx), self.output.exists(), self.read_profile()))
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        (self.ctx.profile_dir / "loadorder.txt").write_text("B.esp\nA.esp\n", encoding="utf-8")
        b2 = self.read_profile()
        self.assertEqual((None, False, b2), (modops.go_cht_fill(self.ctx), self.output.exists(), self.read_profile()))
        path_b.write_bytes(orig_b)
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")

        gen = modops.generate_cht_fill(self.ctx)
        before, rdir = self.read_profile(), self.ctx.profile_dir / "modops-translate"
        out_snap = {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        rep_snap = {p.name: p.read_bytes() for p in rdir.iterdir()}
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(tr, "cht_pipeline", side_effect=ValueError("pipeline broke")):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, gen["plugins"])
        self.assertEqual((out_snap, rep_snap), ({p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}, {p.name: p.read_bytes() for p in rdir.iterdir()}))

        for fn, data in before.items():
            (self.ctx.profile_dir / fn).write_bytes(data)
        wt = modops.write_text
        with mock.patch.object(modops, "write_text", side_effect=lambda p, t: (_ for _ in ()).throw(OSError("fail")) if p == self.ctx.profile_dir / "plugins.txt" else wt(p, t)), mock.patch("builtins.print") as pr:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertTrue(any("deactivation failed" in str(c) for c in pr.call_args_list) and self.read_profile() == before)

        other = self.mo2 / "mods" / "Other" / gen["plugins"][0]
        other.parent.mkdir()
        other.write_bytes(plugin_bytes([]))
        with mock.patch.object(tr, "cht_pipeline", side_effect=ValueError("pipeline broke")), mock.patch("builtins.print") as pr:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, gen["plugins"][1:])
        self.assertTrue(other.read_bytes() == plugin_bytes([]) and any("shared plugin names left unchanged" in str(c) for c in pr.call_args_list))

    def test_implicit_and_ccc_masters(self):
        data = self.game / "Data"
        (data / "Skyrim.esm").write_bytes(plugin_bytes([]))
        (self.mo2 / "mods" / "A" / "A.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x01000800, [sub("FULL", z("Iron Sword"))]))], masters=["Skyrim.esm"]))
        res = modops.generate_cht_fill(self.ctx)
        active = tr.active_plugins(self.ctx.profile_dir)
        self.assertTrue(modops.repair_active_masters(self.ctx) == [] and "A.esp" in active and all(p in active for p in res["plugins"]))

        (data / "_ResourcePack.esl").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))]))]))
        (data / "ccFish.esm").write_bytes(plugin_bytes([], masters=["_ResourcePack.esl"]))
        ccc = self.game / "Skyrim.ccc"
        ccc.write_text("# creations\n_resourcepack.esl\nccFish.esm\nMissing.esl\n", encoding="utf-8")
        (self.mo2 / "mods" / "B" / "B.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x03000800, [sub("FULL", z("Steel Sword"))]))], masters=["Skyrim.esm", "_ResourcePack.esl", "ccFish.esm"]))
        res = modops.generate_cht_fill(self.ctx)
        rep = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
        self.assertTrue("_ResourcePack.esl" in {r["source"] for r in rep["fill"]["files"]} and "_ResourcePack.esl" not in tr.active_plugins(self.ctx.profile_dir) and "game/Skyrim.ccc" in self.receipt()["inputs"]["files"])
        self.assertTrue(modops.repair_active_masters(self.ctx) == [] and all(p in tr.active_plugins(self.ctx.profile_dir) for p in res["plugins"]) and modops.generate_cht_fill(self.ctx)["cached"])
        ccc.write_text("# changed\n_resourcepack.esl\nccFish.esm\n", encoding="utf-8")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        ccc.write_text("ccFish.esm\n_resourcepack.esl\n", encoding="utf-8")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, self.receipt()["plugins"])
        ccc.write_text("_resourcepack.esl\nccFish.esm\n", encoding="utf-8")
        self.profile("+B\n+A\n", "_ResourcePack.esl\n*A.esp\n*B.esp\n")
        before = self.read_profile()
        self.assertEqual((None, before), (modops.go_cht_fill(self.ctx), self.read_profile()))

    def test_resources_bsa_rollback_and_path_safety(self):
        rel, _ = self.resource_inputs()
        before_init, pipe = self.read_profile(), tr.cht_pipeline
        for mode in ("traversal", "dup", "link"):
            def bad_pipe(view, out_dir, dictionary_path, m=mode):
                res = pipe(view, out_dir=out_dir, dictionary_path=dictionary_path)
                if m == "traversal": res["fill"]["resource_files"][0]["relative"] = "../escape"
                elif m == "dup": res["fill"]["resource_files"].append({**res["fill"]["resource_files"][0], "relative": res["fill"]["resource_files"][0]["relative"].swapcase()})
                else:
                    p, tgt = Path(res["fill"]["resource_files"][0]["path"]), Path(out_dir) / "link-target"
                    tgt.write_bytes(p.read_bytes())
                    p.unlink()
                    try: p.symlink_to(tgt)
                    except (OSError, NotImplementedError): self.skipTest("file symlinks unavailable")
                return res
            with mock.patch.object(tr, "cht_pipeline", side_effect=bad_pipe), self.assertRaises(modops.ModopsError):
                modops.generate_cht_fill(self.ctx)
            self.assertEqual((before_init, False), (self.read_profile(), self.output.exists()))

        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as p_spy:
            modops.generate_cht_fill(self.ctx)
            summary = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
            resources = summary["fill"]["resource_files"]
            self.assertEqual(({"translation_txt", "localized_strings"}, {"plugin_text": 1, "translation_txt": 1, "localized_strings": 1}),
                             ({r["surface"] for r in resources}, summary["fill"]["surface_strings"]))
            for row in resources:
                p = self.output / row["relative"]
                self.assertEqual((p, True, modops.sha256(p)), (Path(row["path"]), p.is_file(), self.receipt()["outputs"][row["relative"]]))
            scan = tr.scan_profile(self.ctx)
            self.assertEqual((tr.FILL_MOD, tr.FILL_MOD, "鐵劍".encode(), "鋼劍"),
                             (scan.winners[rel][0], scan.winners["interface/translations/ui_english.txt"][0],
                              tr.parse_strings(scan.winners[rel][1].read_bytes(), "strings")[1], tr.parse_translation_txt(scan.winners["interface/translations/ui_english.txt"][1])["$name"]))
            lines = (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()
            lines.remove("+" + tr.FILL_MOD)
            lines.insert(1, "+" + tr.FILL_MOD)
            (self.ctx.profile_dir / "modlist.txt").write_text("\n".join(lines) + "\n")
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"] and p_spy.call_count == 1 and (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()[0] == "+" + tr.FILL_MOD)
            Path(resources[0]["path"]).unlink()
            self.assertTrue(not modops.generate_cht_fill(self.ctx)["cached"] and Path(resources[0]["path"]).is_file())

        folder, ini = self.mo2 / "mods" / "B", self.ctx.profile_dir / "SkyrimCustom.ini"
        (folder / "Alternate.bsa").write_bytes(bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        ini.write_text("[Archive]\nsResourceArchiveList=B.bsa, Alternate.bsa\n")
        self.assertTrue(not modops.generate_cht_fill(self.ctx)["cached"] and modops.generate_cht_fill(self.ctx)["cached"])
        ini.write_text("[Archive]\nsResourceArchiveList=Alternate.bsa, B.bsa\n")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        rt = self.receipt()["inputs"]["pipeline"]["runtime"]
        self.assertTrue(str(ini) in rt["ini_inputs"] and [Path(r["path"]).name for r in rt["loaded_archives"]] == ["Alternate.bsa", "B.bsa"])
        (folder / "B.bsa").write_bytes(bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        self.assertTrue(not modops.generate_cht_fill(self.ctx)["cached"] and modops.generate_cht_fill(self.ctx)["cached"])

        self.set_dictionary({"Iron Sword": "鐵劍"})
        self.profile("+B\n-Other_separator\n+" + tr.FILL_MOD + "\n+A\n", "*A.esp\n*B.esp\n")
        before, files = self.read_profile(), {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        rdir = self.ctx.profile_dir / "modops-translate"
        rfiles, seps = {p.name: p.read_bytes() for p in rdir.iterdir()}, {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")}
        wt = modops.write_text
        with mock.patch.object(modops, "write_text", side_effect=lambda p, t: (_ for _ in ()).throw(OSError("publication failure")) if p == self.ctx.profile_dir / "plugins.txt" else wt(p, t)), \
             self.assertRaisesRegex(OSError, "publication failure"):
            modops.generate_cht_fill(self.ctx)
        self.assertEqual((before, files, rfiles, seps),
                         (self.read_profile(), {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()},
                          {p.name: p.read_bytes() for p in rdir.iterdir()}, {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")}))

if __name__ == "__main__":
    unittest.main()
