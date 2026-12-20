"""Wave U1 (master audit 2026-12-14): positive and counterexample tests for GAP-1..GAP-12."""
import inspect, json, os, struct, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
from _helpers import U32, bsa_file, group, plugin_bytes, record, sub, z
import modops_add as add, modops_finalscan as fs, modops_model_translate as mt, modops_size as R, modops_sources as src
import modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs, modops_worldqa as wq
import test_m4_renewal_and_pipeline as _m4, test_smoke_translate as _t

DESC_EN = "0x800~A.esp|An expensive golden bowl\n0x801~A.esp|一個昂貴的金碗\n; 0x802~A.esp|A commented row\n0x803~A.esp|\n"


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class DescIniGateTests(FakeMO2, unittest.TestCase):  # GAP-1a/b/c
    mod, profile = _t.GapSmoke.mod, _t.GapSmoke.profile

    def weapon_plugin(self, text):
        return plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("Id800")), sub("FULL", z(text))]))])

    def test_finalscan_counts_and_fails_on_english_desc_rows(self):
        self.mod("Base", {"A.esp": self.weapon_plugin("鐵劍"), "Bowl_DESC.ini": DESC_EN})
        self.profile(["Base"], ["A.esp"])
        rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((False, 1, 0, 1), (rep["ok"], rep["counts"]["desc_ini_english_left"], rep["counts"]["english_left"], rep["desc_ini"]["english_left"]))
        self.mod("Base", {"Bowl_DESC.ini": DESC_EN.replace("An expensive golden bowl", "一個昂貴的碗")})
        rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((True, 0), (rep["ok"], rep["counts"]["desc_ini_english_left"]))
        self.assertIn("desc_ini_english_left", modops.FINALSCAN_ZERO)

    def test_model_todo_queues_each_english_desc_row_once(self):
        _w(p := self.base / "M" / "Bowl_DESC.ini", DESC_EN + "0x804~A.esp|An expensive golden bowl\n")
        winners = {"bowl_desc.ini": ("Desc Mod", p), "sub/deep_desc.ini": ("Desc Mod", p)}
        self.assertEqual(2, len(tr.desc_ini_report(winners, limit=None)["samples"]))
        self.assertEqual(1, len(tr.desc_ini_report(winners, limit=1)["samples"]))
        todo = mt._mod_todo(SimpleNamespace(gaps=[], parsed=[], winners=winners), known={}, index=None)
        self.assertEqual([("An expensive golden bowl", "Desc Mod")], [(r["en"], r["mod"]) for r in todo])
        self.assertEqual([], mt._mod_todo(SimpleNamespace(gaps=[], parsed=[], winners=winners), known={"An expensive golden bowl": "金碗"}, index=None))
        self.assertEqual([], mt._mod_todo(SimpleNamespace(gaps=[], parsed=[]), known={}, index=None))  # no winners: no DESC rows


MCMU = ("[General]\r\nbOverwriteInvalidScripts = 1\r\n\r\n[Language]\r\n# Format for the rename menu title.\r\n"
        + "".join(f"{k}_English = {v}\r\n{k}_Chinese = 中文\r\n{k}_French = Fr {k}\r\n" for k, v in (
            ("RenameMenu", "Rename: %s"), ("AutoSort", "+ Auto sort"), ("DisableMenu", "+ Disable menu"), ("EnableMenu", "+ Enable menu"),
            ("PlaceFirst", "> Place first"), ("PlaceAfter", "> Place after: %s"), ("ResetWarning", "Choose whether to fully reset."),
            ("ResetWarningAll", "Full reset"), ("ResetWarningMarkers", "Rebuild indexing"))))
HW = {"width": 1920, "height": 1080, "refresh_hz": 60, "vrr": None, "gpu": "AMD", "vram_mib": 8192, "cpu_cores": 8, "ram_bytes": 32 * 2**30}


class McmUnlockedLanguageTests(FakeMO2, unittest.TestCase):  # GAP-2
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        for rel, text in {"Engine/SKSE/Plugins/EngineFixes.toml": "[Patches]\n", "Display/SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\n"}.items(): _w(self.mo2 / "mods" / rel, text)

    def test_tune_writes_cht_english_keys_and_keeps_other_languages(self):
        _w(self.mo2 / "mods/MCMU/SKSE/Plugins/MCM-Unlocked.dll", b"x")
        _w(ini := self.mo2 / "mods/MCMU/SKSE/Plugins/MCM-Unlocked.ini", MCMU)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+MCMU\n+Engine\n+Display\n")
        st.tune(self.ctx, hardware=HW)
        text, cht = ini.read_bytes().decode("utf-8"), json.loads((Path(st._modops().ROOT) / "config/cht-skse-ui.json").read_text(encoding="utf-8"))["mcm_unlocked"]
        self.assertEqual(9, len(cht))
        for k, v in cht.items():
            self.assertIn(f"{k} = {v}\r\n", text)
            self.assertEqual(v.count("%s"), MCMU.split(f"{k} = ", 1)[1].split("\r\n", 1)[0].count("%s"), k)  # placeholders kept
        self.assertEqual([l for l in MCMU.splitlines() if "_English" not in l and "bOverwrite" not in l], [l for l in text.splitlines() if "_English" not in l and "bOverwrite" not in l])
        self.assertIn("bOverwriteInvalidScripts = 0", text)
        first = ini.read_bytes()
        res = st.tune(self.ctx, hardware=HW)
        self.assertEqual(first, ini.read_bytes())
        self.assertFalse(any(f["changed"] for f in res["files"] if f["path"] == str(ini)))

    def test_no_mcm_unlocked_writes_nothing(self):
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Engine\n+Display\n")
        st.tune(self.ctx, hardware=HW)
        self.assertEqual([], list(self.mo2.rglob("MCM-Unlocked.ini")))


def _modal_plugin(edid="XQ_MsgIntro", modal=1, sge=1, script=b"XQ_Script"):
    vmad = struct.pack("<HHH", 5, 2, 1) + struct.pack("<H", len(script)) + script + b"\x01\x00\x00"
    return plugin_bytes([group("MESG", record("MESG", 0x800, [sub("EDID", z(edid)), sub("DNAM", U32(modal))])),
                         group("QUST", record("QUST", 0x801, [sub("EDID", z("XQ_Quest")), sub("VMAD", vmad), sub("DNAM", struct.pack("<HBB", sge | 0x100, 0, 0) + b"\0" * 8)]))])


def _funcs(depth=2, prop="XQ_MsgIntro", root="OnInit"):
    chain = [root] + [f"Hop{i}" for i in range(1, depth + 1)]
    rows = [(a, [(23, [b, "self", "::NoneVar"])], [], []) for a, b in zip(chain, chain[1:])]
    return [*rows, (chain[-1], [(23, ["Show", f"::{prop}_var", "::temp0"])], [], [])], []


