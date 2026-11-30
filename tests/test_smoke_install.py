import hashlib
import os
import shutil
import unittest
import zipfile
import struct
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability


def fake_plain_single_launch(ctx, **_kwargs):
    """Mocked BOOT_ONLY/PLAY hand-off with a real synthetic budget receipt."""
    modops.game_save_backup(ctx)
    modops.game_launch_claim(ctx)
    modops.game_pid_observed(ctx, {4242})
    ctx._last_game_launch = {
        "booted": True, "game_closed": True,
        "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED"}}
    return True


class InstallSmoke(FakeMO2, unittest.TestCase):
    def test_zip_install_and_idempotence(self):
        archive = self.base / "fake.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/Smoke.esp", b"TES4" + bytes(200))
            z.writestr("Data/textures/texture.dds", b"pixels")
        row = self.entry("Example Mod")
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        self.assertTrue((self.mo2 / "mods" / row["name"] / "Smoke.esp").is_file())
        self.assertFalse(modops.install_one(self.ctx, row, archive))
        self.assertEqual(modops.sha256(archive), modops.installed_meta(self.ctx, row)["sha256"])

    def test_pinned_owner_installed_nexus_without_receipt_is_kept(self):
        row = self.entry("Owner Pin", kind="nexus", modid=89496, fileid=807132,
                         archive="unavailable.zip", plugins=["Owner.esp"])
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "Owner.esp").write_bytes(b"TES4")
        self.ctx.rules = {"fomod_choices": {"89496:807132": ["Pick / Choice"]}}
        with mock.patch("builtins.print") as output:
            self.assertFalse(modops.requires_install(self.ctx, row))
        output.assert_not_called()
        self.assertEqual({}, modops.acquire(self.ctx, [row], wait_seconds=0))
        self.assertFalse((self.mo2 / "downloads" / "modops-nexus-click.html").exists())
        self.assertEqual(b"TES4", (folder / "Owner.esp").read_bytes())

    def test_receipted_nexus_rule_change_requires_local_archive(self):
        row = self.entry("Nexus Pin", kind="nexus", modid=32, fileid=54,
                         archive="nexus-pin.zip")
        archive = self.mo2 / "downloads" / row["archive"]
        xml = ("<config><installSteps><installStep name='Pick'><optionalFileGroups>"
               "<group name='Variant' type='SelectExactlyOne'><plugins>"
               "<plugin name='A'><files><folder source='A' destination=''/></files></plugin>"
               "<plugin name='B'><files><folder source='B' destination=''/></files></plugin>"
               "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", xml)
            z.writestr("A/selected.txt", b"A")
            z.writestr("B/selected.txt", b"B")
        self.ctx.rules = {"fomod_choices": {"32:54": ["Pick / Variant / A"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        target = self.mo2 / "mods" / row["name"]
        selected = target / "selected.txt"
        self.assertEqual(b"A", selected.read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.ctx.rules["fomod_choices"]["32:54"] = ["Pick / Variant / B"]
        archive_bytes = archive.read_bytes()
        archive.unlink()
        with mock.patch("builtins.print") as output:
            self.assertFalse(modops.requires_install(self.ctx, row))
        output.assert_any_call("[install] Nexus Pin: rule change pending archive")
        self.assertEqual({}, modops.acquire(self.ctx, [row], wait_seconds=0))
        self.assertFalse((self.mo2 / "downloads" / "modops-nexus-click.html").exists())
        self.assertEqual(b"A", selected.read_bytes())
        archive.write_bytes(archive_bytes)
        self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertTrue(modops.install_one(self.ctx, row, archive, replace=True))
        self.assertEqual(b"B", selected.read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))

    def test_pending_nexus_rule_change_does_not_mask_missing_payload(self):
        row = self.entry("Broken Nexus Pin", kind="nexus", modid=401, fileid=501,
                         archive="missing-broken.zip", plugins=["Required.esp"])
        archive = self.base / "broken-payload-fixture.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Required.esp", b"TES4")
        self.ctx.rules = {"fomod_choices": {"401:501": ["Original choice"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        folder = self.mo2 / "mods" / row["name"]
        self.assertFalse(modops.requires_install(self.ctx, row))
        (folder / "Required.esp").unlink()
        self.ctx.rules["fomod_choices"]["401:501"] = ["Changed choice"]
        with mock.patch("builtins.print") as output:
            self.assertTrue(modops.requires_install(self.ctx, row))
        output.assert_any_call("[install] Broken Nexus Pin: rule change pending archive")
        self.assertFalse((self.ctx.downloads / "modops-nexus-click.html").exists())

    def test_pending_nexus_rule_change_does_not_mask_fileid_update(self):
        row = self.entry("Updated Nexus Pin", kind="nexus", modid=402, fileid=502,
                         archive="missing-new-version.zip", plugins=["Current.esp"])
        archive = self.base / "old-version-fixture.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Current.esp", b"TES4")
        self.ctx.rules = {"fomod_choices": {"402:502": ["Original choice"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["fileid"] = 503
        self.ctx.rules = {}
        self.assertTrue((self.mo2 / "mods" / row["name"] / "Current.esp").is_file())
        with mock.patch("builtins.print") as output:
            self.assertTrue(modops.requires_install(self.ctx, row))
        output.assert_any_call("[install] Updated Nexus Pin: rule change pending archive")
        self.assertFalse((self.ctx.downloads / "modops-nexus-click.html").exists())

    def test_rule_inputs_fomod_pin_change_and_legacy_receipt_reinstall_once(self):
        row = self.entry("Pin Swap", kind="direct", modid=31, fileid=52)
        archive = self.base / "pin-swap.zip"
        xml = ("<config><installSteps><installStep name='Pick'><optionalFileGroups>"
               "<group name='Variant' type='SelectExactlyOne'><plugins>"
               "<plugin name='A'><files><folder source='A' destination=''/></files></plugin>"
               "<plugin name='B'><files><folder source='B' destination=''/></files></plugin>"
               "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", xml)
            z.writestr("A/selected.txt", b"A")
            z.writestr("B/selected.txt", b"B")
        self.ctx.rules = {"fomod_choices": {"31:52": ["Pick / Variant / A"]}}
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        target = self.mo2 / "mods" / row["name"]
        receipt = target / ".modops-install.json"
        self.assertEqual(["Pick / Variant / A"],
                         modops.load_json(receipt)["install_rule_inputs"]["fomod_choices"])
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.ctx.rules["fomod_choices"]["31:52"] = ["Pick / Variant / B"]
        self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertTrue(modops.install_one(self.ctx, row, archive, replace=True))
        self.assertEqual(b"B", (target / "selected.txt").read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))
        # Older receipts lack the new field; only pinned mods reinstall.
        legacy = modops.load_json(receipt)
        del legacy["install_rule_inputs"]
        modops.write_json(receipt, legacy)
        self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertTrue(modops.install_one(self.ctx, row, archive, replace=True))
        self.assertFalse(modops.requires_install(self.ctx, row))
        # Removing a rule also changes the installed payload.
        self.ctx.rules = {}
        self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertTrue(modops.install_one(self.ctx, row, archive, replace=True))
        self.assertEqual(b"A", (target / "selected.txt").read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))
        legacy = modops.load_json(receipt)
        del legacy["install_rule_inputs"]
        modops.write_json(receipt, legacy)
        self.assertFalse(modops.requires_install(self.ctx, row),
                         "old receipt with no current rules must not reinstall")

    def test_variant_change_failed_staged_replacement_keeps_existing_mod(self):
        row = self.entry("Variant Swap", kind="direct", modid=33, fileid=44)
        archive = self.base / "variant-swap.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("A/Example.esp", b"A")
            z.writestr("B/Example.esp", b"B")
        self.ctx.rules = {"variant_subdir": {"33:44": "A"}}
        modops.install_one(self.ctx, row, archive)
        target = self.mo2 / "mods" / row["name"]
        self.assertEqual(b"A", (target / "Example.esp").read_bytes())
        self.ctx.rules["variant_subdir"]["33:44"] = "missing"
        self.assertTrue(modops.requires_install(self.ctx, row))
        with self.assertRaisesRegex(modops.ModopsError, "variant_subdir.*found 0"):
            modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual(b"A", (target / "Example.esp").read_bytes(),
                         "failed staging must not publish a partial replacement")
        self.ctx.rules["variant_subdir"]["33:44"] = "B"
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual(b"B", (target / "Example.esp").read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))

    def test_esl_rule_change_reinstalls_once_and_rule_removal_restores_archive(self):
        row = self.entry("Flag Swap", kind="direct", modid=10, fileid=11)
        body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 1, 0x800)
        plugin = struct.pack("<4sIIIII", b"TES4", len(body), 0x200, 0, 0, 44) + body
        archive = self.base / "flag-swap.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("SimpleTaxes_Extended.esp", plugin)
        self.ctx.rules = {}
        modops.install_one(self.ctx, row, archive)
        target = self.mo2 / "mods" / row["name"]
        dst = target / "SimpleTaxes_Extended.esp"
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.ctx.rules = {"clear_esl_flags": {"10:11": ["SimpleTaxes_Extended.esp"]}}
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual(0, struct.unpack_from("<I", dst.read_bytes(), 8)[0])
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.ctx.rules = {}
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual(0x200, struct.unpack_from("<I", dst.read_bytes(), 8)[0])
        self.assertFalse(modops.requires_install(self.ctx, row))

    def test_fomod_preference_inputs_reinstall_when_effective_preference_changes(self):
        row = self.entry("Pref Target", kind="direct", modid=45, fileid=46)
        archive = self.base / "prefs.zip"
        xml = ("<config><installSteps><installStep name='Pick'><optionalFileGroups>"
               "<group name='Variant' type='SelectExactlyOne'><plugins>"
               "<plugin name='A'><files><folder source='A' destination=''/></files></plugin>"
               "<plugin name='B'><files><folder source='B' destination=''/></files></plugin>"
               "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", xml)
            z.writestr("A/selected.txt", b"A")
            z.writestr("B/selected.txt", b"B")
        self.ctx.rules = {"fomod_preferences": [
            {"mod_glob": "Pref*", "group": "Variant", "option_substring": " B"}]}
        modops.install_one(self.ctx, row, archive)
        target = self.mo2 / "mods" / row["name"]
        self.assertEqual(b"B", (target / "selected.txt").read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.ctx.rules["fomod_preferences"][0]["option_substring"] = " A"
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual(b"A", (target / "selected.txt").read_bytes())
        self.assertFalse(modops.requires_install(self.ctx, row))

    def test_declared_environs_variant_subdir_installs_one_root_plugin(self):
        rules = modops.load_json(modops.ROOT / "config" / "modops-rules.json")
        self.ctx.rules = rules
        choices = (
            (121068, 563859, "預設（Default）", "吼聲之道（The Way of the Voice）",
             "Environs - Tundra Farmhouse.esp"),
            (121211, 563867, "Dragon Rising - Pilgrim", "Dragon Rising",
             "Environs - Greenwood Shack.esp"),
        )
        for modid, fileid, selected, other, plugin in choices:
            with self.subTest(modid=modid):
                archive = self.base / f"variant-{modid}.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    z.writestr(selected + "/" + plugin, b"selected")
                    z.writestr(other + "/" + plugin, b"other")
                row = self.entry(f"Environs synthetic {modid}", kind="local",
                                 modid=modid, fileid=fileid, plugins=[plugin])
                self.assertTrue(modops.install_one(self.ctx, row, archive))
                target = self.mo2 / "mods" / row["name"]
                self.assertEqual(b"selected", (target / plugin).read_bytes())
                self.assertFalse((target / selected).exists())
                self.assertFalse((target / other).exists())
                self.assertFalse(modops.install_one(self.ctx, row, archive))
                self.assertEqual(modops.sha256(archive),
                                 modops.load_json(target / ".modops-install.json")["sha256"])
        self.assertEqual(
            ["Environs - The Greenwood Shack / Main Files / Default - Pilgrim Version"],
            rules["fomod_choices"]["73732:529073"])

    def test_variant_subdir_missing_and_unset_behavior(self):
        archive = self.base / "variants.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Dragon Rising/Example.esp", b"normal")
            z.writestr("Dragon Rising - Pilgrim/Example.esp", b"pilgrim")
        row = self.entry("Missing variant", kind="local", modid=1, fileid=2)
        self.ctx.rules = {"variant_subdir": {"1:2": "No such variant"}}
        with self.assertRaisesRegex(modops.ModopsError, "variant_subdir.*found 0"):
            modops.install_one(self.ctx, row, archive)
        self.assertFalse((self.mo2 / "mods" / row["name"]).exists())
        self.ctx.rules = {}
        row = self.entry("No pinned variant", kind="local", modid=1, fileid=2)
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        target = self.mo2 / "mods" / row["name"]
        self.assertEqual(b"normal", (target / "Dragon Rising/Example.esp").read_bytes())
        self.assertEqual(b"pilgrim",
                         (target / "Dragon Rising - Pilgrim/Example.esp").read_bytes())

    def test_variant_subdir_unicode_nfc_casefold_exact_and_ambiguity(self):
        archive = self.base / "accent.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Cafe\u0301/Selected.esp", b"selected")
            z.writestr("Other/Wrong.esp", b"wrong")
        self.ctx.rules = {"variant_subdir": {"9:8": "CAFÉ"}}
        row = self.entry("Accent", kind="local", modid=9, fileid=8)
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        self.assertEqual(b"selected",
                         (self.mo2 / "mods" / "Accent/Selected.esp").read_bytes())

    def test_declared_esl_flag_cleared_only_on_staged_copy_and_receipted(self):
        from modops_compat import _plugin_header
        from modops_stability import measure_plugin_budget
        body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 1, 0x800)
        plugin = (struct.pack("<4sIIIII", b"TES4", len(body), 0x200, 0, 0, 44)
                  + body)
        archive = self.base / "taxes.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("SimpleTaxes_Extended.esp", plugin)
        original_digest = modops.sha256(archive)
        rules = modops.load_json(modops.ROOT / "config" / "modops-rules.json")
        self.ctx.rules = rules
        row = self.entry("Synthetic Taxes", kind="local", modid=179401,
                         fileid=760053, light=True, plugins=["SimpleTaxes_Extended.esp"])
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        target = self.mo2 / "mods" / row["name"]
        installed = target / "SimpleTaxes_Extended.esp"
        copy = installed.read_bytes()
        self.assertEqual(0, _plugin_header(installed)["flags"] & 0x200)
        self.assertEqual(plugin[:8], copy[:8])
        self.assertEqual(plugin[12:], copy[12:])
        self.assertEqual(original_digest, modops.sha256(archive))
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(plugin, z.read("SimpleTaxes_Extended.esp"))
        receipt = modops.load_json(target / ".modops-install.json")
        record = receipt["esl_flag_clears"][0]
        self.assertEqual("SimpleTaxes_Extended.esp", record["plugin"])
        self.assertTrue(record["changed"])
        self.assertEqual(hashlib.sha256(plugin).hexdigest(), record["before_sha256"])
        self.assertEqual(hashlib.sha256(copy).hexdigest(), record["after_sha256"])
        again = modops.apply_declared_esl_flag_clears(target, rules, row)
        self.assertFalse(again[0]["changed"])
        self.assertEqual(record["after_sha256"], again[0]["after_sha256"])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt",
                          "+" + row["name"] + "\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt",
                          "*SimpleTaxes_Extended.esp\n")
        budget = measure_plugin_budget(self.ctx, [row])
        matching = [x for x in budget["installed_headers_observed"]
                    if x["plugin"] == "SimpleTaxes_Extended.esp"]
        self.assertTrue(matching, budget)
        self.assertIs(matching[0]["light"], False, "must consume a full slot")

    def test_esl_flag_rule_missing_target_fails_before_publish(self):
        archive = self.base / "missing-tax.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Other.esp", b"TES4" + bytes(20))
        self.ctx.rules = {"clear_esl_flags": {"1:2": ["Missing.esp"]}}
        row = self.entry("Missing declared ESL", kind="local", modid=1, fileid=2)
        with self.assertRaisesRegex(modops.ModopsError, "declared ESL flag target missing"):
            modops.install_one(self.ctx, row, archive)
        self.assertFalse((self.mo2 / "mods" / row["name"]).exists())

    def test_go_to_prelaunch_on_fake_tree_without_network(self):
        self.official_font_assets()
        archive = self.base / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/Smoke.esp", b"TES4" + bytes(200))
        digest = modops.sha256(archive)
        row = self.entry("Fixture", kind="https", archive="fixture.zip",
                         url="https://example.org/fixture.zip", sha256=digest)
        self.catalog([row])
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--backup-dir", str(self.base / "backups"),
                "--tools-dir", str(self.base / "tools"), "--catalog", str(self.base / "catalog.json"),
                "--wait-seconds", "0", "--no-world-qa"]
        fake_exe = self.base / "7za.exe"
        fake_exe.write_bytes(b"fake")
        with mock.patch.object(modops, "download_verified", return_value=archive), \
             mock.patch.object(modops, "repair_mod_acls"), \
             mock.patch.object(modops, "ensure_7zip", return_value=fake_exe), \
             mock.patch.object(modops, "launch", side_effect=fake_plain_single_launch) as launch, \
             mock.patch.object(modops_stability, "capacity",
                return_value={"over_capacity": False}), \
             mock.patch.object(modops_stability, "tune", return_value={"status":"PASS"}), \
             mock.patch.object(modops_stability, "skse_scan", return_value={"disabled":[]}), \
             mock.patch.object(modops_stability, "loot_sort", return_value={"dirty_plugins":[]}), \
             mock.patch.object(modops_stability, "grass_precache", return_value={"status":"PREGENERATED"}), \
             mock.patch.object(modops_stability, "baseline_status",
                return_value={"ready":True,"blockers":[],"unverified":[]}), \
             mock.patch.object(modops_stability, "soak", return_value={"status":"PASS"}), \
             mock.patch("modops_mcm.apply", return_value={"blockers": []}):
            self.assertEqual(0, modops.main(args))
        launch.assert_called_once()
        self.assertTrue((self.mo2 / "mods" / "Fixture" / "Smoke.esp").is_file())
        self.assertTrue((self.mo2 / "profiles" / "Smoke" / "plugins.txt").is_file())
        report = modops.load_json(self.mo2 / "profiles" / "Smoke" / "modops-verify.json")
        self.assertEqual("modops.verify.v1", report["schema"])
        self.assertEqual("BOOT_ONLY", report["mode"])
        self.assertEqual("BOOT_ONLY_PASS", report["result"])
        self.assertEqual(1, report["launch_attempts"])
        self.assertEqual([4242], report["game_pids"])
        self.assertTrue(report["game_closed"])
        self.assertFalse(report["prune"]["ran"])
        self.assertTrue(Path(report["backup"]["manifest"]).is_file())

    def test_failed_final_launch_skips_prune(self):
        self.official_font_assets()
        self.catalog([])
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--backup-dir", str(self.base / "backups"),
                "--tools-dir", str(self.base / "tools"), "--catalog", str(self.base / "catalog.json"),
                "--wait-seconds", "0", "--no-world-qa"]
        with mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), \
             mock.patch.object(modops, "repair_mod_acls"), \
             mock.patch.object(modops, "launch", return_value=False) as launch, \
             mock.patch.object(modops, "prune") as pruned, \
             mock.patch.object(modops_stability, "capacity",
                return_value={"over_capacity": False}), \
             mock.patch.object(modops_stability, "tune", return_value={"status":"PASS"}), \
             mock.patch.object(modops_stability, "skse_scan", return_value={"disabled":[]}), \
             mock.patch.object(modops_stability, "loot_sort", return_value={"dirty_plugins":[]}), \
             mock.patch.object(modops_stability, "grass_precache", return_value={"status":"PREGENERATED"}), \
             mock.patch.object(modops_stability, "baseline_status",
                return_value={"ready":True,"blockers":[],"unverified":[]}), \
             mock.patch.object(modops_stability, "soak", return_value={"status":"PASS"}), \
             mock.patch("modops_mcm.apply", return_value={"blockers": []}):
            self.assertEqual(1, modops.main(args))
        pruned.assert_not_called()
        launch.assert_called_once()

    def test_xedit_found_in_versioned_tools_folder(self):
        exe = self.mo2 / "tools" / "xEdit-4.1.5f" / "SSEEdit64.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MODOPS_XEDIT_EXE", None)
            self.assertEqual(exe, modops.xedit_executable(self.ctx))

    def test_build_identity_names_a_commit(self):
        self.assertRegex(modops.build_identity(), r"^commit ([0-9a-f]{40} (clean|dirty)|unknown)")


