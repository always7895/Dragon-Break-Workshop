"""S2: synthetic archives only; never real downloads, credentials, MO2 or saves."""
import argparse
import ast
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import types
import unittest
import zipfile
from unittest import mock

from mo2fixture import modops
from test_modops_packed import synthetic_bsa

s = modops.toolkit_sibling("autonomy_supply")
a = modops.toolkit_sibling("autonomy")
ROOT = Path(__file__).resolve().parents[1]
RAW, POLICY = a.load_policy(ROOT / a.POLICY_PATH)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def row(community="github", digest="a" * 64):
    route = ({"route": "github-release", "repo": "Owner/Repo", "tag": "v1"} if community == "github" else
             {"route": "nexus", "game": "skyrimspecialedition", "mod_id": 42, "file_id": 73})
    return {"source": {"community": community, "retrieval": route, "sha256": digest, "file_id": "73",
                       "hash_trust": "publisher-digest" if community == "github" else "unverified"},
            "rights": dict.fromkeys(("acquire", "modify", "translate", "redistribute"), "unknown")}


def scan_record(**updates):
    return dict(exit_code=0, reason="PASS", root_exited=True, tree_clean=True, post_exit="POST_EXIT_EMPTY",
                signature_before="1.2.3", signature_after="1.2.3", threats=[], stdout_sha256=sha(b""),
                stdout_utf8_valid=True) | updates


def runner(record=None, outer=0):
    return mock.Mock(return_value=(outer, json.dumps(record or scan_record()).encode() + b"\n"))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.q = self.root / "q"
        self.q.mkdir()
        (self.q / s.MARKER).write_bytes(b"owned synthetic quarantine")
        self.path = self.q / "a.zip"
        self.policy = copy.deepcopy(POLICY)
        self.limits = modops.ni_default_limits()
        self.limits.reserve = 0

    def archive(self, members=None):
        with zipfile.ZipFile(self.path, "w") as z:
            for name, data in (members or {"textures/a.dds": b"data"}).items():
                z.writestr(name, data)
        return self.path

    def inspect(self, **kwargs):
        result = s.inspect_archive(self.path, self.policy, limits=self.limits, work=self.work, **kwargs)
        self.assertEqual(list(self.work.iterdir()), [])
        return result

    def deps(self, **updates):
        return {"runner": runner(), "work": self.work, "limits": self.limits,
                "identify": mock.Mock(return_value={"matches": [{"mod_id": 42, "file_id": 73, "archive": "a.zip"}]})} | updates


class RightsTests(Fixture):
    def test_routes_and_missing_fields(self):
        for community in ("github", "nexus"):
            result = s.rights(row(community), None, self.policy)
            self.assertEqual((result["acquire"], result["install_personal"]), ("ALLOW", "ALLOW"))
            self.assertEqual(result["modify_translate_private"], "UNKNOWN")
            self.assertEqual(result["redistribute"], "EXCLUDE")
        for value in ({}, None, [], {"source": None}, row("other")):
            self.assertEqual(s.rights(value, None, self.policy)["acquire"], "EXCLUDE")
        for route in ("manual", "https", "nexus", None):
            r = row()
            r["source"]["retrieval"] = {"route": route}
            out = s.rights(r, None, self.policy)
            self.assertIn("SOURCE_ROUTE_MISMATCH", out["evidence"])
        for trust, digest in (("owner-verified", "a" * 64), ("publisher-digest", "unknown"), (None, None)):
            r = row(digest=digest)
            r["source"]["hash_trust"] = trust
            self.assertIn("GITHUB_DIGEST_ABSENT", s.rights(r, None, self.policy)["evidence"])
        for routes, community, allowed in ((["nexus_present"], "github", False), (["github_digest"], "nexus", False),
                                           (["nexus_premium"], "nexus", True)):
            self.policy["acquisition"]["routes"] = routes
            self.assertEqual(s.rights(row(community), None, self.policy)["acquire"] == "ALLOW", allowed)
        r = row()
        r["source"]["community"] = "other"
        r["source"]["retrieval"] = {"route": "https"}
        self.assertIn("ROUTE_NOT_ALLOWED", s.rights(r, None, self.policy)["evidence"])

    def test_catalogue_only_restricts_and_bare_allowlists_never_grant(self):
        self.policy["rights"]["github_allowlist"] = ["OWNER/REPO"]
        self.policy["rights"]["nexus_allowlist"] = [{"mod_id": 42}]
        for community in ("github", "nexus"):
            for name in ("acquire", "modify", "translate", "redistribute"):
                for value in ("restricted", "allowed"):
                    r = row(community)
                    r["rights"][name] = value
                    out = s.rights(r, None, self.policy)
                    self.assertEqual(out["modify_translate_private"], "UNKNOWN")
                    self.assertEqual(out["redistribute"], "EXCLUDE")
                    self.assertEqual(out["acquire"], "EXCLUDE" if name == "acquire" and value == "restricted" else "ALLOW")
                    if value == "restricted" and name in ("modify", "translate"):
                        self.assertTrue(any("Catalogue " + name in note for note in out["notes"]))
        research = {"repo": "owner/repo", "tag": "v1", "commit_sha": "b" * 40, "blob_sha": "c" * 40,
                    "detected_license": {"spdx_id": "MIT"}}
        out = s.rights(row(), research, self.policy)
        self.assertEqual(out["modify_translate_private"], "UNKNOWN")
        self.assertTrue(any("SPDX MIT at tag " + "b" * 12 in note and "not verified" in note for note in out["notes"]))
        research["tag"] = "wrong"
        self.assertFalse(any("SPDX" in n for n in s.rights(row(), research, self.policy)["notes"]))


