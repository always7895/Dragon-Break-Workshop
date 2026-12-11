"""P3 T11/T12 conflict patch: leveled lists, forwarding, record layouts, final winners, rules, report and Bash tags."""
import collections, datetime, hashlib, json, os, struct, sys, tempfile, unittest, zlib
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture, modops, modops_bashtags as bt, modops_conflict_patch as cp, modops_conflict_report as RP
import modops_conflict_rules as R, modops_conflicts as conflicts, modops_faceforward as ff
import modops_leveled as lv, modops_translate as tr
from fixture import FakeMO2
from modops_bashtags import UNKNOWN
from modops_conflicts import iter_records, read_tes4
from _helpers import group, plugin_bytes, record, strings_file, sub, z

# P3-T11 leveled-list merge rules, now written into "ModOps - Conflict Patch.esp" (T12g); offline fixtures.
SKY, BASE_FORM = "Skyrim.esm", 0x000800

def lvlo(level, form_id, count=1):
    return sub("LVLO", struct.pack("<HHIHBB", level, 0, form_id, count, 0, 0))

def lvli(form_id, entries, chance=0, flags=0, lvlg=None, edid="TestList"):
    subs = [sub("EDID", z(edid)), sub("LVLD", bytes([chance])), sub("LVLF", b"\x01"),
            *([sub("LVLG", struct.pack("<I", lvlg))] if lvlg is not None else [])]
    return record("LVLI", form_id, [*subs, sub("LLCT", bytes([len(entries)])), *(lvlo(*e) for e in entries)], flags=flags)

def plugin(records, masters=()):
    return plugin_bytes([group("LVLI", b"".join(records))], masters=masters)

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
        comp = record("LVLI", BASE_FORM, [sub("EDID", z("L")), sub("LVLD", b"\0"), sub("LLCT", b"\x01"), lvlo(1, 0x900)], compress=True)
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, sky + [(2, 0x901, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": plugin_bytes([group("LVLI", comp)], masters=[SKY])})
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
        odd = sub("LVLO", struct.pack("<HHIHBB", 2, 0x1234, 0x901, 1, 0x56, 0x78))
        self.mod("ModA", {"A.esp": plugin_bytes([group("LVLI", record("LVLI", BASE_FORM, [sub("EDID", z("L")), sub("LLCT", b" "), lvlo(1, 0x900), odd]))], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY])})
        rp, op, vp = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertIn(struct.pack("<HHIHBB", 2, 0x1234, 0x901, 1, 0x56, 0x78), lv.build_plugin(rp["plan"], op, vp)[0])
        coed = record("LVLI", BASE_FORM, [sub("EDID", z("L")), sub("LLCT", b" "), lvlo(1, 0x900), lvlo(2, 0x901), sub("COED", struct.pack("<III", 0x900, 0, 0))])
        self.mod("ModA", {"A.esp": plugin_bytes([group("LVLI", coed)], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky + [(3, 0x902, 1)])], [SKY])})
        rcoed = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])[0]
        self.assertTrue(rcoed["plan"] == [] and "COED" in rcoed["skipped"][0]["reason"])
        self.mod("ModA", {"A.esp": plugin_bytes([group("LVLN", record("LVLN", 0x800, [sub("EDID", z("N")), sub("MODS", bytes(8))]))], masters=[SKY])})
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

# P3-T12b-2/3/4 (T12g): the generated "ModOps - Conflict Patch.esp", offline fixtures.
EXTRA = "Extra.esp"
u32 = lambda *values: struct.pack("<%dI" % len(values), *values)
edid = lambda text: sub("EDID", z(text))
group_of = lambda kind, records: group(kind, b"".join(records))
t12_conflict_patch_plugin = lambda groups, masters=(SKY,): plugin_bytes(groups, masters=masters)

def armo(form_id, name, keywords=(), extra=()):
    subs = [edid(name), sub("OBND", bytes(12))]
    if keywords: subs += [sub("KSIZ", u32(len(keywords))), sub("KWDA", u32(*keywords))]
    return record("ARMO", form_id, subs + list(extra))

def npc(form_id, name, items=(), spells=(), packages=(), factions=(), coed=None, template=None, acbs=None):
    subs = [edid(name), sub("ACBS", acbs if acbs is not None else bytes(24))]
    if template: subs.append(sub("TPLT", u32(template)))
    subs += [sub("SNAM", struct.pack("<IB3x", fid, rank)) for fid, rank in factions]
    if spells: subs += [sub("SPCT", u32(len(spells))), *(sub("SPLO", u32(s)) for s in spells)]
    subs += [sub("PKID", u32(p)) for p in packages]
    if items:
        subs.append(sub("COCT", u32(len(items))))
        for at, (fid, count) in enumerate(items):
            subs.append(sub("CNTO", u32(fid, count)))
            if coed and at == len(items) - 1: subs.append(sub("COED", u32(coed[0], coed[1], 0)))
    return record("NPC_", form_id, subs)

otft = lambda form_id, name, items: record("OTFT", form_id, [edid(name), sub("INAM", u32(*items))])
cell = lambda form_id, name, interior=True, **fields: record("CELL", form_id, [edid(name), sub("DATA", bytes([1 if interior else 0, 0])), *(sub(t, p) for t, p in fields.items())])

def cell_group(records):
    blocks = {}
    for fid, data in records: blocks.setdefault((fid & 0xFFFFFF) % 10, {}).setdefault(((fid & 0xFFFFFF) // 10) % 10, []).append(data)
    return group("CELL", b"".join(group(struct.pack("<I", b), b"".join(group(struct.pack("<I", s), b"".join(d), 3) for s, d in sorted(subs.items())), 2) for b, subs in sorted(blocks.items())))
class T12ConflictPatchEnv(Env):
    def setUp(self):
        super().setUp()
        self.tags = {}
    def execute(self, mods_high_first, plugins, tags=None, generated=()):
        self.profile(mods_high_first, plugins)
        vis = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order, wanted = conflicts.effective_load_order([SKY, *plugins], vis), {k.casefold(): frozenset(v) for k, v in (tags or {}).items()}
        return cp.run(order, vis, {g.casefold() for g in generated}, lambda k: wanted.get(k, frozenset())), order, vis
    def written(self, result, order, visible, number=0):
        data, info = cp.build_plugin(result["parts"][number], order, visible, number + 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, visible, cp.type_lookup(result["analysis"]["meta"]), result["analysis"]["meta"])
        return path, info, data
    def read_back(self, path):
        found = cp.scan_plugin(path, path.name)
        meta, owner = {"p": {"name": path.name, "path": str(path), "masters": found["masters"], "recs": found["recs"]}}, cp.type_lookup({"skyrim.esm": {"path": str(self.game / "Data" / SKY)}})
        with cp.Reader(meta) as reader:
            return {rk: [(t.decode(), cp.decode_sub(rk[2].decode(), t.decode(), p, rec["masters"], path.name, owner)) for t, p in rec["subs"]] for rk in found["recs"] for rec in [reader.record("p", rk)]}
    @staticmethod
    def keys(subs, tag): return [p.key for t, parts in subs if t == tag for p in parts if isinstance(p, cp.F)]
    @staticmethod
    def raw(subs, tag): return [b"".join(p if isinstance(p, bytes) else b"?" for p in parts) for t, parts in subs if t == tag]
    def three(self, game, a, b, tags, a_masters=(SKY,), b_masters=(SKY,), extra=False):
        self.game_plugin(SKY, t12_conflict_patch_plugin(game, masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(a, a_masters)})
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(b, b_masters)})
        if extra:
            self.mod("ModX", {EXTRA: t12_conflict_patch_plugin([], (SKY,))})
            return self.execute(["ModB", "ModA", "ModX"], [EXTRA, "A.esp", "B.esp"], tags)
        return self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], tags)
    def sky_key(self, obj): return ("skyrim.esm", obj)
    def back(self, res, o, v, rk): return self.read_back(self.written(res, o, v)[0])[rk]
ag, ng = lambda *r: [group_of("ARMO", list(r))], lambda *r: [group_of("NPC_", list(r))]
class Forwarding(T12ConflictPatchEnv, unittest.TestCase):
    def test_forwarding_generated_remapping_validation_and_localized(self):
        import modops_conflict_report as RP
        res, order, vis = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900])), {"a.esp": {"Keywords"}})
        path, info, _ = self.written(res, order, vis)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(({"FORWARD_TAGGED": 1}, [self.sky_key(0x900), self.sky_key(0x901)], [u32(2)], [z("Winner")], [SKY]), (res["analysis"]["classes"], self.keys(subs, "KWDA"), self.raw(subs, "KSIZ"), self.raw(subs, "EDID"), info["masters"]))
        res2, o2, v2 = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900])), {})
        an, recs, label = res2["analysis"], res2["analysis"]["records"], "ARMO skyrim.esm:000800"
        self.assertTrue((an["classes"], [r for r in an["row_reasons"] if "FORWARD_A" in r][0].split("|")[1], len(recs), dict(collections.Counter(r["class"] for r in recs)), [r["label"] for r in recs], recs[0]["forwards"], RP.label_of("ARMO", "skyrim.esm", 0x800))
                        == ({"FORWARD_A": 1}, "SINGLE_LOSER", an["conflict_records"] - len(an["errors"]), an["classes"], [label], len(an["plans"][0]["forwards"]), label)
                        and RP.written_labels(res2["parts"]) <= {r["label"] for r in recs} and label in RP.written_labels(res2["parts"]) and (res2["no_change"] == [] or all(l in {r["label"] for r in recs} for l in res2["no_change"]))
                        and self.keys(self.back(res2, o2, v2, ("skyrim.esm", 0x800, b"ARMO")), "KWDA") == [self.sky_key(0x900), self.sky_key(0x901)])
        res_p, o_p, v_p = self.three(ng(npc(0x810, "N", spells=[0x900])), ng(npc(0x810, "N", spells=[0x900, 0x901])), ng(npc(0x810, "N", spells=[0x900, 0x902])), {})
        subs_p = self.back(res_p, o_p, v_p, ("skyrim.esm", 0x810, b"NPC_"))
        self.assertTrue("FORWARD_A|B_PURE_ADDITION" in res_p["analysis"]["row_reasons"] and (self.keys(subs_p, "SPLO"), self.raw(subs_p, "SPCT")) == ([self.sky_key(k) for k in (0x900, 0x902, 0x901)], [u32(3)]))
        res_b, _, _ = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x901])), ag(armo(0x800, "Base", [0x902])), {})
        full, refr = (lambda t: [sub("FULL", z(t))]), (lambda t: [group_of("REFR", [record("REFR", 0x900, [edid(t)])])])
        res_n, _, _ = self.three(ag(armo(0x800, "Base", [], full("Old"))), ag(armo(0x800, "Base", [], full("New"))), ag(armo(0x800, "Base", [], full("Old"))), {})
        res_u, _, _ = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900], [sub("ZZZZ", b"\1\2\3\4")])), {"a.esp": {"Keywords"}})
        self.assertEqual((([], {"NEEDS_PATCH": 1}), ([], True), (0, []), ([], "UNKNOWN_LAYOUT ARMO.ZZZZ", 1)),
                         ((res_b["items"], res_b["analysis"]["classes"]), (res_n["items"], "KEPT|NAMES_TEXT_WITHOUT_TAG" in res_n["analysis"]["row_reasons"]),
                          (lambda r: (r["analysis"]["conflict_records"], r["items"]))(self.three(refr("Base"), refr("A"), refr("B"), {"a.esp": {"Keywords"}})[0]), (res_u["items"], res_u["skipped"][0]["reason"], res_u["skip_reasons"]["UNKNOWN_LAYOUT ARMO.ZZZZ"])))
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp"))})
        r1, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual(([], [], {"RESOLVED": 1}), (r1["analysis"]["plans"], r1["items"], r1["analysis"]["classes"]))
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x902])))})
        self.mod("ModC", {"C.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp"))})
        r2, o2, v2 = self.execute(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"], {"a.esp": {"Keywords"}, "b.esp": {"Keywords"}})
        self.assertTrue("KEPT|WINNER_MASTERS_LOSER" in r2["analysis"]["row_reasons"] and {"b.esp"} == {f["loser"] for p in r2["analysis"]["plans"] for f in p["forwards"]} and self.keys(self.back(r2, o2, v2, ("skyrim.esm", 0x800, b"ARMO")), "KWDA") == [self.sky_key(0x900), self.sky_key(0x902)])
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900])))})
        self.mod("ModG", {"Gen.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Gen", [0x900])))})
        r1g, o1g, v1g = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        subsg = self.back(r1g, o1g, v1g, ("skyrim.esm", 0x800, b"ARMO"))
        self.assertEqual(([z("Gen")], [self.sky_key(0x900), self.sky_key(0x901)], "gen.esp"), (self.raw(subsg, "EDID"), self.keys(subsg, "KWDA"), r1g["items"][0][1]["source"]))
        fill_name = "ModOps - CHT Fill - ModOps - Conflict Patch.esp"
        self.mod("Fill", {fill_name: t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp", "B.esp"))})
        plain, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        wf, o2g, v2g = self.execute(["Fill", "ModB", "ModA"], ["A.esp", "B.esp", fill_name], {"a.esp": {"Keywords"}}, generated=[fill_name])
        self.assertEqual((plain["analysis"]["classes"], [self.sky_key(0x900), self.sky_key(0x901)]), (wf["analysis"]["classes"], self.keys(self.back(wf, o2g, v2g, ("skyrim.esm", 0x800, b"ARMO")), "KWDA")))
        self.mod("ModG", {"Gen.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Gen", [0x900, 0x905])))})
        r3g, _, _ = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        self.assertEqual(([], "GENERATOR_CHANGED_GROUP"), (r3g["items"], r3g["group_notes"][0]["reason"]))
        self.mod("ModG", {"NPC Appearances Merged.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Gen1", [0x900])))})
        self.profile(["ModG"], ["NPC Appearances Merged.esp"])
        vis = conflicts.plugin_paths(self.mo2, self.game, ["ModG"])
        order = conflicts.effective_load_order([SKY, "NPC Appearances Merged.esp"], vis)
        before, p = cp.fingerprint(order, vis, "m", True), vis["npc appearances merged.esp"]["path"]
        p.write_bytes(p.read_bytes().replace(b"Gen1", b"Gen2"))
        self.assertNotEqual(before, cp.fingerprint(order, vis, "m", True))
        arma = lambda fid: sub("MODL", u32(fid))
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900], [arma(0x901)])), masters=()))
        self.mod("ModO", {"Other.esp": t12_conflict_patch_plugin([], (SKY,))})
        self.mod("ModX", {EXTRA: t12_conflict_patch_plugin([], (SKY,))})
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x902], [arma(0x901)])))})
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900], [arma(0x02000A00)])), (SKY, "Other.esp", EXTRA))})
        resm, orderm, vism = self.execute(["ModB", "ModA", "ModX", "ModO"], ["Other.esp", EXTRA, "A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        pathm, infom, datam = self.written(resm, orderm, vism)
        payload = struct.pack("<hhI", 3, -4, 2) + struct.pack("<Ihh", 0x01000A01, 1, 2) + struct.pack("<Ihh", 0x900, 3, 4)
        parts = cp.decode_sub("WRLD", "RNAM", payload, [SKY, EXTRA], "W.esp")
        self.assertTrue((infom["masters"], self.keys(self.read_back(pathm)[("skyrim.esm", 0x800, b"ARMO")], "MODL")) == ([SKY, EXTRA], [("extra.esp", 0xA00)]) and struct.pack("<4sH", b"MODL", 4) + struct.pack("<I", 0x01000A00) in datam
                        and ([p.key for p in parts if isinstance(p, cp.F)], cp.encode_parts(parts, lambda k: ({"skyrim.esm": 0, "extra.esp": 1}[k[0]] << 24) | k[1])) == ([("extra.esp", 0xA01), ("skyrim.esm", 0x900)], payload))
        with self.assertRaises(cp.Skip): cp.decode_sub("WRLD", "RNAM", struct.pack("<hhI", 3, -4, 5) + bytes(8), [SKY], "W.esp")
        first, old = cp.rules_digest(), cp.NORMALIZE_ARRAYS
        cp.NORMALIZE_ARRAYS = not old
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.NORMALIZE_ARRAYS = old
        self.assertEqual(first, cp.rules_digest())
        r_val, o_val, v_val = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900])), {"a.esp": {"Keywords"}})
        p_val, i_val, d_val = self.written(r_val, o_val, v_val)
        p_val.write_bytes(d_val.replace(z("Winner"), z("Wonner")))
        with self.assertRaises(ValueError): cp.validate_plugin(p_val, i_val, o_val, v_val, cp.type_lookup(r_val["analysis"]["meta"]), r_val["analysis"]["meta"])
        self.assertEqual(([], []), (self.three(ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x901, 0x900])), ag(armo(0x800, "Winner", [0x900, 0x901])), {"a.esp": {"Keywords"}})[0]["items"],
                                    self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x901, 0x900])), {"a.esp": {"Keywords"}})[0]["items"]))
        r_m, o_m, v_m = self.three(ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900, 0x902])), ag(armo(0x800, "Winner", [0x900, 0x901, 0x903])), {"a.esp": {"Keywords"}})
        subs_m = self.back(r_m, o_m, v_m, ("skyrim.esm", 0x800, b"ARMO"))
        self.assertEqual(([self.sky_key(k) for k in (0x900, 0x903, 0x902)], [u32(3)]), (self.keys(subs_m, "KWDA"), self.raw(subs_m, "KSIZ")))
        self.setUp()
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": plugin_bytes(ag(armo(0x800, "Winner", [0x900], [sub("FULL", u32(0x1234))])), masters=[SKY], localized=True)})
        r_loc, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual(([], "LOCALIZED_STRINGS_NOT_FOUND"), (r_loc["items"], r_loc["skipped"][0]["reason"]))

