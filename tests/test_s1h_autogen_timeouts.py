"""S1-H1 (T4): a hung EasyNPC or HIMBO generator returns inside its time budget with FAILED evidence.

Nothing starts a process: clocks, processes, logs and BodySlide runs are fakes. A hang is
modelled as a process that never exits and a log that never completes, or as a subprocess
that reaches its own timeout.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeMO2  # noqa: E402
from test_t35_no_manual import FakeClock, FakeProc, make_hooks  # noqa: E402

import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_build_pipeline as bp  # noqa: E402
import modops_easynpc_check as chk  # noqa: E402

COMPLETE_LOG = "2026-11-24 [INF] All tasks completed\n"
MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm"]


class HungProc(FakeProc):
    """A Popen-like process that never exits; wait() honours its timeout like subprocess does."""

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("EasyNPC.exe", timeout)


class EasyNpcHangTests(FakeMO2, unittest.TestCase):
    SPEC = {"enabled": True, "idle_wait_seconds": 0, "timeout_seconds": 60,
            "ui_timeout_seconds": 5}

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"x")
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        self.appdata = self.base / "localappdata" / "EasyNPC"
        self.appdata.mkdir(parents=True)
        self.clock = FakeClock()

    def hooks(self, *, log_text, proc):
        hooks = make_hooks(self.clock)
        hooks.launch = lambda exe, args: proc
        hooks.read_text = lambda path: log_text
        return hooks

    def run_easynpc(self, hooks):
        spec = dict(self.SPEC, local_appdata=str(self.appdata))
        return ag.autogen_easynpc(self.ctx, spec, hooks,
                                  snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)

    def evidence(self):
        path = self.mo2 / "modops" / "autogen" / "easynpc" / "evidence.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_log_never_completes_returns_within_budget_with_failed_evidence(self):
        proc = HungProc(clock=self.clock)
        hooks = self.hooks(log_text="", proc=proc)
        result = self.run_easynpc(hooks)
        self.assertEqual("FAILED", result["status"], result)
        self.assertTrue(result["error"].startswith("GENERATION_TIMEOUT"), result["error"])
        self.assertLessEqual(self.clock.t, self.SPEC["timeout_seconds"] + 5)
        self.assertEqual([4242], hooks.terminated)
        self.assertEqual("FAILED", self.evidence()["status"])
        self.assertFalse((self.mo2 / "mods" / "EasyNPC Output").exists())
        state = json.loads((self.profile / "modops-easynpc-auto.json").read_text(encoding="utf-8"))
        self.assertEqual("FAILED", state["status"])

    def test_process_never_exits_after_complete_log_is_terminated_as_exit_timeout(self):
        proc = HungProc(clock=self.clock)
        hooks = self.hooks(log_text=COMPLETE_LOG, proc=proc)
        result = self.run_easynpc(hooks)
        self.assertEqual("FAILED", result["status"], result)
        self.assertTrue(result["error"].startswith("EXIT_TIMEOUT"), result["error"])
        self.assertIn(4242, hooks.terminated)
        self.assertEqual("FAILED", self.evidence()["status"])
        self.assertFalse((self.mo2 / "mods" / "EasyNPC Output").exists())

    def test_run_autogen_never_raises_when_easynpc_hangs(self):
        self.ctx.catalogue.write_text(json.dumps({"easynpc_generation": self.SPEC}), encoding="utf-8")
        hooks = self.hooks(log_text="", proc=HungProc(clock=self.clock))
        with mock.patch.object(ag, "default_hooks", return_value=hooks), \
                mock.patch("builtins.print"):
            touched = modops.run_autogen(self.ctx, [], [])
        self.assertFalse(touched)
        report = json.loads((self.profile / "modops-autogen.json").read_text(encoding="utf-8"))
        self.assertEqual("FAILED", report["easynpc"]["status"])
        self.assertTrue(report["easynpc"]["error"].startswith("GENERATION_TIMEOUT"))
        self.assertNotIn("error", report)  # the stage failure is recorded in its own row
        self.assertLessEqual(self.clock.t, self.SPEC["timeout_seconds"] + 5)


class HimboHangTests(FakeMO2, unittest.TestCase):
    """A BodySlide CLI that hangs is stopped by its subprocess timeout; the merge path records it."""

    TIMEOUT = 120
    BODY = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "BodySlide Tool",
            "tool_sha256": hashlib.sha256(b"BodySlide fake").hexdigest(),
            "source_mods": ["CBBE", "HIMBO"], "preset": "HIMBO Default",
            "groups": ["HIMBO - KSA Male Sets"], "output_mod": "BodySlide Output",
            "timeout_seconds": TIMEOUT}

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+HIMBO\n+CBBE\n", encoding="utf-8")
        for mod, group in (("CBBE", "CBBE 3BA - Welkynar Hussar"), ("HIMBO", "HIMBO - KSA Male Sets")):
            bs = self.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
            (bs / "SliderGroups").mkdir(parents=True)
            (bs / "SliderGroups" / (mod + ".xml")).write_text(
                f"<SliderGroups><Group name='{group}'/></SliderGroups>", encoding="utf-8")
        himbo = self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide"
        (himbo / "SliderPresets").mkdir()
        (himbo / "SliderPresets" / "HIMBO.xml").write_text(
            "<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>", encoding="utf-8")
        tool = self.mo2 / "mods" / "BodySlide Tool" / "CalienteTools" / "BodySlide"
        tool.mkdir(parents=True)
        (tool / "BodySlide.exe").write_bytes(b"BodySlide fake")
        (tool / "Config.xml").write_text("<Config></Config>", encoding="utf-8")

    def hanging_runner(self, seen):
        def run(args, **options):
            seen.append(options)
            raise subprocess.TimeoutExpired(args, options["timeout"])
        return run

    def test_hung_bodyslide_returns_within_its_budget_and_never_raises(self):
        seen = []
        himbo = {"enabled": True, "preset_preferences": ["HIMBO Default"]}
        with mock.patch.object(bp, "_idle", return_value=None):
            result = ag.run_himbo(self.ctx, self.BODY, himbo, run_bodyslide=bp.run_bodyslide,
                                  runner=self.hanging_runner(seen))
        self.assertEqual(1, len(seen), "the hung CLI must actually be reached")
        self.assertEqual(self.TIMEOUT, seen[0]["timeout"])
        self.assertEqual("FAILED", result["status"])
        self.assertTrue(result["reason"].startswith("SUBPROCESS_TIMEOUT"), result["reason"])
        self.assertFalse((self.mo2 / "mods" / "BodySlide Output").exists())

    def test_hung_bodyslide_records_failed_evidence(self):
        himbo = {"enabled": True, "preset_preferences": ["HIMBO Default"]}
        with mock.patch.object(bp, "_idle", return_value=None):
            result = ag.run_himbo(self.ctx, self.BODY, himbo, run_bodyslide=bp.run_bodyslide,
                                  runner=self.hanging_runner([]))
        self.assertEqual("FAILED", result["status"])
        self.assertTrue(result["reason"].startswith("SUBPROCESS_TIMEOUT"), result["reason"])
        evidence = json.loads((self.mo2 / "modops" / "bodyslide-merge-failed.json").read_text(encoding="utf-8"))
        self.assertEqual(["FAILED", "SUBPROCESS_TIMEOUT"], [evidence["status"], evidence["reason"]])
        self.assertEqual(self.TIMEOUT, evidence["timeout_seconds"])


if __name__ == "__main__":
    unittest.main()
