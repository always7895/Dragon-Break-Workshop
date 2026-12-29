import json, struct, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, put, rbytes, rjson, rtxt, md, ae, af, ain, at
import fixture, modops, modops_add as add, modops_bashtags as bt
import modops_compat_patches as cpp, modops_requirements as requirements, modops_translate as tr
import test_smoke_compat as _smoke
from fixture import FakeMO2
from _helpers import group, plugin_bytes, record, sub, z
_jl = json.loads
# P3-T12c-1: compatibility patch report, version resource conditions and candidates.
PATCH_LINK = "Patch for Target: [Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)"

def plugin(path, description="", master=False, masters=()):
    body = sub("HEDR", struct.pack("<fII", 1.71, 0, 0x800)) + b"".join(sub("MAST", m.encode("cp1252") + b"\0") + sub("DATA", bytes(8)) for m in masters)
    if description: body += sub("SNAM", z(description))
    put(Path(path), b"TES4" + struct.pack("<IIIII", len(body), 1 if master else 0, 0, 0, 0) + body)

class Facts:
    def __init__(self, files=(), game=None): self.index, self.game_root = {f.casefold(): f for f in files}, game
    def files(self, path):
        norm = str(path).replace("\\", "/")
        return (Path(self.game_root) / norm[3:]).exists() if norm.startswith("../") else norm.casefold() in self.index
    def list_dir(self, directory): return [n for n in self.index if "/" not in n] if not directory else []
    def checksums(self, path): return 0xDEADBEEF
YAML = rtxt(Path(__file__).parent / 'fixtures/alt_start_masterlist.yaml')

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="t12c1-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.game = self.base / "Game"
        md(self.game / "Data")
    def put_exe(self, name, version):
        path = self.game / name
        put(path, _smoke.pe_dll(file_version=version))
        return path
    def report(self, order, files=(), catalogue=None, enabled=None, descriptions=None, masters=None, providers=None):
        visible = {name.casefold(): {"name": name, "path": self.base / name, "provider": (providers or {}).get(name)} for name in order}
        for name in order: plugin(self.base / name, (descriptions or {}).get(name, ""), master=name.endswith(".esm"), masters=(masters or {}).get(name, ()))
        return cpp.build_report(bt.Masterlist(bt.parse_yaml(YAML), "abc"), order, visible, cpp.make_context(order, visible, Facts(files, self.game), self.game), catalogue, enabled)