class ListsAndCells(T12ConflictPatchEnv, unittest.TestCase):
    FIELDS, TAGS = ("XCLL", "LTMP", "XCIM", "XCCM", "XLCN", "XCAS", "XEZN", "XCMO", "XILL", "XCLR"), {"C.Light", "C.ImageSpace", "C.Climate", "C.Location", "C.Acoustic", "C.Encounter", "C.Music", "C.LockList", "C.Regions"}
    def base_fields(self): return dict(XCLL=bytes(92), LTMP=u32(0x900), XCIM=u32(0x901), XCCM=u32(0x902), XLCN=u32(0x903), XCAS=u32(0x904), XEZN=u32(0x905), XCMO=u32(0x906), XILL=u32(0x907), XCLR=u32(0x908))
    def world_plugin(self, cells):
        wrld, blocks = record("WRLD", 0x3C, [edid("Tamriel"), sub("DATA", b"\0")]), {}
        for (x, y), data in cells: blocks.setdefault((y // 32, x // 32), {}).setdefault((y // 8, x // 8), []).append(data)
        return [group("WRLD", wrld + group(struct.pack("<I", 0x3C), b"".join(group(struct.pack("<hh", by, bx), b"".join(group(struct.pack("<hh", sy, sx), b"".join(d), 5) for (sy, sx), d in subs.items()), 4) for (by, bx), subs in blocks.items()), 1))]
    def exterior(self, grid, **fields):
        base, xclc = self.base_fields(), sub("XCLC", struct.pack("<iiI", grid[0], grid[1], 0))
        mk = lambda n, f: (grid, record("CELL", 0x812, [edid(n), sub("DATA", bytes(2)), xclc, *[sub(k, v) for k, v in f.items()]]))
        return self.world_plugin([mk("C", base)]), self.world_plugin([mk("C", dict(base, **fields))]), self.world_plugin([mk("W", base)])
    def test_lists_leveled_and_cells(self):
        r1, o1, v1 = self.three(ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1), (0x903, 2)])), {"a.esp": {"Invent.Add", "Invent.Remove"}})
        s1 = self.back(r1, o1, v1, ("skyrim.esm", 0x810, b"NPC_"))
        r2, o2, v2 = self.three(ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), {"a.esp": {"Invent.Add"}})
        r3, o3, v3 = self.three(ng(npc(0x810, "N", items=[(0x900, 1)]), npc(0x820, "Owner")), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x820, 0))), {"a.esp": {"Invent.Add"}})
        coed = [p for t, p in self.back(r3, o3, v3, ("skyrim.esm", 0x810, b"NPC_")) if t == "COED"]
        r4, _, _ = self.three([group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)])]), group_of("FACT", [record("FACT", 0x821, [edid("F")])])], ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x821, 3))), {"a.esp": {"Invent.Add"}})
        self.assertEqual((([self.sky_key(k) for k in (0x900, 0x903, 0x902)], [u32(3)], [1, 2, 4]), [self.sky_key(k) for k in (0x900, 0x901, 0x902)], (1, self.sky_key(0x820), None), ([], "COED_OWNER_NOT_NPC")),
                         ((self.keys(s1, "CNTO"), self.raw(s1, "COCT"), [struct.unpack("<I", p[1])[0] for t, p in s1 if t == "CNTO"]), self.keys(self.back(r2, o2, v2, ("skyrim.esm", 0x810, b"NPC_")), "CNTO"), (len(coed), coed[0][0].key, coed[0][1].key), (r4["items"], r4["skipped"][0]["reason"])))
        r5, o5, v5 = self.three(ng(npc(0x810, "N", spells=[0x900], packages=[0x910], factions=[(0x920, 0)])), ng(npc(0x810, "N", spells=[0x900, 0x901], packages=[0x910, 0x911], factions=[(0x920, 0), (0x921, 2)])), ng(npc(0x810, "N", spells=[0x900, 0x902], packages=[0x910, 0x912], factions=[(0x920, 0), (0x922, 1)])), {"a.esp": {"Actors.Spells", "Actors.AIPackages", "Actors.Factions.Add"}})
        s5 = self.back(r5, o5, v5, ("skyrim.esm", 0x810, b"NPC_"))
        fac, acbs = [(p[0].key, p[1]) for t, p in s5 if t == "SNAM"], bytearray(24)
        struct.pack_into("<H", acbs, 18, 1 << 8)
        r6, _, _ = self.three(ng(npc(0x810, "N", items=[(0x900, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1)], template=0x830, acbs=bytes(acbs))), {"a.esp": {"Invent.Add"}})
        r7, o7, v7 = self.three([group_of("OTFT", [otft(0x840, "O", [0x900])])], [group_of("OTFT", [otft(0x840, "O", [0x900, 0x901])])], [group_of("OTFT", [otft(0x840, "O", [0x900, 0x902])])], {"a.esp": {"Outfits.Add"}})
        self.assertEqual(([self.sky_key(k) for k in (0x900, 0x902, 0x901)], [u32(3)], [self.sky_key(k) for k in (0x910, 0x911, 0x912)], [self.sky_key(0x920), self.sky_key(0x922), self.sky_key(0x921)], 2, ([], "TEMPLATED_NPC_TRAIT"), [self.sky_key(k) for k in (0x900, 0x902, 0x901)]),
                         (self.keys(s5, "SPLO"), self.raw(s5, "SPCT"), self.keys(s5, "PKID"), [f[0] for f in fac], struct.unpack("<B3x", fac[2][1])[0], (r6["items"], r6["group_notes"][0]["reason"]), self.keys(self.back(r7, o7, v7, ("skyrim.esm", 0x840, b"OTFT")), "INAM")))
        sky = [(1, 0x900, 1), (1, 0x901, 1)]
        self.game_plugin(SKY, plugin([lvli(0x800, sky)]))
        self.mod("ModA", {"A.esp": plugin([lvli(0x800, [(1, 0x900, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(0x800, sky + [(2, 0x902, 1)])], [SKY])})
        rl1, ol1, vl1 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Delev"}})
        self.assertEqual(({0x900, 0x902}, {0x900, 0x902}), ({e[0][1] for e in rl1["items"][0][1]["entries"]}, {e[0][1] for e in lv.read_lists(self.written(rl1, ol1, vl1)[0])["lists"][("skyrim.esm", 0x800)]["entries"]}))
        self.mod("ModA", {"A.esp": plugin([lvli(0x800, [(3, 0x900, 1), (1, 0x901, 1)])], [SKY])})
        self.assertEqual([], self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})[0]["items"])
        rl2, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Relev"}})
        entries = {e[0][1]: e[1] for e in rl2["items"][0][1]["entries"]}
        self.assertEqual((3, [2, 3]), (entries[0x900], sorted(v for k, v in entries.items() if k in (0x902, 0x900))))
        self.game_plugin(SKY, plugin([lvli(0x800, [(1, 0x900, 1)])]))
        self.mod("ModA", {"A.esp": plugin([lvli(0x800, [(1, 0x900, 1), (2, 0x901, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(0x800, [(1, 0x900, 1), (3, 0x902, 1)])], [SKY])})
        rl3, ol3, vl3 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        self.assertEqual(({"t11_records": 1, "t11_entries": 1, "records": 1, "tag_driven_records": 0, "entries": 3}, "LVLI"), (rl3["leveled"], rl3["items"][0][1]["type"]))
        self.written(rl3, ol3, vl3)
        base, cid = self.base_fields(), 0x812
        changed = dict(XCLL=bytes([7]) * 40, LTMP=u32(0x01000A00), XCIM=u32(0x911), XCCM=u32(0x912), XLCN=u32(0x913), XCAS=u32(0x914), XEZN=u32(0x915), XCMO=u32(0x916), XILL=u32(0x917), XCLR=u32(0x918, 0x919))
        rc1, oc1, vc1 = self.three([cell_group([(cid, cell(cid, "C", **base))])], [cell_group([(cid, cell(cid, "C", **changed))])], [cell_group([(cid, cell(cid, "Winner", **base))])], {"a.esp": self.TAGS}, a_masters=(SKY, EXTRA), extra=True)
        pathc, infoc, datac = self.written(rc1, oc1, vc1)
        subsc, top = self.read_back(pathc)[("skyrim.esm", cid, b"CELL")], datac[datac.index(b"GRUP"):]
        blk, subb = top[24:], top[48:]
        self.assertTrue((len(rc1["items"]), infoc["masters"], self.raw(subsc, "XCLL"), self.keys(subsc, "LTMP"), self.keys(subsc, "XCLR"), self.raw(subsc, "EDID"), top[8:12], (struct.unpack_from("<I", blk, 12)[0], struct.unpack_from("<I", blk, 8)[0]), (struct.unpack_from("<I", subb, 12)[0], struct.unpack_from("<I", subb, 8)[0]))
                        == (1, [SKY, EXTRA], [bytes([7]) * 40], [("extra.esp", 0xA00)], [self.sky_key(0x918), self.sky_key(0x919)], [z("Winner")], b"CELL", (2, 6), (3, 6))
                        and all(self.keys(subsc, tag) == [self.sky_key(val)] for tag, val in (("XCIM", 0x911), ("XCCM", 0x912), ("XLCN", 0x913), ("XCAS", 0x914), ("XEZN", 0x915), ("XCMO", 0x916), ("XILL", 0x917))))
        r_nw, _, _ = self.three([cell_group([(cid, cell(cid, "C", False, **base))])], [cell_group([(cid, cell(cid, "C", False, **dict(base, XCIM=u32(0x911))))])], [cell_group([(cid, cell(cid, "W", False, **base))])], {"a.esp": self.TAGS})
        self.assertEqual(([], "EXTERIOR_CELL_WORLD_UNKNOWN"), (r_nw["items"], r_nw["skipped"][0]["reason"]))
        r_ex, o_ex, v_ex = self.three(*self.exterior((-5, 39), XCIM=u32(0x911)), {"a.esp": {"C.ImageSpace"}})
        p_ex, i_ex, _ = self.written(r_ex, o_ex, v_ex)
        got = self.read_back(p_ex)
        with open(p_ex, "rb") as f:
            tes4 = conflicts.read_tes4(f, p_ex.stat().st_size)
            seen = {k: ch for k, _fid, _raw, ch in cp._walk_plugin(f, tes4["start"], p_ex.stat().st_size, tes4["masters"], p_ex.name, None)}
        self.assertTrue((len(r_ex["items"]), i_ex["records"], self.keys(got[("skyrim.esm", cid, b"CELL")], "XCIM"), ("skyrim.esm", 0x3C, b"WRLD") in got, i_ex["sources"][("skyrim.esm", 0x3C, b"WRLD")]["plugin"], seen[b"CELL"])
                        == (1, 2, [self.sky_key(0x911)], True, "b.esp", [(0, b"WRLD"), (1, struct.pack("<I", 0x3C)), (4, struct.pack("<hh", 1, -1)), (5, struct.pack("<hh", 4, -1))])
                        and all(cp.exterior_labels(g) == tuple(struct.pack("<hh", *x) for x in exp) for g, exp in (((7, 7), ((0, 0), (0, 0))), ((7, 39), ((1, 0), (4, 0))), ((-1, -1), ((-1, -1), (-1, -1))))))
        have = {k: v for k, v in base.items() if k in ("XCLL", "XCIM")}
        r_ins, o_ins, v_ins = self.three([cell_group([(cid, cell(cid, "C", **have))])], [cell_group([(cid, cell(cid, "C", **dict(have, XCCM=u32(0x912))))])], [cell_group([(cid, cell(cid, "W", **have))])], {"a.esp": {"C.Climate"}})
        t_ins = [t for t, _ in self.back(r_ins, o_ins, v_ins, ("skyrim.esm", cid, b"CELL"))]
        r_fam, o_fam, v_fam = self.three(ng(npc(0x810, "N")), ng(npc(0x810, "N", spells=[0x900])), ng(npc(0x810, "N", items=[(0x910, 1)])), {"a.esp": {"Actors.Spells"}})
        t_fam = [t for t, _ in self.back(r_fam, o_fam, v_fam, ("skyrim.esm", 0x810, b"NPC_"))]
        a_flag = record("CELL", cid, [edid("C"), sub("DATA", bytes([0x21, 0])), *[sub(k, v) for k, v in base.items()]])
        self.assertEqual((["EDID", "DATA", "XCLL", "XCCM", "XCIM"], ["EDID", "ACBS", "SPCT", "SPLO", "COCT", "CNTO"], []),
                         (t_ins, t_fam, self.three([cell_group([(cid, cell(cid, "C", **base))])], [cell_group([(cid, a_flag)])], [cell_group([(cid, cell(cid, "C", **base))])], {"a.esp": self.TAGS | {"C.Water"}})[0]["items"]))
class MigrationFingerprintPluginRenewal(T12ConflictPatchEnv, unittest.TestCase):
    def _old_mod(self, owned=True):
        folder, prof = self.mo2 / "mods" / lv.MOD_NAME, self.ctx.profile_dir
        folder.mkdir(parents=True)
        (folder / lv.OUTPUT_NAME).write_bytes(b"old")
        if owned: (folder / lv.RECEIPT_NAME).write_text(json.dumps({"schema": lv.RECEIPT_SCHEMA, "mod": lv.MOD_NAME, "fingerprint": "x", "plugins": [lv.OUTPUT_NAME], "files": {}}), encoding="utf-8")
        for n, row in (("modlist.txt", "+" + lv.MOD_NAME), ("plugins.txt", "*" + lv.OUTPUT_NAME), ("loadorder.txt", lv.OUTPUT_NAME)): (prof / n).write_text((prof / n).read_text(encoding="utf-8") + row + "\n", encoding="utf-8")
        (prof / "modops-leveled-hashes.json").write_text("{}", encoding="utf-8")
        return folder
    def test_migration_fingerprint_partition_and_tags(self):
        sky = [(1, 0x900, 1)]
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        folder, prof, run_patch = self._old_mod(), self.ctx.profile_dir, lambda: mock.patch.object(modops, "BASE_MASTERS", (SKY,))
        with run_patch(): self.assertEqual(("GENERATED", False), (modops.generate_conflict_patch(self.ctx)["status"], folder.exists()))
        snaps = [p for p in self.ctx.backup.iterdir() if p.name.startswith("snapshot-")]
        self.assertTrue(all("Leveled List Merge" not in (prof / n).read_text(encoding="utf-8") and "Conflict Patch" in (prof / n).read_text(encoding="utf-8") for n in ("modlist.txt", "plugins.txt", "loadorder.txt"))
                        and not (prof / "modops-leveled-hashes.json").exists() and len(snaps) == 1 and any(r["root"] == "mods" and r["rel"] == lv.MOD_NAME for r in json.loads((snaps[0] / "manifest.json").read_text(encoding="utf-8"))["records"]) and (self.mo2 / "mods" / cp.MOD_NAME / cp.OUTPUT_NAME).is_file())
        with run_patch(): self.assertEqual("CURRENT", modops.generate_conflict_patch(self.ctx)["status"])
        self.assertTrue(cp.MOD_NAME in conflicts.generator_owners(self.mo2 / "mods")[cp.OUTPUT_NAME.casefold()] and all(cp.part_name(n).casefold() in conflicts.GENERATOR_PLUGIN_NAMES for n in (2, 9, 32)) and conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(prof)) == [])
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=ValueError("boom")): self.assertEqual("FAILED", modops.go_conflict_patch(self.ctx)["status"])
        pt = (prof / "plugins.txt").read_text(encoding="utf-8")
        self.assertTrue(cp.OUTPUT_NAME in pt and ("*" + cp.OUTPUT_NAME) not in pt)
        self.setUp()
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        f2 = self._old_mod(owned=False)
        with run_patch(): modops.generate_conflict_patch(self.ctx)
        self.assertTrue((f2 / lv.OUTPUT_NAME).is_file())
        self.setUp()
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky)
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], visible)
        base, p = cp.fingerprint(order, visible, "m1", True), visible["a.esp"]["path"]
        orig = p.read_bytes()
        self.assertTrue(base == cp.fingerprint(order, visible, "m1", True, cache={}) and base != cp.fingerprint(order, visible, "m2", True) and base != cp.fingerprint(order, visible, "m1", False) and base != cp.fingerprint(order[:-1], visible, "m1", True))
        p.write_bytes(orig.replace(struct.pack("<I", 0x901), struct.pack("<I", 0x903)))
        self.assertNotEqual(base, cp.fingerprint(order, visible, "m1", True))
        p.write_bytes(orig)
        self.mod("Gen", {"ModOps - CHT Fill - X.esp": plugin([])})
        vis = conflicts.plugin_paths(self.mo2, self.game, ["Gen", "ModB", "ModA"])
        self.assertEqual((base, base), (cp.fingerprint(order, visible, "m1", True), cp.fingerprint([*order, "ModOps - CHT Fill - X.esp"], vis, "m1", True)))
        first, old = cp.rules_digest(), bt.TAG_FACTS["Keywords"]["phase1"]
        bt.TAG_FACTS["Keywords"]["phase1"] = "CHANGED"
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: bt.TAG_FACTS["Keywords"]["phase1"] = old
        vis_p = {f"p{i}.esp": {"name": f"P{i}.esp", "path": Path("x")} for i in range(300)}
        items = [("rec", {"rk": (f"p{i}.esp", 0x800, b"ARMO"), "type": "ARMO", "header": bytes(24), "flags": 0, "subs": [("EDID", [b"x\0"])], "applied": [], "notes": [], "winner": "w"}) for i in range(300)]
        parts, dropped = cp.partition(items, [f"P{i}.esp" for i in range(300)], vis_p)
        self.assertEqual(([253, 47], [], "ModOps - Conflict Patch.esp", "ModOps - Conflict Patch 2.esp"), ([len(p) for p in parts], dropped, cp.part_name(1), cp.part_name(2)))
        res, o, v = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900])), {})
        path, info, data = self.written(res, o, v)
        self.assertEqual(0x200, struct.unpack_from("<I", data, 8)[0] & 0x200)
        for bad_info in ({**info, "records": 2}, {**info, "masters": [SKY, EXTRA]}):
            with self.assertRaises(ValueError): cp.validate_plugin(path, bad_info, o, v)
        d2 = bytearray(path.read_bytes())
        d2[d2.index(b"KSIZ") + 6] ^= 0xFF
        path.write_bytes(bytes(d2))
        cp.validate_plugin(path, info, o, v)
        d3 = bytearray(path.read_bytes())
        struct.pack_into("<H", d3, d3.index(b"KWDA") + 4, 7)
        path.write_bytes(bytes(d3))
        with self.assertRaises((ValueError, cp.Skip)): cp.validate_plugin(path, info, o, v)
        ml = bt.Masterlist(bt.parse_yaml("plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"), "sha")
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        vis2 = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        ord2 = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], vis2)
        tagger = cp.Tagger(ord2, vis2, ml, None)
        self.assertEqual(({"Keywords"}, set(), {"FORWARD_TAGGED": 1}), (set(tagger.tags("a.esp")), set(tagger.tags("b.esp")), cp.run(ord2, vis2, set(), tagger.tags)["analysis"]["classes"]))
    def test_renewal_noop_updates_tags_cleanup_and_chain(self):
        import modops_faceforward as ff, modops_translate as tr
        text, sha = ["plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"], ["sha-1"]
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900])))})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        mp = self.ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml"
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(text[0], encoding="utf-8")
        output = self.mo2 / "mods" / cp.MOD_NAME
        def assertRebuilds(expected=True):
            with mock.patch.object(modops, "BASE_MASTERS", (SKY,)), mock.patch.object(bt, "load_masterlist", side_effect=lambda _p, _s: bt.Masterlist(bt.parse_yaml(text[0]), sha[0])), mock.patch.object(cp, "run", wraps=cp.run) as run:
                res = modops.generate_conflict_patch(self.ctx)
            self.assertEqual(1 if expected else 0, run.call_count, res)
            return res
        self.assertEqual("GENERATED", assertRebuilds()["status"])
        again = assertRebuilds(False)
        receipt = json.loads((output / cp.RECEIPT_NAME).read_text(encoding="utf-8"))
        self.assertTrue("age_days" in receipt["masterlist"] and "age_days" in receipt["summary"]["masterlist"] and (again["status"], again["masterlist"]) == ("CURRENT", receipt["masterlist"]))
        self.mod("ModC", {"C.esp": t12_conflict_patch_plugin(ag(armo(0x801, "Other", [0x900])))})
        for mods, pls in ((["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"]), (["ModB", "ModA"], ["A.esp", "B.esp"]), (["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])):
            self.profile(mods, pls), assertRebuilds(), assertRebuilds(False)
        path = self.mo2 / "mods" / "ModB" / "B.esp"
        b_ns = path.stat().st_mtime_ns
        path.write_bytes(path.read_bytes().replace(b"Winner", b"Winnes"))
        if path.stat().st_mtime_ns == b_ns: os.utime(path, ns=(path.stat().st_atime_ns, b_ns + 1_000_000_000))
        assertRebuilds(), assertRebuilds(False)
        path.write_bytes(t12_conflict_patch_plugin(ag(armo(0x800, "Winner2", [0x900, 0x902]))))
        assertRebuilds(), assertRebuilds(False)
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        assertRebuilds(False)
        self.assertEqual(st.st_mtime_ns + 5_000_000_000, json.loads((self.ctx.profile_dir / "modops-conflict-patch-hashes.json").read_text(encoding="utf-8"))[str(path)][1])
        with mock.patch.object(cp, "VERSION", cp.VERSION + 1000): assertRebuilds()
        assertRebuilds(), assertRebuilds(False)
        with mock.patch.object(cp, "load_vmad_fixes", return_value=[{"id": "t", "plugin": "Nope.esp", "type": "NPC_", "object_id": 1, "script": "S", "properties": [{"name": "P", "type": "Object", "target": {"plugin": "Nope.esp", "object_id": 2, "type": "ARMO", "edid": "E"}}]}]):
            assertRebuilds()
        assertRebuilds()
        sha[0] = "sha-2"
        assertRebuilds(), assertRebuilds(False)
        with mock.patch.object(conflicts, "GENERATOR_PLUGIN_NAMES", frozenset(conflicts.GENERATOR_PLUGIN_NAMES | {"b.esp"})):
            assertRebuilds(), assertRebuilds(False)
        assertRebuilds()
        text[0] = "plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n  - name: B.esp\n    tag:\n      - Names\n"
        assertRebuilds(), assertRebuilds(False)
        mods = conflicts.ordered_mods(self.ctx.profile_dir)
        vis, fill = conflicts.plugin_paths(self.mo2, self.game, mods), self.mo2 / "mods" / tr.FILL_MOD
        fill.mkdir(parents=True, exist_ok=True)
        (fill / "ModOps - CHT Fill.esp").write_bytes(b"fill")
        like = {"mods_dir": self.mo2 / "mods", "mods_lowest_first": [*mods, tr.FILL_MOD], "plugin_names": [SKY, "A.esp", "B.esp", "ModOps - CHT Fill.esp", cp.OUTPUT_NAME]}
        chain = lambda: (tr.conflict_patch_inputs(vis, [SKY, "A.esp", "B.esp", cp.OUTPUT_NAME]), ff.fingerprint(like, self.mo2 / "mods")[0])
        ca = chain()
        assertRebuilds(False)
        self.assertEqual(ca, chain())
        (self.mo2 / "mods" / "ModB" / "B.esp").write_bytes(t12_conflict_patch_plugin(ag(armo(0x800, "Winner", [0x900, 0x902]))))
        assertRebuilds()
        cc = chain()
        self.assertTrue(ca[0] != cc[0] and ca[1] != cc[1])
        (output / cp.part_name(2)).write_bytes(b"stale")
        assertRebuilds()
        self.assertFalse((output / cp.part_name(2)).exists())
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin(ag(armo(0x800, "Base", [0x900])))})
        self.assertTrue(assertRebuilds()["status"] == "EMPTY" and not (output / cp.OUTPUT_NAME).exists() and cp.OUTPUT_NAME not in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))
        assertRebuilds(False)
        info = cp.masterlist_pin_info({"commit": "c", "sha256": "s", "pinned": "2026-01-01"}, today=datetime.date(2026, 11, 12))
        self.assertEqual(((315, True), None), ((info["age_days"], info["stale"]), cp.masterlist_pin_info({})["age_days"]))