class StartupModalGateTests(FakeMO2, unittest.TestCase):  # GAP-3 CE-L9
    def run_gate(self, files, funcs=None, mods=("Modal",)):
        for rel, data in files.items(): _w(self.mo2 / "mods" / "Modal" / rel, data)
        with mock.patch.object(tr, "_pex_parse", lambda data: funcs or _funcs()):
            return [r["problem"] for r in vfs.audit_live_counterexamples(self.mo2 / "mods", list(mods)) if r["id"] == "CE-L9"]

    def test_intro_modal_reached_from_startup_event_fires_loose_and_bsa(self):
        self.assertEqual(["Modal.esp: XQ_Script shows a modal intro MESG at startup"], self.run_gate({"Modal.esp": _modal_plugin(), "scripts/XQ_Script.pex": b"PEX"}))
        (self.mo2 / "mods/Modal/scripts/XQ_Script.pex").unlink()
        self.assertEqual(1, len(self.run_gate({"Modal.bsa": bsa_file({"scripts/xq_script.pex": b"PEX"})}, funcs=_funcs(0, root="OnUpdate"))))

    def test_counterexamples_stay_silent(self):
        pex = {"scripts/XQ_Script.pex": b"PEX"}
        for name, plugin, funcs in (("notification MESG", _modal_plugin(modal=0), None), ("quest not start-game-enabled", _modal_plugin(sge=0), None),
                                    ("three hops", _modal_plugin(), _funcs(3)), ("not an intro", _modal_plugin(edid="XQ_MsgHire"), _funcs(prop="XQ_MsgHire")),
                                    ("menu event", _modal_plugin(), _funcs(root="OnActivate")), ("script not on the quest", _modal_plugin(script=b"XQ_Other"), None)):
            with self.subTest(name):
                self.assertEqual([], self.run_gate({"Modal.esp": plugin, **pex}, funcs))
        self.assertEqual([], self.run_gate({"Modal.esp": _modal_plugin(), **pex}, mods=()))  # disabled mod
        (self.mo2 / "mods/Modal/Modal.esp").rename(self.mo2 / "mods/Modal/ModOps - CHT Fill - Modal.esp")
        self.assertEqual([], self.run_gate(pex))  # owned CHT fill copies repeat their source
        real = vfs.read_json_or
        allow = lambda p, d=None: {"startup_modal_allowlist": [{"plugin": "Modal.esp", "script": "xq_script", "reason": "t"}]} if Path(p).name == "log-gate-allowlists.json" else real(p, d)
        (self.mo2 / "mods/Modal/ModOps - CHT Fill - Modal.esp").rename(self.mo2 / "mods/Modal/Modal.esp")
        with mock.patch.object(vfs, "read_json_or", allow): self.assertEqual([], self.run_gate(pex))

    def test_live_allowlist_entries_carry_reasons(self):
        rows = json.loads((Path(st._modops().ROOT) / "config/log-gate-allowlists.json").read_text(encoding="utf-8"))["startup_modal_allowlist"]
        self.assertTrue(rows and all(r.get("plugin") and r.get("script") and r.get("reason") for r in rows))


OAR = "meshes/actors/character/animations/OpenAnimationReplacer/Pack/{}/config.json"


class OarRequiredPluginTests(FakeMO2, unittest.TestCase):  # GAP-4b CE-L10
    def gate(self, enabled):
        return [r["problem"] for r in vfs.audit_live_counterexamples(self.mo2 / "mods", enabled) if r["id"] == "CE-L10"]

    def test_required_plugin_needs_a_winning_dll_literal(self):
        _w(self.mo2 / "mods/OAR/SKSE/Plugins/OpenAnimationReplacer-Math.dll", b"MZ..OpenAnimationReplacer-Math\0..")
        _w(self.mo2 / "mods/Math/" / OAR.format("a"), json.dumps({"conditions": [{"condition": "Compare", "requiredPlugin": "OpenAnimationReplacer-Math"}]}))
        _w(self.mo2 / "mods/Ray/" / OAR.format("b"), json.dumps({"conditions": [{"requiredPlugin": "Open Animation Replacer - RaySense"}]}))
        _w(self.mo2 / "mods/User/" / OAR.format("c").replace("config.json", "user.json"), '{"requiredPlugin": "Missing Plugin"}')
        self.assertEqual([], self.gate(["OAR", "Math"]))
        self.assertEqual(["Open Animation Replacer - RaySense"], [p.split("'")[1] for p in self.gate(["OAR", "Math", "Ray"])])
        self.assertEqual(["Missing Plugin"], [p.split("'")[1] for p in self.gate(["OAR", "User"])])
        self.assertEqual(1, len(self.gate(["Math"])))  # the DLL's mod disabled


class RuntimeBlocklistTests(FakeMO2, unittest.TestCase):  # GAP-4a, GAP-10
    def test_gog_only_file_names_are_bad_runtime(self):
        for txt, bad in (("EAE 3.0.4 - GOG", True), ("GOG version", True), ("Steam and GOG", False), ("1.7.104 (also GOG)", False), ("GOGGLES", False),
                         ("GOG and Steam", False), ("Not for GOG", False), ("For personal use only", False), ("SE only", True)):
            with self.subTest(txt): self.assertEqual(bad, src._bad_rt(txt))

    def test_blocked_modids_and_names_never_curate_or_enable(self):
        cfg = json.loads(src.RENEWAL_SLOTS_FILE.read_text(encoding="utf-8"))
        self.assertTrue({"166751", "97221", "175514", "71123", "63725", "145164", "152794", "52963", "44010", "86467", "21703", "34148", "39412", "34620", "47377", "135771"} <= set(cfg["blocked_modids"]) and all(cfg["blocked_modids"].values()))
        blocked = src.blocked_fn()
        for e, want in (({"modid": 166751}, True), ({"modid": 12604}, False), ({"name": "steel oath", "modid": None}, True),
                        ({"repo": "Exit-9B/MapMarkerFramework"}, True), ({"name": "Steel Oath Patch"}, False), ({}, False)):
            with self.subTest(e): self.assertEqual(want, blocked(e))
        for n in ("dMenu NG", "Keep Me"): (self.mo2 / "mods" / n).mkdir(parents=True)
        modops.write_profile(self.ctx, [self.entry("dMenu NG", modid=166751), self.entry("Keep Me", modid=12604)])
        rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-dMenu NG" in rows and "+Keep Me" in rows, rows)

    def test_run29c_input_hijack_orphan_and_superseded_mods_are_excluded(self):
        cfg = json.loads(src.RENEWAL_SLOTS_FILE.read_text(encoding="utf-8"))
        self.assertTrue({"60878", "168593", "86467"} <= set(cfg["blocked_modids"]))
        self.assertNotIn("One Click Power Attack NG active", cfg["blocked_modids"]["86467"])
        pats = src._excl(cfg, [{"name": "BFCO - Attack Behavior Framework 3.100.11", "enabled": True}])
        for name, bad in (("One Click Power Attack NG", True), ("One Click Power Attack", True), ("(Superseded) Leviathan Animations - Sprint", True),
                          ("First Person Combat Animations Overhaul (superceded)", True), ("BFCO - Attack Behavior Framework 3.100.11", False),
                          ("Witcher-Style Power Attack Animation", False), ("Leviathan Animations II - Sprint 2.4", False)):
            with self.subTest(name): self.assertEqual(bad, any(p.search(name) for p in pats))


