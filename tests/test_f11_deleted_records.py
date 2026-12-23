"""F11: deleted navmeshes and references across the load order, its caches and QuickAutoClean."""
import datetime, json, os, struct, tempfile, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_deleted_records as dr, modops_fastpath

DELETED = 0x20
sr = lambda tag, val: tag + struct.pack("<H", len(val)) + val
group = lambda label, payload, gtype=0: struct.pack("<4sI4sI", b"GRUP", len(payload) + 24, label, gtype) + b"\0" * 8 + payload

def record(tag, formid, flags=0, *, compressed=False):
    body = sr(b"EDID", b"x\0")
    if compressed:
        body, flags = struct.pack("<I", len(body)) + zlib.compress(body), flags | 0x40000
    return struct.pack("<4sIIIIHH", tag, len(body), flags, formid, 0, 44, 0) + body

def plugin(masters=(), *, esm=False, light=False, navm=b"", refs=b""):
    tes4 = sr(b"HEDR", struct.pack("<fII", 1.71, 1, 0)) + b"".join(sr(b"MAST", m.encode("cp1252") + b"\0") + sr(b"DATA", b"\0" * 8) for m in masters)
    head = struct.pack("<4sIIIIHH", b"TES4", len(tes4), (1 if esm else 0) | (0x200 if light else 0), 0, 0, 44, 0)
    return head + tes4 + (group(b"CELL", group(b"\0\0\0\0", group(b"\0\0\0\0", navm, 9), 6)) if navm else b"") + (group(b"CELL", group(b"\0\0\0\0", group(b"\0\0\0\0", refs, 8), 6)) if refs else b"")

class DeletedRecordsBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="f11-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.mo2, self.profile, self.mod = self.base / "MO2", self.base / "MO2" / "profiles" / "Main", self.base / "MO2" / "mods" / "Pack"
        self.profile.mkdir(parents=True)
        self.mod.mkdir(parents=True)
        (self.profile / "modlist.txt").write_text("+Pack\n", encoding="utf-8")
        self.ctx = SimpleNamespace(mo2=self.mo2, profile_dir=self.profile, game=None, catalogue=None, dry=False)
        self.write("Base.esm", plugin(esm=True, navm=record(b"NAVM", 0x000800) + record(b"NAVM", 0x000801), refs=record(b"REFR", 0x000900) + record(b"REFR", 0x000901)))

    def write(self, name, data):
        p = self.mod / name
        old = p.stat().st_mtime_ns if p.exists() else 0
        p.write_bytes(data)
        st = p.stat()
        if st.st_mtime_ns <= old:
            os.utime(p, ns=(st.st_atime_ns, old + 1_000_000))

    order = lambda self, *names: (self.profile / "plugins.txt").write_text("".join(f"*{n}\n" for n in names), encoding="utf-8")