# P3-T12h: layouts for the types the conflict patch used to skip, localized generator bases, rule (a) on
FID = 0x01000A00

def fp(size, offsets, fid):
    data = bytearray(size)
    for o in offsets: struct.pack_into("<I", data, o, fid)
    return bytes(data)

lenstr = lambda text, width="<H": struct.pack(width, len(text)) + text
vmad = lambda fid, of=2: struct.pack("<hhH", 5, of, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", 1) + lenstr(b"P") + bytes([1, 1]) + (struct.pack("<HhI", 0, -1, fid) if of == 2 else struct.pack("<IhH", fid, -1, 0))
alttex = lambda fid: struct.pack("<II", 1, 3) + b"abc" + struct.pack("<Ii", fid, 0)

def ctda(fid, function=1, kind=0, comp=0, run_on=0, ref=0, size=32):
    d = bytearray(32)
    d[0] = kind
    struct.pack_into("<IHxxIIIII", d, 4, comp, function, fid, 0, run_on, ref, 0)
    return bytes(d[:size])

def body(rtype, fid):
    dest, sounds, effects = [("DEST", bytes(8), 0), ("DSTD", fp(20, (8, 12), fid), 2)], [("YNAM", u32(fid), 1), ("ZNAM", u32(fid), 1)], [("EFID", u32(fid), 1), ("EFIT", bytes(12), 0)]
    return {
        "ACTI": [("VMAD", vmad(fid), 1), ("SNAM", u32(fid), 1), ("KNAM", u32(fid), 1), ("MODS", alttex(fid), 1)] + dest,
        "ALCH": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(4), 0), ("ENIT", fp(20, (8, 16), fid), 2)] + effects + [("CTDA", ctda(fid), 1)] + dest,
        "BOOK": [("DATA", bytes([4, 0, 0, 0]) + u32(fid) + bytes(8), 1), ("INAM", u32(fid), 1)] + sounds + dest,
        "CONT": [("DATA", bytes(5), 0), ("SNAM", u32(fid), 1), ("QNAM", u32(fid), 1)] + dest,
        "COBJ": [("CNAM", u32(fid), 1), ("BNAM", u32(fid), 1), ("CTDA", ctda(fid), 1)],
        "INGR": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(8), 0), ("ENIT", bytes(8), 0)] + effects + dest,
        "LIGH": [("DATA", bytes(48), 0), ("FNAM", bytes(4), 0), ("SNAM", u32(fid), 1), ("LNAM", u32(fid), 1)] + dest,
        "MGEF": [("MDOB", u32(fid), 1), ("DATA", fp(152, (8, 24, 32, 36, 72, 76, 92, 96, 100, 108, 116, 120, 124, 128, 132, 136), fid), 16), ("ESCE", u32(fid), 1), ("SNDD", fp(16, (4, 12), fid), 2)],
        "SCRL": [("MDOB", u32(fid), 1), ("ETYP", u32(fid), 1), ("DATA", bytes(8), 0), ("SPIT", fp(36, (32,), fid), 1)] + sounds + effects + dest,
        "SLGM": [("DATA", bytes(8), 0), ("SOUL", bytes(1), 0), ("SLCP", bytes(1), 0), ("NAM0", u32(fid), 1)] + sounds + dest,
        "WEAP": [("VMAD", vmad(fid), 1), ("EITM", u32(fid), 1), ("EAMT", bytes(2), 0), ("ETYP", u32(fid), 1), ("BIDS", u32(fid), 1), ("BAMT", u32(fid), 1), ("MO3S", alttex(fid), 1),
                 ("INAM", u32(fid), 1), ("WNAM", u32(fid), 1), ("SNAM", u32(fid), 1), ("XNAM", u32(fid), 1), ("NAM7", u32(fid), 1), ("TNAM", u32(fid), 1), ("UNAM", u32(fid), 1),
                 ("NAM9", u32(fid), 1), ("NAM8", u32(fid), 1), ("DATA", bytes(10), 0), ("DNAM", bytes(100), 0), ("CRDT", fp(24, (16,), fid), 1), ("VNAM", bytes(4), 0), ("CNAM", u32(fid), 1)] + sounds + dest,
        "LCTN": [("ACPR", fp(12, (0, 4), fid), 2), ("LCPR", fp(12, (0, 4), fid), 2), ("RCPR", u32(fid), 1), ("ACUN", fp(12, (0, 4, 8), fid), 3), ("LCUN", fp(12, (0, 4, 8), fid), 3),
                 ("RCUN", u32(fid), 1), ("ACSR", fp(16, (0, 4, 8), fid), 3), ("LCSR", fp(16, (0, 4, 8), fid), 3), ("RCSR", u32(fid), 1), ("ACEC", u32(fid) + bytes(8), 1),
                 ("LCEC", u32(fid) + bytes(4), 1), ("RCEC", u32(fid), 1), ("ACID", u32(fid), 1), ("LCID", u32(fid), 1), ("ACEP", fp(12, (0, 4), fid), 2),
                 ("LCEP", fp(12, (0, 4), fid), 2), ("PNAM", u32(fid), 1), ("NAM1", u32(fid), 1), ("FNAM", u32(fid), 1), ("MNAM", u32(fid), 1), ("NAM0", u32(fid), 1),
                 ("RNAM", bytes(4), 0), ("CNAM", bytes(4), 0)],
    }[rtype]

