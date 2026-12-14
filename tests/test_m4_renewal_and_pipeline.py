"""M4: renewal quarantine and best-in-slot scoring (modops_size), impact graph and BSA packing (modops_build_pipeline), CLI wiring."""
import json, os, random, shutil, struct, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture  # noqa: F401
import modops, modops_build_pipeline as bp, modops_size as R

GIB, SHA = 1 << 30, "ab" * 32
tool = lambda seed="1", version=1: {"tool_binary_sha256": seed * 64, "cli_args_hash": "c" * 64, "engine_schema_version": version}
TOOLS = {stage: tool() for stage in bp.STAGES}
csd = lambda mods, tools=None, manifest=(): bp.compute_stage_digests(mods, TOOLS if tools is None else tools, manifest)
pit = lambda prev, deltas, force=(), tools=None, prev_tools=None: bp.plan_incremental_tools(prev, deltas, force, tools=tools or TOOLS,
        prev_tools=TOOLS if prev_tools is None else prev_tools)
base_digests = lambda: csd({"Base": [{"path": "base.esm", "hash": "0", "records": ["QUST"]}]})
plan = lambda *entries, prev=None, force=(): pit(base_digests() if prev is None else prev, {"Mod": [dict(e) for e in entries]}, force)
f = lambda path, h="1", records=None: {"path": path, "hash": h, "records": records}
GENERATORS = {"loot", "conflict_patch", "compat_patch", "easynpc", "bodyslide", "pandora", "pgpatcher", "grass_cache", "texgen", "dyndolod",
              "cht_translate", "classic_mcm", "bsa_pack"}

