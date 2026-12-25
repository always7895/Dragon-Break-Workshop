"""W20 X9b: every enabled menu has a settings decision, no key is used twice, managed INI copies, seeds and the C1 ladder."""
import contextlib, io, json, unittest
from unittest import mock
from fixture import FakeMO2, ROOT
import modops_mcm as mcm, modops_stability as st

def cfg(name): return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))
def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())

class DataTests(unittest.TestCase):
    def test_no_gameplay_key_is_used_twice_and_the_registry_matches_the_presets(self):
        keys, rt, presets = cfg("hotkey-defaults-v2.json"), cfg("runtime-settings-presets.json"), cfg("mcm-presets.json")
        rows = keys["assignments"] + keys["assignments_ini"] + [r for r in keys["mod_keys"] if r["context"] == "gameplay"]
        diks = [r["dik"] for r in rows]
        self.assertEqual(sorted(set(diks)), sorted(diks))
        self.assertEqual(set(), set(diks) & set(keys["fixed"]["the game's own controls"]))
        globs = {g["edid"]: g["value"] for r in rt["classic_papyrus_mcms"] for g in r.get("globals", ())}
        for r in keys["assignments"]: self.assertEqual(r["dik"], presets[r["preset"]][r["section"]][r["key"]], r)
        for r in keys["assignments_ini"]:
            seed = rt["seed_files"].get(r["file"], {}).get("content")
            got = st._tune_values(seed)[(r["section"].casefold(), r["key"].casefold())][0] if seed else globs[r["key"]] if r["section"] == "GLOB" else rt["ini_overlays"][r["file"]][r["section"]][r["key"]][0]
            self.assertEqual(r["dik"], int(got), r)
    def test_every_classic_row_records_a_decision_and_quickloot_seed_is_complete(self):
        rt = cfg("runtime-settings-presets.json")
        scripts = [r["script"].casefold() for r in rt["classic_papyrus_mcms"]]
        self.assertEqual((len(set(scripts)), []), (len(scripts), [r["script"] for r in rt["classic_papyrus_mcms"] if not r["decision"].strip()]))
        seed = json.loads(rt["seed_files"]["SKSE/Plugins/QuickLootIE/DefaultConfig.json"]["content"])  # an import without these two leaves both lists empty
        self.assertEqual((22, 3, seed["InfoColumns"]), (len(seed["SortRulesActive"]), len(seed["InfoColumns"]), seed["infoColumns"]))
    def test_c1_reference_is_above_ultra_and_every_step_down_undoes_it(self):
        presets = cfg("c1-presets.json")["presets"]
        merged = [{**{(s, k): v for blk in ("cs", "cs2") for s, kv in p[blk].items() for k, v in kv.items()}} for p in presets]
        self.assertEqual(["reference", "ultra"], [p["name"] for p in presets[:2]])
        self.assertEqual([True] + [False] * 6, [m[("Light Limit Fix", "EnableLocalShadows")] for m in merged])
        self.assertEqual({(0, 0)}, {(m[("Exponential Height Fog", "enabled")], m[("Exponential Height Fog", "volumetricFogEnabled")]) for m in merged})
        self.assertEqual({2}, {m[("Upscaling", "presetDLSS")] for m in merged if m[("Upscaling", "qualityMode")] < 3})
        for key in (("Screen Space GI", "NumSlices"), ("Screen Space GI", "NumSteps"), ("Screen Space Shadows", "SampleCount")):
            self.assertGreater(merged[0][key], merged[1][key])

class LiveShapeTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mods = self.mo2 / "mods"
        put(self.ctx.profile_dir / "modlist.txt", f"+{mcm.MOD_NAME}\n+Top\n+Low\n+HUD\n")
    def test_undecided_menus_are_reported_once_and_only_for_the_winning_script(self):
        menu, loader = b"SKI_ConfigBase OnPageReset", b"MCM_ConfigBase OnPageReset"
        put(self.mods / "Low/MCM/Config/NewMod/settings.ini", "[A]\nb=1\n")
        put(self.mods / "Low/MCM/Config/Vigilant/settings.ini", "[A]\nb=1\n")
        for mod, name, raw in (("Low", "New_MCM.pex", menu), ("Low", "ahzconfigmenu.pex", menu), ("Top", "Swapped_MCM.pex", loader), ("Low", "Swapped_MCM.pex", menu), ("Low", "MenuHelper.pex", b"SKI_ConfigBase")): put(self.mods / mod / "Scripts" / name, raw)
        self.assertEqual(["Low: NewMod", "Low: New_MCM.pex"], sorted(mcm.undecided_menus(self.ctx)))
    def test_conditional_value_follows_the_mod_it_is_for(self):
        put(self.mods / "Low/MCM/Config/X/settings.ini", "[S]\na=1\nb=1\n")
        presets, run = {"X": {"S": {"a": {"when": "SKSE/Plugins/Other.dll", "value": 0}, "b": 2}}}, lambda: mcm._resolve_defaults(self.mods, ["Top", "Low"], "X", presets["X"])[2]
        mcm._validate(presets)
        self.assertEqual([("S", "b", "2")], run())
        put(self.mods / "Top/SKSE/Plugins/Other.dll", b"")
        self.assertEqual([("S", "a", "0"), ("S", "b", "2")], run())
    def test_ini_overlay_copies_the_mod_file_follows_it_and_edits_overwrite_in_place(self):
        rel, key = "SKSE/Plugins/STB_Widgets.ini", ("main", "fposgametimewidgetx")
        source, ours, theirs = self.mods / "HUD" / rel, self.mods / mcm.MOD_NAME / rel, self.mo2 / "overwrite" / rel
        text = "[Main]\nfPosWeightWidgetX = 559.312012\nfPosGameTimeWidgetX = 530.804016\n[Default]\nfPosGameTimeWidgetX = 530.804016\n"
        put(source, text)
        def run():
            with contextlib.redirect_stdout(io.StringIO()): mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
            return mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"]
        value = lambda p, k=key: st._tune_values(p.read_text(encoding="utf-8"))[k]
        self.assertEqual(("PASS", ["515.750000"], ["530.804016"], text), (run(), value(ours), value(ours, ("default", key[1])), source.read_text(encoding="utf-8")))
        put(source, text + "New = 1\n")  # a mod update adds a key: the copy is rebuilt
        self.assertEqual(("PASS", ["1"]), (run(), value(ours, ("default", "new"))))
        put(theirs, text)
        self.assertEqual(("PASS", ["515.750000"]), (run(), value(theirs)))
    def put_overlay(self, **files):
        for p, text in files.items(): put({"mod": self.mods / "HUD", "over": self.mo2 / "overwrite", "ours": self.mods / mcm.MOD_NAME}[p] / self.rel, text)
    def apply(self):
        with contextlib.redirect_stdout(io.StringIO()): audit = mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        return audit, mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"]
    def test_the_owners_own_value_survives_every_go_and_a_mod_update(self):
        self.rel, text = "SKSE/Plugins/wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = %s\ntoggleEditHints = 35\n"
        now = lambda root: [st._tune_values((root / self.rel).read_text(encoding="utf-8"))[("inputbindings.mkb", k)][0] for k in ("togglewheel", "toggleedithints")]
        for start, want in (("34", "35"), ("35", "35"), ("47", "47")):  # the author's key, ours, the owner's V
            self.put_overlay(over=text % start)
            self.assertEqual(("PASS", [want, "22"]), (self.apply()[1], now(self.mo2 / "overwrite")))
        (self.mo2 / "overwrite" / self.rel).unlink()
        self.put_overlay(mod=text % "34" + "New = 1\n", ours=text % "47")  # the owner's V sits in our copy when the mod grows a key
        self.assertEqual(("PASS", ["47", "22"]), (self.apply()[1], now(self.mods / mcm.MOD_NAME)))
        self.assertIn("New = 1", (self.mods / mcm.MOD_NAME / self.rel).read_text(encoding="utf-8"))
    def test_a_plugin_ini_loses_only_the_skyrim_ini_keys_we_tuned(self):
        put(self.ctx.profile_dir / "plugins.txt", "*Big.esp\n")
        put(self.ctx.profile_dir / "modops-tune.json", json.dumps({"files": [{"path": "X/Skyrim.ini", "settings": [{"section": "General", "key": "uGridsToLoad", "new": "5"}]}, {"path": "X/SkyrimPrefs.ini", "settings": [{"section": "Particles", "key": "iMaxDesired", "new": "2000"}]}]}))
        self.rel, copy = "Big.ini", self.mods / mcm.MOD_NAME / "Big.ini"
        self.put_overlay(mod="[General]\nuGridsToLoad=9\n[Display]\nfOwn=1\n[Particles]\niMaxDesired=9750\n")
        self.assertEqual("PASS", self.apply()[1])
        self.assertEqual({("general", "ugridstoload"): ["5"], ("display", "fown"): ["1"], ("particles", "imaxdesired"): ["9750"]}, st._tune_values(copy.read_text(encoding="utf-8")))
        put(self.ctx.profile_dir / "plugins.txt", "Big.esp\n")  # plugin off: the copy goes too
        self.assertEqual(("PASS", False), (self.apply()[1], copy.exists()))
    def test_key_problems_finds_unlisted_and_shared_keys_in_every_format(self):
        self.rel = "SKSE/Plugins/New.toml"
        self.put_overlay(mod="[Input]\nuHotKey = 0x22\nbToggle = true\npadButton = 274\n")
        put(self.mods / "Low/SKSE/Plugins/tk-dodge_custom.toml", "[Settings]\nuDodgeKey = 34\n")
        put(self.mods / "Low/SKSE/Plugins/wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 34\n")
        put(self.mods / "Low/SKSE/Plugins/Json.json", '{"openKey": "F2"}')
        put(self.mods / "Low/MCM/Config/PhotoMode/settings.ini", "[Controls]\niOpenPhotoModeKey=34\n")
        put(self.mods / "Top/MCM/Settings/PhotoMode.ini", "[Controls]\niOpenPhotoModeKey=65\n")
        self.assertEqual(["json.json|.openkey = 60: not in the key registry", "new.toml|input.uhotkey = 34: not in the key registry", "key 34 is shared by TK Dodge RE, Wheeler wheel"], mcm.key_problems(self.ctx))
    def test_a_menu_is_the_owners_unless_it_is_what_our_session_left(self):  # review S4, cases E and E2
        import modops_vfs_engine as vfs
        put(self.ctx.profile_dir / "modlist.txt", "+Menu\n")
        put(self.mods / "Menu/MCM/Config/MyMenu/settings.ini", "[Main]\nfScale=1.0\n")
        menu, why = self.mo2 / "overwrite/MCM/Settings/MyMenu.ini", lambda: vfs._stale_menu_setting(self.ctx, menu)
        with mock.patch.object(mcm, "_load_presets", return_value={"__policy__": {"required": [], "defaults_ok": {"MyMenu": "x"}}}):
            put(menu, "[Main]\nfScale=2.0\n")
            put(self.ctx.profile_dir / "modops-done.json", "{}")  # a go that stopped in its plan reports after the owner's change
            self.assertIsNone(why())
            (self.ctx.profile_dir / "modops-player-menus.json").unlink()
            (self.ctx.profile_dir / "modops-done.json").unlink()  # no go ever finished
            self.assertIsNone(why())
            self.assertTrue((self.ctx.profile_dir / "modops-player-menus.json").is_file())
            (self.ctx.profile_dir / "modops-player-menus.json").unlink()
            menu.unlink()
            for _ in range(2):  # two of our sessions in one go, each saving the menu
                mcm.note_menus(self.ctx)
                put(menu, f"[Main]\nfScale={3 + _}.0\n")
            mcm.note_menus(self.ctx, ended=True)
            self.assertEqual("SETTINGS_BEAT_MANAGED_VALUE", why())
            put(menu, "[Main]\nfScale=5.0\n")  # the owner plays, then our next session saves it again
            mcm.note_menus(self.ctx)
            put(menu, "[Main]\nfScale=6.0\n")
            mcm.note_menus(self.ctx, ended=True)
            self.assertIsNone(why())
        with contextlib.redirect_stdout(io.StringIO()): report = mcm.apply(self.mo2, self.ctx.profile_dir, {"MyMenu": {"Main": {"fScale": 1.0}}, "__policy__": {"required": ["MyMenu"]}}, snapshot_dir=self.mo2)
        self.assertEqual(("INTENTIONAL_OWNER", [], True), (report["presets"]["MyMenu"]["outcome"], report["blockers"], menu.is_file()))  # a required menu is not taken back either
if __name__ == "__main__": unittest.main()
