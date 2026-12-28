"""T9: each always-run tool skips (CURRENT) on unchanged inputs and outputs, else runs (RAN)."""
import json, os, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put
import modops_done, modops_stability as stability, test_smoke_textures as textures_fixture

decisions = lambda ctx, tool: [r["decision"] for r in ctx._go_report.get("tools", {}).get(tool, [])]

class LootReceiptTests(FakeMO2, unittest.TestCase):
    SEED_PLUGINS = "# comment\n*Skyrim.esm\n*Update.esm\n*A.esp\nB.esp\n*C.esl\n"
    SEED_ORDER = "Skyrim.esm\nUpdate.esm\nA.esp\nB.esp\nC.esl\n"

    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.profile = {}, self.ctx.profile_dir
        self.profile.mkdir(parents=True)
        for n in ("Skyrim.esm", "Update.esm"):
            (self.game / "Data" / n).write_bytes(b"TES4" + n.encode())
        for mod, files in {"Low": {"A.esp": b"low-A", "B.esp": b"B"}, "High": {"C.esl": b"C"}}.items():
            (self.mo2 / "mods" / mod).mkdir()
            for n, d in files.items():
                (self.mo2 / "mods" / mod / n).write_bytes(d)
        (self.profile / "modlist.txt").write_text("+High\n+Low\n", encoding="utf-8")
        self.reset_profile()
        self.data, self.runs, self.root = self.base / "loot-data", 0, stability._loot_view_root(self.ctx)
        self.data.mkdir()

    def reset_profile(self):
        (self.profile / "plugins.txt").write_text(self.SEED_PLUGINS, encoding="utf-8")
        (self.profile / "loadorder.txt").write_text(self.SEED_ORDER, encoding="utf-8")

    def go(self, order="*C.esl\nB.esp\n*A.esp\n"):
        def loot_sort(ctx):
            comm = lambda timeout=None: ((self.root / "appdata" / "plugins.txt").write_text(order, encoding="utf-8") if order else None, ("", ""))[-1]
            with mock.patch.object(stability, "ensure_loot_data", return_value=self.data):
                return stability.loot_sort(ctx, exe=self.base / "LOOT.exe", runner=lambda c, **k: setattr(self, "runs", self.runs + 1) or SimpleNamespace(pid=77, returncode=0, communicate=comm))
        return modops.go_loot(self.ctx, loot_sort)

    def test_loot_receipt_caching_invalidation_and_failures(self):
        first = self.go()
        sorted_files = [(self.profile / n).read_bytes() for n in ("plugins.txt", "loadorder.txt")]
        self.reset_profile()
        second = self.go()
        rpath = self.profile / stability.LOOT_RECEIPT
        receipt = lambda: json.loads(rpath.read_text(encoding="utf-8"))
        self.assertEqual((1, ["RAN", "CURRENT"], ("PASS", "PASS"), receipt()["entries"].popitem()[0], sorted_files),
                         (self.runs, decisions(self.ctx, "LOOT"), (first["status"], second["status"]), second["reused_receipt"], [(self.profile / n).read_bytes() for n in ("plugins.txt", "loadorder.txt")]))
        self.reset_profile()
        (self.mo2 / "mods" / "High" / "C.esl").write_bytes(b"regenerated")
        self.go()
        self.assertEqual((2, "1 input(s) changed, first: c.esl"), (self.runs, self.ctx._go_report["tools"]["LOOT"][-1]["reason"]))
        (self.profile / "plugins.txt").write_text(self.SEED_PLUGINS.replace("B.esp", "*B.esp"), encoding="utf-8")
        self.go()
        (self.mo2 / "mods" / "High" / "New.esp").write_bytes(b"new")
        (self.profile / "plugins.txt").write_text(self.SEED_PLUGINS + "New.esp\n", encoding="utf-8")
        (self.profile / "loadorder.txt").write_text(self.SEED_ORDER + "New.esp\n", encoding="utf-8")
        self.go()
        self.assertEqual(4, self.runs)
        (self.mo2 / "mods" / "High" / "New.esp").unlink()
        rpath.unlink(missing_ok=True)
        self.reset_profile()
        self.go()
        self.reset_profile()
        (self.game / "skse64_1_7_104.dll").write_bytes(b"updated SKSE")
        self.go()
        self.assertEqual("1 input(s) changed, first: root/skse64_1_7_104.dll", self.ctx._go_report["tools"]["LOOT"][-1]["reason"])
        before_runs = self.runs
        for broken in ("{not json", json.dumps({"schema": "other", "entries": {}}), json.dumps({"schema": stability.LOOT_RECEIPT_SCHEMA, "entries": {"x": 1}}), None):
            self.reset_profile()
            rpath.unlink() if broken is None else rpath.write_text(broken, encoding="utf-8")
            self.go()
        self.assertEqual(before_runs + 4, self.runs)
        self.reset_profile()
        data = receipt()
        next(iter(data["entries"].values()))["loadorder_sha256"] = "0" * 64
        rpath.write_text(json.dumps(data), encoding="utf-8")
        self.go()
        self.assertEqual("profile rows differ from the receipted output", self.ctx._go_report["tools"]["LOOT"][-1]["reason"].split(";")[0])
        rpath.unlink()
        self.reset_profile()
        b_fail = self.runs
        self.assertEqual(("FALLBACK", False), (self.go(order="")["status"], rpath.exists()))
        self.reset_profile()
        self.go(order="")
        self.assertEqual(b_fail + 2, self.runs)

    def test_runtime_logs_and_ini_mtime_vs_content(self):
        ini_p = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "CompareEquipmentNG.ini"
        ini_p.parent.mkdir(parents=True, exist_ok=True)
        ini_p.write_text("[General]\nEnabled=true\n", encoding="utf-8")
        self.go()
        self.reset_profile()
        (self.game / "d3dx9_42.log").write_text("runtime log", encoding="utf-8")
        st = ini_p.stat()
        os.utime(ini_p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.go()
        self.assertEqual((1, ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "LOOT")))
        self.reset_profile()
        ini_p.write_text("[General]\nEnabled=false\n", encoding="utf-8")
        st2 = ini_p.stat()
        if st2.st_mtime_ns == st.st_mtime_ns + 5_000_000_000:
            os.utime(ini_p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 1_000_000_000))
        self.go()
        self.assertEqual((2, "1 input(s) changed, first: skse/plugins/compareequipmentng.ini"), (self.runs, self.ctx._go_report["tools"]["LOOT"][-1]["reason"]))

class GeneratorAndOtherSmartToolsTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.broken, self.runs = {}, False, []
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+First\n+Second\n", encoding="utf-8")
        self.ctx.catalogue.write_text("{}", encoding="utf-8")
        self.exe = self.base / "tool.exe"
        self.exe.write_bytes(b"tool")
        self.ctx.pandora = self.exe
        self.pandora_out, self.pg_out = self.mo2 / "mods" / "Pandora Output", self.mo2 / "mods" / "PGPatcher Output"

    def run_generator(self, ctx, exe, args, label, done_file=None):
        self.runs.append(label)
        if self.broken:
            raise modops.ModopsError("generator died")
        if label == "Pandora":
            (self.pandora_out / "meshes").mkdir(parents=True, exist_ok=True)
            (self.pandora_out / "meshes" / "a.hkx").write_bytes(b"behavior")
        else:
            done_file.write_bytes(b"TES4")
            (self.pg_out / "textures").mkdir(exist_ok=True)
            (self.pg_out / "textures" / "a.dds").write_bytes(b"12345")

    def generate(self, entries, body=None):
        with mock.patch.object(modops, "find_pgpatcher", return_value=self.exe), mock.patch.object(modops, "run_mo2_generator", side_effect=self.run_generator), \
             mock.patch.object(modops, "body_receipt_fingerprints", return_value={} if body is None else body), mock.patch.object(modops, "write_profile"):
            return modops.generate(self.ctx, entries)

    def test_pandora_and_pgpatcher_caching(self):
        p_ent = [self.entry("Pandora Engine")]
        pg_ent = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        self.broken = True
        with self.assertRaises(modops.ModopsError):
            self.generate(p_ent)
        self.assertFalse((self.pandora_out / ".modops-generate.json").exists())
        self.broken, self.runs, self.ctx._go_report = False, [], {}
        self.generate(p_ent)
        self.generate(p_ent)
        self.assertEqual((["Pandora"], ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "Pandora")))
        (self.pandora_out / "meshes" / "a.hkx").write_bytes(b"edited")
        self.generate(p_ent)
        self.assertEqual((["RAN", "CURRENT", "RAN"], "output files changed"), (decisions(self.ctx, "Pandora"), self.ctx._go_report["tools"]["Pandora"][-1]["reason"]))
        (self.pandora_out / "meshes" / "a.hkx").unlink()
        self.generate(p_ent)
        self.generate(p_ent)
        self.assertEqual(3, len(self.runs))
        self.ctx._go_report, self.runs = {}, []
        self.generate(pg_ent, body={"b": "1"})
        self.generate(pg_ent, body={"b": "1"})
        self.assertEqual(["PGPatcher"], self.runs)
        self.broken = True
        self.exe.write_bytes(b"a newer PGPatcher")
        with self.assertRaises(modops.ModopsError):
            self.generate(pg_ent, body={"b": "2"})
        self.broken = False
        self.assertEqual({"b": "1"}, modops.load_json(self.pg_out / ".modops-generate.json")["body_inputs"])
        self.runs.pop()
        self.ctx._go_report["tools"]["PGPatcher"].pop()
        self.generate(pg_ent, body={"b": "2"})
        self.assertEqual((2, "1 input(s) changed, first: fact exe_sha256"), (len(self.runs), self.ctx._go_report["tools"]["PGPatcher"][-1]["reason"]))
        for mut in (lambda: (self.pg_out / "textures" / "a.dds").write_bytes(b"1234567"), lambda: (self.pg_out / "PGPatcher.esp").write_bytes(b"edited plugin"), lambda: (self.pg_out / "textures" / "a.dds").unlink()):
            mut()
            self.generate(pg_ent, body={"b": "2"})
        self.assertEqual((5, ["RAN", "CURRENT", "RAN", "RAN", "RAN", "RAN"]), (len(self.runs), decisions(self.ctx, "PGPatcher")))
        self.ctx._go_report, self.runs, both = {}, [], p_ent + pg_ent
        self.generate(both, body={"b": "1"})
        self.runs.clear()
        self.ctx._go_report = {}
        (self.ctx.profile_dir / "modlist.txt").write_text("+First\n+Second\n", encoding="utf-8")
        modops.shutil.rmtree(self.pandora_out)
        modops.shutil.rmtree(self.pg_out)
        self.generate(both, body={"b": "1"})
        (self.ctx.profile_dir / "modlist.txt").write_text("+ModOps - Face Forward\n+ModOps - CHT Fill\n+ModOps - Conflict Patch\n-ModOps Generated 001_separator\n+DynDOLOD Output - E115\n+TexGen Output - E114\n+xLODGen Terrain Output - E113\n+Grass Cache\n+First\n+Second\n", encoding="utf-8")
        self.generate(both, body={"b": "1"})
        self.assertEqual((["Pandora", "PGPatcher"], ["RAN", "CURRENT"], ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "Pandora"), decisions(self.ctx, "PGPatcher")))
        for rel in ("a.hkx", "a.nif"): put(self.mo2 / "mods/RealThird/meshes" / rel, b"x")  # a mod that ships generator inputs
        (self.ctx.profile_dir / "modlist.txt").write_text("+First\n+Second\n+RealThird\n", encoding="utf-8")
        self.generate(both, body={"b": "1"})
        self.assertEqual(4, len(self.runs))

    def test_textures_lstring_and_done_report_decisions(self):
        self.ctx._go_report = {}
        folder = self.mo2 / "mods" / "Mesh Mod" / "meshes" / "props"
        folder.mkdir(parents=True)
        (folder / "a.nif").write_bytes(textures_fixture.proper_nif_fixture(b"BSShaderTextureSet\0textures\\props\\missing.dds\0"))
        ent = [self.entry("Mesh Mod")]
        t1 = modops.run_texture_qa(self.ctx, ent)
        t2 = modops.run_texture_qa(self.ctx, ent)
        self.assertEqual(((0, 1), True, (1, 0), t1["rows"], t1["purple_gate"], ["RAN", "CURRENT"]),
                         ((t1["cache_hits"], t1["cache_misses"]), (self.ctx.profile_dir / "modops-textures-cache.json").is_file(), (t2["cache_hits"], t2["cache_misses"]), t2["rows"], t2["purple_gate"], decisions(self.ctx, "textures")))
        old = (folder / "a.nif").stat()
        (folder / "a.nif").write_bytes(textures_fixture.proper_nif_fixture(b"BSShaderTextureSet\0textures\\props\\other.dds\0"))
        os.utime(folder / "a.nif", ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
        self.assertEqual(1, modops.run_texture_qa(self.ctx, ent)["cache_misses"])
        (self.ctx.profile_dir / "modlist.txt").write_text("+Mod\n", encoding="utf-8")
        (self.mo2 / "mods" / "Mod").mkdir()
        modops.go_lstring_repair(self.ctx)
        self.assertEqual(["CURRENT"], decisions(self.ctx, "lstring"))
        self.ctx._go_report = {}
        modops.record_tool(self.ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged")
        shown = modops_done._shown(self.ctx, self.ctx._go_report)
        self.assertEqual("CURRENT", shown["tool_decisions"]["LOOT"][0]["decision"])
        self.assertIn("LOOT 略過", modops_done._summary_zh([], modops_done.DONE, {**shown, "pagefile": {}, "tier_status": {"1500": "x"}}))
