import contextlib
import io
import json
import unittest
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
from modops_sort import CATEGORIES, entry_category

class PageStructure(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.headings = []
        self.items = []
        self.current = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs).get("href", ""))
        if tag in ("h2", "li"):
            self.current = [tag, ""]

    def handle_data(self, data):
        if self.current is not None:
            self.current[1] += data

    def handle_endtag(self, tag):
        if self.current is not None and tag == self.current[0]:
            (self.headings if tag == "h2" else self.items).append(self.current[1])
            self.current = None




class GrowSmoke(FakeMO2, unittest.TestCase):
    def candidate(self, name="Candidate", **overrides):
        row = {"name": name, "kind": "nexus", "modid": 123, "fileid": 456,
               "version": "1", "file_name": "Main", "file_version": "1",
               "plugins": [], "light": None, "category": CATEGORIES[2],
               "requires": [], "cht": None, "runtime_evidence": "unverified", "why": "test"}
        row.update(overrides)
        return row

    def plan(self, candidates, existing=()):
        return modops.grow_plan({"entries": list(existing)}, {"entries": candidates})

    def test_separator_order_metadata_and_idempotence(self):
        rows = [self.entry("A", priority=0, category=CATEGORIES[2]),
                self.entry("B", priority=1, category=CATEGORIES[2]),
                self.entry("C", priority=2, category=CATEGORIES[3]),
                self.entry("D", priority=3, category=CATEGORIES[2])]
        mods = self.mo2 / "mods"
        for row in rows:
            (mods / row["name"]).mkdir()
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {"B": ""})
        collision = mods / "ModOps 2 UI, HUD, QoL 001_separator"
        collision.mkdir()
        (collision / "owner.txt").write_text("owner", encoding="utf-8")
        stale = mods / "ModOps stale 001_separator"
        stale.mkdir()
        (stale / ".modops-separator").write_text("managed", encoding="utf-8")
        modops.write_profile(self.ctx, rows)
        path = self.ctx.profile_dir / "modlist.txt"
        first = path.read_text(encoding="utf-8")
        lines = [s for s in first.splitlines() if s and not s.startswith("#")]
        real = {row["name"] for row in rows}
        self.assertEqual(["+A", "-B", "+C", "+D"], [s for s in lines if s[1:] in real])
        separators = [s[1:] for s in lines if s[1:] not in real]
        self.assertEqual(3, len(separators))
        self.assertEqual(3, len(set(separators)))
        by_name = {row["name"]: entry_category(row) for row in rows}
        run = []
        for line in lines:
            name = line[1:]
            if name in real:
                run.append(by_name[name])
            else:
                self.assertEqual("-", line[0])
                self.assertTrue(run)
                self.assertEqual(1, len(set(run)))
                label = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c
                                for c in run[0]).rstrip(" .")
                self.assertTrue(name.startswith("ModOps " + label + " "))
                self.assertTrue(name.endswith("_separator"))
                self.assertTrue((mods / name / ".modops-separator").is_file())
                self.assertTrue((mods / name / "meta.ini").is_file())
                run = []
        self.assertEqual([], run)
        self.assertFalse(stale.exists())
        self.assertEqual("owner", (collision / "owner.txt").read_text(encoding="utf-8"))
        self.assertFalse((collision / ".modops-separator").exists())
        modops.write_profile(self.ctx, rows)
        self.assertEqual(first, path.read_text(encoding="utf-8"))
        self.assertEqual("owner", (collision / "owner.txt").read_text(encoding="utf-8"))
        self.assertEqual("Translation", entry_category(self.entry("CHT - Example")))
        self.assertEqual(CATEGORIES[1], entry_category(self.entry("CHT - Example", category=CATEGORIES[1])))

    def test_grow_prefers_a_verified_pluginless_file_variant(self):
        row = self.candidate("Light Alternative", plugins=["Long.esp"], light=False,
                             variants=[{"name": "Full ESP", "fileid": 456},
                                       {"name": "SPID release", "fileid": 999,
                                        "light": True, "plugins": []}])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result, additions, untranslated, budget = self.plan([row])
        self.assertIn("pluginless variant chosen", output.getvalue())
        self.assertEqual(999, additions[0]["fileid"])
        self.assertEqual([], additions[0]["plugins"])
        self.assertTrue(additions[0]["pluginless_variant_chosen"])

    def test_duplicate_names_pairs_and_plugins_are_rejected(self):
        existing = self.entry("Existing", kind="nexus", modid=123, fileid=456, plugins=["Seen.esp"])
        for candidate in (self.candidate("EXISTING", modid=5, fileid=6),
                          self.candidate("New"),
                          self.candidate("New", modid=5, fileid=6, plugins=["seen.ESP"])):
            with self.subTest(candidate=candidate), self.assertRaisesRegex(modops.ModopsError, "duplicate"):
                self.plan([candidate], [existing])

    def test_missing_requires_patch_target_and_plugin_budget_are_rejected(self):
        for row in (self.candidate(requires=["Unknown"]), self.candidate(patch_for=["Unknown"])):
            with self.subTest(row=row), self.assertRaisesRegex(modops.ModopsError, "missing"):
                self.plan([row])
        with self.assertRaisesRegex(modops.ModopsError, "full 245/244"):
            self.plan([self.candidate(plugins=[f"P{i}.esp" for i in range(240)], light=None)])
        with self.assertRaisesRegex(modops.ModopsError, "light 3801/3800"):
            self.plan([self.candidate(plugins=[f"L{i}.esl" for i in range(3801)], light=True)])

    def test_full_budget_boundaries_and_provisional_reporting(self):
        for total in (199, 200, 201, 232, 244, 245):
            with self.subTest(total=total):
                row = self.candidate(plugins=[f"P{i}.esp" for i in range(total - len(modops.BASE_MASTERS))])
                if total == 245:
                    with self.assertRaisesRegex(modops.ModopsError, "full 245/244"):
                        self.plan([row])
                    continue
                _, _, _, budget = self.plan([row])
                self.assertEqual(total, budget["full"])
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    modops.print_plugin_budget("grow", budget)
                self.assertEqual(total >= 200, "WARNING" in output.getvalue())
                self.assertIn("PROVISIONAL: P0.esp", output.getvalue())

    def test_configured_budget_and_invalid_policy(self):
        policy = {"soft_full": 7, "hard_full": 12, "reserve_full": 2, "light": 2}
        catalogue = {"entries": [], "scale": {"plugin_budget": policy}}
        def plan(row):
            return modops.grow_plan(catalogue, {"entries": [row]})
        _, _, _, budget = plan(self.candidate(plugins=[f"P{i}.esp" for i in range(5)]))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            modops.print_plugin_budget("grow", budget, modops.plugin_budget_policy(catalogue))
        self.assertIn("full 10/10", output.getvalue())
        self.assertIn("soft full 7, hard full 12, reserve 2", output.getvalue())
        self.assertIn("WARNING", output.getvalue())
        with self.assertRaisesRegex(modops.ModopsError, "full 11/10"):
            plan(self.candidate(plugins=[f"P{i}.esp" for i in range(6)]))
        with self.assertRaisesRegex(modops.ModopsError, "light 3/2"):
            plan(self.candidate(plugins=[f"L{i}.esl" for i in range(3)], light=True))
        for invalid in ({"hard_full": 255}, {"reserve_full": -1},
                        {"light": True}, {"soft_full": 245},
                        {"hard_full": 5, "reserve_full": 6}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(modops.ModopsError, "scale.plugin_budget"):
                modops.grow_plan({"entries": [], "scale": {"plugin_budget": invalid}},
                                 {"entries": [self.candidate(requires=["Missing"])]})

    def test_dry_run_232_full_and_context_policy(self):
        catalogue = self.base / "budget-catalog.json"
        batch = self.base / "budget-batch.json"
        policy = {"soft_full": 210, "hard_full": 250, "reserve_full": 10, "light": 1000}
        catalogue.write_text(json.dumps({"entries": [], "scale": {"plugin_budget": policy}}),
                             encoding="utf-8")
        batch.write_text(json.dumps({"entries": [self.candidate(
            plugins=[f"P{i}.esp" for i in range(232 - len(modops.BASE_MASTERS))])]}),
                         encoding="utf-8")
        before = catalogue.read_bytes()
        args = ["grow", "--add", str(batch), "--catalog", str(catalogue),
                "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--dry-run"]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(0, modops.main(args))
        self.assertIn("full 232/240", output.getvalue())
        self.assertIn("WARNING", output.getvalue())
        self.assertIn("PROVISIONAL: P0.esp", output.getvalue())
        self.assertEqual(before, catalogue.read_bytes())
        self.assertEqual([], list(self.base.glob("budget-catalog.json.backup-*")))

    def test_bands_patch_translation_and_missing_cht_id(self):
        base = self.entry("Old Texture", priority=0, category=CATEGORIES[3])
        other = self.entry("Old Framework", priority=1, category=CATEGORIES[1])
        rows = [self.candidate("Texture", modid=10, fileid=11, category=CATEGORIES[3]),
                self.candidate("UI", modid=12, fileid=13, category=CATEGORIES[2], cht=900, cht_fileid=901),
                self.candidate("Addon", modid=14, fileid=15, requires=["old texture"]),
                self.candidate("Patch", modid=16, fileid=17, category="Patches",
                               requires=["Addon"], patch_for=["old framework", "Texture"]),
                self.candidate("Untranslated", modid=18, fileid=19, category=CATEGORIES[4], cht=902)]
        result, additions, untranslated, _budget = self.plan(rows, [base, other])
        ordered = [e["name"] for e in result["entries"]]
        self.assertLess(ordered.index("Old Texture"), ordered.index("Old Framework"))
        self.assertLess(ordered.index("Texture"), ordered.index("Old Texture"))
        self.assertLess(ordered.index("Texture"), ordered.index("Old Framework"))
        self.assertLess(ordered.index("Addon"), ordered.index("Old Texture"))
        addon = next(entry for entry in result["entries"] if entry["name"] == "Addon")
        self.assertEqual(["Old Texture"], addon["dependencies"])
        for target in ("Addon", "Old Framework", "Texture"):
            self.assertLess(ordered.index("Patch"), ordered.index(target))
        self.assertLess(ordered.index("UI - Traditional Chinese"), ordered.index("UI"))
        self.assertEqual([("Untranslated", 902)], untranslated)
        self.assertEqual(6, len(additions))
        self.assertEqual(ordered, modops.sort_mods(result["entries"]))

    def test_grow_cli_dry_run_and_atomic_backup(self):
        catalogue = self.base / "catalog.json"
        catalogue.write_text(json.dumps({"z_marker": "first", "entries": [self.entry("Existing")],
                                         "a_marker": "last"}, indent=1) + "\n", encoding="utf-8")
        candidate = self.base / "batch.json"
        candidate.write_text(json.dumps({"entries": [self.candidate()]}), encoding="utf-8")
        old = catalogue.read_bytes()
        args = ["grow", "--add", str(candidate), "--catalog", str(catalogue),
                "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.main(args + ["--dry-run"]))
        self.assertEqual(old, catalogue.read_bytes())
        self.assertEqual([], list(self.base.glob("catalog.json.backup-*")))
        with contextlib.redirect_stdout(io.StringIO()), \
             mock.patch.object(modops.os, "replace", wraps=modops.os.replace) as replace:
            self.assertEqual(0, modops.main(args))
        self.assertTrue(any(Path(call.args[1]) == catalogue for call in replace.call_args_list))
        backups = list(self.base.glob("catalog.json.backup-*"))
        self.assertEqual(1, len(backups))
        self.assertEqual(old, backups[0].read_bytes())
        self.assertEqual(2, len(modops.load_json(catalogue)["entries"]))
        text = catalogue.read_text(encoding="utf-8")
        self.assertEqual(json.dumps(json.loads(text), indent=1, ensure_ascii=False) + "\n", text)
        self.assertLess(text.index('"z_marker"'), text.index('"entries"'))
        self.assertLess(text.index('"entries"'), text.index('"a_marker"'))

    def test_conditional_patch_skipped_before_acquisition(self):
        target = self.entry("Target", enabled=False)
        patch = self.entry("Patch", kind="nexus", modid=3, fileid=4, patch_for=["Target"])
        self.catalog([target, patch])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            selected = modops.read_catalogue(self.ctx)
        self.assertEqual([], selected)
        self.assertEqual(1, out.getvalue().count("skipping patch Patch"))
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as resolver:
            self.assertEqual({}, modops.acquire(self.ctx, selected))
        self.assertEqual([], resolver.call_args.args[1])

    def test_requires_fixed_point_skipped_before_acquisition(self):
        rows = [self.entry("Leaf", kind="nexus", modid=1, fileid=1, requires=["Middle"]),
                self.entry("Middle", kind="nexus", modid=2, fileid=2, requires=["Disabled"]),
                self.entry("Disabled", enabled=False),
                self.entry("Missing Leaf", kind="nexus", modid=3, fileid=3, requires=["Absent"]),
                self.entry("Patch", kind="nexus", modid=4, fileid=4, patch_for=["Leaf"]),
                self.entry("Survivor", kind="nexus", modid=5, fileid=5)]
        self.catalog(rows)
        selected = modops.read_catalogue(self.ctx)
        self.assertEqual(["Survivor"], [row["name"] for row in selected])
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as resolver:
            modops.acquire(self.ctx, selected)
        self.assertEqual(["Survivor"], [row["name"] for row in resolver.call_args.args[1]])

    def test_grouped_page_progress_and_live_verified_arrivals(self):
        rows = [self.entry(f"Item {i:02}", kind="nexus", modid=100 + i, fileid=200 + i,
                           priority=i, category=CATEGORIES[2 if i < 13 else 3]) for i in range(26)]
        rows.append(self.entry("Alias", kind="nexus", modid=100, fileid=200,
                               priority=26, category=CATEGORIES[3]))
        matches = {}
        def create(i):
            archive = self.ctx.downloads / f"{i}.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("data.txt", str(i))
            matches[modops.md5(archive)] = [{"modId": 100 + i, "fileId": 200 + i}]
        for i in range(25):
            create(i)
        pending_page = []
        observed = []
        def arrive(entry, archive):
            self.assertEqual(modops.md5(archive), self.ctx.verified_nexus_md5[entry["name"]])
            modops.install_one(self.ctx, entry, archive)
            observed.append(entry["name"])
        def next_poll(_seconds):
            self.assertEqual(26, len(observed))
            self.assertTrue((self.mo2 / "mods" / "Item 00" / "data.txt").is_file())
            self.assertFalse((self.mo2 / "mods" / "Item 25").exists())
            page = PageStructure((self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8"))
            self.assertEqual(26, len(page.links))
            self.assertEqual(26, len(page.items))
            self.assertTrue(any("file_id=225" in link for link in page.links))
            self.assertEqual(2, len(page.headings))
            self.assertIn(CATEGORIES[2], page.headings[0])
            self.assertIn(CATEGORIES[3], page.headings[1])
            pending_page.append(page)
            create(25)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda digests: {d: matches[d] for d in digests}), \
             mock.patch.object(modops.time, "sleep", side_effect=next_poll):
            found = modops.resolve_nexus(self.ctx, rows, wait_seconds=60, on_ready=arrive)
        self.assertEqual(27, len(found))
        self.assertEqual(27, len(observed))
        final_page = PageStructure((self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8"))
        self.assertEqual(26, len(final_page.links))
        self.assertEqual(pending_page[0].links, final_page.links)
        self.assertNotEqual(pending_page[0].items[-1], final_page.items[-1])

    def test_snapshot_restores_install_state_with_mod(self):
        row = self.entry("Existing")
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "old.txt").write_text("old", encoding="utf-8")
        identity = modops.hashlib.sha256(row["name"].casefold().encode()).hexdigest()[:20]
        state = self.mo2 / "modops" / "states" / (identity + ".json")
        modops.write_json(state, {"version": "old"})
        snap = modops.snapshot(self.ctx, mods=[row["name"]])
        modops.write_json(state, {"version": "new"})
        (folder / "old.txt").unlink()
        modops.restore(snap)
        self.assertEqual("old", modops.load_json(state)["version"])
        self.assertTrue((folder / "old.txt").is_file())

    def test_go_failure_restores_removed_and_later_created_separators(self):
        import modops_stability

        mods = self.mo2 / "mods"
        for name in ("Example", "Late Patch"):
            (mods / name).mkdir()
        old = mods / "ModOps stale 001_separator"
        old.mkdir()
        (old / ".modops-separator").write_text("managed", encoding="utf-8")
        (old / "meta.ini").write_text("old metadata", encoding="utf-8")
        owner = mods / "ModOps owner 001_separator"
        owner.mkdir()
        (owner / ".modops-separator").write_text("managed", encoding="utf-8")
        (owner / "notes.txt").write_text("keep", encoding="utf-8")
        self.ctx.profile_dir.mkdir()
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json",
                          {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})
        before = "+Example\n-Old_separator\n"
        (self.ctx.profile_dir / "modlist.txt").write_text(before, encoding="utf-8")
        example = self.entry("Example", category=CATEGORIES[2])
        late = self.entry("Late Patch", category="Patches")
        self.catalog([example])

        class StopAfterSort(Exception):
            pass

        created = []
        def fail_after_late_run(ctx, *, fix):
            self.assertFalse(old.exists())
            modops.write_profile(ctx, [example, late])
            created.extend(ctx._modops_created_separators)
            self.assertTrue(any(p.name.startswith("ModOps Patches ") for p in created))
            raise StopAfterSort()

        patches = [
            mock.patch.object(modops, "build_identity", return_value="offline"),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7z.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops_stability, "hardware_report", return_value={}),
            mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(modops_stability, "capacity", side_effect=fail_after_late_run),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with self.assertRaises(StopAfterSort):
                modops.run_go(self.args)
        self.assertEqual("old metadata", (old / "meta.ini").read_text(encoding="utf-8"))
        self.assertTrue(all(not path.exists() for path in created))
        self.assertEqual("keep", (owner / "notes.txt").read_text(encoding="utf-8"))
        self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