SP = "SKSE/Plugins/SkyPatcher/weapons/WACCF.ini"


class SkyPatcherWiringTests(FakeMO2, unittest.TestCase):  # GAP-5
    def test_go_writes_enables_and_retires_the_overlay(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        _w(self.mo2 / "mods/WACCF" / SP, "filterByWeapons=Skyrim.esm|0x12EB7:fullName=~Iron Sword~\n; filterByWeapons=x:fullName=~Comment~\nfilterByWeapons=Skyrim.esm|0x1:fullName=~鐵劍~\n")
        modops.write_text(ml := self.ctx.profile_dir / "modlist.txt", "# header\n+WACCF\n")
        self.assertEqual(["CE-L3"], [r["id"] for r in vfs.live_counterexamples(self.ctx)])
        self.assertEqual(1, len(modops.go_skypatcher_names(self.ctx)))
        self.assertEqual(["# header", "+" + modops.SP_NAMES_MOD, "+WACCF"], ml.read_text(encoding="utf-8").splitlines())
        out = (self.mo2 / "mods" / modops.SP_NAMES_MOD / SP).read_text(encoding="utf-8")
        self.assertEqual("; filterByWeapons=x:fullName=~Comment~\nfilterByWeapons=Skyrim.esm|0x1:fullName=~鐵劍~\n", out)
        self.assertEqual([], vfs.live_counterexamples(self.ctx))
        modops.go_skypatcher_names(self.ctx)
        self.assertEqual(2, ml.read_text(encoding="utf-8").count("+"))  # idempotent
        modops.write_text(ml, "# header\n+" + modops.SP_NAMES_MOD + "\n-WACCF\n")
        self.assertEqual([], modops.go_skypatcher_names(self.ctx))
        self.assertEqual(["# header", "-WACCF"], ml.read_text(encoding="utf-8").splitlines())
        self.assertEqual([], list((self.mo2 / "mods" / modops.SP_NAMES_MOD).rglob("*.ini")))
        self.assertIn("go_skypatcher_names(ctx)", inspect.getsource(modops.go_cht_fill))


HEAD = "plugin OpenAnimationReplacer.dll (00000001 OpenAnimationReplacer 03020010) loaded correctly (handle 2)\nplugin Ahzaab's Plugin.dll (00000001 x 01) loaded correctly (handle 1)\n"
OPEN8 = HEAD + "dispatch message (5) to plugin listeners\nsending message type 5 to plugin 1\ndispatched message.\ndispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\nsending message type 8 to plugin 2\n"


class DataLoadedTests(FakeMO2, unittest.TestCase):  # GAP-6a/b
    def test_frame_close_and_stall_attribution(self):
        self.assertEqual({"plugin": "OpenAnimationReplacer.dll", "handle": 2}, st._data_loaded_stall(OPEN8))
        self.assertIsNone(st._data_loaded_stall(OPEN8 + "dispatched message.\n"))
        nested = OPEN8 + "dispatch message (77) to plugin listeners\nsending message type 77 to plugin 1\ndispatched message.\n"
        self.assertEqual((False, "2"), st._dispatch8(nested))  # a foreign frame closing inside (8) is not the (8) close
        self.assertEqual((True, "2"), st._dispatch8(nested + "dispatched message.\n"))
        early = OPEN8.replace("sending message type 8 to plugin 2\n", "dispatch message (0) to plugin listeners\nsending message type 8 to plugin 2\n") + "dispatched message.\n"
        self.assertEqual((True, "2"), st._dispatch8(early))  # an early-return dispatch logs no close
        self.assertEqual((False, None), st._dispatch8(HEAD + "dispatch message (5) to plugin listeners\n"))
        self.assertEqual("Ahzaab's Plugin.dll", st._data_loaded_stall(OPEN8.replace("plugin 2\n", "plugin 1\n").rsplit("sending", 1)[0])["plugin"])
        _w(log := Path(self.ctx.ini) / "SKSE/skse64.log", OPEN8)
        self.assertFalse(st._data_loaded(self.ctx, 0))
        _w(log, OPEN8 + "dispatched message.\n")
        self.assertTrue(st._data_loaded(self.ctx, 0) and not st._data_loaded(self.ctx, log.stat().st_mtime + 60))
        run = inspect.getsource(wq._run)
        self.assertLess(run.index('stop_run("KDATALOADED_STALL"'), run.index('stop_run("MAIN_MENU_TIMEOUT"'))


class G7GateFixTests(FakeMO2, unittest.TestCase):  # Gate G7 review fixes
    def test_multi_runtime_gog_lines_are_not_gog_only(self):
        for txt, bad in (("Compatible with SE, AE, and GOG", False), ("NG (SE/AE/GOG/VR)", False), ("AE / SE / GOG", False), ("1.5.97 / 1.6.640 / 1.6.1170 / GOG", False),
                         ("Works on SE and GOG", False), ("EAE 3.0.4 - GOG", True), ("MyMod SE - GOG", True), ("GOG version", True)):
            with self.subTest(txt): self.assertEqual(bad, bool(add.BAD_RUNTIME.search(txt)))

    def test_dispatch8_depth2_early_return_and_custom_type8(self):
        deep = OPEN8 + "dispatch message (100) to plugin listeners\nsending message type 100 to plugin 1\ndispatch message (3) to plugin listeners\ndispatched message.\nsending message type 8 to plugin 1\n"
        self.assertEqual((True, "1"), st._dispatch8(deep + "dispatched message.\n"))
        custom = OPEN8 + "dispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\ndispatched message.\n"
        self.assertEqual((False, "2"), st._dispatch8(custom))  # a plugin's own type 8 inside kDataLoaded neither closes it nor moves last
        self.assertEqual((True, "2"), st._dispatch8(custom + "dispatched message.\n"))

    def test_dispatch8_same_type_early_return_and_init_complete(self):  # Run 28: SmoothCam early-returned (0) inside kPostLoad (0)
        d, e = (lambda t: f"dispatch message ({t}) to plugin listeners\n"), "dispatched message.\n"
        s = lambda t, *hs: "".join(f"sending message type {t} to plugin {h}\n" for h in hs)
        pre, post = d(0) + s(0, 1, 2) + d(0) + d(0) + s(0, 3) + e, d(8) + s(8, 1, 3) + e
        self.assertEqual((True, "3"), st._dispatch8(HEAD + pre + post))
        self.assertEqual((False, "3"), st._dispatch8(HEAD + pre + post[:-len(e)]))
        real = "SKSE64 runtime: initialize (version = 2.3.1)\n" + HEAD + pre
        self.assertEqual((False, None), st._dispatch8(real + post))  # still inside SKSE64_Initialize
        self.assertEqual((True, "3"), st._dispatch8(real + "init complete\nhooked dinput\n" + post))
        nested = d(0) + s(0, 1, 2) + d(0) + s(0, 99) + e + d(77) + s(77, 1) + d(999) + s(77, 2) + e  # real nested (0) to fresh handle 99
        self.assertEqual((True, "1"), st._dispatch8(HEAD + nested + e + d(8) + s(8, 1) + e))
        self.assertEqual((False, None), st._dispatch8(HEAD + nested + d(8) + s(8, 1) + e + s(0, 3)))  # outer (0) sends again: that (8) was custom
        custom = OPEN8 + d(8) + s(8, 3) + e  # custom (8) to fresh handle 3, or an early return and kDataLoaded's own send
        self.assertEqual((False, "2"), st._dispatch8(custom))
        self.assertEqual((True, "2"), st._dispatch8(custom + e))
        self.assertEqual((True, "3"), st._dispatch8(custom + d(5) + s(5, 1) + e))
        self.assertEqual((False, "4"), st._dispatch8(custom + d(5) + s(5, 1) + e + s(8, 4)))  # (8) kept sending: it never closed
        boot = "SKSE64 runtime: initialize\n" + HEAD + d(0) + s(0, 1) + d(8) + s(8, 1) + e + e  # custom (8) in kPostLoad
        self.assertEqual((False, None), st._dispatch8(boot))
        self.assertEqual((True, "2"), st._dispatch8(boot + "init complete\nhooked dinput\n" + d(8) + s(8, 1, 2) + e))
        ic = "init complete\n"  # G12: multi-level early returns, chain refutation, reset settle, cross-type propagation
        self.assertEqual((True, "2"), st._dispatch8(d(0) + s(0, 1) + d(0) + s(0, 2) + d(0) + s(0, 3) + e + d(8) + s(8, 1, 2) + e))
        self.assertEqual((True, "3"), st._dispatch8(ic + d(8) + s(8, 1) + d(8) + s(8, 2) + d(8) + s(8, 3) + e + d(5) + s(5, 1) + e))
        self.assertEqual((False, "2"), st._dispatch8(ic + d(8) + s(8, 1, 2) + d(8) + s(8, 99, 1) + e + d(5) + s(5, 1) + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(8) + s(8, 2) + d(8) + s(8, 99, 1) + e + d(5) + s(5, 1) + e))
        self.assertEqual((True, "3"), st._dispatch8(ic + d(8) + s(8, 1, 2) + d(8) + s(8, 3) + e + "Reading translations from Interface\\Translations\\foo.txt\n"))
        cross = d(99) + s(99, 1) + d(0) + s(0, 1) + d(0) + s(0, 2) + d(0) + s(0, 3) + e + e + d(8) + s(8, 1) + e
        self.assertEqual((True, "1"), st._dispatch8(cross))
        self.assertEqual((False, None), st._dispatch8(cross + e))
        rt = "Reading translations from Interface\\Translations\\foo.txt\n"  # G12 R2: fresh 0-listener closes, handle refutation
        self.assertEqual((True, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(99) + e + rt))
        zero = ic + d(0) + s(0, 1) + d(0) + e + d(8) + s(8, 1) + e
        self.assertEqual((True, "1"), st._dispatch8(zero + rt))
        self.assertEqual((False, None), st._dispatch8(zero))  # no reset: zero may be an open outer d(0) holding a 0-listener d(0) and a custom d(8)
        self.assertEqual((True, "2"), st._dispatch8(ic + d(8) + s(8, 3, 1) + d(8) + s(8, 3) + d(99) + e + s(8, 2) + e + rt))  # Neon R3 / Carbon R3
        self.assertEqual((True, "2"), st._dispatch8(ic + d(8) + s(8, 3, 1) + d(8) + s(8, 3) + d(8) + s(8, 4) + e + s(8, 2) + e + rt))
        self.assertEqual((True, "1"), st._dispatch8(ic + d(0) + s(0, 3, 1) + d(0) + s(0, 3) + d(99) + e + s(0, 2) + e + d(8) + s(8, 1) + e + rt))
        self.assertEqual((False, None), st._dispatch8(ic + d(1) + s(1, 6) + d(99) + e + d(8) + s(8, 1) + e))
        self.assertEqual((True, "1"), st._dispatch8(ic + d(1) + s(1, 6) + d(99) + e + d(8) + s(8, 1) + e + rt))
        self.assertEqual((True, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(99) + s(99, 1, 2) + d(8) + s(8, 1) + d(5) + e + d(99) + s(99, 2) + e + e + rt))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(8085) + s(8085, 2) + d(5) + s(5, 5) + d(5) + s(5, 1) + e + d(5) + s(5, 3) + e + e + d(0)))
        self.assertEqual((True, "3"), st._dispatch8(ic + d(8) + s(8, 4) + d(8) + s(8, 4) + d(5) + e + s(8, 3) + e + rt))
        self.assertEqual((True, "5"), st._dispatch8(ic + d(8) + s(8, 5) + d(8) + s(8, 4) + d(8) + s(8, 3) + d(8) + e + e + e + d(4)))
        self.assertEqual((False, "2"), st._dispatch8(OPEN8 + d(100) + s(100, 1) + d(3) + e + e))  # mid-load standard streaming prefixes
        self.assertEqual((False, "2"), st._dispatch8(OPEN8 + d(1) + s(1, 1) + d(0) + s(0, 6) + d(0) + s(0, 1) + d(99) + e + s(0, 3) + e + e + e))
        self.assertEqual((True, "1"), st._dispatch8(ic + "".join(d(0) + s(0, k) for k in range(1, 101)) + e + e + d(8) + s(8, 1) + e))  # 100-layer stress
        self.assertEqual((True, "1"), st._dispatch8(ic + "".join(d(8) + s(8, k) for k in range(1, 101)) + e + e + rt))
        self.assertEqual((True, "4"), st._dispatch8(ic + d(8) + s(8, 3) + d(8) + s(8, 5, 3) + d(8) + s(8, 1) + e + s(8, 5, 4) + e + d(5) + s(5, 4) + e))
        self.assertEqual((False, "2"), st._dispatch8(OPEN8 + d(0) + e + d(8085) + s(8085, 58) + e))  # skse64.log L2417-2435: still inside kDataLoaded
        self.assertEqual((True, "58"), st._dispatch8(ic + d(2) + s(2, 4) + d(100) + e + d(8) + s(8, 1, 58) + d(0) + e + e + rt))  # Carbon R4
        self.assertEqual((False, "4"), st._dispatch8(ic + d(8) + s(8, 3) + d(99) + s(8, 4) + d(5) + s(5, 5) + d(5) + s(5, 1) + e + e))
        self.assertEqual((False, "2"), st._dispatch8(HEAD + d(8) + s(8, 1) + d(100) + s(8, 2) + d(1) + s(1, 1) + d(0) + s(0, 6) + d(0) + s(0, 1) + d(99) + e + s(0, 3) + e + e + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(5) + s(5, 2) + d(5) + s(5, 3) + d(0) + e + s(5, 3) + e + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(5) + s(5, 2) + d(5) + s(5, 3) + d(5) + s(5, 4) + e + s(5, 3) + e + e))
        self.assertEqual((True, "1"), st._dispatch8(ic + "".join(d(0) + s(0, k) for k in range(1, 27)) + e + d(8) + s(8, 1) + "".join(d(99) + e for _ in range(30)) + e))  # Neon R4: r_e >= 25 dedup stress
        hd = "hooked dinput\n"  # Neon R5, Carbon R5, live-handle non-top8 chain refutation
        self.assertEqual((True, "1"), st._dispatch8(ic + d(0) + s(0, 3) + d(0) + s(0, 3) + d(1) + e + d(8) + s(8, 1) + e + rt))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(0) + s(0, 1) + d(8) + s(8, 1) + e + e + hd + d(8) + s(8, 1) + d(5) + s(5, 2) + d(5) + s(5, 3) + d(0) + e + s(5, 3) + e + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(8) + s(8, 1) + e + d(5) + s(5, 2) + d(5) + s(5, 3) + d(0) + e + s(5, 3) + e + e))
        self.assertEqual((True, "58"), st._dispatch8(ic + d(6) + s(6, 1) + d(6) + s(6, 1) + e + d(8) + s(8, 58) + e + rt))
        self.assertEqual((True, "6"), st._dispatch8(ic + d(8) + s(8, 4) + d(2) + s(2, 1) + d(2) + s(2, 1) + e + s(8, 6) + e))
        self.assertEqual((True, "2"), st._dispatch8(ic + d(8) + s(8, 1) + d(8) + s(8, 1) + s(8, 2) + d(99) + s(99, 1) + e + e + rt))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + d(8) + e + d(5) + s(5, 2) + d(5) + s(5, 3) + d(5) + s(5, 4) + e + s(5, 3) + e + e))
        self.assertEqual((False, None), st._dispatch8(ic + d(77) + s(77, 1) + d(5) + s(5, 2) + d(8) + e + d(5) + s(5, 6) + d(1) + e + e + e + d(8) + e))
        self.assertEqual((False, None), st._dispatch8(ic + hd + d(1) + s(1, 99) + d(1) + s(1, 3) + d(8) + s(1, 3) + e + d(8) + e))
        self.assertEqual((False, None), st._dispatch8(ic + d(0) + s(0, 53) + d(0) + s(0, 99, 53) + e + d(8) + s(8, 1) + e))
        t799 = ic + d(6) + s(6, 1) + d(1) + s(6, 4) + d(8085) + e + d(8) + e + rt  # Carbon R6
        self.assertEqual((False, None), st._dispatch8(t799))
        self.assertEqual((False, "58"), st._dispatch8(t799 + d(8) + s(8, 58)))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(6) + s(6, 2) + d(8) + e + d(8) + s(8, 5) + d(99) + e + e + rt + d(1) + e + d(8) + s(8, 1) + d(-1)))
        self.assertEqual((True, "1"), st._dispatch8(ic + d(6) + s(6, 58) + d(6) + s(6, 58) + d(8) + e + d(8) + s(8, 1) + d(5) + e + d(99) + e + rt))
        self.assertEqual((True, "58"), st._dispatch8(ic + d(8) + s(8, 2) + d(1) + e + d(8) + s(8, 58) + d(0) + e + e + rt))
        self.assertEqual((True, "3"), st._dispatch8(ic + d(8) + s(8, 4) + d(8) + s(8, 3) + e + d(99) + e + rt))  # Neon R6 P2
        self.assertEqual((False, None), st._dispatch8(ic + "".join(d(0) + s(0, (k % 3) + 1) for k in range(30)) + e + d(8) + s(8, 1) + "".join(d(99) + e for _ in range(30)) + e))  # Neon R6 P1: repeated-handle stress
        self.assertEqual((False, "2"), st._dispatch8(ic + d(8) + "".join(s(8, (k % 3) + 1) + d(8) for k in range(1, 20)) + s(8, 99) + e + "".join(d(99) + e for _ in range(30))))
        self.assertEqual((False, "0"), st._dispatch8(ic + "".join(d(8) + s(8, k % 3) for k in range(30)) + e * 15))  # every frame sent, so none early-returned: outermost (8) still open
        self.assertEqual((False, None), st._dispatch8(ic + d(6) + s(6, 1) + d(1) + s(6, 4) + d(8085) + e + d(8) + e + hd + d(0) + d(1) + e))  # Neon R7 P0-1
        base_n7 = ic + d(1) + s(1, 4) + d(6) + e + d(8) + s(8, 2) + d(0) + e + e + rt  # Neon R7 P1-1
        for tail in ("", d(8), d(8) + s(8, 99) + e): self.assertEqual((True, "2"), st._dispatch8(base_n7 + tail))
        self.assertEqual((False, None), st._dispatch8(ic + d(77) + s(77, 1) + d(5) + s(5, 2) + d(8) + e + d(5) + s(5, 6) + d(1) + e + e + e + d(8) + e + rt))  # Carbon R7 P0-A
        mid_c7 = ic + d(6) + s(6, 1) + d(8) + s(8, 9) + e + s(6, 4) + d(5) + e + d(8) + s(8, 2) + e + d(1) + e + rt + d(99) + s(99, 1) + d(1) + e + d(8) + s(8, 58)  # Carbon R7 P0-B
        self.assertEqual((False, "58"), st._dispatch8(mid_c7))
        self.assertEqual((True, "58"), st._dispatch8(mid_c7 + e + rt))
        self.assertEqual((True, "99"), st._dispatch8(ic + "".join(d(0) + s(0, k) for k in range(1, 7)) + s(0, 1, 2, 3, 4) + e + s(0, 5, 6) + e + d(8) + s(8, 99) + e))  # Carbon R7 P1
        self.assertEqual((True, "99"), st._dispatch8(ic + "".join(d(70 + i) + s(70 + i, 1) for i in range(8)) + "".join(d(0) + s(0, k) for k in range(1, 51)) + s(0, *range(1, 41)) + e + s(0, *range(41, 51)) + e + e * 8 + d(8) + s(8, 99) + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + d(8) + s(8, 1) + "".join(d(i + 10) + s(i + 10, 1) + d(99) + e for i in range(40)) + "".join(d(500) + e for _ in range(50))))  # Neon R7 P0-2: linear-time stress
        self.assertEqual((False, "37"), st._dispatch8(ic + hd + d(0) + rt + d(8) + s(8, 1) + d(99) + s(99, 9) + d(8) + e + d(8) + s(8, 37) + d(99) + s(99, 6, 11, 16) + e + d(6)))  # op k[4] > 1 tie-breaker
        n8 = ic + hd + d(8) + s(8, 2) + d(1) + s(1, 15) + d(8) + s(8, 5) + d(8) + s(8, 4) + e + e + e + d(5) + s(5, 1)  # Neon R8 P0-2
        for tail in ("", e): self.assertEqual((False, "2"), st._dispatch8(n8 + tail))
        self.assertEqual((False, "2"), st._dispatch8(ic + hd + d(8) + s(8, 1) + d(99) + s(8, 2) + d(8) + s(8, 5) + d(8) + s(8, 4) + e + e + d(5) + s(5, 1) + e))  # clean nested-8 after non-8 early return
        b2 = base_n7 + d(8) + s(8, 58) + d(1) + s(1, 1) + d(2) + s(2, 1)  # Neon R8 P1: buried second top-level d(8)
        self.assertEqual((False, "58"), st._dispatch8(b2))
        self.assertEqual((True, "2"), st._dispatch8(b2 + e * 3))
        self.assertEqual((True, "250"), st._dispatch8(ic + hd + d(0) + "".join(s(0, (i % 250) + 1) for i in range(2500)) + e + d(8) + "".join(s(8, (i % 250) + 1) for i in range(2500)) + e))  # Neon R8 P0-1: shared live, linear memory
        brancher = "".join(d(100 + i) + s(100 + i, 1) + d(100 + i) + s(100 + i, 2) for i in range(9)) + e * 18
        self.assertEqual((False, "99"), st._dispatch8(ic + hd + d(8) + s(8, 1) + d(0) + s(0, 1) + d(0) + s(0, 2) + e + s(8, 2) + brancher + s(8, 99)))  # Carbon R9 P0-1A
        self.assertEqual((False, "58"), st._dispatch8(ic + d(1) + s(1, 1) + d(999) + brancher + d(8) + s(8, 7) + e + s(1, 99) + e + rt + d(8) + s(8, 58)))  # Carbon R9 P0-1B
        self.assertEqual((True, "1"), st._dispatch8(ic + "".join(d(0) + s(0, (k % 5) + 1) for k in range(1600)) + e * 1600 + d(8) + s(8, 1) + e))  # Carbon R9 P1-1: m=1600 linear-time RLE
        self.assertEqual((True, "99"), st._dispatch8(ic + "".join(d(0) + s(0, k) for k in range(1, 121)) + d(55) * 18 + s(0, 999) + e * 18 + d(8) + s(8, 99) + e + (d(99) + e) * 100 + rt))  # Neon R10 P2: forced-ER req kept
        inner = ""
        for i in reversed(range(16)): inner = d(100 + i) + s(100 + i, 1) + d(100 + i) + s(100 + i, 2) + inner + (e if i % 2 == 0 else "") + s(100 + i, 99) + e  # Carbon R10 P0-1A
        self.assertEqual((True, "58"), st._dispatch8(ic + hd + d(8) + s(8, 1) + inner + s(8, 58) + e))
        self.assertEqual((False, "1"), st._dispatch8(ic + hd + d(8) + s(8, 1) + inner))
        inner_b = "".join(d(500 + j) for j in range(40)) + "".join(d(100 + j) + s(100 + j, 1) + e for j in range(16))  # Carbon R10 P0-1B: K1 = 15
        for i in reversed(range(30)): inner_b = d(200 + i) + s(200 + i, 1) + d(200 + i) + s(200 + i, 2) + inner_b + (e + e if i < 15 else e)
        self.assertEqual((True, "99"), st._dispatch8(ic + d(8) + s(8, 1) + d(999) + inner_b + s(8, 99) + e))
        pat = [2, 1, 2, 1, 1, 1, 1, 1, 2, 2, 2, 1, 2, 2, 1, 2]  # Carbon R11 P0-1A/B + Neon R11 P2: bst cnet conservation
        in_a, in_b, sub2 = "".join(d(100 + i) for i in range(16)) + (d(99) + s(99, 1) + d(88) + e) * 24, (d(99) + e) * 32, (d(99) + s(99, 1) + d(88) + e) * 2
        for i in reversed(range(16)):
            in_a = d(100 + i) + s(100 + i, 1) + d(100 + i) + s(100 + i, 2) + in_a + (e if pat[i] == 2 else "") + s(100 + i, 99) + e
            in_b = d(100 + i) + s(100 + i, 1) + d(100 + i) + s(100 + i, 2) + in_b + (e if pat[i] == 2 else "") + sub2 + s(100 + i, 99) + e
        self.assertEqual((False, "58"), st._dispatch8(ic + hd + d(8) + s(8, 1) + in_a + s(8, 58)))
        for body in (in_a, in_b): self.assertEqual((True, "58"), st._dispatch8(ic + hd + d(8) + s(8, 1) + body + s(8, 58) + e))
        mid_n11 = d(400) + s(400, 1) + "".join(d(300) + s(300, k + 1) for k in range(37)) + e + s(400, 2) + e
        for i in reversed(range(36)): mid_n11 = d(200 + i) + s(200 + i, 1) + d(200 + i) + s(200 + i, 2) + mid_n11 + (e + e if i < 16 else e)
        self.assertEqual((True, "99"), st._dispatch8(ic + d(8) + s(8, 1) + mid_n11 + "".join(d(200 + i) + s(200 + i, 99) + e for i in range(36)) + s(8, 99) + e))
        for n, tail in ((12, ""), (20, ""), (18, "".join(d(100 + i) + s(100 + i, 1, 2, 50) + e for i in range(18)))):  # Neon R12 P0-1, live-handle factored attack
            body, pt = "".join(d(100 + i) + s(100 + i, 50) + d(88) + e for i in range(n)), [1, 1, 2, 1, 1, 1, 2, 1, 1, 1, 1, 1] * 2
            for i in reversed(range(n)): body = d(100 + i) + s(100 + i, 1) + d(100 + i) + s(100 + i, 2) + body + (e if pt[i] == 2 else "") + s(100 + i, 99) + e
            self.assertEqual((True, "58"), st._dispatch8(ic + hd + d(8) + s(8, 1) + body + tail + s(8, 58) + e))
            self.assertEqual((False, "58"), st._dispatch8(ic + hd + d(8) + s(8, 1) + body + tail + s(8, 58)))
        self.assertEqual((False, None), st._dispatch8(ic + d(2) + s(2, 1) + d(2) + s(2, 2) + s(2, 3, 3) + e + d(8) + s(8, 1) + e))  # Neon R13 CE-1
        self.assertEqual((False, None), st._dispatch8(ic + d(2) + s(2, 1) + d(2) + s(2, 2) + d(77) + s(77, 1) + d(2) + s(2, 1) + e + e + d(98) + s(98, 1) + e + s(2, 3, 3) + e + d(8) + s(8, 1) + e))  # CE-2
        for pad, n in (("", 11), ("".join(d(900 + k) + s(900 + k, 1) for k in range(18)), 16)):  # Carbon R13, unpadded and 18-frame padded
            body = "".join(d(0) + s(0, i) + d(0) + s(0, 500 + i) + e for i in range(1, n + 1))
            for tgt in (1, 2, 7, 11):
                rest = s(0, 999) + d(0) + s(0, *(j for j in range(1, n + 1) if j != tgt)) + e + e * (18 if pad else 0)
                self.assertEqual((True, "58"), st._dispatch8(ic + hd + pad + body + rest + d(8) + s(8, 58) + e))
        asc = lambda b, n: "".join(d(b + i) + s(b + i, 1) + d(b + i) + s(b + i, 2) for i in range(n)) + e * n  # Carbon R14 CE-A, CE-B
        unw, keep = (lambda b, m: "".join(s(b + i, 99) + e for i in range(m, -1, -1))), (lambda b, n: "".join(d(b + i) + s(b + i, 77) + e for i in range(n)))
        self.assertEqual((True, "58"), st._dispatch8(ic + hd + asc(100, 30) + unw(100, 10) + keep(100, 30) + d(8) + s(8, 58) + e + rt))
        f3 = d(70) + s(70, 1) + d(999) + s(70, 2) + e
        self.assertEqual((True, "58"), st._dispatch8(ic + hd + f3 + asc(200, 28) + asc(300, 48) + unw(300, 12) + unw(200, 2) + keep(200, 28) + keep(300, 48) + d(8) + s(8, 58) + e + rt))
        for pad, n in (("", 14), ("", 25), ("".join(d(900 + k) + s(900 + k, 1) for k in range(18)), 16)):  # Neon R14 CE-1 unpadded, CE-2 18-padded, tail_live
            body, tail_live = "".join(d(0) + s(0, i) + d(0) + s(0, 500 + i) + e for i in range(1, n + 1)), d(0) + s(0, *range(1, n + 1)) + e
            for tgt in (1, 2, 10):
                rest = s(0, 999) + d(0) + s(0, *(j for j in range(1, n + 1) if j != tgt)) + e + e * (18 if pad else 0) + tail_live
                self.assertEqual((True, "58"), st._dispatch8(ic + hd + pad + body + rest + d(8) + s(8, 58) + e))
        for nz in ("", "plugin Noise.dll (00000001 Noise 01) loaded correctly (handle 7)\n"):  # kind 4 noise keeps nt between dispatch and send
            fr = "".join(d(100 + i) + nz + s(100 + i, 1) for i in range(15))
            self.assertEqual([(True, "58"), (False, "2")], [st._dispatch8(ic + hd + d(8) + s(8, 58) + e + fr), st._dispatch8(OPEN8 + fr)])
            self.assertEqual((True, "58"), st._dispatch8(ic + hd + d(8) + s(8, 58) + e + d(100) + s(100, 1) + (d(999) + nz + e) * 25 + s(100, 2) + e))

    def test_vfs_and_blocklist_edges(self):
        self.assertEqual([False, True, False], [vfs._mcmu_overwrite_off(f"[General]\nbOverwriteInvalidScripts={v}\n") for v in ("off", "false", "")])
        rows, extra = _funcs()
        empty = group("MESG", record("MESG", 0x7FF, [sub("EDID", z("XQ_Blank")), sub("DNAM", b"")]))  # 0-byte DNAM first: no IndexError, scan goes on
        _w(self.mo2 / "mods/Modal/Modal.esp", plugin_bytes([empty, _modal_plugin()[_modal_plugin().index(b"GRUP"):]]))
        _w(self.mo2 / "mods/Modal/scripts/XQ_Script.pex", b"PEX")
        with mock.patch.object(tr, "_pex_parse", lambda data: ([(a, [(o, [b, "Self", c]) if b != "Show" else (o, [b, x, c]) for o, (b, x, c) in ops], *r) for a, ops, *r in rows], extra)):
            self.assertEqual(1, len([r for r in vfs.audit_live_counterexamples(self.mo2 / "mods", ["Modal"]) if r["id"] == "CE-L9"]))
        _w(self.mo2 / "mods/OAR/SKSE/Plugins/OpenAnimationReplacer-Math.dll", b"MZ..OpenAnimationReplacer-Math\0..")
        _w(self.mo2 / "mods/Math/" / OAR.format("a"), json.dumps({"conditions": [{"requiredPlugin": "openanimationreplacer-MATH"}]}))
        self.assertEqual([], [r for r in vfs.audit_live_counterexamples(self.mo2 / "mods", ["OAR", "Math"]) if r["id"] == "CE-L10"])
        blocked = src.blocked_fn({"blocked_modids": [12345, 0], "blocked_names": ["", "Bad"]})
        self.assertEqual([True, False, True, False], [blocked(e) for e in ({"modid": 12345}, {"modid": 0}, {"name": "bad"}, {"modid": 7})])
        rows = list(src._author_rows({"trusted_github_authors": ["abcdefskse"], "github_topics": {"skse": "2 UI, HUD, QoL"}}, {}, [], [0], 10, lambda a: [{"full_name": "abcdefskse/Thing"}] if a == "abcdefskse" else []))
        self.assertEqual(["1 Fixes, engine and SKSE frameworks"], [r["category"] for r in rows])


