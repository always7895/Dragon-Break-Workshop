import json, os, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put, po, rbytes, rjson, wjson, md, ae
import modops_done, modops_stability as stability, test_smoke_textures as textures_fixture

decisions = lambda ctx, tool: [r["decision"] for r in ctx._go_report.get("tools", {}).get(tool, [])]

class LootReceiptTests(FakeMO2, unittest.TestCase):
    SEED_PLUGINS = "# comment\n*Skyrim.esm\n*Update.esm\n*A.esp\nB.esp\n*C.esl\n"
    SEED_ORDER = "Skyrim.esm\nUpdate.esm\nA.esp\nB.esp\nC.esl\n"

    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.profile = {}, self.ctx.profile_dir
        md(self.profile)
        for n in ("Skyrim.esm", "Update.esm"):
            put(self.game / "Data" / n, b"TES4" + n.encode())
        for mod, files in {"Low": {"A.esp": b"low-A", "B.esp": b"B"}, "High": {"C.esl": b"C"}}.items():
            (self.mp(mod)).mkdir()
            for n, d in files.items():
                put(self.mp(mod) / n, d)
        put(self.profile / "modlist.txt", "+High\n+Low\n")
        self.reset_profile()
        self.data, self.runs, self.root = self.base / "loot-data", 0, stability._loot_view_root(self.ctx)
        self.data.mkdir()

    def reset_profile(self):
        put(self.profile / "plugins.txt", self.SEED_PLUGINS)
        put(self.profile / "loadorder.txt", self.SEED_ORDER)

    def go(self, order="*C.esl\nB.esp\n*A.esp\n"):
        def loot_sort(ctx):
            comm = lambda timeout=None: ((self.root / 'appdata/plugins.txt').write_text(order, "utf-8") if order else None, ("", ""))[-1]
            with po(stability, "ensure_loot_data", self.data):
                return stability.loot_sort(ctx, exe=self.base / "LOOT.exe", runner=lambda c, **k: setattr(self, "runs", self.runs + 1) or SimpleNamespace(pid=77, returncode=0, communicate=comm))
        return modops.go_loot(self.ctx, loot_sort)

    def test_loot_receipt_caching_invalidation_and_failures(self):
        first = self.go()
        sorted_files = [rbytes(self.profile / n) for n in ("plugins.txt", "loadorder.txt")]
        self.reset_profile()
        second = self.go()
        rpath = self.profile / stability.LOOT_RECEIPT
        receipt = lambda: rjson(rpath)
        ae((1, ["RAN", "CURRENT"], ("PASS", "PASS"), receipt()["entries"].popitem()[0], sorted_files),
                         (self.runs, decisions(self.ctx, "LOOT"), (first["status"], second["status"]), second["reused_receipt"],
                             [rbytes(self.profile / n) for n in ("plugins.txt", "loadorder.txt")]))
        self.reset_profile()
        put(self.mp('High/C.esl'), b"regenerated")
        self.go()
        ae((2, "1 input(s) changed, first: c.esl"), (self.runs, self.ctx._go_report["tools"]["LOOT"][-1]["reason"]))
        put(self.profile / "plugins.txt", self.SEED_PLUGINS.replace("B.esp", "*B.esp"))
        self.go()
        put(self.mp('High/New.esp'), b"new")
        put(self.profile / "plugins.txt", self.SEED_PLUGINS + "New.esp\n")
        put(self.profile / "loadorder.txt", self.SEED_ORDER + "New.esp\n")
        self.go()
        ae(4, self.runs)
        (self.mp('High/New.esp')).unlink()
        rpath.unlink(missing_ok=True)
        self.reset_profile()
        self.go()
        self.reset_profile()
        put(self.game / "skse64_1_7_104.dll", b"updated SKSE")
        self.go()
        ae("1 input(s) changed, first: root/skse64_1_7_104.dll", self.ctx._go_report["tools"]["LOOT"][-1]["reason"])
        before_runs = self.runs
        for broken in ("{not json", json.dumps({"schema": "other", "entries": {}}), json.dumps({"schema": stability.LOOT_RECEIPT_SCHEMA, "entries": {"x": 1}}), None):
            self.reset_profile()
            rpath.unlink() if broken is None else rpath.write_text(broken, "utf-8")
            self.go()
        ae(before_runs + 4, self.runs)
        self.reset_profile()
        data = receipt()
        next(iter(data["entries"].values()))["loadorder_sha256"] = "0" * 64
        wjson(rpath, data)
        self.go()
        ae("profile rows differ from the receipted output", self.ctx._go_report["tools"]["LOOT"][-1]["reason"].split(";")[0])
        rpath.unlink()
        self.reset_profile()
        b_fail = self.runs
        ae(("FALLBACK", False), (self.go(order="")["status"], rpath.exists()))
        self.reset_profile()
        self.go(order="")
        ae(b_fail + 2, self.runs)

    def test_runtime_logs_and_ini_mtime_vs_content(self):
        ini_p = self.mo2 / 'overwrite/SKSE/Plugins/CompareEquipmentNG.ini'
        put(ini_p, "[General]\nEnabled=true\n")
        self.go()
        self.reset_profile()
        put(self.game / "d3dx9_42.log", "runtime log")
        st = ini_p.stat()
        os.utime(ini_p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.go()
        ae((1, ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "LOOT")))
        self.reset_profile()
        put(ini_p, "[General]\nEnabled=false\n")
        st2 = ini_p.stat()
        if st2.st_mtime_ns == st.st_mtime_ns + 5_000_000_000:
            os.utime(ini_p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 1_000_000_000))
        self.go()
        ae((2, "1 input(s) changed, first: skse/plugins/compareequipmentng.ini"), (self.runs, self.ctx._go_report["tools"]["LOOT"][-1]["reason"]))

class GeneratorAndOtherSmartToolsTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.broken, self.runs = {}, False, []
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+First\n+Second\n")
        put(self.ctx.catalogue, "{}")
        self.exe = self.base / "tool.exe"
        put(self.exe, b"tool")
        self.ctx.pandora = self.exe
        self.pandora_out, self.pg_out = self.mp('Pandora Output'), self.mp('PGPatcher Output')

    def run_generator(self, ctx, exe, args, label, done_file=None):
        self.runs.append(label)
        if self.broken:
            raise modops.ModopsError("generator died")
        if label == "Pandora":
            md(self.pandora_out / "meshes")
            put(self.pandora_out / 'meshes/a.hkx', b"behavior")
        else:
            put(done_file, b"TES4")
            md(self.pg_out / "textures")
            put(self.pg_out / 'textures/a.dds', b"12345")

    def generate(self, entries, body=None):
        with po(modops, "find_pgpatcher", self.exe), po(modops, "run_mo2_generator", se=self.run_generator), \
             po(modops, "body_receipt_fingerprints", {} if body is None else body), po(modops, "write_profile"):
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
        ae((["Pandora"], ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "Pandora")))
        put(self.pandora_out / 'meshes/a.hkx', b"edited")
        self.generate(p_ent)
        ae((["RAN", "CURRENT", "RAN"], "output files changed"), (decisions(self.ctx, "Pandora"), self.ctx._go_report["tools"]["Pandora"][-1]["reason"]))
        (self.pandora_out / 'meshes/a.hkx').unlink()
        self.generate(p_ent)
        self.generate(p_ent)
        ae(3, len(self.runs))
        self.ctx._go_report, self.runs = {}, []
        self.generate(pg_ent, body={"b": "1"})
        self.generate(pg_ent, body={"b": "1"})
        ae(["PGPatcher"], self.runs)
        self.broken = True
        put(self.exe, b"a newer PGPatcher")
        with self.assertRaises(modops.ModopsError):
            self.generate(pg_ent, body={"b": "2"})
        self.broken = False
        ae({"b": "1"}, modops.load_json(self.pg_out / ".modops-generate.json")["body_inputs"])
        self.runs.pop()
        self.ctx._go_report["tools"]["PGPatcher"].pop()
        self.generate(pg_ent, body={"b": "2"})
        ae((2, "1 input(s) changed, first: fact exe_sha256"), (len(self.runs), self.ctx._go_report["tools"]["PGPatcher"][-1]["reason"]))
        for mut in (lambda: (self.pg_out / 'textures/a.dds').write_bytes(b"1234567"), lambda: (self.pg_out / "PGPatcher.esp").write_bytes(b"edited plugin"),
            lambda: (self.pg_out / 'textures/a.dds').unlink()):
            mut()
            self.generate(pg_ent, body={"b": "2"})
        ae((5, ["RAN", "CURRENT", "RAN", "RAN", "RAN", "RAN"]), (len(self.runs), decisions(self.ctx, "PGPatcher")))
        self.ctx._go_report, self.runs, both = {}, [], p_ent + pg_ent
        self.generate(both, body={"b": "1"})
        self.runs.clear()
        self.ctx._go_report = {}
        put(self.pf("modlist.txt"), "+First\n+Second\n")
        modops.shutil.rmtree(self.pandora_out)
        modops.shutil.rmtree(self.pg_out)
        self.generate(both, body={"b": "1"})
        (self.ctx.profile_dir / "modlist.txt").write_text("+ModOps - Face Forward\n+ModOps - CHT Fill\n+ModOps - Conflict Patch\n-ModOps Generated 001_separator\n+DynDOLOD Output - E115\n+TexGen Output - E114\n+xLODGen Terrain Output - E113\n+Grass Cache\n+First\n+Second\n", "utf-8")
        self.generate(both, body={"b": "1"})
        ae((["Pandora", "PGPatcher"], ["RAN", "CURRENT"], ["RAN", "CURRENT"]), (self.runs, decisions(self.ctx, "Pandora"), decisions(self.ctx, "PGPatcher")))
        for rel in ("a.hkx", "a.nif"): put(self.mp('RealThird/meshes') / rel, b"x")  # a mod that ships generator inputs
        put(self.pf("modlist.txt"), "+First\n+Second\n+RealThird\n")
        self.generate(both, body={"b": "1"})
        ae(4, len(self.runs))

    def test_textures_lstring_and_done_report_decisions(self):
        self.ctx._go_report = {}
        folder = self.mp('Mesh Mod/meshes/props')
        md(folder)
        put(folder / "a.nif", textures_fixture.proper_nif_fixture(b"BSShaderTextureSet\0textures\\props\\missing.dds\0"))
        ent = [self.entry("Mesh Mod")]
        t1 = modops.run_texture_qa(self.ctx, ent)
        t2 = modops.run_texture_qa(self.ctx, ent)
        ae(((0, 1), True, (1, 0), t1["rows"], t1["purple_gate"], ["RAN", "CURRENT"]),
                         ((t1["cache_hits"], t1["cache_misses"]), (self.pf("modops-textures-cache.json")).is_file(), (t2["cache_hits"], t2["cache_misses"]),
                             t2["rows"], t2["purple_gate"], decisions(self.ctx, "textures")))
        old = (folder / "a.nif").stat()
        put(folder / "a.nif", textures_fixture.proper_nif_fixture(b"BSShaderTextureSet\0textures\\props\\other.dds\0"))
        os.utime(folder / "a.nif", ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
        ae(1, modops.run_texture_qa(self.ctx, ent)["cache_misses"])
        put(self.pf("modlist.txt"), "+Mod\n")
        (self.mp('Mod')).mkdir()
        modops.go_lstring_repair(self.ctx)
        ae(["CURRENT"], decisions(self.ctx, "lstring"))
        self.ctx._go_report = {}
        modops.record_tool(self.ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged")
        shown = modops_done._shown(self.ctx, self.ctx._go_report)
        self.assertTrue(
            ("CURRENT") == (shown["tool_decisions"]["LOOT"][0]["decision"])
            and ("LOOT 略過") in (modops_done._summary_zh([], modops_done.DONE, {**shown, "pagefile": {}, "tier_status": {"1500": "x"}}))
        )
