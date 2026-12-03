"""TEMP-only xEdit consumer tests; the only launched program is authored below."""
import hashlib, os, subprocess, sys, time, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_xedit as xedit

native_log = lambda plugin="Generated Patch.esp", *, errors=0, records=17, details="": (
    f"[00:01] Start: Checking for Errors\n[00:01] Checking for Errors in [02] {plugin}\n{details}"
    f"[00:02] Done: Checking for Errors, Processed Records: {records}, Errors found: {errors}, Elapsed Time: 00:01\n"
    "[00:02] --= All Done =--\n[00:02] None of your active modules required changes.\n")
CLEAN_LOG = native_log()
NATIVE_DETAILS = "[00:01] BrokenReference [REFR:02000123]\n[00:01]     NAME - Base -> [03001234] <Error: Could not be resolved>\n[00:01]     XESP - Enable Parent -> [03005678] <Error: Could not be resolved>\n"
FAKE_EXE = '''import os, sys
from pathlib import Path
sw, pf, seen, vals, tgts = {"-sse", "-checkforerrors", "-dontcache", "-nobuildrefs"}, {"-d:", "-i:", "-p:", "-r:", "-t:"}, set(), {}, []
for a in sys.argv[1:]:
    low = a.lower()
    if low in sw:
        if low in seen: sys.exit(90)
        seen.add(low)
    elif low[:3] in pf:
        if low[:3] in vals or not a[3:]: sys.exit(90)
        vals[low[:3]] = Path(a[3:])
    elif a.startswith("-"): sys.exit(91)
    else:
        if any(c in a for c in "/\\\\:") or a.startswith(".") or Path(a).suffix.lower() not in (".esm", ".esp", ".esl"): sys.exit(92)
        tgts.append(a)
if seen != sw or set(vals) != pf or len(tgts) != 1: sys.exit(93)
t, (log, sel, tmp) = tgts[0], (vals[k] for k in ("-r:", "-p:", "-t:"))
if not all(p.is_absolute() for p in vals.values()) or not vals["-d:"].is_dir() or not vals["-i:"].is_file() or not tmp.is_dir() or sel.parent != log.parent or tmp.parent != log.parent or log.exists(): sys.exit(94)
if sel.read_text(encoding="utf-8-sig").splitlines() != ["*" + t]: sys.exit(95)
if not (sel.parent / "loadorder.txt").is_file(): sys.exit(96)
m = os.environ.get("FAKE_XEDIT_MODE", "clean")
if m == "missing-log": print("Start: Checking for Errors") or sys.exit(0)
chk = "Skyrim.esm" if m in ("wrong-target", "master-detail") else t
st = f"[00:01] Start: Checking for Errors\\n[00:01] Checking for Errors in [02] {chk}\\n"
det = "[00:01] BrokenReference [REFR:02000123]\\n[00:01]     NAME - Base -> [03001234] <Error: Could not be resolved>\\n[00:01]     XESP - Enable Parent -> [03005678] <Error: Could not be resolved>\\n"
bad = m in ("invalid-link", "master-detail")
sm = f"[00:02] Done: Checking for Errors, Processed Records: 17, Errors found: {1 if bad else 0}, Elapsed Time: 00:01\\n"
ft = "[00:02] --= All Done =--\\n[00:02] None of your active modules required changes.\\n"
txt = st if m in ("missing-marker", "nonzero-no-marker") else st + sm if m == "missing-footer" else st + (det if bad else "") + sm + ft
if m == "loader-error": txt += "[00:03] --= Error =--\\n"
elif m == "partial": txt = txt.rstrip("\\n")
elif m == "repeated": txt += txt
elif m == "conflicting": txt += st + sm.replace("Records: 17", "Records: 18") + ft
elif m == "multiple-targets": txt = st + "[00:01] Checking for Errors in [00] Skyrim.esm\\n" + sm + ft
log.write_text(txt, encoding="utf-8")
if m == "stale": os.utime(log, ns=(1000000000, 1000000000))
if m == "changed-input": Path(os.environ["FAKE_XEDIT_TARGET"]).write_bytes(b"changed during check")
if m == "changed-exe": Path(__file__).write_bytes(b"changed executable")
if m == "deleted-input": Path(os.environ["FAKE_XEDIT_TARGET"]).unlink()
if m == "deleted-exe": Path(__file__).unlink()
sys.exit(7 if m in ("nonzero", "nonzero-no-marker") else 1 if bad else 0)
'''
digest = lambda data: hashlib.sha256(data).hexdigest()

