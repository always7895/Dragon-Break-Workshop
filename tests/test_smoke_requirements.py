"""Offline requirement closure with injected Nexus/GitHub metadata and TEMP MO2."""
import contextlib, copy, datetime as dt, http.client, json, re, struct, time, unittest, urllib.error
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_requirements as requirements
from modops_sources import NexusGithubAdapter
import modops_stability as stability
import modops_worldqa
class RequirementsSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.command = "go"
    def parent(self, **extra):
        return {**self.entry("Parent", kind="nexus", modid=888, fileid=990, version="1.0", plugins=[], tier=1000), **extra}
    def info(self, modid, *, deps=(), contents=("Textures/known.dds",), name=None, fileid=None, **extra):
        fid = (990 if modid == 888 else modid + 100) if fileid is None else fileid
        return {"name": name or ("Parent" if modid == 888 else f"Requirement {modid}"), "author": "Synthetic", "version": "1.0", "metadata_complete": True, "adult": False, "requirements": list(deps), "translations": [], "files": [{"fileId": fid, "category": "MAIN", "name": "Main AE 1.7.104", "version": "1.0"}], "contents": list(contents) if contents is not None else None, **extra}
    def node(self, modid=889, name="Framework", url="", ext=False):
        return {"modId": str(modid), "modName": name, "url": url, "externalRequirement": ext}
    def adapter(self, mapping, github=None, contents=None):
        def fetch(modid):
            val = mapping[modid]
            if isinstance(val, Exception):
                raise val
            return copy.deepcopy(val)
        return NexusGithubAdapter(nexus=fetch, github=github or (lambda *_: None), contents=contents or (lambda *_: ["Textures/known.dds"]))
    def audit(self, mapping=None, entries=None, **kwargs):
        if entries is not None or mapping is not None:
            self.catalog([self.parent()] if entries is None else entries)
        return requirements.audit(self.ctx, adapter=self.adapter(mapping or {}), **kwargs)
    def aud_cat(self, entries, mapping=None, **kwargs):
        self.catalog(entries)
        return requirements.audit(self.ctx, adapter=self.adapter(mapping or {}), **kwargs)
    def aim(self, rows, rep): return requirements.audit_installed_masters(self.ctx, rows, rep)
    def dwp(self, rows, **kw): return requirements.deactivate_waiting_parents(self.ctx, rows, **kw)
    def entries(self): return modops.load_json(self.ctx.catalogue)["entries"]
    def cache(self): return modops.load_json(self.ctx.profile_dir / "modops-requirements-cache.json")
    def reset(self, entries=None):
        self.setUp()
        if entries is not None: self.catalog(entries)
    def cb(self): return self.ctx.catalogue.read_bytes()
    def mk(self, *names):
        for n in names:
            (self.mo2 / "mods" / n).mkdir(parents=True, exist_ok=True)
    def write_plugin(self, owner, plugin, masters=()):
        folder = self.mo2 / "mods" / owner
        folder.mkdir(parents=True, exist_ok=True)
        data = b"".join(b"MAST" + struct.pack("<H", len(m.encode("ascii")) + 1) + m.encode("ascii") + b"\0" for m in masters)
        path = folder / plugin
        path.write_bytes(b"TES4" + struct.pack("<I", len(data)) + bytes(16) + data)
        return path
    def set_profile(self, modlist_lines, plugin_lines=()):
        ml, pl = self.ctx.profile_dir / "modlist.txt", self.ctx.profile_dir / "plugins.txt"
        ml.write_text("\n".join(modlist_lines) + "\n", encoding="utf-8")
        if plugin_lines:
            pl.write_text("\n".join(plugin_lines) + "\n", encoding="utf-8")
        return ml, pl
    def nexus_rows(self, n, start=100000):
        return [self.entry(f"P{i}", kind="nexus", modid=start + i, fileid=200000 + i) for i in range(n)]
    def gql_aliases(self, query):
        return [(int(a), int(m)) for a, m in re.findall(r'r(\d+):mod\(modId:"(\d+)"', query)]
    def gql_ok(self, query):
        return {f"r{i}": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": []}} for i, _ in self.gql_aliases(query)}
    def gql_audit(self, side_effect, **kw):
        with mock.patch.object(modops, "nexus_query", side_effect=side_effect), mock.patch.object(modops, "_nexus_next_call", 0.0):
            return requirements.audit(self.ctx, adapter=NexusGithubAdapter(), **kw)
    def go_stack(self, stack, **overrides):
        defaults = { (modops.Context, "validate_live"): {}, (modops, "require_owned_profile"): {}, (modops, "require_job_breakaway"): {}, (modops, "file_version"): {"return_value": modops.RUNTIME}, (modops, "ensure_7zip"): {"return_value": self.base / "7za.exe"}, (modops, "ensure_skse"): {}, (modops, "ensure_engine_part2"): {}, (modops, "check_skse_sources"): {"return_value": []}, (modops, "repair_mod_acls"): {}, (modops, "snapshot"): {"return_value": self.base / "snapshot"}, (modops, "restore_go_failure"): {}, (stability, "hardware_report"): {"return_value": {}}, (stability, "disk_preflight"): {"return_value": {"warnings": []}}, (modops_worldqa, "skylink_profile_warning"): {"return_value": []}}
        for k, kw in defaults.items():
            if k[1] not in overrides:
                stack.enter_context(mock.patch.object(k[0], k[1], **kw))
        for p in overrides.values():
            stack.enter_context(p)
    def test_satisfied_auto_added_chain_and_cycles(self):
        rows, report = self.audit({888: self.info(888, deps=[{"modId": 889}])}, [self.entry("Framework", kind="local", modid=889, tier=1000), self.parent()])
        self.assertTrue({"Framework", "Parent"} == {r["name"] for r in rows} and "requires" not in next(r for r in rows if r["name"] == "Parent") and "CATALOGUE_MODID" in json.dumps(report) and report["summary"]["blocked"] == 0 and report["summary"]["satisfied"] >= 1)
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[{"modId": 889}]), 889: self.info(889)})
        self.assertEqual((1, 1), (report["summary"]["auto_added"], report["summary"]["waiting_for_download"]), report)
        parent, dep = next(r for r in rows if r["name"] == "Parent"), next(r for r in rows if r.get("modid") == 889)
        self.assertTrue((([dep["name"]], "auto-added requirement of Parent", ["Parent"], {888, 889})) == ((parent["requires"], dep["why"], dep["auto_requirement_of"], {r["modid"] for r in self.entries()})) and (report.get("catalogue_backup") and Path(report["catalogue_backup"]).is_file()))
        page = self.ctx.downloads / "modops-nexus-click.html"
        with mock.patch.object(modops, "resolve_nexus", side_effect=lambda _c, reqs, **_k: (self.assertEqual([889], [i["modid"] for i in reqs]), modops.nexus_click_page(reqs, page), {})[2]):
            modops.acquire(self.ctx, [dep], wait_seconds=0)
        self.assertIn("mods/889?tab=files", page.read_text(encoding="utf-8"))
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[{"modId": 889}]), 889: self.info(889, deps=[{"modId": 890}]), 890: self.info(890)})
        by_id = {r["modid"]: r for r in rows}
        self.assertEqual((2, 3, [by_id[889]["name"]], [by_id[890]["name"]]), (report["summary"]["auto_added"], len(rows), by_id[888]["requires"], by_id[889]["requires"]))
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Requirement 889")]), 889: self.info(889, deps=[self.node(888, "Parent")])})
        by_id = {e["modid"]: e for e in rows}
        saved = self.entries()
        self.assertTrue(((1, 0, 0, {888, 889})) == ((report["summary"]["auto_added"], report["summary"]["blocked"], report["summary"]["warned"], set(by_id))) and ("Parent" not in by_id[889].get("requires", []) and next(e for e in saved if e["modid"] == 888)["enabled"] and "requirement_blocked" not in saved[0]))
    def test_external_disabled_tier_and_owner_rules(self):
        for deps, reason, blocks, warns in (([{"externalRequirement": True, "url": "https://modpub.net/mod/1"}], "no approved source adapter", 0, 1), ([{"externalRequirement": True, "name": "Dawnguard"}], "missing required DLC master", 1, 0)):
            with self.subTest(deps=deps):
                (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
                rows, report = self.audit({888: self.info(888, deps=deps)})
                self.assertTrue(((["Parent"] if not blocks else [], blocks, warns)) == (([r["name"] for r in rows], report["summary"]["blocked"], report["summary"]["warned"])) and (reason) in (json.dumps(report)))
        self.setUp()
        for variant in ({"enabled": False, "keep_disabled": True}, {"enabled": True, "tier": 1500}):
            with self.subTest(variant=variant):
                _, report = self.audit({888: self.info(888, deps=[{"modId": 889}])}, [self.entry("Framework", kind="local", modid=889, **variant), self.parent()])
                self.assertEqual((0, 1), (report["summary"]["blocked"], report["summary"]["warned"]))
                self.assertTrue(next(r for r in self.entries() if r["modid"] == 888)["enabled"], "a soft requirement must never disable an owner")
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Framework")])}, [self.entry("Framework", kind="local", modid=889, enabled=False), self.parent()])
        self.assertTrue((0, 1, ["Parent"]) == (report["summary"]["reenabled"], report["summary"]["warned"], [r["name"] for r in rows]) and not next(r for r in self.entries() if r["modid"] == 889)["enabled"])
        self.setUp()
        self.ctx.rules = {"exclusive_groups": [{"group": "weather", "modids": [900, 889]}]}
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Weather")])}, [self.entry("Weather Present", kind="local", modid=900, enabled=True), self.entry("Weather Missing", kind="local", modid=889, enabled=False), self.parent()])
        self.assertEqual((0, 0, 0, {"Weather Present", "Parent"}), (report["summary"]["blocked"], report["summary"]["warned"], report["summary"]["reenabled"], {r["name"] for r in rows}))
    def test_tes4_masters_cache_fallback_and_github_adapter(self):
        self.write_plugin("Parent", "Parent.esp", ["UnknownMissing.esm"])
        rows, report = self.aud_cat([self.parent(plugins=["Parent.esp"])], {888: self.info(888)})
        self.assertTrue(rows == [] and "missing master with no enabled eligible provider" in json.dumps(report))
        self.setUp()
        self.assertEqual(1, self.aud_cat([self.parent()], {888: self.info(888)})[1]["fetched"])
        original = self.cb()
        second = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(AssertionError("network not allowed")), contents=lambda *_: (_ for _ in ()).throw(AssertionError("contents"))))
        self.assertTrue((0, original) == (second[1]["fetched"], self.cb()) and second[1]["cached"] >= 1)
        self.setUp()
        broken = {888: OSError("synthetic unreachable")}
        blocked, report = self.audit(broken)
        self.assertTrue(blocked == [] and "requirements metadata unavailable" in json.dumps(report))
        rows, fallback = self.audit(broken, [self.entry("Curated", kind="local"), self.parent(requires=["Curated"])])
        self.assertTrue((2, 0) == (len(rows), fallback["summary"]["blocked"]) and "curated requires fallback" in json.dumps(fallback))
        for info in (self.info(889, contents=None), self.info(889, contents=("Data/Shared.esp",))):
            with self.subTest(contents=info["contents"]):
                (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
                self.catalog([self.parent()] + ([self.entry("Other", plugins=["Shared.esp"])] if info["contents"] else []))
                _, report = requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888, deps=[{"modId": 889}]), 889: info}, contents=lambda *_: None))
                self.assertTrue((0, 0, 1) == (report["summary"]["auto_added"], report["summary"]["blocked"], report["summary"]["warned"]) and 889 not in [r.get("modid") for r in self.entries()])
        self.setUp()
        url = "https://github.com/acme/resource/releases/tag/v2"
        gh = {"name": "Resource", "version": "v2", "metadata_complete": True, "files": [{"name": "resource.zip", "digest": "sha256:" + "b" * 64, "browser_download_url": "https://github.com/acme/resource/releases/download/v2/resource.zip"}], "contents": ["Textures/resource.dds"]}
        adapter = self.adapter({888: self.info(888, deps=[{"externalRequirement": True, "url": url, "name": "Resource"}])}, github=lambda repo, tag: gh)
        self.assertEqual("github", adapter.resolve({"externalRequirement": True, "url": url})["kind"])
        self.catalog([self.parent()])
        rows, report = requirements.audit(self.ctx, adapter=adapter)
        gh_row = next(r for r in rows if r.get("kind") == "github")
        self.assertEqual((1, "b" * 64, "AUTO", "CLICK", None), (report["summary"]["auto_added"], gh_row["sha256"], adapter.acquire_plan(gh_row)["mode"], adapter.acquire_plan({"kind": "nexus", "modid": 888})["mode"], adapter.resolve({"externalRequirement": True, "url": "https://modpub.net/p/123"})))
    def test_post_download_masters_and_cache_expiry(self):
        rows, report = self.aud_cat([self.parent(plugins=["Parent.esp"]), self.entry("Child", requires=["Parent"], plugins=[])], {888: self.info(888)})
        self.assertEqual(2, len(rows))
        self.write_plugin("Parent", "Parent.esp", ["Unprovided.esm"])
        self.assertTrue(self.aim(rows, report) == [] and all(r["enabled"] for r in self.entries()) and report["summary"]["blocked"] >= 2 and "missing master with no enabled provider" in json.dumps(report) and (self.ctx.profile_dir / "modops-requirements.json").is_file())
        self.setUp()
        rows, report = self.aud_cat([self.entry("Provider", kind="local", plugins=["Shared.esm"]), self.parent(plugins=["Parent.esp"])], {888: self.info(888)})
        self.write_plugin("Parent", "Parent.esp", ["Shared.esm"])
        self.write_plugin("Provider", "Shared.esm")
        self.assertTrue((2, 0) == (len(self.aim(rows, report)), report["summary"]["blocked"]) and "Shared.esm" in json.dumps(report))
        self.reset([self.parent()])
        start, calls = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc), []
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), self.info(mid))[1], contents=lambda *_: ["Textures/known.dds"])
        for days, expected in ((0, [888]), (6, [888]), (8, [888, 888])):
            requirements.audit(self.ctx, adapter=adapter, now=start + dt.timedelta(days=days))
            self.assertEqual(expected, calls)
        cat = modops.load_json(self.ctx.catalogue)
        cat["entries"][0]["fileid"] = 991
        modops.write_catalogue(self.ctx.catalogue, cat)
        requirements.audit(self.ctx, adapter=adapter, now=start + dt.timedelta(days=8))
        self.assertEqual([888, 888, 888], calls)
    def test_go_requirement_gate_and_dependency_ordering(self):
        class StopAudit(Exception): pass
        class FallbackReached(Exception): pass
        self.catalog([self.parent()])
        with contextlib.ExitStack() as stack:
            self.go_stack(stack, ensure_7zip=mock.patch.object(modops, "ensure_7zip", side_effect=FallbackReached), audit=mock.patch.object(requirements, "audit", side_effect=StopAudit))
            auditor = requirements.audit
            with mock.patch("builtins.print") as logger, self.assertRaises(FallbackReached):
                modops.run_go(self.args)
        auditor.assert_called_once()
        self.assertTrue(any("[requirements] audit unavailable: StopAudit" in str(c) for c in logger.call_args_list))
        self.setUp()
        class StopAfterInstall(Exception): pass
        self.catalog([self.parent(requires=["Requirement"], plugins=[]), self.entry("Requirement", kind="nexus", modid=889, fileid=991, tier=1000)])
        entries, events = modops.read_catalogue(self.ctx), []
        def fake_acquire(ctx, items, *, on_ready=None, **kwargs):
            on_ready(next(e for e in items if e["name"] == "Parent"), self.base / "parent.zip")
            self.assertEqual([], events)
            on_ready(next(e for e in items if e["name"] == "Requirement"), self.base / "dependency.zip")
            self.assertEqual(["Requirement", "Parent"], events)
            return {"Parent": self.base / "parent.zip", "Requirement": self.base / "dependency.zip"}
        report = {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with contextlib.ExitStack() as stack:
            self.go_stack(stack, install_one=mock.patch.object(modops, "install_one", side_effect=lambda c, e, a, replace=False: (events.append(e["name"]), (c.mo2 / "mods" / e["name"]).mkdir(parents=True, exist_ok=True))), acquire=mock.patch.object(modops, "acquire", side_effect=fake_acquire), audit=mock.patch.object(requirements, "audit", return_value=(entries, report)), masters=mock.patch.object(requirements, "audit_installed_masters", return_value=entries), write_profile=mock.patch.object(modops, "write_profile", side_effect=StopAfterInstall))
            self.assertRaises(StopAfterInstall, lambda: modops.run_go(self.args))
        self.assertEqual(["Requirement", "Parent"], events)
    def test_soft_unknown_quarantine_cascade_malformed_and_offline(self):
        deps = [self.node(889, "Requirement 889"), {"externalRequirement": True, "url": "https://modpub.net/mod/2"}]
        rows, report = self.audit({888: self.info(888, deps=deps), 889: self.info(889)})
        cat = self.entries()
        p, q = next(e for e in cat if e["modid"] == 888), next(e for e in cat if e["modid"] == 889)
        self.assertTrue(({r["modid"] for r in rows}, report["summary"]["auto_added"], report["summary"]["warned"], report["summary"]["blocked"]) == ({888, 889}, 1, 1, 0) and p["requires"] == [q["name"]] and p["enabled"] and "no approved source adapter" in json.dumps(report))
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Framework"), {"externalRequirement": True, "url": "https://modpub.net/mod/2"}])}, [self.entry("Framework", modid=889, kind="local", enabled=False), self.parent()])
        self.assertTrue(([r["name"] for r in rows], report["summary"]["blocked"], report["summary"]["warned"], report["summary"]["reenabled"]) == (["Parent"], 0, 1, 0) and not next(e for e in self.entries() if e["name"] == "Framework")["enabled"])
        self.setUp()
        receipt = self.mo2 / "mods" / "Framework" / ".modops-install.json"
        receipt.parent.mkdir(parents=True)
        modops.write_json(receipt, {"schema": "fixture", "status": "COMPLETE"})
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {"Framework": modops.sha256(receipt)})
        rows, report = self.aud_cat([self.entry("Framework", kind="local", modid=889), self.parent()], {888: self.info(888, deps=[{"modId": 889}])})
        self.assertTrue(({r["name"] for r in rows}, report["summary"]["blocked"], report["summary"]["warned"]) == ({"Framework", "Parent"}, 0, 1) and next(e for e in self.entries() if e["name"] == "Parent")["enabled"] and "quarantined by startup isolation" in json.dumps(report))
        self.setUp()
        rows, report = self.aud_cat([self.entry("Source", kind="local", plugins=["Source.esp"]), self.entry("Dependent", kind="local", plugins=["Dependent.esp"])])
        self.write_plugin("Source", "Source.esp", ["Missing.esm"])
        self.write_plugin("Dependent", "Dependent.esp", ["Source.esp"])
        self.assertTrue((len(rows), self.aim(rows, report), report["summary"]["blocked"]) == (2, [], 2) and "dependency was blocked after archive inspection" in json.dumps(report) and all(i["enabled"] for i in self.entries()))
        self.setUp()
        selected, report = self.aud_cat([self.entry("Broken", kind="local", plugins=["Broken.esp"])])
        path = self.mo2 / "mods" / "Broken" / "Broken.esp"
        path.parent.mkdir(parents=True)
        payload = b"MAST" + struct.pack("<H", 12) + b"xx"
        path.write_bytes(b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload)
        self.assertTrue(self.aim(selected, report) == [] and "unverified master header" in json.dumps(report))
        provider = NexusGithubAdapter()
        self.assertTrue(provider.resolve({"url": "https://unsupported.invalid/resource", "modId": 889, "externalRequirement": False}) is None and provider.resolve({"modId": 889})["kind"] == "nexus")
        self.reset([self.parent()])
        before = self.cb()
        rows, result = requirements.audit(self.ctx, adapter=self.adapter({}), offline=True, persist=False)
        self.assertTrue((rows, result["fetched"], self.cb()) == ([], 0, before) and not (self.ctx.profile_dir / "modops-requirements.json").exists())
    def test_graphql_batch_validation_poison_and_quota(self):
        calls, payload = [], {"r0": {"modRequirements": {"nexusRequirements": {"nodes": [{"modId": 889, "modName": "Dependency"}]}, "dlcRequirements": []}}, "r1": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": [{"gameExpansion": {"name": "Dawnguard"}}]}}}
        with mock.patch.object(modops, "nexus_query", side_effect=lambda q, v: (calls.append((q, v)), payload)[1]):
            result = NexusGithubAdapter().requirements_batch([888, 900])
        self.assertTrue(len(calls) == 1 and all(t in calls[0][0] for t in ('r0:mod(modId:"888"', 'r1:mod(modId:"900"', "modRequirements", "dlcRequirements{gameExpansion{name}}")) and all(t not in calls[0][0] for t in ("dlcName", "modFiles", "translations", "modFileContents")) and (result[888]["requirements"][0]["modId"], result[900]["requirements"][0]["name"]) == (889, "Dawnguard"))
        self.catalog(self.nexus_rows(30))
        before, calls = self.cb(), []
        chosen, report = self.gql_audit(lambda q, _v: (calls.append(q), {"errors": [{"message": "Cannot query field dlcName", "extensions": {"code": "undefinedField"}}]})[1])
        self.assertEqual(([], 1, 0, before, requirements.CACHE_SCHEMA, {}), (chosen, len(calls), report["summary"]["blocked"], self.cb(), self.cache()["schema"], self.cache()["items"]))
        self.reset([self.parent()])
        path, key = self.ctx.profile_dir / "modops-requirements-cache.json", requirements._cache_key(888, 990, "1.0")
        modops.write_json(path, {"schema": "modops.requirements-cache.v1", "cursor": 17, "items": {key: {"checked_utc": "2026-11-11T14:00:00+00:00", "data": {"requirements_unverified": True, "requirements": [], "failure": "ModopsError"}}}})
        calls = []
        selected, result = self.gql_audit(lambda q, _v: (calls.append(q), self.gql_ok(q))[1])
        self.assertTrue((len(calls), [e["name"] for e in selected], result["cached"], result["summary"]["unverified_this_run"]) == (1, ["Parent"], 0, 0) and self.cache()["schema"] == requirements.CACHE_SCHEMA and not self.cache()["items"][key]["data"].get("requirements_unverified"))
        self.reset([self.parent()])
        _, report = self.gql_audit(modops.ModopsError("Nexus GraphQL metadata error; never downloading from website"))
        self.assertEqual((1, 1, {}), (report["fetched"], report["metadata_failures"], self.cache()["items"]))
        self.reset([self.parent()])
        original = self.cb()
        with mock.patch.object(modops, "_nexus_next_call", time.monotonic() + 120), mock.patch.object(modops, "nexus_query", side_effect=AssertionError("must not make live call")):
            selected, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(([], True, 0, 0, original), (selected, report["budget_exhausted"], report["fetched"], report["summary"]["blocked"], self.cb()))
    def test_outage_recovery_budget_cursor_and_negative_cache(self):
        self.catalog([self.entry("Stable", kind="nexus", modid=888, fileid=990), self.entry("Other", kind="nexus", modid=889, fileid=991), self.entry("Dependent", kind="local", requires=["Stable"])])
        self.mk("Stable", "Other")
        baseline = self.cb()
        first, rec = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(http.client.IncompleteRead(b"", 12))))
        self.assertTrue(({e["name"] for e in first}, rec["summary"]["blocked"], self.cb()) == ({"Stable", "Other", "Dependent"}, 0, baseline) and rec["metadata_failures"] > 0)
        second, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: self.info(m, name="Stable" if m == 888 else "Other")))
        self.assertTrue((len(second), report["summary"]["unverified_this_run"], self.cb()) == (3, 0, baseline) and all(r.get("enabled", True) for r in self.entries()))
        self.reset([self.parent()])
        original = self.cb()
        rows, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(RuntimeError("outage"))))
        self.assertEqual(([], 0, 1, "REQUIREMENTS_UNVERIFIED_THIS_RUN", original), (rows, report["summary"]["blocked"], report["summary"]["unverified_this_run"], report["parents"][0]["state"], self.cb()))
        returned, recovered = requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual((["Parent"], 0, original), ([r["name"] for r in returned], recovered["summary"]["unverified_this_run"], self.cb()))
        self.reset(self.nexus_rows(1000))
        self.ctx.requirements_call_budget, original, calls = 35, self.cb(), []
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), {"requirements": []})[1])
        selected, first = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual((35, 35, 0, 965, True, original), (len(calls), len(selected), first["summary"]["blocked"], first["summary"]["unverified_this_run"], first["budget_exhausted"], self.cb()))
        selected2, second = requirements.audit(self.ctx, adapter=adapter)
        self.assertEqual((70, 70, 70, 0, original), (len(calls), len(set(calls)), len(selected2), second["summary"]["blocked"], self.cb()))
        self.reset([self.parent()])
        started, calls = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc), []
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), {"requirements_unverified": True, "requirements": []})[1])
        for delta, expected in ((dt.timedelta(0), [888]), (dt.timedelta(hours=20), [888]), (dt.timedelta(days=2), [888, 888])):
            requirements.audit(self.ctx, adapter=adapter, now=started + delta)
            self.assertEqual(expected, calls)
        self.catalog([self.parent()])
        healthy = self.adapter({888: self.info(888)})
        requirements.audit(self.ctx, adapter=healthy, now=started + dt.timedelta(days=4))
        self.mk("Parent")
        with mock.patch.object(healthy, "requirements_batch", side_effect=RuntimeError("synthetic outage")):
            selected, report = requirements.audit(self.ctx, adapter=healthy, now=started + dt.timedelta(days=13))
        self.assertEqual((["Parent"], 0), ([x["name"] for x in selected], report["summary"]["blocked"]))
    def test_exceptions_corrupt_cache_write_failure_legacy_and_backups(self):
        for error in (http.client.IncompleteRead(b"x", 2), RuntimeError("fake service down"), TypeError("wrong metadata")):
            with self.subTest(error=type(error).__name__):
                self.catalog([self.parent()])
                self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
                (self.ctx.profile_dir / "modops-requirements-cache.json").write_text("{invalid", encoding="utf-8")
                before = self.cb()
                current, info = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(error)))
                self.assertEqual(([], 0, before), (current, info["summary"]["blocked"], self.cb()))
        self.reset([self.parent()])
        before = self.cb()
        with mock.patch.object(modops, "write_catalogue", side_effect=OSError("synthetic disk failure")), self.assertRaisesRegex(OSError, "synthetic disk failure"):
            requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888, deps=[{"modId": 889}]), 889: self.info(889)}))
        self.assertEqual(before, self.cb())
        self.reset([self.parent(enabled=False, requirement_blocked=["old dependency"]), self.entry("Owner", kind="local", enabled=False)])
        before = self.cb()
        selected, report = requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888)}))
        saved = self.entries()
        self.assertTrue(([e["name"] for e in selected], report["legacy_restored"]) == (["Parent"], ["Parent"]) and saved[0]["enabled"] and "requirement_blocked" not in saved[0] and not saved[1]["enabled"] and before != self.cb())
        retained = self.cb()
        requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888)}))
        self.assertEqual(retained, self.cb())
        self.reset([self.entry(f"P{i}", kind="nexus", modid=1000 + i) for i in range(10)])
        mapping = {1000 + i: self.info(1000 + i, deps=[{"modId": 889}]) for i in range(10)}
        mapping[889] = self.info(889)
        selected, report = requirements.audit(self.ctx, adapter=self.adapter(mapping))
        self.assertTrue(report["summary"]["auto_added"] == 1 and {f"P{i}" for i in range(10)} == set(next(r for r in selected if r.get("modid") == 889)["auto_requirement_of"]) and Path(report["catalogue_backup"]).is_relative_to(self.ctx.backup) and list(self.ctx.catalogue.parent.glob("*.backup-requirements-*")) == [])
        for i in range(8):
            changed = modops.load_json(self.ctx.catalogue)
            changed["requirements_synthetic_revision"] = i
            requirements._backup_catalogue(self.ctx, changed)
        self.assertLessEqual(len(list((self.ctx.backup / "requirements").glob("modlist-catalog-*.json"))), 5)
    def test_pending_providers_and_deactivation_guards(self):
        parent, pending = self.entry("Parent", kind="local", plugins=["Parent.esp"], requires=["Pending"]), self.entry("Pending", kind="local")
        self.catalog([parent, pending])
        self.mk("Parent")
        ml, _ = self.set_profile(["+Parent", "-Pending"])
        self.assertTrue(self.dwp([parent, pending], pending_providers={"Pending"}) == [] and ml.read_text(encoding="utf-8").startswith("+Parent") and self.dwp([parent, pending], pending_providers={"Other"}, dry_run=True) == ["Parent"])
        cache = self.mo2.parent / "dl-cache"
        cache.mkdir(parents=True)
        archive = cache / "prov.7z"
        archive.write_bytes(b"provider")
        row = {"kind": "nexus", "modid": 5, "fileid": 6, "size": 8, "sha256": modops.sha256(archive), "md5": modops.md5(archive)}
        self.ctx.download_cache = cache
        provider = self.entry("Prov", kind="nexus", modid=5, fileid=6, archive="prov.7z")
        with mock.patch.object(modops, "cache_index", return_value={"prov.7z": row}):
            self.assertEqual({"prov"}, modops.scheduled_provider_names(self.ctx, [provider]))
            row["md5"] = "0" * 32
            self.assertEqual(set(), modops.scheduled_provider_names(self.ctx, [provider]))
        self.reset([parent, pending])
        self.mk("Parent")
        ml, pl = self.set_profile(["+Parent", "-Pending"], ["*Parent.esp"])
        before = self.cb()
        self.assertTrue(self.dwp([parent, pending]) == ["Parent"] and ml.read_text(encoding="utf-8").startswith("-Parent") and pl.read_text(encoding="utf-8") == "Parent.esp\n" and before == self.cb())
        self.mk("Pending")
        with mock.patch.object(modops, "requires_install", return_value=False):
            self.assertEqual([], self.dwp([parent, pending]))
        self.write_plugin("Parent", "Parent.esp")
        modops.write_profile(self.ctx, [parent, pending])
        self.assertTrue("+Parent" in ml.read_text(encoding="utf-8") and "*Parent.esp" in pl.read_text(encoding="utf-8"))
        self.setUp()
        updated, fw, child = self.entry("Requirement 2.0", kind="local"), self.entry("Framework", kind="local", plugins=["Framework.esm"], requires=["Requirement 2.0"]), self.entry("Child", kind="local", plugins=["Child.esp"], requires=["Framework"])
        self.catalog([updated, fw, child])
        self.mk("Requirement 1.0", "Framework", "Child")
        ml, pl = self.set_profile(["+Requirement 1.0", "+Framework", "+Child"], ["*Framework.esm", "*Child.esp"])
        before = (ml.read_bytes(), pl.read_bytes())
        self.assertEqual(([], before), (self.dwp([updated, fw, child]), (ml.read_bytes(), pl.read_bytes())))
        self.setUp()
        req = self.entry("Address Library", kind="nexus", modid=32444, fileid=2)
        parents = [self.entry(f"User{i}", kind="local", requires=["Address Library"]) for i in range(5)]
        self.catalog([req] + parents)
        self.mk(*(r["name"] for r in [req] + parents))
        ml, _ = self.set_profile(["+" + r["name"] for r in [req] + parents])
        before = ml.read_bytes()
        with mock.patch.object(modops, "requires_install", side_effect=AssertionError("readiness must be read-only")), mock.patch.object(modops, "installed_meta", return_value={"fileid": 1}):
            self.assertEqual(([], before), (self.dwp([req] + parents), ml.read_bytes()))
    def test_master_cascade_protected_blast_bisection_and_capacity(self):
        missing = self.entry("Missing dependency")
        fw = self.entry("Framework", kind="local", plugins=["Framework.esm"], requires=["Missing dependency"])
        spare = self.entry("Spare", kind="local", plugins=["Framework.esm"], disabled_plugins=["Framework.esm"])
        child = self.entry("Child", kind="local", plugins=["Child.esp"])
        self.catalog([missing, fw, spare, child])
        for n in ("Framework", "Spare"):
            self.write_plugin(n, "Framework.esm")
        self.write_plugin("Child", "Child.esp", ["Framework.esm"])
        ml, _ = self.set_profile(["-Missing dependency", "+Framework", "+Spare", "+Child"], ["*Framework.esm", "*Child.esp"])
        self.assertTrue("Child" in self.dwp([missing, fw, spare, child]) and "-Child" in ml.read_text(encoding="utf-8"))
        self.reset([missing, fw, child])
        self.write_plugin("Framework", "Framework.esm")
        self.write_plugin("Child", "Child.esp", ["Framework.esm"])
        ml, pl = self.set_profile(["-Missing dependency", "+Framework", "+Child"], ["*Framework.esm", "*Child.esp"])
        self.assertTrue(self.dwp([missing, fw, child]) == ["Child", "Framework"] and "-Framework" in ml.read_text(encoding="utf-8") and "-Child" in ml.read_text(encoding="utf-8") and pl.read_text(encoding="utf-8") == "Framework.esm\nChild.esp\n")
        self.set_profile(["-Missing dependency", "+Framework", "+Child"], ["*Framework.esm", "*Child.esp"])
        self.assertTrue(self.dwp([missing, fw, child]) == ["Child", "Framework"] and "-Child" in ml.read_text(encoding="utf-8") and "*Child.esp" not in pl.read_text(encoding="utf-8"))
        self.setUp()
        protected = self.entry("Framework", protected_framework=True, requires=["Missing dependency"])
        self.catalog([missing, protected])
        self.mk("Framework")
        ml, _ = self.set_profile(["+Framework", "-Missing dependency"])
        baseline = ml.read_bytes()
        self.assertRaisesRegex(modops.ModopsError, "protected framework/master", lambda: self.dwp([missing, protected]))
        self.assertEqual(baseline, ml.read_bytes())
        parents = [self.entry(f"User{i}", kind="local", requires=["Missing dependency"]) for i in range(26)]
        self.catalog([missing] + parents)
        self.mk(*(r["name"] for r in parents))
        ml, _ = self.set_profile(["+" + r["name"] for r in parents] + ["-Missing dependency"])
        baseline = ml.read_bytes()
        self.assertRaisesRegex(modops.ModopsError, "more than 25", lambda: self.dwp([missing] + parents))
        self.assertEqual(baseline, ml.read_bytes())
        self.reset(self.nexus_rows(120))
        original, calls = self.cb(), []
        def fake_gql(query, _):
            calls.append(query)
            if any(m == 100030 for _, m in self.gql_aliases(query)):
                raise modops.ModopsError("Nexus GraphQL metadata error")
            return self.gql_ok(query)
        with mock.patch.object(modops, "nexus_query", side_effect=fake_gql), mock.patch.object(modops, "_nexus_next_call", 0.0):
            selected, first = requirements.audit(self.ctx, adapter=NexusGithubAdapter())
            self.assertTrue((len(selected), first["summary"]["unverified_this_run"], first["summary"]["blocked"], self.cb()) == (119, 1, 0, original) and len(calls) < 35)
            before = len(calls)
            second, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual((119, before, 0, 1), (len(second), len(calls), report["summary"]["blocked"], report["summary"]["unverified_this_run"]))
        self.reset(self.nexus_rows(30))
        original, calls = self.cb(), []
        selected, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(urllib.error.URLError("synthetic network outage")))[1])
        self.assertTrue(((0, 1, 0, original)) == ((len(selected), len(calls), report["summary"]["blocked"], self.cb())) and (30) == (len(self.gql_audit(lambda q, _: self.gql_ok(q))[0])))
        self.reset(self.nexus_rows(40))
        self.ctx.requirements_call_budget, calls = 3, []
        _, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(modops.ModopsError("Nexus GraphQL metadata error")))[1])
        self.assertTrue(len(calls) <= 3 and report["fetched"] <= 3 and report["budget_exhausted"] and report["summary"]["blocked"] == 0)
        for audit_patch, msg in ( (mock.patch.object(requirements, "audit", return_value=([self.parent()], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}})), "capacity overflow"), (mock.patch.object(requirements, "audit", side_effect=RuntimeError("synthetic bad audit")), "fallback capacity overflow")):
            with self.subTest(msg=msg):
                self.catalog([self.parent()])
                cap = modops.ModopsError(f"synthetic {msg}")
                with mock.patch.object(modops.Context, "validate_live"), mock.patch.object(modops, "require_owned_profile"),  mock.patch.object(modops, "require_job_breakaway"), mock.patch.object(modops, "file_version", return_value=modops.RUNTIME),  audit_patch, mock.patch.object(modops, "enforce_install_budget", side_effect=[None, cap]) as budget,  mock.patch.object(modops, "ensure_7zip", side_effect=AssertionError("must stop before tools")), self.assertRaisesRegex(modops.ModopsError, msg):
                    modops.run_go(self.args)
                self.assertEqual(2, budget.call_count)
    def test_f1_modid_match_restore_cursor_and_overlay_groups(self):
        newest, parent = self.entry("Modern Framework", kind="nexus", modid=12345, fileid=20), self.entry("Parent", kind="local", requires=["Modern Framework"])
        self.catalog([newest, parent])
        legacy = self.mo2 / "mods" / "Old Unrelated Title"
        legacy.mkdir(parents=True)
        modops.write_json(legacy / ".modops-install.json", {"modid": 12345, "fileid": 19, "name": "Old Unrelated Title"})
        self.mk("Parent")
        ml, _ = self.set_profile(["+Parent", "+Old Unrelated Title"])
        self.assertTrue(self.dwp([newest, parent]) == [] and "+Parent" in ml.read_text(encoding="utf-8"))
        self.setUp()
        class StopAfterInstall(Exception): pass
        self.catalog([self.entry("Pending", kind="local"), self.entry("Parent", kind="local", plugins=["Parent.esp"], requires=["Pending"])])
        entries = modops.read_catalogue(self.ctx)
        self.mk("Parent")
        ml, pl = self.set_profile(["+Parent", "-Pending"], ["*Parent.esp"])
        restored, report = [], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with contextlib.ExitStack() as stack:
            self.go_stack(stack, restore=mock.patch.object(modops, "restore_go_failure", side_effect=lambda *_: (restored.append(True), self.set_profile(["+Parent", "-Pending"], ["*Parent.esp"]))), acquire=mock.patch.object(modops, "acquire", return_value={}), audit=mock.patch.object(requirements, "audit", return_value=(entries, report)), masters=mock.patch.object(requirements, "audit_installed_masters", return_value=entries), write_profile=mock.patch.object(modops, "write_profile", side_effect=StopAfterInstall))
            self.assertRaises(StopAfterInstall, lambda: modops.run_go(self.args))
        self.assertTrue(restored == [True] and "-Parent" in ml.read_text(encoding="utf-8") and "*Parent.esp" not in pl.read_text(encoding="utf-8") and self.entries()[1]["enabled"])
        self.reset(self.nexus_rows(60))
        starts = []
        def fail(query, _):
            starts.append(int(re.search(r'r0:mod\(modId:"(\d+)"', query).group(1)))
            raise urllib.error.URLError("synthetic network outage")
        with mock.patch.object(modops, "nexus_query", side_effect=fail), mock.patch.object(modops, "_nexus_next_call", 0.0):
            requirements.audit(self.ctx, adapter=NexusGithubAdapter())
            requirements.audit(self.ctx, adapter=NexusGithubAdapter())
        self.assertEqual(([100000, 100012], 24, {}), (starts, self.cache()["cursor"], self.cache()["items"]))
        self.setUp()
        base, cht = self.entry("USSEP Framework", kind="local", plugins=["SharedUSSEP.esm"]), self.entry("CHT USSEP Overlay", kind="translation", plugins=["SharedUSSEP.esm"])
        leaf, unrelated = self.entry("EVG Conditional Idles", kind="local", plugins=["Leaf.esp"], requires=["Brand New Requirement 1.0"]), self.entry("Unrelated", kind="local", plugins=["Unrelated.esp"])
        self.catalog([base, cht, leaf, unrelated])
        for e in (base, cht, leaf, unrelated):
            for p in e["plugins"]:
                self.write_plugin(e["name"], p, ["SharedUSSEP.esm"] if e is leaf else ())
        ml, pl = self.set_profile(["+USSEP Framework", "+CHT USSEP Overlay", "+EVG Conditional Idles", "+Unrelated"], ["*SharedUSSEP.esm", "*Leaf.esp", "*Unrelated.esp"])
        self.assertEqual(["EVG Conditional Idles"], self.dwp([base, cht, leaf, unrelated]))
        ml_txt, pl_txt = ml.read_text(encoding="utf-8"), pl.read_text(encoding="utf-8")
        self.assertTrue(all(s in ml_txt for s in ("+USSEP Framework", "+CHT USSEP Overlay", "+Unrelated", "-EVG Conditional Idles")) and "*SharedUSSEP.esm" in pl_txt and "*Leaf.esp" not in pl_txt)
        self.setUp()
        fw, ov = self.entry("USSEP Framework", kind="local", plugins=["SharedUSSEP.esm"], requires=["Brand New Requirement 1.0"]), self.entry("CHT USSEP Overlay", kind="translation", plugins=["SharedUSSEP.esm"])
        self.catalog([fw, ov])
        for r in (fw, ov):
            self.write_plugin(r["name"], "SharedUSSEP.esm")
        ml, pl = self.set_profile(["+USSEP Framework", "+CHT USSEP Overlay"], ["*SharedUSSEP.esm"])
        before = (ml.read_bytes(), pl.read_bytes())
        self.assertTrue(self.dwp([fw, ov]) == ["USSEP Framework"] and before[0] != ml.read_bytes() and "-USSEP Framework" in ml.read_text(encoding="utf-8") and "+CHT USSEP Overlay" in ml.read_text(encoding="utf-8") and before[1] == pl.read_bytes())
        self.setUp()
        fw, ov = self.entry("Framework", kind="local", plugins=["Shared.esm"], requires=["New Requirement"]), self.entry("CHT Overlay", kind="translation", plugins=["Shared.esm"], requires=["New Requirement"])
        self.catalog([fw, ov])
        for r in (fw, ov):
            self.write_plugin(r["name"], "Shared.esm")
        ml, pl = self.set_profile(["+Framework", "+CHT Overlay"], ["*Shared.esm"])
        self.assertTrue(self.dwp([fw, ov]) == ["CHT Overlay", "Framework"] and "+Framework" not in ml.read_text(encoding="utf-8") and "+CHT Overlay" not in ml.read_text(encoding="utf-8") and "*Shared.esm" not in pl.read_text(encoding="utf-8"))
        self.setUp()
        expected, parent = self.entry("Engine Fixes Part 2", kind="local"), self.entry("Parent", kind="local", requires=["Engine Fixes Part 2"])
        self.catalog([expected, parent])
        self.mk("Engine Fixes Part 1", "Parent")
        ml, _ = self.set_profile(["+Engine Fixes Part 1", "+Parent"])
        self.assertTrue(self.dwp([expected, parent]) == ["Parent"] and "-Parent" in ml.read_text(encoding="utf-8"))
    def test_k1_protected_refusal_and_three_run_install(self):
        parent = self.entry("Protected Framework", kind="local", plugins=["Framework.esm"], requires=["Requirement 889"], protected_framework=True)
        missing = self.entry("Requirement 889", kind="nexus", modid=889, fileid=991, tier=1000, auto_requirement_of=["Protected Framework"])
        other = self.entry("Other Outstanding", kind="nexus", modid=890, fileid=992, tier=1000)
        self.catalog([parent, missing, other])
        self.mk(parent["name"])
        ml, pl = self.set_profile(["+Protected Framework", "-Requirement 889"], ["*Framework.esm"])
        before, entries = (ml.read_bytes(), pl.read_bytes()), modops.read_catalogue(self.ctx)
        report = {"summary": {"satisfied": 0, "auto_added": 1, "waiting_for_download": 1, "blocked": 0}}
        captured, page, real_resolve = [], self.ctx.downloads / "modops-nexus-click.html", modops.resolve_nexus
        with contextlib.ExitStack() as stack:
            self.go_stack(stack, write_profile=mock.patch.object(modops, "write_profile", side_effect=RuntimeError("profile")), install_one=mock.patch.object(modops, "install_one", side_effect=AssertionError("must not install")), resolve=mock.patch.object(modops, "resolve_nexus", side_effect=lambda c, o, **kw: (captured.append((o, kw)), real_resolve(c, o, **kw))[1]), watch=mock.patch.object(modops, "_nexus_watch_files", side_effect=lambda c: list(c.downloads.iterdir())), audit=mock.patch.object(requirements, "audit", return_value=(entries, report)))
            with mock.patch("builtins.print") as printed, self.assertRaisesRegex(modops.ModopsError, "waiting for 2 manually clicked"):
                modops.run_go(self.args)
        html = page.read_text(encoding="utf-8")
        self.assertTrue((len(captured), sorted(e["modid"] for e in captured[0][0]), captured[0][1]["wait_seconds"]) == (1, [889, 890], 0) and callable(captured[0][1].get("on_ready")) and "mods/889?tab=files" in html and "mods/890?tab=files" in html and "waiting for 1 new requirement(s)" not in str(printed.call_args_list) and "unsafe deactivation skipped" in str(printed.call_args_list) and before == (ml.read_bytes(), pl.read_bytes()) and self.entries()[0]["enabled"])
        self.setUp()
        class ProfileReached(Exception): pass
        self.catalog([parent, missing])
        self.mk(parent["name"])
        ml, pl = self.set_profile(["+Protected Framework", "-Requirement 889"], ["*Framework.esm"])
        original, entries = (ml.read_bytes(), pl.read_bytes()), modops.read_catalogue(self.ctx)
        record = {"summary": {"satisfied": 0, "auto_added": 1, "waiting_for_download": 1, "blocked": 0}}
        installs, reports = [], []
        def fake_install(ctx, entry, archive, replace=False):
            installs.append((entry["name"], archive.name))
            folder = ctx.mo2 / "mods" / entry["name"]
            folder.mkdir(parents=True, exist_ok=True)
            modops.write_json(folder / ".modops-install.json", {"modid": entry["modid"], "fileid": entry["fileid"]})
        def once():
            with contextlib.ExitStack() as stack:
                self.go_stack(stack, install_one=mock.patch.object(modops, "install_one", side_effect=fake_install), write_profile=mock.patch.object(modops, "write_profile", side_effect=lambda c, o: (reports.append([e["name"] for e in o]), (_ for _ in ()).throw(ProfileReached()))), payload=mock.patch.object(modops, "payload_report", return_value=[]), watch=mock.patch.object(modops, "_nexus_watch_files", side_effect=lambda c: list(c.downloads.iterdir())), hashes=mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [{"modId": 889, "fileId": 991}] for d in ds}), audit=mock.patch.object(requirements, "audit", return_value=(entries, record)), masters=mock.patch.object(requirements, "audit_installed_masters", return_value=entries))
                with mock.patch("builtins.print") as logs, self.assertRaises(ProfileReached):
                    modops.run_go(self.args)
            return str(logs.call_args_list)
        page = self.ctx.downloads / "modops-nexus-click.html"
        self.assertTrue(installs == [] and "waiting for 1 new requirement(s)" in once() and "mods/889?tab=files" in page.read_text(encoding="utf-8") and original == (ml.read_bytes(), pl.read_bytes()))
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        (self.ctx.downloads / "requirement-889.zip").write_bytes(b"fake Nexus archive")
        run2 = once()
        page_txt = page.read_text(encoding="utf-8")
        self.assertTrue([n for n, _ in installs] == ["Requirement 889"] and (self.mo2 / "mods" / missing["name"]).is_dir() and original == (ml.read_bytes(), pl.read_bytes()) and "Protected Framework" in reports[-1] and "mods/889?tab=files" not in page_txt and "Overall: 1/1 done; 0 needed" in page_txt and "waiting for 0 new requirement(s)" in run2)
        once()
        self.assertTrue((self.mo2 / "mods" / missing["name"]).is_dir() and len(reports) >= 3)
    def test_dry_run_protection_flags_and_shared_master_providers(self):
        self.catalog([self.parent(requires=[])])
        original, original_files = self.cb(), set(self.ctx.profile_dir.iterdir())
        adapter = self.adapter({888: self.info(888, deps=[{"modId": 889}]), 889: self.info(889)})
        args = copy.copy(self.args)
        args.command, args.dry_run = "requirements", True
        orig_write, cache_path = modops.write_text, self.ctx.profile_dir / "modops-requirements-cache.json"
        with mock.patch.object(modops, "write_catalogue", side_effect=AssertionError("catalogue write forbidden")),  mock.patch.object(modops, "write_text", side_effect=lambda p, c: (self.assertEqual(cache_path, Path(p)), orig_write(p, c))[1]), mock.patch("builtins.print") as log:
            self.assertEqual(0, modops.run_requirements_dry_run(args, adapter=adapter))
        out = str(log.call_args_list)
        self.assertTrue("DRY-RUN" in out and "would add" in out and original == self.cb() and set(self.ctx.profile_dir.iterdir()) - original_files == {cache_path} and not (self.ctx.profile_dir / "modops-requirements.json").exists())
        with self.assertRaisesRegex(modops.ModopsError, "requires --dry-run"):
            args.dry_run = False
            modops.run_requirements_dry_run(args, adapter=adapter)
        with mock.patch.object(modops, "run_requirements_dry_run", return_value=0) as runner:
            self.assertEqual(0, modops.main(["requirements", "--dry-run", "--profile", self.ctx.profile, "--mo2", str(self.ctx.mo2), "--catalog", str(self.ctx.catalogue)]))
        runner.assert_called_once()
        names = {e["name"]: e for e in modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["entries"]}
        required = ("Community Shaders 1.9.1", "PGPatcher 2.4.0", "Sound Record Distributor 1.5.4", "Base Object Swapper 3.5.0 1.7.99+", "SkyPatcher 8.0.1", "Keyword Item Distributor 4.1.0 1.7.99+", "FormList Manipulator 1.7.0.1", "Description Framework 3.0.0", "XP32 Maximum Skeleton Special Extended - XPMSSE", "SKSE Menu Framework 3.23 1.7.104", "Pandora Behaviour Engine v5.0.0-beta")
        self.assertTrue(all(names[n].get("protected_framework") is True for n in required))
        self.setUp()
        master = "SharedUSSEP.esp"
        overlay, base, child = self.entry("CHT - USSEP and Core Fixes", kind="translation", plugins=[master]), self.entry("USSEP", kind="local", plugins=[master]), self.entry("Dependent", kind="local", plugins=["Dependent.esp"])
        self.catalog([overlay, base, child])
        self.assertEqual(["USSEP", "CHT - USSEP and Core Fixes"], [p["name"] for p in requirements._master_providers([overlay, base, child], master, 1000, self.ctx, consumer="Dependent")])
        for row in (overlay, base, child):
            for p in row["plugins"]:
                self.write_plugin(row["name"], p, [master] if row is child else ())
        selected, report = self.audit()
        rec = next(r for r in report["parents"] if r["name"] == "Dependent")
        self.assertTrue({"USSEP", "CHT - USSEP and Core Fixes", "Dependent"} == {r["name"] for r in selected} and rec["state"] == "SATISFIED" and "USSEP" in [r["name"] for r in rec["requirements"] if r["evidence"] == "TES4_HEADER"] and (3, 0) == (len(self.aim(selected, report)), report["summary"]["blocked"]))
        self.setUp()
        plugin = "Shared.esp"
        rows_in = [self.entry("CHT Overlay", kind="translation", plugins=[plugin]), self.entry("Base A", kind="local", plugins=[plugin]), self.entry("Base B", kind="local", plugins=[plugin]), self.entry("Dependent", kind="local", plugins=["Dependent.esp"])]
        for row in rows_in:
            for item in row["plugins"]:
                self.write_plugin(row["name"], item, [plugin] if row["name"] == "Dependent" else ())
        entries, report = self.aud_cat(rows_in)
        self.assertIn("Base A", [r["name"] for r in next(r for r in report["parents"] if r["name"] == "Dependent")["requirements"] if r["evidence"] == "TES4_HEADER"])
        (self.mo2 / "mods" / "Base A" / plugin).write_bytes(b"corrupt")
        after = [e["name"] for e in self.aim(entries, report)]
        self.assertTrue("Base A" not in after and "Base B" in after and "Dependent" in after and next(r for r in report["parents"] if r["name"] == "Dependent")["state"] != "BLOCKED")
        self.setUp()
        base, overlay, child = self.entry("Base Framework", kind="local", plugins=["Shared.esp"]), self.entry("CHT Overlay", kind="translation", plugins=["Shared.esp"], requires=["Not Installed New Asset"]), self.entry("Consumer", kind="local", plugins=["Child.esp"])
        for row in (base, overlay, child):
            for p in row["plugins"]:
                self.write_plugin(row["name"], p, ["Shared.esp"] if row is child else ())
        ml, pl = self.set_profile(["+Base Framework", "+CHT Overlay", "+Consumer"], ["*Shared.esp", "*Child.esp"])
        ml_txt = (self.assertEqual(["CHT Overlay"], self.dwp([base, overlay, child])), ml.read_text(encoding="utf-8"))[1]
        self.assertTrue("+Base Framework" in ml_txt and "-CHT Overlay" in ml_txt and "+Consumer" in ml_txt and pl.read_text(encoding="utf-8") == "*Shared.esp\n*Child.esp\n")
    def test_l4_m2_m3_dry_run_full_and_arrival(self):
        data = {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 1, "unverified_this_run": 1, "keep_last_good": 1}, "auto_added": [], "parents": [ {"name": "Installed Stable", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD", "requirements": []}, {"name": "Unverified New", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN", "action": "SKIP_THIS_RUN", "requirements": []}, {"name": "Proven Missing", "state": "BLOCKED", "action": "SKIP_THIS_RUN", "blocking": ["required DLC missing"], "requirements": []}]}
        args = copy.copy(self.args)
        args.dry_run, args.full = True, False
        with mock.patch.object(requirements, "audit", return_value=([], data)), mock.patch.object(requirements, "deactivate_waiting_parents", return_value=[]), mock.patch("builtins.print") as out:
            self.assertEqual(0, modops.run_requirements_dry_run(args))
        lines = [str(c.args[0]) for c in out.call_args_list]
        self.assertTrue(all(sum(pat in s or s.startswith(pat) for s in lines) == 1 for pat in ("would keep (metadata unavailable)", "[requirements] would hold ", "would skip (blocked: required DLC missing)")) and "would keep 1, would hold 1, would skip 1" in "\n".join(lines) and not any("would hold Installed Stable" in s for s in lines))
        self.reset(self.nexus_rows(40))
        self.ctx.requirements_call_budget, cache_path, calls = 3, self.ctx.profile_dir / "modops-requirements-cache.json", []
        modops.write_json(cache_path, {"schema": requirements.CACHE_SCHEMA, "cursor": 37, "full_cursor": 0, "items": {}})
        chosen, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: (calls.append(m), {"requirements": []})[1]), full=True, persist=False, cache_only=True)
        saved = self.cache()
        self.assertTrue((len(chosen), len(calls), report["fetched"], report["full_audit"]) == (40, 40, 40, True) and report["call_budget"] > 3 and saved["cursor"] == 37 and saved["full_cursor"] > 0)
        with mock.patch.object(modops, "run_requirements_dry_run", return_value=0) as runner:
            self.assertEqual(0, modops.main(["requirements", "--dry-run", "--full", "--mo2", str(self.ctx.mo2), "--catalog", str(self.ctx.catalogue)]))
        self.assertTrue(runner.call_args.args[0].full)
        self.reset(self.nexus_rows(30))
        calls = []
        _, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(modops.ModopsError("Nexus daily API quota exhausted")))[1], full=True)
        self.assertEqual((1, 1, {}), (len(calls), report["metadata_failures"], self.cache()["items"]))
        self.setUp()
        parent = self.entry("Protected Framework", kind="local", plugins=["Framework.esm"], requires=["Requirement 889", "Requirement 890"], protected_framework=True)
        first, second = self.entry("Requirement 889", kind="nexus", modid=889, fileid=991, auto_requirement_of=["Protected Framework"]), self.entry("Requirement 890", kind="nexus", modid=890, fileid=992, auto_requirement_of=["Protected Framework"])
        self.catalog([parent, first, second])
        self.mk(parent["name"])
        self.set_profile(["+Protected Framework", "-Requirement 889", "-Requirement 890"], ["*Framework.esm"])
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        (self.ctx.downloads / "verified-889.zip").write_bytes(b"synthetic 889")
        entries, installs, labels, report = modops.read_catalogue(self.ctx), [], [], {"summary": {"satisfied": 0, "auto_added": 2, "waiting_for_download": 2, "blocked": 0}}
        def install(ctx, item, archive, replace=False):
            installs.append(item["name"])
            f = ctx.mo2 / "mods" / item["name"]
            f.mkdir(parents=True, exist_ok=True)
            modops.write_json(f / ".modops-install.json", {"modid": item["modid"], "fileid": item["fileid"]})
        with contextlib.ExitStack() as stack:
            self.go_stack(stack, install_one=mock.patch.object(modops, "install_one", side_effect=install), payload=mock.patch.object(modops, "payload_report", side_effect=lambda c, o, installed=(): (labels.extend(installed), [])[1]), write_profile=mock.patch.object(modops, "write_profile", side_effect=RuntimeError("reached")), watch=mock.patch.object(modops, "_nexus_watch_files", side_effect=lambda c: list(c.downloads.iterdir())), hashes=mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda hs: {k: [{"modId": 889, "fileId": 991}] for k in hs}), audit=mock.patch.object(requirements, "audit", return_value=(entries, report)), masters=mock.patch.object(requirements, "audit_installed_masters", return_value=entries))
            with mock.patch("builtins.print") as logger, self.assertRaises(RuntimeError):
                modops.run_go(self.args)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertTrue((installs, labels) == (["Requirement 889"], ["Requirement 889"]) and "waiting for 1 new requirement(s): Requirement 890" in str(logger.call_args_list) and "mods/889?tab=files" not in page and "Overall: 1/2 done; 1 needed" in page and "mods/890?tab=files" in page)
    def test_p1_to_p4_resolution_cycles_aliases_and_dry_run(self):
        node, adapter = self.node(889, "Framework"), NexusGithubAdapter()
        self.assertTrue(adapter.resolve(node)["modid"] == 889 and all(adapter.resolve(dict(node, modId=b)) is None for b in ("0", "-1", "3.4", "", " 889 ", "１２３", False)))
        rows, report = self.audit({888: self.info(888, deps=[node])}, [self.entry("Framework", kind="local", modid=889), self.parent()])
        self.assertTrue(({r["name"] for r in rows}, report["summary"]["blocked"], report["summary"]["warned"]) == ({"Framework", "Parent"}, 0, 0) and "CATALOGUE_MODID" in json.dumps(report) and "requires" not in next(r for r in rows if r["name"] == "Parent"))
        self.setUp()
        address = self.entry("Address Library for SKSE Plugins", kind="nexus", modid=32444, fileid=990, requires=["Existing 0"])
        chain = [self.entry(f"Existing {i}", kind="local", requires=[f"Existing {i + 1}" if i < 4 else "Address Library for SKSE Plugins"]) for i in range(5)]
        rows, report = self.audit({888: self.info(888), 32444: self.info(32444, name="Address Library for SKSE Plugins")}, [self.parent(requires=["Existing 0"])] + chain + [address])
        self.assertTrue((len(rows), report["summary"]["blocked"]) == (7, 0) and not any("requirement recursion beyond 3 levels" in str(i) or "requirement cycle" in str(i) for i in report["parents"]) and next(r for r in report["parents"] if r["name"] == "Address Library for SKSE Plugins")["state"] == "SATISFIED")
        self.setUp()
        self.mk("Parent")
        self.catalog([self.parent()])
        before = self.cb()
        rows, report = self.audit({888: self.info(888, deps=[self.node(998877, "Unverified Optional")])})
        self.assertTrue(([r["name"] for r in rows], report["summary"]["blocked"], report["summary"]["warned"], report["parents"][0]["state"], self.cb()) == (["Parent"], 0, 1, "REVIEW", before) and "suggested Unverified Optional (Nexus 998877)" in json.dumps(report))
        self.setUp()
        aliases = [(266, "Unofficial Skyrim Special Edition Patch - USSEP"), (120946, "PGPatcher 2.4.0"), (43158, "Lux"), (56095, "Lux Orbis 4.5"), (37085, "Embers XD")]
        catalogue = ([self.entry(n, kind="local", modid=0) for _, n in aliases] + [self.entry("Open Animation Replacer 3.2.1", kind="local", modid=92109), self.entry("Pandora Behaviour Engine v5.0.0-beta", kind="github", modid=0), self.entry("Address Library for SKSE Plugins", kind="local", modid=32444), self.parent()])
        nodes = ([self.node(m, n.split(" 2.4.0")[0]) for m, n in aliases] + [self.node(33746, "Dynamic Animation Replacer"), self.node(60033, "Nemesis Unlimited Behavior Engine"), self.node(987654, "VR Address Library"), self.node(30379, "SKSE64")])
        self.ctx.game.mkdir(parents=True, exist_ok=True)
        (self.ctx.game / "skse64_loader.exe").write_bytes(b"offline fixture")
        rows, report = self.audit({888: self.info(888, deps=nodes)}, catalogue)
        parent = next(r for r in report["parents"] if r["name"] == "Parent")
        txt = json.dumps(parent)
        self.assertTrue((report["summary"]["blocked"], report["summary"]["warned"], len(rows)) == (0, 0, len(catalogue)) and [r["state"] for r in parent["requirements"]] == ["SATISFIED"] * len(nodes) and "CATALOGUE_ALIAS" in txt and "ACTIVE_ALTERNATIVE" in txt and "GAME_ROOT_SKSE" in txt)
        self.setUp()
        self.mk("Parent")
        rows, report = self.aud_cat([self.parent(requires=["Missing Curated"])], {888: self.info(888, deps=[self.node(998877, "Optional Nexus")])})
        self.assertTrue((rows, report["summary"]["blocked"], report["parents"][0]["state"]) == ([], 1, "BLOCKED") and "CURATED" in json.dumps(report) and "named catalogue requirement missing" in json.dumps(report))
        self.reset([self.parent()])
        args = copy.copy(self.args)
        args.dry_run, args.full = True, False
        with mock.patch.object(requirements, "deactivate_waiting_parents", return_value=[]), mock.patch("builtins.print") as log:
            self.assertEqual(0, modops.run_requirements_dry_run(args, adapter=self.adapter({888: self.info(888, deps=[self.node(998877, "Unavailable Nexus")])})))
        lines = [str(c.args[0]) for c in log.call_args_list]
        counts = [s for s in lines if "dry-run classes:" in s]
        self.assertTrue(len(counts) == 1 and "would keep 0, would hold 0, would skip 0, would warn 1, would add 0" in counts[0] and sum(s.startswith("[requirements] would warn Parent") for s in lines) == 1 and "METADATA_FAILURE" in "\n".join(lines))
    def test_q1_to_q4_installed_masters_and_cli_drift(self):
        self.write_plugin("Katana", "KatanaPatch.esp", ["Katana.esp"])
        self.write_plugin("Katana", "Katana.esp")
        rows, report = self.aud_cat([self.entry("Katana", kind="local", plugins=["KatanaPatch.esp"])])
        mrows = next(x for x in report["parents"] if x["name"] == "Katana")["requirements"]
        self.assertTrue(([r["name"] for r in rows], report["summary"]["blocked"]) == (["Katana"], 0) and ("TES4_HEADER", "INSTALLED_SELF", "Katana.esp") in [(x["evidence"], x["action"], x["name"]) for x in mrows] and "requires" not in rows[0] and ([x["name"] for x in self.aim(rows, report)], report["summary"]["blocked"]) == (["Katana"], 0))
        self.setUp()
        master = "Lux - Nebarra Follower.esp"
        overlay, source, consumer = self.entry("CHT - Lux Overlay", kind="translation", plugins=[master]), self.entry("Lux - Patch Hub", kind="local", plugins=[]), self.entry("Nebarra Patch", kind="local", plugins=["NebarraPatch.esp"])
        self.write_plugin(overlay["name"], master)
        self.write_plugin(source["name"], master)
        self.write_plugin(consumer["name"], "NebarraPatch.esp", [master])
        rows, report = self.aud_cat([overlay, source, consumer])
        owners = [r["name"] for r in next(x for x in report["parents"] if x["name"] == "Nebarra Patch")["requirements"] if r["action"] == "INSTALLED_OWNER"]
        self.assertTrue((len(rows), report["summary"]["blocked"]) == (3, 0) and source["name"] in owners and overlay["name"] not in owners and (len(self.aim(rows, report)), report["summary"]["blocked"]) == (3, 0))
        self.setUp()
        item = self.entry("Game Dependent", kind="local", plugins=["Mod.esp"])
        (self.ctx.game / "Data").mkdir(parents=True, exist_ok=True)
        (self.ctx.game / "Data" / "RareGameMaster.esm").write_bytes(b"fixture")
        self.write_plugin(item["name"], "Mod.esp", ["RareGameMaster.esm"])
        rows, report = self.aud_cat([item])
        self.assertTrue((len(rows), report["summary"]["blocked"]) == (1, 0) and "GAME_DATA" in json.dumps(report) and len(self.aim(rows, report)) == 1)
        self.setUp()
        a, b = self.entry("Khajiit Will Follow", kind="local", plugins=["A.esp"]), self.entry("Forgotten City Patch", kind="local", plugins=["B.esp"])
        self.write_plugin(a["name"], "A.esp", ["B.esp"])
        self.write_plugin(b["name"], "B.esp", ["A.esp"])
        rows, report = self.aud_cat([a, b])
        self.assertTrue(({e["name"] for e in rows}, report["summary"]["blocked"]) == ({"Khajiit Will Follow", "Forgotten City Patch"}, 0) and "dependency unavailable or cyclic" not in json.dumps(report) and all(p["state"] == "SATISFIED" and any(r["action"] == "INSTALLED_OWNER" for r in p["requirements"]) for p in report["parents"]) and (len(self.aim(rows, report)), report["summary"]["blocked"]) == (2, 0))
        self.setUp()
        gen = self.entry("PGPatcher Output", kind="generated", plugins=["PGPatcher.esp"])
        path = self.write_plugin(gen["name"], "PGPatcher.esp", ["NotBuiltYet.esp"])
        rows, report = self.aud_cat([self.entry("Sky Sync", kind="local", requires=["PGPatcher Output"]), gen])
        gen_rep = next(r for r in report["parents"] if r["name"] == "PGPatcher Output")
        self.assertTrue(({e["name"] for e in rows}, report["summary"]["blocked"], report["summary"]["warned"]) == ({"PGPatcher Output", "Sky Sync"}, 0, 1) and gen_rep["state"] == "REVIEW" and any(r["action"] == "REGENERATE" for r in gen_rep["requirements"]) and (len(self.aim(rows, report)), report["summary"]["blocked"], report["summary"]["warned"]) == (2, 0, 1))
        path.unlink()
        (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
        rows2, report2 = self.audit()
        self.assertTrue((len(rows2), report2["summary"]["blocked"], len(self.aim(rows2, report2))) == (2, 0, 2) and any("regenerate" in str(r.get("reason")) for r in report2["parents"][0]["requirements"] + report2["parents"][1]["requirements"]))
        self.setUp()
        self.write_plugin("Disabled Provider", "Required.esm")
        self.write_plugin("Consumer", "Consumer.esp", ["Required.esm"])
        rows, report = self.aud_cat([self.entry("Disabled Provider", kind="local", enabled=False, plugins=[]), self.entry("Consumer", kind="local", plugins=["Consumer.esp"])])
        self.assertTrue((rows, report["summary"]["blocked"]) == ([], 1) and "missing master with no enabled eligible provider" in json.dumps(report))
        self.setUp()
        report = {"parents": [{"name": "Installed", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD"}, {"name": "Deferred", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN", "action": "SKIP_THIS_RUN"}, {"name": "Blocked", "state": "BLOCKED", "action": "SKIP_THIS_RUN", "blocking": ["missing hard master"]}, {"name": "Generated", "state": "REVIEW", "action": "WARN", "requirements": [{"state": "REVIEW", "reason": "regenerate: missing master"}]}], "summary": {"satisfied": 0, "auto_added": 1, "waiting_for_download": 1, "blocked": 1, "unverified_this_run": 1, "warned": 1, "keep_last_good": 1, "reenabled": 0}, "auto_added": [{"name": "New", "required_by": "Parent"}]}
        args = copy.copy(self.args)
        args.dry_run, args.full = True, False
        with mock.patch.object(requirements, "audit", return_value=([], report)), mock.patch.object(requirements, "deactivate_waiting_parents", return_value=[]), mock.patch("builtins.print") as logs:
            self.assertEqual(0, modops.run_requirements_dry_run(args))
        lines = [str(c.args[0]) for c in logs.call_args_list]
        self.assertTrue([s for s in lines if "dry-run classes:" in s] == ["[requirements] dry-run classes: would keep 1, would hold 1, would skip 1, would warn 1, would add 1"] and all(sum(phrase in line for line in lines) == 1 for phrase in ("would add New", "would keep (metadata unavailable) Installed", "would hold Deferred", "would skip (blocked: missing hard master)", "would warn Generated")))
        invalid = copy.deepcopy(report)
        invalid["summary"]["warned"] = 0
        with mock.patch.object(requirements, "audit", return_value=([], invalid)), mock.patch("builtins.print"), self.assertRaisesRegex(modops.ModopsError, "dry-run class/summary mismatch: warned"):
            modops.run_requirements_dry_run(args)
    def test_r1_n1_r2_and_fix9_aliases_fomod_and_disabled_plugins(self):
        self.catalog([self.parent()])
        self.mk("Parent")
        before, fetched = self.cb(), []
        responses = {888: self.info(888, deps=[self.node(889, "Requirement 889")]), 889: self.info(889)}
        rows, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: (fetched.append(m), copy.deepcopy(responses[m]))[1], contents=lambda *_: ["Textures/synthetic.dds"]))
        self.assertTrue((fetched, [r["name"] for r in rows], report["summary"]["auto_added"], report["summary"]["blocked"], report["summary"]["warned"], self.cb()) == ([888], ["Parent"], 0, 0, 1, before) and "suggested Requirement 889 (Nexus 889)" in json.dumps(report) and "catalogue_backup" not in report and 889 not in [e.get("modid") for e in self.entries()])
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Requirement 889")]), 889: self.info(889)})
        self.assertEqual((1, 0, {888, 889}, [next(r for r in rows if r["modid"] == 889)["name"]], ["Parent"]), (report["summary"]["auto_added"], report["summary"]["warned"], {r["modid"] for r in rows}, next(r for r in rows if r["modid"] == 888)["requires"], next(r for r in rows if r["modid"] == 889)["auto_requirement_of"]))
        self.reset([self.entry("Base Target", kind="local", plugins=[]), self.parent(name="New Patch", patch_for=["Base Target"])])
        before, fetched = self.cb(), []
        rows, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: (fetched.append(m), self.info(m, deps=[self.node(889, "Requirement 889")] if m == 888 else []))[1]))
        self.assertTrue((fetched, report["summary"]["auto_added"], report["summary"]["warned"], {r["name"] for r in rows}, self.cb()) == ([888], 0, 1, {"Base Target", "New Patch"}, before) and "patch hub, REVIEW only" in json.dumps(report))
        for patch_name, deps in (("New Mod", [self.node(m, f"Optional {m}") for m in range(889, 895)]), ("Named Patch Hub", [self.node(889, "Optional 889")])):
            with self.subTest(patch_name=patch_name):
                (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
                self.catalog([self.parent(name=patch_name)])
                before, attempted = self.cb(), []
                rows, report = requirements.audit(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: (attempted.append(m), self.info(m, deps=deps if m == 888 else []))[1]))
                self.assertTrue((attempted, report["summary"]["auto_added"], report["summary"]["warned"], [r["name"] for r in rows], self.cb()) == ([888], 0, 1, [patch_name], before) and "catalogue_backup" not in report and all(req["state"] == "REVIEW" for req in report["parents"][0]["requirements"]))
        self.setUp()
        behavior = next(g for g in modops.load_json(modops.ROOT / "config" / "modops-rules.json")["exclusive_groups"] if g["group"] == "behaviour-engine")
        self.assertTrue(3038 in behavior["modids"] and "Pandora Behaviour Engine" in behavior["mod_names"] and set(requirements._KNOWN_ALTERNATIVES[1]["modids"]) == {3038, 60033})
        rows, report = self.audit({888: self.info(888, deps=[self.node(3038, "FNIS SE")])}, [self.entry("Pandora Behaviour Engine v5.0.0-beta", kind="local", modid=0), self.parent()])
        self.assertEqual((0, 0, {"Pandora Behaviour Engine v5.0.0-beta", "Parent"}, "ACTIVE_ALTERNATIVE"), (report["summary"]["auto_added"], report["summary"]["warned"], {r["name"] for r in rows}, next(r for r in report["parents"] if r["name"] == "Parent")["requirements"][0]["action"]))
        for name in ("powerofthree's Tweaks VR", "Base Object Swapper VR", "VR", "Skyrim VR", "Standalone VR Plugin", "VR-only combat fix"):
            with self.subTest(name=name): self.assertTrue(requirements._different_runtime(name), name)
        for name in ("vray renderer", "VROverhaul", "overdrive", "NVram Fix", "vroom", "PowerObjectSaver"):
            with self.subTest(name=name): self.assertFalse(requirements._different_runtime(name), name)
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, "Base Object Swapper VR")]), 889: self.info(889)})
        self.assertTrue(([r["name"] for r in rows], report["summary"]["auto_added"], report["summary"]["warned"]) == (["Parent"], 0, 1) and "other-runtime (VR/LE)" in json.dumps(report))
        self.setUp()
        self.write_plugin("FOMOD Parent", "Declared.esp")
        self.write_plugin("FOMOD Parent", "FOMOD-Choice.esp", ["ActuallyMissing.esm"])
        selected, report = self.aud_cat([self.entry("FOMOD Parent", kind="local", plugins=["Declared.esp"])])
        self.assertTrue(([r["name"] for r in selected], report["summary"]["blocked"], self.aim(selected, report)) == (["FOMOD Parent"], 0, []) and (report["summary"]["blocked"], report["parents"][0]["state"]) == (1, "BLOCKED") and any(r["name"] == "ActuallyMissing.esm" and r["evidence"] == "INSTALLED_TES4" and r["state"] == "UNRESOLVABLE" for r in report["parents"][0]["requirements"]) and self.entries()[0]["enabled"])
        self.setUp()
        self.write_plugin("Source", "HiddenMaster.esm")
        self.write_plugin("FOMOD Parent", "FOMOD-Choice.esp", ["HiddenMaster.esm"])
        selected, report = self.aud_cat([self.entry("Source", kind="local", plugins=[]), self.entry("FOMOD Parent", kind="local", plugins=[])])
        after = self.aim(selected, report)
        self.assertTrue((report["summary"]["blocked"], {r["name"] for r in after}) == (0, {"Source", "FOMOD Parent"}) and any(r["name"] == "HiddenMaster.esm" and r["action"] == "ENABLED_MOD" for r in next(r for r in report["parents"] if r["name"] == "FOMOD Parent")["requirements"]))
        self.setUp()
        self.mk("Parent")
        self.catalog([self.entry("Framework", kind="local", modid=889, auto_requirement_of=["Another Parent"]), self.parent()])
        before = self.cb()
        rows, report = requirements.audit(self.ctx, adapter=self.adapter({888: self.info(888, deps=[self.node(889, "Framework")])}))
        self.assertEqual(({"Framework", "Parent"}, 0, 0, before), ({r["name"] for r in rows}, report["summary"]["warned"], report["summary"]["auto_added"], self.cb()))
        self.setUp()
        owner = self.entry("Owner", kind="local", plugins=["OwnerMain.esp", "OwnerOptional.esp"], disabled_plugins=["owneroptional.esp"])
        self.write_plugin("Owner", "OwnerMain.esp")
        self.write_plugin("Owner", "OwnerOptional.esp", ["AbsentMaster.esp"])
        installed = requirements._installed_master_index(self.ctx, [owner], 1000)
        entries, report = self.aud_cat([owner])
        self.assertTrue("ownermain.esp" in installed and "owneroptional.esp" not in installed and ([r["name"] for r in entries], report["summary"]["blocked"], [r["name"] for r in self.aim(entries, report)], report["summary"]["blocked"]) == (["Owner"], 0, ["Owner"], 0) and "AbsentMaster.esp" not in json.dumps(report) and self.entries()[0]["enabled"])
        self.setUp()
        owner, consumer = self.entry("Owner", kind="local", plugins=["OwnerMain.esp", "HiddenMaster.esm"], disabled_plugins=["HiddenMaster.esm"]), self.entry("Consumer", kind="local", plugins=[])
        self.write_plugin("Owner", "OwnerMain.esp")
        self.write_plugin("Owner", "HiddenMaster.esm")
        self.write_plugin("Consumer", "FomodSelected.esp", ["HiddenMaster.esm"])
        entries, report = self.aud_cat([owner, consumer])
        self.assertTrue("hiddenmaster.esm" not in requirements._installed_master_index(self.ctx, [owner, consumer], 1000) and requirements._master_providers([owner, consumer], "HiddenMaster.esm", 1000, self.ctx) == [] and (len(entries), [r["name"] for r in self.aim(entries, report)], report["summary"]["blocked"]) == (2, ["Owner"], 1) and any(r["name"] == "HiddenMaster.esm" and r["state"] == "UNRESOLVABLE" for r in next(r for r in report["parents"] if r["name"] == "Consumer")["requirements"]))
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["entries"]
        for name, (alias, repo) in {"Keyword Item Distributor 4.1.0 1.7.99+": (55728, "powerof3/Keyword-Item-Distributor"), "Frozen Electrocuted Combustion 6.1.3 1.7.99+": (3532, "powerof3/FEC"), "Pandora Behaviour Engine v5.0.0-beta": (133232, "Monitor221hz/Pandora-Behaviour-Engine-Plus"), "Faster HDT-SMP": (57339, None)}.items():
            with self.subTest(name=name):
                entry = next(e for e in catalogue if e["name"] == name)
                self.assertEqual(([alias], 0, "github" if repo is not None else "local", repo), (entry["nexus_alias_modids"], entry.get("modid", 0), entry["kind"], entry.get("repo")))
        self.assertEqual(4, sum(bool(e.get("nexus_alias_modids")) for e in catalogue))
        self.setUp()
        aliases = [(55728, "Keyword Item Distributor (KID)"), (3532, "Frozen Electrocuted Combustion"), (133232, "Pandora Behaviour Engine Plus"), (57339, "FSMP - Faster HDT-SMP")]
        rows, report = self.audit({888: self.info(888, deps=[self.node(m, lbl) for m, lbl in aliases])}, [self.entry(f"Existing {mid}", kind="local", modid=0, nexus_alias_modids=[mid]) for mid, _ in aliases] + [self.parent()])
        parent = next(r for r in report["parents"] if r["name"] == "Parent")
        self.assertTrue((len(rows), report["summary"]["blocked"], report["summary"]["auto_added"], report["summary"]["warned"]) == (5, 0, 0, 0) and ([r["action"] for r in parent["requirements"]], {r["modid"] for r in parent["requirements"]}) == (["CATALOGUE_ALIAS"] * len(aliases), {m for m, _ in aliases}) and "requires" not in next(r for r in rows if r["name"] == "Parent"))
if __name__ == "__main__":
    unittest.main()
