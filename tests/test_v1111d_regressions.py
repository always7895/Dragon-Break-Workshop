import json, os, struct, time, types, unittest
from unittest import mock

import fixture  # noqa: F401
from fixture import FakeMO2, ROOT, modops, put, quiet, write_png
from _helpers import group, plugin_bytes, record, sub, z
import modops_actions_extra as aex, modops_autodebug as ad, modops_contracts_leaf as cl
import modops_finalscan as fs, modops_loggates as lg, modops_mcm as mcm
import modops_model_translate as mt, modops_ready as ready, modops_s2twp as s2twp
import modops_textures as tex, modops_tour as tour, modops_translate as tr
import modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq


def _gap(cls, txt):
    return {"class": cls, "text": txt, "mod": "M", "surface": "plugin_text", "plugin": "A.esp",
            "record": "WEAP", "subrecord": "FULL", "parsed": 0}


class V1111dRegressions(FakeMO2, unittest.TestCase):
    def test_p1_polysemy_and_multilingual(self):
        self.assertTrue("后" in s2twp.unmatched_polysemy_chars("龙后的王冠")
                        and {"后", "後"} <= set(s2twp.polysemy_candidates("后")))
        self.assertEqual((), s2twp.unmatched_polysemy_chars("发型"))
        p1 = json.loads(mt._batch_prompt([{"en": "龙后的王冠", "where": "FULL", "terms": []}]))["items"][0]
        p2 = json.loads(mt._batch_prompt([{"en": "发型", "where": "FULL", "terms": []}]))["items"][0]
        self.assertTrue("polysemy" in p1 and "s2twp_baseline" not in p1 and p2["s2twp_baseline"] == "髮型")
        self.assertIsNone(mt.check_answer({"en": "龙后的王冠"}, "龍后的王冠"))
        for src, bad, kw in (("发型", "發型", {}), ("游戏软件", "遊戲軟件", {"taiwan": ("軟件",)}),
                             ("龙爪", "龙爪", {}), ("Iron Sword", "철검", {}), ("Iron Sword", "Меч", {})):
            self.assertIsNotNone(mt.check_answer({"en": src}, bad, **kw), (src, bad))
        self.assertEqual(("KO", "OTHER", "CHS"),
                         (tr.classify_source("철검"), tr.classify("철검"), tr.classify_source("简体尾巴与한글")))
        self.assertEqual(1, cl.leak_counts(["Меч"]).get("cyrillic_left"))
        with self.assertRaisesRegex(RuntimeError, "CYRILLIC_LEFT"):
            fs.script_leak_gate({"cyrillic_left": 1})
        sc = types.SimpleNamespace(
            gaps=[_gap("EN", "Iron Sword"), _gap("CHS", "龙后的王冠"), _gap("KO", "철검")],
            japanese_gaps=[_gap("JA", "鉄の剣")],
            accent_gaps=[_gap("EU", w) for w in ("Épée", "Höhle", "Svärd", "Łuk")],
            winners={}, parsed=[{"record": {"localized": False}}],
        )
        got = {r["en"] for r in mt._mod_todo(sc, set(), {})}
        self.assertTrue({"Iron Sword", "龙后的王冠", "철검", "鉄の剣", "Épée", "Höhle", "Svärd", "Łuk"} <= got)

    def test_p1_surfaces_skypatcher_and_desc_finalscan(self):
        m = self.mo2 / "mods/SurfMod"
        cases = (
            ("SKSE/Plugins/dmenu/customSettings/w.json", '{"name": "Quick Wheel"}', None),
            ("SKSE/Plugins/DynamicStringDistributor/Atlas/a.json", '[{"string": "Mystic Bazaar"}]', "神秘市集"),
            ("SKSE/Plugins/DetailedMiniMap/Translations/en.txt", "Title = World Map\n", None),
            ("SKSE/Plugins/FaceLighting/Languages/en.ini", "[UI]\nLabel = Face Light\n", None),
            ("SKSE/Plugins/IED/Localization/English.json", '{"1": "Gear Display"}', None),
            ("SKSE/Plugins/hdtSkinnedMeshConfigs/localization/zh_tw.json", '{"enable": "Enable"}', None),
            ("Interface/IngredientDescriptions.txt", "1234 : Sweet berry\n", "1234 : 甜美漿果"),
            ("Interface/creatures/wolf.json", '{"name": "Timber Wolf"}', "森林狼"),
            ("SKSE/Plugins/CompletionistData/Translations/c.txt", "KEY_1 | Iron Dagger\n", "KEY_1 | 鐵匕首"),
            ("SKSE/Plugins/FightWithMe/Translations/FightWithMe_ENGLISH.txt", "Fight\tFight Now\n", "Fight\t立即戰鬥"),
            ("Dragonborns Bestiary.ini", "[General]\nsTutorialMessage = Open bestiary\n", "sTutorialMessage = 開啟圖鑑"),
        )
        for rel, body, _ in cases:
            put(m / rel, body)
        for skip in ("Interface/creatures/wolf_loot.json", "Interface/creatures/wolf_resist.json"):
            put(m / skip, '{"name": "Skip"}')
        put(m / "SKSE/Plugins/SkyPatcher/npc/a.ini", "filterByNpcs=0x1:fullName=~Iron Guard~\n")
        put(m / "SurfMod_DESC.ini", "0x800~SurfMod.esp|简体龙\n")
        prov = tr._loose_providers(self.mo2, ["SurfMod"])
        self.assertTrue(all(rel.casefold() in prov for rel, _, _ in cases))
        self.assertTrue("interface/creatures/wolf_loot.json" not in prov
                        and "interface/creatures/wolf_resist.json" not in prov)
        d = {"Sweet berry": "甜美漿果", "Iron Dagger": "鐵匕首", "Fight Now": "立即戰鬥",
             "Mystic Bazaar": "神秘市集", "Open bestiary": "開啟圖鑑", "Timber Wolf": "森林狼"}
        for rel, _, exp in cases:
            if exp:
                out, chg = tr.fill_skse_ui((m / rel).read_bytes(), rel.casefold(), d)
                self.assertTrue(chg and exp in out.decode("utf-8"), rel)
        sc = types.SimpleNamespace(ctx=self.ctx, enabled=["SurfMod"], gaps=[], japanese_gaps=[], accent_gaps=[],
                                   winners={k: v[-1] for k, v in prov.items()}, parsed=[])
        self.assertEqual(["Iron Guard"], [r["text"] for r in tr.skypatcher_fullname_rows(sc)])
        self.assertIn("Iron Guard", {r["en"] for r in mt._mod_todo(sc, set(), {})})
        self.assertEqual("desc_ini", fs._desc_ini_values(sc)[0][2]["surface"])
        al = fs._allowlist_matcher([{"text": "Exact", "reason": "1"}, {"plugin": "A.esp", "reason": "2"},
                                    {"surface": "skse_ui", "reason": "3"}])
        self.assertTrue(al({"text": "Exact"}) and al({"plugin": "a.esp"}) and al({"surface": "skse_ui"}) and not al({"text": "X"}))

    def test_p2_renewal_slots_expanded(self):
        raw = (ROOT / "config/renewal-slots.json").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        slots = json.loads(raw.decode("utf-8"))["slots"]
        sids = [s["slot_id"] for s in slots]
        self.assertTrue(len(slots) >= 78 and len(sids) == len(set(sids)))
        self.assertTrue({"female-body", "male-body", "fire-embers-fx", "combat-overhaul", "camera-overhaul",
                         "quick-wheel-menu", "minimap-overhaul", "bugfix-foundation", "music-distributor"} <= set(sids))
        cids, mids = [], []
        for s in slots:
            g = {c["id"]: c.get("supersedes") or () for c in s["known_candidates"]}
            cids += list(g)
            mids += [c["modid"] for c in s["known_candidates"] if c.get("modid")]
            for u in g:
                seen, q = set(), list(g[u])
                while q:
                    v = q.pop()
                    self.assertNotEqual(u, v)
                    if v not in seen:
                        seen.add(v)
                        q += list(g.get(v, ()))
        self.assertEqual((len(cids), len(mids)), (len(set(cids)), len(set(mids))))

    def test_p3_missing_mesh_compat_repairs_and_hardening(self):
        esp1 = plugin_bytes([group("ARMA", [
            record("ARMA", 0x01000800, [sub("MOD2", z("custom\\missing.nif"))]),
            record("ARMA", 0x01000801, [sub("MOD2", z("armor\\iron\\cuirass.nif"))]),
            record("ARMA", 0x01000802, [sub("MOD2", z("custom\\cleared.nif"))]),
        ])], masters=("Skyrim.esm",))
        esp2 = plugin_bytes([group("ARMA", [record("ARMA", 0x01000802, [sub("MOD2", z(""))])])],
                            masters=("Skyrim.esm", "Armor.esp"))
        put(self.mo2 / "mods/ArmorMod/Armor.esp", esp1)
        put(self.mo2 / "mods/PatchMod/Patch.esp", esp2)
        self.profile_files(modlist="+PatchMod\n+ArmorMod\n", plugins="*Skyrim.esm\n*Armor.esp\n*Patch.esp\n")
        ents = [self.entry("ArmorMod"), self.entry("PatchMod")]
        r1 = vfs.texture_qa(self.ctx, ents)
        self.assertEqual((1, "FAIL", "MISSING_MESH"),
                         (r1["missing_mesh_count"], vfs.purple_gate(r1)["status"], r1["rows"][0]["severity"]))
        put(self.mo2 / "mods/ArmorMod/meshes/custom/missing.nif", b"Gamebryo File Format\n")
        r2 = vfs.texture_qa(self.ctx, ents)
        self.assertEqual((0, "PASS"), (r2["missing_mesh_count"], vfs.purple_gate(r2)["status"]))
        put(self.ctx.catalogue, json.dumps({
            "stability_baseline": [{"name": "BaseDll", "install_kind": "mo2_mod"}],
            "entries": [self.entry("BadDll"), self.entry("BaseDll")],
        }))
        for nm in ("BadDll", "BaseDll"):
            put(self.mo2 / f"mods/{nm}/SKSE/Plugins/{nm}.dll", b"MZ")
        self.profile_files(modlist="+BadDll\n+BaseDll\n", plugins="*Skyrim.esm\n")
        fd = {"dlls": [{"kind": "skse_dll", "mod": "BadDll", "dll": "BadDll.dll", "effective": True,
                        "status": "HEADER_BAD", "reason": "bad", "header": {}}],
              "duplicates": [], "log": None, "runtime": "1.7.104", "unreadable": []}
        with mock.patch.object(vfs, "inspect_dlls", return_value=fd):
            cr = vfs.compat(self.ctx, entries=[self.entry("BadDll")], write_reports=False)
        self.assertTrue("BadDll" in cr["would_disable"] and any(b["mod"] == "BadDll" for b in cr["launch_blockers"]))
        calls, self.ctx._go_report = [], {}
        def fcomp(ctx, **kw):
            calls.append(1)
            on = [l[1:] for l in (ctx.profile_dir / "modlist.txt").read_text("utf-8").splitlines() if l.startswith("+")]
            return {"mods": [{"name": "BadDll", "enabled": True, "artifacts": [fd["dlls"][0]]}] if "BadDll" in on else [],
                    "launch_blockers": [], "counts": {}}
        with mock.patch.object(modops.modops_stability, "baseline_status",
                               return_value={"ready": True, "blockers": [], "unverified": []}), \
             mock.patch.object(modops, "post_cht_capacity_gate", return_value={}), \
             mock.patch.object(modops.modops_compat, "compat", side_effect=fcomp), \
             mock.patch.object(modops.modops_compat, "summary", return_value="ok"), \
             mock.patch.object(modops, "require_compatible_plugins"):
            quiet(modops.go_gates, types.SimpleNamespace(
                ctx=self.ctx, entries=[self.entry("BadDll"), self.entry("BaseDll")], payload={}, open=[], lod=False, retexture=False))
        self.assertTrue(len(calls) == 2 and "-BadDll" in (self.ctx.profile_dir / "modlist.txt").read_text("utf-8"))
        dark = {"mod_health": {k: {"status": "FAIL", "choice": "interior_too_dark"} for k in ("a", "b")}}
        vds = wq.visual_blocking_defects(dark)
        self.assertEqual("INTERIOR_TOO_DARK", vds[0]["code"])
        ui_res = {"blocking_defects": vds, "ui_qa": {"checks": [
            {"status": "FAIL", "name": "d", "reason": "WIDGET_CLIPPED_BY_LETTERBOX"},
            {"status": "FAIL", "name": "m", "reason": "MAP_VIEWPORT_BLANK_OR_HAZE"},
        ]}}
        acts = {f["action"] for f in lg.classify_live_failures(ui_res)["findings"]}
        self.assertTrue({"interior_lighting_lift", "mcm_ini_sync", "display_tune"} <= acts)
        dead = put(self.mo2 / "mods/SpidMod/SKSE/Plugins/Bad_DISTR.ini", "x")
        self.profile_files(modlist="+SpidMod\n+BadDll\n+CoreMod\n", plugins="*Skyrim.esm\n")
        put(self.mo2 / "mods/CoreMod/SKSE/Plugins/EngineFixes.dll", b"MZ")
        fdiag = {"findings": [{"failure_class": "c", "tool": None, "action": a, "culprit": None, "reason": a}
                              for a in ("spid_rule_hide", "mcm_ini_sync", "display_tune", "interior_lighting_lift", "skse_scan")]}
        with mock.patch.object(lg, "classify_live_failures", return_value=fdiag), \
             mock.patch.object(lg, "dead_rule_files", return_value=([dead], {})), \
             mock.patch.object(mcm, "apply_runtime_settings", return_value={"ok": True}) as mm, \
             mock.patch.object(modops.modops_stability, "tune", return_value={"ok": True}) as mtune, \
             mock.patch.object(modops.modops_compat, "inspect_dlls", return_value=fd):
            ar = wq.dispatch_auto_repairs(self.ctx, {}, apply=True)
        self.assertTrue(dead.with_name(dead.name + ".mohidden").exists()
                        and (mm.call_count, mtune.call_count) == (2, 1) and all(a["executed"] for a in ar["actions"]))
        trow = {"frames": ["a.png"], "facts": {"purple": 0.0, "floating": False, "luma": 50.0, "fps": 60.0, "flicker": 0.0}}
        with mock.patch.object(uiqa, "interior_shadow_crush", return_value=True):
            self.assertIn("bad_light", tour.judge(trow, {"kind": "place", "out": False, "zh": "內"}, lambda *a: {"status": "PASS"})["defects"])
            self.assertNotIn("bad_light", tour.judge(trow, {"kind": "place", "out": True, "zh": "外"}, lambda *a: {"status": "PASS"})["defects"])
        self.profile_files(modlist="+BadDll\n+CoreMod\n", plugins="*Skyrim.esm\n")
        e2 = [self.entry("BadDll"), self.entry("CoreMod")]
        self.assertIsNone(ad.auto_quarantine_crash_dll(self.ctx, {"module": "SkyrimSE.exe", "top_frames": ["EngineFixes.dll+1"]}, e2))
        self.assertIsNone(ad.auto_quarantine_crash_dll(self.ctx, {"module": "SkyrimSE.exe", "top_frames": ["BadDll.dll+2"]}, e2))
        self.assertEqual("BadDll", ad.auto_quarantine_crash_dll(self.ctx, {"module": "SkyrimSE.exe", "top_frames": ["BadDll.dll+2"]}, e2))
        go = types.SimpleNamespace(ctx=self.ctx, relaunches=0, rebuild=False)
        self.ctx._go_report = {"auto_repaired_tools": ["pgpatcher"]}
        self.assertTrue(quiet(modops.go_again, go))
        self.ctx._go_report["auto_repaired_tools"] = ["pgpatcher"]
        self.assertFalse(quiet(modops.go_again, go))

    def test_p3_hardening_and_p4_lean(self):
        out_m = self.mo2 / "mods/PGPatcher Output"
        rows = [{"severity": "PURPLE", "mod": "PGPatcher Output", "mesh": f"meshes/p/m{i}.nif"} for i in range(150)]
        for r in rows:
            put(out_m / r["mesh"], b"nif")
        with mock.patch.object(tex, "texture_qa", return_value={"status": "COMPLETE", "scanned_meshes": 15000, "rows": rows}), \
             mock.patch.object(vfs, "named_models", return_value=set()):
            self.assertEqual(150, modops._prune_pgpatcher_purple(self.ctx, out_m, []))
        dmni = put(self.mo2 / "mods/D/SKSE/Plugins/DialogueMoreNPCInfo.ini", "[Window]\niPosX = 4000\nfPosX = 1.5\n")
        th = put(self.mo2 / "mods/T/MCM/Settings/TrueHUD.ini", "[BossBar]\nfBossBarX = 1.5\n[RecentLoot]\nfRecentLootY = -0.2\n")
        self.assertEqual(4, len(mcm._hud_coord_warnings(lambda rel: [(None, dmni if "Dialogue" in rel else th)], 0)))
        c_png = write_png(self.base / "c.png", 320, 200,
                          lambda x, y: (220, 220, 220) if y < 44 and ((x // 24) % 2 == 1) else (20, 20, 20))
        o_png = write_png(self.base / "o.png", 320, 200, lambda x, y: (40, 40, 40))
        self.assertTrue(uiqa._corner_edge_widget_clip({"path": str(c_png)})
                        and not uiqa._corner_edge_widget_clip({"path": str(o_png)}))
        ks = []
        snd = types.SimpleNamespace(key=lambda k, ms=80: ks.append(k), guard=lambda: None, mouse=lambda *a, **k: None,
                                    button=lambda b, ms, during=None, first_ms=0: during() if during else None)
        kw = dict(pid=1, process_alive=lambda: True, health_check=lambda: False,
                  capture=lambda *a: None, sleep=lambda s: None, clock=lambda: 0.0)
        n0 = types.SimpleNamespace(COMMANDS=(), request=lambda c, **k: {"journal_menu_open": False, "main_menu_open": False})
        self.assertEqual("JOURNAL_MENU_NOT_OPEN", wq.return_to_main_menu(snd, n0, **kw)["reason"])
        sq = iter([{"main_menu_open": False}, {"journal_menu_open": True, "journal_tab": "quests", "main_menu_open": False},
                   {"main_menu_open": True}])
        n1 = types.SimpleNamespace(COMMANDS=(), request=lambda c, **k: next(sq, {"main_menu_open": True}) if c == "state" else {"ok": True})
        self.assertEqual(("PASS", 2), (wq.return_to_main_menu(snd, n1, **kw)["status"], ks.count("Right")))
        for mp1, exp in ((100.0, "UNVERIFIED"), (85.0, "PASS")):
            seen_h, clk = [0], [0.0]
            def req_h(c, **k):
                if c == "healing": seen_h[0] = 1
                elif seen_h[0]: seen_h[0] += 1
                return {"ok": True, "ready": True, "healing_left": True, "casting_healing": True,
                        "magicka_current": 100.0 if seen_h[0] <= 2 else mp1, "spell_cast_events": 0}
            nh = types.SimpleNamespace(request=req_h)
            out_e = aex.run_extra(snd, nh, lambda l: {"path": "x.png"}, health_check=lambda: False,
                                  window_state=lambda: {"hung": False}, clock=lambda: clk[0],
                                  sleep=lambda s: clk.__setitem__(0, clk[0] + s))
            self.assertEqual(exp, next(g for g in out_e["groups"] if g["name"] == "restoration_healing")["status"])
        sav = put(self.ctx.profile_dir / "saves/Save1.ess", b"TESV_SAVEGAME" + struct.pack("<II", 4, 12) + b"\0" * 64)
        put(sav.with_suffix(".skse"), b"")
        put(self.ctx.backup / "played/index.json", json.dumps({"Save1.ess": {"path": "D:/bak/Save1.ess"}}))
        st = {"advice": {}}
        with mock.patch.object(lg, "_ess_header", return_value={"ok": True}):
            ready._newest_save(self.ctx, st)
        self.assertTrue("Save1.skse" in st["advice"]["newest_save"] and "D:/bak/Save1.ess" in st["advice"]["newest_save"])
        a1, a2 = put(self.ctx.downloads / "GRIM.7z", b"same"), put(self.ctx.downloads / "GRIM (1).7z", b"same")
        fut = put(self.ctx.downloads / "Fut (1).7z", b"uniq")
        gh, cf = put(self.ctx.downloads / "GH.zip", b"ghb"), put(self.ctx.downloads / "Cf.zip", b"tam")
        for p in (a1, a2, fut, gh, cf):
            os.utime(p, (1, 1))
        gr = self.entry("GH", kind="github", repo="o/r", archive="GH.zip")
        cr_e = self.entry("Cf", kind="github", repo="o/c", archive="Cf.zip")
        for e, fp in ((gr, gh), (cr_e, cf)):
            put(self.mo2 / f"mods/{e['name']}/a.esp", b"x")
            modops.write_json(self.mo2 / f"mods/{e['name']}/.modops-install.json", {**e, "sha256": modops.sha256(fp)})
        modops.record_provenance(modops.prov_path(self.ctx), "installed", {
            "name": "Cf", "kind": "github", "repo": "o/c", "archive": "Cf.zip", "sha256": "0" * 64})
        self.catalog([gr, cr_e])
        vmap = {p.name: rs for p, rs in modops.archive_victims(self.ctx, modops.read_catalogue(self.ctx))[0]}
        self.assertTrue("GRIM (1).7z" in vmap and vmap["GRIM (1).7z"][0]["kind"] == "duplicate_archive"
                        and "GRIM.7z" not in vmap and "Fut (1).7z" not in vmap)
        self.assertTrue("GH.zip" in vmap and "Cf.zip" not in vmap
                        and a2 in modops.record_spent(self.ctx, [(a2, vmap["GRIM (1).7z"])]))
        om = put(self.ctx.downloads / "Gone.7z.meta", b"m")
        lm_a, lm = put(self.ctx.downloads / "Live.7z", b"a"), put(self.ctx.downloads / "Live.7z.meta", b"m")
        ob, nb = put(self.ctx.profile_dir / "a.bak", b"b"), put(self.ctx.profile_dir / "b.old", b"b")
        now = time.time()
        os.utime(ob, (now - 90000, now - 90000))
        os.utime(nb, (now, now))
        wv = {p for p, _ in vfs.work_victims(self.ctx, now)}
        self.assertTrue({om, ob} <= wv and not ({lm, lm_a, nb} & wv))
