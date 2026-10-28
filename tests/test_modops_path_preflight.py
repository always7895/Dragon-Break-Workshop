"""S2b: capacity accounting and path refusals, without live-folder mutation."""
import copy
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from mo2fixture import modops
import path_preflight as pp


def facts(volume="volume-a", free=1000000, **kw):
    return dict(volume=volume, filesystem="NTFS", local_fixed=True, free_bytes=free,
                allocation_unit=4096, writable=True, read_only=False, **kw)


def reservations(path):
    return [{"kind": kind, "path": str(path), "bytes": 4096} for kind in pp.KINDS]


class CapacityTests(unittest.TestCase):
    def test_peak_capacity_is_calculated_per_target_volume(self):
        rows = reservations("first")
        rows[0]["path"] = "second"
        result = pp.preflight(rows, probe=lambda p: facts(p, 4096 if p == "second" else 7 * 4096))
        self.assertEqual(sorted(r["peak_bytes"] for r in result["volumes"]), [4096, 7 * 4096])
        with self.assertRaises(pp.PreflightError) as caught:
            pp.preflight(rows, probe=lambda p: facts(p, 4095 if p == "second" else 10**9))
        self.assertEqual(caught.exception.code, "PATH_CAPACITY_INSUFFICIENT", "another volume's surplus cannot cover this deficit")

    def test_all_peak_storage_components_are_reserved_before_write(self):
        rows = reservations("target")
        out = pp.preflight(rows, probe=lambda p: facts())
        self.assertEqual(out["volumes"][0]["components"], {k: 4096 for k in pp.KINDS})
        self.assertEqual(out["volumes"][0]["peak_bytes"], 8 * 4096)
        for kind in pp.KINDS:
            with self.subTest(kind=kind), self.assertRaises(pp.PreflightError) as caught:
                pp.preflight([r for r in rows if r["kind"] != kind], probe=lambda p: facts())
            self.assertEqual(caught.exception.code, "PATH_REQUEST_INVALID")

    def test_insufficient_volume_fails_before_any_write(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP")) as folder:
            target = Path(folder) / "not-created"
            for free, expected in ((32767, "PATH_CAPACITY_INSUFFICIENT"), (32768, None)):
                if expected:
                    with self.assertRaises(pp.PreflightError) as caught:
                        pp.preflight(reservations(target), probe=lambda p: facts(free=free))
                    self.assertEqual(caught.exception.code, expected)
                else:
                    self.assertEqual(pp.preflight(reservations(target), probe=lambda p: facts(free=free))["status"], "PASS")
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_same_volume_aliases_accumulate_and_allocation_rounds_up(self):
        rows = reservations("one")
        rows[0].update(path="two", bytes=1)
        out = pp.preflight(rows, probe=lambda p: facts("same-volume"))
        self.assertEqual(len(out["volumes"]), 1)
        self.assertEqual(out["volumes"][0]["peak_bytes"], 32768)
        rows.append(dict(rows[0]))
        self.assertEqual(pp.preflight(rows, probe=lambda p: facts())["volumes"][0]["peak_bytes"], 36864)

    def test_unknown_and_malformed_costs_are_not_zero(self):
        for value in (None, True, -1, 1.5, "0", pp.MAX_BYTES + 1):
            rows = reservations("target")
            rows[0]["bytes"] = value
            with self.subTest(value=value), self.assertRaises(pp.PreflightError) as caught:
                pp.preflight(rows, probe=lambda p: facts())
            self.assertEqual(caught.exception.code, "PATH_REQUEST_INVALID")
        for field, value in (("free_bytes", None), ("free_bytes", True), ("allocation_unit", 0), ("writable", None)):
            observed = facts()
            observed[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(pp.PreflightError) as caught:
                pp.preflight(reservations("target"), probe=lambda p: observed)
            self.assertEqual(caught.exception.code, "PATH_VOLUME_UNKNOWN")

    def test_path_length_filesystem_and_acl_constraints_are_checked(self):
        for field, value, code in (("filesystem", "exFAT", "PATH_FILESYSTEM_REFUSED"),
                                  ("local_fixed", False, "PATH_FILESYSTEM_REFUSED"),
                                  ("read_only", True, "PATH_FILESYSTEM_REFUSED"),
                                  ("writable", False, "PATH_ACL_REFUSED")):
            observed = facts()
            observed[field] = value
            with self.subTest(field=field), self.assertRaises(pp.PreflightError) as caught:
                pp.preflight(reservations("target"), probe=lambda p: observed)
            self.assertEqual(caught.exception.code, code)
        if os.name == "nt":
            with self.assertRaises(pp.PreflightError) as caught:
                pp.inspect_path(str(Path.cwd().anchor) + "a" * 250)
            self.assertEqual(caught.exception.code, "PATH_TOO_LONG")


@unittest.skipUnless(os.name == "nt", "Windows path semantics")
class WindowsPathTests(unittest.TestCase):
    def setUp(self):
        # Real paths: the runner service's default temp lies under %SystemRoot% (OS-managed, refused), so prefer the runner's own temp.
        self.tmp = Path(tempfile.mkdtemp(prefix="s2b-path-", dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_cloud_os_managed_or_reparse_path_is_refused(self):
        for name in ("OneDrive", "OneDrive - Example", "Windows", "Dropbox"):
            with self.subTest(name=name), self.assertRaises(pp.PreflightError) as caught:
                pp.inspect_path(self.tmp / name / "target")
            self.assertEqual(caught.exception.code, "PATH_MANAGED_REFUSED")
        custom = self.tmp / "custom-sync"
        with mock.patch.object(pp, "_protected_roots", return_value=[custom]):
            with self.assertRaises(pp.PreflightError) as caught:
                pp.inspect_path(custom / "target")
            self.assertEqual(caught.exception.code, "PATH_MANAGED_REFUSED")
        real_lstat = os.lstat
        def reparse(path):
            current = real_lstat(path)
            if Path(path) == self.tmp:
                return type("Reparse", (), {"st_mode": current.st_mode, "st_reparse_tag": 0xA0000003, "st_file_attributes": 0x400})()
            return current
        with mock.patch.object(pp.os, "lstat", side_effect=reparse):
            with self.assertRaises(pp.PreflightError) as caught:
                pp.inspect_path(self.tmp / "target")
            self.assertEqual(caught.exception.code, "PATH_REPARSE_REFUSED")
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_unreadable_ancestor_and_changed_identity_refuse(self):
        real = os.lstat
        def unreadable(path):
            if Path(path) == self.tmp:
                raise PermissionError()
            return real(path)
        with mock.patch.object(pp.os, "lstat", side_effect=unreadable), self.assertRaises(pp.PreflightError) as caught:
            pp.inspect_path(self.tmp / "target")
        self.assertEqual(caught.exception.code, "PATH_UNREADABLE")
        def replace(_):
            moved = self.tmp.with_name(self.tmp.name + "-moved")
            self.tmp.rename(moved)
            self.tmp.mkdir()
            self.addCleanup(shutil.rmtree, moved, True)
            return facts()
        with mock.patch.object(pp, "_windows_facts", side_effect=replace), self.assertRaises(pp.PreflightError) as caught:
            pp.inspect_path(self.tmp / "target")
        self.assertEqual(caught.exception.code, "PATH_CHANGED")

    def test_ambiguous_spelling_refuses_without_probe(self):
        for suffix in ("a/../b", "CON", "a.", "a:stream", "a~1", "a//b"):
            with self.subTest(suffix=suffix), mock.patch.object(pp, "_windows_facts") as native:
                with self.assertRaises(pp.PreflightError) as caught:
                    pp.inspect_path(str(self.tmp) + "/" + suffix)
                self.assertEqual(caught.exception.code, "PATH_UNSAFE")
                native.assert_not_called()

    def test_real_volume_and_effective_access_are_read_without_probe_file(self):
        before = list(self.tmp.iterdir())
        actual = pp.inspect_path(self.tmp / "absent")
        self.assertEqual(actual["filesystem"], "NTFS")
        self.assertTrue(actual["local_fixed"])
        self.assertTrue(actual["writable"])
        self.assertFalse(actual["read_only"])
        self.assertEqual(list(self.tmp.iterdir()), before)
        self.assertEqual(pp.preflight(reservations(self.tmp / "absent"))["status"], "PASS")

    def test_platform_policy_and_native_observation_errors_are_not_guessed(self):
        with mock.patch.object(pp.os, "name", "posix"), self.assertRaises(pp.PreflightError) as caught:
            pp.inspect_path("unused")
        self.assertEqual(caught.exception.code, "PATH_PLATFORM_UNSUPPORTED")
        import winreg
        with mock.patch.object(winreg, "OpenKey", side_effect=PermissionError()), self.assertRaises(pp.PreflightError) as caught:
            pp._protected_roots()
        self.assertEqual(caught.exception.code, "PATH_POLICY_UNKNOWN")
        for failed, expected in (("GetVolumePathNameW", "PATH_VOLUME_UNKNOWN"),
                                 ("GetVolumeNameForVolumeMountPointW", "PATH_VOLUME_UNKNOWN"),
                                 ("GetVolumeInformationW", "PATH_VOLUME_UNKNOWN"),
                                 ("GetDiskFreeSpaceExW", "PATH_VOLUME_UNKNOWN"),
                                 ("GetDiskFreeSpaceW", "PATH_VOLUME_UNKNOWN"),
                                 ("CloseHandle", "PATH_ACL_UNKNOWN")):
            class Kernel:
                def __getattr__(self, name):
                    fn = lambda *args: 0 if name == failed else 1
                    setattr(self, name, fn)
                    return fn
            with self.subTest(failed=failed), mock.patch.object(pp.ctypes, "WinDLL", return_value=Kernel()):
                with self.assertRaises(pp.PreflightError) as caught:
                    pp._windows_facts(self.tmp)
                self.assertEqual(caught.exception.code, expected)


if __name__ == "__main__":
    unittest.main()
