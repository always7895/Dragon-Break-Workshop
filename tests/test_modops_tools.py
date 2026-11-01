"""Private 7-Zip provisioning: bounded pinned inputs, transactional publication and replay integrity."""
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops

REAL_ACQUIRE_GET = modops.acquire_get


class Response(io.BytesIO):
    status = 200
    def __init__(self, body, headers=None):
        super().__init__(body)
        self.headers = headers or {"Content-Length": str(len(body))}
    def header(self, name):
        return self.headers.get(name)


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.payloads = {"7zr.exe": b"bootstrap", "7z2603-x64.exe": b"official installer payload"}
        self.outputs = {"7z.exe": b"exe", "7z.dll": b"dll", "License.txt": b"license"}
        self.pins = {"tag": "test", **{n: ("https://github.com/ip7z/7zip/releases/download/test/" + n,
                  len(b), hashlib.sha256(b).hexdigest()) for n, b in self.payloads.items()}}
        self.output_pins = {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in self.outputs.items()}
        self.patchers = [mock.patch.object(modops, "SEVEN_ZIP_BOOTSTRAP", self.pins),
                         mock.patch.dict(os.environ, {"MODOPS_PROVIDER_STOP_DIR": str(self.base.resolve() / "provider-stops")}),
                         mock.patch.object(modops, "SEVEN_ZIP_OUTPUT_PINS", self.output_pins),
                         mock.patch.object(modops, "SEVEN_ZIP", str(self.base / "absent" / "7z.exe")),
                         mock.patch.object(modops, "SEVEN_ZIP_WINDOWS", True),
                         mock.patch.object(modops, "acquire_get", self.open_url),
                         mock.patch.object(modops, "newinstall_native", self.extract_payload)]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)
        self.requests = []

    def open_url(self, url, headers=None, redirects=True, budget=None):
        self.requests.append((url, headers or {}, redirects, budget))
        name = url.rsplit("/", 1)[-1]
        return Response(self.payloads[name]), "github.com"

    def extract_payload(self, argv, timeout, cwd):
        self.assertEqual(timeout, modops.SEVEN_ZIP_MAX_TIME)
        self.assertEqual(Path(argv[0]).name, "7zr.exe")
        self.assertEqual(argv[1], "x")
        self.assertEqual(Path(argv[2]).name, "7z2603-x64.exe")
        self.assertEqual(argv[4:], ["-y", "7z.exe", "7z.dll", "License.txt"])
        self.assertNotIn("install", " ".join(argv).lower())
        outarg = next(a for a in argv if a.startswith("-o"))
        out = Path(outarg[2:])
        out.mkdir(exist_ok=True)
        for name, data in self.outputs.items():
            (out / name).write_bytes(data)
        return 0, b"extracted"

    def ready(self, root=None):
        return modops.ensure_seven_zip(root or (self.base / "managed"))

    def test_bootstrap_publishes_pinned_package_and_receipt_then_replays_offline(self):
        path = self.ready()
        root = path.parent
        self.assertEqual(path.read_bytes(), self.outputs["7z.exe"])
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(all(not headers and redirects for _, headers, redirects, _ in self.requests))
        self.assertTrue(all(budget.label == "pinned 7-Zip download" for _, _, _, budget in self.requests))
        receipt = json.loads((root / "receipt.json").read_text())
        self.assertEqual(receipt["outputs"]["7z.dll"]["sha256"], self.output_pins["7z.dll"][1])
        native = receipt["native_extraction"]
        import base64
        self.assertEqual(native["exit_code"], 0)
        self.assertEqual(base64.b64decode(native["stdout_base64"]), b"extracted")
        self.assertEqual(native["argv"][4:], ["-y", "7z.exe", "7z.dll", "License.txt"])
        self.requests.clear()
        self.assertEqual(self.ready(), path)
        self.assertEqual(self.requests, [])

    def test_source_and_extracted_output_drift_fail_closed_and_are_not_overwritten(self):
        path = self.ready()
        self.requests.clear()
        path.write_bytes(b"tampered")
        with self.assertRaises(modops.ModopsError) as caught:
            self.ready(path.parent)
        self.assertEqual(caught.exception.code, "7ZIP_MANAGED_ROOT_DRIFT")
        self.assertEqual(path.read_bytes(), b"tampered")
        self.assertEqual(self.requests, [])

    def test_changed_source_cache_is_detected_without_refetch_or_overwrite(self):
        path = self.ready()
        self.requests.clear()
        cached = path.parent / "7zr.exe"
        cached.write_bytes(b"changed cache")
        with self.assertRaises(modops.ModopsError) as caught:
            self.ready(path.parent)
        self.assertEqual(caught.exception.code, "7ZIP_MANAGED_ROOT_DRIFT")
        self.assertEqual(cached.read_bytes(), b"changed cache")
        self.assertEqual(self.requests, [])

    def test_interrupted_publish_retains_staging_and_does_not_publish_partial_root(self):
        real_replace = os.replace
        def interrupted(src, dst):
            if Path(dst) == self.base / "managed":
                raise OSError("simulated interrupted publish")
            return real_replace(src, dst)
        with mock.patch.object(modops.os, "replace", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.ready()
        self.assertFalse((self.base / "managed").exists())
        self.assertEqual(len(list(self.base.glob(".7zip-stage-*"))), 1)

    def test_poisoned_root_and_ads_are_refused_before_network(self):
        root = self.base / "linked"
        if os.name == "nt":
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("symlink privilege unavailable")):
                link_kind = self.link_dir(root, self.base)
            self.assertEqual(link_kind, "junction")
        else:
            link_kind = self.link_dir(root, self.base)
            self.assertEqual(link_kind, "symlink")
        self.assertTrue(root.is_dir())
        with self.assertRaises(modops.ModopsError) as caught:
            self.ready(root / "nested")
        self.assertEqual(caught.exception.code, "7ZIP_ROOT_UNSAFE")
        with self.assertRaises(modops.ModopsError):
            self.ready(str(self.base / "bad:stream"))
        self.assertEqual(self.requests, [])

    def test_bad_source_hash_or_extraction_failure_retains_failed_transaction(self):
        with mock.patch.object(modops, "acquire_get", lambda *a, **k: (Response(b"wrongdata"), "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                self.ready()
        self.assertEqual(caught.exception.code, "7ZIP_DIGEST_MISMATCH")
        self.assertEqual(len(list(self.base.glob(".7zip-stage-*"))), 1)

    def test_download_rejects_truncation_time_size_and_unsafe_redirect_without_leaking_urls(self):
        url = self.pins["7zr.exe"][0]
        destination = self.base / "download.exe"
        cases = [
            (Response(b"short", {"Content-Length": str(len(self.payloads["7zr.exe"]))}), "ACQUIRE_TRUNCATED"),
            (Response(b"bootstrap!"), "ACQUIRE_SIZE_LIMIT"),
        ]
        for response, code in cases:
            with self.subTest(code=code), mock.patch.object(modops, "acquire_get", return_value=(response, "github.com")):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops._seven_zip_download(url, destination, len(self.payloads["7zr.exe"]), self.pins["7zr.exe"][2])
                self.assertEqual(caught.exception.code, code)
                self.assertFalse(destination.exists())

        budget = mock.Mock()
        budget.label = "pinned 7-Zip download"
        budget.left.side_effect = modops._AcqDeadline("clock expired")
        budget.expired.return_value = True
        with mock.patch.object(modops, "_AcqBudget", return_value=budget), \
                mock.patch.object(modops, "acquire_get", return_value=(Response(b"bootstrap"), "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(url, destination, len(self.payloads["7zr.exe"]), self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.code, "ACQUIRE_DEADLINE")

        calls = []
        redirect = modops._AcqResponse(302, lambda name: "https://127.0.0.1/private" if name == "Location" else None,
                                       lambda n: b"", lambda: None)
        with mock.patch.object(modops, "acquire_get", REAL_ACQUIRE_GET), \
                mock.patch.object(modops, "acquire_resolve", return_value=["8.8.8.8"]), \
                mock.patch.object(modops, "acquire_transport", lambda target, headers, addresses, budget:
                                  calls.append((target, headers)) or redirect):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(url, destination, len(self.payloads["7zr.exe"]), self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.code, "ACQUIRE_DESTINATION_PRIVATE")
        self.assertNotIn("https://", str(caught.exception))
        self.assertEqual(len(calls), 1)
        self.assertNotIn("Authorization", calls[0][1])

    def test_unextractable_payload_fails_without_running_installer_and_keeps_evidence(self):
        with mock.patch.object(modops, "newinstall_native", return_value=(2, b"not an archive")):
            with self.assertRaises(modops.ModopsError) as caught:
                self.ready()
        self.assertEqual(caught.exception.code, "7ZIP_BOOTSTRAP_EXTRACT")
        self.assertIn("was not executed", str(caught.exception))
        stage = next(self.base.glob(".7zip-stage-*"))
        native = json.loads((stage / "extract-native.json").read_text())
        self.assertEqual(native["exit_code"], 2)
        import base64
        self.assertEqual(base64.b64decode(native["stdout_base64"]), b"not an archive")
        self.assertTrue((stage / "7z2603-x64.exe").is_file())
        self.assertFalse((self.base / "managed").exists())

    def test_existing_configured_tool_is_preserved_and_non_windows_missing_tool_refuses(self):
        installed = self.base / "configured.exe"
        installed.write_bytes(b"configured")
        with mock.patch.object(modops, "SEVEN_ZIP", str(installed)):
            self.assertEqual(modops.ensure_seven_zip(), installed)
        with mock.patch.object(modops, "SEVEN_ZIP_WINDOWS", False):
            with self.assertRaises(modops.ModopsError) as caught:
                self.ready()
        self.assertEqual(caught.exception.code, "7ZIP_BOOTSTRAP_PLATFORM")
        self.assertEqual(self.requests, [])

    def test_zip_extraction_does_not_bootstrap_or_network(self):
        import zipfile
        archive, destination = self.base / "only.zip", self.base / "out"
        destination.mkdir()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("content.txt", "zip only")
        with mock.patch.object(modops, "ensure_seven_zip", side_effect=AssertionError("bootstrap attempted")):
            modops.extract(archive, destination)
        self.assertEqual((destination / "content.txt").read_text(), "zip only")
        self.assertEqual(self.requests, [])

    def test_dry_run_missing_tool_never_downloads(self):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ensure_seven_zip(self.base / "managed", allow_bootstrap=False)
        self.assertEqual(caught.exception.code, "7ZIP_MISSING_DRY_RUN")
        self.assertEqual(self.requests, [])

    # -- Finding 2: dry-run reuses validated managed cache --

    def test_dry_run_uses_already_provisioned_managed_tool(self):
        path = self.ready()
        self.requests.clear()
        with mock.patch.object(modops, "SEVEN_ZIP", str(self.base / "absent" / "7z.exe")):
            result = modops.ensure_seven_zip(path.parent, allow_bootstrap=False)
        self.assertEqual(result, path)
        self.assertEqual(self.requests, [])

    # -- Finding 3: acquisition verdicts map into ModopsError status --

    def test_http_429_maps_to_defer_status(self):
        resp_429 = modops._AcqResponse(429, lambda name: "0" if name == "X-RateLimit-Remaining" else None,
                                        lambda n: b"", lambda: None)
        with mock.patch.object(modops, "acquire_get", return_value=(resp_429, "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(self.pins["7zr.exe"][0], self.base / "dl.exe",
                                           self.pins["7zr.exe"][1], self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.status, "DEFER")
        self.assertEqual(caught.exception.code, "ACQUIRE_RATE_LIMITED")

    def test_http_403_maps_to_needs_human_status(self):
        resp_403 = modops._AcqResponse(403, lambda name: None, lambda n: b"", lambda: None)
        with mock.patch.object(modops, "acquire_get", return_value=(resp_403, "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(self.pins["7zr.exe"][0], self.base / "dl.exe",
                                           self.pins["7zr.exe"][1], self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.status, "NEEDS_HUMAN")
        self.assertEqual(caught.exception.code, "ACQUIRE_ACCESS_REFUSED")

    def test_deadline_maps_to_defer_status(self):
        budget = mock.Mock()
        budget.label = "pinned 7-Zip download"
        budget.left.side_effect = modops._AcqDeadline("clock expired")
        budget.expired.return_value = True
        with mock.patch.object(modops, "_AcqBudget", return_value=budget), \
                mock.patch.object(modops, "acquire_get", return_value=(Response(b"bootstrap"), "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(self.pins["7zr.exe"][0], self.base / "dl.exe",
                                           self.pins["7zr.exe"][1], self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.status, "DEFER")
        self.assertEqual(caught.exception.code, "ACQUIRE_DEADLINE")

    # -- Finding 4: receipt validation of sources and native_extraction --

    def test_receipt_missing_sources_rejects(self):
        path = self.ready()
        root = path.parent
        receipt = json.loads((root / "receipt.json").read_text())
        del receipt["sources"]
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(modops._seven_zip_managed_valid(root))

    def test_receipt_missing_native_extraction_rejects(self):
        path = self.ready()
        root = path.parent
        receipt = json.loads((root / "receipt.json").read_text())
        del receipt["native_extraction"]
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(modops._seven_zip_managed_valid(root))

    def test_receipt_nonzero_native_exit_code_rejects(self):
        path = self.ready()
        root = path.parent
        receipt = json.loads((root / "receipt.json").read_text())
        receipt["native_extraction"]["exit_code"] = 2
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(modops._seven_zip_managed_valid(root))

    def test_receipt_invalid_native_argv_rejects(self):
        path = self.ready()
        root = path.parent
        receipt = json.loads((root / "receipt.json").read_text())
        receipt["native_extraction"]["argv"] = "not a list"
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(modops._seven_zip_managed_valid(root))

    def test_receipt_wrong_source_hash_rejects(self):
        path = self.ready()
        root = path.parent
        receipt = json.loads((root / "receipt.json").read_text())
        first_src = next(iter(receipt["sources"]))
        receipt["sources"][first_src]["sha256"] = "0" * 64
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(modops._seven_zip_managed_valid(root))

    # -- Finding 5: failure evidence retention --

    def test_bad_hash_download_preserves_rejected_bytes(self):
        url = self.pins["7zr.exe"][0]
        destination = self.base / "download.exe"
        wrong_data = b"same-size" + b"\x00" * (len(self.payloads["7zr.exe"]) - len(b"same-size"))
        with mock.patch.object(modops, "acquire_get",
                               return_value=(Response(wrong_data, {"Content-Length": str(len(wrong_data))}), "github.com")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._seven_zip_download(url, destination, len(wrong_data), self.pins["7zr.exe"][2])
        self.assertEqual(caught.exception.code, "7ZIP_DIGEST_MISMATCH")
        rejected = destination.with_name(destination.name + ".rejected")
        self.assertTrue(rejected.is_file(), "rejected download should be preserved")
        self.assertEqual(rejected.read_bytes(), wrong_data)

    def test_native_runner_exception_records_argv_and_error_in_evidence(self):
        exc = modops.ModopsError("INSTALL_NATIVE_TIMEOUT", "timed out")
        with mock.patch.object(modops, "newinstall_native", side_effect=exc):
            with self.assertRaises(modops.ModopsError) as caught:
                self.ready()
        self.assertEqual(caught.exception.code, "INSTALL_NATIVE_TIMEOUT")
        stage = next(self.base.glob(".7zip-stage-*"))
        native = json.loads((stage / "extract-native.json").read_text())
        self.assertEqual(native["status"], "exception")
        self.assertEqual(native["error_type"], "ModopsError")
        self.assertEqual(native["error_code"], "INSTALL_NATIVE_TIMEOUT")
        self.assertIn("x", native["argv"])

    # -- Finding 1: relative archive path regression --

    def test_extract_resolves_relative_archive_path(self):
        import zipfile
        archive_dir = self.base / "archives"
        archive_dir.mkdir()
        archive = archive_dir / "rel.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("data.txt", "relative test")
        dest = self.base / "out"
        dest.mkdir()
        saved_cwd = os.getcwd()
        try:
            os.chdir(archive_dir)
            modops.extract(Path("rel.zip"), dest)
        finally:
            os.chdir(saved_cwd)
        self.assertEqual((dest / "data.txt").read_text(), "relative test")

    def test_extract_resolves_relative_7z_archive_path(self):
        calls = []
        def fake_native(argv, timeout, cwd):
            calls.append(list(argv))
            dest = Path(next(a[2:] for a in argv if a.startswith("-o")))
            dest.mkdir(exist_ok=True)
            (dest / "data.txt").write_bytes(b"7z relative")
            return 0, b"Ok\n"
        archive_dir = self.base / "archives"
        archive_dir.mkdir()
        archive = archive_dir / "rel.7z"
        archive.write_bytes(b"7z\xbc\xaf\x27\x1c fake")
        dest = self.base / "out7z"
        dest.mkdir()
        saved_cwd = os.getcwd()
        try:
            os.chdir(self.base)
            with mock.patch.object(modops, "ensure_seven_zip", return_value=Path("fake7z.exe")), \
                    mock.patch.object(modops, "newinstall_native", side_effect=fake_native):
                modops.extract(Path("archives/rel.7z"), dest)
        finally:
            os.chdir(saved_cwd)
        self.assertTrue(len(calls) == 1)
        archive_arg = calls[0][2]
        self.assertTrue(os.path.isabs(archive_arg), f"archive path should be absolute: {archive_arg}")

    # -- Report-under-managed-root collision --

    def test_ensure_tools_refuses_report_under_managed_root(self):
        path = self.ready()
        root = path.parent
        import argparse
        args = argparse.Namespace(root=str(root), report=str(root / "receipt.json"))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.cmd_ensure_tools(args)
        self.assertEqual(caught.exception.code, "7ZIP_REPORT_COLLISION")

    def test_ensure_tools_refuses_report_as_7z_exe(self):
        path = self.ready()
        root = path.parent
        import argparse
        args = argparse.Namespace(root=str(root), report=str(root / "7z.exe"))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.cmd_ensure_tools(args)
        self.assertEqual(caught.exception.code, "7ZIP_REPORT_COLLISION")

    def cli(self, report_path, root):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                modops.main(["--report", str(report_path), "ensure-tools", "--root", str(root)])
        return caught.exception.code

    def link_dir(self, alias, target):
        try:
            alias.symlink_to(target, target_is_directory=True)
            kind = "symlink"
        except OSError:
            if os.name != "nt":
                raise
            import subprocess
            result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(alias), str(target)],
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            kind = "junction"
        def remove_alias():
            if alias.exists() or alias.is_symlink():
                alias.unlink() if kind == "symlink" else os.rmdir(alias)
        self.addCleanup(remove_alias)
        return kind

    def test_main_refuses_managed_report_without_overwriting_protected_bytes(self):
        root = self.ready().parent
        self.requests.clear()
        for name in ("7z.exe", "receipt.json"):
            target = root / name
            before = target.read_bytes()
            self.assertEqual(self.cli(target, root), 1)
            self.assertEqual(target.read_bytes(), before)
        self.assertEqual(self.requests, [])

    def test_main_refuses_junction_or_symlink_report_alias(self):
        root = self.ready().parent
        alias = self.base / "alias"
        self.link_dir(alias, root)
        before = (root / "7z.exe").read_bytes()
        self.assertEqual(self.cli(alias / "7z.exe", root), 1)
        self.assertEqual((root / "7z.exe").read_bytes(), before)

    def test_report_writer_rechecks_parent_alias_after_guard(self):
        import argparse
        root = self.ready().parent
        outdir = self.base / "report-dir"
        outdir.mkdir()
        args = argparse.Namespace(root=str(root), report=str(outdir / "7z.exe"))
        modops.ensure_tools_destinations(args)
        outdir.rmdir()
        self.link_dir(outdir, root)
        before = (root / "7z.exe").read_bytes()
        with self.assertRaises(modops.ModopsError):
            args.write_report({"test": "must not be written"})
        self.assertEqual((root / "7z.exe").read_bytes(), before)

    def test_main_safe_report_written_and_external_tool_directory_protected(self):
        root = self.ready().parent
        target = self.base / "safe-report.json"
        self.assertEqual(self.cli(target, root), 0)
        self.assertEqual(json.loads(target.read_text())["status"], "PASS")
        external = self.base / "installed"
        external.mkdir()
        tool = external / "7z.exe"
        tool.write_bytes(b"external configured tool")
        with mock.patch.object(modops, "SEVEN_ZIP", str(tool)):
            self.assertEqual(self.cli(tool, root), 1)
        self.assertEqual(tool.read_bytes(), b"external configured tool")

    def test_rejects_malformed_native_argv_stdout_and_sources_evidence(self):
        root = self.ready().parent
        receipt = root / "receipt.json"
        original = receipt.read_bytes()
        native = json.loads(original)["native_extraction"]
        bad = [
            {"exit_code": 0, "argv": [None, "x", None]},
            dict(native, exit_code=False),
            dict(native, argv=[native["argv"][0], "x", native["argv"][2]]),
            dict(native, argv=[None] + native["argv"][1:]),
            dict(native, argv=native["argv"][:3] + ["-ooutside"] + native["argv"][4:]),
            dict(native, stdout_bytes=native["stdout_bytes"] + 1),
            dict(native, stdout_bytes=False),
            dict(native, stdout_base64="!!not-base64!!"),
            {k: v for k, v in native.items() if k != "stdout_base64"},
            dict(native, status="exception"),
        ]
        for i, value in enumerate(bad):
            with self.subTest(mutation=i):
                doc = json.loads(original)
                doc["native_extraction"] = value
                receipt.write_text(json.dumps(doc))
                self.assertIsNone(modops._seven_zip_managed_valid(root))
        doc = json.loads(original)
        doc["sources"]["unbound.exe"] = {"bytes": 0, "sha256": "0" * 64}
        receipt.write_text(json.dumps(doc))
        self.assertIsNone(modops._seven_zip_managed_valid(root))
        receipt.write_bytes(original)
        self.assertEqual(modops._seven_zip_managed_valid(root), root / "7z.exe")

    # -- Finding 6: missing-tool integration regression --

    def test_missing_tool_integration_with_no_managed_root(self):
        managed = self.base / "empty-managed"
        with mock.patch.object(modops, "SEVEN_ZIP", str(self.base / "absent" / "7z.exe")), \
             mock.patch.object(modops, "SEVEN_ZIP_WINDOWS", True):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.ensure_seven_zip(managed, allow_bootstrap=False)
        self.assertEqual(caught.exception.code, "7ZIP_MISSING_DRY_RUN")


if __name__ == "__main__":
    unittest.main()
