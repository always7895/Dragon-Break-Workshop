import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, FakeRenewal, ROOT, modops, put, pn, po, rjson, rtxt, md, ae, ain, at
from _helpers import group, plugin_bytes

import modops_sources as src
import run_parallel
import test_v141_m4_gaps as m4

SHA = "ab" * 32
REL = {"tag_name": "v7.4.0", "assets": [{"name": "po3_SPID-7.4.0.7z", "digest": "sha256:" + SHA.upper(),
       "browser_download_url": "https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/v7.4.0/po3_SPID-7.4.0.7z"}]}

class DirectMirrors(unittest.TestCase):
    def test_config_schema_slugs_hosts_and_catalogue_coverage(self):
        doc = rjson(ROOT / 'config/direct-mirrors.json')
        mirrors = src.load_direct_mirrors()
        closure = rjson(ROOT / 'config/network-closure.json')
        ae(("modops.direct-mirrors.v1", len(doc["mirrors"])), (doc["schema"], len(mirrors)))  # no row is dropped as invalid
        at((len(mirrors)) >= (10) and (len({m["repo"].casefold() for m in mirrors})) == (len(mirrors)))
        cat = [e for e in json.loads((ROOT / 'config/modlist-catalog.json').read_text("utf-8-sig"))["entries"] if isinstance(e, dict)]
        for m in mirrors:
            at(src._valid_gh_repo(m["repo"]), m)
            ae("auto_direct", src.classify_community_url(f"https://github.com/{m['repo']}", closure)[0], m)
            self.assertNotIn("nexusmods", json.dumps(m).casefold())
            at(type(m["modid"]) is int and m["modid"] > 0 and re.compile(m.get("asset_regex", "")), m)  # exact SE modid only: no name-only row
            at(any(src._mirror_for(e, [m]) for e in cat), m)  # every mirror names a catalogue mod

    def test_prefers_pinned_mirror_over_nexus_modid(self):
        got = src.resolve_preferred_source({"name": "Spell Perk Item Distributor 7.3.3", "kind": "nexus", "modid": 36869, "fileid": 9}, github_fn=lambda r: REL)
        ae(("non_nexus_preferred", "github", "powerof3/Spell-Perk-Item-Distributor", "v7.4.0", SHA, 36869),
                         tuple(got[k] for k in ("source_policy", "kind", "repo", "tag", "sha256", "modid")))
        at(got["url"].startswith("https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/"))
        own = {"name": "X", "kind": "github", "repo": "o/r", "url": "https://github.com/o/r/releases/download/v1/x.7z", "sha256": SHA}
        ae(("non_nexus_preferred", SHA), (lambda g: (g["source_policy"], g["sha256"]))(src.resolve_preferred_source(own, github_fn=self.fail)))

    def test_falls_back_to_nexus_and_never_auto_downloads_nexus(self):
        fb = lambda e, **kw: src.resolve_preferred_source(e, **kw)
        nexus = {"name": "Spell Perk Item Distributor", "kind": "nexus", "modid": 36869, "fileid": 9}
        ae(
            ({"source_policy": "nexus_fallback", "kind": "nexus", "modid": 123, "fileid": 4}, ("nexus_fallback", 9),),
            (fb({"name": "Unmirrored Mod 1.0", "kind": "nexus", "modid": 123, "fileid": 4}, github_fn=self.fail),
             (lambda g: (g["source_policy"], g["fileid"]))(fb(nexus, github_fn=lambda r: {})),),
        )  # offline
        unpinned = fb(nexus, github_fn=lambda r: {**REL, "assets": [{**REL["assets"][0], "digest": ""}]})
        offhost = fb(nexus, github_fn=lambda r: {**REL, "assets": [{**REL["assets"][0], "browser_download_url": "https://evil.example/po3_SPID-7.4.0.7z"}]})
        at(all("sha256" not in g and "url" not in g for g in (unpinned, offhost)))  # unverified: click card, never auto
        nx_url = {"name": "N", "kind": "nexus", "modid": 5, "url": "https://www.nexusmods.com/skyrimspecialedition/mods/5?tab=files", "sha256": SHA}
        ae(('nexus_fallback', 'nexus_fallback'),
            (fb(nx_url, mirrors=[])['source_policy'], fb(nexus, github_fn=self.fail, prefer_non_nexus=False)['source_policy']))

    def test_name_match_needs_version_tail_and_modid_wins(self):
        ms = [{"name": "Precision", "modid": 72347, "kind": "github", "repo": "ersh1/Precision"}, {"name": "Open Animation Replacer", "modid": None, "kind": "github", "repo": "ersh1/OpenAnimationReplacer"}]
        hit = lambda e: (src._mirror_for(e, ms) or {}).get("repo")
        ae(["ersh1/Precision", None, None, "ersh1/OpenAnimationReplacer", None],
                         [hit({"name": "Precision 2.0.6", "modid": 72347}), hit({"name": "Precision Creatures 2.42", "modid": 74887}), hit({"name": "Precision 2.0.6", "modid": 1}),
                          hit({"name": "Open Animation Replacer v3.2.1"}), hit({"name": "Open Animation Replacer - Dialogue Plugin 1.1.0"})])
        photo = [{"name": "Photo Mode", "modid": None, "kind": "github", "repo": "powerof3/PhotoMode"}]
        ae([None, None, "powerof3/PhotoMode"], [(src._mirror_for(e, photo) or {}).get("repo") for e in  # a Nexus modid never falls back to a name row
                         ({"name": "Photo Mode 1.0", "modid": 150000}, {"name": "Photo Mode 1.0-CHT"}, {"name": "Photo Mode 3.0.4 1.7.99+", "modid": 0})])

    def test_unpinned_case_and_asset_rules(self):
        nexus = {"name": "Spell Perk Item Distributor", "kind": "nexus", "modid": 36869, "fileid": 9}
        asset = REL["assets"][0]
        go = lambda *assets, mirrors=None: src.resolve_preferred_source(nexus, mirrors=mirrors, github_fn=lambda r: {**REL, "assets": list(assets)})
        un = go({**asset, "digest": ""})
        ae(("nexus_fallback", "UNPINNED_RELEASE_ASSET", 9, None, None), (un["source_policy"], un["reason"], un["fileid"], un.get("url"), un.get("sha256")))
        upper = {**asset, "name": "PO3_SPID.ZIP", "browser_download_url": asset["browser_download_url"].replace("powerof3/Spell-Perk", "PowerOf3/spell-perk")}
        ae(SHA, go(upper)["sha256"])  # .ZIP and GitHub's case-insensitive owner/repo still pin
        ae("NO_SINGLE_RELEASE_ARCHIVE", go(asset, {**asset, "name": "SDK.ZIP"})["reason"])  # an upper-case second archive still counts
        for bad in ({**asset, "name": "sub/x.7z"}, {**asset, "name": "SPID VR only.7z"}):
            ae("UNSAFE_RELEASE_ASSET", go(bad)["reason"])
        rx = [{"name": "SPID", "modid": 36869, "kind": "github", "repo": "powerof3/Spell-Perk-Item-Distributor", "asset_regex": r"po3_SPID-[\d.]+\.7z"}]
        ae("po3_SPID-7.4.0.7z", go(asset, {**asset, "name": "po3_SPID-DevSDK-7.4.0.7z"}, mirrors=rx)["archive"])  # asset_regex skips the SDK