def make(rtype, form_id, name, parts, forward):
    subs = [edid(name)] + [sub(tag, payload) for tag, payload, _n in parts]
    if forward[0] == "obnd": subs.append(sub("OBND", struct.pack("<6h", *forward[1])))
    elif forward[0] == "kwda": subs += [sub("KSIZ", u32(len(forward[1]))), sub("KWDA", u32(*forward[1]))]
    else: subs += [sub("COCT", u32(len(forward[1])))] + [sub("CNTO", u32(item, 1)) for item in forward[1]]
    return record(rtype, form_id, subs)

FORWARD = {"ACTI": ("obnd", ()), "BOOK": ("obnd", ()), "INGR": ("obnd", ()), "LIGH": ("obnd", ()), "SLGM": ("obnd", ()),
           "ALCH": ("kwda", ("Keywords",)), "SCRL": ("kwda", ("Keywords",)), "WEAP": ("kwda", ("Keywords",)),
           "MGEF": ("kwda", ("Keywords",)), "LCTN": ("kwda", ("Keywords",)), "CONT": ("cnto", ("Invent.Add",)), "COBJ": ("cnto", ("Invent.Add",))}

class Layouts(T12ConflictPatchEnv, unittest.TestCase):
    def test_every_new_type_is_forwarded_and_its_formids_are_remapped(self):
        for rtype, (kind, tags) in sorted(FORWARD.items()):
            with self.subTest(rtype=rtype):
                self.setUp()
                base_f = {"obnd": ("obnd", (0,) * 6), "kwda": ("kwda", [0x900]), "cnto": ("cnto", [0x900])}[kind]
                lose_f = {"obnd": ("obnd", (1, 2, 3, 4, 5, 6)), "kwda": ("kwda", [0x900, 0x901]), "cnto": ("cnto", [0x900, 0x901])}[kind]
                win_f, plain, rich = ("cnto", [FID]) if kind == "cnto" else base_f, body(rtype, 0x900), body(rtype, FID)
                res, order, visible = self.three([group_of(rtype, [make(rtype, 0x800, "Base", plain, base_f)])], [group_of(rtype, [make(rtype, 0x800, "Base", plain, lose_f)])],
                                                 [group_of(rtype, [make(rtype, 0x800, "Winner", rich, win_f)])], {"a.esp": set(tags)} if tags else {}, b_masters=(SKY, EXTRA), extra=True)
                self.assertEqual([], res["skipped"], rtype)
                path, info, _ = self.written(res, order, visible)
                self.assertEqual([SKY, EXTRA], info["masters"])
                subs = self.read_back(path)[("skyrim.esm", 0x800, rtype.encode())]
                for tag, _p, count in rich:
                    if count: self.assertEqual([("extra.esp", 0xA00)] * count, self.keys(subs, tag), f"{rtype}.{tag}")
                self.assertEqual([z("Winner")], self.raw(subs, "EDID"))
                if kind == "obnd": self.assertEqual([struct.pack("<6h", 1, 2, 3, 4, 5, 6)], self.raw(subs, "OBND"))
                elif kind == "kwda": self.assertEqual(([self.sky_key(0x900), self.sky_key(0x901)], [u32(2)]), (self.keys(subs, "KWDA"), self.raw(subs, "KSIZ")))
                else: self.assertEqual(([("extra.esp", 0xA00), self.sky_key(0x901)], [u32(2)]), (self.keys(subs, "CNTO"), self.raw(subs, "COCT")))

    def test_insert_position_unsupported_counter_and_deferred_groups(self):
        plain = body("ALCH", 0x900)
        res, order, vis = self.three([group_of("ALCH", [record("ALCH", 0x800, [edid("B")] + [sub(t, p) for t, p, _ in plain])])],
                                     [group_of("ALCH", [make("ALCH", 0x800, "B", plain, ("kwda", [0x900]))])],
                                     [group_of("ALCH", [record("ALCH", 0x800, [edid("W"), sub("OBND", bytes(12)), sub("FULL", z("Name"))] + [sub(t, p) for t, p, _ in plain])])], {"a.esp": {"Keywords"}})
        tags = [t for t, _ in self.read_back(self.written(res, order, vis)[0])[("skyrim.esm", 0x800, b"ALCH")]]
        self.assertTrue(tags.index("FULL") < tags.index("KSIZ") and tags.index("KWDA") < tags.index("DEST"))
        self.setUp()
        ammo = lambda n, w: record("AMMO", 0x800, [edid(n), sub("KSIZ", u32(len(w))), sub("KWDA", u32(*w))])
        self.assertEqual("UNSUPPORTED_TYPE AMMO", self.three([group_of("AMMO", [ammo("B", [0x900])])], [group_of("AMMO", [ammo("B", [0x900, 0x901])])], [group_of("AMMO", [ammo("B", [0x900])])], {})[0]["skipped"][0]["reason"])
        self.setUp()
        ammo_c = lambda n, c: record("AMMO", 0x800, [edid(n), sub("KSIZ", u32(c)), sub("KWDA", u32(0x900))])
        r_c, _, _ = self.three([group_of("AMMO", [ammo_c("B", 1)])], [group_of("AMMO", [ammo_c("B", 2)])], [group_of("AMMO", [ammo_c("B", 1)])], {})
        rep = RP.build_report(r_c)
        self.assertEqual(("NO_WHITELISTED_GROUP:AMMO", "KEPT", 0, 1, {"NO_WHITELISTED_GROUP:AMMO": 1}, 0), (r_c["skipped"][0]["reason"], r_c["skipped"][0]["class"], rep["classification"]["unclassified"], rep["classification"]["skipped"], rep["skips"]["by_reason"], rep["skips"]["unsupported_type_total"]))
        self.setUp()
        base, loser = [x for x in plain if x[0] != "DATA"] + [("DATA", struct.pack("<IfH", 10, 1.0, 5), 0)], [x for x in plain if x[0] != "DATA"] + [("DATA", struct.pack("<IfH", 99, 1.0, 5), 0)]
        r_d, _, _ = self.three([group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])], [group_of("WEAP", [make("WEAP", 0x800, "B", loser, ("obnd", (0,) * 6))])], [group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])], {"a.esp": {"Stats"}})
        self.assertEqual(([], []), (r_d["items"], r_d["skipped"]))

class SubrecordKinds(unittest.TestCase):
    MASTERS = [SKY, EXTRA]
    decode = lambda self, rtype, tag, payload, **kw: cp.decode_sub(rtype, tag, payload, self.MASTERS, "P.esp", **kw)
    keys = lambda self, parts: [p.key for p in parts if isinstance(p, cp.F)]
    def test_vmad_ctda_alttex_book_crdt_lstring_and_orders(self):
        self.assertEqual(([("extra.esp", 0xA00)], [("extra.esp", 0xA00)]), (self.keys(self.decode("NPC_", "VMAD", vmad(FID))), self.keys(self.decode("NPC_", "VMAD", vmad(FID, 1)))))
        for of in (1, 2): self.assertEqual(vmad(FID, of), cp.encode_parts(self.decode("ARMO", "VMAD", vmad(FID, of)), lambda k: (1 << 24 | k[1]) if k[0] == "extra.esp" else k[1]))
        props = [(2, lenstr(b"text")), (3, struct.pack("<i", 7)), (4, struct.pack("<f", 1.5)), (5, b"\1"), (11, struct.pack("<I", 2) + struct.pack("<HhI", 0, -1, FID) * 2),
                 (12, struct.pack("<I", 1) + lenstr(b"x")), (13, struct.pack("<I", 2) + bytes(8)), (14, struct.pack("<I", 1) + bytes(4)), (15, struct.pack("<I", 3) + bytes(3)), (0, b"")]
        pl = struct.pack("<hhH", 5, 2, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", len(props)) + b"".join(lenstr(b"p") + bytes([k, 1]) + v for k, v in props)
        self.assertEqual([("extra.esp", 0xA00)] * 2, self.keys(self.decode("CONT", "VMAD", pl)))
        for bad in (vmad(FID) + b"\0", vmad(FID)[:-1], struct.pack("<hhH", 5, 3, 0)):
            with self.assertRaises(cp.Skip): self.decode("NPC_", "VMAD", bad)
        self.assertEqual(("rn", [("extra.esp", 0xA00)], [], [], [("extra.esp", 0xA00)] * 3, [("extra.esp", 0xA00)]),
                         (cp.CTDA_FUNCTIONS[1], self.keys(self.decode("COBJ", "CTDA", ctda(FID))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x02))),
                          self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x08))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, size=28)))))
        cpay = ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID)
        self.assertEqual(cpay, cp.encode_parts(self.decode("MGEF", "CTDA", cpay), lambda k: 0x01000A00))
        for bad_c in (ctda(FID, function=9999), ctda(FID)[:30]):
            with self.assertRaises(cp.Skip): self.decode("COBJ", "CTDA", bad_c)
        base_v = bytearray(ctda(0, function=next(i for i, c in cp.CTDA_FUNCTIONS.items() if "v" in c)))
        struct.pack_into("<Ii", base_v, 16, FID, 0)
        struct.pack_into("<i", base_v, 12, 0)
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("COBJ", "CTDA", bytes(base_v))))
        struct.pack_into("<i", base_v, 12, 5)
        self.assertEqual([], self.keys(self.decode("COBJ", "CTDA", bytes(base_v))))
        flags = lambda v: bytes([v, 0, 0, 0]) + u32(FID) + bytes(8)
        self.assertEqual(([("extra.esp", 0xA00)], [("extra.esp", 0xA00)], [], [("extra.esp", 0xA00)], [("extra.esp", 0xA00)]),
                         (self.keys(self.decode("WEAP", "MO3S", alttex(FID))), self.keys(self.decode("BOOK", "DATA", flags(4))), self.keys(self.decode("BOOK", "DATA", flags(1))), self.keys(self.decode("WEAP", "CRDT", fp(24, (16,), FID))), self.keys(self.decode("WEAP", "CRDT", fp(16, (12,), FID)))))
        for rt, tg, pay in (("WEAP", "MO3S", alttex(FID) + b"\0"), ("WEAP", "CRDT", bytes(20))):
            with self.assertRaises(cp.Skip): self.decode(rt, tg, pay)
        seen = []
        self.assertEqual(([b"Name\0"], [b"Text\0"], [("WEAP", "FULL", u32(5))]), (self.decode("WEAP", "FULL", b"Name\0"), self.decode("WEAP", "FULL", u32(5), strings=lambda r, t, p: seen.append((r, t, p)) or b"Text\0"), seen))
        for rt in FORWARD: self.assertEqual([], [t for t in cp.LAYOUT[rt] if t not in cp.ORDER[rt]], rt)

