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

from mo2fixture import make_mo2, modops

codec = modops.toolkit_sibling("localization_binary")
layer = modops.toolkit_sibling("container_layer")
localization = modops.toolkit_sibling("trial_localization")

INI_KEYS = ("sResourceArchiveList", "sResourceArchiveList2", "sArchiveToLoadInMemoryList")
COMPLETE_INI = ("[Archive]\n" + "".join(key + "=\n" for key in INI_KEYS)).encode("ascii")
TRANSLATION = "Interface/Translations/Foo_english.txt"
PLUGIN = b"TES4" + b"\0" * 20


def synthetic_bsa(members, version=105, compressed=False, embedded=False):
    """Tiny BSA writer: sorted lookup hashes, real folder offsets, and optional embedded paths.

    Compression is v104 zlib only. lookup_hash supplies format identity, not path
    canonicalization: every model key below still goes through modops.ni_key.
    """
    if version not in (104, 105) or (compressed and version != 104):
        raise ValueError("fixture supports stored v104/v105 or zlib v104")
    folders = {}
    for path, data in members.items():
        folder, name = path.replace("/", "\\").rsplit("\\", 1)
        span = struct.pack("<I", len(data)) + zlib.compress(data) if compressed else data
        if embedded:
            raw_name = (folder + "\\" + name).encode("ascii")
            span = bytes([len(raw_name)]) + raw_name + span
        folders.setdefault(folder, []).append((name, span))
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
    for folder, rows in ordered:
        folder_hash = codec.lookup_hash(folder, False)
        # Stored folder offset is its name-block start PLUS the entire file-name-block length.
        if version == 104:
            records += struct.pack("<QII", folder_hash, len(rows), block_at + len(names))
        else:
            records += struct.pack("<QIIII", folder_hash, len(rows), 0, block_at + len(names), 0)
        raw_folder = folder.encode("ascii") + b"\0"
        block = bytearray(bytes([len(raw_folder)]) + raw_folder)
        for name, span in rows:
            block += struct.pack("<QII", codec.lookup_hash(name, True), len(span), data_at + len(payload))
            payload += span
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


if __name__ == "__main__":
    unittest.main()