class IdentityTests(Fixture):
    def test_every_outcome_and_size_units(self):
        self.archive()
        good = {"mod_id": "42", "file_id": "73", "archive": "a.zip", "fileSize": 999}
        for hits, status in (([], "NOT_FOUND"), ([good], "IDENTIFIED"), ([good, good], "AMBIGUOUS"),
                             ([good | {"file_id": 74}], "MISMATCH"), ([good | {"mod_id": None}], "AMBIGUOUS"),
                             ([good, {}], "AMBIGUOUS"), ([good | {"mod_id": True}], "AMBIGUOUS")):
            identify = mock.Mock(return_value={"matches": hits})
            out = s.nexus_identify(self.path, {"mod_id": 42, "file_id": 73}, identify, max_bytes=10000)
            self.assertEqual(out["status"], status)
            self.assertEqual(out["verdict"], "PASS" if status == "IDENTIFIED" else "EXCLUDE")
            self.assertEqual(out["sha256"], sha(self.path.read_bytes()))
            identify.assert_called_once_with(md5=hashlib.md5(self.path.read_bytes(), usedforsecurity=False).hexdigest())
            self.assertEqual(out["integrity"], s.INTEGRITY)
        self.assertIsNone(s.NEXUS_FILE_SIZE_UNIT)
        for size, expected in ((999, "MISMATCH"), (str(self.path.stat().st_size), "IDENTIFIED"), (False, "MISMATCH")):
            out = s.nexus_identify(self.path, {"mod_id": 42, "file_id": 73},
                lambda md5: {"matches": [good | {"fileSize": size}]}, max_bytes=10000, file_size_unit="bytes")
            self.assertEqual(out["status"], expected)
            self.assertEqual(out["fileSize"], size)
        for identify in (mock.Mock(side_effect=RuntimeError("private")), mock.Mock(return_value={}), mock.Mock(return_value={"matches": [1]})):
            out = s.nexus_identify(self.path, {"mod_id": 42, "file_id": 73}, identify, max_bytes=10000)
            self.assertEqual(out["status"], "LOOKUP_FAILED")
            self.assertNotIn("private", json.dumps(out))
        identify = mock.Mock()
        out = s.nexus_identify(self.path, {}, identify, max_bytes=1)
        self.assertEqual(out["reasons"], ["ARCHIVE_TOO_LARGE"])
        identify.assert_not_called()

    def test_normalized_nexus_match_is_additive(self):
        nexus = modops.toolkit_sibling("nexus_mcp")
        with mock.patch.object(modops, "nexus_query", return_value={"fileHash": [
                {"gameId": modops.NEXUS_GAME_ID, "fileName": "a.zip", "fileSize": 123, "modFile": {"modId": 42, "fileId": 73}}]}):
            result = nexus.identify_archive({"md5": "a" * 32})
        self.assertEqual(result["matches"][0]["fileSize"], 123)
        self.assertEqual(result["matches"][0]["file_id"], 73)


