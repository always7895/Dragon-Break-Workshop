"""Temporary-only Synthesis provisioning tests; no downloads or builds."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

import fixture  # adds tools to sys.path
import modops_synthesis_install as installer


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()  # CI TEMP is an 8.3 alias
        self.ctx = SimpleNamespace(tools=self.base / "tools")
        self.manifest = {
            "schema": "modops.synthesis-bundle.v1",
            "repo": "Mutagen-Modding/Synthesis",
            "commit": installer._COMMIT,
            "sdk": "10.0.403",
            "self_contained": True,
            "entrypoint": "Synthesis.Bethesda.CLI.exe",
            "files": {"Synthesis.Bethesda.CLI.exe": digest(b"fake"),
                      "support/file.dll": digest(b"support")},
        }
        self.lock = self.base / "lock.json"
        self.lock.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.lock_hash = digest(self.lock.read_bytes())
        self.lock_patch = mock.patch.object(installer, "_MANIFEST", self.lock)
        self.hash_patch = mock.patch.object(installer, "_MANIFEST_HASH", self.lock_hash)
        self.lock_patch.start()
        self.hash_patch.start()
        self.addCleanup(self.lock_patch.stop)
        self.addCleanup(self.hash_patch.stop)

    def populate(self, root):
        (root / "support").mkdir(parents=True)
        (root / "Synthesis.Bethesda.CLI.exe").write_bytes(b"fake")
        (root / "support" / "file.dll").write_bytes(b"support")

    def test_existing_verified_bundle_is_reused_without_build(self):
        root = self.ctx.tools / installer._INSTALL_DIR
        self.populate(root)
        with mock.patch.object(installer, "_build") as build:
            spec = installer.ensure_synthesis_bundle(self.ctx)
        build.assert_not_called()
        self.assertEqual(spec, {"root": str(root.resolve()), "manifest": str(self.lock),
                                "sha256": self.lock_hash})

    def test_missing_bundle_is_staged_verified_and_published(self):
        def build(work, output, manifest):
            self.assertEqual(manifest, self.manifest)
            self.populate(output)
        with mock.patch.object(installer, "_build", side_effect=build):
            spec = installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual(installer._tree(Path(spec["root"])), self.manifest["files"])
        self.assertEqual(list(self.ctx.tools.iterdir()), [Path(spec["root"])])

    def test_invalid_existing_bundle_is_preserved(self):
        root = self.ctx.tools / installer._INSTALL_DIR
        self.populate(root)
        (root / "extra").write_bytes(b"keep")
        with mock.patch.object(installer, "_build") as build:
            with self.assertRaises(ValueError):
                installer.ensure_synthesis_bundle(self.ctx)
        build.assert_not_called()
        self.assertEqual((root / "extra").read_bytes(), b"keep")

    def test_bad_build_is_not_published(self):
        def build(work, output, manifest):
            self.populate(output)
            (output / "support" / "file.dll").write_bytes(b"wrong")
        with mock.patch.object(installer, "_build", side_effect=build):
            with self.assertRaises(ValueError):
                installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual(list(self.ctx.tools.iterdir()), [])

    def test_competing_destination_is_not_replaced(self):
        root = self.ctx.tools / installer._INSTALL_DIR
        def build(work, output, manifest):
            self.populate(output)
            root.mkdir()
            (root / "keep").write_bytes(b"other")
        with mock.patch.object(installer, "_build", side_effect=build):
            with self.assertRaises(FileExistsError):
                installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual((root / "keep").read_bytes(), b"other")

    def test_atomic_publish_does_not_replace_empty_destination(self):
        source = self.base / "source"
        destination = self.base / "destination"
        source.mkdir()
        destination.mkdir()
        (source / "file").write_bytes(b"content")
        with self.assertRaises(FileExistsError):
            installer._publish(source, destination)
        self.assertEqual((source / "file").read_bytes(), b"content")
        self.assertEqual(list(destination.iterdir()), [])

    def test_tampered_lock_fails_before_build(self):
        self.lock.write_text("{}", encoding="utf-8")
        with mock.patch.object(installer, "_build") as build:
            with self.assertRaises(ValueError):
                installer.ensure_synthesis_bundle(self.ctx)
        build.assert_not_called()
        self.assertFalse(self.ctx.tools.exists())

    def test_archive_rejects_traversal_and_case_collisions(self):
        for index, names in enumerate((("../escape",), ("A", "a"))):
            archive = self.base / f"bad{index}.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for name in names:
                    z.writestr(name, b"bad")
            with self.assertRaises(ValueError):
                installer._extract(archive, self.base / f"out{index}")
        self.assertFalse((self.base / "escape").exists())

    def test_build_uses_pinned_local_feed_and_locked_commands(self):
        work = self.base / "work"
        work.mkdir()
        fake_root = self.base / "pins"
        lock_dir = fake_root / "config" / "synthesis-locks"
        lock_dir.mkdir(parents=True)
        lock_bytes = b'{"dependencies":{}}'
        (lock_dir / "Project.json").write_bytes(lock_bytes)
        manifest = {"dependency_locks": {"Project/packages.lock.json": digest(lock_bytes)},
                    "provenance": {"build_evidence": r"X:\qualified\build\build-evidence.json"}}
        packages = [{"id": "pkg" + str(i), "version": "1.0.0",
                     "file": "pkg" + str(i) + ".1.0.0.nupkg", "sha256": "a" * 64}
                    for i in range(3)]
        calls = []
        def extract(archive, target):
            target.mkdir()
            if target.name == "source":
                source = target / ("Synthesis-" + installer._COMMIT)
                (source / "Project").mkdir(parents=True)
                (source / "LICENSE.md").write_bytes(b"license")
        def run(args, **kwargs):
            calls.append((args, kwargs))
            if args[1] == "publish":
                output = Path(args[args.index("--output") + 1])
                output.mkdir()
        with mock.patch.object(installer, "_ROOT", fake_root), \
             mock.patch.object(installer, "_pinned_json", return_value={"schema": 1, "packages": packages}), \
             mock.patch.object(installer, "_download") as download, \
             mock.patch.object(installer, "_extract", side_effect=extract), \
             mock.patch.object(installer.subprocess, "run", side_effect=run):
            installer._build(work, work / "bundle", manifest)
        self.assertEqual(download.call_count, len(packages) + 2)
        self.assertEqual({Path(call.args[1]).name for call in download.call_args_list[2:]},
                         {package["file"] for package in packages})
        self.assertEqual([args[1] for args, _ in calls], ["restore", "build", "publish"])
        restore, build, publish = [args for args, _ in calls]
        self.assertIn("--locked-mode", restore)
        self.assertIn("--no-http-cache", restore)
        self.assertIn("--no-restore", build)
        self.assertIn("--no-restore", publish)
        self.assertIn("--no-build", publish)
        for args, kwargs in calls:
            self.assertIn("--disable-build-servers", args)
            self.assertIn("-nodeReuse:false", args)
            self.assertIn("-p:UseSharedCompilation=false", args)
            self.assertEqual(kwargs["env"]["MSBUILDDISABLENODEREUSE"], "1")
            self.assertEqual(kwargs["env"]["DOTNET_CLI_USE_MSBUILD_SERVER"], "0")
            self.assertTrue(kwargs["check"])
            self.assertGreater(kwargs["timeout"], 0)
        config = ET.parse(restore[restore.index("--configfile") + 1]).getroot()
        sources = config.find("packageSources")
        self.assertEqual([item.tag for item in sources], ["clear", "add"])
        self.assertEqual(Path(sources.find("add").get("value")), work / "feed")
        self.assertEqual((work / "bundle" / "LICENSE.md").read_bytes(), b"license")

    def test_empty_feed_lock_fails_before_commands(self):
        work = self.base / "empty-feed"
        work.mkdir()
        def extract(archive, target):
            target.mkdir()
            if target.name == "source":
                (target / ("Synthesis-" + installer._COMMIT)).mkdir()
        with mock.patch.object(installer, "_download"), \
             mock.patch.object(installer, "_extract", side_effect=extract), \
             mock.patch.object(installer, "_pinned_json", return_value={"schema": 1, "packages": []}), \
             mock.patch.object(installer.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                installer._build(work, work / "bundle", {"dependency_locks": {}})
        run.assert_not_called()

    def test_cleanup_failure_after_publish_is_reported_and_bundle_preserved(self):
        def build(work, output, manifest):
            self.populate(output)
        with mock.patch.object(installer, "_build", side_effect=build), \
             mock.patch("modops_shared.shutil.rmtree", side_effect=OSError("locked")):
            spec = installer.ensure_synthesis_bundle(self.ctx)
        root = Path(spec["root"])
        self.assertEqual(installer._tree(root), self.manifest["files"])

    def test_cleanup_failure_does_not_hide_verification_failure(self):
        def build(work, output, manifest):
            self.populate(output)
            (output / "extra").write_bytes(b"unexpected")
        with mock.patch.object(installer, "_build", side_effect=build), \
             mock.patch("modops_shared.shutil.rmtree", side_effect=OSError("locked")):
            with self.assertRaises(ValueError) as error:
                installer.ensure_synthesis_bundle(self.ctx)
        self.assertTrue(error.exception.__notes__)
        self.assertFalse(any((path / self.manifest["entrypoint"]).is_file()
                             for path in self.ctx.tools.iterdir()))

    def test_failed_command_cleans_stage_and_is_not_published(self):
        def build(work, output, manifest):
            self.populate(output)
            raise installer.subprocess.TimeoutExpired("dotnet", 1)
        with mock.patch.object(installer, "_build", side_effect=build):
            with self.assertRaises(installer.subprocess.TimeoutExpired):
                installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual(list(self.ctx.tools.iterdir()), [])

    def test_download_checks_digest_and_redirect_protocol(self):
        class Response(io.BytesIO):
            def __init__(self, data, url):
                super().__init__(data)
                self.url = url
            def geturl(self):
                return self.url
        with mock.patch.object(installer.urllib.request, "urlopen", return_value=Response(b"bad", "https://example.invalid/file")):
            with self.assertRaises(ValueError):
                installer._download("https://example.invalid/file", self.base / "bad", digest(b"good"))
        with mock.patch.object(installer.urllib.request, "urlopen", return_value=Response(b"good", "http://example.invalid/file")):
            with self.assertRaises(ValueError):
                installer._download("https://example.invalid/file", self.base / "redirect", digest(b"good"))


if __name__ == "__main__":
    unittest.main()