class ProfileAndPandoraSmoke(FakeMO2, unittest.TestCase):
    def test_preexisting_unowned_profile_never_overwritten(self):
        self.catalog([self.entry()])
        self.ctx.profile_dir.mkdir()
        sentinel = self.ctx.profile_dir / "modlist.txt"
        sentinel.write_text("+DO NOT TOUCH\\n", encoding="utf-8")
        with mock.patch.object(modops, "repair_mod_acls"), \
             self.assertRaisesRegex(modops.ModopsError, "existing MO2 profile"):
            modops.run_go(self.args)
        self.assertEqual("+DO NOT TOUCH\\n", sentinel.read_text(encoding="utf-8"))

    def test_pandora_receives_official_mo2_run_arguments(self):
        entry = self.entry("Pandora Engine")
        (self.mo2 / "mods" / entry["name"]).mkdir()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Pandora Engine\\n", encoding="utf-8")
        exe = self.base / "Pandora.exe"
        exe.write_bytes(b"synthetic")
        self.ctx.pandora = exe
        with mock.patch.object(modops.subprocess, "Popen") as proc:
            proc.return_value.wait.return_value = 0
            self.assertTrue(modops.generate(self.ctx, [entry]))
        argv = proc.call_args.args[0]
        self.assertEqual(["run", "--arguments"], argv[3:5])
        self.assertIn("--auto_run", argv[5])
        self.assertIn("--auto_close", argv[5])
        self.assertIn("-o", argv[5])
        self.assertEqual(str(exe), argv[6])