class ArchiveTests(Fixture):
    def test_member_rules_directories_ascii_and_sample(self):
        self.archive({"textures/": b"", "textures/a.DDS": b"a", "deep/FOMOD/info.XML": b"<info/>"})
        out = self.inspect()
        self.assertEqual(out["verdict"], "PASS")
        self.assertEqual(out["members"], 2)
        for name, reason in (("a.dll", "CODE_CONTENT"), ("a.pex", "CODE_CONTENT"), ("a.swf", "CODE_CONTENT"), ("a.gfx", "CODE_CONTENT"),
                             ("a.xml", "XML_LOCATION"), ("x/fomod/x.cs", "FOMOD_SCRIPT"), ("fomod/script.cs", "FOMOD_SCRIPT"),
                             ("a.zip", "NESTED_ARCHIVE"), ("a.7z", "NESTED_ARCHIVE"), ("a.rar", "NESTED_ARCHIVE"),
                             ("a.ba2", "BA2_UNINSPECTABLE"), ("readme", "EXTENSION_NOT_ALLOWED"),
                             (".gitkeep", "EXTENSION_NOT_ALLOWED"), ("a.hKx", "EXTENSION_NOT_ALLOWED")):
            with self.subTest(name=name):
                self.archive({name: b"x"})
                self.assertIn(reason, self.inspect()["reasons"])
        self.archive({f"a{i}.dll": b"x" for i in range(25)})
        self.assertEqual(len(self.inspect()["sample"]), 20)

    def test_zip_disguised_archive_headers_are_bounded_and_never_extracted(self):
        raw = synthetic_bsa({"scripts/evil.pex": b"x"})
        for name, data in (("x.dds", raw), ("x.PNG", b"BTDX" + b"x" * 10000),
                           ("fomod/info.xml", raw)):
            with self.subTest(name=name):
                self.archive({name: data})
                reads = []
                real = zipfile.ZipExtFile.read
                def read(stream, n=-1):
                    reads.append(n)
                    return real(stream, n)
                with mock.patch.object(zipfile.ZipExtFile, "read", read), \
                        mock.patch.object(s, "_extract_member", side_effect=AssertionError("no extraction")):
                    out = self.inspect()
                self.assertEqual(out["verdict"], "EXCLUDE")
                self.assertEqual(out["reasons"], ["DISGUISED_ARCHIVE"])
                self.assertEqual(reads, [4])
        for data in (b"", b"BSA", b"BTD", b"dataBSA\0", b"dataBTDX"):
            self.archive({"x.dds": data})
            self.assertEqual(self.inspect()["verdict"], "PASS")
        for name, reason in (("x.bsa", "BSA_UNINSPECTABLE"), ("x.BA2", "BA2_UNINSPECTABLE")):
            self.archive({name: b"BTDX"})
            self.assertEqual(self.inspect()["reasons"], [reason])
        self.archive({"fomod/ModuleConfig.xml": raw})
        self.assertEqual(self.inspect()["reasons"], ["DISGUISED_ARCHIVE"])

    def test_code_allowlist_cannot_pass_and_matches_strictly(self):
        self.archive({"x.dll": b"x", "x.zip": b"x"})
        for community, identity in (("github", "OWNER/repo"), ("nexus", "mod:42")):
            self.policy["acquisition"]["native_code_allowlist"] = [{"source": community, "id": identity}]
            out = self.inspect(row=row(community))
            self.assertEqual(out["verdict"], "EXCLUDE")
            self.assertIn("CODE_REVIEW_REQUIRED", out["reasons"])
            self.assertIn("NESTED_ARCHIVE", out["reasons"])
        for identity in ("42", "mod:042", "mod:43"):
            self.policy["acquisition"]["native_code_allowlist"] = [{"source": "nexus", "id": identity}]
            self.assertIn("CODE_CONTENT", self.inspect(row=row("nexus"))["reasons"])

    def test_limits_and_zip_installer_equivalence(self):
        for names in (("../a.dds",), ("a.dds", "A.dds"), ("a.dds", "a.dds/b.dds"), ("CON.dds",), ("a:ads.dds",)):
            self.archive(dict.fromkeys(names, b"x"))
            dest = self.root / "dest"
            dest.mkdir(exist_ok=True)
            with self.assertRaises(modops.ModopsError) as caught:
                modops.ni_extract_zip(self.path, dest, self.limits, "archive", self.work)
            self.assertEqual(self.inspect()["reasons"], [caught.exception.code])
        for attrs in ((stat.S_IFLNK | 0o777) << 16, 0x400, (stat.S_IFCHR | 0o600) << 16):
            with zipfile.ZipFile(self.path, "w") as z:
                info = zipfile.ZipInfo("x.dds")
                info.external_attr = attrs
                z.writestr(info, b"x")
            with self.assertRaises(modops.ModopsError) as caught:
                modops.ni_extract_zip(self.path, dest, self.limits, "archive", self.work)
            self.assertEqual(self.inspect()["reasons"], [caught.exception.code])
        self.archive()
        raw = bytearray(self.path.read_bytes())
        raw[6] |= 1
        raw[raw.index(b"PK\x01\x02") + 8] |= 1
        self.path.write_bytes(raw)
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_extract_zip(self.path, dest, self.limits, "archive", self.work)
        self.assertEqual(self.inspect()["reasons"], [caught.exception.code])
        for field, value in (("max_files", 0), ("max_bytes", 0), ("max_ratio", 0)):
            self.archive()
            old = getattr(self.limits, field)
            setattr(self.limits, field, value)
            self.assertEqual(self.inspect()["reasons"], ["INSTALL_ARCHIVE_LIMIT"])
            setattr(self.limits, field, old)
        self.archive()
        self.limits.reserve = 1 << 60
        with mock.patch.object(modops.shutil, "disk_usage", side_effect=AssertionError("listing must not check disk")):
            self.assertEqual(self.inspect()["verdict"], "PASS")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_extract_zip(self.path, dest, self.limits, "archive", self.work)
        self.assertEqual(caught.exception.code, "INSTALL_DISK_SPACE")

    def test_fomod_every_destination_namespace_fallback_and_ambiguity(self):
        for xml, reason in (
            (b'<config><file source="a.png" destination="Scripts/x.pex"/></config>', "FOMOD_DESTINATION"),
            (b'<config><file source="a.png" destination="b.dds"/></config>', "FOMOD_DESTINATION"),
            (b'<config><file source="a.png" destination="../x.dds"/></config>', "FOMOD_DESTINATION"),
            (b'<config><folder source="textures" destination="../x"/></config>', "FOMOD_DESTINATION"),
            (b'<config><file source="a.pex" destination=""/></config>', "FOMOD_DESTINATION"),
            (b'<config><file source="a.pex"/></config>', "FOMOD_DESTINATION"),
            (b'<config xmlns="urn:test"><file source="a.png" destination="x.dds"/></config>', "FOMOD_DESTINATION"),
            (b'<config xmlns="urn:test"><folder source="textures" destination="textures"/></config>', "FOMOD_DESTINATION"),
            (b'<!DOCTYPE config><config/>', "INSTALL_FOMOD_INVALID"),
            (b'broken', "INSTALL_FOMOD_INVALID")):
            self.archive({"fomod/ModuleConfig.xml": xml, "a.png": b"x"})
            self.assertIn(reason, self.inspect()["reasons"])
        self.archive({"fomod/ModuleConfig.xml": b'<config><file source="a.png"/><folder source="textures"/></config>', "a.png": b"x"})
        self.assertEqual(self.inspect()["verdict"], "PASS")
        self.archive({"fomod/ModuleConfig.xml": b"<config/>", "deep/FOMOD/moduleconfig.XML": b"<config/>"})
        self.assertIn("FOMOD_AMBIGUOUS", self.inspect()["reasons"])
        self.archive({"fomod/ModuleConfig.xml": b" " * (modops.NI_XML_LIMIT + 1)})
        self.assertEqual(self.inspect()["reasons"], ["INSTALL_FOMOD_INVALID"])

    def test_fomod_disguised_bsa_reproduction_and_inspected_source_binding(self):
        self.archive({"payload.dds": synthetic_bsa({"scripts/evil.pex": b"x"}), "Evil.esp": b"TES4 synthetic plugin",
                      "fomod/ModuleConfig.xml": b'<config><requiredInstallFiles><file source="payload.dds" '
                                                b'destination="Evil.bsa"/></requiredInstallFiles></config>'})
        out = self.inspect()
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertEqual(out["reasons"], ["FOMOD_DESTINATION", "DISGUISED_ARCHIVE"])
        self.assertEqual(out["bsa"], [])
        out = s.gate(row(digest=sha(self.path.read_bytes())), self.path, None, (RAW, POLICY), deps=self.deps())
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertIn("FOMOD_DESTINATION", out["reasons"])
        data = synthetic_bsa({"textures/a.dds": b"x"})
        for prefix in ("", "Wrapped/"):
            for destination in (' destination="Renamed.BSA"', ' destination=""', ""):
                with self.subTest(prefix=prefix, destination=destination):
                    self.archive({prefix + "Data.bsa": data, prefix + "fomod/ModuleConfig.xml":
                                  ('<config><file source="data.BSA"' + destination + '/></config>').encode()})
                    self.assertEqual(self.inspect()["verdict"], "PASS")
        for members in ({}, {"data.bsa": b"broken"}, {"other/data.bsa": data}, {"data.bsa/": b""}):
            with self.subTest(members=list(members)):
                self.archive(members | {"fomod/ModuleConfig.xml":
                                        b'<config><file source="data.bsa" destination="Loaded.bsa"/></config>'})
                self.assertIn("FOMOD_DESTINATION", self.inspect()["reasons"])
        for destination in (' destination="renamed.PNG"', ' destination=""', ""):
            self.archive({"a.png": b"x", "fomod/ModuleConfig.xml":
                          ('<config><file source="a.png"' + destination + '/></config>').encode()})
            self.assertEqual(self.inspect()["verdict"], "PASS")

    def test_bsa_data_code_nested_corrupt_and_budget(self):
        for name, reason in (("textures/a.dds", None), ("scripts/a.pex", "CODE_CONTENT"),
                             ("data/inner.bsa", "NESTED_ARCHIVE"), ("data/inner.ba2", "NESTED_ARCHIVE")):
            raw = synthetic_bsa({name: b"x"})
            self.archive({"data.bsa": raw})
            out = self.inspect()
            self.assertEqual(out["bsa"], [{"name": "data.bsa", "files": 1, "sha256": sha(raw)}])
            self.assertEqual(out["reasons"], [] if reason is None else [reason])
        self.archive({"data.bsa": b"broken"})
        self.assertEqual(self.inspect()["reasons"], ["BSA_UNINSPECTABLE"])
        self.archive({f"data{i}.bsa": b"x" for i in range(65)})
        self.assertEqual(self.inspect()["reasons"], ["INSTALL_ARCHIVE_LIMIT"])
        raw = synthetic_bsa({"textures/a.dds": b"x"})
        self.archive({"data.bsa": raw})
        def reader(stream, size, charge, expected_sha256):
            self.assertEqual(expected_sha256, sha(raw))
            charge((96 << 20) + 1, "archive metadata")
        self.assertEqual(self.inspect(bsa_reader=reader)["reasons"], ["INSTALL_ARCHIVE_LIMIT"])
        self.limits.max_files = 1
        self.assertEqual(self.inspect()["reasons"], ["INSTALL_ARCHIVE_LIMIT"])

    def test_7z_listing_and_exact_single_member_extraction(self):
        self.path = self.q / "a.7z"
        self.path.write_bytes(b"synthetic 7z header placeholder")
        xml = b'<config><file source="a.png" destination="a.png"/></config>'
        listing = ("--\nPath = a.7z\nType = 7z\n----------\nPath = fomod/ModuleConfig.xml\nSize = " + str(len(xml)) +
                   "\nAttributes = A\n\nPath = a.png\nSize = 1\nAttributes = A\n\n").encode()
        def native(argv, timeout, work):
            self.assertEqual(timeout, self.limits.deadline)
            if argv[1] == "l":
                return 0, listing
            for flag in ("-y", "-bd", "-sccUTF-8", "-sns-", "-snl-", "-spd", "-t7z"):
                self.assertIn(flag, argv)
            self.assertEqual(argv[-3:], ["--", str(self.path), "fomod/ModuleConfig.xml"])
            dest = Path(next(v[2:] for v in argv if v.startswith("-o")))
            (dest / "fomod").mkdir()
            (dest / "fomod/ModuleConfig.xml").write_bytes(xml)
            return 0, b""
        with mock.patch.object(modops, "ensure_seven_zip", return_value="7z.exe"), mock.patch.object(modops, "newinstall_native", side_effect=native) as call:
            self.assertEqual(self.inspect()["verdict"], "PASS")
            self.assertEqual(call.call_count, 2)
        for defect in ("extra-file", "extra-dir", "wrong-size", "wrong-path"):
            def bad(argv, timeout, work):
                result = native(argv, timeout, work)
                if argv[1] == "x":
                    dest = Path(next(v[2:] for v in argv if v.startswith("-o")))
                    if defect == "extra-dir":
                        (dest / "extra").mkdir()
                    elif defect == "wrong-size":
                        (dest / "fomod/ModuleConfig.xml").write_bytes(b"x")
                    elif defect == "wrong-path":
                        (dest / "fomod/ModuleConfig.xml").rename(dest / "other.xml")
                    else:
                        (dest / "extra.dds").write_bytes(b"x")
                return result
            with mock.patch.object(modops, "ensure_seven_zip", return_value="7z.exe"), mock.patch.object(modops, "newinstall_native", side_effect=bad):
                self.assertEqual(self.inspect()["reasons"], ["INSTALL_ARCHIVE_UNSAFE"])
        # A separately injected lister still goes through limits/layout and extension rules.
        self.assertEqual(self.inspect(lister=lambda *args: ("7z", [(('scripts', 'x.pex'), 1)]))["reasons"], ["CODE_CONTENT"])

    def test_7z_magic_checks_only_already_extracted_members(self):
        self.path = self.q / "a.7z"
        self.path.write_bytes(b"synthetic 7z header placeholder")
        for magic in (b"BSA\0", b"BTDX"):
            content = magic + b"disguised config"
            entries = [(('fomod', 'ModuleConfig.xml'), len(content)), (('payload.dds',), 100)]
            def native(argv, timeout, work):
                self.assertEqual(argv[-1], "fomod/ModuleConfig.xml")
                dest = Path(next(v[2:] for v in argv if v.startswith("-o")))
                (dest / "fomod").mkdir()
                (dest / "fomod/ModuleConfig.xml").write_bytes(content)
                return 0, b""
            with mock.patch.object(modops, "ensure_seven_zip", return_value="7z.exe"), \
                    mock.patch.object(modops, "newinstall_native", side_effect=native) as call:
                out = self.inspect(lister=lambda *args: ("7z", entries))
            self.assertEqual(out["reasons"], ["DISGUISED_ARCHIVE"])
            self.assertEqual(call.call_count, 1)
        with mock.patch.object(s, "_extract_member", side_effect=AssertionError("no extra extraction")) as extract:
            out = self.inspect(lister=lambda *args: ("7z", [(('payload.dds',), 100)]))
        self.assertEqual(out["verdict"], "PASS")
        extract.assert_not_called()

    def test_error_mapping_and_default_limits_match_parser(self):
        self.archive()
        for error, reason in ((modops.ModopsError("INSTALL_ARCHIVE_UNSAFE", "bad"), "INSTALL_ARCHIVE_UNSAFE"),
                              (PermissionError(), "QUARANTINE_UNREADABLE"), (RuntimeError(), "INTERNAL_ERROR")):
            self.assertEqual(self.inspect(lister=mock.Mock(side_effect=error))["reasons"], [reason])
        text = Path(modops.__file__).read_text("utf-8")
        parser = text.split('sub.add_parser("install-new-modlist"', 1)[1].split('sub.add_parser("audit-new-trial"', 1)[0]
        defaults = {}
        for line in parser.splitlines():
            if "type=int, default=" in line:
                node = ast.parse(line.strip()).body[0].value
                defaults[node.args[0].value[2:].replace("-", "_")] = next(k.value.value for k in node.keywords if k.arg == "default")
        self.assertEqual(vars(modops.ni_default_limits()), vars(modops._NiLimits(argparse.Namespace(**defaults))))


