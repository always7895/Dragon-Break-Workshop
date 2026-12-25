import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_owner_click as oc


def _e(name, modid, **kw):
    return {"name": name, "kind": "nexus", "modid": modid, "fileid": modid * 10, "archive": name + ".7z", **kw}


class ClickFilterTests(unittest.TestCase):
    def test_disabled_entries_never_reach_page(self):
        req = [_e("Active Mod", 11), _e("Alternate Start", 272, enabled=False), _e("Smoother Skies", 58250, profile_disabled=True), _e("NoFile Off", 99, fileid=None, enabled=False)]
        opt = [_e("Active 4K", 12), _e("Mead PBR", 145140, enabled=False)]
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=req, optional_4k=opt)
            html = page.read_text(encoding="utf-8")
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        self.assertEqual(sorted(names), ["Active 4K", "Active Mod"])
        self.assertIn("mods/11?", html)
        self.assertIn("mods/12?", html)
        for mid in (272, 58250, 99, 145140):
            self.assertNotIn(f"mods/{mid}?", html)
        self.assertEqual(plan["overall"]["total"], 1)

    def test_disabled_compat_filtered_and_none_inputs(self):
        def c(mid, **kw):
            return {"status": "PENDING_OWNER_CLICK", "nexus_modid": mid, "file_id": mid * 10, "file_name": f"P{mid}.7z", "file_check": "MATCH", "patch_plugins": [f"P{mid}.esp"], **kw}
        compat = [c(700), c(701, enabled=False), c(702, profile_disabled=True), c(703, enabled=False, status="MASTERLIST_URL_ONLY")]
        self.assertFalse(oc.compat_download_ok(compat[1]))
        self.assertFalse(oc.compat_download_ok(compat[2]))
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=[_e("Active Mod", 11)], optional_4k=None, compat_candidates=compat)
            html = page.read_text(encoding="utf-8")
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        self.assertEqual(sorted(names), ["Active Mod", "P700.esp"])
        self.assertIn("mods/700?", html)
        for mid in (701, 702, 703):
            self.assertNotIn(f"mods/{mid}?", html)
        plan = oc.owner_click_plan(required=None, optional_4k=None, compat_candidates=None, cache_roots=[])
        self.assertEqual(plan["overall"]["total"], 0)

    def test_state_round_trip_drops_disabled_compat(self):
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": m, **kw} for m, kw in ((800, {}), (801, {"enabled": False}), (802, {"profile_disabled": True}))]
        with tempfile.TemporaryDirectory() as tmp:
            oc.save_state(tmp, compat_candidates=[None, "x", 3, *compat])
            self.assertEqual([c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]], [800])
            oc.save_state(tmp, optional_4k=[])  # a later save without compat keeps the filtered list
            self.assertEqual([c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]], [800])


if __name__ == "__main__":
    unittest.main()