def _budget(base):
    (b := modops.GameLaunchBudget()).backup = base
    (base / "manifest.json").write_text("{}", encoding="utf-8")
    return b


class LaunchRetryTests(FakeMO2, unittest.TestCase):  # GAP-6c, INV12
    def test_budget_allows_exactly_one_stall_retry(self):
        b = _budget(self.base)
        b.claim()
        with self.assertRaises(modops.ModopsError): b.claim()
        with self.assertRaises(modops.ModopsError): b.allow_retry("MAIN_MENU_STALL")
        b.game_pids = {11}
        b.allow_retry("KDATALOADED_STALL", {"plugin": "OpenAnimationReplacer.dll", "handle": 167})
        b.claim()
        b.observe([22])
        self.assertEqual((2, [22], "KDATALOADED_STALL", [11]), (b.record()["launch_attempts"], b.record()["game_pids"], b.record()["retry"]["reason"], b.record()["retry"]["first_pids"]))
        for call in (b.claim, lambda: b.allow_retry("KDATALOADED_STALL")):
            with self.assertRaises(modops.ModopsError): call()
        with self.assertRaises(modops.ModopsError): modops.GameLaunchBudget().allow_retry("KDATALOADED_STALL")  # no first launch

    def world(self, *results):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx._go_launch_budget, it = _budget(self.base), iter(results)
        def probe(ctx, holder=None, **_kw):
            ctx._go_launch_budget.claim()
            return {"status": "UNVERIFIED", "evidence": {}, "game_closed": True, "crash": None, "keys_sent": 0, **next(it)}
        with mock.patch.object(wq, "live_world_probe", probe), mock.patch.object(modops, "game_save_backup", lambda ctx: None), mock.patch.object(wq, "prune_runs", lambda *a: None):
            out = wq.world_qa(self.ctx)
        return [a["reason"] for a in out["attempts"]], self.ctx._go_launch_budget.launch_attempts

    def test_world_qa_relaunches_once_only_for_a_clean_stall(self):
        stall = {"reason": "KDATALOADED_STALL", "stall": {"plugin": "OpenAnimationReplacer.dll", "handle": 167}}
        self.assertEqual((["KDATALOADED_STALL", "WORLD_PASS"], 2), self.world(stall, {"status": "PASS", "reason": "WORLD_PASS"}))
        self.assertEqual((["KDATALOADED_STALL", "KDATALOADED_STALL"], 2), self.world(stall, stall))  # a second stall: no third launch
        for bad in ({"keys_sent": 3}, {"crash": {"log": "c.log"}}, {"game_closed": False}, {"reason": "MAIN_MENU_STALL"}):
            with self.subTest(bad): self.assertEqual(1, len(self.world({**stall, **bad})[0]))

    def test_receipts_accept_two_launches_only_with_a_stall_retry(self):
        ok = lambda **v: R.RECEIPT_GATES[2][2]({"schema": "modops.verify.v1", "result": "VERIFY_PASS", "game_closed": True, "profile_restored": True, **v}, lambda n: {})
        self.assertEqual([True, True, False, False, False], [ok(launch_attempts=1), ok(launch_attempts=2, retry={"reason": "KDATALOADED_STALL"}),
                                                             ok(launch_attempts=2), ok(launch_attempts=2, retry={"reason": "X"}), ok(launch_attempts=3, retry={"reason": "KDATALOADED_STALL"})])
        self.assertIn('budget.launch_attempts == 1 + (getattr(budget, "retry", None) is not None)', inspect.getsource(modops.run_one_game_stage))