class DefenderTests(Fixture):
    def test_mapping_table_including_outer_exit_and_utf8(self):
        self.archive()
        cases = [({}, "CLEAN"), ({"stdout_utf8_valid": False, "stdout_sha256": None, "reason": "STDOUT_INVALID_UTF8"}, "CLEAN"),
                 ({"exit_code": 2, "reason": "NONZERO_EXIT", "threats": ["SyntheticThreat"]}, "THREAT"),
                 ({"exit_code": 2, "reason": "NONZERO_EXIT"}, "NOT_PERFORMED"),
                 ({"exit_code": 2, "reason": "STDOUT_INVALID_UTF8", "threats": ["SyntheticThreat"]}, "NOT_PERFORMED"),
                 ({"exit_code": 5, "reason": "NONZERO_EXIT"}, "NOT_PERFORMED"),
                 ({"root_exited": False}, "NOT_PERFORMED"), ({"tree_clean": False}, "NOT_PERFORMED"),
                 ({"post_exit": "POST_EXIT_ACTIVE"}, "NOT_PERFORMED"), ({"signature_before": None}, "NOT_PERFORMED"),
                 ({"signature_after": "different"}, "NOT_PERFORMED"), ({"signature_after": None}, "NOT_PERFORMED"),
                 ({"reason": "STDERR_INVALID_UTF8"}, "NOT_PERFORMED"), ({"reason": "DEADLINE_EXCEEDED"}, "NOT_PERFORMED"),
                 ({"reason": "STDOUT_LIMIT"}, "NOT_PERFORMED"), ({"root_exited": 1}, "NOT_PERFORMED")]
        for updates, expected in cases:
            with self.subTest(updates=updates):
                invoke = runner(scan_record(**updates), outer=9)
                result = s.defender_scan(self.path, runner=invoke)
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["verdict"], "PASS" if expected == "CLEAN" else "EXCLUDE")
                self.assertEqual(result["sha256"], sha(self.path.read_bytes()))
                argv = invoke.call_args.args[0]
                self.assertTrue(Path(argv[0]).is_absolute())
                self.assertTrue(Path(argv[-1]).is_absolute())
                self.assertEqual(invoke.call_args.kwargs["timeout"], 960)
                self.assertNotIn(str(self.path), json.dumps(result))
                self.assertTrue(self.path.exists())
        for raw in (b"not JSON", b"{}", b"{}\n{}\n", b"\n" + json.dumps(scan_record()).encode(), b"\xff", b"x" * (s.OUTPUT_LIMIT + 1)):
            self.assertEqual(s.defender_scan(self.path, runner=mock.Mock(return_value=(0, raw)))["status"], "NOT_PERFORMED")
        self.assertEqual(s.defender_scan(self.path, runner=mock.Mock(side_effect=subprocess.TimeoutExpired("scan", 900)))["status"], "NOT_PERFORMED")
        self.assertEqual(s.defender_scan(self.path, runner=mock.Mock(side_effect=FileNotFoundError()))["status"], "NOT_PERFORMED")

    def test_deletion_requires_explicit_quarantine_and_keeps_evidence(self):
        self.archive()
        invoke = runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["SyntheticThreat"]))
        original = self.path.read_bytes()
        s.defender_scan(self.path, runner=invoke)
        self.assertEqual(self.path.read_bytes(), original)
        (self.q / s.MARKER).unlink()
        out = s.defender_scan(self.path, runner=invoke, delete_on_threat=True)
        self.assertFalse(out["deleted"])
        self.assertTrue(self.path.exists())
        (self.q / s.MARKER).write_bytes(b"marker")
        out = s.defender_scan(self.path, runner=invoke, delete_on_threat=True)
        self.assertFalse(self.path.exists())
        self.assertTrue(out["deleted"])
        self.assertEqual(out["sha256"], sha(original))
        self.assertEqual(out["threats"], ["SyntheticThreat"])
        self.assertEqual(out["stdout_sha256"], sha(b""))

    @unittest.skipUnless(os.name == "nt", "PowerShell 5.1 parser on Windows")
    def test_shipped_script_bom_parser_and_bundle(self):
        path = ROOT / "scripts/development/Defender-Scan.ps1"
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(b"Invoke-Expression", raw)
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        code = "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($args[0],[ref]$t,[ref]$e); if($e.Count){exit 1}"
        # -Command trailing arguments are expressions in PS 5.1; quote the literal here (test-controlled path).
        code = code.replace("$args[0]", "'" + str(path).replace("'", "''") + "'")
        proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        build = (ROOT / "tools/Launcher/Build-Launcher.ps1").read_text("utf-8-sig")
        for name in ("tools/autonomy_supply.py", "scripts/development/Defender-Scan.ps1"):
            self.assertEqual(build.count("'" + name + "'"), 2)

    @unittest.skipUnless(os.name == "nt" and (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Windows Defender/MpCmdRun.exe").is_file(),
                         "Defender executable is not present")
    def test_windows_benign_smoke(self):
        path = self.root / "benign.txt"
        path.write_bytes(b"Skyrim-ModOps synthetic benign Defender smoke fixture\n")
        result = s.defender_scan(path)
        self.assertIn(result["status"], ("CLEAN", "NOT_PERFORMED"))
        self.assertTrue(path.exists())


class GateTests(Fixture):
    def test_order_binding_and_rights_scope(self):
        self.archive()
        before = self.path.read_bytes()
        for community in ("github", "nexus"):
            seen = []
            r = row(community, sha(before))
            out = s.gate(r, self.path, None, (RAW, POLICY), deps=self.deps(stage_hook=lambda stage, path: seen.append(stage)))
            self.assertEqual(out["verdict"], "PASS", out)
            self.assertEqual(seen, ["rights", "route", "hash"] + (["identity"] if community == "nexus" else []) + ["scan", "inspection"])
            self.assertEqual(out["facts"]["rights"]["modify_translate_private"], "UNKNOWN")
            self.assertEqual(out["facts"]["rights"]["redistribute"], "EXCLUDE")
            self.assertEqual(out["facts"]["sha256"], sha(before))
            self.assertEqual(out["review_kind"], "automated-policy")
            self.assertEqual(out["policy_sha256"], sha(RAW))
            self.assertEqual(r, row(community, sha(before)))
        self.assertEqual(self.path.read_bytes(), before)

    def test_malformed_policy_is_internal_error_before_any_stage(self):
        self.archive()
        for policy in ({}, None, ({}, {}), {"caps": {"download_bytes": "bad"}}):
            with self.subTest(policy=policy):
                deps = self.deps(stage_hook=mock.Mock())
                out = s.gate(row(), self.path, None, policy, deps=deps)
                self.assertEqual(out["verdict"], "EXCLUDE")
                self.assertEqual(out["reasons"], ["INTERNAL_ERROR"])
                self.assertEqual(out["facts"], {})
                deps["stage_hook"].assert_not_called()
                deps["runner"].assert_not_called()
                deps["identify"].assert_not_called()

    def test_threat_deletion_preserves_scan_reason_at_rehash(self):
        self.archive()
        digest = sha(self.path.read_bytes())
        deps = self.deps(runner=runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["X"])),
                         lister=mock.Mock(side_effect=AssertionError("no inspection after threat")))
        out = s.gate(row(digest=digest), self.path, None, (RAW, POLICY), deps=deps)
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertEqual(out["stage"], "rehash")
        self.assertEqual(out["reasons"], ["THREAT", "ARCHIVE_CHANGED"])
        self.assertEqual(out["facts"]["scan"]["reasons"], ["THREAT"])
        self.assertEqual(out["facts"]["scan"]["status"], "THREAT")
        self.assertTrue(out["facts"]["scan"]["deleted"])
        self.assertFalse(self.path.exists())
        deps["lister"].assert_not_called()

    def test_unknown_nexus_never_lists_or_extracts_until_rebound(self):
        self.archive()
        deps = self.deps(lister=mock.Mock(side_effect=AssertionError("no listing")))
        with mock.patch.object(s, "_extract_member", side_effect=AssertionError("no extraction")) as extract:
            out = s.gate(row("nexus", "unknown"), self.path, None, (RAW, POLICY), deps=deps)
        self.assertEqual(out["verdict"], "IDENTIFIED_AWAITING_REBIND", out)
        deps["lister"].assert_not_called()
        extract.assert_not_called()
        for key in ("md5", "sha256", "size", "mod_id", "file_id", "file_name"):
            self.assertIn(key, out["facts"]["identity"])
        deps["runner"].assert_called_once()

    def test_first_exclude_and_final_rehash_all_hashed_paths(self):
        self.archive()
        deps = self.deps(lister=mock.Mock(side_effect=AssertionError("no listing")))
        restricted = row()
        restricted["rights"]["acquire"] = "restricted"
        out = s.gate(restricted, self.path, None, (RAW, POLICY), deps=deps)
        self.assertEqual(out["reasons"], ["CATALOGUE_ACQUIRE_RESTRICTED"])
        deps["runner"].assert_not_called()
        for community in ("github", "nexus"):
            out = s.gate(row(community), self.path, None, (RAW, POLICY), deps=deps)
            self.assertEqual(out["reasons"], ["HASH_MISMATCH"])
            deps["identify"].assert_not_called()
        deps = self.deps(identify=mock.Mock(return_value={"matches": []}))
        out = s.gate(row("nexus", "unknown"), self.path, None, (RAW, POLICY), deps=deps)
        self.assertEqual(out["reasons"], ["NOT_FOUND"])
        deps["runner"].assert_not_called()
        for community, digest in (("github", "known"), ("nexus", "unknown")):
            for action in ("change", "remove"):
                self.archive()
                def hook(stage, path):
                    if stage == "scan":
                        path.write_bytes(b"changed") if action == "change" else path.unlink()
                r = row(community, sha(self.path.read_bytes()) if digest == "known" else digest)
                out = s.gate(r, self.path, None, (RAW, POLICY), deps=self.deps(stage_hook=hook))
                self.assertEqual(out["reasons"], ["ARCHIVE_CHANGED"])
                self.assertEqual(out["verdict"], "EXCLUDE")
        self.archive()
        def mutate_failed_lookup(md5):
            self.path.write_bytes(b"changed")
            return {"matches": []}
        out = s.gate(row("nexus", "unknown"), self.path, None, (RAW, POLICY), deps=self.deps(identify=mutate_failed_lookup))
        self.assertEqual(out["reasons"], ["ARCHIVE_CHANGED"])

    def test_quarantine_marker_immediate_parent_links_reparse_and_lstat_errors(self):
        self.archive()
        digest = sha(self.path.read_bytes())
        self.assertEqual(s.quarantine(self.path), self.path)
        (self.q / s.MARKER).rename(self.root / s.MARKER)
        out = s.gate(row(digest=digest), self.path, None, (RAW, POLICY), deps=self.deps())
        self.assertEqual(out["reasons"], ["QUARANTINE_UNREADABLE"])
        (self.root / s.MARKER).rename(self.q / s.MARKER)
        link = self.q / "hard.zip"
        try:
            os.link(self.path, link)
        except OSError:
            pass
        else:
            with self.assertRaises(modops.ModopsError) as caught:
                s.quarantine(self.path)
            self.assertEqual(caught.exception.code, "QUARANTINE_UNSAFE")
            link.unlink()
        real = Path.lstat
        for target in (self.path, self.q, self.q / s.MARKER):
            for defect in ("link", "reparse", "unreadable"):
                def lstat(path, *args, **kwargs):
                    if path == target:
                        if defect == "unreadable":
                            raise PermissionError()
                        st = real(path)
                        return types.SimpleNamespace(st_mode=stat.S_IFLNK if defect == "link" else st.st_mode,
                                                     st_file_attributes=0x400 if defect == "reparse" else 0, st_nlink=1)
                    return real(path, *args, **kwargs)
                with mock.patch.object(Path, "lstat", lstat):
                    out = s.gate(row(digest=digest), self.path, None, (RAW, POLICY), deps=self.deps())
                self.assertEqual(out["reasons"], ["QUARANTINE_UNREADABLE" if defect == "unreadable" else "QUARANTINE_UNSAFE"])


