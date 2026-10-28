"""AUTO-FONT R1: synthetic private font store, selection and guarded staging."""
import hashlib
import contextlib
import importlib.util
import io
import copy
import json
import os
import pathlib
import shutil
import subprocess
import tarfile
import tempfile
import types
import unittest
import zipfile
from unittest import mock

from mo2fixture import modops
from test_modops_font_route import config_for, library, local_row, policy_with
from test_modops_dedicated import DedicatedFixture

store = modops.toolkit_sibling("font_store")
ap = modops.toolkit_sibling("autopilot")


class FontStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="modops-font-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.storage = self.root / "private-font-store"
        self.storage.mkdir()
        self.patch = mock.patch.object(store, "store_root", side_effect=lambda create=False: self.storage)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        target_patch = mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", None)
        target_patch.start()
        self.addCleanup(target_patch.stop)
        self.raw = library()
        self.config = config_for("Lib A.swf")
        self.row = local_row({"Interface/Lib A.swf": hashlib.sha256(self.raw).hexdigest()},
                             self.config, ident="test-library")
        self.policy = policy_with([self.row])
        self.source = self.root / "original-library"
        (self.source / "Interface").mkdir(parents=True)
        (self.source / "Strings").mkdir()
        (self.source / "Interface" / "Lib A.swf").write_bytes(self.raw)
        (self.source / "Interface" / "fontconfig.txt").write_bytes(self.config)
        (self.source / "Strings" / "other_english.strings").write_bytes(b"owner-other-strings")
        (self.source / "Interface" / "Translate_English.txt").write_bytes(b"owner-other-translation")

    def test_import_only_pinned_font_bytes(self):
        result = store.import_font(self.policy, self.source, "test-library")
        self.assertEqual(result["row"], "test-library")
        self.assertEqual(result["ignored_other_members"], 2)
        archive, receipt = store.stored(self.policy, "test-library")
        self.assertEqual(archive, pathlib.Path(result["archive"]))
        self.assertEqual(receipt["archive_sha256"], result["sha256"])
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()), {"Interface/Lib A.swf", "Interface/fontconfig.txt"})
            self.assertEqual(z.read("Interface/Lib A.swf"), self.raw)
            self.assertEqual(z.read("Interface/fontconfig.txt"), self.config)
        self.assertTrue(store.import_font(self.policy, self.source, "test-library")["already_present"])

    def test_bad_hash_refuses_and_does_not_publish(self):
        (self.source / "Interface" / "Lib A.swf").write_bytes(self.raw + b"\x00")
        with self.assertRaises(modops.ModopsError) as e:
            store.import_font(self.policy, self.source, "test-library")
        self.assertEqual(e.exception.code, "FONT_MEMBER_HASH")
        self.assertFalse((self.storage / "test-library").exists())

    def test_tampered_private_archive_refuses(self):
        store.import_font(self.policy, self.source, "test-library")
        archive = self.storage / "test-library" / store.ARCHIVE
        archive.write_bytes(archive.read_bytes() + b"attack")
        with self.assertRaises(modops.ModopsError) as e:
            store.stored(self.policy, "test-library")
        self.assertEqual(e.exception.code, "FONT_STORE_CHANGED")

    def test_no_choice_defaults_to_admitted_university_row(self):
        original = local_row({"Interface/Lib A.swf": hashlib.sha256(self.raw).hexdigest()},
                             self.config, ident=store.DEFAULT_ROW)
        self.assertFalse((self.storage / store.SELECTION).exists())
        self.assertEqual(store.selected_id(policy_with([original])), "cht-university-base")

    def test_private_store_members_are_not_exported(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("font_store_export", root / "scripts" / "export_public.py")
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        files = {"tools/font_store.py": b"# toolkit source\n"}
        for folder in ("font-store", "local-data/font-store"):
            files[folder + "/test-library/members/Interface/Lib A.swf"] = self.raw
            files[folder + "/test-library/library.zip"] = b"private archive"
            files[folder + "/selection.json"] = b"private choice"
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, raw in files.items():
                member = tarfile.TarInfo(name)
                member.size = len(raw)
                archive.addfile(member, io.BytesIO(raw))
        out = self.root / "export"
        out.mkdir()
        with mock.patch.object(exporter, "git", return_value=stream.getvalue()), \
                mock.patch.object(exporter, "REPLACE", {}):
            written = exporter.build("synthetic", out)
        self.assertEqual(written, ["tools/font_store.py"])
        self.assertEqual(sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()), written)

    def test_unknown_selection_refuses_without_setting(self):
        with self.assertRaises(modops.ModopsError) as e:
            store.select(self.policy, "not-admitted")
        self.assertEqual(e.exception.code, "FONT_SELECTION_UNKNOWN")
        self.assertFalse((self.storage / store.SELECTION).exists())
        self.assertEqual(store.select(self.policy, "test-library"), "test-library")
        self.assertEqual(store.selected_id(self.policy), "test-library")
        (self.storage / store.SELECTION).write_bytes(b'{"schema":"wrong","row":"test-library"}')
        with self.assertRaises(modops.ModopsError) as e:
            store.selected_id(self.policy)
        self.assertEqual(e.exception.code, "FONT_SELECTION_UNKNOWN")

    def test_selection_refuses_dedicated_installer_lease(self):
        target = self.root / "dedicated"
        lock = target / "modops" / "new-installs" / modops.NI_LOCK
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"installer")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)):
            self.refusal("FONT_SELECTION_ACTIVE", store.select, self.policy, "test-library")
        self.assertEqual(lock.read_bytes(), b"installer")
        self.assertFalse((self.storage / store.SELECTION).exists())
        lock.unlink()
        self.assertEqual(store.select(self.policy, "test-library"), "test-library")
        before = (self.storage / store.SELECTION).read_bytes()
        lock.write_bytes(b"installer")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)):
            self.refusal("FONT_SELECTION_ACTIVE", store.select, self.policy, "test-library")
        self.assertEqual((self.storage / store.SELECTION).read_bytes(), before)

    def test_selection_refuses_lease_appearing_before_publication(self):
        target = self.root / "dedicated"
        lock = target / "modops" / "new-installs" / modops.NI_LOCK
        lock.parent.mkdir(parents=True)
        plain = store._plain
        def race(path, **kwargs):
            if pathlib.Path(path) == self.storage / store.SELECTION and list(self.storage.glob(".selection-*")):
                lock.write_bytes(b"racing installer")
            return plain(path, **kwargs)
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), mock.patch.object(store, "_plain", side_effect=race):
            self.refusal("FONT_SELECTION_ACTIVE", store.select, self.policy, "test-library")
        self.assertEqual(lock.read_bytes(), b"racing installer")
        self.assertFalse((self.storage / store.SELECTION).exists())
        self.assertEqual(list(self.storage.iterdir()), [])

    def test_selection_refuses_uninspectable_installer_lease(self):
        target = self.root / "dedicated"
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), mock.patch.object(modops, "ni_lookup", return_value="unknown"):
            self.refusal("FONT_SELECTION_ACTIVE", store.select, self.policy, "test-library")
        self.assertFalse((self.storage / store.SELECTION).exists())

    def test_selection_refuses_relative_dedicated_setting(self):
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", "relative"):
            self.refusal("FONT_SELECTION_ACTIVE", store.select, self.policy, "test-library")
        self.assertFalse((self.storage / store.SELECTION).exists())


    def test_saved_unknown_row_refuses_without_falling_back(self):
        (self.storage / store.SELECTION).write_text(
            json.dumps({"schema": store.SELECTION_SCHEMA, "row": "not-admitted"}), encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            store.selected_id(self.policy)
        self.assertEqual(caught.exception.code, "FONT_SELECTION_UNKNOWN")

    def test_selection_change_stops_before_target_check(self):
        store.select(self.policy, "test-library")
        preflight = object.__new__(ap.DownloadsPreflight)
        preflight.policy = (b"synthetic", self.policy)
        preflight.font_row = "previous-library"
        preflight.tick = lambda: None
        preflight.root_check = mock.Mock(side_effect=AssertionError("target check reached"))
        with self.assertRaises(ap.Stop) as caught:
            preflight.check()
        self.assertEqual(caught.exception.code, "FONT_SELECTION_CHANGED")
        preflight.root_check.assert_not_called()

    def test_archived_import_without_other_content(self):
        src = self.root / "owner-library.zip"
        with zipfile.ZipFile(src, "w") as z:
            z.write(self.source / "Interface" / "Lib A.swf", "pack/Interface/Lib A.swf")
            z.write(self.source / "Interface" / "fontconfig.txt", "pack/Interface/fontconfig.txt")
            z.write(self.source / "Strings" / "other_english.strings", "pack/Strings/other_english.strings")
        result = store.import_font(self.policy, src, "test-library")
        self.assertFalse(result["already_present"])
        self.assertEqual(result["ignored_other_members"], 1)


    def refusal(self, code, fn, *args):
        with self.assertRaises(modops.ModopsError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    def archive_source(self, files=None):
        path = self.root / "source.zip"
        if files is None:
            files = {"Interface/Lib A.swf": self.raw, "Interface/fontconfig.txt": self.config}
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        return path

    def test_unknown_rows_never_import_or_open_store(self):
        for fn, args in ((store.import_font, (self.policy, self.source, "unknown")),
                         (store.stored, (self.policy, "unknown"))):
            with self.subTest(function=fn.__name__):
                self.refusal("FONT_SELECTION_UNKNOWN", fn, *args)
        self.refusal("FONT_STORE_MISSING", store.stored, self.policy, "test-library")
        self.assertEqual(list(self.storage.iterdir()), [])

    def test_local_known_folder_is_required_without_environment_fallback(self):
        self.patch.stop()
        autonomy = modops.toolkit_sibling("autonomy")
        for value in (None, pathlib.Path("relative")):
            with self.subTest(value=value), mock.patch.object(autonomy, "_local_appdata", return_value=value):
                self.refusal("FONT_STORE_UNAVAILABLE", store.store_root)
        with mock.patch.object(autonomy, "_local_appdata", return_value=self.root):
            result = store.store_root(create=True)
            self.assertTrue(result.is_dir())
            self.assertNotIn(pathlib.Path(__file__).resolve().parents[1], result.parents)

    def test_path_and_file_kind_refusals(self):
        for path in (pathlib.Path("relative.zip"), self.root / ".." / "missing.zip",
                     self.root / "missing.zip", self.source / "Interface" / "Lib A.swf" / "nested.zip"):
            with self.subTest(path=path):
                self.refusal("FONT_PATH_UNSAFE", store.import_font, self.policy, path, "test-library")
        self.refusal("FONT_PATH_UNSAFE", store._plain, self.root / "missing-directory")
        self.refusal("FONT_PATH_UNSAFE", store._plain, self.source / "Interface" / "Lib A.swf")
        self.refusal("FONT_PATH_UNSAFE", store.import_font, self.policy,
                     self.source / "Interface" / "..", "test-library")
        self.refusal("FONT_PATH_UNSAFE", store._read_file, self.source, 100)
        alias = self.source / "Interface" / "alias"
        os.link(self.source / "Interface" / "Lib A.swf", alias)
        self.refusal("FONT_PATH_UNSAFE", store.import_font, self.policy, self.source, "test-library")
        alias.unlink()

    def test_metadata_errors_and_reparse_members_fail_closed(self):
        original = pathlib.Path.lstat
        member = self.source / "Interface" / "Lib A.swf"
        def query(path, *args, **kwargs):
            if path == self.source:
                raise PermissionError("synthetic unreadable metadata")
            return original(path, *args, **kwargs)
        with mock.patch.object(pathlib.Path, "lstat", query):
            self.refusal("FONT_PATH_UNSAFE", store.import_font, self.policy, self.source, "test-library")
        def reparse(path, *args, **kwargs):
            found = original(path, *args, **kwargs)
            if path == member:
                return types.SimpleNamespace(st_mode=found.st_mode, st_nlink=found.st_nlink,
                                             st_file_attributes=store.REPARSE)
            return found
        with mock.patch.object(pathlib.Path, "lstat", reparse):
            self.refusal("FONT_PATH_UNSAFE", store.import_font, self.policy, self.source, "test-library")
        self.assertFalse((self.storage / "test-library").exists())

    def test_selection_rejects_malformed_or_oversized_records(self):
        path = self.storage / store.SELECTION
        cases = [b"{", b"[]", b"\xff", b'{"schema":"x","row":"test-library"}',
                 json.dumps({"schema": store.SELECTION_SCHEMA, "row": ["test-library"]}).encode(),
                 json.dumps({"schema": store.SELECTION_SCHEMA, "row": "test-library", "extra": 1}).encode(),
                 b" " * 4097 + json.dumps({"schema": store.SELECTION_SCHEMA, "row": "test-library"}).encode()]
        for raw in cases:
            with self.subTest(raw=raw[:40]):
                path.write_bytes(raw)
                self.refusal("FONT_SELECTION_UNKNOWN", store.selected_id, self.policy)
                self.assertEqual(path.read_bytes(), raw)

    def test_folder_member_set_is_closed(self):
        for suffix in (".swf", ".gfx"):
            other = self.source / "Interface" / ("other" + suffix)
            other.write_bytes(self.raw)
            self.refusal("FONT_MEMBER_INVALID", store.import_font, self.policy, self.source, "test-library")
            other.unlink()
        (self.source / "Interface" / "Lib A.swf").unlink()
        self.refusal("FONT_MEMBER_MISSING", store.import_font, self.policy, self.source, "test-library")
        self.assertFalse((self.storage / "test-library").exists())

    def test_casefolded_source_collision_refuses(self):
        # Model a case-sensitive Windows directory using two names of the same
        # readable file. Enumeration ambiguity must refuse before publication.
        entries = [(str(self.source / "Interface"), [], ["Lib A.swf", "lib a.swf", "fontconfig.txt"])]
        with mock.patch.object(store.os, "walk", return_value=entries):
            self.refusal("FONT_MEMBER_INVALID", store.import_font, self.policy, self.source, "test-library")

    def test_import_limits_prevent_publication(self):
        for constant, value, code in (("MAX_MEMBERS", 1, "FONT_ROW_INVALID"),
                                     ("MAX_SWF", len(self.raw) - 1, "FONT_MEMBER_LIMIT"),
                                     ("MAX_CONFIG", len(self.config) - 1, "FONT_MEMBER_LIMIT"),
                                     ("MAX_SOURCE_ENTRIES", 2, "FONT_MEMBER_LIMIT")):
            with self.subTest(limit=constant), mock.patch.object(store, constant, value):
                self.refusal(code, store.import_font, self.policy, self.source, "test-library")
                self.assertFalse((self.storage / "test-library").exists())

    def test_archive_bounds_layout_and_members_refuse(self):
        source = self.archive_source()
        with mock.patch.object(store, "MAX_ARCHIVE", source.stat().st_size - 1):
            self.refusal("FONT_ARCHIVE_INVALID", store.import_font, self.policy, source, "test-library")
        with mock.patch.object(store, "MAX_SWF", len(self.raw) - 1):
            self.refusal("FONT_MEMBER_LIMIT", store.import_font, self.policy, source, "test-library")
        unsupported = self.root / "source.bin"
        unsupported.write_bytes(source.read_bytes())
        with mock.patch.object(modops, "ensure_seven_zip", side_effect=AssertionError("unsupported source invoked reader")):
            self.refusal("FONT_ARCHIVE_INVALID", store.import_font, self.policy, unsupported, "test-library")
        cases = [
            ({"../bad": b"x"}, "FONT_ARCHIVE_INVALID"),
            ({"Interface/fontconfig.txt": self.config}, "FONT_MEMBER_MISSING"),
            ({"Interface/fontconfig.txt": self.config, "Interface/Lib A.swf": self.raw,
              "other/Interface/Lib A.swf": self.raw}, "FONT_MEMBER_MISSING"),
            ({"Interface/fontconfig.txt": self.config, "Interface/Lib A.swf": self.raw,
              "Interface/unlisted.gfx": b"x"}, "FONT_MEMBER_INVALID"),
        ]
        for files, code in cases:
            with self.subTest(code=code, files=list(files)):
                self.refusal(code, store.import_font, self.policy, self.archive_source(files), "test-library")
        self.assertFalse((self.storage / "test-library").exists())

    def test_corrupt_archive_content_is_not_published(self):
        source = self.archive_source()
        with zipfile.ZipFile(source) as archive:
            info = archive.getinfo("Interface/Lib A.swf")
            offset = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        raw = bytearray(source.read_bytes())
        raw[offset] ^= 1  # keep central-directory identity/CRC, corrupt the body
        source.write_bytes(raw)
        self.refusal("FONT_ARCHIVE_INVALID", store.import_font, self.policy, source, "test-library")
        self.assertFalse((self.storage / "test-library").exists())

    def test_config_and_swf_proofs_are_required_even_for_matching_hashes(self):
        cases = [(b"\xff\xfe\x00", self.raw, "FONT_CONFIG_INVALID"),
                 (config_for("Other.swf"), self.raw, "FONT_CONFIG_INVALID"),
                 (self.config, b"not a SWF", "FONT_SWF_INVALID")]
        for config, swf, code in cases:
            with self.subTest(code=code):
                row = local_row({"Interface/Lib A.swf": hashlib.sha256(swf).hexdigest()}, config)
                (self.source / "Interface" / "Lib A.swf").write_bytes(swf)
                (self.source / "Interface" / "fontconfig.txt").write_bytes(config)
                self.refusal(code, store.import_font, policy_with([row]), self.source, "test-library")
                self.assertFalse((self.storage / "test-library").exists())

    def test_receipt_schema_binding_and_file_metadata_are_checked(self):
        store.import_font(self.policy, self.source, "test-library")
        path = self.storage / "test-library" / store.RECEIPT
        original = path.read_bytes()
        baseline = json.loads(original)
        cases = [b"{", b"[]", b"{}", b"\xff"]
        for key, value in (("schema", "other"), ("row", "other"), ("row_sha256", "0" * 64), ("files", {})):
            changed = dict(baseline)
            changed[key] = value
            cases.append(json.dumps(changed).encode())
        for raw in cases:
            with self.subTest(raw=raw[:80]):
                path.write_bytes(raw)
                self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")
        path.write_bytes(original)
        changed_policy = copy.deepcopy(self.policy)
        changed_policy["acquisition"]["font_swf_allowlist"][0]["label"] = "new reviewed row"
        self.refusal("FONT_STORE_CHANGED", store.stored, changed_policy, "test-library")
        member = self.storage / "test-library" / "members" / "Interface" / "Lib A.swf"
        member.write_bytes(self.raw + b"x")
        self.refusal("FONT_MEMBER_HASH", store.stored, self.policy, "test-library")

    def test_stored_archive_content_is_rechecked_even_with_a_rebound_receipt(self):
        store.import_font(self.policy, self.source, "test-library")
        directory = self.storage / "test-library"
        archive, receipt = directory / store.ARCHIVE, directory / store.RECEIPT
        original = archive.read_bytes()
        manifest = json.loads(receipt.read_bytes())
        valid = {"Interface/Lib A.swf": self.raw, "Interface/fontconfig.txt": self.config}
        variants = [dict(valid, extra=b"x"),
                    {"Interface/fontconfig.txt": self.config},
                    dict(valid, **{"Interface/Lib A.swf": self.raw + b"x"}),
                    {"Interface/Lib A.swf": self.raw, "Interface/other.txt": self.config},
                    dict(valid, **{"Interface/Lib A.swf": b"x" * len(self.raw)})]
        for files in variants:
            with self.subTest(files=list(files)):
                archive.write_bytes(self.archive_source(files).read_bytes())
                manifest["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
                receipt.write_text(json.dumps(manifest), encoding="utf-8")
                self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")
        archive.write_bytes(b"not a ZIP")
        manifest["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(manifest), encoding="utf-8")
        self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")
        archive.write_bytes(original)
        manifest["archive_sha256"] = hashlib.sha256(original).hexdigest()
        receipt.write_text(json.dumps(manifest), encoding="utf-8")
        with mock.patch.object(store, "MAX_ARCHIVE", len(original) - 1):
            self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")

    def test_stored_zip_duplicate_members_and_forged_sizes_refuse(self):
        store.import_font(self.policy, self.source, "test-library")
        directory = self.storage / "test-library"
        archive, receipt = directory / store.ARCHIVE, directory / store.RECEIPT
        manifest = json.loads(receipt.read_bytes())
        raw = bytearray(archive.read_bytes())
        central = raw.index(b"PK\x01\x02")
        raw[central + 24:central + 28] = (len(self.raw) + 1).to_bytes(4, "little")
        archive.write_bytes(raw)
        manifest["archive_sha256"] = hashlib.sha256(raw).hexdigest()
        receipt.write_text(json.dumps(manifest), encoding="utf-8")
        self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Interface/fontconfig.txt", self.config)
                z.writestr("Interface/Lib A.swf", self.raw)
                z.writestr("Interface/Lib A.swf", self.raw)
        manifest["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(manifest), encoding="utf-8")
        self.refusal("FONT_STORE_CHANGED", store.stored, self.policy, "test-library")

    def test_verifier_rejects_an_incomplete_member_map(self):
        self.refusal("FONT_MEMBER_HASH", store._verify, self.row,
                     {"Interface/fontconfig.txt": self.config})

    def test_import_publication_does_not_replace_a_racing_store(self):
        original = store._plain
        destination = self.storage / "test-library"
        visits = 0
        def plain(path, **kwargs):
            nonlocal visits
            if path == destination:
                visits += 1
                if visits == 2:
                    destination.mkdir()
                    (destination / "foreign").write_bytes(b"concurrent import")
            return original(path, **kwargs)
        with mock.patch.object(store, "_plain", side_effect=plain):
            self.refusal("FONT_STORE_CHANGED", store.import_font, self.policy, self.source, "test-library")
        self.assertEqual((destination / "foreign").read_bytes(), b"concurrent import")
        self.assertEqual(list(destination.iterdir()), [destination / "foreign"])

    def test_inspector_refusal_never_admits_a_proposed_row(self):
        directory = self.root / "downloads"
        (directory / "Interface").mkdir(parents=True)
        (directory / "Interface" / "Lib A.swf").write_bytes(self.raw)
        (directory / "Interface" / "fontconfig.txt").write_bytes(self.config)
        self.refusal("FONT_INSPECT_REFUSED", store.inspect, self.policy, directory)
        self.assertFalse((self.storage / "test-library").exists())

    def test_inspect_only_emits_unadmitted_proposal(self):
        path = pathlib.Path(store.inspect(self.policy, self.source))
        proposal = json.loads(path.read_text(encoding="utf-8"))
        self.assertIs(proposal["admitted"], False)
        self.assertIs(proposal["requires_reviewed_policy_commit"], True)
        self.assertFalse((self.storage / proposal["row"]["id"] / "library.zip").exists())


class FontStageTests(DedicatedFixture):
    def setUp(self):
        super().setUp()
        FontStoreTests.setUp(self)
        target_patch = mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.target))
        target_patch.start()
        self.addCleanup(target_patch.stop)
        self.mark()
        self.downloads = self.target / "downloads"
        self.downloads.mkdir()
        self.run = self.root / "run"
        self.lock = self.target / "modops" / "new-installs" / modops.NI_LOCK
        self.archive = pathlib.Path(store.import_font(self.policy, self.source, "test-library")["archive"])
        store.select(self.policy, "test-library")
        self.destination = self.downloads / "modops-font-test-library.zip"
        self.preflight = types.SimpleNamespace(
            target=self.target, downloads=self.downloads, mo2_downloads=self.downloads,
            policy=(b"synthetic", self.policy), snapshot={}, owner_active=mock.Mock(return_value=False),
            before_mutation=mock.Mock(), root_check=mock.Mock())
        self.preflight.font_row = "test-library"
        self.preflight.bound_font_row = lambda: ap.DownloadsPreflight.bound_font_row(self.preflight)
        patch = mock.patch.object(ap.DownloadsPreflight, "inspect", return_value=self.preflight)
        patch.start()
        self.addCleanup(patch.stop)
        self.real_font_gate = modops.toolkit_sibling("autonomy").font_gate_open
        gate = mock.patch.object(modops.toolkit_sibling("autonomy"), "font_gate_open", return_value=True)
        gate.start()
        self.addCleanup(gate.stop)

    def stage(self):
        return store.stage_for_run(str(self.run), str(self.downloads), str(self.target), "trial", "1.7.104")

    def refuses(self, code):
        with self.assertRaises(modops.ModopsError) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, code)
        self.assertFalse(self.destination.exists())
        self.assertFalse(any(p.name.endswith(".tmp") for p in self.downloads.iterdir()))

    def test_closed_font_gate_skips_staging(self):
        with mock.patch.object(modops.toolkit_sibling("autonomy"), "font_gate_open", self.real_font_gate):
            self.assertIsNone(self.stage())
        self.assertEqual(list(self.downloads.iterdir()), [])
        self.assertFalse(self.lock.parent.exists())

    def test_refused_launch_never_stages_even_with_font_gate_open(self):
        for plan, refusal in ((None, {"code": "RUNTIME_INSTANCE_UNPROVEN"}), (None, None), ({}, {"code": "RUNTIME_INSTANCE_UNPROVEN"})):
            with self.subTest(plan=plan, refusal=refusal):
                self.preflight.runtime_plan, self.preflight.runtime_refusal = plan, refusal
                result = store.stage_for_run(self.run, self.downloads, self.target, "trial", "1.7.104", observed_launch=True)
                self.assertIsNone(result)
                self.assertEqual(list(self.downloads.iterdir()), [])
                self.assertFalse(self.lock.parent.exists())

    def test_missing_store_and_unknown_selection_write_nothing(self):
        shutil.rmtree(self.archive.parent)
        self.refuses("FONT_STORE_MISSING")
        (self.storage / store.SELECTION).write_text(
            json.dumps({"schema": store.SELECTION_SCHEMA, "row": "unknown"}), encoding="utf-8")
        with self.assertRaises(ap.Stop) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, "FONT_SELECTION_UNKNOWN")
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.lock.parent.exists())

    def test_staging_refuses_selection_changed_after_preflight(self):
        other = local_row({"Interface/Other.swf": hashlib.sha256(self.raw).hexdigest()},
                          self.config, ident="other-library")
        self.policy["acquisition"]["font_swf_allowlist"].append(other)
        store.select(self.policy, other["id"])
        with self.assertRaises(ap.Stop) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, "FONT_SELECTION_CHANGED")
        self.assertEqual(list(self.downloads.iterdir()), [])
        self.assertFalse(self.lock.parent.exists())

    def test_copy_uses_existing_lease_and_exact_bytes_then_noop(self):
        rename = store.os.rename
        def publish(src, dst):
            with self.assertRaises(FileExistsError):
                with modops.ni_create(self.lock):
                    pass
            rename(src, dst)
        with mock.patch.object(store.os, "rename", side_effect=publish):
            result = self.stage()
        self.assertEqual(result["code"], "FONT_STAGED")
        self.assertFalse(result["already_present"])
        self.assertEqual(self.destination.read_bytes(), self.archive.read_bytes())
        self.assertFalse(self.lock.exists())
        self.assertFalse(self.lock.parent.exists())
        self.assertFalse(self.run.exists())
        before = self.destination.stat().st_mtime_ns
        self.assertEqual(self.stage()["code"], "FONT_STAGE_PRESENT")
        self.assertEqual(self.destination.stat().st_mtime_ns, before)

    def test_existing_or_new_nonempty_lease_folder_is_preserved(self):
        self.lock.parent.mkdir()
        self.stage()
        self.assertTrue(self.lock.parent.is_dir())
        self.destination.unlink()
        self.lock.parent.rmdir()
        rename = store.os.rename
        foreign = self.lock.parent / "foreign"
        def publish(src, dst):
            foreign.write_bytes(b"concurrent")
            rename(src, dst)
        with mock.patch.object(store.os, "rename", side_effect=publish):
            self.stage()
        self.assertEqual(foreign.read_bytes(), b"concurrent")
        self.assertFalse(self.lock.exists())

    def test_changed_created_lease_folder_is_retained(self):
        identify = modops.ni_file_id
        visits = 0
        def file_id(path):
            nonlocal visits
            actual = identify(path)
            if pathlib.Path(path) == self.lock.parent:
                visits += 1
                if visits == 2:
                    return [actual[0], actual[1] + 1]
            return actual
        with mock.patch.object(modops, "ni_file_id", side_effect=file_id):
            with self.assertRaises(modops.ModopsError) as caught:
                self.stage()
        self.assertEqual(caught.exception.code, "FONT_STAGE_ACTIVE")
        self.assertTrue(self.lock.parent.is_dir())
        self.assertEqual(self.destination.read_bytes(), self.archive.read_bytes())

    def test_empty_created_lease_folder_cleanup_error_is_not_suppressed(self):
        rmdir = pathlib.Path.rmdir
        def fail_owned(path):
            if path == self.lock.parent:
                raise OSError("synthetic cleanup failure")
            return rmdir(path)
        with mock.patch.object(pathlib.Path, "rmdir", fail_owned):
            with self.assertRaisesRegex(OSError, "synthetic cleanup failure"):
                self.stage()
        self.assertTrue(self.lock.parent.is_dir())

    def test_unmarked_target_refuses(self):
        self.target.joinpath(*modops.DEDICATED_MARKER).unlink()
        self.refuses("FONT_STAGE_TARGET_INVALID")

    def test_real_instance_cannot_be_selected_as_dedicated(self):
        shutil.copytree(self.target, self.real, dirs_exist_ok=True)
        self.target = self.real
        marker_path = self.real.joinpath(*modops.DEDICATED_MARKER)
        marker_path.unlink()
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.real)), \
                mock.patch.object(modops, "DEFAULT_MO2", str(self.tmp / "different-real")):
            self.mark()
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        marker["real_instance"] = str(self.real)
        marker_path.write_text(json.dumps(marker), encoding="utf-8")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.real)):
            rows = {"U1", "P3", "P4", "P5", "P6", "P8", "P9", "P10"}
            self.assertTrue(modops.dedicated_check(self.real, only=rows - {"P6"})["ok"])
            self.assertEqual(modops.dedicated_check(self.real, only=rows)["failure"]["row"], "P6")
            self.refuses("FONT_STAGE_TARGET_INVALID")

    def test_dedicated_identity_changes_refuse(self):
        path = self.target.joinpath(*modops.DEDICATED_MARKER)
        original = path.read_bytes()
        for field, value in (("root", str(self.real)), ("root_id", ["0", "1"]),
                             ("real_instance", str(self.game)), ("portable_sha256", "0" * 64)):
            with self.subTest(field=field):
                row = json.loads(original)
                row[field] = value
                path.write_text(json.dumps(row), encoding="utf-8")
                self.refuses("FONT_STAGE_TARGET_INVALID")
                path.write_bytes(original)

    def test_active_and_pending_markers_are_never_adopted(self):
        paths = [self.run / ap.RUN_MARKER, self.run / ap.RunOwnership.NAME,
                 self.target.joinpath(*modops.LAUNCH_RESTORE_PENDING), self.lock]
        for path in paths:
            for directory in (False, True):
                with self.subTest(path=path.name, directory=directory):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if directory:
                        path.mkdir()
                    else:
                        path.write_bytes(b"foreign marker")
                    self.refuses("FONT_STAGE_ACTIVE")
                    if directory:
                        self.assertTrue(path.is_dir())
                        path.rmdir()
                    else:
                        self.assertEqual(path.read_bytes(), b"foreign marker")
                        path.unlink()

    def test_downloads_path_and_route_refuse_without_mutation(self):
        outside = self.root / "outside"
        outside.mkdir()
        for selected, configured in ((self.target / "other", self.downloads), (outside, outside)):
            with self.subTest(selected=selected):
                self.preflight.downloads, self.preflight.mo2_downloads = selected, configured
                self.refuses("FONT_STORE_DOWNLOADS_UNSAFE")
        self.preflight.downloads = self.preflight.mo2_downloads = self.downloads
        self.policy["acquisition"]["routes"].remove("owner_supplied")
        self.refuses("FONT_ROUTE_DISABLED")

    def test_conflicting_download_is_never_touched(self):
        self.destination.write_bytes(b"owner download")
        before = self.destination.stat().st_mtime_ns
        with self.assertRaises(modops.ModopsError) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, "FONT_STAGE_CONFLICT")
        self.assertEqual(self.destination.read_bytes(), b"owner download")
        self.assertEqual(self.destination.stat().st_mtime_ns, before)
        self.assertFalse(self.lock.exists())

    def test_conflicting_directory_is_not_removed(self):
        self.destination.mkdir()
        with self.assertRaises(modops.ModopsError) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, "FONT_STAGE_CONFLICT")
        self.assertTrue(self.destination.is_dir())

    def test_racing_download_is_preserved_by_exclusive_rename(self):
        present = store._stage_present
        visits = 0
        def race(path, expected):
            nonlocal visits
            found = present(path, expected)
            visits += 1
            if visits == 2:
                path.write_bytes(b"racing owner download")
            return found
        with mock.patch.object(store, "_stage_present", side_effect=race):
            with self.assertRaises(modops.ModopsError) as caught:
                self.stage()
        self.assertEqual(caught.exception.code, "FONT_STAGE_CONFLICT")
        self.assertEqual(self.destination.read_bytes(), b"racing owner download")
        self.assertFalse(self.lock.exists())
        self.assertEqual(list(self.downloads.iterdir()), [self.destination])

    def test_identical_racing_download_is_a_verified_noop(self):
        present = store._stage_present
        visits = 0
        def race(path, expected):
            nonlocal visits
            found = present(path, expected)
            visits += 1
            if visits == 2:
                path.write_bytes(self.archive.read_bytes())
            return found
        with mock.patch.object(store, "_stage_present", side_effect=race):
            result = self.stage()
        self.assertEqual(result["code"], "FONT_STAGE_PRESENT")
        self.assertTrue(result["already_present"])
        self.assertEqual(self.destination.read_bytes(), self.archive.read_bytes())
        self.assertEqual(list(self.downloads.iterdir()), [self.destination])
        self.assertFalse(self.lock.exists())

    def test_disappearing_publication_conflict_is_not_claimed_as_success(self):
        with mock.patch.object(store.os, "rename", side_effect=FileExistsError("transient competing file")):
            self.refuses("FONT_STAGE_CONFLICT")
        self.assertFalse(self.lock.exists())

    def test_lease_created_after_initial_check_refuses_without_stealing(self):
        def race():
            self.lock.parent.mkdir(exist_ok=True)
            self.lock.write_bytes(b"other installer")
        self.preflight.root_check.side_effect = race
        self.refuses("FONT_STAGE_ACTIVE")
        self.assertEqual(self.lock.read_bytes(), b"other installer")

    def test_store_changed_after_verification_never_publishes(self):
        self.preflight.before_mutation.side_effect = lambda: self.archive.write_bytes(self.archive.read_bytes() + b"x")
        self.refuses("FONT_STORE_CHANGED")
        self.assertFalse(self.lock.exists())

    def test_postpublication_damage_is_reported_and_retained(self):
        rename = store.os.rename
        def damage(src, dst):
            rename(src, dst)
            pathlib.Path(dst).write_bytes(b"post-write damage")
        with mock.patch.object(store.os, "rename", side_effect=damage):
            with self.assertRaises(modops.ModopsError) as caught:
                self.stage()
        self.assertEqual(caught.exception.code, "FONT_STAGE_CONFLICT")
        self.assertEqual(self.destination.read_bytes(), b"post-write damage")
        self.assertFalse(self.lock.exists())

    def test_owner_activity_at_either_boundary_refuses(self):
        for observations in ([True], [False, True]):
            with self.subTest(observations=observations):
                self.preflight.owner_active.side_effect = observations
                with self.assertRaises(ap.Stop) as caught:
                    self.stage()
                self.assertEqual((caught.exception.code, caught.exception.terminal, caught.exception.exit_code),
                                 ("FONT_OWNER_ACTIVE", "DEFER", 4))
                self.assertFalse(self.destination.exists())
                self.assertFalse(self.lock.exists())
                self.assertFalse(self.lock.parent.exists())
                self.assertFalse(any(p.name.endswith(".tmp") for p in self.downloads.iterdir()))

    def test_pending_marker_appearing_before_publication_refuses(self):
        count = 0
        def before():
            nonlocal count
            count += 1
            if count == 2:
                self.pending()
        self.preflight.before_mutation.side_effect = before
        self.refuses("FONT_STAGE_ACTIVE")
        self.assertTrue(modops.launch_restore_pending(self.target))
        self.assertFalse(self.lock.exists())

    def test_foreign_lock_at_publication_is_retained_without_publishing(self):
        for change_identity in (False, True):
            with self.subTest(change_identity=change_identity):
                count = 0
                def before():
                    nonlocal count
                    count += 1
                    if count == 2:
                        if change_identity:
                            replacement = self.lock.with_suffix(".foreign")
                            replacement.write_bytes(self.lock.read_bytes())
                            os.replace(replacement, self.lock)
                        else:
                            self.lock.write_bytes(b"foreign lock")
                self.preflight.before_mutation.side_effect = before
                self.refuses("FONT_STAGE_ACTIVE")
                self.assertTrue(self.lock.is_file())
                if not change_identity:
                    self.assertEqual(self.lock.read_bytes(), b"foreign lock")
                self.lock.unlink()

    def test_non_windows_platform_never_uses_replacing_rename(self):
        with mock.patch.object(store.os, "name", "posix"):
            self.refuses("FONT_STAGE_TARGET_INVALID")


