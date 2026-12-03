"""Temporary-only Synthesis provisioning tests; no downloads or builds."""
import hashlib, io, json, tempfile, unittest, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture  # noqa: F401
import modops_synthesis_install as installer

digest = lambda data: hashlib.sha256(data).hexdigest()

class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.ctx = SimpleNamespace(tools=self.base / "tools")
        self.manifest = {"schema": "modops.synthesis-bundle.v1", "repo": "Mutagen-Modding/Synthesis", "commit": installer._COMMIT, "sdk": "10.0.403",
                         "self_contained": True, "entrypoint": "Synthesis.Bethesda.CLI.exe",
                         "files": {"Synthesis.Bethesda.CLI.exe": digest(b"fake"), "support/file.dll": digest(b"support")}}
        self.lock = self.base / "lock.json"
        self.lock.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.lock_hash = digest(self.lock.read_bytes())
        for p in (mock.patch.object(installer, "_MANIFEST", self.lock), mock.patch.object(installer, "_MANIFEST_HASH", self.lock_hash)):
            p.start()
            self.addCleanup(p.stop)

    def populate(self, root):
        (root / "support").mkdir(parents=True)
        (root / "Synthesis.Bethesda.CLI.exe").write_bytes(b"fake")
        (root / "support" / "file.dll").write_bytes(b"support")

    def test_reuse_publish_and_refusals(self):
        root = self.ctx.tools / installer._INSTALL_DIR
        self.populate(root)
        with mock.patch.object(installer, "_build") as build:
            spec = installer.ensure_synthesis_bundle(self.ctx)
        build.assert_not_called()
        self.assertEqual({"root": str(root.resolve()), "manifest": str(self.lock), "sha256": self.lock_hash}, spec)
        (root / "extra").write_bytes(b"keep")
        with mock.patch.object(installer, "_build") as build, self.assertRaises(ValueError):
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual((0, b"keep"), (build.call_count, (root / "extra").read_bytes()))
        installer.shutil.rmtree(self.ctx.tools)
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: (self.assertEqual(m, self.manifest), self.populate(o))):
            spec2 = installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual((self.manifest["files"], [Path(spec2["root"])]), (installer._tree(Path(spec2["root"])), list(self.ctx.tools.iterdir())))
        installer.shutil.rmtree(self.ctx.tools)
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: (self.populate(o), (o / "support" / "file.dll").write_bytes(b"wrong"))), self.assertRaises(ValueError):
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual([], list(self.ctx.tools.iterdir()))
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: (self.populate(o), root.mkdir(), (root / "keep").write_bytes(b"other"))), self.assertRaises(FileExistsError):
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual(b"other", (root / "keep").read_bytes())
        installer.shutil.rmtree(self.ctx.tools)
        source, dest = self.base / "source", self.base / "destination"
        source.mkdir()
        dest.mkdir()
        (source / "file").write_bytes(b"content")
        with self.assertRaises(FileExistsError):
            installer._publish(source, dest)
        self.assertEqual((b"content", []), ((source / "file").read_bytes(), list(dest.iterdir())))
        self.lock.write_text("{}", encoding="utf-8")
        with mock.patch.object(installer, "_build") as build, self.assertRaises(ValueError):
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual((0, False), (build.call_count, self.ctx.tools.exists()))

    def test_archive_cleanup_timeout_and_download_guards(self):
        for index, names in enumerate((("../escape",), ("A", "a"))):
            archive = self.base / f"bad{index}.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for name in names: z.writestr(name, b"bad")
            with self.assertRaises(ValueError):
                installer._extract(archive, self.base / f"out{index}")
        self.assertFalse((self.base / "escape").exists())
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: self.populate(o)), mock.patch("modops_shared.shutil.rmtree", side_effect=OSError("locked")):
            spec = installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual(self.manifest["files"], installer._tree(Path(spec["root"])))
        installer.shutil.rmtree(self.ctx.tools)
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: (self.populate(o), (o / "extra").write_bytes(b"unexpected"))), \
             mock.patch("modops_shared.shutil.rmtree", side_effect=OSError("locked")), self.assertRaises(ValueError) as error:
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertTrue(error.exception.__notes__ and not any((p / self.manifest["entrypoint"]).is_file() for p in self.ctx.tools.iterdir()))
        installer.shutil.rmtree(self.ctx.tools)
        with mock.patch.object(installer, "_build", side_effect=lambda w, o, m: (self.populate(o), (_ for _ in ()).throw(installer.subprocess.TimeoutExpired("dotnet", 1)))), self.assertRaises(installer.subprocess.TimeoutExpired):
            installer.ensure_synthesis_bundle(self.ctx)
        self.assertEqual([], list(self.ctx.tools.iterdir()))
        class Response(io.BytesIO):
            def __init__(self, data, url):
                super().__init__(data)
                self.url = url
            geturl = lambda self: self.url
        for data, url, fn in ((b"bad", "https://example.invalid/file", "bad"), (b"good", "http://example.invalid/file", "redirect")):
            with mock.patch.object(installer.urllib.request, "urlopen", return_value=Response(data, url)), self.assertRaises(ValueError):
                installer._download("https://example.invalid/file", self.base / fn, digest(b"good"))

    def test_build_uses_pinned_local_feed_and_empty_feed_fails(self):
        work, fake_root = self.base / "work", self.base / "pins"
        work.mkdir()
        (fake_root / "config" / "synthesis-locks").mkdir(parents=True)
        lock_bytes = b'{"dependencies":{}}'
        (fake_root / "config" / "synthesis-locks" / "Project.json").write_bytes(lock_bytes)
        packages = [{"id": f"pkg{i}", "version": "1.0.0", "file": f"pkg{i}.1.0.0.nupkg", "sha256": "a" * 64} for i in range(3)]
        calls = []
        extract = lambda archive, target: (target.mkdir(), ((source := target / ("Synthesis-" + installer._COMMIT), (source / "Project").mkdir(parents=True), (source / "LICENSE.md").write_bytes(b"license")) if target.name == "source" else None))
        run = lambda args, **kwargs: (calls.append((args, kwargs)), Path(args[args.index("--output") + 1]).mkdir() if args[1] == "publish" else None)
        with mock.patch.object(installer, "_ROOT", fake_root), mock.patch.object(installer, "_pinned_json", return_value={"schema": 1, "packages": packages}), \
             mock.patch.object(installer, "_download") as download, mock.patch.object(installer, "_extract", side_effect=extract), mock.patch.object(installer.subprocess, "run", side_effect=run):
            installer._build(work, work / "bundle", {"dependency_locks": {"Project/packages.lock.json": digest(lock_bytes)}, "provenance": {"build_evidence": r"X:\qualified\build\build-evidence.json"}})
        self.assertEqual((len(packages) + 2, {p["file"] for p in packages}, ["restore", "build", "publish"]),
                         (download.call_count, {Path(c.args[1]).name for c in download.call_args_list[2:]}, [a[1] for a, _ in calls]))
        restore, build, publish = [a for a, _ in calls]
        self.assertTrue("--locked-mode" in restore and "--no-http-cache" in restore and "--no-restore" in build and "--no-restore" in publish and "--no-build" in publish)
        for args, kw in calls:
            self.assertTrue(all(f in args for f in ("--disable-build-servers", "-nodeReuse:false", "-p:UseSharedCompilation=false")) and kw["check"] and kw["timeout"] > 0)
            self.assertEqual(("1", "0"), (kw["env"]["MSBUILDDISABLENODEREUSE"], kw["env"]["DOTNET_CLI_USE_MSBUILD_SERVER"]))
        sources = ET.parse(restore[restore.index("--configfile") + 1]).getroot().find("packageSources")
        self.assertEqual((["clear", "add"], work / "feed", b"license"), ([i.tag for i in sources], Path(sources.find("add").get("value")), (work / "bundle" / "LICENSE.md").read_bytes()))
        empty = self.base / "empty-feed"
        empty.mkdir()
        with mock.patch.object(installer, "_download"), mock.patch.object(installer, "_extract", side_effect=lambda a, t: (t.mkdir(), (t / ("Synthesis-" + installer._COMMIT)).mkdir() if t.name == "source" else None)), \
             mock.patch.object(installer, "_pinned_json", return_value={"schema": 1, "packages": []}), mock.patch.object(installer.subprocess, "run") as r_empty, self.assertRaises(ValueError):
            installer._build(empty, empty / "bundle", {"dependency_locks": {}})
        r_empty.assert_not_called()

if __name__ == "__main__":
    unittest.main()
