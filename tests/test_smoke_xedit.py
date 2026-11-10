"""TEMP-only xEdit consumer tests; the only launched program is authored below."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest import mock
import zipfile

from fixture import FakeMO2, modops
import modops_xedit as xedit


def native_log(plugin="Generated Patch.esp", *, errors=0, records=17, details=""):
    return ("[00:01] Start: Checking for Errors\n"
            f"[00:01] Checking for Errors in [02] {plugin}\n"
            + details
            + f"[00:02] Done: Checking for Errors, Processed Records: {records}, "
            f"Errors found: {errors}, Elapsed Time: 00:01\n"
            "[00:02] --= All Done =--\n"
            "[00:02] None of your active modules required changes.\n")


CLEAN_LOG = native_log()
NATIVE_DETAILS = ("[00:01] BrokenReference [REFR:02000123]\n"
                  "[00:01]     NAME - Base -> [03001234] <Error: Could not be resolved>\n"
                  "[00:01]     XESP - Enable Parent -> [03005678] <Error: Could not be resolved>\n")
FAKE_EXE = r'''import os
from pathlib import Path
import sys

# Only honour options verified in the pinned native plugin-mode source.
switches = {"-sse", "-checkforerrors", "-dontcache", "-nobuildrefs"}
prefixes = {"-d:", "-i:", "-p:", "-r:", "-t:"}
seen = set()
values = {}
targets = []
for arg in sys.argv[1:]:
    low = arg.lower()
    if low in switches:
        if low in seen:
            sys.exit(90)
        seen.add(low)
    elif low[:3] in prefixes:
        if low[:3] in values or not arg[3:]:
            sys.exit(90)
        values[low[:3]] = Path(arg[3:])
    elif arg.startswith("-"):
        sys.exit(91)
    else:
        if (any(c in arg for c in "/\\:") or arg.startswith(".")
                or Path(arg).suffix.lower() not in (".esm", ".esp", ".esl")):
            sys.exit(92)
        targets.append(arg)
if seen != switches or set(values) != prefixes or len(targets) != 1:
    sys.exit(93)
target = targets[0]
log, selection, temporary = (values[key] for key in ("-r:", "-p:", "-t:"))
if (not all(path.is_absolute() for path in values.values())
        or not values["-d:"].is_dir() or not values["-i:"].is_file()
        or not temporary.is_dir() or selection.parent != log.parent
        or temporary.parent != log.parent or log.exists()):
    sys.exit(94)
if selection.read_text(encoding="utf-8-sig").splitlines() != ["*" + target]:
    sys.exit(95)
if not (selection.parent / "loadorder.txt").is_file():
    sys.exit(96)
mode = os.environ.get("FAKE_XEDIT_MODE", "clean")
if mode == "missing-log":
    print("Start: Checking for Errors")
    sys.exit(0)
checked = "Skyrim.esm" if mode in ("wrong-target", "master-detail") else target
start = ("[00:01] Start: Checking for Errors\n"
         "[00:01] Checking for Errors in [02] " + checked + "\n")
details = ("[00:01] BrokenReference [REFR:02000123]\n"
           "[00:01]     NAME - Base -> [03001234] <Error: Could not be resolved>\n"
           "[00:01]     XESP - Enable Parent -> [03005678] <Error: Could not be resolved>\n")
bad = mode in ("invalid-link", "master-detail")
summary = ("[00:02] Done: Checking for Errors, Processed Records: 17, Errors found: "
           + ("1" if bad else "0") + ", Elapsed Time: 00:01\n")
footer = ("[00:02] --= All Done =--\n"
          "[00:02] None of your active modules required changes.\n")
text = start + (details if bad else "") + summary + footer
if mode in ("missing-marker", "nonzero-no-marker"):
    text = start
elif mode == "missing-footer":
    text = start + summary
elif mode == "loader-error":
    text += "[00:03] --= Error =--\n"
elif mode == "partial":
    text = text.rstrip("\n")
elif mode == "repeated":
    text += text
elif mode == "conflicting":
    text += start + summary.replace("Records: 17", "Records: 18") + footer
elif mode == "multiple-targets":
    text = start + "[00:01] Checking for Errors in [00] Skyrim.esm\n" + summary + footer
log.write_text(text, encoding="utf-8")
if mode == "stale":
    os.utime(log, ns=(1000000000, 1000000000))
if mode == "changed-input":
    Path(os.environ["FAKE_XEDIT_TARGET"]).write_bytes(b"changed during check")
if mode == "changed-exe":
    Path(__file__).write_bytes(b"changed executable")
if mode == "deleted-input":
    Path(os.environ["FAKE_XEDIT_TARGET"]).unlink()
if mode == "deleted-exe":
    Path(__file__).unlink()
sys.exit(7 if mode in ("nonzero", "nonzero-no-marker") else 1 if bad else 0)
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


class CheckLogSmoke(FakeMO2, unittest.TestCase):
    def parse(self, data, *, returncode=0, stale=False, plugin="Generated Patch.esp"):
        path = self.base / "session log.txt"
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        started = path.stat().st_mtime_ns + int(stale)
        return xedit.parse_check_log(path, started_ns=started, returncode=returncode,
                                    plugin=plugin)

    def test_native_counts_and_verified_target(self):
        for errors, records in [(0, 17), (0, 0), (3, 900)]:
            with self.subTest(errors=errors, records=records):
                result = self.parse(native_log(errors=errors, records=records))
                self.assertEqual("FAIL" if errors else "PASS", result["status"])
                self.assertEqual((errors, records), (result["errors"], result["records"]))
                self.assertTrue(result["marker_found"])
                self.assertEqual("target", result["scope"])
                self.assertEqual("Generated Patch.esp", result["plugin"])

    def test_real_subrecord_details_are_not_filename_prefixed_or_counted(self):
        details = NATIVE_DETAILS.replace("BrokenReference", "Caf\u00e9")
        result = self.parse(native_log(errors=1, details=details).encode("cp1252"))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(1, result["errors"])
        self.assertEqual(2, len(result["details"]))

    def test_master_reference_text_inside_verified_target_is_target_evidence(self):
        details = ("[00:01]     NAME - Base\\Skyrim.esm [STAT:00000123]"
                   " -> [03001234] <Error: Could not be resolved>\n")
        result = self.parse(native_log(errors=1, details=details))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("Generated Patch.esp", result["plugin"])
        self.assertEqual(1, len(result["details"]))

    def test_bom_and_native_hour_timestamps(self):
        for encoding in ("utf-8-sig", "utf-16"):
            with self.subTest(encoding=encoding):
                result = self.parse(CLEAN_LOG.replace("00:02", "1:00:02").encode(encoding))
                self.assertEqual("PASS", result["status"])
                self.assertEqual(17, result["records"])

    def test_missing_stale_and_unknown_completion_are_incomplete(self):
        missing = xedit.parse_check_log(self.base / "absent.log", started_ns=time.time_ns())
        self.assertEqual("INCOMPLETE", missing["status"])
        self.assertFalse(missing["marker_found"])
        self.assertEqual("INCOMPLETE", self.parse(CLEAN_LOG, stale=True)["status"])
        self.assertEqual("INCOMPLETE", self.parse(CLEAN_LOG, returncode=None)["status"])

    def test_wrong_master_multiple_and_partial_operations_cannot_attribute(self):
        for text in (
            native_log("Skyrim.esm", errors=1, details=NATIVE_DETAILS),
            CLEAN_LOG.replace("Checking for Errors in [02] Generated Patch.esp",
                              "Checking for Errors in [02] Folder/Generated Patch.esp"),
            CLEAN_LOG.replace("[00:02] Done:", "[00:01] Checking for Errors in Skyrim.esm\n"
                              "[00:02] Done:"),
            NATIVE_DETAILS + CLEAN_LOG,
            CLEAN_LOG + NATIVE_DETAILS,
            CLEAN_LOG + "[00:03] Start: Checking for Errors\n",
        ):
            with self.subTest(text=text):
                result = self.parse(text)
                self.assertEqual("INCOMPLETE", result["status"])
                self.assertIsNone(result["plugin"])
                self.assertEqual([], result["details"])

    def test_missing_malformed_and_conflicting_native_completion_never_passes(self):
        for text in (
            "", "Background Loader: finished\n",
            CLEAN_LOG.replace("Start: Checking for Errors", "User says Start: Checking for Errors"),
            CLEAN_LOG.replace("Processed Records: 17, ", ""),
            CLEAN_LOG.replace("Records: 17", "Records: -1"),
            CLEAN_LOG.replace("Errors found: 0", "Errors found: no"),
            CLEAN_LOG.replace("Elapsed Time: 00:01", "Elapsed Time: bad"),
            CLEAN_LOG.replace("--= All Done =--", "--= All Done"),
            CLEAN_LOG.replace("[00:02] --= All Done =--\n", ""),
            CLEAN_LOG.rstrip("\n"),
            CLEAN_LOG + "[00:03] Done: Checking for Errors, Processed Records: bad\n",
            CLEAN_LOG + CLEAN_LOG.replace("Records: 17", "Records: 18"),
            CLEAN_LOG + CLEAN_LOG.replace("Errors found: 0", "Errors found: 2"),
            CLEAN_LOG.replace("[00:02] --= All Done =--\n", "")
            + CLEAN_LOG,
            native_log(details=NATIVE_DETAILS),
        ):
            with self.subTest(text=text):
                self.assertEqual("INCOMPLETE", self.parse(text)["status"])

    def test_loader_and_runtime_errors_override_complete_success(self):
        for error in ("--= Error =--", "Background Loader: <Error: malformed master>",
                      "An error occured while loading your active modules.",
                      "Error during Checking for Errors: bad record", "Aborted: Checking for Errors"):
            for text in (error + "\n" + CLEAN_LOG, CLEAN_LOG + error + "\n"):
                with self.subTest(error=error, text=text):
                    self.assertEqual("INCOMPLETE", self.parse(text)["status"])

    def test_identical_complete_snapshots_are_accepted_without_duplicate_details(self):
        for text, expected in ((CLEAN_LOG, "PASS"),
                               (native_log(errors=1, details=NATIVE_DETAILS), "FAIL")):
            result = self.parse(text + text)
            self.assertEqual(expected, result["status"])
            self.assertEqual(2 if expected == "FAIL" else 0, len(result["details"]))
        changed_details = NATIVE_DETAILS.replace("NAME - Base", "Other Field")
        self.assertEqual("INCOMPLETE", self.parse(
            native_log(errors=1, details=NATIVE_DETAILS)
            + native_log(errors=1, details=changed_details))["status"])

    def test_process_failure_never_passes(self):
        self.assertEqual("FAIL", self.parse(CLEAN_LOG, returncode=7)["status"])
        self.assertEqual("INCOMPLETE", self.parse("No final log\n", returncode=7)["status"])

    def test_log_mutation_during_read_is_incomplete(self):
        original = Path.read_bytes
        def changing(path):
            data = original(path)
            path.write_bytes(data + b"changed\n")
            return data
        with mock.patch.object(Path, "read_bytes", changing):
            result = self.parse(CLEAN_LOG)
        self.assertEqual("INCOMPLETE", result["status"])

    def test_hardlinked_log_is_not_run_owned(self):
        path = self.base / "linked.log"
        path.write_text(CLEAN_LOG, encoding="utf-8")
        os.link(path, self.base / "other.log")
        result = xedit.parse_check_log(path, started_ns=path.stat().st_mtime_ns,
                                       plugin="Generated Patch.esp")
        self.assertEqual("INCOMPLETE", result["status"])

    def test_symlinked_log_is_not_run_owned(self):
        real = self.base / "real.log"
        real.write_text(CLEAN_LOG, encoding="utf-8")
        link = self.base / "linked.log"
        try:
            link.symlink_to(real)
        except OSError:
            self.skipTest("file symlinks unavailable")
        result = xedit.parse_check_log(link, started_ns=real.stat().st_mtime_ns,
                                       plugin="Generated Patch.esp")
        self.assertEqual("INCOMPLETE", result["status"])


class XeditFixture(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.tools = self.base.resolve() / "tools with spaces"  # CI TEMP is an 8.3 alias
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        self.exe_bytes = FAKE_EXE.encode("utf-8")
        self.archive = self.base / "synthetic package.zip"
        with zipfile.ZipFile(self.archive, "w") as package:
            package.writestr("xTESEdit64.exe", self.exe_bytes)
            package.writestr("LICENSE.txt", b"synthetic distribution notice\n")
            package.writestr("Edit Scripts/Other.pas", b"other packaged asset\n")
        patch = mock.patch.dict(xedit.PIN, {
            "asset": "synthetic package.zip",
            "sha256": modops.sha256(self.archive),
            "exe_sha256": digest(self.exe_bytes),
        })
        patch.start()
        self.addCleanup(patch.stop)
        self.configure()
        self.downloads = []

        def download(url, path, expected):
            # The network transport is fake; production digest verification is real.
            path = Path(path)
            self.downloads.append(path)
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(self.archive.read_bytes())
            modops.check_hash(path, expected)
            return path

        boundary = mock.patch.object(modops, "download_verified", side_effect=download)
        boundary.start()
        self.addCleanup(boundary.stop)
        seven = mock.patch.object(modops, "ensure_7zip", return_value=self.base / "unused 7za.exe")
        seven.start()
        self.addCleanup(seven.stop)

    def configure(self, **extra):
        self.config = {"schema": "modops.modlist-catalog.v1", "entries": [],
                       "xedit": dict(xedit.PIN), **extra}
        modops.write_json(self.ctx.catalogue, self.config)

    def put_mod(self, provider, name, data=b"TES4 synthetic plugin"):
        path = self.mo2 / "mods" / provider / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def profile(self, *providers):
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + provider + "\n" for provider in providers), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_bytes(b"*Unrelated.esp\r\n")
        (self.ctx.profile_dir / "loadorder.txt").write_bytes(
            b"Skyrim.esm\r\nGenerated Patch.esp\r\nUnrelated.esp\r\n")

    def target(self):
        path = self.put_mod("ModOps - CHT Fill", "Generated Patch.esp")
        self.profile("ModOps - CHT Fill")
        return path

    def runner(self, mode="clean", target=None, result_type="completed"):
        def run(ctx, exe, arguments, label):
            env = dict(os.environ, FAKE_XEDIT_MODE=mode)
            if target is not None:
                env["FAKE_XEDIT_TARGET"] = str(target)
            result = subprocess.run([sys.executable, "-B", str(exe), *arguments],
                                    capture_output=True, text=True, timeout=15, env=env)
            if result_type == "int":
                return result.returncode
            if result_type == "none":
                result.check_returncode()
                return None
            return result
        return run


class GeneratedTargetsSmoke(XeditFixture):
    def test_all_output_classes_and_only_visible_winners_are_selected(self):
        self.configure(synthesis={"enabled": True, "output_mod": "Custom Synthesis Output"})
        expected = {}
        for name in ("Fill.esp", "FillMaster.esm", "FillLight.esl"):
            expected[name] = self.put_mod("ModOps - CHT Fill", name)
        expected["Synthesis.esp"] = self.put_mod("Custom Synthesis Output", "Synthesis.esp")
        expected["FNIS.ESP"] = self.put_mod("Pandora Output", "FNIS.ESP")
        self.put_mod("Pandora Output", "NotPandora.esp")
        self.put_mod("ModOps - MCM Presets", "MCM/Settings/config.ini")
        self.put_mod("Author Mod", "Author.esp")
        self.put_mod("Disabled", "Disabled.esp")
        self.put_mod("ModOps - CHT Fill", "Shadowed.esp")
        winning = self.put_mod("Author Mod", "shadowed.ESP", b"author winner")
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"vanilla")
        self.profile("Author Mod", "ModOps - MCM Presets", "Pandora Output",
                     "Custom Synthesis Output", "ModOps - CHT Fill")
        with (self.ctx.profile_dir / "modlist.txt").open("a", encoding="utf-8") as stream:
            stream.write("-Disabled\n")
        rows = xedit.generated_targets(self.ctx)
        self.assertEqual(set(expected), {row["plugin"] for row in rows})
        for row in rows:
            self.assertEqual(expected[row["plugin"]], Path(row["path"]))
            kind = {"ModOps - CHT Fill": "cht_fill", "Custom Synthesis Output": "synthesis",
                    "Pandora Output": "pandora"}[row["provider"]]
            self.assertEqual(kind, row["kind"])
        self.assertEqual(b"author winner", winning.read_bytes())

    def test_retained_synthesis_output_is_checked_when_generation_is_disabled(self):
        path = self.put_mod("Synthesis Output", "Synth.esp")
        self.profile("Synthesis Output")
        self.configure(synthesis={"enabled": False})
        self.assertEqual([path], [Path(row["path"]) for row in xedit.generated_targets(self.ctx)])

    def test_packaged_pandora_fnis_uses_the_winning_official_provider(self):
        engine = "Pandora Behaviour Engine v5.0.0-beta"
        path = self.put_mod(engine, "FNIS.esp")
        self.put_mod(engine, "Unrelated.esp")
        self.put_mod("Author Mod", "FNIS.esp")
        self.configure(entries=[self.entry(
            engine, kind="github", repo=modops.PANDORA_REPO, plugins=["FNIS.esp"])])
        self.profile(engine, "Author Mod")
        rows = xedit.generated_targets(self.ctx)
        self.assertEqual([path], [Path(row["path"]) for row in rows])
        self.assertEqual("pandora", rows[0]["kind"])
        self.profile("Author Mod", engine)
        self.assertEqual([], xedit.generated_targets(self.ctx))

    def test_provider_and_plugin_matching_are_case_insensitive(self):
        path = self.put_mod("modops - cht fill", "Generated Patch.ESP")
        self.profile("modops - cht fill")
        rows = xedit.generated_targets(self.ctx)
        self.assertEqual([path], [Path(row["path"]) for row in rows])

    def test_foreign_shadowed_and_unsafe_requests_are_refused_before_launch(self):
        self.target()
        self.put_mod("Author Mod", "generated patch.ESP")
        self.put_mod("Author Mod", "Author.esp")
        self.profile("Author Mod", "ModOps - CHT Fill")
        def forbidden(*args, **kwargs):
            self.fail("a refused target must not launch any process")
        for name in ("Generated Patch.esp", "Author.esp", "Absent.esp", "../Generated Patch.esp",
                     "..\\Generated Patch.esp", "C:\\Generated Patch.esp", "/Generated Patch.esp",
                     "folder/Generated Patch.esp", "Generated Patch.esp:stream", ""):
            with self.subTest(name=name), self.assertRaises(modops.ModopsError):
                xedit.check_generated_plugin(self.ctx, name, runner=forbidden)


class XeditInstallationSmoke(XeditFixture):
    def test_verified_install_reuse_and_packaged_notices_survive(self):
        exe = xedit.ensure_xedit(self.ctx)
        self.assertEqual(self.ctx.tools / xedit.PIN["path"], exe)
        self.assertEqual(self.exe_bytes, exe.read_bytes())
        self.assertEqual(b"synthetic distribution notice\n", (exe.parent / "LICENSE.txt").read_bytes())
        self.assertEqual(b"other packaged asset\n", (exe.parent / "Edit Scripts" / "Other.pas").read_bytes())
        self.assertEqual(exe, xedit.ensure_xedit(self.ctx))
        self.assertTrue(all(path.is_relative_to(self.ctx.tools / "downloads") for path in self.downloads))

    def test_corrupt_cached_archive_is_refused(self):
        cache = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"corrupt cache")
        with self.assertRaises(modops.ModopsError):
            xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())
        self.assertEqual(b"corrupt cache", cache.read_bytes())

    def test_cached_archive_is_reverified_even_when_executable_is_installed(self):
        exe = xedit.ensure_xedit(self.ctx)
        cache = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache.write_bytes(b"tampered cached package")
        with self.assertRaises(modops.ModopsError):
            xedit.ensure_xedit(self.ctx)
        self.assertEqual(self.exe_bytes, exe.read_bytes())

    def test_corrupt_extracted_executable_is_not_published(self):
        with zipfile.ZipFile(self.archive, "w") as package:
            package.writestr("xTESEdit64.exe", b"wrong executable")
        with mock.patch.dict(xedit.PIN, {"sha256": modops.sha256(self.archive)}):
            self.configure()
            with self.assertRaises(modops.ModopsError):
                xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())

    def test_tampered_existing_executable_is_refused_not_silently_replaced(self):
        exe = xedit.ensure_xedit(self.ctx)
        exe.write_bytes(b"tampered native executable")
        with self.assertRaises(modops.ModopsError):
            xedit.ensure_xedit(self.ctx)
        self.assertEqual(b"tampered native executable", exe.read_bytes())

    def test_catalogue_pin_mismatch_refuses_install(self):
        self.config["xedit"]["exe_sha256"] = "0" * 64
        modops.write_json(self.ctx.catalogue, self.config)
        with self.assertRaises(modops.ModopsError):
            xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())


class GeneratedCheckSmoke(XeditFixture):
    def test_clean_run_uses_isolated_selection_and_retains_evidence(self):
        target = self.target()
        originals = {path: path.read_bytes() for path in self.ctx.profile_dir.iterdir()}
        result = xedit.check_generated_plugin(self.ctx, "generated patch.ESP", runner=self.runner())
        self.assertEqual("PASS", result["check"]["status"])
        self.assertEqual(0, result["returncode"])
        self.assertEqual("SUCCESS", result["process_status"])
        self.assertEqual((0, 17), (result["check"]["errors"], result["check"]["records"]))
        self.assertEqual(digest(target.read_bytes()), result["input_sha256"])
        self.assertEqual(xedit.PIN["exe_sha256"], result["exe_sha256"])
        self.assertEqual("target", result["check"]["scope"])
        self.assertEqual(target.name, result["check"]["plugin"])
        run_dir = Path(result["run_dir"])
        self.assertTrue(run_dir.is_relative_to(self.ctx.tools / "xedit-checks"))
        self.assertTrue(Path(result["log_path"]).is_relative_to(run_dir))
        self.assertTrue(Path(result["log_path"]).is_file())
        for path, data in originals.items():
            self.assertEqual(data, path.read_bytes())
        second = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=self.runner())
        self.assertEqual("PASS", second["check"]["status"])
        self.assertNotEqual(run_dir, Path(second["run_dir"]))
        self.assertNotEqual(result["log_path"], second["log_path"])

    def test_authored_executable_rejects_ignored_incompatible_and_unsafe_arguments(self):
        self.target()
        result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp",
                                               runner=self.runner())
        self.assertEqual("PASS", result["check"]["status"])
        exe = self.ctx.tools / xedit.PIN["path"]
        log = Path(result["log_path"])
        args = result["arguments"]
        mutations = [
            [*args, option]
            for option in ("-autoload", "-autoexit", "-script:unused.pas",
                           "-quickedit", "-quickedit:Generated Patch.esp",
                           "-quickautoclean", "-qac", "-unknown",
                           "Skyrim.esm", "-sse", "-R:" + str(log))
        ]
        mutations.extend([
            [arg for arg in args if arg != "-CheckForErrors"],
            ["-edit" if arg == "-CheckForErrors" else arg for arg in args],
            [*args[:-1], str(self.base / "Generated Patch.esp")],
            [*args[:-1], "../Generated Patch.esp"],
            [*args[:-1], "..\\Generated Patch.esp"],
            [*args[:-1], "C:\\Generated Patch.esp"],
        ])
        for invalid in mutations:
            with self.subTest(arguments=invalid):
                log.unlink(missing_ok=True)
                process = subprocess.run([sys.executable, "-B", str(exe), *invalid],
                                         capture_output=True, text=True, timeout=15)
                self.assertNotEqual(0, process.returncode)
                self.assertFalse(log.exists())

    def test_zero_mo2_status_does_not_erase_native_target_error_counts(self):
        self.target()
        native = self.runner("invalid-link")
        def mo2(ctx, exe, arguments, label):
            completed = native(ctx, exe, arguments, label)
            self.assertNotEqual(0, completed.returncode)
            return 0
        result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=mo2)
        self.assertEqual(0, result["returncode"])
        self.assertEqual("FAIL", result["check"]["status"])
        self.assertEqual(1, result["check"]["errors"])
        self.assertEqual(2, len(result["check"]["details"]))

    def test_default_mo2_runner_retains_native_exit_and_capped_count(self):
        self.target()
        for errors, code in ((1, 1), (128, 127)):
            details = "".join(
                f"[00:01] BrokenReference [REFR:{0x02000100 + index:08X}]\n"
                f"[00:01]     NAME - Base -> [{0x03000100 + index:08X}] "
                "<Error: Could not be resolved>\n" for index in range(errors))

            def launch(command, **kwargs):
                selection = next(path for path in (self.ctx.tools / "xedit-checks").glob("*/plugins.txt")
                                 if not path.with_name("xedit.log").exists())
                log = selection.with_name("xedit.log")
                log.write_text(native_log(errors=errors, records=200, details=details), encoding="utf-8")
                # NTFS stamps files from a coarser clock than time.time_ns(); keep the log newer than the start.
                stamp = time.time_ns() + 1_000_000_000
                os.utime(log, ns=(stamp, stamp))
                return mock.Mock(pid=123456, returncode=code, wait=mock.Mock(return_value=code))

            with self.subTest(errors=errors, code=code), \
                    mock.patch.object(modops.subprocess, "Popen", side_effect=launch):
                result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp")
                self.assertEqual("FAIL", result["status"])
                self.assertEqual(code, result["returncode"])
                self.assertEqual("COMPLETED", result["process_status"])
                self.assertEqual(errors, result["check"]["errors"])
                self.assertTrue(result["check"]["marker_found"])

    def test_default_mo2_runner_bounds_nonclosing_target_and_retains_incomplete(self):
        self.target()
        waits = []

        def wait(timeout):
            waits.append(timeout)
            if len(waits) == 1:
                self.assertLess(timeout, 1200, "target retained the generic twenty-minute deadline")
                raise subprocess.TimeoutExpired("authored nonclosing target", timeout)
            return 0

        process = mock.Mock(pid=123456, wait=wait)
        with mock.patch.object(modops.subprocess, "Popen", return_value=process), \
                mock.patch.object(modops.subprocess, "run"):
            result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp")
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual("INCOMPLETE", result["process_status"])
        self.assertIsNone(result["returncode"])
        self.assertFalse(result["check"]["marker_found"])
        self.assertFalse(Path(result["log_path"]).exists())

    def test_fake_process_outcomes_are_not_confused_with_success(self):
        self.target()
        self.ctx.tools.mkdir(parents=True, exist_ok=True)
        (self.ctx.tools / "SSEEdit.log").write_text(CLEAN_LOG, encoding="utf-8")
        for mode, expected in (("invalid-link", "FAIL"), ("missing-log", "INCOMPLETE"),
                               ("missing-marker", "INCOMPLETE"), ("stale", "INCOMPLETE"),
                               ("nonzero", "FAIL"), ("nonzero-no-marker", "INCOMPLETE"),
                               ("conflicting", "INCOMPLETE"), ("wrong-target", "INCOMPLETE"),
                               ("master-detail", "INCOMPLETE"), ("multiple-targets", "INCOMPLETE"),
                               ("missing-footer", "INCOMPLETE"), ("loader-error", "INCOMPLETE"),
                               ("partial", "INCOMPLETE"), ("repeated", "PASS")):
            with self.subTest(mode=mode):
                result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp",
                                                       runner=self.runner(mode))
                self.assertEqual(expected, result["check"]["status"])
                if mode == "invalid-link":
                    self.assertTrue(any("Could not be resolved" in line
                                        for line in result["check"]["details"]))

    def test_changed_target_never_passes(self):
        target = self.target()
        before = digest(target.read_bytes())
        result = xedit.check_generated_plugin(
            self.ctx, "Generated Patch.esp", runner=self.runner("changed-input", target))
        self.assertEqual("INCOMPLETE", result["check"]["status"])
        self.assertEqual(before, result["input_sha256"])
        self.assertNotEqual(before, digest(target.read_bytes()))

    def test_deleted_target_never_passes(self):
        target = self.target()
        result = xedit.check_generated_plugin(
            self.ctx, target.name, runner=self.runner("deleted-input", target))
        self.assertEqual("INCOMPLETE", result["check"]["status"])
        self.assertFalse(target.exists())

    def test_log_hardlink_after_process_invalidates_completed_evidence(self):
        self.target()
        native = self.runner()
        def linked(ctx, exe, arguments, label):
            completed = native(ctx, exe, arguments, label)
            log = Path(next(arg[3:] for arg in arguments if arg.startswith("-R:")))
            os.link(log, self.base / "outside-run.log")
            return completed
        result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=linked)
        self.assertEqual("INCOMPLETE", result["check"]["status"])

    def test_replaced_log_link_after_process_is_incomplete(self):
        self.target()
        probe = self.base / "symlink-probe"
        try:
            probe.symlink_to(self.base / "absent")
        except OSError:
            self.skipTest("file symlinks unavailable")
        probe.unlink()
        native = self.runner()
        def linked(ctx, exe, arguments, label):
            completed = native(ctx, exe, arguments, label)
            log = Path(next(arg[3:] for arg in arguments if arg.startswith("-R:")))
            outside = self.base / "outside-run.log"
            log.rename(outside)
            log.symlink_to(outside)
            return completed
        result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=linked)
        self.assertEqual("INCOMPLETE", result["check"]["status"])

    def test_changed_or_deleted_executable_never_passes(self):
        self.target()
        for mode in ("changed-exe", "deleted-exe"):
            with self.subTest(mode=mode):
                self.configure()
                self.ctx.tools.joinpath(xedit.PIN["path"]).unlink(missing_ok=True)
                result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp",
                                                       runner=self.runner(mode))
                self.assertEqual("INCOMPLETE", result["check"]["status"])

    def test_none_and_integer_runner_results_support_success(self):
        self.target()
        for result_type in ("none", "int"):
            with self.subTest(result_type=result_type):
                result = xedit.check_generated_plugin(
                    self.ctx, "Generated Patch.esp", runner=self.runner(result_type=result_type))
                self.assertEqual("PASS", result["check"]["status"])

    def test_launch_failure_and_timeout_are_incomplete(self):
        self.target()
        for failure in (modops.ModopsError("authored runner failure"),
                        OSError("authored launch error"),
                        subprocess.TimeoutExpired("authored fake", 1)):
            def failed(ctx, exe, arguments, label):
                raise failure
            with self.subTest(failure=type(failure).__name__):
                result = xedit.check_generated_plugin(self.ctx, "Generated Patch.esp", runner=failed)
                self.assertEqual("INCOMPLETE", result["check"]["status"])


if __name__ == "__main__":
    unittest.main()