class CheckLogSmoke(FakeMO2, unittest.TestCase):
    def parse(self, data, *, returncode=0, stale=False, plugin="Generated Patch.esp"):
        path = self.base / "session log.txt"
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return xedit.parse_check_log(path, started_ns=path.stat().st_mtime_ns + int(stale), returncode=returncode, plugin=plugin)
    def test_counts_details_encodings_incomplete_and_tampered_logs(self):
        for errors, records in ((0, 17), (0, 0), (3, 900)):
            with self.subTest(errors=errors, records=records):
                r = self.parse(native_log(errors=errors, records=records))
                self.assertEqual(("FAIL" if errors else "PASS", errors, records, True, "target", "Generated Patch.esp"), (r["status"], r["errors"], r["records"], r["marker_found"], r["scope"], r["plugin"]))
        r_cp = self.parse(native_log(errors=1, details=NATIVE_DETAILS.replace("BrokenReference", "Caf\u00e9")).encode("cp1252"))
        r_m = self.parse(native_log(errors=1, details="[00:01]     NAME - Base\\Skyrim.esm [STAT:00000123] -> [03001234] <Error: Could not be resolved>\n"))
        self.assertEqual(("FAIL", 1, 2, "FAIL", "Generated Patch.esp", 1), (r_cp["status"], r_cp["errors"], len(r_cp["details"]), r_m["status"], r_m["plugin"], len(r_m["details"])))
        for enc in ("utf-8-sig", "utf-16"): self.assertEqual(("PASS", 17), (lambda r: (r["status"], r["records"]))(self.parse(CLEAN_LOG.replace("00:02", "1:00:02").encode(enc))))
        for text, expected in ((CLEAN_LOG, "PASS"), (native_log(errors=1, details=NATIVE_DETAILS), "FAIL")):
            r_dup = self.parse(text + text)
            self.assertEqual((expected, 2 if expected == "FAIL" else 0), (r_dup["status"], len(r_dup["details"])))
        self.assertEqual(("INCOMPLETE", "FAIL", "INCOMPLETE", "INCOMPLETE", False, "INCOMPLETE", "INCOMPLETE"), (
            self.parse(native_log(errors=1, details=NATIVE_DETAILS) + native_log(errors=1, details=NATIVE_DETAILS.replace("NAME - Base", "Other Field")))["status"],
            self.parse(CLEAN_LOG, returncode=7)["status"], self.parse("No final log\n", returncode=7)["status"],
            xedit.parse_check_log(self.base / "absent.log", started_ns=time.time_ns())["status"],
            xedit.parse_check_log(self.base / "absent.log", started_ns=time.time_ns())["marker_found"],
            self.parse(CLEAN_LOG, stale=True)["status"], self.parse(CLEAN_LOG, returncode=None)["status"]))
        for text in (native_log("Skyrim.esm", errors=1, details=NATIVE_DETAILS),
                     CLEAN_LOG.replace("Checking for Errors in [02] Generated Patch.esp", "Checking for Errors in [02] Folder/Generated Patch.esp"),
                     CLEAN_LOG.replace("[00:02] Done:", "[00:01] Checking for Errors in Skyrim.esm\n[00:02] Done:"),
                     NATIVE_DETAILS + CLEAN_LOG, CLEAN_LOG + NATIVE_DETAILS, CLEAN_LOG + "[00:03] Start: Checking for Errors\n"):
            with self.subTest(attr=text[:40]): self.assertEqual(("INCOMPLETE", None, []), (lambda r: (r["status"], r["plugin"], r["details"]))(self.parse(text)))
        for text in ("", "Background Loader: finished\n", CLEAN_LOG.replace("Start: Checking for Errors", "User says Start: Checking for Errors"),
                     CLEAN_LOG.replace("Processed Records: 17, ", ""), CLEAN_LOG.replace("Records: 17", "Records: -1"),
                     CLEAN_LOG.replace("Errors found: 0", "Errors found: no"), CLEAN_LOG.replace("Elapsed Time: 00:01", "Elapsed Time: bad"),
                     CLEAN_LOG.replace("--= All Done =--", "--= All Done"), CLEAN_LOG.replace("[00:02] --= All Done =--\n", ""),
                     CLEAN_LOG.rstrip("\n"), CLEAN_LOG + "[00:03] Done: Checking for Errors, Processed Records: bad\n",
                     CLEAN_LOG + CLEAN_LOG.replace("Records: 17", "Records: 18"), CLEAN_LOG + CLEAN_LOG.replace("Errors found: 0", "Errors found: 2"),
                     CLEAN_LOG.replace("[00:02] --= All Done =--\n", "") + CLEAN_LOG, native_log(details=NATIVE_DETAILS)):
            with self.subTest(bad=text[:40]): self.assertEqual("INCOMPLETE", self.parse(text)["status"])
        for err in ("--= Error =--", "Background Loader: <Error: malformed master>", "An error occured while loading your active modules.",
                    "Error during Checking for Errors: bad record", "Aborted: Checking for Errors"):
            for text in (err + "\n" + CLEAN_LOG, CLEAN_LOG + err + "\n"): self.assertEqual("INCOMPLETE", self.parse(text)["status"])
        orig = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda p: (d := orig(p), p.write_bytes(d + b"changed\n"), d)[2]): self.assertEqual("INCOMPLETE", self.parse(CLEAN_LOG)["status"])
        linked = self.base / "linked.log"
        linked.write_text(CLEAN_LOG, encoding="utf-8")
        os.link(linked, self.base / "other.log")
        self.assertEqual("INCOMPLETE", xedit.parse_check_log(linked, started_ns=linked.stat().st_mtime_ns, plugin="Generated Patch.esp")["status"])
        real, slink = self.base / "real.log", self.base / "slinked.log"
        real.write_text(CLEAN_LOG, encoding="utf-8")
        try: slink.symlink_to(real)
        except OSError: return
        self.assertEqual("INCOMPLETE", xedit.parse_check_log(slink, started_ns=real.stat().st_mtime_ns, plugin="Generated Patch.esp")["status"])

class XeditConsumerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.tools = self.base.resolve() / "tools with spaces"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        self.exe_bytes, self.archive = FAKE_EXE.encode("utf-8"), self.base / "synthetic package.zip"
        with zipfile.ZipFile(self.archive, "w") as pkg:
            pkg.writestr("xTESEdit64.exe", self.exe_bytes)
            pkg.writestr("LICENSE.txt", b"synthetic distribution notice\n")
            pkg.writestr("Edit Scripts/Other.pas", b"other packaged asset\n")
        for p in (mock.patch.dict(xedit.PIN, {"asset": "synthetic package.zip", "sha256": modops.sha256(self.archive), "exe_sha256": digest(self.exe_bytes)}),
                  mock.patch.object(modops, "download_verified", side_effect=self._download),
                  mock.patch.object(modops, "ensure_7zip", return_value=self.base / "unused 7za.exe")):
            p.start()
            self.addCleanup(p.stop)
        self.configure()
        self.downloads = []
    def _download(self, url, path, expected):
        path = Path(path)
        self.downloads.append(path)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.archive.read_bytes())
        modops.check_hash(path, expected)
        return path
    def configure(self, **extra):
        self.config = {"schema": "modops.modlist-catalog.v1", "entries": [], "xedit": dict(xedit.PIN), **extra}
        modops.write_json(self.ctx.catalogue, self.config)
    def put_mod(self, provider, name, data=b"TES4 synthetic plugin"):
        path = self.mo2 / "mods" / provider / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path
    def profile(self, *providers):
        (self.ctx.profile_dir / "modlist.txt").write_text("".join(f"+{p}\n" for p in providers), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_bytes(b"*Unrelated.esp\r\n")
        (self.ctx.profile_dir / "loadorder.txt").write_bytes(b"Skyrim.esm\r\nGenerated Patch.esp\r\nUnrelated.esp\r\n")
    def target(self):
        p = self.put_mod("ModOps - CHT Fill", "Generated Patch.esp")
        self.profile("ModOps - CHT Fill")
        return p
    def runner(self, mode="clean", target=None, result_type="completed"):
        def run(ctx, exe, arguments, label):
            env = dict(os.environ, FAKE_XEDIT_MODE=mode)
            if target is not None: env["FAKE_XEDIT_TARGET"] = str(target)
            res = subprocess.run([sys.executable, "-B", str(exe), *arguments], capture_output=True, text=True, timeout=15, env=env)
            if result_type == "int": return res.returncode
            if result_type == "none":
                res.check_returncode()
                return None
            return res
        return run

    def test_targets_refusals_and_installation(self):
        self.configure(synthesis={"enabled": True, "output_mod": "Custom Synthesis Output"})
        expected = {n: self.put_mod("ModOps - CHT Fill", n) for n in ("Fill.esp", "FillMaster.esm", "FillLight.esl")}
        expected["Synthesis.esp"], expected["FNIS.ESP"] = self.put_mod("Custom Synthesis Output", "Synthesis.esp"), self.put_mod("Pandora Output", "FNIS.ESP")
        for m, f in (("Pandora Output", "NotPandora.esp"), ("ModOps - MCM Presets", "MCM/Settings/config.ini"), ("Author Mod", "Author.esp"), ("Disabled", "Disabled.esp"), ("ModOps - CHT Fill", "Shadowed.esp")):
            self.put_mod(m, f)
        winning = self.put_mod("Author Mod", "shadowed.ESP", b"author winner")
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"vanilla")
        self.profile("Author Mod", "ModOps - MCM Presets", "Pandora Output", "Custom Synthesis Output", "ModOps - CHT Fill")
        with (self.ctx.profile_dir / "modlist.txt").open("a", encoding="utf-8") as s: s.write("-Disabled\n")
        rows, kinds = xedit.generated_targets(self.ctx), {"ModOps - CHT Fill": "cht_fill", "Custom Synthesis Output": "synthesis", "Pandora Output": "pandora"}
        self.assertTrue(set(expected) == {r["plugin"] for r in rows} and winning.read_bytes() == b"author winner" and all((expected[r["plugin"]], kinds[r["provider"]]) == (Path(r["path"]), r["kind"]) for r in rows))
        p_synth = self.put_mod("Synthesis Output", "Synth.esp")
        self.profile("Synthesis Output")
        self.configure(synthesis={"enabled": False})
        self.assertEqual([p_synth], [Path(r["path"]) for r in xedit.generated_targets(self.ctx)])
        engine = "Pandora Behaviour Engine v5.0.0-beta"
        p_fnis = self.put_mod(engine, "FNIS.esp")
        self.put_mod(engine, "Unrelated.esp"), self.put_mod("Author Mod", "FNIS.esp")
        self.configure(entries=[self.entry(engine, kind="github", repo=modops.PANDORA_REPO, plugins=["FNIS.esp"])])
        self.profile(engine, "Author Mod")
        r_pan = xedit.generated_targets(self.ctx)
        self.assertEqual(([p_fnis], "pandora"), ([Path(r["path"]) for r in r_pan], r_pan[0]["kind"]))
        self.profile("Author Mod", engine)
        self.assertEqual([], xedit.generated_targets(self.ctx))
        self.setUp()
        p_case = self.put_mod("modops - cht fill", "Generated Patch.ESP")
        self.profile("modops - cht fill")
        self.assertEqual([p_case], [Path(r["path"]) for r in xedit.generated_targets(self.ctx)])
        self.setUp()
        self.target(), self.put_mod("Author Mod", "generated patch.ESP"), self.put_mod("Author Mod", "Author.esp")
        self.profile("Author Mod", "ModOps - CHT Fill")
        for name in ("Generated Patch.esp", "Author.esp", "Absent.esp", "../Generated Patch.esp", "..\\Generated Patch.esp", "C:\\Generated Patch.esp", "/Generated Patch.esp", "folder/Generated Patch.esp", "Generated Patch.esp:stream", ""):
            with self.assertRaises(modops.ModopsError): xedit.check_generated_plugin(self.ctx, name, runner=lambda *a, **k: self.fail("must not launch"))
        self.setUp()
        exe = xedit.ensure_xedit(self.ctx)
        self.assertTrue((exe, exe.read_bytes(), (exe.parent / "LICENSE.txt").read_bytes(), (exe.parent / "Edit Scripts" / "Other.pas").read_bytes(), xedit.ensure_xedit(self.ctx))
                        == (self.ctx.tools / xedit.PIN["path"], self.exe_bytes, b"synthetic distribution notice\n", b"other packaged asset\n", exe) and all(p.is_relative_to(self.ctx.tools / "downloads") for p in self.downloads))
        cache = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache.write_bytes(b"tampered cached package")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertEqual(self.exe_bytes, exe.read_bytes())
        exe.write_bytes(b"tampered native executable")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertEqual(b"tampered native executable", exe.read_bytes())
        self.setUp()
        cache2 = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache2.parent.mkdir(parents=True)
        cache2.write_bytes(b"corrupt cache")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertTrue(not (self.ctx.tools / xedit.PIN["path"]).exists() and cache2.read_bytes() == b"corrupt cache")
        self.setUp()
        with zipfile.ZipFile(self.archive, "w") as pkg: pkg.writestr("xTESEdit64.exe", b"wrong executable")
        with mock.patch.dict(xedit.PIN, {"sha256": modops.sha256(self.archive)}):
            self.configure()
            with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())
        self.setUp()
        self.config["xedit"]["exe_sha256"] = "0" * 64
        modops.write_json(self.ctx.catalogue, self.config)
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())
    def test_clean_runners_outcomes_and_integrity_guards(self):
        target = self.target()
        originals = {p: p.read_bytes() for p in self.ctx.profile_dir.iterdir()}
        res = xedit.check_generated_plugin(self.ctx, "generated patch.ESP", runner=self.runner())
        run_dir = Path(res["run_dir"])
        self.assertTrue((res["check"]["status"], res["returncode"], res["process_status"], (res["check"]["errors"], res["check"]["records"]), res["input_sha256"], res["exe_sha256"], res["check"]["scope"], res["check"]["plugin"],
                         run_dir.is_relative_to(self.ctx.tools / "xedit-checks"), Path(res["log_path"]).is_relative_to(run_dir), Path(res["log_path"]).is_file())
                        == ("PASS", 0, "SUCCESS", (0, 17), digest(target.read_bytes()), xedit.PIN["exe_sha256"], "target", target.name, True, True, True) and all(p.read_bytes() == data for p, data in originals.items()))
        sec = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner())
        self.assertTrue(sec["check"]["status"] == "PASS" and run_dir != Path(sec["run_dir"]) and res["log_path"] != sec["log_path"])
        exe, log, args = self.ctx.tools / xedit.PIN["path"], Path(res["log_path"]), res["arguments"]
        muts = [[*args, o] for o in ("-autoload", "-autoexit", "-script:unused.pas", "-quickedit", "-quickedit:Generated Patch.esp", "-quickautoclean", "-qac", "-unknown", "Skyrim.esm", "-sse", "-R:" + str(log))] + [
            [a for a in args if a != "-CheckForErrors"], ["-edit" if a == "-CheckForErrors" else a for a in args],
            [*args[:-1], str(self.base / "Generated Patch.esp")], [*args[:-1], "../Generated Patch.esp"], [*args[:-1], "..\\Generated Patch.esp"], [*args[:-1], "C:\\Generated Patch.esp"]]
        for inv in muts:
            log.unlink(missing_ok=True)
            self.assertTrue(subprocess.run([sys.executable, "-B", str(exe), *inv], capture_output=True, text=True, timeout=15).returncode != 0 and not log.exists())
        native = self.runner("invalid-link")
        res_n = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=lambda c, e, a, l: (self.assertNotEqual(0, native(c, e, a, l).returncode), 0)[1])
        self.assertEqual((0, "FAIL", 1, 2), (res_n["returncode"], res_n["check"]["status"], res_n["check"]["errors"], len(res_n["check"]["details"])))
        for errors, code in ((1, 1), (128, 127)):
            details = "".join(f"[00:01] BrokenReference [REFR:{0x02000100 + i:08X}]\n[00:01]     NAME - Base -> [{0x03000100 + i:08X}] <Error: Could not be resolved>\n" for i in range(errors))
            def launch(cmd, **kw):
                lp = max((self.ctx.tools / "xedit-checks").glob("*/plugins.txt"), key=lambda p: p.stat().st_mtime_ns).with_name("xedit.log")
                lp.write_text(native_log(errors=errors, records=200, details=details), encoding="utf-8")
                stamp = time.time_ns() + 1_000_000_000
                os.utime(lp, ns=(stamp, stamp))
                return mock.Mock(pid=123456, returncode=code, wait=mock.Mock(return_value=code))
            with mock.patch.object(modops.subprocess, "Popen", side_effect=launch):
                r = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp")
                self.assertEqual(("FAIL", code, "COMPLETED", errors, True), (r["status"], r["returncode"], r["process_status"], r["check"]["errors"], r["check"]["marker_found"]))
        waits = []
        with mock.patch.object(modops.subprocess, "Popen", return_value=mock.Mock(pid=123456, wait=lambda timeout: (waits.append(timeout), (_ for _ in ()).throw(subprocess.TimeoutExpired("authored", timeout)) if len(waits) == 1 and timeout < 1200 else 0)[1])), mock.patch.object(modops.subprocess, "run"):
            r_to = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp")
        self.assertEqual(("INCOMPLETE", "INCOMPLETE", None, False, False), (r_to["status"], r_to["process_status"], r_to["returncode"], r_to["check"]["marker_found"], Path(r_to["log_path"]).exists()))
        self.ctx.tools.mkdir(parents=True, exist_ok=True)
        (self.ctx.tools / "SSEEdit.log").write_text(CLEAN_LOG, encoding="utf-8")
        for mode, exp in (("invalid-link", "FAIL"), ("missing-log", "INCOMPLETE"), ("missing-marker", "INCOMPLETE"), ("stale", "INCOMPLETE"), ("nonzero", "FAIL"),
                          ("nonzero-no-marker", "INCOMPLETE"), ("conflicting", "INCOMPLETE"), ("wrong-target", "INCOMPLETE"), ("master-detail", "INCOMPLETE"),
                          ("multiple-targets", "INCOMPLETE"), ("missing-footer", "INCOMPLETE"), ("loader-error", "INCOMPLETE"), ("partial", "INCOMPLETE"), ("repeated", "PASS")):
            r = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner(mode))
            self.assertEqual(exp, r["check"]["status"])
            if mode == "invalid-link": self.assertTrue(any("Could not be resolved" in l for l in r["check"]["details"]))
        before = digest(target.read_bytes())
        r_chg = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner("changed-input", target))
        self.assertTrue((r_chg["check"]["status"], r_chg["input_sha256"]) == ("INCOMPLETE", before) and before != digest(target.read_bytes()))
        r_del = xedit.check_generated_plugin(self.ctx, target.name, runner=self.runner("deleted-input", target))
        self.assertEqual(("INCOMPLETE", False), (r_del["check"]["status"], target.exists()))
        target = self.target()
        self.assertEqual("INCOMPLETE", xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=lambda c, e, a, l: (comp := self.runner()(c, e, a, l), os.link(Path(next(x[3:] for x in a if x.startswith("-R:"))), self.base / "outside-run.log"), comp)[2])["check"]["status"])
        for mode in ("changed-exe", "deleted-exe"):
            self.configure(), self.ctx.tools.joinpath(xedit.PIN["path"]).unlink(missing_ok=True)
            self.assertEqual("INCOMPLETE", xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner(mode))["check"]["status"])
        self.configure()
        for rt in ("none", "int"): self.assertEqual("PASS", xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner(result_type=rt))["check"]["status"])
        for exc in (modops.ModopsError("m"), OSError("o"), subprocess.TimeoutExpired("t", 1)):
            self.assertEqual("INCOMPLETE", xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=lambda *a, e=exc: (_ for _ in ()).throw(e))["check"]["status"])
        probe = self.base / "symlink-probe"
        try: probe.symlink_to(self.base / "absent")
        except OSError: return
        probe.unlink()
        def sym_linked(ctx, exe, arguments, label):
            comp, lp, out = self.runner()(ctx, exe, arguments, label), Path(next(a[3:] for a in arguments if a.startswith("-R:"))), self.base / "outside-run.log"
            lp.rename(out), lp.symlink_to(out)
            return comp
        self.assertEqual("INCOMPLETE", xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=sym_linked)["check"]["status"])

if __name__ == "__main__":
    unittest.main()