class CliTests(Fixture):
    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
            with self.assertRaises(SystemExit) as caught:
                modops.main(["autonomy-inspect", *argv])
        return caught.exception.code, out.getvalue()

    def test_json_exit_codes_original_bytes_and_cleanup(self):
        for name, verdict in (("a.dds", "PASS"), ("a.dll", "EXCLUDE")):
            self.archive({name: b"x"})
            before = sha(self.path.read_bytes())
            output = self.root / (verdict + ".json")
            seen = []
            real = s.inspect_archive
            def inspect(path, policy, **kwargs):
                seen.append(path.parent)
                self.assertNotEqual(path, self.path)
                return real(path, policy, **kwargs)
            with mock.patch.object(s, "inspect_archive", side_effect=inspect):
                code, text = self.cli("--archive", str(self.path), "--json", str(output))
            self.assertEqual(code, 0, text)
            self.assertTrue(text.endswith("INSPECT=" + verdict + "\n"))
            self.assertIn("diagnostic only; not admission evidence", text)
            self.assertIn("IDENTITY=NOT_REQUESTED", text)
            self.assertIn("SCAN=NOT_REQUESTED", text)
            result = json.loads(output.read_text("utf-8"))
            self.assertEqual(result["inspection"]["verdict"], verdict)
            self.assertFalse(result["cleanup_failed"])
            self.assertNotIn("CLEANUP_FAILED", text)
            self.assertEqual(sha(self.path.read_bytes()), before)
            self.assertTrue(seen)
            self.assertFalse(any(path.exists() for path in seen))
        for argv in ((), ("--archive", str(self.path), "--nexus-mod", "42"),
                     ("--archive", str(self.path), "--nexus-mod", "0", "--nexus-file", "1"),
                     ("--archive", str(self.path), "--json", str(self.path)), ("--archive", str(self.root / "missing.zip"))):
            self.assertEqual(self.cli(*argv)[0], 2)

    def test_cleanup_failure_keeps_completed_verdict_and_reports_flag(self):
        class CleanupFailure(tempfile.TemporaryDirectory):
            def cleanup(self):
                super().cleanup()
                raise PermissionError("synthetic cleanup failure")
        for name, verdict, reasons in (("a.dds", "PASS", []), ("a.dll", "EXCLUDE", ["CODE_CONTENT"])):
            self.archive({name: b"x"})
            before = sha(self.path.read_bytes())
            output = self.root / ("cleanup-" + verdict + ".json")
            with mock.patch.object(s.tempfile, "TemporaryDirectory", CleanupFailure):
                code, text = self.cli("--archive", str(self.path), "--json", str(output))
            self.assertEqual(code, 0, text)
            result = json.loads(output.read_text("utf-8"))
            self.assertEqual(result["inspection"]["verdict"], verdict)
            self.assertEqual(result["inspection"]["reasons"], reasons)
            self.assertTrue(result["cleanup_failed"])
            self.assertIn("CLEANUP_FAILED=true\n", text)
            self.assertTrue(text.endswith("INSPECT=" + verdict + "\n"))
            self.assertEqual(sha(self.path.read_bytes()), before)
        self.archive()
        output = self.root / "cleanup-internal.json"
        with mock.patch.object(s.tempfile, "TemporaryDirectory", CleanupFailure), \
                mock.patch.object(s, "inspect_archive", side_effect=RuntimeError("inspection error")):
            code, text = self.cli("--archive", str(self.path), "--json", str(output))
        self.assertEqual(code, 1, text)
        result = json.loads(output.read_text("utf-8"))
        self.assertEqual(result["inspection"]["reasons"], ["INTERNAL_ERROR"])
        self.assertTrue(result["cleanup_failed"])

    def test_identity_and_scan_never_stop_diagnostic_or_delete(self):
        self.archive()
        nexus = modops.toolkit_sibling("nexus_mcp")
        with mock.patch.object(nexus, "identify_archive", return_value={"matches": []}) as identity, \
                mock.patch.object(s, "_scan_runner", runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["SyntheticThreat"]))), \
                mock.patch.object(s, "gate", side_effect=AssertionError("diagnostic must not call gate")):
            code, text = self.cli("--archive", str(self.path), "--nexus-mod", "42", "--nexus-file", "73", "--scan")
        self.assertEqual(code, 0, text)
        self.assertIn("IDENTITY=NOT_FOUND", text)
        self.assertIn("SCAN=THREAT", text)
        self.assertTrue(text.endswith("INSPECT=PASS\n"))
        self.assertTrue(self.path.exists())
        self.assertEqual(set(identity.call_args.args[0]), {"md5"})

    def test_internal_error_and_original_change_exit_one(self):
        self.archive()
        with mock.patch.object(s, "list_archive", side_effect=RuntimeError("internal")):
            self.assertEqual(self.cli("--archive", str(self.path))[0], 1)
        real = s.inspect_archive
        def mutate(path, policy, **kwargs):
            self.path.write_bytes(b"changed")
            return real(path, policy, **kwargs)
        with mock.patch.object(s, "inspect_archive", side_effect=mutate):
            code, text = self.cli("--archive", str(self.path))
        self.assertEqual(code, 1)
        self.assertTrue(text.endswith("INSPECT=EXCLUDE\n"))


if __name__ == "__main__":
    unittest.main()