class Localized(T12ConflictPatchEnv, unittest.TestCase):
    armo_loc = lambda self, n, ids: plugin_bytes([group_of("ARMO", [armo(0x800, n, [0x900], [sub("FULL", u32(ids[0])), sub("DESC", u32(ids[1]))])])], masters=[SKY], localized=True)
    tables = lambda self, full=((1, "Iron Name"),), desc=((2, "Long text"),): {"Strings/B_english.STRINGS": strings_file(list(full)), "Strings/B_english.DLSTRINGS": strings_file(list(desc), "dlstrings")}
    def setup_world(self, winner_files):
        self.game_plugin(SKY, t12_conflict_patch_plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": t12_conflict_patch_plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", winner_files)
    def test_localized_winner_empty_id_missing_and_generator_base(self):
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables()})
        res, order, vis = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([], res["skipped"])
        p1, _, _ = self.written(res, order, vis)
        self.assertFalse(cp.scan_plugin(p1, p1.name)["flags"] & 0x80)
        s1 = self.read_back(p1)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(([z("Iron Name")], [z("Long text")], [self.sky_key(0x900), self.sky_key(0x901)]), (self.raw(s1, "FULL"), self.raw(s1, "DESC"), self.keys(s1, "KWDA")))
        self.setup_world({"B.esp": self.armo_loc("Winner", (0, 2)), **self.tables()})
        r2, o2, v2 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([b"\0"], self.raw(self.read_back(self.written(r2, o2, v2)[0])[("skyrim.esm", 0x800, b"ARMO")], "FULL"))
        self.setUp()
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2))})
        self.assertEqual("LOCALIZED_STRINGS_NOT_FOUND", self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})[0]["skipped"][0]["reason"])
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables(full=((7, "Other"),))})
        self.assertEqual("LOCALIZED_STRING_MISSING ARMO.FULL", self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})[0]["skipped"][0]["reason"])
        self.setUp()
        self.setup_world({"B.esp": t12_conflict_patch_plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.mod("ModG", {"Gen.esp": plugin_bytes([group_of("ARMO", [armo(0x800, "Gen", [0x900], [sub("FULL", u32(3))])])], masters=[SKY], localized=True), "Strings/Gen_english.STRINGS": strings_file([(3, "Generated Name")])})
        rg, og, vg = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        sg = self.read_back(self.written(rg, og, vg)[0])[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(([], [z("Generated Name")], [self.sky_key(0x900), self.sky_key(0x901)]), (rg["skipped"], self.raw(sg, "FULL"), self.keys(sg, "KWDA")))
    def test_english_fallback_and_fingerprint(self):
        folder = self.mo2 / "mods" / "ModB"
        (folder / "Strings").mkdir(parents=True)
        pp = folder / "B.esp"
        pp.write_bytes(b"")
        (folder / "Strings" / "B_chinese.STRINGS").write_bytes(strings_file([(1, "Chinese")]))
        self.assertEqual(b"Chinese", cp.StringTables(pp).table("strings")[1])
        (folder / "Strings" / "B_english.STRINGS").write_bytes(strings_file([(1, "English")]))
        self.assertEqual(b"English", cp.StringTables(pp).table("strings")[1])
        with self.assertRaises(cp.Skip): cp.StringTables(pp).table("ilstrings")
        self.setUp()
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables()})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        vis = conflicts.plugin_paths(self.mo2, self.game, ["ModB", "ModA"])
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], vis)
        before = cp.fingerprint(order, vis, "m", True)
        (self.mo2 / "mods" / "ModB" / "Strings" / "B_english.STRINGS").write_bytes(strings_file([(1, "Iron Nome")]))
        self.assertNotEqual(before, cp.fingerprint(order, vis, "m", True))

