"""W20 X1: prune ownership, durable profile files, FOMOD conditions, archive recognition and payload checks."""
import contextlib, io, itertools, os, random, re, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops, put, zip_file
import modops_lean as lean, modops_nexus_api, modops_owner_click as owner_click, modops_shared as shared, modops_size as size

def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **k)
def clean(ctx, rows): return lean.run(ctx, entries=rows, temp_dir=ctx.backup.parent / "tmp", runner_dir=None)  # never the host's temp folder
def fomod(*groups, folder="<folder source='core' destination=''/>"):
    return ("<config><requiredInstallFiles>" + folder + "</requiredInstallFiles><installSteps>" + "".join(groups) + "</installSteps></config>").encode()
def patch_step(dep):  # recommended when the other mod is active
    kind = f"<dependencyType><defaultType name='Optional'/><patterns><pattern><dependencies><fileDependency file='{dep}' state='Active'/></dependencies><type name='Recommended'/></pattern></patterns></dependencyType>"
    return f"<installStep name='S'><optionalFileGroups><group name='G' type='SelectAny'><plugins><plugin name='P'><files><file source='patch.esp' destination='patch.esp'/></files><typeDescriptor>{kind}</typeDescriptor></plugin></plugins></group></optionalFileGroups></installStep>"
def question_step(dep):  # visible only when the other mod is active; no author default
    option = "<plugin name='{0}'><files/><typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
    return f"<installStep name='Q'><visible><fileDependency file='{dep}' state='Active'/></visible><optionalFileGroups><group name='Q' type='SelectExactlyOne'><plugins>{option.format('x')}{option.format('y')}</plugins></group></optionalFileGroups></installStep>"

