"""TEMP-only locked-runner tests. Only the authored Python fake is executed."""
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_synthesis as synthesis


FAKE = r'''import hashlib, json, os, pathlib, struct, sys, time
args = sys.argv[1:]
def option(name):
    return pathlib.Path(args[args.index(name) + 1])
output = option('--OutputDirectory')
pipeline = json.loads(option('--PipelineSettingsPath').read_text(encoding='utf-8'))
profile = pipeline['Profiles'][0]
settings_path = option('--ExtraDataFolder') / profile['Nickname'] / 'Merge' / 'settings.json'
settings = json.loads(settings_path.read_text(encoding='utf-8'))
mode = settings.get('mode', 'ok')
if profile['UpdateLoadOrderAfterRun'] or profile['IgnoreMissingMods']:
    raise RuntimeError('unsafe profile')
if mode == 'timeout':
    if settings.get('child_pid_file'):
        pathlib.Path(settings['child_pid_file']).write_text(str(os.getpid()), encoding='ascii')
    time.sleep(10)
if mode == 'missing':
    sys.exit(0)
order = option('--LoadOrderFilePath').read_text(encoding='utf-8')
if '*Synthesis.esp' in order:
    raise RuntimeError('previous output fed back into patcher')
state = option('--PersistencePath') / 'FormIDs.txt'
if settings.get('expect_state') and not state.is_file():
    raise RuntimeError('lost persisted FormIDs')
state.write_text('Synthesis.esp:000800\n', encoding='utf-8')
def sub(tag, body):
    return tag + struct.pack('<H', len(body)) + body
def plugin(author, master='Skyrim.esm'):
    body = sub(b'HEDR', struct.pack('<fII', 1.71, 0, 0x801))
    body += sub(b'CNAM', author.encode() + b'\0')
    body += sub(b'MAST', master.encode() + b'\0') + sub(b'DATA', bytes(8))
    return struct.pack('<4sIIIIHH', b'TES4', len(body), 0, 0, 0, 44, 0) + body
source = option('--DataFolderPath') / 'Skyrim.esm'
author = hashlib.sha256(source.read_bytes() + order.encode()).hexdigest()
master = 'Missing.esm' if mode == 'bad-master' else 'Skyrim.esm'
result = plugin(author, master)
if mode == 'light':
    result = result[:8] + struct.pack('<I', 0x200) + result[12:]
(output / 'Synthesis.esp').write_bytes(result)
if mode == 'extra':
    (output / 'Surprise.esp').write_bytes(plugin(author))
if mode == 'malformed':
    (output / 'Synthesis.esp').write_bytes(b'TES4' + bytes(20))
if mode == 'mutate-input':
    source.write_bytes(plugin('changed externally', ''))
if mode == 'mutate-settings':
    settings_path.write_text('{}', encoding='utf-8')
print('authored fake diagnostic', file=sys.stderr)
if mode == 'mutate-archive':
    (option('--DataFolderPath') / 'test.bsa').write_bytes(b'changed during execution')
if mode == 'mutate-archive-restored-mtime':
    archive = option('--DataFolderPath') / 'test.bsa'
    before = archive.stat()
    data = archive.read_bytes()
    archive.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    os.utime(archive, ns=(before.st_atime_ns, before.st_mtime_ns))
print('authored fake completed')
if mode == 'failure':
    sys.exit(7)
'''


def plugin(author="base", masters=()):
    def sub(tag, body):
        return tag + struct.pack("<H", len(body)) + body
    body = sub(b"HEDR", struct.pack("<fII", 1.71, 0, 0x800))
    body += sub(b"CNAM", author.encode() + b"\0")
    for master in masters:
        body += sub(b"MAST", master.encode() + b"\0") + sub(b"DATA", bytes(8))
    return struct.pack("<4sIIIIHH", b"TES4", len(body), 0, 0, 0, 44, 0) + body


class LockedSynthesisSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "# fake profile\n")
        self.source = self.game / "Data" / "Skyrim.esm"
        self.source.write_bytes(plugin())
        self.catalog([])
        self.output = self.mo2 / "mods" / "Synthesis Output"
        self.cli = self.bundle("cli", cli=True)
        self.patcher = self.bundle("patcher")
        self.settings_root = self.base / "Pinned Settings"
        self.settings_root.mkdir()
        self.settings = self.settings_root / "settings.json"
        modops.write_json(self.settings, {"mode": "ok"})
        self.pipeline = self.base / "Pinned Pipeline.json"
        self.document = {"Version": 2, "Profiles": [{
            "Nickname": "Smoke", "ID": "smoke-id", "TargetRelease": "SkyrimSE",
            "UpdateLoadOrderAfterRun": False, "SplitIfMaxMastersExceeded": False,
            "IgnoreMissingMods": False, "FormIdPersistence": "Text",
            "MutagenVersioning": "Manual", "MutagenManualVersion": "0.54.4",
            "SynthesisVersioning": "Manual", "SynthesisManualVersion": "0.36.6",
            "LockToCurrentVersioning": True, "TargetLanguage": "English",
            "UseUtf8ForEmbeddedStrings": True, "MasterStyle": "Full",
            "Groups": [{"On": True, "Name": "Synthesis", "Patchers": [{
                "$type": synthesis.CLI_TYPE, "On": True, "Nickname": "Merge",
                "PathToExecutable": str(Path(self.patcher["root"]) / "fake.exe")
            }]}]
        }]}
        modops.write_json(self.pipeline, self.document)
        self.config = {"enabled": True, "pipeline": str(self.pipeline),
                       "pipeline_sha256": modops.sha256(self.pipeline),
                       "profile_identifier": "Smoke", "output_mod": "Synthesis Output",
                       "outputs": ["Synthesis.esp"], "max_masters": 200,
                       "cli": self.cli, "patchers": {"Merge": {
                           "bundle": self.patcher, "settings_root": str(self.settings_root),
                           "settings_files": synthesis._tree(self.settings_root)}}}
        idle = mock.patch.object(synthesis, "_idle")
        idle.start()
        self.addCleanup(idle.stop)
        self.real_popen = subprocess.Popen
        transport = mock.patch.object(synthesis.subprocess, "Popen", side_effect=self.fake_mo2)
        transport.start()
        self.addCleanup(transport.stop)
        self.runs = 0

    def bundle(self, name, *, cli=False):
        root = self.base / name
        root.mkdir()
        (root / "fake.exe").write_text(FAKE, encoding="utf-8", newline="\n")
        manifest = self.base / (name + "-manifest.json")
        modops.write_json(manifest, {"schema": "modops.synthesis-bundle.v1",
            "repo": "Mutagen-Modding/Synthesis" if cli else "fixture/Patcher",
            "commit": synthesis.SOURCE_COMMIT if cli else "b" * 40,
            "sdk": "10.0.403", "self_contained": True, "entrypoint": "fake.exe",
            "dependency_locks": {"packages.lock.json": "a" * 64},
            "files": synthesis._tree(root)})
        return {"root": str(root), "manifest": str(manifest), "sha256": modops.sha256(manifest)}

    def fake_mo2(self, command, **kwargs):
        if Path(command[0]).name.casefold() != "modorganizer.exe":
            return self.real_popen(command, **kwargs)
        args = [s[1:-1] if s.startswith('"') and s.endswith('"') else s
                for s in shlex.split(command[5], posix=False)]
        if getattr(self, "drop_marker", False):
            self.runs += 1
            return self.real_popen([sys.executable, "-c", "pass"], **kwargs)
        self.runs += 1
        return self.real_popen([sys.executable, "-B", *args[:3], sys.executable,
                                "-B", args[3], *args[4:]], **kwargs)

    def repin_pipeline(self):
        modops.write_json(self.pipeline, self.document)
        self.config["pipeline_sha256"] = modops.sha256(self.pipeline)

    def mode(self, value, **extra):
        modops.write_json(self.settings, {"mode": value, **extra})
        self.config["patchers"]["Merge"]["settings_files"] = synthesis._tree(self.settings_root)

    def run_patch(self):
        return synthesis.run_synthesis(self.ctx, self.config)

    def output_bytes(self):
        return (self.output / "Synthesis.esp").read_bytes()

    def test_controller_publishes_and_reuses_real_locked_runner_receipt(self):
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli):
            entries, first = modops.apply_synthesis(self.ctx, [], self.config)
            self.assertEqual("GENERATED", first["status"])
            self.assertIn("+Synthesis Output", (self.ctx.profile_dir / "modlist.txt").read_text())
            self.assertIn("*Synthesis.esp", (self.ctx.profile_dir / "plugins.txt").read_text())
            entries, second = modops.apply_synthesis(self.ctx, entries, self.config)
        self.assertEqual("CURRENT", second["status"])
        self.assertEqual(1, self.runs)

    def test_disabled_needs_no_tools_or_files(self):
        self.assertEqual({"status": "NOT_CONFIGURED"}, synthesis.run_synthesis(self.ctx, {"enabled": False}))
        self.assertFalse(self.output.exists())
        self.assertEqual(0, self.runs)

    def test_receipt_reuses_outputs_without_feeding_itself_back(self):
        before = (self.ctx.profile_dir / "plugins.txt").read_bytes()
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertEqual(before, (self.ctx.profile_dir / "plugins.txt").read_bytes())
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Synthesis.esp\n")
        # Publication inserts the output row but preserves the owner comment.
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Synthesis Output\n# fake profile\n")
        self.assertEqual("CURRENT", self.run_patch()["status"])
        self.assertEqual(1, self.runs)
        self.assertEqual("Synthesis.esp:000800\n", (self.output / synthesis.PERSISTENCE / "FormIDs.txt").read_text())

    def test_plugin_content_change_regenerates_and_keeps_formid_state(self):
        self.run_patch()
        before = self.output_bytes()
        self.source.write_bytes(plugin("new input"))
        self.mode("ok", expect_state=True)
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertNotEqual(before, self.output_bytes())
        self.assertEqual(2, self.runs)

    def test_active_order_change_invalidates_receipt(self):
        for name in ("A.esp", "B.esp"):
            (self.game / "Data" / name).write_bytes(plugin(masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*A.esp\n*B.esp\n")
        self.run_patch()
        before = self.output_bytes()
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*B.esp\n*A.esp\n")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertNotEqual(before, self.output_bytes())

    def test_changed_virtual_winner_and_localized_assets_invalidate(self):
        folder = self.mo2 / "mods" / "Override"
        (folder / "Strings").mkdir(parents=True)
        (folder / "Skyrim.esm").write_bytes(plugin("override"))
        (folder / "Strings" / "Skyrim_Chinese.strings").write_bytes(b"CHT v1")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Override\n")
        self.run_patch()
        (folder / "Strings" / "Skyrim_Chinese.strings").write_bytes(b"CHT v2")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "-Override\n")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertEqual(3, self.runs)

    def test_archive_content_change_invalidates(self):
        archive = self.game / "Data" / "Skyrim - Interface.bsa"
        archive.write_bytes(b"strings v1")
        self.run_patch()
        archive.write_bytes(b"strings v2")
        self.assertEqual("GENERATED", self.run_patch()["status"])
    def test_archive_hash_is_cached_and_changes_are_detected(self):
        archive = self.game / "Data" / "test.bsa"
        archive.write_bytes(b"archive one")
        real_hash = modops.sha256
        hashed = []
        def record_hash(path):
            if Path(path) == archive:
                hashed.append(path)
            return real_hash(path)
        with mock.patch.object(modops, "sha256", side_effect=record_hash):
            self.run_patch()
            self.assertEqual("CURRENT", self.run_patch()["status"])
            self.assertEqual(1, len(hashed))
            archive.write_bytes(b"archive two changed")
            self.assertEqual("GENERATED", self.run_patch()["status"])
            self.assertEqual(2, len(hashed))

    def test_archive_change_during_execution_is_not_published(self):
        archive = self.game / "Data" / "test.bsa"
        archive.write_bytes(b"before")
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("mutate-archive")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))

    def test_archive_same_size_rewrite_with_restored_mtime_invalidates(self):
        archive = self.game / "Data" / "test.bsa"
        archive.write_bytes(b"archive one")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        before = archive.stat()
        archive.write_bytes(b"archive two")
        os.utime(archive, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = archive.stat()
        self.assertEqual((before.st_size, before.st_mtime_ns),
                         (after.st_size, after.st_mtime_ns))
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertEqual(2, self.runs)
        self.assertEqual("CURRENT", self.run_patch()["status"])
        self.assertEqual(2, self.runs)

    def test_archive_same_size_rewrite_during_execution_is_not_published(self):
        archive = self.game / "Data" / "test.bsa"
        archive.write_bytes(b"archive one")
        self.run_patch()
        accepted = synthesis._tree(self.output)
        before = archive.stat()
        self.mode("mutate-archive-restored-mtime")
        with self.assertRaises(ValueError):
            self.run_patch()
        after = archive.stat()
        self.assertEqual((before.st_size, before.st_mtime_ns),
                         (after.st_size, after.st_mtime_ns))
        self.assertNotEqual(b"archive one", archive.read_bytes())
        self.assertEqual(accepted, synthesis._tree(self.output))
        self.assertEqual(2, self.runs)

    def test_archive_identity_failure_does_not_certify_cached_input(self):
        archive = self.game / "Data" / "test.bsa"
        archive.write_bytes(b"archive one")
        self.run_patch()
        accepted = synthesis._tree(self.output)
        with mock.patch.object(synthesis, "_archive_identity", side_effect=OSError("metadata unavailable")):
            with self.assertRaises(OSError):
                self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))
        self.assertEqual(1, self.runs)

    def test_language_encoding_and_master_style_are_required(self):
        profile = self.document["Profiles"][0]
        for key, bad in (("TargetLanguage", "Chinese"), ("UseUtf8ForEmbeddedStrings", False),
                         ("MasterStyle", "Small"), ("MasterStyle", None),
                         ("MasterStyleFallbackEnabled", True)):
            with self.subTest(key=key, value=bad):
                previous = profile.get(key)
                if bad is None:
                    profile.pop(key, None)
                else:
                    profile[key] = bad
                self.repin_pipeline()
                with self.assertRaises(ValueError):
                    self.run_patch()
                if previous is None:
                    profile.pop(key, None)
                else:
                    profile[key] = previous
        self.assertEqual(0, self.runs)

    def test_missing_child_marker_preserves_prior_output(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("failure")
        self.drop_marker = True
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))

    def test_stale_lock_is_recovered_and_live_lock_is_preserved(self):
        work = self.mo2 / "modops"
        work.mkdir()
        lock = work / synthesis.LOCK_NAME
        stale = {"pid": os.getpid(), "start": "different birth time", "timestamp": 1}
        modops.write_json(lock, stale)
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertFalse(lock.exists())
        self.source.write_bytes(plugin("new input"))
        live = {"pid": os.getpid(), "start": synthesis._process_start(os.getpid()), "timestamp": 1}
        modops.write_json(lock, live)
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(live, json.loads(lock.read_text()))

    def test_release_does_not_remove_replaced_lock(self):
        work = self.mo2 / "modops"
        work.mkdir()
        owner = synthesis._acquire_lock(work)
        replacement = dict(owner, token="someone else")
        modops.write_json(work / synthesis.LOCK_NAME, replacement)
        synthesis._release_lock(work, owner)
        self.assertEqual(replacement, json.loads((work / synthesis.LOCK_NAME).read_text()))

    def test_light_output_is_rejected_under_full_policy(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("light")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))


    def test_unapproved_pipeline_change_never_runs(self):
        self.pipeline.write_text('{}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(0, self.runs)

    def test_approved_pipeline_change_invalidates(self):
        self.run_patch()
        self.document["Profiles"][0]["HeaderVersionOverride"] = 1.71
        self.repin_pipeline()
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertEqual(2, self.runs)

    def test_changed_settings_require_new_pin_then_regenerate(self):
        self.run_patch()
        modops.write_json(self.settings, {"mode": "ok", "expect_state": True})
        with self.assertRaises(ValueError):
            self.run_patch()
        self.config["patchers"]["Merge"]["settings_files"] = synthesis._tree(self.settings_root)
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertEqual(2, self.runs)

    def test_transitive_tool_file_requires_pin_and_invalidates(self):
        self.run_patch()
        (Path(self.cli["root"]) / "dependency.dll").write_bytes(b"new dependency")
        with self.assertRaises(ValueError):
            self.run_patch()
        manifest = Path(self.cli["manifest"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"] = synthesis._tree(Path(self.cli["root"]))
        modops.write_json(manifest, data)
        self.cli["sha256"] = modops.sha256(manifest)
        self.assertEqual("GENERATED", self.run_patch()["status"])

    def test_disabled_git_and_solution_patchers_are_rejected(self):
        patcher = self.document["Profiles"][0]["Groups"][0]["Patchers"][0]
        patcher["On"] = False
        for kind in ("GithubPatcherSettings", "SolutionPatcherSettings"):
            with self.subTest(kind=kind):
                patcher["$type"] = synthesis.CLI_TYPE.replace("CliPatcherSettings", kind)
                self.repin_pipeline()
                with self.assertRaises(ValueError):
                    self.run_patch()
        self.assertEqual(0, self.runs)

    def test_floating_version_selection_is_rejected(self):
        self.document["Profiles"][0]["MutagenVersioning"] = "Latest"
        self.repin_pipeline()
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(0, self.runs)

    def test_failed_run_preserves_prior_patch_receipt_and_state(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("failure")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))
        log = sorted(self.ctx.backup.glob("snapshot-*/synthesis.log"))[-1].read_text()
        self.assertIn("authored fake completed", log)
        self.assertIn("authored fake diagnostic", log)

    def test_incomplete_malformed_or_surprise_output_cannot_replace_prior(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        for mode in ("missing", "extra", "bad-master", "malformed"):
            with self.subTest(mode=mode):
                self.mode(mode)
                with self.assertRaises(ValueError):
                    self.run_patch()
                self.assertEqual(accepted, synthesis._tree(self.output))

    def test_consumed_settings_mutation_does_not_publish(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("mutate-settings")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))

    def test_inputs_changed_midrun_do_not_publish(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.mode("mutate-input")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))

    def test_timeout_preserves_prior_output_and_releases_lock(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        child_pid_file = self.base / "timeout-child.pid"
        self.mode("timeout", child_pid_file=str(child_pid_file))
        self.config["timeout_seconds"] = 1.0
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))
        self.assertFalse((self.mo2 / "modops" / synthesis.LOCK_NAME).exists())
        self.assertTrue(child_pid_file.is_file(), "timeout did not reach the log-writing child")
        if os.name == "nt":
            self.assertIsNone(synthesis._process_start(int(child_pid_file.read_text(encoding="ascii"))))
        # On Windows, rename fails with WinError 32 if the shim/child still owns this log.
        logs = list(self.ctx.backup.glob("snapshot-*/synthesis.log"))
        self.assertTrue(logs)
        for log in logs:
            probe = log.with_name(log.name + ".probe")
            log.rename(probe)
            probe.rename(log)

    @unittest.skipUnless(os.name == "nt", "Windows process termination semantics")
    def test_timeout_child_already_terminating_access_denied(self):
        """ERROR_ACCESS_DENIED from TerminateProcess must not mask TimeoutExpired."""
        import ctypes

        (self.mo2 / "modops").mkdir()
        child_handle = 12345  # A mocked HANDLE; never touches a real process.
        last_error = {"code": 0}
        error_reads = []
        waits = []
        kernel = mock.Mock()

        def wait_for_child(handle, timeout_ms):
            self.assertEqual(child_handle, handle)
            waits.append(timeout_ms)
            last_error["code"] = 87  # Simulate an unrelated WinAPI error.
            return 0x102 if timeout_ms == 0 else 0  # Exit during the final wait.

        def already_terminating(handle, exit_code):
            self.assertEqual((child_handle, 1), (handle, exit_code))
            last_error["code"] = 5  # ERROR_ACCESS_DENIED from this exact call.
            return 0

        def get_last_error():
            error_reads.append(last_error["code"])
            return last_error["code"]

        kernel.WaitForSingleObject.side_effect = wait_for_child
        kernel.TerminateProcess.side_effect = already_terminating
        parent = mock.Mock(pid=424242)
        parent.poll.return_value = None
        parent.wait.side_effect = [
            subprocess.TimeoutExpired("offline fake", 0.2), 0,
        ]
        with mock.patch.object(synthesis.subprocess, "Popen", return_value=parent), \
             mock.patch.object(synthesis, "_windows_descendant_handles",
                               return_value=(kernel, [child_handle])), \
             mock.patch.object(synthesis, "terminate_tree") as taskkill, \
             mock.patch.object(ctypes, "get_last_error", side_effect=get_last_error):
            with self.assertRaises(subprocess.TimeoutExpired):
                synthesis._execute(self.ctx, "offline-fake.exe", [], {}, 0.2,
                                   self.base / "synthesis.log")

        self.assertEqual([5], error_reads, "read TerminateProcess error immediately")
        self.assertEqual(2, len(waits), "only initial probe and bounded final wait")
        self.assertEqual(0, waits[0])
        self.assertGreater(waits[1], 0)
        kernel.TerminateProcess.assert_called_once_with(child_handle, 1)
        kernel.CloseHandle.assert_called_once_with(child_handle)
        taskkill.assert_called_once()
        parent.kill.assert_called_once()
        self.assertEqual(2, parent.wait.call_count)
        self.assertEqual([], list((self.mo2 / "modops").glob("synthesis-shim-*")))

    def test_corrupt_accepted_output_is_not_certified_current(self):
        self.run_patch()
        (self.output / "Synthesis.esp").write_bytes(plugin("tampered"))
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(1, self.runs)

    def test_lock_blocks_second_generation(self):
        work = self.mo2 / "modops"
        work.mkdir()
        lock = work / synthesis.LOCK_NAME
        modops.write_json(lock, {"pid": os.getpid(), "start": synthesis._process_start(os.getpid()),
                                 "timestamp": 1})
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(0, self.runs)

    def test_missing_or_misordered_master_blocks_execution(self):
        (self.game / "Data" / "Dependent.esp").write_bytes(plugin(masters=["Absent.esm"]))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Dependent.esp\n")
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(0, self.runs)

    def test_foreign_output_provider_is_not_silently_hidden(self):
        overwrite = self.mo2 / "overwrite"
        overwrite.mkdir()
        (overwrite / "Synthesis.esp").write_bytes(plugin("foreign"))
        with self.assertRaises(ValueError):
            self.run_patch()
        self.assertEqual(0, self.runs)

    def test_failed_publication_restores_accepted_output(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        self.source.write_bytes(plugin("new input"))
        rename = Path.rename
        def fail_publish(path, destination):
            if path.name == "output" and destination == self.output:
                raise OSError("publication denied")
            return rename(path, destination)
        with mock.patch.object(Path, "rename", fail_publish):
            with self.assertRaises(OSError):
                self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))


if __name__ == "__main__":
    unittest.main()
