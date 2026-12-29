import contextlib, io, json, unittest, zipfile
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pn, po, put, rbytes, rtxt, wjson, md, ae, at
from modops_sort import CATEGORIES, entry_category
_jl = json.loads

class PageStructure(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links, self.headings, self.items, self.current = [], [], [], None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        if tag == "a": self.links.append(dict(attrs).get("href", ""))
        if tag in ("h2", "li"): self.current = [tag, ""]
    def handle_data(self, data):
        if self.current is not None: self.current[1] += data
    def handle_endtag(self, tag):
        if self.current is not None and tag == self.current[0]:
            (self.headings if tag == "h2" else self.items).append(self.current[1])
            self.current = None

class GrowSmoke(FakeMO2, unittest.TestCase):
    def candidate(self, name="Candidate", **overrides):
        return {"name": name, "kind": "nexus", "modid": 123, "fileid": 456, "version": "1", "file_name": "Main", "file_version": "1",
                "plugins": [], "light": None, "category": CATEGORIES[2], "requires": [], "cht": None, "runtime_evidence": "unverified", "why": "test", **overrides}
    def plan(self, candidates, existing=()): return modops.grow_plan({"entries": list(existing)}, {"entries": candidates})
    def test_separator_order_metadata_and_idempotence(self):
        rows = [self.entry("A", priority=0, category=CATEGORIES[2]), self.entry("B", priority=1, category=CATEGORIES[2]), self.entry("C", priority=2, category=CATEGORIES[3]), self.entry("D", priority=3, category=CATEGORIES[2])]
        mods = self.mo2 / "mods"
        for r in rows: (mods / r["name"]).mkdir()
        md(self.ctx.profile_dir)
        modops.write_json(self.pf("modops-quarantine.json"), {"B": ""})
        col = mods / "二、介面_separator"
        stale = mods / "ModOps stale 001_separator"
        col.mkdir(), stale.mkdir()
        (col / "owner.txt").write_text("owner", "utf-8"), (stale / ".modops-separator").write_text("managed", "utf-8")
        modops.write_profile(self.ctx, rows)
        path = self.pf("modlist.txt")
        first = rtxt(path)
        lines = [s for s in first.splitlines() if s and not s.startswith("#")]
        real = {r["name"] for r in rows}
        ae(["+C", "-三、貼圖：地景、建築、雜物_separator", "+A", "-B", "+D", "-二、介面（續）_separator"], lines)  # the owner's own folder keeps its name
        at(
            (all(((mods / s[1:] / n).is_file() for s in lines if s[1:] not in real for n in ('.modops-separator', 'meta.ini'))))
            and (not (stale.exists() or (col / '.modops-separator').exists()))
        )
        modops.write_profile(self.ctx, rows)
        ae((first, "owner", "Translation", CATEGORIES[1]),
                         (rtxt(path), rtxt(col / "owner.txt"), entry_category(self.entry("CHT - Example")), entry_category(self.entry("CHT - Example",
                             category=CATEGORIES[1]))))
    def test_pluginless_rejections_boundaries_and_policy(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _, adds, _, _ = self.plan([self.candidate("Light Alternative", plugins=["Long.esp"], light=False, variants=[{"name": "Full ESP", "fileid": 456},
                _jl(
                '{"name":"SPID release","fileid":999,"light":true,"plugins":[]}'
            )])])
        at("pluginless variant chosen" in out.getvalue() and (adds[0]["fileid"], adds[0]["plugins"], adds[0]["pluginless_variant_chosen"]) == (999, [], True))
        existing = self.entry("Existing", kind="nexus", modid=123, fileid=456, plugins=["Seen.esp"])
        for cand in (self.candidate("EXISTING", modid=5, fileid=6), self.candidate("New"), self.candidate("New", modid=5, fileid=6, plugins=["seen.ESP"])):
            with self.assertRaisesRegex(modops.ModopsError, "duplicate"): self.plan([cand], [existing])
        for row in (self.candidate(requires=["Unknown"]), self.candidate(patch_for=["Unknown"])):
            with self.assertRaisesRegex(modops.ModopsError, "missing"): self.plan([row])
        with self.assertRaisesRegex(modops.ModopsError, "full 245/244"): self.plan([self.candidate(plugins=[f"P{i}.esp" for i in range(240)], light=None)])
        with self.assertRaisesRegex(modops.ModopsError, "light 3801/3800"): self.plan([self.candidate(plugins=[f"L{i}.esl" for i in range(3801)], light=True)])
        for total in _jl('[199,200,201,232,244,245]'):
            row = self.candidate(plugins=[f"P{i}.esp" for i in range(total - len(modops.BASE_MASTERS))])
            if total == 245:
                with self.assertRaisesRegex(modops.ModopsError, "full 245/244"): self.plan([row])
                continue
            _, _, _, budget = self.plan([row])
            out_b = io.StringIO()
            with contextlib.redirect_stdout(out_b): modops.print_plugin_budget("grow", budget)
            at((budget["full"], "WARNING" in out_b.getvalue()) == (total, total >= 200) and "PROVISIONAL: P0.esp" in out_b.getvalue())
        cat = _jl('{"entries":[],"scale":{"plugin_budget":{"soft_full":7,"hard_full":12,"reserve_full":2,"light":2}}}')
        _, _, _, b2 = modops.grow_plan(cat, {"entries": [self.candidate(plugins=[f"P{i}.esp" for i in range(5)])]})
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2): modops.print_plugin_budget("grow", b2, modops.plugin_budget_policy(cat))
        for tok in ("full 10/10", "soft full 7, hard full 12, reserve 2", "WARNING"): self.assertIn(tok, out2.getvalue())
        with self.assertRaisesRegex(modops.ModopsError, "full 11/10"): modops.grow_plan(cat, {"entries": [self.candidate(plugins=[f"P{i}.esp" for i in range(6)])]})
        with self.assertRaisesRegex(modops.ModopsError, "light 3/2"): modops.grow_plan(cat, {"entries": [self.candidate(plugins=[f"L{i}.esl" for i in range(3)], light=True)]})
        for invalid in _jl('[{"hard_full":255},{"reserve_full":-1},{"light":true},{"soft_full":245},{"hard_full":5,"reserve_full":6}]'):
            with self.assertRaisesRegex(modops.ModopsError, "scale.plugin_budget"): modops.grow_plan({"entries": [], "scale": {"plugin_budget": invalid}}, {"entries": [self.candidate(requires=["Missing"])]})
        cat_p = self.base / "budget-catalog.json"
        batch_p = self.base / "budget-batch.json"
        wjson(cat_p, _jl('{"entries":[],"scale":{"plugin_budget":{"soft_full":210,"hard_full":250,"reserve_full":10,"light":1000}}}'))
        wjson(batch_p, {"entries": [self.candidate(plugins=[f"P{i}.esp" for i in range(232 - len(modops.BASE_MASTERS))])]})
        before = rbytes(cat_p)
        out3 = io.StringIO()
        with contextlib.redirect_stdout(out3): ae(0, modops.main(["grow", "--add", str(batch_p), "--catalog", str(cat_p), "--profile", "Smoke", "--mo2",
            str(self.mo2), "--game-root", str(self.game), "--dry-run"]))
        at("full 232/240" in out3.getvalue() and "WARNING" in out3.getvalue() and "PROVISIONAL: P0.esp" in out3.getvalue() and (rbytes(cat_p),
            list(self.base.glob("budget-catalog.json.backup-*"))) == (before, []))
    def test_bands_cli_fixed_point_snapshot_page_and_go_restore(self):
        base = self.entry("Old Texture", priority=0, category=CATEGORIES[3])
        other = self.entry("Old Framework", priority=1, category=CATEGORIES[1])
        rows = [self.candidate("Texture", modid=10, fileid=11, category=CATEGORIES[3]), self.candidate("UI", modid=12, fileid=13, category=CATEGORIES[2], cht=900, cht_fileid=901),
                self.candidate("Addon", modid=14, fileid=15, requires=["old texture"]), self.candidate("Patch", modid=16, fileid=17, category="Patches", requires=["Addon"], patch_for=["old framework", "Texture"]),
                self.candidate("Untranslated", modid=18, fileid=19, category=CATEGORIES[4], cht=902)]
        res, adds, untran, _ = self.plan(rows, [base, other])
        ordered = [e["name"] for e in res["entries"]]
        for a, b in _jl(
            '[["Old Texture","Old Framework"],["Texture","Old Texture"],["Texture","Old Framework"],["Addon","Old'
            ' Texture"],["UI - Traditional Chinese","UI"],["Patch","Addon"],["Patch","Old Framework"],["Patch","T'
            'exture"]]'
        ):
            self.assertLess(ordered.index(a), ordered.index(b))
        ae((["Old Texture"], [("Untranslated", 902)], 6, ordered), (next(e for e in res["entries"] if e["name"] == "Addon")["dependencies"], untran,
            len(adds), modops.sort_mods(res["entries"])))
        cat_p = self.base / "catalog.json"
        cand_p = self.base / "batch.json"
        put(cat_p, json.dumps({"z_marker": "first", "entries": [self.entry("Existing")], "a_marker": "last"}, indent=1) + "\n")
        wjson(cand_p, {"entries": [self.candidate()]})
        old = rbytes(cat_p)
        args = ["grow", "--add", str(cand_p), "--catalog", str(cat_p), "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game)]
        with contextlib.redirect_stdout(io.StringIO()): ae(0, modops.main(args + ["--dry-run"]))
        ae((old, []), (rbytes(cat_p), list(self.base.glob("catalog.json.backup-*"))))
        with contextlib.redirect_stdout(io.StringIO()), po(modops.os, "replace", wraps=modops.os.replace) as rep: ae(0, modops.main(args))
        backups = list(self.base.glob("catalog.json.backup-*"))
        text = rtxt(cat_p)
        at(any(Path(c.args[1]) == cat_p for c in rep.call_args_list) and text.index('"z_marker"') < text.index('"entries"') < text.index('"a_marker"')
                        and (len(backups), backups[0].read_bytes(), len(modops.load_json(cat_p)["entries"]), text) == (1, old, 2, json.dumps(json.loads(text), indent=1, ensure_ascii=False) + "\n"))
        self.catalog([self.entry("Target", enabled=False), self.entry("Patch", kind="nexus", modid=3, fileid=4, patch_for=["Target"])])
        with contextlib.redirect_stdout(io.StringIO()) as out: sel = modops.read_catalogue(self.ctx)
        ae(([], 1), (sel, out.getvalue().count("skipping patch Patch")))
        with po(modops, "resolve_nexus", {}) as res_n: ae({}, modops.acquire(self.ctx, sel))
        ae([], res_n.call_args.args[1])
        self.catalog([self.entry("Leaf", kind="nexus", modid=1, fileid=1, requires=["Middle"]), self.entry("Middle", kind="nexus", modid=2, fileid=2, requires=["Disabled"]),
                      self.entry("Disabled", enabled=False), self.entry("Missing Leaf", kind="nexus", modid=3, fileid=3, requires=["Absent"]),
                      self.entry("Patch", kind="nexus", modid=4, fileid=4, patch_for=["Leaf"]), self.entry("Survivor", kind="nexus", modid=5, fileid=5)])
        sel2 = modops.read_catalogue(self.ctx)
        ae(["Survivor"], [r["name"] for r in sel2])
        with po(modops, "resolve_nexus", {}) as res2: modops.acquire(self.ctx, sel2)
        ae(["Survivor"], [r["name"] for r in res2.call_args.args[1]])
        row = self.entry("Existing")
        folder = self.mp(row["name"])
        state = self.mo2 / 'modops/states' / (modops.hashlib.sha256(row["name"].casefold().encode()).hexdigest()[:20] + ".json")
        folder.mkdir(), (folder / "old.txt").write_text("old", "utf-8"), modops.write_json(state, {"version": "old"})
        snap = modops.snapshot(self.ctx, mods=[row["name"]])
        modops.write_json(state, {"version": "new"}), (folder / "old.txt").unlink(), modops.restore(snap)
        at(modops.load_json(state)["version"] == "old" and (folder / "old.txt").is_file())
        import modops_stability
        self.setUp()
        rows_g = [self.entry(f"Item {i:02}", kind="nexus", modid=100 + i, fileid=200 + i, priority=i, category=CATEGORIES[2 if i < 13 else 3]) for i in range(26)] + [self.entry("Alias", kind="nexus", modid=100, fileid=200, priority=26, category=CATEGORIES[3])]
        matches = {}
        pending_page = []
        observed = []
        def create(i):
            arc = self.ctx.downloads / f"{i}.zip"
            with zipfile.ZipFile(arc, "w") as z: z.writestr("data.txt", str(i))
            matches[modops.md5(arc)] = [{"modId": 100 + i, "fileId": 200 + i}]
        for i in range(25): create(i)
        def next_poll(_s):
            page = PageStructure(rtxt(self.ctx.downloads / "modops-nexus-click.html"))
            at(len(observed) == 26 and (self.mp("Item 00") / "data.txt").is_file() and not (self.mp("Item 25")).exists() and (len(page.links),
                len(page.items), page.headings) == (1, 1, ["必要下載"]) and "file_id=225" in page.links[0])
            pending_page.append(page), create(25)
        with po(modops, "nexus_hash_batch", se=lambda d: {k: matches[k] for k in d}), po(modops.time, "sleep", se=next_poll):
            found = modops.resolve_nexus(self.ctx, rows_g, wait_seconds=60, on_ready=lambda e, a: (ae(modops.md5(a), self.ctx.verified_nexus_md5[e["name"]]),
                modops.install_one(self.ctx, e, a), observed.append(e["name"])))
        final_page = PageStructure(rtxt(self.ctx.downloads / "modops-nexus-click.html"))
        ae((27, 27, [], [], 1), (len(found), len(observed), final_page.links, final_page.items, len(pending_page)))
        self.setUp()
        mods = self.mo2 / "mods"
        for name in ("Example", "Late Patch"):
            (mods / name).mkdir(), (mods / name / "meta.ini").write_text("[General]\n", "utf-8")
        old_s = mods / "ModOps stale 001_separator"
        owner = mods / "ModOps owner 001_separator"
        old_s.mkdir(), (old_s / ".modops-separator").write_text("managed", "utf-8"), (old_s / "meta.ini").write_text("old metadata", "utf-8")
        owner.mkdir(), (owner / ".modops-separator").write_text("managed", "utf-8"), (owner / "notes.txt").write_text("keep", "utf-8")
        self.ctx.profile_dir.mkdir()
        modops.write_json(self.pf(".modops-minimal-profile.json"), {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})
        before_m = "+Example\n-Old_separator\n"
        put(self.pf("modlist.txt"), before_m)
        ex, late = self.entry("Example", category=CATEGORIES[2]), self.entry("Late Patch", category="Patches")
        self.catalog([ex])
        class StopAfterSort(Exception): pass
        created = []
        def fail_after(ctx, *, fix):
            self.assertFalse(old_s.exists())
            modops.write_profile(ctx, [ex, late]), created.extend(ctx._modops_created_separators)
            at(any(p.name.startswith("十二、相容補丁") for p in created))
            raise StopAfterSort()
        with contextlib.ExitStack() as st:
            for p in (po(modops, "build_identity", "offline"), po(modops, "ensure_7zip", self.base / "7z.exe"),
                      po(modops, "ensure_skse"), po(modops, "ensure_engine_part2"), po(modops, "check_skse_sources", []),
                      po(modops, "acquire", {}), po(modops, "repair_mod_acls"),
                      po(modops_stability, "hardware_report", {}), po(modops_stability, "disk_preflight", {"warnings": []}),
                      pn(modops, "GO_BUILD", tuple(s for s in modops.GO_BUILD if s[0] in ("profile", "sort"))),
                      po(modops_stability, "capacity", se=fail_after)): st.enter_context(p)
            with self.assertRaises(StopAfterSort): modops.run_go(self.args)
        at(rtxt(old_s / "meta.ini") == "old metadata" and rtxt(owner / "notes.txt") == "keep"
                        and rtxt(self.pf("modlist.txt")) == before_m and all(not p.exists() for p in created))