class WinnerAndCacheTests(DeletedRecordsBase):
    def test_winners_overrides_udr_esl_and_fastpath_seal(self):
        self.order("Base.esm")
        self.ctx.dry = True
        self.assertEqual((None, False), (modops.go_deleted_records_gate(self.ctx), (self.profile / dr.REPORT).exists()))
        self.ctx.dry = False
        self.write("A.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800, DELETED)))
        self.order("Base.esm", "A.esp")
        rep = dr.run(self.ctx)
        [row] = rep["navmesh"]["winning_deleted"]
        self.assertEqual(("FAIL", ("A.esp", "Pack", "NAVM", "00000800", "Base.esm", "000800"), True),
                         (rep["status"], (row["plugin"], row["provider"], row["type"], row["form_id"], row["origin"], row["object_id"]), (self.profile / dr.REPORT).is_file()))
        with self.assertRaisesRegex(modops.ModopsError, r"A\.esp 00000800"):
            modops.go_deleted_records_gate(self.ctx)
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800)))
        self.order("Base.esm", "A.esp", "B.esp")
        rep = dr.run(self.ctx)
        [ov] = rep["navmesh"]["overridden_deleted"]
        self.assertEqual(("PASS", [], ("A.esp", "B.esp"), "PASS"), (rep["status"], rep["navmesh"]["winning_deleted"], (ov["plugin"], ov["overridden_by"]), modops.go_deleted_records_gate(self.ctx)["status"]))
        self.write("A.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800)))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800, DELETED, compressed=True)))
        self.assertEqual(["B.esp"], [r["plugin"] for r in dr.run(self.ctx)["navmesh"]["winning_deleted"]])
        self.write("Dawnguard.esm", plugin(["Base.esm"], esm=True, navm=record(b"NAVM", 0x000801, DELETED)))
        self.order("Base.esm", "Dawnguard.esm")
        rep = dr.run(self.ctx)
        [off] = rep["navmesh"]["official_winning_deleted"]
        self.assertEqual(("WARN", [], ("Dawnguard.esm", "Pack"), "WARN"), (rep["status"], rep["navmesh"]["winning_deleted"], (off["plugin"], off["provider"]), modops.go_deleted_records_gate(self.ctx)["status"]))
        (self.mod / "Dawnguard.esm").unlink()
        self.write("A.esp", plugin(["Base.esm"], refs=record(b"REFR", 0x000900, DELETED) + record(b"ACHR", 0x000901, DELETED)))
        self.write("B.esp", plugin(["Base.esm"], refs=record(b"ACHR", 0x000901)))
        self.order("Base.esm", "A.esp", "B.esp")
        rep = dr.run(self.ctx)
        self.assertEqual(("WARN", 1, 1, {"A.esp": 1}, "REFR", "WARN"), (rep["status"], rep["udr"]["winning"], rep["udr"]["overridden"], rep["udr"]["by_plugin"], rep["udr"]["winning_sample"][0]["type"], modops.go_deleted_records_gate(self.ctx)["status"]))
        self.write("L.esp", plugin(["Base.esm"], light=True, navm=record(b"NAVM", 0x000800, DELETED)))
        self.order("Base.esm", "L.esp")
        rep = dr.run(self.ctx)
        self.assertEqual(("FAIL", [("L.esp", "Base.esm", "000800")]), (rep["status"], [(r["plugin"], r["origin"], r["object_id"]) for r in rep["navmesh"]["winning_deleted"]]))
        self.write("Fix.esp", plugin(["Base.esm"], light=True, navm=record(b"NAVM", 0x000800)))
        self.order("Base.esm", "L.esp", "Fix.esp")
        rep = dr.run(self.ctx)
        self.assertEqual(("PASS", ["Fix.esp"]), (rep["status"], [r["overridden_by"] for r in rep["navmesh"]["overridden_deleted"]]))
        self.ctx.game = self.base / "game"
        self.order("Base.esm")
        self.assertEqual("PASS", modops.go_deleted_records_gate(self.ctx)["status"])
        self.ctx._go_report, done = {"result": "VERIFY_PASS"}, {"rows": [{"id": "lod", "status": "DONE"}]}
        receipt = modops_fastpath.final_seal(self.ctx, [], 0, done)
        self.assertTrue(receipt.is_file())
        self.write("Bad.esp", b"not a plugin")
        self.order("Base.esm", "Bad.esp")
        rep_bad = modops.go_deleted_records_gate(self.ctx)
        self.assertEqual(("UNVERIFIED", ["Bad.esp"], None, False),
                         (rep_bad["status"], [u["plugin"] for u in rep_bad["unreadable"]], modops_fastpath.final_seal(self.ctx, [], 0, done), receipt.exists()))

    def test_cache_invalidation_and_keying(self):
        self.write("A.esp", plugin(["Base.esm"], refs=record(b"REFR", 0x000900, DELETED)))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000801)))
        self.order("Base.esm", "A.esp", "B.esp")
        def counted():
            with mock.patch.object(dr, "scan_plugin", wraps=dr.scan_plugin) as scan:
                return dr.run(self.ctx), scan.call_count
        r1, s1 = counted()
        r2, s2 = counted()
        self.assertEqual((("MISS", 3), ("HIT", 0), r1["load_order_hash"], r1["udr"]), ((r1["cache"]["load_order"], s1), (r2["cache"]["load_order"], s2), r2["load_order_hash"], r2["udr"]))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000801, DELETED)))
        r3, s3 = counted()
        self.assertTrue(r1["load_order_hash"] != r3["load_order_hash"] and (r3["cache"]["load_order"], s3, r3["cache"]["plugins_from_cache"], r3["status"]) == ("MISS", 1, 2, "FAIL"))
        self.order("Base.esm", "B.esp", "A.esp")
        r4, s4 = counted()
        self.assertTrue(r3["load_order_hash"] != r4["load_order_hash"] and (r4["cache"]["load_order"], s4) == ("MISS", 0))
        self.write("A.esp", plugin(["Base.esm"]))
        counted()
        self.assertEqual(3, len(json.loads((self.profile / dr.CACHE).read_text(encoding="utf-8"))["plugins"]))
        own = plugin(["Base.esm"], navm=record(b"NAVM", 0x01000805, DELETED))
        self.write("Own.esp", own)
        self.order("Base.esm", "Own.esp")
        self.assertEqual(["Own.esp"], [r["origin"] for r in counted()[0]["navmesh"]["winning_deleted"]])
        (self.mod / "Own.esp").unlink()
        self.write("Renamed.esp", own)
        self.order("Base.esm", "Renamed.esp")
        r_ren, s_ren = counted()
        self.assertEqual((1, ["Renamed.esp"]), (s_ren, [r["origin"] for r in r_ren["navmesh"]["winning_deleted"]]))

