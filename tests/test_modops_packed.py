"""Packed-family regressions using the real NTFS-uppercase modops.ni_key.

Synthetic bytes and temporary mod folders only; no game, live MO2, or runtime claim.
Run from tests/: python -B -m unittest test_modops_packed
"""
import argparse
import hashlib
import io
import struct
import tempfile
import unittest
import zlib
from pathlib import Path, PurePosixPath
from unittest import mock

from mo2fixture import make_mo2, modops

codec = modops.toolkit_sibling("localization_binary")
layer = modops.toolkit_sibling("container_layer")
localization = modops.toolkit_sibling("trial_localization")

INI_KEYS = ("sResourceArchiveList", "sResourceArchiveList2", "sArchiveToLoadInMemoryList")
COMPLETE_INI = ("[Archive]\n" + "".join(key + "=\n" for key in INI_KEYS)).encode("ascii")
TRANSLATION = "Interface/Translations/Foo_english.txt"
PLUGIN = b"TES4" + b"\0" * 20


def synthetic_bsa(members, version=105, compressed=False, embedded=False, *, aliases=None):
    """Tiny BSA writer: sorted lookup hashes, real folder offsets, and optional embedded paths.

    Compression is v104 zlib only. aliases maps a member path to another member whose
    entire data span it shares, including any embedded name (no alias chains).
    lookup_hash supplies format identity, not path canonicalization: every model key
    below still goes through modops.ni_key.
    """
    if version not in (104, 105) or (compressed and version != 104):
        raise ValueError("fixture supports stored v104/v105 or zlib v104")
    aliases = {path.replace("/", "\\"): source.replace("/", "\\") for path, source in (aliases or {}).items()}
    folders, spans = {}, {}
    for path, data in members.items():
        folder, name = path.replace("/", "\\").rsplit("\\", 1)
        span = struct.pack("<I", len(data)) + zlib.compress(data) if compressed else data
        if embedded:
            raw_name = (folder + "\\" + name).encode("ascii")
            span = bytes([len(raw_name)]) + raw_name + span
        folders.setdefault(folder, []).append((name, span))
        spans[folder + "\\" + name] = span
    if any(path not in spans or source not in spans or source in aliases for path, source in aliases.items()):
        raise ValueError("fixture aliases must refer directly to a non-alias member")
    ordered = [(folder, sorted(rows, key=lambda row: codec.lookup_hash(row[0], True)))
               for folder, rows in sorted(folders.items(), key=lambda row: codec.lookup_hash(row[0], False))]
    names = b"".join(name.encode("ascii") + b"\0" for _, rows in ordered for name, _ in rows)
    folder_names = sum(len(folder.encode("ascii")) + 1 for folder, _ in ordered)
    record_size = 16 if version == 104 else 24
    block_at = 36 + len(ordered) * record_size
    data_at = block_at + folder_names + len(ordered) + 16 * len(members) + len(names)
    flags = 0x3 | (0x4 if compressed else 0) | (0x100 if embedded else 0)
    head = struct.pack("<4s7I2H", b"BSA\0", version, 36, flags, len(ordered), len(members),
                       folder_names, len(names), 0, 0)
    records, blocks, payload = bytearray(), bytearray(), bytearray()
    shared = {}
    for folder, rows in ordered:
        folder_hash = codec.lookup_hash(folder, False)
        # Stored folder offset is its name-block start PLUS the entire file-name-block length.
        if version == 104:
            records += struct.pack("<QII", folder_hash, len(rows), block_at + len(names))
        else:
            records += struct.pack("<QIIII", folder_hash, len(rows), 0, block_at + len(names), 0)
        raw_folder = folder.encode("ascii") + b"\0"
        block = bytearray(bytes([len(raw_folder)]) + raw_folder)
        for name, _ in rows:
            path = folder + "\\" + name
            source = aliases.get(path, path)
            if source not in shared:
                span = spans[source]
                shared[source] = (len(span), data_at + len(payload))
                payload += span
            block += struct.pack("<QII", codec.lookup_hash(name, True), *shared[source])
        block_at += len(block)
        blocks += block
    return head + bytes(records) + bytes(blocks) + names + bytes(payload)


