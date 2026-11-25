import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import modops


class ArchiveSafetySmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / 'test.zip'
        self.out = self.root / 'out'

    def make_zip(self, names):
        with zipfile.ZipFile(self.archive, 'w') as z:
            for name in names:
                z.writestr(name, b'content')

    def seven_listing(self, members, *, warning=False, trailer=''):
        diagnostic = ('Open WARNING: Cannot open the file as [7z] archive\n'
                      if warning else '')
        return ('7-Zip\n--\nPath = test.7z\n' + diagnostic +
                'Type = zip\n\n----------\n' + members + trailer)

    def fake_seven_zip(self, listing, *, invalid_phase=None):
        """Run real subprocess decoding and staged writes without a 7-Zip install."""
        seven = self.root / 'seven.py'
        seven.write_text(
            'from pathlib import Path\n'
            'import sys\n'
            f'listing = {listing!r}\n'
            "phase = sys.argv[1]\n"
            "if phase == 'l':\n"
            "    output = listing.encode('utf-8')\n"
            "elif phase == 'x':\n"
            "    stage = Path(next(arg[2:] for arg in sys.argv if arg.startswith('-o')))\n"
            "    target = stage / 'Data' / '日本語-é-😀.esp'\n"
            "    target.parent.mkdir(parents=True)\n"
            "    target.write_bytes(b'plugin')\n"
            "    output = b'Everything is Ok\\n'\n"
            "else:\n"
            "    raise SystemExit(2)\n"
            f"if phase == {invalid_phase!r}:\n"
            "    output += b'\\xff'\n"
            "sys.stdout.buffer.write(output)\n",
            encoding='utf-8', newline='\n')
        native_run = subprocess.run

        def launch(command, **kwargs):
            return native_run([sys.executable, str(seven), *command[1:]], **kwargs)

        return seven, launch

    def test_windows_invalid_members(self):
        for name in ('../x', '/x', '\\\\server\\share', 'C:foo', 'x:stream',
                     'CON.txt', 'dir/LPT1.ini', 'COM¹.txt', 'dir/name.',
                     'dir/name ', 'dir//name', 'dir/./name', 'a/\x01b',
                     'dir/a?b'):
            with self.subTest(name=name), self.assertRaises(modops.ModopsError):
                modops.safe_target(self.out, name)

    def test_zip_preflight_rejects_before_writes(self):
        for bad in ('../escape', 'NUL.txt', 'file:stream', 'file.', 'a/../b'):
            with self.subTest(bad=bad):
                self.make_zip(['good.txt', bad])
                with self.assertRaises(modops.ModopsError):
                    modops.extract(self.archive, self.out)
                self.assertFalse(self.out.exists())

    def test_aliases_and_file_directory_collisions(self):
        for names in (['one', 'one/two'], ['One', 'one/two'], ['x/a', 'x/A'],
                      ['same', 'same'], ['Foo/a', 'foo/', 'Foo'], ['a', 'A/']):
            with self.subTest(names=names):
                self.make_zip(names)
                with self.assertRaises(modops.ModopsError):
                    modops.extract(self.archive, self.out)
                self.assertFalse(self.out.exists())

    def test_zip_case_variant_directories_merge_to_first_spelling(self):
        self.make_zip(['Meshes/', 'Meshes/x.nif', 'meshes/y.nif', 'meshes/', 'Textures/a/b.dds',
                       'textures/A/c.dds'])
        modops.extract(self.archive, self.out)
        self.assertEqual(['Meshes', 'Textures'], sorted(p.name for p in self.out.iterdir()))
        self.assertEqual(['x.nif', 'y.nif'], sorted(p.name for p in (self.out / 'Meshes').iterdir()))
        self.assertEqual({'b.dds', 'c.dds'},
                         {p.name for p in (self.out / 'Textures' / 'a').iterdir()})

    def run_fake_seven(self, members, staged):
        seven = self.root / '7z.exe'
        seven.touch()
        archive = self.root / 'test.7z'
        listing = self.seven_listing(members)

        def run(command, **kwargs):
            if command[1] == 'x':
                stage = Path(next(a[2:] for a in command if a.startswith('-o')))
                for name in staged:
                    (stage / name).parent.mkdir(parents=True, exist_ok=True)
                    (stage / name).write_bytes(b'content')
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            return SimpleNamespace(returncode=0, stdout=listing, stderr='')

        with mock.patch.object(modops.subprocess, 'run', side_effect=run):
            modops.extract(archive, self.out, seven)

    def test_seven_zip_case_variant_directories_merge(self):
        members = ('Path = Meshes\\x.nif\nFolder = -\n\n'
                   'Path = meshes\\y.nif\nFolder = -\n\n')
        for staged in (['Meshes/x.nif', 'Meshes/y.nif'], ['meshes/x.nif', 'meshes/y.nif']):
            with self.subTest(staged=staged):
                self.run_fake_seven(members, staged)
                self.assertEqual({'x.nif', 'y.nif'},
                                 {p.name for p in next(self.out.iterdir()).iterdir()})
                shutil.rmtree(self.out)

    def test_zip_with_unsupported_compression_uses_seven_zip(self):
        self.make_zip(['Meshes/x.nif'])
        members = 'Path = Meshes\\x.nif\nFolder = -\n\n'
        seven = self.root / '7z.exe'
        seven.touch()
        calls = []

        def run(command, **kwargs):
            calls.append(command[1])
            if command[1] == 'x':
                stage = Path(next(a[2:] for a in command if a.startswith('-o')))
                (stage / 'Meshes').mkdir()
                (stage / 'Meshes' / 'x.nif').write_bytes(b'content')
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            return SimpleNamespace(returncode=0, stdout=self.seven_listing(members), stderr='')

        unsupported = mock.patch.object(modops.zipfile.ZipFile, 'open',
                                        side_effect=NotImplementedError('That compression method is not supported'))
        with unsupported, mock.patch.object(modops.subprocess, 'run', side_effect=run):
            modops.extract(self.archive, self.out, seven)
        self.assertEqual(['l', 'x'], calls)
        self.assertEqual(b'content', (self.out / 'Meshes' / 'x.nif').read_bytes())
        # The listing preflight still applies on this path.
        shutil.rmtree(self.out)
        bad = self.seven_listing('Path = NUL.txt\nFolder = -\n\n')
        with unsupported, mock.patch.object(modops.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout=bad, stderr='')):
            with self.assertRaises(modops.ModopsError):
                modops.extract(self.archive, self.out, seven)
        self.assertFalse(self.out.exists())
        # Without 7-Zip the failure is a ModopsError, never NotImplementedError.
        with unsupported, self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out, None)

    def test_seven_zip_case_variant_files_and_collisions_fail(self):
        for members in ('Path = a\nFolder = -\n\nPath = A\nFolder = -\n\n',
                        'Path = a\nFolder = -\n\nPath = A\\b\nFolder = -\n\n',
                        'Path = d\\x\nFolder = -\n\nPath = D\\X\nFolder = -\n\n'):
            with self.subTest(members=members), self.assertRaises(modops.ModopsError):
                self.run_fake_seven(members, ['a'])
            self.assertFalse(self.out.exists())

    def test_seven_zip_output_mismatch_beyond_case_fails(self):
        members = 'Path = Meshes\\x.nif\nFolder = -\n\n'
        with self.assertRaises(modops.ModopsError):
            self.run_fake_seven(members, ['Meshes/other.nif'])

    def test_backslash_zip_paths_and_directories(self):
        self.make_zip(['Data\\', 'Data\\Meshes\\', 'Data\\Meshes\\日本語-é-😀.nif',
                       'Data\\Meshes/second.nif'])
        modops.extract(self.archive, self.out)
        self.assertEqual(b'content', (self.out / 'Data/Meshes/日本語-é-😀.nif').read_bytes())
        self.assertEqual(b'content', (self.out / 'Data/Meshes/second.nif').read_bytes())

    def test_original_zip_name_rejects_nul_hidden_traversal(self):
        for original in ('safeX/../../escape', 'safeX\\..\\escape'):
            with self.subTest(original=original):
                self.make_zip(['good.txt', original])
                encoded = original.replace('\\', '/').encode('utf-8')
                hidden = original.encode('utf-8').replace(b'X', b'\x00', 1)
                self.archive.write_bytes(self.archive.read_bytes().replace(encoded, hidden))
                with zipfile.ZipFile(self.archive) as z:
                    self.assertIn('\x00', z.infolist()[1].orig_filename)
                    self.assertEqual('safe', z.infolist()[1].filename)
                with self.assertRaises(modops.ModopsError):
                    modops.extract(self.archive, self.out)
                self.assertFalse(self.out.exists())
                self.assertFalse((self.root / 'escape').exists())

    def test_zip_links_and_special_files_rejected_before_writes(self):
        for mode in (0o120777, 0o010644):
            with self.subTest(mode=mode):
                with zipfile.ZipFile(self.archive, 'w') as z:
                    z.writestr('good.txt', b'content')
                    info = zipfile.ZipInfo('bad')
                    info.create_system = 3
                    info.external_attr = mode << 16
                    z.writestr(info, b'../escape')
                with self.assertRaises(modops.ModopsError):
                    modops.extract(self.archive, self.out)
                self.assertFalse(self.out.exists())

    def test_existing_case_collision_no_partial_writes(self):
        self.out.mkdir()
        (self.out / 'Textures').mkdir()
        self.make_zip(['new.txt', 'textures/a.dds'])
        with self.assertRaises(modops.ModopsError):
            modops.extract(self.archive, self.out)
        self.assertFalse((self.out / 'new.txt').exists())

    def test_case_index_tracks_created_parents_and_files(self):
        case_cache = {}
        first = modops.safe_target(self.out, 'Meshes/Model.nif', case_cache=case_cache)
        first.parent.mkdir(parents=True)
        first.write_bytes(b'first')
        second = modops.safe_target(self.out, 'Meshes/Second.nif', case_cache=case_cache)
        second.write_bytes(b'second')
        self.assertEqual(b'first', first.read_bytes())
        self.assertEqual(b'second', second.read_bytes())
        for alias in ('meshes/Third.nif', 'Meshes/model.nif'):
            with self.subTest(alias=alias), self.assertRaises(modops.ModopsError):
                modops.safe_target(self.out, alias, case_cache=case_cache)

    def test_copy_passes_refresh_case_index_and_preserve_overwrites(self):
        source = self.root / 'source'
        source.mkdir()
        for index in range(24):
            (source / f'{index}.bin').write_bytes(bytes([index]))
        replacement = self.root / 'replacement.bin'
        replacement.write_bytes(b'replacement')
        modops._copy_payloads([(source, self.out / 'Generated'),
                               (replacement, self.out / 'Generated/0.bin')], self.out)
        self.assertEqual(b'replacement', (self.out / 'Generated/0.bin').read_bytes())
        for index in range(1, 24):
            self.assertEqual(bytes([index]), (self.out / f'Generated/{index}.bin').read_bytes())
        (self.out / 'Textures').mkdir()
        with self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(replacement, self.out / 'new.bin'),
                                   (replacement, self.out / 'textures/model.dds')], self.out)
        self.assertFalse((self.out / 'new.bin').exists())

    def test_copy_checks_live_links_after_creating_cached_parent(self):
        source = self.root / 'source'
        source.mkdir()
        (source / 'a').write_bytes(b'a')
        (source / 'b').write_bytes(b'b')
        outside = self.root / 'outside'
        outside.mkdir()
        probe = self.root / 'probe'
        try:
            probe.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('symlink creation unavailable')
        probe.unlink()
        native_copy = modops.shutil.copy2

        def substitute_parent(src, dst):
            native_copy(src, dst)
            if dst.name == 'a':
                dst.parent.rename(self.root / 'saved')
                dst.parent.symlink_to(outside, target_is_directory=True)

        with mock.patch.object(modops.shutil, 'copy2', side_effect=substitute_parent):
            with self.assertRaises(modops.ModopsError):
                modops._copy_payloads([(source / 'a', self.out / 'Payload/a'),
                                       (source / 'b', self.out / 'Payload/b')], self.out)
        self.assertEqual([], list(outside.iterdir()))
        self.assertEqual(b'a', (self.root / 'saved/a').read_bytes())

    def test_normal_zip_and_fomod_folder_mapping(self):
        self.make_zip(['Option/meshes/a.nif', 'fomod/ModuleConfig.xml'])
        modops.extract(self.archive, self.out)
        target = self.root / 'installed'
        node = ET.fromstring('<files><folder source="Option/" destination="Data/"/></files>')
        modops.install_sources(node, self.out, target)
        self.assertEqual(b'content', (target / 'Data/meshes/a.nif').read_bytes())

    def test_fomod_options_merge_folders_that_differ_by_case(self):
        # Nexus 135836: one option ships "Textures/", the next "textures/".
        source = self.root / 'source'
        for option, folder, name in (('A', 'Textures', 'a.dds'), ('B', 'textures', 'b.dds'),
                                     ('C', 'TEXTURES', 'a.dds')):
            (source / option / folder / 'Plants').mkdir(parents=True)
            (source / option / folder / 'Plants' / name).write_text(option)
        modops._copy_payloads([(source / o, self.out) for o in 'ABC'], self.out)
        self.assertEqual(['Textures'], [p.name for p in self.out.iterdir()])
        self.assertEqual('C', (self.out / 'Textures' / 'Plants' / 'a.dds').read_text())
        self.assertEqual('B', (self.out / 'Textures' / 'Plants' / 'b.dds').read_text())
        (source / 'D').mkdir()
        (source / 'D' / 'textures').write_text('file where a folder is')
        with self.assertRaises(modops.ModopsError):
            modops._copy_payloads([(source / 'A', self.root / 'x'), (source / 'D', self.root / 'x')],
                                  self.root / 'x')

    def test_fomod_source_lookup_ignores_case_without_renaming_output(self):
        source = self.root / 'source'
        (source / 'Option' / 'Meshes').mkdir(parents=True)
        (source / 'Option' / 'Meshes' / 'Model.nif').write_bytes(b'model')
        node = ET.fromstring('<files><folder source="option/meshes/" destination="meshes/"/></files>')
        modops.install_sources(node, source, self.out)
        self.assertEqual(b'model', (self.out / 'meshes' / 'Model.nif').read_bytes())

    def test_full_fomod_assembly_preflights_all_copies(self):
        source = self.root / 'source'
        (source / 'fomod').mkdir(parents=True)
        (source / 'Option').mkdir()
        (source / 'Option' / 'a').write_text('a')
        (source / 'unconditional.txt').write_text('root')
        manifest = source / 'fomod' / 'ModuleConfig.xml'
        manifest.write_text('<config><requiredInstallFiles>'
                            '<folder source="Option" destination="Data"/>'
                            '</requiredInstallFiles></config>')
        target = self.root / 'installed'
        modops.assemble_fomod(source, target, {}, {'name': 'test'})
        self.assertEqual('a', (target / 'Data/a').read_text())
        self.assertEqual('root', (target / 'unconditional.txt').read_text())
        manifest.write_text('<config><requiredInstallFiles>'
                            '<folder source="Option" destination="NUL"/>'
                            '</requiredInstallFiles></config>')
        bad_target = self.root / 'bad'
        with self.assertRaises(modops.ModopsError):
            modops.assemble_fomod(source, bad_target, {}, {'name': 'test'})
        self.assertFalse(bad_target.exists())

    def test_fomod_all_mappings_preflight_before_copy(self):
        src = self.root / 'src'
        src.mkdir()
        (src / 'a').write_text('a')
        (src / 'b').write_text('b')
        node = ET.fromstring('<files><file source="a" destination="good"/>'
                             '<file source="b" destination="NUL.txt"/></files>')
        with self.assertRaises(modops.ModopsError):
            modops.install_sources(node, src, self.out)
        self.assertFalse(self.out.exists())

    def test_fomod_rejects_absolute_source_and_destination(self):
        self.out.mkdir()
        (self.out / 'file').write_text('x')
        for source, destination in (('file', '../bad'), ('C:foo', 'ok'), ('../file', 'ok'),
                                    ('file', 'C:/bad'), ('file', 'a/../../bad')):
            node = ET.Element('files')
            ET.SubElement(node, 'file', source=source, destination=destination)
            with self.subTest(source=source, destination=destination):
                with self.assertRaises(modops.ModopsError):
                    modops.install_sources(node, self.out, self.root / 'installed')

    def test_fomod_paths_resolve_as_windows_does(self):
        # Real installers write source="\\" for the archive root (Nexus 66339),
        # leading slashes, and trailing spaces ("Blacksmith Chests.esp ", Nexus 19518).
        source = self.root / 'source'
        (source / 'Opt').mkdir(parents=True)
        (source / 'Opt' / 'Chests.esp').write_text('esp')
        (source / 'root.txt').write_text('root')
        target = self.root / 'installed'
        node = ET.fromstring('<files><file source="\\Opt\\Chests.esp " destination="/Chests.esp"/>'
                             '<folder source="Opt\\ " destination="\\Sub\\"/></files>')
        modops.install_sources(node, source, target)
        self.assertEqual('esp', (target / 'Chests.esp').read_text())
        self.assertEqual('esp', (target / 'Sub' / 'Chests.esp').read_text())
        whole = self.root / 'whole'
        modops.install_sources(ET.fromstring('<files><folder source="\\" destination=""/></files>'),
                               source, whole)
        self.assertEqual('root', (whole / 'root.txt').read_text())
        self.assertTrue(whole.resolve().is_relative_to(self.root.resolve()))
        self.assertEqual('', modops._fomod_path(''))
        self.assertEqual('a/..', modops._fomod_path('a\\..\\'))

    def test_fomod_file_directory_destinations_preserve_source_filenames(self):
        source = self.root / 'source'
        option = source / 'Opt'
        option.mkdir(parents=True)
        names = ('Plugin.esp', 'Slash.esp', 'Backslash.esp',
                 'a.dds', 'b.dds', 'Renamed.dds')
        for name in names:
            (option / name).write_bytes(name.encode('ascii'))
        (option / 'mesh_dir').mkdir()
        (option / 'mesh_dir' / 'model.nif').write_bytes(b'mesh')
        nodes = ET.Element('files')
        for name, destination in (
                ('Plugin.esp', ''), ('Slash.esp', '/'),
                ('Backslash.esp', '\\'),
                ('a.dds', 'textures/sub/'), ('b.dds', 'textures\\sub\\'),
                ('Renamed.dds', 'textures/new-name.dds')):
            ET.SubElement(nodes, 'file', source='Opt/' + name,
                          destination=destination)
        ET.SubElement(nodes, 'folder', source='Opt/mesh_dir',
                      destination='meshes/custom/')
        modops.install_sources(nodes, source, self.out)
        for name in ('Plugin.esp', 'Slash.esp', 'Backslash.esp'):
            self.assertEqual(name.encode('ascii'), (self.out / name).read_bytes())
        self.assertEqual(b'a.dds', (self.out / 'textures/sub/a.dds').read_bytes())
        self.assertEqual(b'b.dds', (self.out / 'textures/sub/b.dds').read_bytes())
        self.assertEqual(b'Renamed.dds',
                         (self.out / 'textures/new-name.dds').read_bytes())
        self.assertEqual(b'mesh',
                         (self.out / 'meshes/custom/model.nif').read_bytes())
        self.assertTrue((self.out / 'textures/sub').is_dir())
        self.assertFalse((self.out / 'textures/sub/sub').exists())

    def test_fomod_file_directory_destination_traversal_still_rejected(self):
        source = self.root / 'source'
        (source / 'Opt').mkdir(parents=True)
        (source / 'Opt' / 'file.dds').write_bytes(b'bytes')
        for bad in ('../', '..\\', 'textures/../../',
                    'NUL/', 'C:/'):
            target = self.root / ('bad-' + str(len(list(self.root.iterdir()))))
            node = ET.Element('files')
            ET.SubElement(node, 'file', source='Opt/file.dds', destination=bad)
            with self.subTest(destination=bad), self.assertRaises(modops.ModopsError):
                modops.install_sources(node, source, target)
            self.assertFalse(target.exists())

    def test_seven_zip_listing_preflight(self):
        seven = self.root / '7z.exe'
        seven.touch()
        archive = self.root / 'test.7z'
        listing = ('7-Zip\n--\nPath = test.7z\nType = 7z\n\n----------\n'
                   'Path = good.txt\nFolder = -\n\nPath = NUL.txt\nFolder = -\n')
        with mock.patch.object(modops.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout=listing, stderr='')):
            with self.assertRaises(modops.ModopsError):
                modops.extract(archive, self.out, seven)
        self.assertFalse(self.out.exists())

    def test_seven_zip_benign_warning_and_trailer(self):
        members = ('Path = Data\\Meshes\\Model.nif\nFolder = -\nSize = 6\n\n'
                   'Path = Data\\Empty\\\nFolder = +\n\n')
        listing = self.seven_listing(members, warning=True, trailer='Warnings: 1\n')
        self.assertEqual([('Data/Meshes/Model.nif', False), ('Data/Empty', True)],
                         modops._seven_zip_members(listing))

    def test_seven_zip_directory_attributes_in_any_order(self):
        # Real 7z archives store read-only folders as "RD" (Nexus 79088).
        members = ('Path = Data\\meshes\\1Silver\nAttributes = RD\n\n'
                   'Path = Data\\meshes\\1Silver\\a.nif\nAttributes = A\n\n'
                   'Path = Data\\Hidden\nAttributes = HD\n\n'
                   'Path = Data\\Unix\nAttributes = D drwxr-xr-x\n\n'
                   'Path = Data\\Mode\nAttributes = drwxr-xr-x\n\n'
                   'Path = Data\\file.txt\nAttributes = A -rw-r--r--\n\n')
        entries = modops._seven_zip_members(self.seven_listing(members))
        self.assertEqual([('Data/meshes/1Silver', True), ('Data/meshes/1Silver/a.nif', False),
                          ('Data/Hidden', True), ('Data/Unix', True), ('Data/Mode', True),
                          ('Data/file.txt', False)], entries)
        modops._preflight_paths(self.root / 'out', entries)

    def test_seven_zip_real_attribute_forms(self):
        cases = {'RD dr-xr-xr-x': True, 'RDI': True, 'DAP': True, 'Ds': True, 'DAs': True,
                 'D 0x00000010': True, 'As': False, 'HSAI': False, 'A -rw-rw-rw-': False,
                 'd': False, '8D': True, '-rw-r--r--': False}
        for attributes, directory in cases.items():
            with self.subTest(attributes=attributes):
                listing = self.seven_listing(f'Path = item\nAttributes = {attributes}\n\n')
                self.assertEqual([('item', directory)], modops._seven_zip_members(listing))
        for members in ('Path = item\nFolder = -\nAttributes = D\n\n',
                        'Path = item\nFolder = +\nAttributes = A\n\n'):
            with self.subTest(members=members), self.assertRaises(modops.ModopsError):
                modops._seven_zip_members(self.seven_listing(members))

    def test_leading_dot_slash_members_are_normalised(self):
        # Nexus 193447 ships a tar-style zip: "./", "./SKSE/", "./SKSE/Plugins/x.dll".
        members = ('Path = .\nFolder = +\n\nPath = .\\SKSE\nFolder = +\n\n'
                   'Path = .\\SKSE\\Plugins\\x.dll\nFolder = -\n\n')
        self.assertEqual([('SKSE', True), ('SKSE/Plugins/x.dll', False)],
                         modops._seven_zip_members(self.seven_listing(members)))
        archive = self.root / 'dot.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('./', '')
            z.writestr('./SKSE/', '')
            z.writestr('./SKSE/Plugins/x.dll', 'dll')
        modops.extract(archive, self.out)
        self.assertEqual('dll', (self.out / 'SKSE' / 'Plugins' / 'x.dll').read_text())
        for unsafe in ('SKSE/./x.dll', './../x.dll', 'SKSE/.'):
            bad = self.root / 'bad.zip'
            with zipfile.ZipFile(bad, 'w') as z:
                z.writestr(unsafe, 'x')
            with self.subTest(unsafe=unsafe), self.assertRaises(modops.ModopsError):
                modops.extract(bad, self.root / 'bad-out')

    def test_seven_zip_trailer_does_not_hide_records_or_payload(self):
        members = 'Path = good.txt\nFolder = -\n\n'
        for suffix in ('Path = ../escape\nFolder = -\n',
                       'Path = good.txt\nSymbolic Link = ../escape\n',
                       'Size = 1\n', 'unparsed payload\n', 'Warnings: 2\n'):
            with self.subTest(suffix=suffix), self.assertRaises(modops.ModopsError):
                modops._seven_zip_members(self.seven_listing(
                    members, warning=True, trailer='Warnings: 1\n\n' + suffix))

    def test_seven_zip_refuses_malformed_or_unsafe_records(self):
        for members in ('Path = good\nFolder = -\n\nunparsed payload\n',
                        'Path = good\nPath = ../escape\nFolder = -\n',
                        'Folder = -\nPath = good\n',
                        'Path = ../escape\nFolder = -\n',
                        'Path = linked\nSymbolic Link = ../escape\n',
                        'Path = linked\nHard Link = good\n',
                        'Path = linked\nAttributes = A lrwxrwxrwx\n',
                        'Path = encrypted\nEncrypted = +\n',
                        'Path = streamed\nAlternate Stream = +\n'):
            with self.subTest(members=members), self.assertRaises(modops.ModopsError):
                modops._seven_zip_members(self.seven_listing(members))

    def test_seven_zip_warning_only_allows_format_fallback(self):
        members = 'Path = good.txt\nFolder = -\n\n'
        listing = self.seven_listing(members, warning=True, trailer='Warnings: 1\n')
        for unsafe in (listing.replace('Cannot open the file as [7z] archive',
                                       'There are data after the end of archive'),
                       listing.replace('Type = zip', 'Type = zip\nTail Size = 20'),
                       listing.replace('Type = zip', 'Type = zip\nType = 7z'),
                       listing.replace('Type = zip', 'Type = zip\nWARNINGS:\nHeaders Error')):
            with self.subTest(listing=unsafe), self.assertRaises(modops.ModopsError):
                modops._seven_zip_members(unsafe)

    def test_seven_zip_unicode_stage_matches_warning_listing(self):
        listing = self.seven_listing(
            'Path = Data/日本語-é-😀.esp\nFolder = -\n\n',
            warning=True, trailer='Warnings: 1\n')
        seven, launch = self.fake_seven_zip(listing)
        with mock.patch.object(modops.subprocess, 'run', side_effect=launch):
            modops.extract(self.root / 'test.7z', self.out, seven)
        self.assertEqual(b'plugin', (self.out / 'Data/日本語-é-😀.esp').read_bytes())

    def test_seven_zip_invalid_utf8_never_publishes(self):
        listing = self.seven_listing('Path = Data/日本語-é-😀.esp\nFolder = -\n\n')
        for phase in ('l', 'x'):
            with self.subTest(phase=phase):
                seven, launch = self.fake_seven_zip(listing, invalid_phase=phase)
                with mock.patch.object(modops.subprocess, 'run', side_effect=launch), \
                        mock.patch.object(threading, 'excepthook') as reader_errors:
                    with self.assertRaises((UnicodeDecodeError, modops.ModopsError)):
                        modops.extract(self.root / 'test.7z', self.out, seven)
                for error in reader_errors.call_args_list:
                    self.assertIs(UnicodeDecodeError, error.args[0].exc_type)
                self.assertFalse(self.out.exists())

    def test_seven_zip_unlisted_staged_file_never_publishes(self):
        listing = self.seven_listing('Path = Data/other.esp\nFolder = -\n\n')
        seven, launch = self.fake_seven_zip(listing)
        with mock.patch.object(modops.subprocess, 'run', side_effect=launch):
            with self.assertRaises(modops.ModopsError):
                modops.extract(self.root / 'test.7z', self.out, seven)
        self.assertFalse(self.out.exists())

    def test_link_in_source_rejected_before_copy(self):
        src = self.root / 'src'
        src.mkdir()
        (src / 'a').write_text('a')
        try:
            (src / 'link').symlink_to(src / 'a')
        except OSError:
            self.skipTest('symlink creation unavailable')
        with self.assertRaises(modops.ModopsError):
            modops.copy_payload(src, self.out)
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
