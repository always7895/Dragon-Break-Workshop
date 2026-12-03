"""Read-only static install audit (plan --static-audit). Temp fixtures only."""
import json, os, struct, subprocess, sys, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_audit as audit, modops_size
def tes4(masters=()):
    payload = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode() + b"\x00" for m in masters)
    return b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload
class StaticAuditSmoke(FakeMO2, unittest.TestCase):
    def nexus(self, name, modid, fileid, **kw):
        return self.entry(name, kind="nexus", modid=modid, fileid=fileid, **kw)
    def receipt(self, row, fomod=(), inputs=None):
        fn = row.get("archive") or row.get("file_name")
        src = self.mo2 / "downloads" / fn if fn else None
        return {"name": row["name"], "kind": row["kind"], "modid": row["modid"], "fileid": row["fileid"], "version": row["version"], "archive": fn, "sha256": modops.sha256(src) if src and src.is_file() else "a" * 64, "fomod": list(fomod), "install_rule_inputs": modops.install_rule_inputs(self.ctx.rules, row) if inputs is None else inputs}
    def plain_archive(self, filename, files=None):
        with zipfile.ZipFile(self.mo2 / "downloads" / filename, "w") as z:
            for name, payload in (files or {"Data/README.txt": b"fixture"}).items():
                z.writestr(name, payload)
    def fomod_archive(self, filename, *, group="Group", choice="Default", source="Payload/asset.txt", output="asset.txt", payload=b"fixture", module_dependencies="", extra=""):
        xml = (f'<config>{module_dependencies}<installSteps><installStep name="Step"><optionalFileGroups>' f'<group name="{group}" type="SelectExactlyOne"><plugins><plugin name="{choice}"><files>' f'<file source="{source}" destination="{output}"/></files></plugin></plugins></group>' f'</optionalFileGroups></installStep></installSteps>{extra}</config>')
        with zipfile.ZipFile(self.mo2 / "downloads" / filename, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", xml)
            if payload is not None:
                z.writestr(source, payload)
    def install(self, name, receipt=None, files=None):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if receipt is not None:
            modops.write_json(folder / ".modops-install.json", receipt)
        for rel, data in (files or {}).items():
            p = folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return folder
    def snapshot(self):
        return {str(p): p.read_bytes() for p in self.mo2.rglob("*") if p.is_file()}
    def run_audit(self, **kw):
        kw.setdefault("presets", {})
        return audit.static_audit(self.ctx, **kw)
    def test_baseline_pass_stale_and_higher_tier_masters(self):
        self.ctx.rules = {"fomod_choices": {"89496:807132": ["Step / Armor / Enabled"]}}
        self.catalog([self.nexus("Winged Hussar Armor and Weapons 1.3", 89496, 807132)])
        self.assertFalse(self.run_audit()["sections"]["fomod"]["ok"])
        sections = self.run_audit(baseline={})["sections"]
        baseline = {n: sorted(audit.finding_keys(n, sections[n])) for n in audit.BASELINED}
        passed = self.run_audit(baseline=baseline)["sections"]["fomod"]
        self.assertEqual((True, []), (passed["ok"], passed["new_findings"]))
        failed = self.run_audit(baseline=dict(baseline, fomod=baseline["fomod"][1:]))["sections"]["fomod"]
        self.assertEqual((False, 1), (failed["ok"], len(failed["new_findings"])))
        self.setUp()
        self.ctx.rules = {"fomod_choices": {"1:10": ["Step / Group / Option A"]}}
        rows = [self.nexus("Pinned", 1, 10, plugins=["Pinned.esp"], archive="Pinned.zip"), self.nexus("Resolved", 2, 20, archive="Resolved.zip"), self.nexus("Provider", 3, 30, plugins=["Shared.esm"], archive="Provider.zip"), self.nexus("Flat", 5, 50, archive="Flat.zip")]
        self.catalog(rows)
        self.fomod_archive("Pinned.zip", choice="Option A", source="Payload/Pinned.esp", output="Pinned.esp", payload=tes4(["Skyrim.esm", "Shared.esm"]))
        self.fomod_archive("Resolved.zip")
        self.plain_archive("Provider.zip", {"Data/Shared.esm": tes4()})
        self.plain_archive("Flat.zip", {"Data/Flat.dll": b"MZ"})
        self.install("Pinned", self.receipt(rows[0], ["Group / Option A"]), {"Pinned.esp": tes4(["Skyrim.esm", "Shared.esm"])})
        self.install("Resolved", self.receipt(rows[1], ["Group / Default"]))
        self.install("Provider", self.receipt(rows[2]), {"Shared.esm": tes4()})
        self.install("Flat", self.receipt(rows[3]), {"Flat.dll": b"MZ"})
        before = self.snapshot()
        report = self.run_audit()
        self.assertEqual(before, self.snapshot())
        fomod = report["sections"]["fomod"]
        self.assertTrue(((2, 2, 100.0, 4, 2, [], {"pin": 1, "preference": 0, "resolver": 1}, {})) == ((fomod["fomod_archives"], fomod["covered"], fomod["coverage_percent"], fomod["archive_entries"], fomod["non_fomod_verified"], fomod["no_evidence"], fomod["by_rule"], fomod["unmatched_pins"])) and (all(x.get("replay_verified") for x in fomod["items"]) and all(x.get("archive_sha256_verified") for x in fomod["classifications"])) and (([], 2, True, True, "FAIL", "AUDITED", modops_size.VERIFIED_MAX + 500)) == ((report["sections"]["masters"]["unresolved"], report["sections"]["masters"]["masters_checked"], report["sections"]["slots"]["ok"], report["sections"]["masters"]["ok"], report["result"], report["size_label"], report["higher_tiers"][0]["size"])) and (all(t["label"] == "UNVERIFIED" for t in report["higher_tiers"])))
        self.setUp()
        self.ctx.rules = {"fomod_choices": {"9:99": ["Gone"]}}
        self.catalog([self.nexus("Stale", 3, 30), self.nexus("ArchiveOnly", 4, 40, file_name="ArchiveOnly.zip")])
        self.install("Stale", {"fomod": ["Group / X"], "install_rule_inputs": {"old": 1}})
        with zipfile.ZipFile(self.mo2 / "downloads" / "ArchiveOnly.zip", "w") as z:
            z.writestr("fomod/ModuleConfig.xml", "<config/>")
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual((["ArchiveOnly", "Stale"], ["Stale"], 1, 2, ["9:99"], 0.0), (f["uncovered"], f["no_evidence"], f["known_fomod_archives"], f["fomod_archives"], f["orphan_pins"], f["coverage_percent"]))
        self.ctx.rules = {"fomod_preferences": [{"mod_glob": "ArchiveOnly*", "option_substring": "Main"}]}
        self.assertEqual(["ArchiveOnly", "Stale"], self.run_audit()["sections"]["fomod"]["uncovered"])
        self.setUp()
        consumer, later = self.nexus("Consumer", 1, 11, plugins=["Consumer.esp"], archive="Consumer.zip"), self.nexus("Later", 2, 22, tier=2000, plugins=["Later.esm"], archive="Later.zip")
        self.catalog([consumer, later])
        self.plain_archive("Consumer.zip", {"Data/Consumer.esp": tes4(["Later.esm", "Missing.esm"])})
        self.plain_archive("Later.zip", {"Data/Later.esm": tes4()})
        self.install("Consumer", self.receipt(consumer), {"Consumer.esp": tes4(["Later.esm", "Missing.esm"])})
        self.install("Later", self.receipt(later), {"Later.esm": tes4()})
        self.assertEqual(["Later.esm", "Missing.esm"], [r["master"] for r in self.run_audit()["sections"]["masters"]["unresolved"]])
        self.ctx.size = 2000
        rep = self.run_audit()
        self.assertEqual((["Missing.esm"], "UNVERIFIED"), ([r["master"] for r in rep["sections"]["masters"]["unresolved"]], rep["size_label"]))
    def test_first_run_prompts_sizes_cli_and_fomod_rules(self):
        ngio, ied, asker = self.nexus("NGIO", 1, 11, archive="NGIO.zip"), self.nexus("IED", 2, 22, archive="IED.zip"), self.nexus("Asker", 3, 33, archive="Asker.zip")
        self.catalog([ngio, ied, asker])
        self.plain_archive("NGIO.zip", {"Data/SKSE/Plugins/NGIO-NG.dll": b"MZ", "Data/SKSE/Plugins/GrassControl.ini": b"[Debug]\nAsked-Enable-Raycast-Warning=true\n"})
        self.plain_archive("IED.zip", {"Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=false\n"})
        self.plain_archive("Asker.zip", {"Data/SKSE/Plugins/Asker.ini": b"[Main]\nbAskedOnce=false\n"})
        self.install("NGIO", self.receipt(ngio), {"SKSE/Plugins/NGIO-NG.dll": b"MZ"})
        self.install("IED", self.receipt(ied), {"SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("Asker", self.receipt(asker))
        rep = self.run_audit(presets={"__policy__": {"required": ["Needed"]}})
        p = {x["id"]: x for x in rep["sections"]["first_run"]["prompts"]}
        self.assertTrue((p["ngio-raycast-warning"]["applies"] and p["ngio-raycast-warning"]["handled"] and p["vanilla-survival-prompt"]["applies"]) and not (p["skse-plugin-message-box"]["handled"] or p["ied-intro-banner"]["handled"]) and ((["Needed"], False, ["Asker: asker.ini bAskedOnce"], "FAIL")) == ((p["mcm-first-run"]["providers_missing"], p["mcm-first-run"]["handled"], rep["sections"]["first_run"]["unregistered_keys"], rep["result"])) and ("Needed") in (p["mcm-first-run"]["reason"]))
        self.install("IED", files={"SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=true\n"})
        p2 = {x["id"]: x for x in self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertTrue(not p2["ied-intro-banner"]["handled"] and p2["mcm-first-run"]["handled"])
        self.setUp()
        for size, lbl in ((1000, "AUDITED"), (1500, "AUDITED"), (2000, "UNVERIFIED"), (modops_size.SMOKE, "AUDITED")):
            self.assertEqual(lbl, modops_size.size_label(size))
        val = {"entries": [self.entry("A"), self.entry("B", tier=2000)], "scale": {}}
        self.assertEqual([2000], modops_size.sizes_json(val)["unverified"])
        lines = []
        modops_size.tier_budget_table(val, reporter=lines.append)
        self.assertTrue("UNVERIFIED" not in lines[0] and lines[1].endswith(" UNVERIFIED"))
        self.catalog([self.entry("A")])
        out, settings = self.base / "report.json", self.base / "settings.json"
        settings.write_text(json.dumps({"mo2_root": str(self.mo2), "game_root": str(self.game)}), encoding="utf-8")
        before = self.snapshot()
        proc = subprocess.run([sys.executable, "-B", str(Path(modops.__file__)), "plan", "--static-audit", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue), "--output", str(out)], capture_output=True, text=True, timeout=60, env=dict(os.environ, MODOPS_LOCAL_SETTINGS=str(settings)))
        self.assertIn(f"[audit] tiers above {modops_size.VERIFIED_MAX}: UNVERIFIED", proc.stdout, proc.stderr)
        self.assertEqual((before, audit.SCHEMA), (self.snapshot(), modops.load_json(out)["schema"]))
        self.setUp()
        self.ctx.rules = {"fomod_choices": {"89496:807132": ["Step / Armor / Enabled"]}}
        self.catalog([self.nexus("Winged Hussar Armor and Weapons 1.3", 89496, 807132)])
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual((0, 1, 0.0, ["Winged Hussar Armor and Weapons 1.3"], "pin", "UNKNOWN", "FAIL"), (f["covered"], f["fomod_archives"], f["coverage_percent"], f["no_evidence"], f["unknown"][0]["rule"], f["classifications"][0]["classification"], self.run_audit()["result"]))
        rows = [self.nexus("Pinned", 1, 10), self.nexus("Preferred", 2, 20)]
        self.ctx.rules = {"fomod_choices": {"1:10": ["Step / Armors / Heavy"]}, "fomod_preferences": [{"mod_glob": "Preferred", "group": "Install", "option_substring": "English"}]}
        self.catalog(rows)
        self.install("Pinned", self.receipt(rows[0], ["Armors / Light"]))
        self.install("Preferred", self.receipt(rows[1], ["Install / French"]))
        f2 = self.run_audit()["sections"]["fomod"]
        self.assertTrue((f2["covered"] == 0 and "Pinned" in f2["unmatched_pins"] and "Preferred" in f2["unmatched_preferences"] and self.run_audit()["result"] == "FAIL") and (audit._pin_matches("Step / Armor / Heavy", ["Armor / Heavy"]) and not audit._pin_matches("Step / Armor / Heavy", ["Armor / Heavyweight"]) and not audit._pin_matches("Step / Armor / Heavy", ["Other / Heavy"])))
    def test_owner_local_unverified_fomod_ngio_and_ied(self):
        consumer = self.nexus("Consumer", 1, 11, archive="Consumer.zip", plugins=["Consumer.esp"])
        self.catalog([consumer, self.entry("Owner Local Master", plugins=["Shared.esm"])])
        self.plain_archive("Consumer.zip", {"Data/Consumer.esp": tes4(["Shared.esm"])})
        self.install("Consumer", self.receipt(consumer), {"Consumer.esp": tes4(["Shared.esm"])})
        self.install("Owner Local Master", files={"Shared.esm": tes4()})
        m = self.run_audit()["sections"]["masters"]
        miss = m["unresolved"][0]
        self.assertTrue(((1, "Consumer", "Consumer.esp", "Shared.esm", "Owner Local Master", False)) == ((len(m["unresolved"]), miss["mod"], miss["plugin"], miss["master"], miss["observed_nonfresh_providers"][0]["name"], m["ok"])) and ("owner-local") in (miss["reason"]))
        manifest = {x["name"]: x for x in m["fresh_manifest"]}
        self.assertEqual((False, "owner-local-absent"), (manifest["Owner Local Master"]["fresh_eligible"], manifest["Owner Local Master"]["fresh_source"]))
        c2, unp, nev = self.nexus("Consumer", 1, 10, plugins=["Consumer.esp"], archive="Consumer.zip"), self.nexus("Unproven", 2, 20, plugins=["Unproven.esm"], archive="Unproven.zip"), self.nexus("Never Deployed", 3, 30, plugins=["Missing.esp"], archive="Missing.zip")
        self.catalog([c2, unp, nev])
        self.plain_archive("Consumer.zip", {"Data/Consumer.esp": tes4(["Unproven.esm"])})
        self.plain_archive("Missing.zip")
        with zipfile.ZipFile(self.mo2 / "downloads" / "Unproven.zip", "w") as z:
            z.writestr("fomod/ModuleConfig.xml", "<config/>")
        self.install("Consumer", self.receipt(c2), {"Consumer.esp": tes4(["Unproven.esm"])})
        self.install("Unproven", files={"Unproven.esm": tes4()})
        m2 = self.run_audit()["sections"]["masters"]
        self.assertEqual(("Unproven.esm", "candidate provider not reproducible from verified fresh archives", ["Missing.esp", "Unproven.esm"], False), (m2["unresolved"][0]["master"], m2["unresolved"][0]["reason"], [x["plugin"] for x in m2["declared_not_deployed"]], m2["ok"]))
        self.setUp()
        ngio = self.nexus("NGIO", 1, 10, archive="NGIO.zip")
        self.catalog([ngio])
        ini = b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"
        self.plain_archive("NGIO.zip", {"Data/SKSE/Plugins/NGIO-NG.dll": b"MZ", "Data/SKSE/Plugins/GrassControl.ini": ini})
        self.install("NGIO", self.receipt(ngio), files={"SKSE/Plugins/NGIO-NG.dll": b"MZ", "SKSE/Plugins/GrassControl.ini": ini})
        (self.game / "Data" / "ccQDRSSE001-SurvivalMode.esl").write_bytes(b"fake")
        e = {r["id"]: r for r in self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertEqual(("false", False, False, "VERIFY-only QA marker", False, "detector-aborts-only"), (e["ngio-raycast-warning"]["effective_value"], e["ngio-raycast-warning"]["handled"], e["vanilla-survival-prompt"]["handled"], e["vanilla-survival-prompt"]["resolution"], e["skse-plugin-message-box"]["handled"], e["skse-plugin-message-box"]["resolution"]))
        ied = self.nexus("IED", 1, 10, archive="IED.zip")
        self.catalog([ied, self.entry("CHT Override", kind="translation", priority=10000)])
        self.plain_archive("IED.zip", {"Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("IED", self.receipt(ied), files={"SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("CHT Override", files={"SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=true\n"})
        p = {x["id"]: x for x in self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertEqual(("true", "false", False), (p["ied-intro-banner"]["value"], p["ied-intro-banner"]["fresh_value"], p["ied-intro-banner"]["handled"]))
    def test_fomod_uncovered_replay_rejections_and_variant_sha(self):
        row0 = self.nexus("NoArchive", 10, 100, archive="NoArchive.zip")
        self.catalog([row0])
        self.install("NoArchive", self.receipt(row0, ["Group / Actual"]))
        rep0 = self.run_audit()
        f0 = rep0["sections"]["fomod"]
        self.assertTrue(((0, 1, "FOMOD_UNCOVERED", "FAIL")) == ((f0["covered"], f0["fomod_archives"], f0["classifications"][0]["classification"], rep0["result"])) and ("archive missing") in (f0["items"][0]["reason"]))
        cases = [ ("sha", 101, {}, {"sha256": "0" * 64}, "SHA-256 mismatch"), ("name", 102, {}, {"archive": "another.zip"}, "filename differs"), ("missing_dep", 110, {"module_dependencies": '<moduleDependencies><fileDependency file="Missing.esp" state="Active"/></moduleDependencies>'}, {}, "moduleDependencies not met"), ("unmatched_opt", 111, {}, {"fomod": ["Group / Imaginary"]}, "replayed FOMOD options differ"), ("bad_step", 120, {"rules": {"fomod_choices": {"12:120": ["WrongStep / Group / Actual"]}}}, {}, "pin absent from exact ModuleConfig"), ("missing_payload", 120, {"payload": None}, {}, "missing"), ("unknown_state", 121, {"module_dependencies": '<moduleDependencies><fileDependency file="OtherMod.esp" state="Missing"/></moduleDependencies>'}, {}, "fileDependency state not proven"), ("unknown_tag", 130, {"module_dependencies": '<moduleDependencies><customDependency flag="X"/></moduleDependencies>'}, {}, "unhandled FOMOD dependency type"), ("absent_plugin", 131, {"plugins": ["NeverInstalled.esp"]}, {}, "declared output absent"), ("unsafe_zip", 150, {"extra_zip": ("../outside.txt", "attack")}, {}, "offline assembly failed"), ("dup_config", 150, {"extra_zip": ("Another/fomod/ModuleConfig.xml", "<config/>")}, {}, "exactly one FOMOD ModuleConfig"), ]
        for label, mid, fkw, rkw, expected in cases:
            with self.subTest(label=label):
                self.setUp()
                self.ctx.rules = fkw.pop("rules", {})
                row = self.nexus(f"Mod{mid}", 12 if mid == 120 else mid // 10, mid, archive=f"M{mid}.zip", plugins=fkw.pop("plugins", []))
                self.catalog([row])
                extra_zip = fkw.pop("extra_zip", None)
                self.fomod_archive(row["archive"], choice="Actual", **fkw)
                if extra_zip:
                    with zipfile.ZipFile(self.mo2 / "downloads" / row["archive"], "a") as z:
                        z.writestr(*extra_zip)
                rec = self.receipt(row, rkw.get("fomod", ["Group / Actual"]))
                rec.update({k: v for k, v in rkw.items() if k != "fomod"})
                self.install(row["name"], rec)
                f = self.run_audit()["sections"]["fomod"]
                self.assertTrue((0) == (f["covered"]) and (expected) in (f["items"][0]["reason"].lower() if expected == "missing" else f["items"][0]["reason"]))
                if label == "missing_dep":
                    self.assertEqual("FOMOD_UNCOVERED", f["classifications"][0]["classification"])
        self.setUp()
        row = self.nexus("Variant", 14, 140, archive="Variant.zip")
        self.ctx.rules = {"variant_subdir": {"14:140": "MAIN"}}
        self.catalog([row])
        self.plain_archive(row["archive"], {"MAIN/actual.txt": "good", "EXTRAS/ignore.txt": "other"})
        self.install(row["name"], self.receipt(row))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(("NON_FOMOD_VERIFIED", True), (f["classifications"][0]["classification"], f["classifications"][0]["replay_verified"]))
        self.ctx.rules["variant_subdir"]["14:140"] = "MISSING"
        self.install(row["name"], self.receipt(row))
        f = self.run_audit()["sections"]["fomod"]
        self.assertTrue(f["non_fomod_verified"] == 0 and f["classifications"][0]["classification"] == "UNKNOWN" and "variant_subdir" in f["unknown"][0]["reason"])
        nf = self.nexus("NonFomod", 14, 141, archive="NonFomod.zip")
        self.catalog([nf])
        self.plain_archive(nf["archive"])
        u1 = self.run_audit()["sections"]["fomod"]
        self.assertTrue(u1["classifications"][0]["classification"] == "UNKNOWN" and "no current receipt" in u1["unknown"][0]["reason"])
        bad_rec = self.receipt(nf)
        bad_rec["sha256"] = "f" * 64
        self.install(nf["name"], bad_rec)
        u2 = self.run_audit()["sections"]["fomod"]
        self.assertTrue(u2["classifications"][0]["classification"] == "UNKNOWN" and "SHA-256 mismatch" in u2["unknown"][0]["reason"])
        self.install(nf["name"], self.receipt(nf))
        self.assertEqual("NON_FOMOD_VERIFIED", self.run_audit()["sections"]["fomod"]["classifications"][0]["classification"])
        base_dep = self.nexus("BaseDependency", 16, 160, archive="BaseDependency.zip")
        self.catalog([base_dep])
        self.fomod_archive(base_dep["archive"], choice="Actual", module_dependencies='<moduleDependencies><fileDependency file="Skyrim.esm" state="Active"/></moduleDependencies>')
        self.install(base_dep["name"], self.receipt(base_dep, ["Group / Actual"]))
        fg = self.run_audit()["sections"]["fomod"]
        self.assertTrue(fg["covered"] == 1 and fg["items"][0]["replay"]["output_files"] >= 1)
    def test_replay_masters_skse_ied_closure_and_duplicates(self):
        c, p = self.nexus("Consumer", 71, 710, archive="Consumer.zip", plugins=["Consumer.esp"]), self.nexus("Provider", 72, 720, archive="Provider.zip")
        self.catalog([c, p])
        self.plain_archive("Consumer.zip", {"Data/Consumer.esp": tes4(["Ghost.esm"])})
        self.plain_archive("Provider.zip", {"Data/README.txt": b"not a master"})
        self.install("Consumer", self.receipt(c), {"Consumer.esp": tes4(["Ghost.esm"])})
        self.install("Provider", self.receipt(p), {"Ghost.esm": tes4()})
        rep = self.run_audit()
        self.assertTrue((rep["sections"]["fomod"]["ok"] and not rep["sections"]["masters"]["ok"] and rep["result"] == "FAIL") and (["Ghost.esm"]) == ([x["master"] for x in rep["sections"]["masters"]["unresolved"]]) and ("Ghost.esm") not in (rep["sections"]["fomod"]["classifications"][1]["replay"]["output_plugins"]))
        uc = self.nexus("UnobservedConsumer", 73, 730, archive="UnobservedConsumer.zip")
        self.catalog([uc])
        self.plain_archive(uc["archive"], {"Data/Consumer.esp": tes4(["Missing.esm"])})
        self.install("UnobservedConsumer", self.receipt(uc))
        rep2 = self.run_audit()
        self.assertTrue((rep2["sections"]["fomod"]["ok"] and rep2["result"] == "FAIL") and ((1, ["Missing.esm"])) == ((rep2["sections"]["masters"]["masters_checked"], [x["master"] for x in rep2["sections"]["masters"]["unresolved"]])))
        sk = self.nexus("NewSKSE", 80, 800, archive="NewSKSE.zip")
        self.catalog([sk])
        self.plain_archive(sk["archive"], {"Data/SKSE/Plugins/FirstRunModal.dll": b"MZ"})
        self.install(sk["name"], self.receipt(sk))
        rep3 = self.run_audit()
        p3 = {x["id"]: x for x in rep3["sections"]["first_run"]["prompts"]}
        self.assertTrue((rep3["sections"]["fomod"]["ok"] and p3["skse-plugin-message-box"]["applies"] and not p3["skse-plugin-message-box"]["handled"] and rep3["result"] == "FAIL") and ("firstrunmodal.dll") in (str(p3["skse-plugin-message-box"]["dll_evidence"])))
        ied = self.nexus("IED", 81, 810, archive="IED.zip")
        self.catalog([ied])
        self.plain_archive(ied["archive"], {"Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("IED", self.receipt(ied), files={"SKSE/Plugins/ImmersiveEquipmentDisplays.ini": b"[GUI]\nDisableIntroBanner=true\n"})
        rep4 = self.run_audit()
        p4 = {x["id"]: x for x in rep4["sections"]["first_run"]["prompts"]}
        self.assertTrue(rep4["sections"]["fomod"]["ok"] and rep4["result"] == "FAIL" and (p4["ied-intro-banner"]["value"], p4["ied-intro-banner"]["fresh_value"], p4["ied-intro-banner"]["handled"]) == ("true", "false", False))
        self.setUp()
        target, patch = self.entry("Old Runtime Target", supported_runtimes=["1.5.97"]), self.entry("Target Patch", tier=1500, patch_for=["Old Runtime Target"])
        keeper, base = self.entry("Keeper", requires=["Base"]), self.entry("Base")
        self.catalog([target, patch, keeper, base])
        self.ctx.size, calls = 1500, []
        def nexus(_ctx, **kw):
            calls.append(kw)
            return [], {"parents": [ {"name": "Keeper", "state": "SATISFIED", "requirements": []}, {"name": "Held", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN", "requirements": []}, {"name": "Warned", "state": "REVIEW", "requirements": [{"state": "REVIEW", "reason": "suggested X"}]}, {"name": "Kept", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD", "requirements": []}], "auto_added": [], "summary": {}}
        sec = audit.requirement_audit(self.ctx, modops.load_json(self.ctx.catalogue), modops.read_catalogue(self.ctx), 1500, nexus_audit=nexus)
        self.assertEqual(([{"offline": True, "persist": False}], [{"mod": "Target Patch", "field": "patch_for", "target": "Old Runtime Target"}], ["Old Runtime Target"], ["Held"], ["Kept"], [{"mod": "Warned", "reasons": ["suggested X"]}], False), (calls, sec["catalogue_missing"], [x["mod"] for x in sec["filtered"]], sec["nexus"]["unverified"], sec["nexus"]["keep_last_good"], sec["nexus"]["review"], sec["ok"]))
        self.catalog([keeper, base])
        cat = modops.load_json(self.ctx.catalogue)
        self.assertTrue((audit.requirement_audit(self.ctx, cat, modops.read_catalogue(self.ctx), 1500, nexus_audit=lambda *a, **k: ([], {"parents": [], "auto_added": []}))["ok"]) and not (audit.requirement_audit(self.ctx, cat, modops.read_catalogue(self.ctx), 1500, nexus_audit=lambda *a, **k: ([], {"parents": [{"name": "Kept", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD"}], "auto_added": []}))["ok"]))
        rules = {"exclusive_groups": [{"group": "weather", "mod_names": ["Base Weathers"], "match_words": r"\bweathers?\b"}, {"group": "body", "modids": [11, 12], "hard": True, "hard_sides": [[11], [12]], "reason": "two body replacers"}]}
        rows = [self.nexus("Base Weathers", 1, 1), self.nexus("Old Weather Tweak", 2, 2), self.nexus("New Weathers", 3, 3, tier=2000), self.nexus("Weather Patch", 4, 4, tier=2000)]
        cat = {"entries": rows}
        at1500 = audit.duplicate_audit(rules, cat, rows, 1500)
        self.assertTrue((([("New Weathers", "weather", ["Base Weathers"])], ["Old Weather Tweak"], False)) == (([(x["mod"], x["group"], x["with"]) for x in at1500["overlaps_above_verified"]], [x["mod"] for x in at1500["baseline_overlaps"]], at1500["ok"])) and (audit.duplicate_audit(rules, cat, rows[:2], 1000)["ok"]))
        bodies = [self.nexus("Body A", 11, 1), self.nexus("Body B", 12, 2)]
        cat["entries"] += bodies
        hard = audit.duplicate_audit(rules, cat, rows[:2] + bodies, 1000)
        self.assertTrue((([["Body A", "Body B"]], False)) == (([x["mods"] for x in hard["hard_conflicts"]], hard["ok"])) and (audit.duplicate_audit(rules, cat, rows[:2] + bodies[:1], 1000)["ok"]))
        rules2 = {"exclusive_groups": [rules["exclusive_groups"][0]], "exclusive_reviewed": [ {"name": "new weathers", "group": "weather", "reason": "sky meshes only; Base Weathers keeps the weather records"}, {"name": "Other Weathers", "group": "weather", "reason": " "}, {"name": "Third Weathers", "group": "lighting", "reason": "wrong group"}]}
        r2 = [self.nexus("Base Weathers", 1, 1), self.nexus("New Weathers", 3, 3, tier=2000), self.nexus("Other Weathers", 5, 5, tier=2000), self.nexus("Third Weathers", 6, 6, tier=2000)]
        sec = audit.duplicate_audit(rules2, {"entries": r2}, r2, 1500)
        self.assertEqual(([("New Weathers", "weather", ["Base Weathers"], "sky meshes only; Base Weathers keeps the weather records")], ["Other Weathers", "Third Weathers"], False), ([(x["mod"], x["group"], x["with"], x["reviewed"]) for x in sec["overlaps_reviewed"]], [x["mod"] for x in sec["overlaps_above_verified"]], sec["ok"]))
        rev = audit.duplicate_audit(rules2, {"entries": r2[:2]}, r2[:2], 1500)
        self.assertEqual((True, ["New Weathers"]), (rev["ok"], [x["mod"] for x in rev["overlaps_reviewed"]]))
    def test_dll_audit_checks_go_order_archives_winners_and_variants(self):
        old, new = self.nexus("Old DLL", 1, 10, archive="Old.zip", priority=2), self.nexus("New DLL", 2, 20, archive="New.zip", priority=1, dependencies=["Old DLL"])
        helper = self.nexus("Helper", 3, 30, archive="Helper.zip", priority=3)
        rows = [old, new, helper]
        self.catalog(rows)
        for row, files in ((old, {"SKSE/Plugins/Shared.dll": b"MZ old"}), (new, {"SKSE/Plugins/Shared.dll": b"MZ new"}), (helper, {"SKSE/Plugins/Lib.dll": b"MZ helper", "Tools/Other.dll": b"MZ other"})):
            self.plain_archive(row["archive"], {"Data/" + k: v for k, v in files.items()})
            self.install(row["name"], self.receipt(row), files)
        verdict = {"Old DLL": {"status": "HEADER_BAD", "reason": "1.6.640 only"}, "New DLL": {"status": "HEADER_OK"}, "Helper": {"status": "UNKNOWN", "skse_exports_absent": True}}
        owner = {b"MZ old": "Old DLL", b"MZ new": "New DLL", b"MZ helper": "Helper"}
        parser = lambda path: verdict[owner[path.read_bytes()]]
        cat = modops.load_json(self.ctx.catalogue)
        sec = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual(([], [{"dll": "Shared.dll", "mod": "Old DLL"}], {"HEADER_OK": 1, "NON_PLUGIN": 1}, 1, True), (sec["failures"], sec["shadowed"], sec["status_counts"], sec["other_dlls"], sec["ok"]))
        verdict["New DLL"] = {"status": "HEADER_BAD", "reason": "excludes 1.7.104"}
        failed = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual(([("New DLL", "Shared.dll", "HEADER_BAD")], False), ([(x["mod"], x["dll"], x["status"]) for x in failed["failures"]], failed["ok"]))
        verdict["New DLL"] = {"status": "HEADER_OK"}
        cat["runtime_unsupported"] = [{"modid": 3, "name": "Helper lib", "reason": "SE only"}]
        unsup = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual((["Helper lib"], False), ([x["name"] for x in unsup["runtime_unsupported_selected"]], unsup["ok"]))
        (self.mo2 / "mods" / "Helper" / ".modops-install.json").unlink()
        cat.pop("runtime_unsupported")
        leg = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual((["Helper"], True), (leg["inspected_without_receipt"], leg["ok"]))
        new["required_files"] = ["SKSE/Plugins/Gone.dll"]
        stale = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual(([], [{"mod": "New DLL", "reason": "go would reinstall this row", "skse_dlls": 1}], [], [{"dll": "Shared.dll", "mod": "Old DLL"}], True), (stale["uninspected"], stale["inspected_from_archive"], stale["failures"], stale["shadowed"], stale["ok"]))
        verdict["New DLL"] = {"status": "HEADER_BAD", "reason": "excludes 1.7.104"}
        self.assertEqual(["New DLL"], [x["mod"] for x in audit.dll_audit(self.ctx, cat, rows, parser=parser)["failures"]])
        verdict["New DLL"] = {"status": "HEADER_OK"}
        (self.mo2 / "downloads" / "New.zip").unlink()
        gone = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual(([("New DLL", "go would reinstall this row; no local archive")], False), ([(x["mod"], x["reason"]) for x in gone["uninspected"]], gone["ok"]))
        self.setUp()
        tex, plg, var, mis = self.nexus("Texture 2K", 1, 10, archive="Texture.zip", reinstall="2026-11-25-4k-unpin"), self.nexus("New Plugin", 2, 20, archive="Plugin.zip"), self.nexus("Variants", 3, 30, archive="Variants.zip"), self.nexus("No Archive", 4, 40, archive="Absent.zip")
        rows = [tex, plg, var, mis]
        self.catalog(rows)
        self.plain_archive("Texture.zip", {"textures/a.dds": b"dds"})
        self.install("Texture 2K", self.receipt(tex), {"textures/a.dds": b"dds"})
        self.plain_archive("Plugin.zip", {"Plugin/SKSE/Plugins/New.dll": b"MZ plugin", "Plugin/Tools/Helper.dll": b"MZ tool"})
        self.plain_archive("Variants.zip", {"SE/SKSE/Plugins/V.dll": b"MZ se", "AE/SKSE/Plugins/V.dll": b"MZ ae"})
        seen, status = [], {b"MZ plugin": "HEADER_OK", b"MZ se": "HEADER_BAD", b"MZ ae": "HEADER_OK"}
        parser = lambda path: (seen.append(path.read_bytes()), {"status": status[path.read_bytes()], "reason": "fixture"})[1]
        cat = modops.load_json(self.ctx.catalogue)
        self.assertTrue(modops.requires_install(self.ctx, tex))
        sec = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        arch = {x["mod"]: x for x in sec["inspected_from_archive"]}
        self.assertTrue(((0, "go would reinstall this row", 1, {"HEADER_OK": 1}, 1, False)) == ((arch["Texture 2K"]["skse_dlls"], arch["Texture 2K"]["reason"], arch["New Plugin"]["skse_dlls"], sec["status_counts"], sec["other_dlls"], sec["ok"])) and (b"MZ plugin" in seen and b"MZ tool" not in seen) and ({"Variants": "not installed; V.dll: 2 variants disagree; the installer choice decides", "No Archive": "not installed; no local archive"}) == ({x["mod"]: x["reason"] for x in sec["uninspected"]}))
        status[b"MZ se"] = "HEADER_OK"
        clean = audit.dll_audit(self.ctx, cat, [tex, plg, var], parser=parser)
        self.assertEqual(([], 2, True), (clean["uninspected"], clean["winners_checked"], clean["ok"]))
        status[b"MZ plugin"] = "HEADER_BAD"
        bad = audit.dll_audit(self.ctx, cat, [tex, plg, var], parser=parser)
        self.assertEqual(([("New Plugin", "New.dll")], False), ([(x["mod"], x["dll"]) for x in bad["failures"]], bad["ok"]))
        self.setUp()
        import modops_first_run, modops_stability
        low, high = self.nexus("Low", 1, 10, archive="Low.zip", after=["High"]), self.nexus("High", 2, 20, archive="High.zip")
        rows = [low, high]
        self.catalog(rows)
        for row, data in ((low, b"MZ low"), (high, b"MZ high")):
            self.plain_archive(row["archive"], {"SKSE/Plugins/Same.dll": data})
            self.install(row["name"], self.receipt(row), {"SKSE/Plugins/Same.dll": data})
        status = {b"MZ low": "HEADER_OK", b"MZ high": "HEADER_BAD", b"MZ first": "HEADER_OK", b"MZ over": "HEADER_OK"}
        parser = lambda path: {"status": status[path.read_bytes()]}
        cat = modops.load_json(self.ctx.catalogue)
        shadowed = lambda s: sorted(x["mod"] for x in s["shadowed"])
        self.assertEqual((["High"], True), (shadowed(audit.dll_audit(self.ctx, cat, rows, parser=parser)), True))
        status[b"MZ low"] = "HEADER_BAD"
        self.install(modops_first_run.MOD_NAME, None, {"SKSE/Plugins/Same.dll": b"MZ first"})
        self.assertEqual((["High", "Low"], True), (shadowed(audit.dll_audit(self.ctx, cat, rows, parser=parser)), True))
        status[b"MZ first"] = "HEADER_BAD"
        ow = self.mo2 / "overwrite" / "SKSE" / "Plugins"
        ow.mkdir(parents=True)
        (ow / "Same.dll").write_bytes(b"MZ over")
        sec3 = audit.dll_audit(self.ctx, cat, rows, parser=parser)
        self.assertEqual((sorted(["High", "Low", modops_first_run.MOD_NAME]), True, 1), (shadowed(sec3), sec3["ok"], sec3["winners_checked"]))
        self.setUp()
        row = self.nexus("Tex DLL", 7, 300, archive="four.zip", reinstall="2026-11-25-4k-unpin", variants={"2K": {"fileid": 200, "archive": "two.7z"}, "4K": {"fileid": 300, "archive": "four.zip"}})
        self.catalog([row])
        folder = self.install("Tex DLL", None, {"SKSE/Plugins/Tex.dll": b"MZ installed", "textures/a.dds": b"dds"})
        (folder / "meta.ini").write_text("[General]\nmodid=7\nfileid=200\n", encoding="utf-8")
        seen, hw, cat, before = [], {"vram_bytes": 32 * 2**30, "display_height": 2160}, modops.load_json(self.ctx.catalogue), self.snapshot()
        def judged():
            with mock.patch.object(modops_stability, "planning_hardware", return_value=hw):
                rows = audit.go_selected_rows(self.ctx)
            return rows, audit.dll_audit(self.ctx, cat, rows, parser=lambda p: (seen.append(p.read_bytes()), {"status": "HEADER_OK", "reason": "fixture"})[1])
        self.assertEqual(["Tex DLL"], [x["mod"] for x in audit.dll_audit(self.ctx, cat, modops.read_catalogue(self.ctx), parser=lambda p: {"status": "HEADER_OK"})["uninspected"]])
        rows, sec = judged()
        self.assertTrue("reinstall" not in rows[0] and (rows[0]["fileid"], sec["uninspected"], sec["inspected_without_receipt"], seen, sec["winners_checked"], sec["ok"]) == (200, [], ["Tex DLL"], [b"MZ installed"], 1, True))
        self.plain_archive("four.zip", {"SKSE/Plugins/Tex.dll": b"MZ archive"})
        self.ctx._texture_decided = {}
        rows, sec = judged()
        self.assertEqual(("2026-11-25-4k-unpin", [{"mod": "Tex DLL", "reason": "go would reinstall this row", "skse_dlls": 1}], 1), (rows[0]["reinstall"], sec["inspected_from_archive"], sec["winners_checked"]))
        after = self.snapshot()
        after.pop(str(self.mo2 / "downloads" / "four.zip"))
        self.assertEqual(before, after)
PROMPTS = [ {"id": "mcm-first-run", "handled": False, "providers_missing": ["Precision"], "generator_selected": True}, {"id": "oar-welcome-banner", "handled": False, "reason": "no verified safe value in fresh downloadable INI", "fresh_winner": "OpenAnimationReplacer", "fresh_value": "true"}, {"id": "skse-plugin-message-box", "handled": False, "dll_evidence": ["Mod: Plugin.dll"]}, ]
class StaticAuditBaselineTests(unittest.TestCase):
    def sections(self, uncovered=(), unresolved=(), prompts=(), reason="absent"):
        return { "fomod": {"ok": not uncovered, "uncovered": list(uncovered), "unmatched_pins": {}, "unmatched_preferences": {}, "orphan_pins": [], "orphan_preferences": [], "classifications": [{"name": n, "classification": "FOMOD_UNCOVERED", "reason": "pinned archive has no readable FOMOD ModuleConfig"} for n in uncovered]}, "masters": {"ok": not unresolved, "declared_not_deployed": [], "unverified_consumers": [], "generated_unverified": [], "loose_game_data_masters": [], "unresolved": [{"mod": m, "plugin": "a.esp", "master": "b.esp", "reason": reason} for m in unresolved]}, "first_run": {"ok": not prompts, "unverified_sources": [], "prompts": list(prompts), "unregistered_keys": []}}
    def test_baseline_passes_known_fails_new_and_missing(self):
        known = self.sections(uncovered=["Old Mod"], unresolved=["Old Master"], prompts=PROMPTS)
        baseline = {n: sorted(audit.finding_keys(n, known[n])) for n in audit.BASELINED}
        audit.apply_baseline(known, baseline)
        self.assertTrue(all(known[n]["ok"] and known[n]["new_findings"] == [] for n in audit.BASELINED))
        base = dict(uncovered=["Old Mod"], unresolved=["Old Master"], prompts=PROMPTS)
        gp = [dict(PROMPTS[0], providers_missing=["Precision", "FEC"]), dict(PROMPTS[1], fresh_value="false"), dict(PROMPTS[2], dll_evidence=["Mod: Plugin.dll", "New: New.dll"])]
        for label, grown in { "fomod": self.sections(**dict(base, uncovered=["Old Mod", "New Mod"])), "masters": self.sections(**dict(base, unresolved=["Old Master", "New Master"])), "masters reason": self.sections(**dict(base, reason="owner-local only")), "first_run mcm": self.sections(**dict(base, prompts=[gp[0]] + PROMPTS[1:])), "first_run ini": self.sections(**dict(base, prompts=[PROMPTS[0], gp[1], PROMPTS[2]])), "first_run skse": self.sections(**dict(base, prompts=PROMPTS[:2] + [gp[2]])), }.items():
            audit.apply_baseline(grown, baseline)
            sec = grown[label.split()[0]]
            self.assertTrue(not sec["ok"] and len(sec["new_findings"]) == 1, label)
        failing = self.sections(uncovered=["Old Mod"], prompts=PROMPTS)
        audit.apply_baseline(failing, {})
        self.assertFalse(failing["fomod"]["ok"] or failing["first_run"]["ok"])
class SmootherSkiesTierTests(FakeMO2, unittest.TestCase):
    def test_smoother_skies_is_dropped_at_1500_and_kept_installed_at_1000(self):
        self.ctx.catalogue, self.ctx.size = modops.ROOT / "config" / "modlist-catalog.json", 1500
        self.assertNotIn("Smoother Skies 1.0", [e["name"] for e in modops.read_catalogue(self.ctx)])
        entry = next(e for e in modops.load_json(self.ctx.catalogue)["entries"] if e["name"] == "Smoother Skies 1.0")
        self.assertTrue(entry.get("keep_installed") is True and entry.get("disabled_reason"))
        self.ctx.size = 1000
        self.assertIn("Smoother Skies 1.0", [e["name"] for e in modops._kept_disabled_entries(self.ctx)])
if __name__ == "__main__":
    unittest.main()
