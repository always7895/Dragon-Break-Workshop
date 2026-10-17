"""H2a (F-s5a-elevation): the observed launch refuses a game folder whose launched binaries ask for elevation. Synthetic folders and synthetic PE images only.

Nothing here reads or writes a real registry key, starts a process, or reads a real game folder: the registry is the seam `compat_layer_values` (and, for the real reader, a fake
`winreg` module that records every call), the binaries are minimal PE images built in a temporary folder (tests/mo2fixture.py exe_image), the environment is a dict.
"""
import os
import re
import shutil
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import exe_image, manifest_xml, modops, tree_hashes
import mo2fixture

ap = modops.toolkit_sibling("autopilot")
PE = modops.PEFile
LOADER, GAME = "skse64_loader.exe", "SkyrimSE.exe"


def levels(image):
    return PE.manifest_levels(image)


class PeManifestTests(unittest.TestCase):
    """PEFile.manifests and PEFile.manifest_levels: the embedded application manifest of a PE image, bounded."""

    def test_every_execution_level_is_read_as_written(self):
        for level in ("asInvoker", "requireAdministrator", "highestAvailable", "REQUIREADMINISTRATOR", "fancy"):
            with self.subTest(level=level):
                self.assertEqual(levels(exe_image(manifest_xml(level))), [level])

    def test_pe32_and_pe32_plus_images_read_the_same(self):
        for pe32 in (False, True):
            with self.subTest(pe32=pe32):
                self.assertEqual(levels(exe_image(manifest_xml("requireAdministrator"), pe32=pe32)), ["requireAdministrator"])

    def test_no_manifest_is_no_level(self):
        self.assertEqual(levels(exe_image()), [], "no resource directory at all")
        self.assertEqual(levels(exe_image(resources={16: {1: {1033: b"version info"}}})), [], "a resource directory without RT_MANIFEST")
        self.assertEqual(levels(exe_image(manifest_xml(element=False))), [], "a manifest that asks for nothing")
        self.assertEqual(levels(mo2fixture.skse_dll("LOADS")), [], "an image whose data directory ends before the resource entry")

    def test_the_image_of_a_manifest_in_another_shape_is_still_read(self):
        padded = manifest_xml("highestAvailable") + b"\0\0\0"
        self.assertEqual(levels(exe_image(padded)), ["highestAvailable"], "NUL padding after the document")
        bom = b"\xef\xbb\xbf" + manifest_xml("requireAdministrator").replace(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n', b"")
        self.assertEqual(levels(exe_image(bom)), ["requireAdministrator"], "a UTF-8 byte order mark")
        prefixed = (b'<?xml version="1.0"?><a:assembly xmlns:a="urn:schemas-microsoft-com:asm.v1"><t:trustInfo xmlns:t="urn:schemas-microsoft-com:asm.v3"><t:security><t:requestedPrivileges>'
                    b'<t:requestedExecutionLevel level="requireAdministrator"/></t:requestedPrivileges></t:security></t:trustInfo></a:assembly>')
        self.assertEqual(levels(exe_image(prefixed)), ["requireAdministrator"], "namespace prefixes do not hide the element")

    def test_every_manifest_of_the_image_counts_not_only_the_first(self):
        image = exe_image(resources={24: {1: {1033: manifest_xml("asInvoker")}, 2: {1033: manifest_xml("requireAdministrator")}}})
        self.assertEqual(levels(image), ["asInvoker", "requireAdministrator"])
        image = exe_image(resources={24: {1: {1033: manifest_xml("asInvoker"), 1031: manifest_xml("highestAvailable")}}})
        self.assertEqual(levels(image), ["highestAvailable", "asInvoker"], "and every language of a name (the languages are in id order: 1031, 1033)")

    def test_several_elements_are_all_listed(self):
        two = manifest_xml("asInvoker").replace(b"</requestedPrivileges>", b'<requestedExecutionLevel level="requireAdministrator"/></requestedPrivileges>')
        self.assertEqual(levels(exe_image(two)), ["asInvoker", "requireAdministrator"])

    def test_a_named_resource_type_is_not_the_manifest_type(self):
        """A type entry whose first field has the high bit (a name offset) is never type 24, whatever its low bits say."""
        image = bytearray(exe_image(manifest_xml("requireAdministrator")))
        self.assertEqual(levels(bytes(image)), ["requireAdministrator"])
        struct.pack_into("<HH", image, mo2fixture.RSRC_RAW + 12, 1, 0)  # the one entry is a named entry ...
        struct.pack_into("<I", image, mo2fixture.RSRC_RAW + 16, 0x80000000 | 24)  # ... whose name offset has the low bits 24
        self.assertEqual(levels(bytes(image)), [])

    # exe_image(manifest) lays the resource section out as: root directory at 0, its one entry at 16; the type directory at 24 and its entry at 40; the name directory at 48
    # and its entry at 64; the data entry at 72 (address at 72, size at 76); the manifest bytes at 88.
    def malformed(self, edit, **kwargs):
        with self.assertRaises(ValueError) as caught:
            levels(exe_image(manifest_xml("asInvoker"), edit=edit, **kwargs))
        return str(caught.exception)

    def test_an_image_that_is_not_a_pe_or_is_cut_short_is_unreadable(self):
        for name, data in {"empty": b"", "not an MZ file": b"skse", "an MZ file without a PE header": b"MZ" + bytes(0x80), "a cut header": exe_image()[:0x60]}.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    levels(data)
        whole = exe_image(manifest_xml("asInvoker"))
        with self.assertRaises(ValueError):
            levels(whole[:len(whole) - 20])  # the manifest bytes run past the end of the file

    def test_a_resource_table_that_is_malformed_is_unreadable(self):
        data_dir = 0x58 + 112 + 16
        cases = {
            "the resource address is set and the size is not": lambda head, sec: struct.pack_into("<II", head, data_dir, mo2fixture.RSRC_RVA, 0),
            "the resource size is set and the address is not": lambda head, sec: struct.pack_into("<II", head, data_dir, 0, 64),
            "the resource directory lies outside every section": lambda head, sec: struct.pack_into("<II", head, data_dir, 0x9000, len(sec)),
            "the manifest type points at a data entry": lambda head, sec: struct.pack_into("<I", sec, 20, 24),
            "the manifest name points at a data entry": lambda head, sec: struct.pack_into("<I", sec, 44, 48),
            "an entry points outside the section": lambda head, sec: struct.pack_into("<I", sec, 20, 0x80000000 | 0x7000),
            "the language entry is a fourth directory level": lambda head, sec: struct.pack_into("<I", sec, 68, 0x80000000),
            "the data entry lies outside the section": lambda head, sec: struct.pack_into("<I", sec, 68, 0x7000),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                self.malformed(edit)

    def test_a_manifest_data_entry_that_cannot_be_read_is_unreadable(self):
        image = exe_image(manifest_xml("asInvoker"))
        self.assertEqual(struct.unpack_from("<II", image, mo2fixture.RSRC_RAW + 72), (mo2fixture.RSRC_RVA + 88, len(manifest_xml("asInvoker"))), "the offsets name the data entry")
        for name, edit in {
            "an address outside the section": lambda head, sec: struct.pack_into("<I", sec, 72, 0x9000),
            "a size that runs past the section": lambda head, sec: struct.pack_into("<I", sec, 76, len(sec)),
            "a zero size": lambda head, sec: struct.pack_into("<I", sec, 76, 0),
            "a size over the bound": lambda head, sec: struct.pack_into("<I", sec, 76, modops.PE_MANIFEST_LIMIT + 1),
        }.items():
            with self.subTest(name):
                self.malformed(edit)

    def test_an_id_entry_with_a_high_bit_or_a_high_word_is_unreadable(self):
        """Entry 0 of the root is the manifest type (Id 24, offset 16): a loader that reads only the low 16 bits must not find a manifest the walk skipped."""
        for ident in (0x80000018, 0x00010018, 0x10000000, 0xFFFF0018):
            with self.subTest(ident=hex(ident)):
                self.malformed(lambda head, sec, ident=ident: struct.pack_into("<I", sec, 16, ident))
        self.assertEqual(levels(exe_image(manifest_xml("asInvoker"))), ["asInvoker"])
        deeper = lambda head, sec: struct.pack_into("<I", sec, 40, 0x00020001)  # the Id of the manifest name, one level down
        self.malformed(deeper)
        named = bytearray(exe_image(manifest_xml("asInvoker")))
        struct.pack_into("<HH", named, mo2fixture.RSRC_RAW + 12, 1, 0)
        struct.pack_into("<I", named, mo2fixture.RSRC_RAW + 16, 0x80000018)
        self.assertEqual(levels(bytes(named)), [], "a real named entry is not an Id entry and stays skipped")

    def test_the_entry_count_is_bounded_exactly(self):
        """Every entry of the root, of the manifest type and of the manifest name counts: a root of N types plus the two single-entry directories below the manifest is N + 2."""
        def with_types(count):
            filler = {t: {1: {1033: b"v"}} for t in range(100, 100 + count - 1)}
            return exe_image(resources={**filler, 24: {1: {1033: manifest_xml("requireAdministrator")}}})
        self.assertEqual(levels(with_types(modops.PE_RESOURCE_ENTRIES - 2)), ["requireAdministrator"], "N + 2 equal to the bound")
        with self.assertRaises(ValueError):
            levels(with_types(modops.PE_RESOURCE_ENTRIES - 1))
        huge = bytearray(exe_image(manifest_xml("asInvoker")))
        struct.pack_into("<HH", huge, mo2fixture.RSRC_RAW + 12, 0, 65535)  # a count that no section could hold
        with self.assertRaises(ValueError):
            levels(bytes(huge))

    def test_a_manifest_cut_inside_its_own_padding_is_unreadable_not_shortened(self):
        """The data entry names bytes past the end of the file: the document would still parse without them, so only the bound of the read refuses."""
        whole = exe_image(manifest_xml("requireAdministrator") + b" " * 16)
        self.assertEqual(levels(whole), ["requireAdministrator"])
        for cut in (5, 10, 16):  # more than the section's 4-byte alignment padding, less than the padding of the document
            with self.subTest(cut=cut):
                with self.assertRaises(ValueError):
                    levels(whole[:len(whole) - cut])

    def test_the_data_directory_count_decides_whether_there_is_a_resource_entry(self):
        image = bytearray(exe_image(manifest_xml("requireAdministrator")))
        for count in (0, 1, 2):
            struct.pack_into("<I", image, 0x58 + 112 - 4, count)  # the entry is filled in the file but the header does not declare it
            with self.subTest(count=count):
                self.assertEqual(levels(bytes(image)), [])
        struct.pack_into("<I", image, 0x58 + 112 - 4, 3)
        self.assertEqual(levels(bytes(image)), ["requireAdministrator"])

    def test_manifests_itself_refuses_what_manifest_levels_would_hide(self):
        """An empty manifest parses to nothing useful and an oversized or surplus one is refused by the walk, whatever the XML reader would say about it."""
        for name, image in {"an empty manifest": exe_image(b""),
                            "an oversized manifest": exe_image(manifest_xml("asInvoker") + b" " * modops.PE_MANIFEST_LIMIT),
                            "too many manifests": exe_image(resources={24: {n: {1033: manifest_xml("asInvoker")} for n in range(1, modops.PE_MANIFEST_COUNT + 2)}})}.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    PE(image).manifests()
        self.assertEqual(len(PE(exe_image(resources={24: {n: {1033: b"<a/>"} for n in range(1, modops.PE_MANIFEST_COUNT + 1)}})).manifests()), modops.PE_MANIFEST_COUNT)
        self.assertEqual(len(PE(exe_image(b" " * modops.PE_MANIFEST_LIMIT)).manifests()[0]), modops.PE_MANIFEST_LIMIT)

    def test_a_manifest_beyond_the_raw_data_its_section_declares_is_unreadable(self):
        """The bytes are in the file (another section may follow), but the section that holds the resource directory declares less raw data than the manifest needs."""
        def shrink(head, sec):
            struct.pack_into("<I", head, 0x58 + 240 + 16, 88)  # SizeOfRawData of .rsrc: the directories only, the manifest bytes start at 88
        with self.assertRaises(ValueError):
            levels(exe_image(manifest_xml("asInvoker"), edit=shrink))
        self.assertEqual(levels(exe_image(manifest_xml("asInvoker"))), ["asInvoker"])

    def test_the_bounds_are_the_constants_of_the_plan(self):
        """The tests above measure each bound against the constant itself; this pins the constants, so a bound that was loosened cannot move both sides together."""
        self.assertEqual((modops.PE_RESOURCE_DEPTH, modops.PE_RESOURCE_ENTRIES, modops.PE_RESOURCE_MANIFEST, modops.PE_MANIFEST_LIMIT, modops.PE_MANIFEST_COUNT),
                         (3, 1024, 24, 1 << 16, 8))
        self.assertEqual((ap.ELEVATION_PE_LIMIT, ap.ELEVATION_LAYER_VALUES), (512 << 20, 65536))

    def test_the_manifest_size_and_count_are_bounded(self):
        padding = b" " * (modops.PE_MANIFEST_LIMIT - len(manifest_xml("asInvoker")))
        self.assertEqual(levels(exe_image(manifest_xml("asInvoker") + padding)), ["asInvoker"], "exactly the bound")
        with self.assertRaises(ValueError):
            levels(exe_image(manifest_xml("asInvoker") + padding + b" "))
        names = {n: {1033: manifest_xml("asInvoker")} for n in range(1, modops.PE_MANIFEST_COUNT + 1)}
        self.assertEqual(len(levels(exe_image(resources={24: names}))), modops.PE_MANIFEST_COUNT)
        names[modops.PE_MANIFEST_COUNT + 1] = {1033: manifest_xml("asInvoker")}
        with self.assertRaises(ValueError):
            levels(exe_image(resources={24: names}))

    def test_a_manifest_that_is_not_safe_xml_is_unreadable(self):
        entity = b'<?xml version="1.0"?><!DOCTYPE assembly [<!ENTITY x "requireAdministrator">]><assembly><requestedExecutionLevel level="&x;"/></assembly>'
        cases = {
            "a DOCTYPE": b'<?xml version="1.0"?><!DOCTYPE assembly><assembly><requestedExecutionLevel level="asInvoker"/></assembly>',
            "an entity declaration": entity,
            "an external DTD": b'<?xml version="1.0"?><!DOCTYPE assembly SYSTEM "http://example.invalid/x.dtd"><assembly/>',
            "text that is not XML": b"this is not xml",
            "an unterminated document": b'<assembly><requestedExecutionLevel level="asInvoker"/>',
            "an empty manifest after the padding": b"\0\0\0\0",
            "an element without a level": b'<?xml version="1.0"?><assembly><requestedExecutionLevel uiAccess="false"/></assembly>',
            "an unknown encoding": b'<?xml version="1.0" encoding="no-such-encoding"?><assembly/>',
        }
        for name, manifest in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    levels(exe_image(manifest))

    def test_nothing_external_is_resolved(self):
        """The DOCTYPE is refused before ElementTree sees the document, so no entity is ever expanded or fetched."""
        with mock.patch.object(modops.ET, "fromstring", side_effect=AssertionError("ElementTree must not parse a document with a DTD")):
            with self.assertRaises(ValueError):
                levels(exe_image(b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY e "x">]><a/>'))


class FakeWinreg:
    """A winreg stand-in that records every call; the keys are {(hive, view): [(name, data), ...]} and a missing pair is an absent key."""
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "HKCU", "HKLM"
    KEY_READ, KEY_WOW64_64KEY, KEY_WOW64_32KEY = 0x20019, 0x100, 0x200

    def __init__(self, keys, count=None, fail=None):
        self.keys, self.calls, self.closed, self.count, self.fail = keys, [], [], count, fail

    class Key:
        def __init__(self, owner, hive, view):
            self.owner, self.hive, self.view = owner, hive, view

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.owner.closed.append((self.hive, self.view))
            return False

    def OpenKey(self, hive, path, reserved=0, access=0):
        self.calls.append(("OpenKey", hive, path, reserved, access))
        if self.fail:
            raise self.fail
        view = 64 if access & self.KEY_WOW64_64KEY else 32 if access & self.KEY_WOW64_32KEY else None
        if (hive, view) not in self.keys:
            raise FileNotFoundError(2, "no such key")
        return self.Key(self, hive, view)

    def QueryInfoKey(self, key):
        values = self.keys[key.hive, key.view]
        return 0, len(values) if self.count is None else self.count, 0

    def EnumValue(self, key, index):
        self.calls.append(("EnumValue", index))
        name, data = self.keys[key.hive, key.view][index]
        return name, data, 1


class RegistryReaderTests(unittest.TestCase):
    """compat_layer_values against a fake winreg: the key, the hive, the view flags, the read-only access and the bounds."""

    def read(self, hive, view, fake):
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            return ap.compat_layer_values(hive, view)

    def test_each_hive_and_view_opens_its_own_key_read_only(self):
        keys = {(h, v): [(f"C:\\{h}{v}.exe", "~ RUNASADMIN")] for h in ("HKCU", "HKLM") for v in (64, 32)}
        fake = FakeWinreg(keys)
        for hive in ("HKCU", "HKLM"):
            for view in (64, 32):
                with self.subTest(hive=hive, view=view):
                    self.assertEqual(self.read(hive, view, fake), [(f"C:\\{hive}{view}.exe", "~ RUNASADMIN")])
        opened = [c for c in fake.calls if c[0] == "OpenKey"]
        self.assertEqual({c[2] for c in opened}, {r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"})
        self.assertEqual([(c[1], c[4]) for c in opened],
                         [(h, FakeWinreg.KEY_READ | flag) for h in ("HKCU", "HKLM") for flag in (FakeWinreg.KEY_WOW64_64KEY, FakeWinreg.KEY_WOW64_32KEY)])
        self.assertEqual(len(fake.closed), 4, "every key is closed")
        self.assertEqual(sorted(name for name, *_ in fake.calls), ["EnumValue"] * 4 + ["OpenKey"] * 4, "only OpenKey, QueryInfoKey and EnumValue are used: nothing writes")

    def test_an_absent_key_raises_file_not_found_and_another_error_is_not_swallowed(self):
        with self.assertRaises(FileNotFoundError):
            self.read("HKCU", 64, FakeWinreg({}))
        with self.assertRaises(PermissionError):
            self.read("HKLM", 32, FakeWinreg({}, fail=PermissionError(5, "denied")))

    def test_more_values_than_the_bound_is_an_error(self):
        fake = FakeWinreg({("HKLM", 64): []}, count=ap.ELEVATION_LAYER_VALUES + 1)
        with self.assertRaises(OSError):
            self.read("HKLM", 64, fake)
        self.assertEqual([c for c in fake.calls if c[0] == "EnumValue"], [], "and none is enumerated")
        fake = FakeWinreg({("HKLM", 64): [("x", "y")] * 3}, count=3)
        self.assertEqual(len(self.read("HKLM", 64, fake)), 3)


class LaunchEnvironmentTests(unittest.TestCase):
    def test_the_overrides_are_applied_over_the_inherited_environment_by_upper_cased_name(self):
        with mock.patch.object(os, "environ", {"Keep": "1", "drop_me": "2", "__compat_layer": "RunAsAdmin"}):  # a plain dict: os.environ upper-cases the names by itself on Windows
            env = ap.launch_environment({"ADD": "3", "DROP_ME": None, "keep": "4"})
        self.assertEqual(env, {"KEEP": "4", "__COMPAT_LAYER": "RunAsAdmin", "ADD": "3"})

    def test_a_removed_variable_is_gone_even_when_it_was_inherited(self):
        with mock.patch.dict(os.environ, {"__COMPAT_LAYER": "RunAsAdmin"}, clear=True):
            self.assertEqual(ap.launch_environment({"__COMPAT_LAYER": None}), {})
            self.assertEqual(ap.launch_environment({}), {"__COMPAT_LAYER": "RunAsAdmin"})


class ElevationFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="elev"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.game = self.tmp / "Game"
        self.game.mkdir()
        for name in (LOADER, GAME):
            (self.game / name).write_bytes(exe_image(manifest_xml("asInvoker")))
        self.keys = {}  # (hive, view) -> [(name, data)] or an exception to raise; absent = no such key
        self.environ = {}
        patch = mock.patch.object(ap, "compat_layer_values", side_effect=self.layers)
        patch.start()
        self.addCleanup(patch.stop)

    def layers(self, hive, view):
        if (hive, view) not in self.keys:
            raise FileNotFoundError(2, "no such key")
        found = self.keys[hive, view]
        if isinstance(found, BaseException):
            raise found
        return found

    def check(self):
        return ap.elevation_requests(self.game, self.environ)

    def path(self, name):
        return str(self.game / name)

    def put(self, name, level, **kwargs):
        (self.game / name).write_bytes(exe_image(manifest_xml(level), **kwargs))


class ElevationRequestsTests(ElevationFixture):
    def test_a_game_folder_that_asks_for_nothing_passes(self):
        self.assertEqual(self.check(), [])

    def test_a_binary_without_a_manifest_asks_for_nothing(self):
        (self.game / GAME).write_bytes(exe_image())
        (self.game / LOADER).write_bytes(exe_image(resources={16: {1: {1033: b"v"}}}))
        self.assertEqual(self.check(), [])

    def test_other_layers_and_other_paths_are_ignored(self):
        self.keys = {("HKCU", 64): [(self.path(GAME), "~ WIN7RTM HIGHDPIAWARE"), (self.path(LOADER), "~ RUNASINVOKER"), (str(self.game / "Other.exe"), "~ RUNASADMIN"),
                                    (self.path(GAME) + ".bak", "~ RUNASADMIN"), (str(self.game / "Other.exe"), "~ RUNASADMIN"),
                                    (self.path(GAME), "~ NORUNASADMIN"), (self.path(LOADER), "~ RUNASADMIN2"), (self.path(LOADER), "~ MYRUNASADMIN_X")],
                     ("HKLM", 32): [], ("HKCU", 32): [(self.path(GAME), "~ DISABLEDXMAXIMIZEDWINDOWEDMODE")]}
        self.assertEqual(self.check(), [])

    def test_a_missing_key_is_no_finding_in_any_hive_or_view(self):
        self.keys = {}
        self.assertEqual(self.check(), [])

    def test_every_spelling_of_the_layer_refuses_in_every_hive_and_view_for_each_binary(self):
        spellings = ["RUNASADMIN", "~ RUNASADMIN", "~ RunAsAdmin", "~ runasadmin", "$ RUNASADMIN", "~RUNASADMIN", "~ WIN7RTM RUNASADMIN", "~ RUNASADMIN HIGHDPIAWARE",
                     "~ WIN7RTM RUNASADMIN HIGHDPIAWARE", "~  RUNASADMIN ", "! RUNASADMIN", "RUNASADMIN,WIN7RTM", "~ RUNASHIGHEST"]
        for hive in ("HKCU", "HKLM"):
            for view in (64, 32):
                for name in (LOADER, GAME):
                    for spelling in spellings:
                        with self.subTest(hive=hive, view=view, binary=name, spelling=spelling):
                            self.keys = {(hive, view): [(self.path(name), spelling)]}
                            self.assertEqual(self.check(), [f"{name}:LAYER:{hive}{view}"])

    def test_the_path_is_matched_the_way_windows_matches_it(self):
        full = self.path(GAME)
        for name, spelled in {"upper case": full.upper(), "lower case": full.lower(), "slashes": full.replace("\\", "/"), "a doubled separator": full.replace("\\", "\\\\", 1),
                              "a dot component": str(self.game / "." / GAME), "an extended prefix": "\\\\?\\" + full}.items():
            with self.subTest(name):
                self.keys = {("HKLM", 64): [(spelled, "~ RUNASADMIN")]}
                self.assertEqual(self.check(), [f"{GAME}:LAYER:HKLM64"])

    def test_both_binaries_and_several_hives_are_all_reported_in_a_fixed_order(self):
        self.keys = {("HKCU", 64): [(self.path(GAME), "~ RUNASADMIN")], ("HKLM", 32): [(self.path(LOADER), "~ RUNASADMIN"), (self.path(GAME), "$ RUNASADMIN")]}
        self.assertEqual(self.check(), [f"{GAME}:LAYER:HKCU64", f"{LOADER}:LAYER:HKLM32", f"{GAME}:LAYER:HKLM32"])

    def test_a_registry_error_other_than_a_missing_key_refuses_for_both_binaries(self):
        for error in (PermissionError(5, "denied"), OSError("too many compatibility layer values"), RuntimeError("bug"), ValueError("x")):
            for hive, view in (("HKCU", 64), ("HKCU", 32), ("HKLM", 64), ("HKLM", 32)):
                with self.subTest(error=type(error).__name__, hive=hive, view=view):
                    self.keys = {(hive, view): error}
                    self.assertEqual(self.check(), [f"{LOADER}:LAYER_UNREADABLE:{hive}{view}", f"{GAME}:LAYER_UNREADABLE:{hive}{view}"])

    def test_values_the_seam_returns_in_a_shape_nobody_expects_refuse(self):
        for name, shape in {"not pairs": ["just a string"], "a number": 5, "triples": [("a", "b", "c")]}.items():
            with self.subTest(name):
                self.keys = {("HKCU", 64): shape}
                self.assertEqual(self.check(), [f"{LOADER}:LAYER_UNREADABLE:HKCU64", f"{GAME}:LAYER_UNREADABLE:HKCU64"])

    def test_the_data_of_the_binarys_own_value_must_be_text_other_values_may_be_anything(self):
        self.keys = {("HKCU", 64): [("unrelated", b"\x00\x01"), (self.path("Other.exe"), 7), (self.path(GAME), b"~ RUNASADMIN")]}
        self.assertEqual(self.check(), [f"{GAME}:LAYER_UNREADABLE:HKCU64"], "a binary value under the game's own path cannot be judged, so it refuses")

    def test_the_launch_environment_refuses_a_run_as_admin_layer(self):
        for value in ("RUNASADMIN", "~ RunAsAdmin", "WIN7RTM RUNASADMIN", "runasadmin", "RUNASHIGHEST"):
            for key in ("__COMPAT_LAYER", "__compat_layer", "__Compat_Layer"):
                with self.subTest(value=value, key=key):
                    self.environ = {"PATH": "x", key: value}
                    self.assertEqual(self.check(), ["environment:COMPAT_LAYER"])

    def test_other_environment_variables_and_layers_pass(self):
        self.environ = {"__COMPAT_LAYER": "WIN7RTM HIGHDPIAWARE", "COMPAT_LAYER": "RUNASADMIN", "X__COMPAT_LAYER": "RUNASADMIN", "__COMPAT_LAYERS": "RUNASADMIN"}
        self.assertEqual(self.check(), [])
        self.environ = {"__COMPAT_LAYER": "RUNASINVOKER"}
        self.assertEqual(self.check(), [], "RunAsInvoker asks for nothing")

    def test_an_environment_value_that_is_not_text_refuses(self):
        self.environ = {"__COMPAT_LAYER": None}
        self.assertEqual(self.check(), ["environment:COMPAT_LAYER"])

    def test_the_manifest_levels_that_ask_for_elevation_refuse_whatever_their_case(self):
        for level, canonical in {"requireAdministrator": "requireAdministrator", "highestAvailable": "highestAvailable", "REQUIREADMINISTRATOR": "requireAdministrator",
                                 "HighestAvailable": "highestAvailable", " requireAdministrator ": "requireAdministrator"}.items():
            for name in (LOADER, GAME):
                with self.subTest(level=level, binary=name):
                    self.put(name, level)
                    self.assertEqual(self.check(), [f"{name}:MANIFEST:{canonical}"])
                    self.put(name, "asInvoker")

    def test_as_invoker_passes_and_a_level_nobody_knows_cannot_be_judged(self):
        for level in ("asInvoker", "ASINVOKER", " asInvoker "):
            with self.subTest(level=level):
                self.put(GAME, level)
                self.assertEqual(self.check(), [])
        for level in ("", "administrator", "runAsAdmin"):
            with self.subTest(level=level):
                self.put(GAME, level)
                self.assertEqual(self.check(), [f"{GAME}:MANIFEST_UNREADABLE"])

    def test_an_image_or_manifest_that_cannot_be_read_refuses(self):
        for name, data in {"not a PE image": b"skse", "a manifest with a DTD": exe_image(b'<?xml version="1.0"?><!DOCTYPE a><a/>'),
                           "a manifest that is not XML": exe_image(b"nope"), "a cut image": exe_image(manifest_xml("asInvoker"))[:-10]}.items():
            with self.subTest(name):
                (self.game / LOADER).write_bytes(data)
                self.assertEqual(self.check(), [f"{LOADER}:MANIFEST_UNREADABLE"])

    def test_a_binary_that_is_missing_or_not_a_plain_file_refuses(self):
        (self.game / GAME).unlink()
        self.assertEqual(self.check(), [f"{GAME}:MISSING"])
        (self.game / GAME).mkdir()
        self.assertEqual(self.check(), [f"{GAME}:NOT_PLAIN"], "a folder in the place of the binary")
        (self.game / GAME).rmdir()
        self.put(GAME, "asInvoker")
        os.link(self.game / GAME, self.tmp / "second-name.exe")
        self.assertEqual(self.check(), [f"{GAME}:NOT_PLAIN"], "a file with another hard link")
        (self.game / LOADER).unlink()
        (self.game / LOADER).write_bytes(b"x" * 100)
        with mock.patch.object(ap, "ELEVATION_PE_LIMIT", 50):
            self.assertEqual(self.check(), [f"{LOADER}:NOT_PLAIN", f"{GAME}:NOT_PLAIN"], "a file over the size bound")

    def test_the_binary_is_read_by_its_own_size_and_only_while_it_stays_the_same(self):
        path = self.game / GAME
        raw = path.read_bytes()
        self.assertEqual(ap._plain_binary(path), raw)
        with mock.patch.object(ap, "ELEVATION_PE_LIMIT", 1 << 40):  # a read of the limit would ask for a terabyte: the file's own size is read
            self.assertEqual(ap._plain_binary(path), raw)
        with mock.patch.object(ap, "ELEVATION_PE_LIMIT", len(raw)):
            self.assertEqual(ap._plain_binary(path), raw, "exactly the limit")
        with mock.patch.object(ap, "ELEVATION_PE_LIMIT", len(raw) - 1):
            with self.assertRaises(ValueError):
                ap._plain_binary(path)
        with mock.patch.object(modops, "_acq_is_link", return_value=True):
            with self.assertRaises(ValueError):
                ap._plain_binary(path)
        real, calls = os.lstat, []

        def lstat(target, *args, **kwargs):
            seen = real(target, *args, **kwargs)
            calls.append(1)
            return types.SimpleNamespace(st_dev=seen.st_dev, st_ino=seen.st_ino, st_size=seen.st_size + 1) if len(calls) == 2 else seen
        with mock.patch.object(os, "lstat", lstat):
            with self.assertRaises(ValueError):
                ap._plain_binary(path)  # the size changed between the first look and the last
        self.assertEqual(len(calls), 2)
        calls.clear()

        def other_file(target, *args, **kwargs):
            seen = real(target, *args, **kwargs)
            calls.append(1)
            return types.SimpleNamespace(st_dev=seen.st_dev, st_ino=seen.st_ino + 1, st_size=seen.st_size) if len(calls) == 2 else seen
        with mock.patch.object(os, "lstat", other_file):
            with self.assertRaises(ValueError):
                ap._plain_binary(path)  # another file identity at the end
        calls.clear()

        real_fstat = os.fstat

        def shorter(real_call):
            def look(target, *args, **kwargs):
                seen = real_call(target, *args, **kwargs)
                return types.SimpleNamespace(st_mode=seen.st_mode, st_dev=seen.st_dev, st_ino=seen.st_ino, st_nlink=seen.st_nlink, st_size=seen.st_size - 1)
            return look
        with mock.patch.object(os, "lstat", shorter(real)), mock.patch.object(os, "fstat", shorter(real_fstat)):
            with self.assertRaises(ValueError) as caught:
                ap._plain_binary(path)  # every look says one byte less than the file holds: only the length of what was read can refuse
        self.assertIn("changed while it was read", str(caught.exception))

        def two_links(target, *args, **kwargs):
            seen = real(target, *args, **kwargs)
            return types.SimpleNamespace(st_mode=seen.st_mode, st_dev=seen.st_dev, st_ino=seen.st_ino, st_nlink=2, st_size=seen.st_size)
        with mock.patch.object(os, "lstat", two_links):
            with self.assertRaises(ValueError) as caught:
                ap._plain_binary(path)  # the name has two links while the handle has one: the first look alone refuses
        self.assertIn("single-link", str(caught.exception))

    def test_a_game_folder_that_is_missing_refuses_for_both_binaries(self):
        self.assertEqual(ap.elevation_requests(self.tmp / "nowhere", {}), [f"{LOADER}:MISSING", f"{GAME}:MISSING"])

    def test_a_layer_counts_by_the_binarys_file_name_in_any_folder(self):
        for name, spelled in {"another folder": str(self.tmp / "Elsewhere" / GAME), "a subst-like drive": "Z:\\" + GAME, "an 8.3 folder": str(self.tmp / "GAME~1" / GAME.upper()),
                              "an ini spelling": "Z:/Skyrim/" + GAME.lower()}.items():
            with self.subTest(name):
                self.keys = {("HKCU", 32): [(spelled, "~ RUNASADMIN")]}
                self.assertEqual(self.check(), [f"{GAME}:LAYER:HKCU32"])
        self.keys = {("HKCU", 32): [(str(self.tmp / "Elsewhere" / "Other.exe"), "~ RUNASADMIN"), (str(self.tmp / "Elsewhere" / ("x" + LOADER)), "~ RUNASADMIN"),
                                    (str(self.tmp / "Elsewhere" / LOADER), "~ WIN7RTM")]}
        self.assertEqual(self.check(), [], "another file name, a longer name and no token are ignored")

    def test_an_external_manifest_beside_a_binary_refuses_whatever_its_type_or_case(self):
        for entry in (LOADER + ".manifest", GAME.upper() + ".MANIFEST", GAME.lower() + ".Manifest"):
            for folder in (False, True):
                with self.subTest(entry=entry, folder=folder):
                    target = self.game / entry
                    target.mkdir() if folder else target.write_bytes(b"x")
                    want = LOADER if entry.lower().startswith("skse") else GAME
                    self.assertEqual(self.check(), [f"{want}:EXTERNAL_MANIFEST"])
                    target.rmdir() if folder else target.unlink()
        (self.game / "Other.exe.manifest").write_bytes(b"x")
        (self.game / (GAME + ".manifest.bak")).write_bytes(b"x")
        self.assertEqual(self.check(), [], "other names are no external manifest of these binaries")

    def test_an_external_manifest_listing_that_fails_or_passes_its_bound_refuses_for_both(self):
        with mock.patch.object(ap.os, "scandir", side_effect=PermissionError(5, "denied")):
            self.assertEqual(self.check(), [f"{LOADER}:UNREADABLE", f"{GAME}:UNREADABLE"])
        with mock.patch.object(ap, "ELEVATION_MANIFEST_ENTRIES", 2):
            (self.game / "a.txt").write_bytes(b"")
            self.assertEqual(self.check(), [f"{LOADER}:UNREADABLE", f"{GAME}:UNREADABLE"], "three entries over a bound of two")
        with mock.patch.object(ap, "ELEVATION_MANIFEST_ENTRIES", 3):
            self.assertEqual(self.check(), [], "exactly the bound")
        self.assertEqual(ap.ELEVATION_MANIFEST_ENTRIES, 100000)

    def ui(self, value):
        text = manifest_xml("asInvoker")
        return text if value is None else text.replace(b'uiAccess="false"', b'uiAccess="%s"' % value.encode())

    def test_ui_access_is_a_request_when_true_and_unjudgeable_when_unknown(self):
        for value, want in {"true": [f"{GAME}:MANIFEST:uiAccess"], "TRUE": [f"{GAME}:MANIFEST:uiAccess"], " 1 ": [f"{GAME}:MANIFEST:uiAccess"], "false": [], "0": [], " False ": [],
                            "yes": [f"{GAME}:MANIFEST_UNREADABLE"], "": [f"{GAME}:MANIFEST_UNREADABLE"], None: []}.items():
            with self.subTest(value=value):
                (self.game / GAME).write_bytes(exe_image(self.ui(value)))
                self.assertEqual(self.check(), want)
        (self.game / GAME).write_bytes(exe_image(manifest_xml("asInvoker").replace(b'uiAccess="false"', b"")))
        self.assertEqual(self.check(), [], "absent")
        self.assertEqual(levels(exe_image(self.ui("true"))), ["asInvoker"])
        self.assertEqual(PE.manifest_requests(exe_image(self.ui("true"))), [("asInvoker", "true")])

    def test_the_opened_handle_must_be_the_file_that_was_looked_at(self):
        path = self.game / GAME
        real = os.fstat
        for name, change in {"another file id": lambda s: (s.st_dev, s.st_ino + 1, s.st_size, s.st_mode, s.st_nlink), "another size": lambda s: (s.st_dev, s.st_ino, s.st_size + 1, s.st_mode, s.st_nlink),
                             "not a regular file": lambda s: (s.st_dev, s.st_ino, s.st_size, 0o040000, s.st_nlink), "another link count": lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mode, 2)}.items():
            def fstat(fd, change=change):
                s = real(fd)
                dev, ino, size, mode, nlink = change(s)
                return types.SimpleNamespace(st_dev=dev, st_ino=ino, st_size=size, st_mode=mode, st_nlink=nlink)
            with self.subTest(name), mock.patch.object(os, "fstat", fstat):
                with self.assertRaises(ValueError):
                    ap._plain_binary(path)
        self.assertEqual(ap._plain_binary(path), path.read_bytes())

    def test_a_game_folder_that_is_a_file_refuses_for_both_binaries(self):
        (self.tmp / "plain-file").write_bytes(b"x")
        self.assertEqual(ap.elevation_requests(self.tmp / "plain-file", {}), [f"{LOADER}:MISSING", f"{GAME}:MISSING"], "a folder component that is a file: nothing there to launch")

    def test_a_binary_whose_parent_is_not_a_folder_is_missing(self):
        """Windows answers a path below a file with FileNotFoundError, other systems with NotADirectoryError: both mean there is nothing there to launch."""
        for error in (FileNotFoundError(2, "no such file"), NotADirectoryError(20, "not a directory")):
            with self.subTest(error=type(error).__name__), mock.patch.object(ap, "_plain_binary", side_effect=error):
                self.assertEqual(self.check(), [f"{LOADER}:MISSING", f"{GAME}:MISSING"])

    def test_a_listing_that_finds_no_folder_is_benign_only_when_every_binary_is_missing(self):
        for error in (FileNotFoundError(2, "gone"), NotADirectoryError(20, "not a folder")):
            with self.subTest(error=type(error).__name__), mock.patch.object(ap, "_external_manifests", side_effect=error):
                self.assertEqual(self.check(), [f"{LOADER}:UNREADABLE", f"{GAME}:UNREADABLE"], "both binaries were read, the listing was not")
                (self.game / GAME).rename(self.game / "moved.bin")
                self.assertEqual(self.check(), [f"{GAME}:MISSING", f"{LOADER}:UNREADABLE", f"{GAME}:UNREADABLE"], "one binary read is enough")
                (self.game / LOADER).rename(self.game / "moved2.bin")
                self.assertEqual(self.check(), [f"{LOADER}:MISSING", f"{GAME}:MISSING"], "nothing to launch: the listing adds nothing")
                (self.game / "moved.bin").rename(self.game / GAME)
                (self.game / "moved2.bin").rename(self.game / LOADER)

    def test_a_file_that_cannot_be_read_refuses(self):
        with mock.patch.object(ap, "_plain_binary", side_effect=PermissionError(5, "denied")):
            self.assertEqual(self.check(), [f"{LOADER}:UNREADABLE", f"{GAME}:UNREADABLE"])

    def test_every_source_is_reported_together_and_in_a_fixed_order(self):
        self.put(LOADER, "highestAvailable")
        self.keys = {("HKLM", 64): [(self.path(GAME), "~ RUNASADMIN")]}
        self.environ = {"__COMPAT_LAYER": "RUNASADMIN"}
        self.assertEqual(self.check(), [f"{LOADER}:MANIFEST:highestAvailable", f"{GAME}:LAYER:HKLM64", "environment:COMPAT_LAYER"])

    def test_a_binary_that_is_missing_still_has_its_layers_judged(self):
        (self.game / GAME).unlink()
        self.keys = {("HKCU", 32): [(self.path(GAME), "~ RUNASADMIN")]}
        self.assertEqual(self.check(), [f"{GAME}:MISSING", f"{GAME}:LAYER:HKCU32"])

    def test_a_check_that_fails_by_a_bug_is_a_finding_and_never_an_exception(self):
        with mock.patch.object(ap, "_elevation_requests", side_effect=RuntimeError("bug")):
            self.assertEqual(self.check(), ["elevation:CHECK_FAILED"])
        self.assertEqual(ap.elevation_requests(self.game, 5), ["elevation:CHECK_FAILED"], "an environment that is not a mapping")

    def test_it_reads_the_binaries_and_writes_nothing(self):
        before = tree_hashes(self.tmp)
        self.keys = {("HKLM", 64): [(self.path(GAME), "~ RUNASADMIN")]}
        self.check()
        self.assertEqual(tree_hashes(self.tmp), before)

    def test_the_two_binaries_are_exactly_the_launched_pair(self):
        self.assertEqual(ap.ELEVATION_BINARIES, (LOADER, GAME))
        self.assertEqual(ap.ELEVATION_VIEWS, (("HKCU", 64), ("HKCU", 32), ("HKLM", 64), ("HKLM", 32)))
        self.assertEqual(ap.ELEVATION_LAYERS_KEY, r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers")
        self.assertEqual(ap.ELEVATION_LEVELS, {"requireadministrator": "requireAdministrator", "highestavailable": "highestAvailable"})

    def test_the_row_is_a_hard_stop_that_is_never_a_defer(self):
        self.assertEqual(ap.RUNTIME_ROWS["DG7b"], ("HARD_STOP", "RUNTIME_ELEVATION_REQUESTED", 1))
        self.assertNotIn("RUNTIME_ELEVATION_REQUESTED", ap.RUNTIME_DEFER_CODES)
        self.assertIn("RUNTIME_ELEVATION_REQUESTED", ap.RUNTIME_CODES)
        self.assertIn("RUNTIME_ELEVATION_REQUESTED", ap.SUMMARY_CODES)

    def test_the_gates_stand_beside_the_steam_checks_and_before_the_marker(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "autopilot.py").read_text(encoding="utf-8")
        prepare = text[text.index("    def prepare(self, prefix):"):text.index("    # ---- runtime (the launch)")]
        launch = text[text.index("    def under_job(self, c):"):text.index("    def retain(self, c, exc):")]
        self.assertEqual((prepare.count("elevation_requests("), launch.count("elevation_requests(")), (1, 1))
        order = [prepare.index(s) for s in ('"DG7", reasons=', "elevation_requests(p.game, launch_environment(env))", '"DG7b", reasons=elevation', "again, refusal = observed_launch_table(")]
        self.assertEqual(order, sorted(order), "prepare: after DG7 (it needs the frozen environment), before DG8")
        order = [launch.index(s) for s in ('"DG4b", reasons=["SESSION_LOCKED"]', 'elevation_requests(p.game, launch_environment(c.plan["env"]))', '"DG7b", reasons=elevation',
                                          "p.target_activity(o.lease)", "RecoveryGuard.acquire(", "LaunchRestore.write_marker(p.target, c.marker)")]
        self.assertEqual(order, sorted(order), "under_job: after the Steam and session checks, before the guard and the first mutation")
        self.assertEqual(len(re.findall(r"(?<!\w)elevation_requests\(", text)), 3, "the definition and the two gates")

    def test_the_producer_and_the_manual_path_are_unchanged_by_the_gate(self):
        """The gate lives in the Python stages only: the PowerShell producer does not mention elevation, and neither does the manual launch."""
        root = Path(__file__).resolve().parents[1]
        for rel in ("scripts/runtime/Invoke-QaLaunch.ps1", "scripts/runtime/SkyrimQa.ps1"):
            with self.subTest(rel):
                self.assertNotIn("ELEVATION", (root / rel).read_text(encoding="utf-8-sig").upper())


if __name__ == "__main__":
    unittest.main()