class CompatPatchesTests(Base):
    FILES = [_jl('{"fileId":11,"name":"Main file","category":"MAIN","version":"1.0","date":5}'),
             _jl('{"fileId":12,"name":"Target - Other Patch","category":"OPTIONAL","version":"1.0","date":6}'),
             _jl('{"fileId":13,"name":"Target - Other Patch old","category":"OLD_VERSION","version":"0.9","date":4}')]
    CATALOGUE = {"entries": [_jl('{"name":"Target Mod 1.0","kind":"nexus","modid":4000,"plugins":["Target.esp"]}'),
                             _jl('{"name":"Other Patch Mod","kind":"nexus","modid":9,"plugins":["Target - Other3 Patch.esp"]}')]}
    contents = staticmethod(lambda modid, fileid: {12: ["Data/Target - Other Patch.esp"], 11: ["Data/Target.esp"]}.get(fileid))
    def test_versions_conditions_and_removals(self):
        exe = self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        ae(("1.5.97.0", "1.5.97.0"), (cpp.pe_version(exe), cpp.pe_product_version(exe)))
        put(exe, rbytes(exe) + "ProductVersion".encode("utf-16-le") + bytes(4) + "1.6.1170.0".encode("utf-16-le") + bytes(2))
        ae(("1.6.1170.0", "1.5.97.0"), (cpp.pe_product_version(exe), cpp.pe_version(exe)))
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        ae("1.7.104.0", cpp.pe_version(exe))
        put(self.game / "junk.exe", b"not a pe")
        put(self.game / "plain.dll", _smoke.pe_dll())
        for p in (self.game / "absent.exe", self.game / "junk.exe", self.game / "plain.dll"): self.assertIsNone(cpp.pe_version(p))
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        plugin(self.base / "A.esp", "Version: 3.1")
        plugin(self.base / "B.esp", "")
        versions, product = cpp.make_versions({"a.esp": {"path": self.base / "A.esp"}, "b.esp": {"path": self.base / "B.esp"}}, Facts(), self.game)
        ae(("1.5.97.0", "1.5.97.0", "3.1", "", None, None),
                         (versions("../SkyrimSE.exe"), product("../SkyrimSE.exe"), versions("A.esp"), versions("B.esp"), versions("../missing.exe"), product("A.esp")))
        run_case = lambda order, **kw: (rep := self.report(order, **kw), ({r["text"]: r for r in rep["rows"]}, rep))[1]
        rows, rep = run_case(["Target.esp"])
        at((rep["counts"]["unknown"], rep["unknown"]) == (0,
            []) and "Compatibility patch needed for old runtime." in rows and "Compatibility patch needed for the new runtime." not in rows)
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        rows2, rep2 = run_case(["Target.esp"])
        at("Compatibility patch needed for the new runtime." in rows2 and "Compatibility patch needed for old runtime." not in rows2
            and rep2["counts"]["unknown"] == 0)
        put(self.game / "SkyrimSE.exe", b"junk")
        rows3, rep3 = run_case(["Target.esp"])
        at(rows3["Compatibility patch needed for the new runtime."]["state"] == "UNKNOWN" and rep3["counts"]["unknown"] >= 2)
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        at(PATCH_LINK in run_case(["Target.esp", "Other.esp"])[0] and PATCH_LINK not in run_case(["Target.esp", "Other.esp", "Target - Other Patch.esp"])[0])
        self.put_exe("skse64_loader.exe", (2, 0, 17, 0))
        at("Patch for the loader." in run_case(["Target.esp"], files=["meshes/x.nif"])[0] and "Patch for the loader." not in run_case(["Target.esp"],
            files=[])[0])
        self.put_exe("skse64_loader.exe", (2, 2, 6, 0))
        self.assertNotIn("Patch for the loader.", run_case(["Target.esp"], files=["meshes/x.nif"])[0])
        rows4, _ = run_case(["Target.esp", "Extra.esp", "Other.esp", "Many1.esp", "Many2.esp", "Master.esm"], files=["Other.esp"], descriptions={"Other.esp": "Version: 1.0"})
        for s in ("Patch for a checksum.", "Patch only for old Other.", "Patch needed when many.", "Patch when master."): ain(s, rows4)
        rows5, _ = run_case(["Target.esp", "Other.esp"], descriptions={"Other.esp": "Version: 3.0"})
        at("Patch only for old Other." not in rows5 and "Patch needed when many." not in rows5)
        rows6, rep6 = run_case(["Unknowable.esp", "Unversioned.esp"])
        rows7, rep7 = run_case(["Target.esp", "Extra.esp"])
        _, rep8 = run_case(["Plain.esp", "Clash.esp"])
        cls = rep8["counts"]["by_class"]
        inc = [r for r in rep8["rows"] if r["kind"] == "inc"][0]
        at(
            ("Patch to look at." in rows6 and rep6["counts"]["unknown"] == 0 and "Patch when master." not in rows7 and rep7["counts"]["unknown"] == 0)
            and ((2, 1, True, "Clash.esp")) == ((cls["INCOMPATIBLE"], cls["MISSING_REQUIREMENT"], inc["both_active"], inc["incompatible_with"]))
        )
        rep_r = self.report(["Patch X.esp", "Y.esp"])
        at({("Patch X.esp", "MASTERLIST_OBSOLETE"), ("Patch X.esp", "REQUIREMENT_MISSING")} <= {(r["plugin"], r["reason"]) for r in rep_r["removals"]}
                        and all(r["action"] == "REMOVE_REVIEW" for r in rep_r["removals"]))
        rep2_r = self.report(["Scoped.esp", "Gone Patch.esp"], masters={"Gone Patch.esp": ["Gone.esp"]})
        ae(([("Gone Patch.esp", "Gone.esp")], [], []), ([(r["plugin"], r["master"]) for r in rep2_r["removals"] if r["reason"] == "MASTER_INACTIVE"],
                         [r for r in self.report(["Scoped.esp", "Gone.esp", "Gone Patch.esp"], masters={"Gone Patch.esp": ["Gone.esp"]})["removals"] if r["reason"] == "MASTER_INACTIVE"],
                         self.report(["Embers XD.esp"], masters={"Embers XD.esp": ["Missing.esp"]})["removals"]))
        rep3_r = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp"])
        rep4_r = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp", "Embers XD.esp"])
        rep5_r = self.report(["imp_helm_legend.esp", "USSEP.esp"])
        cand = [c for c in rep5_r["candidates"] if c["trigger_plugin"] == "imp_helm_legend.esp"][0]
        ae((["Opulent Thieves Guild - ELFX Patch.esp"], [], [], [], ["imp_helm_USSEP.esp"], "imp_helm_USSEP.esp", 12405),
                         ([r for r in rep3_r["rows"] if r["plugin"] == "OpulentThievesGuild.esp"][0]["patch_plugins"], [r for r in rep4_r["rows"] if r["plugin"] == "OpulentThievesGuild.esp"],
                          rep4_r["removals"], self.report(["OpulentThievesGuild.esp", "Embers XD.esp"])["removals"],
                          [r for r in rep5_r["rows"] if r["plugin"] == "imp_helm_legend.esp"][0]["patch_plugins"], cand["file_hint"], cand["nexus_modid"]))
        cat = {"entries": [_jl('{"name":"zz overlay","kind":"nexus","modid":1,"plugins":["Plain.esp"]}'),
            _jl('{"name":"Real Mod","kind":"nexus","modid":2,"plugins":["Plain.esp"]}')]}
        ae(({"Real Mod"}, {"Real Mod"}), ({r["mod"] for r in self.report(["Plain.esp"], catalogue=cat, providers={"Plain.esp": "Real Mod"})["rows"]},
            {r["mod"] for r in self.report(["Plain.esp"], catalogue=cat)["rows"]}))
        cat2 = {"entries": [_jl('{"name":"Patch Mod","kind":"nexus","modid":5,"patch_for":["Target Mod"]}'),
            _jl('{"name":"Kept Patch","kind":"nexus","modid":6,"patch_for":["Live Mod"]}')]}
        ae(["Patch Mod"], [r["plugin"] for r in self.report(["Target.esp"], catalogue=cat2, enabled=["Patch Mod", "Kept Patch",
            "Live Mod"])["removals"] if r["reason"] == "TARGET_NOT_ENABLED"])
    def test_candidates_resolve_publish_and_report(self):
        import modops
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        candidates = lambda order: (rep := self.report(order, catalogue=self.CATALOGUE), ({tuple(c["patch_plugins"]): c for c in rep["candidates"]}, rep))[1]
        cands, _ = candidates(["Target.esp", "Other.esp"])
        i1 = cands[("Target - Other Patch.esp",)]
        i2 = candidates(["Target.esp", "Other2.esp"])[0][("Target - Other2 Patch.esp",)]
        i3 = candidates(["Target.esp", "Other3.esp"])[0][("Target - Other3 Patch.esp",)]
        ae((777, "masterlist", "https://www.nexusmods.com/skyrimspecialedition/mods/777", "NEEDS_FILE", "Target - Other Patch.esp", ["Other.esp"],
            ["Target Mod 1.0"]),
                         (i1["nexus_modid"], i1["modid_source"], i1["nexus_url"], i1["status"], i1["file_hint"], i1["target_plugins"], i1["patch_for"]))
        at((i2["nexus_modid"], i2["status"], i2["catalogue_entries"]) == (4000, "NEEDS_FILE",
            []) and i2["modid_source"].startswith("catalogue:") and ("Target - Other Patch.esp",) not in candidates(["Target.esp", "Other.esp",
            "Target - Other Patch.esp"])[0])
        ae((None, None, "Install the patch from somewhere without a link.", ["Other Patch Mod"], "COVERED_BY_CATALOGUE", "MASTERLIST_TEXT_ONLY"),
                         (i3["nexus_modid"], i3["nexus_url"], i3["masterlist_text"], i3["catalogue_entries"], i3["status"], [c for c in self.report(["Target.esp", "Other3.esp"])["candidates"] if c["patch_plugins"] == ["Target - Other3 Patch.esp"]][0]["status"]))
        cat = {"entries": [_jl('{"name":"zz - Overlay","kind":"nexus","modid":1,"plugins":["Target.esp"]}'), _jl(
            '{"name":"CHT - Target","kind":"translation","plugins":["Target.esp"]}'
        ),
                           _jl('{"name":"Target Mod (CHT) 1.0","kind":"nexus","modid":3,"plugins":["Target.esp"]}'), _jl(
                               '{"name":"ModOps - CHT Lstring Repair","kind":"generated","plugins":["Target.esp"]}'
                           ),
                           _jl('{"name":"Real Target 2.0","kind":"nexus","modid":4000,"plugins":["Target.esp"]}')]}
        for prov in ("zz - Overlay", "CHT - Target", "ModOps - CHT Lstring Repair"):
            rep = self.report(["Target.esp", "Other.esp"], catalogue=cat, providers={"Target.esp": prov})
            ae((["Real Target 2.0"], {prov}), ([c for c in rep["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]["patch_for"],
                {r["mod"] for r in rep["rows"] if r["plugin"] == "Target.esp"}))
        rep_empty = self.report(["Target.esp", "Other.esp"], catalogue={"entries": [_jl(
            '{"name":"CHT - Target","kind":"translation","plugins":["Target.esp"]}'
        )]}, providers={"Target.esp": "ModOps - CHT Lstring Repair"})
        at(rep_empty["candidates"] and all(c["patch_for"] == [] for c in rep_empty["candidates"]))
        rep_pref = self.report(["Target.esp", "Other.esp"],
            catalogue={"entries": [_jl('{"name":"Target Mod","kind":"nexus","modid":4000,"plugins":["Target.esp"]}'),
            _jl('{"name":"Other Mod","kind":"nexus","modid":5,"plugins":["Other.esp"]}')]})
        at(
            (["Other Mod"]) == ([c for c in rep_pref["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]["patch_for"])
            and (cpp._shares_stem("imp_helm_USSEP.esp", "imp_helm_legend.esp"))
        )
        for a, b in (("imphelmx.esp", "imp_helm_legend.esp"), ("Imm.esp", "Immersive.esp"), ("ApothecaryAnniversaryUpdate.esp", "Apothecary.esp"),
            ("Immersive Foo.esp", "Other Mod.esp")): af(cpp._shares_stem(a, b))
        _, rep = candidates(["Target.esp", "Other.esp", "Other3.esp", "Other4.esp"])
        ae([], cpp.add_urls(rep))
        calls = []
        cpp.resolve_files(rep, files=lambda m: (calls.append(m), self.FILES)[1], contents=self.contents)
        item = [c for c in rep["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]
        url = "https://www.nexusmods.com/skyrimspecialedition/mods/777?tab=files&file_id=12"
        ae((12, "Target - Other Patch", "MATCH", "PENDING_OWNER_CLICK", url, [url], [777], 1),
                         (item["file_id"], item["file_name"], item["file_check"], item["status"], item["nexus_url"], cpp.add_urls(rep), calls, rep["counts"]["candidates_by_status"]["PENDING_OWNER_CLICK"]))
        _, rep_url = candidates(["Target.esp", "Other4.esp"])
        only = [dict(c) for c in rep_url["candidates"] if c["status"] == "MASTERLIST_URL_ONLY"]
        cpp.resolve_files(rep_url, files=lambda _m: self.FILES, contents=self.contents)
        ae((["https://www.nexusmods.com/skyrimspecialedition/mods/999/"], 999, "MASTERLIST_URL_ONLY", []),
                         (only[0]["url_text"], only[0]["nexus_modid"], [c for c in rep_url["candidates"] if c["nexus_modid"] == 999][0]["status"], cpp.add_urls(rep_url)))
        hints = ["Target - Other Patch.esp"]
        hub = [_jl('{"fileId":21,"name":"Patches hub","category":"MAIN","date":1}'), _jl(
            '{"fileId":22,"name":"Other stuff","category":"OPTIONAL","date":2}'
        )]
        ae((12, 21, (12, "NAME_ONLY"), (None, "NO_MATCH"), (None, "NO_MATCH")),
                         (cpp.choose_patch_file(777, hints, self.FILES, self.contents)[0]["fileId"], cpp.choose_patch_file(777, hints, hub, lambda _m, f: {21: ["Data/Target - Other Patch.esp"], 22: ["Data/x.esp"]}[f])[0]["fileId"],
                          (cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: None)[0]["fileId"], cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: None)[1]),
                          cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: ["Data/Else.esp"]), cpp.choose_patch_file(777, hints, [], self.contents)))
        _, rep_err = candidates(["Target.esp", "Other.esp"])
        cpp.resolve_files(rep_err, files=lambda _m: (_ for _ in ()).throw(modops.ModopsError("offline")), contents=self.contents)
        item_err = [c for c in rep_err["candidates"] if c["patch_plugins"]][0]
        ae(("NEEDS_FILE", "API_UNAVAILABLE", None), (item_err["status"], item_err["file_check"], item_err["file_id"]))
        _, rep_sc = candidates(["Target.esp", "Other.esp"])
        cpp.resolve_files(rep_sc, files=lambda _m: self.FILES, contents=self.contents)
        seen = {}
        results = cpp.screen_candidates(rep_sc, self.CATALOGUE, screen=lambda urls, cat, **kw: (seen.update(urls=urls, kw=kw), [{"url": urls[0], "verdict": "ACCEPT", "file_id": 12,
                                        "manifest": {"known": True,
                                            "plugins": ["Target - Other Patch.esp"]}, "entry": _jl(
                                            '{"name":"Other Patch","kind":"nexus","modid":777,"fileid":12,"archive":"Other Patch-777-1.zip"}')}])[1])
        entries = [r["entry"] for r in cpp.prepare_rows(rep_sc, results)]
        at(seen["kw"]["additional_file"] and len(seen["urls"]) == 1 and ([(e["name"], e["modid"], e["fileid"]) for e in entries],
            entries[0]["patch_for"]) == ([("Other Patch", 777, 12)], ["Target Mod 1.0"]))
        calls2 = []
        out = cpp.publish_candidates(
            object(), self.CATALOGUE, rep_sc,
            [{"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "ACCEPT",
              "file_id": 55, "tier": 1500,
              "entry": _jl('{"name":"Other Patch","kind":"nexus","modid":777,"fileid":55,"archive":"o.zip"}')}],
                                     apply_fn=lambda _c, _cat, _r, **kw: (calls2.append(kw), {"applied": ["Other Patch"]})[1])
        ae((1, True, 1, ["Other Patch"]), (len(calls2), calls2[0]["include_review"], len(calls2[0]["selected_keys"]), out["applied"]["applied"]))
        mk = lambda plugins, known=True: {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "ACCEPT", "file_id": 55,
            "manifest": {"known": known, "plugins": plugins}, "entry": _jl('{"name":"Other Patch","kind":"nexus","modid":777,"fileid":55,"archive":"o.zip"}')}
        _, rep_pc = candidates(["Target.esp", "Other.esp"])
        good = cpp.prepare_rows(rep_pc, [mk(["Target - Other Patch.esp"])])[0]
        at((good["patch_check"], good["entry"]["patch_for"], cpp.prepare_rows(rep_pc, [mk(["Something Else.esp"])])[0]["patch_check"],
            cpp.prepare_rows(rep_pc, [mk([], known=False)])[0]["patch_check"]) == ("MATCH", ["Target Mod 1.0"], "MISMATCH", "UNVERIFIED")
                        and "patch_for" not in mk([])["entry"])
        app_seen = []
        out_bad = cpp.publish_candidates(object(), self.CATALOGUE, rep_pc, [mk(["Something Else.esp"])], apply_fn=lambda _c, _cat, r, **kw: app_seen.append((r, kw)))
        ae(([], [], 777, ["Target - Other Patch.esp"]), (app_seen, out_bad["selected"], out_bad["mismatches"][0]["modid"], out_bad["mismatches"][0]["wanted"]))
        out_ok = cpp.publish_candidates(object(), self.CATALOGUE, rep_pc, [mk(["Target - Other Patch.esp"])], apply_fn=lambda _c, _cat, r, **kw: app_seen.append((r, kw)))
        ae((["Target Mod 1.0"], []), (app_seen[0][0][0]["entry"]["patch_for"], out_ok["mismatches"]))
        fomod = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "REVIEW", "file_id": 55, "manifest": _jl(
            '{"known":true,"plugins":["Target - Other Patch.esp"],"fomod":true}'
        ), "entry": _jl('{"name":"Other Patch","kind":"nexus","modid":777,"fileid":55,"archive":"o.zip"}')}
        ctx_cls, c2 = type("Ctx", (), {"rules": {}}), []
        out_f1 = cpp.publish_candidates(ctx_cls(), self.CATALOGUE, rep_sc, [fomod], apply_fn=lambda *a, **k: c2.append(k))
        ae(([], [], [(777, 55)]), (c2, out_f1["selected"], [(i["modid"], i["fileid"]) for i in out_f1["needs_fomod_pin"]]))
        ctx_cls.rules = {"fomod_choices": {"777:55": {"option": 1}}}
        out_f2 = cpp.publish_candidates(ctx_cls(), self.CATALOGUE, rep_sc, [fomod], apply_fn=lambda *a, **k: c2.append(k))
        ae((1, []), (len(c2), out_f2["needs_fomod_pin"]))
        a = self.report(["Target.esp", "Other.esp"])
        b = self.report(["Target.esp", "Other.esp"])
        path = cpp.write_report(self.base / "profile", a)
        loaded = rjson(path)
        ae((json.dumps(b, sort_keys=True), "modops-compat-patches.json", a["counts"], 1, []),
                         (json.dumps(a, sort_keys=True), path.name, loaded["counts"], loaded["schema"], [p.name for p in path.parent.iterdir() if p.name != path.name]))
# P3-T12c-1: a patch file on the page of an installed mod is its own catalogue entry.
URL = "https://www.nexusmods.com/skyrimspecialedition/mods/52130"

class AdditionalFile(FakeMO2, unittest.TestCase):
    FILES = [_jl('{"fileId":100,"category":"MAIN","name":"Apothecary","version":"1.3.9"}'),
             _jl('{"fileId":200,"category":"OPTIONAL","name":"Apothecary - Rare Curios Patch","version":"1.0"}')]
    def info(self, files, contents):
        return {"name": "Apothecary", "author": "a", "version": "1.3.9", "updated": "2026-01-01", "adult": False,
                "metadata_complete": True, "description": "Anniversary Edition", "files": files, "contents": contents, "requirements": [], "translations": []}
    def setUp(self):
        super().setUp()
        self.main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100, plugins=["Apothecary.esp"], version="1.3.9", archive="Apothecary.zip")
        self.catalog([self.main])
        self.catalogue = modops.load_json(self.ctx.catalogue)
        self.ctx.size = 1500
    def screen(self, file_id, contents, **kw):
        meta = self.info(self.FILES, contents)
        return add.screen_one(f"{URL}?tab=files&file_id={file_id}", self.catalogue, nexus=lambda m: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, **kw)
    def test_screening_and_apply_rules(self):
        ain(self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"])["verdict"], ("ALREADY_INSTALLED", "UPDATE_AVAILABLE"))
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        e = row["entry"]
        ae(("ACCEPT", (52130, 200), True, True, ["Apothecary - Rare Curios Patch.esp"]),
                         (row["verdict"], (e["modid"], e["fileid"]), e["name"] != "Apothecary 1.3.9", "Rare Curios Patch" in e["name"], e["plugins"]))
        ae("ALREADY_INSTALLED", self.screen(100, ["Data/Apothecary.esp"], additional_file=True)["verdict"])
        dup = self.screen(200, ["Data/Apothecary.esp"], additional_file=True)
        ae(("REJECT", True), (dup["verdict"], "duplicate plugin" in " ".join(dup["reasons"])))
        row["url"], row["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
        res = add.apply_selected(self.ctx, self.catalogue, [row], selected_keys=[add.selection_key(row)])
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        ae((1, [(52130, 100), (52130, 200)], ["Apothecary 1.3.9"], len(entries), True),
                         (len(res["applied"]), sorted((x["modid"], x["fileid"]) for x in entries if x["modid"] == 52130),
                          next(x for x in entries if x.get("fileid") == 200)["patch_for"], len({x["name"].casefold() for x in entries}),
                          "file_id=200" in rtxt(self.ctx.downloads / "modops-nexus-click.html")))
        with self.assertRaisesRegex(modops.ModopsError, "duplicate Nexus modid/fileid"):  # another file of the page is welcome, the same one is not
            add.apply_selected(self.ctx, modops.load_json(self.ctx.catalogue), [row], selected_keys=[add.selection_key(row)])
    def test_two_patch_files_and_update_isolation(self):
        files = self.FILES + [_jl('{"fileId":300,"category":"OPTIONAL","name":"Apothecary - Wyrmstooth Patch","version":"1.0"}')]
        rows = []
        for fid, pl in ((200, "Rare.esp"), (300, "Wyrm.esp")):
            meta = self.info(files, ["Data/" + pl])
            r = add.screen_one(f"{URL}?file_id={fid}", self.catalogue, nexus=lambda m, meta=meta: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, additional_file=True)
            r["url"], r["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
            rows.append(r)
        keys = [add.selection_key(r) for r in rows]
        res = add.apply_selected(self.ctx, self.catalogue, rows, selected_keys=keys)
        page = rtxt(self.ctx.downloads / "modops-nexus-click.html")
        ae((2, 2, True, True), (len(set(keys)), len(res["applied"]), "file_id=200" in page, "file_id=300" in page))
        main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100, file_name="Apothecary", version="1.3.9")
        patch = self.entry("Apothecary - Rare Curios Patch 1.0", kind="nexus", modid=52130, fileid=200, file_name="Apothecary - Rare Curios Patch", version="1.0", patch_for=["Apothecary 1.3.9"])
        ufiles = [_jl('{"fileId":101,"name":"Apothecary","version":"2.0","category":"MAIN"}'),
                  _jl('{"fileId":200,"name":"Apothecary - Rare Curios Patch","version":"1.0","category":"OPTIONAL"}'),
                  _jl('{"fileId":150,"name":"Apothecary - Old Patch","version":"0.5","category":"OLD_VERSION"}')]
        names = {r["name"]: r for r in modops.detect_updates(self.ctx, [main, patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        ae((101, False), (names["Apothecary 1.3.9"]["fileid"], patch["name"] in names))
        ufiles.append(_jl('{"fileId":210,"name":"Apothecary - Rare Curios Patch","version":"1.1","category":"OPTIONAL"}'))
        names2 = {r["name"]: r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        ae(210, names2[patch["name"]]["fileid"])
        ae([], [r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles[:1], github_lookup=lambda r: "v0") if r["source"] == "nexus"])
# T12c-2: Alternate Perspective against Live Another Life (LOOT masterlist inc).
LAL = "Alternate Start - Live Another Life - SSE 4.2.6a"
NB = "New Beginnings - Live Another Life Extension SSE 1.3"
AP = "Alternate Perspective - Alternate Start"
EBQO = "Even Better Quest Objectives SE - EBQO SE 1.11.1"
LAL_PLUGINS = ("alternate start - live another life.esp", "alternate start -- new beginnings.esp")

def load(name): return rjson(ROOT / "config" / name)

class RealCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog, cls.rules = load("modlist-catalog.json"), load("modops-rules.json")
        cls.rows = {e["name"]: e for e in cls.catalog["entries"]}
    def test_catalogue_exclusivity_and_matching(self):
        at(
            (self.rows[AP]['enabled'] and self.rows[EBQO]['enabled'])
            and ('BetterQuestObjectives-AlternateStartPatch.esp' in self.rows[EBQO]['disabled_plugins'])
        )
        for name in (LAL, NB):
            r = self.rows[name]
            why = r.get("disabled_reason") or r["exclude_reason"]
            at(r["enabled"] is False and r["keep_installed"] is True and "inc" in why and "Alternate Perspective" in why)
        off = {LAL.casefold(), NB.casefold()}
        for row in self.catalog["entries"]:
            if row.get("enabled", True):
                af({p.casefold() for p in row.get("plugins", ())} & set(LAL_PLUGINS), row["name"])
                for key in ("requires", "dependencies", "patch_for"):
                    af(off & {str(x).casefold() for x in row.get(key, ())}, (row["name"], key))
        ae([], add.exclusive_conflicts(self.rules, self.catalog["entries"]))
        rows = [dict(e, **({"enabled": True} if e["name"] == LAL else {})) for e in self.catalog["entries"]]
        found = add.exclusive_conflicts(self.rules, rows)
        at([g for g, _, _ in found] == ["alternate-start"] and LAL in found[0][2] and AP in found[0][2] and "inc" in found[0][1])
        pair = [{"name": "AP fixes", "modid": 112709, "enabled": True}, {"name": "NB", "modid": 4939, "enabled": True}]
        ae(
            (([], 1), ("alternate-start", [AP]),),
            ((add.exclusive_conflicts(self.rules, pair), len(add.exclusive_conflicts(self.rules, [*pair, {"name": "AP", "modid": 50307, "enabled": True}]))),
             add._exclusive(self.catalog, self.rules, 272, name="Alternate Start - Live Another Life"),),
        )
        at(add._exclusive_hard(self.rules, "alternate-start", 272) and not add._exclusive_hard(self.rules, "weather", 272))
        ae((None, []), add._exclusive(self.catalog, self.rules, 50307, name=AP))
        self.assertIsNone(add._exclusive({"entries": [{"name": AP, "modid": 50307, "enabled": True}]}, self.rules, 4939, name="New Beginnings - Live Another Life Extension SSE")[0])

class GoPlanAndRequirements(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rules = load("modops-rules.json")
        self.ctx.rules = self.rules
        md(self.ctx.profile_dir)
    def catalogue(self, rows):
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": rows,
            "scale": _jl(
                '{"size":1000,"size_unit":500,"size_base":1000,"size_max":5000,"plugin_budget":{"soft_full":200,"hard'
                '_full":254,"reserve_full":10,"light":3800}}'
            )})
    def plugin_file(self, mod, name, masters=(), text=None):
        path = self.mp(mod) / name
        md(path.parent)
        payload = [group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E" + name[:3])), sub("FULL", z(text))]))] if text else []
        put(path, plugin_bytes(payload, masters=masters))
        return path
    def test_go_plan_pruning_snapshots_and_inactive_fill(self):
        self.ctx.command, self.ctx.size = "go", 1000
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus")])
        with self.assertRaisesRegex(modops.ModopsError, "exclusive group alternate-start"): modops.read_catalogue(self.ctx)
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True)])
        ae([AP], [e["name"] for e in modops.read_catalogue(self.ctx)])
        self.catalogue([self.entry("Base", plugins=["Base.esp"], category="2 UI, HUD, QoL", priority=0),
                        self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True, plugins=[LAL_PLUGINS[0]], category="2 UI, HUD, QoL", priority=1)])
        self.plugin_file("Base", "Base.esp")
        lal = self.plugin_file(LAL, LAL_PLUGINS[0])
        receipt = lal.parent / ".modops-install.json"
        put(receipt, "{}")
        self.plugin_file("ModOps - CHT Fill", "ModOps - CHT Fill - alternate start - live another life.esp", masters=(LAL_PLUGINS[0],))
        self.plugin_file("Base", "Needs LAL.esp", masters=(LAL_PLUGINS[0],))
        put(self.pf("modlist.txt"), f"+Base\n+{LAL}\n")
        put(self.pf("plugins.txt"), f"*Base.esp\n*{LAL_PLUGINS[0]}\n*Needs LAL.esp\n")
        sel = modops.read_catalogue(self.ctx)
        at(
            (["Base"]) == ([e["name"] for e in sel]) and (LAL) not in ([p.name for p in modops._prune_plan(self.ctx, sel, False)[1]["mods"]])
            and ([]) == ([p for p in modops.stale_owned_mods(self.ctx, sel) if p.name == LAL])
        )
        modops.write_profile(self.ctx, sel)
        ml = rtxt(self.pf("modlist.txt")).splitlines()
        pl = rtxt(self.pf("plugins.txt")).splitlines()
        at("-" + LAL in ml and "+" + LAL not in ml and "*" + LAL_PLUGINS[0] not in pl and "*Needs LAL.esp" not in pl and lal.is_file() and receipt.is_file())
        import shutil
        shutil.rmtree(self.mp(LAL))
        self.catalogue([self.entry("Base"), self.entry("Gone", enabled=False)])
        (self.mp('Gone')).mkdir()
        ae(["Gone"], [p.name for p in modops._prune_plan(self.ctx, modops.read_catalogue(self.ctx), False)[1]["mods"]])
        self.plugin_file("Active Mod", "Active.esp", text="Iron Sword")
        self.plugin_file("Disabled Start", LAL_PLUGINS[0], text="Start Sword")
        self.plugin_file("Other Mod", "Other.esp", text="Steel Sword")
        put(self.pf("modlist.txt"), "+Other Mod\n+Active Mod\n-Disabled Start\n")
        put(self.pf("plugins.txt"), "*Active.esp\n*Other.esp\n")
        res = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Start Sword": "起始劍", "Steel Sword": "鋼劍"},
                                self.base / "scratch" / tr.FILL_NAME, scan=tr.scan_profile(self.ctx))
        fnames = sorted(Path(f["path"]).name.casefold() for f in res["files"])
        at(len(fnames) == 2 and not any("live another life" in n for n in fnames) and any("active" in n for n in fnames) and any("other" in n for n in fnames))
    def test_requirements_audit_and_add_screening(self):
        self.ctx.command = "go"
        ap = self.entry(AP, kind="local", modid=50307)
        consumer = self.entry("NB Consumer", kind="local", requires=[NB])
        for keep in (True, False):
            (self.pf("modops-requirements-cache.json")).unlink(missing_ok=True)
            nb = self.entry(NB, kind="local", modid=4939, enabled=False, **({"keep_installed": True} if keep else {}))
            self.catalog([ap, nb, consumer])
            rows, rep = requirements.audit(self.ctx, adapter=mock.Mock())
            at((0) == (rep["summary"]["reenabled"]) and ("NB Consumer") not in ([r["name"] for r in rows]))
            if keep: self.assertIs(False, {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}[NB]["enabled"])
        (self.pf("modops-requirements-cache.json")).unlink(missing_ok=True)
        self.catalog([self.entry(NB, kind="local", modid=4939, enabled=False), consumer])
        ae(1, requirements.audit(self.ctx, adapter=mock.Mock())[1]["summary"]["reenabled"])
        self.catalog([self.entry(AP, kind="nexus", modid=50307)])
        cat = modops.load_json(self.ctx.catalogue)
        info = _jl(
            '{"name":"New Beginnings - Live Another Life Extension SSE","author":"A","version":"1.3","updated":"2'
            '026-11-10","adult":false,"metadata_complete":true,"description":"start extension","files":[{"fileId"'
            ':1,"category":"MAIN","name":"NB 1.3","version":"1.3"}],"contents":["Data/Alternate Start -- New Begi'
            'nnings.esp"],"requirements":[],"translations":[]}'
        )
        row = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/4939", cat, ctx=self.ctx, nexus=lambda _: info, rules=self.rules)
        at(
            ("REJECT") == (row["verdict"]) and ("alternate-start" in " ".join(row["reasons"]) and AP in " ".join(row["reasons"]))
            and ([]) == (add.exclusive_conflicts(self.rules, [*cat["entries"], {"name": "", "modid": 50307}]))
        )
        self.ctx.catalogue = ROOT / "config/modlist-catalog.json"
        for name in (NB, LAL):
            md(self.mp(name))
            put(self.mp(name) / ".modops-install.json", "{}")
        ae(([], []), ([p.name for p in modops._prune_plan(self.ctx, [], False)[1]["mods"] if p.name in (NB, LAL)],
                                    [p.name for p in modops.stale_owned_mods(self.ctx, []) if p.name in (NB, LAL)]))
