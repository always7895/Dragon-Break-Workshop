import contextlib, io, json, os, struct, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_compat
from modops_stability import parse_skse_version, skse_scan
RUNTIME, OLD_RUNTIME, DLL_TIME = (1, 7, 104, 0), (1, 6, 1170, 0), 1_700_000_000
def packed_runtime(runtime):
    major, minor, build, revision = (*runtime, 0)[:4]
    return (major << 24) | (minor << 16) | (build << 4) | revision
def version_data(*, runtimes=(RUNTIME,), independence=0, independence_ex=0, name="CompatProbe", data_version=1):
    data = bytearray(848)
    struct.pack_into("<II", data, 0, data_version, 7)
    enc = name.encode("ascii")
    data[8:8 + len(enc)] = enc
    struct.pack_into("<II", data, 772, independence_ex, independence)
    values = [packed_runtime(v) if isinstance(v, tuple) else v for v in runtimes]
    if len(values) > 16:
        raise ValueError("PluginVersionData has sixteen runtime slots")
    struct.pack_into("<16I", data, 780, *(values + [0] * (16 - len(values))))
    return bytes(data)
def version_resource(version):
    hi, lo = (version[0] << 16) | version[1], (version[2] << 16) | version[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x10000, hi, lo, hi, lo, 0x3F, 0, 0x40004, 2, 0, 0, 0)
    root = bytearray(struct.pack("<HHH", 0, len(fixed), 0))
    root.extend("VS_VERSION_INFO\0".encode("utf-16le"))
    root.extend(bytes((-len(root)) % 4))
    root.extend(fixed)
    struct.pack_into("<H", root, 0, len(root))
    return bytes(root)
def pe_dll(*, runtimes=(RUNTIME,), independence=0, independence_ex=0, export="SKSEPlugin_Version", name="CompatProbe", decoy=None, file_version=None):
    data = bytearray(0x1800)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 2, DLL_TIME, 0, 0, 0xF0, 0x2022)
    opt = 0x98
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<Q", data, opt + 24, 0x180000000)
    struct.pack_into("<II", data, opt + 32, 0x1000, 0x200)
    struct.pack_into("<II", data, opt + 56, 0x4000, 0x200)
    struct.pack_into("<I", data, opt + 108, 16)
    struct.pack_into("<II", data, opt + 112, 0x1100, 0x100)
    for idx, (sname, rva, raw, size) in enumerate(((b".rdata\0\0", 0x1000, 0x200, 0x1000), (b".rsrc\0\0\0", 0x3000, 0x1200, 0x400))):
        sec = opt + 0xF0 + 40 * idx
        data[sec:sec + 8] = sname
        struct.pack_into("<IIII", data, sec + 8, size, rva, size, raw)
        struct.pack_into("<I", data, sec + 36, 0x40000040)
    struct.pack_into("<II", data, 0x300 + 20, 1, 1)
    struct.pack_into("<III", data, 0x300 + 28, 0x1140, 0x1150, 0x1160)
    struct.pack_into("<I", data, 0x340, 0x1400)
    struct.pack_into("<I", data, 0x350, 0x1180)
    struct.pack_into("<H", data, 0x360, 0)
    exp = export.encode("ascii") + b"\0"
    data[0x380:0x380 + len(exp)] = exp
    payload = version_data(runtimes=runtimes, independence=independence, independence_ex=independence_ex, name=name)
    data[0x600:0x600 + len(payload)] = payload
    if export == "SKSEPlugin_Query":
        data[0x600:0x608] = b"\xB8\x01\x00\x00\x00\xC3\x90\x90"
    if decoy is not None:
        data[0xA00:0xA00 + len(decoy)] = decoy
    if file_version is not None:
        blob = version_resource(file_version)
        struct.pack_into("<II", data, opt + 112 + 2 * 8, 0x3000, 0x400)
        base = 0x1200
        for d in (0, 0x20, 0x40):
            struct.pack_into("<HH", data, base + d + 12, 0, 1)
        for off, a, b in ((0x10, 16, 0x80000020), (0x30, 1, 0x80000040), (0x50, 0x409, 0x60)):
            struct.pack_into("<II", data, base + off, a, b)
        struct.pack_into("<IIII", data, base + 0x60, 0x3100, len(blob), 0, 0)
        data[base + 0x100:base + 0x100 + len(blob)] = blob
    return bytes(data)
def tes4(*, masters=(), version=1.71, light=False, records=()):
    records = tuple(records)
    body = b"HEDR" + struct.pack("<HfII", 12, version, len(records), 0x800)
    for m in masters:
        enc = m.encode("cp1252") + b"\0"
        body += b"MAST" + struct.pack("<H", len(enc)) + enc + b"DATA" + struct.pack("<H", 8) + bytes(8)
    result = struct.pack("<4sIIIII", b"TES4", len(body), 0x200 if light else 0, 0, 0, 44) + body
    content = b"".join(struct.pack("<4sIIIII", b"NPC_", 0, 0, fid, 0, 44) for fid in records)
    return result + (struct.pack("<4sI4sIII", b"GRUP", len(content) + 24, b"NPC_", 0, 0, 0) + content if content else b"")
