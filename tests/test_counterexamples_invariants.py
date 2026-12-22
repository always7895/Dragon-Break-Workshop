"""Executable counterexample and invariant suite (CE-1..CE-10 / INV-1..INV-9)."""
from __future__ import annotations

import argparse, ast, configparser, contextlib, errno, hashlib, importlib, inspect, io, json, os, re
from pathlib import Path
import random, shlex, subprocess, sys, tempfile, tokenize, unicodedata, unittest
from unittest import mock

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from fixture import FakeMO2, ROOT, modops
import modops_combat_qa as combat_qa
import modops_mcm as mcm
import modops_models as models
from modops_shared import atomic_replace_bytes, run_hidden
import modops_stability as st
import modops_translate as tr
import modops_uiqa as uiqa
import modops_vision as vision
import modops_worldqa as wq
import run_parallel as run_par
from test_t8a_combat_qa import Clock as CombatClock, World as CombatWorld

_CHOICES = {"a": "Choice A", "b": "Choice B"}
_OK_ANS = {"ok": True, "answer": {"choice": "a", "confidence": 0.95, "reason": "ok"}}
_QUOTA_ANS = {"ok": False, "status": "QUOTA_EXHAUSTED", "error": "QUOTA_EXHAUSTED"}

def audit_markdown_hygiene(text: str) -> list[str]:
    """Violation codes for stale context-rot claims in agent/doc markdown."""
    checks = (("STALE_COMMIT_SHA", re.search(r"\be5b1817f[0-9a-f]*\b", text, re.I)), ("STALE_WORKTREE_PATH", "wt-P8-R22" in text),
              ("STALE_M1_LOC_CAP", re.search(r"\b(?:32,500|32,497|38,913|71,410)\b", text)),
              ("STALE_VERIFIED_TIER_1000", re.search(r"tiers above 1,?000 remain unverified", text, re.I)), ("CR_LINE_ENDING", "\r" in text),
              ("PRIVATE_PATH", _PRIVATE_PATH.search(text)))
    return [code for code, hit in checks if hit]

_PRIVATE_PATH = re.compile(r"(?i)[a-z]:[\\/]{1,2}users[\\/]{1,2}(?!public\b|<|%|\*)[a-z0-9._-]+|(?<![a-z0-9_:])/(?:users|home)/(?!shared/|public/|<|\*)[a-z0-9._-]+/")
# shortcut: user-path hits in files outside this suite's owner, keyed by path with a count ceiling; drop each entry once its file is scrubbed
_PRIVATE_PATH_BASELINE = {"tests/test_cht_v140_engine.py": 1, "tests/test_fresh_bootstrap.py": 6, "tests/test_m2_swap_preflight.py": 6, "tests/test_m3_network_nexus.py": 1, "tests/test_property_invariants.py": 6}

def stale_doc_commands(text: str) -> list[str]:
    """Documented modops.py commands the real parser rejects, plus any --promote without --size (it would silently promote 2000)."""
    class Parsed(BaseException): pass
    real, bad = argparse.ArgumentParser.parse_known_args, []
    def parse_only(parser, *a, **kw):  # stop before dispatch: at the top parser, or at the one run_models_command builds
        ns, extra = real(parser, *a, **kw)
        if parser.prog == "modops.py models" or parser._subparsers and ns.command != "models":
            raise Parsed(bool(extra) or bool(getattr(ns, "promote", False)) and ns.size is None)
        return ns, extra
    for cmd in re.findall(r"modops\.py[ \t]+([^\n`#|]+)", re.sub(r"<[^<>\n]+>", "X", text)):
        with mock.patch.object(argparse.ArgumentParser, "parse_known_args", parse_only), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try: failed = modops.main(shlex.split(cmd)) is not cmd  # parse_only never ran: always a failure
            except Parsed as done: failed = done.args[0]
            except SystemExit as done: failed = done.code != 0  # --help exits 0
        if failed: bad.append(cmd.strip())
    return bad

def stale_doc_paths(text: str) -> list[str]:
    return [p for p in re.findall(r"(?<![\w./\\<>-])(?:tools|config|tests|docs)/[\w./-]*\w", text) if p != "config/local-settings.json" and not (ROOT / p).exists()]

def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")