class TierPromotionTests(_m4.Temp):  # GAP-7
    def check(self, size, target, current):
        (d := self.tmp / f"p{size}-{target}-{current}").mkdir()
        for name, doc in _m4.receipts().items(): (d / name).write_text(json.dumps({**doc, **({"size": size} if name == "modops-size.json" else {})}), encoding="utf-8")
        return R.verify_tier_promotion_receipts(d, target, verified_max=current, catalogue_sha256=_m4.SHA)

    def test_receipts_at_the_target_size_promote_in_whole_steps(self):
        self.assertEqual([("PASS", 4000), ("PASS", 2000)], [(r["status"], r["verified_max"]) for r in (self.check(4000, 4000, 1500), self.check(2000, 2000, 1500))])
        for size, target, current in ((3500, 4000, 1500), (4000, 4000, 1250), (1500, 1500, 1500), (1000, 1000, 1500)):
            with self.subTest((size, target, current)): self.assertEqual(("FAIL", current), ((r := self.check(size, target, current))["status"], r["verified_max"]))


class FinalScanBeforeLaunchTests(unittest.TestCase):  # GAP-11
    def test_english_report_runs_before_every_launch(self):
        go = inspect.getsource(modops.run_go)
        self.assertLess(go.index("final_english_report(ctx)  # GAP-11/E7"), go.index("require_critical_gates(ctx)\n    refresh_grass(generate=True)"))
        fast = go[go.index("compared = compared_summary(ctx)"):go.index("go_second_go_marker(ctx, compared")]
        self.assertLess(fast.index("final_english_report(ctx)"), fast.index("run_one_game_stage(ctx, args, entries)"))
        self.assertEqual(2, go.count("final_english_report(ctx)"))
        post = inspect.getsource(modops.post_lod_final_verify)
        self.assertLess(post.index("final_english_report(ctx)"), post.index("run_one_game_stage(ctx, args, entries)"))