class PGPatcherSmoke(FakeMO2, unittest.TestCase):
    def test_pgpatcher_runs_through_mo2_when_output_missing(self):
        entry = self.entry("PGPatcher Output", kind="generated")
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\\n", encoding="utf-8")
        exe = self.base / "PGPatcher.exe"
        exe.write_bytes(b"synthetic")
        with mock.patch.dict(os.environ, {"MODOPS_PGPATCHER_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen") as proc:
            def fake_popen(*args, **kwargs):
                # The real generator writes PGPatcher.esp into its output mod.
                (self.mo2 / "mods" / "PGPatcher Output" / "PGPatcher.esp").write_bytes(b"TES4")
                return mock.Mock(returncode=0, poll=mock.Mock(return_value=0))
            proc.side_effect = fake_popen
            self.assertTrue(modops.generate(self.ctx, [entry]))
        argv = proc.call_args.args[0]
        self.assertEqual(["run","--arguments"], argv[3:5])
        self.assertEqual("--autostart", argv[5])
        self.assertTrue((self.mo2 / "mods" / "PGPatcher Output" / ".modops-generate.json").is_file())

    def test_new_pgpatcher_version_reuses_previous_settings(self):
        old = self.mo2 / "mods" / "PGPatcher 2.1.1" / "PGPatcher" / "cfg" / "settings.json"
        old.parent.mkdir(parents=True)
        old.write_text('{"params": {}}', encoding="utf-8")
        exe = self.mo2 / "mods" / "PGPatcher 2.4.0" / "PGPatcher" / "PGPatcher.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"synthetic")
        self.assertEqual(exe, modops.find_pgpatcher(self.ctx))
        modops.carry_pgpatcher_settings(self.ctx, exe)
        self.assertEqual('{"params": {}}', (exe.parent / "cfg" / "settings.json").read_text(encoding="utf-8"))
        self.assertTrue((self.mo2 / "modops" / "pgpatcher-settings.json").is_file())

    def test_pgpatcher_failure_restores_prior_output_byte_for_byte(self):
        entry=self.entry("PGPatcher Output",kind="generated")
        output=self.mo2/"mods"/"PGPatcher Output"
        nested=output/"meshes"/"armor"
        nested.mkdir(parents=True)
        (nested/"original.nif").write_bytes(b"\\x00kept-original\\xff")
        (output/"meta.ini").write_bytes(b"[General]\\nname=original\\n")
        before={p.relative_to(output):p.read_bytes() for p in output.rglob("*") if p.is_file()}
        exe=self.base/"PGPatcher.exe"
        exe.write_bytes(b"synthetic")
        with mock.patch.object(modops,"find_pgpatcher",return_value=exe), \
             mock.patch.object(modops,"run_mo2_generator",side_effect=RuntimeError("injected failure")):
            with self.assertRaisesRegex(RuntimeError,"injected failure"):
                modops.generate(self.ctx,[entry])
        after={p.relative_to(output):p.read_bytes() for p in output.rglob("*") if p.is_file()}
        self.assertEqual(before,after)
        self.assertFalse((self.mo2/"mods"/"PGPatcher Output.modops-prev").exists())


class XEditSmoke(FakeMO2, unittest.TestCase):
    def test_xedit_quick_auto_clean_mo2_argv_only_and_skip_absent(self):
        folder=self.mo2/"mods"/"Dirty"
        folder.mkdir()
        (folder/"Dirty.esp").write_bytes(b"TES4"+bytes(24))
        (folder/".modops-install.json").write_text('{"name": "Dirty"}', encoding="utf-8")
        self.assertEqual("SKIP",modops.run_quick_auto_clean(
            self.ctx,["Dirty.esp"],["Dirty"],allowlist=["Dirty.esp"])[0]["status"])
        (self.ini/"Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        exe=self.base/"SSEEdit.exe"
        exe.write_bytes(b"fake")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE":str(exe)}), \
             mock.patch.object(modops.subprocess,"Popen") as executed:
            executed.return_value.wait.return_value=0
            self.assertEqual("NOT_ALLOWLISTED",modops.run_quick_auto_clean(
                self.ctx,["Dirty.esp"],["Dirty"])[0]["reason"])
            status=modops.run_quick_auto_clean(self.ctx,["Dirty.esp"],["Dirty"],allowlist=["Dirty.esp"])
        self.assertEqual("RAN",status[0]["status"])
        cmd=executed.call_args.args[0]
        self.assertEqual(["run","--arguments"],cmd[3:5])
        self.assertIn("-qac",cmd[5])
        self.assertIn("-autoload",cmd[5])
        self.assertIn("-autoexit",cmd[5])
        self.assertIn("-D:",cmd[5])
        self.assertIn("-I:",cmd[5])
        self.assertIn("Dirty.esp",cmd[5])


def fake_pe_skse_dll(name="Demo", runtime=None, independent=False):
    """Synthetic 64-bit PE export with official 848-byte SKSEPlugin_Version."""
    if runtime is None:
        runtime=(1<<24)|(7<<16)|(104<<4)
    data=bytearray(0x1800)
    data[0:2]=b"MZ"
    struct.pack_into("<I",data,0x3c,0x80)
    data[0x80:0x84]=b"PE\0\0"
    struct.pack_into("<HHIIIHH",data,0x84,0x8664,1,0,0,0,0xf0,0x2022)
    opt=0x98
    struct.pack_into("<H",data,opt,0x20b)
    struct.pack_into("<I",data,opt+60,0x200)
    struct.pack_into("<II",data,opt+112,0x1100,0x100)
    sec=opt+0xf0
    data[sec:sec+8]=b".rdata\0\0"
    struct.pack_into("<IIII",data,sec+8,0x1000,0x1000,0x1000,0x200)
    exp=0x300
    struct.pack_into("<II",data,exp+20,1,1)
    struct.pack_into("<III",data,exp+28,0x1140,0x1150,0x1160)
    struct.pack_into("<I",data,0x340,0x1200)
    struct.pack_into("<I",data,0x350,0x1180)
    struct.pack_into("<H",data,0x360,0)
    data[0x380:0x380+len(b"SKSEPlugin_Version\0")]=b"SKSEPlugin_Version\0"
    off=0x400
    struct.pack_into("<II",data,off,1,7)
    data[off+8:off+8+len(name)]=name.encode("ascii")
    if independent:
        struct.pack_into("<II",data,off+772,2,5)
    else:
        struct.pack_into("<I",data,off+780,runtime)
    return bytes(data)


class NativeDllGateSmoke(FakeMO2, unittest.TestCase):
    def test_pe_export_exact_runtime_and_wrong_runtime(self):
        from modops_stability import parse_skse_version
        ok=self.base/"exact.dll"
        bad=self.base/"old.dll"
        ok.write_bytes(fake_pe_skse_dll("Exact"))
        bad.write_bytes(fake_pe_skse_dll("Old",runtime=(1<<24)|(6<<16)|(1170<<4)))
        self.assertTrue(parse_skse_version(ok)["compatible"])
        self.assertTrue(parse_skse_version(ok)["exact_runtime_match"])
        self.assertFalse(parse_skse_version(bad)["compatible"])
        portable=self.base/"independent.dll"
        portable.write_bytes(fake_pe_skse_dll("Indep",independent=True))
        self.assertTrue(parse_skse_version(portable)["address_library_independent"])

    def test_dll_evidence_and_duplicates_disable_only_effective_rejection(self):
        from modops_stability import skse_scan
        self.ctx.profile_dir.mkdir()
        modlist="+Good\n+Old\n+Unknown\n"
        modops.write_text(self.ctx.profile_dir/"modlist.txt",modlist)
        good=self.mo2/"mods"/"Good"/"SKSE"/"Plugins"
        old=self.mo2/"mods"/"Old"/"SKSE"/"Plugins"
        unknown=self.mo2/"mods"/"Unknown"/"SKSE"/"Plugins"
        good.mkdir(parents=True);old.mkdir(parents=True);unknown.mkdir(parents=True)
        wrong=fake_pe_skse_dll("Conflict",runtime=(1<<24)|(6<<16)|(1170<<4))
        (old/"old.dll").write_bytes(wrong)
        (good/"good.dll").write_bytes(fake_pe_skse_dll("Conflict"))
        (unknown/"unknown.dll").write_bytes(b"unreadable version data")
        snapshot=mock.Mock()
        report=skse_scan(self.ctx,fix=True,snapshot_fn=snapshot)
        self.assertEqual([],report["duplicates"])  # plugin names are not VFS collisions
        self.assertEqual([],report["would_disable"])
        self.assertEqual([],report["disabled"])
        self.assertTrue(any(x["mod"]=="Old" for x in report["incompatible"]))
        self.assertEqual("UNKNOWN",next(x["status"] for x in report["dlls"]
                                        if x["mod"]=="Unknown"))
        (old/"good.dll").write_bytes(wrong)  # actual DLL-name collision
        report=skse_scan(self.ctx,fix=True,snapshot_fn=snapshot)
        self.assertEqual(1,len(report["duplicates"]))
        shared=[x for x in report["dlls"] if x["dll"]=="good.dll"]
        self.assertEqual(["Good"],[x["mod"] for x in shared if x["effective"]])
        self.assertEqual([],report["disabled"])
        self.assertEqual([],report["would_disable"])
        snapshot.assert_not_called()
        self.assertEqual(modlist,(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8"))

        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Rejected\n+Shadow\n")
        for name in ("Rejected","Shadow"):
            plugins=self.mo2/"mods"/name/"SKSE"/"Plugins"
            plugins.mkdir(parents=True)
            dll=plugins/"shared.dll"
            dll.write_bytes(fake_pe_skse_dll("Shared"))
            os.utime(dll,(10,10))
        log=self.ini/"SKSE"/"skse64.log"
        log.parent.mkdir(parents=True)
        log.write_text(
            "SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n"
            "plugin shared.dll (00000001 Shared 00000007) "
            "reported as incompatible during load 0 (handle 0)\n",encoding="utf-8")
        os.utime(log,(20,20))
        snapshot=mock.Mock(return_value=self.base/"snapshot")
        report=skse_scan(self.ctx,fix=True,snapshot_fn=snapshot,exempt_mods=("Rejected",))
        self.assertEqual(["Rejected"],report["would_disable"])
        self.assertEqual(["Rejected"],report["disabled"])
        self.assertEqual(["Rejected"],[x["mod"] for x in report["incompatible"]])
        self.assertEqual(str(self.base/"snapshot"),report["snapshot"])
        snapshot.assert_called_once_with()
        contents=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8")
        self.assertIn("-Rejected",contents)
        self.assertIn("+Shadow",contents)


class ScaleTuneBaselineSmoke(FakeMO2, unittest.TestCase):
    def _setup_tunable(self):
        engine=self.mo2/"mods"/"Engine"/"SKSE"/"Plugins"
        display=self.mo2/"mods"/"Display"/"SKSE"/"Plugins"
        engine.mkdir(parents=True);display.mkdir(parents=True)
        path=engine/"EngineFixes.toml"
        path.write_text("[Patches]\nbMaxStdIO = false\niSaveGameMaxSize = 64\nbCustomDefault = true\n"
                        "[MemoryManager]\nbOverrideMemoryManager = false\n",
                        encoding="utf-8")
        (display/"SSEDisplayTweaks.ini").write_text(
            "[Render]\nFramerateLimit=240\nCustomSetting=true\n",encoding="utf-8")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Engine\n+Display\n")
        (self.ini/"Skyrim.ini").write_text(
            "[General]\nbUseCombinedObjects=0\n[Papyrus]\nfUpdateBudgetMS=100\n",
            encoding="utf-8")
        (self.ini/"SkyrimPrefs.ini").write_text("[Display]\nbFull Screen=1\n",encoding="utf-8")
        return path,display/"SSEDisplayTweaks.ini"

    def test_tune_enginefixes_toml_preserves_unrelated_and_snapshot(self):
        from modops_stability import tune
        engine,display=self._setup_tunable()
        old=engine.read_bytes()
        result=tune(self.ctx,fps=60,hardware={"refresh_hz":60})
        text=engine.read_text(encoding="utf-8")
        self.assertIn("bMaxStdIO = true",text)
        self.assertIn("iSaveGameMaxSize = 128",text)
        self.assertIn("bOverrideMemoryManager = true",text)
        self.assertIn("bCustomDefault = true",text)
        display_text=display.read_text(encoding="utf-8")
        self.assertIn("FramerateLimit = 60",display_text)
        self.assertIn("Borderless = true",display_text)
        self.assertIn("LocalSettings = true",(self.ctx.profile_dir/"settings.ini").read_text(encoding="utf-8"))
        self.assertIn("bUseCombinedObjects = 1",(self.ctx.profile_dir/"Skyrim.ini").read_text(encoding="utf-8"))
        self.assertIn("bAlwaysActive = 1",(self.ctx.profile_dir/"Skyrim.ini").read_text(encoding="utf-8"))
        tune(self.ctx,fps=60,hardware={"refresh_hz":60})  # no duplicated keys
        prefs=(self.ctx.profile_dir/"SkyrimPrefs.ini").read_text(encoding="utf-8")
        self.assertEqual(1,prefs.count("bFull Screen"))
        modops.restore(Path(result["snapshot"]))
        self.assertEqual(old,engine.read_bytes())

    def test_skse_only_archive_keeps_its_plugin_path(self):
        archive=self.base/"skse-only.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("SKSE/Plugins/Logger.dll",b"fixture")
        row=self.entry("SKSE Only",kind="direct",archive="skse-only.zip")
        self.assertTrue(modops.install_one(self.ctx,row,archive))
        self.assertTrue((self.mo2/"mods"/"SKSE Only"/"SKSE"/"Plugins"/"Logger.dll").is_file())
        wrapped=self.base/"wrapped.zip"
        with zipfile.ZipFile(wrapped,"w") as z:
            z.writestr("Wrapper 1.0/SKSE/Plugins/Logger.dll",b"fixture")
        row=self.entry("Wrapped",kind="direct",archive="wrapped.zip")
        self.assertTrue(modops.install_one(self.ctx,row,wrapped))
        self.assertTrue((self.mo2/"mods"/"Wrapped"/"SKSE"/"Plugins"/"Logger.dll").is_file())

    def test_flattened_install_is_reinstalled(self):
        row=self.entry("Flat",kind="direct",archive="flat.zip",version="1.0")
        folder=self.mo2/"mods"/"Flat"
        folder.mkdir(parents=True)
        (folder/"Plugin.esp").write_bytes(b"x")
        self.assertFalse(modops.flattened_install(folder))
        (folder/"Logger.dll").write_bytes(b"x")
        self.assertTrue(modops.flattened_install(folder))
        with mock.patch("builtins.print"):
            self.assertTrue(modops.requires_install(self.ctx,row))

    def test_program_mod_with_root_dlls_is_left_alone(self):
        folder=self.mo2/"mods"/"Engine"
        (folder/"Nemesis_Engine").mkdir(parents=True)
        for name in ("Pandora Behaviour Engine+.exe","Avalonia.dll","FNIS.esp"):
            (folder/name).write_bytes(b"x")
        self.assertFalse(modops.flattened_install(folder))
        self.assertFalse(modops.repair_flattened_skse(folder))
        self.assertTrue((folder/"Avalonia.dll").is_file())

    def test_flattened_skse_folder_is_repaired_in_place(self):
        row=self.entry("FlatSKSE",kind="nexus",archive="x.7z",version="1.0")
        folder=self.mo2/"mods"/"FlatSKSE"
        (folder/"Sub").mkdir(parents=True)
        for name in ("Logger.dll","Logger.ini","meta.ini"):
            (folder/name).write_bytes(b"x")
        (folder/"Sub"/"cfg.json").write_bytes(b"x")
        with mock.patch("builtins.print"):
            modops.requires_install(self.ctx,row)
        plugins=folder/"SKSE"/"Plugins"
        self.assertTrue((plugins/"Logger.dll").is_file())
        self.assertTrue((plugins/"Logger.ini").is_file())
        self.assertTrue((plugins/"Sub"/"cfg.json").is_file())
        self.assertTrue((folder/"meta.ini").is_file())
        self.assertFalse(modops.flattened_install(folder))

    def test_emptied_github_folder_is_reinstalled(self):
        archive=self.base/"gh.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("SKSE/Plugins/Logger.dll",b"fixture")
        digest=modops.sha256(archive)
        row=self.entry("GitHub Mod",kind="github",archive="gh.zip",version="1.0",
                       sha256=digest,repo="o/r",tag="v1.0")
        self.assertTrue(modops.install_one(self.ctx,row,archive))
        self.assertFalse(modops.requires_install(self.ctx,row))
        for f in (self.mo2/"mods"/"GitHub Mod").rglob("*.dll"):
            f.unlink()
        self.assertTrue(modops.requires_install(self.ctx,row))
        self.assertTrue(modops.install_one(self.ctx,row,archive,replace=True))
        # An older install without a receipt but with payload is kept.
        (self.mo2/"mods"/"GitHub Mod"/".modops-install.json").unlink()
        self.assertFalse(modops.requires_install(self.ctx,row))
        modops.write_json(self.mo2/"mods"/"GitHub Mod"/".modops-install.json",{"sha256":"0"*64})
        self.assertTrue(modops.requires_install(self.ctx,row))

    def test_resumable_per_mod_receipt(self):
        archive=self.base/"resume.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("Data/file.txt",b"fixture")
        row=self.entry("Resume",kind="direct",archive="resume.zip",version="1.2")
        self.assertTrue(modops.install_one(self.ctx,row,archive))
        self.assertFalse(modops.requires_install(self.ctx,row))
        states=list((self.mo2/"modops"/"states").glob("*.json"))
        self.assertEqual(1,len(states))
        receipt=modops.load_json(states[0])
        self.assertEqual("COMPLETE",receipt["status"])
        self.assertEqual(modops.sha256(archive),receipt["archive_sha256"])

    def test_baseline_missing_refuses_and_unverified_is_reported(self):
        from modops_stability import baseline_status
        one=self.entry("Engine",version="1",kind="local")
        self.catalog([one])
        source=modops.load_json(self.base/"catalog.json")
        source["stability_baseline"]=[{
            "id":"Engine","name":"Engine","version":"1",
            "source_page":"https://example.org/","verification":"UNVERIFIED",
            "install_kind":"mod","root_files":[],"runtime":"1.7.104"}]
        modops.write_json(self.base/"catalog.json",source)
        report=baseline_status(self.ctx,[one])
        self.assertFalse(report["ready"])
        self.assertEqual("MISSING",report["blockers"][0]["status"])
        folder=self.mo2/"mods"/"Engine"
        folder.mkdir()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Engine\n")
        (folder/"meta.ini").write_text("[General]\nversion=1\n",encoding="utf-8")
        report=baseline_status(self.ctx,[one])
        self.assertTrue(report["ready"])
        self.assertEqual(["Engine"],report["unverified"])

    def test_loot_official_argv_requires_verified_sort_evidence(self):
        from modops_stability import loot_sort, LOOT_PIN
        exe = self.base / "LOOT.exe"
        exe.write_bytes(b"fake")
        observed = []
        def popen(cmd, **kw):
            observed.append((cmd, kw))
            (self.ctx.tools / "loot-view" / "appdata" / "plugins.txt").write_bytes(b"# sorted")
            return SimpleNamespace(returncode=0, communicate=lambda timeout: (
                "Plugin.esp: dirty ITM records\nRequires mod Other.esp missing master", ""))
        hashes = iter(("old-sha", "new-sha"))
        with mock.patch.object(modops_stability, "ensure_loot_data",
                               return_value=self.base / "loot-data"):
            result = loot_sort(self.ctx, exe=exe, runner=popen,
                               order_digest=lambda _p: next(hashes))
        self.assertEqual("PASS", result["status"])
        self.assertEqual("loadorder_sha256_changed", result["completion_evidence"])
        self.assertEqual(LOOT_PIN["sha256"],
                         "10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0")
        self.assertIn("--auto-sort", " ".join(observed[0][0]))
        self.assertIn("--loot-data-path=", " ".join(observed[0][0]))
        self.assertIn("--game-path=", " ".join(observed[0][0]))
        self.assertIn("Skyrim Special Edition", " ".join(observed[0][0]))
        self.assertFalse(result["diagnostics_available"])
        self.assertEqual([], result["dirty_plugins"])
        self.assertEqual([], result["missing_requirements"])

    def test_disk_preflight_warning_at_archive_bytes_times_two_point_five(self):
        from modops_stability import disk_preflight
        row=self.entry("Large",kind="github",archive="large.zip",
                       archive_size_bytes=10000)
        with mock.patch("modops_stability.shutil.disk_usage",
                        return_value=SimpleNamespace(free=1000)):
            result=disk_preflight(self.ctx,[row])
        self.assertEqual(25000,result["required_free_bytes_at_2_5x"])
        self.assertIn("FREE_SPACE_BELOW_ARCHIVES_2_5X",result["warnings"])

    def test_disk_preflight_warns_unknown_sizes_without_guessing_zero(self):
        from modops_stability import disk_preflight
        self.catalog([self.entry("Missing",kind="github",archive="x.zip",
                   repo="o/r",tag="v1")])
        result=disk_preflight(self.ctx,[self.entry("Missing",kind="github")])
        self.assertEqual(1,result["unknown_archives"])
        self.assertIn("UNKNOWN_ARCHIVE_SIZES:1",result["warnings"])



class OwnedProcessCleanupSmoke(FakeMO2, unittest.TestCase):
    def test_mo2_cleanup_targets_tracked_pid_only(self):
        import subprocess
        loot_process=mock.Mock(pid=4101)
        loot_process.poll.side_effect=[None,0]  # tree exited after the owned cleanup
        loot_process.communicate.side_effect=subprocess.TimeoutExpired("MO2",150)
        with mock.patch.object(modops_stability, "ensure_loot_data",
                               return_value=self.base / "loot-data"), \
             mock.patch.object(modops_stability.subprocess,"Popen",return_value=loot_process), \
             mock.patch.object(modops_stability.subprocess,"run") as killed:
            killed.return_value.returncode=0
            result = modops_stability.loot_sort(
                self.ctx, exe=self.base/"LOOT.exe",
                clock=iter((0, 0, 1801)).__next__)
            self.assertEqual("FALLBACK", result["status"])
            self.assertIn("TimeoutExpired", result["reason"])
            self.assertEqual(["taskkill","/PID","4101","/T","/F"],killed.call_args.args[0])
        generator_process=mock.Mock(pid=4102)
        generator_process.poll.return_value=None
        with mock.patch.object(modops.subprocess,"Popen",return_value=generator_process), \
             mock.patch.object(modops.subprocess,"run") as killed, \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,1201]):
            with self.assertRaisesRegex(modops.ModopsError,"timed out"):
                modops.run_mo2_generator(self.ctx,self.base/"PGPatcher.exe",[],"PGPatcher",
                                        done_file=self.base/"PGPatcher.esp")
            self.assertEqual(["taskkill","/PID","4102","/T","/F"],killed.call_args.args[0])
        with mock.patch.object(modops.subprocess,"run") as killed:
            result=modops.go_loot(self.ctx,lambda ctx: (_ for _ in ()).throw(ValueError("bad")))
            self.assertEqual("FALLBACK",result["status"])
            killed.assert_not_called()


class HotPathSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.official_font_assets()

    def test_go_empty_conflicts_skips_full_scan_and_boots_once(self):
        self.catalog([])
        self.args.no_world_qa = True
        self.args.qa_save = None
        with mock.patch.object(modops.Context,"validate_live"), \
             mock.patch.object(modops, "repair_mod_acls"), \
             mock.patch.object(modops,"ensure_7zip",return_value=self.base/"7za.exe"), \
             mock.patch.object(modops,"ensure_skse"), \
             mock.patch.object(modops,"ensure_engine_part2"), \
             mock.patch.object(modops,"check_skse_sources",return_value=[]), \
             mock.patch.object(modops,"acquire",return_value={}), \
             mock.patch.object(modops,"go_loot",return_value={"status":"SKIPPED"}), \
             mock.patch("modops_mcm.apply", return_value={"blockers": []}), \
             mock.patch.object(modops,"run_conflicts") as scanned, \
             mock.patch.object(modops,"generate",return_value=False), \
             mock.patch.object(modops,"launch",side_effect=fake_plain_single_launch), \
             mock.patch.object(modops_stability,"capacity",return_value={"over_capacity":False}), \
             mock.patch.object(modops_stability,"tune",return_value={}), \
             mock.patch.object(modops_stability,"skse_scan",return_value={}), \
             mock.patch.object(modops_stability,"grass_precache",return_value={"status":"PREGENERATED"}), \
             mock.patch.object(modops_stability,"baseline_status",
                               return_value={"ready":True,"blockers":[],"unverified":[]}), \
             mock.patch.object(modops_stability,"soak",return_value={"status":"BOOTED"}), \
             mock.patch("builtins.print") as out:
            self.assertEqual(0,modops.run_go(self.args))
            scanned.assert_not_called()
            out.assert_any_call("[conflicts] skipped (no patches, dirty plugins or Synthesis configured)")
            out.assert_any_call("[launch] single plain-profile BOOT_ONLY")

    def go_with_world(self, world, *, invoke=None, **flags):
        """run_go with every stage mocked; returns (world_qa mock, prune mock, printed lines, exit code)."""
        import contextlib
        import modops_worldqa
        self.catalog([])
        self.args.soak_minutes=1
        self.args.qa_save=None
        self.args.no_world_qa=False
        self.args.__dict__.update(flags)
        patches=[mock.patch.object(modops.Context,"validate_live"),
                 mock.patch.object(modops,"repair_mod_acls"),
                 mock.patch.object(modops,"ensure_7zip",return_value=self.base/"7za.exe"),
                 mock.patch.object(modops,"ensure_skse"),
                 mock.patch.object(modops,"ensure_engine_part2"),
                 mock.patch.object(modops,"check_skse_sources",return_value=[]),
                 mock.patch.object(modops,"acquire",return_value={}),
                 mock.patch.object(modops,"go_loot",return_value={"status":"SKIPPED"}),
                 mock.patch("modops_mcm.apply", return_value={"blockers": []}),
                 mock.patch.object(modops,"generate",return_value=False),
                 mock.patch.object(modops,"launch",side_effect=fake_plain_single_launch),
                 mock.patch.object(modops_stability,"capacity",return_value={"over_capacity":False}),
                 mock.patch.object(modops_stability,"tune",return_value={}),
                 mock.patch.object(modops_stability,"skse_scan",return_value={}),
                 mock.patch.object(modops_stability,"grass_precache",return_value={"status":"PREGENERATED"}),
                 mock.patch.object(modops_stability,"baseline_status",
                                   return_value={"ready":True,"blockers":[],"unverified":[]}),
                 mock.patch.object(modops_stability,"soak",return_value={"status":"PASS"})]
        def single_world(ctx, **_kwargs):
            modops.game_save_backup(ctx)
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            outcome = dict(world)
            outcome.setdefault("startup", {"status": "PASS", "reason": "STARTUP_PASS"})
            outcome.setdefault("profile_restored", True)
            outcome.setdefault("game_closed", True)
            return outcome
        world_qa=mock.Mock(side_effect=single_world)
        prune=mock.Mock()
        lines=[]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            stack.enter_context(mock.patch.object(modops_worldqa,"world_qa",world_qa))
            stack.enter_context(mock.patch.object(modops,"prune",prune))
            stack.enter_context(mock.patch("builtins.print",lambda *a,**k: lines.append(" ".join(map(str,a)))))
            code=(invoke or modops.run_go)(self.args)
        return world_qa,prune,lines,code

    def test_go_world_crash_fails_go_and_keeps_archives_and_names_the_mod(self):
        world={"status":"CRASH","reason":"NEW_CRASH_LOG","attempts":[],
               "crash":{"mapping":{"probable_mod":"Dynamic String Distributor","stack_source":"S"}}}
        with self.assertRaisesRegex(modops.ModopsError,
                                    r"NEW_CRASH_LOG\); probable mod: Dynamic String Distributor \(stack-scan frame\)"):
            self.go_with_world(world)

    def test_go_world_unverified_fails_and_never_prunes_archives(self):
        world={"status":"UNVERIFIED","reason":"WORLD_UNCALIBRATED","advisory":[],
               "attempts":[{"mode":"ini","reason":"WORLD_UNCALIBRATED"}]}
        world_qa,prune,lines,code=self.go_with_world(world)
        self.assertEqual(1,code)
        self.assertEqual(False,world_qa.call_args.kwargs["review"])
        prune.assert_not_called()
        self.assertIn("[world] UNVERIFIED (WORLD_UNCALIBRATED; attempts ini: WORLD_UNCALIBRATED): "
                      "in-world stability not proven; see modops-world.json",lines)

    def test_go_no_world_qa_skips_the_stage_and_world_review_is_passed_through(self):
        world_qa,prune,_lines,code=self.go_with_world({},no_world_qa=True)
        self.assertEqual(0,code)
        world_qa.assert_not_called()
        prune.assert_not_called()
        world_qa,_prune,_lines,_code=self.go_with_world(
            {"status":"PASS","reason":"ALIVE","advisory":[],"attempts":[]},no_world_qa=False,world_review=True)
        self.assertEqual(True,world_qa.call_args.kwargs["review"])
        self.assertEqual(0, _code)
        _prune.assert_called_once()
        self.assertEqual("VERIFY_PASS", modops.load_json(
            self.ctx.profile_dir / "modops-verify.json")["result"])

    def test_go_missing_cht_fonts_cannot_verify_pass_exit_zero_or_prune(self):
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2),
                "--game-root", str(self.game), "--ini-dir", str(self.ini),
                "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools),
                "--catalog", str(self.ctx.catalogue), "--wait-seconds", "0"]
        cases = ("missing_bsa", "interface/fonts_cn.swf", "interface/fontconfig_cn.txt")
        for missing in cases:
            with self.subTest(missing=missing):
                archive = self.official_font_assets(
                    () if missing == "missing_bsa" else (missing,))
                if missing == "missing_bsa":
                    archive.unlink()
                # Actual CHT input is present; only font resources are missing.
                text = self.game / "Data/Interface/Translations/Example_english.txt"
                text.parent.mkdir(parents=True, exist_ok=True)
                text.write_text("$Prompt\t是否開啟生存模式？\n", encoding="utf-8")
                world, pruned, lines, code = self.go_with_world(
                    {"status": "PASS", "reason": "WORLD_PASS", "attempts": []},
                    invoke=lambda _args: modops.main(args))
                self.assertEqual(1, code)
                world.assert_not_called()
                pruned.assert_not_called()
                report = modops.load_json(self.ctx.profile_dir / "modops-verify.json")
                self.assertEqual("VERIFY", report["mode"])
                self.assertEqual("FAILED", report["result"])
                self.assertIn("required CHT fonts unavailable", report["error"])
                self.assertFalse(report["prune"]["ran"])
                self.assertEqual(0, report["launch_attempts"])
                self.assertFalse(any("[launch] BOOTED" in line for line in lines))
                self.assertFalse((self.mo2 / "mods" / "ModOps - CHT Fonts").exists())

