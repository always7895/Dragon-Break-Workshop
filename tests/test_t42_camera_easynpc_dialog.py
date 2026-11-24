"""T42: camera yaw and recheck for every judged group, repair-aware EasyNPC input, TaskDialog probe."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import test_t37_regress as _t37  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_uia as uia  # noqa: E402
import modops_worldqa as wq  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "t41-texgen-ui-tree.json"


class CameraSpotAndRecheckTests(unittest.TestCase):
    def test_spot_yaw_is_east_again_after_t43(self):
        # T42 faced west and put the camera inside a pine (six groups failed); T43 restored pi/2.
        self.assertAlmostEqual(3.141592653589793 / 2, wq.QA_SPOT["yaw"], places=5)
        source = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertIn("kSpotYaw = 1.5707964f;", source)

    def test_every_judged_group_has_a_recheck_frame(self):
        self.assertEqual(set(wq.CAMERA_JUDGED_GROUPS), set(wq.CAMERA_RECHECK_GROUPS))
        for name in ("third_person", "jump_sprint", "draw_sword", "flames", "block"):
            self.assertIn(name, wq.CAMERA_RECHECK_GROUPS)

    def test_each_recheck_replaces_pins_and_recaptures(self):
        case = _t37.CameraFramingActionTests()
        result, _sender, bridge = case.run_zoom()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for group in result["groups"]:
            if group["name"] in wq.CAMERA_JUDGED_GROUPS:
                self.assertIn("-recheck", group["camera_extra_screenshot"]["path"], group["name"])
                self.assertNotIn("camera_extra_error", group, group["name"])
        extra = len([g for g in result["groups"] if g["name"] in wq.CAMERA_RECHECK_GROUPS])
        self.assertEqual(len(result["groups"]) + extra, bridge.calls.count("spot"))


class EasyNpcFingerprintTests(unittest.TestCase):
    def setup(self, tmp, repair_bytes=None):
        mo2 = Path(tmp) / "MO2"
        profile = mo2 / "profiles" / "P"
        profile.mkdir(parents=True)
        lines = ["+Base"]
        (mo2 / "mods" / "Base").mkdir(parents=True)
        (mo2 / "mods" / "Base" / "a.esp").write_bytes(b"aaaa")
        if repair_bytes is not None:
            from modops_lstring import OVERLAY_MOD
            lines.append("+" + OVERLAY_MOD)
            (mo2 / "mods" / OVERLAY_MOD).mkdir(parents=True)
            (mo2 / "mods" / OVERLAY_MOD / "fixed.esp").write_bytes(repair_bytes)
        (profile / "modlist.txt").write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
        return type("Ctx", (), {"mo2": mo2, "profile_dir": profile})()

    def test_without_repair_the_fingerprint_is_the_plugin_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = self.setup(tmp)
            self.assertEqual(ag.plugin_fingerprint(ctx, skip=lambda n: False), ag.easynpc_fingerprint(ctx))
            self.assertEqual([], ag.lstring_repair_rows(ctx))

    def test_a_repair_changes_the_fingerprint_once_and_content_matters(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = ag.easynpc_fingerprint(self.setup(tmp + "/a"))
            repaired = ag.easynpc_fingerprint(self.setup(tmp + "/b", b"1111"))
            same_size = ag.easynpc_fingerprint(self.setup(tmp + "/c", b"2222"))
            again = ag.easynpc_fingerprint(self.setup(tmp + "/d", b"1111"))
        self.assertNotEqual(plain, repaired)
        self.assertNotEqual(repaired, same_size)
        self.assertEqual(repaired, again)

    def test_go_repairs_lstrings_before_the_generators(self):
        text = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        marker = '        print("[generate] Pandora, PGPatcher, prebuilt LOD outputs")'
        before = text.split(marker)[0]
        self.assertIn("go_lstring_repair(ctx)", before.rsplit("def ", 1)[1])
        self.assertIn("generated_changed=generate(ctx,entries)", text.split(marker)[1][:80])

    def test_t38_gate_is_kept(self):
        text = (ROOT / "tools/modops_autogen.py").read_text(encoding="utf-8")
        self.assertIn("REJECTED_STATES", text)
        self.assertIn('"status": "REJECTED", "fingerprint": fingerprint', text)


class TaskDialogProbeTests(unittest.TestCase):
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_fixture_dialog_text_has_instruction_content_and_buttons(self):
        text = uia.task_dialog_text(self.rows)
        self.assertTrue(text.startswith("TexGen: Found stitched object LOD textures"))
        self.assertIn("https://dyndolod.info/Messages/TexGen-Output", text)
        self.assertIn("recommended to uninstall all stitched object LOD textures", text)
        self.assertIn("[buttons: Ignore, Exit TexGen", text)

    def test_no_task_dialog_gives_empty_text(self):
        self.assertEqual("", uia.task_dialog_text([r for r in self.rows if r.get("class") != "#32770"]))
        self.assertEqual("", uia.task_dialog_text(None))

    def test_probe_returns_the_formatted_text_for_a_32770_step(self):
        step = {"op": "dialog", "ok": False, "error": "tool dialog: #32770", "dialog_rows": self.rows}
        driver = uia.UiaPowerShell.__new__(uia.UiaPowerShell)
        driver.run = lambda spec: {"ok": False, "steps": [step]}
        text = driver.dialog({"process": "TexGen"})
        self.assertTrue(text.startswith("tool dialog: TexGen: Found stitched object LOD textures"))
        self.assertIn("Exit TexGen", text)

    def test_script_scans_owned_32770_windows_without_clicking(self):
        script = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn("Get-TaskDialogRows", script)
        self.assertIn('"#32770"', script)
        body = script.split("function Get-TaskDialogRows")[1].split("function Use-Pattern")[0]
        self.assertNotIn("Invoke", body)


if __name__ == "__main__":
    unittest.main()
