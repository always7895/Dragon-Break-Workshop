import json, struct, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pm, pn, po, put, rbytes, rtxt, md, wjson, ae, af, at
from _helpers import bsa_file, group, plugin_bytes, record, strings_file, sub, z
import modops_translate as tr

class ChtFillGoSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        md(self.root / "config")
        self.dictionary = self.root / 'config/cht-dictionary.json'
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.root_patch = pn(modops, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.ctx.profile_dir.mkdir()
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        self.mod("A", "A.esp", "Iron Sword")
        self.mod("B", "B.esp", "Steel Sword")
        self.output = self.mp(tr.FILL_MOD)
    def set_dictionary(self, entries): wjson(self.dictionary, {"entries": entries}, ensure_ascii=False)
    def profile(self, mods, plugins):
        put(self.pf("modlist.txt"), mods)
        put(self.pf("plugins.txt"), plugins)
        put(self.pf("loadorder.txt"), plugins.replace("*", ""))
    def mod(self, name, filename, text):
        folder = self.mp(name)
        md(folder)
        put(folder / filename, plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))]))]))
    def resource_inputs(self):
        folder = self.mp('B')
        put(folder / "B.esp", plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))]))], localized=True))
        rel = "strings/b_english.strings"
        ui = folder / 'Interface/Translations/UI_english.txt'
        put(folder / "B.bsa", bsa_file({rel: strings_file([(1, "Iron Sword")])}))
        put(ui, "\ufeff$Name\tSteel Sword\r\n".encode("utf-16-le"))
        return rel, ui
    def read_profile(self): return {n: rbytes(self.pf(n)) for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}
    def receipt(self): return modops.load_json(self.output / ".modops-cht-fill.json")
    def assert_disabled(self, before, plugins):
        after = self.read_profile()
        exp_plugins = before["plugins.txt"]
        for name in plugins: exp_plugins = exp_plugins.replace(("*" + name + "\n").encode(), (name + "\n").encode())
        ae((before["modlist.txt"].replace(("+" + tr.FILL_MOD).encode(), ("-" + tr.FILL_MOD).encode()), exp_plugins, before["loadorder.txt"]),
                         (after["modlist.txt"], after["plugins.txt"], after["loadorder.txt"]))
    def test_real_pipeline_cache_and_exclusion(self):
        from modops_shared import inherited_temp_dir
        with po(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline, po(modops, "inherited_temp_dir", wraps=inherited_temp_dir) as staged:
            first = modops.generate_cht_fill(self.ctx)
            staged.assert_called_once_with(self.mo2, ".modops-cht-")
            ae((set(first["plugins"]), (2, False, 2, 2), True),
                             ({p.name for p in self.output.iterdir() if p.suffix.lower() in (".esp", ".esm", ".esl")},
                              (len(first["plugins"]), first["cached"], len(self.receipt()["plugins"]), len(self.receipt()["inputs"]["active_plugins"])),
                              all(tr.plugin_header(self.output / p)["esl"] for p in first["plugins"])))
            prof = self.read_profile()
            mod_lines = prof["modlist.txt"].decode().splitlines()
            ae((["+" + tr.FILL_MOD, "-自動產生（請勿刪除）_separator"], True, ["*" + p for p in first["plugins"]], first["plugins"]),
                             (mod_lines[:2], modops._separator_managed(self.mp(mod_lines[1][1:])), prof["plugins.txt"].decode().splitlines()[-2:],
                                 prof["loadorder.txt"].decode().splitlines()[-2:]))
            put(self.output / "meta.ini", "[General]\ncomments=x\n")  # MO2 and our notes write it: no reason to build again
            ae((True, 1, prof, False, False),
                             (modops.generate_cht_fill(self.ctx)["cached"], pipeline.call_count, self.read_profile(),
                              tr.FILL_MOD in self.receipt()["inputs"]["enabled_low_first"], any(tr.FILL_MOD in p for p in self.receipt()["inputs"]["files"])))
            rep = modops.load_json(self.pf('modops-translate/cht-fill-summary.json'))
            ae(({self.output / p for p in first["plugins"]}, False), ({Path(r["path"]) for r in rep["fill"]["files"]}, (self.output / "reports").exists()))
    def test_hand_dictionary_sync_and_separators(self):
        import modops_model_translate as mt
        with po(mt, "sync_hand_dictionary", None) as sync:
            modops.generate_cht_fill(self.ctx)
        sync.assert_called_once_with(self.ctx, self.ctx.profile_dir, self.dictionary)
        with po(mt, "sync_hand_dictionary", se=OSError("locked")):
            ae(2, len(modops.generate_cht_fill(self.ctx)["plugins"]))
        sep = self.mp('自動產生（請勿刪除）（續 2）_separator')
        sep.mkdir()
        put(sep / ".modops-separator", "Skyrim-ModOps separator\n")
        put(sep / "meta.ini", "[General]\ncategory=0\n")
        self.profile("+B\n-自動產生（請勿刪除）（續 2）_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        ae(["+" + tr.FILL_MOD, "+B", "-自動產生（請勿刪除）（續 2）_separator", "+A"], rtxt(self.pf("modlist.txt")).splitlines())
        other_sep = self.mp('Other_separator')
        for s in (self.mo2 / "mods").glob("自動產生*_separator"): modops.shutil.rmtree(s)
        other_sep.mkdir()
        self.profile("+B\n-Other_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        ae((["+" + tr.FILL_MOD, "-自動產生（請勿刪除）_separator", "+B", "-Other_separator", "+A"], True),
                         (rtxt(self.pf("modlist.txt")).splitlines(), other_sep.is_dir()))
    def test_invalidation_inputs_prune_and_snapshot(self):
        first = modops.generate_cht_fill(self.ctx)
        for path, content in ((self.mp('A/Interface/Translations/A_english.txt'), b"$A\tApple\n"),
                              (self.mp('A/MCM/Config/A/config.json'), b'{"modName":"Apple"}'),
                              (self.mp('A/Strings/A_english.STRINGS'), b"unused strings"),
                              (self.game / 'Data/Unused.esp', plugin_bytes([])), (self.mp('B/A.esp'), plugin_bytes([]))):
            put(path, content)
            ae((False, True), (modops.generate_cht_fill(self.ctx)["cached"], modops.generate_cht_fill(self.ctx)["cached"]))
        (self.mp('B/A.esp')).unlink()
        (self.game / 'Data/Unused.esp').unlink()
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        res = modops.generate_cht_fill(self.ctx)
        af(res["cached"])
        plugin = self.output / res["plugins"][0]
        put(plugin, b"damaged")
        ae((False, True), (modops.generate_cht_fill(self.ctx)["cached"], tr.plugin_header(plugin)["esl"]))
        put(self.output / "stale.txt", "stale")
        af(modops.generate_cht_fill(self.ctx)["cached"] or (self.output / "stale.txt").exists())
        fit = self.pf('modops-translate/cht-fit.json')
        fit.unlink()
        at(not modops.generate_cht_fill(self.ctx)["cached"] and fit.is_file())
        old = set(first["plugins"])
        before_files = {p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()}
        snap = modops.snapshot(self.ctx, mods=[tr.FILL_MOD])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        sec = modops.generate_cht_fill(self.ctx)
        ae((False, 1, False), (sec["cached"], len(sec["plugins"]),
            any((self.output / p).exists() or p in rtxt(self.pf("plugins.txt")) for p in old - set(sec["plugins"]))))
        (self.output / sec["plugins"][0]).unlink()
        at(not modops.generate_cht_fill(self.ctx)["cached"] and (self.output / sec["plugins"][0]).is_file())
        modops.restore(snap)
        ae(before_files, {p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()})
        modops.prune(self.ctx, [self.entry("A"), self.entry("B")], archives=False)
        at(self.output.is_dir())
    def test_failures_non_owned_capacity_and_bad_masters(self):
        self.output.mkdir()
        put(self.output / "owner.txt", "user")
        self.profile("+" + tr.FILL_MOD + "\n+B\n+A\n", "*A.esp\n*B.esp\n")
        before = self.read_profile()
        ae((None, "user", before), (modops.go_cht_fill(self.ctx), rtxt(self.output / "owner.txt"), self.read_profile()))
        (self.output / "owner.txt").unlink()
        self.output.rmdir()
        with mock.patch("modops_stability.LIGHT_LIMIT", 0): self.assertIsNone(modops.go_cht_fill(self.ctx))
        ae((False, before), (self.output.exists(), self.read_profile()))
        path_b = self.mp('B/B.esp')
        orig_b = rbytes(path_b)
        put(path_b, plugin_bytes([group("WEAP", record("WEAP", 0x01000800, [sub("FULL", z("Steel Sword"))]))], masters=["A.esp"]))
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        b1 = self.read_profile()
        ae((None, False, b1), (modops.go_cht_fill(self.ctx), self.output.exists(), self.read_profile()))
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        put(self.pf("loadorder.txt"), "B.esp\nA.esp\n")
        b2 = self.read_profile()
        ae((None, False, b2), (modops.go_cht_fill(self.ctx), self.output.exists(), self.read_profile()))
        put(path_b, orig_b)
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        gen = modops.generate_cht_fill(self.ctx)
        before = self.read_profile()
        rdir = self.pf("modops-translate")
        out_snap = {p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()}
        rep_snap = {p.name: rbytes(p) for p in rdir.iterdir()}
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with po(tr, "cht_pipeline", se=ValueError("pipeline broke")): self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, gen["plugins"])
        ae((out_snap, rep_snap), ({p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()},
            {p.name: rbytes(p) for p in rdir.iterdir()}))
        for fn, data in before.items(): put(self.pf(fn), data)
        wt = modops.write_text
        with po(modops, "write_text", se=lambda p, t: (_ for _ in ()).throw(OSError("fail")) if p == self.pf("plugins.txt") else wt(p,
            t)), pm("builtins.print") as pr:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        at(any("deactivation failed" in str(c) for c in pr.call_args_list) and self.read_profile() == before)
        other = self.mp('Other') / gen["plugins"][0]
        other.parent.mkdir()
        put(other, plugin_bytes([]))
        with po(tr, "cht_pipeline", se=ValueError("pipeline broke")), pm("builtins.print") as pr:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, gen["plugins"][1:])
        at(rbytes(other) == plugin_bytes([]) and any("shared plugin names left unchanged" in str(c) for c in pr.call_args_list))
    def test_implicit_and_ccc_masters(self):
        data = self.game / "Data"
        put(data / "Skyrim.esm", plugin_bytes([]))
        put(self.mp('A/A.esp'), plugin_bytes([group("WEAP", record("WEAP", 0x01000800, [sub("FULL", z("Iron Sword"))]))],
            masters=["Skyrim.esm"]))
        res = modops.generate_cht_fill(self.ctx)
        active = tr.active_plugins(self.ctx.profile_dir)
        at(modops.repair_active_masters(self.ctx) == [] and "A.esp" in active and all(p in active for p in res["plugins"]))
        put(data / "_ResourcePack.esl", plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))]))]))
        put(data / "ccFish.esm", plugin_bytes([], masters=["_ResourcePack.esl"]))
        ccc = self.game / "Skyrim.ccc"
        put(ccc, "# creations\n_resourcepack.esl\nccFish.esm\nMissing.esl\n")
        put(self.mp('B/B.esp'), plugin_bytes([group("WEAP", record("WEAP", 0x03000800, [sub("FULL", z("Steel Sword"))]))],
            masters=["Skyrim.esm", "_ResourcePack.esl", "ccFish.esm"]))
        res = modops.generate_cht_fill(self.ctx)
        rep = modops.load_json(self.pf('modops-translate/cht-fill-summary.json'))
        self.assertTrue("_ResourcePack.esl" in {r["source"] for r in rep["fill"]["files"]} and "_ResourcePack.esl" not in tr.active_plugins(self.ctx.profile_dir) and "game/Skyrim.ccc" in self.receipt()["inputs"]["files"])
        self.assertTrue(modops.repair_active_masters(self.ctx) == [] and all(p in tr.active_plugins(self.ctx.profile_dir) for p in res["plugins"]) and modops.generate_cht_fill(self.ctx)["cached"])
        put(ccc, "# changed\n_resourcepack.esl\nccFish.esm\n")
        af(modops.generate_cht_fill(self.ctx)["cached"])
        put(ccc, "ccFish.esm\n_resourcepack.esl\n")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, self.receipt()["plugins"])
        put(ccc, "_resourcepack.esl\nccFish.esm\n")
        self.profile("+B\n+A\n", "_ResourcePack.esl\n*A.esp\n*B.esp\n")
        before = self.read_profile()
        ae((None, before), (modops.go_cht_fill(self.ctx), self.read_profile()))
    def test_resources_bsa_rollback_and_path_safety(self):
        rel, _ = self.resource_inputs()
        before_init, pipe = self.read_profile(), tr.cht_pipeline
        for mode in ("traversal", "dup", "link"):
            def bad_pipe(view, out_dir, dictionary_path, m=mode):
                res = pipe(view, out_dir=out_dir, dictionary_path=dictionary_path)
                if m == "traversal": res["fill"]["resource_files"][0]["relative"] = "../escape"
                elif m == "dup": res["fill"]["resource_files"].append({**res["fill"]["resource_files"][0], "relative": res["fill"]["resource_files"][0]["relative"].swapcase()})
                else:
                    p = Path(res["fill"]["resource_files"][0]["path"])
                    tgt = Path(out_dir) / "link-target"
                    put(tgt, rbytes(p))
                    p.unlink()
                    try: p.symlink_to(tgt)
                    except (OSError, NotImplementedError): self.skipTest("file symlinks unavailable")
                return res
            with po(tr, "cht_pipeline", se=bad_pipe), self.assertRaises(modops.ModopsError):
                modops.generate_cht_fill(self.ctx)
            ae((before_init, False), (self.read_profile(), self.output.exists()))
        with po(tr, "cht_pipeline", wraps=tr.cht_pipeline) as p_spy:
            modops.generate_cht_fill(self.ctx)
            summary = modops.load_json(self.pf('modops-translate/cht-fill-summary.json'))
            resources = summary["fill"]["resource_files"]
            ae(({"translation_txt", "localized_strings"}, {"plugin_text": 1, "translation_txt": 1, "localized_strings": 1}),
                             ({r["surface"] for r in resources}, summary["fill"]["surface_strings"]))
            for row in resources:
                p = self.output / row["relative"]
                ae((p, True, modops.sha256(p)), (Path(row["path"]), p.is_file(), self.receipt()["outputs"][row["relative"]]))
            scan = tr.scan_profile(self.ctx)
            ae((tr.FILL_MOD, tr.FILL_MOD, "鐵劍".encode(), "鋼劍"),
                             (scan.winners[rel][0], scan.winners["interface/translations/ui_english.txt"][0],
                              tr.parse_strings(scan.winners[rel][1].read_bytes(), "strings")[1], tr.parse_translation_txt(scan.winners["interface/translations/ui_english.txt"][1])["$name"]))
            lines = rtxt(self.pf("modlist.txt")).splitlines()
            lines.remove("+" + tr.FILL_MOD)
            lines.insert(1, "+" + tr.FILL_MOD)
            put(self.pf("modlist.txt"), "\n".join(lines) + "\n")
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"] and p_spy.call_count == 1 and (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()[0] == "+" + tr.FILL_MOD)
            Path(resources[0]["path"]).unlink()
            at(not modops.generate_cht_fill(self.ctx)["cached"] and Path(resources[0]["path"]).is_file())
        folder = self.mp('B')
        ini = self.pf("SkyrimCustom.ini")
        put(folder / "Alternate.bsa", bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        put(ini, "[Archive]\nsResourceArchiveList=B.bsa, Alternate.bsa\n")
        at(not modops.generate_cht_fill(self.ctx)["cached"] and modops.generate_cht_fill(self.ctx)["cached"])
        put(ini, "[Archive]\nsResourceArchiveList=Alternate.bsa, B.bsa\n")
        af(modops.generate_cht_fill(self.ctx)["cached"])
        rt = self.receipt()["inputs"]["pipeline"]["runtime"]
        at(str(ini) in rt["ini_inputs"] and [Path(r["path"]).name for r in rt["loaded_archives"]] == ["Alternate.bsa", "B.bsa"])
        put(folder / "B.bsa", bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        at(not modops.generate_cht_fill(self.ctx)["cached"] and modops.generate_cht_fill(self.ctx)["cached"])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        self.profile("+B\n-Other_separator\n+" + tr.FILL_MOD + "\n+A\n", "*A.esp\n*B.esp\n")
        before = self.read_profile()
        files = {p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()}
        rdir = self.pf("modops-translate")
        rfiles = {p.name: rbytes(p) for p in rdir.iterdir()}
        seps = {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")}
        wt = modops.write_text
        with po(modops, "write_text", se=lambda p,
            t: (_ for _ in ()).throw(OSError("publication failure")) if p == self.pf("plugins.txt") else wt(p, t)), \
             self.assertRaisesRegex(OSError, "publication failure"): modops.generate_cht_fill(self.ctx)
        ae((before, files, rfiles, seps),
                         (self.read_profile(), {p.relative_to(self.output): rbytes(p) for p in self.output.rglob("*") if p.is_file()},
                          {p.name: rbytes(p) for p in rdir.iterdir()}, {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")}))
