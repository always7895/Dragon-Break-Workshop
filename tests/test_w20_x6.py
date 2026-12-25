"""W20 X6: conflicts between mods. A generated patch never reverts a newer edit, never drops a one-sided one, and every sort rule follows the files."""
import itertools, json, os, random, struct, tempfile, unittest, zlib
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import test_f11_deleted_records as F, test_p3_conflict_patch as P, test_p3_order_faces_textures as O
import modops_conflict_patch as cp, modops_deleted_records as dr, modops_faceforward as ff, modops_oar as oar, modops_sort as sort, modops_vfs_engine as v, modops_worldfit as worldfit
from _helpers import group, record, sub, z
SKY, u32 = "Skyrim.esm", lambda *n: struct.pack(f"<{len(n)}I", *n)

class WinnerNeverGetsWorse(P.T12ConflictPatchEnv, unittest.TestCase):
    CASES = list(itertools.product((0, 1), (0, 1, 2), (None, 0, 3)))  # what the loser, the later mod and the winner write; None = the winner copies the later mod
    def run_all(self, masters, tags):
        weap = lambda i, n, more=(): record("WEAP", 0x800 + i, [sub("EDID", z(f"W{i}")), sub("KSIZ", u32(1)), sub("KWDA", u32(0x900 + n)), sub("DATA", struct.pack("<IfH", n, 1, 5)), *more])
        files = [[], [], [], []]
        for i, (loser, middle, winner) in enumerate(self.CASES):
            for rows, n in zip(files, (0, loser, middle, middle if winner is None else winner)): rows.append(weap(i, n))
        body = [[group("WEAP", b"".join(rows))] for rows in files]
        self.game_plugin(SKY, P.t12_conflict_patch_plugin(body[0], masters=()))
        for name, data, own in zip(("Loser", "Middle", "Winner"), body[1:], ((SKY,), (SKY,), masters)): self.mod(name, {name + ".esp": P.t12_conflict_patch_plugin(data, own)})
        res, order, vis = self.execute(["Winner", "Middle", "Loser"], ["Loser.esp", "Middle.esp", "Winner.esp"], tags)
        got = {k[1] - 0x800: subs for k, subs in self.read_back(self.written(res, order, vis)[0]).items()} if res["items"] else {}
        return res, [(struct.unpack("<IfH", self.raw(got[i], "DATA")[0])[0], self.keys(got[i], "KWDA")[0][1] - 0x900) if i in got else (final := middle if winner is None else winner, final)
                     for i, (_l, middle, winner) in enumerate(self.CASES)]
    def test_base_loser_middle_winner(self):
        def want(case, linked):
            loser, middle, winner = case[0], case[1], case[1] if case[2] is None else case[2]
            if winner != (middle if linked else 0) or linked and middle: return winner  # the winner, or the mod it builds on, chose this value after the loser
            return loser if linked or not middle else middle  # nobody else touched it: the last edit counts
        for linked, tags in itertools.product((False, True), ({}, {"loser.esp": {"Keywords", "Stats"}})):
            with self.subTest(linked=linked, tags=tags):
                _res, got = self.run_all((SKY, "Middle.esp") if linked else (SKY,), tags)
                for case, (damage, keyword) in zip(self.CASES, got):
                    self.assertEqual(want(case, linked), damage, case)
                    if not tags or linked and case[1] and case[2] is None: self.assertEqual(want(case, linked), keyword, case)
    def test_groups_move_whole_and_the_rest_is_counted(self):
        for rtype, atoms in cp.ATOMS.items():
            order = " ".join(cp.ORDER[rtype])
            for tags in atoms.values(): self.assertTrue(" ".join(tags) in order and all(cp.layout(rtype, t) for t in tags), (rtype, tags))
        weap = lambda i, enchant, charge, crit=b"": record("WEAP", i, [sub("EDID", z("W")), sub("EITM", u32(enchant)), sub("EAMT", struct.pack("<H", charge)), *([sub("CRIT", crit)] if crit else [])])
        self.setUp()
        rows = lambda *r: [group("WEAP", b"".join(r))]
        res, *_ = self.three(rows(weap(0x800, 0x900, 1), weap(0x801, 0x900, 1), weap(0x802, 0x900, 1, b"a")), rows(weap(0x800, 0x901, 1), weap(0x801, 0x901, 7), weap(0x802, 0x900, 1, b"b")),
                             rows(weap(0x800, 0x900, 9), weap(0x801, 0x900, 1), weap(0x802, 0x900, 1, b"a")), {})
        self.assertEqual([0x801], [i["rk"][1] for _k, i in res["items"]])  # 0x800: the winner changed the charge of the same enchantment
        self.assertEqual({"one_sided": 1, "both_changed": 1, "references_shown_again": 0}, cp.summarize(res)["unpatched"])
    def test_repeated_leveled_entries_keep_their_weight(self):
        rnd = random.Random(20)
        pick = lambda: [(rnd.randint(1, 2), 0x900 + rnd.randint(2, 4), 1) for _ in range(rnd.randint(0, 6))]
        base, cases = [(1, 0x900, 1), (2, 0x901, 1)], [(pick(), pick()) for _ in range(40)]
        lists = lambda pairs, own: P.plugin([P.lvli(0x800 + i, base + rows) for i, rows in enumerate(pairs)], own)
        for tags in ({}, {"a.esp": {"Relev"}}):
            self.setUp()
            self.game_plugin(SKY, lists([[]] * len(cases), ()))
            self.mod("ModA", {"A.esp": lists([a for a, _ in cases], (SKY,))})
            self.mod("ModB", {"B.esp": lists([b for _, b in cases], (SKY,))})
            res, *_ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], tags)
            got = {i["key"][1] - 0x800: Counter((e[1], e[0][1], e[2]) for e in i["entries"]) for k, i in res["items"] if k == "lvl"}
            for i, (a, b) in enumerate(cases):
                with self.subTest(tags=tags, a=a, b=b): self.assertEqual(Counter(base) + (Counter(a) | Counter(b)), got.get(i, Counter(base + b)))
    def test_removed_on_purpose_template_flags_and_deleted_losers_stay(self):
        weap, npc = (lambda n, flags=0: [group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W")), sub("DATA", struct.pack("<IfH", n, 1, 5))], flags=flags))]), lambda flags, template, health: [group("NPC_", P.npc(0x800, "N", acbs=struct.pack("<I14xHhh", flags, template, health, 0)))]
        for case, game, lose, fix, win, want in (("its patch took the value back", weap(5), weap(9), weap(5), weap(5), 0), ("no patch", weap(5), weap(9), None, weap(5), 1), ("deleted loser", weap(5), weap(5, 0x20), None, weap(5), 0),
                                                 ("template flags differ", npc(0, 0x80, 1), npc(2, 0, 1), None, npc(0, 0x80, 1), 0), ("same template flags", npc(0, 0x80, 1), npc(2, 0x80, 1), None, npc(0, 0x80, 1), 1)):
            with self.subTest(case):
                self.setUp()
                self.game_plugin(SKY, P.t12_conflict_patch_plugin(game, masters=()))
                for name, body, own in (("A", lose, (SKY,)), ("Fix", fix, (SKY, "A.esp")), ("B", win, (SKY,))):
                    if body: self.mod(name, {name + ".esp": P.t12_conflict_patch_plugin(body, own)})
                self.assertEqual(want, len(self.execute(["B", *["Fix"] * bool(fix), "A"], ["A.esp", *["Fix.esp"] * bool(fix), "B.esp"])[0]["items"]))
    def test_hidden_references(self):
        ref = lambda i, flags=0, x=0.0, parent=None: record("REFR", i, [sub("NAME", u32(0x20)), *([sub("XESP", u32(parent, 1))] if parent else []), sub("DATA", struct.pack("<6f", x, 0, 0, 0, 0, 0))], flags=flags)
        plug = lambda own, *r: P.t12_conflict_patch_plugin([group("CELL", group(b"\0" * 4, group(b"\0" * 4, b"".join(r), 9), 6))], masters=own)
        self.game_plugin(SKY, plug((), *(ref(i) for i in range(0x800, 0x805))))
        self.mod("Hider", {"Hider.esp": plug((SKY,), ref(0x800, 0x800, 9, 0x14), ref(0x801, 0x800), ref(0x802, 0x800, 0, 0x777), ref(0x803, 0x800), ref(0x804, 0x800))})
        self.mod("Later", {"Later.esp": plug((SKY,), ref(0x800), ref(0x801, 0, 500), ref(0x802), ref(0x803, 0x20))})
        self.mod("Friend", {"Friend.esp": plug((SKY, "Hider.esp"), ref(0x804))})
        res, *_ = self.execute(["Friend", "Later", "Hider"], ["Hider.esp", "Later.esp", "Friend.esp"])
        self.assertEqual(([{"reference": "Skyrim.esm:000800", "hidden_by": "Hider.esp", "shown_by": "Later.esp"}], 2), (res["hidden"], res["shown_again"]))  # moved or quest-controlled: left alone
        self.assertEqual("[Properties]\n0x000800~Skyrim.esm|flags(0x800)\n", cp.hidden_ini(res["hidden"]))

class DeletedAndDirty(F.DeletedRecordsBase):
    def test_persistent_reference_fails_and_a_vetted_navmesh_does_not(self):
        for flags, status in ((F.DELETED | 0x400, "FAIL"), (F.DELETED, "WARN")):
            self.write("A.esp", F.plugin(["Base.esm"], refs=F.record(b"REFR", 0x900, flags)))
            self.order("Base.esm", "A.esp")
            rep = dr.run(self.ctx)
            self.assertEqual((status, ["A.esp"] * (status == "FAIL")), (rep["status"], [r["plugin"] for r in rep["blocking"]]))
        self.write("A.esp", F.plugin(["Base.esm"], navm=F.record(b"NAVM", 0x800, F.DELETED)))
        (allow := self.base / "allow.json").write_text(json.dumps({"plugins": [], "vetted_deleted_navmeshes": [{"plugin": "a.esp", "record": "base.esm:000800"}]}), encoding="utf-8")
        self.assertEqual("FAIL", dr.run(self.ctx)["status"])
        with mock.patch.object(v, "QAC_ALLOWLIST", allow): self.assertEqual(("WARN", []), ((rep := dr.run(self.ctx))["status"], rep["blocking"]))  # also from the cache
    def test_dirty_by_checksum_and_vetted_list(self):
        import modops_bashtags as bt
        self.write("Good.esp", good := F.plugin(["Base.esm"]))
        self.write("Other.esp", other := F.plugin(["Base.esm"], refs=F.record(b"REFR", 0x900)))
        self.write("Changed.esp", F.plugin(["Base.esm"]))
        self.order("Base.esm", "Good.esp", "Other.esp", "Changed.esp")
        listed = bt.Masterlist({"plugins": [{"name": n, "dirty": [{"crc": crc, "itm": 1}]} for n, crc in (("Good.esp", hex(zlib.crc32(good))), ("other.esp", zlib.crc32(other)), ("Changed.esp", "0x1"))]})
        self.ctx.tools = self.base
        with mock.patch.object(bt, "load_masterlist", return_value=listed), mock.patch.object(v, "qac_allowlist", return_value={"good.esp", "changed.esp"}):
            self.assertEqual({"clean": ["Good.esp"], "left": ["Other.esp"]}, v.dirty_plugins(self.ctx))
        data = json.loads(v.QAC_ALLOWLIST.read_text(encoding="utf-8"))
        vetted, refused = ({r["plugin"].casefold() for r in data[k]} for k in ("plugins", "refused"))
        self.assertTrue(vetted and refused and not vetted & refused and vetted <= v.qac_allowlist() and not any(n.startswith("cc") for n in vetted))
    def test_overwrite_menu_settings_that_beat_ours_are_moved_out(self):
        put = lambda rel, text: ((p := self.mo2 / rel).parent.mkdir(parents=True, exist_ok=True), p.write_text(text, encoding="utf-8"))
        presets = {"__policy__": {"required": ["Need"], "intentional_owners": {}, "defaults_ok": {"Vetted": "why"}}, "Need": {}, "Ours": {}}
        for menu in ("Need", "Ours", "Vetted", "Free"): put(f"mods/Pack/MCM/Config/{menu}/settings.ini", "[A]\nb=1\nc=2.0\n")
        put("mods/Pack/MCM/Settings/Ours.ini", "[A]\nb=5\n")
        want = {"Gone.ini": ("b=1", "SETTINGS_OF_NO_INSTALLED_MOD"), "Vetted.ini": ("b=0", "SETTINGS_BEAT_MANAGED_VALUE"), "Ours.ini": ("b=1", "SETTINGS_BEAT_MANAGED_VALUE"),
                "Free.ini": ("b=0", None), "Need.ini": ("b=0", None), "States.json": ("{}", None)}  # an unmanaged menu, one the MCM step adopts, player data
        for name, (line, _why) in want.items(): put(f"overwrite/MCM/Settings/{name}", f"[A]\n{line}\nc=2\n")
        put("overwrite/Saves/a.ess", "save")
        import modops_mcm
        ours = lambda: [modops_mcm.player_choice(self.ctx, p, ours=True) for p in (self.mo2 / "overwrite/MCM/Settings").glob("*.ini")]  # left by our own game session
        ours()
        with mock.patch("modops_mcm._load_presets", return_value=presets):
            self.assertEqual({k: why for k, (_l, why) in want.items() if why}, {r["path"].rsplit("/", 1)[1]: r["reason"] for r in v.scan(self.ctx, [])})
            self.assertEqual(3, len(v.quarantine(self.ctx, [])["moved"]))
            self.assertEqual([], v.scan(self.ctx, []))
        self.assertEqual({"Free.ini", "Need.ini", "States.json", "a.ess"}, {p.name for p in (self.mo2 / "overwrite").rglob("*") if p.is_file()})
        self.assertTrue((self.mo2 / "mods" / v.OW_QUARANTINE_MOD / "MCM/Settings/Gone.ini").is_file())  # kept 30 days with its receipt
        put("overwrite/MCM/Settings/Vetted.ini", "[A]\nb=1\nc=2\n")
        ours()
        with mock.patch("modops_mcm._load_presets", return_value=presets):
            self.assertEqual([], v.scan(self.ctx, []))
            put("overwrite/MCM/Settings/Ours.ini", "[A]\nb=1\n")
            ours()
            for line, want in (("b=1", ["SETTINGS_BEAT_MANAGED_VALUE"]), ("b=2", []), ("b=1", [])):  # what our own game session left; the owner's change; his choice stays
                put("overwrite/MCM/Settings/Ours.ini", f"[A]\n{line}\n")
                self.assertEqual(want, [r["reason"] for r in v.scan(self.ctx, [])])
    def test_a_plugin_is_scanned_once_while_its_bytes_stay(self):
        path = self.mod / "Base.esm"
        os.utime(path, (t := path.stat().st_mtime - 5, t))
        with mock.patch.object(v, "iter_records", wraps=v.iter_records) as walk:
            first, again = v.vmad_scan_plugin(path), v.vmad_scan_plugin(path)
            self.assertEqual((first, 1), (again, walk.call_count))
            self.write("Base.esm", F.plugin(esm=True))
            self.assertNotEqual((first["records"], 1), (v.vmad_scan_plugin(path)["records"], walk.call_count))

class Order(unittest.TestCase):
    def guard(self, mods):
        """{mod: {path: bytes}}, highest priority first -> (order, moves)"""
        with tempfile.TemporaryDirectory() as d:
            for name, files in mods.items():
                for rel, data in files.items():
                    (p := Path(d) / "mods" / name / rel).parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(data)
            order, off, _moves = sort.vfs_ui_map_guard(d, list(mods))
            return order, sort.script_conflicts(Path(d) / "mods", order[::-1]), off
    pex = staticmethod(lambda built, body=b"": b"\xfa\x57\xc0\xde\3\2\0\1" + struct.pack(">Q", built * 86400) + (body or str(built).encode()))
    def test_older_scripts_step_down(self):
        pex, plug = self.pex, lambda *own: P.t12_conflict_patch_plugin([], masters=own)
        order, rows, off = self.guard({"Old Mine": {"Scripts/Mine.pex": pex(100)}, "Middle": {"textures/a.dds": b"x"}, "New Mine": {"scripts/mine.pex": pex(900)}})
        self.assertEqual((["New Mine", "Old Mine", "Middle"], {}), (order, off))
        for name, extra, winner in (("another file would change hands", {"meshes/a.nif": b"x"}, {"Mesh": {"meshes/a.nif": b"y"}}), ("translated copy between", {}, {"CHT - Mine": {"scripts/mine.pex": pex(100, b"zh")}}),
                                    ("another script would become older", {"scripts/b.pex": pex(100)}, {"Newer B": {"scripts/b.pex": pex(500)}})):
            mods = {"Old Mine": {"scripts/mine.pex": pex(100)}, **winner, "New Mine": {"scripts/mine.pex": pex(900), **extra}}
            with self.subTest(name):
                order, rows, _ = self.guard(mods)
                self.assertEqual((list(mods), [("Old Mine", "New Mine")]), (order, [(r["winner"], r["expected"]) for r in rows if r["winner"] != r["expected"]]))
        order, rows, _ = self.guard({"Base": {"base.esp": plug(), "scripts/q.pex": pex(900)}, "Addon": {"addon.esp": plug("Base.esp"), "scripts/q.pex": pex(100)}})
        self.assertEqual((["Addon", "Base"], "ADDON_OF_THE_OTHERS"), (order, rows[0]["rule"]))  # the add-on wins although its build is older
        for loader in ({"scripts/menu.pex": pex(900), "MCM/Config/base/settings.ini": b""}, {"scripts/menu.pex": pex(995)}):  # a settings loader wins by its menu folder, or as a mod that only replaces scripts
            self.assertEqual(["Loader", "Base"], self.guard({"Base": {"base.esp": plug(), "scripts/menu.pex": pex(1000)}, "Loader": loader})[0])
        self.assertEqual(["Base", "Old Fix"], self.guard({"Base": {"base.esp": plug(), "scripts/menu.pex": pex(1000)}, "Old Fix": {"scripts/menu.pex": pex(500)}})[0])
    def test_fix_goes_above_its_base_across_a_translation(self):
        mods = {"BnP Skin 4K": {"textures/a.dds": b"1"}, "CHT - Something": {"interface/a.txt": b""}, "BnP Skin 2.2 Fix": {"textures/a.dds": b"2"}}
        self.assertEqual(["BnP Skin 2.2 Fix", "BnP Skin 4K", "CHT - Something"], self.guard(mods)[0])
        mods["BnP Skin 2.2 Fix"]["skin.esp"] = b""  # its text would hide the translation
        self.assertEqual(list(mods), self.guard(mods)[0])
    def test_sharper_pbr_pack_ranks_higher(self):
        with tempfile.TemporaryDirectory() as d:
            def rank(size, *names):
                root = Path(d) / f"{size} {len(names)}"
                for n in names or ("wall.dds",):
                    (p := root / "textures/pbr/arch" / n).parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"DDS " + u32(124, 0, size if not n.endswith("_n.dds") else 16, size if not n.endswith("_n.dds") else 16))
                return sort.quality_vfs_rank("Rocks PBR", root=root)
            ranks = [rank(8192), rank(4096, "a.dds", "a_n.dds", "b_n.dds"), rank(2048), rank(512)]
            self.assertEqual((sorted(set(ranks)), True), (ranks, ranks[0] == 0 and ranks[-1] < sort.quality_vfs_rank("Vanilla PBR AIO")))

class Face(O.Base):
    def test_mesh_that_fits_the_winner_is_left_alone(self):
        O.write_plugin(self.game / SKY, [], {b"RACE": {O.RACE: O.race_record()}, b"HDPT": {O.HEAD_DEFAULT: [(b"EDID", b"PlainHair\0"), (b"MODL", b"a.nif\0"), (b"PNAM", O.u32(0))], O.HEAD_HAIR: [(b"EDID", b"OldHair\0"), (b"MODL", b"b.nif\0"), (b"PNAM", O.u32(1))], 0x212: [(b"EDID", b"NoGash\0"), (b"PNAM", O.u32(5))]}, b"NPC_": self.skyrim})
        self.mod("Winner", "Winner.esp", O.npc(parts=(O.HEAD_DEFAULT, 0x212)))
        rels = [n.replace("\\", "/") for n in (O.facegeom(SKY.casefold(), O.NPC), O.tint(SKY.casefold(), O.NPC))]
        def flagged(mesh):
            for rel in rels:
                (p := self.mods / "Faces" / rel).parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(mesh)
            (self.base / "modlist.txt").write_text("+Faces\n+Winner\n", encoding="utf-8")
            (self.base / "plugins.txt").write_text("*Skyrim.esm\n*Winner.esp\n", encoding="utf-8")
            like = {"mods_dir": self.mods, "mods_lowest_first": ["Winner", "Faces"], "game_data": self.game, "plugin_names": self.names}
            return len(ff.detect(ff._load_order(like))), ff.fingerprint(like, self.base, self.base)
        old, new = flagged(b"..OldHair.."), flagged(b"..PlainHair....")
        self.assertEqual((1, 0), (old[0], new[0]))
        self.assertNotEqual(old[1], new[1])  # a replaced face mesh is an input

class Outdoors(P.T12ConflictPatchEnv, unittest.TestCase):
    """Generated strips of exterior cells (0,0), (1,0)...: heights come from one function of x, so an untouched border always closes."""
    WORLD, BASES = 0x3C, 0x900
    ref = staticmethod(lambda i, x, z_=0.0, base=0x900, more=(), flags=0, y=64.0: record("REFR", i, [sub("NAME", u32(base)), *more, sub("DATA", struct.pack("<6f", x, y, z_, 0, 0, 0))], flags=flags))
    def land(self, cell, height):
        rows = [[int(height(cell * 4096 + 128 * i)) // 8 for i in range(33)]] * 33
        steps = [d for r, row in enumerate(rows) for d in (row[0] - rows[r - 1][0] if r else 0, *(b - a for a, b in zip(row, row[1:])))]
        return record("LAND", 0x700 + cell, [sub("DATA", u32(1)), sub("VHGT", struct.pack("<f1089b3x", rows[0][0], *steps)), sub("BTXT", u32(0x900, 0))])
    def plug(self, cells, own=(SKY,)):
        body = b"".join(record("CELL", 0x600 + c, [sub("DATA", b"\2\0"), sub("XCLC", struct.pack("<iiI", c, 0, 0))]) + group(u32(0x600 + c), group(u32(0x600 + c), b"".join(r), 9), 6) for c, r in cells.items())
        bases = [group("STAT", record("STAT", 0x900, [sub("EDID", z("Crate")), sub("OBND", struct.pack("<6h", -30, -30, 0, 30, 30, 9))]) + record("STAT", 0x901, [sub("EDID", z("House")), sub("OBND", struct.pack("<6h", -600, -30, 0, 600, 30, 9))])), group("TREE", record("TREE", 0x902, [sub("EDID", z("Pine")), sub("OBND", struct.pack("<6h", -9, -9, 0, 9, 9, 9))]))] if not own else []
        return P.t12_conflict_patch_plugin([*bases, group("WRLD", record("WRLD", self.WORLD, [sub("EDID", z("Tamriel"))]) + group(u32(self.WORLD), group(u32(0), group(u32(0), body, 5), 4), 1))], own)
    def play(self, game, **mods):
        self.setUp()
        self.game_plugin(SKY, self.plug(game, ()))
        for name, data in mods.items(): self.mod(name, {name + ".esp": data if isinstance(data, bytes) else self.plug(data)})
        return self.execute([*mods][::-1], [n + ".esp" for n in mods])
    def test_ground_follows_the_objects_that_stand_on_it(self):
        rnd, flat = random.Random(6), lambda x: 0
        for round_ in range(8):
            start, end = rnd.randint(0, 1) * 4096 + 1000, 9000 + rnd.randint(0, 2000)
            hill = lambda x: 80 * min(6, max(0, min(x - start, end - x) // 128))
            stand, over = {c for c in range(3) if rnd.random() < .6}, {c for c in range(3) if rnd.random() < .7} | {1}
            objects = lambda c: [self.ref(0x01000800 + 16 * c + i, x, hill(x)) for i, x in enumerate(range(c * 4096 + 600, c * 4096 + 4000, 600))] if c in stand else []
            real = round_ % 4 == 3  # the later mod has its own idea of the ground
            res, order, vis = self.play({c: [self.land(c, flat)] for c in range(3)}, Hill={c: [self.land(c, hill), *objects(c)] for c in range(3)}, Later={c: [self.land(c, (lambda x: -hill(x)) if real else flat)] for c in over})
            changed = lambda c: any(hill(c * 4096 + 128 * i) for i in range(33))
            want = set() if real else {c for c in stand & over if any(hill(x) >= 24 for x in range(c * 4096 + 600, c * 4096 + 4000, 600))}
            for _ in range(3): want |= {c for c in over - want if not real and changed(c) and any(n in want and hill(max(c, n) * 4096) > 16 for n in (c - 1, c + 1))}
            got = {i["land"]["rk"][1] - 0x700: i for _k, i in res["items"] if i.get("land")}
            with self.subTest(round_=round_, stand=stand, over=over): self.assertEqual((want, [[c, 0, "Hill.esp"] for c in sorted(want)], real and bool(stand & over)), (set(got), res["world"]["ground_moved"], any(r["ground_of"] == "Later.esp" and r["objects_of"] == ["Hill.esp"] for r in res["world"]["landscape"])))
            if want:  # the whole record, valid, below the winning cell
                path, info, _data = self.written(res, order, vis)
                self.assertEqual({0x700 + c for c in want} | {0x600 + c for c in want} | {self.WORLD}, {k[1] for k in info["keys"]})
    def test_two_mods_at_one_spot(self):
        spots = [300 * i for i in range(1, 7)]
        small = lambda n=6, **kw: {0: [self.ref(0x01000800 + i, x + 9, **kw) for i, x in enumerate(spots[:n])]}
        big = {0: [self.ref(0x01000800 + i, 300 * i + 300) for i in range(12)]}
        for name, other, hidden, left in (("crates", small(), 6, 0), ("few", small(4), 0, None), ("scripted", small(more=[sub("VMAD", b"")]), 0, 6), ("persistent", small(flags=0x400), 0, 6), ("houses", small(base=0x901), 0, 6),
                                          ("already off", small(flags=0x800), 0, None), ("its add-on", self.plug(small(), (SKY, "Big.esp")).replace(u32(0x01000800), u32(0x02000800)), 0, None)):
            with self.subTest(name):
                res, *_ = self.play({0: []}, Big=big, Small=other)
                self.assertEqual((hidden, left), (len(res["hidden"]), res["world"]["furniture"][0]["left"] if res["world"]["furniture"] else None))
                self.assertTrue(all(r["shown_by"] == "Small.esp" for r in res["hidden"]))
    def test_hidden_decoration_leaves_no_hole_and_nothing_floating(self):
        big = {0: [self.ref(0x01000800 + i, 300 * i + 300) for i in range(12)]}
        crates = [self.ref(0x01000800 + i, 300 * i + 309) for i in range(6)]
        script = [sub("VMAD", b"")]
        for name, more, hidden, left in (("a pile that goes whole", self.ref(0x01000900, 309, 9), 7, 0), ("a scripted cup keeps its crate", self.ref(0x01000900, 309, 9, more=script), 5, 2), ("a cup beside it", self.ref(0x01000900, 309, 9, more=script, y=164.0), 6, 0)):
            with self.subTest(name):
                res, *_ = self.play({0: []}, Big=big, Small={0: [*crates, more]})
                self.assertEqual((hidden, left), (len(res["hidden"]), res["world"]["furniture"][0]["left"]))
        tree = [self.ref(0x01000880, 312, base=0x902)]  # stands in crate 1 of the smaller mod, which goes anyway
        shown = self.play({0: []}, Big={0: big[0] + tree}, Small={0: crates})[0]["hidden"]
        self.assertEqual({"Small.esp"}, {r["shown_by"] for r in shown})
    def test_moved_ground_keeps_generated_cell_data(self):
        cell = lambda more: record("CELL", 0x600, [sub("DATA", b"\2\0"), sub("XCLC", struct.pack("<iiI", 0, 0, 0)), *more])
        hill = lambda x: 80 if 1000 < x < 3000 else 0
        made = P.t12_conflict_patch_plugin([group("WRLD", record("WRLD", self.WORLD, [sub("EDID", z("Tamriel"))]) + group(u32(self.WORLD), group(u32(0), group(u32(0), cell([sub("TVDT", b"fresh")]), 5), 4), 1))], (SKY,))
        self.play({0: [self.land(0, lambda x: 0)]}, Hill={0: [self.land(0, hill), *(self.ref(0x01000800 + i, 1500 + 200 * i, 80) for i in range(5))]}, Later={0: [self.land(0, lambda x: 0)]}, Occlusion=made)
        res, order, vis = self.execute(["Occlusion", "Later", "Hill"], ["Hill.esp", "Later.esp", "Occlusion.esp"], generated=("Occlusion.esp",))
        [item] = [i for _k, i in res["items"] if i.get("land")]
        self.assertEqual([b"fresh"], self.raw(item["subs"], "TVDT"))
        before = cp.fingerprint(order, vis)
        vis["occlusion.esp"]["path"].write_bytes(made.replace(b"fresh", b"newer"))
        self.assertNotEqual(before, cp.fingerprint(order, vis))  # new LOD plugins make the patch run again
    def test_swap_file_belongs_to_the_receipt_and_the_report_names_the_pairs(self):
        import modops, modops_done as done
        big, small = {0: [self.ref(0x01000800 + i, 300 * i + 300) for i in range(12)]}, {0: [self.ref(0x01000800 + i, 300 * i + 309, more=[sub("VMAD", b"")] if i > 4 else []) for i in range(6)]}
        self.play({0: []}, Big=big, Small=small)
        ini = self.mo2 / "mods" / cp.MOD_NAME / "BaseObjectSwapper/ModOps - Conflict Patch_SWAP.ini"
        with mock.patch.object(modops, "BASE_MASTERS", (SKY,)):
            run = lambda: modops.generate_conflict_patch(self.ctx)["status"]
            self.assertEqual(("EMPTY", "CURRENT"), (run(), run()))
            text = ini.read_bytes()
            for damage in (ini.unlink, lambda: ini.write_text("mine", encoding="utf-8")):
                damage()
                self.assertEqual(("EMPTY", text), (run(), ini.read_bytes()))
        for lang, word in (("zh", "擺設重疊 1 組"), ("en", "objects 1,")):
            self.ctx.lang = lang
            line = done._world_conflicts(self.ctx)
            self.assertTrue(word in line and "Big.esp + Small.esp" in line and line in getattr(done, "_summary_" + lang)([], "DONE", {"world_conflicts": line, "pagefile": {}}), line)
    def test_navmesh_borders(self):
        nav = lambda i, *links: record("NAVM", i, [sub("NVNM", struct.pack("<4I", 12, 0, self.WORLD, 0) + u32(0) + u32(2) + bytes(32) + u32(len(links)) + b"".join(struct.pack("<IIh", 0, o, t) for o, t in links))])
        res, *_ = self.play({0: [nav(0x500, (0x501, 0)), nav(0x501, (0x500, 1), (0x502, 0)), nav(0x502)]}, A={0: [nav(0x500), nav(0x501, (0x502, 0))]}, B={0: [nav(0x500, (0x501, 5))]})
        self.assertEqual([{"mods": ["A.esp", "B.esp"], "borders": 1, "triangle": 1, "cells": [(0, 0)], "swap": -1}], res["world"]["navmesh"])  # the official 501-502 border was already broken

class AnimationOrder(unittest.TestCase):
    def test_unconditional_means_no_condition_that_is_switched_on(self):
        on, off = {"condition": "IsFemale"}, {"condition": "IsMale", "disabled": True}
        for conditions, free in (([], True), ([off], True), ([off, off], True), ([on], False), ([off, on], False), (None, True)):
            with tempfile.TemporaryDirectory() as d:
                (p := Path(d) / "config.json").write_text(json.dumps({"name": "s", "priority": 5, "conditions": conditions}), encoding="utf-8")
                folder = "meshes/actors/character/animations/openanimationreplacer/m/s/"
                self.assertEqual([free], [r["open"] for r in oar.submods([("Mod", [(folder + "config.json", str(p), 1, 1), (folder + "idle.hkx", "", 1, 1)])])], conditions)
    def test_no_silent_submods_and_no_foreign_file_touched(self):
        rnd = random.Random(16)
        for round_ in range(15):
            with tempfile.TemporaryDirectory() as d:
                base, trees = "meshes/actors/character/animations/", []
                for n in range(rnd.randint(2, 6)):
                    rows, mod = [], f"Mod {n}"
                    for i in range(rnd.randint(1, 3)):
                        folder = f"{base}openanimationreplacer/m{n}/s{i}/"
                        doc = {"name": "s", "priority": rnd.choice((3, 100, 100, 500, 900, 68000)), "conditions": rnd.choice(([], [], [{"condition": "IsFemale"}], [{"condition": "IsFemale", "disabled": True}]))}
                        (p := Path(d) / "mods" / mod / folder / "config.json").parent.mkdir(parents=True)
                        p.write_text(json.dumps(doc), encoding="utf-8")
                        rows += [(folder + "config.json", str(p), 1, 1)] + [(folder + clip, "", 1, 1) for clip in ("idle.hkx", "run.hkx", "_variants_walk/1.hkx") if rnd.random() < .7]
                    trees.append((mod, rows))
                before, ctx = {p: p.read_bytes() for p in Path(d).rglob("*.json")}, SimpleNamespace(mo2=Path(d))
                rows = oar.submods(trees)
                (moved, _silent), result = oar.order(rows), oar.apply(ctx, trees)
                now = lambda r: moved.get(r["folder"], r["priority"])
                for a, b in itertools.permutations(rows, 2):
                    if not a["files"] & b["files"]: continue
                    with self.subTest(round_=round_, a=a, b=b):
                        if a["open"] and not b["open"] and a["owner"] != b["owner"] and b["priority"] >= oar.FALLBACK: self.assertLess(now(a), now(b))
                        if a["open"] and b["open"] and a["priority"] > b["priority"]: self.assertGreater(now(a), now(b))
                self.assertTrue(all(r["open"] for r in rows if r["folder"] in moved) and before == {p: p.read_bytes() for p in before} and result["changed"] == len(moved) and oar.apply(ctx, trees)["changed"] == 0)
                made = Path(d) / "mods" / oar.MOD_NAME
                self.assertEqual(moved, {p.parent.relative_to(made).as_posix(): json.loads(p.read_bytes())["priority"] for p in made.rglob("user.json")})
                for p in (yours := list(made.rglob("user.json"))[:1]): p.write_text('{"priority": 5}', encoding="utf-8")  # the player saved in game
                self.assertEqual(0, oar.apply(ctx, trees)["changed"])
                oar.apply(ctx, [])
                self.assertEqual({p: b'{"priority": 5}' for p in yours}, {p: p.read_bytes() for p in made.rglob("user.json")})