class LeveledRuleA(T12ConflictPatchEnv, unittest.TestCase):
    lvl = staticmethod(lambda form_id, entries, lvlf=1, llct=None, edid_text="L", chance=0: record("LVLI", form_id, [edid(edid_text), sub("LVLD", bytes([chance])), sub("LVLF", bytes([lvlf])), sub("LLCT", bytes([len(entries) if llct is None else llct]))] + [lvlo(*e) for e in entries]))
    def run_case(self, game, loser, winner):
        self.game_plugin(SKY, plugin_bytes([group_of("LVLI", [game])], masters=()))
        self.mod("ModA", {"A.esp": plugin_bytes([group_of("LVLI", [loser])], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin_bytes([group_of("LVLI", [winner])], masters=[SKY])})
        res, order, vis = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        data, info = cp.build_plugin(res["parts"][0], order, vis, 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, vis, cp.type_lookup(res["analysis"]["meta"]), res["analysis"]["meta"])
        return res, lv.read_lists(path)["lists"][("skyrim.esm", 0x800)]
    def test_leveled_rule_a_and_unsupported_group(self):
        sky1, sky2 = [(1, 0x900, 1)], [(1, 0x900, 1), (5, 0x901, 1)]
        r1, rec1 = self.run_case(self.lvl(0x800, sky1, lvlf=0), self.lvl(0x800, sky1, lvlf=3), self.lvl(0x800, sky1, lvlf=0, edid_text="Winner"))
        rep1 = RP.build_report(r1)["classification"]
        self.assertEqual((b"\3", b"Winner\0", 0, 0, True, 1), (next(p for t, p in rec1["subs"] if t == b"LVLF"), next(p for t, p in rec1["subs"] if t == b"EDID"), rep1["dropped_by_build"], rep1["unclassified"], rep1["ok"], r1["leveled"]["records"]))
        self.setUp()
        r2, rec2 = self.run_case(self.lvl(0x800, sky2), self.lvl(0x800, [(3, 0x900, 1), (5, 0x901, 1)]), self.lvl(0x800, sky2))
        self.assertEqual(([3, 5], 2, 1), ([e[1] for e in rec2["entries"]], len(rec2["entries"]), r2["leveled"]["tag_driven_records"]))
        self.setUp()
        r3, rec3 = self.run_case(self.lvl(0x800, sky2), self.lvl(0x800, sky2, llct=9), self.lvl(0x800, sky2))
        self.assertEqual((sky2, 0, 0), ([(e[1], e[0][1], e[2]) for e in rec3["entries"]], RP.build_report(r3)["classification"]["dropped_by_build"], r3["leveled"]["tag_driven_records"]))
        self.setUp()
        _, rec4 = self.run_case(self.lvl(0x800, sky1), record("LVLI", 0x800, [edid("L"), sub("LVLD", bytes(1)), sub("LLCT", bytes([1])), lvlo(1, 0x900, 1)]), self.lvl(0x800, sky1))
        self.assertNotIn(b"LVLF", [t for t, _ in rec4["subs"]])
        with self.assertRaises(cp.Skip): cp._lvl_apply_forward_a({"entries": []}, {"subs": []}, [{"sub": "COCT", "loser": "a", "reason": "SINGLE_LOSER"}, {"sub": "XYZ", "loser": "a", "reason": "SINGLE_LOSER"}], lambda pk: {}, {"a": 0}, None, [])

class Versioning(unittest.TestCase):
    def test_version_and_digest_cover_the_new_tables(self):
        self.assertGreaterEqual(cp.VERSION, 2)
        first = cp.rules_digest()
        cp.CTDA_FUNCTIONS[1] = "nn"
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.CTDA_FUNCTIONS[1] = "rn"
        self.assertEqual(first, cp.rules_digest())
        old, cp.LAYOUT["WEAP"]["CRDT"] = cp.LAYOUT["WEAP"]["CRDT"], ("raw", None)
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.LAYOUT["WEAP"]["CRDT"] = old

# P3-T12b-5: final winner and fill order of the conflict patch.
PATCH_MOD, PATCH_PLUGIN = "ModOps - Conflict Patch", "ModOps - Conflict Patch.esp"
weap = lambda form_id, text: record("WEAP", form_id, [sub("EDID", z(f"Id{form_id & 0xffffff:X}")), sub("FULL", z(text))])
t12_final_winner_plugin = lambda *records, masters=(): plugin_bytes([group("WEAP", b"".join(records))], masters=masters)

class ConflictPatchFinalWinnerTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        (self.root / "config").mkdir(parents=True)
        (self.root / "config/cht-dictionary.json").write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False), encoding="utf-8")
        p = mock.patch.object(modops, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        self.ctx.profile_dir.mkdir()
        self.output = self.mo2 / "mods" / tr.FILL_MOD
        self.write("A", "A.esp", t12_final_winner_plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword")))
        self.write("B", "B.esp", t12_final_winner_plugin(weap(0x800, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        modops.write_json(self.mo2 / "mods" / PATCH_MOD / ".modops-generate.json", {"schema": "modops.conflict-patch-receipt.v1", "mod": PATCH_MOD})
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
    def profile(self, mods, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(mods, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")
    def write(self, mod, name, data):
        (self.mo2 / "mods" / mod).mkdir(exist_ok=True)
        (self.mo2 / "mods" / mod / name).write_bytes(data)
    def texts(self, path):
        return {(t[1], t[3]): t[5].rstrip(b"\0").decode() for t in tr.read_plugin_text(Path(path))["texts"]}
    def fills(self, dictionary=None, scan=None):
        return tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"} if dictionary is None else dictionary,
                                 self.base / "out" / tr.FILL_NAME, scan=scan or tr.scan_profile(self.ctx))

    def test_skip_set_fill_order_and_fingerprints(self):
        built = self.fills()
        by_src = {r["source"]: self.texts(r["path"]) for r in built["files"]}
        self.assertEqual(({(0x801, "FULL"): "鋼劍"}, {(0x800, "FULL"): "鐵劍"}, {(0x800, "FULL"): "鋼劍"}, {("a.esp", 0x800)}),
                         (by_src["A.esp"], by_src[PATCH_PLUGIN], by_src["B.esp"], tr.scan_profile(self.ctx).patch_skip))
        scan = tr.scan_profile(self.ctx)
        scan.refill_gaps = [{**next(g for g in scan.gaps if g["plugin"] == PATCH_PLUGIN), "plugin": "A.esp", "parsed": next(i for i, p in enumerate(scan.parsed) if p["name"] == "A.esp")}]
        b_ref = self.fills(scan=scan)
        bs_ref = {r["source"]: self.texts(r["path"]) for r in b_ref["files"]}
        self.assertTrue((0x800, "FULL") not in bs_ref["A.esp"] and b_ref["skipped"]["conflict_patch_wins"] == 1 and bs_ref[PATCH_PLUGIN] == {(0x800, "FULL"): "鐵劍"})
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        by_no = {r["source"]: self.texts(r["path"]) for r in self.fills()["files"]}
        self.assertTrue(by_no["A.esp"] == {(0x800, "FULL"): "鐵劍", (0x801, "FULL"): "鋼劍"} and PATCH_PLUGIN not in by_no)
        self.write("Late", "Late.esp", t12_final_winner_plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile(f"+Late\n+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Late.esp\n")
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)
        self.write("Z", "Z.esp", t12_final_winner_plugin(weap(0x900, "Iron Sword")))
        self.profile(f"+Z\n+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Z.esp\n")
        self.assertEqual(["A.esp", "B.esp", "Z.esp", PATCH_PLUGIN], [r["source"] for r in self.fills()["files"]])
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        first = modops.generate_cht_fill(self.ctx)
        rows = [r.lstrip("*") for r in (self.ctx.profile_dir / "plugins.txt").read_text().splitlines()]
        rec = modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"]
        self.assertEqual((PATCH_PLUGIN, "ModOps - CHT Fill - ModOps - Conflict Patch.esp", [PATCH_PLUGIN], 1, True),
                         (tr.plugin_header(self.output / first["plugins"][-1])["masters"][-1], first["plugins"][-1], [n for n, _ in rec["plugins"]], rec["records"], modops.generate_cht_fill(self.ctx)["cached"]))
        self.assertTrue(rows.index(PATCH_PLUGIN) < rows.index(first["plugins"][0]) and rows[-len(first["plugins"]):] == first["plugins"])
        self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword"), masters=["A.esp"]))
        sec = modops.generate_cht_fill(self.ctx)
        chg = modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"]
        self.assertTrue(not sec["cached"] and chg["records"] == 2 and rec["skip_sha256"] != chg["skip_sha256"] and rec["plugins"] != chg["plugins"]
                        and sec["plugins"] == ["ModOps - CHT Fill - B.esp", "ModOps - CHT Fill - ModOps - Conflict Patch.esp"] and first["plugins"] != sec["plugins"])
        self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Swore"), masters=["A.esp"]))
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        self.assertEqual({"plugins": [], "records": 0, "skip_sha256": tr.conflict_patch_digest(set())}, modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"])
        self.write("A", "A.esp", t12_final_winner_plugin(weap(0x800, "Zorkblade of Quux"), weap(0x801, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Zorkblade of Quux"), masters=["A.esp"]))
        self.write("ATr", "A.esp", t12_final_winner_plugin(weap(0x800, "佐克刃之奎"), weap(0x801, "鋼劍")))
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n+ATr\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        self.assertEqual({(0x800, "FULL"): "佐克刃之奎"}, {r["source"]: self.texts(r["path"]) for r in self.fills(dictionary={})["files"]}.get(PATCH_PLUGIN))
        self.write(PATCH_MOD, ".modops-generate.json", b"{}")
        self.write("Someone's mod", PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile("+Someone's mod\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)
        rows_fn = lambda fn: [r.lstrip("*") for r in (self.ctx.profile_dir / fn).read_text().splitlines()]
        for initial, expected in ((["A.esp", "B.esp", "ModOps - CHT Fill - A.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN], ["A.esp", "B.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN]),
                                  (["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN], ["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp", PATCH_PLUGIN, "ModOps - CHT Fill - B.esp", ff.PLUGIN]),
                                  (["A.esp", "B.esp"], ["A.esp", "B.esp", PATCH_PLUGIN]), (["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"], ["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"])):
            self.profile("+B\n+A\n", "".join(f"*{n}\n" for n in initial))
            modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
            self.assertEqual((expected, expected), (rows_fn("plugins.txt"), rows_fn("loadorder.txt")))
        mods = self.mo2 / "mods"
        for names in (["A.esp", "ModOps - CHT Fill - A.esp", PATCH_PLUGIN], ["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"]):
            self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
            like = {"plugin_names": names, "mods_lowest_first": ["A", PATCH_MOD], "game_data": None}
            before, _ = ff.fingerprint(like, mods)
            self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(0x800, "Iron Sword"), weap(0x801, "More"), masters=["A.esp"]))
            self.assertNotEqual(before, ff.fingerprint(like, mods)[0])
        like_np = {"plugin_names": ["A.esp", "ModOps - CHT Fill - A.esp", "Late.esp"], "mods_lowest_first": ["A", "Late"], "game_data": None}
        b_np, _ = ff.fingerprint(like_np, mods)
        self.write("Late", "Late.esp", t12_final_winner_plugin(weap(0x900, "x")))
        self.assertEqual(b_np, ff.fingerprint(like_np, mods)[0])

    def test_patch_won_parent_borrowed_not_reasserted(self):
        u32 = lambda n: struct.pack("<I", n)
        world, cell = record("WRLD", 0x800, [sub("FULL", z("World"))]), record("CELL", 0x801, [sub("FULL", z("Room"))])
        self.write("A", "A.esp", plugin_bytes([group("WRLD", world + group(u32(0x800), cell, 1))]))
        self.write("X", "X.esp", plugin_bytes([group("WRLD", world + group(u32(0x800), cell + group(u32(0x801), group(u32(0x801), record("REFR", 0x01000803, [sub("FULL", z("Marker"))]), 8), 6), 1))], masters=["A.esp"]))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin_bytes([group("WRLD", world)], masters=["A.esp"]))
        modops.write_json(self.mo2 / "mods" / PATCH_MOD / ".modops-generate.json", {"schema": "modops.conflict-patch-receipt.v1", "mod": PATCH_MOD})
        self.profile(f"+{PATCH_MOD}\n+X\n+A\n", f"*A.esp\n*X.esp\n*{PATCH_PLUGIN}\n")
        def kinds(p):
            with open(p, "rb") as f:
                sz = p.stat().st_size
                return {(k.decode(), fid & 0xffffff) for _p, k, _f, fid, _e, _d in iter_records(f, sz, read_tes4(f, sz)["start"]) if fid}
        def run(dictionary):
            built = self.fills(dictionary=dictionary)
            after = tr.scan_profile(self.ctx, extra=[(Path(r["path"]).name, r["path"]) for r in built["files"]])
            return built, {r["source"]: Path(r["path"]) for r in built["files"]}, Path(after.record_winners[("a.esp", 0x800)]).name
        # An untranslated patch-won parent is borrowed verbatim by X's fill and never re-emitted unchanged by the patch fill.
        built, by_src, winner = run({"Marker": "標記"})
        self.assertEqual((["X.esp"], True, tr.FILL_NAME), ([r["source"] for r in built["files"]], ("WRLD", 0x800) in kinds(by_src["X.esp"]), winner))
        built, by_src, winner = run({"Marker": "標記", "World": "世界"})
        self.assertEqual((["X.esp", PATCH_PLUGIN], {("WRLD", 0x800)}, by_src[PATCH_PLUGIN].name, "世界"),
                         ([r["source"] for r in built["files"]], kinds(by_src[PATCH_PLUGIN]), winner, self.texts(by_src["X.esp"]).get((0x800, "FULL"))))
        self.write("X", "X.esp", t12_final_winner_plugin(weap(0x900, "Marker")))
        self.assertEqual(["X.esp"], [r["source"] for r in self.fills(dictionary={"Marker": "標記"})["files"]])

    def test_conflict_patch_rows_preserves_modlist_position_and_state(self):
        mods = lambda: (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        plugs = lambda fn: (self.ctx.profile_dir / fn).read_text(encoding="utf-8").splitlines()
        for initial, expected, plugins in (
            (["# header", "+A", f"+{PATCH_MOD}", "+B"], ["# header", "+A", f"+{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"-{PATCH_MOD}", "+B"], ["# header", "+A", f"-{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"+{PATCH_MOD}", "+B", f"-{PATCH_MOD}"], ["# header", "+A", f"+{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# comment", "+A", "+B"], ["# comment", f"+{PATCH_MOD}", "+A", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"+{PATCH_MOD}", "+B"], ["# header", "+A", "+B"], []),
        ):
            self.profile("\n".join(initial) + "\n", f"*A.esp\n*{PATCH_PLUGIN}\n")
            modops._conflict_patch_rows(self.ctx, plugins)
            self.assertEqual(expected, mods())
            if plugins and f"+{PATCH_MOD}" in expected:
                self.assertIn(f"*{PATCH_PLUGIN}", plugs("plugins.txt"))
                self.assertIn(PATCH_PLUGIN, plugs("loadorder.txt"))
            else:
                self.assertFalse(any(PATCH_PLUGIN in r for r in plugs("plugins.txt") + plugs("loadorder.txt")))

# P3-T12b-0: pure conflict rules (modops_conflict_rules) and masterlist cleaning readers.
POS, HOLDERS = {"base": 0, "a": 1, "b": 2, "c": 3, "d": 4}, ["base", "a", "b", "c", "d"]
masters = lambda **kw: {k: frozenset(v) for k, v in kw.items()}

class BaseDefinition(unittest.TestCase):
    def test_base_and_untagged_kind(self):
        m = masters(a={"base"}, b={"base", "a"}, c={"base"}, d={"base", "a", "c"})
        self.assertEqual(("c", "a", "base", "a", "base"),
                         (R.base_plugin("d", HOLDERS, m, POS), R.base_plugin("b", HOLDERS, m, POS), R.base_plugin("c", HOLDERS, m, POS),
                          R.base_plugin("c", HOLDERS, masters(c={"base", "a", "d"}), POS), R.base_plugin("c", HOLDERS, masters(c=set()), POS)))
        for a, b, kw, exp in (((1,), (1,), {}, "A"), ((2,), (1,), {}, "B"), (None, None, {}, "A"), (None, (1,), {}, "B"), (1, 2, {"equal": lambda x, y: True}, "A")):
            self.assertEqual(exp, R.untagged_kind(a, b, **kw))

class RuleA(unittest.TestCase):
    def test_resolve_a_cases(self):
        for name, losers, m, loser, skipped, reason, logged, sup in (
            ("winner_masters", ["b"], masters(d={"base", "b"}), None, ("b",), "WINNER_MASTERS_ALL", False, ()),
            ("skipped_no_block", ["a", "b"], masters(d={"base", "b"}), "a", ("b",), "SINGLE_LOSER", False, ()),
            ("last_logged", ["b", "c"], masters(d={"base"}, b={"base"}, c={"base"}), "c", (), "UNRELATED_LAST_IN_LOAD_ORDER", True, ("b",)),
            ("mastering_loser", ["b", "c"], masters(d={"base"}, c={"base", "b"}), "c", (), "MASTERING_LOSER_WINS", False, ("b",)),
        ):
            with self.subTest(name=name):
                res = R.resolve_a("d", losers, m, POS)
                self.assertEqual((loser, skipped, reason, logged, sup), (res.loser, res.skipped, res.reason, res.logged, res.superseded))
        res2 = R.resolve_a("d", ["a", "b", "c"], masters(d={"base"}, b={"base", "a"}), POS)
        self.assertEqual(("c", True, {"a", "b"}), (res2.loser, res2.logged, set(res2.superseded)))
    def test_rule_a_same_value_candidates_are_not_logged(self):
        m = masters(d={"base"}, b={"base"}, c={"base"})
        res = R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "v"})
        self.assertTrue((res.loser, res.logged) == ("c", False) and R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "w"}).logged)

class GroupClassification(unittest.TestCase):
    ROW_TAG, ROW_PLAIN = {"tagged": True, "tag_whitelisted": True}, {"tagged": False, "pure_add": False}
    def classify(self, sub, kind, rows, m=None, rtype="NPC_", **kw):
        return R.classify_group(rtype, sub, "d", kind, rows, m or masters(d={"base"}), POS, **kw)
    def test_classification_rules(self):
        row = {"tagged": False, "pure_add": True}
        out = self.classify("KWDA", "A", {"b": dict(self.ROW_PLAIN), "c": dict(self.ROW_PLAIN)}, masters(d={"base"}), rtype="ARMO")
        self.assertEqual(((R.KEPT, "WINNER_MASTERS_LOSER"), (R.FORWARD_TAGGED, "TAG"), (R.NEEDS_PATCH, "TAG_GROUP_DEFERRED"),
                          (R.FORWARD_A, "UNRELATED_LAST_IN_LOAD_ORDER"), (R.KEPT, "SUPERSEDED_BY_OTHER_LOSER"),
                          (R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED"), (R.FORWARD_A, "B_PURE_ADDITION"),
                          (R.NEEDS_PATCH, "B_BOTH_CHANGED"), (R.NEEDS_PATCH, "B_BOTH_CHANGED"), (R.NEEDS_PATCH, "VMAD_REPORT_ONLY")),
                         (self.classify("KWDA", "A", {"b": dict(self.ROW_TAG)}, masters(d={"base", "b"}), rtype="ARMO")["b"],
                          self.classify("KWDA", "B", {"b": dict(self.ROW_TAG)}, rtype="ARMO")["b"],
                          self.classify("DNAM", "B", {"b": {"tagged": True, "tag_whitelisted": False}})["b"],
                          out["c"], out["b"], self.classify("DNAM", "A", {"b": dict(self.ROW_PLAIN)})["b"],
                          self.classify("KWDA", "B", {"b": row}, rtype="ARMO")["b"],
                          self.classify("DATA", "B", {"b": row}, rtype="ARMO", group_whitelisted=True)["b"],
                          self.classify("KWDA", "B", {"b": dict(self.ROW_PLAIN)}, rtype="ARMO")["b"],
                          self.classify("VMAD", "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)["b"]))
        for sub in ("FULL", "DESC"):
            self.assertEqual((R.KEPT, "NAMES_TEXT_WITHOUT_TAG"), self.classify(sub, "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)["b"])
    def test_whitelist_and_partial_tag_invariants(self):
        for rtype, sub, exp in (("ARMO", "KWDA", True), ("CELL", "XCLR", True), ("CELL", "XCCM", True), ("CELL", "XCLL", True), ("CELL", "LTMP", True),
                                ("CELL", "DATA", False), ("CELL", "XCLW", False), ("CELL", "XCWT", False), ("NPC_", "DNAM", False), ("NPC_", "~FLAGS", False)):
            self.assertEqual(exp, R.whitelisted(rtype, sub), (rtype, sub))
        self.assertTrue(not R.whitelisted("CELL", "XCCM", ["Keywords"]) and "C.Water" not in R.WHITELIST_TAGS and "C.Light" in R.WHITELIST_TAGS)
        for tag in R.WHITELIST_TAGS:
            self.assertIn(bt.TAG_FACTS[tag]["phase1"], ("SAFE", "SAFE_IF"), tag)
            if bt.TAG_FACTS[tag]["partial_subrecord"]:
                whole = R.PARTIAL_TAG_WHOLE_SUBRECORDS[tag]
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for rtype in types:
                        for sub in subs: self.assertEqual(sub in whole, R.whitelisted(rtype, sub, [tag]), (tag, rtype, sub))
        allowed, seen = {("CELL", n) for names in R.PARTIAL_TAG_WHOLE_SUBRECORDS.values() for n in names}, 0
        for tag, rows in bt.TAG_COVERAGE.items():
            if not bt.TAG_FACTS[tag]["partial_subrecord"]: continue
            for types, subs in rows:
                self.assertTrue(types is not None and subs is not None, tag)
                for rtype in types:
                    for sub in subs:
                        seen += 1
                        self.assertEqual((rtype, sub) in allowed, R.whitelisted(rtype, sub), (tag, rtype, sub))
        self.assertGreater(seen, 100)
    def test_deletion_pure_addition_and_record_class(self):
        pos, m1, m2 = {"base": 0, "a": 1, "b": 2}, masters(b={"base"}, a={"base"}), masters(b={"base", "a"})
        self.assertEqual(("FINAL", ("MASKED_REORDERABLE", ["a"]), "MASKED_STABLE", "NONE", R.FORWARD_A, R.FORWARD_TAGGED, R.NEEDS_PATCH, R.KEPT),
                         (R.deletion_status([("base", False), ("a", True), ("b", True)], m1, pos)[0],
                          R.deletion_status([("base", False), ("a", True), ("b", False)], m1, pos),
                          R.deletion_status([("base", False), ("a", True), ("b", False)], m2, pos)[0],
                          R.deletion_status([("base", False), ("b", False)], m2, pos)[0],
                          R.record_class([R.KEPT, R.FORWARD_A]), R.record_class([R.FORWARD_A, R.FORWARD_TAGGED]),
                          R.record_class([R.KEPT, R.NEEDS_PATCH, R.FORWARD_TAGGED]), R.record_class([])))
        self.assertTrue(R.pure_addition({1, 2}, {1}, {1}) and not R.pure_addition({1, 2}, {1}, {1, 2}) and not R.pure_addition({2}, {1}, {1}) and not R.pure_addition({1}, {1}, {1}))

class CleaningReaders(unittest.TestCase):
    YAML = ("prelude:\n  common:\n    - &quickClean\n      util: '[SSEEdit](https://example.invalid/164)'\n"
            "plugins:\n  - name: 'Dirty.esp'\n    dirty:\n      - <<: *quickClean\n        crc: 0x0000ABCD\n        itm: 5\n        udr: 2\n        nav: 1\n"
            "      - {crc: 0xDEADBEEF, util: 'other'}\n    clean:\n      - {crc: 0x00001234, util: 'SSEEdit v4.1'}\n"
            "  - name: 'cc[a-z]{3}sse\\d{3}-.+\\.esl'\n    clean:\n      - crc: 0x0000ABCD\n")
    def test_cleaning_entries_status_and_crc(self):
        ml = bt.Masterlist(bt.parse_yaml(self.YAML))
        info = bt.cleaning_entries(ml, "dirty.esp")
        self.assertEqual(([0xABCD, 0xDEADBEEF], (5, 2, 1, 0), [0x1234], [0xABCD], 255, 0xABCD1234, None),
                         ([r["crc"] for r in info["dirty"]], (info["dirty"][0]["itm"], info["dirty"][0]["udr"], info["dirty"][0]["nav"], info["dirty"][1]["itm"]),
                          [r["crc"] for r in info["clean"]], [r["crc"] for r in bt.cleaning_entries(ml, "ccabcsse001-thing.esl")["clean"]],
                          bt._crc_value("0x00FF"), bt._crc_value("ABCD1234"), bt._crc_value("zz")))
        self.assertIn("SSEEdit", info["dirty"][0]["util"])
        for plug, crc, exp in (("Dirty.esp", 0xABCD, "dirty"), ("Dirty.esp", 0x1234, "clean"), ("Dirty.esp", 0x1, "unknown"), ("Other.esp", 0xABCD, "unknown")):
            self.assertEqual(exp, bt.cleaning_status(ml, plug, crc)[0])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.bin"
            p.write_bytes(b"hello world" * 1000)
            self.assertEqual(zlib.crc32(b"hello world" * 1000) & 0xFFFFFFFF, bt.file_crc32(p))

# P3-T12e: the residual conflict report (modops_conflict_report) on synthetic analysis results.
rec = lambda label, rtype, cls, reasons=(), forwards=0, winner="Winner.esp": {"label": label, "type": rtype, "class": cls, "forwards": forwards, "winner": winner, "reasons": [list(r) for r in reasons]}
written_rec = lambda label, rtype: ("rec", {"type": rtype, "rk": (label.split(" ", 1)[1].split(":")[0], int(label.split(":", 1)[1], 16), rtype.encode())})

def result(records, *, classes=None, errors=(), conflict_records=None, parts=(), items=None, skipped=(), skip_reasons=None, group_notes=(), no_change=()):
    if classes is None:
        classes = {}
        for r in records: classes[r["class"]] = classes.get(r["class"], 0) + 1
    total = sum(classes.values()) + len(errors)
    return {"analysis": {"records": list(records), "classes": dict(classes), "errors": list(errors), "conflict_records": total if conflict_records is None else conflict_records},
            "items": list(items or []), "parts": [list(p) for p in parts], "skipped": list(skipped), "skip_reasons": dict(skip_reasons or {}), "group_notes": list(group_notes), "no_change": list(no_change)}

class Invariant(unittest.TestCase):
    def test_invariants_errors_and_uncategorised(self):
        rep = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.RESOLVED, [(R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL", "")]),
                                      rec("ARMO a.esp:000101", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")]), rec("ARMO a.esp:000102", "ARMO", R.NEEDS_PATCH, [(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")])]))
        self.assertEqual(({"RESOLVED": 1, "FORWARD_TAGGED": 0, "FORWARD_A": 0, "KEPT": 1, "NEEDS_PATCH": 1}, 3, True, 0, True),
                         (rep["totals"]["classes"], rep["totals"]["classes_sum"], rep["totals"]["invariant"], rep["classification"]["unclassified"], rep["classification"]["ok"]))
        rep_err = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])], conflict_records=2, errors=["(x): ValueError: bad"]))
        self.assertEqual((False, 1, 1, False), (rep_err["totals"]["invariant"], rep_err["classification"]["unclassified"], rep_err["classification"]["errors"], rep_err["classification"]["ok"]))
        rep_unc = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, reasons=())]))
        self.assertEqual((1, ["ARMO a.esp:000100"], False), (rep_unc["classification"]["unclassified"], rep_unc["classification"]["uncategorised_labels"], rep_unc["classification"]["ok"]))

class Classification(unittest.TestCase):
    def test_partitioning_drops_leveled_and_residual(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1), rec("WEAP a.esp:000200", "WEAP", R.FORWARD_TAGGED, forwards=1), rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1),
                   rec("NPC_ a.esp:000400", "NPC_", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_TAGGED, "TAG", "SPLO"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                   rec("MGEF a.esp:000500", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")])]
        items = [written_rec("ARMO a.esp:000100", "ARMO")]
        c = RP.build_report(result(records, items=items, parts=[items], skipped=[{"record": "WEAP a.esp:000200", "winner": "W.esp", "reason": "UNSUPPORTED_TYPE WEAP"}],
                                   skip_reasons={"NO_CHANGE": 2, "UNSUPPORTED_TYPE": 1}, no_change=["ARMO a.esp:000300", "NPC_ a.esp:000400"]))["classification"]
        self.assertEqual((1, 1, 2, 1, 0, True, 2, True), (c["patched"], c["skipped"], c["no_change"], c["reason_class"], c["unclassified"], c["no_change_matches_build"], c["no_change_build"], c["ok"]))
        c_drop = RP.build_report(result([rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1)], skip_reasons={}))["classification"]
        self.assertEqual((1, ["ARMO a.esp:000300"], 1, 0, False), (c_drop["dropped_by_build"], c_drop["dropped_by_build_labels"], c_drop["unclassified"], c_drop["no_change"], c_drop["ok"]))
        c_lvl = RP.build_report(result([rec("LVLN skyrim.esm:039D71", "LVLN", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LLCT")]),
                                        rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LVLF")])], skip_reasons={"NO_CHANGE": 0}))["classification"]
        self.assertEqual((0, 2, True, False), (c_lvl["no_change"], c_lvl["dropped_by_build"], c_lvl["no_change_matches_build"], c_lvl["ok"]))
        c_bad = RP.build_report(result([rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1)], skip_reasons={"NO_CHANGE": 1}, no_change=["LVLI skyrim.esm:101069"]))["classification"]
        self.assertEqual((False, False), (c_bad["no_change_matches_build"], c_bad["ok"]))
        items2 = [written_rec("ARMO a.esp:000100", "ARMO"), written_rec("ARMO a.esp:000101", "ARMO")]
        c_res = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "KWDA"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                                        rec("ARMO a.esp:000101", "ARMO", R.FORWARD_A, forwards=1)], items=items2, parts=[items2]))["classification"]
        self.assertEqual((2, 1), (c_res["patched"], c_res["patched_with_residual_needs_patch"]))
        rep_part = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1)], items=[written_rec("ARMO a.esp:000100", "ARMO")], parts=[], skipped=[{"record": "ARMO a.esp:000100", "winner": "W.esp", "reason": "UNKNOWN_MASTER Gone.esp"}]))
        self.assertEqual((0, 1, 1), (rep_part["classification"]["patched"], rep_part["classification"]["skipped"], rep_part["written"]["dropped_by_partition"]))

