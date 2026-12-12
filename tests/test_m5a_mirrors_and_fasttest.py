"""M5-A: non-Nexus mirror router, live fingerprint caches, --changed test selection and R3 P3 renewal fixes."""
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT, modops
from _helpers import group, plugin_bytes

import modops_sources as src
import modops_size as size
import run_parallel
import test_v141_m4_gaps as m4

SHA = "ab" * 32
REL = {"tag_name": "v7.4.0", "assets": [{"name": "po3_SPID-7.4.0.7z", "digest": "sha256:" + SHA.upper(),
       "browser_download_url": "https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/v7.4.0/po3_SPID-7.4.0.7z"}]}


class DirectMirrors(unittest.TestCase):
    def test_config_schema_slugs_hosts_and_catalogue_coverage(self):
        doc = json.loads((ROOT / "config" / "direct-mirrors.json").read_text(encoding="utf-8"))
        mirrors, closure = src.load_direct_mirrors(), json.loads((ROOT / "config" / "network-closure.json").read_text(encoding="utf-8"))
        self.assertEqual(("modops.direct-mirrors.v1", len(doc["mirrors"])), (doc["schema"], len(mirrors)))  # no row is dropped as invalid
        self.assertGreaterEqual(len(mirrors), 30)
        self.assertEqual(len({m["repo"].casefold() for m in mirrors}), len(mirrors))
        cat = [e for e in json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8-sig"))["entries"] if isinstance(e, dict)]
        for m in mirrors:
            self.assertTrue(src._valid_gh_repo(m["repo"]), m)
            self.assertEqual("auto_direct", src.classify_community_url(f"https://github.com/{m['repo']}", closure)[0], m)
            self.assertNotIn("nexusmods", json.dumps(m).casefold())
            self.assertTrue(any(src._mirror_for(e, [m]) for e in cat), m)  # every mirror names a catalogue mod

    def test_prefers_pinned_mirror_over_nexus_modid(self):
        got = src.resolve_preferred_source({"name": "Spell Perk Item Distributor 7.3.3", "kind": "nexus", "modid": 36869, "fileid": 9}, github_fn=lambda r: REL)
        self.assertEqual(("non_nexus_preferred", "github", "powerof3/Spell-Perk-Item-Distributor", "v7.4.0", SHA, 36869),
                         tuple(got[k] for k in ("source_policy", "kind", "repo", "tag", "sha256", "modid")))
        self.assertTrue(got["url"].startswith("https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/"))
        own = {"name": "X", "kind": "github", "repo": "o/r", "url": "https://github.com/o/r/releases/download/v1/x.7z", "sha256": SHA}
        self.assertEqual(("non_nexus_preferred", SHA), (lambda g: (g["source_policy"], g["sha256"]))(src.resolve_preferred_source(own, github_fn=self.fail)))

    def test_falls_back_to_nexus_and_never_auto_downloads_nexus(self):
        fb = lambda e, **kw: src.resolve_preferred_source(e, **kw)
        nexus = {"name": "Spell Perk Item Distributor", "kind": "nexus", "modid": 36869, "fileid": 9}
        self.assertEqual({"source_policy": "nexus_fallback", "kind": "nexus", "modid": 123, "fileid": 4}, fb({"name": "Unmirrored Mod 1.0", "kind": "nexus", "modid": 123, "fileid": 4}, github_fn=self.fail))
        self.assertEqual(("nexus_fallback", 9), (lambda g: (g["source_policy"], g["fileid"]))(fb(nexus, github_fn=lambda r: {})))  # offline
        unpinned = fb(nexus, github_fn=lambda r: {**REL, "assets": [{**REL["assets"][0], "digest": ""}]})
        offhost = fb(nexus, github_fn=lambda r: {**REL, "assets": [{**REL["assets"][0], "browser_download_url": "https://evil.example/po3_SPID-7.4.0.7z"}]})
        self.assertTrue(all("sha256" not in g and "url" not in g for g in (unpinned, offhost)))  # unverified: click card, never auto
        nx_url = {"name": "N", "kind": "nexus", "modid": 5, "url": "https://www.nexusmods.com/skyrimspecialedition/mods/5?tab=files", "sha256": SHA}
        self.assertEqual("nexus_fallback", fb(nx_url, mirrors=[])["source_policy"])
        self.assertEqual("nexus_fallback", fb(nexus, github_fn=self.fail, prefer_non_nexus=False)["source_policy"])

    def test_name_match_needs_version_tail_and_modid_wins(self):
        ms = [{"name": "Precision", "modid": 72347, "kind": "github", "repo": "ersh1/Precision"}, {"name": "Open Animation Replacer", "modid": None, "kind": "github", "repo": "ersh1/OpenAnimationReplacer"}]
        hit = lambda e: (src._mirror_for(e, ms) or {}).get("repo")
        self.assertEqual(["ersh1/Precision", None, None, "ersh1/OpenAnimationReplacer", None],
                         [hit({"name": "Precision 2.0.6", "modid": 72347}), hit({"name": "Precision Creatures 2.42", "modid": 74887}), hit({"name": "Precision 2.0.6", "modid": 1}),
                          hit({"name": "Open Animation Replacer v3.2.1"}), hit({"name": "Open Animation Replacer - Dialogue Plugin 1.1.0"})])


class UpdatePrefersMirror(FakeMO2, unittest.TestCase):
    def _apply(self, release):
        old = self.entry("Spell Perk Item Distributor 7.3.3", kind="nexus", modid=36869, fileid=4, version="7.3.3", archive="old.7z")
        self.catalog([old])
        self.args.apply, got = True, {}
        change = {"name": old["name"], "source": "nexus", "installed": "7.3.3", "available": "7.3.4", "modid": 36869, "fileid": 5, "file_name": "SPID", "file_version": "7.3.4", "entry": old}
        patches = (("detect_updates", {"return_value": [change]}), ("require_owned_profile", {}), ("file_version", {"return_value": modops.RUNTIME}),
                   ("ensure_7zip", {"return_value": self.base / "7z.exe"}), ("needs_pandora", {"return_value": False}), ("snapshot", {"return_value": self.base / "snap"}),
                   ("acquire", {"side_effect": lambda c, ents, **k: got.update(e=ents[0]) or {ents[0]["name"]: self.base / "in.7z"}}), ("install_one", {}),
                   ("write_profile", {}), ("run_conflicts", {"return_value": ([old], {})}), ("generate", {"return_value": False}), ("localize", {}))
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()) as out:
            for name, kw in patches: stack.enter_context(mock.patch.object(modops, name, **kw))
            stack.enter_context(mock.patch.object(src, "_gh_latest", lambda repo: release))
            self.assertEqual(0, modops.run_update(self.args))
        return got["e"], modops.load_json(self.ctx.catalogue)["entries"][0], out.getvalue()

    def test_update_uses_pinned_mirror_else_nexus(self):
        sent, saved, log = self._apply(REL)
        self.assertEqual(("github", "powerof3/Spell-Perk-Item-Distributor", "v7.4.0", SHA), (sent["kind"], sent["repo"], sent["version"], sent["sha256"]))
        self.assertEqual(("github", SHA), (saved["kind"], saved["sha256"]))
        self.assertIn("verified non-Nexus mirror powerof3/Spell-Perk-Item-Distributor", log)
        for rel in ({}, {**REL, "tag_name": "7.3.0"}):  # offline, or a mirror older than the installed version
            sent, saved, _ = self._apply(rel)
            self.assertEqual(("nexus", 5, "nexus", 5), (sent["kind"], sent["fileid"], saved["kind"], saved["fileid"]))