class FontSelectionTests(unittest.TestCase):
    def test_preflight_binds_selection_and_refuses_persisted_unknown_rows(self):
        from test_modops_autopilot import ProtectionFixture, tree
        fonts = FontStoreTests()
        fonts.setUp()
        self.addCleanup(fonts.doCleanups)
        fixture = ProtectionFixture()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.policy["acquisition"]["font_swf_allowlist"] = [fonts.row]
        store.select(fixture.policy, "test-library")
        preflight = fixture.inspect_preflight()
        self.assertEqual(preflight.font_row, "test-library")
        before = (tree(fixture.mo2), tree(fixture.run))
        (fonts.storage / store.SELECTION).write_text(
            json.dumps({"schema": store.SELECTION_SCHEMA, "row": "unadmitted"}), encoding="utf-8")
        for check in (fixture.inspect_preflight, preflight.check):
            with self.subTest(check=check.__name__), self.assertRaises(ap.Stop) as caught:
                check()
            self.assertEqual(caught.exception.code, "FONT_SELECTION_UNKNOWN")
        self.assertEqual((tree(fixture.mo2), tree(fixture.run)), before)

    def test_driver_context_contains_only_the_selected_admitted_row(self):
        from test_modops_font_route import DriverTests
        fixture = DriverTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        second = local_row({"Interface/Other.swf": hashlib.sha256(library()).hexdigest()},
                           config_for("Other.swf"), ident="other-library")
        fixture.policy["acquisition"]["font_swf_allowlist"].append(second)
        fixture.raw = json.dumps(fixture.policy).encode()
        fixture.snapshot["policy_sha256"] = hashlib.sha256(fixture.raw).hexdigest()
        store.select(fixture.policy, second["id"])
        fixture.bound_row = second["id"]
        self.assertEqual(fixture.context(fixture.driver()), {"rows": [second]})
        store.select(fixture.policy, fixture.row["id"])
        with self.assertRaises(ap.Stop) as changed:
            fixture.context(fixture.driver())
        self.assertEqual(changed.exception.code, "FONT_SELECTION_CHANGED")
        path = store.store_root() / store.SELECTION
        path.write_text(json.dumps({"schema": store.SELECTION_SCHEMA, "row": "unknown"}), encoding="utf-8")
        with self.assertRaises(ap.Stop) as caught:
            fixture.context(fixture.driver())
        self.assertEqual(caught.exception.code, "FONT_SELECTION_UNKNOWN")