class ArchivesGoOnceTheirModIsInstalled(FakeMO2, unittest.TestCase):
    ANSWERS = staticmethod(lambda arcs: mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [{"modId": m, "fileId": f} for a, m, f in arcs if a.is_file() and modops.md5(a) == d] for d in ds}))
    def nexus(self, name, modid=50, fileid=60, **kw): return self.entry(name, kind="nexus", modid=modid, fileid=fileid, archive=name + ".zip", plugins=[name + ".esp"], **kw)
    def go(self, rows, arcs=()):  # what a go does with the archives: lean, acquire, install
        self.catalog(rows), self.enterContext(self.ANSWERS(arcs)), quiet(clean, self.ctx, (on := modops.read_catalogue(self.ctx)))
        with contextlib.suppress(modops.ModopsError): quiet(modops.acquire, self.ctx, on, wait_seconds=0, on_ready=lambda e, a: modops.install_one(self.ctx, e, a, replace=True))
        self.profile_files(modlist="".join(f"+{e['name']}\n" for e in on))
        asked, page = owner_click.load_state(self.ctx.downloads), self.mo2 / "downloads/modops-nexus-click.html"
        return [("required" if int(f) in {r["fileid"] for r in asked.get("required") or ()} else "4k", int(f)) for f in re.findall(r"file_id=(\d+)", page.read_text(encoding="utf-8") if page.is_file() else "")]
    def test_only_what_nothing_waits_for_goes(self):
        gone = {"installed": True, "disabled": True, "no row": True, "superseded": True, "github": True, "not installed": False, "renewal": False, "newer, asked for": False, "unknown": False}
        for (what, goes), where in zip(gone.items(), itertools.cycle(("MO2/downloads", "BrowserDownloads", "DBW-Cache", "MO2/downloads"))):
            self.setUp()
            self.ctx.download_cache = self.base / "DBW-Cache"
            arc, twin = (put(self.base / where / n, what.encode()) for n in ("Mod-50-1-0.zip", "Mod-50-1-0 (1).zip"))
            row, sha = self.nexus("Mod", enabled=what not in ("disabled", "no row"), fileid=61 if what in ("superseded", "newer, asked for") else 60), modops.sha256(arc)
            if what not in ("not installed", "renewal"): put(self.mo2 / "mods/Mod/Mod.esp"), modops.write_json(self.mo2 / "mods/Mod/.modops-install.json", {**row, "sha256": sha})
            if what == "renewal": row = self.nexus("Old", fileid=1), owner_click.save_optional(self.ctx.downloads, "renewals", [{"modid": 50, "fileid": 60, "name": "Mod"}])
            self.catalog([row] if isinstance(row, dict) and what != "no row" else [])
            if what != "unknown": modops.record_provenance(modops.prov_path(self.ctx), "queued" if "asked" in what else "installed", {"name": "Mod", "sha256": sha, "size_bytes": arc.stat().st_size, "archive": arc.name, **({"kind": "github", "repo": "a/b"} if what == "github" else {"kind": "nexus", "modid": 50, "fileid": 60})})
            [os.utime(a, (1, 1)) for a in (arc, twin)]
            quiet(clean, self.ctx, modops.read_catalogue(self.ctx))
            with self.subTest(what=what, where=where): self.assertEqual((0 if goes else 2 if what == "unknown" else 1), arc.is_file() + twin.is_file())
    def test_a_mod_folder_the_owner_made_is_never_cleaned_away(self):
        ours, made, hand = (put(self.mo2 / "mods" / n / f).parent for n, f in (("Old mod", ".modops-install.json"), ("ModOps - Old output", "a.txt"), ("My own mod", "mine.esp")))
        with mock.patch.object(modops, "_prune_plan", return_value=("keep", {"mods": [ours, made, hand], "snapshots": []})):
            self.assertEqual(("keep", {"mods": [ours, made], "snapshots": []}), modops._owned_prune_plan(self.ctx, [], []))
    def test_the_last_copy_stays(self):  # one file of a page that is empty, or no longer lists it, or marks it removed
        row, api = self.nexus("Mod"), modops_nexus_api.update_cache(self.ctx)
        for at, (page, stays) in enumerate((([], 1), ([{"fileId": 61}], 1), ([{"fileId": 60, "category": "REMOVED"}], 1), ([{"fileId": 60, "category": "ARCHIVED"}], 0), (None, 0)), 1):
            api.rows = {} if page is None else {"update:50": [1, 1, page]}  # the check may be old
            api.save(), (arc := zip_file(self.mo2 / "downloads/Mod.zip", {"Mod.esp": b"TES4"})), [os.utime(put(self.mo2 / "downloads" / n, arc.read_bytes()), (at, at)) for n in ("Mod.zip", "Mod (1).zip")], modops._rmtree(self.mo2 / "mods"), (self.mo2 / "mods").mkdir()
            self.go([row], [(self.mo2 / "downloads/Mod.zip", 50, 60)]), self.catalog([row])
            with self.subTest(page=page), contextlib.redirect_stdout(out := io.StringIO()): clean(self.ctx, [row]), self.assertEqual((stays, bool(stays)), (len([*(self.mo2 / "downloads").glob("*.zip")]), "已無法再下載" in out.getvalue()))
    def test_the_record_replaces_the_archive(self):
        row, arc = self.nexus("Mod", version="1.0"), zip_file(self.mo2 / "downloads/Mod.zip", {"Mod.esp": b"TES4"})
        facts = {"size_bytes": arc.stat().st_size, "sha256": modops.sha256(arc), "md5": modops.md5(arc), "modid": 50, "fileid": 60, "archive": "Mod.zip", "name": "Mod", "status": "archive_pruned"}
        self.assertEqual([], self.go([row], [(arc, 50, 60)]))
        self.assertEqual((False, facts), (arc.exists(), {k: v for k, v in modops.provenance_rows(modops.prov_path(self.ctx))[0].items() if k in facts}))
        self.assertFalse(modops.requires_install(self.ctx, row) or self.go([row]))
        found = modops.detect_updates(self.ctx, [row], nexus_lookup=lambda m: [{"fileId": 70, "name": "Mod", "version": "2.0", "category": "MAIN"}], github_lookup=lambda r: "0")
        self.assertEqual([70], [f["fileid"] for f in found if f["source"] == "nexus"])
        self.assertTrue(size.dir_matches_cand(self.mo2 / "mods/Mod", {"id": "nx-50", "modid": 50, "fileid": 60}))  # how a renewal knows the installed file
        (self.mo2 / "mods/Mod/Mod.esp").unlink()
        self.assertEqual([("required", 60)], self.go([row]))  # a damaged folder: its one file, once
    def test_a_late_mod_asks_for_the_archive_only_when_it_matters(self):
        a, b, c = self.nexus("A"), self.nexus("B", 51, 61), self.nexus("C", 52, 62)
        make = lambda e: zip_file(self.mo2 / "downloads" / e["archive"], {"fomod/ModuleConfig.xml": fomod(patch_step("B.esp"), patch_step("C.esp").replace("Recommended", "CouldBeUsable")), "core/A.esp": b"TES4", "patch.esp": b"TES4"} if e is a else {e["name"] + ".esp": b"TES4"})
        self.assertEqual([], self.go([a], [(make(a), 50, 60)]))
        self.assertEqual([], self.go([a, c], [(make(c), 52, 62)]))  # C changes nothing the installer would copy
        self.assertEqual([("4k", 60)], self.go([a, c, b], [(make(b), 51, 61)]))  # offered, and A stays in use until then
        self.assertFalse(modops.requires_install(self.ctx, a) or (self.mo2 / "mods/A/patch.esp").exists())
        self.assertEqual(([], True, []), (self.go([a, c, b], [(make(a), 50, 60)]), (self.mo2 / "mods/A/patch.esp").is_file(), list((self.mo2 / "downloads").glob("*.zip"))))
    def test_an_archive_only_the_owner_has_stays(self):
        arc, tool = zip_file(self.mo2 / "downloads/Own.zip", {"Own.esp": b"TES4"}), put(self.mo2 / "downloads/engine.7z", b"part 2")
        row = self.entry("Own", kind="direct", archive=arc.name, sha256=modops.sha256(arc), plugins=["Own.esp"])
        modops.record_provenance(modops.prov_path(self.ctx), "installed", {"name": "Engine", "kind": "nexus", "modid": 1, "fileid": 2, "archive": tool.name, "sha256": modops.sha256(tool)})
        with mock.patch.dict(os.environ, {"MODOPS_ENGINE_PART2_ARCHIVE": str(tool)}), contextlib.redirect_stdout(out := io.StringIO()):
            self.catalog([row]), modops.acquire(self.ctx, [row], wait_seconds=0, on_ready=lambda e, a: modops.install_one(self.ctx, e, a))
            [os.utime(p, (1, 1)) for p in (arc, tool)], clean(self.ctx, [row])
        self.assertTrue((self.mo2 / "mods/Own/Own.esp").is_file() and arc.is_file() and tool.is_file() and f"已保留在 {arc}" in out.getvalue())
    def test_a_failed_go_keeps_the_repair_its_archive_paid_for(self):
        row, data = self.nexus("Mod"), zip_file(self.base / "Mod.zip", {"Mod.esp": b"TES4"}).read_bytes()
        self.go([row], [(put(self.mo2 / "downloads/Mod.zip", data), 50, 60)])
        (self.mo2 / "mods/Mod/Mod.esp").unlink()
        snap = quiet(modops.snapshot, self.ctx, mods=["Mod"])
        quiet(modops.restore_go_failure, self.ctx, None, snap)
        self.assertTrue(quiet(modops.requires_install, self.ctx, row))  # counterexample: nothing was repaired, nothing is claimed
        self.go([row], [(put(self.mo2 / "downloads/Mod.zip", data), 50, 60)]), quiet(modops.restore_go_failure, self.ctx, None, snap)
        self.assertEqual((False, True, False), ((self.mo2 / "downloads/Mod.zip").exists(), (self.mo2 / "mods/Mod/Mod.esp").is_file(), quiet(modops.requires_install, self.ctx, row)))
    def test_patch_archives_outlive_the_rollback_point(self):
        for fails in (True, False):
            self.setUp()
            arc, bases = zip_file(self.mo2 / "downloads/P.zip", {"P.esp": b"TES4"}), [self.entry("A"), self.entry("B")]
            [put(self.mo2 / f"mods/{n}/{n}.esp") for n in "AB"], self.enterContext(self.ANSWERS([(arc, 50, 60)])), quiet(modops.initialize_go_profile_marker, self.ctx), self.profile_files(modlist="+A\n+B\n")
            modops.write_json(self.base / "catalog.json", {"entries": bases, "patches": [{"requires-all": ["A", "B"], "patch": self.nexus("P")}]})
            with mock.patch.object(modops, "write_profile", side_effect=ValueError("late failure") if fails else None), contextlib.suppress(ValueError): quiet(modops.run_conflicts, self.ctx, bases, fix=True, wait_seconds=0)
            with self.subTest(fails=fails): self.assertEqual((fails, not fails), (arc.is_file(), (self.mo2 / "mods/P/P.esp").is_file()))
    def test_nothing_but_the_configured_mo2_cleans_the_host_folders(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("MODOPS_BROWSER_DOWNLOADS"), self.assertEqual([self.ctx.downloads], modops._watch_folders(self.ctx))  # a context in TEMP does not even see them
            host = put(self.base / "HostDownloads/Mod-50-1-0.zip.part").parent
            with mock.patch.object(modops, "_watch_folders", return_value=[self.ctx.downloads, host]):
                self.assertEqual([self.ctx.downloads], modops._cleaned_folders(self.ctx))
                with mock.patch.dict(os.environ, {"MODOPS_MO2_ROOT": str(self.mo2)}): self.assertEqual([self.ctx.downloads, host], modops._cleaned_folders(self.ctx))

class RestoreFinishesItsJob(FakeMO2, unittest.TestCase):
    def test_one_held_leftover_does_not_stop_the_rest(self):
        for held in "ABC":
            self.setUp()
            [put(self.mo2 / f"mods/{n}/x.txt", b"old") for n in "ABC"], (snap := quiet(modops.snapshot, self.ctx, mods="ABC", include_profile=False)), [put(self.mo2 / f"mods/{n}/x.txt", b"new") for n in "ABC"]
            real = modops._rmtree
            def rmtree(path):
                if Path(path).name == held + ".modops-old": raise PermissionError("held")
                real(path)
            with mock.patch.object(modops, "_rmtree", rmtree): quiet(modops.restore, snap)
            quiet(modops.recover_interrupted_go, self.ctx)
            with self.subTest(held=held): self.assertEqual({f"{n}/x.txt": b"old" for n in "ABC"}, {p.relative_to(self.mo2 / "mods").as_posix(): p.read_bytes() for p in (self.mo2 / "mods").rglob("*.txt")})
    def test_a_killed_restore_carries_each_save_once(self):
        saves, real = [f"saves/{i}.ess" for i in range(3)], modops._rmtree
        for at in range(4):  # the old profile is half deleted when the run dies
            self.setUp()
            self.profile_files(modlist="+A\n"), [put(self.ctx.profile_dir / n, n.encode()) for n in saves]
            snap = quiet(modops.snapshot, self.ctx)
            def killed(path):
                if not str(path).endswith(".modops-old"): return real(path)
                [(path / n).unlink() for n in saves[:at]]
                raise KeyboardInterrupt
            with mock.patch.object(modops, "_rmtree", killed), self.assertRaises(KeyboardInterrupt): quiet(modops.restore, snap)
            here = lambda: sorted(p.relative_to(self.ctx.profile_dir).as_posix() for p in self.ctx.profile_dir.rglob("*.ess"))
            modops.recover_interrupted_profile(self.ctx.profile_dir), self.assertEqual(saves, here())
            (self.ctx.profile_dir / saves[2]).unlink(), modops.recover_interrupted_profile(self.ctx.profile_dir)
            with self.subTest(at=at): self.assertEqual(saves[:2], here())  # the owner deleted it: it stays deleted

class PowerCut(FakeMO2, unittest.TestCase):
    LISTS = {"modlist.txt", "plugins.txt", "loadorder.txt", ".modops-minimal-profile.json", "modops-quarantine.json"}
    def test_profile_files_are_flushed_before_the_rename(self):
        put(self.mo2 / "mods/A/A.esp", b"TES4" + bytes(20)), modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {"A": "stale digest"})
        seen, real = {}, shared.atomic_replace_bytes
        def spy(path, data, **k): return seen.setdefault(Path(path).name, []).append(k.get("durable", False)) or real(path, data, **k)
        with mock.patch.object(shared, "atomic_replace_bytes", spy):
            quiet(modops.write_profile, self.ctx, [self.entry("A")]), modops.drop_modlist_entries(self.ctx, ["A"]), shared.enable_plugin_lines(self.ctx.profile_dir, ["B.esp"])
        self.assertEqual(dict.fromkeys(self.LISTS, True), {n: all(v) for n, v in seen.items() if n in self.LISTS})
    def test_every_installed_file_is_flushed_before_the_swap(self):
        row = self.entry("A", kind="https", url="https://x/a.zip", archive="a.zip")
        arc, order, real, flushed = zip_file(self.mo2 / "downloads/a.zip", {f"meshes/{i}.nif": b"n" for i in range(9)}), [], os.replace, os.fsync.call_count
        with mock.patch.object(os, "replace", lambda a, b: (order.append((Path(b).name, os.fsync.call_count - flushed)), real(a, b))[1]): quiet(modops.install_one, self.ctx, row, arc)
        self.assertGreaterEqual(dict(order)["A"], 10)  # nine meshes and the receipt
    def test_a_zeroed_marker_is_rebuilt_only_beside_our_own_files(self):
        marker, owned = self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": "Smoke"}
        for damage, (name, text, ours) in itertools.product((bytes(90), b"", b'{"schema": "mod'), (("modlist.txt", "+User\n# Generated by Dragon Break Workshop\n+A\n", True), ("modops-size.json", "{}", True), ("modlist.txt", "+A\n", False))):
            put(marker, damage), [p.unlink() for p in marker.parent.iterdir() if p != marker], put(marker.parent / name, text)
            with self.subTest(damage=damage[:3], name=name, ours=ours):
                if ours: modops.require_owned_profile(self.ctx), self.assertEqual(owned, modops.load_json(marker))
                else: self.assertRaisesRegex(modops.ModopsError, "not a minimal-owned", modops.require_owned_profile, self.ctx)
    def test_plugins_txt_in_the_system_code_page(self):  # MO2 writes it that way; loadorder.txt stays UTF-8
        self.enterContext(mock.patch.object(shared, "ANSI", "cp950"))
        put(self.ctx.profile_dir / "plugins.txt", "# MO2\r\n*龍裔.esp\r\nOff.esp\r\n".encode("cp950"))
        self.assertEqual(["龍裔.esp"], shared.active_plugins_list(self.ctx.profile_dir))
        shared.enable_plugin_lines(self.ctx.profile_dir, ["新.esp"])
        self.assertEqual((["# MO2", "*龍裔.esp", "Off.esp", "*新.esp"], ["新.esp"]), ((self.ctx.profile_dir / "plugins.txt").read_bytes().decode("cp950").splitlines(), (self.ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").splitlines()))

class FomodSeesTheModsOfThisRun(FakeMO2, unittest.TestCase):
    def go(self, rows, steps):  # install every row in this order, the way a go does; returns the rows a second go would redo
        self.catalog(rows), modops.read_catalogue(self.ctx)
        self.ctx.verified_nexus_md5 = {}
        for row in rows:
            files = {"fomod/ModuleConfig.xml": fomod(*steps), "core/a.esp": b"TES4", "patch.esp": b"TES4"} if row["name"] == "A" else {row["name"] + ".esp": b"TES4"}
            arc = p if (p := self.mo2 / "downloads" / row["archive"]).is_file() else zip_file(p, files)  # a rewritten zip has other bytes
            self.ctx.verified_nexus_md5[row["name"]] = modops.md5(arc)
            if modops.requires_install(self.ctx, row): quiet(modops.install_one, self.ctx, row, arc, replace=True)
        return [row["name"] for row in rows if quiet(modops.requires_install, self.ctx, row)]
    def rows(self, names, listed=False): return [self.entry(n, kind="nexus", modid=i + 1, fileid=i + 1, archive=n + ".zip", plugins=[n + ".esp"] if listed and n != "A" else []) for i, n in enumerate(names)]
    def test_the_patch_follows_the_selection_in_any_order(self):
        for names, listed in itertools.product(("AB", "BA", "ACB", "AC"), (True, False)):
            self.setUp()
            with self.subTest(names=names, listed=listed):
                again = self.go(self.rows(names, listed), [patch_step("B.esp")])
                self.assertEqual(["A"] if names in ("AB", "ACB") and not listed else [], again)  # B came later and nothing named its plugin
                self.assertEqual([], self.go(self.rows(names, listed), [patch_step("B.esp")]))
                self.assertEqual("B" in names, (self.mo2 / "mods/A/patch.esp").is_file())
    def test_a_big_patch_installer_asks_the_disk_once_per_file(self):
        asked, real = [], modops.fomod_file_active
        with mock.patch.object(modops, "fomod_file_active", side_effect=lambda ctx, rel: asked.append(rel) or real(ctx, rel)): self.go(self.rows("A"), [patch_step(f"P{n}.esp") for n in range(40)])
        self.assertLessEqual(len(asked), 4 * 40)  # it was 40 times 40, each over every mod folder: an installer with 200 patches took an hour
    def test_a_new_question_keeps_the_working_install(self):
        self.go(self.rows("A"), steps := [patch_step("B.esp"), question_step("B.esp")])
        self.assertEqual([], self.go(self.rows("AB")[::-1], steps))
        self.assertFalse((self.mo2 / "mods/A/patch.esp").is_file())
        modops._rmtree(self.mo2 / "mods/A")
        with self.assertRaises(modops.FomodEscalation): self.go(self.rows("AB", listed=True), steps)  # counterexample: a first install still asks
    def test_random_nested_conditions(self):  # direct checks beside a nested block all count
        r = random.Random(3)
        def tree(depth, tag="dependencies"):
            op, parts = r.choice(("And", "Or")), [tree(depth - 1) if depth and r.random() < .5 else (f"<flagDependency flag='f' value='{(v := r.choice('01'))}'/>", v == "1") for _ in range(r.randint(1, 3))]
            return f"<{tag} operator='{op}'>{''.join(x for x, _ in parts)}</{tag}>", (any if op == "Or" else all)(ok for _, ok in parts)
        for xml, want in (tree(3, r.choice(("dependencies", "visible"))) for _ in range(300)): self.assertEqual(want, modops._fomod_deps(modops.ET.fromstring(xml), {"f": "1"}, lambda _rel: False), xml)
    def test_folder_without_destination_and_lone_animation_folders(self):
        cases = {"fomod": ({"fomod/ModuleConfig.xml": fomod(folder="<folder source='Meshes'/>"), "Meshes/actors/a.hkx": b"h"}, "Meshes/actors/a.hkx"),
                 "actors": ({"actors/character/a.hkx": b"h"}, "meshes/actors/character/a.hkx"), "character": ({"Mod/Character/animations/a.hkx": b"h", "Mod/readme.txt": b"r"}, "meshes/actors/character/animations/a.hkx"),
                 "a mod named Actors": ({"Actors/meshes/a.nif": b"n"}, "meshes/a.nif")}
        for label, (files, want) in cases.items():
            quiet(modops.install_one, self.ctx, self.entry(label), zip_file(self.base / (label + ".zip"), files))
            with self.subTest(label): self.assertIn(want.casefold(), {p.relative_to(self.mo2 / "mods" / label).as_posix().casefold() for p in (self.mo2 / "mods" / label).rglob("*")})

class ArchivesOnDiskAreRecognised(FakeMO2, unittest.TestCase):
    def resolve(self, answers, wait, **row):
        arc = put(self.mo2 / "downloads/a.zip", b"PK\x03\x04 bytes")
        row = self.entry("A", kind="nexus", modid=5, fileid=6, archive="a.zip", **{k: v(arc) for k, v in row.items()})
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=answers) as api, mock.patch.object(modops.time, "sleep"): return quiet(modops.resolve_nexus, self.ctx, [row], wait_seconds=wait, write_page=False), api.call_count
    DOWN = modops.ModopsError("Nexus metadata API rate limited")
    def ledger(self, **row): modops.record_provenance(modops.prov_path(self.ctx), "installed", {"name": "A", "kind": "nexus", "modid": 5, "fileid": 6, **row})
    def test_a_known_md5_needs_no_metadata(self):
        self.ledger(md5=modops.hashlib.md5(b"PK\x03\x04 bytes").hexdigest())
        self.assertEqual(({"A": self.mo2 / "downloads/a.zip"}, 0), self.resolve(AssertionError("asked"), 0))
    def test_offline_the_catalogue_pin_counts_unless_the_ledger_knows_better(self):
        self.assertEqual({"A": self.mo2 / "downloads/a.zip"}, self.resolve(self.DOWN, 0, sha256=modops.sha256)[0])
        self.setUp()
        self.ledger(fileid=7, sha256=modops.sha256_bytes(b"PK\x03\x04 bytes"))  # 7% of the live pins name a sibling file
        with self.assertRaisesRegex(modops.ModopsError, "waiting for 1"): self.resolve(self.DOWN, 0, sha256=modops.sha256)
    def test_a_metadata_error_does_not_end_the_wait(self):
        clock = itertools.count(1000, 40)
        with mock.patch.object(modops.time, "monotonic", lambda: next(clock)):
            self.assertEqual((["A"], 2), (lambda r: ([*r[0]], r[1]))(self.resolve([self.DOWN, {modops.hashlib.md5(b"PK\x03\x04 bytes").hexdigest(): [{"modId": 5, "fileId": 6}]}], 9999)))
    def test_only_stalled_files_of_missing_mods_are_named(self):
        for name in ("Wanted-55-1-0.zip", "named.zip", "Installed-99-1-0.zip", "Other.zip"): [os.utime(put(self.mo2 / "downloads" / (name + s)), (1, 1)) for s in ("", ".aria2")]
        put(self.mo2 / "downloads/Fresh-55-2-0.zip"), put(self.mo2 / "downloads/Fresh-55-2-0.zip.aria2")
        self.assertEqual(["Wanted-55-1-0.zip", "named.zip"], sorted(p.name for p in modops.stalled_downloads(self.ctx, {"named.zip"}, {55})))
    def test_the_pickup_promise_matches_the_wait(self):
        for wait, text in ((True, "go continues automatically"), (False, "run go again")):
            with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "0"}), mock.patch.object(os, "startfile", create=True), contextlib.redirect_stdout(out := io.StringIO()): modops.open_click_page(Path("p.html"), None, wait)
            self.assertIn(text, out.getvalue())