class UpdatePrefersMirror(FakeMO2, unittest.TestCase):
    def _apply(self, release, nexus="7.3.4", old=None, change=None):
        old = old or self.entry("Spell Perk Item Distributor 7.3.3", kind="nexus", modid=36869, fileid=4, version="7.3.3", archive="old.7z")
        self.catalog([old])
        self.args.apply, got = True, {}
        change = change or {"name": old["name"], "source": "nexus", "installed": "7.3.3", "available": nexus, "modid": 36869, "fileid": 5, "file_name": "SPID", "file_version": nexus, "entry": old}
        patches = (("detect_updates", {"return_value": [change]}), ("require_owned_profile", {}), ("file_version", {"return_value": modops.RUNTIME}),
                   ("ensure_7zip", {"return_value": self.base / "7z.exe"}), ("needs_pandora", {"return_value": False}), ("snapshot", {"return_value": self.base / "snap"}),
                   ("acquire", {"side_effect": lambda c, ents, **k: got.update(e=ents[0]) or {ents[0]["name"]: self.base / "in.7z"}}), ("install_one", {}),
                   ("write_profile", {}), ("run_conflicts", {"return_value": ([old], {})}), ("generate", {"return_value": False}), ("localize", {}))
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()) as out:
            for name, kw in patches: stack.enter_context(mock.patch.object(modops, name, **kw))
            stack.enter_context(pn(src, "_gh_latest", lambda repo: release))
            ae(0, modops.run_update(self.args))
        return got["e"], modops.load_json(self.ctx.catalogue)["entries"][0], out.getvalue()

    def test_update_uses_pinned_mirror_else_nexus(self):
        sent, saved, log = self._apply(REL)
        ae((('github', 'powerof3/Spell-Perk-Item-Distributor', 'v7.4.0', SHA), ('github', SHA)),
            ((sent['kind'], sent['repo'], sent['version'], sent['sha256']), (saved['kind'], saved['sha256'])))
        ain("verified non-Nexus mirror powerof3/Spell-Perk-Item-Distributor", log)
        for rel in ({}, {**REL, "tag_name": "7.3.0"}):  # offline, or a mirror older than the installed version
            sent, saved, _ = self._apply(rel)
            ae(("nexus", 5, "nexus", 5), (sent["kind"], sent["fileid"], saved["kind"], saved["fileid"]))

    def test_lagging_mirror_never_downgrades_and_nexus_fallback_stays(self):
        sent, _, log = self._apply(REL, nexus="7.5.0")  # Nexus 7.5.0 is newer than the v7.4.0 mirror
        at((("nexus", 5, "7.5.0")) == ((sent["kind"], sent["fileid"], sent["version"])) and ("verified non-Nexus mirror") not in (log))
        _, saved, _ = self._apply(REL)
        ae((36869, 5, "SPID", "7.3.4", "non_nexus_preferred"), tuple(saved[k] for k in ("modid", "fileid", "file_name", "file_version", "preferred_source")))
        nx = lambda m: [{"fileId": 6, "name": "SPID", "version": "7.6.0", "category": "MAIN"}]
        both = lambda gh, look=nx: [r for r in modops.detect_updates(self.ctx, [saved], nexus_lookup=look, github_lookup=lambda r: gh) if r["source"] != "tool"]
        ae([("nexus", 6)], [(r["source"], r.get("fileid")) for r in both("v7.5.0")])  # the mirror install still sees a newer Nexus file
        ae(
            ([("github", "v7.7.0")], ["github"],),
            ([(r["source"], r["available"]) for r in both("v7.7.0")],
             [r["source"] for r in both("v7.7.0", look=lambda m: (_ for _ in ()).throw(modops.ModopsError("offline")))],),
        )
        back, _, _ = self._apply({}, change={"name": saved["name"], "source": "nexus", "installed": "v7.4.0", "available": "7.6.0", "fileid": 6, "file_name": "SPID", "file_version": "7.6.0", "entry": saved}, old=saved)
        at(
            (("nexus", "", 6, 36869)) == ((back["kind"], back["archive"], back["fileid"], back["modid"]))
            and not ({"repo", "tag", "url", "sha256", "preferred_source"} & set(back))
        )

    def test_next_github_release_refreshes_url_and_sha256(self):
        _, saved, _ = self._apply(REL)
        new_sha = "cd" * 32
        new_url = "https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/v7.5.0/po3_SPID-7.5.0.7z"
        ch = {"name": saved["name"], "source": "github", "installed": "v7.4.0", "available": "v7.5.0", "tag": "v7.5.0", "entry": saved}
        with po(modops, "github_asset", {"url": new_url, "sha256": new_sha, "name": "po3_SPID-7.5.0.7z", "version": "v7.5.0"}):
            sent, saved2, _ = self._apply({}, old=saved, change=ch)
        ae((('v7.5.0', 'po3_SPID-7.5.0.7z', new_url, new_sha), new_sha),
            ((saved2['tag'], saved2['archive'], saved2['url'], saved2['sha256']), sent['sha256']))

