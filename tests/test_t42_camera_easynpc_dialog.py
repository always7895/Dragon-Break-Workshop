"""T42: camera yaw and recheck for every judged group, repair-aware EasyNPC input, TaskDialog probe."""
import json, tempfile, unittest
from pathlib import Path
from fixture import ROOT
import test_t37_regress as _t37
import modops_autogen as ag, modops_uia as uia, modops_worldqa as wq

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "t41-texgen-ui-tree.json"


class CameraAndEasyNpcT42Tests(unittest.TestCase):
    def _ctx(self, tmp, repair_bytes=None):
        mo2, profile = Path(tmp) / "MO2", Path(tmp) / "MO2/profiles/P"
        profile.mkdir(parents=True)
        (mo2 / "mods/Base").mkdir(parents=True)
        (mo2 / "mods/Base/a.esp").write_bytes(b"aaaa")
        lines = ["+Base"]
        if repair_bytes is not None:
            from modops_lstring import OVERLAY_MOD
            lines.append("+" + OVERLAY_MOD)
            (mo2 / "mods" / OVERLAY_MOD).mkdir(parents=True)
            (mo2 / "mods" / OVERLAY_MOD / "fixed.esp").write_bytes(repair_bytes)
        (profile / "modlist.txt").write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
        return type("Ctx", (), {"mo2": mo2, "profile_dir": profile})()

    def test_camera_spot_recheck_easynpc_fingerprint_and_taskdialog_probe(self):
        self.assertAlmostEqual(3.141592653589793 / 2, wq.QA_SPOT["yaw"], places=5)
        self.assertIn("kSpotYaw = 1.5707964f;", (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8"))
        self.assertEqual(set(wq.CAMERA_JUDGED_GROUPS), set(wq.CAMERA_RECHECK_GROUPS))
        self.assertTrue({"third_person", "jump_sprint", "draw_sword", "flames", "block"} <= set(wq.CAMERA_RECHECK_GROUPS))
        res, _, bridge = _t37.CameraFramingActionTests().run_zoom()
        self.assertEqual("PASS", res["status"], res.get("reason"))
        for g in res["groups"]:
            if g["name"] in wq.CAMERA_JUDGED_GROUPS:
                self.assertTrue("-recheck" in g["camera_extra_screenshot"]["path"] and "camera_extra_error" not in g, g["name"])
        self.assertEqual(len(res["groups"]) + sum(g["name"] in wq.CAMERA_RECHECK_GROUPS for g in res["groups"]), bridge.calls.count("spot"))

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp + "/0")
            self.assertEqual((ag.plugin_fingerprint(ctx, skip=lambda n: False), []), (ag.easynpc_fingerprint(ctx), ag.lstring_repair_rows(ctx)))
            plain, rep1 = ag.easynpc_fingerprint(self._ctx(tmp + "/a")), ag.easynpc_fingerprint(self._ctx(tmp + "/b", b"1111"))
            rep2, again = ag.easynpc_fingerprint(self._ctx(tmp + "/c", b"2222")), ag.easynpc_fingerprint(self._ctx(tmp + "/d", b"1111"))
        self.assertTrue(plain != rep1 and rep1 != rep2 and rep1 == again)
        marker = '        print("[generate] Pandora, PGPatcher, prebuilt LOD outputs")'
        before, after = (ROOT / "tools/modops.py").read_text(encoding="utf-8").split(marker)
        self.assertTrue("go_lstring_repair(ctx)" in before.rsplit("def ", 1)[1] and "generated_changed=generate(ctx,entries)" in after[:80])
        ag_txt = (ROOT / "tools/modops_autogen.py").read_text(encoding="utf-8")
        self.assertTrue("REJECTED_STATES" in ag_txt and '"status": "REJECTED", "fingerprint": fingerprint' in ag_txt)

        rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
        txt = uia.task_dialog_text(rows)
        self.assertTrue(txt.startswith("TexGen: Found stitched object LOD textures")
                        and "https://dyndolod.info/Messages/TexGen-Output" in txt
                        and "recommended to uninstall all stitched object LOD textures" in txt
                        and "[buttons: Ignore, Exit TexGen" in txt)
        self.assertEqual(("", ""), (uia.task_dialog_text([r for r in rows if r.get("class") != "#32770"]), uia.task_dialog_text(None)))
        drv = uia.UiaPowerShell.__new__(uia.UiaPowerShell)
        drv.run = lambda spec: {"ok": False, "steps": [{"op": "dialog", "ok": False, "error": "tool dialog: #32770", "dialog_rows": rows}]}
        dtxt = drv.dialog({"process": "TexGen"})
        self.assertTrue(dtxt.startswith("tool dialog: TexGen: Found stitched object LOD textures") and "Exit TexGen" in dtxt)
        script = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertTrue("Get-TaskDialogRows" in script and '"#32770"' in script
                        and "Invoke" not in script.split("function Get-TaskDialogRows")[1].split("function Use-Pattern")[0])


if __name__ == "__main__":
    unittest.main()