class NeedsPatchAndSkips(unittest.TestCase):
    def test_needs_patch_and_skips_grouping(self):
        records = [rec("MGEF a.esp:000001", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]), rec("MGEF a.esp:000002", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]),
                   rec("ARMO a.esp:000003", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "TAG_GROUP_DEFERRED", "FULL"), (R.KEPT, "WINNER_MASTERS_LOSER", "")]),
                   rec("ARMO a.esp:000004", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]), rec("ARMO a.esp:000005", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED", "XCLL")]),
                   rec("NAVM a.esp:000006", "NAVM", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]), rec("REFR a.esp:000007", "REFR", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                   rec("KEPT a.esp:000008", "ARMO", R.KEPT, reasons=[(R.KEPT, "WINNER_MASTERS_LOSER", "")])]
        n = RP.build_report(result(records, group_notes=[{"record": "NPC_ x", "group": "Templated", "reason": "TEMPLATED_NPC_TRAIT"}]))["needs_patch"]
        cats = n["by_reason_class"]
        self.assertEqual((7, {"ARMO": 3, "MGEF": 2, "NAVM": 1, "REFR": 1}, (2, 1, 3, 1, 1, 1), False, {"WINNER_MASTERS_LOSER": 1}, 1, 2, {"TEMPLATED_NPC_TRAIT": 1}),
                         (n["records"], n["by_type"], (cats["vmad_scripts"], cats["deferred_tags"], cats["untagged_both_changed"], cats["untagged_not_whitelisted"], cats["navm"], cats["placed_references"]),
                          "winner_masters_loser" in cats, n["co_occurring_kept_reasons"], n["by_subrecord"]["TAG_GROUP_DEFERRED|FULL"], n["by_subrecord"]["VMAD_REPORT_ONLY|VMAD"], n["group_notes"]))
        skipped = [{"record": r, "winner": "W", "reason": rs} for r, rs in (("ALCH a.esp:000001", "UNSUPPORTED_TYPE ALCH"), ("ALCH a.esp:000002", "UNSUPPORTED_TYPE ALCH"), ("WEAP a.esp:000003", "UNSUPPORTED_TYPE WEAP"),
                                                                            ("NPC_ a.esp:000004", "UNKNOWN_LAYOUT NPC_.VMAD"), ("CELL a.esp:000005", "LOCALIZED_WINNER"),
                                                                            ("LVLI a.esp:000006", "merged list has 300 entries (limit 255)"), ("ACTI a.esp:000007", "UNSUPPORTED_TYPE ACTI"))]
        s = RP.build_report(result([], skipped=skipped))["skips"]
        self.assertEqual((7, 4, {"ACTI": 1, "ALCH": 2, "WEAP": 1}, 4, 1, 1, 1, 3, {"UNSUPPORTED_TYPE": 2}, (True, True, True, False)),
                         (s["total"], s["unsupported_type_total"], s["unsupported_type_by_type"], s["by_reason"]["UNSUPPORTED_TYPE"], s["by_reason"]["UNKNOWN_LAYOUT"],
                          s["by_reason"]["merged list has 300 entries (limit 255)"], s["by_reason_detail"]["UNKNOWN_LAYOUT NPC_.VMAD"], s["gameplay_critical_total"], s["by_type"]["ALCH"]["by_reason"],
                          tuple(s["by_type"][k]["gameplay_critical"] for k in ("NPC_", "CELL", "LVLI", "ALCH"))))
        s_mix = RP.build_report(result([], skipped=[{"record": "WEAP a.esp:000001", "winner": "W", "reason": "UNSUPPORTED_TYPE WEAP"},
                                                    {"record": "WEAP a.esp:000002", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"}, {"record": "WEAP a.esp:000003", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"}]))["skips"]
        self.assertEqual(({"WEAP": 1}, s_mix["by_reason"]["UNSUPPORTED_TYPE"], "UNSUPPORTED_TYPE", "UNKNOWN_MASTER", "merged list has 3 entries"),
                         (s_mix["unsupported_type_by_type"], s_mix["unsupported_type_total"], RP.reason_class("UNSUPPORTED_TYPE ALCH"), RP.reason_class("UNKNOWN_MASTER Gone.esp"), RP.reason_class("merged list has 3 entries")))

class EvidenceAndOutput(unittest.TestCase):
    def test_evidence_and_output_round_trip(self):
        with tempfile.TemporaryDirectory(prefix="t12e-") as raw:
            d = Path(raw)
            write = lambda n, obj: (p := d / n, p.write_text(json.dumps(obj), encoding="utf-8"))[0]
            rep0 = RP.build_report(result([]), paths={"skse": d / "absent.json"})
            self.assertTrue(all(rep0["evidence"][k] == {"status": "NOT_PRESENT"} for k in ("skse", "priority_inversions", "black_face")))
            ev_skse = RP.build_report(result([]), paths={"skse": write("skse.json", {"schema": "modops.skse-scan.v1", "incompatible": [{"mod": "M", "dll": "a.dll", "status": "X", "reason": "R", "extra": 1}], "duplicates": [{"dll": "b.dll"}, {"dll": "c.dll"}], "would_disable": []})})["evidence"]["skse"]
            self.assertEqual(("PRESENT", 1, [{"mod": "M", "dll": "a.dll", "status": "X", "reason": "R"}], 2), (ev_skse["status"], ev_skse["dll_conflicts"], ev_skse["dll_conflict_rows"], ev_skse["duplicates"]))
            self.assertEqual({"status": "MALFORMED", "field": "incompatible"}, RP.build_report(result([]), paths={"skse": write("bad_skse.json", {"incompatible": 5, "duplicates": [], "would_disable": []})})["evidence"]["skse"])
            ev_pi = RP.build_report(result([]), paths={"conflicts": write("conflicts.json", {"unexpected_file_wins": 1, "file_overrides": [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y", "unexpected": True}, {"file": "meshes/b.nif", "winner": "X", "expected_winner": None, "unexpected": False}]})})["evidence"]["priority_inversions"]
            self.assertEqual((1, [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y"}]), (ev_pi["priority_inversions"], ev_pi["rows"]))
            self.assertEqual({"status": "MALFORMED", "field": "file_overrides"}, RP.build_report(result([]), paths={"conflicts": write("bad_c.json", {"file_overrides": "none"})})["evidence"]["priority_inversions"])
            ev_bf = RP.build_report(result([]), paths={"black_face": write("t4.json", [{"edid": "A", "form": "x.esm:00000001", "winner": "W"}, {"edid": "B", "form": "x.esm:00000002", "winner": "W"}])})["evidence"]["black_face"]
            self.assertEqual({"status": "PRESENT", "black_face_candidates": 2, "rows": ev_bf["rows"]}, ev_bf)
            (d / "broken.json").write_text("{not json", encoding="utf-8")
            self.assertEqual({"status": "NOT_PRESENT"}, RP.build_report(result([]), paths={"skse": d / "broken.json"})["evidence"]["skse"])
            rep = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])]))
            text = RP.write_report(d / "nested" / RP.REPORT_NAME, rep).read_text(encoding="utf-8")
            self.assertEqual((json.loads(json.dumps(rep)), True, RP.SCHEMA, "ARMO skyrim.esm:0012AB"), (json.loads(text), text.endswith("\n"), json.loads(text)["schema"], RP.label_of("ARMO", "skyrim.esm", 0x12AB)))

# P3-T12a: LOOT masterlist reader, condition evaluation and {{BASH:...}} description tags.
FIXTURE = """\
# header comment
prelude:
  common:
    - &patchProvided {type: say, content: 'A patch for {0} is available: {1}'}
    - &alreadyInX {type: error, content: 'Delete. Already included in {0}.'}
bash_tags: [Delev, Relev, Names]
plugins:
  - name: 'Base.esm'
    tag:
      - Delev
      - -Names
      - {name: Stats, condition: 'active("Extra.esp")'}
      - {name: Text, condition: 'version("Extra.esp", >=, "9.0")'}
  - name: 'Mod A.esp'
    tag: [ Relev, Names ]
    req: [ 'Base.esm' ]
    inc: [{name: 'Mod B.esp', display: '[Mod B](https://www.nexusmods.com/skyrimspecialedition/mods/4242/)'}]
    after: [ 'Base.esm' ]
    msg:
      - <<: *patchProvided
        subs: ['Mod A', '[Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)']
        condition: 'active("Mod B.esp") and not active("Mod A - Mod B Patch.esp")'
      - *alreadyInX
  - name: 'Mod C(Fix)?\\.esp'
    tag: [ Invent.Add ]
    msg:
      - type: warn
        content: 'a long message
          that continues on the next line'
        condition: 'file("SKSE/Plugins/c.dll")'
  - name: 'Mod C.esp'
    tag: [ -Invent.Add, Keywords ]
"""

def tes4_with_snam(text, localized=False):
    desc = b"SNAM" + struct.pack("<H", len(text) + 1) + text.encode() + b"\0"
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800) + desc
    return b"TES4" + struct.pack("<IIIII", len(body), 0x80 if localized else 0, 0, 0, 0) + body
class YamlSubset(unittest.TestCase):
    def setUp(self): self.ml = bt.Masterlist(bt.parse_yaml(FIXTURE))
    def test_plugins_tags_messages_and_metadata(self):
        self.assertEqual((["Delev", "Relev", "Names"], ["Base.esm", "Mod A.esp", "Mod C(Fix)?\\.esp", "Mod C.esp"], [False, False, True, False]),
                         (self.ml.bash_tags, [p.name for p in self.ml.plugins], [p.regex for p in self.ml.plugins]))
        tags = {t.name: t for t in self.ml.plugins[0].tags}
        self.assertTrue(tags["Names"].remove and not tags["Delev"].remove)
        self.assertEqual(('active("Extra.esp")', ["Relev", "Names"]), (tags["Stats"].condition, [t.name for t in self.ml.plugins[1].tags]))
        a = self.ml.plugins[1]
        first, second = a.messages
        urls = bt.message_urls(first.text)
        self.assertEqual(("say", "error", "Delete. Already included in {0}.", "A patch for Mod A is available: [Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)",
                          1, 777, "skyrimspecialedition", "Base.esm", "Base.esm", "Mod B.esp", "a long message that continues on the next line"),
                         (first.kind, second.kind, second.text, first.text, len(urls), urls[0]["nexus_mod_id"], urls[0]["nexus_game"], a.req[0]["name"], a.after[0]["name"], a.inc[0]["name"], self.ml.plugins[2].messages[0].content))
        self.assertIn("nexusmods.com", a.inc[0]["display"])
    def test_matching_tags_for_and_active_messages(self):
        names = lambda n: [e.name for e in self.ml.entries_for(n)]
        self.assertEqual((["Mod C(Fix)?\\.esp", "Mod C.esp"], ["Mod C(Fix)?\\.esp"], [], ["Base.esm"]), (names("mod c.esp"), names("Mod CFix.esp"), names("Mod CFix.esp.bak"), names("BASE.ESM")))
        got, on, off = bt.tags_for(self.ml, "Mod C.esp", bt.ConditionContext(active=["Extra.esp"], files=lambda _p: False)), bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=["Extra.esp"])), bt.tags_for(self.ml, "Base.esm", bt.ConditionContext(active=[]))
        self.assertEqual((({"Keywords"}, {"Invent.Add"}), ({"Delev", "Stats"}, {"Names"}, {"Text"}), {"Delev"}), ((got["add"], got["remove"]), (on["add"], on["remove"], on["unknown"]), off["add"]))
        self.assertNotIn("Stats", off["unknown"])
        got2 = bt.tags_for(bt.Masterlist(bt.parse_yaml("plugins:\n  - name: 'O.esp'\n    tag:\n      - Names\n      - Text\n      - name: -Names\n        condition: 'version(\"X.esp\", >=, \"9\")'\n")), "O.esp", bt.ConditionContext(active=[]))
        self.assertEqual(({"Text"}, {"Names"}, set()), (got2["add"], got2["unknown"], got2["remove"]))
        self.assertEqual((["say", "error"], ["error"]), ([m.kind for m, _ in bt.active_messages(self.ml, "Mod A.esp", bt.ConditionContext(active=["Mod B.esp"]))], [m.kind for m, _ in bt.active_messages(self.ml, "Mod A.esp", bt.ConditionContext(active=["Mod B.esp", "Mod A - Mod B Patch.esp"]))]))
        self.assertIs(bt.active_messages(self.ml, "Mod CFix.esp", bt.ConditionContext(active=[]))[0][1], UNKNOWN)
    def test_flow_mapping_and_errors(self):
        self.assertEqual({"a": {"x": 1, "y": "two", "z": ["p", "q"]}, "b": True, "c": [1, None]}, bt.parse_yaml("a: { x: 1, y: 'two', z: [ 'p', q ] }\nb: true\nc:\n  - 1\n  - ~\n"))
        for bad in ("a: |\n  text\n", "a: 'open\n"):
            with self.assertRaises(bt.MasterlistError): bt.parse_yaml(bad)