class CompatFixture(FakeMO2):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.catalog([])
    def put(self, path, data, *, timestamp=DLL_TIME):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        os.utime(path, (timestamp, timestamp))
        return path
    def dll(self, mod, filename="probe.dll", **kwargs):
        return self.put(self.mo2 / "mods" / mod / "SKSE" / "Plugins" / filename, pe_dll(**kwargs))
    def plugin(self, mod, filename, **kwargs):
        return self.put(self.mo2 / "mods" / mod / filename, tes4(**kwargs))
    def profile(self, lines, active=(), inactive=(), order=None):
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "\n".join(lines) + "\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "".join("*" + n + "\n" for n in active) + "".join(n + "\n" for n in inactive))
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "\n".join((*active, *inactive) if order is None else order) + "\n")
    def log(self, records, *, runtime=RUNTIME, timestamp=DLL_TIME + 100, header=True):
        text = (f"SKSE64 runtime: initialize (version = 2.3.1 {packed_runtime(runtime):08X} 01DA000000000000, os = 6.2 (9200))\n" if header else "")
        for path, status in records:
            ending = "loaded correctly (handle 1)" if status == "LOADED" else "reported as incompatible during query"
            text += f"plugin {path} (00000001 CompatProbe 00010000) {ending}\n"
        return self.put(self.ini / "SKSE" / "skse64.log", text.encode("utf-8"), timestamp=timestamp)
    def report(self, entries=None, **kwargs):
        kwargs.setdefault("write_reports", False)
        return modops_compat.compat(self.ctx, entries, **kwargs)
    def rows(self, report):
        return {row["name"]: row for row in report["mods"]}
    def artifact(self, row, kind):
        matches = [a for a in row["artifacts"] if a["kind"] == kind]
        self.assertEqual(1, len(matches), row)
        return matches[0]
    def tree(self):
        return {p.relative_to(self.base).as_posix(): p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
class PluginVersionDataSmoke(CompatFixture, unittest.TestCase):
    def test_version_parsing_and_independence_flags(self):
        info = parse_skse_version(self.put(self.base / "actual.dll", pe_dll(runtimes=(OLD_RUNTIME,), decoy=version_data(runtimes=(RUNTIME,)))))
        self.assertEqual(("HEADER_BAD", False, False), (info["status"], info["compatible"], info["exact_runtime_match"]))
        dll = self.put(self.base / "exact.dll", pe_dll())
        info, old = parse_skse_version(dll, runtime=RUNTIME), parse_skse_version(dll, runtime=OLD_RUNTIME)
        self.assertEqual(("HEADER_OK", True, True, "CompatProbe", "HEADER_BAD", False), (info["status"], info["compatible"], info["exact_runtime_match"], info["name"], old["status"], old["compatible"]))
        for fname, al_exp, cases in (("portable.dll", True, ((5, 2, True), (1, 3, True), (1, 2, False), (5, 0, False))), ("signature.dll", False, ((6, 0, True), (2, 1, True), (2, 0, False)))):
            for ind, ext, expected in cases:
                with self.subTest(fname=fname, ind=ind, ext=ext):
                    info = parse_skse_version(self.put(self.base / fname, pe_dll(runtimes=(), independence=ind, independence_ex=ext)))
                    self.assertEqual((expected, expected and al_exp, "HEADER_OK" if expected else "HEADER_BAD"), (info["compatible"], info["address_library_independent"], info["status"]))
        info = parse_skse_version(self.put(self.base / "terminated.dll", pe_dll(runtimes=(OLD_RUNTIME, 0, RUNTIME))))
        self.assertTrue(((False, False, "HEADER_BAD")) == ((info["compatible"], info["exact_runtime_match"], info["status"])) and (f"0x{packed_runtime(RUNTIME):08X}") not in (info["runtime_versions"]))
        leg = parse_skse_version(self.put(self.base / "legacy.dll", pe_dll(export="SKSEPlugin_Query")))
        self.assertTrue((leg["status"] == "LEGACY_QUERY" and not leg["compatible"]) and ("UNKNOWN") == (parse_skse_version(self.put(self.base / "no-version.dll", pe_dll(export="UnrelatedExport")))["status"]) and ("4.3.2.1") == (modops_compat.dll_file_version(self.put(self.base / "versioned.dll", pe_dll(file_version=(4, 3, 2, 1))))))
class DllEvidenceSmoke(CompatFixture, unittest.TestCase):
    def _append_no_version(self, log, *dlls):
        with log.open("a", encoding="utf-8") as s:
            for d in dlls:
                s.write(f"plugin {d.name} (00000000  00000000) no version data 0 (handle 0)\n")
        os.utime(log, (DLL_TIME + 100, DLL_TIME + 100))
    def test_no_version_helper_and_real_rejections(self):
        helper, plugin = self.dll("Crash Logger", "msdia140.dll", export="DiaGetClassObject"), self.dll("Crash Logger", "CrashLogger.dll")
        self.profile(["+Crash Logger"])
        self._append_no_version(self.log([(plugin.name, "LOADED")]), helper)
        snap = mock.Mock()
        report, scanned = self.report([self.entry("Crash Logger")], fix=True, snapshot_fn=snap), skse_scan(self.ctx, fix=True, snapshot_fn=snap)
        row = self.rows(report)["Crash Logger"]
        self.assertTrue((row["verdict"]) in (("FITS", "FITS_UNVERIFIED")) and (("NON_PLUGIN", [], [], [], [])) == ((next(a["status"] for a in row["artifacts"] if a.get("dll") == helper.name), report["would_disable"], scanned["would_disable"], report["disabled"], scanned["disabled"])))
        snap.assert_not_called()
        self.setUp()
        helper, plugin = self.dll("Broken", "helper.dll", export="OtherExport"), self.dll("Broken", "plugin.dll")
        self.profile(["+Broken"])
        self._append_no_version(self.log([(plugin.name, "REJECTED")]), helper)
        self.assertEqual(["Broken"], skse_scan(self.ctx)["would_disable"])
        report = self.report([self.entry("Broken")])
        self.assertEqual(("DOES_NOT_FIT", ["Broken"]), (self.rows(report)["Broken"]["verdict"], report["would_disable"]))
        query, helper2 = self.dll("Legacy", "legacy.dll", export="SKSEPlugin_Query"), self.dll("Rejected", "other.dll", export="OtherExport")
        self.profile(["+Legacy", "+Rejected"])
        self._append_no_version(self.log([(helper2.name, "REJECTED")]), query, helper2)
        self.assertTrue(({"Legacy", "Rejected"}) == (set(self.report([self.entry("Legacy"), self.entry("Rejected")])["would_disable"])) and ({"Legacy", "Rejected"}) == (set(skse_scan(self.ctx)["would_disable"])))
    def test_log_beats_header_timestamps_and_preupdate_rejection(self):
        for name, runtimes, status, verdict, hdr in (("Loaded", (OLD_RUNTIME,), "LOADED", "FITS", "HEADER_BAD"), ("Rejected", (RUNTIME,), "REJECTED", "DOES_NOT_FIT", "HEADER_OK")):
            with self.subTest(name=name):
                dll = self.dll(name, runtimes=runtimes)
                self.profile([f"+{name}"])
                self.log([(dll.name, status)])
                row = self.rows(self.report([self.entry(name)]))[name]
                art = self.artifact(row, "skse_dll")
                self.assertEqual((verdict, status, True, hdr), (row["verdict"], art["status"], art["effective"], art["header"]["status"]))
        self.assertFalse((self.ctx.profile_dir / "modops-skse-proven.json").exists())
        dll = self.dll("Timed")
        self.profile(["+Timed"])
        for status in ("LOADED", "REJECTED"):
            for delta in (-100, 0, 100):
                with self.subTest(status=status, delta=delta):
                    self.log([(dll.name, status)], timestamp=DLL_TIME + delta)
                    rec = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
                    self.assertEqual((status if delta > 0 else "HEADER_OK", "HEADER_OK"), (rec["status"], rec["header"]["status"]))
        dll2 = self.dll("Updated")
        receipt = self.mo2 / "mods" / "Updated" / ".modops-install.json"
        self.put(receipt, b"{}", timestamp=DLL_TIME - 1000)
        self.profile(["+Updated"])
        self.log([(dll2.name, "LOADED")], timestamp=DLL_TIME - 100)
        self.assertEqual("HEADER_OK", modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])
        self.put(receipt, b'{"version":"1.1"}', timestamp=DLL_TIME + 1000)
        for ts, exp in ((DLL_TIME + 100, "HEADER_OK"), (DLL_TIME + 1000, "HEADER_OK"), (DLL_TIME + 1001, "LOADED")):
            self.log([(dll2.name, "LOADED")], timestamp=ts)
            self.assertEqual(exp, modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])
        self.log([(dll2.name, "REJECTED")], timestamp=DLL_TIME + 100)
        before, snap = (self.ctx.profile_dir / "modlist.txt").read_bytes(), mock.Mock()
        rep, scan = self.report([self.entry("Updated")], fix=True, snapshot_fn=snap), skse_scan(self.ctx, fix=True, snapshot_fn=snap)
        self.assertEqual(("FITS_UNVERIFIED", "HEADER_OK", [], [], before), (self.rows(rep)["Updated"]["verdict"], scan["dlls"][0]["status"], rep["disabled"], scan["disabled"], (self.ctx.profile_dir / "modlist.txt").read_bytes()))
        snap.assert_not_called()
        self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())
        self.log([(dll2.name, "REJECTED")], timestamp=DLL_TIME + 2000)
        self.assertEqual(["Updated"], skse_scan(self.ctx)["would_disable"])
    def test_overwrite_game_dll_creation_and_runtime_variations(self):
        self.profile([])
        for root, filename in ((self.mo2 / "overwrite", "overwrite.dll"), (self.game / "Data", "game.dll")):
            dll = self.put(root / "SKSE" / "Plugins" / filename, pe_dll())
            obs = dll.stat()
            ref = max(obs.st_mtime, obs.st_ctime, getattr(obs, "st_birthtime", 0))
            for status in ("LOADED", "REJECTED"):
                for when, expected in ((DLL_TIME + 100, "HEADER_OK"), (ref + 1, status)):
                    with self.subTest(provider=str(root), status=status, when=when):
                        self.log([(str(dll), status)], timestamp=when)
                        self.assertEqual(expected, next(r for r in modops_compat.inspect_dlls(self.ctx)["dlls"] if r["path"] == str(dll))["status"])
        self.setUp()
        dll = self.dll("Runtime")
        self.profile(["+Runtime"])
        for status in ("LOADED", "REJECTED"):
            for hdr in (True, False):
                self.log([(dll.name, status)], runtime=OLD_RUNTIME, header=hdr)
                self.assertEqual("HEADER_OK", modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])
        modops.write_text(self.game / "runtime.version", "1.6.1170\n")
        old_dll = self.dll("Old Runtime", runtimes=(OLD_RUNTIME,))
        self.profile(["+Old Runtime"])
        self.log([(old_dll.name, "LOADED")], runtime=OLD_RUNTIME)
        rep = modops_compat.inspect_dlls(self.ctx)
        self.assertEqual(("1.6.1170", "LOADED", True), (rep["runtime"], rep["dlls"][0]["status"], rep["dlls"][0]["header"]["exact_runtime_match"]))
        modops.write_text(self.game / "runtime.version", "1.7.104\n")
        sp_dll = self.dll("Mod With Spaces", "Plugin With Spaces.dll")
        self.profile(["+Mod With Spaces"])
        for path in (str(sp_dll), str(sp_dll).replace("/", "\\"), f'"{sp_dll}"'):
            self.log([(path, "LOADED")])
            rec = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
            self.assertEqual(("LOADED", sp_dll.name), (rec["status"], rec["dll"]))
        u_dll = self.dll("Unknown Runtime")
        self.profile(["+Unknown Runtime"])
        self.log([(u_dll.name, "LOADED")])
        modops.write_text(self.game / "runtime.version", "unknown\n")
        rec = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
        self.assertEqual(("UNKNOWN", None), (rec["status"], rec["header"]["compatible"]))
    def test_winner_precedence_overrides_and_proven_cache(self):
        self.dll("First Winner", "Shared.dll", runtimes=(OLD_RUNTIME,))
        loser = self.dll("Second Loser", "shared.dll")
        self.profile(["# highest priority first", "+First Winner", "+Second Loser"])
        self.log([("Shared.dll", "LOADED")])
        rep = modops_compat.inspect_dlls(self.ctx)
        recs = {r["mod"]: r for r in rep["dlls"]}
        self.assertTrue(((True, "LOADED", False)) == ((recs["First Winner"]["effective"], recs["First Winner"]["status"], recs["Second Loser"]["effective"])) and (recs["Second Loser"]["status"] not in ("LOADED", "REJECTED") and rep["duplicates"] and "First Winner" in json.dumps(rep["duplicates"]) and "Second Loser" in json.dumps(rep["duplicates"])))
        self.log([(str(loser), "REJECTED")])
        recs2 = {r["mod"]: r for r in modops_compat.inspect_dlls(self.ctx)["dlls"]}
        self.assertEqual(("HEADER_BAD", False), (recs2["First Winner"]["status"], recs2["Second Loser"]["effective"]))
        snap = mock.Mock()
        self.assertEqual([], self.report([self.entry("First Winner"), self.entry("Second Loser")], fix=True, snapshot_fn=snap)["disabled"])
        snap.assert_not_called()
        self.setUp()
        name = "ImmersiveEquipmentDisplays.dll"
        winner = self.dll("IED Update", name, file_version=(1, 7, 4, 1))
        self.dll("IED Base", name, runtimes=(OLD_RUNTIME,), file_version=(1, 7, 4, 0))
        self.profile(["+IED Update", "+IED Base"])
        self.log([(str(winner), "LOADED")])
        rows = [self.entry("IED Update", dependencies=["IED Base"]), self.entry("IED Base")]
        rep = self.report(rows)
        self.assertTrue((([], 1, "IED Update", ["IED Update", "IED Base"], "1.7.4.1")) == ((rep["duplicates"], len(rep["intentional_dll_overrides"]), rep["intentional_dll_overrides"][0]["winner"], rep["intentional_dll_overrides"][0]["providers"], rep["intentional_dll_overrides"][0]["winner_file_version"])) and (f"[compat] intentional_dll_overrides: {name}") in (modops_compat.summary(rep)) and ("LOADED") == (next(a for a in rep["mods"][0]["artifacts"] if a["kind"] == "skse_dll")["status"]))
        without = self.report([self.entry("IED Update"), self.entry("IED Base")])
        self.assertEqual((1, []), (len(without["duplicates"]), without["intentional_dll_overrides"]))
        self.dll("IED Update", name, file_version=(1, 7, 3, 0))
        self.assertEqual((1, []), (len(self.report(rows)["duplicates"]), self.report(rows)["intentional_dll_overrides"]))
        self.dll("IED Update", name, file_version=(1, 7, 5, 0))
        self.log([])
        self.assertEqual((1, []), (len(self.report(rows)["duplicates"]), self.report(rows)["intentional_dll_overrides"]))
        self.log([(str(winner), "LOADED")])
        self.assertEqual(([], 1), (self.report(rows)["duplicates"], len(self.report(rows)["intentional_dll_overrides"])))
        self.dll("IED Base", name)
        self.assertEqual((1, []), (len(self.report(rows)["duplicates"]), self.report(rows)["intentional_dll_overrides"]))
        unp = self.dll("Unproven", runtimes=(OLD_RUNTIME,))
        self.profile(["+Unproven"])
        cache = self.ctx.profile_dir / "modops-skse-proven.json"
        modops.write_json(cache, {unp.name: modops.sha256(unp)})
        before = cache.read_bytes()
        self.assertTrue((("HEADER_BAD", before)) == ((modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"], cache.read_bytes())) and ("DOES_NOT_FIT") == (self.rows(self.report([self.entry("Unproven")]))["Unproven"]["verdict"]))
        self.setUp()
        rel = Path("SKSE") / "Plugins" / "shared.dll"
        game, mod, ow = self.put(self.game / "Data" / rel, pe_dll()), self.dll("Provider", "shared.dll"), self.put(self.mo2 / "overwrite" / rel, pe_dll())
        self.profile(["+Provider"])
        for expected, remove in ((ow, None), (mod, ow), (game, mod)):
            with self.subTest(expected=str(expected)):
                if remove is not None:
                    remove.unlink()
                obs = expected.stat()
                self.log([(str(self.game / "Data" / rel), "LOADED")], timestamp=max(obs.st_mtime, obs.st_ctime, getattr(obs, "st_birthtime", 0)) + 1)
                eff = [r for r in modops_compat.inspect_dlls(self.ctx)["dlls"] if r["effective"]]
                self.assertEqual((1, expected.resolve(), "LOADED"), (len(eff), Path(eff[0]["path"]).resolve(), eff[0]["status"]))
class PluginCompatibilitySmoke(CompatFixture, unittest.TestCase):
    def test_plugin_bad_and_implicit_masters(self):
        plugin = self.plugin("Bad Light Tax", "BadLight.esp", light=True, records=(0x023F02,))
        self.profile(["+Bad Light Tax"], active=["BadLight.esp"])
        row, snap = self.entry("Bad Light Tax", plugins=["BadLight.esp"]), mock.Mock()
        rep = self.report([row], fix=True, snapshot_fn=snap)
        art = self.artifact(self.rows(rep)["Bad Light Tax"], "plugin")
        self.assertTrue((("PLUGIN_BAD", [], [], 1, "BadLight.esp")) == ((art["status"], rep["would_disable"], rep["disabled"], len(rep["launch_blockers"]), rep["launch_blockers"][0]["plugin"])) and ("ESL new FormIDs") in (art["reason"]))
        snap.assert_not_called()
        self.assertRaisesRegex(modops.ModopsError, "PLUGIN_BAD.*BadLight", lambda: modops.require_compatible_plugins(rep))
        plugin.write_bytes(tes4(light=False, records=(0x023F02,)))
        repaired = self.report([row])
        self.assertEqual(("PLUGIN_OK", [], True), (self.artifact(self.rows(repaired)["Bad Light Tax"], "plugin")["status"], repaired["launch_blockers"], modops.require_compatible_plugins(repaired)))
        self.setUp()
        creation = "ccTest-Creation.esl"
        masters = (*modops.BASE_MASTERS, creation)
        for name in masters:
            self.put(self.game / "Data" / name, tes4())
        modops.write_text(self.game / "Skyrim.ccc", creation + "\nAbsentCreation.esl\n")
        self.plugin("Child", "Child.esp", masters=masters)
        self.profile(["+Child"], active=("Child.esp",), order=("Child.esp",))
        before, snap = (self.ctx.profile_dir / "plugins.txt").read_bytes(), mock.Mock()
        rep = self.report([self.entry("Child")], fix=True, snapshot_fn=snap)
        row = self.rows(rep)["Child"]
        self.assertEqual(("FITS", [], [], [], before), (row["verdict"], self.artifact(row, "plugin")["missing_masters"], self.artifact(row, "plugin")["late_masters"], rep["disabled"], (self.ctx.profile_dir / "plugins.txt").read_bytes()))
        snap.assert_not_called()
    def test_masters_loadorder_shadowing_and_hedr_limits(self):
        self.plugin("Only Mod", "OnlyMod.esm")
        self.plugin("Child", "Child.esp", masters=("Skyrim.esm", "OnlyMod.esm"))
        modops.write_text(self.game / "Skyrim.ccc", "OnlyMod.esm\n")
        self.profile(["+Child", "+Only Mod"], active=("Child.esp",))
        row = self.rows(self.report([self.entry("Child"), self.entry("Only Mod")]))["Child"]
        self.assertEqual(("DOES_NOT_FIT", ["Skyrim.esm", "OnlyMod.esm"]), (row["verdict"], self.artifact(row, "plugin")["missing_masters"]))
        self.plugin("Missing", "LostChild.esp", masters=("Lost.esm",))
        self.profile(["+Missing"], active=("LostChild.esp",))
        before = self.tree()
        mrow = self.rows(self.report([self.entry("Missing")]))["Missing"]
        mart = self.artifact(mrow, "plugin")
        self.assertEqual(("DOES_NOT_FIT", ["Lost.esm"], True, True, before), (mrow["verdict"], mart["missing_masters"], mart["active"], mart["effective"], self.tree()))
        self.setUp()
        self.plugin("Master", "Master.esm")
        self.plugin("Child", "Child.esp", masters=("Master.esm",))
        self.profile(["+Child", "+Master"], active=("Master.esm", "Child.esp"), order=("Child.esp", "Master.esm"))
        entries = [self.entry("Master"), self.entry("Child")]
        row = self.rows(self.report(entries))["Child"]
        self.assertEqual(("DOES_NOT_FIT", [], ["Master.esm"]), (row["verdict"], self.artifact(row, "plugin")["missing_masters"], self.artifact(row, "plugin")["late_masters"]))
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Master.esm\nChild.esp\n")
        corr = self.rows(self.report(entries))["Child"]
        self.assertEqual(("FITS", []), (corr["verdict"], self.artifact(corr, "plugin")["late_masters"]))
        self.profile(["+Child", "+Master"], active=("Child.esp",), inactive=("Master.esm",), order=("Master.esm", "Child.esp"))
        inact = self.rows(self.report(entries))["Child"]
        self.assertTrue(inact["verdict"] == "DOES_NOT_FIT" and "Master.esm" in self.artifact(inact, "plugin")["missing_masters"])
        self.plugin("Winner", "Shared.esp")
        self.plugin("Loser", "Shared.esp", masters=("Absent.esm",))
        self.profile(["+Winner", "+Loser"], active=("Shared.esp",))
        snap = mock.Mock()
        rep = self.report([self.entry("Winner"), self.entry("Loser")], fix=True, snapshot_fn=snap)
        r = self.rows(rep)
        self.assertEqual(("FITS", True, False, []), (r["Winner"]["verdict"], self.artifact(r["Winner"], "plugin")["effective"], self.artifact(r["Loser"], "plugin")["effective"], rep["disabled"]))
        snap.assert_not_called()
        self.setUp()
        self.plugin("Modern", "Modern.esp", version=1.71)
        self.profile(["+Modern"], active=("Modern.esp",))
        self.assertGreater(struct.unpack("<f", struct.pack("<f", 1.71))[0], 1.71)
        rep = self.report([self.entry("Modern")])
        self.assertEqual(("1.7.104", "FITS"), (rep["runtime"], self.rows(rep)["Modern"]["verdict"]))
        for fid, exp in ((1, "FITS"), (0x7FF, "FITS"), (0x800, "FITS"), (0xFFF, "FITS"), (0x1000, "DOES_NOT_FIT")):
            with self.subTest(formid=hex(fid)):
                self.plugin("Light", "Light.esp", light=True, records=(fid,))
                self.profile(["+Light"], active=("Light.esp",))
                self.assertEqual(exp, self.rows(self.report([self.entry("Light")]))["Light"]["verdict"])
        for fid, exp in ((0x7FF, "DOES_NOT_FIT"), (0x800, "FITS")):
            with self.subTest(old_formid=hex(fid)):
                self.plugin("Old Header", "OldHeader.esp", version=1.70, light=True, records=(fid,))
                self.profile(["+Old Header"], active=("OldHeader.esp",))
                self.assertEqual(exp, self.rows(self.report([self.entry("Old Header")]))["Old Header"]["verdict"])
        self.plugin("Master", "Master.esm", records=range(0x1000, 0x1000 + 4097))
        self.plugin("Light", "Light.esp", masters=("Master.esm",), light=True, records=(*range(0x1000, 0x1000 + 4097), 0x01000800))
        self.profile(["+Light", "+Master"], active=("Master.esm", "Light.esp"))
        self.assertEqual("FITS", self.rows(self.report([self.entry("Master"), self.entry("Light")]))["Light"]["verdict"])
        self.plugin("Boundary", "Boundary.esp", masters=("Master.esm",), light=True, records=range(0x01000000, 0x01001000))
        self.profile(["+Boundary", "+Master"], active=("Master.esm", "Boundary.esp"))
        brow = self.rows(self.report([self.entry("Master"), self.entry("Boundary")]))["Boundary"]
        self.assertEqual(("FITS", 4096), (brow["verdict"], self.artifact(brow, "plugin")["esl_new_records"]))
        self.plugin("Too Many", "TooMany.esp", light=True, records=range(1, 4098))
        self.profile(["+Too Many"], active=("TooMany.esp",))
        self.assertEqual("DOES_NOT_FIT", self.rows(self.report([self.entry("Too Many")]))["Too Many"]["verdict"])
        self.plugin("Full", "Full.esp", records=(0x1000, 0x100000))
        self.profile(["+Full"], active=("Full.esp",))
        self.assertEqual("FITS", self.rows(self.report([self.entry("Full")]))["Full"]["verdict"])
class CompatReportSmoke(CompatFixture, unittest.TestCase):
    def test_report_catalogue_drift_address_lib_and_cli(self):
        entries = [self.entry("Wrong Runtime", supported_runtimes=["1.6.1170"]), self.entry("Absent"), self.entry("Profile Disabled"), self.entry("Textures", kind="nexus", priority=17, version="2.0")]
        for name in ("Wrong Runtime", "Profile Disabled", "Textures", "Extra Provider"):
            self.put(self.mo2 / "mods" / name / "textures" / "asset.dds", b"DDS fixture")
        self.catalog(entries)
        self.profile(["+Wrong Runtime", "-Profile Disabled", "+Textures", "+Extra Provider"])
        report = self.report()
        rows = self.rows(report)
        self.assertTrue(({e["name"] for e in entries} | {"Extra Provider"}) == (set(rows)) and ((False, True, "nexus", 2, "2.0", "modops.compat.v1")) == ((rows["Profile Disabled"]["enabled"], rows["Extra Provider"]["enabled"], rows["Textures"]["source_kind"], rows["Textures"]["priority"], rows["Textures"]["catalogue_version"], report["schema"])))
        self.setUp()
        for meta_v, rec_v, drift in (("2.0", "2.0", False), ("1.0", "2.0", True), ("2.0", "1.0", True)):
            with self.subTest(meta=meta_v, receipt=rec_v):
                root = self.mo2 / "mods" / "Versioned"
                self.put(root / "textures" / "asset.dds", b"DDS fixture")
                modops.write_text(root / "meta.ini", f"[General]\nversion={meta_v}\n")
                modops.write_json(root / ".modops-install.json", {"version": rec_v})
                self.profile(["+Versioned"])
                row = self.rows(self.report([self.entry("Versioned", version="2.0")]))["Versioned"]
                ev = json.dumps(row["installed_versions"])
                self.assertTrue(bool(row["version_drift"]) == drift and meta_v in ev and rec_v in ev and row["verdict"] != "DOES_NOT_FIT")
        dll = self.dll("Versioned DLL", file_version=(4, 3, 2, 1))
        root = self.mo2 / "mods" / "Versioned DLL"
        modops.write_text(root / "meta.ini", "[General]\nversion=4.3.2.1\n")
        modops.write_json(root / ".modops-install.json", {"version": "4.3.2.1"})
        self.profile(["+Versioned DLL"])
        self.log([(dll.name, "LOADED")], timestamp=(root / ".modops-install.json").stat().st_mtime + 1)
        matching = self.entry("Versioned DLL", version="4.3.2.1", file_version="4.3.2.1")
        row = self.rows(self.report([matching]))["Versioned DLL"]
        self.assertTrue((self.artifact(row, "skse_dll")["file_version"], row["catalogue_file_version"]) == ("4.3.2.1", "4.3.2.1") and not row["version_drift"])
        stale = self.rows(self.report([dict(matching, file_version="4.3.2.0")]))["Versioned DLL"]
        self.assertTrue(stale["version_drift"] and stale["verdict"] == "FITS" and any(i["version"] == "4.3.2.1" and "VS_FIXEDFILEINFO" in i["source"] for i in stale["version_drift"]))
        diff = self.rows(self.report([dict(matching, version="2.0")]))["Versioned DLL"]
        self.assertTrue(diff["version_drift"] and diff["verdict"] == "FITS")
        self.setUp()
        lib = self.put(self.mo2 / "mods" / "Address Library" / "SKSE" / "Plugins" / "versionlib-1-7-104-0.bin", b"synthetic")
        self.profile(["+Address Library"])
        row = self.rows(self.report([self.entry("Address Library")]))["Address Library"]
        self.assertEqual((lib.resolve(), "FITS"), (Path(self.artifact(row, "address_library")["path"]).resolve(), row["verdict"]))
        lib.unlink()
        self.put(self.mo2 / "mods" / "Address Library" / "SKSE" / "Plugins" / "versionlib-1-6-1170-0.bin", b"old")
        snap = mock.Mock()
        rep = self.report([self.entry("Address Library")], fix=True, snapshot_fn=snap)
        arow = self.rows(rep)["Address Library"]
        self.assertEqual(("DOES_NOT_FIT", "MISSING", []), (arow["verdict"], self.artifact(arow, "address_library")["status"], rep["disabled"]))
        snap.assert_not_called()
        self.dll("Unverified")
        self.catalog([self.entry("Unverified")])
        self.profile(["+Unverified"])
        before = self.tree()
        with mock.patch.object(modops, "snapshot") as s:
            rep = modops_compat.compat(self.ctx)
        s.assert_not_called()
        jp, mp = self.ctx.profile_dir / "modops-compat.json", self.ctx.profile_dir / "modops-compat.md"
        self.assertEqual(rep, json.loads(jp.read_text(encoding="utf-8")))
        md = mp.read_text(encoding="utf-8")
        self.assertTrue("Unverified" in md and "FITS_UNVERIFIED" in md and "1.7.104" in md and "FITS_UNVERIFIED" in modops_compat.summary(rep))
        after = self.tree()
        for p in (jp, mp):
            after.pop(p.relative_to(self.base).as_posix())
        self.assertEqual(before, after)
        self.dll("CLI Probe", runtimes=(OLD_RUNTIME,))
        self.catalog([self.entry("CLI Probe")])
        self.profile(["+CLI Probe"])
        ml = (self.ctx.profile_dir / "modlist.txt").read_bytes()
        args = ["compat", "--profile", self.ctx.profile, "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools), "--downloads", str(self.ctx.downloads)]
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(modops, "snapshot") as s2,  mock.patch("subprocess.Popen", side_effect=AssertionError("process")), mock.patch("subprocess.run", side_effect=AssertionError("process")):
            self.assertEqual(0, modops.main(args))
        s2.assert_not_called()
        self.assertTrue(ml == (self.ctx.profile_dir / "modlist.txt").read_bytes() and jp.is_file() and mp.is_file())
class CompatFixSmoke(CompatFixture, unittest.TestCase):
    def test_fix_and_skse_scan_isolation(self):
        rejected, loaded = self.dll("Rejected", "reject.dll"), self.dll("Loaded", "loaded.dll", runtimes=(OLD_RUNTIME,))
        for mod, fn, kw in (("Header Bad", "header.dll", {"runtimes": (OLD_RUNTIME,)}), ("Duplicate Winner", "shared.dll", {}), ("Duplicate Loser", "shared.dll", {})):
            self.dll(mod, fn, **kw)
        self.plugin("Rejected", "Rejected.esp")
        self.plugin("Missing Master", "Missing.esp", masters=("Absent.esm",))
        self.plugin("Late Master", "Late.esp", masters=("Base.esm",))
        self.plugin("Base", "Base.esm")
        names = ("Rejected", "Missing Master", "Loaded", "Header Bad", "Duplicate Winner", "Duplicate Loser", "Late Master", "Base")
        self.catalog([self.entry(n) for n in names])
        self.profile(["+" + n for n in names], active=("Rejected.esp", "Missing.esp", "Late.esp", "Base.esm"))
        self.log([(rejected.name, "REJECTED"), (loaded.name, "LOADED")])
        before, payloads, snap_path = (self.ctx.profile_dir / "modlist.txt").read_bytes(), {p: p.read_bytes() for p in (self.mo2 / "mods").rglob("*") if p.is_file()}, self.base / "compat-snapshot"
        def save_snap():
            self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_bytes())
            snap_path.mkdir()
            (snap_path / "modlist.txt").write_bytes(before)
            return snap_path
        snap = mock.Mock(side_effect=save_snap)
        rep = self.report(fix=True, snapshot_fn=snap)
        snap.assert_called_once_with()
        self.assertEqual(({"Rejected", "Missing Master"}, str(snap_path), before), (set(rep["disabled"]), rep["snapshot"], (snap_path / "modlist.txt").read_bytes()))
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        for n in names:
            self.assertIn(("-" if n in rep["disabled"] else "+") + n, lines)
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(("Rejected.esp" in plugins and "Missing.esp" in plugins and "*Late.esp" in plugins and "*Rejected.esp" not in plugins and "*Missing.esp" not in plugins) and ({"Rejected", "Missing Master"}) == (set(modops.load_json(self.ctx.profile_dir / "modops-quarantine.json"))) and (payloads) == ({p: p.read_bytes() for p in payloads}) and not ((self.ctx.profile_dir / "modops-skse-proven.json").exists()))
        again_snap = mock.Mock()
        self.assertEqual([], self.report(fix=True, snapshot_fn=again_snap)["disabled"])
        again_snap.assert_not_called()
        self.setUp()
        rejected = self.dll("Rejected", "rejected.dll")
        self.dll("Header Bad", "old.dll", runtimes=(OLD_RUNTIME,))
        self.dll("Winner", "shared.dll")
        self.dll("Loser", "shared.dll")
        self.profile(["+Rejected", "+Header Bad", "+Winner", "+Loser"])
        self.log([(rejected.name, "REJECTED")])
        snap = mock.Mock(return_value=self.base / "skse-snapshot")
        rep = skse_scan(self.ctx, fix=True, snapshot_fn=snap)
        self.assertTrue(((["Rejected"], ["Rejected"])) == ((rep["disabled"], rep["would_disable"])) and (rep["duplicates"]))
        snap.assert_called_once_with()
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-Rejected" in lines and all("+" + n in lines for n in ("Header Bad", "Winner", "Loser")) and not (self.ctx.profile_dir / "modops-skse-proven.json").exists())
class UnreadableProviderSmoke(CompatFixture, unittest.TestCase):
    def test_unreadable_providers_never_isolate(self):
        good, denied = self.dll("Readable", "good.dll"), self.dll("Denied", "denied.dll")
        plugin = self.plugin("Denied", "Denied.esp")
        root = self.mo2 / "mods" / "Denied"
        receipt, meta = root / ".modops-install.json", root / "meta.ini"
        modops.write_json(receipt, {"version": "1.0"})
        modops.write_text(meta, "[General]\nversion=1.0\n")
        self.catalog([self.entry("Readable"), self.entry("Denied")])
        self.log([(good.name, "LOADED"), (denied.name, "REJECTED")])
        orig_scan, orig_stat = os.scandir, os.stat
        for kind, blocked in (("scandir", root), ("scandir", denied.parent), ("stat", root), ("stat", denied.parent), ("stat", denied), ("stat", plugin), ("stat", receipt), ("stat", meta)):
            with self.subTest(kind=kind, path=str(blocked)):
                self.profile(["+Readable", "+Denied"], active=("Denied.esp",))
                before, snap = (self.ctx.profile_dir / "modlist.txt").read_bytes(), mock.Mock()
                patcher = (mock.patch("os.scandir", side_effect=lambda p: (_ for _ in ()).throw(PermissionError(13, "denied", str(p))) if Path(p) == blocked else orig_scan(p)) if kind == "scandir" else mock.patch("os.stat", side_effect=lambda p, *a, **k: (_ for _ in ()).throw(PermissionError(13, "denied", str(p))) if Path(p) == blocked else orig_stat(p, *a, **k)))
                with patcher:
                    rep, scan = self.report(fix=True, snapshot_fn=snap, write_reports=(kind == "scandir")), skse_scan(self.ctx, fix=True, snapshot_fn=snap)
                rows = self.rows(rep)
                self.assertTrue((("FITS", "UNVERIFIED_UNREADABLE", [], [])) == ((rows["Readable"]["verdict"], rows["Denied"]["verdict"], rep["disabled"], scan["disabled"])) and (any(e["path"] == str(blocked) and e["status"] == "UNREADABLE" for e in rep["unreadable"])))
                if kind == "scandir":
                    art = next(a for a in rows["Denied"]["artifacts"] if a["status"] == "UNREADABLE")
                    self.assertTrue(("PermissionError" in art["error"] and rep["counts"]["UNVERIFIED_UNREADABLE"] == 1 and "UNVERIFIED_UNREADABLE=1" in modops_compat.summary(rep)) and (("UNVERIFIED_UNREADABLE", "UNVERIFIED_UNREADABLE")) == ((scan["unreadable_mods"][0]["verdict"], self.rows(modops.load_json(self.ctx.profile_dir / "modops-compat.json"))["Denied"]["verdict"])))
                self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_bytes())
                snap.assert_not_called()
        self.setUp()
        self.dll("Denied", "shared.dll")
        self.dll("Lower", "shared.dll")
        self.plugin("Child", "Child.esp", masters=("Hidden.esm",))
        self.plugin("Denied", "Hidden.esm")
        self.profile(["+Child", "+Denied", "+Lower"], active=("Hidden.esm", "Child.esp"))
        self.log([("shared.dll", "REJECTED")])
        blocked, snap = self.mo2 / "mods" / "Denied", mock.Mock()
        scan_fn = lambda p: (_ for _ in ()).throw(PermissionError(13, "denied", str(p))) if Path(p) == blocked else orig_scan(p)
        with mock.patch("os.scandir", side_effect=scan_fn):
            rep = self.report([self.entry("Child"), self.entry("Denied"), self.entry("Lower")], fix=True, snapshot_fn=snap)
        rows = self.rows(rep)
        cart, lart = self.artifact(rows["Child"], "plugin"), self.artifact(rows["Lower"], "skse_dll")
        self.assertEqual(([], ["Hidden.esm"], "FITS_UNVERIFIED", "UNKNOWN", False, "FITS_UNVERIFIED", []), (cart["missing_masters"], cart["unverified_masters"], rows["Child"]["verdict"], lart["status"], lart["effective"], rows["Lower"]["verdict"], rep["disabled"]))
        snap.assert_not_called()
        rejected = self.dll("Rejected", "rejected.dll")
        self.plugin("Denied", "Hidden.esp")
        self.profile(["+Rejected", "+Denied"], active=("Hidden.esp",))
        self.log([(rejected.name, "REJECTED")])
        with mock.patch("os.scandir", side_effect=scan_fn):
            rep2 = self.report([self.entry("Rejected"), self.entry("Denied")], fix=True, snapshot_fn=lambda: self.base / "snapshot")
        self.assertTrue(((["Rejected"], {"Rejected"})) == ((rep2["disabled"], set(modops.load_json(self.ctx.profile_dir / "modops-quarantine.json")))) and ("+Denied" in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") and "*Hidden.esp" in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")))
        self.setUp()
        dll, plugin = self.dll("Denied", "denied.dll"), self.plugin("Denied", "Denied.esp", masters=("Missing.esm",))
        self.profile(["+Denied"], active=("Denied.esp",))
        self.log([(dll.name, "REJECTED")])
        orig_open, snap2 = Path.open, mock.Mock()
        with mock.patch.object(Path, "open", lambda p, *a, **k: (_ for _ in ()).throw(PermissionError(13, "denied", str(p))) if p == plugin else orig_open(p, *a, **k)):
            rep3 = self.report([self.entry("Denied")], fix=True, snapshot_fn=snap2)
        self.assertEqual(("UNVERIFIED_UNREADABLE", "UNREADABLE", []), (self.rows(rep3)["Denied"]["verdict"], self.artifact(self.rows(rep3)["Denied"], "plugin")["status"], rep3["disabled"]))
        snap2.assert_not_called()
class GoCompatReportSmoke(FakeMO2, unittest.TestCase):
    def test_compat_or_summary_failure_blocks_game_and_restores_snapshot(self):
        import modops_stability
        self.official_font_assets()
        archive = self.base / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as s:
            s.writestr("Data/retained.txt", b"installed payload")
        self.catalog([self.entry("Kept", kind="https", archive=archive.name, url="https://example.org/fixture.zip", sha256=modops.sha256(archive))])
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools), "--catalog", str(self.ctx.catalogue), "--wait-seconds", "0", "--no-world-qa"]
        for which, failure in (("compat", IndexError("malformed plugin")), ("summary", OSError("summary formatting failed"))):
            with self.subTest(which=which), contextlib.ExitStack() as stack:
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                errors = stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                stack.enter_context(mock.patch.object(modops, "download_verified", return_value=archive))
                stack.enter_context(mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"))
                stack.enter_context(mock.patch.object(modops, "repair_mod_acls"))
                restore = stack.enter_context(mock.patch.object(modops, "restore"))
                stage = stack.enter_context(mock.patch.object(modops, "run_one_game_stage", return_value=0))
                if which == "compat":
                    stack.enter_context(mock.patch.object(modops_compat, "compat", side_effect=failure))
                else:
                    stack.enter_context(mock.patch.object(modops_compat, "compat", return_value={"launch_blockers": []}))
                    stack.enter_context(mock.patch.object(modops_compat, "summary", side_effect=failure))
                stack.enter_context(mock.patch("modops_mcm.apply", return_value={"blockers": []}))
                stack.enter_context(mock.patch("modops_models.detect", return_value={"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}))
                for name, res in {"hardware_report": {"free_ram_gb": 32.0}, "disk_preflight": {"warnings": []}, "capacity": {"over_capacity": False}, "tune": {}, "skse_scan": {"disabled": []}, "loot_sort": {"dirty_plugins": []}, "grass_precache": {"status": "PREGENERATED"}, "baseline_status": {"ready": True, "blockers": [], "unverified": []}, "soak": {"status": "PASS"}}.items():
                    stack.enter_context(mock.patch.object(modops_stability, name, return_value=res))
                self.assertEqual(1, modops.main(args))
                restore.assert_called()
                stage.assert_not_called()
                self.assertTrue("compat check unavailable" in errors.getvalue() and str(failure) in errors.getvalue())
if __name__ == "__main__":
    unittest.main()
