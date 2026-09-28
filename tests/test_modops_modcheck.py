import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import make_mo2, modops, run  # noqa: E402

DAY = 86400.0
NOW = 1_790_000_000.0  # 2026-09-21


def nexus(mod=None, files=None, reqs=()):
    """A fake nexus_query answer for mod-check."""
    base = {"modId": 100, "name": "Test Mod", "version": "2.0", "author": "a", "summary": "", "category": "Visuals and Graphics",
            "status": "published", "adultContent": False, "updatedAt": "2026-09-01T00:00:00Z",
            "modRequirements": {"nexusRequirements": {"nodes": list(reqs)}}}
    return {"mod": dict(base, **(mod or {})),
            "modFiles": files if files is not None else [{"fileId": 7, "name": "Test Mod", "version": "2.0", "category": "MAIN", "date": 10}]}


class ModCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mo2 = make_mo2(self.tmp.name, mods={"Req 1.0": {"a.txt": "a"}, "Off 1.0": {"b.txt": "b"}},
                            meta={"Req 1.0": {"modid": "200"}, "Off 1.0": {"modid": "300"}},
                            profiles={"QA": {"modlist": "+Req 1.0\r\n-Off 1.0\r\n"}})
        self.game = Path(self.tmp.name, "Game")
        (self.game / "Data").mkdir(parents=True)

    def check(self, answer, rules=None, skse=True, requirement_files=None):
        if skse:
            (self.game / "skse64_loader.exe").write_bytes(b"")

        def query(q, v=None):  # the mod itself, or the files of one missing requirement
            if q.lstrip().startswith("query($id: ID!) { modFiles"):
                return {"modFiles": (requirement_files or {}).get(int(v["id"]), [])}
            return answer

        with mock.patch.object(modops, "nexus_query", query), mock.patch.object(modops, "GAME_DATA", str(self.game / "Data")):
            return modops.mod_check(self.mo2, "QA", 100, rules or {"keep_disabled": []}, now=NOW)

    def codes(self, result):
        return {r["code"]: r["level"] for r in result["reasons"]}

    def test_a_clean_mod_is_ok_and_listed_for_the_qa_profile(self):
        r = self.check(nexus(reqs=[{"modId": 200, "modName": "Req", "url": "", "notes": "", "externalRequirement": False}]))
        self.assertEqual((r["verdict"], r["recommendation"]), ("OK", "install_qa"))
        self.assertEqual(r["list"], [{"name": "Test Mod", "version": "2.0", "mod_id": 100, "file_id": 7}])
        self.assertEqual(self.codes(r), {"REQUIREMENT_OK": "info"})

    def test_missing_requirements_come_first_and_nothing_is_listed(self):
        reqs = [{"modId": 300, "modName": "Off", "externalRequirement": False}, {"modId": 400, "modName": "Gone", "externalRequirement": False},
                {"modId": 500, "modName": "Also gone", "externalRequirement": False}]
        # Review 2026-09-28: bundling requirements could not guarantee FOMOD order or their own requirements, so each missing
        # requirement is checked and installed first, and the mod gets no download list until then.
        r = self.check(nexus(reqs=reqs))
        self.assertEqual((r["verdict"], r["recommendation"], r["missing_requirement_ids"], r["list"]), ("CAUTION", "requirements_first", [400, 500], []))
        self.assertEqual(self.codes(r)["REQUIREMENT_DISABLED"], "caution")

    def test_skse_is_found_in_the_game_folder_and_skse_mods_are_not_mistaken_for_it(self):
        reqs = [{"modId": 30379, "modName": "Skyrim Script Extender (SKSE64)", "externalRequirement": False},
                {"modId": 600, "modName": "SKSE Menu Framework", "externalRequirement": False}]
        r = self.check(nexus(reqs=reqs))
        states = {q["name"]: q["state"] for q in r["requirements"]}
        self.assertEqual(states, {"Skyrim Script Extender (SKSE64)": "present", "SKSE Menu Framework": "missing"})
        (self.game / "skse64_loader.exe").unlink()
        r = self.check(nexus(reqs=reqs[:1]), skse=False)
        self.assertEqual({q["name"]: q["state"] for q in r["requirements"]}, {"Skyrim Script Extender (SKSE64)": "external"})
        self.assertEqual(self.codes(r)["REQUIREMENT_EXTERNAL"], "caution")

    def test_rules_unpublished_mods_and_missing_files_block(self):
        rules = {"keep_disabled": [{"mod_glob": "Test Mod*", "reason": "owner said no"}]}
        self.assertEqual(self.check(nexus(), rules)["verdict"], "BLOCKED")
        self.assertEqual(self.check(nexus(mod={"status": "hidden"}))["recommendation"], "none")
        blocked = self.check(nexus(files=[]))
        self.assertEqual((blocked["verdict"], blocked["list"]), ("BLOCKED", []))

    def test_an_installed_mod_is_an_update_and_a_category_can_ask_for_a_trial(self):
        with mock.patch.object(modops, "installed_by_nexus_id", lambda mo2, profile: {100: [("Test Mod 1.0", True)]}):
            r = self.check(nexus())
        self.assertEqual((r["recommendation"], r["list"]), ("update", []))
        # installed in the instance but not active in this profile: enable it, it is no update (review 2026-09-28)
        with mock.patch.object(modops, "installed_by_nexus_id", lambda mo2, profile: {100: [("Test Mod 1.0", False)]}):
            r = self.check(nexus())
        self.assertEqual((r["recommendation"], r["installed_as"], r["list"]), ("enable_in_profile", ["Test Mod 1.0"], []))
        # unresolved requirements come first, before enabling or installing (review 2026-09-28)
        disabled_req = [{"modId": 300, "modName": "Off", "externalRequirement": False}]
        with mock.patch.object(modops, "installed_by_nexus_id", lambda mo2, profile: {100: [("Test Mod 1.0", False)], 300: [("Off 1.0", False)]}):
            r = self.check(nexus(reqs=disabled_req))
        self.assertEqual((r["recommendation"], r["disabled_requirement_ids"], r["list"]), ("requirements_first", [300], []))
        r = self.check(nexus(reqs=disabled_req))  # the mod absent, its requirement installed but disabled in QA
        self.assertEqual((r["recommendation"], r["list"]), ("requirements_first", []))
        r = self.check(nexus(mod={"category": "Combat"}))
        self.assertEqual((r["verdict"], r["recommendation"], len(r["list"])), ("OK", "trial_profile", 1))

    def test_skse_mods_without_a_1_7_note_or_long_unchanged_are_cautions(self):
        old = nexus(mod={"name": "Some SKSE Plugin", "updatedAt": "2021-01-01T00:00:00Z"})
        self.assertEqual({c for c, lvl in self.codes(self.check(old)).items() if lvl == "caution"}, {"NO_RUNTIME_NOTE", "STALE"})
        noted = nexus(mod={"name": "Some SKSE Plugin"}, files=[{"fileId": 8, "name": "Plugin 1.7.104", "version": "3", "category": "MAIN", "date": 1}])
        self.assertEqual(self.check(noted)["verdict"], "OK")

    def test_command_accepts_a_url_and_writes_the_list(self):
        out = Path(self.tmp.name, "list.json")
        with mock.patch.object(modops, "nexus_query", lambda q, v=None: nexus()), mock.patch.object(modops, "GAME_DATA", str(self.game / "Data")), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            code = run(["--mo2", str(self.mo2), "mod-check", "https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files",
                        "--profile", "QA", "--list-out", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("VERDICT OK", printed.getvalue())
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))[0]["file_id"], 7)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(run(["--mo2", str(self.mo2), "mod-check", "not a mod", "--profile", "QA"]), 0)


if __name__ == "__main__":
    unittest.main()