class QuickAutoCleanAndXeditTests(FakeMO2, unittest.TestCase):
    def test_qac_allowlist_receipts_overwrite_and_official_masters(self):
        self.assertTrue({"update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"} <= dr.qac_allowlist())
        cfg = self.base / "qac.json"
        cfg.write_text(json.dumps({"plugins": [{"plugin": "Vetted.esp", "reason": "known ITMs"}]}), encoding="utf-8")
        allowed = dr.qac_allowlist(cfg)
        self.assertTrue("update.esm" in allowed and "vetted.esp" in allowed and "skyrim.esm" not in allowed)
        cfg.write_text(json.dumps({"plugins": [{"plugin": "NoReason.esp"}]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "reason"):
            dr.qac_allowlist(cfg)
        owner = self.mo2 / "mods" / "Owner"
        owner.mkdir()
        (owner / "Owner.esp").write_bytes(b"TES4" + bytes(24))
        with mock.patch.object(modops.subprocess, "Popen") as ex_skip:
            rows = modops.run_quick_auto_clean(self.ctx, ["Owner.esp"], ["Owner"], allowlist=["Owner.esp"])
        self.assertEqual(("NO_INSTALL_RECEIPT", 0), (rows[0]["reason"], ex_skip.call_count))
        folder = self.mo2 / "mods" / "Dirty"
        folder.mkdir()
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(24))
        (folder / "Other.esp").write_bytes(b"TES4" + bytes(24))
        rec_p, exe = folder / ".modops-install.json", self.base / "SSEEdit.exe"
        rec_p.write_text(json.dumps({"name": "Dirty", "sha256": "a" * 64}), encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        exe.write_bytes(b"fake")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen") as ex:
            ex.return_value.wait.return_value = 0
            first = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp", "Other.esp"], ["Dirty"], allowlist=["Dirty.esp"])
            second = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
            self.assertEqual(1, ex.call_count)
        stored = json.loads(rec_p.read_text(encoding="utf-8"))
        self.assertEqual((["RAN", "SKIP"], "NOT_ALLOWLISTED", "CURRENT", "a" * 64, modops.sha256(folder / "Dirty.esp")),
                         ([r["status"] for r in first], first[1]["reason"], second[0]["status"], stored["sha256"], stored["quick_auto_clean"]["dirty.esp"]["after_sha256"]))
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(25))
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen") as ex:
            ex.return_value.wait.return_value = 0
            third = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
        self.assertEqual(("RAN", 1), (third[0]["status"], ex.call_count))
        rec_p.write_text(json.dumps({"name": "Dirty"}), encoding="utf-8")
        ov = self.mo2 / "overwrite" / "Dirty.esp"
        into_ov = lambda *a, **k: (ov.parent.mkdir(parents=True, exist_ok=True), ov.write_bytes(b"TES4" + bytes(20)), mock.MagicMock(wait=mock.Mock(return_value=0)))[-1]
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen", side_effect=into_ov) as ex:
            f_ov = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
            s_ov = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
        st_ov = json.loads(rec_p.read_text(encoding="utf-8"))["quick_auto_clean"]["dirty.esp"]
        self.assertEqual((1, ("UNVERIFIED", "OUTPUT_IN_OVERWRITE"), ("SKIP", "OUTPUT_IN_OVERWRITE"), (modops.sha256(folder / "Dirty.esp"), modops.sha256(ov), "OUTPUT_IN_OVERWRITE")),
                         (ex.call_count, (f_ov[0]["status"], f_ov[0]["reason"]), (s_ov[0]["status"], s_ov[0]["reason"]), (st_ov["before_sha256"], st_ov["overwrite_sha256"], st_ov["output"])))
        ov.unlink()
        data, calls = self.game / "Data", []
        for n in ("Update.esm", "Dawnguard.esm", "Skyrim.esm"):
            (data / n).write_bytes(b"TES4" + n.encode())
        sources = {n: modops.sha256(data / n) for n in ("Update.esm", "Dawnguard.esm", "Skyrim.esm")}
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# Generated\n+Other\n", encoding="utf-8")
        def xedit_clean(cmd, **kw):
            pl = cmd[-2].split()[-1]
            calls.append(pl)
            out = self.mo2 / "overwrite" / pl
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"CLEANED" + pl.encode())
            return mock.MagicMock(wait=mock.Mock(return_value=0))
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen", side_effect=xedit_clean):
            c1, c2 = modops.clean_official_masters(self.ctx), modops.clean_official_masters(self.ctx)
        cmod = self.mo2 / "mods" / modops.CLEAN_MASTERS_MOD
        self.assertEqual((["RAN", "RAN", "SKIP", "SKIP"], ["CURRENT", "CURRENT", "SKIP", "SKIP"], 2, b"CLEANEDUpdate.esm", False, sources, False, ["# Generated", "+" + modops.CLEAN_MASTERS_MOD, "+Other"]),
                         ([r["status"] for r in c1], [r["status"] for r in c2], len(calls), (cmod / "Update.esm").read_bytes(), (cmod / "Skyrim.esm").exists(), {n: modops.sha256(data / n) for n in sources}, (self.mo2 / "overwrite" / "Update.esm").exists(), (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()))
        (data / "Update.esm").write_bytes(b"TES4 patched")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), mock.patch.object(modops.subprocess, "Popen", side_effect=xedit_clean):
            c3 = modops.clean_official_masters(self.ctx)
        self.assertEqual(("RAN", 3), (c3[0]["status"], len(calls)))
    def test_a_first_start_of_xedit_asks_nothing(self):
        """2026-12-24: on settings from the day before, xEdit stood at "You have started the 64bit version" and nobody was there to click."""
        import configparser
        from modops_stability import prepare_xedit
        view, day = self.base / "Plugins.sseviewsettings", datetime.date(2026, 11, 30)
        answers = {"init": {"firststart": "1", "first64start": "0"}, "options": {"showtip": "0", "nogithubcheck": "1", "nonexusmodscheck": "1"},
                   "developermessage": {"version": "99999999", "lastshownon": "46356"}}
        for before, kept in (("", {}), ("\ufeff[frmMain]\nLeft=1\n\n[DeveloperMessage]\nLastShownOn=46261\nVersion=0\n\n[Init]\nFirst64Start=1\n", {"frmmain": {"left": "1"}})):
            if before: view.write_text(before, encoding="utf-8")
            for _ in range(2): prepare_xedit(view, day)
            parser = configparser.ConfigParser()
            parser.read_string(view.read_text(encoding="utf-8-sig"))
            self.assertEqual({**kept, **answers}, {s.casefold(): dict(parser[s]) for s in parser.sections()})
