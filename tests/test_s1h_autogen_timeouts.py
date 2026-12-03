"""S1-H1 (T4): a hung EasyNPC or HIMBO generator returns inside its time budget with FAILED evidence."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2  # noqa: E402
from test_t35_no_manual import FakeClock, FakeProc, make_hooks  # noqa: E402
import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_build_pipeline as bp  # noqa: E402

COMPLETE_LOG = "2026-11-24 [INF] All tasks completed\n"

class HungProc(FakeProc):
    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("EasyNPC.exe", timeout)

class EasyNpcHangTests(FakeMO2, unittest.TestCase):
    SPEC = {"enabled": True, "idle_wait_seconds": 0, "timeout_seconds": 60, "ui_timeout_seconds": 5}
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
    def hooks(self, log_text):
        h = make_hooks(self.clock)
        h.launch, h.read_text = (lambda exe, args: HungProc(clock=self.clock)), (lambda path: log_text)
        return h
    def run_easynpc(self, hooks):
        return ag.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks,
                                  snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)

    def test_hang_timeouts_and_run_autogen_safety(self):
        h1 = self.hooks("")
        r1 = self.run_easynpc(h1)
        ev = lambda: json.loads((self.mo2 / "modops/autogen/easynpc/evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(("FAILED", [4242], "FAILED", "FAILED", False),
                         (r1["status"], h1.terminated, ev()["status"],
                          json.loads((self.profile / "modops-easynpc-auto.json").read_text(encoding="utf-8"))["status"],
                          (self.mo2 / "mods/EasyNPC Output").exists()))
        self.assertTrue(r1["error"].startswith("GENERATION_TIMEOUT") and self.clock.t <= self.SPEC["timeout_seconds"] + 5)
        self.clock = FakeClock()
        h2 = self.hooks(COMPLETE_LOG)
        r2 = self.run_easynpc(h2)
        self.assertTrue(r2["status"] == "FAILED" and r2["error"].startswith("EXIT_TIMEOUT") and 4242 in h2.terminated
                        and ev()["status"] == "FAILED" and not (self.mo2 / "mods/EasyNPC Output").exists())
        self.clock = FakeClock()
        self.ctx.catalogue.write_text(json.dumps({"easynpc_generation": self.SPEC}), encoding="utf-8")
        with mock.patch.object(ag, "default_hooks", return_value=self.hooks("")), mock.patch("builtins.print"):
            self.assertFalse(modops.run_autogen(self.ctx, [], []))
        rep = json.loads((self.profile / "modops-autogen.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["easynpc"]["status"] == "FAILED" and rep["easynpc"]["error"].startswith("GENERATION_TIMEOUT")
                        and "error" not in rep and self.clock.t <= self.SPEC["timeout_seconds"] + 5)

class HimboHangTests(FakeMO2, unittest.TestCase):
    TIMEOUT = 120
    BODY = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "BodySlide Tool",
            "tool_sha256": hashlib.sha256(b"BodySlide fake").hexdigest(), "source_mods": ["CBBE", "HIMBO"],
            "preset": "HIMBO Default", "groups": ["HIMBO - KSA Male Sets"], "output_mod": "BodySlide Output", "timeout_seconds": TIMEOUT}
    def test_hung_bodyslide_budget_and_failed_evidence(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+HIMBO\n+CBBE\n", encoding="utf-8")
        for mod, grp in (("CBBE", "CBBE 3BA - Welkynar Hussar"), ("HIMBO", "HIMBO - KSA Male Sets")):
            sg = self.mo2 / "mods" / mod / "CalienteTools/BodySlide/SliderGroups"
            sg.mkdir(parents=True)
            (sg / f"{mod}.xml").write_text(f"<SliderGroups><Group name='{grp}'/></SliderGroups>", encoding="utf-8")
        sp = self.mo2 / "mods/HIMBO/CalienteTools/BodySlide/SliderPresets"
        sp.mkdir()
        (sp / "HIMBO.xml").write_text("<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>", encoding="utf-8")
        tool = self.mo2 / "mods/BodySlide Tool/CalienteTools/BodySlide"
        tool.mkdir(parents=True)
        (tool / "BodySlide.exe").write_bytes(b"BodySlide fake")
        (tool / "Config.xml").write_text("<Config></Config>", encoding="utf-8")
        seen = []
        with mock.patch.object(bp, "_idle", return_value=None):
            res = ag.run_himbo(self.ctx, self.BODY, {"enabled": True, "preset_preferences": ["HIMBO Default"]}, run_bodyslide=bp.run_bodyslide,
                               runner=lambda args, **opt: seen.append(opt) or (_ for _ in ()).throw(subprocess.TimeoutExpired(args, opt["timeout"])))
        ev = json.loads((self.mo2 / "modops/bodyslide-merge-failed.json").read_text(encoding="utf-8"))
        self.assertEqual((1, self.TIMEOUT, "FAILED", False, ["FAILED", "SUBPROCESS_TIMEOUT"], self.TIMEOUT),
                         (len(seen), seen[0]["timeout"], res["status"], (self.mo2 / "mods/BodySlide Output").exists(),
                          [ev["status"], ev["reason"]], ev["timeout_seconds"]))
        self.assertTrue(res["reason"].startswith("SUBPROCESS_TIMEOUT"))

if __name__ == "__main__":
    unittest.main()