class ImpactGraphTests(unittest.TestCase):
    def test_topo_order_and_validation(self):
        order = bp.topo_order()
        self.assertEqual((sorted(order), 16), (sorted(bp.STAGES), len(order)))
        self.assertTrue(all(order.index(d) < order.index(s) for s, (deps, _) in bp.STAGES.items() for d in deps))
        for bad, msg in (({"a": (("b",), ()), "b": (("a",), ())}, "cycle"), ({"a": (("zz",), ())}, "unknown")):
            with self.assertRaisesRegex(ValueError, msg): bp.topo_order(bad)

    def test_changes_run_only_their_stages(self):
        r = plan(f("Textures\\Armor\\Iron\\cuirass.dds"))
        self.assertEqual((["texture_qa", "bsa_pack", "shader_prewarm"], "changed:texture_dds"), (r["run"], r["reasons"]["texture_qa"]))
        self.assertLessEqual({"loot", "easynpc", "pandora", "grass_cache", "dyndolod", "cht_translate", "skse_audit"}, set(r["skip"]))
        self.assertEqual(["skse_audit", "shader_prewarm"], plan(dict(f("SKSE/Plugins/po3_Tweaks.dll"), format="pe64"))["run"])
        self.assertLessEqual(GENERATORS, set(plan(dict(f("SKSE/Plugins/po3_Tweaks.dll"), format="pe64"))["skip"]))
        oar = plan(f("meshes/actors/character/animations/OpenAnimationReplacer/x/a.hkx"))
        self.assertTrue({"compat_patch", "bsa_pack"} <= set(oar["run"])
                        and {"pandora", "texgen", "dyndolod", "easynpc", "loot"} <= set(oar["skip"]))
        gp = plan(f("Gameplay.esp", records=["QUST", "WEAP", "PERK"]))
        self.assertTrue({"loot", "conflict_patch", "compat_patch", "cht_translate", "classic_mcm"} <= set(gp["run"])
                        and {"pandora", "bodyslide", "pgpatcher", "grass_cache", "texgen", "dyndolod", "easynpc"} <= set(gp["skip"]))
        self.assertTrue({"grass_cache", "texgen", "dyndolod", "loot"} <= set(plan(f("Towns.esp", records=["WRLD", "REFR"]))["run"]))
        npc = plan(f("Npcs.esp", records=["NPC_"]))
        self.assertTrue({"easynpc", "texture_qa"} <= set(npc["run"]) and {"pandora", "dyndolod"} <= set(npc["skip"]))
        self.assertEqual({"plugin", "world_exterior", "npc_visual"}, bp.classify_entry(f("Unknown.esp")))
        self.assertEqual(sorted(bp.STAGES), sorted(plan(f("Mystery - Textures.bsa"))["run"]))
        self.assertEqual(["pgpatcher", "texture_qa", "bsa_pack", "shader_prewarm"], plan(f("textures/rock_p.dds"))["run"])

    def test_prior_digest_states_and_force(self):
        prev = base_digests()
        del prev["texgen"]
        r = pit(prev, {})
        self.assertEqual(("no_prior_digest", ["texgen", "dyndolod", "bsa_pack", "shader_prewarm"], "upstream:texgen"),
                         (r["reasons"]["texgen"], r["run"], r["reasons"]["dyndolod"]))
        for bad in ("XYZ", 12, "A" * 64, None):
            r = pit(dict(base_digests(), pandora=bad), {})
            self.assertTrue("pandora" in r["run"] and r["next_digests"]["pandora"] != bad and len(r["next_digests"]["pandora"]) == 64)
        self.assertEqual([16] * 3, [len(pit(p, {})["run"]) for p in (None, [], "corrupt")])
        same = pit(prev := base_digests(), {})
        self.assertEqual(([], prev, {"unchanged"}), (same["run"], same["next_digests"], set(same["reasons"].values())))
        forced = plan(force=("texgen",))
        self.assertEqual((["texgen", "dyndolod", "bsa_pack", "shader_prewarm"], "forced"), (forced["run"], forced["reasons"]["texgen"]))
        with self.assertRaisesRegex(ValueError, "unknown force"): plan(force=("nope",))
        delta = {"M": [f("t/a.dds")]}
        self.assertNotEqual(pit(base_digests(), delta)["next_digests"]["texture_qa"],
                            pit(dict(base_digests(), texture_qa="1" * 64), delta)["next_digests"]["texture_qa"])

    def test_digests_deterministic_and_transitive(self):
        entries = [f("a.dds", "1"), f("b.esp", "2", ["QUST"]), f("x/lod/c.nif", "3")]
        mods = {"M1": entries, "M2": [f("SKSE/Plugins/d.dll", "4")]}
        self.assertEqual(pit(base_digests(), mods), pit(base_digests(), {"M2": mods["M2"], "M1": random.Random(7).sample(entries, 3)}))
        self.assertNotEqual(pit(base_digests(), mods)["next_digests"]["texture_qa"],
                            pit(base_digests(), {"M1": [f("a.dds", "9")]})["next_digests"]["texture_qa"])
        base = {"M": [f("w.esp", "1", ["QUST"]), f("t/armor.dds", "1")]}
        d0, d1, d2 = csd(base), csd({"M": [base["M"][0], f("t/armor.dds", "2")]}), csd({"M": base["M"] + [f("Land.esp", "1", ["LAND"])]})
        self.assertEqual({"texture_qa", "bsa_pack", "shader_prewarm"}, {s for s in d0 if d0[s] != d1[s]})
        self.assertTrue(d0["texgen"] != d2["texgen"] and d0["dyndolod"] != d2["dyndolod"] and d0["pandora"] == d2["pandora"])

    def test_classifier_tags_and_hardening(self):
        cases = {"textures/stone_p.dds": "parallax_pbr", "textures/pbr/x.dds": "parallax_pbr", "textures/lod/rock.dds": "lod_asset", "meshes/x_lod_0.nif": "lod_asset",
                 "interface/translations/a_chinese.txt": "strings_cht", "Scripts/FooMCMScript.pex": "classic_mcm", "scripts/quest.pex": "plugin",
                 "meshes/actors/character/behaviors/0_master.hkx": "behavior_graph", "CalienteTools/BodySlide/SliderSets/a.osp": "bodyslide",
                 "meshes/actors/character/facegendata/facegeom/a.esp/0001.nif": "npc_visual", "SKSE/Plugins/EngineFixes.toml": "config_surface",
                 "meshes/armor/iron.nif": "parallax_pbr", "data.weird": "unknown_binary"}
        for path, tag in cases.items(): self.assertEqual({tag}, bp.classify_entry({"path": path}), path)
        for doc in ("fomod/ModuleConfig.xml", "README.txt", "docs/shot.png"): self.assertEqual(set(), bp.classify_entry({"path": doc}), doc)
        self.assertTrue({"parallax_pbr", "texture_dds"} <= bp.classify_entry(f("T.esp", records=["TXST"]))
                        and "lod_asset" in bp.classify_entry(f("C.esp", records=["CELL"])))
        for path, tags in (("MyMod_DISTR.ini", {"plugin", "npc_visual"}), ("Statics_SWAP.ini", {"plugin", "world_exterior"}), ("Keys_KID.ini", {"plugin"}),
                           ("meshes/actors/character/animations/OpenAnimationReplacer/x/config.json", {"oar_dar_anim"})):
            self.assertEqual(tags, bp.classify_entry({"path": path}), path)
        self.assertIn("grass_cache", plan(f("Statics_SWAP.ini"))["run"])
        for entry in (f("SKSE/Plugins/x.dll"), dict(f("SKSE/Plugins/x.dll"), format="pe32"),
                      dict(f("Old.esp", records=["QUST"]), format="tes4-0.94"), f("d3d11.dll")):
            self.assertEqual({"unknown_binary"}, bp.classify_entry(entry), entry)
        bsa = {"path": "Armor - Textures.bsa", "hash": "1", "bsa_files": [{"path": "textures\\armor\\a.dds", "hash": "x"}]}
        self.assertEqual((["texture_qa", "bsa_pack", "shader_prewarm"], {"unknown_binary"}),
                         (plan(bsa)["run"], bp.classify_entry(dict(bsa, bsa_files=[]))))
        moved = csd({"M": [dict(bsa, bsa_files=[{"path": "textures/armor/a.dds", "hash": "y"}])]})
        self.assertTrue(csd({"M": [bsa]})["texture_qa"] != moved["texture_qa"] and csd({"M": [bsa]})["pandora"] == moved["pandora"])

    def test_tool_key_is_part_of_every_node(self):
        r = pit(base_digests(), {}, prev_tools=dict(TOOLS, texgen=tool("2")))
        self.assertEqual((["texgen", "dyndolod", "bsa_pack", "shader_prewarm"], "tool_changed", "tool_changed"),
                         (r["run"], r["reasons"]["texgen"], pit(base_digests(), {}, prev_tools={})["reasons"]["loot"]))
        for changed in (tool("1", 2), dict(tool(), cli_args_hash="d" * 64)): self.assertNotEqual(csd({}, dict(TOOLS, loot=changed))["loot"],
                csd({})["loot"])
        for bad in ({}, dict(TOOLS, loot=tool("z")), dict(TOOLS, loot=tool("1", 0)),
                    dict(TOOLS, loot=dict(tool(), engine_schema_version="1"))):
            with self.assertRaisesRegex(ValueError, "TOOL_IDENTITY_INVALID"): csd({}, bad)
            with self.assertRaisesRegex(ValueError, "TOOL_IDENTITY_INVALID"): pit(base_digests(), {}, tools=bad or {"x": 1})

    def test_vfs_winner_manifest_wraps_vfs_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2, prof = Path(tmp), Path(tmp) / "profiles" / "P"
            for rel in ("mods/Low/textures/a.dds", "mods/High/High.bsa", "mods/High/High.esp", "overwrite/Meshes/B.nif"):
                (p := mo2 / rel).parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            prof.mkdir(parents=True)
            (prof / "modlist.txt").write_text("+High\n+Low\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("*High.esp\n", encoding="utf-8")
            rows = bp.vfs_winner_manifest(mo2, prof, inventory=lambda p: [{"name": "Textures\\A.dds"}, {"name": "meshes\\b.nif"}])
        got = {r[0]: (r[1], r[3]) for r in rows}
        self.assertEqual((("<overwrite>", True), ("Low", True)),
                         (got["meshes/b.nif"], got["textures/a.dds"]))  # loose beats archived, overwrite/ is the top loose layer
        self.assertNotEqual(csd({}, manifest=rows)["pgpatcher"], csd({})["pgpatcher"])
        gone = {"a.dds": {"source": "M", "path": str(Path(tmp) / "gone.dds"), "tier": "loose"}}
        with mock.patch("modops_vfs_engine.vfs_winners", return_value=gone):
            self.assertEqual([("a.dds", "M", "UNREADABLE:FileNotFoundError", True)], bp.vfs_winner_manifest(Path(tmp), Path(tmp)))

cand = lambda cid, **kw: dict({"id": cid, "pin_verified": True, "quality_tier": 1, "save_safe": True}, **kw)
decide = lambda current, *cands, **slot: R.plan_slot_renewals({"s": dict({"current": current, "candidates": list(cands)}, **slot)})["s"]
def pex(*strings):
    head = b"\xfa\x57\xc0\xde" + bytes(12) + b"\x00\x00" * 3
    return head + struct.pack(">H", len(strings)) + b"".join(struct.pack(">H", len(s)) + s.encode("cp1252") for s in strings)

class RenewalScorerTests(unittest.TestCase):
    def test_gates_and_decisions(self):
        old = cand("old")
        self.assertEqual(("BLOCKED_RUNTIME_INCOMPAT", "new"),
                         (lambda d: (d["decision"], d["id"]))(decide("old", old,
                                                                     cand("new", quality_tier=3, dll=True, runtimes=["1.6.1170"]))))
        self.assertEqual("UPGRADE_REPLACE",
                         decide("old", old, cand("new", quality_tier=3, dll=True, runtimes=["1.7.104"]), save_locked=False)["decision"])
        for pin in (False, "yes"): self.assertEqual("BLOCKED_UNVERIFIED_SOURCE",
                                                    decide("old", old, cand("new", quality_tier=3, pin_verified=pin))["decision"])
        for a, b in (("DAR", "OAR"), ("Nemesis", "Pandora"), ("NSF", "CrashLoggerNG")): self.assertEqual(("UPGRADE_REPLACE", b),
                (lambda d: (d["decision"], d["id"]))(decide(a, cand(a), cand(b, supersedes=[a]))))
        unsafe = (old, cand("new", quality_tier=3, save_safe=False))
        self.assertEqual(["BLOCKED_SAVE_LOCK", "UPGRADE_REPLACE", "UPGRADE_REPLACE"],
                         [decide("old", *unsafe)["decision"], decide("old", *unsafe, save_locked=False)["decision"],
                          decide(None, unsafe[1])["decision"]])
        self.assertEqual(["KEEP_CURRENT", "KEEP_CURRENT", "KEEP_CURRENT", "BLOCKED_RUNTIME_INCOMPAT"], [decide("old", cand("old", quality_tier=2), cand("new", quality_tier=2))["decision"], decide("old", old)["decision"],
                         decide("old", cand("old", quality_tier=2), cand("new", quality_tier=3, known_defects=2))["decision"], decide("old", cand("old", dll=True, runtimes=["1.5.97"]))["decision"]])
        d = decide("NSF", cand("NSF", dll=True, runtimes=["1.5.97"]), cand("Fork", quality_tier=3, pin_verified=False),
                   cand("CrashLoggerNG", supersedes=["NSF"], dll=True, runtimes=["1.7.104"]))
        self.assertEqual(("UPGRADE_REPLACE", "CrashLoggerNG"), (d["decision"], d["id"]))

    def test_score_weights_ties_and_duplicates(self):
        self.assertEqual((5, 54, 80),
                         (R.score(cand("x", known_defects=1)), R.score(cand("a", quality_tier=2, cht_coverage=0.5, esl=True, full_slots=2)),
                          R.score(cand("b", quality_tier=9, cht_coverage=4))))
        self.assertEqual(["a", "z"], [r["id"] for r in R.score_slot_candidates({"candidates": [cand("z"), cand("a")]})])
        with self.assertRaisesRegex(ValueError, "duplicate"): R.score_slot_candidates({"candidates": [cand("a"), cand("a")]})

    def test_soft_dependencies_orphans_new_game_and_invalidation(self):
        files = {"Scripts/PatchQuest.pex": pex("GetFormFromFile", "ModA.esp", "Debug"), "Scripts/Plain.pex": pex("ModA.esp", "Trace"),
                 "SKSE/Plugins/Tweaks_DISTR.ini": b"Spell = 0x800~ModA.esp|NONE\n", "SKSE/Plugins/x.dll": b"\x00ModB.esm\x00", "meshes/m.nif": b"ModA.esp"}
        self.assertEqual({"moda.esp": ["SKSE/Plugins/Tweaks_DISTR.ini", "Scripts/PatchQuest.pex"], "modb.esm": ["SKSE/Plugins/x.dll"]},
                         R.soft_dependencies(files))
        with self.assertRaises(ValueError): R.soft_dependencies({"a.pex": b"nope"})
        old, new = cand("old", plugins=["ModA.esp"]), cand("new", quality_tier=3, plugins=["ModB.esp"])
        self.assertEqual("SUPERSESSION_ORPHANED_PATCHES",
                         R.plan_slot_renewals({"s": {"current": "old", "candidates": [old, new], "save_locked": False}},
                                              soft_refs={"moda.esp": ["x.pex"]})["s"]["decision"])
        ok = decide("old", old, cand("new", quality_tier=3, plugins=["ModA.esp", "ModB.esp"]), save_locked=False)
        self.assertEqual(("UPGRADE_REPLACE", ["pandora_output", "oar_cache", "community_shaders_cache"]),
                         (ok["decision"], ok["invalidate_before_wave"]))
        self.assertEqual(["RENEWAL_REQUIRES_NEW_GAME"] * 2,
                         [decide("old", old, new)["decision"],
                          decide("old", cand("old"), cand("new", quality_tier=3, plugins=["N.esl"]))["decision"]])
        self.assertNotIn("invalidate_before_wave", decide("old", old, new))

HOST = {"vendor": "NVIDIA", "vram_gib": 32, "ram_gib": 64, "cpu_cores": 16, "phys_w": 3840, "phys_h": 2160, "refresh_hz": 144, "hdr": True,
        "vrr": True, "storage_kind": "nvme"}
host = lambda **kw: R.maximize_host_plan(dict(HOST, **kw))
trial = lambda tier, fg, base, p99=16.0, delta=2.0, caps=None: {"tier": tier, "fg": fg, "base_fps_avg": base, "p99_ms": p99,
                                                                "delta_internal_ms": delta if fg else 0.0, "caps": caps}
c1q = lambda *trials: (lambda r: (r["verdict"], r["tier"], r["fg"], r["reason"]))(R.evaluate_c1_quality_first(list(trials)))

class HostTuningAndC1Tests(unittest.TestCase):
    def test_host_plan(self):
        self.assertEqual(["4K", "2K", "2K", ("1K", True), False],
                         [host()["texture_tier"], host(phys_h=1440, phys_w=2560)["texture_tier"], host(vram_gib=12)["texture_tier"],
                          (lambda h: (h["texture_tier"], h["vramr_pass"]))(host(vram_gib=6)), host()["vramr_pass"]])
        for (w, h), tier in {(5120, 1440): "4K", (3440, 1440): "4K", (2475, 2000): "4K", (2474, 2000): "2K"}.items(): self.assertEqual(tier,
                host(phys_w=w, phys_h=h)["texture_tier"], (w, h))
        self.assertEqual("2K", host(phys_w=3440, phys_h=1440, vram_gib=19)["texture_tier"])
        self.assertEqual([4, 3, 2, 1, 2],
                         [len(host(**kw)["preset_ladder"]) for kw in ({}, {"vram_gib": 12}, {"vram_gib": 8}, {"vram_gib": 4},
                                                                      {"ram_gib": 8})])
        uw = host(phys_w=3440, phys_h=1440)
        self.assertTrue(host()["aspect_patch"] is None and round(host()["fov_hor"],
                                                                 1) == 85.0 and uw["aspect_patch"] == "21:9" and uw["fov_hor"] > 100 and host(phys_w=5120,
                phys_h=1440)["aspect_patch"] == "32:9")
        small, hdd = host(cpu_cores=2, storage_kind="ssd", phys_h=1080, phys_w=1920), host(storage_kind="hdd", phys_h=1080, phys_w=1920)
        self.assertEqual([(14, 16), (1, 2), (2, True), True, False],
                         [(host()["compiler_threads"], host()["io_threads"]), (small["compiler_threads"], small["io_threads"]),
                          (hdd["io_threads"], hdd["bsa_pack"]), host()["bsa_pack"], host(phys_h=1080, phys_w=1920)["bsa_pack"]])
        self.assertEqual([("DLSS", False, 141), "FSR", "XeSS", ("FSR", False), (False, 57), None], [(host()["upscaler"], host()["frame_gen"], host()["fps_cap"]), host(vendor="AMD")["upscaler"], host(vendor="Intel")["upscaler"],
                         (lambda h: (h["upscaler"], h["frame_gen"]))(host(vendor="Matrox")), (lambda h: (h["frame_gen"], h["fps_cap"]))(host(refresh_hz=60)), host(vrr=False)["fps_cap"]])
        self.assertEqual((117, 235),
                         (host(refresh_hz=240)["fps_cap"],
                          host(refresh_hz=240, vendor="Matrox")["fps_cap"]))  # RTX 5090 at 240 Hz VRR: FG 117, FG off 235
        for bad in (dict(HOST, vram_gib=-1), dict(HOST, vram_gib=True), dict(HOST, storage_kind="tape"),
                    {k: v for k, v in HOST.items() if k != "cpu_cores"}, dict(HOST, phys_h="x")):
            with self.assertRaises(ValueError): R.maximize_host_plan(bad)
        out = R.maximize_host_plan({k: v for k, v in HOST.items() if k not in ("storage_kind", "hdr", "vrr")})
        self.assertEqual((60.0, 8, False), (out["fps_floor"], out["io_threads"], out["hdr"]))

    def test_c1_quality_first_walk(self):
        r = R.evaluate_c1_quality_first([trial("ultra", True, 80.7), trial("high", True, 120)])
        self.assertEqual((("PASS", "ultra", True, "QUALITY_MAX"), [("ultra", "fg_on", "PASS")]),
                         ((r["verdict"], r["tier"], r["fg"], r["reason"]), r["walk"]))
        r = R.evaluate_c1_quality_first([trial("ultra", True, 50), trial("ultra", False, 59), trial("high", True, 70)])
        self.assertEqual((("high", True, "FG_ON"), [("ultra", "fg_on"), ("ultra", "fg_off"), ("high", "fg_on")]),
                         ((r["tier"], r["fg"], r["reason"]), [w[:2] for w in r["walk"]]))
        r = R.evaluate_c1_quality_first([trial("ultra", True, 38.9), trial("ultra", False, 61), trial("high", False, 75)])
        self.assertTrue((r["tier"], r["fg"], r["reason"]) == ("high", False, "FG_OFF") and ("ultra", "fg_off", "FAST_SKIP") in r["walk"])
        for base in (39.0, 59.9): self.assertEqual(("PASS", "ultra", False, "FG_FALLBACK_SAME_PRESET"),
                                                   c1q(trial("ultra", True, base), trial("ultra", False, 61)), base)
        r = R.evaluate_c1_quality_first([trial("ultra", True, 90, delta=4.1), trial("ultra", False, 70)])
        self.assertEqual(("FG_OFF", "FG_DELTA_ABOVE_LIMIT"), (r["reason"], r["walk"][0][2]))
        self.assertEqual(["QUALITY_MAX", "medium"],
                         [c1q(trial("ultra", True, 60.0, p99=25.0, delta=4.0))[3],
                          c1q(trial("ultra", False, 90, p99=40), trial("medium", False, 90))[1]])
        self.assertEqual(("FAIL", None), c1q(trial("low", False, 40))[:2])
        self.assertEqual(["FAIL"] * 6, [c1q()[0]] + [c1q(trial("ultra", False, bad))[0] for bad in (float("nan"), "60", None, True, -1)])

    def test_frame_cap_guard(self):
        over = "FRAME_CAP_ABOVE_FG_HALF_REFRESH"
        cases = (({"driver_cap": 117, "display_tweaks_cap": 117}, False, ["FRAME_CAP_STACKED"]), ({"display_tweaks_cap": 117}, True, [over]),
                 ({"driver_cap": 50}, False, ["FRAME_CAP_BELOW_FLOOR"]), ({"driver_cap": 117}, True, []), (None, True, []),
                 ({"display_tweaks_cap": 117, "refresh_hz": 240}, True, []), ({"display_tweaks_cap": 118, "refresh_hz": 240}, True, [over]),
                 ({"display_tweaks_cap": 117, "refresh_hz": 144}, True, [over]), ({"display_tweaks_cap": 235, "refresh_hz": 240}, False, []))
        for caps, fg, want in cases: self.assertEqual(want, R.frame_cap_guard(caps, fg),
                                                      (caps, fg))  # 240 Hz VRR: tune() writes 117 with FG
        self.assertEqual(("PASS", "ultra", False, "FG_OFF"),
                         c1q(trial("ultra", True, 80, caps={"display_tweaks_cap": 117}),
                             trial("ultra", False, 80, caps={"display_tweaks_cap": 117})))

def unit(**over): return dict({"schema": R.RENEWAL_SCHEMA, "unit_id": "visuals-w1", "tier": 2000, "wave_index": 1,
                               "replaces_mods": ["Old Mod"], "adds_entries": [{"name": "New Mod"}], "save_safe": True,
                               "rollback_snapshot_required": True}, **over)
def make_stages(log, fails=None, crash_at=None):
    fails = dict(fails or {})
    def stage(name):
        def run():
            log.append(name)
            if name == crash_at: raise KeyboardInterrupt("killed")
            if fails.get(name, 0) > 0:
                fails[name] -= 1
                return False
            return True
        return run
    return {**{s: stage(s) for s in R.STAGES}, "rollback": lambda rec: log.append(("rollback", rec["stage"], tuple(rec["done"])))}
def tes4(flags=0, ids=(0x800,), grup=True):
    recs = b"".join(b"WEAP" + struct.pack("<IIIIHH", 4, 0, fid, 0, 44, 0) + b"\0" * 4 for fid in ids)
    hedr = b"HEDR" + struct.pack("<HfiI", 12, 1.71, len(ids), 0x900)
    return b"TES4" + struct.pack("<IIIIHH", len(hedr), flags, 0, 0, 44,
                                 0) + hedr + (b"GRUP" + struct.pack("<I4sIHHI", 24 + len(recs), b"WEAP", 0, 0, 0,
                                                                    0) + recs if grup else recs)

class Temp(unittest.TestCase):
    SAVE = ["Skyrim.esm", "Old.esp"]
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="m4-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
    def mkdir(self, name, payload):
        (d := self.tmp / name).mkdir(parents=True)
        (d / "f.txt").write_text(payload, encoding="utf-8")
        return d
    def run_unit(self, stages, u=None, masters=None, plugins=None, snapshot=None, invariance=None):
        return R.run_renewal_unit(u or unit(), stages, self.tmp / "state", save_masters=masters or (lambda: list(self.SAVE)), new_plugins=plugins or ["Skyrim.esm", "Old.esp", "New.esp"],
                                  snapshot=snapshot or (lambda: "snap-1"), invariance=invariance or (lambda: {"status": "PASS"}))
    def quarantine(self): return json.loads((self.tmp / "state" / R.QUARANTINE_FILE).read_text(encoding="utf-8"))["units"]
    def journals(self): return list((self.tmp / "state").glob("*.journal.json"))
    def zip(self, members):
        with zipfile.ZipFile(path := self.tmp / f"a{len(list(self.tmp.glob('*.zip')))}.zip", "w") as zf:
            for name, data in members: zf.writestr(name, data)
        return path

class RenewalQuarantineTests(Temp):
    def test_unit_and_wave_schema(self):
        self.assertEqual([], R.validate_unit(unit()))
        for key, value in (("schema", "v0"), ("unit_id", "../x"), ("tier", 2100), ("tier", True), ("wave_index", 7), ("wave_index", 0),
                           ("replaces_mods", [""]), ("adds_entries", {}), ("save_safe", 1), ("rollback_snapshot_required", False)):
            self.assertEqual([f"SCHEMA_INVALID:{key}"], R.validate_unit(unit(**{key: value})), key)
        self.assertEqual((["SCHEMA_UNKNOWN_KEY:extra"], ["SCHEMA_INVALID:unit"]), (R.validate_unit(unit(extra=1)), R.validate_unit([])))
        waves = [unit(unit_id=f"u{i}", wave_index=i) for i in range(1, 7)]
        self.assertEqual(([], ["u7:SCHEMA_INVALID:wave_index"]),
                         (R.validate_waves(waves), R.validate_waves(waves + [unit(unit_id="u7", wave_index=7)])))
        self.assertEqual(["DUPLICATE_UNIT:u1", "DUPLICATE_WAVE:2000:3"],
                         R.validate_waves(waves + [unit(unit_id="u1", wave_index=2, tier=2500), unit(unit_id="z", wave_index=3)]))

    def test_content_addressed_store_refuses_links_hardlinks_and_ads(self):
        src = self.mkdir("mod", "mesh")
        (src / "sub").mkdir()
        (src / "sub" / "a.dds").write_bytes(b"DDS ")
        digest = R.store_put(store := self.tmp / "mods_store", src)
        self.assertEqual((digest, digest, [digest]), (R.tree_digest(src), R.store_put(store, src), [p.name for p in store.iterdir()]))
        (store / digest / "f.txt").write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "STORE_DIGEST_MISMATCH"): R.store_put(store, src)
        os.link(src / "f.txt", self.tmp / "outside.txt")
        with self.assertRaisesRegex(ValueError, "STORE_HARDLINK_REFUSED"): R.tree_digest(src)
        with self.assertRaisesRegex(ValueError, "STORE_ADS_REFUSED"): R.store_put(store, str(src) + ":Zone.Identifier")
        (self.tmp / "outside.txt").unlink()
        try: os.symlink(src / "f.txt", src / "link.txt")
        except OSError: return
        with self.assertRaisesRegex(ValueError, "STORE_LINK_REFUSED"): R.tree_digest(src)

    def test_safe_extract(self):
        self.assertEqual({"files": 3, "bytes": 3},
                         R.safe_extract(self.zip([("Data/a.esp", b"x"), ("Data/sub/", b""), ("b.txt", b"yy")]), self.tmp / "out"))
        self.assertTrue((self.tmp / "out" / "b.txt").read_bytes() == b"yy" and (self.tmp / "out" / "Data" / "sub").is_dir())
        (link := zipfile.ZipInfo("lnk")).external_attr = 0o120777 << 16
        for bad in ("../evil.txt", "/abs.txt", "\\\\server\\x", "C:/x.txt", "a/../../x", "a.txt:stream", "a\\..\\..\\x", link, "./"):
            with self.assertRaisesRegex(ValueError, "ARCHIVE_MEMBER_REFUSED",
                                        msg=str(bad)): R.safe_extract(self.zip([("ok.txt", b"1"), (bad, b"x")]), self.tmp / "bad")
            self.assertFalse((self.tmp / "bad").exists(), bad)
        z = self.zip([(f"f{i}.txt", b"x") for i in range(3)])
        for kw in ({"max_files": 2}, {"max_bytes": 2}):
            with self.assertRaisesRegex(ValueError, "ARCHIVE_CAP_EXCEEDED"): R.safe_extract(z, self.tmp / "capped", **kw)
            self.assertFalse((self.tmp / "capped").exists())
        with mock.patch("warnings.warn"): dup = self.zip([("a.txt", b"1"), ("A.txt", b"2")])
        with self.assertRaises(FileExistsError): R.safe_extract(dup, self.tmp / "dup")
        self.assertFalse((self.tmp / "dup").exists())

    def test_save_lock_and_plugin_invariance(self):
        lock = R.save_lock_check(self.SAVE, ["skyrim.esm", "old.ESP", "New.esp"])
        self.assertEqual(("PASS", R.load_order_master_digest(self.SAVE)), (lock["status"], lock["load_order_master_digest"]))
        self.assertEqual(["QUARANTINED_SAVE_LOCK", "PASS", "SAVE_PLUGIN_LIST_UNVERIFIED"],
                         [R.save_lock_check(self.SAVE, ["Skyrim.esm"])["status"],
                          R.save_lock_check(self.SAVE, ["Skyrim.esm"], allow_save_loss=True)["status"],
                          R.save_lock_check(None, [])["status"]])
        self.assertEqual(((True, frozenset((0x800, 0x801))), (False, frozenset((0x800,)))),
                         (R.plugin_facts(tes4(0x200, (0x800, 0x801))), R.plugin_facts(tes4(grup=False))))
        for bad, code in ((tes4()[:-1], "PLUGIN_TRUNCATED"), (tes4() + b"\0", "PLUGIN_TRUNCATED"),
                          (b"TES3" + tes4()[4:], "PLUGIN_NOT_TES4"), (b"TES4", "PLUGIN_TRUNCATED")):
            with self.assertRaisesRegex(ValueError, code): R.plugin_facts(bad)
        base = {"A.esp": tes4(ids=(0x800,)), "B.esp": tes4(ids=(0x900,))}
        gate = lambda after, mode="active_save": R.plugin_invariance_gate(base, after, save_mode=mode)
        self.assertEqual({"status": "PASS", "changed": [], "requires": None},
                         gate({"a.ESP": base["A.esp"], "B.esp": base["B.esp"], "New.esp": tes4()}))
        for after in ({**base, "A.esp": tes4(0x200, (0x800,))}, {**base, "A.esp": tes4(ids=(0x001,))},
                      {"B.esp": base["B.esp"], "Merged.esp": tes4(ids=(0x800, 0x801))}):
            self.assertEqual({"status": "BLOCKED_ACTIVE_SAVE", "changed": ["a.esp"]}, gate(after))
            for mode in ("clean_save", "new_game"): self.assertEqual({"status": "PASS", "changed": ["a.esp"], "requires": mode},
                                                                     gate(after, mode))
        self.assertEqual(("SAVE_MODE_INVALID", "PLUGIN_UNREADABLE"),
                         (gate(base, "keep")["status"], gate({**base, "A.esp": b"junk"})["status"]))

    def test_run_promotes_retries_quarantines_and_rolls_back(self):
        log = []
        self.assertEqual(({"status": "PROMOTED", "unit_id": "visuals-w1", "attempts": 1}, list(R.STAGES), []),
                         (self.run_unit(make_stages(log)), log, self.journals()))
        log = []
        self.assertEqual((2, ["R0", "R1", "R2", "R3", "R4", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]),
                         (self.run_unit(make_stages(log, {"R4": 1}))["attempts"], log))
        log = []
        res = self.run_unit(make_stages(log, {"R5": 2}))
        self.assertEqual((("QUARANTINED", "R5_FAILED"), ("rollback", "R5", ("R0", "R1", "R2", "R3", "R4")), 1, []),
                         ((res["status"], res["reason"]), log[-1], self.quarantine()[0]["attempt"], self.journals()))
        self.assertNotIn("R7", log)
        for stage in ("R0", "R1", "R7", "R8"):
            log = []
            self.assertEqual((f"{stage}_FAILED", 1),
                             (self.run_unit(make_stages(log, {stage: 1}), u=unit(unit_id=f"u-{stage}"))["reason"], log.count(stage)))
        self.assertEqual(5, len(self.quarantine()))

    def test_save_lock_drift_snapshot_and_invariance_block_promotion(self):
        log = []
        self.assertEqual(("QUARANTINED_SAVE_LOCK", [], "SAVE_PLUGIN_LIST_UNVERIFIED"),
                         (self.run_unit(make_stages(log), plugins=["Skyrim.esm", "New.esp"])["reason"], log,
                          self.run_unit(make_stages([]), masters=lambda: None)["reason"]))
        reads = iter([self.SAVE, self.SAVE + ["Played.esp"]])
        self.assertEqual("SAVE_LOCK_DRIFT",
                         self.run_unit(make_stages(log := []), masters=lambda: list(next(reads)),
                                       plugins=self.SAVE + ["Played.esp"])["reason"])
        self.assertNotIn("R7", log)
        stages, rolled = make_stages(log := [], {"R5": 2}), []
        stages["rollback"] = rolled.append
        self.assertEqual(("R5_FAILED", "snapshot", "snap-9"),
                         (self.run_unit(stages, snapshot=lambda: log.append("snapshot") or "snap-9")["reason"], log[0],
                          rolled[0]["snapshot"]))
        def broken(): raise OSError(28, "disk full")
        self.assertEqual(("SNAPSHOT_FAILED:OSError", [], []),
                         (self.run_unit(make_stages(log := []), snapshot=broken)["reason"], log, self.journals()))
        asked, verdict = [], {"status": "BLOCKED_ACTIVE_SAVE", "changed": ["a.esp"]}
        res = self.run_unit(make_stages(log := []), invariance=lambda: asked.append(log[-1]) or verdict)
        self.assertEqual(("PLUGIN_INVARIANCE_BLOCKED_ACTIVE_SAVE", ["R6"], ("rollback", "R7", ("R0", "R1", "R2", "R3", "R4", "R5", "R6"))),
                         (res["reason"], asked, log[-1]))
        self.assertEqual(("PLUGIN_INVARIANCE_None", "PROMOTED"),
                         (self.run_unit(make_stages([]), u=unit(unit_id="v2"), invariance=lambda: None)["reason"],
                          self.run_unit(make_stages([]), u=unit(unit_id="v3"))["status"]))

    def test_schema_pending_journal_and_crash_reconcile(self):
        log = []
        self.assertEqual(("SCHEMA_INVALID", []), (self.run_unit(make_stages(log), u=unit(wave_index=9))["status"], log))
        with self.assertRaises(KeyboardInterrupt): self.run_unit(make_stages(log, crash_at="R3"))
        with self.assertRaisesRegex(RuntimeError, "RENEWAL_JOURNAL_PENDING"): self.run_unit(make_stages(log))
        rolled = []
        out = R.reconcile_renewal_journals(self.tmp / "state", lambda rec: rolled.append((rec["stage"], rec["done"])))
        self.assertEqual(([("R3", ["R0", "R1", "R2"])], "INTERRUPTED_AT_R3", []), (rolled, out[0]["reason"], self.journals()))
        (self.tmp / "state" / "renewal-x.journal.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "RENEWAL_JOURNAL_CORRUPT"): R.reconcile_renewal_journals(self.tmp / "state",
                rolled.append)
        (self.tmp / "state" / "renewal-x.journal.json").unlink()
        (self.tmp / "state" / R.QUARANTINE_FILE).write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "QUARANTINE_FILE_CORRUPT"): self.run_unit(make_stages([]), plugins=["Skyrim.esm"])

    def test_profile_snapshot_roundtrip(self):
        prof, ow, snaps = self.tmp / "profile", self.tmp / "overwrite", self.tmp / "snaps"
        prof.mkdir()
        (ow / "SKSE").mkdir(parents=True)
        for n in ("modlist.txt", "plugins.txt"): (prof / n).write_text(n, encoding="utf-8")
        (ow / "SKSE" / "gen.ini").write_text("gen", encoding="utf-8")
        snap = R.snapshot_profile(prof, ow, snaps, "u1")
        (prof / "modlist.txt").write_text("changed", encoding="utf-8")
        (prof / "loadorder.txt").write_text("new", encoding="utf-8")
        shutil.rmtree(ow)
        (ow / "x").mkdir(parents=True)
        R.restore_profile_snapshot(snap, prof, ow)
        self.assertEqual((["u1"], "modlist.txt", False, ["SKSE", "SKSE/gen.ini"]),
                         ([p.name for p in snaps.iterdir()], (prof / "modlist.txt").read_text(encoding="utf-8"),
                          (prof / "loadorder.txt").exists(), sorted(p.relative_to(ow).as_posix() for p in ow.rglob("*"))))
        with self.assertRaisesRegex(FileExistsError, "SNAPSHOT_EXISTS"): R.snapshot_profile(prof, ow, snaps, "u1")
        for victim in (Path(snap) / "plugins.txt", Path(snap) / "overwrite" / "SKSE" / "gen.ini"):
            good = victim.read_bytes()
            victim.write_bytes(b"tampered")
            with self.assertRaisesRegex(RuntimeError, "SNAPSHOT_CORRUPT"): R.restore_profile_snapshot(snap, prof, ow)
            victim.write_bytes(good)

