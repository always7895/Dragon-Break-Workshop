import contextlib, copy, io, json, struct, unittest, zlib
from pathlib import Path
from unittest import mock

from fixture import FakeMO2
import modops
from modops_sort import _swf_skyui_state, cht_new_unsafe_winners, cht_safe_priority, vfs_ui_map_guard
from _helpers import group, plugin_bytes, record, sub, z

def plugin(text, extra=False):
    records = record("WEAP", 0x800, [sub("FULL", z(text))]) + (record("WEAP", 0x801, [sub("FULL", z(text))]) if extra else b"")
    return plugin_bytes([group("WEAP", records)])

def swf(body=b"vanilla menu", packed=True): return (b"CWS" if packed else b"FWS") + b"\x0a\0\0\0\0" + (zlib.compress(body * 4) if packed else body * 4)
SKYUI, NORDIC = swf(b"skyui.components"), "NORDIC UI - Interface Overhaul"

class VfsUiMapGuard(FakeMO2, unittest.TestCase):
    def guard(self, mods, disabled=(), **kw):
        for name, files in mods.items():
            for rel, data in files.items():
                (path := self.mo2 / "mods" / name / rel).parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        return vfs_ui_map_guard(self.mo2, list(mods), disabled, **kw)
    def test_paper_maps_need_the_fwmf_plugin(self):
        lod = "meshes/terrain/Tamriel/Tamriel."
        mods = {"ModOps - Map": {"FWMF_x.ini": b""}, "xLODGen Terrain Output": {lod + "32.0.0.btr": b""}, "Paper": {"Textures/Terrain/Tamriel/Skyrim.DDS": b""}, "Back": {"textures/terrain/tamriel/back.dds": b""},
                "Ini": {"FWMF_Tamriel.ini": b""}, "Flat": {lod + "32.0.0.btr": b""}, "Lod3D": {lod + "32.0.0.btr": b"", lod + "4.0.0.btr": b""}, "Off": {"fwmf.ini": b""}}
        order, off, moves = self.guard(mods, ["off"])
        self.assertEqual((list(mods), dict.fromkeys(("Paper", "Back", "Ini", "Flat"), "ORPHAN_PAPER_MAP"), []), (order, off, moves))
        self.assertEqual({}, self.guard(mods, extra_plugins=["FWMF.esp"])[1])
        self.assertEqual({}, self.guard({**mods, "Framework": {"FWMF.esp": b""}})[1])
        self.assertEqual(4, len(self.guard({**mods, "Framework": {"FWMF.esp": b""}}, ["Framework", "Off"])[1]))  # a disabled framework does not count
    def test_corrupt_and_vanilla_swfs_never_beat_skyui(self):
        packs = {"ModOps - CHT Fill": {"interface/map.swf": swf()}, "Extended Hotkey System": {"interface/favoritesmenu.swf": swf(b"SKI_ehks")}, "QD Inventory": {"Interface/MagicMenu.swf": swf(packed=False)},
                 "Spinner": {"Interface/exported/loadwaitspinner.swf": b""}, "Truncated": {"interface/hudmenu.swf": swf()[:20]}, "Hud": {"interface/hudmenu.swf": swf()}, "Scaleform": {"interface/fonts_cn.swf": b"GFX" + b"\x0a" * 20}}
        mods = {**packs, NORDIC: {"interface/magicmenu.swf": SKYUI}, "SkyUI": {"SkyUI_SE.esp": b"", "interface/broken.swf": b""}, "Below": {"interface/inventorymenu.swf": swf()}}
        order, off, moves = self.guard(mods)
        self.assertEqual((list(mods), {"Spinner": "CORRUPT_SWF", "Truncated": "CORRUPT_SWF", "QD Inventory": "VANILLA_SWF_REGRESSION"}, []), (order, off, moves))
        self.assertEqual({"Spinner", "Truncated"}, set(vfs_ui_map_guard(self.mo2, list(packs))[1]))  # no SkyUI base: plain menus are fine
        self.assertEqual(["skyui", "plain", "valid", "corrupt"], [(p.write_bytes(b), _swf_skyui_state(p))[1] for p in (self.base / "x.swf",) for b in (SKYUI, swf(), b"ZWS" + b"x" * 20, b"not a movie file!")])
    def test_orphan_dear_diary_skin(self):
        mods = {"Skin": {"interface/deardiary/wood.swf": swf(), "meta.ini": b"", ".modops-install.json": b"{}"}, "Wood and Paper": {"interface/deardiary/inventorymenu.swf": swf(), "interface/exported/moreHUDIE/ahz.swf": swf()},
                "Plugin": {"interface/deardiary/a.swf": swf(), "A.esp": b""}, "Dll": {"interface/deardiary/a.swf": swf(), "SKSE/Plugins/a.dll": b""}, "moreHUD Inventory Edition": {"interface/exported/moreHUDIE/ahz.swf": swf()}}
        self.assertEqual((dict.fromkeys(('Skin', 'Wood and Paper'), 'ORPHAN_UI_SKIN'), {}),
            (self.guard(mods)[1], self.guard({**mods, 'Dear Diary': {'Interface/DearDiary/Config.txt': b''}})[1]))
    def test_reskins_above_base_and_icon_packs_below_nordic(self):
        wheel = {"SKSE/Plugins/wheeler/wheelBehavior.ini": b""}
        loading = {"interface/loadingmenu.swf": swf()}
        menus = {f"interface/{n}menu.swf": SKYUI for n in ("inventory", "barter", "container")}
        mods = {"ModOps - CHT Fill": loading, "SkyUI Weapons Pack SE": menus, "Extended Hotkey System": {**menus, "SKSE/Plugins/ExtendedHotkeySystem.dll": b""}, "WHEELER - Refined": {**wheel, "SKSE/Plugins/wheeler.dll": b""},
                "Dragonborn Reskin - Wheeler": wheel, "Loading Menu Overhaul": loading, "Loading Menu Overhaul - NORDIC UI Reskin 1.2": loading, NORDIC: menus, "SkyUI": {"SkyUI_SE.esp": b""}, "Other Reskin": {"interface/other.swf": swf()}}
        want = ["ModOps - CHT Fill", "Extended Hotkey System", "Dragonborn Reskin - Wheeler", "WHEELER - Refined", "Loading Menu Overhaul - NORDIC UI Reskin 1.2", "Loading Menu Overhaul", NORDIC, "SkyUI Weapons Pack SE", "SkyUI", "Other Reskin"]
        order, off, moves = self.guard(mods)
        self.assertEqual((want, {}), (order, off))
        self.assertEqual([("SkyUI Weapons Pack SE", f"below {NORDIC}"), ("Dragonborn Reskin - Wheeler", "above WHEELER - Refined"), ("Loading Menu Overhaul - NORDIC UI Reskin 1.2", "above Loading Menu Overhaul")], [(m["mod"], m["action"]) for m in moves])
        self.assertEqual((want, {}, []), vfs_ui_map_guard(self.mo2, want))  # stable on the second run
        self.assertEqual([], self.guard({"Loading Menu Overhaul": loading, "Loading Menu Overhaul CHT": loading, "Nordic UI Loading": loading})[2])  # Chinese text stays on top
    def test_plugin_reskins_sharing_a_subject_stay_stable(self):
        wheel = {"SKSE/Plugins/wheeler/wheelBehavior.ini": b""}
        mods = {"Dragonborn Reskin - Wheeler": {**wheel, "A.esp": b""}, "Ice Reskin - Wheeler": {**wheel, "B.esp": b""}, "WHEELER - Refined": {**wheel, "SKSE/Plugins/wheeler.dll": b""}}
        order = self.guard(mods)[0]
        self.assertEqual((order, {}, []), vfs_ui_map_guard(self.mo2, order))
    def test_reskins_only_follow_a_base_with_the_same_subject(self):
        fav = {"interface/favoritesmenu.swf": SKYUI}
        dll = {"SKSE/Plugins/x.dll": b""}
        menu = lambda n: {f"interface/{n}.swf": swf()}
        patch = "Favorites Menu Effects Description - Nordic UI Patch 1.2"
        self.assertEqual([], self.guard({"Extended Hotkey System": {**fav, **dll}, patch: fav})[2])
        for base, skin, files in (("Favorites Menu Effects Description 1.2", patch, fav), ("STB Active Effects", "Dragonborn Reskin - STB Active Effects", menu("stb")), ("WHEELER - Refined", "Dragonborn Reskin - Wheeler", menu("wheeler")),
                                  ("SkyUI-Style Quick Loot Retexture", "NORDIC UI - QuickLootIE Patch 4.1.0", menu("lootmenu")), ("QuickLoot IE 4.1.3", "NORDIC UI - QuickLootIE Patch 4.1.0", menu("lootmenu")),
                                  ("Loading Menu Overhaul", "Loading Menu Overhaul - NORDIC UI Reskin 1.2", menu("loadingmenu")), ("Modern Wait Menu", "NORDIC UI - Modern Wait Menu 0.1.1", menu("sleepwaitmenu"))):
            self.assertEqual([skin, base], self.guard({base: {**files, **dll}, skin: files})[0])
    def test_write_profile_records_the_guard(self):
        self.guard({"Paper": {"fwmf.ini": b"", "Paper.esp": plugin_bytes([])}, "Keep": {"Keep.esp": plugin_bytes([])}})
        with contextlib.redirect_stdout(out := io.StringIO()): modops.write_profile(self.ctx, [self.entry("Paper"), self.entry("Keep")])
        rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        guard = json.loads((self.ctx.profile_dir / "modops-vfs-guard.json").read_text(encoding="utf-8"))
        self.assertEqual({"schema": "modops.vfs-guard.v1", "disabled": {"Paper": "ORPHAN_PAPER_MAP"}, "reordered": []}, guard)
        self.assertTrue("-Paper\n" in rows and "+Keep\n" in rows and "auto-disabled 1 incompatible" in out.getvalue() and "Paper.esp" not in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))
    def test_cht_gate_sees_guard_disabled_mods(self):
        self.guard({"Paper": {"fwmf.ini": b"", "Paper.esp": plugin_bytes([])}, "Keep": {"Keep.esp": plugin_bytes([])}})
        seen = []
        with mock.patch("modops_sort.cht_new_unsafe_winners", lambda ctx, avail, disabled, rows: seen.append(set(disabled)) or []), contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, [self.entry("Paper"), self.entry("Keep")])
        self.assertTrue(seen and all("Paper" in d for d in seen))

class CHTPrioritySmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
    def pair(self, translated=None):
        self.mod("Base", {"Shared.esp": plugin("Iron Sword"), "meta.ini": "base"})
        self.mod("Translation", {"shared.ESP": translated or plugin("鐵劍"), "meta.ini": "translation"})

    def test_safe_promotion_record_types_and_unsafe_skeletons(self):
        self.pair()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        prof = self.ctx.profile_dir / "modlist.txt"
        prof.write_text("+Translation\n+Base\n", encoding="utf-8")
        order = ["Base", "Translation"]
        entries = [self.entry("Base"), self.entry("Translation", requires=["base"])]
        orig_ent = copy.deepcopy(entries)
        res, rows = cht_safe_priority(self.ctx, order, entries)
        self.assertEqual((["Translation", "Base"], ["Base", "Translation"], orig_ent, "+Translation\n+Base\n", 1),
                         (res, order, entries, prof.read_text(encoding="utf-8"), len(rows)))
        r0 = rows[0]
        self.assertEqual(("Shared.esp", "Base", "Translation", "MATCH", False, 0, 1, "promoted", []),
                         (r0["plugin"], r0["base_mod"], r0["translation_mod"], r0["fit"], r0["wins"], r0["base_cht"], r0["translation_cht"], r0["status"], r0["changed_paths"]))
        self.assertIn("BSA", r0["reason"])
        comp_v = lambda t, c: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(t)), sub("DATA", b"\x01\x02")], compress=c))])
        self.mod("Base", {"Shared.esp": comp_v("Iron Sword", False)})
        self.mod("Translation", {"Shared.esp": comp_v("鐵劍", True)})
        self.assertEqual((["Translation", "Base"], "promoted"), (cht_safe_priority(self.ctx, ["Base", "Translation"], [])[0], cht_safe_priority(self.ctx, ["Base", "Translation"], [])[1][0]["status"]))
        types_v = lambda t: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(t))])),
            *(group(k, record(k, idx, [sub("FULL", z(t)), sub("DESC", z(t))])) for idx, k in enumerate(("ENCH", "AVIF", "LSCR", "RACE", "CLAS"), 0x801))])
        self.mod("Base", {"Shared.esp": types_v("Iron Sword")})
        self.mod("Translation", {"Shared.esp": types_v("鐵劍")})
        self.assertEqual((["Translation", "Base"], "promoted"), (cht_safe_priority(self.ctx, ["Base", "Translation"], [])[0], cht_safe_priority(self.ctx, ["Base", "Translation"], [])[1][0]["status"]))
        for b_blob, t_blob, check in (
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("NPC_", record("NPC_", 0x801, [sub("RNAM", struct.pack("<I", 0x800))]))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("NPC_", record("NPC_", 0x801, [sub("RNAM", struct.pack("<I", 0x801))]))]),
             lambda r: True),
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("QUST", record("QUST", 0x801, [sub("NNAM", b"ABC\0")]))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("QUST", record("QUST", 0x801, [sub("NNAM", b"DEF\0")]))]),
             lambda r: r["fit"] == "UNKNOWN" and "ambiguous" in r["reason"]),
            (plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])), group("REFR", record("REFR", 0x801, [sub("RNAM", struct.pack("<I", 0x800))], compress=True))]),
             plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])), group("REFR", record("REFR", 0x801, [sub("RNAM", struct.pack("<I", 0x801))], compress=True))]),
             lambda r: r["fit"] != "MATCH"),
            (plugin_bytes([group("WEAP", record("WEAP", 0x02000800, [sub("FULL", z("Iron Sword"))]))], masters=["A.esm", "B.esm"]),
             plugin_bytes([group("WEAP", record("WEAP", 0x02000800, [sub("FULL", z("鐵劍"))]))], masters=["B.esm", "A.esm"]),
             lambda r: r["fit"] == "UNKNOWN" and "master ordering" in r["reason"]),
        ):
            self.mod("Base", {"Shared.esp": b_blob})
            self.mod("Translation", {"Shared.esp": t_blob})
            ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
            self.assertEqual(["Base", "Translation"], ro)
            self.assertTrue(check(rws[0]))

    def test_generated_collateral_stale_and_unknown_winners(self):
        for name in ("DynDOLOD.esp", "Occlusion.esp"):
            self.mod("Base", {name: plugin("Iron Sword")})
            self.mod("Translation", {name: plugin("鐵劍")})
            ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
            row = next(r for r in rws if r["plugin"] == name)
            self.assertTrue(ro == ["Base", "Translation"] and row["status"] == "blocked" and "load-order-generated" in row["reason"])
        import shutil
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair()
        self.mod("Base", {"Scripts/Shared.pex": "base", "Other.esp": plugin("Other")})
        self.mod("Translation", {"scripts/shared.PEX": "translation", "other.ESP": plugin("Other")})
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        row = next(r for r in rws if r["plugin"].casefold() == "shared.esp")
        self.assertEqual((["Base", "Translation"], "blocked", ["other.esp", "scripts/shared.pex"]), (ro, row["status"], row["changed_paths"]))
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair()
        self.mod("Base", {"Nested/Shared.esp": "base"})
        self.mod("Translation", {"nested/shared.ESP": "translation"})
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual((["Base", "Translation"], "blocked", ["nested/shared.esp"]), (ro, rws[0]["status"], rws[0]["changed_paths"]))
        for m in ("Base", "Translation"):
            shutil.rmtree(self.mo2 / "mods" / m)
        self.pair(plugin("鐵劍", extra=True))
        ro, rws = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertTrue(ro == ["Base", "Translation"] and rws[0]["fit"] == "STALE" and rws[0]["status"] == "stale" and rws[0]["reasons"])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        prof = self.ctx.profile_dir / "modlist.txt"
        prof.write_text("+Base\n+Translation\n", encoding="utf-8")
        _, r_prop = cht_safe_priority(self.ctx, ["Translation", "Base"], [])
        unsafe = cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_prop)
        self.assertEqual((1, ("Shared.esp", "Base", "Translation", "STALE"), r_prop[0]["reasons"], []),
                         (len(unsafe), tuple(unsafe[0][k] for k in ("plugin", "old_provider", "new_provider", "fit")), unsafe[0]["reasons"],
                          cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], ("Translation",), r_prop)))
        prof.write_text("+Translation\n+Base\n", encoding="utf-8")
        self.assertEqual([], cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_prop))
        prof.unlink()
        unres = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z("鐵劍"))]) + record("WEAP", 0x02000801, [sub("FULL", z("鐵劍"))]))])
        self.pair(unres)
        ro_u, rws_u = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertTrue(ro_u == ["Base", "Translation"] and rws_u[0]["fit"] == "UNKNOWN" and rws_u[0]["status"] == "unknown" and rws_u[0]["reasons"])
        _, r_pu = cht_safe_priority(self.ctx, ["Translation", "Base"], [])
        uu = cht_new_unsafe_winners(self.ctx, ["Translation", "Base"], (), r_pu)
        self.assertEqual((1, None, "Translation", "UNKNOWN"), (len(uu), uu[0]["old_provider"], uu[0]["new_provider"], uu[0]["fit"]))

    def test_constraints_retries_existing_winners_zero_cht_and_game_data(self):
        self.pair()
        self.mod("Disabled", {"Shared.esp": plugin("鐵劍", extra=True), "Scripts/X.pex": "disabled"})
        entries = [self.entry("Translation", requires=["Base"], dependencies=["Base"], patch_for=["base"], after=["Base"], before=["Top"]),
                   self.entry("Top", requires=["Translation"])]
        order = ["Top", "Base", "Disabled", "Translation"]
        ro, rws = cht_safe_priority(self.ctx, order, entries, disabled=("disabled",))
        self.assertEqual((["Top", "Translation", "Base", "Disabled"], "promoted", "MATCH"), (ro, rws[0]["status"], rws[0]["fit"]))
        entries.append(self.entry("Disabled", after=["Translation"]))
        ro2, rws2 = cht_safe_priority(self.ctx, order, entries, disabled=("Disabled",))
        self.assertTrue(ro2 == order and rws2[0]["status"] == "blocked" and "priority constraints" in rws2[0]["reason"])
        self.mod("Winner", {"SHARED.esp": plugin("鐵劍")})
        ro_w, rws_w = cht_safe_priority(self.ctx, ["Winner", "Base", "Translation"], [])
        by_p = {r["translation_mod"]: r for r in rws_w}
        self.assertEqual((["Winner", "Base", "Translation"], "already_wins", "existing_match_wins"),
                         (ro_w, by_p["Winner"]["status"], by_p["Translation"]["status"]))
        self.mod("Base B", {"B.esp": plugin("Iron Sword")})
        self.mod("Base A", {"A.esp": plugin("Iron Sword")})
        self.mod("Translation B", {"B.esp": plugin("鐵劍")})
        self.mod("Translation A", {"A.esp": plugin("鐵劍")})
        ro_r1, rws_r1 = cht_safe_priority(self.ctx, ["Base B", "Base A", "Translation B", "Translation A"], [self.entry("Translation B", requires=["Translation A"])])
        self.assertEqual((["Translation B", "Base B", "Translation A", "Base A"], ["A.esp", "B.esp"], ["promoted", "promoted"]),
                         (ro_r1, [r["plugin"] for r in rws_r1], [r["status"] for r in rws_r1]))
        self.mod("SharedTr", {"A.esp": plugin("鐵劍"), "B.esp": plugin("鐵劍")})
        ro_r2, rws_r2 = cht_safe_priority(self.ctx, ["Base A", "Base B", "SharedTr"], [])
        self.assertEqual((["SharedTr", "Base A", "Base B"], ["promoted", "promoted"]), (ro_r2, [r["status"] for r in rws_r2]))
        self.mod("ZeroTr", {"A.esp": plugin("Iron Sword")})
        ro_z1, rws_z1 = cht_safe_priority(self.ctx, ["Base A", "ZeroTr"], [self.entry("Base A"), self.entry("ZeroTr", kind="translation")])
        self.assertEqual((["ZeroTr", "Base A"], ("Base A", "ZeroTr", 0, 0, "MATCH", "promoted")),
                         (ro_z1, tuple(rws_z1[0][k] for k in ("base_mod", "translation_mod", "base_cht", "translation_cht", "fit", "status"))))
        ro_z2, rws_z2 = cht_safe_priority(self.ctx, ["ZeroTr", "Base A", "Translation A"],
                                          [self.entry("ZeroTr", kind="translation"), self.entry("Base A"), self.entry("Translation A")])
        bpz = {r["translation_mod"]: r for r in rws_z2}
        self.assertEqual((["ZeroTr", "Base A", "Translation A"], "MATCH", 0, "already_wins", "existing_match_wins"),
                         (ro_z2, bpz["ZeroTr"]["fit"], bpz["ZeroTr"]["translation_cht"], bpz["ZeroTr"]["status"], bpz["Translation A"]["status"]))
        (self.game / "Data/GameShared.esp").write_bytes(plugin("鐵劍"))
        self.mod("GBase", {"GameShared.esp": plugin("Iron Sword")})
        ro_g1, rws_g1 = cht_safe_priority(self.ctx, ["GBase"], [])
        self.assertEqual((["GBase"], "(game Data)", "blocked"), (ro_g1, rws_g1[0]["translation_mod"], rws_g1[0]["status"]))
        (self.game / "Data/GameShared.esp").write_bytes(plugin("Iron Sword"))
        self.mod("GTr", {"GameShared.esp": plugin("鐵劍")})
        ro_g2, rws_g2 = cht_safe_priority(self.ctx, ["GTr"], [])
        self.assertEqual((["GTr"], "(game Data)", "MATCH", "already_wins"), (ro_g2, rws_g2[0]["base_mod"], rws_g2[0]["fit"], rws_g2[0]["status"]))