if __name__ == "__main__":
    unittest.main()


class PruneAndFomodSmoke(FakeMO2, unittest.TestCase):
    def test_prune_keeps_catalogue_mods_and_newest_backups(self):
        mods = self.mo2 / "mods"
        for name in ("Keep", "Old 1.0", "SKSE Scripts"):
            (mods / name).mkdir()
            (mods / name / "f.txt").write_text("x", encoding="utf-8")
        os.chmod(mods / "Old 1.0" / "f.txt", 0o444)
        states = self.mo2 / "modops" / "states"
        states.mkdir(parents=True)
        modops.write_json(states / "a.json", {"name": "Keep"})
        modops.write_json(states / "b.json", {"name": "Old 1.0"})
        (self.mo2 / "downloads" / "x.7z").write_bytes(b"a")
        (self.mo2 / "downloads" / "x.7z.meta").write_text("m", encoding="utf-8")
        (self.mo2 / "downloads" / "modops-nexus-click.html").write_text("p", encoding="utf-8")
        (mods / "Nexus Mod").mkdir()
        modops.write_json(mods / "Nexus Mod" / ".modops-install.json", {"archive": "nx.7z"})
        (self.mo2 / "downloads" / "nx.7z").write_bytes(b"n")
        for i in range(5):
            (self.base / "backups" / f"snapshot-2026110{i}T000000Z-aaa").mkdir(parents=True)
            (self.base / "backups" / f"saves-2026110{i}T000000Z-aaa").mkdir(parents=True)
        report = modops.prune(self.ctx, [self.entry("Keep"), self.entry("Nexus Mod", kind="nexus")])
        self.assertTrue((self.mo2 / "downloads" / "nx.7z").is_file())  # no new click on reinstall
        self.assertEqual(["Old 1.0"], report["mods"])
        self.assertTrue((mods / "Keep").is_dir() and (mods / "SKSE Scripts").is_dir())
        self.assertEqual(["b.json"], report["states"])
        self.assertEqual(["x.7z"], report["archives"])
        self.assertFalse((self.mo2 / "downloads" / "x.7z.meta").exists())
        self.assertTrue((self.mo2 / "downloads" / "modops-nexus-click.html").exists())
        left = sorted(p.name for p in (self.base / "backups").iterdir())
        self.assertEqual(8, len(left))  # newest 3 snapshots and newest 5 saves
        self.assertIn("snapshot-20261104T000000Z-aaa", left)
        self.assertNotIn("snapshot-20261101T000000Z-aaa", left)
        self.assertIn("saves-20261100T000000Z-aaa", left)

    def test_fomod_choice_matches_step_group_and_option(self):
        src = self.base / "src"
        (src / "fomod").mkdir(parents=True)
        for opt in ("A", "B"):
            (src / opt).mkdir()
            (src / opt / f"{opt}.esp").write_bytes(b"x")
        (src / "fomod" / "ModuleConfig.xml").write_text(
            "<config><installSteps><installStep name='Body Types'><optionalFileGroups>"
            "<group name='Female Body Type' type='SelectExactlyOne'><plugins>"
            "<plugin name='CBBE'><files><folder source='A' destination=''/></files></plugin>"
            "<plugin name='CBBE 3BA'><files><folder source='B' destination=''/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>",
            encoding="utf-8")
        target = self.base / "out"
        target.mkdir()
        self.ctx.rules = {"fomod_choices": {"1:2": ["Body Types / Female Body Type / CBBE 3BA"]}}
        answers = modops.assemble_fomod(src, target, self.ctx.rules,
                                        self.entry("W", modid=1, fileid=2))
        self.assertEqual(["Female Body Type / CBBE 3BA"], answers)
        self.assertTrue((target / "B.esp").is_file())
        self.assertFalse((target / "A.esp").exists())