def receipts():  # shaped like the live ModOps-Main receipts: nested counts, facts in sibling files, no size or catalogue stamp
    vistas = {v: {"median_fps": 72.0, "p1_low_fps": 50.0} for v in ("whiterun", "riften", "windhelm")}
    return {"modops-capacity.json": {"schema": "modops.capacity.v1", "counts": {"full": 244, "light": 3800},
                                     "over_capacity": False, "budget_measurement": {"provisional_plugins": []}},
            "modops-refcount.json": {"spec_count": 700_000, "spec_threshold": 800_000, "status": "REPORT"},
            "modops-plugincheck.json": {"schema": "modops.plugincheck.v1", "status": "WATCH", "watch": ["THGF.esp"]},
            "modops-deleted-records.json": {"schema": "modops.deleted-records.v1", "status": "WARN",
                                            "unresolved_form_ids": {}},
            "modops-verify.json": {"schema": "modops.verify.v1", "result": "VERIFY_PASS", "launch_attempts": 1,
                                   "game_closed": True, "profile_restored": True},
            "modops-done.json": {"schema": "modops.done.v1", "status": "DONE",
                                 "rows": [{"id": "verify", "status": "DONE"}]},
            "modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True},
            "modops-c1.json": {"schema": "modops.c1.v1", "fg_ab": {"worst": 1.1}, "vistas": vistas},
            "modops-readback.json": {"status": "PASS", "differences": [], "runtime_settings": {"status": "PASS"}},
            "modops-world.json": {"schema": "modops.worldqa.v5", "status": "PASS", "crashed": False,
                                  "save_check": {"status": "PASS"}},
            "modops-second-go.json": {"schema": "modops.second-go.v1", "status": "PASS", "outcome": 0,
                                      "rebuilt": []},
            "modops-size.json": {"schema": "modops.size.v1", "size": 2000}}
