"""Read-only static install audit (plan --static-audit). Temp fixtures only."""
import json
import os
import struct
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

from fixture import FakeMO2, modops
import modops_audit as audit
import modops_size


def tes4(masters=()):
    payload = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode() + b"\x00"
                       for m in masters)
    return b"TES4" + struct.pack("<I", len(payload)) + bytes(16) + payload


class StaticAuditSmoke(FakeMO2, unittest.TestCase):
    def nexus(self, name, modid, fileid, **kw):
        return self.entry(name, kind="nexus", modid=modid, fileid=fileid, **kw)

    def receipt(self, row, fomod=(), inputs=None):
        # A current receipt must identify the exact archive bytes, not merely
        # contain an arbitrary 64-character SHA-looking placeholder.
        filename = row.get("archive") or row.get("file_name")
        source = self.mo2 / "downloads" / filename if filename else None
        return {"name": row["name"], "kind": row["kind"],
                "modid": row["modid"], "fileid": row["fileid"],
                "version": row["version"],
                "archive": filename,
                "sha256": modops.sha256(source) if source and source.is_file()
                          else "a" * 64,
                "fomod": list(fomod),
                "install_rule_inputs": inputs if inputs is not None else
                                       modops.install_rule_inputs(self.ctx.rules, row)}

    def plain_archive(self, filename, files=None):
        with zipfile.ZipFile(self.mo2 / "downloads" / filename, "w") as z:
            for name, payload in (files or {"Data/README.txt": b"fixture"}).items():
                z.writestr(name, payload)

    def fomod_archive(self, filename, *, group="Group", choice="Default",
                      source="Payload/asset.txt", output="asset.txt",
                      payload=b"fixture", module_dependencies="", extra=""):
        xml = (f'<config>{module_dependencies}<installSteps>'
               f'<installStep name="Step"><optionalFileGroups>'
               f'<group name="{group}" type="SelectExactlyOne"><plugins>'
               f'<plugin name="{choice}"><files><file source="{source}" '
               f'destination="{output}"/></files></plugin>'
               f'</plugins></group></optionalFileGroups></installStep>'
               f'</installSteps>{extra}</config>')
        with zipfile.ZipFile(self.mo2 / "downloads" / filename, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", xml)
            if payload is not None:
                z.writestr(source, payload)

    def install(self, name, receipt=None, files=None):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if receipt is not None:
            modops.write_json(folder / ".modops-install.json", receipt)
        for relative, data in (files or {}).items():
            path = folder / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    def snapshot(self):
        return {str(p): p.read_bytes() for p in self.mo2.rglob("*") if p.is_file()}

    def run_audit(self, **kw):
        kw.setdefault("presets", {})
        return audit.static_audit(self.ctx, **kw)


    def test_static_audit_baseline_is_explicit_for_temp_catalogue(self):
        self.ctx.rules = {"fomod_choices": {"89496:807132": ["Step / Armor / Enabled"]}}
        self.catalog([self.nexus("Winged Hussar Armor and Weapons 1.3", 89496, 807132)])
        # The repo baseline must not leak into a temp catalogue.
        self.assertFalse(self.run_audit()["sections"]["fomod"]["ok"])
        sections = self.run_audit(baseline={})["sections"]
        baseline = {name: sorted(audit.finding_keys(name, sections[name])) for name in audit.BASELINED}
        passed = self.run_audit(baseline=baseline)["sections"]["fomod"]
        self.assertTrue(passed["ok"])
        self.assertEqual([], passed["new_findings"])
        failed = self.run_audit(baseline=dict(baseline, fomod=baseline["fomod"][1:]))["sections"]["fomod"]
        self.assertFalse(failed["ok"])
        self.assertEqual(1, len(failed["new_findings"]))

    def test_pass_is_read_only_and_counts_rules(self):
        self.ctx.rules = {"fomod_choices": {"1:10": ["Step / Group / Option A"]}}
        rows = [self.nexus("Pinned", 1, 10, plugins=["Pinned.esp"],
                           archive="Pinned.zip"),
                self.nexus("Resolved", 2, 20, archive="Resolved.zip"),
                self.nexus("Provider", 3, 30, plugins=["Shared.esm"],
                           archive="Provider.zip"),
                self.nexus("Flat", 5, 50, archive="Flat.zip")]
        self.catalog(rows)
        self.fomod_archive("Pinned.zip", choice="Option A",
                           source="Payload/Pinned.esp", output="Pinned.esp",
                           payload=tes4(["Skyrim.esm", "Shared.esm"]))
        self.fomod_archive("Resolved.zip")
        self.plain_archive("Provider.zip", {"Data/Shared.esm": tes4()})
        self.plain_archive("Flat.zip", {"Data/Flat.dll": b"MZ"})
        self.install("Pinned", self.receipt(rows[0], ["Group / Option A"]),
                     {"Pinned.esp": tes4(["Skyrim.esm", "Shared.esm"])})
        self.install("Resolved", self.receipt(rows[1], ["Group / Default"]))
        self.install("Provider", self.receipt(rows[2]),
                     {"Shared.esm": tes4()})
        self.install("Flat", self.receipt(rows[3]), {"Flat.dll": b"MZ"})
        before = self.snapshot()
        report = self.run_audit()
        self.assertEqual(before, self.snapshot())
        fomod = report["sections"]["fomod"]
        self.assertEqual((2, 2, 100.0),
                         (fomod["fomod_archives"], fomod["covered"],
                          fomod["coverage_percent"]))
        self.assertEqual(4, fomod["archive_entries"])
        self.assertEqual(2, fomod["non_fomod_verified"])
        self.assertEqual([], fomod["no_evidence"])
        self.assertEqual({"pin": 1, "preference": 0, "resolver": 1},
                         fomod["by_rule"])
        self.assertTrue(all(x.get("replay_verified") for x in fomod["items"]))
        self.assertTrue(all(x.get("archive_sha256_verified")
                            for x in fomod["classifications"]))
        self.assertEqual({}, fomod["unmatched_pins"])
        self.assertEqual([], report["sections"]["masters"]["unresolved"])
        self.assertEqual(2, report["sections"]["masters"]["masters_checked"])
        self.assertTrue(report["sections"]["slots"]["ok"])
        # Base-game Survival mode is not certified by a mod archive replay;
        # a green FOMOD/master report alone is not unattended readiness.
        self.assertTrue(report["sections"]["masters"]["ok"])
        self.assertEqual(("FAIL", "AUDITED"), (report["result"], report["size_label"]))
        self.assertEqual(modops_size.VERIFIED_MAX + 500, report["higher_tiers"][0]["size"])
        self.assertTrue(all(t["label"] == "UNVERIFIED" for t in report["higher_tiers"]))

    def test_stale_receipt_archive_only_fomod_and_orphan_pin_fail(self):
        self.ctx.rules = {"fomod_choices": {"9:99": ["Gone"]}}
        self.catalog([self.nexus("Stale", 3, 30),
                      self.nexus("ArchiveOnly", 4, 40, file_name="ArchiveOnly.zip")])
        self.install("Stale", {"fomod": ["Group / X"],
                               "install_rule_inputs": {"old": 1}})
        with zipfile.ZipFile(self.mo2 / "downloads" / "ArchiveOnly.zip", "w") as z:
            z.writestr("fomod/ModuleConfig.xml", "<config/>")
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(["ArchiveOnly", "Stale"], f["uncovered"])
        self.assertEqual(["Stale"], f["no_evidence"])
        self.assertEqual(1, f["known_fomod_archives"])
        self.assertEqual(2, f["fomod_archives"])
        self.assertEqual(["9:99"], f["orphan_pins"])
        self.assertEqual(0.0, f["coverage_percent"])
        self.ctx.rules = {"fomod_preferences":
                          [{"mod_glob": "ArchiveOnly*", "option_substring": "Main"}]}
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(["ArchiveOnly", "Stale"], f["uncovered"])

    def test_unresolved_and_higher_tier_masters(self):
        consumer = self.nexus("Consumer", 1, 11, plugins=["Consumer.esp"],
                              archive="Consumer.zip")
        later = self.nexus("Later", 2, 22, tier=2000,
                           plugins=["Later.esm"], archive="Later.zip")
        self.catalog([consumer, later])
        self.plain_archive("Consumer.zip", {
            "Data/Consumer.esp": tes4(["Later.esm", "Missing.esm"])})
        self.plain_archive("Later.zip", {"Data/Later.esm": tes4()})
        self.install("Consumer", self.receipt(consumer),
                     {"Consumer.esp": tes4(["Later.esm", "Missing.esm"])})
        self.install("Later", self.receipt(later), {"Later.esm": tes4()})
        masters = self.run_audit()["sections"]["masters"]
        self.assertEqual(["Later.esm", "Missing.esm"],
                         [row["master"] for row in masters["unresolved"]])
        self.ctx.size = 2000
        report = self.run_audit()
        self.assertEqual(["Missing.esm"],
                         [row["master"] for row in
                          report["sections"]["masters"]["unresolved"]])
        self.assertEqual("UNVERIFIED", report["size_label"])

    def test_first_run_prompts(self):
        ngio = self.nexus("NGIO", 1, 11, archive="NGIO.zip")
        ied = self.nexus("IED", 2, 22, archive="IED.zip")
        asker = self.nexus("Asker", 3, 33, archive="Asker.zip")
        self.catalog([ngio, ied, asker])
        self.plain_archive("NGIO.zip", {
            "Data/SKSE/Plugins/NGIO-NG.dll": b"MZ",
            "Data/SKSE/Plugins/GrassControl.ini":
                b"[Debug]\nAsked-Enable-Raycast-Warning=true\n"})
        self.plain_archive("IED.zip", {
            "Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=false\n"})
        self.plain_archive("Asker.zip", {
            "Data/SKSE/Plugins/Asker.ini": b"[Main]\nbAskedOnce=false\n"})
        self.install("NGIO", self.receipt(ngio),
                     {"SKSE/Plugins/NGIO-NG.dll": b"MZ"})
        self.install("IED", self.receipt(ied), {
            "SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("Asker", self.receipt(asker))
        report = self.run_audit(presets={"__policy__": {"required": ["Needed"]}})
        prompts = {p["id"]: p for p in report["sections"]["first_run"]["prompts"]}
        self.assertTrue(prompts["ngio-raycast-warning"]["applies"])
        self.assertTrue(prompts["ngio-raycast-warning"]["handled"])
        self.assertFalse(prompts["skse-plugin-message-box"]["handled"])
        self.assertFalse(prompts["ied-intro-banner"]["handled"])
        self.assertTrue(prompts["vanilla-survival-prompt"]["applies"])
        self.assertEqual(["Needed"], prompts["mcm-first-run"]["providers_missing"])
        self.assertFalse(prompts["mcm-first-run"]["handled"])
        self.assertIn("Needed", prompts["mcm-first-run"]["reason"])
        self.assertEqual(["Asker: asker.ini bAskedOnce"],
                         report["sections"]["first_run"]["unregistered_keys"])
        self.assertEqual("FAIL", report["result"])
        # A changed live INI cannot change the attested fresh verdict.
        self.install("IED", files={
            "SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=true\n"})
        prompts = {p["id"]: p for p in self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertFalse(prompts["ied-intro-banner"]["handled"])
        self.assertTrue(prompts["mcm-first-run"]["handled"])

    def test_size_labels_in_cli_outputs(self):
        self.assertEqual("AUDITED", modops_size.size_label(1000))
        self.assertEqual("AUDITED", modops_size.size_label(1500))
        self.assertEqual("UNVERIFIED", modops_size.size_label(2000))
        self.assertEqual("AUDITED", modops_size.size_label(modops_size.SMOKE))
        value = {"entries": [self.entry("A"), self.entry("B", tier=2000)], "scale": {}}
        self.assertEqual([2000], modops_size.sizes_json(value)["unverified"])
        lines = []
        modops_size.tier_budget_table(value, reporter=lines.append)
        self.assertNotIn("UNVERIFIED", lines[0])
        self.assertTrue(lines[1].endswith(" UNVERIFIED"))

    def test_cli_static_audit_writes_only_output(self):
        self.catalog([self.entry("A")])
        output = self.base / "report.json"
        settings = self.base / "settings.json"
        settings.write_text(json.dumps({"mo2_root": str(self.mo2),
                                        "game_root": str(self.game)}), encoding="utf-8")
        before = self.snapshot()
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(settings))
        process = subprocess.run(
            [sys.executable, "-B", str(Path(modops.__file__)), "plan", "--static-audit",
             "--profile", "Smoke", "--catalog", str(self.ctx.catalogue),
             "--output", str(output)],
            capture_output=True, text=True, timeout=60, env=env)
        self.assertIn(f"[audit] tiers above {modops_size.VERIFIED_MAX}: UNVERIFIED",
                      process.stdout, process.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(audit.SCHEMA, modops.load_json(output)["schema"])

    def test_unknown_pinned_archive_is_not_100_percent_coverage(self):
        self.ctx.rules = {"fomod_choices": {"89496:807132":
                                           ["Step / Armor / Enabled"]}}
        self.catalog([self.nexus("Winged Hussar Armor and Weapons 1.3",
                                 89496, 807132)])
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual((0, 1, 0.0), (f["covered"], f["fomod_archives"],
                                      f["coverage_percent"]))
        self.assertEqual(["Winged Hussar Armor and Weapons 1.3"],
                         f["no_evidence"])
        self.assertEqual("pin", f["unknown"][0]["rule"])
        self.assertEqual("UNKNOWN", f["classifications"][0]["classification"])
        self.assertEqual("FAIL", self.run_audit()["result"])

    def test_fomod_pin_and_preference_must_match_actual_receipt(self):
        rows = [self.nexus("Pinned", 1, 10),
                self.nexus("Preferred", 2, 20)]
        self.ctx.rules = {
            "fomod_choices": {"1:10": ["Step / Armors / Heavy"]},
            "fomod_preferences": [{"mod_glob": "Preferred",
                                   "group": "Install", "option_substring": "English"}]}
        self.catalog(rows)
        self.install("Pinned", self.receipt(rows[0], ["Armors / Light"]))
        self.install("Preferred", self.receipt(rows[1], ["Install / French"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("Pinned", f["unmatched_pins"])
        self.assertIn("Preferred", f["unmatched_preferences"])
        self.assertEqual("FAIL", self.run_audit()["result"])

    def test_live_owner_local_master_cannot_prove_fresh_closure(self):
        consumer = self.nexus("Consumer", 1, 11, archive="Consumer.zip",
                              plugins=["Consumer.esp"])
        rows = [consumer, self.entry("Owner Local Master", plugins=["Shared.esm"])]
        self.catalog(rows)
        self.plain_archive("Consumer.zip", {
            "Data/Consumer.esp": tes4(["Shared.esm"])})
        self.install("Consumer", self.receipt(consumer), {
            "Consumer.esp": tes4(["Shared.esm"])})
        self.install("Owner Local Master", files={"Shared.esm": tes4()})
        masters = self.run_audit()["sections"]["masters"]
        self.assertEqual(1, len(masters["unresolved"]))
        missing = masters["unresolved"][0]
        self.assertEqual(("Consumer", "Consumer.esp", "Shared.esm"),
                         (missing["mod"], missing["plugin"], missing["master"]))
        self.assertIn("owner-local", missing["reason"])
        self.assertEqual("Owner Local Master",
                         missing["observed_nonfresh_providers"][0]["name"])
        manifest = {x["name"]: x for x in masters["fresh_manifest"]}
        self.assertFalse(manifest["Owner Local Master"]["fresh_eligible"])
        self.assertEqual("owner-local-absent",
                         manifest["Owner Local Master"]["fresh_source"])
        self.assertFalse(masters["ok"])

    def test_pin_is_exact_not_option_prefix(self):
        self.assertTrue(audit._pin_matches("Step / Armor / Heavy",
                                           ["Armor / Heavy"]))
        self.assertFalse(audit._pin_matches("Step / Armor / Heavy",
                                            ["Armor / Heavyweight"]))
        self.assertFalse(audit._pin_matches("Step / Armor / Heavy",
                                            ["Other / Heavy"]))

    def test_unverified_fomod_provider_and_missing_header_fail_closed(self):
        consumer = self.nexus("Consumer", 1, 10, plugins=["Consumer.esp"],
                              archive="Consumer.zip")
        unproven = self.nexus("Unproven", 2, 20, plugins=["Unproven.esm"],
                             archive="Unproven.zip")
        never = self.nexus("Never Deployed", 3, 30, plugins=["Missing.esp"],
                           archive="Missing.zip")
        self.catalog([consumer, unproven, never])
        self.plain_archive("Consumer.zip", {
            "Data/Consumer.esp": tes4(["Unproven.esm"])})
        self.plain_archive("Missing.zip")
        with zipfile.ZipFile(self.mo2 / "downloads" / "Unproven.zip", "w") as z:
            z.writestr("fomod/ModuleConfig.xml", "<config/>")
        self.install("Consumer", self.receipt(consumer), {
            "Consumer.esp": tes4(["Unproven.esm"])})
        self.install("Unproven", files={"Unproven.esm": tes4()})
        m = self.run_audit()["sections"]["masters"]
        self.assertEqual("Unproven.esm", m["unresolved"][0]["master"])
        self.assertEqual("candidate provider not reproducible from verified fresh archives",
                         m["unresolved"][0]["reason"])
        self.assertEqual(["Missing.esp", "Unproven.esm"],
                         [x["plugin"] for x in m["declared_not_deployed"]])
        self.assertFalse(m["ok"])

    def test_ngio_existing_false_and_unresolved_dialogs_fail(self):
        ngio = self.nexus("NGIO", 1, 10, archive="NGIO.zip")
        self.catalog([ngio])
        self.plain_archive("NGIO.zip", {
            "Data/SKSE/Plugins/NGIO-NG.dll": b"MZ",
            "Data/SKSE/Plugins/GrassControl.ini":
                b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"})
        self.install("NGIO", self.receipt(ngio), files={
            "SKSE/Plugins/NGIO-NG.dll": b"MZ",
            "SKSE/Plugins/GrassControl.ini":
                b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"})
        (self.game / "Data" / "ccQDRSSE001-SurvivalMode.esl").write_bytes(b"fake")
        entries = {r["id"]: r for r in
                   self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertEqual("false", entries["ngio-raycast-warning"]["effective_value"])
        self.assertFalse(entries["ngio-raycast-warning"]["handled"])
        self.assertFalse(entries["vanilla-survival-prompt"]["handled"])
        self.assertEqual("VERIFY-only QA marker",
                         entries["vanilla-survival-prompt"]["resolution"])
        self.assertFalse(entries["skse-plugin-message-box"]["handled"])
        self.assertEqual("detector-aborts-only",
                         entries["skse-plugin-message-box"]["resolution"])

    def test_owner_local_banner_override_not_present_on_fresh_machine(self):
        ied = self.nexus("IED", 1, 10, archive="IED.zip")
        self.catalog([ied, self.entry("CHT Override",
                                      kind="translation", priority=10000)])
        self.plain_archive("IED.zip", {
            "Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("IED", self.receipt(ied), files={
            "SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("CHT Override", files={
            "SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=true\n"})
        p = {x["id"]: x for x in
             self.run_audit()["sections"]["first_run"]["prompts"]}
        self.assertEqual("true", p["ied-intro-banner"]["value"])
        self.assertEqual("false", p["ied-intro-banner"]["fresh_value"])
        self.assertFalse(p["ied-intro-banner"]["handled"])

    def test_fomod_receipt_without_source_archive_is_never_covered(self):
        row = self.nexus("NoArchive", 10, 100, archive="NoArchive.zip")
        self.catalog([row])
        self.install("NoArchive", self.receipt(row, ["Group / Actual"]))
        report = self.run_audit()
        f = report["sections"]["fomod"]
        self.assertEqual((0, 1), (f["covered"], f["fomod_archives"]))
        self.assertEqual("FOMOD_UNCOVERED", f["classifications"][0]["classification"])
        self.assertIn("archive missing", f["items"][0]["reason"])
        self.assertEqual("FAIL", report["result"])

    def test_sha_mismatch_and_wrong_archive_name_never_cover_fomod(self):
        row = self.nexus("WrongDigest", 10, 101, archive="WrongDigest.zip")
        self.catalog([row])
        self.fomod_archive("WrongDigest.zip", choice="Actual")
        receipt = self.receipt(row, ["Group / Actual"])
        receipt["sha256"] = "0" * 64
        self.install("WrongDigest", receipt)
        result = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, result["covered"])
        self.assertIn("SHA-256 mismatch", result["items"][0]["reason"])
        receipt = self.receipt(row, ["Group / Actual"])
        receipt["archive"] = "another.zip"
        self.install("WrongDigest", receipt)
        result = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, result["covered"])
        self.assertIn("filename differs", result["items"][0]["reason"])

    def test_fomod_replay_rejects_missing_module_dependency(self):
        row = self.nexus("UnmetDependency", 11, 110, archive="UnmetDependency.zip")
        self.catalog([row])
        self.fomod_archive(
            row["archive"], choice="Actual",
            module_dependencies=('<moduleDependencies>'
                                 '<fileDependency file="Missing.esp" state="Active"/>'
                                 '</moduleDependencies>'))
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual((0, "FOMOD_UNCOVERED"),
                         (f["covered"], f["classifications"][0]["classification"]))
        self.assertIn("moduleDependencies not met", f["items"][0]["reason"])

    def test_fomod_replay_rejects_unmatched_actual_options(self):
        row = self.nexus("ImaginaryOption", 11, 111, archive="ImaginaryOption.zip")
        self.catalog([row])
        self.fomod_archive(row["archive"], choice="Actual")
        self.install(row["name"], self.receipt(row, ["Group / Imaginary"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("replayed FOMOD options differ", f["items"][0]["reason"])

    def test_fomod_xml_pin_step_conflict_and_missing_payload(self):
        row = self.nexus("BadStep", 12, 120, archive="BadStep.zip")
        self.ctx.rules = {"fomod_choices": {"12:120":
                                           ["WrongStep / Group / Actual"]}}
        self.catalog([row])
        self.fomod_archive(row["archive"], choice="Actual")
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("pin absent from exact ModuleConfig", f["items"][0]["reason"])
        self.ctx.rules = {}
        self.fomod_archive(row["archive"], choice="Actual", payload=None)
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("missing", f["items"][0]["reason"].lower())

    def test_fomod_unknown_file_state_even_if_missing_branch_succeeds(self):
        row = self.nexus("UnknownDependency", 12, 121, archive="UnknownDependency.zip")
        self.catalog([row])
        self.fomod_archive(
            row["archive"], choice="Actual",
            module_dependencies=('<moduleDependencies>'
                                 '<fileDependency file="OtherMod.esp" state="Missing"/>'
                                 '</moduleDependencies>'))
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("fileDependency state not proven", f["items"][0]["reason"])

    def test_fomod_unknown_dependency_tag_is_not_silently_accepted(self):
        row = self.nexus("UnknownTag", 13, 130, archive="UnknownTag.zip")
        self.catalog([row])
        self.fomod_archive(row["archive"], choice="Actual",
            module_dependencies=('<moduleDependencies>'
                                 '<customDependency flag="X"/>'
                                 '</moduleDependencies>'))
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("unhandled FOMOD dependency type", f["items"][0]["reason"])

    def test_fomod_declared_plugin_absent_after_replay_is_uncovered(self):
        row = self.nexus("MissingOutput", 13, 131, archive="MissingOutput.zip",
                         plugins=["NeverInstalled.esp"])
        self.catalog([row])
        self.fomod_archive(row["archive"], choice="Actual")
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("declared output absent", f["items"][0]["reason"])

    def test_nonfomod_variant_subdir_is_dry_run_not_listing_only(self):
        row = self.nexus("Variant", 14, 140, archive="Variant.zip")
        self.ctx.rules = {"variant_subdir": {"14:140": "MAIN"}}
        self.catalog([row])
        self.plain_archive(row["archive"], {"MAIN/actual.txt": "good",
                                            "EXTRAS/ignore.txt": "other"})
        self.install(row["name"], self.receipt(row))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual("NON_FOMOD_VERIFIED",
                         f["classifications"][0]["classification"])
        self.assertTrue(f["classifications"][0]["replay_verified"])
        self.ctx.rules["variant_subdir"]["14:140"] = "MISSING"
        self.install(row["name"], self.receipt(row))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["non_fomod_verified"])
        self.assertEqual("UNKNOWN", f["classifications"][0]["classification"])
        self.assertIn("variant_subdir", f["unknown"][0]["reason"])

    def test_nonfomod_archive_needs_exact_sha_and_attested_receipt(self):
        row = self.nexus("NonFomod", 14, 141, archive="NonFomod.zip")
        self.catalog([row])
        self.plain_archive(row["archive"])
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual("UNKNOWN", f["classifications"][0]["classification"])
        self.assertIn("no current receipt", f["unknown"][0]["reason"])
        receipt = self.receipt(row)
        receipt["sha256"] = "f" * 64
        self.install(row["name"], receipt)
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual("UNKNOWN", f["classifications"][0]["classification"])
        self.assertIn("SHA-256 mismatch", f["unknown"][0]["reason"])
        self.install(row["name"], self.receipt(row))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual("NON_FOMOD_VERIFIED",
                         f["classifications"][0]["classification"])

    def test_unsafe_archive_and_duplicate_fomod_configs_fail_closed(self):
        row = self.nexus("Unsafe", 15, 150, archive="Unsafe.zip")
        self.catalog([row])
        self.fomod_archive(row["archive"], choice="Actual")
        with zipfile.ZipFile(self.mo2 / "downloads" / row["archive"], "a") as z:
            z.writestr("../outside.txt", "attack")
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("offline assembly failed", f["items"][0]["reason"])
        self.fomod_archive(row["archive"], choice="Actual")
        with zipfile.ZipFile(self.mo2 / "downloads" / row["archive"], "a") as z:
            z.writestr("Another/fomod/ModuleConfig.xml", "<config/>")
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(0, f["covered"])
        self.assertIn("exactly one FOMOD ModuleConfig", f["items"][0]["reason"])

    def test_good_base_game_dependency_can_replay(self):
        row = self.nexus("BaseDependency", 16, 160, archive="BaseDependency.zip")
        self.catalog([row])
        self.fomod_archive(
            row["archive"], choice="Actual",
            module_dependencies=('<moduleDependencies>'
                                 '<fileDependency file="Skyrim.esm" state="Active"/>'
                                 '</moduleDependencies>'))
        self.install(row["name"], self.receipt(row, ["Group / Actual"]))
        f = self.run_audit()["sections"]["fomod"]
        self.assertEqual(1, f["covered"])
        self.assertTrue(f["items"][0]["replay"]["output_files"] >= 1)



    def test_replay_master_ignores_live_only_provider(self):
        consumer = self.nexus("Consumer", 71, 710, archive="Consumer.zip",
                              plugins=["Consumer.esp"])
        provider = self.nexus("Provider", 72, 720, archive="Provider.zip")
        self.catalog([consumer, provider])
        self.plain_archive("Consumer.zip", {
            "Data/Consumer.esp": tes4(["Ghost.esm"])})
        self.plain_archive("Provider.zip", {
            "Data/README.txt": b"not a master"})
        self.install("Consumer", self.receipt(consumer), {
            "Consumer.esp": tes4(["Ghost.esm"])})
        self.install("Provider", self.receipt(provider), {
            "Ghost.esm": tes4()})
        report = self.run_audit()
        self.assertTrue(report["sections"]["fomod"]["ok"])
        m = report["sections"]["masters"]
        self.assertEqual(["Ghost.esm"], [x["master"] for x in m["unresolved"]])
        self.assertFalse(m["ok"])
        self.assertEqual("FAIL", report["result"])
        self.assertNotIn("Ghost.esm",
                         report["sections"]["fomod"]["classifications"][1]
                         ["replay"]["output_plugins"])

    def test_replay_consumer_not_live_still_checks_missing_master(self):
        consumer = self.nexus("UnobservedConsumer", 73, 730,
                              archive="UnobservedConsumer.zip")
        self.catalog([consumer])
        self.plain_archive(consumer["archive"], {
            "Data/Consumer.esp": tes4(["Missing.esm"])})
        self.install("UnobservedConsumer", self.receipt(consumer))
        report = self.run_audit()
        self.assertTrue(report["sections"]["fomod"]["ok"])
        m = report["sections"]["masters"]
        self.assertEqual(1, m["masters_checked"])
        self.assertEqual(["Missing.esm"], [x["master"] for x in m["unresolved"]])
        self.assertEqual("FAIL", report["result"])

    def test_replayed_new_skse_dll_not_live_is_unhandled(self):
        row = self.nexus("NewSKSE", 80, 800, archive="NewSKSE.zip")
        self.catalog([row])
        self.plain_archive(row["archive"], {
            "Data/SKSE/Plugins/FirstRunModal.dll": b"MZ"})
        self.install(row["name"], self.receipt(row))
        report = self.run_audit()
        self.assertTrue(report["sections"]["fomod"]["ok"])
        p = {x["id"]: x for x in report["sections"]["first_run"]["prompts"]}
        self.assertTrue(p["skse-plugin-message-box"]["applies"])
        self.assertFalse(p["skse-plugin-message-box"]["handled"])
        self.assertIn("firstrunmodal.dll",
                      str(p["skse-plugin-message-box"]["dll_evidence"]))
        self.assertEqual("FAIL", report["result"])

    def test_replayed_ied_ini_is_unsafe_despite_safe_live_override(self):
        row = self.nexus("IED", 81, 810, archive="IED.zip")
        self.catalog([row])
        self.plain_archive(row["archive"], {
            "Data/SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=false\n"})
        self.install("IED", self.receipt(row), files={
            "SKSE/Plugins/ImmersiveEquipmentDisplays.ini":
                b"[GUI]\nDisableIntroBanner=true\n"})
        report = self.run_audit()
        self.assertTrue(report["sections"]["fomod"]["ok"])
        p = {x["id"]: x for x in report["sections"]["first_run"]["prompts"]}
        self.assertEqual("true", p["ied-intro-banner"]["value"])
        self.assertEqual("false", p["ied-intro-banner"]["fresh_value"])
        self.assertFalse(p["ied-intro-banner"]["handled"])
        self.assertEqual("FAIL", report["result"])

    def test_requirement_closure_names_skipped_rows_and_open_nexus_parents(self):
        target = self.entry("Old Runtime Target", supported_runtimes=["1.5.97"])
        patch = self.entry("Target Patch", tier=1500, patch_for=["Old Runtime Target"])
        keeper = self.entry("Keeper", requires=["Base"])
        base = self.entry("Base")
        self.catalog([target, patch, keeper, base])
        self.ctx.size = 1500
        catalogue = modops.load_json(self.ctx.catalogue)
        rows = modops.read_catalogue(self.ctx)
        calls = []

        def nexus(ctx, **kw):
            calls.append(kw)
            return [], {"parents": [
                {"name": "Keeper", "state": "SATISFIED", "requirements": []},
                {"name": "Held", "state": "REQUIREMENTS_UNVERIFIED_THIS_RUN",
                 "requirements": []},
                {"name": "Warned", "state": "REVIEW", "requirements": [
                    {"state": "REVIEW", "reason": "suggested X"}]},
                {"name": "Kept", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD",
                 "requirements": []}],
                "auto_added": [], "summary": {}}

        section = audit.requirement_audit(self.ctx, catalogue, rows, 1500, nexus_audit=nexus)
        self.assertEqual([{"offline": True, "persist": False}], calls)
        self.assertEqual([{"mod": "Target Patch", "field": "patch_for",
                           "target": "Old Runtime Target"}], section["catalogue_missing"])
        self.assertEqual(["Old Runtime Target"], [x["mod"] for x in section["filtered"]])
        self.assertEqual(["Held"], section["nexus"]["unverified"])
        self.assertEqual(["Kept"], section["nexus"]["keep_last_good"])
        self.assertEqual([{"mod": "Warned", "reasons": ["suggested X"]}],
                         section["nexus"]["review"])
        self.assertFalse(section["ok"])
        self.catalog([keeper, base])
        catalogue = modops.load_json(self.ctx.catalogue)
        clean = audit.requirement_audit(
            self.ctx, catalogue, modops.read_catalogue(self.ctx), 1500,
            nexus_audit=lambda ctx, **kw: ([], {"parents": [], "auto_added": []}))
        self.assertTrue(clean["ok"])
        kept_only = audit.requirement_audit(
            self.ctx, catalogue, modops.read_catalogue(self.ctx), 1500,
            nexus_audit=lambda ctx, **kw: ([], {"parents": [
                {"name": "Kept", "state": "METADATA_FAILURE", "action": "KEEP_LAST_GOOD"}],
                "auto_added": []}))
        self.assertFalse(kept_only["ok"])

    def test_duplicate_function_fails_only_above_verified_tier(self):
        rules = {"exclusive_groups": [
            {"group": "weather", "mod_names": ["Base Weathers"],
             "match_words": r"\bweathers?\b"},
            {"group": "body", "modids": [11, 12], "hard": True,
             "hard_sides": [[11], [12]], "reason": "two body replacers"}]}
        rows = [self.nexus("Base Weathers", 1, 1),
                self.nexus("Old Weather Tweak", 2, 2),
                self.nexus("New Weathers", 3, 3, tier=2000),
                self.nexus("Weather Patch", 4, 4, tier=2000)]
        catalogue = {"entries": rows}
        at1500 = audit.duplicate_audit(rules, catalogue, rows, 1500)
        self.assertEqual([("New Weathers", "weather", ["Base Weathers"])],
                         [(x["mod"], x["group"], x["with"])
                          for x in at1500["overlaps_above_verified"]])
        self.assertEqual(["Old Weather Tweak"],
                         [x["mod"] for x in at1500["baseline_overlaps"]])
        self.assertFalse(at1500["ok"])
        self.assertTrue(audit.duplicate_audit(rules, catalogue, rows[:2], 1000)["ok"])
        bodies = [self.nexus("Body A", 11, 1), self.nexus("Body B", 12, 2)]
        catalogue["entries"] += bodies
        hard = audit.duplicate_audit(rules, catalogue, rows[:2] + bodies, 1000)
        self.assertEqual([["Body A", "Body B"]], [x["mods"] for x in hard["hard_conflicts"]])
        self.assertFalse(hard["ok"])
        # A row go filters out (not in the selected rows) is never installed.
        self.assertTrue(audit.duplicate_audit(rules, catalogue, rows[:2] + bodies[:1], 1000)["ok"])

    def test_exclusive_reviewed_keeps_overlap_listed_but_passing(self):
        rules = {"exclusive_groups": [{"group": "weather", "mod_names": ["Base Weathers"],
                                       "match_words": r"\bweathers?\b"}],
                 "exclusive_reviewed": [
                     {"name": "new weathers", "group": "weather",
                      "reason": "sky meshes only; Base Weathers keeps the weather records"},
                     {"name": "Other Weathers", "group": "weather", "reason": " "},
                     {"name": "Third Weathers", "group": "lighting", "reason": "wrong group"}]}
        rows = [self.nexus("Base Weathers", 1, 1),
                self.nexus("New Weathers", 3, 3, tier=2000),
                self.nexus("Other Weathers", 5, 5, tier=2000),
                self.nexus("Third Weathers", 6, 6, tier=2000)]
        section = audit.duplicate_audit(rules, {"entries": rows}, rows, 1500)
        self.assertEqual([("New Weathers", "weather", ["Base Weathers"],
                           "sky meshes only; Base Weathers keeps the weather records")],
                         [(x["mod"], x["group"], x["with"], x["reviewed"])
                          for x in section["overlaps_reviewed"]])
        # Blank reason and a different group acknowledge nothing.
        self.assertEqual(["Other Weathers", "Third Weathers"],
                         [x["mod"] for x in section["overlaps_above_verified"]])
        self.assertFalse(section["ok"])
        reviewed = audit.duplicate_audit(rules, {"entries": rows[:2]}, rows[:2], 1500)
        self.assertTrue(reviewed["ok"])
        self.assertEqual(["New Weathers"], [x["mod"] for x in reviewed["overlaps_reviewed"]])

    def test_dll_audit_checks_go_order_winner_and_unsupported_rows(self):
        # IED shape: the 1.7.104 update depends on the base mod and must win its DLL,
        # even though its catalogue priority is lower.
        old = self.nexus("Old DLL", 1, 10, archive="Old.zip", priority=2)
        new = self.nexus("New DLL", 2, 20, archive="New.zip", priority=1,
                         dependencies=["Old DLL"])
        helper = self.nexus("Helper", 3, 30, archive="Helper.zip", priority=3)
        rows = [old, new, helper]
        self.catalog(rows)
        for row, files in ((old, {"SKSE/Plugins/Shared.dll": b"MZ old"}),
                           (new, {"SKSE/Plugins/Shared.dll": b"MZ new"}),
                           (helper, {"SKSE/Plugins/Lib.dll": b"MZ helper",
                                     "Tools/Other.dll": b"MZ other"})):
            self.plain_archive(row["archive"], {"Data/" + k: v for k, v in files.items()})
            self.install(row["name"], self.receipt(row), files)
        verdict = {"Old DLL": {"status": "HEADER_BAD", "reason": "1.6.640 only"},
                   "New DLL": {"status": "HEADER_OK"},
                   "Helper": {"status": "UNKNOWN", "skse_exports_absent": True}}
        owner = {b"MZ old": "Old DLL", b"MZ new": "New DLL", b"MZ helper": "Helper"}
        parser = lambda path: verdict[owner[path.read_bytes()]]
        catalogue = modops.load_json(self.ctx.catalogue)
        section = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual([], section["failures"])
        self.assertEqual([{"dll": "Shared.dll", "mod": "Old DLL"}], section["shadowed"])
        self.assertEqual({"HEADER_OK": 1, "NON_PLUGIN": 1}, section["status_counts"])
        self.assertEqual(1, section["other_dlls"])
        self.assertTrue(section["ok"])
        verdict["New DLL"] = {"status": "HEADER_BAD", "reason": "excludes 1.7.104"}
        failed = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual([("New DLL", "Shared.dll", "HEADER_BAD")],
                         [(x["mod"], x["dll"], x["status"]) for x in failed["failures"]])
        self.assertFalse(failed["ok"])
        verdict["New DLL"] = {"status": "HEADER_OK"}
        catalogue["runtime_unsupported"] = [{"modid": 3, "name": "Helper lib", "reason": "SE only"}]
        unsupported = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual(["Helper lib"],
                         [x["name"] for x in unsupported["runtime_unsupported_selected"]])
        self.assertFalse(unsupported["ok"])
        (self.mo2 / "mods" / "Helper" / ".modops-install.json").unlink()
        catalogue.pop("runtime_unsupported")
        legacy = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual(["Helper"], legacy["inspected_without_receipt"])
        self.assertTrue(legacy["ok"])
        new["required_files"] = ["SKSE/Plugins/Gone.dll"]
        stale = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        # The reinstalled row is judged from its archive and still wins in go order.
        self.assertEqual([], stale["uninspected"])
        self.assertEqual([{"mod": "New DLL", "reason": "go would reinstall this row", "skse_dlls": 1}],
                         stale["inspected_from_archive"])
        self.assertEqual([], stale["failures"])
        self.assertEqual([{"dll": "Shared.dll", "mod": "Old DLL"}], stale["shadowed"])
        self.assertTrue(stale["ok"])
        verdict["New DLL"] = {"status": "HEADER_BAD", "reason": "excludes 1.7.104"}
        self.assertEqual(["New DLL"], [x["mod"] for x in audit.dll_audit(
            self.ctx, catalogue, rows, parser=parser)["failures"]])
        verdict["New DLL"] = {"status": "HEADER_OK"}
        (self.mo2 / "downloads" / "New.zip").unlink()
        gone = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual([("New DLL", "go would reinstall this row; no local archive")],
                         [(x["mod"], x["reason"]) for x in gone["uninspected"]])
        self.assertFalse(gone["ok"])

    def test_dll_audit_reads_archives_of_rows_go_would_install(self):
        # 2K texture shape: reinstall-tagged, archive without any DLL -> clean.
        texture = self.nexus("Texture 2K", 1, 10, archive="Texture.zip",
                             reinstall="2026-11-25-4k-unpin")
        plugin = self.nexus("New Plugin", 2, 20, archive="Plugin.zip")
        variants = self.nexus("Variants", 3, 30, archive="Variants.zip")
        missing = self.nexus("No Archive", 4, 40, archive="Absent.zip")
        rows = [texture, plugin, variants, missing]
        self.catalog(rows)
        self.plain_archive("Texture.zip", {"textures/a.dds": b"dds"})
        self.install("Texture 2K", self.receipt(texture), {"textures/a.dds": b"dds"})
        self.plain_archive("Plugin.zip", {"Plugin/SKSE/Plugins/New.dll": b"MZ plugin",
                                          "Plugin/Tools/Helper.dll": b"MZ tool"})
        self.plain_archive("Variants.zip", {"SE/SKSE/Plugins/V.dll": b"MZ se",
                                            "AE/SKSE/Plugins/V.dll": b"MZ ae"})
        seen = []
        status = {b"MZ plugin": "HEADER_OK", b"MZ se": "HEADER_BAD", b"MZ ae": "HEADER_OK"}

        def parser(path):
            seen.append(path.read_bytes())
            return {"status": status[path.read_bytes()], "reason": "fixture"}

        catalogue = modops.load_json(self.ctx.catalogue)
        self.assertTrue(modops.requires_install(self.ctx, texture))
        section = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        archived = {x["mod"]: x for x in section["inspected_from_archive"]}
        self.assertEqual(0, archived["Texture 2K"]["skse_dlls"])
        self.assertEqual("go would reinstall this row", archived["Texture 2K"]["reason"])
        self.assertEqual(1, archived["New Plugin"]["skse_dlls"])
        self.assertIn(b"MZ plugin", seen)
        self.assertNotIn(b"MZ tool", seen)  # not an SKSE plugin path
        self.assertEqual({"HEADER_OK": 1}, section["status_counts"])
        self.assertEqual(1, section["other_dlls"])
        self.assertEqual({"Variants": "not installed; V.dll: 2 variants disagree; the installer choice decides",
                          "No Archive": "not installed; no local archive"},
                         {x["mod"]: x["reason"] for x in section["uninspected"]})
        self.assertFalse(section["ok"])
        status[b"MZ se"] = "HEADER_OK"
        rows = [texture, plugin, variants]
        clean = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual([], clean["uninspected"])
        self.assertEqual(2, clean["winners_checked"])
        self.assertTrue(clean["ok"])
        status[b"MZ plugin"] = "HEADER_BAD"
        bad = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual([("New Plugin", "New.dll")], [(x["mod"], x["dll"]) for x in bad["failures"]])
        self.assertFalse(bad["ok"])

    def test_dll_winner_follows_after_rules_first_run_and_overwrite(self):
        low = self.nexus("Low", 1, 10, archive="Low.zip", after=["High"])
        high = self.nexus("High", 2, 20, archive="High.zip")
        rows = [low, high]
        self.catalog(rows)
        for row, data in ((low, b"MZ low"), (high, b"MZ high")):
            self.plain_archive(row["archive"], {"SKSE/Plugins/Same.dll": data})
            self.install(row["name"], self.receipt(row), {"SKSE/Plugins/Same.dll": data})
        status = {b"MZ low": "HEADER_OK", b"MZ high": "HEADER_BAD",
                  b"MZ first": "HEADER_OK", b"MZ over": "HEADER_OK"}
        parser = lambda path: {"status": status[path.read_bytes()]}
        catalogue = modops.load_json(self.ctx.catalogue)
        shadowed = lambda section: sorted(x["mod"] for x in section["shadowed"])
        # after=["High"] lifts Low above High whatever the sort order says.
        section = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual(["High"], shadowed(section))
        self.assertTrue(section["ok"])
        import modops_first_run
        status[b"MZ low"] = "HEADER_BAD"
        self.install(modops_first_run.MOD_NAME, None, {"SKSE/Plugins/Same.dll": b"MZ first"})
        section = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual(["High", "Low"], shadowed(section))
        self.assertTrue(section["ok"])
        status[b"MZ first"] = "HEADER_BAD"
        overwrite = self.mo2 / "overwrite" / "SKSE" / "Plugins"
        overwrite.mkdir(parents=True)
        (overwrite / "Same.dll").write_bytes(b"MZ over")
        section = audit.dll_audit(self.ctx, catalogue, rows, parser=parser)
        self.assertEqual(sorted(["High", "Low", modops_first_run.MOD_NAME]), shadowed(section))
        self.assertTrue(section["ok"])  # the overwrite copy wins and passes
        self.assertEqual(1, section["winners_checked"])

    def test_dll_audit_follows_go_texture_step_for_reinstall_tagged_rows(self):
        # F12 live shape: a 2K-installed row without receipt carries the catalogue
        # "4k-unpin" token. go's texture step keeps the installed lower copy and drops the
        # token, so the audit must judge the installed copy, not report "go would reinstall".
        from unittest import mock
        import modops_stability
        row = self.nexus("Tex DLL", 7, 300, archive="four.zip", reinstall="2026-11-25-4k-unpin",
                         variants={"2K": {"fileid": 200, "archive": "two.7z"},
                                   "4K": {"fileid": 300, "archive": "four.zip"}})
        self.catalog([row])
        folder = self.install("Tex DLL", None, {"SKSE/Plugins/Tex.dll": b"MZ installed",
                                                "textures/a.dds": b"dds"})
        (folder / "meta.ini").write_text("[General]\nmodid=7\nfileid=200\n", encoding="utf-8")
        seen = []

        def parser(path):
            seen.append(path.read_bytes())
            return {"status": "HEADER_OK", "reason": "fixture"}

        hardware = {"vram_bytes": 32 * 2**30, "display_height": 2160}
        catalogue = modops.load_json(self.ctx.catalogue)
        before = self.snapshot()

        def judged():
            with mock.patch.object(modops_stability, "planning_hardware", return_value=hardware):
                rows = audit.go_selected_rows(self.ctx)
            return rows, audit.dll_audit(self.ctx, catalogue, rows, parser=parser)

        raw = audit.dll_audit(self.ctx, catalogue, modops.read_catalogue(self.ctx), parser=parser)
        self.assertEqual(["Tex DLL"], [x["mod"] for x in raw["uninspected"]])  # the old false FAIL
        rows, section = judged()
        self.assertNotIn("reinstall", rows[0])
        self.assertEqual(200, rows[0]["fileid"])
        self.assertEqual([], section["uninspected"])
        self.assertEqual(["Tex DLL"], section["inspected_without_receipt"])
        self.assertEqual([b"MZ installed"], seen)  # the installed copy was parsed
        self.assertEqual(1, section["winners_checked"])
        self.assertTrue(section["ok"])
        # The higher variant's archive is local: go upgrades from it, so the audit judges it.
        self.plain_archive("four.zip", {"SKSE/Plugins/Tex.dll": b"MZ archive"})
        self.ctx._texture_decided = {}
        rows, section = judged()
        self.assertEqual("2026-11-25-4k-unpin", rows[0]["reinstall"])
        self.assertEqual([{"mod": "Tex DLL", "reason": "go would reinstall this row", "skse_dlls": 1}],
                         section["inspected_from_archive"])
        self.assertEqual(1, section["winners_checked"])
        after = self.snapshot()
        after.pop(str(self.mo2 / "downloads" / "four.zip"))
        self.assertEqual(before, after)  # nothing written, no Nexus cache file



PROMPTS = [
    {"id": "mcm-first-run", "handled": False, "providers_missing": ["Precision"],
     "generator_selected": True},
    {"id": "oar-welcome-banner", "handled": False, "reason": "no verified safe value in fresh downloadable INI",
     "fresh_winner": "OpenAnimationReplacer", "fresh_value": "true"},
    {"id": "skse-plugin-message-box", "handled": False, "dll_evidence": ["Mod: Plugin.dll"]},
]


class StaticAuditBaselineTests(unittest.TestCase):
    def sections(self, uncovered=(), unresolved=(), prompts=(), reason="absent"):
        return {
            "fomod": {"ok": not uncovered, "uncovered": list(uncovered), "unmatched_pins": {},
                      "unmatched_preferences": {}, "orphan_pins": [], "orphan_preferences": [],
                      "classifications": [{"name": n, "classification": "FOMOD_UNCOVERED",
                                           "reason": "pinned archive has no readable FOMOD ModuleConfig"}
                                          for n in uncovered]},
            "masters": {"ok": not unresolved, "declared_not_deployed": [],
                        "unverified_consumers": [], "generated_unverified": [],
                        "loose_game_data_masters": [], "unresolved": [
                            {"mod": m, "plugin": "a.esp", "master": "b.esp", "reason": reason}
                            for m in unresolved]},
            "first_run": {"ok": not prompts, "unverified_sources": [], "prompts": list(prompts),
                          "unregistered_keys": []},
        }

    def test_baseline_passes_known_findings_and_fails_new_ones(self):
        known = self.sections(uncovered=["Old Mod"], unresolved=["Old Master"], prompts=PROMPTS)
        baseline = {name: sorted(audit.finding_keys(name, known[name])) for name in audit.BASELINED}
        audit.apply_baseline(known, baseline)
        self.assertTrue(all(known[name]["ok"] for name in audit.BASELINED))
        self.assertTrue(all(known[name]["new_findings"] == [] for name in audit.BASELINED))

        base = dict(uncovered=["Old Mod"], unresolved=["Old Master"], prompts=PROMPTS)
        grown_prompts = [dict(PROMPTS[0], providers_missing=["Precision", "FEC"]),
                         dict(PROMPTS[1], fresh_value="false"),
                         dict(PROMPTS[2], dll_evidence=["Mod: Plugin.dll", "New: New.dll"])]
        cases = {
            "fomod": self.sections(**dict(base, uncovered=["Old Mod", "New Mod"])),
            "masters": self.sections(**dict(base, unresolved=["Old Master", "New Master"])),
            "masters reason": self.sections(**dict(base, reason="owner-local only")),
            "first_run mcm": self.sections(**dict(base, prompts=[grown_prompts[0]] + PROMPTS[1:])),
            "first_run ini": self.sections(**dict(base, prompts=[PROMPTS[0], grown_prompts[1], PROMPTS[2]])),
            "first_run skse": self.sections(**dict(base, prompts=PROMPTS[:2] + [grown_prompts[2]])),
        }
        for label, grown in cases.items():
            audit.apply_baseline(grown, baseline)
            name = label.split()[0]
            self.assertFalse(grown[name]["ok"], label)
            self.assertEqual(1, len(grown[name]["new_findings"]), label)

    def test_missing_baseline_keeps_failures(self):
        failing = self.sections(uncovered=["Old Mod"], prompts=PROMPTS)
        audit.apply_baseline(failing, {})
        self.assertFalse(failing["fomod"]["ok"])
        self.assertFalse(failing["first_run"]["ok"])


class SmootherSkiesTierTests(FakeMO2, unittest.TestCase):
    def test_smoother_skies_is_dropped_at_1500_and_kept_installed_at_1000(self):
        self.ctx.catalogue = modops.ROOT / "config" / "modlist-catalog.json"
        self.ctx.size = 1500
        self.assertNotIn("Smoother Skies 1.0", [e["name"] for e in modops.read_catalogue(self.ctx)])
        entry = next(e for e in modops.load_json(self.ctx.catalogue)["entries"]
                     if e["name"] == "Smoother Skies 1.0")
        self.assertIs(True, entry.get("keep_installed"))
        self.assertTrue(entry.get("disabled_reason"))
        self.ctx.size = 1000
        self.assertIn("Smoother Skies 1.0", [e["name"] for e in modops._kept_disabled_entries(self.ctx)])


if __name__ == "__main__":
    unittest.main()
