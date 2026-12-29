import json, os, struct, time, types, unittest
from unittest import mock

import fixture  # noqa: F401
from fixture import FakeMO2, ROOT, modops, put, quiet, write_png
from _helpers import group, plugin_bytes, record, sub, z
import modops_actions_extra as aex, modops_autodebug as ad, modops_contracts_leaf as cl
import modops_finalscan as fs, modops_loggates as lg, modops_mcm as mcm
import modops_model_translate as mt, modops_ready as ready, modops_s2twp as s2twp, modops_shared as sh
import modops_textures as tex, modops_tour as tour, modops_translate as tr
import modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq


def _gap(cls, txt):
    return {**jl('{"mod":"M","surface":"plugin_text","plugin":"A.esp","record":"WEAP","subrecord":"FULL","parsed":0}'), "class": cls, "text": txt}


NS, jd, jl = types.SimpleNamespace, json.dumps, json.loads
_ut = lambda ps, t: [os.utime(p, (t, t)) for p in ps]


class V1111dRegressions(FakeMO2, unittest.TestCase):
    def test_p1_polysemy_and_multilingual(self):
        eq, ok, ca, cs, cl_ = self.assertEqual, self.assertTrue, mt.check_answer, tr.classify_source, tr.classify
        upc, pc = s2twp.unmatched_polysemy_chars, s2twp.polysemy_candidates
        p1, p2, p3 = (jl(mt._batch_prompt([{"en": s, "where": "FULL", "terms": []}]))["items"][0] for s in "龙后的王冠 发型 剣の体術".split())
        ok("后" in upc("龙后的王冠") and {"后", "後"} <= set(pc("后")) and "polysemy" in p1 and p1.get("s2twp_baseline") == "龍後的王冠"
           and p2["s2twp_baseline"] == "髮型" and not ({"polysemy", "s2twp_baseline"} & p3.keys()))
        eq(((), ("裡", "里"), ()), (upc("发型"), pc("里"), upc("才")))
        ok(all(ca({"en": s}, g) is None for s, g in jl('[["龙后的王冠","龍后的王冠"],["面白い話","有趣的故事"],["本当ですか","真的嗎"],["剣の体術","劍術"]]'))
           and ca(jl('{"en":"体力","class":"JA"}'), "體力") is None)
        ok(all(ca({"en": s}, b, **kw) is not None for s, b, kw in jl(
            '[["发型","發型",{}],["游戏软件","遊戲軟件",{"taiwan":["軟件"]}],["龙后的王冠","龍后",{}],'
            '["龙爪","龙爪",{}],["Iron Sword","철검",{}],["Iron Sword","Меч",{}]]')))
        ud, rj = tr.usable_dictionary(jl('{"철검":"鐵劍","Iron":"【ARCA】설원 套裝"}'))
        eq(("KO", "OTHER", "CHS", "KO", {"철검": "鐵劍"}, ["Iron"], 1), (
            cs("철검"), cl_("철검"), cs("简体尾巴与한글"), cl_("【ARCA】설원 套裝"), ud, [r["en"] for r in rj], cl.leak_counts(["Меч"]).get("cyrillic_left")))
        with self.assertRaisesRegex(RuntimeError, "CYRILLIC_LEFT"): fs.script_leak_gate({"cyrillic_left": 1})
        sc = NS(gaps=[_gap(k, v) for k, v in jl('[["EN","Iron Sword"],["CHS","龙后的王冠"],["KO","철검"]]')],
                japanese_gaps=[_gap("JA", "鉄の剣")], accent_gaps=[_gap("EU", w) for w in "Épée Höhle Svärd Łuk".split()],
                winners={}, parsed=jl('[{"record":{"localized":false}}]'))
        ok(set("Iron Sword|龙后的王冠|철검|鉄の剣|Épée|Höhle|Svärd|Łuk".split("|")) <= {r["en"] for r in mt._mod_todo(sc, set(), {})})
        eq([], mt._mod_todo(NS(gaps=[], japanese_gaps=None, accent_gaps=None, winners={}, parsed=[]), set(), {}))

    def test_p1_surfaces_skypatcher_and_desc_finalscan(self):
        eq, ok, m, fsu = self.assertEqual, self.assertTrue, self.mo2 / "mods/SurfMod", tr.fill_skse_ui
        cases = jl(
            '[["SKSE/Plugins/dmenu/customSettings/w.json","{\\"name\\": \\"Quick Wheel\\"}",null],'
            '["SKSE/Plugins/DynamicStringDistributor/Atlas/a.json","[{\\"string\\": \\"Mystic Bazaar\\"}]","神秘市集"],'
            '["SKSE/Plugins/DetailedMiniMap/Translations/en.txt","Title = World Map\\n",null],'
            '["SKSE/Plugins/FaceLighting/Languages/en.ini","[UI]\\nLabel = Face Light\\n",null],'
            '["SKSE/Plugins/FaceLighting/Languages/zh-CN.ini","[Strings]\\ndialogueTitle=对话 NPC 面光\\n","對話 NPC 面光"],'
            '["SKSE/Plugins/IED/Localization/English.json","{\\"1\\": \\"Gear Display\\"}",null],'
            '["SKSE/Plugins/hdtSkinnedMeshConfigs/localization/zh_tw.json","{\\"enable\\": \\"Enable\\"}",null],'
            '["Interface/IngredientDescriptions.txt","1234 : Sweet berry\\n","1234 : 甜美漿果"],'
            '["Interface/creatures/categories.json","{\\"categories\\": {\\"animals\\": \\"animals\\"}}","動物"],'
            '["Interface/creatures/wolf.json","{\\"name\\": \\"Timber Wolf\\"}","森林狼"],'
            '["SKSE/Plugins/CompletionistData/Translations/Completionist_Translations_M.txt","KEY_1 | Iron Dagger\\n","KEY_1 | 鐵匕首"],'
            '["Dragonborns Bestiary.ini","[General]\\nsTutorialMessage = Open bestiary\\n","sTutorialMessage = 開啟圖鑑"]]'
        ) + [["SKSE/Plugins/FightWithMe/Translations/FightWithMe_ENGLISH.txt", b"Fight\t\tFight Now\r\n", "Fight\t\t立即戰鬥\r\n"]]
        skips = "Interface/creatures/wolf_loot.json Interface/creatures/wolf_resist.json SKSE/Plugins/CompletionistData/Translations/de.txt".split()
        for rel, body, _ in cases: put(m / rel, body)
        for s in skips: put(m / s, '{"name": "Skip"}')
        put(m / "SKSE/Plugins/SkyPatcher/npc/a.ini", b"\xef\xbb\xbf; fullName=~B~\n// fullName=~S~\nfilterByNpcs=0x1:fullName=~Iron Guard~ ; fullName=~T~\n")
        put(m / "surfmod_desc.ini", "0x800~SurfMod.esp|简体龙\n")
        prov = tr._loose_providers(self.mo2, ["SurfMod"])
        ok(all(r.casefold() in prov for r, _, _ in cases) and "surfmod_desc.ini" in prov and all(s.casefold() not in prov for s in skips))
        d = jl('{"Sweet berry":"甜美漿果","Iron Dagger":"鐵匕首","Fight Now":"立即戰鬥","animals":"動物",'
               '"Mystic Bazaar":"神秘市集","Open bestiary":"開啟圖鑑","Timber Wolf":"森林狼","King\'s berry":"王者漿果"}')
        for rel, _, exp in cases:
            if exp:
                out, chg = fsu((m / rel).read_bytes(), rel.casefold(), d)
                ok(chg and exp in out.decode(), rel)
        cp_o, cp_c = fsu(b"1 : King\x92s berry\n", "interface/ingredientdescriptions.txt", d)
        u16_o, u16_c = fsu(b"\xff\xfe" + "1 : Sweet berry\n".encode("utf-16-le"), "interface/ingredientdescriptions.txt", d)
        ce_o, _ = fsu(b"buttoncomparetext=None\nnonetext=None\n", tr.CE_TRANSLATION_INI.casefold(), {})
        ok(cp_c and "王者漿果" in cp_o.decode() and u16_c and u16_o.startswith(b"\xff\xfe") and "甜美漿果" in u16_o[2:].decode("utf-16-le")
           and "buttoncomparetext=比較" in ce_o.decode() and "nonetext=無" in ce_o.decode())
        eq("k=NEW ; tail\n", tr._rewrite_line_values("k=old ; tail\n", tr._rc(r"^(k=)(\w+)(-\d+)?( ; tail)$"), lambda _k, _v: "NEW"))
        bsa_p = put(m / "LegacyoftheDragonborn - Main.bsa", b"1 : Sweet berry\n")
        wins = {**{k: v[-1] for k, v in prov.items()}, "interface/ingredientdescriptions.txt": ("SurfMod", bsa_p)}
        sc = NS(ctx=self.ctx, enabled=["SurfMod"], gaps=[], japanese_gaps=[], accent_gaps=[], winners=wins, parsed=[], providers={})
        eq(("interface/ingredientdescriptions.txt", ["Iron Guard"], "desc_ini"), (
            {x[0]: x[1]["relative"] for x in tr._resource_fills(sc, d)}["interface/ingredientdescriptions.txt"],
            [r["text"] for r in tr.skypatcher_fullname_rows(sc)], fs._desc_ini_values(sc)[0][2]["surface"]))
        ok("Iron Guard" in {r["en"] for r in mt._mod_todo(sc, set(), {})})
        put(self.mo2 / "mods/ModOps - CHT SkyPatcher Name Preserve/SKSE/Plugins/SkyPatcher/npc/a.ini", "filterByNpcs=0x1:fullName=~鐵衛~\n")
        sc.enabled = ["SurfMod", "ModOps - CHT SkyPatcher Name Preserve"]
        eq([], tr.skypatcher_fullname_rows(sc))
        al = fs._allowlist_matcher(jl('[{"text":"Exact","reason":"1"},{"plugin":"A.esp","reason":"2"},{"surface":"skse_ui","reason":"3"}]'))
        ok(al({"text": "Exact"}) and al({"plugin": "a.esp"}) and al({"surface": "skse_ui"}) and not al({"text": "X"}))

    def test_p2_renewal_slots_expanded(self):
        eq, ok, raw = self.assertEqual, self.assertTrue, (ROOT / "config/renewal-slots.json").read_bytes()
        slots = jl(raw.decode())["slots"]
        smap = {s["slot_id"]: s for s in slots}
        need_s = set(("female-body female-body-physics male-body fire-embers-fx fire-audio-sfx combat-overhaul first-person-camera third-person-camera "
                      "race-overhaul standing-stones-overhaul mesh-bugfixes quick-wheel-menu minimap-overhaul bugfix-foundation engine-bug-fixes "
                      "scrambled-bugs-fix po3-tweaks-framework music-distributor").split())
        ok(b"\r\n" not in raw and len(slots) >= 85 and len(smap) == len(slots) and need_s <= set(smap))
        cands = [c for s in slots for c in s["known_candidates"]]
        by_id, mids = {c["id"]: c for c in cands}, [c["modid"] for c in cands if c.get("modid")]
        for s in slots:
            g = {c["id"]: c.get("supersedes") or () for c in s["known_candidates"]}
            for u in g:
                seen, q = set(), list(g[u])
                while q:
                    v = q.pop()
                    ok(u != v)
                    if v not in seen: seen.add(v) or q.extend(g.get(v, ()))
        eq((len(cands), len(mids)), (len(by_id), len(set(mids))))
        no_sup = "cbbe-3ba-30174 wheeler-refined-167380 ruins-clutter-pbr-152196 embers-xd-37085 rustic-clothing-4703".split()
        no_17 = "improved-camera-93962 wheeler-97345 dragons-eye-minimap-135489 scrambled-bugs-43532 smoothcam-41252".split()
        unsafe_s = ("alchemy-overhaul enchanting-overhaul food-cooking-overhaul religion-overhaul race-overhaul standing-stones-overhaul "
                    "child-overhaul road-overhaul bugfix-foundation horses-overhaul dragons-overhaul fire-embers-fx").split()
        ok(not ({39359, 83340, 52313} & set(mids)) and all(not by_id[k].get("supersedes") for k in no_sup)
           and all("1.7.104" not in (by_id[k].get("runtimes") or ()) for k in no_17)
           and by_id["music-type-distributor-ng-193447"]["runtimes"] == ["1.7.104"]
           and all(smap[k]["save_safe_default"] is False for k in unsafe_s))

    def test_p3_missing_mesh_compat_repairs_and_hardening(self):
        eq, ok, mp, md, E, c = self.assertEqual, self.assertTrue, mock.patch.object, self.mo2 / "mods", self.entry, self.ctx
        pr, tq, pg, ms, mc, ga = self.profile_files, vfs.texture_qa, vfs.purple_gate, modops.modops_stability, modops.modops_compat, modops.go_again
        P = lambda r, d: put(md / r, d)
        R = lambda i, *ss, k="ARMA", f=0: record(k, 0x01000800 + i, [sub(t, z(s)) for t, s in ss], flags=f)
        esp1 = plugin_bytes([group("ARMA", [
            R(0, ("MOD2", "custom\\missing.nif"), ("MOD3", "custom\\gone_slot.nif")), R(1, ("MOD2", "armor\\iron\\cuirass.nif")),
            R(2, ("MOD2", "custom\\cleared.nif")), R(3, ("MOD2", "custom\\del_me.nif")), R(4, ("MOD2", "custom\\ign.nif"), f=0x1000),
            R(5, ("MOD2", "\\meshes\\custom\\\\norm.nif")),
        ])], masters=("Skyrim.esm",))
        esp2 = plugin_bytes([group("ARMA", [R(0, ("MOD2", "custom\\missing.nif")), R(2, ("MOD2", "")), R(3, f=0x20)])], masters=("Skyrim.esm", "Armor.esp"))
        esp_cc = plugin_bytes([group("ARMO", [R(0x100, ("MOD2", "custom\\ccor_miss.nif"), k="ARMO")])], masters=("Skyrim.esm",))
        for rel, dat in (("ArmorMod/Armor.esp", esp1), ("ArmorMod/meshes/custom/norm.nif", b"Gamebryo File Format\n"),
                         ("PatchMod/Patch.esp", esp2), ("CCMod/CCOR.esp", esp_cc)): P(rel, dat)
        pr(modlist="+CCMod\n+PatchMod\n+ArmorMod\n", plugins="*Skyrim.esm\n*Armor.esp\n*Patch.esp\n*CCOR.esp\n")
        ents = [E(n) for n in "ArmorMod PatchMod CCMod".split()]
        r1 = tq(c, ents)
        eq((2, "FAIL", ["meshes/custom/ccor_miss.nif", "meshes/custom/missing.nif"], None),
           (r1["missing_mesh_count"], pg(r1)["status"], sorted(r["mesh"] for r in r1["rows"]), pg(None)["missing_mesh_count"]))
        for rel in ("ArmorMod/meshes/custom/missing.nif", "CCMod/meshes/custom/ccor_miss.nif"): P(rel, b"Gamebryo File Format\n")
        r2 = tq(c, ents)
        eq((0, "PASS"), (r2["missing_mesh_count"], pg(r2)["status"]))
        self.catalog(ents)
        pr(modlist="+CCMod\n", plugins="*CCOR.esp\n")
        with mp(modops, "write_profile"), mp(modops, "run_texture_qa", return_value={"purple_gate": "PASS"}) as rq:
            modops._auto_quarantine_purple(c, ents, jl(
                '{"purple_gate":"FAIL","purple_pgpatcher":1,"purple_outside_allowlist":1,'
                '"rows":[{"severity":"PURPLE","mod":"PGPatcher Output"},{"severity":"MISSING_MESH","mod":"CCMod"}]}'), [])
        eq(1, rq.call_count)
        names3 = "BadDll BadDll2 BaseDll".split()
        put(c.catalogue, jd({"stability_baseline": [{"name": "BaseDll", "install_kind": "mo2_mod"}], "entries": [E(n) for n in names3]}))
        for nm in names3: P(f"{nm}/SKSE/Plugins/{nm}.dll", b"MZ")
        pr(modlist="+BadDll\n+BadDll2\n+BaseDll\n", plugins="*Skyrim.esm\n")
        fd = jl('{"dlls":[{"kind":"skse_dll","mod":"BadDll","dll":"BadDll.dll","effective":true,"status":"HEADER_BAD","reason":"bad","header":{}}],'
                '"duplicates":[],"log":null,"runtime":"1.7.104","unreadable":[]}')
        with mp(vfs, "inspect_dlls", return_value=fd): cr = vfs.compat(c, entries=[E("BadDll")], write_reports=False)
        ok("BadDll" in cr["would_disable"] and any(b["mod"] == "BadDll" for b in cr["launch_blockers"]))
        calls, c._go_report = [], {}
        def fcomp(ctx, **kw):
            calls.append(kw.get("payload"))
            on = [l[1:] for l in (ctx.profile_dir / "modlist.txt").read_text("utf-8").splitlines() if l.startswith("+")]
            nm = "BadDll" if "BadDll" in on else ("BadDll2" if "BadDll2" in on else None)
            return {"mods": [{"name": nm, "enabled": True, "artifacts": [{**fd["dlls"][0], "mod": nm}]}] if nm else [], "launch_blockers": [], "counts": {}}
        go_g = NS(ctx=c, entries=[E(n) for n in names3], payload=[{"name": n} for n in names3], open=[], lod=False, retexture=False)
        with mp(ms, "baseline_status", return_value=jl('{"ready":true,"blockers":[],"unverified":[]}')), \
             mp(modops, "post_cht_capacity_gate", return_value={}), mp(mc, "compat", side_effect=fcomp), \
             mp(mc, "summary", return_value="ok"), mp(modops, "require_compatible_plugins"):
            quiet(modops.go_gates, go_g)
        ml = (c.profile_dir / "modlist.txt").read_text("utf-8")
        ok(len(calls) == 3 and "-BadDll" in ml and "-BadDll2" in ml and {"BadDll", "BadDll2"} <= getattr(c, "_go_disable", set())
           and [r["name"] for r in go_g.payload] == ["BaseDll"])
        vds = wq.visual_blocking_defects(jl(
            '{"mod_health":{"a":{"status":"FAIL","choice":"interior_too_dark"},'
            '"b":{"status":"FAIL","choice":"interior_too_dark"}}}'))
        ui_res = {"blocking_defects": vds, "ui_qa": jl(
            '{"checks":[{"status":"FAIL","name":"d","reason":"WIDGET_CLIPPED_BY_LETTERBOX"},'
            '{"status":"FAIL","name":"m","reason":"MAP_VIEWPORT_BLANK_OR_HAZE"}]}')}
        ok(vds[0]["code"] == "INTERIOR_TOO_DARK"
           and {"interior_lighting_lift", "mcm_ini_sync", "display_tune"} <= {f["action"] for f in lg.classify_live_failures(ui_res)["findings"]})
        dead = P("SpidMod/SKSE/Plugins/Bad_DISTR.ini", "x")
        pr(modlist="+SpidMod\n+BadDll\n+CoreMod\n", plugins="*Skyrim.esm\n")
        P("CoreMod/SKSE/Plugins/EngineFixes.dll", b"MZ")
        fdiag = {"findings": [{"failure_class": "c", "tool": None, "action": a, "culprit": None, "reason": a}
                              for a in "spid_rule_hide mcm_ini_sync display_tune interior_lighting_lift skse_scan".split()]}
        with mp(lg, "classify_live_failures", return_value=fdiag), mp(lg, "dead_rule_files", return_value=([dead], {})), \
             mp(mcm, "apply_runtime_settings", return_value={"ok": True}) as mm, mp(ms, "tune", return_value={"ok": True}) as mtune, \
             mp(mc, "inspect_dlls", return_value=fd):
            ar = wq.dispatch_auto_repairs(c, {}, apply=True)
        ok(dead.with_name(dead.name + ".mohidden").exists() and (mm.call_count, mtune.call_count) == (2, 1) and all(a["executed"] for a in ar["actions"]))
        trow, okj = jl('{"frames":["a.png"],"facts":{"purple":0.0,"floating":false,"luma":50.0,"fps":60.0,"flicker":0.0}}'), lambda *a: {"status": "PASS"}
        with mp(uiqa, "interior_shadow_crush", return_value=True):
            d_in, d_out = (tour.judge(trow, {"kind": "place", "out": o, "zh": "x"}, okj)["defects"] for o in (False, True))
        ok("bad_light" in d_in and "bad_light" not in d_out)
        pr(modlist="+BadDll\n+CoreMod\n", plugins="*Skyrim.esm\n")
        e2 = [E("BadDll"), E("CoreMod")]
        eq((None, None, "BadDll"), tuple(ad.auto_quarantine_crash_dll(c, {"module": "SkyrimSE.exe", "top_frames": [f]}, e2)
                                         for f in ("EngineFixes.dll+1", "BadDll.dll+2", "BadDll.dll+2")))
        go, c._go_report = NS(ctx=c, relaunches=0, rebuild=False), {}
        ok(not quiet(ga, go) and "_retried_tools" not in c._go_report)
        c._go_report = {"auto_repaired_tools": ["pgpatcher"]}
        ok(quiet(ga, go))
        c._go_report["auto_repaired_tools"] = ["pgpatcher"]
        ok(not quiet(ga, go))
        go.relaunches, c._go_report = modops.CRASH_RELAUNCHES, {"auto_repaired_tools": ["lod"]}
        ok(not quiet(ga, go) and c._go_report.get("auto_repaired_tools") == ["lod"])

    def test_p3_hardening_and_p4_lean(self):
        eq, ok, mp, md, dl, c = self.assertEqual, self.assertTrue, mock.patch.object, self.mo2 / "mods", self.ctx.downloads, self.ctx
        out_m = md / "PGPatcher Output"
        rows = [{"severity": "PURPLE", "mod": "PGPatcher Output", "mesh": f"meshes/p/m{i}.nif"} for i in range(150)]
        for r in rows: put(out_m / r["mesh"], b"nif")
        with mp(tex, "texture_qa", return_value={"status": "COMPLETE", "scanned_meshes": 15000, "rows": rows}), mp(vfs, "named_models", return_value=set()):
            eq(150, modops._prune_pgpatcher_purple(c, out_m, []))
        dmni = put(md / "D/SKSE/Plugins/DialogueMoreNPCInfo.ini", "[Window]\niPosX = 4000\nfPosX = 1.5\n")
        th = put(md / "T/MCM/Settings/TrueHUD.ini", "[BossBar]\nfBossBarX = 1.5\n[RecentLoot]\nfRecentLootY = -0.2\n")
        eq(4, len(mcm._hud_coord_warnings(lambda rel: [(None, dmni if "Dialogue" in rel else th)], 0)))
        c_png = write_png(self.base / "c.png", 320, 200, lambda x, y: (220, 220, 220) if y < 44 and ((x // 24) % 2 == 1) else (20, 20, 20))
        o_png = write_png(self.base / "o.png", 320, 200, lambda x, y: (40, 40, 40))
        ok(uiqa._corner_edge_widget_clip({"path": str(c_png)}) and not uiqa._corner_edge_widget_clip({"path": str(o_png)}))
        ks, rtm = [], wq.return_to_main_menu
        snd = NS(key=lambda k, ms=80: ks.append(k), guard=lambda: None, mouse=lambda *a, **k: None,
                 button=lambda b, ms, during=None, first_ms=0: during() if during else None)
        kw = dict(pid=1, process_alive=lambda: True, health_check=lambda: False, capture=lambda *a: None, sleep=lambda s: None, clock=lambda: 0.0)
        n0 = NS(COMMANDS=(), request=lambda c, **k: jl('{"journal_menu_open":false,"main_menu_open":false}'))
        sq = iter(jl('[{"main_menu_open":false},{"journal_menu_open":true,"journal_tab":"quests","main_menu_open":false},{"main_menu_open":true}]'))
        n1 = NS(COMMANDS=(), request=lambda c, **k: next(sq, {"main_menu_open": True}) if c == "state" else {"ok": True})
        eq(("JOURNAL_MENU_NOT_OPEN", "PASS", 2), (rtm(snd, n0, **kw)["reason"], rtm(snd, n1, **kw)["status"], ks.count("Right")))
        base_h = jl('{"ok":true,"ready":true,"healing_left":true,"casting_healing":true,"spell_cast_events":0}')
        for mp1, exp in ((100.0, "UNVERIFIED"), (85.0, "PASS")):
            seen_h, clk = [0], [0.0]
            def req_h(cmd, **k):
                if cmd == "healing": seen_h[0] = 1
                elif seen_h[0]: seen_h[0] += 1
                return {**base_h, "magicka_current": 100.0 if seen_h[0] <= 2 else mp1}
            out_e = aex.run_extra(snd, NS(request=req_h), lambda l: {"path": "x.png"}, health_check=lambda: False,
                                  window_state=lambda: {"hung": False}, clock=lambda: clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s))
            eq(exp, next(g for g in out_e["groups"] if g["name"] == "restoration_healing")["status"])
        ess_b = b"TESV_SAVEGAME" + struct.pack("<II", 4, 12) + b"\0" * 64
        sav, b_old, b_new = (put(p, ess_b) for p in (c.profile_dir / "saves/Save2.ess", c.backup / "played/old.ess", c.backup / "played/new.ess"))
        put(sav.with_suffix(".skse"), b"")
        _ut((b_old,), 1000)
        _ut((b_new,), 2000)
        put(c.backup / "played/index.json", jd({
            "version": 1, "old": {"path": str(b_old)}, "new": {"path": str(b_new)}, "gone": {"path": str(self.base / "no.ess")}}))
        st = {"advice": {}}
        with mp(lg, "_ess_header", return_value={"ok": True}): ready._newest_save(c, st)
        ok("Save2.skse" in st["advice"]["newest_save"] and str(b_new) in st["advice"]["newest_save"] and "(1)" not in st["advice"]["newest_save"])
        arcs = [put(dl / n, b.encode()) for n, b in jl(
            '[["GRIM.7z","same"],["GRIM (1).7z","same"],["Fut (1).7z","uniq1"],["GH.zip","ghb22"],'
            '["GH (1).zip","ghb22"],["Cf.zip","tam333"],["Loc.zip","loc4444"],["Unk.7z","unknown-big"],["Stl.zip","stale999"]]')]
        a1, a2, _, gh, _, cf, loc, _, stl = arcs
        _ut(arcs, 1)
        E = self.entry
        gr, cr_e, le, se = (E("GH", kind="github", repo="o/r", archive="GH.zip"), E("Cf", kind="github", repo="o/c", archive="Cf.zip"),
                            E("Loc", kind="local", url="https://x.invalid/l", archive="Loc.zip"), E("Stl", kind="nexus", modid=9, fileid=2, archive="Stl.zip"))
        for e, fp, ov in ((gr, gh, {}), (cr_e, cf, {}), (le, loc, {}), (se, stl, {"fileid": 1})):
            put(md / f"{e['name']}/a.esp", b"x")
            modops.write_json(md / f"{e['name']}/.modops-install.json", {**e, **ov, "sha256": modops.sha256(fp)})
        modops.record_provenance(modops.prov_path(c), "installed", {**cr_e, "sha256": "0" * 64})
        self.catalog([gr, cr_e, le, se])
        hashed, av, rs = [], modops.archive_victims, modops.record_spent
        with mp(modops, "sha256", side_effect=lambda p: hashed.append(p.name) or sh.hash_file(p)):
            vmap = {p.name: rs_ for p, rs_ in av(c, modops.read_catalogue(c))[0]}
        ok("GRIM (1).7z" in vmap and vmap["GRIM (1).7z"][0]["kind"] == "duplicate_archive" and "GRIM.7z" not in vmap and "Fut (1).7z" not in vmap
           and "GH.zip" in vmap and "GH (1).zip" in vmap and vmap["GH (1).zip"][0].get("repo") == "o/r" and "Stl.zip" not in vmap
           and "Cf.zip" not in vmap and "Loc.zip" not in vmap and "Unk.7z" not in hashed and a2 in rs(c, [(a2, vmap["GRIM (1).7z"])])
           and a2 not in rs(c, [(a1, [{"name": "G", "kind": "github", "repo": "o/x"}]), (a2, vmap["GRIM (1).7z"])]))
        with mp(modops, "requires_install", side_effect=lambda _c, e: e["name"] == "GH"):
            ok("GH.zip" not in {p.name for p, _ in av(c, modops.read_catalogue(c))[0]})
        om, fm, wm, _, lm_a, lm = (put(dl / n, b"m") for n in "Gone.7z.meta Fresh.7z.meta Wip.7z.meta Wip.7z.unfinished Live.7z Live.7z.meta".split())
        ob, nb = put(c.profile_dir / "a.bak", b"b"), put(c.profile_dir / "b.old", b"b")
        now = time.time()
        _ut((om, wm, ob), now - 90000)
        _ut((fm, nb), now)
        wv = {p for p, _ in vfs.work_victims(c, now)}
        ok({om, ob} <= wv and not ({fm, wm, lm, lm_a, nb} & wv))