class PlayerBaseRecordFill(FakeMO2, unittest.TestCase):
    def test_player_npc_override_is_never_filled(self):  # Run 18/19: a fill override of Skyrim.esm 0x7 turned the player's head ash-grey
        import modops_translate as tr
        (path := self.mo2 / "mods/Skip/AAASkipTheOpeningVideo.esp").parent.mkdir(parents=True)
        path.write_bytes(plugin_bytes([group("NPC_", record("NPC_", 0x7, [sub("EDID", z("Player")), sub("FULL", z("Prisoner"))])), group("WEAP", record("WEAP", 0x01000800, [sub("FULL", z("Iron Sword"))]))], masters=["Skyrim.esm"]))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Skip\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*AAASkipTheOpeningVideo.esp\n", encoding="utf-8")
        scan = tr.scan_profile(self.ctx)
        res = tr.build_cht_fill(self.ctx, {"Prisoner": "囚犯", "Iron Sword": "鐵劍"}, self.base / "out" / "Fill.esp", scan=scan)
        self.assertEqual((["Iron Sword"], 1), ([g["text"] for g in scan.gaps], res["records"]))
        self.assertNotIn(("skyrim.esm", 7), tr.read_plugin_text(Path(res["files"][0]["path"]), all_groups=True)["records"])