class FomodRuntimeSmoke(FakeMO2, unittest.TestCase):
    def _fomod(self, xml, folders):
        src = self.base / "src"
        (src / "fomod").mkdir(parents=True)
        for folder, files in folders.items():
            (src / folder).mkdir(parents=True, exist_ok=True)
            for name, data in files.items():
                (src / folder / name).write_bytes(data)
        (src / "fomod" / "ModuleConfig.xml").write_text(xml, encoding="utf-8")
        target = self.base / "out"
        target.mkdir()
        return src, target

    def test_old_fomod_choice_pin_remains_reachable_after_fileid_change(self):
        src, target = self._fomod(
            "<config><installSteps><installStep name='Body Types'><optionalFileGroups>"
            "<group name='Female Body Type' type='SelectExactlyOne'><plugins>"
            "<plugin name='CBBE'><files><folder source='A' destination=''/></files></plugin>"
            "<plugin name='CBBE 3BA'><files><folder source='B' destination=''/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>",
            {"A": {"A.esp": b"a"}, "B": {"B.esp": b"b"}})
        rules = {"fomod_choices": {"1:101": [
            "Body Types / Female Body Type / CBBE 3BA"]}}
        answers = modops.assemble_fomod(
            src, target, rules,
            self.entry("W", modid=1, fileid=102, fomod_choice_fileid=101))
        self.assertEqual(["Female Body Type / CBBE 3BA"], answers)
        self.assertTrue((target / "B.esp").is_file())
        self.assertFalse((target / "A.esp").exists())

    def test_runtime_picker_takes_the_build_for_1_7_104(self):
        # CBPC 1.7.3: the first option (alphabetical) is an older runtime build.
        old = fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4))
        new = fake_pe_skse_dll("CBPC")
        src, target = self._fomod(
            "<config><installSteps><installStep name='Game'><optionalFileGroups>"
            "<group name='Skyrim Version' type='SelectExactlyOne'><plugins>"
            "<plugin name='Skyrim 1.7'><files><folder source='B' destination='SKSE/Plugins'/></files></plugin>"
            "<plugin name='Skyrim 1.6.1170'><files><folder source='A' destination='SKSE/Plugins'/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>",
            {"A": {"cbp.dll": old}, "B": {"cbp.dll": new}})
        answers = modops.assemble_fomod(src, target, {}, self.entry("CBPC", modid=1, fileid=2))
        self.assertEqual(["Skyrim Version / Skyrim 1.7"], answers)
        self.assertEqual(new, (target / "SKSE" / "Plugins" / "cbp.dll").read_bytes())

    def test_recommended_option_flags_and_conditional_installs(self):
        src, target = self._fomod(
            "<config><installSteps><installStep name='Main'><optionalFileGroups>"
            "<group name='Build' type='SelectExactlyOne'><plugins>"
            "<plugin name='A old'><conditionFlags><flag name='rt'>old</flag></conditionFlags>"
            "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
            "<plugin name='B new'><conditionFlags><flag name='rt'>new</flag></conditionFlags>"
            "<typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern>"
            "<dependencies><gameDependency version='1.6.1130'/></dependencies><type name='Recommended'/>"
            "</pattern></patterns></dependencyType></typeDescriptor></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps>"
            "<conditionalFileInstalls><patterns>"
            "<pattern><dependencies><flagDependency flag='rt' value='old'/></dependencies>"
            "<files><folder source='Old' destination=''/></files></pattern>"
            "<pattern><dependencies><flagDependency flag='rt' value='new'/></dependencies>"
            "<files><folder source='New' destination=''/></files></pattern>"
            "</patterns></conditionalFileInstalls></config>",
            {"Old": {"old.esp": b"o"}, "New": {"new.esp": b"n"}})
        answers = modops.assemble_fomod(src, target, {}, self.entry("UI", modid=1, fileid=2))
        self.assertEqual(["Build / B new"], answers)
        self.assertTrue((target / "new.esp").is_file())
        self.assertFalse((target / "old.esp").exists())

    def test_preference_applies_only_to_its_group(self):
        src, target = self._fomod(
            "<config><installSteps><installStep name='S'><optionalFileGroups>"
            "<group name='Profile' type='SelectExactlyOne'><plugins>"
            "<plugin name='Full'><files><folder source='F' destination=''/></files></plugin>"
            "<plugin name='None'><files/></plugin></plugins></group>"
            "<group name='Patch' type='SelectExactlyOne'><plugins>"
            "<plugin name='Main'><files><folder source='M' destination=''/></files></plugin>"
            "<plugin name='None of these'><files/></plugin></plugins></group>"
            "</optionalFileGroups></installStep></installSteps></config>",
            {"F": {"f.esp": b"f"}, "M": {"m.esp": b"m"}})
        rules = {"fomod_preferences": [{"mod_glob": "W*", "group": "Profile", "option_substring": "None"}]}
        answers = modops.assemble_fomod(src, target, rules, self.entry("W", modid=1, fileid=2))
        # Groups follow FOMOD's default Ascending order; "None" stays in its group.
        self.assertEqual(["Patch / Main", "Profile / None"], answers)

    def test_fomod_priority_overrides_document_order_and_preserves_ties(self):
        src, target = self._fomod(
            "<config><requiredInstallFiles>"
            "<file source='High/value.txt' destination='winner.txt' priority='10'/>"
            "<file source='Low/value.txt' destination='winner.txt' priority='-10'/>"
            "<file source='Low/value.txt' destination='tie.txt'/>"
            "<file source='High/value.txt' destination='tie.txt'/>"
            "</requiredInstallFiles></config>",
            {"High": {"value.txt": b"high"}, "Low": {"value.txt": b"low"}})
        modops.assemble_fomod(src, target, {}, self.entry("Priority"))
        self.assertEqual(b"high", (target / "winner.txt").read_bytes())
        self.assertEqual(b"high", (target / "tie.txt").read_bytes())

    def test_fomod_always_install_and_install_if_usable(self):
        src, target = self._fomod(
            "<config><installSteps><installStep name='Choices'><optionalFileGroups>"
            "<group name='Build' type='SelectExactlyOne'><plugins>"
            "<plugin name='A selected'><files><file source='A/base.txt' destination='base.txt'/></files></plugin>"
            "<plugin name='B unselected'><files>"
            "<file source='B/always.txt' destination='always.txt' alwaysInstall='true'/>"
            "<file source='B/usable.txt' destination='usable.txt' installIfUsable='true'/>"
            "<file source='B/skip.txt' destination='skip.txt'/></files></plugin>"
            "<plugin name='C unusable'><typeDescriptor><type name='NotUsable'/></typeDescriptor>"
            "<files><file source='C/unusable.txt' destination='unusable.txt' installIfUsable='true'/>"
            "<file source='C/required.txt' destination='required.txt' alwaysInstall='true'/>"
            "</files></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>",
            {"A": {"base.txt": b"A"}, "B": {"always.txt": b"B", "usable.txt": b"U", "skip.txt": b"S"},
             "C": {"unusable.txt": b"N", "required.txt": b"R"}})
        answers = modops.assemble_fomod(src, target, {}, self.entry("Flags"))
        self.assertEqual(["Build / A selected"], answers)
        self.assertEqual(b"A", (target / "base.txt").read_bytes())
        self.assertEqual(b"B", (target / "always.txt").read_bytes())
        self.assertEqual(b"U", (target / "usable.txt").read_bytes())
        self.assertEqual(b"R", (target / "required.txt").read_bytes())
        self.assertFalse((target / "skip.txt").exists())
        self.assertFalse((target / "unusable.txt").exists())

    def test_fomod_module_dependencies_fail_before_payload_copy(self):
        src, target = self._fomod(
            "<config><moduleDependencies><gameDependency version='9.9.9'/></moduleDependencies>"
            "<requiredInstallFiles><file source='A/file.txt' destination='file.txt'/>"
            "</requiredInstallFiles></config>", {"A": {"file.txt": b"x"}})
        with self.assertRaisesRegex(modops.ModopsError, "FOMOD moduleDependencies not met"):
            modops.assemble_fomod(src, target, {}, self.entry("Wrong Runtime"))
        self.assertEqual([], list(target.iterdir()))

    def test_fomod_inactive_dependency_means_installed_but_not_active(self):
        from xml.etree import ElementTree
        def deps(state):
            return ElementTree.fromstring(
                "<dependencies><fileDependency file='Data/Example.esp' state='%s'/></dependencies>" % state)
        absent, disabled, enabled = (lambda _f: False), (lambda _f: True), (lambda _f: True)
        # Absent everywhere: neither active nor inactive, but Missing.
        self.assertFalse(modops._fomod_deps(deps("Active"), {}, absent, absent))
        self.assertFalse(modops._fomod_deps(deps("Inactive"), {}, absent, absent))
        self.assertTrue(modops._fomod_deps(deps("Missing"), {}, absent, absent))
        # Installed in a disabled mod folder.
        self.assertTrue(modops._fomod_deps(deps("Inactive"), {}, absent, disabled))
        self.assertFalse(modops._fomod_deps(deps("Missing"), {}, absent, disabled))
        # Active.
        self.assertTrue(modops._fomod_deps(deps("Active"), {}, enabled, enabled))
        self.assertFalse(modops._fomod_deps(deps("Inactive"), {}, enabled, enabled))
        self.assertFalse(modops._fomod_deps(deps("Missing"), {}, enabled, enabled))
        # Without an installed callback it defaults to the active one.
        self.assertFalse(modops._fomod_deps(deps("Inactive"), {}, absent))
        self.assertTrue(modops._fomod_deps(deps("Missing"), {}, absent))

    def test_fomod_active_or_inactive_pattern_needs_the_file_installed(self):
        xml = ("<config><installSteps><installStep name='S'><optionalFileGroups>"
               "<group name='Patches' type='SelectAtMostOne'><plugins>"
               "<plugin name='First'><files><file source='A/first.txt' destination='first.txt'/></files>"
               "<typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern>"
               "<dependencies operator='Or'><fileDependency file='X.esp' state='Active'/>"
               "<fileDependency file='X.esp' state='Inactive'/></dependencies>"
               "<type name='Recommended'/></pattern></patterns></dependencyType></typeDescriptor></plugin>"
               "<plugin name='Second'><files><file source='B/second.txt' destination='second.txt'/></files>"
               "<typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern>"
               "<dependencies operator='Or'><fileDependency file='Y.esp' state='Active'/>"
               "<fileDependency file='Y.esp' state='Inactive'/></dependencies>"
               "<type name='Recommended'/></pattern></patterns></dependencyType></typeDescriptor></plugin>"
               "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        folders = {"A": {"first.txt": b"1"}, "B": {"second.txt": b"2"}}
        def run(active, installed, name):
            src, target = self._fomod(xml, folders)
            return modops.assemble_fomod(src, target, {}, self.entry(name),
                                         active_file=lambda rel: rel in active,
                                         installed_file=lambda rel: rel in installed)
        # X absent everywhere, Y active: only Y's option is Recommended.
        self.assertEqual(["Patches / Second"], run({"Y.esp"}, {"Y.esp"}, "Absent"))
        shutil.rmtree(self.base / "src"); shutil.rmtree(self.base / "out")
        # X present only in a disabled mod: its option is Recommended and comes first.
        self.assertEqual(["Patches / First"], run({"Y.esp"}, {"X.esp", "Y.esp"}, "Disabled"))

    def test_updated_dll_with_same_name_must_prove_itself(self):
        from modops_stability import skse_scan
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+CBPC\n")
        plugins = self.mo2 / "mods" / "CBPC" / "SKSE" / "Plugins"
        plugins.mkdir(parents=True)
        dll = plugins / "cbp.dll"
        dll.write_bytes(fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4)))
        os.utime(dll, (20, 20))
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True)
        loaded = "plugin cbp.dll (00000001 CBPC 00010702) loaded correctly (handle 1)\n"
        log.write_text("SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n" +
                       loaded, encoding="utf-8")
        receipt = self.mo2 / "mods" / "CBPC" / ".modops-install.json"
        receipt.write_text("{}", encoding="utf-8")
        os.utime(receipt, (1, 1))  # a receipt cannot prove this DLL predates the log
        os.utime(log, (10, 10))
        report = skse_scan(self.ctx)
        self.assertEqual("HEADER_BAD", report["dlls"][0]["status"])
        self.assertEqual([], report["would_disable"])
        os.utime(log, (30, 30))
        report = skse_scan(self.ctx)
        self.assertEqual("LOADED", report["dlls"][0]["status"])
        self.assertEqual([], report["incompatible"])
        os.utime(dll, (40, 40))  # replacing the DLL invalidates the earlier launch
        self.assertEqual("HEADER_BAD", skse_scan(self.ctx)["dlls"][0]["status"])
        log.write_text("SKSE64 runtime: initialize (version = 2.2.6 01064920 01DC0000)\n" +
                       loaded, encoding="utf-8")
        os.utime(log, (50, 50))
        self.assertEqual("HEADER_BAD", skse_scan(self.ctx)["dlls"][0]["status"])
        self.assertFalse((self.ctx.profile_dir / "modops-skse-proven.json").exists())