class LiveFingerprintCaches(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile_files(modlist="+ModA\n", plugins="*ModA.esp\n")
        put(self.pf("Skyrim.ini"), "[General]\nsLanguage=ENGLISH\n")
        (mod := self.mp('ModA')).mkdir(parents=True)
        put(mod / "ModA.esp", b"TES4-a")
        md(self.mo2 / "overwrite")

    def edit_config(self, name):  # repo config is read-only here: an edited file shows up as a new content hash
        real = modops.modops_rules.hash_file
        (patch := pn(modops.modops_rules, "hash_file", lambda p: "edited-" + name if Path(p).name == name else real(p))).start()
        self.addCleanup(patch.stop)

    def changes(self):
        mod = self.mp('ModA')
        return {"plugin": lambda: put(mod / "ModA.esp", b"TES4-changed"), "skse_ui": lambda: put(mod / 'SKSE/Plugins/ui.json', b"{}"),
                "overwrite": lambda: put(self.mo2 / "overwrite/MCM/Config/mod/config.json", b"{}"), **{cfg: (lambda n: lambda: self.edit_config(n))(cfg) for cfg in ("cht-dictionary.json", "final-english-allowlist.json")}}

    def test_finalscan_cache_hit_and_invalidation(self):
        self.ctx.dry, calls = False, []
        clean = {"schema": "modops.finalscan.v1", "ok": True, "counts": {k: 0 for k in modops.FINALSCAN_ZERO}}
        def scan(_ctx):
            calls.append(1)
            return dict(clean)
        with mock.patch("modops_finalscan.verify_final_winners", scan), contextlib.redirect_stdout(io.StringIO()) as out:
            modops.final_english_report(self.ctx)
            modops.final_english_report(self.ctx)
            at(
                ((1, True)) == ((len(calls), rjson(self.pf("modops-finalscan.json"))["cached"]))
                and ("CURRENT (input fingerprint unchanged)") in (out.getvalue())
            )
            for n, (name, change) in enumerate(self.changes().items(), start=2):
                change()
                modops.final_english_report(self.ctx)
                ae(n, len(calls), name)
            for keep in (lambda: put(self.ctx.game / "dxgi.dll", b"MZ"), lambda: put(self.pf("Skyrim.ini"), b"[General]\na=1\n"),
                lambda: put(self.mp('ModA/textures/a.dds'), b"x")):
                keep()
                modops.final_english_report(self.ctx)
                ae(n, len(calls))  # nothing the scan shows moved
            clean["counts"]["raw_keys"] = 1
            (self.pf("modops-finalscan.json")).unlink()
            modops.final_english_report(self.ctx)
            modops.final_english_report(self.ctx)  # a report with a leak is never reused, even marked ok
            ae(n + 2, len(calls))

    def test_newgame_e3_cache_hit_force_and_invalidation(self):
        self.ctx.dry, self.ctx._go_report = False, {"mode": "VERIFY"}
        ev = self.pf("modops-newgame-e3.json")
        modops.write_json(ev, {"status": "PASS", "cosave": {"status": "PASS"}, "input_fingerprint": modops.modops_rules.decide(self.ctx, "new_game", None)[0]})
        no_launch = lambda *_a, **_k: self.fail("E3 must not relaunch on an unchanged fingerprint")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ae("PASS", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            at(
                ('[newgame] E3 CURRENT (input fingerprint unchanged)' in out.getvalue()) and (rjson(ev)['cached'])
            )
            self.ctx.force_e3 = True  # forced: the cycle runs again (and here stops at the missing Alternate Perspective)
            ae("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            self.ctx.force_e3 = False
            modops.write_json(ev, {"status": "PASS", "input_fingerprint": modops.modops_rules.decide(self.ctx, "new_game", None)[0]})
            (self.pf("plugins.txt")).write_text("*ModA.esp\n*Other.esp\n", "utf-8"), put(self.mp('ModA/Other.esp'), b"TES4")
            ae("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])
            modops.write_json(ev, {"status": "FAIL", "input_fingerprint": modops.modops_rules.decide(self.ctx, "new_game", None)[0]})
            ae("UNVERIFIED", modops.go_ap_cycle(self.ctx, cycle=no_launch, spec={"enabled": True})["status"])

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
            put(self.root / rel, text)
        self.git = git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "core.autocrlf=false", *a], cwd=self.root, check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "base")

    def pick(self, *edits):
        for rel in edits:
            with (self.root / rel).open("a", encoding="utf-8") as fh: fh.write("# edit\n")
        return run_parallel.changed_modules(self.root / "tests")

    def test_targeted_selection_and_full_fallbacks(self):
        ae(
            (([], "0 changed file(s) against HEAD: 0 impacted test module(s)"), ["test_a", "test_b"],),
            (self.pick(), self.pick("tools/modops_a.py")[0],),
        )  # module-level importers follow; test_c's lazy import does not
        put(self.root / 'tests/test_new.py', "import modops_c\n")
        ae(["test_a", "test_b", "test_c", "test_new"], self.pick("tools/modops_c.py")[0])  # untracked tests and mock.patch strings count
        for rel, why in (("config/orphan.json", "no direct reader"), ("tools/modops_shared.py", "modops_shared.py changed"), ("tests/fixture.py", "fixture.py changed")):
            mods, reason = self.pick(rel)
            at((mods is None) and (why in reason))
        ae((None, True), (lambda r: (r[0], "failed" in r[1]))(run_parallel.changed_modules(self.root / "tests", "no-such-ref")))

    def test_config_change_selects_readers(self):
        ae(["test_a", "test_b"], self.pick("config/mirror-x.json")[0])

    def test_deleted_renamed_odd_and_broken_files_select_full_suite(self):
        put(self.root / 'tests/test_ünï.py', "import modops_a\n")  # a non-ASCII path decodes as UTF-8
        ae(["test_a", "test_b", "test_\u00fcn\u00ef"], self.pick("tools/modops_a.py")[0])
        acts = ((lambda: (self.root / 'tools/modops_c.py').unlink(), "deleted"), (lambda: self.git("mv", "tools/modops_c.py", "tools/modops_z.py"),
            "modops_c.py deleted"),
                (lambda: (self.root / 'config/notes.txt').write_text("x", "utf-8"), "not selectable"),
                (lambda: (self.root / 'tools/sub').mkdir() or (self.root / 'tools/sub/x.py').write_text("", "utf-8"), "not selectable"),
                (lambda: (self.root / 'tools/modops_a.py').write_text("def (:\n", "utf-8"), "SyntaxError"))
        for act, why in acts:
            act()
            ae((None, True), (lambda r: (r[0], why in r[1]))(run_parallel.changed_modules(self.root / "tests")), why)
            self.git("reset", "-q", "--hard")
            self.git("clean", "-qfd")

class R3P3RenewalFixes(FakeRenewal, unittest.TestCase):
    def test_r8_removes_read_only_work_files(self):
        locked = []
        def lock_work():
            for p in self.state.glob("renew-*/**/*"):
                if p.is_file(): (os.chmod(p, stat.S_IREAD), locked.append(p))
            return True
        rep = self.renew(m4._renew_spec(archive="NewMod-1.0.zip", sha256=self.sha), stage_hooks={"R2": lock_work})
        self.assertGreater(len(locked), 0)  # the hook really locked work files before R8
        ae(('PROMOTED', []), (rep['results'][0]['status'], [p.name for p in self.state.glob('renew-*')]))

    def test_unpinned_mirror_keeps_cached_nexus_archive(self):
        self.catalog([self.entry("Crash Logger", kind="nexus", category="Core", modid=59596, fileid=1, plugins=[], priority=1)])
        put(self.prof / "modlist.txt", "+Crash Logger\n")
        (arc := self.mo2 / 'downloads/CrashLogger-Nexus.7z').write_bytes(b"x")
        arc.with_name(arc.name + ".meta").write_text("[General]\nmodID=59818\nfileID=77\n", "utf-8")
        asset = {"name": "CrashLogger_1.29.2.7z", "browser_download_url": "https://github.com/alandtse/CrashLoggerSSE/releases/download/v1.29.2/CrashLogger_1.29.2.7z"}
        def cand(digest):
            spec = src.discover_renewal_spec(self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / 'config/renewal-slots.json',
                query_fn=lambda *_a, **_k: {"mods": {"nodes": []}},
                                             files_fn=lambda *_a, **_k: [{"fileId": 77, "name": "Crash Logger", "category": "MAIN", "version": "1.29.2"}], contents_fn=lambda *_a: [],
                                             github_fn=lambda _r: {"tag_name": "v1.29.2", "assets": [{**asset, "digest": digest}]})
            return next(c for c in spec["slots"]["crash-logger"]["candidates"] if c["id"] == "crashlogger-59818")
        ae(("CrashLogger-Nexus.7z", None, None), (lambda c: (c["archive"], c.get("url"), c.get("sha256")))(cand("")))  # unpinned: the Nexus cache stays
        ae(("CrashLogger_1.29.2.7z", SHA, "non_nexus_preferred"), (lambda c: (c["archive"], c["sha256"], c.get("preferred_source")))(cand("sha256:" + SHA)))

    def test_r5_need_is_case_insensitive(self):
        put(self.mp('OldMod/FNIS.esp'), plugin_bytes([group("DIAL", b"")]))
        put(self.prof / "plugins.txt", "*Skyrim.esm\n*OldMod.esp\n*fnis.ESP\n")
        rep = self.renew(m4._renew_spec(archive="NewMod-1.0.zip", sha256=self.sha, plugins=["NewMod.esp", "FNIS.esp"]))  # declared in another case
        ain("RENEWAL_PLUGIN_MISSING: ['fnis.ESP']", rep["results"][0]["reason"])
        ain("*fnis.ESP", rtxt(self.prof / "plugins.txt"))  # rolled back
