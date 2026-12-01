"""T36: fixes for LOD detection/reconciliation, EasyNPC CLI/UIA, grass inputs, and HIMBO detection."""
import io
import json
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402
from test_t35_no_manual import LOD_LOG_OK, FakeClock, FakeProc, FakeUia, make_hooks  # noqa: E402

import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_stability as st  # noqa: E402
import modops_worldqa as wq  # noqa: E402
import modops_uia as uia  # noqa: E402


class LodDetectionAndResourcesTests(FakeMO2, unittest.TestCase):
    SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}}

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.ctx.catalogue = self.base / "catalog.json"
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"P" * 10)
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        self.clock = FakeClock()

    def _write_catalog(self, entries, *, automated=True):
        modops.write_json(self.ctx.catalogue, {
            "schema": "modops.catalog.v1",
            "entries": entries,
            "lod_generation": {
                "mode": "automated" if automated else "owner-run",
                "outputs": ["DynDOLOD Output"],
                "steps": ["step"],
                "automation": {"enabled": automated, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]},
            },
        })

    def test_detects_x64_tools_via_catalogue_and_receipt(self):
        standalone = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-221.1"
        (standalone / "DynDOLOD").mkdir(parents=True)
        (standalone / "DynDOLOD" / "TexGenx64.exe").write_bytes(b"t")
        (standalone / "DynDOLOD" / "DynDOLODx64.exe").write_bytes(b"d")
        (standalone / ".modops-install.json").write_text(
            json.dumps({"modid": 68518, "name": "DynDOLOD 3 Standalone Alpha-221.1"}), encoding="utf-8")
        res = self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-60"
        res.mkdir(parents=True)
        (res / ".modops-install.json").write_text(
            json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-60"}), encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+Lux\n+DynDOLOD Resources SE Alpha-60\n", encoding="utf-8")
        self._write_catalog([
            {"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518, "enabled": True},
            {"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897, "enabled": True},
        ])
        logs = {}
        hooks = make_hooks(self.clock, logs=logs)
        started = []

        def launch(exe, args):
            p = Path(exe)
            started.append(p.name)
            out = Path(args[1][3:].rstrip("\\"))
            out.mkdir(parents=True, exist_ok=True)
            (out / "out.bin").write_bytes(b"ok")
            key = "texgen" if "texgen" in p.stem.lower() else (
                "xlodgen" if "xlodgen" in p.stem.lower() else "dyndolod")
            logs[str(p.parent / ag.DEFAULT_TOOLS[key]["log"])] = LOD_LOG_OK
            return FakeProc(clock=self.clock)

        hooks.launch = launch

        def ensure_xedit(ctx):
            exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"x")
            return exe

        result = ag.autogen_lod(
            self.ctx, self.SPEC, hooks,
            snapshot=lambda ctx, mods=(): self.base / "snap",
            restore=lambda s: None, ensure_xedit=ensure_xedit)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual(["TexGenx64.exe", "xLODGen.exe", "DynDOLODx64.exe"], started)

    def test_missing_resources_waits_for_nexus_click(self):
        standalone = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-221.1" / "DynDOLOD"
        standalone.mkdir(parents=True)
        (standalone / "TexGenx64.exe").write_bytes(b"t")
        (standalone / "DynDOLODx64.exe").write_bytes(b"d")
        self._write_catalog([
            {"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518, "enabled": True},
            {"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897, "enabled": True},
        ])
        result = ag.autogen_lod(
            self.ctx, self.SPEC, make_hooks(self.clock),
            snapshot=lambda ctx, mods=(): self.base / "snap",
            restore=lambda s: None, ensure_xedit=lambda ctx: Path("x"))
        self.assertEqual("WAITING_FOR_NEXUS_CLICK", result["status"])
        self.assertIn("DynDOLOD Resources SE Alpha-60", result["missing"])

    def test_reconcile_resources_retires_receipted_and_disables_receiptless(self):
        alpha60 = self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-60"
        alpha60.mkdir(parents=True)
        (alpha60 / ".modops-install.json").write_text(
            json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-60"}), encoding="utf-8")
        alpha59 = self.mo2 / "mods" / "DynDOLOD Resources SE 3 Alpha-59"
        alpha59.mkdir(parents=True)  # receipt-less
        alpha58 = self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-58"
        alpha58.mkdir(parents=True)
        (alpha58 / ".modops-install.json").write_text(
            json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-58"}), encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+DynDOLOD Resources SE 3 Alpha-59\n+DynDOLOD Resources SE Alpha-58\n+DynDOLOD Resources SE Alpha-60\n",
            encoding="utf-8")
        entries = [{"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897, "enabled": True}]
        retired = []

        def fake_retire(ctx, victims):
            retired.extend(v.name for v in victims)
            return [v.name for v in victims]

        outcome = ag.reconcile_dyndolod_resources(self.ctx, entries, retire_fn=fake_retire)
        self.assertEqual(["DynDOLOD Resources SE Alpha-58"], outcome["retired"])
        self.assertEqual(["DynDOLOD Resources SE 3 Alpha-59"], outcome["disabled"])
        self.assertTrue(alpha59.is_dir())  # receipt-less folder is disabled, never deleted
        modlist_lines = (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-DynDOLOD Resources SE 3 Alpha-59", modlist_lines)
        self.assertIn("+DynDOLOD Resources SE Alpha-60", modlist_lines)

    def test_advise_owner_run_omits_obsolete_message_when_automated(self):
        self._write_catalog([], automated=True)
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            modops.advise_owner_run(self.ctx, [], [])
        out = buf.getvalue()
        self.assertNotIn("no unattended mode (owner-run)", out)
        self.assertIn("unattended LOD automation enabled", out)

        self._write_catalog([], automated=False)
        buf2 = io.StringIO()
        with mock.patch("sys.stdout", buf2):
            modops.advise_owner_run(self.ctx, [], [])
        self.assertIn("no unattended mode (owner-run)", buf2.getvalue())

    def test_catalog_disables_alpha59_and_rules_points_to_alpha60(self):
        cat = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        rules = json.loads((ROOT / "config" / "modops-rules.json").read_text(encoding="utf-8"))
        by_name = {e["name"]: e for e in cat["entries"]}
        self.assertTrue(by_name["DynDOLOD Resources SE 3 Alpha-59"].get("profile_disabled"))
        self.assertTrue(by_name["DynDOLOD Resources SE Alpha-60"]["enabled"])
        self.assertFalse(by_name["DynDOLOD Resources SE Alpha-60"].get("profile_disabled"))
        self.assertEqual("DynDOLOD Resources SE Alpha-60", rules["provided_requirements"]["52897"])
        self.assertTrue(cat["build_pipeline"]["himbo"]["ksa_only"])

    def test_m3_protects_active_non52897_resources_addon_and_respects_dry(self):
        alpha60 = self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-60"
        alpha60.mkdir(parents=True)
        (alpha60 / ".modops-install.json").write_text(
            json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-60"}), encoding="utf-8")
        addon = self.mo2 / "mods" / "DynDOLOD Resources - CHT Patch"
        addon.mkdir(parents=True)
        (addon / ".modops-install.json").write_text(
            json.dumps({"modid": 99999, "name": "DynDOLOD Resources - CHT Patch"}), encoding="utf-8")
        alpha59 = self.mo2 / "mods" / "DynDOLOD Resources SE 3 Alpha-59"
        alpha59.mkdir(parents=True)
        (self.profile / "modlist.txt").write_text(
            "+DynDOLOD Resources SE 3 Alpha-59\n+DynDOLOD Resources - CHT Patch\n+DynDOLOD Resources SE Alpha-60\n",
            encoding="utf-8")
        entries = [
            {"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897, "enabled": True},
            {"name": "DynDOLOD Resources - CHT Patch", "kind": "nexus", "modid": 99999, "enabled": True},
        ]
        self.assertEqual([], ag.stale_dyndolod_resources(self.ctx, entries))
        self.ctx.dry = True
        dry_out = ag.reconcile_dyndolod_resources(self.ctx, entries, retire_fn=lambda *a: self.fail("dry"))
        self.assertEqual({"retired": [], "disabled": []}, dry_out)
        self.assertIn("+DynDOLOD Resources SE 3 Alpha-59", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.ctx.dry = False
        real_out = ag.reconcile_dyndolod_resources(self.ctx, entries, retire_fn=lambda *a: [])
        self.assertEqual(["DynDOLOD Resources SE 3 Alpha-59"], real_out["disabled"])
        self.assertIn("+DynDOLOD Resources - CHT Patch", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

    def test_m4_no_all_mods_fallback_version_order_and_requires_enabled_resources(self):
        # Legacy unreceipted Alpha-220 on disk must NOT satisfy selected Alpha-221.1
        legacy = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-220" / "DynDOLOD"
        legacy.mkdir(parents=True)
        (legacy / "TexGenx64.exe").write_bytes(b"t")
        (legacy / "DynDOLODx64.exe").write_bytes(b"d")
        self._write_catalog([
            {"name": "DynDOLOD 3 Standalone Alpha-220", "kind": "nexus", "modid": 68518,
             "version": "Alpha-220", "enabled": True, "profile_disabled": True},
            {"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518,
             "version": "Alpha-221.1", "enabled": True},
        ])
        res = ag.autogen_lod(
            self.ctx, self.SPEC, make_hooks(self.clock),
            snapshot=lambda ctx, mods=(): self.base / "snap",
            restore=lambda s: None, ensure_xedit=lambda ctx: Path("x"))
        self.assertEqual("WAITING_FOR_NEXUS_CLICK", res["status"])

        # Version ordering beats alphabetical ('Alpha-100' > 'Alpha-60' > 'Alpha-59')
        self.assertGreater(ag._version_key("Alpha-100"), ag._version_key("Alpha-60"))
        self.assertGreater(ag._version_key("Alpha-221.1"), ag._version_key("Alpha-220"))

        # Selected Standalone installed, Resources installed on disk but disabled in modlist.txt -> WAITING_FOR_NEXUS_CLICK
        a221 = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-221.1" / "DynDOLOD"
        a221.mkdir(parents=True)
        (a221 / "TexGenx64.exe").write_bytes(b"t")
        (a221 / "DynDOLODx64.exe").write_bytes(b"d")
        res60 = self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-60"
        res60.mkdir(parents=True)
        (res60 / ".modops-install.json").write_text(
            json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-60"}), encoding="utf-8")
        self._write_catalog([
            {"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518,
             "version": "Alpha-221.1", "enabled": True},
            {"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897,
             "version": "Alpha-60", "enabled": True},
        ])
        (self.profile / "modlist.txt").write_text(
            "+Lux\n-DynDOLOD Resources SE Alpha-60\n", encoding="utf-8")
        waiting = ag.autogen_lod(
            self.ctx, self.SPEC, make_hooks(self.clock),
            snapshot=lambda ctx, mods=(): self.base / "snap",
            restore=lambda s: None, ensure_xedit=lambda ctx: Path("x"))
        self.assertEqual("WAITING_FOR_NEXUS_CLICK", waiting["status"])
        self.assertIn("DynDOLOD Resources SE Alpha-60", waiting["missing"])


class EasyNpcAutomationTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"x")
        self.clock = FakeClock()

    def test_uia_script_supports_automation_id_fallbacks_and_enabled_wait(self):
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn("AutomationIdProperty", text)
        self.assertIn("NameProperty", text)
        self.assertIn("fallbacks", text)
        self.assertIn("IsEnabled", text)
        self.assertIn("SelectionItemPattern", text)
        self.assertIn("Step-TimeoutSeconds", text)
        self.assertIn("Find-Windows", text)
        self.assertIn("Test-WindowAlive", text)
        uia.validate_spec({"process": "EasyNPC", "steps": [
            {"op": "wait_window"},
            {"op": "click", "id": "IgnoreButton", "optional": True, "timeout": 10},
            {"op": "click", "id": "BuildButton", "fallbacks": ["Build Anyway"]},
        ]})
        self.assertEqual([{"op": "close"}], ag.EASYNPC_DEFAULTS["finish_steps"])
        self.assertEqual(10, ag.EASYNPC_DEFAULTS["setup_steps"][0]["timeout"])

    def test_easynpc_uses_real_baml_ids_localappdata_log_and_no_invalid_dash_o(self):
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        appdata = self.base / "localappdata" / "EasyNPC"
        appdata.mkdir(parents=True)
        log_file = appdata / "Log_20261124_093000_0000001.txt"
        logs = {}
        driver = FakeUia()
        hooks = make_hooks(self.clock, logs=logs, uia_driver=driver)
        snaps = []

        def snap(ctx, mods=()):
            snaps.append(list(mods))
            return self.base / "snap"

        def launch(exe, args):
            self.assertEqual([], args)
            log_file.write_text("started\n", encoding="utf-8")
            logs[str(log_file)] = "2026-11-24 [INF] All tasks completed\n2026-11-24 [INF] Cleanup succeeded, build has ended.\n"
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-24"
            merge.mkdir(parents=True)
            make_plugin(merge / "NPC Appearances Merged.esp", ["Skyrim.esm"])
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)

        hooks.launch = launch
        result = ag.autogen_easynpc(
            self.ctx,
            {"enabled": True, "idle_wait_seconds": 0, "local_appdata": str(appdata)},
            hooks, snapshot=snap, restore=lambda s: None)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertTrue((self.mo2 / "mods" / "EasyNPC Output" / "NPC Appearances Merged.esp").is_file())
        self.assertFalse((self.mo2 / "mods" / "NPC Merge 2026-11-24").exists())
        self.assertIn(["NPC Merge 2026-11-24"], snaps)
        ids = [s.get("id") for s in driver.specs[0]["steps"] if s.get("id")]
        self.assertIn("ConfirmLoad", ids)
        self.assertIn("BuildButton", ids)

    def test_b2_cleanup_without_all_tasks_completed_and_err_fault_fail_closed(self):
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        appdata = self.base / "localappdata" / "EasyNPC"
        appdata.mkdir(parents=True)
        for idx, bad_log in enumerate([
            "2026-11-24 [INF] Cleanup succeeded, build has ended.\n",
            "2026-11-24 [ERR] Task 'Pack BSA Archive' ended with status \"Faulted\"\n2026-11-24 [INF] Cleanup succeeded, build has ended.\n",
            "2026-11-24 [INF] All tasks completed\n2026-11-24 [ERR] Some tasks failed to complete or cancel\n",
            "2026-11-24 [ERR] Failed to start any new tasks. The build cannot complete.\n",
        ]):
            (self.mo2 / "mods" / "EasyNPC Output").mkdir(exist_ok=True)
            state_path = self.profile / "modops-easynpc-auto.json"
            state_path.unlink(missing_ok=True)
            log_file = appdata / f"Log_20261124_09300{idx}_0000001.txt"
            logs = {}
            hooks = make_hooks(self.clock, logs=logs)
            hooks.launch = lambda exe, args, lf=log_file, bl=bad_log: (
                lf.write_text(bl, encoding="utf-8"),
                logs.__setitem__(str(lf), bl),
                FakeProc(exits_at=5, clock=self.clock),
            )[-1]
            result = ag.autogen_easynpc(
                self.ctx,
                {"enabled": True, "idle_wait_seconds": 0, "local_appdata": str(appdata)},
                hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)
            self.assertEqual("FAILED", result["status"], f"case {idx}: {result}")

    def test_b3_ignores_stale_npc_merge_and_reads_settings_mod_root(self):
        import os
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        stale = self.mo2 / "mods" / "NPC Merge 2026-08-24"
        stale.mkdir(parents=True)
        (stale / "NPC Appearances Merged.esp").write_bytes(b"old")
        (stale / "build_info.json").write_text("{}", encoding="utf-8")
        old_time = time.time() - 3600
        for item in [stale, stale / "NPC Appearances Merged.esp", stale / "build_info.json"]:
            os.utime(item, (old_time, old_time))

        custom_root = self.base / "custom-mods"
        custom_root.mkdir()
        appdata = self.base / "localappdata" / "EasyNPC"
        appdata.mkdir(parents=True)
        (appdata / "Settings.json").write_text(
            json.dumps({"modRootDirectory": str(custom_root)}), encoding="utf-8")
        log_file = appdata / "Log_20261124_100000_0000001.txt"
        logs = {}
        hooks = make_hooks(self.clock, logs=logs)
        hooks.launch = lambda exe, args: (
            log_file.write_text("ok", encoding="utf-8"),
            logs.__setitem__(str(log_file), "2026-11-24 [INF] All tasks completed\n"),
            FakeProc(clock=self.clock),
        )[-1]
        # No fresh output anywhere -> must fail closed and NEVER touch stale owner folder
        fail_res = ag.autogen_easynpc(
            self.ctx, {"enabled": True, "idle_wait_seconds": 0, "local_appdata": str(appdata)},
            hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)
        self.assertEqual("FAILED", fail_res["status"])
        self.assertIn("no fresh output", fail_res["error"])
        self.assertTrue((stale / "NPC Appearances Merged.esp").is_file())

        # Fresh output inside custom modRootDirectory from Settings.json IS collected
        def launch_custom(exe, args):
            log_file.write_text("ok", encoding="utf-8")
            logs[str(log_file)] = "2026-11-24 [INF] All tasks completed\n"
            fresh = custom_root / "NPC Merge 2026-11-24"
            fresh.mkdir()
            make_plugin(fresh / "NPC Appearances Merged.esp", ["Skyrim.esm"], [0x341FE])
            (fresh / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)

        hooks.launch = launch_custom
        ok_res = ag.autogen_easynpc(
            self.ctx, {"enabled": True, "idle_wait_seconds": 0, "local_appdata": str(appdata)},
            hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)
        self.assertEqual("CURRENT", ok_res["status"], ok_res)
        self.assertEqual(make_plugin(self.base / "expected.esp", ["Skyrim.esm"], [0x341FE]).read_bytes(),
                         (self.mo2 / "mods" / "EasyNPC Output" / "NPC Appearances Merged.esp").read_bytes())

    def test_m2_run_gui_tool_waits_for_process_exit_on_success_and_failure(self):
        import subprocess
        import modops_gui_run as gr
        waits = []

        class WaitProc:
            def __init__(self, *, hang=False):
                self.pid = 777
                self.hang = hang
                self._done = False

            def poll(self):
                return 0 if self._done else None

            def wait(self, timeout=None):
                waits.append(timeout)
                if self.hang:
                    raise subprocess.TimeoutExpired("cmd", timeout)
                self._done = True
                return 0

        tool = {"label": "t", "exe": "T.exe", "args": [], "process": "P", "title_regex": "T",
                "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "close"}], "log_path": "log.txt",
                "success_regex": r"Done", "failure_regex": r"FATAL",
                "timeout_seconds": 60, "exit_wait_seconds": 12}
        hooks = make_hooks(self.clock, logs={"log.txt": "Done\n"}, proc=WaitProc())
        res = gr.run_gui_tool(hooks, tool, evidence_path=self.base / "e1.json")
        self.assertEqual("SUCCESS", res["status"])
        self.assertEqual([12], waits)

        waits.clear()
        hooks_hang = make_hooks(self.clock, logs={"log.txt": "Done\n"}, proc=WaitProc(hang=True))
        with self.assertRaisesRegex(gr.AutogenError, "EXIT_TIMEOUT"):
            gr.run_gui_tool(hooks_hang, tool, evidence_path=self.base / "e2.json")
        self.assertEqual([777, 777], hooks_hang.terminated)
        self.assertGreaterEqual(len(waits), 2)

        waits.clear()
        hooks_fail = make_hooks(self.clock, logs={"log.txt": "FATAL\n"}, proc=WaitProc())
        with self.assertRaisesRegex(gr.AutogenError, "GENERATION_FAILURE"):
            gr.run_gui_tool(hooks_fail, tool, evidence_path=self.base / "e3.json")
        self.assertEqual([777], hooks_fail.terminated)
        self.assertEqual([12], waits)


class GrassFingerprintTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (self.game / "Data").mkdir(parents=True, exist_ok=True)
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.ctx.catalogue = self.base / "catalog.json"
        modops.write_json(self.ctx.catalogue, {
            "schema": "modops.catalog.v1",
            "entries": [],
            "grass_generator": {
                "backend": "fasterngio", "version": "1.6",
                "url": "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip",
                "sha256": "a" * 64, "exe_sha256": "b" * 64,
                "output_mod": "Grass Cache", "reject": "cpu", "placement": "vanilla",
                "empty_cells": "write", "seasons": "auto", "worlds": ["all"],
            },
        })
        (self.profile / "modlist.txt").write_text(
            "+ModA\n# This file was automatically generated by Mod Organizer.\n-ModB\n",
            encoding="utf-8", newline="\n")
        (self.profile / "plugins.txt").write_text("*Skyrim.esm\n*ModA.esp\n", encoding="utf-8", newline="\n")
        (self.profile / "loadorder.txt").write_text("Skyrim.esm\nModA.esp\n", encoding="utf-8", newline="\n")
        (self.mo2 / "mods" / "ModA").mkdir(parents=True)
        (self.mo2 / "mods" / "ModA" / "ModA.esp").write_bytes(b"x")
        (self.ini / "Skyrim.ini").write_text("[General]\nsLanguage=ENGLISH\n", encoding="utf-8", newline="\n")

    def test_mo2_crlf_and_header_comment_rewrite_does_not_change_fingerprint(self):
        cfg = st._grass_config(self.ctx)
        before, _, _ = st._grass_inputs(self.ctx, cfg)
        # Simulate ModOrganizer.exe rewriting modlist/plugins/loadorder with CRLF and moving header comment
        (self.profile / "modlist.txt").write_text(
            "# This file was automatically generated by Mod Organizer.\r\n+ModA\r\n-ModB\r\n",
            encoding="utf-8", newline="")
        (self.profile / "plugins.txt").write_text(
            "# This file was automatically generated by Mod Organizer.\r\n*Skyrim.esm\r\n*ModA.esp\r\n",
            encoding="utf-8", newline="")
        (self.profile / "loadorder.txt").write_text(
            "Skyrim.esm\r\nModA.esp\r\n",
            encoding="utf-8", newline="")
        (self.ini / "Skyrim.ini").write_text(
            "[General]\r\nsLanguage=ENGLISH\r\n",
            encoding="utf-8", newline="")
        after, _, _ = st._grass_inputs(self.ctx, cfg)
        self.assertEqual(before, after)

        # Real plugin change MUST still invalidate the fingerprint
        (self.profile / "plugins.txt").write_text("*Skyrim.esm\r\n", encoding="utf-8", newline="")
        changed, _, _ = st._grass_inputs(self.ctx, cfg)
        self.assertNotEqual(before, changed)

    def test_run29_mo2_dropping_implicit_masters_from_plugins_txt_keeps_the_fingerprint(self):
        cfg = st._grass_config(self.ctx)
        (self.profile / "plugins.txt").write_text(
            "# Generated by Dragon Break Workshop\n*Skyrim.esm\n*Update.esm\n*ModA.esp\n", encoding="utf-8", newline="\n")
        before, _, _ = st._grass_inputs(self.ctx, cfg)
        (self.profile / "plugins.txt").write_text(
            "# This file was automatically generated by Mod Organizer.\r\n*ModA.esp\r\n", encoding="utf-8", newline="")
        after, _, _ = st._grass_inputs(self.ctx, cfg)
        self.assertEqual(before, after)
        (self.profile / "plugins.txt").write_text("ModA.esp\r\n", encoding="utf-8", newline="")  # disabled: real change
        self.assertNotEqual(before, st._grass_inputs(self.ctx, cfg)[0])

    def test_case_fades_loadorder_and_unstarred_rows_are_not_inputs(self):
        cfg = st._grass_config(self.ctx)
        before, _, _ = st._grass_inputs(self.ctx, cfg)
        (self.profile / "modlist.txt").write_text("+moda\n-ModB\n", encoding="utf-8", newline="\n")
        (self.profile / "plugins.txt").write_text("*skyrim.esm\n*moda.esp\nGhost.esp\n", encoding="utf-8", newline="\n")
        (self.profile / "loadorder.txt").write_text("Other.esp\n", encoding="utf-8", newline="\n")
        (self.ini / "Skyrim.ini").write_text(
            "[General]\nsLanguage=ENGLISH\n[Grass]\nfGrassMaxStartFadeDistance=12000\n", encoding="utf-8", newline="\n")
        (self.ini / "SkyrimCustom.ini").write_text("[General]\nsLocalSavePath=x\n", encoding="utf-8", newline="\n")
        now = st._grass_inputs(self.ctx, cfg)
        self.assertEqual(before, now[0])
        (self.ini / "Skyrim.ini").write_text("[General]\nuGridsToLoad=7\n", encoding="utf-8", newline="\n")
        self.assertNotEqual(before, st._grass_inputs(self.ctx, cfg)[0])

    def test_grass_run_restores_profile_files_mo2_rewrites(self):
        original = (self.profile / "modlist.txt").read_bytes()
        with mock.patch.object(st, "_grass_run_mo2", side_effect=lambda *a: (
                    (self.profile / "modlist.txt").write_bytes(b"+moda\n"),
                    (self.profile / "SkyrimCustom.ini").write_bytes(b"x"))):
            st._grass_run(self.ctx, None, [], 1, self.profile)
        self.assertEqual(original, (self.profile / "modlist.txt").read_bytes())
        self.assertFalse((self.profile / "SkyrimCustom.ini").exists())

    def test_grass_run_restore_failure_is_a_safety_error_and_binary_backup_only_files_are_fine(self):
        (self.profile / "loadorder.txt").write_bytes(b"\xff\xfe\x00bad")   # not utf-8: backup-only, never decoded
        with wq.ProfileFile(self.profile / "loadorder.txt"):   # base render is None: no utf-8 decode
            pass
        with mock.patch.object(st, "_grass_run_mo2", return_value=""), mock.patch(
                "modops_worldqa.restore_stale", side_effect=OSError("locked")):
            with self.assertRaises(st.GrassSafetyError):
                st._grass_run(self.ctx, None, [], 1, self.profile)
        (self.profile / "SkyrimCustom.ini.modops-worldqa-absent").write_bytes(b"")
        (self.profile / "SkyrimCustom.ini").write_bytes(b"x")
        self.assertIn("SkyrimCustom.ini", wq.restore_stale_overrides(self.profile))
        self.assertFalse((self.profile / "SkyrimCustom.ini").exists())

    def test_grass_ini_identity_is_values_not_formatting(self):
        ini = self.ini / "Skyrim.ini"
        ini.write_bytes(b"[General]\nsLanguage = ENGLISH\n;c\n\n[Grass]\nbAllowLoadGrass=0\n")
        base = st._grass_text_sha256(ini, ini=True)
        ini.write_bytes(b"[Grass]\r\nbAllowLoadGrass=0\r\n[General]\r\nsLanguage=ENGLISH\r\n")
        self.assertEqual(base, st._grass_text_sha256(ini, ini=True))
        ini.write_bytes(b"[General]\nsLanguage=ENGLISH\n[Grass]\nbAllowLoadGrass=1\n")
        self.assertNotEqual(base, st._grass_text_sha256(ini, ini=True))

    def test_m1_raw_byte_hashing_and_star_rows_preserved(self):
        ini = self.ini / "Skyrim.ini"
        ini.write_bytes(b"[General]\nsName=caf\xe9\r\n")
        h_e9 = st._grass_text_sha256(ini)
        ini.write_bytes(b"[General]\nsName=caf\xe9\n")
        self.assertEqual(h_e9, st._grass_text_sha256(ini))
        ini.write_bytes(b"[General]\nsName=caf\xe8\n")
        self.assertNotEqual(h_e9, st._grass_text_sha256(ini))

        self.assertIn("[added +DynDOLOD Output - E115]", st._grass_modlist_diff(
            [b"+ModA"], [b"+ModA", b"+DynDOLOD Output - E115"]))

    def test_grass_precache_succeeds_when_mo2_normalizes_profile_files(self):
        (self.mo2 / "mods" / "NGIO").mkdir(parents=True)
        gc_dir = self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins"
        gc_dir.mkdir(parents=True)
        (gc_dir / "GrassControl.ini").write_text("[GrassConfig]\nUse-grass-cache = true\n", encoding="utf-8")

        def fake_tool(ctx, config, dest):
            dest.mkdir(parents=True, exist_ok=True)
            exe = dest / "FasterNGIO.exe"
            exe.write_bytes(b"exe")
            return exe

        def fake_run(ctx, exe, args, timeout_seconds, run):
            # Simulate ModOrganizer.exe normalizing CRLF + header comment on launch
            (self.profile / "modlist.txt").write_text(
                "# This file was automatically generated by Mod Organizer.\r\n+ModA\r\n-ModB\r\n",
                encoding="utf-8", newline="")
            (self.profile / "plugins.txt").write_text(
                "*Skyrim.esm\r\n*ModA.esp\r\n", encoding="utf-8", newline="")
            (self.profile / "loadorder.txt").write_text(
                "Skyrim.esm\r\nModA.esp\r\n", encoding="utf-8", newline="")
            out_dir = Path(args[args.index("--out") + 1])
            (out_dir / "Tamrielx0y0.cgid").write_bytes(b"CGID1234")
            return (
                "1 worldspace(s) with LAND records\n"
                "world Tamriel (0000003C): 1 cell(s) -> ok\n"
                "all 1 worldspace(s): wrote 1 file(s), skipped 0, empty 0, failed 0, ok\n"
            )

        with mock.patch.object(st, "_grass_idle"), \
                mock.patch.object(st, "_grass_tool", side_effect=fake_tool), \
                mock.patch.object(st, "_grass_run", side_effect=fake_run), \
                mock.patch.object(st, "await_helpers_exit"):
            result = st.grass_precache(self.ctx, execute=True, timeout_seconds=60)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(1, result["cgid_count"])

    def test_run30_changed_inputs_are_named_even_outside_file_maps(self):
        (self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins").mkdir(parents=True)
        (self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins" / "GrassControl.ini").write_text(
            "[GrassConfig]\nUse-grass-cache = true\n", encoding="utf-8")

        def fake_tool(ctx, config, dest):
            dest.mkdir(parents=True, exist_ok=True)
            return dest / "FasterNGIO.exe"

        def fake_run(ctx, exe, args, timeout_seconds, run):
            (self.profile / "modlist.txt").write_text("-ModA\n", encoding="utf-8")  # real change
            return "all 0 worldspace(s): wrote 0 file(s), skipped 0, empty 0, failed 0, ok\n"

        with mock.patch.object(st, "_grass_idle"), \
                mock.patch.object(st, "_grass_tool", side_effect=fake_tool), \
                mock.patch.object(st, "_grass_run", side_effect=fake_run), \
                mock.patch.object(st, "_grass_completion", return_value={"files": {}}), \
                mock.patch.object(st, "await_helpers_exit"):
            with self.assertRaisesRegex(ValueError, r"changed: .*mods"):
                st.grass_precache(self.ctx, execute=True, timeout_seconds=60)


class HimboDetectionTests(FakeMO2, unittest.TestCase):
    BODY = {
        "enabled": True, "merge_missing": True, "trimorphs": True,
        "tool_mod": "BodySlide Tool", "tool_sha256": "0" * 64,
        "source_mods": ["CBBE", "Winged Hussar"],
        "preset": "CBBE Curvy", "groups": ["CBBE 3BA - Welkynar Hussar"],
        "output_mod": "BodySlide Output",
    }

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        for mod in ("CBBE", "Winged Hussar", "HIMBO"):
            (self.mo2 / "mods" / mod / "CalienteTools" / "BodySlide").mkdir(parents=True)
        (self.mo2 / "mods" / "BodySlide Tool" / "CalienteTools" / "BodySlide").mkdir(parents=True)

    def test_finds_himbo_presets_and_sets_outside_cbbe_source_mods(self):
        himbo_bs = self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide"
        (himbo_bs / "SliderPresets").mkdir()
        (himbo_bs / "SliderGroups").mkdir()
        (himbo_bs / "SliderSets").mkdir()
        (himbo_bs / "SliderPresets" / "HIMBO.xml").write_text(
            "<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>", encoding="utf-8")
        (himbo_bs / "SliderGroups" / "HIMBO Core.xml").write_text(
            "<SliderGroups><Group name='HIMBO Body for SOS'/></SliderGroups>", encoding="utf-8")
        (himbo_bs / "SliderSets" / "HIMBO.osp").write_text(
            "<SliderSetInfo><SliderSet name='HIMBO Body - SOS'/></SliderSetInfo>", encoding="utf-8")

        wh_bs = self.mo2 / "mods" / "Winged Hussar" / "CalienteTools" / "BodySlide"
        (wh_bs / "SliderGroups").mkdir()
        (wh_bs / "SliderSets").mkdir()
        (wh_bs / "SliderGroups" / "HIMBO KSA - KSWS04.xml").write_text(
            "<SliderGroups>"
            "<Group name='CBBE 3BA - Welkynar Hussar'/>"
            "<Group name='CBBE 3BA KSA - Welkynar Hussar'/>"
            "<Group name='HIMBO KSA - Welkynar Hussar'/>"
            "</SliderGroups>", encoding="utf-8")
        (wh_bs / "SliderSets" / "HIMBO KSA - KSWS04.osp").write_text(
            "<SliderSetInfo><SliderSet name='HIMBO KSA - Body - Welkynar Hussar'/></SliderSetInfo>",
            encoding="utf-8")
        (self.mo2 / "mods" / "HIMBO Physics Addon" / "CalienteTools" / "BodySlide" / "SliderGroups").mkdir(parents=True)
        (self.mo2 / "mods" / "HIMBO Physics Addon" / "CalienteTools" / "BodySlide" / "SliderGroups" / "HIMBO Core Physics.xml").write_text(
            "<SliderGroups><Group name='HIMBO Body for SOS Phys (SMP)'/></SliderGroups>", encoding="utf-8")
        # modlist.txt is highest-priority-first: Physics Addon overrides HIMBO
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Winged Hussar\n+HIMBO Physics Addon\n+HIMBO\n+CBBE\n", encoding="utf-8")

        seen = {}

        def fake_bs(ctx, config, **kw):
            seen["config"] = config
            return {"status": "GENERATED", "added_count": 1, "mesh_count": 2}

        result = ag.run_himbo(
            self.ctx, self.BODY,
            {"enabled": True, "ksa_only": True, "preset_preferences": ["HIMBO Default"]},
            run_bodyslide=fake_bs)
        self.assertEqual("GENERATED", result["status"])
        self.assertEqual("HIMBO Default", seen["config"]["preset"])
        # Lowest-priority-first: HIMBO before HIMBO Physics Addon
        self.assertLess(
            seen["config"]["source_mods"].index("HIMBO"),
            seen["config"]["source_mods"].index("HIMBO Physics Addon"),
        )
        # Only HIMBO+KSA groups, never non-HIMBO KSA or non-KSA male body groups
        self.assertEqual(["HIMBO KSA - Welkynar Hussar"], seen["config"]["groups"])

    def test_no_ksa_sets_records_not_applicable_instead_of_unverified(self):
        himbo_bs = self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide"
        (himbo_bs / "SliderPresets").mkdir()
        (himbo_bs / "SliderGroups").mkdir()
        (himbo_bs / "SliderSets").mkdir()
        (himbo_bs / "SliderPresets" / "HIMBO.xml").write_text(
            "<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>", encoding="utf-8")
        (himbo_bs / "SliderGroups" / "HIMBO Core.xml").write_text(
            "<SliderGroups><Group name='HIMBO'/><Group name='HIMBO Body for SOS'/></SliderGroups>",
            encoding="utf-8")
        (himbo_bs / "SliderSets" / "HIMBO.osp").write_text(
            "<SliderSetInfo><SliderSet name='HIMBO Body - SOS'/></SliderSetInfo>", encoding="utf-8")
        (self.ctx.profile_dir / "modlist.txt").write_text("+CBBE\n+HIMBO\n", encoding="utf-8")

        result = ag.run_himbo(
            self.ctx, self.BODY,
            {"enabled": True, "ksa_only": True, "preset_preferences": ["HIMBO Default"]},
            run_bodyslide=lambda *a, **k: self.fail("should not invoke BodySlide"))
        self.assertEqual("NOT_APPLICABLE", result["status"])
        self.assertIn("no KSA groups", result["reason"])


class UiaScriptVariableTests(unittest.TestCase):
    def test_drive_window_script_avoids_automatic_matches_variable(self):
        import re
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIsNone(re.search(r"(?i)\$matches\b", text))


if __name__ == "__main__":
    unittest.main()
