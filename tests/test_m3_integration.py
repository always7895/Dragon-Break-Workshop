"""M3 Wave 2 integration: nmm handoff link, fastpath runtime caches, bare-PC seeding and host hooks, B-3/B-6."""
import contextlib, io, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import modops
import modops_bootstrap as boot, modops_elevate as el, modops_fastpath, modops_nexus_api, modops_owner_click
import test_fresh_bootstrap as fresh


class NexusHandoffLinkTests(unittest.TestCase):
    def test_nmm_only_inside_a_click_page_whose_handler_is_this_mo2(self):
        row, seen = {"modid": 52, "fileid": 72}, []
        plain = "https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72"
        self.assertEqual(plain, modops.nexus_link(row))
        write = lambda ctx, entries, **kw: seen.append(modops.nexus_link(row))
        for matches, want in ((False, plain), (True, plain + "&nmm=1")):
            with mock.patch.object(modops_nexus_api, "mo2_handler_matches", return_value=matches), mock.patch.object(modops_owner_click, "write_page_with_state", side_effect=write):
                modops.write_owner_click_page(SimpleNamespace(), [])
            self.assertEqual(want, seen[-1])
            self.assertEqual(plain, modops.nexus_link(row))  # reset once the page is written


class FastpathRuntimeCacheTests(unittest.TestCase):
    def test_skse_quest_caches_written_in_game_never_reach_the_seal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ctx = SimpleNamespace(profile_dir=base / "profile", game=base / "game", mo2=base / "mo2")
            plugins = ctx.mo2 / "overwrite" / "SKSE" / "Plugins"
            plugins.mkdir(parents=True)
            ctx.profile_dir.mkdir()
            for name in ("SmartTalk_QuestCache.json", "Other_questcache.JSON", "Kept.json", "x.log"): (plugins / name).write_text("{}", encoding="utf-8")
            before = {k for k in modops_fastpath.config_watch(ctx) if k.startswith("watch/overwrite/")}
            self.assertEqual({"watch/overwrite/SKSE/Plugins/Kept.json"}, before)
            (plugins / "SmartTalk_QuestCache.json").write_text('{"rewritten": true}', encoding="utf-8")  # a crash mid-run leaves it changed
            self.assertEqual(before, {k for k in modops_fastpath.config_watch(ctx) if k.startswith("watch/overwrite/")})


class BarePcAndHostHookTests(unittest.TestCase):
    def setUp(self): fresh.FreshBootstrapOffline.setUp(self)
    seed_skse = fresh.FreshBootstrapOffline.seed_skse

    def test_unlaunched_game_is_seeded_then_host_hook_recorded(self):
        calls = []
        def seed(**kw):
            calls.append(kw)
            for n in ("Skyrim.ini", "SkyrimPrefs.ini"): (Path(kw["ini_dir"]) / n).parent.mkdir(parents=True, exist_ok=True) or (Path(kw["ini_dir"]) / n).write_text("[General]\n", encoding="utf-8")
            return {"verdict": "SEEDED"}
        self.ops.registry_path, self.ops.seed_first_launch, self.ops.provision_host = None, seed, lambda b: {"elevation": "ALREADY_COMPLIANT", "seen": b.game == self.game.resolve()}
        with contextlib.redirect_stdout(io.StringIO()): rec = boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke").prepare()
        self.assertEqual((1, str(self.library.resolve()), "PROVISIONED"), (len(calls), calls[0]["library"], rec["status"]))
        self.assertEqual(({"verdict": "SEEDED"}, {"elevation": "ALREADY_COMPLIANT", "seen": True}), (rec["first_launch"], rec["host"]))

    def test_blocked_seed_keeps_the_owner_refusal(self):
        self.ops.registry_path, self.ops.seed_first_launch = None, lambda **kw: {"verdict": "BLOCKED_UNINSTALLED"}
        with self.assertRaisesRegex(boot.BootstrapError, "never been started"): boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke").prepare()


class HostChecksTests(unittest.TestCase):
    def test_onedrive_is_a_path_component_not_a_substring(self):
        def kfm(docs):
            out = boot.preflight(steam_roots=[], mo2_root=r"C:\Games\NotOneDrive\MO2", tier=1000, flags={"documents_path": docs}, read_text={}.get,
                                 is_file=lambda p: False, file_version=lambda e: None, free_gb=lambda d: 999)
            return next(c["status"] for c in out["checks"] if c["check"] == "onedrive_kfm")
        self.assertEqual(("PASS", "FAIL"), (kfm(r"C:\Games\NotOneDrive\Docs"), kfm(r"C:\Users\p\OneDrive\Documents")))

    def test_cache_root_excluded_only_with_its_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(el._cache_excluded(tmp))
            Path(tmp, "dbw-cache-index.json").write_text("{}", encoding="utf-8")
            self.assertEqual(tmp, el._cache_excluded(tmp))
            self.assertIsNone(el._cache_excluded(None))


if __name__ == "__main__":
    unittest.main()
