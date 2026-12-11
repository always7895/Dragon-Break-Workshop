"""P3 T12c compatibility patches, additional-file click pages and alternate-start exclusive group."""
import json, struct, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture, modops, modops_add as add, modops_bashtags as bt
import modops_compat_patches as cpp, modops_requirements as requirements, modops_translate as tr
import test_smoke_compat as _smoke
from fixture import FakeMO2
from _helpers import group, plugin_bytes, record, sub, z

# P3-T12c-1: compatibility patch report, version resource conditions and candidates.
PATCH_LINK = "Patch for Target: [Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)"

def plugin(path, description="", master=False, masters=()):
    text = description.encode() + b"\0" if description else b""
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800)
    for name in masters:
        raw = name.encode("cp1252") + b"\0"
        body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + bytes(8)
    if text: body += b"SNAM" + struct.pack("<H", len(text)) + text
    Path(path).write_bytes(b"TES4" + struct.pack("<IIIII", len(body), 1 if master else 0, 0, 0, 0) + body)

class Facts:
    def __init__(self, files=(), game=None): self.index, self.game_root = {f.casefold(): f for f in files}, game
    def files(self, path):
        norm = str(path).replace("\\", "/")
        return (Path(self.game_root) / norm[3:]).exists() if norm.startswith("../") else norm.casefold() in self.index
    def list_dir(self, directory): return [n for n in self.index if "/" not in n] if not directory else []
    def checksums(self, path): return 0xDEADBEEF

YAML = """\
plugins:
  - name: 'Target.esp'
    msg:
      - {type: say, content: 'Patch for {0}: {1}', subs: ['Target', '[Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)'], condition: 'active("Other.esp") and not active("Target - Other Patch.esp")'}
      - {type: warn, content: 'A compatibility patch is on the Target mod page.', condition: 'active("Other2.esp") and not active("Target - Other2 Patch.esp")'}
      - {type: say, content: 'Install the patch from somewhere without a link.', condition: 'active("Other3.esp") and not active("Target - Other3 Patch.esp")'}
      - {type: say, content: 'Compatibility patch needed for the new runtime.', condition: 'product_version("../SkyrimSE.exe", >=, "1.6.0.0")'}
      - {type: say, content: 'Compatibility patch needed for old runtime.', condition: 'product_version("../SkyrimSE.exe", ==, "1.5.97.0")'}
      - {type: say, content: 'Patch for the loader.', condition: 'version("../skse64_loader.exe", <, "2.0.20.0") and file("meshes/x.nif")'}
      - {type: say, content: 'Patch only for old Other.', condition: 'version("Other.esp", <, "2.0")'}
      - {type: say, content: 'A patch is described at [the page](https://www.nexusmods.com/skyrimspecialedition/mods/999/).', condition: 'active("Other4.esp")'}
      - {type: say, content: 'Patch needed when many.', condition: 'many_active("Many.*[.]esp")'}
  - name: 'Extra.esp'
    msg:
      - {type: say, content: 'Patch for a checksum.', condition: 'checksum("Other.esp", DEADBEEF)'}
      - {type: say, content: 'Patch when master.', condition: 'is_master("Master.esm")'}
  - name: 'Patch X.esp'
    req: ['Missing.esp']
    msg: [{type: say, content: 'Obsolete. Already included in Y.', condition: 'active("Y.esp")'}]
  - name: 'Plain.esp'
    inc: [{name: 'Clash.esp', display: 'Clash'}]
    req: ['Absent.esm']
    msg: [{type: error, content: 'Plain is incompatible with something.'}]
  - name: 'Unknowable.esp'
    tag: [{name: Names, condition: 'version("../nothing.exe", >, "1.0")'}]
    msg: [{type: say, content: 'Patch to look at.', condition: 'version("Unversioned.esp", <, "1.0")'}]
  - name: 'Scoped.esp'
    msg: [{type: say, content: 'Patch {0}.', subs: ['for Gone'], condition: 'active("Gone.esp") and not active("Gone Patch.esp")'}]
  - name: 'OpulentThievesGuild.esp'
    msg: [{type: say, content: 'You seem to be using ELFX, but you have not enabled a compatibility patch for it.', condition: 'active("EnhancedLightsandFX.esp") and not active("Embers XD.esp") and not active("Ragged Flagon.esp") and not active("Opulent Thieves Guild - ELFX Patch.esp")'}]
  - name: 'imp_helm_legend.esp'
    msg: [{type: say, content: 'You seem to be using USSEP, but you have not enabled a compatibility patch. A third party patch is available here: [Helmets](https://www.nexusmods.com/skyrimspecialedition/mods/12405/)', condition: 'active("USSEP.esp") and not active("imp_helm_USSEP.esp") and not active("WACCF.esp") and not active("Requiem.esp") and not active("ApothecaryAnniversaryUpdate.esp")'}]
"""

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="t12c1-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.game = self.base / "Game"
        (self.game / "Data").mkdir(parents=True)
    def put_exe(self, name, version):
        path = self.game / name
        path.write_bytes(_smoke.pe_dll(file_version=version))
        return path
    def report(self, order, files=(), catalogue=None, enabled=None, descriptions=None, masters=None, providers=None):
        visible = {name.casefold(): {"name": name, "path": self.base / name, "provider": (providers or {}).get(name)} for name in order}
        for name in order: plugin(self.base / name, (descriptions or {}).get(name, ""), master=name.endswith(".esm"), masters=(masters or {}).get(name, ()))
        return cpp.build_report(bt.Masterlist(bt.parse_yaml(YAML), "abc"), order, visible, cpp.make_context(order, visible, Facts(files, self.game), self.game), catalogue, enabled)