class VisionAndCaptureCounterexamples(unittest.TestCase):
    """CE-1 and CE-2: vision budget/clock/semaphore/circuit invariants and perf/capture order."""

    def setUp(self):
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        tmp = tempfile.TemporaryDirectory(prefix="ce-vision-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.img = self.base / "shot.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 240)

    def test_ce1_dead_downstream_monotonic_semaphore_and_circuit_fallback(self):
        self.assertEqual((35.0, 50.0), (vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET))
        seen = {}
        dead_list = {"backends": [{"name": "claude-cli", "status": "AVAILABLE"}, {"name": "agy", "status": "UNAVAILABLE"}],
                     "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy", "model": "gemini-4-hydrogen-medium"}, {"backend": "none"}]}}
        with mock.patch.object(vision, "_llm_result", side_effect=lambda b, m, *a, **kw: seen.update({b: kw["timeout"]}) or _QUOTA_ANS):
            out = vision.judge(self.img, "Q?", _CHOICES, "a", listing=dead_list)
        self.assertEqual((35.0, "UNVERIFIED"), (seen["claude-cli"], out["status"]))
        vision.reset_tripped_backends()
        both = {"backends": [{"name": "claude-cli", "status": "AVAILABLE"}, {"name": "agy", "status": "AVAILABLE"}],
                "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy", "model": "gemini-4-hydrogen-medium"}, {"backend": "none"}]}}
        with mock.patch.object(vision, "_llm_result", side_effect=lambda b, m, *a, **kw: _QUOTA_ANS):
            vision.judge(self.img, "Q?", _CHOICES, "a", listing=both)
        self.assertTrue(vision._is_tripped("agy", "gemini-4-hydrogen-medium") and vision._is_tripped("claude-cli"))
        with vision._TRIPPED_LOCK:
            vision._TRIPPED_BACKENDS.pop("claude-cli", None)
        timeouts = {}
        with mock.patch.object(vision, "_llm_result", side_effect=lambda b, m, *a, **kw: timeouts.update({b: kw["timeout"]}) or _QUOTA_ANS):
            res_tripped = vision.judge(self.img, "Q?", _CHOICES, "a", listing=both)
        self.assertEqual((35.0, False, "CIRCUIT_OPEN"), (timeouts["claude-cli"], "agy" in timeouts, res_tripped["attempts"][1]["reason"]))
        vision.reset_tripped_backends()
        walls, monos = iter([1_000_000.0, 996_400.0, 996_400.0]), iter([100.0, 100.0, 100.25, 100.25])
        with mock.patch.object(vision.time, "time", side_effect=lambda: next(walls, 996_400.0)), \
             mock.patch.object(vision.time, "monotonic", side_effect=lambda: next(monos, 100.25)):
            jump_res = vision.judge(self.img, "Q?", _CHOICES, "a", listing=both, invoke=lambda *_: _OK_ANS)
        self.assertEqual(("PASS", 0.25), (jump_res["status"], jump_res["elapsed_s"]))
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process", side_effect=RuntimeError("proc boom")):
            for _ in range(5):
                with self.assertRaises(RuntimeError):
                    vision._llm_result("agy", "gemini-4-hydrogen-medium", self.img.read_bytes(), "image/png", "prompt", timeout=5.0)
        acquired = sum(1 for _ in range(6) if vision._AGY_SEMAPHORE.acquire(blocking=False))
        try:
            self.assertEqual(6, acquired)
        finally:
            for _ in range(acquired):
                vision._AGY_SEMAPHORE.release()
        absent = lambda n, status="UNAVAILABLE", reason="NOT_INSTALLED": {"name": n, "status": status, "reason": reason, "models": []}
        bare = {"backends": [absent("claude-cli"), absent("agy")], "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy"}, {"backend": "none"}]}}
        no_be = {"status": "UNVERIFIED", "reason": "VISION_NO_VERIFIED_BACKEND:claude-cli=UNAVAILABLE,agy=UNAVAILABLE", "answer": None,
                 "screenshot": str(self.img), "attempts": [{"backend": "claude-cli", "status": "UNAVAILABLE"}, {"backend": "agy", "status": "UNAVAILABLE"}]}
        checks = [{"name": n, "status": "UNVERIFIED", "verdict": no_be, "screenshot": str(self.img)} for n in sorted(uiqa.MENU_PHASE_REQUIRED)]
        checks += [{"name": n + "_closed", "status": "PASS"} for n in sorted(uiqa.MENU_PHASE_REQUIRED - {"tween"})]
        checks += [{"name": n, "status": "UNVERIFIED", "reason": "MCM_NAVIGATION_UNVERIFIED", "screenshot": None} for n in ("mcm_list", "mcm_page")]
        checks.append({"name": "mcm-navigation_closed", "status": "PASS"})
        res_ok = {k: {"status": "PASS"} for k in ("actions", "extra_actions", "combat_qa", "perf", "face_discoloration_fix", "save_check")}
        res_ok.update(main_menu_qa=dict(no_be), camera_qa={uiqa.CAMERA_GATING_GROUP: dict(no_be)},
                      ui_qa={"status": "UNVERIFIED", "reason": "UI_SCREEN_OR_NATIVE_UNVERIFIED", "phase": "all", "checks": checks, "navigation": [{"step": 0, "verdict": no_be}]})
        self.assertEqual("DETERMINISTIC_NO_BACKEND", wq.deterministic_vision_fallback(res_ok, bare))
        res_circuit = json.loads(json.dumps(res_ok))
        res_circuit["main_menu_qa"]["attempts"] = [{"backend": "agy", "status": "UNAVAILABLE", "reason": "CIRCUIT_OPEN"}]
        self.assertIsNone(wq.deterministic_vision_fallback(res_circuit, bare))
        self.assertIsNone(wq.deterministic_vision_fallback(res_ok, dict(bare, backends=[absent("claude-cli"), absent("agy", reason="INSTALLED_NOT_PROBED")])))

    def test_ce2_vision_submit_after_perf_stop_and_vista_release_plus_downscale(self):
        sent = []
        perf_ok = {"ok": True, "perf_frames": 1000, "perf_seconds": 12.0, "perf_median_fps": 100.0, "perf_p1_low_fps": 70.0, "perf_avg_fps": 98.0, "perf_max_frame_ms": 20.0}
        def req(cmd):
            sent.append(cmd)
            return {"ok": True, "vista_locked": True, "vista_weather": 1, "vista_hour": 12.0} if cmd == "vista_lock" else perf_ok if cmd == "perf_stop" else {"ok": True}
        self.assertEqual("PASS", wq.run_vista_perf(req, lambda _s: False, None, False)["status"])
        self.assertEqual(["vista_lock", "perf_reset", "perf_start", "perf_stop", "vista_release"], sent)
        sent.clear()
        def fail_req(cmd):
            sent.append(cmd)
            if cmd == "perf_stop":
                raise RuntimeError("perf read fail")
            return {"ok": True, "vista_locked": True} if cmd == "vista_lock" else {"ok": True}
        with self.assertRaises(RuntimeError):
            wq.run_vista_perf(fail_req, lambda _s: False, None, False)
        self.assertEqual(["vista_lock", "perf_reset", "perf_start", "perf_stop", "vista_release"], sent)
        run_src = inspect.getsource(wq._run)
        stop_idx = run_src.rindex('perf_request("perf_stop")')
        self.assertTrue(stop_idx < run_src.index("run_vista_perf(", stop_idx) < run_src.index('vision_jobs["submit"]()', stop_idx))
        self.assertEqual(((960, 450_000), (960, 450_000)), ((wq.VISION_MAX_W, wq.VISION_MAX_B), (vision.CAPTURE_MAX_W, vision.CAPTURE_MAX_B)))
        noisy = random.Random(20261204).randbytes(1920 * 1080 * 3)
        out_png = self.base / "downscaled.png"
        with mock.patch.object(wq.os, "name", "nt"), mock.patch.object(wq, "_thread_dpi_aware"), \
             mock.patch.object(wq, "_skyrim_hwnd", return_value=1), mock.patch.object(wq, "_print_window", return_value=(1920, 1080, noisy)):
            capped = wq.capture_window(4242, out_png, max_width=wq.VISION_MAX_W, max_bytes=wq.VISION_MAX_B)
        self.assertIn("path", capped, capped)
        self.assertLessEqual(capped["size"][0], 960)
        self.assertLessEqual(out_png.stat().st_size, 450_000)
        self.assertTrue(out_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

class CombatAndSettingsCounterexamples(FakeMO2, unittest.TestCase):
    """CE-3..CE-6: combat QA, runtime settings, translation caches, and temp/fsync durability."""

    def test_ce3_combat_qa_native_contracts_killmove_delay_and_finally_restore(self):
        cpp = (ROOT / "tools" / "qa_coc" / "ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertEqual(0.45, combat_qa.KILLMOVE_CAPTURE_DELAY_S)
        for snippet in ("owner->SetActorValue(RE::ActorValue::kConfidence, 4.0f);", "owner->SetActorValue(RE::ActorValue::kAttackDamageMult, 0.0f);",
                        "owner->SetActorValue(RE::ActorValue::kUnarmedDamage, 0.0f);", "combatNoTgm = true;", "SetVerifiedGodMode(player, false);", "dummy->EnableAI(true);",
                        "constexpr RE::FormID kKillMoveRandomGlobal = 0x0005159D;", "constexpr RE::FormID kKillMoveGlobal = 0x00100F19;",
                        "RemoveAnimationGraphEventSink(&dummyGraphSink);", "RemoveAnimationGraphEventSink(&playerGraphSink);", "kPreLoadGame", "kPostLoadGame"):
            self.assertIn(snippet, cpp)
        self.assertNotIn("GameSettingCollection::GetSingleton()->GetSetting(\"fKillMoveRandom\")", cpp)
        self.assertEqual(1, cpp.count("EnableAI(false)"))
        face_blk = cpp[cpp.index("bool FrameFace("):cpp.index("void EndFaceCamera(")]
        end_blk = cpp[cpp.index("void EndFaceCamera("):cpp.index("std::mutex perfMutex;")]
        self.assertIn("if (which == 0 && !dummyFrozenForFace) {\n            subject->EnableAI(false);", face_blk)
        self.assertIn("dummy->EnableAI(true);", end_blk)
        clock = CombatClock()
        world = CombatWorld(clock)
        orig_req = world.request
        caps, sleeps = [], []
        def km_req(cmd, **kw):
            out = orig_req(cmd, **kw)
            if "combat_hp1" in world.calls and world.s.get("dummy_dead"):
                seen_n = sum(1 for c in world.calls[world.calls.index("combat_hp1"):] if c == "state")
                out.update(player_in_killmove=(seen_n == 1), killmove_events=1, killmove_age_ms=150 if seen_n == 1 else 700)
            return out
        world.request = km_req
        res = combat_qa.run_combat(world, world, capture=lambda l: (caps.append(l), {"path": l + ".png"})[1], health_check=lambda: None,
                                   window_state=lambda: {"hung": False}, sleep=lambda dt: (sleeps.append(round(float(dt), 3)), clock.sleep(dt))[1], clock=clock.monotonic)
        self.assertEqual("PASS", res["status"])
        self.assertTrue("combat-killmove" in caps and 0.3 in sleeps)
        self.assertLess(world.calls.index("combat_killmove_prep"), world.calls.index("combat_hp1"))
        self.assertGreater(world.calls.index("combat_killmove_restore"), world.calls.index("combat_hp1"))
        clock2 = CombatClock()
        world2 = CombatWorld(clock2)
        orig_req2 = world2.request
        world2.request = lambda cmd, **kw: (_ for _ in ()).throw(RuntimeError("injected_hp1_error")) if cmd == "combat_hp1" else orig_req2(cmd, **kw)
        res2 = combat_qa.run_combat(world2, world2, capture=lambda l: {"path": l + ".png"}, health_check=lambda: None,
                                    window_state=lambda: {"hung": False}, sleep=clock2.sleep, clock=clock2.monotonic)
        self.assertEqual("RuntimeError:injected_hp1_error", next(g for g in res2["groups"] if g["name"] == "kill")["reason"])
        self.assertTrue({"combat_killmove_prep", "combat_killmove_restore"} <= set(world2.calls))

    def _seed_runtime_stack(self, *, signed_crash="true", dyn_havok="true", cs_bom=b""):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "overwrite").mkdir(parents=True, exist_ok=True)
        _write_lf(self.ctx.profile_dir / "modlist.txt", f"+{mcm.MOD_NAME}\n+Engine\n+Display\n+Shaders\n+OAR_A\n+OAR_B\n+Precision\n")
        _write_lf(self.ctx.profile_dir / "SkyrimPrefs.ini", "[Interface]\nbGeneralSubtitles=0\nbDialogueSubtitles=0\n")
        _write_lf(self.ctx.profile_dir / "Skyrim.ini", "[General]\nuGridsToLoad=5\n")
        _write_lf(self.mo2 / "mods" / "Engine" / "SKSE" / "Plugins" / "EngineFixes.toml", f"[Fixes]\nbAnimationLoadSignedCrash = {signed_crash}\n[Patches]\nbFormCaching = true\n[Debug]\nbDisableTBB = false\n[MemoryManager]\nbOverrideMemoryManager = true\n")
        _write_lf(self.mo2 / "mods" / "Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks.ini", f"[HAVOK]\nDynamicMaxTimeScaling={dyn_havok}\n[Render]\nFullscreen=false\n")
        cs_payload = json.dumps({
            "Advanced": {"Compiler Threads": 2}, "Menu": {"FirstTimeSetupCompleted": False},
            "Image Based Lighting": {"EnableIBL": 0}, "Extended Materials": {"EnableTerrain": 0},
            "Screen Space Shadows": {"SampleCount": 1}, "Disable at Boot": {"Effects11": False},
            "Upscaling": {"frameGenerationMode": 0, "frameGenerationForceEnable": 0, "frameGenerationAllowInMenus": False, "frameLimitMode": 0,
                          "reflexLowLatencyBoost": False, "reflexUseMarkersToOptimize": False, "reflexUseFPSLimit": False, "presetDLSS": 0, "sharpnessEnabledDLSS": False,
                          "reflexLowLatencyMode": False, "upscaleMethod": 3, "qualityMode": 0},
        }, indent=1).encode("utf-8") + b"\n"
        cs_file = self.mo2 / "mods" / "Shaders" / "SKSE" / "Plugins" / "CommunityShaders" / "SettingsUser.json"
        cs_file.parent.mkdir(parents=True, exist_ok=True)
        cs_file.write_bytes(cs_bom + cs_payload)
        _write_lf(self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini", "[General]\nuAnimationLimit = 32767\n[UI]\nbShowWelcomeBanner = true\n")
        _write_lf(self.mo2 / "mods" / "OAR_B" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini", "[General]\nuAnimationLimit = 32767\n")
        _write_lf(self.mo2 / "mods" / "Precision" / "MCM" / "Config" / "Precision" / "settings.ini", "[AttackCollisions]\nbAttackCollisionsEnabled=1\nbEnableJumpIframes=1\nbNoPlayerTeammateAttackCollision=1\n[Debug]\nbDebug=0\n[Trails]\nbDisplayTrails=1\n[Hitstop]\nbEnableHitstop=1\nbApplyHitstopToTarget=1\n[Recoil]\nbRecoilPlayer=1\nbRecoilNPC=1\nbRecoilPowerAttack=1\n")
        (self.mo2 / "mods" / mcm.MOD_NAME).mkdir(parents=True, exist_ok=True)
        with contextlib.redirect_stdout(io.StringIO()):
            mcm.apply(self.mo2, self.ctx.profile_dir, json.loads(mcm.PRESETS_FILE.read_text(encoding="utf-8")))
        return cs_file

    def test_ce4_runtime_settings_oar_gate_bom_havok_mcm_and_readback(self):
        presets = json.loads(mcm.PRESETS_FILE.read_text(encoding="utf-8"))
        self.assertEqual((19, set()), (len(set(presets) - {"__policy__"}), set(presets["__policy__"]["defaults_ok"])))
        hk = json.loads((ROOT / "config" / "hotkey-defaults.json").read_text(encoding="utf-8"))
        diks = [presets[row["preset"]][row["section"]][row["key"]] for row in hk["assignments"]]
        reserved = {int(k) for k in hk["vanilla_controls"]} | {item["dik"] for item in hk["mod_keys"]}
        self.assertEqual((9, 9, set()), (len(hk["assignments"]), len(set(diks)), set(diks) & reserved))
        self._seed_runtime_stack(signed_crash="false", dyn_havok="true")
        with contextlib.redirect_stdout(io.StringIO()):
            blk = mcm.apply_runtime_settings(self.ctx, cpu_cores=2, ram_gb=4)
        self.assertEqual(("APPLIED_WITH_BLOCKS", "BLOCKED", 2), (blk["status"], blk["oar"]["status"], blk["hardware"]["compiler_threads"]))
        self.assertIn("uAnimationLimit = 32767", (self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini").read_text(encoding="utf-8"))
        self.assertEqual("PASS", mcm.verify_runtime_settings(self.ctx, cpu_cores=2, ram_gb=4)["status"])
        self.setUp()
        cs_file = self._seed_runtime_stack(signed_crash="true", dyn_havok="true", cs_bom=b"\xef\xbb\xbf")
        hw = {"width": 1920, "height": 1080, "refresh_hz": 120, "vrr": True, "gpu": "NVIDIA RTX 4090"}
        with contextlib.redirect_stdout(io.StringIO()):
            st.tune(self.ctx, hardware=hw)
            rep = mcm.apply_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)
        self.assertEqual(("APPLIED", "APPLIED", 65534, True, 12, True, False), (
            rep["status"], rep["oar"]["status"], rep["oar"]["animation_limit"], rep["oar"]["increase_animation_limit"],
            rep["hardware"]["compiler_threads"], rep["ini"]["havok_dynamic_scaling"], rep["ini"]["static_fmaxtime_written"],
        ))
        self.assertTrue(any("duplicate OpenAnimationReplacer.ini" in w for w in rep["warnings"]))
        oar_ini = (self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini").read_text(encoding="utf-8")
        self.assertTrue((cs_raw := cs_file.read_bytes()).startswith(b"\xef\xbb\xbf") and json.loads(cs_raw.decode("utf-8-sig"))["Advanced"]["Compiler Threads"] == 12 and "uAnimationLimit = 65534" in oar_ini and "bIncreaseAnimationLimit = true" in oar_ini)
        (bad_rt := self.base / "bad-rt.json").write_text(mcm.RUNTIME_PRESETS_FILE.read_text(encoding="utf-8").replace("65534", "65536"), encoding="utf-8")
        with mock.patch.object(mcm, "RUNTIME_PRESETS_FILE", bad_rt), self.assertRaises(mcm.MCMPresetError): mcm.verify_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)
        sky_ini = (self.ctx.profile_dir / "Skyrim.ini").read_text(encoding="utf-8")
        prefs_ini = (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8")
        self.assertNotIn("fmaxtime", sky_ini.lower())
        cp, cp_p = configparser.ConfigParser(interpolation=None, strict=False), configparser.ConfigParser(interpolation=None, strict=False)
        for parser_obj, ini_txt in ((cp, sky_ini), (cp_p, prefs_ini)): parser_obj.read_string(ini_txt)
        self.assertEqual(("0", "1", "1"), (cp.get("VATS", "bVATSDisable"), cp_p.get("Interface", "bGeneralSubtitles"), cp_p.get("Interface", "bDialogueSubtitles")))
        self.assertEqual((25, {"GLOB", "JSON", "MCM Recorder"}, 22), (rep["classic_papyrus_mcms"]["total"], set(rep["classic_papyrus_mcms"]["buckets"]), len(rep["tier_a_skse_configs"])))
        self.assertEqual(("PASS", "PASS"), (mcm.verify_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)["status"], st.readback(self.ctx, hardware=hw)["status"]))

    def test_ce5_translate_cache_isolation_unicode_hangul_and_atomic_write(self):
        dict_path = self.base / "dict.json"
        dict_path.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Oak Shield": "橡木盾"}}), encoding="utf-8")
        saved_fill, saved_dict = dict(tr._USABLE_FILL_CACHE), dict(tr._DICTIONARY_CACHE)
        self.addCleanup(lambda: (tr._USABLE_FILL_CACHE.clear(), tr._USABLE_FILL_CACHE.update(saved_fill), tr._DICTIONARY_CACHE.clear(), tr._DICTIONARY_CACHE.update(saved_dict)))
        d1, d2 = tr.load_dictionary(dict_path), tr.load_dictionary(dict_path)
        self.assertIsNot(d1, d2)
        d1["Injected"] = "污染"
        self.assertTrue(d1._cache_token is None and "Injected" not in d2)
        merged = tr.merge_dictionary(d2, {"Dagger": "匕首"})
        self.assertTrue(not isinstance(merged, tr._CachedDict) and "Dagger" not in d2)
        sc_empty = mock.Mock(gaps=[], refill_gaps=[])
        u1, r1 = tr._usable_fill_dictionary(sc_empty, d2)
        u1["Alias"] = "別名"
        r1.append({"en": "Alias", "reason": "mutated"})
        u2, r2 = tr._usable_fill_dictionary(sc_empty, d2)
        self.assertTrue("Alias" not in u2 and not any(row.get("en") == "Alias" for row in r2))
        self.assertEqual(("龍\u200b劍", ["$GOLD", "%s", "</font>", "<font>", "{0}"]), (tr._s2twp_output("龙\u200b剑"), tr._placeholders("<font>%s$GOLD{0}</font>")))
        nfd, nfc = "Cafe\u0301", unicodedata.normalize("NFC", "Cafe\u0301")
        self.assertEqual((4, 5, "OTHER", "OTHER"), (len(nfc), len(nfd), tr.classify(nfc), tr.classify("한국어")))
        self.assertEqual("value contains Hangul (Korean text is not Chinese)", tr.batch_problems("Iron Sword", "철검"))
        usable, rejected = tr.usable_dictionary({"Iron Sword": "철검", "철검": "鐵劍", "Use %s": "使用 %d", "Good %s": "良好 %s"})
        self.assertEqual(({"Good %s": "良好 %s"}, 3), (usable, len(rejected)))
        import struct
        def _pack_il(rows):
            head, body = bytearray(), bytearray()
            for sid, b in rows:
                head += struct.pack("<II", sid, len(body))
                body += struct.pack("<I", len(b) + 1) + b + b"\x00"
            return struct.pack("<II", len(rows), len(body)) + bytes(head) + bytes(body)
        corrupt_il = _pack_il([(0x00021E, b"??????????!"), (0x0001B9, b"???\x85\x85??????"), (0x01050C, "？\ufffd".encode("utf-8")), (0x000001, b"???"), (0x000002, b"?????"), (0x000003, "鐵劍".encode("cp950"))])
        en_map = {0x00021E: b"True Nords never back down!", 0x0001B9: b"Is there... something I can do for you?", 0x01050C: b"Symbols", 0x000001: b"???", 0x000002: b"What\x92s this?!", 0x000003: b"Iron Sword"}
        cn_map = {0x00021E: "真正的诺德人永不退缩！".encode("utf-8"), 0x0001B9: "有什么……可以效劳的？".encode("utf-8"), 0x01050C: "符號".encode("utf-8"), 0x000001: b"???", 0x000002: "這是什麼？！".encode("utf-8"), 0x000003: b""}
        repaired_raw, repaired = tr.repair_corrupted_strings(corrupt_il, "ilstrings", {"Symbols": "標準符號"}, cn_map, en_map)
        repaired_tbl = tr.parse_strings(repaired_raw, "ilstrings")
        self.assertEqual(("真正的諾德人永不退縮！", "有什麼……可以效勞的？", "標準符號", "???", "這是什麼？！", "鐵劍"),
                         (repaired_tbl[0x00021E].decode("utf-8"), repaired_tbl[0x0001B9].decode("utf-8"), repaired_tbl[0x01050C].decode("utf-8"), repaired_tbl[0x000001].decode("utf-8"), repaired_tbl[0x000002].decode("utf-8"), repaired_tbl[0x000003].decode("cp950")))
        self.assertEqual({0x00021E, 0x0001B9, 0x01050C, 0x000002}, set(repaired))
        target = self.base / "atomic.json"
        target.write_bytes(b"PRIOR_BYTES")
        with mock.patch("modops_shared.os.replace", side_effect=OSError("simulated replace fail")), self.assertRaises(OSError):
            atomic_replace_bytes(target, b"NEW_BYTES")
        self.assertEqual((b"PRIOR_BYTES", False), (target.read_bytes(), (target.parent / "atomic.json.modops-tmp").exists()))

    def test_ce6_temp_reset_same_volume_staging_and_fakemo2_fsync_ebadf(self):
        alt_temp = self.base / "alt_temp"
        alt_temp.mkdir()
        old_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", old_tempdir)
        with mock.patch.dict(os.environ, {"TEMP": str(alt_temp), "TMP": str(alt_temp)}):
            tempfile.tempdir = None
            self.assertEqual(str(alt_temp.resolve()), str(Path(tempfile.gettempdir()).resolve()))
        dest = self.base / "sub" / "dest.bin"
        dest.parent.mkdir(parents=True, exist_ok=True)
        staged_parents, real_mkstemp = [], tempfile.mkstemp
        def spy_mkstemp(*a, **kw):
            fd, name = real_mkstemp(*a, **kw)
            staged_parents.append(Path(name).parent.resolve())
            return fd, name
        with mock.patch("modops_shared.tempfile.mkstemp", side_effect=spy_mkstemp):
            atomic_replace_bytes(dest, b"durable-payload", durable=True)
        self.assertEqual(([dest.parent.resolve()], b"durable-payload"), (staged_parents, dest.read_bytes()))
        probe = self.base / "probe.txt"
        probe.write_bytes(b"ok")
        handle = probe.open("rb")
        closed_fd = handle.fileno()
        handle.close()
        for bad_fd in (closed_fd, -1):
            with self.assertRaises(OSError) as ctx:
                os.fsync(bad_fd)
            self.assertEqual(errno.EBADF, ctx.exception.errno)

class HostDiscoveryPinAndAuditCounterexamples(unittest.TestCase):
    """CE-6(real fsync), CE-7, CE-8, CE-9, CE-10: real fsync, desktop/awake, parallel runner, pins, audit."""

    def test_ce6_real_unmocked_os_fsync(self):
        self.assertFalse(isinstance(os.fsync, mock.NonCallableMock))
        with tempfile.TemporaryDirectory(prefix="ce-realfsync-") as td:
            target = Path(td) / "real.bin"
            with target.open("wb") as handle:
                handle.write(b"real-fsync-bytes")
                handle.flush()
                os.fsync(handle.fileno())
            self.assertEqual(b"real-fsync-bytes", target.read_bytes())

    def test_ce7_desktop_isolation_nested_display_awake_and_hidden_utf8(self):
        def fake_u32(thread_name, input_name):
            closed, names = [], {101: thread_name, 202: input_name}
            def query(h, idx, buf, _sz, _needed):
                if idx != 2 or not names.get(h):
                    return False
                buf.value = names[h]
                return True
            return type("U32", (), {"closed": closed, "GetThreadDesktop": staticmethod(lambda tid: 101 if tid == 77 else 0),
                                      "OpenInputDesktop": staticmethod(lambda *_a: 202 if input_name is not None else 0),
                                      "GetUserObjectInformationW": staticmethod(query), "CloseDesktop": staticmethod(lambda h: closed.append(h) or True)})()
        def fake_k32_stateful():
            state = [st.ES_CONTINUOUS]
            def set_state(flags):
                prev = state[0]
                state[0] = flags
                return prev
            return type("K32", (), {"state": state, "SetThreadExecutionState": staticmethod(set_state), "GetCurrentThreadId": staticmethod(lambda: 77)})()
        k_iso = fake_k32_stateful()
        u_same = fake_u32(r"WinSta0\Default", r"WinSta0\Default")
        self.assertEqual(({"thread_desktop": r"WinSta0\Default", "input_desktop": r"WinSta0\Default", "isolated": False}, [202]),
                         (st.desktop_isolation_status(user32=u_same, kernel32=k_iso), u_same.closed))
        self.assertTrue(st.desktop_isolation_status(user32=fake_u32(r"WinSta0\DBWPrivate", r"WinSta0\Default"), kernel32=k_iso)["isolated"])
        self.assertIsNone(st.desktop_isolation_status(user32=fake_u32(None, r"WinSta0\Default"), kernel32=k_iso)["isolated"])
        k_nest = fake_k32_stateful()
        with st.display_awake(kernel32=k_nest) as a1:
            self.assertTrue(a1 and k_nest.state[0] == 0x80000003)
            with st.display_awake(kernel32=k_nest) as a2:
                self.assertTrue(a2 and k_nest.state[0] == 0x80000003)
            self.assertEqual(0x80000003, k_nest.state[0])
        self.assertEqual(0x80000000, k_nest.state[0])
        if os.name == "nt":
            self.assertNotEqual(0, subprocess.CREATE_NO_WINDOW)
            with mock.patch("modops_shared.subprocess.run", return_value=subprocess.CompletedProcess(["x"], 0, b"", b"")) as sp:
                run_hidden(["cmd", "/c", "echo", "ok"])
            self.assertEqual(subprocess.CREATE_NO_WINDOW, sp.call_args.kwargs["creationflags"])
        proc = run_hidden([sys.executable, "-B", "-c", "import sys; sys.stdout.buffer.write('繁體測試\\n'.encode('utf-8'))"], text=False, timeout=10)
        self.assertEqual((0, "繁體測試"), (proc.returncode, proc.stdout.decode("utf-8").strip()))

    def test_ce8_run_parallel_discovery_parity_syntax_fail_closed_and_no_pycache(self):
        td = ROOT / "tests"
        def _walk(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from _walk(item)
                else:
                    yield item.id()
        checked = 0
        for path in sorted(td.glob("test_*.py")):
            mod_name = path.stem
            if mod_name in ("test_counterexamples_invariants", "test_precision_required_settings"):
                continue
            shards = run_par._discover_module_targets(td, mod_name, "")
            if shards == [[mod_name]]:
                continue
            checked += 1
            flat = [tid for shard in shards for tid in shard]
            expected = list(_walk(unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(mod_name))))
            self.assertEqual((len(expected), set(expected)), (len(flat), set(flat)), mod_name)
        self.assertGreater(checked, 0)
        with tempfile.TemporaryDirectory(prefix="ce-par-syn-") as tmp:
            tdir, work = Path(tmp) / "suite", Path(tmp) / "work"
            for d in (tdir, work): d.mkdir()
            _write_lf(tdir / "test_bad_syntax.py", "def broken(:\n    pass\n")
            self.assertEqual([["test_bad_syntax"]], run_par._discover_module_targets(tdir, "test_bad_syntax", str(work)))
            label, ok, _ran, _skipped, _elapsed, out = run_par._run_target((str(tdir), "test_bad_syntax", ["test_bad_syntax"], str(work), 15))
            self.assertEqual(("test_bad_syntax", False, True), (label, ok, "SyntaxError" in out))
            self.assertEqual([], list(tdir.rglob("__pycache__")))
            # sharding never drops an inherited test: a cross-module base is followed, anything it cannot see keeps the module whole
            tests = "".join(f"    def test_{i:02d}(self): pass\n" for i in range(12))
            _write_lf(tdir / "helper_base.py", "import unittest\nclass Base(unittest.TestCase):\n    def test_inherited(self): pass\n")
            _write_lf(tdir / "helper_reexport.py", "from ext_pkg import Base as A\n")
            for name, src in (("test_inherit", "import helper_base as hb\nclass Err(Exception): pass\nclass Kid(hb.Base):\n"),
                              ("test_reexport", "import unittest\nfrom helper_reexport import A\nclass Kid(A): pass\nclass Real(unittest.TestCase):\n"), ("test_ext_tc", "from ext import TestCase\nclass Kid(TestCase):\n"), ("test_shadow", "import unittest\nclass TestCase(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls): pass\nclass Kid(TestCase):\n"),
                              ("test_opaque", "import json, unittest\nclass Kid(json.JSONDecoder, unittest.TestCase):\n"), ("test_imported", "import unittest\nfrom helper_base import Base\nclass Kid(unittest.TestCase):\n"),
                              ("test_assigned", "import unittest\nclass Kid(unittest.TestCase):\n    test_alias = lambda self: None\n")):
                _write_lf(tdir / f"{name}.py", src + tests)
            with mock.patch.object(run_par, "SHARD_FILE_BYTES", 0):
                got = {n: run_par._discover_module_targets(tdir, n) for n in ("test_inherit", "test_shadow", "test_opaque", "test_imported", "test_assigned", "test_reexport", "test_ext_tc")}
            inherit = got.pop("test_inherit")
            self.assertEqual(({"test_inherit.Kid.test_inherited"} | {f"test_inherit.Kid.test_{i:02d}" for i in range(12)}, 13, 2), ({t for s in inherit for t in s}, sum(map(len, inherit)), len(inherit)))
            self.assertEqual({n: [[n]] for n in got}, got)
        pools = []
        class Pool(run_par.ThreadPoolExecutor):
            def __init__(self, max_workers): pools.append(max_workers) or super().__init__(max_workers)
        done = lambda task: (task[1], True, 1, 0, 0.0, "")
        for workers, lanes in ((1, [1]), (8, [8, 4]), (16, [12, 4])):  # 16 logical CPUs: CPU lanes plus the wait lane never exceed them
            pools.clear()
            with mock.patch.object(run_par.os, "cpu_count", return_value=16), mock.patch.object(run_par, "ThreadPoolExecutor", Pool), mock.patch.object(run_par, "_run_target", done), mock.patch.object(run_par.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "")), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, run_par.main(["--workers", str(workers)]))
            self.assertEqual(lanes, pools)
        self.assertEqual([], list((ROOT / "tools").rglob("__pycache__")) + list(td.rglob("__pycache__")))

    def test_ce9_qa_coc_pin_match_and_1_byte_tamper_fails_closed(self):
        catalog = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        qa = catalog["qa_tools"]["modops_qa_coc"]
        src_path, dll_path = ROOT / qa["source"], ROOT / qa["dll"]
        self.assertEqual((qa["source_sha256"], qa["dll_sha256"]),
                         (hashlib.sha256(src_path.read_bytes()).hexdigest(), hashlib.sha256(dll_path.read_bytes()).hexdigest()))
        with tempfile.TemporaryDirectory(prefix="ce-coc-tamper-") as tmp:
            base = Path(tmp)
            cat_file = base / "catalog.json"
            cat_file.write_text(json.dumps({"schema": "modops.modlist-catalog.v1", "entries": [], "qa_tools": {"modops_qa_coc": qa}}), encoding="utf-8")
            ctx = type("Ctx", (), {"catalogue": cat_file, "mo2": base / "mo2"})()
            (base / "mo2" / "mods").mkdir(parents=True)
            self.assertEqual(qa["dll_sha256"], wq.ensure_qa_mod(ctx)["sha256"])
            tampered_dll, raw_dll = base / "ModOpsQACoc.dll", dll_path.read_bytes()
            tampered_dll.write_bytes(bytes([raw_dll[0] ^ 1]) + raw_dll[1:])
            with mock.patch.object(wq, "QA_COC_BUILT_DLL", tampered_dll), self.assertRaises(wq.QaToolError):
                wq.ensure_qa_mod(ctx)
            tampered_src, raw_src = base / "ModOpsQACoc.cpp", src_path.read_bytes()
            tampered_src.write_bytes(bytes([raw_src[0] ^ 1]) + raw_src[1:])
            with mock.patch.object(wq, "QA_COC_SOURCE", tampered_src), self.assertRaises(wq.QaToolError):
                wq.ensure_qa_mod(ctx)

    def test_ce10_repo_layout_budgets_line_endings_tokens_and_nexus_api_allowlist(self):
        tools_dir, tests_dir = ROOT / "tools", ROOT / "tests"
        tools_py, tests_py = sorted(tools_dir.glob("*.py")), sorted(tests_dir.glob("*.py"))
        self.assertLessEqual(len(tools_py), 86)
        # M3: modops_nexus_api.py is the only tool module allowed beyond the 85 of M2.
        self.assertLessEqual(len([p for p in tools_py if p.name not in {"modops_nexus_api.py"}]), 85)
        self.assertEqual([], [p for p in tools_dir.rglob("*.py") if p.parent != tools_dir])
        self.assertEqual([], [p for ext in ("*.psc", "*.pex") for p in ROOT.rglob(ext) if ".git" not in p.parts])
        tool_lines = sum(len(p.read_bytes().splitlines()) for p in tools_py)
        self.assertLessEqual(sum(p.stat().st_size for p in tools_py) / tool_lines, 83.3)
        test_lines = sum(len(p.read_bytes().splitlines()) for p in tests_py)
        all_py = tools_py + tests_py
        combined_lines = tool_lines + test_lines
        combined_bytes = sum(p.stat().st_size for p in all_py)
        contract = json.loads((ROOT / "config" / "m2a-budget.json").read_text(encoding="utf-8"))["consolidation_contract"]["post_v1_1_0"]
        self.assertLessEqual(tool_lines, contract["ci_hard_cap_loc"])  # 37,600 since v1.5.0 M5-B (optimize, crash/save/doctor views); 86 files
        self.assertLessEqual(test_lines, contract["tests_hard_ceiling_loc"])
        self.assertLessEqual(combined_lines, contract["combined_tools_tests_ceiling_loc"])
        self.assertLessEqual(combined_bytes / combined_lines, contract["max_file_bpl"])
        legacy = {"modops_add.py", "modops_bashtags.py", "modops_compat_patches.py", "modops_conflict_patch.py", "modops_done.py",  # pre-M4 files above
                  "modops_first_run.py", "modops_owner_click.py", "modops_synthesis_install.py", "modops_visits.py", "modops_vision.py"}  # the cap: judged by the mean only
        for p in tools_py:
            raw = p.read_bytes()
            self.assertEqual(p.name in legacy, len(raw) / len(raw.splitlines()) >= contract["max_file_bpl"], p.name)  # a legacy file shrunk below the cap leaves this set
        mods = {p.stem: p for p in tools_py}
        graph = {}
        for name, path in mods.items():
            deps = set()
            for top in ast.parse(path.read_text(encoding="utf-8-sig")).body:
                for node in (ast.walk(top) if not isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else ()):
                    if isinstance(node, ast.Import): deps |= {a.name.split(".")[0] for a in node.names}
                    elif isinstance(node, ast.ImportFrom) and node.module and not node.level: deps.add(node.module.split(".")[0])
            graph[name] = sorted(d for d in deps if d in mods and d != name)
        state, cycles = {}, []
        def visit(node, stack):
            state[node] = 1
            stack.append(node)
            for nxt in graph[node]:
                if state.get(nxt) == 1: cycles.append(stack[stack.index(nxt):] + [nxt])
                elif not state.get(nxt): visit(nxt, stack)
            stack.pop()
            state[node] = 2
        for name in sorted(graph):
            if not state.get(name): visit(name, [])
        self.assertEqual([], cycles)
        for path in tools_py:
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw, path.name)
            for tok in tokenize.tokenize(io.BytesIO(raw).readline):
                self.assertFalse(tok.type == tokenize.OP and tok.string == ";", f"{path.name}:{tok.start}")

    def test_ce11_mechanized_stdlib_ps1_actions_lf_privacy_and_doc_anti_rot(self):
        tools_py = sorted((ROOT / "tools").glob("*.py"))
        # studio: the owner's optional local System One package, imported inside _studio_client from studio_root, never from PyPI
        allowed = sys.stdlib_module_names | {p.stem for p in tools_py} | {"nt", "msvcrt", "winreg", "_winapi", "studio"}
        def imported(tree):
            return {name.split(".")[0] for node in ast.walk(tree) for name in ([a.name for a in node.names] if isinstance(node, ast.Import)
                    else [node.module] if isinstance(node, ast.ImportFrom) and not node.level and node.module else [])}
        self.assertEqual(({"requests"}, set()), (imported(ast.parse("import requests, json\nfrom os import path\nfrom . import x\n")) - allowed, imported(ast.parse("import json")) - allowed))
        self.assertEqual({}, {p.name: sorted(bad) for p in tools_py if (bad := imported(ast.parse(p.read_text(encoding="utf-8-sig"))) - allowed)})
        iex = re.compile(r"\b(?:Invoke-Expression|iex)\b", re.I)
        unquoted = lambda text: re.sub(r"<#[\s\S]*?#>|'(?:''|[^'])*'|" + r'"(?:`"|[^"])*"', "''", text)  # block comments and strings may hold "#"
        uncommented = lambda text: "\n".join(line.split("#", 1)[0] for line in unquoted(text).splitlines())
        self.assertEqual((1, 0), (len(iex.findall(uncommented("$x = 'a'\niex $x # Invoke-Expression\n"))), len(iex.findall(uncommented("# never Invoke-Expression\n$index = 1\n")))))
        self.assertEqual([1, 0, 1], [len(iex.findall(uncommented(s))) for s in ('Write-Host "#"; iex $cmd\n', "<#\niex $cmd\n#>\n$a = 1\n", "$s = 'it''s #'; iex $s\n")])
        ps1 = sorted((ROOT / "tools").rglob("*.ps1"))
        self.assertTrue(ps1)
        for p in ps1:
            raw = p.read_bytes()
            self.assertEqual((True, []), (raw.startswith(b"\xef\xbb\xbf"), iex.findall(uncommented(raw.decode("utf-8-sig")))), p.name)
        uses, pinned = re.compile(r"^\s*-?\s*uses:\s*(\S+)"), re.compile(r"@[0-9a-f]{40}\b")
        self.assertEqual([True, False, False], [bool(pinned.search(s)) for s in ("actions/checkout@" + "3d3c42e5" * 5, "actions/checkout@v4", "actions/checkout@main")])
        refs = [(p.name, m.group(1)) for p in sorted((ROOT / ".github" / "workflows").glob("*.yml")) for line in p.read_text(encoding="utf-8").splitlines()
                if (m := uses.match(line.split("#", 1)[0])) and not m.group(1).startswith("./")]
        self.assertTrue(refs)
        self.assertEqual([], [r for r in refs if not pinned.search(r[1])])
        users = "Users"
        self.assertEqual([1, 1, 0, 0, 0], [len(_PRIVATE_PATH.findall(s)) for s in ("C:/" + users + "/alice/x", "/ho" + "me/alice/x", "C:/" + users + "/Public/x", "/home/<user>/x", "%USERPROFILE%\\x")])
        # tracked files only: gitignored local config and build output (config/local-settings.json, tools/launcher/obj) never ship
        tracked = [t for t in subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(ROOT), "ls-files"], check=True, capture_output=True, text=True,
                   encoding="utf-8").stdout.splitlines() if t.endswith((".py", ".json", ".yml", ".cs", ".ps1", ".md")) and (ROOT / t).is_file()]
        self.assertTrue(tracked)
        texts, hits = {}, {}
        for rel in tracked:
            raw = (ROOT / rel).read_bytes()
            self.assertNotIn(b"\r", raw, rel)
            if n := len(_PRIVATE_PATH.findall(texts.setdefault(rel, raw.decode("utf-8-sig", "replace")))): hits[rel] = n
        self.assertEqual({}, {k: n for k, n in hits.items() if n > _PRIVATE_PATH_BASELINE.get(k, 0)})
        mine = lambda me: re.compile(rf"(?im)(?:[\\/]|^){re.escape(me)}(?:[\\/\"'\s]|$)")
        self.assertEqual([1, 0, 0], [len(mine("max").findall(s)) for s in ("C:/x/max/y", "max_len = 3", "SYSTEMONE_URL")])
        service = {"public", "runner", "runneradmin", "system", "networkservice", "localservice", "user", "users", "owner", "admin", "administrator",
                   "default", "guest", "wdagutilityaccount", "dev", "test"}
        if len(me := os.environ.get("USERNAME", "")) >= 3 and me.casefold() not in service:  # the owner's account name never ships in tracked files
            self.assertEqual([], [t for t, s in texts.items() if mine(me).search(s)])
        self.assertEqual([], audit_markdown_hygiene("# Dragon Break Workshop\n\nRun the smoke tests.\n"))
        rotten = "Commit E5B1817F00 in wt-P8-R22 kept 32,497 LOC.\r\nTiers above 1000 remain unverified.\n"
        self.assertEqual(["STALE_COMMIT_SHA", "STALE_WORKTREE_PATH", "STALE_M1_LOC_CAP", "STALE_VERIFIED_TIER_1000", "CR_LINE_ENDING"], audit_markdown_hygiene(rotten))
        self.assertEqual([False] * 3, [(ROOT / n).exists() for n in (".agents", ".claude", "CLAUDE.md")])
        mds = [p for d in (ROOT, ROOT / "docs", ROOT / "tools" / "qa_coc") for p in sorted(d.glob("*.md"))]
        self.assertTrue(mds)
        self.assertEqual({}, {p.relative_to(ROOT).as_posix(): bad for p in mds if (bad := audit_markdown_hygiene(p.read_bytes().decode("utf-8")))})
        docs = {t: s for t, s in texts.items() if t.endswith(".md")}
        self.assertEqual({"AGENTS.md", "README.md", "docs/MODELS.md", "docs/SCALE-4000-GUIDE.md", "tools/qa_coc/README.md"}, set(docs))
        self.assertLessEqual((ROOT / "AGENTS.md").stat().st_size, 600)
        good, wrong = "modops.py go --profile X --size 1500", ["go --profile X --nope", "bogus", "tier-expand --promote --execute", "models --nope"]
        self.assertEqual(wrong, stale_doc_commands("\n".join([good, "`modops.py models --help`", *(f"modops.py {w}" for w in wrong)])))
        self.assertEqual(["tools/gone.py"], stale_doc_paths("`tools/gone.py`, `tools/modops.py` and `config/local-settings.json`."))
        self.assertEqual({}, {t: bad for t, s in docs.items() if (bad := stale_doc_commands(s) + stale_doc_paths(s))})
        load, readme = (lambda name: json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))), docs["README.md"]
        self.assertTrue(buttons := re.findall(r"click \*\*([^*]+)\*\*", readme))
        self.assertEqual([], [b for b in buttons if f'"{b}"' not in texts["tools/launcher/UI.cs"]])
        presets, rows = load("mcm-presets.json"), re.findall(r"(?m)^\| (.+?) \| (.+?) \| (\d+) \|$", readme.split("## Controls", 1)[1].split("\n## ", 1)[0])
        self.assertEqual([(r["feature"], r["label"], str(presets[r["preset"]][r["section"]][r["key"]])) for r in load("hotkey-defaults.json")["assignments"]], rows)
        self.assertEqual(load("tier-expansion.json")["verified_tiers"], [int(n) for n in re.findall(r"\d+", re.search(r"Live-verified tiers: ([\d, ]+)\.", readme)[1])])
        self.assertIn(f"upstream commit `{wq.QA_COC_UPSTREAM_COMMIT}`", docs["tools/qa_coc/README.md"])
        with tempfile.TemporaryDirectory() as tmp:  # the update scan keys Nexus tools "nexus/<modid>"; a renamed label must still match
            _write_lf(Path(tmp) / "modops/tool-updates.json", json.dumps({"updates": [{"name": "old label", "repo": "nexus/30379", "available": "9.9"}]}))
            self.assertEqual({"skse": "9.9"}, {r["id"]: r["available"] for r in modops.tool_engine.tool_registry_status(mock.Mock(mo2=tmp)) if r["available"]})
        entries = load("modlist-catalog.json")["entries"]
        self.assertEqual([], [(e.get("name"), f) for e in entries for f in ("requires", "patch_for") if f in e and not (isinstance(e[f], list) and all(isinstance(x, str) and x for x in e[f]))])
        def junction_without_create(tree):
            return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "object" and len(n.args) > 1
                    and isinstance(n.args[1], ast.Constant) and n.args[1].value == "is_junction" and not any(k.arg == "create" and getattr(k.value, "value", None) is True for k in n.keywords)]
        self.assertEqual(([3], []), (junction_without_create(ast.parse("\n\nmock.patch.object(Path, 'is_junction', return_value=False)\n")), junction_without_create(ast.parse("mock.patch.object(Path, 'is_junction', create=True)\n"))))
        self.assertEqual({}, {p.name: bad for p in sorted((ROOT / "tests").glob("*.py")) if (bad := junction_without_create(ast.parse(p.read_text(encoding="utf-8-sig"))))})