L3 = {"schema": "modops.l3.v1", "status": "PASS", "crash": False, "cell_asserts": 8, "reloads": 8, "grid_changes": 6}
GATED = [name for _, name, _ in R.RECEIPT_GATES]

class PromotionReceiptTests(Temp):
    def check(self, docs, target=2000, current=1500, sha=SHA, **stamp):
        shutil.rmtree(d := self.tmp / "profile", ignore_errors=True)
        d.mkdir()
        for name, doc in docs.items():
            if doc is not None: (d / name).write_text(json.dumps(dict(doc, **stamp)), encoding="utf-8")
        return R.verify_tier_promotion_receipts(d, target, verified_max=current, catalogue_sha256=sha)

    def failed(self, change):
        change(docs := receipts())
        return [x.split(":", 1)[1] for x in self.check(docs)["failed"]]

    def test_receipts_gate_one_step(self):
        self.assertEqual({"status": "PASS", "failed": [], "verified_max": 2000}, self.check(receipts()))
        for fg_ab, extra, status in ((None, {}, "PASS"), ({"worst": 1.6}, {"fg_rollback": True, "selected_fg": False}, "PASS"),
                                     ({"worst": 1.3}, {}, "FAIL"), ({"worst": 1.6}, {"fg_rollback": True, "selected_fg": True}, "FAIL")):
            docs = receipts()
            docs["modops-c1.json"].update(fg_ab=fg_ab, **extra)
            self.assertEqual(status, self.check(docs)["status"], (fg_ab, extra))  # a C1 FG rollback passes on its FG-off winner
        self.assertEqual((["TIER_STEP"], "CATALOGUE_SHA256"),
                         (self.check(receipts(), current=1250)["failed"], self.check(receipts(), sha="AB" * 32)["failed"][0]))
        stamped = [self.check(receipts(), **kw) for kw in ({"size": 1500}, {"catalogue_sha256": "cd" * 32},
                                                           {"size": 2000, "catalogue_sha256": SHA})]
        self.assertEqual([(1500, 8), (1500, 8), (2000, 0)],
                         [(r["verified_max"], len(r["failed"])) for r in stamped])  # a stamp, where present, must match
        for name in GATED:
            res = self.check({**receipts(), name: None})
            self.assertTrue((res["status"], len(res["failed"]), res["verified_max"]) == ("FAIL", 1,
                                                                                         1500) and res["failed"][0].endswith(name), name)
        siblings = {"modops-size.json": GATED, "modops-refcount.json": ["modops-capacity.json"], "modops-finalscan.json": ["modops-done.json"],
                    "modops-deleted-records.json": ["modops-plugincheck.json"]}
        for name, hit in siblings.items(): self.assertEqual(hit, self.failed(lambda d: d.update({name: None})), name)

    def test_each_gate_rejects_its_own_breach(self):
        def put(name, path, value):
            def change(docs):
                *parents, key = path.split(".")
                node = docs[name]
                for p in parents: node = node[p]
                node[key] = value
            return change
        cases = (("capacity", "modops-capacity.json", "counts.full", 245), ("capacity", "modops-capacity.json", "counts.light", 3801),
                 ("capacity", "modops-capacity.json", "budget_measurement.provisional_plugins", ["x.esp"]),
                 ("capacity", "modops-capacity.json", "over_capacity", True), ("capacity", "modops-refcount.json", "spec_count", 800_000),
                 ("plugincheck", "modops-plugincheck.json", "status", "REVIEW"), ("plugincheck", "modops-deleted-records.json", "status", "FAIL"),
                 ("plugincheck", "modops-deleted-records.json", "unresolved_form_ids", {"a.esp": 1}),
                 ("verify", "modops-verify.json", "launch_attempts", 2), ("verify", "modops-verify.json", "schema", "modops.verify.v3"),
                 ("verify", "modops-verify.json", "result", "POST_VERIFY_FAILED"), ("done", "modops-done.json", "status", "NOT_DONE"),
                 ("done", "modops-done.json", "rows", [{"id": "lod", "status": "NOT_DONE"}]), ("done", "modops-finalscan.json", "ok", False),
                 ("readback", "modops-readback.json", "differences", [{"key": "x"}]), ("readback", "modops-readback.json", "status", "FAIL"),
                 ("world", "modops-world.json", "save_check.status", "FAIL"), ("world", "modops-world.json", "crashed", True),
                 ("world", "modops-world.json", "status", "UNVERIFIED"), ("world", "modops-world.json", "l3", dict(L3, cell_asserts=7)),
                 ("second-go", "modops-second-go.json", "outcome", 1), ("second-go", "modops-second-go.json", "rebuilt", ["dyndolod"]),
                 ("c1", "modops-c1.json", "status", "FAIL"), ("c1", "modops-c1.json", "status", "UNVERIFIED"))
        for gate, name, path, value in cases: self.assertEqual([f"modops-{gate}.json"], self.failed(put(name, path, value)), (name, path))
        self.assertEqual(["modops-c1.json"], self.failed(put("modops-c1.json", "vistas.riften.p1_low_fps", 44.9)))
        done = lambda **kw: lambda d: d.update({"modops-done.json": {"schema": "modops.done.v1", "status": "DONE", **kw}})
        self.assertEqual(([], ["modops-done.json"], ["modops-done.json"]), (self.failed(done(open_rows=[])), self.failed(done(open_rows=[{"id": "lod"}])), self.failed(done())))  # open_rows alone decides; neither key fails closed
        legacy = {"modops-capacity.json": {"schema": "modops.capacity.v1", "full": 244, "light": 3800, "provisional": 0,
                                           "over_capacity": False, "reference_handles": 700_000},
                  "modops-plugincheck.json": {"status": "PASS", "unresolved_formids": 0, "deleted_records": "GATE_OK"},
                  "modops-verify.json": dict(receipts()["modops-verify.json"], schema="modops.verify.v2"),
                  "modops-readback.json": {"status": "PASS", "unexpected_overwrite": []}, "modops-world.json": L3}
        self.assertEqual([], self.failed(lambda d: d.update({**legacy, "modops-refcount.json": None, "modops-deleted-records.json": None})))
        self.assertEqual([], self.failed(put("modops-world.json", "l3", L3)))  # worldqa.v5 with a passing nested L3 block