class FontCommandTests(unittest.TestCase):
    def test_staging_refusal_is_structured_and_stops_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            args = types.SimpleNamespace(run=str(root / "run"), downloads=str(root / "downloads"),
                                         target_mo2=str(root / "dedicated"), trial="trial",
                                         runtime="1.7.104", report=None)
            for error, code, terminal, exit_code in (
                    (modops.ModopsError("FONT_STORE_MISSING", "missing"), "FONT_STORE_MISSING", "HARD_STOP", 1),
                    (ap.Stop("FONT_OWNER_ACTIVE", "DEFER", 4), "FONT_OWNER_ACTIVE", "DEFER", 4),
                    (RuntimeError("synthetic failure"), "AUTOPILOT_STAGE_EXCEPTION", "HARD_STOP", 1)):
                with self.subTest(code=code), mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", args.target_mo2), \
                        mock.patch.object(store, "stage_for_run", side_effect=error), \
                        mock.patch.object(ap, "run_downloads") as run, contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(modops.cmd_autopilot(args), exit_code)
                    self.assertIn(f"{terminal}: {code}; report: not written", out.getvalue())
                    run.assert_not_called()

    def test_staging_preflight_stop_and_defer_match_run_downloads_guidance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            args = types.SimpleNamespace(run=str(root / "run"), downloads=str(root / "downloads"),
                                         target_mo2=str(root / "dedicated"), trial="trial",
                                         runtime="1.7.104", report=None)
            for occupied in (False, True):
                if occupied:
                    pathlib.Path(args.run).mkdir()
                    (pathlib.Path(args.run) / "foreign").write_bytes(b"owned elsewhere")
                for stop in (ap.Stop("STOPPED", "STOPPED", 3), ap.Stop("FONT_OWNER_ACTIVE", "DEFER", 4),
                             ap.Stop("AUTOPILOT_RUN_LOCKED", "DEFER", 4)):
                    with self.subTest(occupied=occupied, code=stop.code):
                        with mock.patch.object(ap, "OwnedSession", side_effect=stop):
                            expected = ap.run_downloads(args.run, args.downloads, args.target_mo2, args.trial, args.runtime)
                        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", args.target_mo2), \
                                mock.patch.object(store, "stage_for_run", side_effect=stop), \
                                mock.patch.object(ap, "run_downloads") as run, contextlib.redirect_stdout(io.StringIO()) as out:
                            self.assertEqual(modops.cmd_autopilot(args), expected["exit"])
                            self.assertIn(expected["next_action"], out.getvalue())
                            self.assertEqual(expected["run_reusable"], not occupied and stop.code != "AUTOPILOT_RUN_LOCKED")
                            run.assert_not_called()
                        if stop.code == "AUTOPILOT_RUN_LOCKED":
                            self.assertIn("another autopilot may be running this run", out.getvalue())
                        else:
                            self.assertIn("Nothing was written", out.getvalue())
                            if stop.code == "STOPPED":
                                self.assertIn("clear the requested STOP", out.getvalue())
                            else:
                                self.assertIn("resolve the refusal (close MO2, the game and tools)", out.getvalue())
                            self.assertIn("use a new empty --run." if occupied else "the same empty --run may be reused.", out.getvalue())

    def test_staging_series_refusal_uses_new_run_guidance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            args = types.SimpleNamespace(run=str(root / "run"), downloads=str(root / "downloads"),
                                         target_mo2=str(root / "dedicated"), trial="trial",
                                         runtime="1.7.104", report=None)
            spent = {key: 0 for key in modops.SERIES_SPENT_KEYS}
            for key, value in spent.items():
                setattr(args, "series_spent_" + key, value)
            stop = ap.Stop("STOPPED", "STOPPED", 3)
            with mock.patch.object(ap, "OwnedSession", side_effect=stop):
                expected = ap.run_downloads(args.run, args.downloads, args.target_mo2, args.trial, args.runtime, series_spent=spent)
            with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", args.target_mo2), \
                    mock.patch.object(store, "stage_for_run", side_effect=stop), \
                    mock.patch.object(ap, "run_downloads") as run, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(modops.cmd_autopilot(args), 3)
                self.assertIn(expected["next_action"], out.getvalue())
                self.assertTrue(expected["run_reusable"])
                self.assertIn("use a new empty --run.", out.getvalue())
                run.assert_not_called()

    def test_staging_refusal_with_report_is_unwritten_and_warned(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            args = types.SimpleNamespace(run=str(root / "run"), downloads=str(root / "downloads"),
                                         target_mo2=str(root / "dedicated"), trial="trial",
                                         runtime="1.7.104", report=str(root / "report.json"))
            with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", args.target_mo2), \
                    mock.patch.object(store, "stage_for_run", side_effect=ap.Stop("STOPPED", "STOPPED", 3)), \
                    mock.patch.object(ap, "run_downloads") as run, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(modops.cmd_autopilot(args), 3)
                self.assertIn("warning: summary NOT_WRITTEN: AUTOPILOT_SUMMARY_UNGUARDED", out.getvalue())
                self.assertFalse(pathlib.Path(args.report).exists())
                run.assert_not_called()

    def test_existing_and_non_dedicated_runs_do_not_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            args = types.SimpleNamespace(run=str(root / "run"), downloads=str(root / "downloads"),
                                         target_mo2=str(root / "target"), trial="trial",
                                         runtime="1.7.104", report=None)
            result = {"terminal": "DEFER", "code": "AUTOPILOT_RUN_EXISTS", "exit": 3}
            for marked in (False, True):
                if marked:
                    pathlib.Path(args.run).mkdir()
                    (pathlib.Path(args.run) / ap.RUN_MARKER).write_bytes(b"marker")
                dedicated = args.target_mo2 if marked else str(root / "different")
                with self.subTest(marked=marked), mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", dedicated), \
                        mock.patch.object(store, "stage_for_run") as stage, \
                        mock.patch.object(ap, "run_downloads", return_value=result), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(modops.cmd_autopilot(args), 3)
                    stage.assert_not_called()


@unittest.skipUnless(os.name == "nt", "the launcher uses the Windows compiler")
class FontPayloadTests(unittest.TestCase):
    def test_built_launcher_does_not_embed_private_font_store(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("font_payload_export", root / "scripts" / "export_public.py")
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        with tempfile.TemporaryDirectory(prefix="modops-font-payload-") as temp:
            base = pathlib.Path(temp)
            snapshot = base / "snapshot"
            for entry in exporter.INCLUDE:
                source = root / entry.rstrip("/")
                dest = snapshot / entry.rstrip("/")
                dest.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__", "bin", "obj"))
                else:
                    shutil.copy2(source, dest)
            sentinels = ["font-store/private/library.zip", "local-data/font-store/private/library.zip"]
            for name in sentinels:
                path = snapshot / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"PRIVATE-FONT-PAYLOAD-SENTINEL")
            output = base / "build"
            environment = dict(os.environ, TEMP=str(base), TMP=str(base), MODOPS_NO_MODEL_CONFIG="1")
            build = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(snapshot / "tools/Launcher/Build-Launcher.ps1"), "-OutDir", str(output)],
                capture_output=True, env=environment, timeout=120)
            self.assertEqual(build.returncode, 0, (build.stdout + build.stderr).decode("utf-8", "replace"))
            exe = str(output / "SkyrimModOps.exe").replace("'", "''")
            command = ("[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false); "
                       "$a = [Reflection.Assembly]::LoadFile('" + exe + "'); "
                       "$s = New-Object IO.StreamReader($a.GetManifestResourceStream('payload.manifest')); "
                       "@{manifest=$s.ReadToEnd(); resources=@($a.GetManifestResourceNames())} | ConvertTo-Json -Compress")
            readback = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                                      capture_output=True, env=environment, timeout=30)
            self.assertEqual(readback.returncode, 0, readback.stderr.decode("utf-8", "replace"))
            payload = json.loads(readback.stdout.decode("utf-8-sig"))
            manifest = dict(line.split("\t") for line in payload["manifest"].splitlines())
            self.assertEqual(manifest["tools/font_store.py"], hashlib.sha256((root / "tools/font_store.py").read_bytes()).hexdigest())
            for name in sentinels:
                self.assertNotIn(name, manifest)
                self.assertNotIn("payload/" + name, payload["resources"])
            self.assertFalse(any("/font-store/" in "/" + name for name in manifest))


if __name__ == "__main__":
    unittest.main()
