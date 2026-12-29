import shutil, subprocess, sys, tempfile, threading, unittest, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import modops, put, zip_file, po, rbytes, rtxt, md, ae, af, at
import json
_jl = json.loads

class ArchiveSafetySmoke(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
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
                    put(stage / name, b"content")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout=listing, stderr="")
        with po(modops.subprocess, "run", se=run):
            modops.extract(archive, self.out, seven)

    def test_zip_preflight_case_index_copy_and_links(self):
        for name in ("../x", "/x", "\\\\server\\share", "C:foo", "x:stream", "CON.txt", "dir/LPT1.ini",
                     "COM¹.txt", "dir/name.", "dir/name ", "dir//name", "dir/./name", "a/\x01b", "dir/a?b"):
            self.assertRaises(modops.ModopsError, modops.safe_target, self.out, name)
        for names in _jl(
            '[["good.txt","../escape"],["good.txt","NUL.txt"],["good.txt","file:stream"],["good.txt","file."],["g'
            'ood.txt","a/../b"],["one","one/two"],["One","one/two"],["x/a","x/A"],["same","same"],["Foo/a","foo/"'
            ',"Foo"],["a","A/"]]'
        ):
            self.make_zip(names)
            self.assertRaises(modops.ModopsError, modops.extract, self.archive, self.out)
            af(self.out.exists())
        for orig in ("safeX/../../escape", "safeX\\..\\escape"):
            self.make_zip(["good.txt", orig])
            put(self.archive, rbytes(self.archive).replace(orig.replace("\\", "/").encode(), orig.encode().replace(b"X", b"\x00", 1)))
            with zipfile.ZipFile(self.archive) as z:
                at("\x00" in z.infolist()[1].orig_filename and z.infolist()[1].filename == "safe")
            self.assertRaises(modops.ModopsError, modops.extract, self.archive, self.out)
            af(self.out.exists() or (self.root / "escape").exists())
        for mode in (0o120777, 0o010644):
            with zipfile.ZipFile(self.archive, "w") as z:
                z.writestr("good.txt", b"content")
                info = zipfile.ZipInfo("bad")
                info.create_system, info.external_attr = 3, mode << 16
                z.writestr(info, b"../escape")
            self.assertRaises(modops.ModopsError, modops.extract, self.archive, self.out)
            af(self.out.exists())
        self.make_zip(_jl('["Meshes/","Meshes/x.nif","meshes/y.nif","meshes/","Textures/a/b.dds","textures/A/c.dds"]'))
        modops.extract(self.archive, self.out)
        ae((["Meshes", "Textures"], ["x.nif", "y.nif"], {"b.dds", "c.dds"}),
                         (sorted(p.name for p in self.out.iterdir()), sorted(p.name for p in (self.out / "Meshes").iterdir()), {p.name for p in (self.out / "Textures/a").iterdir()}))
        shutil.rmtree(self.out)
        self.make_zip(["Data\\", "Data\\Meshes\\", "Data\\Meshes\\日本語-é-😀.nif", "Data\\Meshes/second.nif"])
        modops.extract(self.archive, self.out)
        ae((b"content", b"content"), (rbytes(self.out / "Data/Meshes/日本語-é-😀.nif"), rbytes(self.out / "Data/Meshes/second.nif")))
        shutil.rmtree(self.out)
        md(self.out / "Textures")
        self.make_zip(["new.txt", "textures/a.dds"])
        self.assertRaises(modops.ModopsError, modops.extract, self.archive, self.out)
        af((self.out / "new.txt").exists())
        shutil.rmtree(self.out)
        cache = {}
        first = modops.safe_target(self.out, "Meshes/Model.nif", case_cache=cache)
        put(first, b"first")
        sec = modops.safe_target(self.out, "Meshes/Second.nif", case_cache=cache)
        put(sec, b"second")
        ae((b"first", b"second"), (rbytes(first), rbytes(sec)))
        for alias in ("meshes/Third.nif", "Meshes/model.nif"):
            self.assertRaises(modops.ModopsError, modops.safe_target, self.out, alias, case_cache=cache)
        shutil.rmtree(self.out)
        source = self.root / "source"
        repl = self.root / "replacement.bin"
        source.mkdir()
        for i in range(24):
            (source / f"{i}.bin").write_bytes(bytes([i]))
        put(repl, b"replacement")
        modops._copy_payloads([(source, self.out / "Generated"), (repl, self.out / "Generated/0.bin")], self.out)
        self.assertTrue((self.out / "Generated/0.bin").read_bytes() == b"replacement" and all((self.out / f"Generated/{i}.bin").read_bytes() == bytes([i]) for i in range(1, 24)))
        (self.out / "Textures").mkdir()
        self.assertRaises(modops.ModopsError, modops._copy_payloads, [(repl, self.out / "new.bin"), (repl, self.out / "textures/model.dds")], self.out)
        af((self.out / "new.bin").exists())
        shutil.rmtree(self.out)
        src2 = self.root / "src2"
        outside = self.root / "outside"
        probe = self.root / "probe"
        src2.mkdir()
        outside.mkdir()
        put(src2 / "a", b"a")
        put(src2 / "b", b"b")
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
        with po(modops.shutil, "copy2", se=sub_parent), self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(src2 / "a", self.out / "Payload/a"), (src2 / "b", self.out / "Payload/b")], self.out)
        ae(([], b"a"), (list(outside.iterdir()), rbytes(self.root / "saved/a")))
        (src2 / "link").symlink_to(src2 / "a")
        self.assertRaises(modops.ModopsError, modops._copy_payloads, [(src2, self.root / "link-out")], self.root)
        af((self.root / "link-out").exists())

    def test_fomod_mappings_windows_paths_and_seven_zip(self):
        self.make_zip(["Option/meshes/a.nif", "fomod/ModuleConfig.xml"])
        modops.extract(self.archive, self.out)
        modops.install_sources(ET.fromstring('<files><folder source="Option/" destination="Data/"/></files>'), self.out, self.root / "inst1")
        ae(b"content", rbytes(self.root / "inst1/Data/meshes/a.nif"))
        shutil.rmtree(self.out)
        src = self.root / "fsrc"
        for opt, fld, nm in (("A", "Textures", "a.dds"), ("B", "textures", "b.dds"), ("C", "TEXTURES", "a.dds")):
            put(src / opt / fld / "Plants" / nm, opt)
        modops._copy_payloads([(src / o, self.out) for o in "ABC"], self.out)
        ae((["Textures"], "C", "B"), ([p.name for p in self.out.iterdir()], rtxt(self.out / "Textures/Plants/a.dds"),
            rtxt(self.out / "Textures/Plants/b.dds")))
        (src / "D").mkdir()
        put(src / "D/textures", "file")
        self.assertRaises(modops.ModopsError, modops._copy_payloads, [(src / "A", self.root / "x"), (src / "D", self.root / "x")], self.root / "x")
        shutil.rmtree(self.out)
        md(src / "Option/Meshes")
        put(src / "Option/Meshes/Model.nif", b"model")
        modops.install_sources(ET.fromstring('<files><folder source="option/meshes/" destination="meshes/"/></files>'), src, self.out)
        ae(b"model", rbytes(self.out / "meshes/Model.nif"))
        shutil.rmtree(self.out)
        asrc = self.root / "asrc"
        md(asrc / "fomod")
        (asrc / "Option").mkdir()
        put(asrc / "Option/a", "a")
        put(asrc / "unconditional.txt", "root")
        mf = put(asrc / "fomod/ModuleConfig.xml", '<config><requiredInstallFiles><folder source="Option" destination="Data"/></requiredInstallFiles></config>')
        modops.assemble_fomod(asrc, self.root / "inst2", {}, {"name": "test"})
        ae(("a", "root"), (rtxt(self.root / "inst2/Data/a"), rtxt(self.root / "inst2/unconditional.txt")))
        put(mf, '<config><requiredInstallFiles><folder source="Option" destination="NUL"/></requiredInstallFiles></config>')
        self.assertRaises(modops.ModopsError, modops.assemble_fomod, asrc, self.root / "bad2", {}, {"name": "test"})
        self.assertRaises(modops.ModopsError, modops.install_sources, ET.fromstring('<files><file source="unconditional.txt" destination="good"/><file source="Option/a" destination="NUL.txt"/></files>'), asrc, self.out)
        af((self.root / "bad2").exists() or self.out.exists())
        for s, d in _jl(
            '[["unconditional.txt","../bad"],["C:foo","ok"],["../file","ok"],["unconditional.txt","C:/bad"],["unc'
            'onditional.txt","a/../../bad"]]'
        ):
            node = ET.Element("files")
            ET.SubElement(node, "file", source=s, destination=d)
            self.assertRaises(modops.ModopsError, modops.install_sources, node, asrc, self.root / "inst3")
        wsrc = self.root / "wsrc"
        md(wsrc / "Opt/mesh_dir")
        put(wsrc / "Opt/Chests.esp", "esp")
        put(wsrc / "root.txt", "root")
        modops.install_sources(ET.fromstring('<files><file source="\\Opt\\Chests.esp " destination="/Chests.esp"/><folder source="Opt\\ " destination="\\Sub\\"/></files>'), wsrc, self.root / "winst")
        modops.install_sources(ET.fromstring('<files><folder source="\\" destination=""/></files>'), wsrc, self.root / "whole")
        ae(("esp", "esp", "root", "", "a/.."), (rtxt(self.root / "winst/Chests.esp"), rtxt(self.root / "winst/Sub/Chests.esp"),
                          rtxt(self.root / "whole/root.txt"), modops._fomod_path(""), modops._fomod_path("a\\..\\")))
        for nm in _jl('["Plugin.esp","Slash.esp","Backslash.esp","a.dds","b.dds","Renamed.dds"]'):
            put(wsrc / "Opt" / nm, nm.encode("ascii"))
        put(wsrc / "Opt/mesh_dir/model.nif", b"mesh")
        nodes = ET.Element("files")
        for nm, dst in _jl(
            '[["Plugin.esp",""],["Slash.esp","/"],["Backslash.esp","\\\\"],["a.dds","textures/sub/"],["b.dds","text'
            'ures\\\\sub\\\\"],["Renamed.dds","textures/new-name.dds"]]'
        ):
            ET.SubElement(nodes, "file", source="Opt/" + nm, destination=dst)
        ET.SubElement(nodes, "folder", source="Opt/mesh_dir", destination="meshes/custom/")
        modops.install_sources(nodes, wsrc, self.out)
        at(all(rbytes(self.out / nm) == nm.encode("ascii") for nm in ("Plugin.esp", "Slash.esp",
            "Backslash.esp")) and not (self.out / "textures/sub/sub").exists())
        ae((b"a.dds", b"b.dds", b"Renamed.dds", b"mesh"),
                         (rbytes(self.out / "textures/sub/a.dds"), rbytes(self.out / "textures/sub/b.dds"),
                          rbytes(self.out / "textures/new-name.dds"), rbytes(self.out / "meshes/custom/model.nif")))
        shutil.rmtree(self.out)
        for i, bad in enumerate(("../", "..\\", "textures/../../", "NUL/", "C:/")):
            t = self.root / f"bad-{i}"
            node = ET.Element("files")
            ET.SubElement(node, "file", source="Opt/a.dds", destination=bad)
            self.assertRaises(modops.ModopsError, modops.install_sources, node, wsrc, t)
            af(t.exists())
        members = "Path = Meshes\\x.nif\nFolder = -\n\nPath = meshes\\y.nif\nFolder = -\n\n"
        for staged in (["Meshes/x.nif", "Meshes/y.nif"], ["meshes/x.nif", "meshes/y.nif"]):
            self.run_fake_seven(members, staged)
            ae({"x.nif", "y.nif"}, {p.name for p in next(self.out.iterdir()).iterdir()})
            shutil.rmtree(self.out)
        self.make_zip(["Meshes/x.nif"])
        seven = self.root / "7z.exe"
        calls = []
        seven.touch()
        def run_fb(cmd, **kw):
            calls.append(cmd[1])
            if cmd[1] == "x":
                st = Path(next(a[2:] for a in cmd if a.startswith("-o")))
                (st / "Meshes").mkdir()
                put(st / "Meshes/x.nif", b"content")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout=self.seven_listing("Path = Meshes\\x.nif\nFolder = -\n\n"), stderr="")
        unsup = po(modops.zipfile.ZipFile, "open", se=NotImplementedError("unsupported"))
        with unsup, po(modops.subprocess, "run", se=run_fb):
            modops.extract(self.archive, self.out, seven)
        ae((["l", "x"], b"content"), (calls, rbytes(self.out / "Meshes/x.nif")))
        shutil.rmtree(self.out)
        with unsup, po(modops.subprocess, "run", SimpleNamespace(returncode=0, stdout=self.seven_listing("Path = NUL.txt\nFolder = -\n\n"),
            stderr="")), self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out, seven)
        with unsup, self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out, None)
        for bad_m in ("Path = a\nFolder = -\n\nPath = A\nFolder = -\n\n", "Path = a\nFolder = -\n\nPath = A\\b\nFolder = -\n\n", "Path = d\\x\nFolder = -\n\nPath = D\\X\nFolder = -\n\n"):
            self.assertRaises(modops.ModopsError, self.run_fake_seven, bad_m, ["a"])
        self.assertRaises(modops.ModopsError, self.run_fake_seven, "Path = Meshes\\x.nif\nFolder = -\n\n", ["Meshes/other.nif"])
        ae([("Data/Meshes/Model.nif", False), ("Data/Empty", True)],
                         modops._seven_zip_members(self.seven_listing("Path = Data\\Meshes\\Model.nif\nFolder = -\nSize = 6\n\nPath = Data\\Empty\\\nFolder = +\n\n", warning=True, trailer="Warnings: 1\n")))
        entries = modops._seven_zip_members(self.seven_listing(
            "Path = Data\\meshes\\1Silver\nAttributes = RD\n\nPath = Data\\meshes\\1Silver\\a.nif\nAttributes = A\n\nPath = Data\\Hidden\nAttributes = HD\n\n"
            "Path = Data\\Unix\nAttributes = D drwxr-xr-x\n\nPath = Data\\Mode\nAttributes = drwxr-xr-x\n\nPath = Data\\file.txt\nAttributes = A -rw-r--r--\n\n"))
        ae([("Data/meshes/1Silver", True), ("Data/meshes/1Silver/a.nif", False), ("Data/Hidden", True), ("Data/Unix", True), ("Data/Mode", True),
            ("Data/file.txt", False)], entries)
        modops._preflight_paths(self.root / "out", entries)
        for attr, is_dir in _jl(
            '{"RD dr-xr-xr-x":true,"RDI":true,"DAP":true,"Ds":true,"DAs":true,"D 0x00000010":true,"As":false,"HSA'
            'I":false,"A -rw-rw-rw-":false,"d":false,"8D":true,"-rw-r--r--":false}'
        ).items():
            ae([("item", is_dir)], modops._seven_zip_members(self.seven_listing(f"Path = item\nAttributes = {attr}\n\n")))
        ae([("SKSE", True), ("SKSE/Plugins/x.dll", False)],
                         modops._seven_zip_members(self.seven_listing("Path = .\nFolder = +\n\nPath = .\\SKSE\nFolder = +\n\nPath = .\\SKSE\\Plugins\\x.dll\nFolder = -\n\n")))
        modops.extract(zip_file(self.root / "dot.zip", {"./": "", "./SKSE/": "", "./SKSE/Plugins/x.dll": "dll"}), self.out)
        ae("dll", rtxt(self.out / "SKSE/Plugins/x.dll"))
        shutil.rmtree(self.out)
        for unsafe in ("SKSE/./x.dll", "./../x.dll", "SKSE/."):
            bad_z = zip_file(self.root / "bad.zip", {unsafe: "x"})
            self.assertRaises(modops.ModopsError, modops.extract, bad_z, self.root / "bad-out")
        bw = self.seven_listing("Path = good.txt\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n")
        for bad_l in (*[self.seven_listing("Path = good.txt\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n\n" + s)
                        for s in ("Path = ../escape\nFolder = -\n", "Path = good.txt\nSymbolic Link = ../escape\n", "Size = 1\n", "unparsed payload\n", "Warnings: 2\n")],
                      *[self.seven_listing(m) for m in _jl(
                          '["Path = item\\nFolder = -\\nAttributes = D\\n\\n","Path = item\\nFolder = +\\nAttributes = A\\n\\n","Path ='
                          ' good\\nFolder = -\\n\\nunparsed payload\\n","Path = good\\nPath = ../escape\\nFolder = -\\n","Folder = -\\n'
                          'Path = good\\n","Path = ../escape\\nFolder = -\\n","Path = linked\\nSymbolic Link = ../escape\\n","Path ='
                          ' linked\\nHard Link = good\\n","Path = linked\\nAttributes = A lrwxrwxrwx\\n","Path = encrypted\\nEncrypt'
                          'ed = +\\n","Path = streamed\\nAlternate Stream = +\\n"]'
                      )],
                      bw.replace("Cannot open the file as [7z] archive", "There are data after the end of archive"),
                      bw.replace("Type = zip", "Type = zip\nTail Size = 20"), bw.replace("Type = zip", "Type = zip\nType = 7z"), bw.replace("Type = zip", "Type = zip\nWARNINGS:\nHeaders Error")):
            self.assertRaises(modops.ModopsError, modops._seven_zip_members, bad_l)
        seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/日本語-é-😀.esp\nFolder = -\n\n", warning=True, trailer="Warnings: 1\n"))
        with po(modops.subprocess, "run", se=launch):
            modops.extract(self.root / "test.7z", self.out, seven)
        ae(b"plugin", rbytes(self.out / "Data/日本語-é-😀.esp"))
        shutil.rmtree(self.out)
        for phase in ("l", "x"):
            seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/日本語-é-😀.esp\nFolder = -\n\n"), invalid_phase=phase)
            with po(modops.subprocess, "run", se=launch), po(threading, "excepthook") as errs, self.assertRaises((UnicodeDecodeError, modops.ModopsError)):
                modops.extract(self.root / "test.7z", self.out, seven)
            at(all(e.args[0].exc_type is UnicodeDecodeError for e in errs.call_args_list) and not self.out.exists())
        seven, launch = self.fake_seven_zip(self.seven_listing("Path = Data/other.esp\nFolder = -\n\n"))
        with po(modops.subprocess, "run", se=launch), self.assertRaises(modops.ModopsError):
            modops.extract(self.root / "test.7z", self.out, seven)
        af(self.out.exists())
