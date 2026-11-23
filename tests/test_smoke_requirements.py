"""Offline requirement closure with injected Nexus/GitHub metadata and TEMP MO2."""
import copy
import datetime as dt
import io
import json
import struct
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_requirements as requirements
from modops_sources import NexusGithubAdapter


class RequirementsSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.command = "go"

    def parent(self, **extra):
        entry = self.entry(
            "Parent", kind="nexus", modid=888, fileid=990,
            version="1.0", plugins=[], tier=1000)
        entry.update(extra)
        return entry

    def info(self, modid, *, deps=(), contents=("Textures/known.dds",),
             name=None, fileid=None, **extra):
        if fileid is None:
            fileid = 990 if modid == 888 else modid + 100
        row = {
            "name": name or ("Parent" if modid == 888 else "Requirement " + str(modid)),
            "author": "Synthetic", "version": "1.0",
            "metadata_complete": True, "adult": False,
            "requirements": list(deps), "translations": [],
            "files": [{"fileId": fileid, "category": "MAIN",
                       "name": "Main AE 1.7.104", "version": "1.0"}],
            "contents": list(contents) if contents is not None else None}
        row.update(extra)
        return row

    def adapter(self, mapping, github=None, contents=None):
        def fetch(modid):
            value = mapping[modid]
            if isinstance(value, Exception):
                raise value
            return copy.deepcopy(value)
        return NexusGithubAdapter(nexus=fetch,
                                  github=github or (lambda *_: None),
                                  contents=contents or (lambda *_: ["Textures/known.dds"]))

    def audit(self, mapping, entries=None, **kwargs):
        if entries is None:
            entries = [self.parent()]
        self.catalog(entries)
        return requirements.audit(self.ctx, adapter=self.adapter(mapping), **kwargs)

    def test_satisfied_by_catalogue_enabled_at_current_tier(self):
        base = self.entry("Framework", kind="local", modid=889, tier=1000)
        parent = self.parent()
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": 889}])}, [base, parent])
        self.assertEqual({"Framework", "Parent"}, {row["name"] for row in rows})
        self.assertNotIn("requires", next(row for row in rows if
                                             row["name"] == "Parent"))
        self.assertIn("CATALOGUE_MODID", json.dumps(report))
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertGreaterEqual(report["summary"]["satisfied"], 1)

    def test_auto_added_nexus_and_parent_requires_and_click_page(self):
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": 889}]),
            889: self.info(889)})
        self.assertEqual(1, report["summary"]["auto_added"], report)
        self.assertEqual(1, report["summary"]["waiting_for_download"])
        parent = next(row for row in rows if row["name"] == "Parent")
        dep = next(row for row in rows if row.get("modid") == 889)
        self.assertEqual([dep["name"]], parent["requires"])
        self.assertEqual("auto-added requirement of Parent", dep["why"])
        self.assertEqual(["Parent"], dep["auto_requirement_of"])
        self.assertTrue(report.get("catalogue_backup"))
        self.assertTrue(Path(report["catalogue_backup"]).is_file())
        saved = modops.load_json(self.ctx.catalogue)
        self.assertEqual({888, 889}, {row["modid"] for row in saved["entries"]})
        page = self.ctx.downloads / "modops-nexus-click.html"
        def fake_resolve(ctx, requirements_on_page, **_kw):
            self.assertEqual([889], [item["modid"] for item in requirements_on_page])
            modops.nexus_click_page(requirements_on_page, page)
            return {}
        with mock.patch.object(modops, "resolve_nexus", side_effect=fake_resolve):
            modops.acquire(self.ctx, [dep], wait_seconds=0)
        self.assertIn("mods/889?tab=files", page.read_text(encoding="utf-8"))

    def test_two_level_requirement_chain(self):
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": 889}]),
            889: self.info(889, deps=[{"modId": 890}]),
            890: self.info(890)})
        self.assertEqual(2, report["summary"]["auto_added"], report)
        self.assertEqual(3, len(rows))
        assert_map = {row["modid"]: row for row in rows}
        self.assertEqual([assert_map[889]["name"]], assert_map[888]["requires"])
        self.assertEqual([assert_map[890]["name"]], assert_map[889]["requires"])

    def test_soft_nexus_cycle_via_existing_parent_does_not_block(self):
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": "889", "modName": "Requirement 889",
                                       "url": "", "externalRequirement": False}]),
            889: self.info(889, deps=[{"modId": "888", "modName": "Parent",
                                       "url": "", "externalRequirement": False}])})
        # Nexus reports requirement IDs as decimal strings. The back-edge to the
        # existing parent is satisfied softly, so the dependency is staged
        # without a hard cycle and the parent is never blocked.
        self.assertEqual(1, report["summary"]["auto_added"], report)
        self.assertEqual(0, report["summary"]["blocked"], report)
        self.assertEqual(0, report["summary"]["warned"])
        by_id = {e["modid"]: e for e in rows}
        self.assertEqual({888, 889}, set(by_id))
        self.assertNotIn("Parent", by_id[889].get("requires", []))
        self.assertTrue(next(e for e in modops.load_json(self.ctx.catalogue)["entries"]
                             if e["modid"] == 888)["enabled"])
        self.assertNotIn("requirement_blocked",
                         modops.load_json(self.ctx.catalogue)["entries"][0])

    def test_external_unknown_warns_but_missing_dlc_still_blocks(self):
        for deps, reason, blocks, warns in (
            ([{"externalRequirement": True, "url": "https://modpub.net/mod/1"}],
             "no approved source adapter", 0, 1),
            ([{"externalRequirement": True, "name": "Dawnguard"}],
             "missing required DLC master", 1, 0)):
            with self.subTest(deps=deps):
                (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
                self.catalog([self.parent()])
                rows, report = requirements.audit(
                    self.ctx, adapter=self.adapter({
                        888: self.info(888, deps=deps)}))
                self.assertEqual(["Parent"] if not blocks else [],
                                 [r["name"] for r in rows])
                self.assertEqual(blocks, report["summary"]["blocked"])
                self.assertEqual(warns, report["summary"]["warned"])
                self.assertIn(reason, json.dumps(report))

    def test_disabled_keep_disabled_and_above_tier_block(self):
        for variant in ({"enabled": False, "keep_disabled": True},
                        {"enabled": True, "tier": 1500}):
            with self.subTest(variant=variant):
                base = self.entry("Framework", kind="local", modid=889, **variant)
                _, report = self.audit({
                    888: self.info(888, deps=[{"modId": 889}])},
                    [base, self.parent()])
                self.assertEqual(0, report["summary"]["blocked"])
                self.assertEqual(1, report["summary"]["warned"])
                stored = modops.load_json(self.ctx.catalogue)
                self.assertTrue(next(row for row in stored["entries"]
                                     if row["modid"] == 888)["enabled"],
                                "a soft requirement must never disable an owner")

    def test_soft_requirement_never_overrides_owner_disabled_catalogue(self):
        disabled = self.entry("Framework", kind="local", modid=889, enabled=False)
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": "889", "modName": "Framework",
                                       "url": "", "externalRequirement": False}])},
            [disabled, self.parent()])
        self.assertEqual(0, report["summary"]["reenabled"], report)
        self.assertEqual(1, report["summary"]["warned"])
        self.assertEqual(["Parent"], [row["name"] for row in rows])
        self.assertFalse(next(row for row in modops.load_json(
            self.ctx.catalogue)["entries"] if row["modid"] == 889)["enabled"])

    def test_missing_tes4_master_no_provider_blocks_parent(self):
        self.catalog([self.parent(plugins=["Parent.esp"])])
        plugin = self.mo2 / "mods" / "Parent" / "Parent.esp"
        plugin.parent.mkdir()
        name = b"UnknownMissing.esm\x00"
        subrecord = b"MAST" + struct.pack("<H", len(name)) + name
        plugin.write_bytes(b"TES4" + struct.pack("<I", len(subrecord)) +
                           bytes(16) + subrecord)
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual([], rows)
        self.assertIn("missing master with no enabled eligible provider", json.dumps(report))

    def test_cache_hit_no_second_network_call(self):
        self.catalog([self.parent()])
        first = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(1, first[1]["fetched"])
        original = self.ctx.catalogue.read_bytes()
        adapter = NexusGithubAdapter(nexus=lambda _:
            (_ for _ in ()).throw(AssertionError("network not allowed")),
            contents=lambda *_: (_ for _ in ()).throw(AssertionError("contents")))
        second = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual(0, second[1]["fetched"])
        self.assertGreaterEqual(second[1]["cached"], 1)
        self.assertEqual(original, self.ctx.catalogue.read_bytes())

    def test_metadata_failure_only_blocks_without_curated_evidence(self):
        broken = {888: OSError("synthetic unreachable")}
        blocked, report = self.audit(broken)
        self.assertEqual([], blocked)
        self.assertIn("requirements metadata unavailable", json.dumps(report))
        enabled = self.entry("Curated", kind="local")
        parent = self.parent(requires=["Curated"])
        rows, fallback = self.audit(broken, [enabled, parent])
        self.assertEqual(2, len(rows))
        self.assertEqual(0, fallback["summary"]["blocked"], fallback)
        self.assertIn("curated requires fallback", json.dumps(fallback))

    def test_candidate_review_and_duplicate_plugin_never_auto_added(self):
        entries = [self.parent()]
        for info in (
            self.info(889, contents=None),
            self.info(889, contents=("Data/Shared.esp",))):
            with self.subTest(contents=info["contents"]):
                (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
                self.catalog(entries + ([self.entry(
                    "Other", plugins=["Shared.esp"])] if info["contents"] else []))
                _, report = requirements.audit(self.ctx, adapter=self.adapter({
                    888: self.info(888, deps=[{"modId": 889}]), 889: info},
                    contents=lambda *_: None))
                self.assertEqual(0, report["summary"]["auto_added"])
                self.assertEqual(0, report["summary"]["blocked"])
                self.assertEqual(1, report["summary"]["warned"])
                self.assertNotIn(889, [r.get("modid") for r in
                                      modops.load_json(self.ctx.catalogue)["entries"]])

    def test_external_github_adapter_verified_only(self):
        self.catalog([self.parent()])
        url = "https://github.com/acme/resource/releases/tag/v2"
        nexus = {888: self.info(888, deps=[
            {"externalRequirement": True, "url": url, "name": "Resource"}])}
        gh = {"name": "Resource", "version": "v2", "metadata_complete": True,
              "files": [{"name": "resource.zip", "digest": "sha256:" + "b" * 64,
                         "browser_download_url":
                         "https://github.com/acme/resource/releases/download/v2/resource.zip"}],
              "contents": ["Textures/resource.dds"]}
        adapter = self.adapter(nexus, github=lambda repo, tag: gh)
        ident = adapter.resolve({"externalRequirement": True, "url": url})
        self.assertEqual("github", ident["kind"])
        rows, report = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual(1, report["summary"]["auto_added"], report)
        gh_row = next(row for row in rows if row.get("kind") == "github")
        self.assertEqual("b" * 64, gh_row["sha256"])
        self.assertEqual("AUTO", adapter.acquire_plan(gh_row)["mode"])
        self.assertEqual("CLICK", adapter.acquire_plan(
            {"kind": "nexus", "modid": 888})["mode"])
        self.assertIsNone(adapter.resolve(
            {"externalRequirement": True, "url": "https://modpub.net/p/123"}))

    def test_post_download_tes4_header_blocks_parent_and_cascade(self):
        parent = self.parent(plugins=["Parent.esp"])
        child = self.entry("Child", requires=["Parent"], plugins=[])
        self.catalog([parent, child])
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(2, len(rows))
        plugin = self.mo2 / "mods" / "Parent" / "Parent.esp"
        plugin.parent.mkdir(parents=True)
        master = b"Unprovided.esm\x00"
        payload = b"MAST" + struct.pack("<H", len(master)) + master
        plugin.write_bytes(b"TES4" + struct.pack("<I", len(payload)) +
                           bytes(16) + payload)
        active = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual([], active)
        state = modops.load_json(self.ctx.catalogue)
        self.assertTrue(all(row["enabled"] for row in state["entries"]),
                        "post-download block is profile-only")
        self.assertGreaterEqual(report["summary"]["blocked"], 2)
        self.assertIn("missing master with no enabled provider",
                      json.dumps(report))
        self.assertTrue((self.ctx.profile_dir / "modops-requirements.json").is_file())

    def test_post_download_tes4_master_provider_satisfies(self):
        parent = self.parent(plugins=["Parent.esp"])
        provider = self.entry("Provider", kind="local", plugins=["Shared.esm"])
        self.catalog([provider, parent])
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        folder = self.mo2 / "mods" / "Parent"
        folder.mkdir()
        target = folder / "Parent.esp"
        master = b"Shared.esm\x00"
        payload = b"MAST" + struct.pack("<H", len(master)) + master
        target.write_bytes(b"TES4" + struct.pack("<I", len(payload)) +
                           bytes(16) + payload)
        provided = self.mo2 / "mods" / "Provider" / "Shared.esm"
        provided.parent.mkdir(parents=True)
        provided.write_bytes(b"TES4" + struct.pack("<I", 0) + bytes(16))
        accepted = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual(2, len(accepted))
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertIn("Shared.esm", json.dumps(report))

    def test_metadata_cache_expires_after_seven_days_and_fileid_change(self):
        self.catalog([self.parent()])
        start = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc)
        calls = []
        adapter = NexusGithubAdapter(
            nexus=lambda modid: (calls.append(modid), self.info(modid))[1],
            contents=lambda *_: ["Textures/known.dds"])
        requirements.audit(self.ctx, adapter=adapter, now=start)
        self.assertEqual([888], calls)
        requirements.audit(self.ctx, adapter=adapter,
                           now=start + dt.timedelta(days=6))
        self.assertEqual([888], calls)
        requirements.audit(self.ctx, adapter=adapter,
                           now=start + dt.timedelta(days=8))
        self.assertEqual([888, 888], calls)
        catalogue = modops.load_json(self.ctx.catalogue)
        catalogue["entries"][0]["fileid"] = 991
        modops.write_catalogue(self.ctx.catalogue, catalogue)
        requirements.audit(self.ctx, adapter=adapter,
                           now=start + dt.timedelta(days=8))
        self.assertEqual([888, 888, 888], calls)

    def test_exclusive_conflict_soft_alternative_keeps_owner_disabled(self):
        conflict = self.entry("Weather Present", kind="local", modid=900,
                              enabled=True)
        disabled = self.entry("Weather Missing", kind="local", modid=889,
                              enabled=False)
        self.ctx.rules = {"exclusive_groups": [
            {"group": "weather", "modids": [900, 889]}]}
        rows, report = self.audit({
            888: self.info(888, deps=[{"modId": "889", "url": "",
                                       "externalRequirement": False}])},
            [conflict, disabled, self.parent()])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(0, report["summary"]["warned"],
                         "declared active alternative should satisfy soft requirement")
        self.assertEqual(0, report["summary"]["reenabled"])
        self.assertEqual({"Weather Present", "Parent"},
                         {row["name"] for row in rows})

    def test_go_invokes_requirement_gate_before_acquire(self):
        class StopAudit(Exception):
            pass
        class FallbackReached(Exception):
            pass
        self.catalog([self.parent()])
        with mock.patch.object(modops.Context, "validate_live"), \
             mock.patch.object(modops, "require_owned_profile"), \
             mock.patch.object(modops, "require_job_breakaway"), \
             mock.patch.object(modops, "file_version", return_value=modops.RUNTIME), \
             mock.patch.object(modops, "ensure_7zip", side_effect=FallbackReached), \
             mock.patch.object(requirements, "audit", side_effect=StopAudit) as auditor:
            with mock.patch("builtins.print") as logger:
                with self.assertRaises(FallbackReached):
                    modops.run_go(self.args)
            auditor.assert_called_once()
            self.assertTrue(any("[requirements] audit unavailable: StopAudit"
                                in str(call) for call in logger.call_args_list))

    def test_go_waits_for_verified_dependency_before_installing_parent(self):
        import modops_stability as stability
        import modops_worldqa
        import modops_requirements as reqmod

        class StopAfterInstall(Exception):
            pass

        parent = self.parent(requires=["Requirement"], plugins=[])
        dependency = self.entry("Requirement", kind="nexus", modid=889,
                                fileid=991, tier=1000)
        self.catalog([parent, dependency])
        entries = modops.read_catalogue(self.ctx)
        events = []
        def fake_install(ctx, entry, archive, replace=False):
            events.append(entry["name"])
            (ctx.mo2 / "mods" / entry["name"]).mkdir(parents=True, exist_ok=True)
        def fake_acquire(ctx, entries, *, on_ready=None, **kwargs):
            parent_entry = next(e for e in entries if e["name"] == "Parent")
            dep_entry = next(e for e in entries if e["name"] == "Requirement")
            on_ready(parent_entry, self.base / "parent.zip")
            self.assertEqual([], events)
            on_ready(dep_entry, self.base / "dependency.zip")
            self.assertEqual(["Requirement", "Parent"], events)
            return {"Parent": self.base / "parent.zip",
                    "Requirement": self.base / "dependency.zip"}
        report = {"summary": {"satisfied": 0, "auto_added": 0,
                              "waiting_for_download": 0, "blocked": 0}}
        patches = [
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "snapshot", return_value=self.base / "fake-snapshot"),
            mock.patch.object(modops, "restore_go_failure"),
            mock.patch.object(modops, "install_one", side_effect=fake_install),
            mock.patch.object(modops, "acquire", side_effect=fake_acquire),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning", return_value=[]),
            mock.patch.object(reqmod, "audit", return_value=(entries, report)),
            mock.patch.object(reqmod, "audit_installed_masters", return_value=entries),
            mock.patch.object(modops, "write_profile", side_effect=StopAfterInstall),
        ]
        import contextlib
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with self.assertRaises(StopAfterInstall):
                modops.run_go(self.args)
        self.assertEqual(["Requirement", "Parent"], events)

    def test_soft_unknown_does_not_orphan_accepted_other_requirement(self):
        requirements_list = [
            {"modId": "889", "modName": "Requirement 889", "url": "",
             "externalRequirement": False},
            {"externalRequirement": True, "url": "https://modpub.net/mod/2"}]
        rows, report = self.audit({
            888: self.info(888, deps=requirements_list),
            889: self.info(889)})
        self.assertEqual({888, 889}, {row["modid"] for row in rows})
        self.assertEqual(1, report["summary"]["auto_added"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertEqual(0, report["summary"]["blocked"])
        catalogue = modops.load_json(self.ctx.catalogue)
        self.assertTrue(any(e.get("modid") == 889 for e in catalogue["entries"]))
        parent = next(e for e in catalogue["entries"] if e["modid"] == 888)
        requirement = next(e for e in catalogue["entries"] if e["modid"] == 889)
        self.assertEqual([requirement["name"]], parent["requires"])
        self.assertTrue(parent["enabled"])
        self.assertIn("no approved source adapter", json.dumps(report))

    def test_soft_unknown_does_not_reenable_disabled_provider(self):
        local = self.entry("Framework", modid=889, kind="local", enabled=False)
        rows, report = self.audit({
            888: self.info(888, deps=[
                {"modId": "889", "modName": "Framework", "url": "",
                 "externalRequirement": False},
                {"externalRequirement": True, "url": "https://modpub.net/mod/2"}])},
            [local, self.parent()])
        self.assertEqual(["Parent"], [row["name"] for row in rows])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertEqual(0, report["summary"]["reenabled"])
        self.assertFalse(next(e for e in modops.load_json(self.ctx.catalogue)["entries"]
                              if e["name"] == "Framework")["enabled"])

    def test_quarantined_catalogue_provider_does_not_satisfy(self):
        provider = self.entry("Framework", kind="local", modid=889)
        receipt = self.mo2 / "mods" / "Framework" / ".modops-install.json"
        receipt.parent.mkdir(parents=True)
        modops.write_json(receipt, {"schema": "fixture", "status": "COMPLETE"})
        self.catalog([provider, self.parent()])
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json",
                          {"Framework": modops.sha256(receipt)})
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({
                888: self.info(888, deps=[{"modId": 889}])}))
        self.assertEqual({"Framework", "Parent"}, {row["name"] for row in rows})
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertTrue(next(e for e in modops.load_json(self.ctx.catalogue)["entries"]
                             if e["name"] == "Parent")["enabled"],
                        "quarantine of a provider must not disable the soft parent")
        self.assertIn("quarantined by startup isolation", json.dumps(report))

    def test_post_download_master_failure_cascades_to_dependents(self):
        source = self.entry("Source", kind="local", plugins=["Source.esp"])
        dependent = self.entry("Dependent", kind="local",
                               plugins=["Dependent.esp"])
        self.catalog([source, dependent])
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({}))
        self.assertEqual(2, len(rows))

        def plugin(mod, filename, masters):
            folder = self.mo2 / "mods" / mod
            folder.mkdir(parents=True, exist_ok=True)
            records = b"".join(
                b"MAST" + struct.pack("<H", len(raw)) + raw
                for raw in [name.encode("ascii") + bytes((0,)) for name in masters])
            (folder / filename).write_bytes(
                b"TES4" + struct.pack("<I", len(records)) + bytes(16) + records)

        plugin("Source", "Source.esp", ["Missing.esm"])
        plugin("Dependent", "Dependent.esp", ["Source.esp"])
        result = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual([], result)
        self.assertEqual(2, report["summary"]["blocked"])
        self.assertIn("dependency was blocked after archive inspection",
                      json.dumps(report))
        self.assertTrue(all(item["enabled"] for item in
                            modops.load_json(self.ctx.catalogue)["entries"]),
                        "master cascade may filter this run, not mutate catalogue")

    def test_post_download_malformed_tes4_is_not_accepted_as_masterless(self):
        row = self.entry("Broken", kind="local", plugins=["Broken.esp"])
        self.catalog([row])
        selected, report = requirements.audit(
            self.ctx, adapter=self.adapter({}))
        path = self.mo2 / "mods" / "Broken" / "Broken.esp"
        path.parent.mkdir(parents=True)
        # MAST promises 12 bytes but contains 2; the bounded TES4 reader rejects it.
        payload = b"MAST" + struct.pack("<H", 12) + b"xx"
        path.write_bytes(b"TES4" + struct.pack("<I", len(payload)) +
                         bytes(16) + payload)
        self.assertEqual([], requirements.audit_installed_masters(
            self.ctx, selected, report))
        self.assertIn("unverified master header", json.dumps(report))

    def test_unknown_external_url_never_falls_back_to_supplied_modid(self):
        provider = NexusGithubAdapter()
        self.assertIsNone(provider.resolve({
            "url": "https://unsupported.invalid/resource",
            "modId": 889, "externalRequirement": False}))
        self.assertEqual("nexus", provider.resolve({"modId": 889})["kind"])

    def test_offline_audit_with_no_cache_does_not_touch_catalogue(self):
        self.catalog([self.parent()])
        before = self.ctx.catalogue.read_bytes()
        rows, result = requirements.audit(
            self.ctx, adapter=self.adapter({}), offline=True, persist=False)
        self.assertEqual([], rows)
        self.assertEqual(0, result["fetched"])
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        self.assertFalse((self.ctx.profile_dir / "modops-requirements.json").exists())


    def test_r2_production_batch_uses_requirements_only_aliases(self):
        calls = []
        payload = {
            "r0": {"modRequirements": {
                "nexusRequirements": {"nodes": [{"modId": 889, "modName": "Dependency"}]},
                "dlcRequirements": []}},
            "r1": {"modRequirements": {
                "nexusRequirements": {"nodes": []},
                "dlcRequirements": [{"gameExpansion": {"name": "Dawnguard"}}]}}}
        def fake_graphql(query, variables):
            calls.append((query, variables))
            return payload
        with mock.patch.object(modops, "nexus_query", side_effect=fake_graphql):
            result = NexusGithubAdapter().requirements_batch([888, 900])
        self.assertEqual(1, len(calls))
        self.assertIn('r0:mod(modId:"888"', calls[0][0])
        self.assertIn('r1:mod(modId:"900"', calls[0][0])
        self.assertIn("modRequirements", calls[0][0])
        self.assertIn("dlcRequirements{gameExpansion{name}}", calls[0][0])
        self.assertNotIn("dlcName", calls[0][0])
        self.assertNotIn("modFiles", calls[0][0])
        self.assertNotIn("translations", calls[0][0])
        self.assertNotIn("modFileContents", calls[0][0])
        self.assertEqual(889, result[888]["requirements"][0]["modId"])
        self.assertEqual("Dawnguard", result[900]["requirements"][0]["name"])

    def test_l2_global_graphql_validation_halts_without_negative_cache(self):
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(30)]
        self.catalog(rows)
        before = self.ctx.catalogue.read_bytes()
        calls = []
        def schema_error(query, variables):
            calls.append(query)
            return {"errors": [{"message": "Cannot query field dlcName",
                                 "extensions": {"code": "undefinedField"}}]}
        with mock.patch.object(modops, "nexus_query", side_effect=schema_error), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            chosen, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual([], chosen)
        self.assertEqual(1, len(calls), "global schema failure stops, not bisects")
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        cache = modops.load_json(
            self.ctx.profile_dir / "modops-requirements-cache.json")
        self.assertEqual(requirements.CACHE_SCHEMA, cache["schema"])
        self.assertEqual({}, cache["items"], "no schema errors negative-cached")

    def test_l2_old_schema_poisoned_rows_are_ignored(self):
        self.catalog([self.parent()])
        path = self.ctx.profile_dir / "modops-requirements-cache.json"
        key = requirements._cache_key(888, 990, "1.0")
        modops.write_json(path, {
            "schema": "modops.requirements-cache.v1",
            "cursor": 17,
            "items": {key: {"checked_utc": "2026-11-11T14:00:00+00:00",
                            "data": {"requirements_unverified": True,
                                     "requirements": [], "failure": "ModopsError"}}}})
        calls = []
        def healthy(query, variables):
            calls.append(query)
            return {"r0": {"modRequirements": {
                "nexusRequirements": {"nodes": []}, "dlcRequirements": []}}}
        with mock.patch.object(modops, "nexus_query", side_effect=healthy), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            selected, result = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(1, len(calls))
        self.assertEqual(["Parent"], [e["name"] for e in selected])
        self.assertEqual(0, result["cached"])
        self.assertEqual(0, result["summary"]["unverified_this_run"])
        cache = modops.load_json(path)
        self.assertEqual(requirements.CACHE_SCHEMA, cache["schema"])
        self.assertFalse(cache["items"][key]["data"].get("requirements_unverified"))

    def test_l2_official_modops_graphql_error_marker_halts(self):
        self.catalog([self.parent()])
        def fail(query, variables):
            raise modops.ModopsError(
                "Nexus GraphQL metadata error; never downloading from website")
        with mock.patch.object(modops, "nexus_query", side_effect=fail), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            _, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(1, report["fetched"])
        self.assertEqual(1, report["metadata_failures"])
        self.assertEqual({}, modops.load_json(
            self.ctx.profile_dir / "modops-requirements-cache.json")["items"])

    def test_r2_preexisting_hourly_quota_delay_skips_without_sleep(self):
        import time
        self.catalog([self.parent()])
        original = self.ctx.catalogue.read_bytes()
        with mock.patch.object(modops, "_nexus_next_call",
                               time.monotonic() + 120), \
             mock.patch.object(modops, "nexus_query",
                               side_effect=AssertionError("must not make live call")):
            selected, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual([], selected)
        self.assertTrue(report["budget_exhausted"])
        self.assertEqual(0, report["fetched"])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())

    def test_r1_outage_then_recovery_never_changes_catalogue_or_disables_installed(self):
        import http.client
        a = self.entry("Stable", kind="nexus", modid=888, fileid=990)
        b = self.entry("Other", kind="nexus", modid=889, fileid=991)
        child = self.entry("Dependent", kind="local", requires=["Stable"])
        self.catalog([a, b, child])
        for name in ("Stable", "Other"):
            (self.mo2 / "mods" / name).mkdir(parents=True)
        baseline = self.ctx.catalogue.read_bytes()
        outage = NexusGithubAdapter(nexus=lambda _:
            (_ for _ in ()).throw(http.client.IncompleteRead(b"", 12)))
        first, record = requirements.audit(self.ctx, adapter=outage)
        self.assertEqual({"Stable", "Other", "Dependent"},
                         {entry["name"] for entry in first})
        self.assertEqual(0, record["summary"]["blocked"])
        self.assertGreater(record["metadata_failures"], 0)
        self.assertEqual(baseline, self.ctx.catalogue.read_bytes())
        healthy = NexusGithubAdapter(nexus=lambda modid:
            self.info(modid, name="Stable" if modid == 888 else "Other"))
        second, report = requirements.audit(self.ctx, adapter=healthy)
        self.assertEqual(3, len(second))
        self.assertEqual(0, report["summary"]["unverified_this_run"])
        self.assertEqual(baseline, self.ctx.catalogue.read_bytes())
        self.assertTrue(all(row.get("enabled", True)
                            for row in modops.load_json(self.ctx.catalogue)["entries"]))

    def test_r1_new_unknown_is_only_skipped_in_memory(self):
        self.catalog([self.parent()])
        original = self.ctx.catalogue.read_bytes()
        offline = NexusGithubAdapter(nexus=lambda _:
            (_ for _ in ()).throw(RuntimeError("outage")))
        rows, report = requirements.audit(self.ctx, adapter=offline)
        self.assertEqual([], rows)
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["unverified_this_run"])
        self.assertEqual("REQUIREMENTS_UNVERIFIED_THIS_RUN",
                         report["parents"][0]["state"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())
        returned, recovered = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(["Parent"], [row["name"] for row in returned])
        self.assertEqual(0, recovered["summary"]["unverified_this_run"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())

    def test_r2_thousand_entry_cold_audit_budget_and_cursor(self):
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(1000)]
        self.catalog(rows)
        self.ctx.requirements_call_budget = 35
        original = self.ctx.catalogue.read_bytes()
        calls = []
        def fake(mid):
            calls.append(mid)
            return {"requirements": []}
        adapter = NexusGithubAdapter(nexus=fake)
        selected, first = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual(35, len(calls))
        self.assertEqual(35, len(selected))
        self.assertEqual(0, first["summary"]["blocked"])
        self.assertEqual(965, first["summary"]["unverified_this_run"])
        self.assertTrue(first["budget_exhausted"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())
        selected2, second = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual(70, len(calls))
        self.assertEqual(70, len(set(calls)), "resume at uncached catalogue entries")
        self.assertEqual(70, len(selected2))
        self.assertEqual(0, second["summary"]["blocked"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())

    def test_r2_negative_one_day_cache_and_stale_good(self):
        self.catalog([self.parent()])
        started = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc)
        calls = []
        adapter = NexusGithubAdapter(nexus=lambda mid: (
            calls.append(mid), {"requirements_unverified": True,
                                "requirements": []})[1])
        requirements.audit(self.ctx, adapter=adapter, now=started)
        requirements.audit(self.ctx, adapter=adapter,
                           now=started + dt.timedelta(hours=20))
        self.assertEqual([888], calls)
        requirements.audit(self.ctx, adapter=adapter,
                           now=started + dt.timedelta(days=2))
        self.assertEqual([888, 888], calls)
        self.catalog([self.parent()])
        healthy = self.adapter({888: self.info(888)})
        requirements.audit(self.ctx, adapter=healthy,
                           now=started + dt.timedelta(days=4))
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        with mock.patch.object(healthy, "requirements_batch",
                               side_effect=RuntimeError("synthetic outage")):
            selected, report = requirements.audit(
                self.ctx, adapter=healthy,
                now=started + dt.timedelta(days=13))
        self.assertEqual(["Parent"], [x["name"] for x in selected])
        self.assertEqual(0, report["summary"]["blocked"])

    def test_r3_exception_types_and_corrupt_cache_never_persist_block(self):
        import http.client
        for error in (http.client.IncompleteRead(b"x", 2),
                      RuntimeError("fake service down"), TypeError("wrong metadata")):
            with self.subTest(error=type(error).__name__):
                self.catalog([self.parent()])
                self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
                path = self.ctx.profile_dir / "modops-requirements-cache.json"
                path.write_text("{invalid", encoding="utf-8")
                before = self.ctx.catalogue.read_bytes()
                adapter = NexusGithubAdapter(nexus=lambda _:
                    (_ for _ in ()).throw(error))
                current, info = requirements.audit(self.ctx, adapter=adapter)
                self.assertEqual([], current)
                self.assertEqual(0, info["summary"]["blocked"])
                self.assertEqual(before, self.ctx.catalogue.read_bytes())

    def test_r3_catalogue_write_failure_restores_owner_bytes(self):
        self.catalog([self.parent()])
        before = self.ctx.catalogue.read_bytes()
        adapter = self.adapter({888: self.info(888, deps=[{"modId": 889}]),
                                889: self.info(889)})
        with mock.patch.object(modops, "write_catalogue",
                               side_effect=OSError("synthetic disk failure")):
            with self.assertRaisesRegex(OSError, "synthetic disk failure"):
                requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual(before, self.ctx.catalogue.read_bytes())

    def test_r1_migrate_legacy_requirement_block_only(self):
        old = self.parent(enabled=False, requirement_blocked=["old dependency"])
        owner_disabled = self.entry("Owner", kind="local", enabled=False)
        self.catalog([old, owner_disabled])
        before = self.ctx.catalogue.read_bytes()
        selected, report = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(["Parent"], [entry["name"] for entry in selected])
        self.assertEqual(["Parent"], report["legacy_restored"])
        saved = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertTrue(saved[0]["enabled"])
        self.assertNotIn("requirement_blocked", saved[0])
        self.assertFalse(saved[1]["enabled"])
        self.assertNotEqual(before, self.ctx.catalogue.read_bytes())
        retained = self.ctx.catalogue.read_bytes()
        requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(retained, self.ctx.catalogue.read_bytes())

    def test_n2_shared_parent_provenance_and_backup_retention(self):
        entries = [self.entry("P" + str(i), kind="nexus", modid=1000 + i)
                   for i in range(10)]
        self.catalog(entries)
        mapping = {1000 + i: self.info(1000 + i, deps=[{"modId": 889}])
                   for i in range(10)}
        mapping[889] = self.info(889)
        selected, report = requirements.audit(
            self.ctx, adapter=self.adapter(mapping))
        self.assertEqual(1, report["summary"]["auto_added"], report)
        dep = next(row for row in selected if row.get("modid") == 889)
        self.assertEqual({"P" + str(i) for i in range(10)},
                         set(dep["auto_requirement_of"]))
        self.assertTrue(Path(report["catalogue_backup"]).is_relative_to(
            self.ctx.backup))
        self.assertEqual([], list(self.ctx.catalogue.parent.glob(
            "*.backup-requirements-*")))
        for i in range(8):
            changed = modops.load_json(self.ctx.catalogue)
            changed["requirements_synthetic_revision"] = i
            requirements._backup_catalogue(self.ctx, changed)
        backups = list((self.ctx.backup / "requirements").glob(
            "modlist-catalog-*.json"))
        self.assertLessEqual(len(backups), 5)

    def test_scheduled_provider_with_verified_archive_is_not_absent(self):
        parent = self.entry("Parent", kind="local", plugins=["Parent.esp"],
                            requires=["Pending"])
        pending = self.entry("Pending", kind="local")
        self.catalog([parent, pending])
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Parent\n-Pending\n", encoding="utf-8")
        self.assertEqual([], requirements.deactivate_waiting_parents(
            self.ctx, [parent, pending], pending_providers={"Pending"}))
        self.assertTrue(modlist.read_text(encoding="utf-8").startswith("+Parent"))
        self.assertEqual(["Parent"], requirements.deactivate_waiting_parents(
            self.ctx, [parent, pending], pending_providers={"Other"}, dry_run=True))

    def test_scheduled_provider_names_need_verified_cache_archive(self):
        cache = self.mo2.parent / "dl-cache"
        cache.mkdir(parents=True)
        archive = cache / "prov.7z"
        archive.write_bytes(b"provider")
        row = {"kind": "nexus", "modid": 5, "fileid": 6, "size": 8,
               "sha256": modops.sha256(archive), "md5": modops.md5(archive)}
        self.ctx.download_cache = cache
        provider = self.entry("Prov", kind="nexus", modid=5, fileid=6, archive="prov.7z")
        with mock.patch.object(modops, "cache_index", return_value={"prov.7z": row}):
            self.assertEqual({"prov"}, modops.scheduled_provider_names(self.ctx, [provider]))
            row["md5"] = "0" * 32
            self.assertEqual(set(), modops.scheduled_provider_names(self.ctx, [provider]))

    def test_n1_pending_parent_deactivated_before_acquire(self):
        parent = self.entry("Parent", kind="local", plugins=["Parent.esp"],
                            requires=["Pending"])
        pending = self.entry("Pending", kind="local")
        self.catalog([parent, pending])
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Parent\n-Pending\n", encoding="utf-8")
        plugins.write_text("*Parent.esp\n", encoding="utf-8")
        before = self.ctx.catalogue.read_bytes()
        found = requirements.deactivate_waiting_parents(self.ctx, [parent, pending])
        self.assertEqual(["Parent"], found)
        self.assertTrue(modlist.read_text(encoding="utf-8").startswith("-Parent"))
        self.assertEqual("Parent.esp\n", plugins.read_text(encoding="utf-8"))
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        # A verified arrival is re-enabled by the existing final write_profile.
        (self.mo2 / "mods" / "Pending").mkdir(parents=True)
        with mock.patch.object(modops, "requires_install", return_value=False):
            self.assertEqual([], requirements.deactivate_waiting_parents(
                self.ctx, [parent, pending]))
        (self.mo2 / "mods" / "Parent" / "Parent.esp").write_bytes(
            b"TES4" + struct.pack("<I", 0) + bytes(16))
        modops.write_profile(self.ctx, [parent, pending])
        self.assertIn("+Parent", modlist.read_text(encoding="utf-8"))
        self.assertIn("*Parent.esp", plugins.read_text(encoding="utf-8"))

    def test_f1_q2_old_version_keeps_framework_and_child_active(self):
        updated = self.entry("Requirement 2.0", kind="local")
        framework = self.entry("Framework", kind="local",
                               plugins=["Framework.esm"], requires=["Requirement 2.0"])
        child = self.entry("Child", kind="local", plugins=["Child.esp"],
                           requires=["Framework"])
        self.catalog([updated, framework, child])
        for name in ("Requirement 1.0", "Framework", "Child"):
            (self.mo2 / "mods" / name).mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Requirement 1.0\n+Framework\n+Child\n", encoding="utf-8")
        plugins.write_text("*Framework.esm\n*Child.esp\n", encoding="utf-8")
        before = (modlist.read_bytes(), plugins.read_bytes())
        self.assertEqual([], requirements.deactivate_waiting_parents(
            self.ctx, [updated, framework, child]))
        self.assertEqual(before, (modlist.read_bytes(), plugins.read_bytes()))

    def test_f1_q3_fileid_update_and_incomplete_payload_deactivate_zero(self):
        requirement = self.entry("Address Library", kind="nexus",
                                 modid=32444, fileid=2)
        parents = [self.entry("User" + str(i), kind="local",
                              requires=["Address Library"]) for i in range(5)]
        self.catalog([requirement] + parents)
        for name in ["Address Library"] + [row["name"] for row in parents]:
            (self.mo2 / "mods" / name).mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("".join("+" + row["name"] + "\n"
                                   for row in [requirement] + parents), encoding="utf-8")
        before = modlist.read_bytes()
        with mock.patch.object(modops, "requires_install",
                               side_effect=AssertionError("readiness must be read-only")), \
             mock.patch.object(modops, "installed_meta",
                               return_value={"fileid": 1}):
            self.assertEqual([], requirements.deactivate_waiting_parents(
                self.ctx, [requirement] + parents))
        self.assertEqual(before, modlist.read_bytes())

    def test_fix9_n1_disabled_plugin_is_no_surviving_master_owner(self):
        missing = self.entry("Missing dependency")
        framework = self.entry("Framework", kind="local", plugins=["Framework.esm"],
                               requires=["Missing dependency"])
        spare = self.entry("Spare", kind="local", plugins=["Framework.esm"],
                           disabled_plugins=["Framework.esm"])
        child = self.entry("Child", kind="local", plugins=["Child.esp"])
        self.catalog([missing, framework, spare, child])
        master = b"MAST" + struct.pack("<H", len(b"Framework.esm\0")) + b"Framework.esm\0"
        for row, plugin, extra in ((framework, "Framework.esm", b""),
                                   (spare, "Framework.esm", b""),
                                   (child, "Child.esp", master)):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True)
            (folder / plugin).write_bytes(
                b"TES4" + struct.pack("<I", len(extra)) + bytes(16) + extra)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("-Missing dependency\n+Framework\n+Spare\n+Child\n",
                           encoding="utf-8")
        plugins.write_text("*Framework.esm\n*Child.esp\n", encoding="utf-8")
        affected = requirements.deactivate_waiting_parents(
            self.ctx, [missing, framework, spare, child])
        self.assertIn("Child", affected)
        self.assertIn("-Child", modlist.read_text(encoding="utf-8"))

    def test_f1_never_installed_master_cascades_through_tes4_edge(self):
        missing = self.entry("Missing dependency")
        framework = self.entry("Framework", kind="local", plugins=["Framework.esm"],
                               requires=["Missing dependency"])
        child = self.entry("Child", kind="local", plugins=["Child.esp"])
        self.catalog([missing, framework, child])
        for row in (framework, child):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True)
            for plugin in row["plugins"]:
                extra = (b"MAST" + struct.pack("<H", len(b"Framework.esm\0")) +
                         b"Framework.esm\0") if row is child else b""
                (folder / plugin).write_bytes(
                    b"TES4" + struct.pack("<I", len(extra)) + bytes(16) + extra)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("-Missing dependency\n+Framework\n+Child\n",
                           encoding="utf-8")
        plugins.write_text("*Framework.esm\n*Child.esp\n", encoding="utf-8")
        affected = requirements.deactivate_waiting_parents(
            self.ctx, [missing, framework, child])
        self.assertEqual(["Child", "Framework"], affected)
        self.assertIn("-Framework", modlist.read_text(encoding="utf-8"))
        self.assertIn("-Child", modlist.read_text(encoding="utf-8"))
        self.assertEqual("Framework.esm\nChild.esp\n",
                         plugins.read_text(encoding="utf-8"))
        # If a failed go restores profile text, the existing re-deactivation
        # path must safely reinstate both disables.
        modlist.write_text("-Missing dependency\n+Framework\n+Child\n",
                           encoding="utf-8")
        plugins.write_text("*Framework.esm\n*Child.esp\n", encoding="utf-8")
        self.assertEqual(["Child", "Framework"],
                         requirements.deactivate_waiting_parents(
                             self.ctx, [missing, framework, child]))
        self.assertIn("-Child", modlist.read_text(encoding="utf-8"))
        self.assertNotIn("*Child.esp", plugins.read_text(encoding="utf-8"))

    def test_f1_protected_or_blast_refusal_leaves_profile_identical(self):
        missing = self.entry("Missing dependency")
        protected = self.entry("Framework", protected_framework=True,
                               requires=["Missing dependency"])
        self.catalog([missing, protected])
        (self.mo2 / "mods" / "Framework").mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Framework\n-Missing dependency\n", encoding="utf-8")
        baseline = modlist.read_bytes()
        with self.assertRaisesRegex(modops.ModopsError,
                                    "protected framework/master"):
            requirements.deactivate_waiting_parents(self.ctx, [missing, protected])
        self.assertEqual(baseline, modlist.read_bytes())
        parents = [self.entry("User" + str(i), kind="local",
                              requires=["Missing dependency"]) for i in range(26)]
        self.catalog([missing] + parents)
        for row in parents:
            (self.mo2 / "mods" / row["name"]).mkdir(parents=True)
        modlist.write_text("".join("+" + row["name"] + "\n"
                                   for row in parents) +
                           "-Missing dependency\n", encoding="utf-8")
        baseline = modlist.read_bytes()
        with self.assertRaisesRegex(modops.ModopsError, "more than 25"):
            requirements.deactivate_waiting_parents(self.ctx, [missing] + parents)
        self.assertEqual(baseline, modlist.read_bytes())

    def test_f2_poison_alias_bisected_and_cached_one_day(self):
        import re
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(120)]
        self.catalog(rows)
        poison = 100030
        original = self.ctx.catalogue.read_bytes()
        calls = []
        def fake_graphql(query, variables):
            calls.append(query)
            aliases = [(int(alias), int(mid)) for alias, mid in
                       re.findall(r'r(\d+):mod\(modId:"(\d+)"', query)]
            if any(modid == poison for _, modid in aliases):
                raise modops.ModopsError("Nexus GraphQL metadata error")
            return {"r" + str(index): {"modRequirements": {
                "nexusRequirements": {"nodes": []}, "dlcRequirements": []}}
                for index, _ in aliases}
        with mock.patch.object(modops, "nexus_query",
                               side_effect=fake_graphql), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            selected, first = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
            self.assertEqual(119, len(selected))
            self.assertEqual(1, first["summary"]["unverified_this_run"])
            self.assertEqual(0, first["summary"]["blocked"])
            self.assertLess(len(calls), 35)
            self.assertEqual(original, self.ctx.catalogue.read_bytes())
            before = len(calls)
            second, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(119, len(second))
        self.assertEqual(before, len(calls), "poison ID negative cached for one day")
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["unverified_this_run"])

    def test_f2_transport_failure_stops_run_without_negative_cache(self):
        import re
        import urllib.error
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(30)]
        self.catalog(rows)
        original = self.ctx.catalogue.read_bytes()
        calls = []
        def bad(query, _):
            calls.append(query)
            raise urllib.error.URLError("synthetic network outage")
        with mock.patch.object(modops, "nexus_query", side_effect=bad), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            selected, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(0, len(selected))
        self.assertEqual(1, len(calls), "stop on network failure, do not bisect")
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(original, self.ctx.catalogue.read_bytes())
        def good(query, _):
            aliases = [(int(alias), int(mid)) for alias, mid in
                       re.findall(r'r(\d+):mod\(modId:"(\d+)"', query)]
            return {"r" + str(index): {"modRequirements": {
                "nexusRequirements": {"nodes": []}, "dlcRequirements": []}}
                for index, _ in aliases}
        with mock.patch.object(modops, "nexus_query", side_effect=good), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            recovered, _ = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(30, len(recovered), "transport error is not negative cached")

    def test_f2_bisection_costs_count_toward_hard_call_budget(self):
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(40)]
        self.catalog(rows)
        self.ctx.requirements_call_budget = 3
        calls = []
        def graphql(query, _):
            calls.append(query)
            raise modops.ModopsError("Nexus GraphQL metadata error")
        with mock.patch.object(modops, "nexus_query", side_effect=graphql), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            _, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter())
        self.assertLessEqual(len(calls), 3)
        self.assertLessEqual(report["fetched"], 3)
        self.assertTrue(report["budget_exhausted"])
        self.assertEqual(0, report["summary"]["blocked"])

    def test_f3_capacity_error_is_not_swallowed_by_requirements_fallback(self):
        self.catalog([self.parent()])
        cap = modops.ModopsError("synthetic capacity overflow")
        with mock.patch.object(modops.Context, "validate_live"), \
             mock.patch.object(modops, "require_owned_profile"), \
             mock.patch.object(modops, "require_job_breakaway"), \
             mock.patch.object(modops, "file_version", return_value=modops.RUNTIME), \
             mock.patch.object(requirements, "audit",
                               return_value=([self.parent()], {
                                   "summary": {"satisfied": 0, "auto_added": 0,
                                               "waiting_for_download": 0, "blocked": 0}})), \
             mock.patch.object(modops, "enforce_install_budget",
                               side_effect=[None, cap]) as budget, \
             mock.patch.object(modops, "ensure_7zip",
                               side_effect=AssertionError("must stop before tools")):
            with self.assertRaisesRegex(modops.ModopsError, "capacity overflow"):
                modops.run_go(self.args)
        self.assertEqual(2, budget.call_count)

    def test_f1_old_receipt_modid_matches_newly_renamed_catalogue(self):
        newest = self.entry("Modern Framework", kind="nexus",
                            modid=12345, fileid=20)
        parent = self.entry("Parent", kind="local",
                            requires=["Modern Framework"])
        self.catalog([newest, parent])
        legacy = self.mo2 / "mods" / "Old Unrelated Title"
        legacy.mkdir(parents=True)
        modops.write_json(legacy / ".modops-install.json",
                          {"modid": 12345, "fileid": 19,
                           "name": "Old Unrelated Title"})
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Parent\n+Old Unrelated Title\n",
                           encoding="utf-8")
        before = modlist.read_bytes()
        self.assertEqual([], requirements.deactivate_waiting_parents(
            self.ctx, [newest, parent]))
        self.assertEqual(before, modlist.read_bytes())

    def test_f3_capacity_gate_remains_fatal_on_curated_audit_fallback(self):
        self.catalog([self.parent()])
        with mock.patch.object(modops.Context, "validate_live"), \
             mock.patch.object(modops, "require_owned_profile"), \
             mock.patch.object(modops, "require_job_breakaway"), \
             mock.patch.object(modops, "file_version", return_value=modops.RUNTIME), \
             mock.patch.object(requirements, "audit",
                               side_effect=RuntimeError("synthetic bad audit")), \
             mock.patch.object(modops, "enforce_install_budget",
                               side_effect=[None, modops.ModopsError(
                                   "synthetic fallback capacity overflow")]) as budget, \
             mock.patch.object(modops, "ensure_7zip",
                               side_effect=AssertionError("must stop before tools")):
            with self.assertRaisesRegex(modops.ModopsError,
                                        "fallback capacity overflow"):
                modops.run_go(self.args)
        self.assertEqual(2, budget.call_count)

    def test_f1_run_go_redeactivates_chain_after_snapshot_restore(self):
        import contextlib
        import modops_stability as stability
        import modops_worldqa

        class StopAfterInstall(Exception):
            pass

        missing = self.entry("Pending", kind="local")
        parent = self.entry("Parent", kind="local", plugins=["Parent.esp"],
                            requires=["Pending"])
        self.catalog([missing, parent])
        entries = modops.read_catalogue(self.ctx)
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        def reset():
            modlist.write_text("+Parent\n-Pending\n", encoding="utf-8")
            plugins.write_text("*Parent.esp\n", encoding="utf-8")
        reset()
        restored = []
        def fake_restore(*args):
            restored.append(True)
            reset()
        report = {"summary": {"satisfied": 0, "auto_added": 0,
                              "waiting_for_download": 0, "blocked": 0}}
        patches = [
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "snapshot", return_value=self.base / "snapshot"),
            mock.patch.object(modops, "restore_go_failure", side_effect=fake_restore),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning", return_value=[]),
            mock.patch.object(requirements, "audit", return_value=(entries, report)),
            mock.patch.object(requirements, "audit_installed_masters",
                              return_value=entries),
            mock.patch.object(modops, "write_profile", side_effect=StopAfterInstall),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with self.assertRaises(StopAfterInstall):
                modops.run_go(self.args)
        self.assertEqual([True], restored)
        self.assertIn("-Parent", modlist.read_text(encoding="utf-8"))
        self.assertNotIn("*Parent.esp", plugins.read_text(encoding="utf-8"))
        self.assertTrue(modops.load_json(self.ctx.catalogue)["entries"][1]["enabled"])

    def test_f2_cursor_rotates_even_if_transport_failure_caches_nothing(self):
        import re
        import urllib.error
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(60)]
        self.catalog(rows)
        starts = []
        def fail(query, unused):
            first = re.search(r'r0:mod\(modId:"(\d+)"', query)
            starts.append(int(first.group(1)))
            raise urllib.error.URLError("synthetic network outage")
        with mock.patch.object(modops, "nexus_query", side_effect=fail), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            requirements.audit(self.ctx, adapter=NexusGithubAdapter())
            requirements.audit(self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual([100000, 100012], starts)
        cached = modops.load_json(self.ctx.profile_dir /
                                  "modops-requirements-cache.json")
        self.assertEqual(24, cached["cursor"])
        self.assertEqual({}, cached["items"],
                         "transport failures must not negative-cache any modid")

    def test_g1_unrelated_cht_duplicate_master_group_does_not_block_leaf(self):
        def tes4(masters=()):
            payload = b""
            for master in masters:
                raw = master.encode("ascii") + b"\0"
                payload += b"MAST" + struct.pack("<H", len(raw)) + raw
            return b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload

        base = self.entry("USSEP Framework", kind="local",
                          plugins=["SharedUSSEP.esm"])
        cht = self.entry("CHT USSEP Overlay", kind="translation",
                         plugins=["SharedUSSEP.esm"])
        leaf = self.entry("EVG Conditional Idles", kind="local",
                          plugins=["Leaf.esp"], requires=["Brand New Requirement 1.0"])
        unrelated = self.entry("Unrelated", kind="local",
                               plugins=["Unrelated.esp"])
        self.catalog([base, cht, leaf, unrelated])
        for entry in (base, cht, leaf, unrelated):
            folder = self.mo2 / "mods" / entry["name"]
            folder.mkdir(parents=True, exist_ok=True)
            for plugin in entry["plugins"]:
                (folder / plugin).write_bytes(
                    tes4(["SharedUSSEP.esm"] if entry is leaf else []))
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+USSEP Framework\n+CHT USSEP Overlay\n"
                           "+EVG Conditional Idles\n+Unrelated\n", encoding="utf-8")
        plugins.write_text("*SharedUSSEP.esm\n*Leaf.esp\n*Unrelated.esp\n",
                           encoding="utf-8")
        result = requirements.deactivate_waiting_parents(
            self.ctx, [base, cht, leaf, unrelated])
        self.assertEqual(["EVG Conditional Idles"], result)
        self.assertIn("+USSEP Framework", modlist.read_text(encoding="utf-8"))
        self.assertIn("+CHT USSEP Overlay", modlist.read_text(encoding="utf-8"))
        self.assertIn("+Unrelated", modlist.read_text(encoding="utf-8"))
        self.assertIn("-EVG Conditional Idles", modlist.read_text(encoding="utf-8"))
        self.assertIn("*SharedUSSEP.esm", plugins.read_text(encoding="utf-8"))
        self.assertNotIn("*Leaf.esp", plugins.read_text(encoding="utf-8"))

    def test_h1_shared_plugin_kept_active_when_only_overlay_waits(self):
        framework = self.entry("USSEP Framework", kind="local",
                               plugins=["SharedUSSEP.esm"],
                               requires=["Brand New Requirement 1.0"])
        overlay = self.entry("CHT USSEP Overlay", kind="translation",
                             plugins=["SharedUSSEP.esm"])
        self.catalog([framework, overlay])
        for row in (framework, overlay):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "SharedUSSEP.esm").write_bytes(
                b"TES4" + struct.pack("<I", 0) + bytes(16))
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+USSEP Framework\n+CHT USSEP Overlay\n",
                           encoding="utf-8")
        plugins.write_text("*SharedUSSEP.esm\n", encoding="utf-8")
        before = modlist.read_bytes(), plugins.read_bytes()
        affected = requirements.deactivate_waiting_parents(
            self.ctx, [framework, overlay])
        self.assertEqual(["USSEP Framework"], affected)
        self.assertNotEqual(before[0], modlist.read_bytes())
        self.assertIn("-USSEP Framework", modlist.read_text(encoding="utf-8"))
        self.assertIn("+CHT USSEP Overlay", modlist.read_text(encoding="utf-8"))
        self.assertEqual(before[1], plugins.read_bytes(),
                         "another enabled owner keeps the shared plugin active")

    def test_g1_whole_owner_group_can_be_deactivated_together(self):
        framework = self.entry("Framework", kind="local",
                               plugins=["Shared.esm"], requires=["New Requirement"])
        overlay = self.entry("CHT Overlay", kind="translation",
                             plugins=["Shared.esm"], requires=["New Requirement"])
        self.catalog([framework, overlay])
        for row in (framework, overlay):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "Shared.esm").write_bytes(
                b"TES4" + struct.pack("<I", 0) + bytes(16))
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Framework\n+CHT Overlay\n", encoding="utf-8")
        plugins.write_text("*Shared.esm\n", encoding="utf-8")
        affected = requirements.deactivate_waiting_parents(
            self.ctx, [framework, overlay])
        self.assertEqual(["CHT Overlay", "Framework"], affected)
        self.assertNotIn("+Framework", modlist.read_text(encoding="utf-8"))
        self.assertNotIn("+CHT Overlay", modlist.read_text(encoding="utf-8"))
        self.assertNotIn("*Shared.esm", plugins.read_text(encoding="utf-8"))

    def test_n1_part1_is_not_an_installed_part2_requirement(self):
        expected = self.entry("Engine Fixes Part 2", kind="local")
        parent = self.entry("Parent", kind="local",
                            requires=["Engine Fixes Part 2"])
        self.catalog([expected, parent])
        (self.mo2 / "mods" / "Engine Fixes Part 1").mkdir(parents=True)
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+Engine Fixes Part 1\n+Parent\n", encoding="utf-8")
        self.assertEqual(["Parent"], requirements.deactivate_waiting_parents(
            self.ctx, [expected, parent]))
        self.assertIn("-Parent", modlist.read_text(encoding="utf-8"))

    def test_k1_refused_parent_with_unrelated_nexus_preserves_normal_failure(self):
        import contextlib
        import modops_stability as stability
        import modops_worldqa

        class ReachedProfile(Exception):
            pass

        parent = self.entry("Protected Framework", kind="local",
                            plugins=["Framework.esm"],
                            requires=["Requirement 889"],
                            protected_framework=True)
        missing = self.entry("Requirement 889", kind="nexus",
                             modid=889, fileid=991, tier=1000,
                             auto_requirement_of=["Protected Framework"])
        other = self.entry("Other Outstanding", kind="nexus",
                           modid=890, fileid=992, tier=1000)
        self.catalog([parent, missing, other])
        (self.mo2 / "mods" / parent["name"]).mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Protected Framework\n-Requirement 889\n",
                           encoding="utf-8")
        plugins.write_text("*Framework.esm\n", encoding="utf-8")
        before = modlist.read_bytes(), plugins.read_bytes()
        entries = modops.read_catalogue(self.ctx)
        report = {"summary": {"satisfied": 0, "auto_added": 1,
                              "waiting_for_download": 1, "blocked": 0}}
        captured = []
        page = self.ctx.downloads / "modops-nexus-click.html"
        real_resolve = modops.resolve_nexus

        def observe_resolve(ctx, offered, **kwargs):
            captured.append((offered, kwargs))
            return real_resolve(ctx, offered, **kwargs)

        patches = [
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "snapshot", return_value=self.base / "snapshot"),
            mock.patch.object(modops, "restore_go_failure"),
            mock.patch.object(modops, "write_profile",
                              side_effect=ReachedProfile),
            mock.patch.object(modops, "install_one",
                              side_effect=AssertionError("must not install")),
            mock.patch.object(modops, "resolve_nexus", side_effect=observe_resolve),
            mock.patch.object(modops, "_nexus_watch_files",
                              side_effect=lambda context: list(context.downloads.iterdir())),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning", return_value=[]),
            mock.patch.object(requirements, "audit",
                              return_value=(entries, report)),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with mock.patch("builtins.print") as printed:
                with self.assertRaisesRegex(
                        modops.ModopsError, "waiting for 2 manually clicked"):
                    modops.run_go(self.args)
        self.assertEqual(1, len(captured))
        self.assertEqual([889, 890],
                         sorted(entry["modid"] for entry in captured[0][0]))
        self.assertEqual(0, captured[0][1]["wait_seconds"])
        self.assertTrue(callable(captured[0][1].get("on_ready")),
                        "normal acquire must install each verified arrival")
        html = page.read_text(encoding="utf-8")
        self.assertIn("mods/889?tab=files", html)
        self.assertIn("mods/890?tab=files", html)
        self.assertNotIn("waiting for 1 new requirement(s)", str(printed.call_args_list))
        self.assertIn("unsafe deactivation skipped", str(printed.call_args_list))
        self.assertEqual(before, (modlist.read_bytes(), plugins.read_bytes()))
        self.assertTrue(modops.load_json(self.ctx.catalogue)["entries"][0]["enabled"])

    def test_k1_only_auto_requirement_can_continue_and_install_in_three_runs(self):
        import contextlib
        import modops_stability as stability
        import modops_worldqa

        class ProfileReached(Exception):
            pass

        protected = self.entry(
            "Protected Framework", kind="local", plugins=["Framework.esm"],
            requires=["Requirement 889"], protected_framework=True)
        missing = self.entry(
            "Requirement 889", kind="nexus", modid=889, fileid=991, tier=1000,
            auto_requirement_of=["Protected Framework"])
        self.catalog([protected, missing])
        (self.mo2 / "mods" / protected["name"]).mkdir(parents=True)
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Protected Framework\n-Requirement 889\n",
                           encoding="utf-8")
        plugins.write_text("*Framework.esm\n", encoding="utf-8")
        original = modlist.read_bytes(), plugins.read_bytes()
        entries = modops.read_catalogue(self.ctx)
        record = {"summary": {"satisfied": 0, "auto_added": 1,
                              "waiting_for_download": 1, "blocked": 0}}
        installs, reports = [], []
        def fake_install(ctx, entry, archive, replace=False):
            installs.append((entry["name"], archive.name))
            folder = ctx.mo2 / "mods" / entry["name"]
            folder.mkdir(parents=True, exist_ok=True)
            modops.write_json(folder / ".modops-install.json",
                              {"modid": entry["modid"], "fileid": entry["fileid"]})
        def fake_profile(ctx, offered):
            reports.append([entry["name"] for entry in offered])
            raise ProfileReached()
        def aliases(digests):
            return {digest: [{"modId": 889, "fileId": 991}]
                    for digest in digests}
        patches = [
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "snapshot", return_value=self.base / "snapshot"),
            mock.patch.object(modops, "restore_go_failure"),
            mock.patch.object(modops, "install_one", side_effect=fake_install),
            mock.patch.object(modops, "write_profile", side_effect=fake_profile),
            mock.patch.object(modops, "payload_report", return_value=[]),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "_nexus_watch_files",
                              side_effect=lambda ctx: list(ctx.downloads.iterdir())),
            mock.patch.object(modops, "nexus_hash_batch", side_effect=aliases),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning",
                              return_value=[]),
            mock.patch.object(requirements, "audit", return_value=(entries, record)),
            mock.patch.object(requirements, "audit_installed_masters",
                              return_value=entries),
        ]
        def once():
            with contextlib.ExitStack() as stack:
                for item in patches:
                    stack.enter_context(item)
                with mock.patch("builtins.print") as logs:
                    with self.assertRaises(ProfileReached):
                        modops.run_go(self.args)
            return str(logs.call_args_list)
        run1 = once()
        self.assertEqual([], installs)
        self.assertIn("waiting for 1 new requirement(s)", run1)
        page = self.ctx.downloads / "modops-nexus-click.html"
        self.assertIn("mods/889?tab=files", page.read_text(encoding="utf-8"))
        self.assertEqual(original, (modlist.read_bytes(), plugins.read_bytes()))
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        (self.ctx.downloads / "requirement-889.zip").write_bytes(b"fake Nexus archive")
        run2 = once()
        self.assertEqual(["Requirement 889"], [name for name, _ in installs])
        self.assertTrue((self.mo2 / "mods" / missing["name"]).is_dir())
        self.assertEqual(original, (modlist.read_bytes(), plugins.read_bytes()))
        self.assertIn("Protected Framework", reports[-1])
        # The arrived archive leaves the click list; only missing files stay.
        self.assertNotIn("mods/889?tab=files", page.read_text(encoding="utf-8"))
        self.assertIn("Overall: 1/1 done; 0 needed", page.read_text(encoding="utf-8"))
        self.assertIn("waiting for 0 new requirement(s)", run2)
        once()
        self.assertTrue((self.mo2 / "mods" / missing["name"]).is_dir())
        self.assertGreaterEqual(len(reports), 3)

    def test_h1_dry_run_cache_only_with_fake_metadata_and_cli_route(self):
        import contextlib
        parent = self.parent()
        parent["requires"] = []
        self.catalog([parent])
        original = self.ctx.catalogue.read_bytes()
        original_files = set(self.ctx.profile_dir.iterdir())
        adapter = self.adapter({
            888: self.info(888, deps=[{"modId": 889}]),
            889: self.info(889)})
        args = copy.copy(self.args)
        args.command = "requirements"
        args.dry_run = True
        original_write_text = modops.write_text
        cache_path = self.ctx.profile_dir / "modops-requirements-cache.json"
        def cache_only_writer(path, content):
            self.assertEqual(cache_path, Path(path),
                             "only the requirements cache may be written")
            return original_write_text(path, content)
        with mock.patch.object(modops, "write_catalogue",
                               side_effect=AssertionError("catalogue write forbidden")), \
             mock.patch.object(modops, "write_text",
                               side_effect=cache_only_writer), \
             mock.patch("builtins.print") as log:
            result = modops.run_requirements_dry_run(args, adapter=adapter)
        self.assertEqual(0, result)
        output = str(log.call_args_list)
        self.assertIn("DRY-RUN", output)
        self.assertIn("would add", output)
        self.assertEqual(original, self.ctx.catalogue.read_bytes())
        new_files = set(self.ctx.profile_dir.iterdir()) - original_files
        self.assertEqual({self.ctx.profile_dir / "modops-requirements-cache.json"},
                         new_files)
        self.assertFalse((self.ctx.profile_dir / "modops-requirements.json").exists())
        with self.assertRaisesRegex(modops.ModopsError, "requires --dry-run"):
            args.dry_run = False
            modops.run_requirements_dry_run(args, adapter=adapter)
        with mock.patch.object(modops, "run_requirements_dry_run",
                               return_value=0) as runner:
            self.assertEqual(0, modops.main([
                "requirements", "--dry-run", "--profile", self.ctx.profile,
                "--mo2", str(self.ctx.mo2), "--catalog", str(self.ctx.catalogue)]))
        runner.assert_called_once()

    def test_h2_core_dependency_protection_flags(self):
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        names = {entry["name"]: entry for entry in catalogue["entries"]}
        required = [
            "Community Shaders 1.9.1", "PGPatcher 2.4.0",
            "Sound Record Distributor 1.5.4",
            "Base Object Swapper 3.5.0 1.7.99+", "SkyPatcher 8.0.1",
            "Keyword Item Distributor 4.1.0 1.7.99+",
            "FormList Manipulator 1.7.0.1", "Description Framework 3.0.0",
            "XP32 Maximum Skeleton Special Extended - XPMSSE",
            "SKSE Menu Framework 3.23 1.7.104",
            "Pandora Behaviour Engine v5.0.0-beta"]
        self.assertTrue(all(names[name].get("protected_framework") is True
                            for name in required))

    def test_l3_ussep_and_cht_shared_master_remains_satisfied(self):
        def tes4(masters=()):
            payload = b"".join(
                b"MAST" + struct.pack("<H", len(name.encode("ascii")) + 1) +
                name.encode("ascii") + b"\0" for name in masters)
            return b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload
        master = "SharedUSSEP.esp"
        overlay = self.entry("CHT - USSEP and Core Fixes", kind="translation",
                             plugins=[master])
        base = self.entry("USSEP", kind="local", plugins=[master])
        child = self.entry("Dependent", kind="local", plugins=["Dependent.esp"])
        self.catalog([overlay, base, child])  # overlay intentionally comes first
        self.assertEqual(
            ["USSEP", "CHT - USSEP and Core Fixes"],
            [p["name"] for p in requirements._master_providers(
                [overlay, base, child], master, 1000, self.ctx, consumer="Dependent")])
        for row in (overlay, base, child):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True)
            for plugin in row["plugins"]:
                (folder / plugin).write_bytes(
                    tes4([master] if row is child else []))
        selected, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual({"USSEP", "CHT - USSEP and Core Fixes", "Dependent"},
                         {row["name"] for row in selected})
        rec = next(row for row in report["parents"]
                   if row["name"] == "Dependent")
        self.assertEqual("SATISFIED", rec["state"])
        self.assertIn("USSEP", [row["name"] for row in rec["requirements"]
                                if row["evidence"] == "TES4_HEADER"])
        installed = requirements.audit_installed_masters(
            self.ctx, selected, report)
        self.assertEqual(3, len(installed))
        self.assertEqual(0, report["summary"]["blocked"])

    def test_l3_three_provider_master_uses_surviving_valid_owner(self):
        def tes4(masters=()):
            payload = b"".join(
                b"MAST" + struct.pack("<H", len(s.encode()) + 1) +
                s.encode() + b"\0" for s in masters)
            return b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload
        plugin = "Shared.esp"
        overlay = self.entry("CHT Overlay", kind="translation", plugins=[plugin])
        base_a = self.entry("Base A", kind="local", plugins=[plugin])
        base_b = self.entry("Base B", kind="local", plugins=[plugin])
        child = self.entry("Dependent", kind="local", plugins=["Dependent.esp"])
        self.catalog([overlay, base_a, base_b, child])
        for row in (overlay, base_a, base_b, child):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True)
            for item in row["plugins"]:
                (folder / item).write_bytes(
                    tes4([plugin] if row is child else []))
        entries, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        chosen = next(row for row in report["parents"]
                      if row["name"] == "Dependent")
        self.assertIn("Base A", [r["name"] for r in chosen["requirements"]
                                  if r["evidence"] == "TES4_HEADER"])
        (self.mo2 / "mods" / "Base A" / plugin).write_bytes(b"corrupt")
        after = requirements.audit_installed_masters(self.ctx, entries, report)
        self.assertNotIn("Base A", [e["name"] for e in after])
        self.assertIn("Base B", [e["name"] for e in after])
        self.assertIn("Dependent", [e["name"] for e in after])
        self.assertNotEqual("BLOCKED", next(row for row in report["parents"]
                            if row["name"] == "Dependent")["state"])

    def test_m1_waiting_overlay_does_not_disable_base_master_dependents(self):
        def tes4(master=None):
            data = (b"MAST" + struct.pack("<H", len(master) + 1) +
                    master.encode("ascii") + b"\0") if master else b""
            return b"TES4" + struct.pack("<I", len(data)) + bytes(16) + data
        base = self.entry("Base Framework", kind="local",
                          plugins=["Shared.esp"])
        overlay = self.entry("CHT Overlay", kind="translation",
                             plugins=["Shared.esp"],
                             requires=["Not Installed New Asset"])
        child = self.entry("Consumer", kind="local", plugins=["Child.esp"])
        self.catalog([base, overlay, child])
        for row in (base, overlay, child):
            folder = self.mo2 / "mods" / row["name"]
            folder.mkdir(parents=True)
            for plugin in row["plugins"]:
                (folder / plugin).write_bytes(
                    tes4("Shared.esp" if row is child else None))
        modlist = self.ctx.profile_dir / "modlist.txt"
        plugins = self.ctx.profile_dir / "plugins.txt"
        modlist.write_text("+Base Framework\n+CHT Overlay\n+Consumer\n",
                           encoding="utf-8")
        plugins.write_text("*Shared.esp\n*Child.esp\n", encoding="utf-8")
        changed = requirements.deactivate_waiting_parents(
            self.ctx, [base, overlay, child])
        self.assertEqual(["CHT Overlay"], changed)
        self.assertIn("+Base Framework", modlist.read_text(encoding="utf-8"))
        self.assertIn("-CHT Overlay", modlist.read_text(encoding="utf-8"))
        self.assertIn("+Consumer", modlist.read_text(encoding="utf-8"))
        self.assertEqual("*Shared.esp\n*Child.esp\n",
                         plugins.read_text(encoding="utf-8"))


    def test_l4_dry_run_labels_and_class_counts_not_false_holds(self):
        data = {"summary": {
                    "satisfied": 0, "auto_added": 0, "waiting_for_download": 0,
                    "blocked": 1, "unverified_this_run": 1,
                    "keep_last_good": 1},
                "auto_added": [],
                "parents": [
                    {"name": "Installed Stable", "state": "METADATA_FAILURE",
                     "action": "KEEP_LAST_GOOD", "requirements": []},
                    {"name": "Unverified New", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN",
                     "action": "SKIP_THIS_RUN", "requirements": []},
                    {"name": "Proven Missing", "state": "BLOCKED",
                     "action": "SKIP_THIS_RUN", "blocking": ["required DLC missing"],
                     "requirements": []}]}
        args = copy.copy(self.args)
        args.dry_run = True
        args.full = False
        with mock.patch.object(requirements, "audit",
                               return_value=([], data)), \
             mock.patch.object(requirements, "deactivate_waiting_parents",
                               return_value=[]), \
             mock.patch("builtins.print") as output:
            self.assertEqual(0, modops.run_requirements_dry_run(args))
        lines = [str(call.args[0]) for call in output.call_args_list]
        self.assertEqual(1, sum("would keep (metadata unavailable)" in s for s in lines))
        self.assertEqual(1, sum(s.startswith("[requirements] would hold ")
                                for s in lines))
        self.assertEqual(1, sum("would skip (blocked: required DLC missing)" in s
                                for s in lines))
        self.assertIn("would keep 1, would hold 1, would skip 1",
                      "\n".join(lines))
        self.assertFalse(any("would hold Installed Stable" in s for s in lines))

    def test_m2_full_dry_run_uses_separate_cursor_and_ignores_call_limit(self):
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(40)]
        self.catalog(rows)
        self.ctx.requirements_call_budget = 3
        cache_path = self.ctx.profile_dir / "modops-requirements-cache.json"
        modops.write_json(cache_path, {
            "schema": requirements.CACHE_SCHEMA, "cursor": 37,
            "full_cursor": 0, "items": {}})
        calls = []
        def fake(mid):
            calls.append(mid)
            return {"requirements": []}
        chosen, report = requirements.audit(
            self.ctx, adapter=NexusGithubAdapter(nexus=fake),
            full=True, persist=False, cache_only=True)
        self.assertEqual(40, len(chosen))
        self.assertEqual(40, len(calls))
        self.assertEqual(40, report["fetched"])
        self.assertTrue(report["full_audit"])
        self.assertGreater(report["call_budget"], 3)
        saved = modops.load_json(cache_path)
        self.assertEqual(37, saved["cursor"],
                         "full cursor must never advance the go cursor")
        self.assertGreater(saved["full_cursor"], 0)
        args = copy.copy(self.args)
        args.dry_run = True
        args.full = True
        with mock.patch.object(modops, "run_requirements_dry_run",
                               return_value=0) as runner:
            self.assertEqual(0, modops.main([
                "requirements", "--dry-run", "--full",
                "--mo2", str(self.ctx.mo2),
                "--catalog", str(self.ctx.catalogue)]))
        self.assertTrue(runner.call_args.args[0].full)

    def test_m2_full_stops_on_quota_without_negative_cache(self):
        rows = [self.entry("P" + str(i), kind="nexus",
                           modid=100000 + i, fileid=200000 + i)
                for i in range(30)]
        self.catalog(rows)
        calls = []
        def quota(query, variables):
            calls.append(query)
            raise modops.ModopsError("Nexus daily API quota exhausted")
        with mock.patch.object(modops, "nexus_query", side_effect=quota), \
             mock.patch.object(modops, "_nexus_next_call", 0.0):
            _, report = requirements.audit(
                self.ctx, adapter=NexusGithubAdapter(), full=True)
        self.assertEqual(1, len(calls))
        self.assertEqual(1, report["metadata_failures"])
        saved = modops.load_json(
            self.ctx.profile_dir / "modops-requirements-cache.json")
        self.assertEqual({}, saved["items"])


    def test_m3_verified_arrival_survives_swallowed_auto_timeout_payload_label(self):
        import contextlib
        import modops_stability as stability
        import modops_worldqa
        class ReachedProfile(Exception):
            pass

        parent = self.entry(
            "Protected Framework", kind="local", plugins=["Framework.esm"],
            requires=["Requirement 889", "Requirement 890"],
            protected_framework=True)
        first = self.entry(
            "Requirement 889", kind="nexus", modid=889, fileid=991,
            auto_requirement_of=["Protected Framework"])
        second = self.entry(
            "Requirement 890", kind="nexus", modid=890, fileid=992,
            auto_requirement_of=["Protected Framework"])
        self.catalog([parent, first, second])
        (self.mo2 / "mods" / parent["name"]).mkdir(parents=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Protected Framework\n-Requirement 889\n-Requirement 890\n",
            encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Framework.esm\n", encoding="utf-8")
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        (self.ctx.downloads / "verified-889.zip").write_bytes(b"synthetic 889")
        entries = modops.read_catalogue(self.ctx)
        report = {"summary": {"satisfied": 0, "auto_added": 2,
                              "waiting_for_download": 2, "blocked": 0}}
        installs, payload_labels = [], []
        def install(ctx, item, archive, replace=False):
            installs.append(item["name"])
            folder = ctx.mo2 / "mods" / item["name"]
            folder.mkdir(parents=True, exist_ok=True)
            modops.write_json(folder / ".modops-install.json", {
                "modid": item["modid"], "fileid": item["fileid"]})
        def payload(ctx, offered, installed=()):
            payload_labels.extend(list(installed))
            return []
        patches = [
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "snapshot", return_value=self.base / "snapshot"),
            mock.patch.object(modops, "restore_go_failure"),
            mock.patch.object(modops, "install_one", side_effect=install),
            mock.patch.object(modops, "payload_report", side_effect=payload),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "write_profile", side_effect=ReachedProfile),
            mock.patch.object(modops, "_nexus_watch_files",
                              side_effect=lambda ctx: list(ctx.downloads.iterdir())),
            mock.patch.object(modops, "nexus_hash_batch",
                              side_effect=lambda hashes: {
                                  key: [{"modId": 889, "fileId": 991}]
                                  for key in hashes}),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight",
                              return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning",
                              return_value=[]),
            mock.patch.object(requirements, "audit", return_value=(entries, report)),
            mock.patch.object(requirements, "audit_installed_masters",
                              return_value=entries),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with mock.patch("builtins.print") as logger:
                with self.assertRaises(ReachedProfile):
                    modops.run_go(self.args)
        self.assertEqual(["Requirement 889"], installs)
        self.assertEqual(["Requirement 889"], payload_labels,
                         "reinstalled arrival must be passed to payload_report")
        self.assertIn("waiting for 1 new requirement(s): Requirement 890",
                      str(logger.call_args_list))
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(
            encoding="utf-8")
        self.assertNotIn("mods/889?tab=files", page)  # arrived: no click entry
        self.assertIn("Overall: 1/2 done; 1 needed", page)
        self.assertIn("mods/890?tab=files", page)


    def test_p1_live_string_modid_empty_url_resolves_and_matches_catalogue(self):
        node = {"modId": "889", "modName": "Framework", "url": "",
                "externalRequirement": False}
        adapter = NexusGithubAdapter()
        self.assertEqual(889, adapter.resolve(node)["modid"])
        for bad in ("0", "-1", "3.4", "", " 889 ", "１２３", False):
            self.assertIsNone(adapter.resolve(dict(node, modId=bad)))
        existing = self.entry("Framework", kind="local", modid=889)
        rows, report = self.audit(
            {888: self.info(888, deps=[node])}, [existing, self.parent()])
        self.assertEqual({"Framework", "Parent"}, {row["name"] for row in rows})
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(0, report["summary"]["warned"])
        self.assertIn("CATALOGUE_MODID", json.dumps(report))
        self.assertNotIn("requires", next(row for row in rows
                                         if row["name"] == "Parent"))

    def test_p2_deep_existing_curated_graph_and_cycle_do_not_poison_memo(self):
        address = self.entry("Address Library for SKSE Plugins", kind="nexus",
                             modid=32444, fileid=990,
                             requires=["Existing 0"])
        chain = [self.entry("Existing " + str(i), kind="local",
                            requires=["Existing " + str(i + 1)]
                            if i < 4 else ["Address Library for SKSE Plugins"])
                 for i in range(5)]
        parent = self.parent(requires=["Existing 0"])
        rows, report = self.audit({
            888: self.info(888),
            32444: self.info(32444, name="Address Library for SKSE Plugins")},
            [parent] + chain + [address])
        self.assertEqual(7, len(rows), report)
        self.assertEqual(0, report["summary"]["blocked"], report)
        self.assertFalse(any(
            "requirement recursion beyond 3 levels" in str(item) or
            "requirement cycle" in str(item)
            for item in report["parents"]))
        self.assertEqual("SATISFIED", next(r for r in report["parents"]
            if r["name"] == "Address Library for SKSE Plugins")["state"])

    def test_p3_installed_parent_unknown_nexus_is_review_not_disable(self):
        self.catalog([self.parent()])
        folder = self.mo2 / "mods" / "Parent"
        folder.mkdir(parents=True)
        before = self.ctx.catalogue.read_bytes()
        node = {"modId": "998877", "modName": "Unverified Optional",
                "url": "", "externalRequirement": False}
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({
            888: self.info(888, deps=[node])}))
        self.assertEqual(["Parent"], [r["name"] for r in rows])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertEqual("REVIEW", report["parents"][0]["state"])
        self.assertIn("suggested Unverified Optional (Nexus 998877)",
                      json.dumps(report))
        self.assertEqual(before, self.ctx.catalogue.read_bytes(),
                         "soft suggestions may not persist hard requires edges")


    def test_p3_cross_kind_aliases_exact_and_active_alternatives(self):
        aliases = [
            (266, "Unofficial Skyrim Special Edition Patch - USSEP"),
            (120946, "PGPatcher 2.4.0"),
            (43158, "Lux"),
            (56095, "Lux Orbis 4.5"),
            (37085, "Embers XD")]
        catalogue = [self.entry(name, kind="local", modid=0)
                     for _, name in aliases]
        catalogue.extend([
            self.entry("Open Animation Replacer 3.2.1", kind="local",
                       modid=92109),
            self.entry("Pandora Behaviour Engine v5.0.0-beta",
                       kind="github", modid=0),
            self.entry("Address Library for SKSE Plugins",
                       kind="local", modid=32444),
            self.parent()])
        nodes = [
            {"modId": str(mid), "modName": name.split(" 2.4.0")[0],
             "url": "", "externalRequirement": False}
            for mid, name in aliases]
        nodes.extend([
            {"modId": "33746", "modName": "Dynamic Animation Replacer",
             "url": "", "externalRequirement": False},
            {"modId": "60033", "modName": "Nemesis Unlimited Behavior Engine",
             "url": "", "externalRequirement": False},
            {"modId": "987654", "modName": "VR Address Library",
             "url": "", "externalRequirement": False},
            {"modId": "30379", "modName": "SKSE64",
             "url": "", "externalRequirement": False}])
        self.ctx.game.mkdir(parents=True, exist_ok=True)
        (self.ctx.game / "skse64_loader.exe").write_bytes(b"offline fixture")
        rows, report = self.audit({888: self.info(888, deps=nodes)},
                                  catalogue)
        self.assertEqual(0, report["summary"]["blocked"], report)
        self.assertEqual(0, report["summary"]["warned"], report)
        self.assertEqual(len(catalogue), len(rows))
        parent = next(r for r in report["parents"] if r["name"] == "Parent")
        states = [r["state"] for r in parent["requirements"]]
        self.assertEqual(["SATISFIED"] * len(nodes), states)
        self.assertIn("CATALOGUE_ALIAS", json.dumps(parent))
        self.assertIn("ACTIVE_ALTERNATIVE", json.dumps(parent))
        self.assertIn("GAME_ROOT_SKSE", json.dumps(parent))

    def test_p3_hard_curated_missing_still_blocks_installed_parent(self):
        self.catalog([self.parent(requires=["Missing Curated"])])
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        bad = {"modId": "998877", "modName": "Optional Nexus",
               "url": "", "externalRequirement": False}
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({
            888: self.info(888, deps=[bad])}))
        self.assertEqual([], rows)
        self.assertEqual(1, report["summary"]["blocked"])
        self.assertEqual("BLOCKED", report["parents"][0]["state"])
        self.assertIn("CURATED", json.dumps(report))
        self.assertIn("named catalogue requirement missing", json.dumps(report))

    def test_p4_cache_only_dry_run_prints_warn_and_five_class_counts(self):
        self.catalog([self.parent()])
        node = {"modId": "998877", "modName": "Unavailable Nexus",
                "url": "", "externalRequirement": False}
        args = copy.copy(self.args)
        args.dry_run, args.full = True, False
        with mock.patch.object(requirements, "deactivate_waiting_parents",
                               return_value=[]), \
             mock.patch("builtins.print") as log:
            self.assertEqual(0, modops.run_requirements_dry_run(
                args, adapter=self.adapter({888: self.info(888, deps=[node])})))
        lines = [str(call.args[0]) for call in log.call_args_list]
        counts = [s for s in lines if "dry-run classes:" in s]
        self.assertEqual(1, len(counts), "CLI, not audit(), owns one class line")
        self.assertIn("would keep 0, would hold 0, would skip 0, "
                      "would warn 1, would add 0", counts[0])
        self.assertEqual(1, sum(s.startswith("[requirements] would warn Parent")
                                for s in lines))
        self.assertIn("METADATA_FAILURE", "\n".join(lines))


    def _q7_plugin(self, owner, plugin, masters=()):
        """Deployed root TES4 file, never a FOMOD source-tree alternative."""
        folder = self.mo2 / "mods" / owner
        folder.mkdir(parents=True, exist_ok=True)
        data = b"".join(
            b"MAST" + struct.pack("<H", len(name.encode("ascii")) + 1) +
            name.encode("ascii") + b"\0" for name in masters)
        path = folder / plugin
        path.write_bytes(b"TES4" + struct.pack("<I", len(data)) +
                         bytes(16) + data)
        return path

    def test_q1_parent_installed_folder_supplies_unlisted_own_master(self):
        katana = self.entry("Katana", kind="local", plugins=["KatanaPatch.esp"])
        self.catalog([katana])
        self._q7_plugin("Katana", "KatanaPatch.esp", ["Katana.esp"])
        self._q7_plugin("Katana", "Katana.esp")
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(["Katana"], [row["name"] for row in rows])
        self.assertEqual(0, report["summary"]["blocked"])
        master_rows = next(x for x in report["parents"] if x["name"] == "Katana")[
            "requirements"]
        self.assertIn(("TES4_HEADER", "INSTALLED_SELF", "Katana.esp"),
                      [(x["evidence"], x["action"], x["name"]) for x in master_rows])
        self.assertNotIn("requires", rows[0], "self owner must not create a requires cycle")
        after = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual(["Katana"], [x["name"] for x in after])
        self.assertEqual(0, report["summary"]["blocked"])

    def test_q1_fomod_chosen_master_prefers_installed_source_over_cht(self):
        master = "Lux - Nebarra Follower.esp"
        overlay = self.entry("CHT - Lux Overlay", kind="translation",
                             plugins=[master])
        source = self.entry("Lux - Patch Hub", kind="local", plugins=[])
        consumer = self.entry("Nebarra Patch", kind="local", plugins=["NebarraPatch.esp"])
        self.catalog([overlay, source, consumer])
        self._q7_plugin(overlay["name"], master)
        self._q7_plugin(source["name"], master)
        self._q7_plugin(consumer["name"], "NebarraPatch.esp", [master])
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(3, len(rows), report)
        self.assertEqual(0, report["summary"]["blocked"])
        evidence = next(x for x in report["parents"] if x["name"] == "Nebarra Patch")
        self.assertIn(source["name"], [r["name"] for r in evidence["requirements"]
                                      if r["action"] == "INSTALLED_OWNER"])
        self.assertNotIn(overlay["name"], [r["name"] for r in evidence["requirements"]
                                         if r["action"] == "INSTALLED_OWNER"])
        self.assertEqual(3, len(requirements.audit_installed_masters(
            self.ctx, rows, report)))
        self.assertEqual(0, report["summary"]["blocked"])

    def test_q1_game_data_master_is_valid_without_catalogue_provider(self):
        item = self.entry("Game Dependent", kind="local", plugins=["Mod.esp"])
        self.catalog([item])
        (self.ctx.game / "Data").mkdir(parents=True, exist_ok=True)
        (self.ctx.game / "Data" / "RareGameMaster.esm").write_bytes(b"fixture")
        self._q7_plugin(item["name"], "Mod.esp", ["RareGameMaster.esm"])
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(1, len(rows))
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertIn("GAME_DATA", json.dumps(report))
        self.assertEqual(1, len(requirements.audit_installed_masters(
            self.ctx, rows, report)))


    def test_q2_existing_mutual_tes4_masters_are_not_cycle_blocked(self):
        a = self.entry("Khajiit Will Follow", kind="local", plugins=["A.esp"])
        b = self.entry("Forgotten City Patch", kind="local", plugins=["B.esp"])
        self.catalog([a, b])
        self._q7_plugin(a["name"], "A.esp", ["B.esp"])
        self._q7_plugin(b["name"], "B.esp", ["A.esp"])
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual({"Khajiit Will Follow", "Forgotten City Patch"},
                         {e["name"] for e in rows})
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertNotIn("dependency unavailable or cyclic", json.dumps(report))
        for item in report["parents"]:
            self.assertEqual("SATISFIED", item["state"])
            self.assertTrue(any(r["action"] == "INSTALLED_OWNER"
                                for r in item["requirements"]))
        after = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual(2, len(after), report)
        self.assertEqual(0, report["summary"]["blocked"])

    def test_q3_generated_stale_master_warns_and_keeps_curated_dependents(self):
        generated = self.entry("PGPatcher Output", kind="generated",
                               plugins=["PGPatcher.esp"])
        dependent = self.entry("Sky Sync", kind="local",
                               requires=["PGPatcher Output"])
        self.catalog([dependent, generated])
        path = self._q7_plugin(
            generated["name"], "PGPatcher.esp", ["NotBuiltYet.esp"])
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual({"PGPatcher Output", "Sky Sync"},
                         {e["name"] for e in rows})
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        generated_report = next(r for r in report["parents"]
                                if r["name"] == "PGPatcher Output")
        self.assertEqual("REVIEW", generated_report["state"])
        self.assertTrue(any(r["action"] == "REGENERATE" for r in
                            generated_report["requirements"]))
        after = requirements.audit_installed_masters(self.ctx, rows, report)
        self.assertEqual(2, len(after))
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        path.unlink()
        (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(
            missing_ok=True)
        rows2, report2 = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(2, len(rows2))
        self.assertEqual(0, report2["summary"]["blocked"])
        self.assertTrue(any("regenerate" in str(r.get("reason")) for r in
                            report2["parents"][0]["requirements"] +
                            report2["parents"][1]["requirements"]))
        self.assertEqual(2, len(requirements.audit_installed_masters(
            self.ctx, rows2, report2)))

    def test_q1_disabled_installed_folder_cannot_supply_missing_master(self):
        provider = self.entry("Disabled Provider", kind="local",
                              enabled=False, plugins=[])
        consumer = self.entry("Consumer", kind="local", plugins=["Consumer.esp"])
        self.catalog([provider, consumer])
        self._q7_plugin(provider["name"], "Required.esm")
        self._q7_plugin(consumer["name"], "Consumer.esp", ["Required.esm"])
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual([], rows)
        self.assertEqual(1, report["summary"]["blocked"])
        self.assertIn("missing master with no enabled eligible provider",
                      json.dumps(report))


    def test_q4_cli_five_classes_match_report_and_refuse_drift(self):
        report = {
            "parents": [
                {"name": "Installed", "state": "METADATA_FAILURE",
                 "action": "KEEP_LAST_GOOD"},
                {"name": "Deferred", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN",
                 "action": "SKIP_THIS_RUN"},
                {"name": "Blocked", "state": "BLOCKED", "action": "SKIP_THIS_RUN",
                 "blocking": ["missing hard master"]},
                {"name": "Generated", "state": "REVIEW", "action": "WARN",
                 "requirements": [{"state": "REVIEW",
                                   "reason": "regenerate: missing master"}]}],
            "summary": {
                "satisfied": 0, "auto_added": 1, "waiting_for_download": 1,
                "blocked": 1, "unverified_this_run": 1, "warned": 1,
                "keep_last_good": 1, "reenabled": 0},
            "auto_added": [{"name": "New", "required_by": "Parent"}]}
        args = copy.copy(self.args)
        args.dry_run, args.full = True, False
        with mock.patch.object(requirements, "audit", return_value=([], report)), \
             mock.patch.object(requirements, "deactivate_waiting_parents",
                               return_value=[]), \
             mock.patch("builtins.print") as logs:
            self.assertEqual(0, modops.run_requirements_dry_run(args))
        lines = [str(call.args[0]) for call in logs.call_args_list]
        cls = [s for s in lines if "dry-run classes:" in s]
        self.assertEqual(["[requirements] dry-run classes: would keep 1, "
                          "would hold 1, would skip 1, would warn 1, "
                          "would add 1"], cls)
        for phrase in ("would add New", "would keep (metadata unavailable) Installed",
                       "would hold Deferred", "would skip (blocked: missing hard master)",
                       "would warn Generated"):
            self.assertEqual(1, sum(phrase in line for line in lines), phrase)
        invalid = copy.deepcopy(report)
        invalid["summary"]["warned"] = 0
        with mock.patch.object(requirements, "audit", return_value=([], invalid)), \
             mock.patch("builtins.print"):
            with self.assertRaisesRegex(
                    modops.ModopsError, "dry-run class/summary mismatch: warned"):
                modops.run_requirements_dry_run(args)


    def test_r1_installed_parent_resolvable_soft_never_fetches_or_adds(self):
        node = {"modId": "889", "modName": "Requirement 889",
                "url": "", "externalRequirement": False}
        self.catalog([self.parent()])
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        before = self.ctx.catalogue.read_bytes()
        responses = {888: self.info(888, deps=[node]),
                     889: self.info(889)}
        fetched = []
        def local_fetch(mid):
            fetched.append(mid)
            return copy.deepcopy(responses[mid])
        adapter = NexusGithubAdapter(nexus=local_fetch,
                                     contents=lambda *_: ["Textures/synthetic.dds"])
        rows, report = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual([888], fetched, "resolvable soft candidate must not be fetched")
        self.assertEqual(["Parent"], [r["name"] for r in rows])
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertIn("suggested Requirement 889 (Nexus 889)", json.dumps(report))
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        self.assertNotIn("catalogue_backup", report)
        self.assertNotIn(889, [e.get("modid") for e in
                              modops.load_json(self.ctx.catalogue)["entries"]])

    def test_r1_new_parent_single_resolvable_soft_still_auto_adds(self):
        node = {"modId": "889", "modName": "Requirement 889",
                "url": "", "externalRequirement": False}
        rows, report = self.audit(
            {888: self.info(888, deps=[node]), 889: self.info(889)})
        self.assertEqual(1, report["summary"]["auto_added"])
        self.assertEqual(0, report["summary"]["warned"])
        self.assertEqual({888, 889}, {row["modid"] for row in rows})
        parent = next(row for row in rows if row["modid"] == 888)
        required = next(row for row in rows if row["modid"] == 889)
        self.assertEqual([required["name"]], parent["requires"])
        self.assertEqual(["Parent"], required["auto_requirement_of"])


    def test_r1_new_patch_for_parent_is_review_without_auto_add(self):
        target = self.entry("Base Target", kind="local", plugins=[])
        parent = self.parent(name="New Patch", patch_for=["Base Target"])
        node = {"modId": "889", "modName": "Requirement 889",
                "url": "", "externalRequirement": False}
        self.catalog([target, parent])
        before = self.ctx.catalogue.read_bytes()
        fetched = []
        def fetch(mid):
            fetched.append(mid)
            return self.info(mid, deps=[node] if mid == 888 else [])
        rows, report = requirements.audit(
            self.ctx, adapter=NexusGithubAdapter(nexus=fetch))
        self.assertEqual([888], fetched)
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertEqual({"Base Target", "New Patch"},
                         {row["name"] for row in rows})
        self.assertIn("patch hub, REVIEW only", json.dumps(report))
        self.assertEqual(before, self.ctx.catalogue.read_bytes())

    def test_r1_new_many_soft_or_named_patch_hub_never_auto_adds(self):
        for patch_name, deps in (
                ("New Mod", [{"modId": str(mid), "modName": "Optional " + str(mid),
                              "url": "", "externalRequirement": False}
                             for mid in range(889, 895)]),
                ("Named Patch Hub", [{"modId": "889", "modName": "Optional 889",
                                      "url": "", "externalRequirement": False}])):
            with self.subTest(patch_name=patch_name):
                cache = self.ctx.profile_dir / "modops-requirements-cache.json"
                cache.unlink(missing_ok=True)
                self.catalog([self.parent(name=patch_name)])
                before = self.ctx.catalogue.read_bytes()
                attempted = []
                def fetch(mid):
                    attempted.append(mid)
                    return self.info(mid, deps=deps if mid == 888 else [])
                rows, report = requirements.audit(
                    self.ctx, adapter=NexusGithubAdapter(nexus=fetch))
                self.assertEqual([888], attempted)
                self.assertEqual(0, report["summary"]["auto_added"])
                self.assertEqual(1, report["summary"]["warned"])
                self.assertEqual([patch_name], [row["name"] for row in rows])
                self.assertEqual(before, self.ctx.catalogue.read_bytes())
                self.assertNotIn("catalogue_backup", report)
                self.assertTrue(all(req["state"] == "REVIEW"
                                    for req in report["parents"][0]["requirements"]))


    def test_r1_fnis_se_satisfied_by_active_pandora(self):
        rules = modops.load_json(modops.ROOT / "config" / "modops-rules.json")
        behavior = next(group for group in rules["exclusive_groups"]
                        if group["group"] == "behaviour-engine")
        self.assertIn(3038, behavior["modids"])
        self.assertIn("Pandora Behaviour Engine", behavior["mod_names"])
        self.assertEqual({3038, 60033},
                         set(requirements._KNOWN_ALTERNATIVES[1]["modids"]))
        pandora = self.entry("Pandora Behaviour Engine v5.0.0-beta",
                             kind="local", modid=0)
        fnis = {"modId": "3038", "modName": "FNIS SE", "url": "",
                "externalRequirement": False}
        rows, report = self.audit(
            {888: self.info(888, deps=[fnis])}, [pandora, self.parent()])
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(0, report["summary"]["warned"])
        self.assertEqual({"Pandora Behaviour Engine v5.0.0-beta", "Parent"},
                         {row["name"] for row in rows})
        parent = next(row for row in report["parents"]
                      if row["name"] == "Parent")
        self.assertEqual("ACTIVE_ALTERNATIVE",
                         parent["requirements"][0]["action"])

    def test_n1_standalone_vr_token_not_embedded_substring(self):
        for name in ("powerofthree's Tweaks VR", "Base Object Swapper VR",
                     "VR", "Skyrim VR", "Standalone VR Plugin",
                     "VR-only combat fix"):
            with self.subTest(name=name):
                self.assertTrue(requirements._different_runtime(name), name)
        for name in ("vray renderer", "VROverhaul", "overdrive",
                     "NVram Fix", "vroom", "PowerObjectSaver"):
            with self.subTest(name=name):
                self.assertFalse(requirements._different_runtime(name), name)
        node = {"modId": "889", "modName": "Base Object Swapper VR",
                "url": "", "externalRequirement": False}
        rows, report = self.audit(
            {888: self.info(888, deps=[node]), 889: self.info(889)})
        self.assertEqual(["Parent"], [row["name"] for row in rows])
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(1, report["summary"]["warned"])
        self.assertIn("other-runtime (VR/LE)", json.dumps(report))


    def test_r2_post_gate_blocks_unlisted_fomod_consumer_missing_master(self):
        parent = self.entry("FOMOD Parent", kind="local", plugins=["Declared.esp"])
        self.catalog([parent])
        self._q7_plugin("FOMOD Parent", "Declared.esp")
        self._q7_plugin("FOMOD Parent", "FOMOD-Choice.esp",
                        ["ActuallyMissing.esm"])
        selected, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(["FOMOD Parent"], [row["name"] for row in selected])
        self.assertEqual(0, report["summary"]["blocked"],
                         "pre-acquire audit checks declared plugins only")
        after = requirements.audit_installed_masters(
            self.ctx, selected, report)
        self.assertEqual([], after,
                         "post-install gate must inspect FOMOD-selected plugins")
        self.assertEqual(1, report["summary"]["blocked"])
        item = report["parents"][0]
        self.assertEqual("BLOCKED", item["state"])
        self.assertTrue(any(r["name"] == "ActuallyMissing.esm" and
                            r["evidence"] == "INSTALLED_TES4" and
                            r["state"] == "UNRESOLVABLE"
                            for r in item["requirements"]))
        self.assertTrue(modops.load_json(self.ctx.catalogue)["entries"][0]["enabled"],
                        "hard block is profile-only, not persisted")

    def test_r2_post_gate_accepts_unlisted_fomod_consumer_with_master(self):
        provider = self.entry("Source", kind="local", plugins=[])
        parent = self.entry("FOMOD Parent", kind="local", plugins=[])
        self.catalog([provider, parent])
        self._q7_plugin("Source", "HiddenMaster.esm")
        self._q7_plugin("FOMOD Parent", "FOMOD-Choice.esp",
                        ["HiddenMaster.esm"])
        selected, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(0, report["summary"]["blocked"])
        after = requirements.audit_installed_masters(self.ctx, selected, report)
        self.assertEqual({"Source", "FOMOD Parent"},
                         {row["name"] for row in after})
        self.assertEqual(0, report["summary"]["blocked"])
        parent_report = next(row for row in report["parents"]
                             if row["name"] == "FOMOD Parent")
        self.assertTrue(any(row["name"] == "HiddenMaster.esm"
                            and row["action"] == "ENABLED_MOD"
                            for row in parent_report["requirements"]))

    def test_r1_installed_parent_satisfied_existing_alias_keeps_provenance(self):
        node = {"modId": "889", "modName": "Framework",
                "url": "", "externalRequirement": False}
        dependency = self.entry("Framework", kind="local", modid=889,
                                auto_requirement_of=["Another Parent"])
        self.catalog([dependency, self.parent()])
        (self.mo2 / "mods" / "Parent").mkdir(parents=True)
        before = self.ctx.catalogue.read_bytes()
        rows, report = requirements.audit(
            self.ctx, adapter=self.adapter({888: self.info(888, deps=[node])}))
        self.assertEqual({"Framework", "Parent"}, {r["name"] for r in rows})
        self.assertEqual(0, report["summary"]["warned"])
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(before, self.ctx.catalogue.read_bytes(),
                         "an installed parent's soft evidence must not persist provenance")


    def test_fix9_disabled_plugin_missing_master_is_not_a_consumer(self):
        owner = self.entry("Owner", kind="local",
                           plugins=["OwnerMain.esp", "OwnerOptional.esp"],
                           disabled_plugins=["owneroptional.esp"])
        self.catalog([owner])
        self._q7_plugin("Owner", "OwnerMain.esp")
        self._q7_plugin("Owner", "OwnerOptional.esp", ["AbsentMaster.esp"])
        installed = requirements._installed_master_index(self.ctx, [owner], 1000)
        self.assertIn("ownermain.esp", installed)
        self.assertNotIn("owneroptional.esp", installed)
        entries, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(["Owner"], [row["name"] for row in entries])
        self.assertEqual(0, report["summary"]["blocked"])
        selected = requirements.audit_installed_masters(self.ctx, entries, report)
        self.assertEqual(["Owner"], [row["name"] for row in selected])
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertNotIn("AbsentMaster.esp", json.dumps(report))
        self.assertTrue(modops.load_json(self.ctx.catalogue)["entries"][0]["enabled"])

    def test_fix9_disabled_plugin_cannot_supply_other_master(self):
        owner = self.entry("Owner", kind="local",
                           plugins=["OwnerMain.esp", "HiddenMaster.esm"],
                           disabled_plugins=["HiddenMaster.esm"])
        consumer = self.entry("Consumer", kind="local", plugins=[])
        self.catalog([owner, consumer])
        self._q7_plugin("Owner", "OwnerMain.esp")
        self._q7_plugin("Owner", "HiddenMaster.esm")
        self._q7_plugin("Consumer", "FomodSelected.esp", ["HiddenMaster.esm"])
        installed = requirements._installed_master_index(
            self.ctx, [owner, consumer], 1000)
        self.assertNotIn("hiddenmaster.esm", installed)
        self.assertEqual([], requirements._master_providers(
            [owner, consumer], "HiddenMaster.esm", 1000, self.ctx),
            "disabled catalogue hint cannot become a provider")
        entries, report = requirements.audit(self.ctx, adapter=self.adapter({}))
        self.assertEqual(2, len(entries))
        chosen = requirements.audit_installed_masters(self.ctx, entries, report)
        self.assertEqual(["Owner"], [row["name"] for row in chosen])
        self.assertEqual(1, report["summary"]["blocked"])
        rec = next(row for row in report["parents"]
                   if row["name"] == "Consumer")
        self.assertTrue(any(r["name"] == "HiddenMaster.esm" and
                            r["state"] == "UNRESOLVABLE" for r in rec["requirements"]))


    def test_fix9_catalogue_nexus_alias_manifest_is_evidence_scoped(self):
        catalogue = modops.load_json(
            modops.ROOT / "config" / "modlist-catalog.json")["entries"]
        expected = {
            "Keyword Item Distributor 4.1.0 1.7.99+": (55728, "powerof3/Keyword-Item-Distributor"),
            "Frozen Electrocuted Combustion 6.1.3 1.7.99+": (3532, "powerof3/FEC"),
            "Pandora Behaviour Engine v5.0.0-beta": (
                133232, "Monitor221hz/Pandora-Behaviour-Engine-Plus"),
            "Faster HDT-SMP": (57339, None),
        }
        for name, (alias, repo) in expected.items():
            with self.subTest(name=name):
                entry = next(e for e in catalogue if e["name"] == name)
                self.assertEqual([alias], entry["nexus_alias_modids"])
                self.assertEqual(0, entry.get("modid", 0))
                if repo is not None:
                    self.assertEqual("github", entry["kind"])
                    self.assertEqual(repo, entry["repo"])
                else:
                    self.assertEqual("local", entry["kind"])
        self.assertEqual(4, sum(bool(entry.get("nexus_alias_modids"))
                                for entry in catalogue))

    def test_fix9_live_shape_cross_kind_aliases_satisfy_without_auto_add(self):
        aliases = [
            (55728, "Keyword Item Distributor (KID)"),
            (3532, "Frozen Electrocuted Combustion"),
            (133232, "Pandora Behaviour Engine Plus"),
            (57339, "FSMP - Faster HDT-SMP"),
        ]
        providers = [self.entry("Existing " + str(mid), kind="local", modid=0,
                                nexus_alias_modids=[mid]) for mid, _ in aliases]
        deps = [{"modId": str(mid), "modName": label, "url": "",
                 "externalRequirement": False} for mid, label in aliases]
        rows, report = self.audit(
            {888: self.info(888, deps=deps)}, providers + [self.parent()])
        self.assertEqual(5, len(rows))
        self.assertEqual(0, report["summary"]["blocked"])
        self.assertEqual(0, report["summary"]["auto_added"])
        self.assertEqual(0, report["summary"]["warned"])
        parent = next(row for row in report["parents"] if row["name"] == "Parent")
        self.assertEqual(["CATALOGUE_ALIAS"] * len(aliases),
                         [r["action"] for r in parent["requirements"]])
        self.assertEqual({mid for mid, _ in aliases},
                         {r["modid"] for r in parent["requirements"]})
        self.assertNotIn("requires", next(row for row in rows
                                         if row["name"] == "Parent"))


if __name__ == "__main__":
    unittest.main()
