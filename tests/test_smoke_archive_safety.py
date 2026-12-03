import shutil, subprocess, sys, tempfile, threading, unittest, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import modops

class ArchiveSafetySmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive, self.out = self.root / "test.zip", self.root / "out"
    def make_zip(self, names):
        with zipfile.ZipFile(self.archive, "w") as z:
            for name in names:
                z.writestr(name, b"content")
    def seven_listing(self, members, *, warning=False, trailer=""):
        diag = "Open WARNING: Cannot open the file as [7z] archive\n" if warning else ""
        return f"7-Zip\n--\nPath = test.7z\n{diag}Type = zip\n\n----------\n{members}{trailer}"
    def fake_seven_zip(self, listing, *, invalid_phase=None):
        seven = self.root / "seven.py"
        seven.write_text(
            f"from pathlib import Path\nimport sys\nlisting = {listing!r}\nphase = sys.argv[1]\n"
            "if phase == 'l':\n    output = listing.encode('utf-8')\n"
            "elif phase == 'x':\n    stage = Path(next(a[2:] for a in sys.argv if a.startswith('-o')))\n"
            "    t = stage / 'Data/日本語-é-😀.esp'\n    t.parent.mkdir(parents=True)\n    t.write_bytes(b'plugin')\n"
            "    output = b'Everything is Ok\\n'\nelse:\n    raise SystemExit(2)\n"
            f"if phase == {invalid_phase!r}:\n    output += b'\\xff'\nsys.stdout.buffer.write(output)\n", encoding="utf-8", newline="\n")
        native = subprocess.run
        return seven, lambda cmd, **kw: native([sys.executable, str(seven), *cmd[1:]], **kw)
    def run_fake_seven(self, members, staged):
        seven, archive, listing = self.root / "7z.exe", self.root / "test.7z", self.seven_listing(members)
        seven.touch()
        def run(cmd, **kw):
            if cmd[1] == "x":
                stage = Path(next(a[2:] for a in cmd if a.startswith("-o")))
                for name in staged:
                    (stage / name).parent.mkdir(parents=True, exist_ok=True)
                    (stage / name).write_bytes(b"content")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout=listing, stderr="")
        with mock.patch.object(modops.subprocess, "run", side_effect=run):
            modops.extract(archive, self.out, seven)

    def test_zip_preflight_case_index_copy_and_links(self):
        for name in ("../x", "/x", "\\\\server\\share", "C:foo", "x:stream", "CON.txt", "dir/LPT1.ini",
                     "COM¹.txt", "dir/name.", "dir/name ", "dir//name", "dir/./name", "a/\x01b", "dir/a?b"):
            with self.assertRaises(modops.ModopsError):
                modops.safe_target(self.out, name)
        for names in (["good.txt", "../escape"], ["good.txt", "NUL.txt"], ["good.txt", "file:stream"], ["good.txt", "file."],
                      ["good.txt", "a/../b"], ["one", "one/two"], ["One", "one/two"], ["x/a", "x/A"], ["same", "same"], ["Foo/a", "foo/", "Foo"], ["a", "A/"]):
            self.make_zip(names)
            with self.assertRaises(modops.ModopsError):
                modops.extract(self.archive, self.out)
            self.assertFalse(self.out.exists())
        for orig in ("safeX/../../escape", "safeX\\..\\escape"):
            self.make_zip(["good.txt", orig])
            self.archive.write_bytes(self.archive.read_bytes().replace(orig.replace("\\", "/").encode(), orig.encode().replace(b"X", b"\x00", 1)))
            with zipfile.ZipFile(self.archive) as z:
                self.assertTrue("\x00" in z.infolist()[1].orig_filename and z.infolist()[1].filename == "safe")
            with self.assertRaises(modops.ModopsError):
                modops.extract(self.archive, self.out)
            self.assertFalse(self.out.exists() or (self.root / "escape").exists())
        for mode in (0o120777, 0o010644):
            with zipfile.ZipFile(self.archive, "w") as z:
                z.writestr("good.txt", b"content")
                info = zipfile.ZipInfo("bad")
                info.create_system, info.external_attr = 3, mode << 16
                z.writestr(info, b"../escape")
            with self.assertRaises(modops.ModopsError):
                modops.extract(self.archive, self.out)
            self.assertFalse(self.out.exists())
        self.make_zip(["Meshes/", "Meshes/x.nif", "meshes/y.nif", "meshes/", "Textures/a/b.dds", "textures/A/c.dds"])
        modops.extract(self.archive, self.out)
        self.assertEqual((["Meshes", "Textures"], ["x.nif", "y.nif"], {"b.dds", "c.dds"}),
                         (sorted(p.name for p in self.out.iterdir()), sorted(p.name for p in (self.out / "Meshes").iterdir()), {p.name for p in (self.out / "Textures/a").iterdir()}))
        shutil.rmtree(self.out)
        self.make_zip(["Data\\", "Data\\Meshes\\", "Data\\Meshes\\日本語-é-😀.nif", "Data\\Meshes/second.nif"])
        modops.extract(self.archive, self.out)
        self.assertEqual((b"content", b"content"), ((self.out / "Data/Meshes/日本語-é-😀.nif").read_bytes(), (self.out / "Data/Meshes/second.nif").read_bytes()))
        shutil.rmtree(self.out)
        (self.out / "Textures").mkdir(parents=True)
        self.make_zip(["new.txt", "textures/a.dds"])
        with self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out)
        self.assertFalse((self.out / "new.txt").exists())
        shutil.rmtree(self.out)
        cache = {}
        first = modops.safe_target(self.out, "Meshes/Model.nif", case_cache=cache)
        first.parent.mkdir(parents=True)
        first.write_bytes(b"first")
        sec = modops.safe_target(self.out, "Meshes/Second.nif", case_cache=cache)
        sec.write_bytes(b"second")
        self.assertEqual((b"first", b"second"), (first.read_bytes(), sec.read_bytes()))
        for alias in ("meshes/Third.nif", "Meshes/model.nif"):
            with self.assertRaises(modops.ModopsError):
                modops.safe_target(self.out, alias, case_cache=cache)
        shutil.rmtree(self.out)
        source, repl = self.root / "source", self.root / "replacement.bin"
        source.mkdir()
        for i in range(24):
            (source / f"{i}.bin").write_bytes(bytes([i]))
        repl.write_bytes(b"replacement")
        modops._copy_payloads([(source, self.out / "Generated"), (repl, self.out / "Generated/0.bin")], self.out)
        self.assertTrue((self.out / "Generated/0.bin").read_bytes() == b"replacement" and all((self.out / f"Generated/{i}.bin").read_bytes() == bytes([i]) for i in range(1, 24)))
        (self.out / "Textures").mkdir()
        with self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(repl, self.out / "new.bin"), (repl, self.out / "textures/model.dds")], self.out)
        self.assertFalse((self.out / "new.bin").exists())
        shutil.rmtree(self.out)
        src2, outside, probe = self.root / "src2", self.root / "outside", self.root / "probe"
        src2.mkdir()
        outside.mkdir()
        (src2 / "a").write_bytes(b"a")
        (src2 / "b").write_bytes(b"b")
        try:
            probe.symlink_to(outside, target_is_directory=True)
        except OSError:
            return
        probe.unlink()
        native_copy = modops.shutil.copy2
        def sub_parent(src, dst):
            native_copy(src, dst)
            if dst.name == "a":
                dst.parent.rename(self.root / "saved")
                dst.parent.symlink_to(outside, target_is_directory=True)
        with mock.patch.object(modops.shutil, "copy2", side_effect=sub_parent), self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(src2 / "a", self.out / "Payload/a"), (src2 / "b", self.out / "Payload/b")], self.out)
        self.assertEqual(([], b"a"), (list(outside.iterdir()), (self.root / "saved/a").read_bytes()))
        (src2 / "link").symlink_to(src2 / "a")
        with self.assertRaises(modops.ModopsError):
            modops.copy_payload(src2, self.root / "link-out")
        self.assertFalse((self.root / "link-out").exists())

    def test_fomod_mappings_windows_paths_and_seven_zip(self):
        self.make_zip(["Option/meshes/a.nif", "fomod/ModuleConfig.xml"])
        modops.extract(self.archive, self.out)
        modops.install_sources(ET.fromstring('<files><folder source="Option/" destination="Data/"/></files>'), self.out, self.root / "inst1")
        self.assertEqual(b"content", (self.root / "inst1/Data/meshes/a.nif").read_bytes())
        shutil.rmtree(self.out)
        src = self.root / "fsrc"
        for opt, fld, nm in (("A", "Textures", "a.dds"), ("B", "textures", "b.dds"), ("C", "TEXTURES", "a.dds")):
            (src / opt / fld / "Plants").mkdir(parents=True)
            (src / opt / fld / "Plants" / nm).write_text(opt)
        modops._copy_payloads([(src / o, self.out) for o in "ABC"], self.out)
        self.assertEqual((["Textures"], "C", "B"), ([p.name for p in self.out.iterdir()], (self.out / "Textures/Plants/a.dds").read_text(), (self.out / "Textures/Plants/b.dds").read_text()))
        (src / "D").mkdir()
        (src / "D/textures").write_text("file")
        with self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(src / "A", self.root / "x"), (src / "D", self.root / "x")], self.root / "x")
        shutil.rmtree(self.out)
        (src / "Option/Meshes").mkdir(parents=True)
        (src / "Option/Meshes/Model.nif").write_bytes(b"model")
        modops.install_sources(ET.fromstring('<files><folder source="option/meshes/" destination="meshes/"/></files>'), src, self.out)
        self.assertEqual(b"model", (self.out / "meshes/Model.nif").read_bytes())
        shutil.rmtree(self.out)
        asrc = self.root / "asrc"
        (asrc / "fomod").mkdir(parents=True)
        (asrc / "Option").mkdir()
        (asrc / "Option/a").write_text("a")
        (asrc / "unconditional.txt").write_text("root")
        mf = asrc / "fomod/ModuleConfig.xml"
        mf.write_text('<config><requiredInstallFiles><folder source="Option" destination="Data"/></requiredInstallFiles></config>')
        modops.assemble_fomod(asrc, self.root / "inst2", {}, {"name": "test"})
        self.assertEqual(("a", "root"), ((self.root / "inst2/Data/a").read_text(), (self.root / "inst2/unconditional.txt").read_text()))
        mf.write_text('<config><requiredInstallFiles><folder source="Option" destination="NUL"/></requiredInstallFiles></config>')
        with self.assertRaises(modops.ModopsError):
            modops.assemble_fomod(asrc, self.root / "bad2", {}, {"name": "test"})
        with self.assertRaises(modops.ModopsError):
            modops.install_sources(ET.fromstring('<files><file source="unconditional.txt" destination="good"/><file source="Option/a" destination="NUL.txt"/></files>'), asrc, self.out)
        self.assertFalse((self.root / "bad2").exists() or self.out.exists())
        for s, d in (("unconditional.txt", "../bad"), ("C:foo", "ok"), ("../file", "ok"), ("unconditional.txt", "C:/bad"), ("unconditional.txt", "a/../../bad")):
            node = ET.Element("files")
            ET.SubElement(node, "file", source=s, destination=d)
            with self.assertRaises(modops.ModopsError):
                modops.install_sources(node, asrc, self.root / "inst3")
        wsrc = self.root / "wsrc"
        (wsrc / "Opt/mesh_dir").mkdir(parents=True)
        (wsrc / "Opt/Chests.esp").write_text("esp")
        (wsrc / "root.txt").write_text("root")
        modops.install_sources(ET.fromstring('<files><file source="\\Opt\\Chests.esp " destination="/Chests.esp"/><folder source="Opt\\ " destination="\\Sub\\"/></files>'), wsrc, self.root / "winst")
        modops.install_sources(ET.fromstring('<files><folder source="\\" destination=""/></files>'), wsrc, self.root / "whole")
        self.assertEqual(("esp", "esp", "root", "", "a/.."), ((self.root / "winst/Chests.esp").read_text(), (self.root / "winst/Sub/Chests.esp").read_text(),
                          (self.root / "whole/root.txt").read_text(), modops._fomod_path(""), modops._fomod_path("a\\..\\")))
        for nm in ("Plugin.esp", "Slash.esp", "Backslash.esp", "a.dds", "b.dds", "Renamed.dds"):
            (wsrc / "Opt" / nm).write_bytes(nm.encode("ascii"))
        (wsrc / "Opt/mesh_dir/model.nif").write_bytes(b"mesh")
        nodes = ET.Element("files")
        for nm, dst in (("Plugin.esp", ""), ("Slash.esp", "/"), ("Backslash.esp", "\\"), ("a.dds", "textures/sub/"), ("b.dds", "textures\\sub\\"), ("Renamed.dds", "textures/new-name.dds")):
            ET.SubElement(nodes, "file", source="Opt/" + nm, destination=dst)
        ET.SubElement(nodes, "folder", source="Opt/mesh_dir", destination="meshes/custom/")
        modops.install_sources(nodes, wsrc, self.out)
        self.assertTrue(all((self.out / nm).read_bytes() == nm.encode("ascii") for nm in ("Plugin.esp", "Slash.esp", "Backslash.esp")) and not (self.out / "textures/sub/sub").exists())
        self.assertEqual((b"a.dds", b"b.dds", b"Renamed.dds", b"mesh"),
                         ((self.out / "textures/sub/a.dds").read_bytes(), (self.out / "textures/sub/b.dds").read_bytes(),
                          (self.out / "textures/new-name.dds").read_bytes(), (self.out / "meshes/custom/model.nif").read_bytes()))
        shutil.rmtree(self.out)
        for i, bad in enumerate(("../", "..\\", "textures/../../", "NUL/", "C:/")):
            t, node = self.root / f"bad-{i}", ET.Element("files")
            ET.SubElement(node, "file", source="Opt/a.dds", destination=bad)
            with self.assertRaises(modops.ModopsError):
                modops.install_sources(node, wsrc, t)
            self.assertFalse(t.exists())
        members = "Path = Meshes\\x.nif\nFolder = -\n\nPath = meshes\\y.nif\nFolder = -\n\n"
        for staged in (["Meshes/x.nif", "Meshes/y.nif"], ["meshes/x.nif", "meshes/y.nif"]):
            self.run_fake_seven(members, staged)
            self.assertEqual({"x.nif", "y.nif"}, {p.name for p in next(self.out.iterdir()).iterdir()})
            shutil.rmtree(self.out)
        self.make_zip(["Meshes/x.nif"])
        seven, calls = self.root / "7z.exe", []
        seven.touch()
        def run_fb(cmd, **kw):
            calls.append(cmd[1])
            if cmd[1] == "x":
                st = Path(next(a[2:] for a in cmd if a.startswith("-o")))
                (st / "Meshes").mkdir()
                (st / "Meshes/x.nif").write_bytes(b"content")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout=self.seven_listing("Path = Meshes\\x.nif\nFolder = -\n\n"), stderr="")
        unsup = mock.patch.object(modops.zipfile.ZipFile, "open", side_effect=NotImplementedError("unsupported"))
        with unsup, mock.patch.object(modops.subprocess, "run", side_effect=run_fb):
            modops.extract(self.archive, self.out, seven)
        self.assertEqual((["l", "x"], b"content"), (calls, (self.out / "Meshes/x.nif").read_bytes()))
        shutil.rmtree(self.out)
        with unsup, mock.patch.object(modops.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=self.seven_listing("Path = NUL.txt\nFolder = -\n\n"), stderr="")), self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out, seven)
        with unsup, self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out, None)
        for bad_m in ("Path = a\nFolder = -\n\nPath = A\nFolder = -\n\n", "Path = a\nFolder = -\n\nPath = A\\b\nFolder = -\n\n", "Path = d\\x\nFolder = -\n\nPath = D\\X\nFolder = -\n\n"):
            with self.assertRaises(modops.ModopsError):
                self.run_fake_seven(bad_m, ["a"])
        with self.assertRaises(modops.ModopsError):
            self.run_fake_seven("Path = Meshes\\x.nif\nFolder = -\n\n", ["Meshes/other.nif"])
        self.assertEqual([("Data/Meshes/Model.nif", False), ("Data/Empty", True)],
                         modops._seven_zip_members(self.seven_listing("Path = Data\\Meshes\\Model.nif\nFolder = -\nSize = 6\n\nPath = Data\\Empty\\\nFolder = +\n\n", warning=True, trailer="Warnings: 1\n")))
        entries = modops._seven_zip_members(self.seven_listing(
            "Path = Data\\meshes\\1Silver\nAttributes = RD\n\nPath = Data\\meshes\\1Silver\\a.nif\nAttributes = A\n\nPath = Data\\Hidden\nAttributes = HD\n\n"
            "Path = Data\\Unix\nAttributes = D drwxr-xr-x\n\nPath = Data\\Mode\nAttributes = drwxr-xr-x\n\nPath = Data\\file.txt\nAttributes = A -rw-r--r--\n\n"))
        self.assertEqual([("Data/meshes/1Silver", True), ("Data/meshes/1Silver/a.nif", False), ("Data/Hidden", True), ("Data/Unix", True), ("Data/Mode", True), ("Data/file.txt", False)], entries)
        modops._preflight_paths(self.root / "out", entries)
        for attr, is_dir in {"RD dr-xr-xr-x": True, "RDI": True, "DAP": True, "Ds": True, "DAs": True, "D 0x00000010": True, "As": False, "HSAI": False, "A -rw-rw-rw-": False, "d": False, "8D": True, "-rw-r--r--": False}.items():
            self.assertEqual([("item", is_dir)], modops._seven_zip_members(self.seven_listing(f"Path = item\nAttributes = {attr}\n\n")))
        self.assertEqual([("SKSE", True), ("SKSE/Plugins/x.dll", False)],
                         modops._seven_zip_members(self.seven_listing("Path = .\nFolder = +\n\nPath = .\\SKSE\nFolder = +\n\nPath = .\\SKSE\\Plugins\\x.dll\nFolder = -\n\n")))
        dot = self.root / "dot.zip"
        with zipfile.ZipFile(dot, "w") as z:
            for k, v in (("./", ""), ("./SKSE/", ""), ("./SKSE/Plugins/x.dll", "dll")):
                z.writestr(k, v)
        modops.extract(dot, self.out)
        self.assertEqual("dll", (self.out / "SKSE/Plugins/x.dll").read_text())
        shutil.rmtree(self.out)
        for unsafe in ("SKSE/./x.dll", "./../x.dll", "SKSE/."):
            bad_z = self.root / "bad.zip"
            with zipfile.ZipFile(bad_z, "w") as z:
                z.writestr(unsafe, "x")
            with self.assertRaises(modops.ModopsError):
                modops.extract(bad_z, self.root / "bad-out")
        bw = self.seven_listing("Path = good.txt\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n")
        for bad_l in (*[self.seven_listing("Path = good.txt\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n\n" + s)
                        for s in ("Path = ../escape\nFolder = -\n", "Path = good.txt\nSymbolic Link = ../escape\n", "Size = 1\n", "unparsed payload\n", "Warnings: 2\n")],
                      *[self.seven_listing(m) for m in ("Path = item\nFolder = -\nAttributes = D\n\n", "Path = item\nFolder = +\nAttributes = A\n\n",
                        "Path = good\nFolder = -\n\nunparsed payload\n", "Path = good\nPath = ../escape\nFolder = -\n", "Folder = -\nPath = good\n",
                        "Path = ../escape\nFolder = -\n", "Path = linked\nSymbolic Link = ../escape\n", "Path = linked\nHard Link = good\n",
                        "Path = linked\nAttributes = A lrwxrwxrwx\n", "Path = encrypted\nEncrypted = +\n", "Path = streamed\nAlternate Stream = +\n")],
                      bw.replace("Cannot open the file as [7z] archive", "There are data after the end of archive"),
                      bw.replace("Type = zip", "Type = zip\nTail Size = 20"), bw.replace("Type = zip", "Type = zip\nType = 7z"), bw.replace("Type = zip", "Type = zip\nWARNINGS:\nHeaders Error")):
            with self.assertRaises(modops.ModopsError):
                modops._seven_zip_members(bad_l)
        seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/日本語-é-😀.esp\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n"))
        with mock.patch.object(modops.subprocess, "run", side_effect=launch):
            modops.extract(self.root / "test.7z", self.out, seven)
        self.assertEqual(b"plugin", (self.out / "Data/日本語-é-😀.esp").read_bytes())
        shutil.rmtree(self.out)
        for phase in ("l", "x"):
            seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/日本語-é-😀.esp\nFolder = -\n\n"), invalid_phase=phase)
            with mock.patch.object(modops.subprocess, "run", side_effect=launch), mock.patch.object(threading, "excepthook") as errs, self.assertRaises((UnicodeDecodeError, modops.ModopsError)):
                modops.extract(self.root / "test.7z", self.out, seven)
            self.assertTrue(all(e.args[0].exc_type is UnicodeDecodeError for e in errs.call_args_list) and not self.out.exists())
        seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/other.esp\nFolder = -\n\n"))
        with mock.patch.object(modops.subprocess, "run", side_effect=launch), self.assertRaises(modops.ModopsError):
            modops.extract(self.root / "test.7z", self.out, seven)
        self.assertFalse(self.out.exists())

if __name__ == "__main__":
    unittest.main()