class GrassFingerprintStabilityTests(FakeMO2, unittest.TestCase):  # GAP-12
    def setUp(self):
        super().setUp()
        self.ctx.catalogue = self.base / "catalog.json"
        modops.write_json(self.ctx.catalogue, {"schema": "modops.catalog.v1", "entries": [], "grass_generator": {
            "backend": "fasterngio", "version": "1.6", "url": "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip",
            "sha256": "a" * 64, "exe_sha256": "b" * 64, "output_mod": "Grass Cache", "reject": "cpu", "placement": "vanilla", "empty_cells": "write", "seasons": "auto", "worlds": ["all"]}})
        _w(self.mo2 / "mods/ModA/ModA.esp", b"x")
        _w(self.ini / "Skyrim.ini", "[General]\nsLanguage=ENGLISH\n")
        self.order(["ModA"], ["ModA.esp"])

    def order(self, mods, plugins):
        _w(self.ctx.profile_dir / "modlist.txt", "".join(f"+{m}\n" for m in reversed(mods)))
        _w(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n" + "".join(f"*{p}\n" for p in plugins))

    def fp(self): return st._grass_inputs(self.ctx, st._grass_config(self.ctx))[0]

    def test_text_and_lod_outputs_never_churn_the_fingerprint(self):
        before = self.fp()
        for mod, plugin in (("ModOps - CHT Fill", "ModOps - CHT Fill.esp"), ("ModOps - CHT SkyPatcher Name Preserve", None), ("DynDOLOD Output - E115", "DynDOLOD.esp"), ("xLODGen Terrain Output - E113", None)):
            _w(self.mo2 / "mods" / mod / (plugin or "meshes/a.nif"), b"x")
        self.order(["ModA", "ModOps - CHT Fill", "ModOps - CHT SkyPatcher Name Preserve", "DynDOLOD Output - E115", "xLODGen Terrain Output - E113"], ["ModA.esp", "ModOps - CHT Fill.esp", "DynDOLOD.esp"])
        self.assertEqual(before, self.fp())
        _w(self.mo2 / "mods/ModOps - CHT Fill/ModOps - CHT Fill.esp", b"changed")
        self.assertEqual(before, self.fp())
        _w(self.mo2 / "mods/GrassMod/GrassMod.esp", b"g")
        self.order(["ModA", "GrassMod", "ModOps - CHT Fill"], ["ModA.esp", "GrassMod.esp", "ModOps - CHT Fill.esp"])
        self.assertNotEqual(before, self.fp())  # a new grass-bearing plugin still changes it
        self.order(["ModA"], ["ModA.esp"])
        _w(self.ini / "Skyrim.ini", "[General]\nuGridsToLoad=7\n")
        self.assertNotEqual(before, self.fp())


class DoneVisitsTextTests(unittest.TestCase):  # GAP-14
    def test_visits_missing_text_names_its_writer(self):
        import modops_done
        self.assertNotIn("not written by any module", inspect.getsource(modops_done))


if __name__ == "__main__":
    unittest.main()
