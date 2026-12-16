import contextlib, io, json, os, struct, time, unittest, xml.etree.ElementTree as ET
from unittest import mock
from fixture import FakeMO2, modops
import test_smoke_install as _smoke, test_t35_no_manual as _t35, easynpc_fixture as _enf
import modops_autogen as _ag, modops_easynpc_check as _chk
import modops_compat_patches, modops_deleted_records, modops_fastpath, modops_size, modops_stability


class Stop(Exception): pass


class CapstoneGoGates(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.calls = []

    def own_profile(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})

    def nexus(self, name, **kw): return self.entry(name, kind="nexus", modid=100 + len(name), fileid=200 + len(name), archive=f"{name}.7z", **kw)

    def go(self, rows, *, progressive=True, acquire=None, texture=None, deleted=None, extra=()):
        """Drive run_go to the capacity step (Stop) with the network-facing steps replaced."""
        self.catalog(rows)
        for r in rows:
            if r["kind"] == "local": (self.mo2 / "mods" / r["name"]).mkdir(exist_ok=True)
        def tex(ctx, entries, changed_mods=()):
            self.calls.append("texture")
            return texture or {"status": "COMPLETE", "purple_gate": "PASS"}
        def gate(ctx):
            self.calls.append("deleted")
            if deleted: raise modops.ModopsError(deleted)
        def cap(ctx, *, fix):
            self.calls.append("capacity")
            self.size_doc = json.loads((ctx.profile_dir / "modops-size.json").read_text(encoding="utf-8"))  # the failed go's rollback removes it
            raise Stop()
        with contextlib.ExitStack() as st:
            for p in (mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7z.exe"), mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"),
                      mock.patch.object(modops, "check_skse_sources", return_value=[]), mock.patch.object(modops, "acquire", side_effect=acquire or (lambda *a, **k: {})),
                      mock.patch.object(modops, "repair_mod_acls"), mock.patch.object(modops, "run_texture_qa", side_effect=tex), mock.patch.object(modops, "go_deleted_records_gate", side_effect=gate),
                      mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}), mock.patch.object(modops_stability, "capacity", side_effect=cap),
                      mock.patch.object(modops_size, "VERIFIED_MAX", 0 if progressive else 10**6), *extra,
                      mock.patch("modops_requirements.audit", lambda ctx: (modops.read_catalogue(ctx), {"summary": dict.fromkeys(("satisfied", "auto_added", "waiting_for_download", "blocked"), 0), "parents": [], "fallback": True}))): st.enter_context(p)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                try: modops.run_go(self.args)
                except BaseException as exc: return exc, out.getvalue()
        return None, out.getvalue()

    # 1. FOMOD destination="."
    def test_fomod_dot_destination_maps_to_data_root_and_dotdot_still_refused(self):
        self.assertEqual(("", "meshes", "a/../b"), (modops._fomod_path("."), modops._fomod_path("./meshes"), modops._fomod_path("a/../b")))
        root, target = self.base / "fomod", self.base / "target"
        (root / "core" / "meshes").mkdir(parents=True), target.mkdir()
        (root / "core" / "meshes" / "x.nif").write_bytes(b"nif")
        for dest, want in ((".", target), ("./meshes", target / "meshes")):
            self.assertEqual([(root / "core", want)], modops._source_mappings(ET.fromstring(f'<files><folder source="core" destination="{dest}"/></files>'), root, target))
        modops.install_sources(ET.fromstring('<files><folder source="core" destination="."/></files>'), root, target)
        self.assertTrue((target / "meshes" / "x.nif").is_file())
        for dest in ("..", "../x", "a/../../x"):
            with self.subTest(dest), self.assertRaisesRegex(modops.ModopsError, "unsafe archive entry"):
                modops._source_mappings(ET.fromstring(f'<files><folder source="core" destination="{dest}"/></files>'), root, target)

    # 2. early deleted-records gate
    def test_winning_deleted_navmesh_fails_before_texture_qa(self):
        exc, _ = self.go([self.entry("A")], progressive=False, deleted="winning deleted navmesh: ELAF POI.esl 0001A2B3 (see modops-deleted-records.json)")
        self.assertIsInstance(exc, modops.ModopsError)
        self.assertIn("ELAF POI.esl", str(exc))
        self.assertEqual(["deleted"], self.calls)

    def test_udr_warn_only_does_not_stop_go(self):
        warn = {"schema": modops_deleted_records.SCHEMA, "status": "WARN", "navmesh": {"winning_deleted": []}}
        self.catalog([self.entry("A")])
        self.own_profile()
        with mock.patch.object(modops_deleted_records, "run", return_value=warn), mock.patch.object(modops_deleted_records, "summary", return_value="[deleted] WARN"), contextlib.redirect_stdout(io.StringIO()):
            self.assertIs(warn, modops.go_deleted_records_gate(self.ctx))
        exc, _ = self.go([self.entry("A")], progressive=False)
        self.assertIsInstance(exc, Stop)
        self.assertEqual(["deleted", "texture", "capacity"], self.calls)

    # 3. early purple gate
    def test_purple_gate_fail_stops_before_loot(self):
        exc, _ = self.go([self.entry("A")], progressive=False, texture={"status": "COMPLETE", "purple_gate": "FAIL", "purple_outside_allowlist": 7})
        self.assertIsInstance(exc, modops.ModopsError)
        self.assertIn("purple texture gate FAIL (7 winning meshes", str(exc))
        self.assertNotIn("capacity", self.calls)

    def test_purple_gate_pass_continues(self):
        exc, _ = self.go([self.entry("A")], progressive=False, texture={"status": "COMPLETE", "purple_gate": "PASS"})
        self.assertIsInstance(exc, Stop)
        self.assertEqual(["deleted", "texture", "capacity"], self.calls)

    def test_purple_gate_defers_pgpatcher_only_until_generate(self):
        pgo = self.entry("PGPatcher Output", kind="generated")
        def run(rows, outside, pg, found):
            self.calls = []
            tex = {"status": "COMPLETE", "purple_gate": "FAIL", "purple_outside_allowlist": outside, "purple_pgpatcher": pg}
            with mock.patch.object(modops, "_go_mark") as mark:
                exc, _ = self.go(rows, progressive=False, texture=tex, extra=(mock.patch.object(modops, "find_pgpatcher", return_value=self.base / "PGPatcher.exe" if found else None),))
            return exc, mark
        exc, mark = run([self.entry("A"), pgo], 7, 7, True)
        self.assertIsInstance(exc, Stop)
        self.assertEqual(["deleted", "texture", "capacity"], self.calls)
        mark.assert_not_called()  # tex_mark stays None so go_texture_refresh rescans after generate
        for name, rows, outside, found in (("mixed", [self.entry("A"), pgo], 51, True), ("no pgpatcher", [self.entry("A"), pgo], 7, False), ("no output", [self.entry("A")], 7, True), ("disabled output", [self.entry("A"), dict(pgo, enabled=False)], 7, True)):
            with self.subTest(name):
                exc, _ = run(rows, outside, 7, found)
                self.assertIsInstance(exc, modops.ModopsError)
                self.assertNotIn("capacity", self.calls)

    # 4. compat-patches error rows
    def compat(self, rows):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        stage = lambda ctx, entries: modops.write_json(ctx.profile_dir / modops_compat_patches.REPORT_NAME, {"rows": rows}) or {"status": "OK"}
        with mock.patch.object(modops_compat_patches, "go_stage", stage), mock.patch.object(modops_compat_patches, "summary_line", lambda s: "OK"), contextlib.redirect_stdout(io.StringIO()) as out:
            modops.go_compat_patches(self.ctx, [])
        return out.getvalue()

    def test_obsolete_error_mod_is_forced_off(self):
        out = self.compat([{"plugin": "Old.esp", "mod": "Old Mod", "class": "OBSOLETE", "kind": "error", "state": "TRUE", "text": "obsolete"}])
        self.assertIn("auto-disabled obsolete error mod: Old Mod (Old.esp)", out)
        self.assertEqual({"Old Mod"}, self.ctx._go_disable)
        for n in ("Old Mod", "Keep"): (self.mo2 / "mods" / n).mkdir()
        with contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, [self.entry("Old Mod"), self.entry("Keep", priority=1)])
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-Old Mod" in lines and "+Keep" in lines)
        (self.mo2 / "mods" / "Orphan").mkdir()  # installed folder with no catalogue row
        self.ctx._go_disable.add("Orphan")
        with contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, [self.entry("Keep", priority=1)])
        self.assertIn("-Orphan", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines())

    def test_case_mismatched_report_mod_still_disables_the_entry(self):
        self.compat([{"plugin": "Old.esp", "mod": "vAnIlLa sCrIpT fIx", "class": "OBSOLETE", "kind": "error", "state": "TRUE"}])
        (self.mo2 / "mods" / "Vanilla Script Fix").mkdir()
        with contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, [self.entry("Vanilla Script Fix")])
        self.assertIn("-Vanilla Script Fix", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines())

    def test_warn_or_false_obsolete_rows_disable_nothing(self):
        self.compat([{"plugin": "Old.esp", "mod": "Old Mod", "class": "OBSOLETE", "kind": "warn", "state": "TRUE"},
                     {"plugin": "Old.esp", "mod": "Old Mod", "class": "OBSOLETE", "kind": "error", "state": "FALSE"},
                     {"plugin": "Old.esp", "mod": "Old Mod", "class": "INCOMPATIBLE", "kind": "warn", "state": "TRUE"}])
        self.assertFalse(getattr(self.ctx, "_go_disable", None))

    def test_incompatible_error_raises(self):
        with self.assertRaisesRegex(modops.ModopsError, r"incompatible error on Bad.esp: Bad is incompatible"):
            self.compat([{"plugin": "Bad.esp", "mod": "Bad", "class": "INCOMPATIBLE", "kind": "error", "state": "TRUE", "text": "Bad is incompatible"}])

    def test_stale_report_from_an_earlier_go_is_ignored(self):
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_json(self.ctx.profile_dir / modops_compat_patches.REPORT_NAME, {"rows": [{"plugin": "Bad.esp", "class": "INCOMPATIBLE", "kind": "error", "state": "TRUE"}]})
        self.ctx._go_started = time.time() + 60
        with mock.patch.object(modops_compat_patches, "go_stage", lambda c, e: {"status": "DISABLED"}), mock.patch.object(modops_compat_patches, "summary_line", lambda s: "x"), contextlib.redirect_stdout(io.StringIO()):
            modops.go_compat_patches(self.ctx, [])

    # 5. progressive size
    def progressive_rows(self):
        return [self.entry("A"), self.nexus("Unclicked"), self.entry("Dependent", requires=["Unclicked"]), self.nexus("Chooser"), self.entry("Late", requires=["Dependent"])]

    def acquire_with(self, error):
        def acquire(ctx, entries, *, wait_seconds=None, on_ready=None, **_):
            self.calls.append(("wait", wait_seconds))
            arc = self.mo2 / "downloads" / "Chooser.7z"
            arc.write_bytes(b"7z")
            ctx.verified_nexus_md5 = {"Chooser": "x"}
            on_ready(next(e for e in entries if e["name"] == "Chooser"), arc)
            raise modops.ModopsError("waiting for 1 manually clicked Nexus downloads; open page and rerun")
        return acquire, mock.patch.object(modops, "install_one", side_effect=error)

    def test_progressive_defers_unready_rows_and_records_them(self):
        esc = modops.FomodEscalation({"step": "S", "group_name": "G", "candidates": [{"name": "a"}, {"name": "b"}]})
        for error in (esc, modops.ModopsError("Chooser: FOMOD yielded no files")):
            with self.subTest(error=str(error)):
                self.setUp()
                acquire, install = self.acquire_with(error)
                exc, out = self.go(self.progressive_rows(), acquire=acquire, extra=(install,))
                self.assertIsInstance(exc, Stop, out)
                self.assertIn(("wait", 0), self.calls)
                self.assertIn("[install] DEFERRED FOMOD Chooser", out)
                self.assertIn("[acquire] DEFERRED 4 entry(s) pending download/FOMOD", out)
                self.assertEqual((4, ["Chooser", "Dependent", "Late", "Unclicked"]), (self.size_doc["deferred"], self.size_doc["deferred_names"]))

    def test_verified_size_still_aborts_on_unclicked_nexus_and_fomod_escalation(self):
        exc, _ = self.go(self.progressive_rows(), progressive=False, acquire=lambda *a, **k: (_ for _ in ()).throw(modops.ModopsError("waiting for 1 manually clicked Nexus downloads; open page and rerun")))
        self.assertRegex(str(exc), "^waiting for 1 manually clicked")
        self.setUp()
        acquire, install = self.acquire_with(modops.FomodEscalation({"step": "S", "group_name": "G", "candidates": [{"name": "a"}]}))
        exc, _ = self.go(self.progressive_rows(), progressive=False, acquire=acquire, extra=(install,))
        self.assertIsInstance(exc, modops.FomodEscalation)
        self.setUp()
        acquire, install = self.acquire_with(modops.ModopsError("Chooser: unrelated install failure"))
        exc, _ = self.go(self.progressive_rows(), progressive=True, acquire=acquire, extra=(install,))
        self.assertEqual("Chooser: unrelated install failure", str(exc))

    def fastpath_seen(self, *, new_archive, started=False, size_doc=None, touch=None, expect=Stop):
        self.args.no_world_qa = False  # VERIFY is the only mode that tries the fastpath
        self.own_profile()
        rows = [r for r in self.progressive_rows() if r["name"] != "Chooser"]
        self.catalog(rows)
        since = time.time() + 1000  # the seal postdates the catalogue and rules unless a test touches them
        receipt = self.ctx.profile_dir / modops_fastpath.RECEIPT
        receipt.write_text(json.dumps({"pipeline_started": since} if started else {}), encoding="utf-8")
        os.utime(receipt, ((since + 1000,) if started else (since,)) * 2)  # started: sealed long after the go began
        modops.write_json(self.ctx.profile_dir / "modops-size.json", size_doc if size_doc is not None else {"schema": "modops.size.v1", "size": modops_size.selected_size(self.ctx, modops.load_json(self.ctx.catalogue)), "deferred": 3, "deferred_names": ["Unclicked", "Dependent", "Late"]})
        old = self.mo2 / "downloads" / "Old.7z"
        old.write_bytes(b"7z")
        os.utime(old, (since - 100,) * 2)
        if new_archive:
            (new := self.mo2 / "downloads" / "Unclicked.7z").write_bytes(b"7z")
            os.utime(new, (since + 100,) * 2)  # with started=1000: arrived mid-go, before the seal
        seen = {}
        def current(ctx, entries, *, requires_install):
            seen["fastpath"] = sorted(e["name"] for e in entries)
            return False
        def pandora(entries):
            seen["pipeline"] = sorted(e["name"] for e in entries)
            raise Stop()
        real_catalog, rules = self.catalog, modops.ROOT / "config" / "modops-rules.json"
        saved = rules.stat()
        def catalog(r):
            real_catalog(r)
            if touch == "catalogue": os.utime(self.ctx.catalogue, (since + 50,) * 2)
        try:
            if touch == "rules": os.utime(rules, (since + 50,) * 2)
            with mock.patch.object(self, "catalog", catalog):
                exc, out = self.go(rows, extra=(mock.patch.object(modops_fastpath, "current", current), mock.patch.object(modops, "needs_pandora", pandora)))
        finally: os.utime(rules, ns=(saved.st_atime_ns, saved.st_mtime_ns))
        self.assertIsInstance(exc, expect, out)
        return {**seen, "exc": exc}

    def test_second_go_fastpath_skips_last_deferred_rows_when_nothing_arrived(self):
        seen = self.fastpath_seen(new_archive=False)
        self.assertEqual(["A"], seen["fastpath"])
        self.assertEqual(["A", "Dependent", "Late", "Unclicked"], seen["pipeline"])  # a missed fastpath restores the rows for the click page

    def test_new_archive_invalidates_the_fastpath_prefilter(self):
        self.assertEqual(["A", "Dependent", "Late", "Unclicked"], self.fastpath_seen(new_archive=True)["fastpath"])

    def test_archive_arriving_during_the_previous_go_invalidates_the_prefilter(self):
        self.assertEqual(["A"], self.fastpath_seen(new_archive=False, started=True)["fastpath"])
        self.assertEqual(["A", "Dependent", "Late", "Unclicked"], self.fastpath_seen(new_archive=True, started=True)["fastpath"])

    def test_non_dict_size_doc_skips_the_prefilter_without_crashing(self):
        seen = self.fastpath_seen(new_archive=False, size_doc=["Unclicked"], expect=modops.ModopsError)  # truthy non-dict: the size-state validator, not an AttributeError
        self.assertTrue("fastpath" not in seen and "invalid profile size state" in str(seen["exc"]))

    def test_newer_catalogue_or_rules_invalidate_the_prefilter(self):
        for touch in ("catalogue", "rules"):
            with self.subTest(touch=touch):
                self.setUp()
                self.assertEqual(["A", "Dependent", "Late", "Unclicked"], self.fastpath_seen(new_archive=False, touch=touch)["fastpath"])

    # 6. provenance batching
    def test_batch_provenance_writes_once_even_on_error(self):
        path, writes, real = self.base / "prov.json", [], modops.atomic_replace_bytes
        rows = [{"kind": "local", "name": f"M{i}", "sha256": f"{i:064x}"} for i in range(3)]
        with mock.patch.object(modops, "atomic_replace_bytes", lambda p, *a, **k: writes.append(p) or real(p, *a, **k)):
            with self.assertRaises(RuntimeError), modops.batch_provenance():
                for r in rows: modops.record_provenance(path, "installed", r)
                self.assertEqual([], writes)
                raise RuntimeError("mid-batch")
            self.assertEqual(1, len(writes))
            self.assertEqual({("M0", "installed"), ("M1", "installed"), ("M2", "installed")}, {(r["name"], r["status"]) for r in modops.provenance_rows(path)})
            modops.record_provenance(path, "evicted", rows[0])
            self.assertEqual(2, len(writes))
        self.assertEqual([], modops._PROV_BATCH)

    def test_flush_provenance_writes_now_and_keeps_the_batch_open(self):
        path, writes, real = self.base / "prov.json", [], modops.atomic_replace_bytes
        rows = [{"kind": "local", "name": f"M{i}", "sha256": f"{i:064x}"} for i in range(2)]
        with mock.patch.object(modops, "atomic_replace_bytes", lambda p, *a, **k: writes.append(p) or real(p, *a, **k)):
            with modops.batch_provenance():
                modops.record_provenance(path, "installed", rows[0])
                modops.flush_provenance()
                self.assertEqual((1, ["M0"]), (len(writes), [r["name"] for r in modops.provenance_rows(path)]))
                self.assertEqual([{}], modops._PROV_BATCH)
                modops.flush_provenance()  # empty batch: no write
                modops.record_provenance(path, "installed", rows[1])
                self.assertEqual(1, len(writes))
            self.assertEqual((2, ["M0", "M1"]), (len(writes), sorted(r["name"] for r in modops.provenance_rows(path))))
        self.assertEqual([], modops._PROV_BATCH)
        modops.flush_provenance()  # no open batch: no-op

    def test_failed_flush_keeps_rows_for_the_next_flush(self):
        path, row = self.base / "prov.json", {"kind": "local", "name": "M0", "sha256": "0" * 64}
        with modops.batch_provenance():
            modops.record_provenance(path, "installed", row)
            with mock.patch.object(modops, "_write_provenance", side_effect=OSError("disk full")), self.assertRaises(OSError): modops.flush_provenance()
            self.assertEqual([str(path)], list(modops._PROV_BATCH[-1]))
        self.assertEqual(["M0"], [r["name"] for r in modops.provenance_rows(path)])

    def test_pre17_commonlib_setne_runtime_check_is_header_bad_on_1_7(self):
        def dll(code):
            data = bytearray(_smoke.fake_pe_skse_dll("Costume", independent=True))
            struct.pack_into("<I", data, 0x88, 1794285244)
            struct.pack_into("<II", data, 0x400 + 772, 3, 5)
            blob = b"Data/SKSE/Plugins/versionlib-{}.bin\0" + code
            data[0x1600:0x1600 + len(blob)] = blob
            (path := self.base / f"{code.hex()}.dll").write_bytes(bytes(data))
            return path
        se, ae = dll(b"\x66\x83\xf8\x06\x0f\x95\xc0\xfe\xc0"), dll(b"\x66\x83\xf8\x06\x0f\x92\xc0\xfe\xc0")
        rex, cross = dll(b"\x66\x41\x83\xf8\x06\x41\x0f\x95\xc0\x41\xfe\xc0"), dll(b"\x66\x83\xf8\x06\x0f\x95\xc0\xfe\xc1")  # r8w/r8b; setne al + inc cl
        for path, runtime, status in ((se, (1, 7, 104, 0), "HEADER_BAD"), (se, (1, 6, 1170, 0), "HEADER_OK"), (ae, (1, 7, 104, 0), "HEADER_OK"), (rex, (1, 7, 104, 0), "HEADER_BAD"), (cross, (1, 7, 104, 0), "HEADER_OK")):
            info = modops_stability.parse_skse_version(path, runtime=runtime)
            self.assertEqual((status, status == "HEADER_OK"), (info["status"], info["compatible"]), (path.name, runtime, info["reason"]))

    def test_fresh_easynpc_install_lifts_its_own_quarantine_only(self):
        mods, prof = self.mo2 / "mods", self.ctx.profile_dir
        prof.mkdir(parents=True, exist_ok=True)
        (mods / "Lux").mkdir(parents=True)
        (mods / "Lux" / "Lux.esp").write_bytes(b"x")
        (self.mo2 / "tools" / "EasyNPC").mkdir(parents=True)
        (self.mo2 / "tools" / "EasyNPC" / "EasyNPC.exe").write_bytes(b"x")
        appdata = self.base / "localappdata" / "EasyNPC"
        appdata.mkdir(parents=True)
        clock, logs, lf = _t35.FakeClock(), {}, appdata / "Log_20261215_110000_1.txt"
        def launch(exe, args):
            lf.write_text("x", encoding="utf-8")
            logs[str(lf)] = "2026-12-15 [INF] All tasks completed\n"
            (merge := mods / "NPC Merge 2026-12-15").mkdir(exist_ok=True)
            _enf.make_plugin(merge / _chk.ESP_NAME, ["Skyrim.esm"], [0x100])
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return _t35.FakeProc(clock=clock)
        for run in range(2):  # the same deterministic bytes regenerate with the digest the crash rollback quarantined
            (prof / "modlist.txt").write_text(f"+Lux\n{'-' if run else '+'}EasyNPC Output\n", encoding="utf-8")
            if run:
                _ag.quarantine_outputs(self.ctx, ["EasyNPC Output"])
                modops.write_json(prof / "modops-quarantine.json", {**json.loads((prof / "modops-quarantine.json").read_text(encoding="utf-8")), "Other Quarantined Mod": "abc"})
                (prof / "modops-easynpc-auto.json").unlink()
            hooks = _t35.make_hooks(clock, logs=logs)
            hooks.launch = launch
            self.assertEqual("CURRENT", _ag.autogen_easynpc(self.ctx, {"enabled": True, "idle_wait_seconds": 0, "local_appdata": str(appdata)}, hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)["status"])
        self.assertEqual({"Other Quarantined Mod": "abc"}, json.loads((prof / "modops-quarantine.json").read_text(encoding="utf-8")))

if __name__ == "__main__":
    unittest.main()