class PayloadAndUpdates(FakeMO2, unittest.TestCase):
    ANSWERS = staticmethod(ArchivesGoOnceTheirModIsInstalled.ANSWERS)
    def test_an_update_keeps_the_owners_note_and_hidden_files(self):
        mod, row = self.mo2 / "mods/M", self.entry("M", kind="github", version="2", archive="m.zip")
        put(mod / "meta.ini", "[General]\nmodid=7\ncomments=my own note\n"), put(mod / "textures/a.dds.mohidden", b"old"), put(mod / "textures/gone.dds.mohidden", b"old")
        archive = zip_file(self.base / "m.zip", {"textures/a.dds": b"new", "textures/b.dds": b"new"})
        quiet(modops.install_one, self.ctx, row, archive, replace=True)
        files = {p.relative_to(mod).as_posix() for p in mod.rglob("*") if p.is_file() and p.name != ".modops-install.json"}
        self.assertEqual({"meta.ini", "textures/a.dds.mohidden", "textures/b.dds"}, files)
        self.assertEqual("[General]\ncomments=my own note\n", (mod / "meta.ini").read_text(encoding="utf-8"))
    def test_moving_a_folder_never_overwrites_a_hidden_file(self):
        root = self.base / "m"
        for rel, data in (("actors/x.hkx", b"1"), ("meshes/actors/x.hkx", b"2"), ("meshes/actors/x.hkx.mohidden", b"3")): put(root / rel, data)
        modops._move_into(root / "actors", root / "meshes/actors")
        self.assertEqual({b"1", b"2", b"3"}, {p.read_bytes() for p in root.rglob("x.hkx*")})
    def test_folders_that_cannot_work_are_incomplete(self):
        for suffix in ".pas .synth .bat .exe .py .ico .psc .rar .txt .dds .ini".split(): put(self.mo2 / "mods" / suffix[1:] / ("a" + suffix))
        for name, files in {"off": ["a.dll.disabled-1.6.1170"], "swapped": ["a.dll.disabled-1.6.1170", "a.dll"]}.items(): [put(self.mo2 / "mods" / name / "SKSE/Plugins" / f) for f in files]
        rows = modops.payload_report(self.ctx, [self.entry(p.name) for p in (self.mo2 / "mods").iterdir()])
        self.assertEqual({"dds", "ini", "swapped"}, {r["name"] for r in rows if r["status"] == "COMPLETE"})
        self.assertEqual([["SKSE/Plugins/a.dll.disabled-1.6.1170"]], [r["missing_paths"] for r in rows if r["name"] == "off"])
    def test_a_direct_row_with_a_new_pin_is_installed_again(self):  # a killed update leaves the new row beside the old files
        row = self.entry("A", kind="https", url="https://x/a.zip", archive="a.zip", sha256=modops.sha256(arc := zip_file(self.mo2 / "downloads/a.zip", {"a.esp": b"TES4"})))
        quiet(modops.install_one, self.ctx, row, arc)
        self.assertEqual((False, True), tuple(modops.requires_install(self.ctx, r) for r in (row, {**row, "sha256": "0" * 64})))
        self.assertRaisesRegex(modops.ModopsError, "SHA256 mismatch", modops.install_one, self.ctx, row, zip_file(self.base / "b.zip", {"b.esp": b"TES4"}), expected_sha256=row["sha256"], replace=True)  # Pandora's repair path
        self.assertTrue((self.mo2 / "mods/A/a.esp").is_file())
    def test_local_rows_with_a_nexus_id_are_checked_and_sizes_are_numbers(self):
        reply = {"modFiles": [{"fileId": 9, "name": "Main", "version": "2.0", "category": "MAIN", "date": 5, "sizeInBytes": "1234"}]}
        with mock.patch.object(modops, "nexus_query", return_value=reply): files = modops.nexus_files(64339)
        self.assertEqual(1234, files[0]["sizeInBytes"])
        found = modops.detect_updates(self.ctx, [self.entry("Local", modid=64339), self.entry("Plain")], nexus_lookup=lambda m: files, github_lookup=lambda r: "0")
        self.assertEqual([("Local", 9, 1234)], [(f["name"], f["fileid"], f["size_bytes"]) for f in found if f["source"] == "nexus"])
    def test_a_local_row_takes_its_nexus_file_from_mod_organizer(self):
        ini = lambda game="SkyrimSE", mod="64339", version="1.0.0": f"[General]\r\ngameName={game}\r\nmodid={mod}\r\nversion={version}\r\nnewestVersion=9.9\r\n\r\n[installedFiles]\r\n1\\modid={mod}\r\n1\\fileid=8\r\nsize=1\r\n"
        cases = {"mo2": (ini(), {}, True), "quoted": (ini(mod='"64339"'), {}, True), "no version yet": (ini(), {"version": ""}, True),
                 "already newest": (ini(version="2.0"), {}, False), "zero id": (ini(mod="0"), {}, False), "older game": (ini(game="Skyrim"), {}, False),
                 "category only": ("[General]\ncategory=0\n", {}, False), "no meta.ini": (None, {}, False), "translation": (ini(), {"kind": "translation"}, False)}
        asked, files = [], [{"fileId": 9, "name": "Main", "version": "2.0", "category": "MAIN", "date": 5}, {"fileId": 8, "name": "Main", "version": "1.0", "category": "OLD_VERSION", "date": 4}]
        rows = [self.entry(name, **extra) for name, (_, extra, _) in cases.items()]
        for name, (text, _, _) in cases.items(): put(self.mo2 / "mods" / name / ("meta.ini" if text else "a.esp"), text or "x", newline="")
        before = [dict(r) for r in rows]
        found = modops.detect_updates(self.ctx, rows, nexus_lookup=lambda m: asked.append(m) or files, github_lookup=lambda r: "0")
        self.assertEqual({n for n, (*_, want) in cases.items() if want}, {f["name"] for f in found if f["source"] == "nexus" and (f["modid"], f["fileid"], f["entry"]["fileid"]) == (64339, 9, 8)})
        self.assertEqual(([64339] * 4, before), ([m for m in asked if m == 64339], rows))  # read only: the plan rows stay as they were
    def test_only_the_plugins_that_were_installed_count(self):  # S5 3: the row lists every option, or names the archive no longer has
        for label, files in {"installer": {"fomod/ModuleConfig.xml": fomod(patch_step("Absent.esp")), "core/A.esp": b"TES4", "patch.esp": b"TES4"}, "renamed": {"A.esp": b"TES4", "meshes/a.nif": b"n"}}.items():
            self.setUp()
            row, folder, self.ctx.verified_nexus_md5 = self.entry("M", kind="nexus", modid=5, fileid=6, archive="M.zip", plugins=["A.esp", "patch.esp", "Old.esp"]), self.mo2 / "mods/M", {"M": modops.md5(arc := zip_file(self.base / "M.zip", files))}
            self.catalog([row]), quiet(modops.install_one, self.ctx, dict(row), arc)
            needs = lambda: (quiet(modops.requires_install, self.ctx, row), [r["status"] for r in modops.payload_report(self.ctx, [row])])
            with self.subTest(label):
                self.assertEqual(((False, ["COMPLETE"]), ["A.esp"]), (needs(), modops.read_catalogue(self.ctx)[0]["plugins"]))
                os.rename(folder / "A.esp", folder / "A.esp.mohidden"), self.assertEqual((False, ["COMPLETE"]), needs())  # the owner switched it off
                (folder / "A.esp.mohidden").unlink(), self.assertEqual((True, ["INCOMPLETE"]), needs())  # it is gone
    def test_new_nexus_names_pass_the_browser_filter(self):  # S5 4
        names = {"TK Dodge AE 15309 3.2 2026-12-19T18-01Z abc.7z": True, "TK Dodge-15309-3-2-1700000000.7z": True, "(15309) Dodge.7z": True, "My photos 2026.7z": False, "Dodge 153090.7z": False}
        browser = [put(self.base / "Browser" / n, n.encode()) for n in names][0].parent
        row, hashed, real = self.entry("Dodge", kind="nexus", modid=15309, fileid=1), [], modops.md5
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": ""}), mock.patch.object(modops, "_browser_download_dirs", return_value=[browser]), mock.patch.object(modops, "md5", lambda p: hashed.append(p.name) or real(p)), \
                self.ANSWERS([(browser / next(iter(names)), 15309, 1)]):
            found = quiet(modops.resolve_nexus, self.ctx, [row], wait_seconds=0, write_page=False)
        self.assertEqual(({n for n, ours in names.items() if ours}, self.mo2 / "downloads" / next(iter(names))), (set(hashed), found["Dodge"]))  # MD5 decides among them

if __name__ == "__main__": unittest.main()