class LiveFingerprintCaches(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+ModA\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*ModA.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / "Skyrim.ini").write_text("[General]\nsLanguage=ENGLISH\n", encoding="utf-8")
        (mod := self.mo2 / "mods" / "ModA").mkdir(parents=True)
        (mod / "ModA.esp").write_bytes(b"TES4-a")
        (self.mo2 / "overwrite").mkdir(exist_ok=True)

    def edit_config(self, name):  # repo config is read-only here: an edited file shows up as a new content hash
        real = modops.sha256
        (patch := mock.patch.object(modops, "sha256", lambda p: "edited-" + name if Path(p).name == name else real(p))).start()
        self.addCleanup(patch.stop)

    def changes(self):
        mod, prof = self.mo2 / "mods" / "ModA", self.ctx.profile_dir
        def write(p, data):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return {"plugin": lambda: write(mod / "ModA.esp", b"TES4-changed"), "modlist": lambda: write(prof / "modlist.txt", b"+ModA\n+ModB\n"),
                "plugins": lambda: write(prof / "plugins.txt", b"*ModA.esp\n*B.esp\n"), "ini": lambda: write(prof / "Skyrim.ini", b"[General]\nsLanguage=CHINESE\n"),
                "skse_ui": lambda: write(mod / "SKSE" / "Plugins" / "ui.json", b"{}"), "overwrite_plugin": lambda: write(self.mo2 / "overwrite" / "New.esp", b"TES4"),
                **{cfg: (lambda n: lambda: self.edit_config(n))(cfg) for cfg in ("cht-dictionary.json", "final-english-allowlist.json", "modlist-catalog.json")}}

    def test_fingerprint_stable_and_ignores_runtime_writes(self):
        fp = modops.run_input_fingerprint(self.ctx)
        self.assertRegex(fp, r"^[0-9a-f]{64}$")
        for rel in ("ShaderCache/ContentStore/00/x.bin", "MCM/Settings/a.ini", "SKSE/Plugins/x.log", "StorageUtilData/x.json"):
            (p := self.mo2 / "overwrite" / rel).parent.mkdir(parents=True, exist_ok=True)
            p.write_text("runtime", encoding="utf-8")
        self.assertEqual(fp, modops.run_input_fingerprint(self.ctx))
        self.assertIsNone(modops.run_input_fingerprint(SimpleNamespace(profile_dir=self.ctx.profile_dir, game=None, mo2=self.mo2)))

    def test_each_input_change_invalidates(self):
        for name, change in self.changes().items():
            before = modops.run_input_fingerprint(self.ctx)
            change()
            self.assertNotEqual(before, modops.run_input_fingerprint(self.ctx), name)

    def test_finalscan_cache_hit_and_invalidation(self):
        self.ctx.dry, calls = False, []
        clean = {"schema": "modops.finalscan.v1", "ok": True, "counts": {k: 0 for k in modops.FINALSCAN_ZERO}}
        def scan(_ctx):
            calls.append(1)
            return dict(clean)
        with mock.patch("modops_finalscan.verify_final_winners", scan), contextlib.redirect_stdout(io.StringIO()) as out:
            modops.final_english_report(self.ctx)
            modops.final_english_report(self.ctx)
            self.assertEqual((1, True), (len(calls), json.loads((self.ctx.profile_dir / "modops-finalscan.json").read_text(encoding="utf-8"))["cached"]))
            self.assertIn("CURRENT (input fingerprint unchanged)", out.getvalue())
            for n, (name, change) in enumerate(self.changes().items(), start=2):
                change()
                modops.final_english_report(self.ctx)
                self.assertEqual(n, len(calls), name)
            clean["counts"]["raw_keys"] = 1
            (self.ctx.profile_dir / "modops-finalscan.json").unlink()
            modops.final_english_report(self.ctx)
            modops.final_english_report(self.ctx)  # a report with a leak is never reused, even marked ok
            self.assertEqual(n + 2, len(calls))

    def test_newgame_e3_cache_hit_force_and_invalidation(self):
        self.ctx.dry, self.ctx._go_report = False, {"mode": "VERIFY"}
        ev = self.ctx.profile_dir / "modops-newgame-e3.json"
        modops.write_json(ev, {"status": "PASS", "cosave": {"status": "PASS"}, "input_fingerprint": modops.run_input_fingerprint(self.ctx)})
        no_launch = lambda *_a, **_k: self.fail("E3 must not relaunch on an unchanged fingerprint")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual("PASS", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            self.assertIn("[newgame] E3 CURRENT (input fingerprint unchanged)", out.getvalue())
            self.assertTrue(json.loads(ev.read_text(encoding="utf-8"))["cached"])
            self.ctx.force_e3 = True  # forced: the cycle runs again (and here stops at the missing Alternate Perspective)
            self.assertEqual("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            self.ctx.force_e3 = False
            modops.write_json(ev, {"status": "PASS", "input_fingerprint": modops.run_input_fingerprint(self.ctx)})
            (self.ctx.profile_dir / "plugins.txt").write_text("*ModA.esp\n*Other.esp\n", encoding="utf-8")
            self.assertEqual("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            modops.write_json(ev, {"status": "FAIL", "input_fingerprint": modops.run_input_fingerprint(self.ctx)})
            self.assertEqual("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])


@unittest.skipUnless(shutil.which("git"), "git not on PATH")
class ChangedSelection(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="m5a-changed-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        files = {"tools/modops.py": "import modops_shared\n", "tools/modops_shared.py": "", "tools/modops_a.py": "CFG = 'mirror-x.json'\n",
                 "tools/modops_b.py": "import modops_a\ndef f():\n    import modops_c\n", "tools/modops_c.py": "", "config/mirror-x.json": "{}", "config/orphan.json": "{}",
                 "tests/fixture.py": "", "tests/test_a.py": "import modops_a\n", "tests/test_b.py": "import modops_b\n",
                 "tests/test_c.py": "from unittest import mock\nP = mock.patch('modops_c.x')\n", "tests/test_d.py": "import unittest\n"}
        for rel, text in files.items():
            (p := self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "core.autocrlf=false", *a], cwd=self.root, check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "base")

    def pick(self, *edits):
        for rel in edits:
            with (self.root / rel).open("a", encoding="utf-8") as fh: fh.write("# edit\n")
        return run_parallel.changed_modules(self.root / "tests")

    def test_targeted_selection_and_full_fallbacks(self):
        self.assertEqual(([], "0 changed file(s) against HEAD: 0 impacted test module(s)"), self.pick())
        self.assertEqual(["test_a", "test_b"], self.pick("tools/modops_a.py")[0])  # module-level importers follow; test_c's lazy import does not
        (self.root / "tests" / "test_new.py").write_text("import modops_c\n", encoding="utf-8")
        self.assertEqual(["test_a", "test_b", "test_c", "test_new"], self.pick("tools/modops_c.py")[0])  # untracked tests and mock.patch strings count
        for rel, why in (("config/orphan.json", "no direct reader"), ("tools/modops_shared.py", "modops_shared.py changed"), ("tests/fixture.py", "fixture.py changed")):
            mods, reason = self.pick(rel)
            self.assertIsNone(mods)
            self.assertIn(why, reason)
        self.assertEqual((None, True), (lambda r: (r[0], "failed" in r[1]))(run_parallel.changed_modules(self.root / "tests", "no-such-ref")))

    def test_config_change_selects_readers(self):
        self.assertEqual(["test_a", "test_b"], self.pick("config/mirror-x.json")[0])


class R3P3RenewalFixes(FakeMO2, unittest.TestCase):
    _run = m4.TestV141ReviewFixes._run

    def setUp(self):  # the m4 renewal fixture; its class is not subclassed so its tests do not run twice
        super().setUp()
        self.prof, self.state = self.mo2 / "profiles" / "Smoke", self.base / "state"
        (self.prof / "saves").mkdir(parents=True, exist_ok=True)
        for name, text in (("modlist.txt", "+OldMod\n"), ("plugins.txt", "*Skyrim.esm\n*OldMod.esp\n"), ("loadorder.txt", "Skyrim.esm\nOldMod.esp\n")):
            (self.prof / name).write_text(text, encoding="utf-8")
        (self.mo2 / "mods" / "OldMod").mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / "OldMod" / "OldMod.esp").write_bytes(plugin_bytes([group("DIAL", b"")]))
        self.catalog([self.entry("OldMod", kind="nexus", category="Animation", modid=1111, fileid=2222, plugins=["OldMod.esp"], priority=1)])
        self.sha = m4._write_archive(self.mo2 / "downloads" / "NewMod-1.0.zip", {"NewMod.esp": plugin_bytes([group("DIAL", b"")])})

    def test_r8_removes_read_only_work_files(self):
        def lock_work():
            for p in self.state.glob("renew-*/**/*"):
                if p.is_file(): os.chmod(p, stat.S_IREAD)
            return True
        rep = self._run(m4._renew_spec(archive="NewMod-1.0.zip", sha256=self.sha), stage_hooks={"R2": lock_work})
        self.assertEqual("PROMOTED", rep["results"][0]["status"])
        self.assertEqual([], [p.name for p in self.state.glob("renew-*")])

    def test_r5_need_is_case_insensitive(self):
        (self.mo2 / "mods" / "OldMod" / "FNIS.esp").write_bytes(plugin_bytes([group("DIAL", b"")]))
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n*fnis.ESP\n", encoding="utf-8")
        rep = self._run(m4._renew_spec(archive="NewMod-1.0.zip", sha256=self.sha, plugins=["NewMod.esp", "FNIS.esp"]))  # declared in another case
        self.assertIn("RENEWAL_PLUGIN_MISSING: ['fnis.ESP']", rep["results"][0]["reason"])
        self.assertIn("*fnis.ESP", (self.prof / "plugins.txt").read_text(encoding="utf-8"))  # rolled back


if __name__ == "__main__":
    unittest.main()