class Conditions(unittest.TestCase):
    def ctx(self, **kw): return bt.ConditionContext(active=kw.pop("active", ["A.esp", "B.esp", "ccXYZ001.esl"]), **kw)
    def test_boolean_regex_and_unknown_logic(self):
        c = self.ctx()
        for expr, exp in (('active("a.esp")', True), ('not active("zz.esp")', True), ('active("zz.esp") or active("b.esp") and active("a.esp")', True), ('(active("zz.esp") or active("b.esp")) and active("zz.esp")', False), ("", True), (None, True), ('active("cc[A-Z]{3}\\d{3}\\.es[lm]")', True), ('many_active("[AB]\\.esp")', True), ('many_active("ccXYZ.*")', False), ('file("x.dll")', UNKNOWN), ('frobnicate("x")', UNKNOWN), ('active("a.esp" and', UNKNOWN), ('checksum("a.esp", ABCD1234)', UNKNOWN), ('is_master("a.esp")', UNKNOWN), ('file("x.dll") and active("zz.esp")', False), ('file("x.dll") or active("a.esp")', True), ('file("x.dll") and active("a.esp")', UNKNOWN), ('not file("x.dll")', UNKNOWN)):
            self.assertIs(bt.evaluate(expr, c), exp, expr)
        self.assertFalse(UNKNOWN)
    def test_file_version_checksum_master_and_listing(self):
        c1 = self.ctx(files=lambda p: p.casefold() in {"skse/plugins/a.dll", "../skse64_loader.exe"})
        for expr, exp in (('file("SKSE/Plugins/A.dll")', True), ('readable("../skse64_loader.exe")', True), ('file("nope.dll")', False), ('file("A.esp")', True), ('version("nope.esp", >=, "1.0")', False), ('version("nope.esp", <, "1.0")', True)):
            self.assertIs(bt.evaluate(expr, c1), exp, expr)
        c2 = self.ctx(files=lambda _p: True, versions=lambda _p: "4.3.1", checksums=lambda _p: 0xABCD1234, is_master=lambda n: n == "A.esp", product_versions=lambda _p: "1.6.1130.0")
        for expr, exp in (('version("A.esp", >=, "4.3")', True), ('version("A.esp", <, "4.3.1")', False), ('version("A.esp", ==, "4.3.1")', True), ('checksum("A.esp", ABCD1234)', True), ('checksum("A.esp", 11111111)', False), ('is_master("A.esp")', True), ('is_master("B.esp")', False), ('product_version("../SkyrimSE.exe", >=, "1.6.640.0")', True)):
            self.assertIs(bt.evaluate(expr, c2), exp, expr)
        c3 = self.ctx(files=lambda _p: None, list_dir=lambda d: ["Bashed Patch, 0.esp", "x.esp"] if d == "" else None)
        for expr, exp in (('file("Bashed Patch.*\\.esp")', True), ('file("Other.*\\.esp")', False), ('file("sub/Other.*\\.esp")', UNKNOWN), ('many("[a-z]\\.esp|Bashed.*")', True)):
            self.assertIs(bt.evaluate(expr, c3), exp, expr)
        for a, b, exp in (("1.10", "1.9", 1), ("4.3.1", "4.3.1", 0), ("4.3", "4.3.0", 0), ("4.3.1", "4.3", 1), ("1.0a", "1.0", -1), ("2", "10", -1)):
            self.assertEqual(exp, bt.compare_versions(a, b))
class DescriptionTags(unittest.TestCase):
    def test_markers_and_tes4_snam(self):
        self.assertEqual((["Names", "Stats", "Delev"], []), (bt.parse_bash_tags("x {{BASH:Names, Stats}} y {{bash:Delev,Names}}"), bt.parse_bash_tags("no tags")))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.esp"
            p.write_bytes(tes4_with_snam("Patch for X. {{BASH:Invent.Add,Relev}}"))
            self.assertEqual(["Invent.Add", "Relev"], bt.read_description_tags(p))
            p.write_bytes(tes4_with_snam("plain description"))
            self.assertEqual([], bt.read_description_tags(p))
            p.write_bytes(tes4_with_snam("A mod.\r\n\r\nVersion: 4.3.8a\r\nRequires 1.6"))
            self.assertEqual("4.3.8a", bt.description_version(p))
            p.write_bytes(tes4_with_snam("no number here {{BASH:Names}}"))
            self.assertIsNone(bt.description_version(p))
            p.write_bytes(b"NOPE" + b"\0" * 40)
            with self.assertRaises(ValueError): bt.read_description_tags(p)
class Coverage(unittest.TestCase):
    def test_tags_covering_and_corrected_entries(self):
        cover, three = bt.tags_covering, ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"]
        cases = ((b"NPC_", b"SPLO", ["Actors.Spells", "Names", "Relev"], ["Actors.Spells"]), ("LVLI", "LVLO", ["Relev", "Delev", "Keywords"], ["Relev", "Delev"]), ("WEAP", "FULL", ["Names"], ["Names"]), ("WEAP", "KWDA", ["Names", "NoMerge", "Unknown.Tag"], []), ("CELL", "XCLL", ["C.Light", "C.Water"], ["C.Light"]), ("NPC_", "SNAM", ["Actors.Factions"], three), ("NPC_", "SNAM", ["Factions"], three), ("CONT", "CNTO", ["Invent"], ["Invent.Add", "Invent.Remove"]), ("NPC_", "PRKR", ["Actors.Perks.Add"], ["NPC.Perks.Add"]), ("CELL", "XCLC", ["C.GridFlags"], ["C.ForceHideLand"]), ("FACT", "XNAM", ["Relations"], ["Relations.Add", "Relations.Change"]), ("CELL", "XCLL", ["C.SkyLighting"], []), ("CELL", "DATA", ["C.SkyLighting"], ["C.SkyLighting"]), ("CELL", "DATA", ["C.RecordFlags"], []), ("CELL", bt.HEADER_FLAGS, ["C.RecordFlags"], ["C.RecordFlags"]), ("CELL", "DATA", ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"], ["C.Owner", "C.Climate", "C.Water", "C.MiscFlags"]), ("CELL", "LNAM", ["C.Light"], []), ("CELL", "LTMP", ["C.Light"], ["C.Light"]), ("SNDR", "GNAM", ["Sound"], ["Sound"]), ("MUSC", "SNAM", ["Sound"], []), ("COBJ", "DATA", ["Stats"], []), ("WEAP", "DATA", ["Stats"], ["Stats"]), ("NPC_", "VMAD", list(bt.TAG_COVERAGE), []), ("COBJ", "CNTO", ["Invent.Add"], ["Invent.Add"]), ("OTFT", "INAM", ["Invent.Add", "Outfits.Add"], ["Outfits.Add"]), ("NPC_", "SOFT", ["NPC.DefaultOutfit"], []))
        for rt, sub, tags, exp in cases: self.assertEqual(exp, cover(rt, sub, tags), (rt, sub, tags))
        for sub in ("CTDA", "CNAM", "SNAM", "FNAM"): self.assertEqual([], cover("SNDR", sub, ["Sound"]), sub)
        self.assertTrue("Scripts" not in bt.TAG_COVERAGE and "Scripts" in bt.INACTIVE_FOR_SSE)
        for tag in ("NPC.Eyes", "NPC.Hair", "R.Eyes", "R.Head", "NpcFacesForceFullImport"): self.assertNotIn(tag, bt.TAG_COVERAGE)
        for tag in bt.UNKNOWN_TO_WB: self.assertEqual([], cover("CELL", "XCLR", [tag]))
    def test_partial_facts_citations_phase1_and_layout(self):
        partial = {t for t, f in bt.TAG_FACTS.items() if f["partial_subrecord"]}
        for tag in ("Stats", "Sound", "Graphics", "EffectStats", "EnchantmentStats", "Actors.ACBS", "Actors.AIData", "Actors.Stats", "C.Owner", "C.Climate", "C.Water", "C.SkyLighting", "C.MiscFlags", "C.ForceHideLand", "R.Stats", "R.Skills", "R.Body-Size-F", "R.Body-Size-M", "R.Voice-F", "R.Voice-M"): self.assertIn(tag, partial, tag)
        for tag in ("C.RecordFlags", "Actors.RecordFlags", "Keywords", "ObjectBounds", "C.Light", "C.Regions", "C.ImageSpace", "Outfits.Add"): self.assertNotIn(tag, partial, tag)
        self.assertEqual(set(bt.TAG_COVERAGE), set(bt.TAG_FACTS))
        for tag, facts in bt.TAG_FACTS.items():
            self.assertTrue(facts["merge"] in ("attr", "entries", "cell") and facts["phase1"] in (None, "SAFE", "SAFE_IF", "UNSAFE") and isinstance(facts["partial_subrecord"], bool) and facts["note"] and facts["src"] and all(bt.check_citation(c) for c in facts["src"]), tag)
            if facts["phase1"] == "SAFE":
                self.assertFalse(facts["partial_subrecord"], tag)
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for sub in subs: self.assertTrue(any(k in bt.FORMID_LAYOUT for k in [(t, sub) for t in sorted(types or [])] + [("*", sub)]), (tag, sub))
        for alias, targets in bt.TAG_ALIASES.items(): self.assertTrue(all(t in bt.TAG_COVERAGE for t in targets), alias)
        self.assertEqual((40, 0), (len(bt.WB_COMMIT), int(bt.WB_COMMIT, 16) & 0))
        for bad in ("XX:1-2", "SK:5-2", "SK:0"): self.assertFalse(bt.check_citation(bad))
        wanted = {"Keywords", "C.ImageSpace", "C.Acoustic", "C.Encounter", "C.Location", "C.Music", "C.LockList", "C.Regions", "C.Water", "C.Climate", "C.Light", "Invent.Add", "Invent.Remove", "Actors.Spells", "Actors.AIPackages", "Factions", "Outfits", "Relev", "Delev", "ObjectBounds"}
        self.assertEqual((wanted, {t for tags in bt.PHASE1_TAGS.values() for t in tags}, "UNSAFE", "SAFE"), (set(bt.PHASE1_TAGS), {t for t, f in bt.TAG_FACTS.items() if f["phase1"]}, bt.TAG_FACTS["C.Water"]["phase1"], bt.TAG_FACTS["Keywords"]["phase1"]))
        lay = bt.FORMID_LAYOUT
        self.assertEqual(((4,), 12, (0,), (4,), (), ()), (lay[("LVLI", "LVLO")]["fids"], lay[("LVLI", "LVLO")]["size"], lay[("NPC_", "SNAM")]["fids"], lay[("*", "COED")]["conditional_fids"], lay[("*", "OBND")]["fids"], lay[("CELL", "XCLL")]["fids"]))
        for key, item in lay.items():
            self.assertTrue(item["src"] and all(bt.check_citation(c) for c in item["src"]) and all(off % 4 == 0 for off in item["fids"]), key)
            if "element" in item: self.assertEqual(4, item["element"], key)
        self.assertEqual((3, []), (len(bt.tag_facts("Factions")), bt.tag_facts("Unknown.Tag")))
class LoadAndResolver(unittest.TestCase):
    def test_pin_and_data_file_resolver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "masterlist.yaml"
            p.write_text(FIXTURE, encoding="utf-8", newline="\n")
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(4, len(bt.load_masterlist(p, digest).plugins))
            with self.assertRaises(bt.MasterlistError): bt.load_masterlist(p, "0" * 64)
            (root / "mod" / "SKSE" / "Plugins").mkdir(parents=True)
            (root / "mod" / "SKSE" / "Plugins" / "A.DLL").write_bytes(b"abc")
            (root / "mod" / "B.esp").write_bytes(b"x")
            (root / "game").mkdir()
            (root / "game" / "skse64_loader.exe").write_bytes(b"x")
            res = bt.DataFileResolver([root / "mod"], root / "game")
            c = bt.ConditionContext(files=res.files, list_dir=res.list_dir, checksums=res.checksums)
            for expr, exp in (('file("skse/plugins/a.dll")', True), ('file("../skse64_loader.exe")', True), ('file("SKSE/Plugins/([^\\.]+\\.dll)")', True), ('file("missing.dll")', False), ('checksum("SKSE/Plugins/A.dll", 352441C2)', True)):
                self.assertIs(bt.evaluate(expr, c), exp, expr)
