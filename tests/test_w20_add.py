"""W3-ADD: one input, one Chinese answer, one token; offline."""
import contextlib, io, json, random, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, zip_file
from test_m5c_scale_renewal_desc import esp
import modops_add as add

URL, KEYS = "https://www.nexusmods.com/skyrimspecialedition/mods/", {"kind", "verdict", "title", "zh", "replaces", "adds", "clicks", "disk_mb", "vram_mb", "new_game", "minutes", "token"}
NEW, OLD = 1_798_000_000, 1_600_000_000  # after and before the runtime of the list came out

class AddCard(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pages, self.files, self.said, self.rocks = {}, {}, {}, [f"textures/rocks/{c}.dds" for c in "abc"]
        self.page(888, "Fancy Rocks", self.rocks)
        self.here = {}
        self.enterContext(mock.patch("modops_sources._dl_index", side_effect=lambda _c, want=(): {"by_id": {k: p for k, p in self.here.items() if k[0] in want}, "by_mod": {}, "by_name": {}}))
        self.catalog([])
    def page(self, mid, name, paths, **kw):
        row = {"fileId": mid + 1000, "category": "MAIN", "name": kw.pop("file", name), "version": "1.2", "date": kw.pop("date", NEW), "sizeInBytes": 5_000_000}
        self.pages[mid] = {"name": name, "version": "1.2", "files": [row, *kw.pop("more", ())], "requirements": [], "metadata_complete": True, "summary": "", "description": "", "nexus_category": "Models and Textures", **kw}
        self.files[mid + 1000] = [{"filePath": p, "fileSize": "4000000"} for p in paths]
    def check(self, text=URL + "888", **kw):
        sources = {"nexus": self.pages.__getitem__, "contents": lambda _m, f: self.files.get(f), "opinion": lambda *_: self.said, "search": lambda t: [{"modId": m, "name": p["name"]} for m, p in self.pages.items() if t.lower() in p["name"].lower()], **kw}
        with contextlib.redirect_stdout(io.StringIO()): return add.check(self.ctx, modops.load_json(self.ctx.catalogue), text, **sources)
    def installed(self, name, mid, files=(), **kw):
        for f in files: (p := self.mo2 / "mods" / name / f).parent.mkdir(parents=True, exist_ok=True), p.write_bytes(b"x")
        return self.entry(name, kind="nexus", modid=mid, fileid=mid + 1000, **kw)

    def test_verdicts_from_facts(self):
        dll = ["SKSE/Plugins/New.dll"]
        need = lambda mid, **kw: {"requirements": [{"modId": str(mid), "modName": f"Mod {mid}", **kw}]}
        self.page(700, "Fancy Rocks Base", ["textures/z.dds"])
        cases = [  # name, paths, page fields, catalogue, verdict kind, words of the answer
            ("Fancy Rocks", None, {}, [], "fits", "可以接著現在的存檔玩"),
            ("Fancy Rocks", None, {}, [self.installed("Rocks", 888)], "have", "Rocks"),
            ("Bridges", ["Bridges.esp"], {}, [self.installed("Same", 7, plugins=["Bridges.esp"])], "have", "Same"), ("Bridges", ["Bridges.esp"], {}, [self.entry("CHT overlay", kind="translation", plugins=["Bridges.esp"])], "fits", ""),
            ("Bridges", ["Bridges.esp", "Lights.esp", "Shared.esp"], {}, [self.installed("Resources", 7, plugins=["Shared.esp"])], "fits", ""),
            ("Fancy Rocks", None, {}, [self.installed("Rocks", 888, enabled=False, exclude_reason="PURPLE_MISSING_TEXTURE:4")], "no", "紫色"),
            ("Fancy Rocks", None, {"file": "newer"}, [{**self.installed("Rocks", 888, enabled=False, exclude_reason="PURPLE_MISSING_TEXTURE:4"), "fileid": 5}], "fits", ""),
            ("Fancy Rocks", None, {}, [self.installed("Rocks", 888, enabled=False, exclude_reason="每個檔案都被優先順序較高的模組取代（主要是「Big Rocks」）")], "better", "Big Rocks"),
            ("Fancy Rocks - Spanish", None, {"summary": "translation"}, [], "no", "其他語言"),
            ("Hands", None, {"summary": "Full body in VR"}, [], "no", "VR"), ("Hands", None, {"nexus_category": "VR"}, [], "no", "VR"), ("Hands (Supports VR)", None, {}, [], "fits", ""),
            ("Tool", ["tool.exe", "readme.txt"], {}, [], "no", "外部工具"),
            ("Native", dll, {"date": OLD}, [], "no", "1.7.104"),
            ("Native", dll, {"date": OLD, "summary": "works on 1.7.104"}, [], "fits", ""),
            ("Native", dll, {}, [], "fits", "下載後才能驗證"),
            ("Native", dll, {}, [self.installed("Same", 7, dll)], "have", "Same"), ("Camp", [*dll, "Camp.esp"], {"date": OLD}, [self.installed("Same", 7, dll)], "fits", ""),
            ("Ordinator - Perks of Skyrim", ["O.esp"], {}, [self.installed("Vokrii 3.9", 7, plugins=["V.esp"])], "replaces", "新遊戲"),
            ("Ordinator - Perks of Skyrim", ["O.esp"], {}, [self.installed("Vokrii 3.9", 7), *(self.installed(f"Needs {n}", 20 + n, requires=["Vokrii 3.9"]) for n in range(5))], "better", "5 個模組"),
            ("BHUNP body replacer", None, {"nexus_category": "Body, Face, and Hair"}, [self.installed("CBBE 3BA", 30174)], "better", "CBBE 3BA"),
            ("Kimono for the body replacer", None, {}, [self.installed("CBBE 3BA", 30174)], "fits", ""),
            ("Japanese Kimono", None, {}, [], "fits", ""),
            ("Azurite III 2.0", None, {}, [self.entry("Azurite III")], "have", "Azurite III"),
            ("Fancy Rocks patch", None, need(700), [], "no", "附加檔"),
            ("Fancy Trees", None, need(700), [], "fits", "Fancy Rocks Base"), ("Fancy Trees", None, need(700, notes="Optional, for the patch"), [], "fits", ""),
            ("Fancy Trees", None, need(700), [self.installed("Base", 700, enabled=False, exclude_reason="x")], "no", "Base"),
        ]
        self.ctx.rules = {"exclusive_groups": [{"group": "body", "modids": [30174], "match_words": "body replacer"}]}
        for name, paths, extra, entries, kind, words in cases:
            with self.subTest(name=name, kind=kind, words=words):
                self.page(888, name, paths or self.rocks, **extra)
                card, plan = self.catalog(entries) or self.check()
                self.assertEqual(KEYS, set(card))
                self.assertEqual(kind, card["kind"], card)
                self.assertIn(words, card["verdict"] + "".join(card["zh"]))
                self.assertTrue(2 <= len(card["zh"]) <= 4 and all(add.CJK.search(s) for s in card["zh"]), card["zh"])
                self.assertEqual(kind in ("fits", "replaces", "patched"), bool(plan["rows"]))
                if name == "Camp": self.assertEqual(dll, plan["rows"][0]["entry"]["exclude_files"])
                self.assertEqual(card["new_game"], bool(plan["rows"] and plan["rows"][0]["entry"].get("new_game")))
                with mock.patch.object(self.ctx, "lang", "en"): english = self.check()[0]
                self.assertEqual((kind, False), (english["kind"], bool(add.CJK.search(json.dumps([english["verdict"], english["zh"]], ensure_ascii=False)))), english)

    def archive(self, mid, files):
        """The page's main file lies in the download folder."""
        path = self.ctx.downloads / f"m{mid}.zip"
        zip_file(path, files)
        self.here[(mid, mid + 1000)] = path

    def test_a_mod_the_page_forbids_leaves_the_list(self):
        page = """It fixes a crash with Good Friend. No conflict with Other Friend.<br />Good Friend works.<br />If any of them is installed, the game shows a message and closes until you disable it:<br />
            [list]<br />[*][url=https://www.nexusmods.com/skyrimspecialedition/mods/77]Old name[/url][/*]<br />[/list]Do not use it together with Loud Thunder. Quiet Rain is here to stay."""
        self.page(888, "Baked", self.rocks, description=page)
        self.catalog([self.installed(n, m) for n, m in (("Aurora 1.0", 77), ("Good Friend", 78), ("Other Friend 2.0", 79), ("Loud Thunder 1.2", 80), ("Quiet Rain", 81))])
        self.said = {"forbids": ["Quiet Rain"]}  # the model reads what the pattern cannot
        card = self.check()[0]
        self.assertEqual(("replaces", ["Aurora 1.0", "Loud Thunder 1.2", "Quiet Rain"]), (card["kind"], card["replaces"]))
        self.assertIn("頁面寫明", card["zh"][1])

    def test_a_shared_resource_plugin_stays_with_the_mod_that_has_it(self):
        self.page(888, "Bridges", ["Bridges.esp", "Lights.esp", "Shared.esp"])
        self.catalog([self.installed("Resources", 7, plugins=["Shared.esp"])])
        entry = self.check()[1]["rows"][0]["entry"]
        self.assertEqual((["Bridges.esp", "Lights.esp"], ["Resources"]), (entry["plugins"], entry["requires"]))
    def test_budget_counts_chosen_plugins_and_mods_that_wait(self):
        option = lambda n: f'<plugin name="{n}"><description/><files><file source="{n}/{n}.esp" destination="{n}.esp"/></files><typeDescriptor><type name="{"Recommended" if n == "A" else "Optional"}"/></typeDescriptor></plugin>'
        config = f'<config><moduleName>x</moduleName><installSteps order="Explicit"><installStep name="s"><optionalFileGroups order="Explicit"><group name="g" type="SelectExactlyOne"><plugins order="Explicit">{"".join(map(option, "ABCD"))}</plugins></group></optionalFileGroups></installStep></installSteps></config>'
        self.archive(888, {"fomod/ModuleConfig.xml": config.encode(), **{f"{n}/{n}.esp": esp((), flags=0x200 * (n == "A")) for n in "ABCD"}})
        self.page(888, "Choice", [f"{n}/{n}.esp" for n in "ABCD"])
        limit = {"measured_full": 243, "recorded_full": 0, "recorded_light": 0, "measured_plugin_classes": [{"plugin": f"P{n}.esp", "light": False} for n in range(243)]}
        modops.write_json(self.ctx.profile_dir / "modops-capacity.json", {"budget_measurement": limit})
        self.catalog([])
        card, plan = self.check()
        self.assertEqual(("fits", 243, 1, ["A.esp"]), (card["kind"], plan["plugins"]["full"], plan["plugins"]["light"], plan["rows"][0]["entry"]["plugins"]))
        waiting = [self.entry("Taken", kind="nexus", modid=5, fileid=6, plugins=["W1.esp", "W2.esp"], light=False)]
        self.catalog(waiting)
        self.assertIn("245 個（上限 244）", self.check()[0]["verdict"])
        modops.write_json(self.ctx.profile_dir / add.STATE, {"pending": [{"names": ["Taken"], "before": [], "lights": {"W1.esp": True}}]})
        self.assertEqual(("fits", 244, 2), ((r := self.check())[0]["kind"], r[1]["plugins"]["full"], r[1]["plugins"]["light"]))

    def test_old_refusals_end_when_the_partner_is_there_and_waiting_archives_are_compared(self):
        self.page(700, "Fancy Base", ["textures/z.dds"])
        ask = lambda *names: {"requirements": [{"modId": str(m), "modName": n} for m, n in names]}
        self.page(888, "Fancy LOD patch", self.rocks, **ask((700, "Fancy Base"), (701, "VR Address Library for SKSEVR")))
        row = self.installed("Old", 888, enabled=False, exclude_reason="ORPHAN_ASSET: base missing")
        self.catalog([row])
        self.assertEqual("no", self.check()[0]["kind"])
        self.catalog([row, self.installed("Fancy Base", 700, ["textures/z.dds"])])
        self.assertEqual(("fits", 1), ((c := self.check()[0])["kind"], len(c["adds"])))
        self.archive(700, {"textures/rocks/A.dds": b"x"})
        self.catalog([row, self.entry("Fancy Base 1.2", kind="nexus", modid=700, fileid=1700)])  # taken in, not installed yet
        self.assertIn("1 個相同檔案", "".join(self.check()[0]["zh"]))
        self.catalog([row])
        self.assertEqual(["Fancy LOD patch 1.2", "Fancy Base 1.2"], [a["name"] for a in self.check()[0]["adds"]])
        purple = self.installed("Meshes", 702, enabled=False, exclude_reason="PURPLE_MISSING_TEXTURE:521")
        self.page(702, "Meshes", ["meshes/a.nif"]), self.page(888, "Grass", self.rocks, **ask((702, "Meshes")))
        self.catalog([purple])
        self.assertEqual("no", self.check()[0]["kind"])
        self.archive(702, {"meshes/a.nif": b"x"})
        card, plan = self.check()
        self.assertEqual(("fits", ["Meshes"]), (card["kind"], plan["drop"]))

    def test_files_decide_same_job_and_pbr_and_the_models_only_what_is_open(self):
        self.catalog([self.installed("Twin", 7, self.rocks)])
        self.assertEqual(("replaces", ["Twin"]), ((c := self.check()[0])["kind"], c["replaces"]))
        self.catalog([self.installed("Pack", 8, self.rocks + [f"meshes/{n}.nif" for n in range(9)])])
        self.assertEqual(("fits", True), ((c := self.check()[0])["kind"], any("3 個相同檔案" in s for s in c["zh"])))
        self.catalog([self.installed("PBR Rocks", 9, [f"textures/pbr/rocks/{c}.dds" for c in "abc"])])
        self.assertEqual("有更好的選擇：PBR Rocks", self.check()[0]["verdict"])
        self.catalog([self.installed("Other", 7)])
        for better, kind in (("new", "replaces"), ("installed", "better")):
            self.said = {"what": "換掉石頭的材質。", "same": "Other", "better": better}
            self.assertEqual((kind, "換掉石頭的材質。"), ((c := self.check()[0])["kind"], c["zh"][0]))

    def test_overlap_equals_a_plain_comparison(self):
        rng, pool = random.Random(20), [f"{a}/{b}/{c}.dds" for a in ("textures", "meshes") for b in ("x", "y", "y/z") for c in range(6)]
        for name, files in (mods := {f"M{n}": set(rng.sample(pool, rng.randrange(len(pool)))) for n in range(12)}).items(): self.installed(name, 1, [f.replace("textures", "Textures") for f in files])
        for _ in range(20):
            mine = rng.sample(pool, rng.randrange(1, len(pool)))
            self.assertEqual({m: fs & set(mine) for m, fs in mods.items() if fs & set(mine)}, add.overlaps(self.mo2 / "mods", mods, mine))

    def test_every_way_to_name_a_mod_and_the_save_note(self):
        with mock.patch("modops_saves.add_note", side_effect=lambda _c, new: "WAIT" if new else ""):
            self.assertEqual([False, True], ["WAIT" in self.check(nexus=lambda m, d=d: {**self.pages[m], "description": d})[0]["zh"][-1] for d in ("No new game needed", "Requires a new game")])
        for text in (URL + "888", URL + "888?tab=files", URL + "888?tab=description#x", "nexusmods.com/skyrimspecialedition/mods/888/", "https://www.nexusmods.com/games/skyrimspecialedition/mods/888", "nxm://skyrimspecialedition/mods/888/files/1888?key=SECRET", '"Fancy Rocks"'):
            card, plan = self.check(text)
            self.assertEqual(("fits", [888]), (card["kind"], [r["entry"]["modid"] for r in plan["rows"]]), text)
            self.assertNotIn("SECRET", json.dumps([card, plan]))
        for text in ("https://www.nexusmods.com/skyrim/mods/888", "https://www.nexusmods.com/fallout4/mods/888", "https://next.nexusmods.com/skyrimspecialedition/collections/abc", "https://www.loverslab.com/files/1", "C:/none.7z", "qqqq", ""):
            self.assertEqual("no", self.check(text)[0]["kind"], text)

    def test_archive_nobody_knows_is_accepted_replaces_and_goes_out_after_a_named_failure(self):
        before = [self.installed("Twin", 7, self.rocks, plugins=["Twin.esp"])]
        self.catalog(before)
        archive = zip_file(self.base / "My Rocks 1.0.zip", {"My/textures/rocks/%s.dds" % c: b"x" for c in "abc"} | {"My/Rocks.esp": b"TES4"}) or self.base / "My Rocks 1.0.zip"
        args = lambda *a: ["add", "--json", "--profile", self.ctx.profile, "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), *a]
        def run(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [] for d in ds}), mock.patch.object(modops, "Context", return_value=self.ctx), mock.patch("modops_models.run", return_value={"answer": None}), mock.patch("modops_systemone.ask", return_value=None):
                return modops.main(args(*a)), out.getvalue()
        code, text = run("--", str(archive))
        card = json.loads(text)
        self.assertEqual((0, 1, KEYS, "replaces", ["Twin"], True, 0), (code, text.count("\n"), set(card), card["kind"], card["replaces"], card["new_game"], card["clicks"]))
        self.assertEqual((2, ""), run("--accept", "0" * 64))
        state, listed = self.ctx.profile_dir / add.STATE, Path(self.ctx.catalogue)
        for path, change in ((listed, lambda s: s + "\n"), (state, lambda s: s.replace('"My Rocks"', '"Other Rocks"')), (state, lambda s: s.replace('"clicks": 0', '"clicks": 1'))):  # the list or the answer changed after the check
            path.write_text(change(old := path.read_text(encoding="utf-8")), encoding="utf-8")
            self.assertEqual((True, (2, "")), (path.read_text(encoding="utf-8") != old, run("--accept", card["token"])))
            path.write_bytes(old.encode("utf-8"))
        self.assertEqual((2, ""), run("--accept", card["token"]))  # R2-CE-1A: REPLACE token requires explicit --replace
        code, text = run("--replace", "--accept", card["token"])
        rows = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertEqual((0, [card["adds"][0]["name"]], False, "direct", True), (code, json.loads(text)["accepted"], rows["Twin"]["enabled"], rows["My Rocks"]["kind"], (self.ctx.downloads / archive.name).is_file()))
        self.assertEqual((2, ""), run("--accept", card["token"]))
        self.assertEqual([], add.settle(self.ctx, 1, "some other mod broke"))
        self.assertEqual([], add.settle(self.ctx, 0))  # not installed yet: still open
        self.assertIn("My Rocks", add.settle(self.ctx, 1, "plugin Rocks.esp is broken")[0]["zh"])
        self.assertEqual(before, [{k: v for k, v in e.items() if k in before[0]} for e in modops.load_json(self.ctx.catalogue)["entries"]])
        self.assertEqual([], add.settle(self.ctx, 1, "Rocks.esp"))