class BsaPackerTests(unittest.TestCase):
    def test_classify_and_raw(self):
        cases = {"SKSE/Plugins/x.dll": "loose", "textures/a/b.dds": "textures", "Meshes/x.nif": "main", "scripts/a.pex": "main", "sound/fx/a.wav": "main", "seq/a.seq": "main",
                 "meshes/actors/character/animations/OpenAnimationReplacer/a/config.json": "loose", "meshes/actors/character/animations/a.hkx": "loose", "meshes/x.tri": "loose",
                 "meshes/a/DynamicAnimationReplacer/_c/1/_conditions.txt": "loose", "meshes/b.nif.mohidden": "loose", "textures/c.dds.mohidden": "loose", "Nemesis_Engine/a.txt": "loose", "calientetools/a.nif": "loose", "Mod.esp": "loose",
                 "a.bsa": "loose", "readme.txt": "loose", "textures\\b.dds": "textures", "MCM/Settings/x.ini": "loose", "a_DISTR.ini": "loose",
                 "meshes/actors/character/facegendata/facegeom/a.esp/1.nif": "loose", "meshes/mcm/a.nif": "main", "textures/shaders/a.dds": "textures", "meshes/pandora.nif": "main"}
        for rel, kind in cases.items(): self.assertEqual(kind, bp.classify(rel), rel)
        self.assertEqual(([True] * 5, False),
                         ([bp.needs_raw("x" + e) for e in (".xwm", ".wav", ".strings", ".DLSTRINGS", ".fuz")], bp.needs_raw("a.nif")))

    def test_bin_pack_and_dummy(self):
        files = [(f"m/{i}.nif", s) for i, s in enumerate([70, 50, 40, 30, 20, 10])]
        packed = bp.bin_pack(files, cap=300)
        self.assertEqual((packed, 3, sorted(dict(files)), 6),
                         (bp.bin_pack(list(reversed(files)), cap=300), len(packed), sorted(f for c in packed for f in c),
                          len(bp.bin_pack(files, cap=150))))
        self.assertTrue(all(sum(dict(files)[f] + bp.PER_FILE + len(f) for f in c) <= 300 for c in packed))
        self.assertTrue(bp.BSA_CAP == int(1.90 * GIB) < 2 * GIB and len(bp.bin_pack([("textures/a.dds",
                                                                                      bp.BSA_CAP - bp.PER_FILE - len("textures/a.dds"))])) == 1)
        with self.assertRaises(ValueError): bp.bin_pack([("textures/huge.dds", bp.BSA_CAP)])
        data = bp.esl_dummy("DBW")
        self.assertEqual(((b"TES4", len(data) - 24, 0x200, 0, 44), b"HEDR", (12, 1.71, 0, 0x800), b"CNAM\x04\x00DBW\x00"),
                         (struct.unpack_from("<4sIIIIHH", data)[:4] + (struct.unpack_from("<4sIIIIHH", data)[5],), data[24:28], (lambda t: (t[0], round(t[1], 2), t[2], t[3]))(struct.unpack_from("<HfiI", data, 28)), data[42:]))

    def test_plan_mod(self):
        pm = lambda files, light=0, lower=(), name="M": bp.plan_mod(files, mod_name=name, current_light_count=light, lower_loose=lower)
        p = pm([("Mod.esp", 1), ("textures/a.dds", 10), ("meshes/a.nif", 5), ("SKSE/Plugins/x.dll", 3), ("sound/voice/mod.esp/n/a.fuz", 1)],
               name="Folder")
        self.assertEqual(("PLANNED", [("Mod - Textures.bsa", True), ("Mod.bsa", False)], [], ["Mod.esp", "SKSE/Plugins/x.dll"]),
                         (p["status"], [(a["name"], a["compress"]) for a in p["archives"]], p["dummies"], p["loose"]))
        p = pm([(f"textures/t{i}.dds", int(1.5 * GIB)) for i in range(3)] + [("meshes/a.nif", 1)], name="Pack")
        self.assertEqual((["Pack - Textures.bsa", "Pack - Pack1 - Textures.bsa", "Pack - Pack2 - Textures.bsa", "Pack.bsa"],
                          ["Pack.esp", "Pack - Pack1.esp", "Pack - Pack2.esp"]), ([a["name"] for a in p["archives"]], p["dummies"]))
        self.assertEqual(["PLANNED", "LIGHT_LIMIT_EXCEEDED", "NAME_COLLISION", "NOTHING_TO_PACK", "FILE_TOO_LARGE"], [pm([("textures/a.dds", 1)], 3799)["status"], pm([("textures/a.dds", 1)], 3800)["status"],
                         pm([("M.esp", 1), ("M.bsa", 1), ("meshes/a.nif", 1)])["status"], pm([("M.esp", 1), ("skse/a.dll", 1)])["status"], pm([("textures/huge.dds", 3 * GIB)])["status"]])
        p = pm([("textures/a.dds", 1), ("meshes/a.nif", 1), ("meshes/b.nif", 1)],
               lower=["MESHES\\A.NIF", "meshes/b.nif.mohidden"])  # a lower mod's loose copy keeps this winner loose
        self.assertEqual((["meshes/a.nif"], ["meshes/b.nif", "textures/a.dds"], True),
                         (p["winner_kept_loose"], sorted(f for a in p["archives"] for f in a["files"]), "meshes/a.nif" in p["loose"]))

    def pack(self, files, drop=None, fail=None, pin_error=None, lower=(), raw=True, del_fail=None):
        log, state, modes = [], {}, {}
        archives = {a["name"]: a["files"] for a in bp.plan_mod(list(files.items()), mod_name="M", current_light_count=0,
                                                               lower_loose=lower)["archives"]}
        def packer(packer, mod_dir, name, members, *, compress):
            log.append(f"pack {name}")
            modes[name] = compress
            if fail: raise fail
            return name
        def require():
            if pin_error: raise pin_error
            return "C:/tools/bsarch.exe"
        def delete(d, rel):
            log.append(f"delete {rel}")
            if del_fail: raise del_fail
        inventory = lambda path: [{"name": n.replace("/", "\\").upper(),
                                   "compressed": not (raw and bp.needs_raw(n))} for n in archives[path] if n != drop]
        res = bp.plan_and_pack("C:/MO2/mods/M", mod_name="M", current_light_count=0, lower_loose=lower, list_files=lambda d: list(files.items()), require_packer=require,
                               snapshot=lambda d: log.append("snapshot") or "snap-1", run_packer=packer, bsa_inventory=inventory, write_bytes=lambda d, n, b: log.append(f"write {n}"),
                               delete_file=delete, restore=lambda t: state.update(restored=t))
        return res, log, state.get("restored"), modes

    def test_plan_and_pack(self):
        files = {"textures/a.dds": 10, "meshes/a.nif": 5, "skse/x.dll": 1}
        res, log, restored, _ = self.pack(files)
        self.assertEqual(("PACKED",
                          ["snapshot", "pack M - Textures.bsa", "pack M.bsa", "write M.esp", "delete textures/a.dds",
                           "delete meshes/a.nif"], None), (res["status"], log, restored))
        res, log, restored, _ = self.pack(files, drop="meshes/a.nif")
        self.assertEqual(("ROUNDTRIP_MISMATCH", "snap-1", []),
                         (res["status"], restored, [e for e in log if e.startswith(("delete", "write"))]))
        self.assertEqual(("PACKER_UNVERIFIED", []),
                         (lambda r: (r[0]["status"], r[1]))(self.pack(files, pin_error=RuntimeError("SHA-256 not pinned"))))
        res, log, restored, _ = self.pack(files, fail=OSError("disk full"))
        self.assertTrue((res["status"], restored) == ("PACK_FAILED", "snap-1") and "disk full" in res["reason"])
        res, log, restored, _ = self.pack(files, del_fail=PermissionError("locked"))
        self.assertTrue((res["status"], restored) == ("PACK_FAILED",
                                                      "snap-1") and "locked" in res["reason"])  # a failed delete restores the snapshot
        files = {"meshes/a.nif": 1, "meshes/b.nif": 1, "sound/a.wav": 1}
        res, log, _, compress = self.pack(files, lower=["meshes/a.nif"])
        self.assertEqual(("PACKED", False, {"M.bsa": False}), (res["status"], "delete meshes/a.nif" in log, compress))
        self.assertEqual(("ROUNDTRIP_MISMATCH", ["sound/a.wav"]),
                         (lambda r: (r["status"],
                                     bp.roundtrip_gaps({"files": ["sound/a.wav"]},
                                                       [{"name": "SOUND\\A.WAV", "compressed": True}])))(self.pack(files, raw=False)[0]))

