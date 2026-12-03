"""P3-T11 leveled-list merge rules, now written into "ModOps - Conflict Patch.esp" (T12g); offline fixtures."""
import struct, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_conflict_patch as cp, modops_conflicts as conflicts, modops_leveled as lv, test_smoke_translate as _x

SKY, BASE_FORM = "Skyrim.esm", 0x000800

def lvlo(level, form_id, count=1):
    return _x.sub("LVLO", struct.pack("<HHIHBB", level, 0, form_id, count, 0, 0))

def lvli(form_id, entries, chance=0, flags=0, lvlg=None, edid="TestList"):
    subs = [_x.sub("EDID", _x.z(edid)), _x.sub("LVLD", bytes([chance])), _x.sub("LVLF", b"\x01"),
            *([_x.sub("LVLG", struct.pack("<I", lvlg))] if lvlg is not None else [])]
    return _x.record("LVLI", form_id, [*subs, _x.sub("LLCT", bytes([len(entries)])), *(lvlo(*e) for e in entries)], flags=flags)

def plugin(records, masters=()):
    return _x.plugin_bytes([_x.group("LVLI", b"".join(records))], masters=masters)

class Env(FakeMO2):
    def mod(self, name, plugins):
        for file, data in plugins.items():
            path = self.mo2 / "mods" / name / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    def game_plugin(self, name, data):
        (self.game / "Data" / name).write_bytes(data)
    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(f"{p}\n" for p in plugins), encoding="utf-8")
    def plan(self, mods_high_first, plugins):
        self.profile(mods_high_first, plugins)
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *plugins], visible)
        return lv.analyse(order, visible), order, visible
    def two_mods(self, base, a_entries, b_entries, a_masters=(SKY,), b_masters=(SKY,), **kw):
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, base)]))
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, a_entries)], a_masters)})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, b_entries, **kw)], b_masters)})