class ArchiveCodecTests(unittest.TestCase):
    def round_trip(self, version, compressed=False, embedded=False):
        members = {TRANSLATION: b"$Foo\tHello\n" * 20,
                   "Interface/fonts_x.swf": b"synthetic font bytes\x00\xff",
                   "Strings/Foo_English.STRINGS": struct.pack("<II", 0, 0)}
        raw = synthetic_bsa(members, version, compressed, embedded)
        digest = hashlib.sha256(raw).hexdigest()
        charged = []

        def charge(size, label):
            self.assertGreaterEqual(size, 0)
            charged.append((size, label))

        scan = codec.scan_archive(io.BytesIO(raw), len(raw), charge)
        # The codec's keys are backslash/casefold keys; translate at the boundary,
        # just as container_layer does, rather than replacing the model's ni_key.
        by_key = {layer.container_key(member.path, modops.ni_key): member for member in scan.members}
        self.assertEqual(set(by_key), {layer.container_key(path, modops.ni_key) for path in members})
        self.assertIn("INTERFACE/TRANSLATIONS/FOO_ENGLISH.TXT", by_key)
        bound = codec.scan_archive(io.BytesIO(raw), len(raw), charge, expected_sha256=digest)
        self.assertEqual(set(bound.by_key), set(scan.by_key))
        extracted_index, extracted = codec.extract_members(
            io.BytesIO(raw), len(raw), digest, [member.key for member in by_key.values()], charge, codec.Budget())
        self.assertEqual(extracted_index.version, version)
        self.assertEqual(bool(extracted_index.flags & codec.ARCHIVE_EMBED_NAMES), embedded)
        self.assertEqual(len(extracted), len(members))
        for path, data in members.items():
            member = by_key[layer.container_key(path, modops.ni_key)]
            self.assertEqual(member.compressed, compressed)
            self.assertEqual(extracted[member.key], data)
        self.assertIn((len(raw), "archive contents"), charged)

    def test_v105_uncompressed_round_trip(self):
        self.round_trip(105)

    def test_v104_zlib_round_trip(self):
        self.round_trip(104, compressed=True)

    def test_embedded_names_round_trip(self):
        for version, compressed in ((105, False), (104, True)):
            with self.subTest(version=version):
                self.round_trip(version, compressed=compressed, embedded=True)

    def test_exact_data_alias_round_trip(self):
        alias = "Interface/Translations/Alias_english.txt"
        data = b"$Foo\tHello\n" * 20
        for version, compressed in ((104, True), (105, False)):
            with self.subTest(version=version):
                raw = synthetic_bsa({TRANSLATION: data, alias: data}, version, compressed,
                                    aliases={alias: TRANSLATION})
                digest = hashlib.sha256(raw).hexdigest()
                scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
                self.assertEqual(len(scan.members), 2)
                self.assertEqual(len({(m.offset, m.stored, m.compressed) for m in scan.members}), 1)
                self.assertTrue(all(m.compressed == compressed for m in scan.members))
                bound = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None, expected_sha256=digest)
                self.assertEqual(set(bound.by_key), set(scan.by_key))
                _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), digest, scan.by_key,
                                                      lambda *_: None, codec.Budget())
                self.assertEqual(extracted, {path.replace("/", "\\").casefold(): data for path in (TRANSLATION, alias)})

    def test_exact_data_alias_embedded_name_mismatch_is_refused(self):
        alias = "Interface/Translations/Alias_english.txt"
        source_key, alias_key = (path.replace("/", "\\").casefold() for path in (TRANSLATION, alias))
        data = b"$Foo\tHello\n"
        for version, compressed in ((104, True), (105, False)):
            with self.subTest(version=version):
                raw = synthetic_bsa({TRANSLATION: data, alias: data}, version, compressed, embedded=True,
                                    aliases={alias: TRANSLATION})
                digest = hashlib.sha256(raw).hexdigest()
                scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None, expected_sha256=digest)
                self.assertEqual(set(scan.by_key), {source_key, alias_key})
                _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), digest, [source_key],
                                                      lambda *_: None, codec.Budget())
                self.assertEqual(extracted, {source_key: data})
                for keys in ([alias_key], [source_key, alias_key]):
                    with self.subTest(keys=keys), self.assertRaises(codec.CodecError) as caught:
                        codec.extract_members(io.BytesIO(raw), len(raw), digest, keys, lambda *_: None, codec.Budget())
                    self.assertEqual(caught.exception.code, "MEMBER_NAME")

    def test_non_alias_overlaps_are_refused(self):
        alias = "Interface/Translations/Alias_english.txt"
        for version, compressed in ((104, True), (105, False)):
            raw = synthetic_bsa({TRANSLATION: b"x" * 100, alias: b"x" * 100}, version, compressed,
                                aliases={alias: TRANSLATION})
            scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
            member = scan.members[1]
            # These fixtures have one folder; edit only the second record's size/offset.
            record_at = 36 + (16 if version == 104 else 24) + 1 + len("Interface\\Translations") + 1 + 16
            cases = (("same offset, shorter size", member.size_field - 1, member.offset),
                     ("offset inside span", member.size_field - 1, member.offset + 1),
                     ("compression differs", member.size_field ^ codec.FILE_SIZE_TOGGLE, member.offset))
            for label, size_field, offset in cases:
                changed = bytearray(raw)
                struct.pack_into("<II", changed, record_at + 8, size_field, offset)
                digest = hashlib.sha256(changed).hexdigest()
                for extract in (False, True):
                    with self.subTest(version=version, case=label, extract=extract), self.assertRaises(codec.CodecError) as caught:
                        if extract:
                            codec.extract_members(io.BytesIO(changed), len(changed), digest, scan.by_key,
                                                  lambda *_: None, codec.Budget())
                        else:
                            codec.scan_archive(io.BytesIO(changed), len(changed), lambda *_: None)
                    self.assertEqual(caught.exception.code, "ARCHIVE_SPAN")
                    self.assertEqual(str(caught.exception), "file data spans overlap without being an exact alias")

    def test_exact_data_alias_extraction_across_chunks(self):
        alias = "Interface/Translations/Alias_english.txt"
        data = b"$Foo\tHello\n" * 20
        for version, compressed in ((104, True), (105, False)):
            with self.subTest(version=version), mock.patch.object(codec, "CHUNK", 7):
                raw = synthetic_bsa({TRANSLATION: data, alias: data}, version, compressed,
                                    aliases={alias: TRANSLATION})
                scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
                self.assertGreater(scan.members[0].stored, codec.CHUNK)
                _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), hashlib.sha256(raw).hexdigest(),
                                                      scan.by_key, lambda *_: None, codec.Budget())
                self.assertEqual(extracted, {key: data for key in scan.by_key})

    def test_v105_alias_extraction_preserves_full_span_at_default_chunk_size(self):
        alias = "Interface/Translations/Alias_english.txt"
        other = "Interface/Translations/Other_english.txt"
        data = bytes(range(256)) * (codec.CHUNK // 256 + 1)
        members = {TRANSLATION: data, alias: data, other: b"independent payload"}
        raw = synthetic_bsa(members, 105, aliases={alias: TRANSLATION})
        scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
        member = scan.by_key[alias.replace("/", "\\").casefold()]
        self.assertLess(member.offset // codec.CHUNK, (member.offset + member.stored - 1) // codec.CHUNK)
        _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), hashlib.sha256(raw).hexdigest(),
                                              scan.by_key, lambda *_: None, codec.Budget())
        for path, expected in members.items():
            with self.subTest(path=path):
                actual = extracted[path.replace("/", "\\").casefold()]
                self.assertEqual(len(actual), len(expected), "stored v105 aliases must not be silently truncated")
                self.assertEqual(actual, expected)

    def test_exact_data_alias_extraction_only_second_alias(self):
        alias = "Interface/Translations/Zzz_english.txt"
        data = b"$Foo\tHello\n" * 20
        for version, compressed in ((104, True), (105, False)):
            with self.subTest(version=version), mock.patch.object(codec, "CHUNK", 7):
                raw = synthetic_bsa({TRANSLATION: data, alias: data}, version, compressed,
                                    aliases={alias: TRANSLATION})
                scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
                first, second = sorted(scan.by_key)
                self.assertEqual(second, alias.replace("/", "\\").casefold())
                self.assertEqual((scan.by_key[first].offset, scan.by_key[first].stored),
                                 (scan.by_key[second].offset, scan.by_key[second].stored))
                stored = scan.by_key[second].stored
                self.assertGreater(stored, codec.CHUNK)
                budget = codec.Budget(members=1, extracted=stored)
                _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), hashlib.sha256(raw).hexdigest(),
                                                      [second], lambda *_: None, budget)
                self.assertEqual(extracted, {second: data})
                self.assertEqual((budget.members, budget.extracted), (0, 0))

    def test_exact_data_alias_budget_remains_per_requested_member(self):
        alias = "Interface/Translations/Alias_english.txt"
        data = b"$Foo\tHello\n" * 20
        for version, compressed in ((104, True), (105, False)):
            with self.subTest(version=version), mock.patch.object(codec, "CHUNK", 7):
                raw = synthetic_bsa({TRANSLATION: data, alias: data}, version, compressed,
                                    aliases={alias: TRANSLATION})
                scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
                digest = hashlib.sha256(raw).hexdigest()
                keys = sorted(scan.by_key)
                stored = scan.by_key[keys[0]].stored
                budget = codec.Budget(members=2, extracted=2 * stored)
                # Duplicate requests are deduplicated, but distinct member keys each reserve their stored size.
                _, extracted = codec.extract_members(io.BytesIO(raw), len(raw), digest, keys + [keys[-1]],
                                                      lambda *_: None, budget)
                self.assertEqual(extracted, {key: data for key in keys})
                self.assertEqual((budget.members, budget.extracted), (0, 0))
                for members, allowance in ((1, 2 * stored), (2, 2 * stored - 1)):
                    with self.subTest(members=members, allowance=allowance), \
                            mock.patch.object(codec, "_member_bytes", wraps=codec._member_bytes) as decode:
                        with self.assertRaises(codec.CodecError) as caught:
                            codec.extract_members(io.BytesIO(raw), len(raw), digest, keys, lambda *_: None,
                                                  codec.Budget(members=members, extracted=allowance))
                        self.assertEqual(caught.exception.code, "ARCHIVE_BUDGET")
                        decode.assert_not_called()

    def test_extract_refuses_changed_digest(self):
        raw = synthetic_bsa({TRANSLATION: b"$Foo\tHello\n"})
        digest = hashlib.sha256(raw).hexdigest()
        scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
        # Same size and valid metadata, but a changed payload must never be returned.
        changed = raw[:-1] + bytes([raw[-1] ^ 1])
        with self.assertRaises(codec.CodecError, msg="CODE DEFECT: extraction accepted changed archive bytes") as caught:
            codec.extract_members(io.BytesIO(changed), len(changed), digest, scan.by_key, lambda *_: None, codec.Budget())
        self.assertEqual(caught.exception.code, "ARCHIVE_CHANGED")

    def test_bound_scan_refuses_changed_digest(self):
        raw = synthetic_bsa({TRANSLATION: b"$Foo\tHello\n"})
        changed = raw[:-1] + bytes([raw[-1] ^ 1])
        with self.assertRaises(codec.CodecError, msg="CODE DEFECT: bound scan accepted changed archive bytes") as caught:
            codec.scan_archive(io.BytesIO(changed), len(changed), lambda *_: None,
                               expected_sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual(caught.exception.code, "ARCHIVE_CHANGED")

    def test_extract_refuses_missing_member_key(self):
        raw = synthetic_bsa({TRANSLATION: b"$Foo\tHello\n"})
        scan = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
        missing = "interface\\translations\\missing_english.txt"
        with self.assertRaises(codec.CodecError, msg="CODE DEFECT: missing member request returned partial data") as caught:
            codec.extract_members(io.BytesIO(raw), len(raw), hashlib.sha256(raw).hexdigest(),
                                  [*scan.by_key, missing], lambda *_: None, codec.Budget())
        self.assertEqual(caught.exception.code, "ARCHIVE_MISSING")


class PackedFixture(unittest.TestCase):
    def context(self, mods, active, ini=COMPLETE_INI):
        tmp = tempfile.TemporaryDirectory(prefix="packed-test-")
        self.addCleanup(tmp.cleanup)
        mo2 = make_mo2(tmp.name, mods=mods)
        ranked = []  # insertion order is highest MO2 priority first, as in the callers
        for folder, files in mods.items():
            path = mo2 / "mods" / folder
            st = path.stat()
            dirs = {parent.as_posix() for rel in files for parent in PurePosixPath(rel).parents
                    if parent.as_posix() != "."}
            ranked.append({"id": folder, "folder": folder, "path": path, "dir_id": [st.st_dev, st.st_ino],
                           "inventory": {rel: [len(data), hashlib.sha256(data).hexdigest()]
                                         for rel, data in sorted(files.items())}, "dirs": sorted(dirs)})
        return {"mo2": mo2, "verified": ranked, "active": list(active), "hashes": [64 << 20],
                "doc": {"profile": {"enabled": list(mods), "active_plugins": list(active)}},
                "snapshot": (None, {"Skyrim.ini": {"kind": "file", "data": ini}})}

    def analyse(self, context):
        by_folder = {mod["folder"]: mod for mod in context["verified"]}

        def opener(folder, rel):
            mod = by_folder[folder]
            return modops.audit_open_verified(context["mo2"], mod["path"], mod["dir_id"], rel, mod["inventory"][rel][0])

        digests, late = {}, []
        ini = layer.parse_ini_lists(context["snapshot"][1]["Skyrim.ini"]["data"], None, modops.ni_key)
        result = layer.analyse(
            codec=codec, ni_key=modops.ni_key, ranked=context["verified"], active=context["active"],
            active_plugins=context["doc"]["profile"]["active_plugins"], base_masters=modops.BASE_MASTERS,
            ini=ini, open_verified=opener, change_errors=(modops._AuditChanged, modops._AuditShape),
            charge_hash=lambda n, label: modops.audit_charge(context["hashes"], n, label),
            hash_remaining=lambda: context["hashes"][0], compare_bytes=32 << 20,
            max_entries=100, digests=digests, late=late)
        self.assertEqual(late, [], "synthetic archive unexpectedly invalidated")
        self.assertTrue(result["complete"])
        self.assertTrue(result["listed_all"])
        for field in ("model_qualified", "runtime_ready", "accepted"):
            self.assertIs(result[field], False)
        self.assertIn("BASE_GAME_ARCHIVES_NOT_INVENTORIED", result["gaps"])
        self.assertTrue(digests, "fixture did not exercise hash-bound archive indexing")
        return result

    def entry(self, report, path=TRANSLATION):
        key = layer.container_key(path, modops.ni_key)
        self.assertEqual(key, path.upper(), "fixture must exercise the real uppercase canonical key")
        entries = {row["path"]: row for row in report["entries"]}
        self.assertIn(key, entries, "CODE DEFECT: indexed uppercase member disappeared from the model")
        return entries[key]


class ContainerPrecedenceTests(PackedFixture):
    def test_association_uses_real_a0_stem_equivalence(self):
        cases = (("fOo.BsA", "FOO.eSp", True), ("fOo - tExTuReS.BsA", "FOO.eSp", True),
                 ("Straße.bsa", "Strasse.esp", False), ("K.bsa", "K.esp", False),
                 ("ı.bsa", "ı.esp", True), ("Straße.bsa", "Straße.esp", True))
        self.assertNotEqual(modops.ni_key(["Straße"]), modops.ni_key(["Strasse"]))
        for archive_name, plugin, associated in cases:
            with self.subTest(archive=archive_name, plugin=plugin):
                context = self.context({"Packed": {archive_name: synthetic_bsa({TRANSLATION: b"packed"}), plugin: PLUGIN}}, [plugin])
                report = self.analyse(context)
                archive, = report["archives"]
                self.assertEqual(archive["associated_plugins"], [plugin] if associated else [])
                self.assertEqual(archive["state"], "LOADED" if associated else "POTENTIALLY_LOADED")
                self.assertEqual(self.entry(report)["outcome"], "PACKED_SINGLE" if associated else "UNRESOLVED_LOAD_ORDER")
                # Ordering is intentionally still the existing casefold tie-break, not a new rank convention.
                expected_rank = [0, layer.container_key(archive_name, modops.ni_key).casefold()] if associated else None
                self.assertEqual(archive["load_rank"], expected_rank)

    def test_base_master_detection_uses_a0_not_casefold(self):
        cases = (("sKyRiM.BsA", "SKYRIM.esp", modops.BASE_MASTERS, True),
                 ("sKyRiM - tExTuReS.BsA", "SKYRIM.esp", modops.BASE_MASTERS, True),
                 ("Straße.bsa", "Straße.esp", ("Straße.esm",), True),
                 ("Strasse.bsa", "Strasse.esp", ("Straße.esm",), False),
                 ("ı.bsa", "ı.esp", ("ı.esm",), True))
        for name, plugin, masters, is_base in cases:
            with self.subTest(archive=name), mock.patch.object(modops, "BASE_MASTERS", masters):
                report = self.analyse(self.context({"Packed": {name: synthetic_bsa({TRANSLATION: b"base"}), plugin: PLUGIN}}, [plugin]))
                archive, = report["archives"]
                self.assertEqual(archive["associated_plugins"], [plugin])
                self.assertEqual(archive["state"], "POTENTIALLY_LOADED" if is_base else "LOADED")
                self.assertEqual("LOAD_UNKNOWN" in archive["reasons"], is_base)
                self.assertEqual(archive["load_rank"] is None, is_base)
                self.assertEqual(self.entry(report)["winner"] is None, is_base)

    def test_active_plugin_loads_archive_and_selects_packed_single(self):
        for name in ("Foo.bsa", "Foo - Textures.bsa"):
            with self.subTest(archive=name):
                context = self.context({"Packed": {name: synthetic_bsa({TRANSLATION: b"packed"}), "Foo.esp": PLUGIN}},
                                       ["Foo.esp"])
                report = self.analyse(context)
                archive, = report["archives"]
                self.assertEqual(archive["state"], "LOADED",
                                 "CODE DEFECT: uppercase archive stem failed association with active Foo.esp")
                self.assertEqual(archive["associated_plugins"], ["Foo.esp"])
                self.assertEqual(archive["load_rank"], [0, name.casefold()])
                entry = self.entry(report)
                self.assertEqual(entry["outcome"], "PACKED_SINGLE")
                self.assertEqual(entry["winner"], {"kind": "archive", "mod": "Packed", "path": name,
                                                  "archive": layer.container_key(name, modops.ni_key)})

    def test_loose_member_shadows_packed_member(self):
        # Even a lower-priority mod's loose file takes precedence over the archive member.
        loose_path = TRANSLATION.lower()
        context = self.context({"Packed": {"Foo.bsa": synthetic_bsa({TRANSLATION: b"packed"}), "Foo.esp": PLUGIN},
                                "Loose": {loose_path: b"loose"}}, ["Foo.esp"])
        entry = self.entry(self.analyse(context))
        self.assertEqual(entry["outcome"], "LOOSE_OVER_PACKED")
        self.assertEqual(entry["winner"], {"kind": "loose", "mod": "Loose", "path": loose_path})
        self.assertEqual(len(entry["providers"]), 2)
        self.assertEqual(entry["comparison"], {"outcome": "DIFFERS", "not_compared": []})

    def test_packed_override_follows_plugin_order_not_mod_priority(self):
        mods = {name: {name + ".bsa": synthetic_bsa({TRANSLATION: name.encode("ascii")}), name + ".esp": PLUGIN}
                for name in ("A", "B")}
        for active, winner in ((["A.esp", "B.esp"], "B"), (["B.esp", "A.esp"], "A")):
            with self.subTest(active=active):
                entry = self.entry(self.analyse(self.context(mods, active)))
                self.assertEqual(entry["outcome"], "PACKED_OVERRIDE",
                                 "CODE DEFECT: uppercase archive keys did not resolve packed precedence")
                self.assertEqual(entry["winner"], {"kind": "archive", "mod": winner, "path": winner + ".bsa",
                                                  "archive": layer.container_key(winner + ".bsa", modops.ni_key)})
                self.assertEqual(len(entry["providers"]), 2)
                self.assertEqual(entry["comparison"], {"outcome": "DIFFERS", "not_compared": []})

    def test_base_master_named_archive_never_becomes_plugin_winner(self):
        self.assertIn("skyrim.esm", {name.casefold() for name in modops.BASE_MASTERS})
        for name in ("Skyrim.bsa", "Skyrim - Textures.bsa"):
            with self.subTest(archive=name):
                # Give it an otherwise valid associated plugin: only the base-master guard can refuse its rank.
                context = self.context({"Packed": {name: synthetic_bsa({TRANSLATION: b"base"}), "Skyrim.esp": PLUGIN}},
                                       ["Skyrim.esp"])
                report = self.analyse(context)
                archive, = report["archives"]
                self.assertEqual(archive["associated_plugins"], ["Skyrim.esp"])
                self.assertEqual(archive["state"], "POTENTIALLY_LOADED")
                self.assertIn("LOAD_UNKNOWN", archive["reasons"])
                self.assertIsNone(archive["load_rank"], "CODE DEFECT: base-master-named archive acquired a plugin rank")
                entry = self.entry(report)
                self.assertEqual(entry["outcome"], "UNRESOLVED_LOAD_ORDER")
                self.assertIsNone(entry["winner"], "CODE DEFECT: base-master-named archive selected as packed winner")

    def test_incomplete_ini_lists_leave_packed_winner_unresolved(self):
        for missing in INI_KEYS:
            with self.subTest(missing=missing):
                ini = ("[Archive]\n" + "".join(key + "=\n" for key in INI_KEYS if key != missing)).encode("ascii")
                context = self.context({"Packed": {"Foo.bsa": synthetic_bsa({TRANSLATION: b"packed"}), "Foo.esp": PLUGIN}},
                                       ["Foo.esp"], ini=ini)
                report = self.analyse(context)
                self.assertEqual(report["ini_lists"], "INCOMPLETE")
                self.assertIn("INI_ARCHIVE_LISTS_INCOMPLETE", report["gaps"])
                self.assertIn("INI_DEFAULTS_UNKNOWN", report["archives"][0]["reasons"])
                entry = self.entry(report)
                self.assertEqual(entry["outcome"], "UNRESOLVED_LOAD_ORDER")
                self.assertIsNone(entry["winner"], "CODE DEFECT: incomplete INI lists yielded an authoritative winner")
                self.assertTrue(entry["diagnostic_winner"]["diagnostic_only"])


class CanonicalKeyPredicateTests(PackedFixture):
    def filter_context(self):
        members = {TRANSLATION: b"$Foo\tHello\n", "Interface/Translations/Foo_chinese.txt": b"not English",
                   "Interface/fonts_x.swf": b"opaque SWF", "Interface/Fonts/fonts_y.gfx": b"opaque GFX",
                   "Interface/fontconfig.txt": b"font config", "Interface/otherconfig.txt": b"other config",
                   "Meshes/fonts_x.swf": b"not an interface font",
                   "Strings/Foo_English.STRINGS": struct.pack("<II", 0, 0)}
        return self.context({"Packed": {"Foo.bsa": synthetic_bsa(members), "Foo.esp": PLUGIN}}, ["Foo.esp"])

    def test_packed_interface_filter_accepts_real_uppercase_key(self):
        # Both filters are nested closures. Exercise packed_model itself (including
        # IndexedCodec's member_paths filter), not a copied/lowercase stand-in predicate.
        model = localization.packed_model(modops, self.filter_context(), {"packed_interface": localization.PACKED_MODEL_ID})
        key = layer.container_key(TRANSLATION, modops.ni_key)
        self.assertEqual(key, "INTERFACE/TRANSLATIONS/FOO_ENGLISH.TXT")
        self.assertTrue(model["usable"], model["reason"])
        self.assertEqual(set(model["by_key"]), {key}, "CODE DEFECT: packed-interface filter dropped the uppercase English key")
        self.assertEqual(model["by_key"][key]["outcome"], "PACKED_SINGLE")
        self.assertEqual(model["by_key"][key]["winner"]["path"], "Foo.bsa")
        self.assertEqual(model["member_paths"], {("Packed", "Foo.bsa", key): TRANSLATION.replace("/", "\\")},
                         "CODE DEFECT: indexed translation spelling was lost for an uppercase key")

    def test_font_filter_accepts_uppercase_config_swf_and_gfx_without_translations(self):
        paths = ("Interface/fontconfig.txt", "Interface/fonts_x.swf", "Interface/Fonts/fonts_y.gfx")
        config_key = layer.container_key(paths[0], modops.ni_key)
        # These payloads are deliberately opaque: this test qualifies key selection, not font parsing/rendering.
        model = localization.packed_model(modops, self.filter_context(),
                                          {"packed_interface": localization.PACKED_MODEL_ID}, font_config=config_key)
        keys = {layer.container_key(path, modops.ni_key) for path in paths}
        self.assertIn("INTERFACE/FONTS_X.SWF", keys)
        self.assertTrue(model["usable"], model["reason"])
        self.assertEqual(set(model["by_key"]), keys,
                         "CODE DEFECT: font filter dropped uppercase config/SWF/GFX keys or admitted translations")
        self.assertEqual(set(model["member_paths"]), {("Packed", "Foo.bsa", key) for key in keys})
        self.assertEqual(set(model["member_index"]), set(model["member_paths"]))
        for path in paths:
            key = layer.container_key(path, modops.ni_key)
            identity = ("Packed", "Foo.bsa", key)
            self.assertEqual(model["by_key"][key]["outcome"], "PACKED_SINGLE")
            self.assertEqual(model["member_paths"][identity], path.replace("/", "\\"))
            member, version, flags = model["member_index"][identity]
            self.assertEqual(layer.container_key(member.path, modops.ni_key), key)
            self.assertEqual((version, flags), (105, 3))

    def test_string_filter_and_translation_union_keep_canonical_keys(self):
        string_key = layer.container_key("Strings/Foo_English.STRINGS", modops.ni_key)
        translation_key = layer.container_key(TRANSLATION, modops.ni_key)
        for options, expected in ((None, {string_key}),
                                  ({"packed_precedence": localization.PACKED_MODEL_ID,
                                    "packed_interface": localization.PACKED_MODEL_ID}, {string_key, translation_key})):
            with self.subTest(options=options):
                model = localization.packed_model(modops, self.filter_context(), options)
                self.assertTrue(model["usable"], model["reason"])
                self.assertEqual(set(model["by_key"]), expected)
                self.assertTrue(all(row["outcome"] == "PACKED_SINGLE" for row in model["by_key"].values()))

    def test_materializer_packed_filter_normalizes_uppercase_member_suffixes(self):
        member = "Meshes/Actors/Foo.HKX"
        # NIF must be excluded: without suffix.lower(), it becomes "refuse" and leaks through the key filter.
        raw = synthetic_bsa({member: b"synthetic behavior", "Meshes/Foo.NIF": b"excluded mesh"})
        context = self.context({"Packed": {"Foo.bsa": raw, "Foo.esp": PLUGIN}}, ["Foo.esp"])
        args = argparse.Namespace(max_hash_mib=64, max_packed_mib=1)
        model = modops.tm_packed_model(context, args)
        key = layer.container_key(member, modops.ni_key)
        self.assertEqual(key, "MESHES/ACTORS/FOO.HKX")
        self.assertEqual([row["path"] for row in model["entries"]], [key],
                         "CODE DEFECT: materializer packed filter dropped HKX or admitted uppercase NIF")
        entry, = model["entries"]
        self.assertEqual(entry["outcome"], "PACKED_SINGLE")
        self.assertEqual(entry["winner"], {"kind": "archive", "mod": "Packed", "path": "Foo.bsa",
                                          "archive": layer.container_key("Foo.bsa", modops.ni_key)})
        archive = model["archives"][("Packed", "Foo.bsa")]
        self.assertEqual(archive["state"], "LOADED")
        self.assertEqual(archive["members"], 2)
        self.assertEqual(archive["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertLess(args.materialize_hash_budget[0], args.max_hash_mib << 20)
        for field in ("model_qualified", "runtime_ready", "accepted", "authorizes_generation"):
            self.assertIs(model["summary"][field], False)

    def test_materializer_classification_matches_original_spelling(self):
        cases = (("Meshes/Actors/Foo.hkx", "copy"), ("Meshes/Foo.nif", "exclude"),
                 ("Meshes/Foo.xyz", "refuse"), ("Nemesis_Engine/mod/Foo/info.ini", "copy"),
                 ("Pandora_Engine/mod/Foo/info.xml", "copy"), ("Pandora_Engine/mod/Foo/native/patch.dll", "refuse"),
                 ("Pandora_Engine/tool.exe", "refuse"), ("Foo.bsa", "container"),
                 ("Subdir/Foo.bsa", "refuse"), ("Foo.ba2", "refuse"),
                 (TRANSLATION, "exclude"), ("Interface/fonts_x.swf", "exclude"))
        for path, expected in cases:
            with self.subTest(path=path):
                key = layer.container_key(path, modops.ni_key)
                self.assertEqual(key, path.upper())
                # tm_packed_model normalizes the suffix separately before calling tm_classify.
                original = modops.tm_classify(path, Path(path).suffix.lower(), packed_inputs=True)
                canonical = modops.tm_classify(key, Path(key).suffix.lower(), packed_inputs=True)
                self.assertEqual(original[0], expected)
                self.assertEqual(canonical, original, "CODE DEFECT: tm_classify changed classification for an uppercase key")


class PackedFontHardeningTests(PackedFixture):
    CONFIG = "Interface/fontconfig.txt"
    LIBRARY = "Interface/Fonts/MixedCase.swf"

    def setUp(self):
        self.font = modops.toolkit_sibling("font_coverage")
        modops._REPORTS.append(modops.StageReport("packed-font-test"))
        self.addCleanup(modops._REPORTS.pop)

    def inspect_fonts(self, context):
        context["receipt"] = {"modlist_priority": context["doc"]["profile"]["enabled"]}
        selection = {"config": self.CONFIG, "aliases": ["$Test"], "evidence": []}
        raw = self.font.canonical(dict(selection, schema=self.font.SELECTION_SCHEMA))
        loaded = {"selection": selection, "raw": raw, "sha256": hashlib.sha256(raw).hexdigest()}
        resolver = localization.font_packed_resolver(modops, context, loaded, {"packed_interface": localization.PACKED_MODEL_ID})
        return self.font.inspect(modops, context, loaded, resolver)

    def assert_refused(self, record, outcome, providers):
        self.assertIsNone(record["provider"])
        self.assertEqual(record["outcome"], outcome)
        self.assertEqual(record["packed_providers"], providers)
        self.assertLessEqual(len(record["packed_providers"]), 16)
        self.assertTrue(record["reason"])

    def assert_config_not_evaluated(self, state):
        corpus = self.font.Corpus(self.font.SOURCE_KIND, [])
        corpus.add_text("Test")
        result = self.font.evaluate(state, corpus)
        self.assertEqual(result["aliases"][0]["state"], "CONFIG_NOT_EVALUATED")
        self.assertEqual(result["summary"]["aliases_evaluated"], 0)
        self.assertTrue(all(value is False for value in result["acceptance"].values()))

    def test_refused_config_and_library_provenance_is_bounded_sorted_and_repeatable(self):
        for config_refused in (True, False):
            with self.subTest(config=config_refused):
                path = self.CONFIG if config_refused else self.LIBRARY
                config = ('fontlib "' + self.LIBRARY.replace("/", "\\") + '"\nmap "$Test" = "Test" Normal\n').encode()
                mods = {} if config_refused else {"Loose": {self.CONFIG: config}}
                # Archive order and mod id order deliberately disagree; no active plugin can resolve these providers.
                for i in range(18):
                    mods["Provider%02d" % (17 - i)] = {"Arc%02d.bsa" % i: synthetic_bsa({path: b"opaque"})}
                context = self.context(mods, [])
                state = self.inspect_fonts(context)
                record = state["block"]["config"] if config_refused else state["block"]["libraries"][0]
                self.assertEqual(record["resolution" if config_refused else "state"], "PACKED_UNRESOLVED")
                expected = [{"mod": "Provider%02d" % i, "path": "Arc%02d.bsa" % (17 - i)} for i in range(16)]
                self.assert_refused(record, "UNRESOLVED_LOAD_ORDER", expected)
                self.assertEqual(self.inspect_fonts(context)["block"], state["block"])
                if config_refused:
                    self.assert_config_not_evaluated(state)

    def test_size_refusal_and_container_decode_refusal_keep_library_provenance(self):
        large, broken = "Interface/TooBig.swf", self.LIBRARY
        config = ('fontlib "' + large + '"\nfontlib "' + broken + '"\nmap "$Test" = "Test" Normal\n').encode()
        raw = bytearray(synthetic_bsa({large: b"x", broken: b"x"}, 104, compressed=True, embedded=True))
        index = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
        for member in index.members:
            pos = member.offset + 1 + raw[member.offset]
            if member.path.replace("\\", "/") == large:
                struct.pack_into("<I", raw, pos, codec.TABLE_LIMIT + 1)
            else:
                raw[pos + 4:member.offset + member.stored] = b"!" * (member.stored - (pos + 4 - member.offset))
        context = self.context({"Loose": {self.CONFIG: config},
                                "Packed": {"Foo.bsa": bytes(raw), "Foo.esp": PLUGIN}}, ["Foo.esp"])
        state = self.inspect_fonts(context)
        oversized, unreadable = state["block"]["libraries"]
        self.assertEqual(oversized["state"], "TOO_LARGE")
        self.assertEqual(unreadable["state"], "PACKED_UNRESOLVED")
        for record in (oversized, unreadable):
            self.assert_refused(record, "PACKED_SINGLE", [{"mod": "Packed", "path": "Foo.bsa"}])
        self.assertIn("16 MiB", oversized["reason"])
        self.assertIn("ZLIB", unreadable["reason"])
        self.assertEqual(self.inspect_fonts(context)["block"], state["block"])

    def test_packed_config_limit_is_checked_before_stored_or_compressed_extraction(self):
        # Incompressible deterministic bytes exercise the compressed *stored* bound independently of its prefix.
        noisy = b"".join(hashlib.sha256(struct.pack("<I", i)).digest() for i in range(2049))
        cases = ((False, False, b"x" * (self.font.MAX_CONFIG_BYTES + 1), "stored bytes"),
                 (True, False, noisy, "stored bytes"),
                 (True, False, b"x" * (self.font.MAX_CONFIG_BYTES + 1), "decoded-size prefix"),
                 (True, True, b"x" * (self.font.MAX_CONFIG_BYTES + 1), "decoded-size prefix"))
        for compressed, embedded, payload, reason in cases:
            with self.subTest(compressed=compressed, embedded=embedded, reason=reason):
                raw = synthetic_bsa({self.CONFIG: payload}, 104 if compressed else 105, compressed, embedded)
                context = self.context({"Packed": {"Foo.bsa": raw, "Foo.esp": PLUGIN}}, ["Foo.esp"])
                with mock.patch.object(codec, "extract_members", wraps=codec.extract_members) as extraction:
                    state = self.inspect_fonts(context)
                self.assertTrue(extraction.call_args_list, "the real model must still bind the index")
                self.assertTrue(all(not call.args[3] for call in extraction.call_args_list),
                                "oversized config was selected for extraction before its 64 KiB refusal")
                record = state["block"]["config"]
                self.assertEqual((record["resolution"], record["parse"]), ("TOO_LARGE", "TOO_LARGE"))
                self.assert_refused(record, "PACKED_SINGLE", [{"mod": "Packed", "path": "Foo.bsa"}])
                self.assertIn(reason, record["reason"])
                self.assertIn("64 KiB", record["reason"])
                self.assertIn("not extracted", record["reason"])
                self.assert_config_not_evaluated(state)

    def test_packed_config_exact_limit_remains_readable_without_refusal_fields(self):
        text = b'map "$Test" = "Test" Normal\n'
        payload = text + b" " * (self.font.MAX_CONFIG_BYTES - len(text))
        for compressed in (False, True):
            with self.subTest(compressed=compressed):
                raw = synthetic_bsa({self.CONFIG: payload}, 104 if compressed else 105, compressed)
                context = self.context({"Packed": {"Foo.bsa": raw, "Foo.esp": PLUGIN}}, ["Foo.esp"])
                state = self.inspect_fonts(context)
                record = state["block"]["config"]
                self.assertTrue(state["config_ok"])
                self.assertEqual(record["parse"], "SUPPORTED_SUBSET")
                self.assertEqual(record["provider"]["bytes"], self.font.MAX_CONFIG_BYTES)
                self.assertNotIn("packed_providers", record)
                self.assertNotIn("outcome", record)


class PackedMaterializerMessageTests(PackedFixture):
    def model(self, members, active):
        context = self.context({"Packed": {"Foo.bsa": synthetic_bsa(members), "Foo.esp": PLUGIN}}, active)
        args = argparse.Namespace(max_hash_mib=64, max_packed_mib=1)
        return modops.tm_packed_model(context, args), args

    def test_scope_refusal_uses_bound_original_member_spelling_even_when_unresolved(self):
        for path in ("Meshes/Actors/MixedCase.xyz", "Pandora_Engine/mod/Foo/native/Patch.dll", "Pandora_Engine/Tool.exe"):
            for active in (["Foo.esp"], []):
                with self.subTest(path=path, active=active):
                    model, args = self.model({path: b"refused payload"}, active)
                    with mock.patch.object(codec, "_member_bytes", wraps=codec._member_bytes) as decode:
                        with self.assertRaises(modops.ModopsError) as caught:
                            modops.tm_packed_project(model, {"entries": []}, {}, None, args)
                    self.assertEqual(caught.exception.code, "MATERIALIZE_SCOPE_REFUSED")
                    self.assertIn(path, str(caught.exception))
                    self.assertNotIn(layer.container_key(path, modops.ni_key), str(caught.exception))
                    decode.assert_not_called()

    def test_scope_refusal_keeps_full_count_and_twenty_original_spellings(self):
        paths = ["Meshes/Mixed%02d.xyz" % i for i in range(22)]
        model, args = self.model({path: b"refused" for path in paths}, ["Foo.esp"])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_packed_project(model, {"entries": []}, {}, None, args)
        self.assertEqual(caught.exception.code, "MATERIALIZE_SCOPE_REFUSED")
        self.assertIn("22 in-scope", str(caught.exception))
        for path in paths[:20]:
            self.assertIn(path, str(caught.exception))
        for path in paths[20:]:
            self.assertNotIn(path, str(caught.exception))

    def test_refusal_spelling_scan_rejects_changed_digest(self):
        model, args = self.model({"Meshes/Mixed.xyz": b"refused"}, ["Foo.esp"])
        path = model["by_folder"]["Packed"]["path"] / "Foo.bsa"
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_packed_project(model, {"entries": []}, {}, None, args)
        self.assertEqual(caught.exception.code, "MATERIALIZE_SOURCE_CHANGED")

    def test_refusal_spelling_budget_falls_back_after_full_archive_charge(self):
        path = "Meshes/Mixed.xyz"
        members = {path: b"refused"}
        raw = synthetic_bsa(members)
        index = codec.scan_archive(io.BytesIO(raw), len(raw), lambda *_: None)
        # The second allowance covers the header and metadata, but not the additional full-archive read.
        for budget in (0, 36 + index.meta_len):
            with self.subTest(budget=budget):
                model, args = self.model(members, ["Foo.esp"])
                model["hashes"][0] = budget
                with mock.patch.object(modops, "tm_packed_charge", wraps=modops.tm_packed_charge) as charge, \
                        mock.patch.object(codec, "_member_bytes", wraps=codec._member_bytes) as decode:
                    with self.assertRaises(modops.ModopsError) as caught:
                        modops.tm_packed_project(model, {"entries": []}, {}, None, args)
                self.assertEqual(caught.exception.code, "MATERIALIZE_SCOPE_REFUSED")
                self.assertIn(layer.container_key(path, modops.ni_key), str(caught.exception))
                self.assertNotIn(path, str(caught.exception))
                expected = [(36, "refused member index Packed/Foo.bsa")]
                if budget:
                    expected += [(index.meta_len, "Packed/Foo.bsa: archive metadata"),
                                 (len(raw), "Packed/Foo.bsa: archive contents")]
                self.assertEqual([call.args[1:] for call in charge.call_args_list], expected)
                self.assertEqual(model["hashes"][0], 0)
                decode.assert_not_called()


class FontTargetDerivationSignatureTests(unittest.TestCase):
    def test_target_derivation_uses_options_without_an_inline_argument(self):
        intake = modops.toolkit_sibling("artifact_intake")
        options = (None, {"packed_interface": localization.PACKED_MODEL_ID},
                   {"binary_string_tables": True, "string_source_encoding": "utf-8"},
                   {"inline_plugin_text": True, "string_source_encoding": "utf-8"})
        raw = b"$Foo\tTarget\n"
        rows = [{"id": "row", "file": TRANSLATION, "key": "$Foo"}]
        collected = (rows, [{"path": TRANSLATION, "state": "QUEUED"}], {}, [], b"", {})
        for option in options:
            with self.subTest(options=option):
                result = intake.font_target_derivation(modops, None, None, {"binary_files": [], "inline_files": []},
                                                       localization, collected, {TRANSLATION: raw}, option)
                self.assertEqual(result, ({"row": "Target"}, ["Target"]))


if __name__ == "__main__":
    unittest.main()