class M4CliTests(unittest.TestCase):
    def test_build_pipeline_renew_impact_and_pack_bsa(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2, prof = Path(tmp) / "MO2", Path(tmp) / "MO2" / "profiles" / "P"
            for rel in ("mods/Low/meshes/a.nif", "mods/Big/textures/t.dds", "mods/Big/meshes/a.nif", "mods/Big/Big.esp"):
                (p := mo2 / rel).parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            prof.mkdir(parents=True)
            (prof / "modlist.txt").write_text("+Big\n+Low\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("*Skyrim.esm\n*Old.esp\n*Big.esp\n", encoding="utf-8")
            slots = {"slots": {"s": {"current": "old",
                                     "candidates": [cand("old", plugins=["Old.esp"]), cand("new", quality_tier=3, plugins=["New.esp"])],
                                     "save_locked": False}}}
            (spec := Path(tmp) / "renew.json").write_text(json.dumps(slots), encoding="utf-8")
            (imp := Path(tmp) / "impact.json").write_text(json.dumps({"prev_digests": base_digests(), "mod_deltas": {"M": [f("t/a.dds")]},
                                                                      "tools": TOOLS, "prev_tools": TOOLS}), encoding="utf-8")
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof)
            renew = lambda: (lambda r: (r["save"], r["save_lock"]["status"], r["save_lock"]["missing"]))(bp.m4_report(ctx,
                    renew=spec)["renew"])
            self.assertEqual((None, "PASS", []), renew())  # no save in this profile: nothing is locked, no other saves are read
            (saves := prof / "saves").mkdir()
            for i, name in enumerate(("old.ess", "new.ess", "new.ess.bak")):
                (saves / name).write_bytes(b"not a save")
                os.utime(saves / name, ns=(i * 10**9, i * 10**9))
            self.assertEqual(("new.ess", "SAVE_PLUGIN_LIST_UNVERIFIED", None), renew())  # an unparsable newest save fails closed
            seen, masters = [], {"verified": True, "full": ["Skyrim.esm", "Old.esp", "Gone.esp"], "light": []}
            with mock.patch("modops_vfs_engine.save_details", side_effect=lambda p: seen.append(p.name) or masters):
                out = bp.m4_report(ctx, renew=spec, impact=imp, pack_bsa="Big")
            self.assertEqual(("UPGRADE_REPLACE", "QUARANTINED_SAVE_LOCK", ["Old.esp"], ["new.ess"], ["Gone.esp"]),
                             (out["renew"]["plan"]["s"]["decision"], out["renew"]["save_lock"]["status"], out["renew"]["save_lock"]["missing"], seen,
                              out["renew"]["stale_masters"]))  # a master already gone from the load order is not this plan's lock
            self.assertEqual(sorted(["old.ess", "new.ess", "new.ess.bak"]), sorted(x.name for x in saves.iterdir()))
            self.assertEqual((["texture_qa", "bsa_pack", "shader_prewarm"], "PLANNED", ["meshes/a.nif"], ["Big - Textures.bsa"]),
                             (out["impact"]["run"], out["pack_bsa"]["status"], out["pack_bsa"]["winner_kept_loose"], [a["name"] for a in out["pack_bsa"]["archives"]]))
            with self.assertRaisesRegex(ValueError, "not an enabled mod folder"): bp.m4_report(ctx, pack_bsa="Nope")
            with mock.patch("modops_build_pipeline.m4_report", return_value={"ok": 1}) as rep, mock.patch("builtins.print"):
                self.assertEqual(0, modops.main(["build-pipeline", "--mo2", str(mo2), "--profile", "P", "--impact", str(imp)]))
            self.assertEqual(str(imp), rep.call_args.kwargs["impact"])
            for extra in (["--execute"], ["--strict"], ["--root-manifest", "m.json"], ["--root-restore", "r.json"]):
                with mock.patch("builtins.print") as said:
                    self.assertEqual(1, modops.main(["build-pipeline", "--mo2", str(mo2), "--profile", "P", "--renew", str(spec), *extra]))
                self.assertIn("read-only reports", str(said.call_args), extra)

if __name__ == "__main__":
    unittest.main()