class LeveledListTests(Env, unittest.TestCase):
    def test_merge_caps_remapping_semantics_and_fingerprints(self):
        sky = [(1, 0x900, 1)]
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 2)], chance=25)
        res, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        data, info = lv.build_plugin(res["plan"], order, visible)
        out = self.base / "merge.esp"
        out.write_bytes(data)
        rec = lv.validate_plugin(out, 1, order, visible)["lists"][("skyrim.esm", BASE_FORM)]
        self.assertEqual(((1, "B.esp", {"A.esp": 1}), [(("skyrim.esm", 0x900), 1, 1), (("skyrim.esm", 0x901), 2, 1), (("skyrim.esm", 0x902), 3, 2)], bytes([25]), ["Skyrim.esm"]),
                         ((len(res["plan"]), res["plan"][0]["winner"], res["plan"][0]["added_by"]), [tuple(e[:3]) for e in rec["entries"]], dict(rec["subs"])[b"LVLD"], info["masters"]))
        sky2 = [(1, 0x900, 1), (1, 0x901, 1)]
        self.two_mods(sky2, [(1, 0x900, 1), (1, 0x902, 1)], sky2 + [(1, 0x903, 1)])
        self.assertEqual({0x900, 0x901, 0x902, 0x903}, {e[0][1] for e in self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]["plan"][0]["entries"]})
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(2, 0x901, 1)])
        self.assertEqual(([], []), (self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]["plan"], self.plan(["ModA"], ["A.esp"])[0]["plan"]))
        sky250 = [(1, 0x1000 + i, 1) for i in range(250)]
        self.two_mods(sky250, sky250 + [(1, 0x2000 + i, 1) for i in range(4)], sky250 + [(1, 0x3000 + i, 1) for i in range(4)])
        over, *_ = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertTrue((over["plan"], len(over["skipped"]), lv.summarize(over)["records"], lv.summarize(over)["skipped"]) == ([], 1, 0, 1) and "258 entries" in over["skipped"][0]["reason"])
        self.two_mods(sky250, sky250 + [(1, 0x2000 + i, 1) for i in range(2)], sky250 + [(1, 0x3000 + i, 1) for i in range(3)])
        exact, o255, v255 = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual(255, len(exact["plan"][0]["entries"]))
        out.write_bytes(lv.build_plugin(exact["plan"], o255, v255)[0])
        lv.validate_plugin(out, 1, o255, v255)
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        self.mod("Extra", {"Extra.esp": plugin([lvli(0xA00, [])], [SKY])})
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, [(1, 0x900, 1), (4, 0x01000A00, 3)])], [SKY, "Extra.esp"])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, [(1, 0x900, 1), (2, 0x901, 1)])], [SKY])})
        rm, orm, vrm = self.plan(["ModB", "ModA", "Extra"], ["Extra.esp", "A.esp", "B.esp"])
        drm, irm = lv.build_plugin(rm["plan"], orm, vrm)
        out.write_bytes(drm)
        self.assertTrue(irm["masters"] == [SKY, "Extra.esp"] and struct.pack("<HHIHBB", 4, 0, 0x01000A00, 3, 0, 0) in drm[drm.index(b"LVLI"):]
                        and (("extra.esp", 0xA00), 4, 3) in [tuple(e[:3]) for e in lv.validate_plugin(out, 1, orm, vrm)["lists"][("skyrim.esm", BASE_FORM)]["entries"]])
        comp = _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LVLD", b"\0"), _x.sub("LLCT", b"\x01"), lvlo(1, 0x900)], compress=True)
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, sky + [(2, 0x901, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": _x.plugin_bytes([_x.group("LVLI", comp)], masters=[SKY])})
        rc_p, oc, vc = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        fl_c, fid_c = struct.unpack_from("<II", lv.build_plugin(rc_p["plan"], oc, vc)[0][lv.build_plugin(rc_p["plan"], oc, vc)[0].index(b"GRUP") + 24:], 8)
        self.assertEqual((0, BASE_FORM), (fl_c & 0x00040000, fid_c))
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY, "A.esp"])})
        self.mod("ModC", {"C.esp": plugin([lvli(BASE_FORM, sky + [(3, 0x902, 1)])], [SKY])})
        self.assertEqual([], self.plan(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])[0]["plan"])
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY])})
        self.assertIn(0x901, {e[0][1] for e in self.plan(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])[0]["plan"][0]["entries"]})
        self.two_mods(sky, [(3, 0x900, 1), (2, 0x901, 1)], sky + [(2, 0x902, 1)])
        rel = [tuple(e[:3]) for e in self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]["plan"][0]["entries"]]
        self.assertTrue((("skyrim.esm", 0x900), 3, 1) not in rel and (("skyrim.esm", 0x901), 2, 1) in rel)
        s5 = [(5, 0x900, 1), (1, 0x901, 1), (1, 0x902, 1)]
        self.two_mods(s5, s5 + [(3, 0x903, 1), (1, 0x904, 1)], s5)
        ents = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]["plan"][0]["entries"]
        self.assertEqual(([1, 1, 1, 3, 5], [0x901, 0x902, 0x904]), ([e[1] for e in ents], [e[0][1] for e in ents[:3]]))
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        odd = _x.sub("LVLO", struct.pack("<HHIHBB", 2, 0x1234, 0x901, 1, 0x56, 0x78))
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLI", _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LLCT", b" "), lvlo(1, 0x900), odd]))], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY])})
        rp, op, vp = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertIn(struct.pack("<HHIHBB", 2, 0x1234, 0x901, 1, 0x56, 0x78), lv.build_plugin(rp["plan"], op, vp)[0])
        coed = _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LLCT", b" "), lvlo(1, 0x900), lvlo(2, 0x901), _x.sub("COED", struct.pack("<III", 0x900, 0, 0))])
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLI", coed)], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky + [(3, 0x902, 1)])], [SKY])})
        rcoed = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]
        self.assertTrue(rcoed["plan"] == [] and "COED" in rcoed["skipped"][0]["reason"])
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLN", _x.record("LVLN", 0x800, [_x.sub("EDID", _x.z("N")), _x.sub("MODS", bytes(8))]))], masters=[SKY])})
        self.assertTrue(lv.read_lists(self.mo2 / "mods/ModA/A.esp")["lists"][("skyrim.esm", 0x800)]["problems"])
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 1)])
        _, ofp, vfp = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        fp1 = lv.fingerprint(ofp, vfp)
        vfp["a.esp"]["path"].write_bytes(vfp["a.esp"]["path"].read_bytes().replace(struct.pack("<I", 0x901), struct.pack("<I", 0x903)))
        cache = {"X:/gone.esp": [1, 2, "abc"]}
        fp2 = lv.fingerprint(ofp, vfp, cache=cache)
        self.assertTrue(fp1 != fp2 and (lv.fingerprint(ofp, vfp, cache=cache), "X:/gone.esp" in cache, len(cache)) == (fp2, False, 3))
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky)
        self.mod("Gen", {"ModOps - Face Forward.esp": plugin([lvli(BASE_FORM, sky + [(4, 0x905, 1)])], [SKY])})
        rg = self.plan(["Gen", "ModB", "ModA"], ["A.esp", "B.esp", "ModOps - Face Forward.esp"])[0]
        self.assertEqual((1, "B.esp"), (len(rg["plan"]), rg["plan"][0]["winner"]))

    def test_generate_idempotence_retire_and_ownership(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(3, 0x000902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        target, folder = self.mo2 / "mods" / cp.MOD_NAME / cp.OUTPUT_NAME, self.mo2 / "mods" / cp.MOD_NAME
        def rm():
            with mock.patch.object(modops, "BASE_MASTERS", (SKY,)):
                return modops.generate_conflict_patch(self.ctx)
        folder.mkdir(parents=True)
        (folder / "other.esp").write_bytes(b"x")
        with self.assertRaises(modops.ModopsError):
            rm()
        (folder / "other.esp").unlink()
        folder.rmdir()
        self.assertEqual(("GENERATED", True, "*" + cp.OUTPUT_NAME, cp.OUTPUT_NAME, "+" + cp.MOD_NAME, []),
                         (rm()["status"], target.is_file(), (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()[-1],
                          (self.ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").splitlines()[-1],
                          (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()[1],
                          conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.ctx.profile_dir))))
        self.assertIn(cp.MOD_NAME, conflicts.generator_owners(self.mo2 / "mods")[cp.OUTPUT_NAME.casefold()])
        before = target.read_bytes()
        with mock.patch.object(cp, "run", side_effect=AssertionError("must not rerun")):
            self.assertEqual(("CURRENT", before), (rm()["status"], target.read_bytes()))
        names = ("ModOps - CHT Fill.esp", "ModOps - Face Forward.esp", "ModOps - CHT Lstring Repair.esp")
        for n in names:
            self.mod(n[:-4], {n: plugin([])})
        (self.ctx.profile_dir / "plugins.txt").write_text((self.ctx.profile_dir / "plugins.txt").read_text() + "".join(f"*{n}\n" for n in names), encoding="utf-8")
        (self.ctx.profile_dir / "modlist.txt").write_text((self.ctx.profile_dir / "modlist.txt").read_text() + "".join(f"+{n[:-4]}\n" for n in names), encoding="utf-8")
        with mock.patch.object(cp, "run", side_effect=AssertionError("must not rerun")):
            self.assertEqual("CURRENT", rm()["status"])
        self.mod("ModC", {"C.esp": plugin([lvli(BASE_FORM, [(1, 0x900, 1), (5, 0x903, 1)])], [SKY])})
        self.profile(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])
        self.assertEqual(("GENERATED", {0x900, 0x901, 0x902, 0x903}),
                         (rm()["status"], {e[0][1] for e in lv.read_lists(target)["lists"][("skyrim.esm", BASE_FORM)]["entries"]}))
        self.ctx.catalogue.write_text('{"entries": [], "scale": {"conflict_patch": false}}', encoding="utf-8")
        self.assertEqual(("DISABLED", False, False), (rm()["status"], folder.exists(), cp.OUTPUT_NAME in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")))
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=ValueError("boom")):
            self.assertEqual("FAILED", modops.go_conflict_patch(self.ctx)["status"])

if __name__ == "__main__":
    unittest.main()
