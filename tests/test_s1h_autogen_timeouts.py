"""S1-H1 (T4): a hung EasyNPC or HIMBO generator returns inside its time budget with FAILED evidence."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeClock, FakeEasyNpc, FakeMO2, FakeProc, make_hooks, put  # noqa: E402
import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_build_pipeline as bp  # noqa: E402

COMPLETE_LOG = "2026-11-24 [INF] All tasks completed\n"

class HungProc(FakeProc):
    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("EasyNPC.exe", timeout)

class EasyNpcHangTests(FakeEasyNpc, unittest.TestCase):
    SPEC = {"enabled": True, "idle_wait_seconds": 0, "timeout_seconds": 60, "ui_timeout_seconds": 5}
    def hooks(self, log_text):
        h = make_hooks(self.clock)
        h.launch, h.read_text = (lambda exe, args: HungProc(clock=self.clock)), (lambda path: log_text)
        return h

    def test_hang_timeouts_and_run_autogen_safety(self):
        h1 = self.hooks("")
        r1 = self.autogen(h1)
        ev = lambda: json.loads((self.mo2 / "modops/autogen/easynpc/evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(("FAILED", [4242], "FAILED", "FAILED", False),
                         (r1["status"], h1.terminated, ev()["status"],
                          json.loads((self.profile / "modops-easynpc-auto.json").read_text(encoding="utf-8"))["status"],
                          (self.mo2 / "mods/EasyNPC Output").exists()))
        self.assertTrue(r1["error"].startswith("GENERATION_TIMEOUT") and self.clock.t <= self.SPEC["timeout_seconds"] + 5)
        self.clock = FakeClock()
        h2 = self.hooks(COMPLETE_LOG)
        r2 = self.autogen(h2)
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
        put(self.ctx.profile_dir / "modlist.txt", "+HIMBO\n+CBBE\n")
        for mod, grp in (("CBBE", "CBBE 3BA - Welkynar Hussar"), ("HIMBO", "HIMBO - KSA Male Sets")):
            put(self.mo2 / "mods" / mod / "CalienteTools/BodySlide/SliderGroups" / f"{mod}.xml", f"<SliderGroups><Group name='{grp}'/></SliderGroups>")
        put(self.mo2 / "mods/HIMBO/CalienteTools/BodySlide/SliderPresets" / "HIMBO.xml", "<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>")
        tool = self.mo2 / "mods/BodySlide Tool/CalienteTools/BodySlide"
        put(tool / "BodySlide.exe", b"BodySlide fake")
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