class CompatPatchesTests(Base):
    FILES = [{"fileId": 11, "name": "Main file", "category": "MAIN", "version": "1.0", "date": 5},
             {"fileId": 12, "name": "Target - Other Patch", "category": "OPTIONAL", "version": "1.0", "date": 6},
             {"fileId": 13, "name": "Target - Other Patch old", "category": "OLD_VERSION", "version": "0.9", "date": 4}]
    CATALOGUE = {"entries": [{"name": "Target Mod 1.0", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]},
                             {"name": "Other Patch Mod", "kind": "nexus", "modid": 9, "plugins": ["Target - Other3 Patch.esp"]}]}
    contents = staticmethod(lambda modid, fileid: {12: ["Data/Target - Other Patch.esp"], 11: ["Data/Target.esp"]}.get(fileid))

    def test_versions_conditions_and_removals(self):
        exe = self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        self.assertEqual(("1.5.97.0", "1.5.97.0"), (cpp.pe_version(exe), cpp.pe_product_version(exe)))
        exe.write_bytes(exe.read_bytes() + "ProductVersion".encode("utf-16-le") + bytes(4) + "1.6.1170.0".encode("utf-16-le") + bytes(2))
        self.assertEqual(("1.6.1170.0", "1.5.97.0"), (cpp.pe_product_version(exe), cpp.pe_version(exe)))
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        self.assertEqual("1.7.104.0", cpp.pe_version(exe))
        (self.game / "junk.exe").write_bytes(b"not a pe")
        (self.game / "plain.dll").write_bytes(_smoke.pe_dll())
        for p in (self.game / "absent.exe", self.game / "junk.exe", self.game / "plain.dll"): self.assertIsNone(cpp.pe_version(p))
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        plugin(self.base / "A.esp", "Version: 3.1")
        plugin(self.base / "B.esp", "")
        versions, product = cpp.make_versions({"a.esp": {"path": self.base / "A.esp"}, "b.esp": {"path": self.base / "B.esp"}}, Facts(), self.game)
        self.assertEqual(("1.5.97.0", "1.5.97.0", "3.1", "", None, None),
                         (versions("../SkyrimSE.exe"), product("../SkyrimSE.exe"), versions("A.esp"), versions("B.esp"), versions("../missing.exe"), product("A.esp")))
        run_case = lambda order, **kw: (rep := self.report(order, **kw), ({r["text"]: r for r in rep["rows"]}, rep))[1]
        rows, rep = run_case(["Target.esp"])
        self.assertTrue((rep["counts"]["unknown"], rep["unknown"]) == (0, []) and "Compatibility patch needed for old runtime." in rows and "Compatibility patch needed for the new runtime." not in rows)
        self.put_exe("SkyrimSE.exe", (1, 7, 104, 0))
        rows2, rep2 = run_case(["Target.esp"])
        self.assertTrue("Compatibility patch needed for the new runtime." in rows2 and "Compatibility patch needed for old runtime." not in rows2 and rep2["counts"]["unknown"] == 0)
        (self.game / "SkyrimSE.exe").write_bytes(b"junk")
        rows3, rep3 = run_case(["Target.esp"])
        self.assertTrue(rows3["Compatibility patch needed for the new runtime."]["state"] == "UNKNOWN" and rep3["counts"]["unknown"] >= 2)
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        self.assertTrue(PATCH_LINK in run_case(["Target.esp", "Other.esp"])[0] and PATCH_LINK not in run_case(["Target.esp", "Other.esp", "Target - Other Patch.esp"])[0])
        self.put_exe("skse64_loader.exe", (2, 0, 17, 0))
        self.assertTrue("Patch for the loader." in run_case(["Target.esp"], files=["meshes/x.nif"])[0] and "Patch for the loader." not in run_case(["Target.esp"], files=[])[0])
        self.put_exe("skse64_loader.exe", (2, 2, 6, 0))
        self.assertNotIn("Patch for the loader.", run_case(["Target.esp"], files=["meshes/x.nif"])[0])
        rows4, _ = run_case(["Target.esp", "Extra.esp", "Other.esp", "Many1.esp", "Many2.esp", "Master.esm"], files=["Other.esp"], descriptions={"Other.esp": "Version: 1.0"})
        for s in ("Patch for a checksum.", "Patch only for old Other.", "Patch needed when many.", "Patch when master."): self.assertIn(s, rows4)
        rows5, _ = run_case(["Target.esp", "Other.esp"], descriptions={"Other.esp": "Version: 3.0"})
        self.assertTrue("Patch only for old Other." not in rows5 and "Patch needed when many." not in rows5)
        rows6, rep6 = run_case(["Unknowable.esp", "Unversioned.esp"])
        rows7, rep7 = run_case(["Target.esp", "Extra.esp"])
        _, rep8 = run_case(["Plain.esp", "Clash.esp"])
        cls, inc = rep8["counts"]["by_class"], [r for r in rep8["rows"] if r["kind"] == "inc"][0]
        self.assertTrue("Patch to look at." in rows6 and rep6["counts"]["unknown"] == 0 and "Patch when master." not in rows7 and rep7["counts"]["unknown"] == 0)
        self.assertEqual((2, 1, True, "Clash.esp"), (cls["INCOMPATIBLE"], cls["MISSING_REQUIREMENT"], inc["both_active"], inc["incompatible_with"]))
        rep_r = self.report(["Patch X.esp", "Y.esp"])
        self.assertTrue({("Patch X.esp", "MASTERLIST_OBSOLETE"), ("Patch X.esp", "REQUIREMENT_MISSING")} <= {(r["plugin"], r["reason"]) for r in rep_r["removals"]}
                        and all(r["action"] == "REMOVE_REVIEW" for r in rep_r["removals"]))
        rep2_r = self.report(["Scoped.esp", "Gone Patch.esp"], masters={"Gone Patch.esp": ["Gone.esp"]})
        self.assertEqual(([("Gone Patch.esp", "Gone.esp")], [], []), ([(r["plugin"], r["master"]) for r in rep2_r["removals"] if r["reason"] == "MASTER_INACTIVE"],
                         [r for r in self.report(["Scoped.esp", "Gone.esp", "Gone Patch.esp"], masters={"Gone Patch.esp": ["Gone.esp"]})["removals"] if r["reason"] == "MASTER_INACTIVE"],
                         self.report(["Embers XD.esp"], masters={"Embers XD.esp": ["Missing.esp"]})["removals"]))
        rep3_r = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp"])
        rep4_r = self.report(["OpulentThievesGuild.esp", "EnhancedLightsandFX.esp", "Embers XD.esp"])
        rep5_r = self.report(["imp_helm_legend.esp", "USSEP.esp"])
        cand = [c for c in rep5_r["candidates"] if c["trigger_plugin"] == "imp_helm_legend.esp"][0]
        self.assertEqual((["Opulent Thieves Guild - ELFX Patch.esp"], [], [], [], ["imp_helm_USSEP.esp"], "imp_helm_USSEP.esp", 12405),
                         ([r for r in rep3_r["rows"] if r["plugin"] == "OpulentThievesGuild.esp"][0]["patch_plugins"], [r for r in rep4_r["rows"] if r["plugin"] == "OpulentThievesGuild.esp"],
                          rep4_r["removals"], self.report(["OpulentThievesGuild.esp", "Embers XD.esp"])["removals"],
                          [r for r in rep5_r["rows"] if r["plugin"] == "imp_helm_legend.esp"][0]["patch_plugins"], cand["file_hint"], cand["nexus_modid"]))
        cat = {"entries": [{"name": "zz overlay", "kind": "nexus", "modid": 1, "plugins": ["Plain.esp"]}, {"name": "Real Mod", "kind": "nexus", "modid": 2, "plugins": ["Plain.esp"]}]}
        self.assertEqual(({"Real Mod"}, {"Real Mod"}), ({r["mod"] for r in self.report(["Plain.esp"], catalogue=cat, providers={"Plain.esp": "Real Mod"})["rows"]}, {r["mod"] for r in self.report(["Plain.esp"], catalogue=cat)["rows"]}))
        cat2 = {"entries": [{"name": "Patch Mod", "kind": "nexus", "modid": 5, "patch_for": ["Target Mod"]}, {"name": "Kept Patch", "kind": "nexus", "modid": 6, "patch_for": ["Live Mod"]}]}
        self.assertEqual(["Patch Mod"], [r["plugin"] for r in self.report(["Target.esp"], catalogue=cat2, enabled=["Patch Mod", "Kept Patch", "Live Mod"])["removals"] if r["reason"] == "TARGET_NOT_ENABLED"])

    def test_candidates_resolve_publish_and_report(self):
        import modops
        self.put_exe("SkyrimSE.exe", (1, 5, 97, 0))
        candidates = lambda order: (rep := self.report(order, catalogue=self.CATALOGUE), ({tuple(c["patch_plugins"]): c for c in rep["candidates"]}, rep))[1]
        cands, _ = candidates(["Target.esp", "Other.esp"])
        i1 = cands[("Target - Other Patch.esp",)]
        i2 = candidates(["Target.esp", "Other2.esp"])[0][("Target - Other2 Patch.esp",)]
        i3 = candidates(["Target.esp", "Other3.esp"])[0][("Target - Other3 Patch.esp",)]
        self.assertEqual((777, "masterlist", "https://www.nexusmods.com/skyrimspecialedition/mods/777", "NEEDS_FILE", "Target - Other Patch.esp", ["Other.esp"], ["Target Mod 1.0"]),
                         (i1["nexus_modid"], i1["modid_source"], i1["nexus_url"], i1["status"], i1["file_hint"], i1["target_plugins"], i1["patch_for"]))
        self.assertTrue((i2["nexus_modid"], i2["status"], i2["catalogue_entries"]) == (4000, "NEEDS_FILE", []) and i2["modid_source"].startswith("catalogue:") and ("Target - Other Patch.esp",) not in candidates(["Target.esp", "Other.esp", "Target - Other Patch.esp"])[0])
        self.assertEqual((None, None, "Install the patch from somewhere without a link.", ["Other Patch Mod"], "COVERED_BY_CATALOGUE", "MASTERLIST_TEXT_ONLY"),
                         (i3["nexus_modid"], i3["nexus_url"], i3["masterlist_text"], i3["catalogue_entries"], i3["status"], [c for c in self.report(["Target.esp", "Other3.esp"])["candidates"] if c["patch_plugins"] == ["Target - Other3 Patch.esp"]][0]["status"]))
        cat = {"entries": [{"name": "zz - Overlay", "kind": "nexus", "modid": 1, "plugins": ["Target.esp"]}, {"name": "CHT - Target", "kind": "translation", "plugins": ["Target.esp"]},
                           {"name": "Target Mod (CHT) 1.0", "kind": "nexus", "modid": 3, "plugins": ["Target.esp"]}, {"name": "ModOps - CHT Lstring Repair", "kind": "generated", "plugins": ["Target.esp"]},
                           {"name": "Real Target 2.0", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]}]}
        for prov in ("zz - Overlay", "CHT - Target", "ModOps - CHT Lstring Repair"):
            rep = self.report(["Target.esp", "Other.esp"], catalogue=cat, providers={"Target.esp": prov})
            self.assertEqual((["Real Target 2.0"], {prov}), ([c for c in rep["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]["patch_for"], {r["mod"] for r in rep["rows"] if r["plugin"] == "Target.esp"}))
        rep_empty = self.report(["Target.esp", "Other.esp"], catalogue={"entries": [{"name": "CHT - Target", "kind": "translation", "plugins": ["Target.esp"]}]}, providers={"Target.esp": "ModOps - CHT Lstring Repair"})
        self.assertTrue(rep_empty["candidates"] and all(c["patch_for"] == [] for c in rep_empty["candidates"]))
        rep_pref = self.report(["Target.esp", "Other.esp"], catalogue={"entries": [{"name": "Target Mod", "kind": "nexus", "modid": 4000, "plugins": ["Target.esp"]}, {"name": "Other Mod", "kind": "nexus", "modid": 5, "plugins": ["Other.esp"]}]})
        self.assertEqual(["Other Mod"], [c for c in rep_pref["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0]["patch_for"])
        self.assertTrue(cpp._shares_stem("imp_helm_USSEP.esp", "imp_helm_legend.esp"))
        for a, b in (("imphelmx.esp", "imp_helm_legend.esp"), ("Imm.esp", "Immersive.esp"), ("ApothecaryAnniversaryUpdate.esp", "Apothecary.esp"), ("Immersive Foo.esp", "Other Mod.esp")): self.assertFalse(cpp._shares_stem(a, b))
        _, rep = candidates(["Target.esp", "Other.esp", "Other3.esp", "Other4.esp"])
        self.assertEqual([], cpp.add_urls(rep))
        calls = []
        cpp.resolve_files(rep, files=lambda m: (calls.append(m), self.FILES)[1], contents=self.contents)
        item, url = [c for c in rep["candidates"] if c["patch_plugins"] == ["Target - Other Patch.esp"]][0], "https://www.nexusmods.com/skyrimspecialedition/mods/777?tab=files&file_id=12"
        self.assertEqual((12, "Target - Other Patch", "MATCH", "PENDING_OWNER_CLICK", url, [url], [777], 1),
                         (item["file_id"], item["file_name"], item["file_check"], item["status"], item["nexus_url"], cpp.add_urls(rep), calls, rep["counts"]["candidates_by_status"]["PENDING_OWNER_CLICK"]))
        _, rep_url = candidates(["Target.esp", "Other4.esp"])
        only = cpp.url_only(rep_url)
        cpp.resolve_files(rep_url, files=lambda _m: self.FILES, contents=self.contents)
        self.assertEqual((["https://www.nexusmods.com/skyrimspecialedition/mods/999/"], 999, "MASTERLIST_URL_ONLY", []),
                         (only[0]["url_text"], only[0]["nexus_modid"], [c for c in rep_url["candidates"] if c["nexus_modid"] == 999][0]["status"], cpp.add_urls(rep_url)))
        hints, hub = ["Target - Other Patch.esp"], [{"fileId": 21, "name": "Patches hub", "category": "MAIN", "date": 1}, {"fileId": 22, "name": "Other stuff", "category": "OPTIONAL", "date": 2}]
        self.assertEqual((12, 21, (12, "NAME_ONLY"), (None, "NO_MATCH"), (None, "NO_MATCH")),
                         (cpp.choose_patch_file(777, hints, self.FILES, self.contents)[0]["fileId"], cpp.choose_patch_file(777, hints, hub, lambda _m, f: {21: ["Data/Target - Other Patch.esp"], 22: ["Data/x.esp"]}[f])[0]["fileId"],
                          (cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: None)[0]["fileId"], cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: None)[1]),
                          cpp.choose_patch_file(777, hints, self.FILES, lambda _m, _f: ["Data/Else.esp"]), cpp.choose_patch_file(777, hints, [], self.contents)))
        _, rep_err = candidates(["Target.esp", "Other.esp"])
        cpp.resolve_files(rep_err, files=lambda _m: (_ for _ in ()).throw(modops.ModopsError("offline")), contents=self.contents)
        item_err = [c for c in rep_err["candidates"] if c["patch_plugins"]][0]
        self.assertEqual(("NEEDS_FILE", "API_UNAVAILABLE", None), (item_err["status"], item_err["file_check"], item_err["file_id"]))
        _, rep_sc = candidates(["Target.esp", "Other.esp"])
        cpp.resolve_files(rep_sc, files=lambda _m: self.FILES, contents=self.contents)
        seen = {}
        results = cpp.screen_candidates(rep_sc, self.CATALOGUE, screen=lambda urls, cat, **kw: (seen.update(urls=urls, kw=kw), [{"url": urls[0], "verdict": "ACCEPT", "file_id": 12,
                                        "manifest": {"known": True, "plugins": ["Target - Other Patch.esp"]}, "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 12, "archive": "Other Patch-777-1.zip"}}])[1])
        entries = cpp.click_entries(rep_sc, results)
        page = self.base / "click.html"
        self.assertTrue(seen["kw"]["additional_file"] and len(seen["urls"]) == 1 and ([(e["name"], e["modid"], e["fileid"]) for e in entries], entries[0]["patch_for"], page) == ([("Other Patch", 777, 12)], ["Target Mod 1.0"], cpp.write_click_page(entries, page)))
        for tok in ("mods/777", "file_id=12", "never initiates a Nexus website download"): self.assertIn(tok, page.read_text(encoding="utf-8"))
        cpp.write_click_page([{"name": "More", "kind": "nexus", "modid": 12, "fileid": 3, "archive": "m.zip"}], page)
        self.assertTrue("mods/777" in page.read_text(encoding="utf-8") and "mods/12" in page.read_text(encoding="utf-8"))
        calls2, p2 = [], self.base / "page.html"
        out = cpp.publish_candidates(object(), self.CATALOGUE, rep_sc, [{"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "ACCEPT", "file_id": 55, "tier": 1500, "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55, "archive": "o.zip"}}],
                                     apply_fn=lambda _c, _cat, _r, **kw: (calls2.append(kw), {"applied": ["Other Patch"]})[1], page=p2)
        self.assertEqual((1, True, 1, str(p2), True), (len(calls2), calls2[0]["include_review"], len(calls2[0]["selected_keys"]), out["page"], p2.is_file()))
        mk = lambda plugins, known=True: {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "ACCEPT", "file_id": 55, "manifest": {"known": known, "plugins": plugins}, "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55, "archive": "o.zip"}}
        _, rep_pc = candidates(["Target.esp", "Other.esp"])
        good = cpp.prepare_rows(rep_pc, [mk(["Target - Other Patch.esp"])])[0]
        self.assertTrue((good["patch_check"], good["entry"]["patch_for"], cpp.prepare_rows(rep_pc, [mk(["Something Else.esp"])])[0]["patch_check"], cpp.prepare_rows(rep_pc, [mk([], known=False)])[0]["patch_check"],
                         cpp.click_entries(rep_pc, [mk(["Something Else.esp"])]), len(cpp.click_entries(rep_pc, [mk([], known=False)]))) == ("MATCH", ["Target Mod 1.0"], "MISMATCH", "UNVERIFIED", [], 1)
                        and "patch_for" not in mk([])["entry"])
        app_seen = []
        out_bad = cpp.publish_candidates(object(), self.CATALOGUE, rep_pc, [mk(["Something Else.esp"])], apply_fn=lambda _c, _cat, r, **kw: app_seen.append((r, kw)), page=self.base / "x.html")
        self.assertEqual(([], [], 777, ["Target - Other Patch.esp"]), (app_seen, out_bad["selected"], out_bad["mismatches"][0]["modid"], out_bad["mismatches"][0]["wanted"]))
        out_ok = cpp.publish_candidates(object(), self.CATALOGUE, rep_pc, [mk(["Target - Other Patch.esp"])], apply_fn=lambda _c, _cat, r, **kw: app_seen.append((r, kw)))
        self.assertEqual((["Target Mod 1.0"], []), (app_seen[0][0][0]["entry"]["patch_for"], out_ok["mismatches"]))
        fomod = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777?file_id=55", "verdict": "REVIEW", "file_id": 55, "manifest": {"known": True, "plugins": ["Target - Other Patch.esp"], "fomod": True}, "entry": {"name": "Other Patch", "kind": "nexus", "modid": 777, "fileid": 55, "archive": "o.zip"}}
        ctx_cls, c2 = type("Ctx", (), {"rules": {}}), []
        out_f1 = cpp.publish_candidates(ctx_cls(), self.CATALOGUE, rep_sc, [fomod], apply_fn=lambda *a, **k: c2.append(k), page=self.base / "p.html")
        self.assertEqual(([], [], None, [(777, 55)]), (c2, out_f1["selected"], out_f1["page"], [(i["modid"], i["fileid"]) for i in out_f1["needs_fomod_pin"]]))
        ctx_cls.rules = {"fomod_choices": {"777:55": {"option": 1}}}
        out_f2 = cpp.publish_candidates(ctx_cls(), self.CATALOGUE, rep_sc, [fomod], apply_fn=lambda *a, **k: c2.append(k), page=self.base / "p.html")
        self.assertEqual((1, [], []), (len(c2), out_f2["needs_fomod_pin"], cpp.click_entries(rep_sc, [{"url": "u", "verdict": "NEEDS_CHOICE", "entry": None}, {"url": "v", "verdict": "REJECT", "entry": {"modid": 1, "fileid": 2, "name": "x"}}])))
        a, b = self.report(["Target.esp", "Other.esp"]), self.report(["Target.esp", "Other.esp"])
        path = cpp.write_report(self.base / "profile", a)
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((json.dumps(b, sort_keys=True), "modops-compat-patches.json", a["counts"], 1, []),
                         (json.dumps(a, sort_keys=True), path.name, loaded["counts"], loaded["schema"], [p.name for p in path.parent.iterdir() if p.name != path.name]))

# P3-T12c-1: a patch file on the page of an installed mod is its own catalogue entry.
URL = "https://www.nexusmods.com/skyrimspecialedition/mods/52130"

class AdditionalFile(FakeMO2, unittest.TestCase):
    FILES = [{"fileId": 100, "category": "MAIN", "name": "Apothecary", "version": "1.3.9"},
             {"fileId": 200, "category": "OPTIONAL", "name": "Apothecary - Rare Curios Patch", "version": "1.0"}]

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
        self.assertIn(self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"])["verdict"], ("ALREADY_INSTALLED", "UPDATE_AVAILABLE"))
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        e = row["entry"]
        self.assertEqual(("ACCEPT", (52130, 200), True, True, ["Apothecary - Rare Curios Patch.esp"], None),
                         (row["verdict"], (e["modid"], e["fileid"]), e["name"] != "Apothecary 1.3.9", "Rare Curios Patch" in e["name"], e["plugins"], row["translation_row"]))
        self.assertEqual("ALREADY_INSTALLED", self.screen(100, ["Data/Apothecary.esp"], additional_file=True)["verdict"])
        dup = self.screen(200, ["Data/Apothecary.esp"], additional_file=True)
        self.assertEqual(("REJECT", True), (dup["verdict"], "duplicate plugin" in " ".join(dup["reasons"])))
        bad = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        bad["url"] = URL
        with self.assertRaisesRegex(modops.ModopsError, "duplicate or already installed"):
            add.apply_selected(self.ctx, self.catalogue, [bad], selected_keys=[add.selection_key(bad)])
        row["url"], row["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
        res = add.apply_selected(self.ctx, self.catalogue, [row], selected_keys=[add.selection_key(row)])
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertEqual((1, [(52130, 100), (52130, 200)], ["Apothecary 1.3.9"], len(entries), True),
                         (len(res["applied"]), sorted((x["modid"], x["fileid"]) for x in entries if x["modid"] == 52130),
                          next(x for x in entries if x.get("fileid") == 200)["patch_for"], len({x["name"].casefold() for x in entries}),
                          "file_id=200" in (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")))

    def test_two_patch_files_and_update_isolation(self):
        files = self.FILES + [{"fileId": 300, "category": "OPTIONAL", "name": "Apothecary - Wyrmstooth Patch", "version": "1.0"}]
        rows = []
        for fid, pl in ((200, "Rare.esp"), (300, "Wyrm.esp")):
            meta = self.info(files, ["Data/" + pl])
            r = add.screen_one(f"{URL}?file_id={fid}", self.catalogue, nexus=lambda m, meta=meta: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, additional_file=True)
            r["url"], r["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
            rows.append(r)
        keys = [add.selection_key(r) for r in rows]
        res = add.apply_selected(self.ctx, self.catalogue, rows, selected_keys=keys)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertEqual((2, 2, True, True), (len(set(keys)), len(res["applied"]), "file_id=200" in page, "file_id=300" in page))
        main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100, file_name="Apothecary", version="1.3.9")
        patch = self.entry("Apothecary - Rare Curios Patch 1.0", kind="nexus", modid=52130, fileid=200, file_name="Apothecary - Rare Curios Patch", version="1.0", patch_for=["Apothecary 1.3.9"])
        ufiles = [{"fileId": 101, "name": "Apothecary", "version": "2.0", "category": "MAIN"},
                  {"fileId": 200, "name": "Apothecary - Rare Curios Patch", "version": "1.0", "category": "OPTIONAL"},
                  {"fileId": 150, "name": "Apothecary - Old Patch", "version": "0.5", "category": "OLD_VERSION"}]
        names = {r["name"]: r for r in modops.detect_updates(self.ctx, [main, patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        self.assertEqual((101, False), (names["Apothecary 1.3.9"]["fileid"], patch["name"] in names))
        ufiles.append({"fileId": 210, "name": "Apothecary - Rare Curios Patch", "version": "1.1", "category": "OPTIONAL"})
        names2 = {r["name"]: r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        self.assertEqual(210, names2[patch["name"]]["fileid"])
        self.assertEqual([], [r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles[:1], github_lookup=lambda r: "v0") if r["source"] == "nexus"])

# T12c-2: Alternate Perspective against Live Another Life (LOOT masterlist inc).
LAL = "Alternate Start - Live Another Life - SSE 4.2.6a"
NB = "New Beginnings - Live Another Life Extension SSE 1.3"
AP = "Alternate Perspective - Alternate Start"
EBQO = "Even Better Quest Objectives SE - EBQO SE 1.11.1"
LAL_PLUGINS = ("alternate start - live another life.esp", "alternate start -- new beginnings.esp")

def load(name):
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))

class RealCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog, cls.rules = load("modlist-catalog.json"), load("modops-rules.json")
        cls.rows = {e["name"]: e for e in cls.catalog["entries"]}
    def test_catalogue_exclusivity_and_matching(self):
        self.assertTrue(self.rows[AP]["enabled"] and self.rows[EBQO]["enabled"])
        self.assertIn("BetterQuestObjectives-AlternateStartPatch.esp", self.rows[EBQO]["disabled_plugins"])
        for name in (LAL, NB):
            r = self.rows[name]
            self.assertTrue(r["enabled"] is False and r["keep_installed"] is True and "inc" in r["disabled_reason"] and "Alternate Perspective" in r["disabled_reason"])
        off = {LAL.casefold(), NB.casefold()}
        for row in self.catalog["entries"]:
            if row.get("enabled", True):
                self.assertFalse({p.casefold() for p in row.get("plugins", ())} & set(LAL_PLUGINS), row["name"])
                for key in ("requires", "dependencies", "patch_for"):
                    self.assertFalse(off & {str(x).casefold() for x in row.get(key, ())}, (row["name"], key))
        self.assertEqual([], add.exclusive_conflicts(self.rules, self.catalog["entries"]))
        rows = [dict(e, **({"enabled": True} if e["name"] == LAL else {})) for e in self.catalog["entries"]]
        found = add.exclusive_conflicts(self.rules, rows)
        self.assertTrue([g for g, _, _ in found] == ["alternate-start"] and LAL in found[0][2] and AP in found[0][2] and "inc" in found[0][1])
        pair = [{"name": "AP fixes", "modid": 112709, "enabled": True}, {"name": "NB", "modid": 4939, "enabled": True}]
        self.assertEqual(([], 1), (add.exclusive_conflicts(self.rules, pair), len(add.exclusive_conflicts(self.rules, [*pair, {"name": "AP", "modid": 50307, "enabled": True}]))))
        self.assertEqual(("alternate-start", [AP]), add._exclusive(self.catalog, self.rules, 272, name="Alternate Start - Live Another Life"))
        self.assertTrue(add._exclusive_hard(self.rules, "alternate-start", 272) and not add._exclusive_hard(self.rules, "weather", 272))
        self.assertEqual((None, []), add._exclusive(self.catalog, self.rules, 50307, name=AP))
        self.assertIsNone(add._exclusive({"entries": [{"name": AP, "modid": 50307, "enabled": True}]}, self.rules, 4939, name="New Beginnings - Live Another Life Extension SSE")[0])

class GoPlanAndRequirements(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rules = load("modops-rules.json")
        self.ctx.rules = self.rules
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def catalogue(self, rows):
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": rows,
            "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 10000,
                      "plugin_budget": {"soft_full": 200, "hard_full": 254, "reserve_full": 10, "light": 3800}}})
    def plugin_file(self, mod, name, masters=(), text=None):
        path = self.mo2 / "mods" / mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E" + name[:3])), sub("FULL", z(text))]))] if text else []
        path.write_bytes(plugin_bytes(payload, masters=masters))
        return path

    def test_go_plan_pruning_snapshots_and_inactive_fill(self):
        self.ctx.command, self.ctx.size = "go", 1000
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus")])
        with self.assertRaisesRegex(modops.ModopsError, "exclusive group alternate-start"):
            modops.read_catalogue(self.ctx)
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True)])
        self.assertEqual([AP], [e["name"] for e in modops.read_catalogue(self.ctx)])
        self.catalogue([self.entry("Base", plugins=["Base.esp"], category="2 UI, HUD, QoL", priority=0),
                        self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True, plugins=[LAL_PLUGINS[0]], category="2 UI, HUD, QoL", priority=1)])
        self.plugin_file("Base", "Base.esp")
        lal = self.plugin_file(LAL, LAL_PLUGINS[0])
        receipt = lal.parent / ".modops-install.json"
        receipt.write_text("{}", encoding="utf-8")
        self.plugin_file("ModOps - CHT Fill", "ModOps - CHT Fill - alternate start - live another life.esp", masters=(LAL_PLUGINS[0],))
        self.plugin_file("Base", "Needs LAL.esp", masters=(LAL_PLUGINS[0],))
        (self.ctx.profile_dir / "modlist.txt").write_text(f"+Base\n+{LAL}\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(f"*Base.esp\n*{LAL_PLUGINS[0]}\n*Needs LAL.esp\n", encoding="utf-8")
        sel = modops.read_catalogue(self.ctx)
        self.assertEqual(["Base"], [e["name"] for e in sel])
        self.assertNotIn(LAL, [p.name for p in modops._prune_plan(self.ctx, sel, False)[2]["mods"]])
        self.assertEqual([], [p for p in modops.stale_owned_mods(self.ctx, sel) if p.name == LAL])
        modops.write_profile(self.ctx, sel)
        ml = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        pl = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-" + LAL in ml and "+" + LAL not in ml and "*" + LAL_PLUGINS[0] not in pl and "*Needs LAL.esp" not in pl and lal.is_file() and receipt.is_file())
        import shutil
        shutil.rmtree(self.mo2 / "mods" / LAL)
        self.catalogue([self.entry("Base"), self.entry("Gone", enabled=False)])
        (self.mo2 / "mods/Gone").mkdir()
        self.assertEqual(["Gone"], [p.name for p in modops._prune_plan(self.ctx, modops.read_catalogue(self.ctx), False)[2]["mods"]])
        txt = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        go = txt[txt.index("def run_go("):]
        snap = go.index("snap=snapshot(ctx,mods=touched")
        self.assertTrue(snap < go.index("write_profile(ctx,entries)") and snap < go.index("retire_stale_owned_mods(ctx, stale_owned)"))
        self.assertIn("include_profile=True", txt[txt.index("def snapshot("):][:120])
        self.plugin_file("Active Mod", "Active.esp", text="Iron Sword")
        self.plugin_file("Disabled Start", LAL_PLUGINS[0], text="Start Sword")
        self.plugin_file("Other Mod", "Other.esp", text="Steel Sword")
        (self.ctx.profile_dir / "modlist.txt").write_text("+Other Mod\n+Active Mod\n-Disabled Start\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Active.esp\n*Other.esp\n", encoding="utf-8")
        res = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Start Sword": "起始劍", "Steel Sword": "鋼劍"},
                                self.base / "scratch" / tr.FILL_NAME, scan=tr.scan_profile(self.ctx))
        fnames = sorted(Path(f["path"]).name.casefold() for f in res["files"])
        self.assertTrue(len(fnames) == 2 and not any("live another life" in n for n in fnames) and any("active" in n for n in fnames) and any("other" in n for n in fnames))

    def test_requirements_audit_and_add_screening(self):
        self.ctx.command = "go"
        ap = self.entry(AP, kind="local", modid=50307)
        consumer = self.entry("NB Consumer", kind="local", requires=[NB])
        for keep in (True, False):
            (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
            nb = self.entry(NB, kind="local", modid=4939, enabled=False, **({"keep_installed": True} if keep else {}))
            self.catalog([ap, nb, consumer])
            rows, rep = requirements.audit(self.ctx, adapter=mock.Mock())
            self.assertEqual(0, rep["summary"]["reenabled"])
            self.assertNotIn("NB Consumer", [r["name"] for r in rows])
            if keep:
                self.assertIs(False, {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}[NB]["enabled"])
        (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
        self.catalog([self.entry(NB, kind="local", modid=4939, enabled=False), consumer])
        self.assertEqual(1, requirements.audit(self.ctx, adapter=mock.Mock())[1]["summary"]["reenabled"])
        self.catalog([self.entry(AP, kind="nexus", modid=50307)])
        cat = modops.load_json(self.ctx.catalogue)
        info = {"name": "New Beginnings - Live Another Life Extension SSE", "author": "A", "version": "1.3", "updated": "2026-11-10",
                "adult": False, "metadata_complete": True, "description": "start extension",
                "files": [{"fileId": 1, "category": "MAIN", "name": "NB 1.3", "version": "1.3"}],
                "contents": ["Data/Alternate Start -- New Beginnings.esp"], "requirements": [], "translations": []}
        row = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/4939", cat, ctx=self.ctx, nexus=lambda _: info, rules=self.rules)
        self.assertEqual("REJECT", row["verdict"])
        self.assertTrue("alternate-start" in " ".join(row["reasons"]) and AP in " ".join(row["reasons"]))
        self.assertEqual((("alternate-start", [AP]), (None, [])),
                         (add.hard_opposite(self.rules, cat["entries"], 4939), add.hard_opposite(self.rules, cat["entries"], 50307)))
        self.ctx.catalogue = ROOT / "config/modlist-catalog.json"
        for name in (NB, LAL):
            (self.mo2 / "mods" / name).mkdir(parents=True, exist_ok=True)
            (self.mo2 / "mods" / name / ".modops-install.json").write_text("{}", encoding="utf-8")
        self.assertEqual(([], []), ([p.name for p in modops._prune_plan(self.ctx, [], False)[2]["mods"] if p.name in (NB, LAL)],
                                    [p.name for p in modops.stale_owned_mods(self.ctx, []) if p.name in (NB, LAL)]))
