"""Offline tests of shared I/O and owned-process helpers (no real process is killed)."""
import contextlib
import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops
from modops_shared import atomic_replace_bytes, hash_file, inherited_temp_dir, read_json, terminate_tree


class SharedPrimitivesSmoke(unittest.TestCase):
    def test_hash_parity(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "binary"
            data = b"abc" * 100000
            path.write_bytes(data)
            self.assertEqual(hashlib.sha256(data).hexdigest(), hash_file(path))
            self.assertEqual(hashlib.md5(data).hexdigest(), hash_file(path, "md5"))
            self.assertEqual(modops.sha256(path), hash_file(path))

    def test_json_uses_utf8_bom(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "example.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ok": True}).encode("utf-8"))
            self.assertEqual({"ok": True}, read_json(path))
            self.assertEqual({"ok": True}, modops.load_json(path))

    def test_fixed_and_durable_atomic_writes(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "nested" / "text"
            atomic_replace_bytes(target, b"first\n", make_parents=True)
            self.assertEqual(b"first\n", target.read_bytes())
            self.assertFalse((target.parent / "text.modops-tmp").exists())
            atomic_replace_bytes(target, b"second\n", durable=True)
            self.assertEqual(b"second\n", target.read_bytes())
            self.assertEqual(["text"], [p.name for p in target.parent.iterdir()])

    def test_inherited_stage_uses_plain_mkdir_and_publishes_listable_folder(self):
        with tempfile.TemporaryDirectory() as root:
            parent = Path(root)
            real_mkdir = os.mkdir
            with mock.patch("modops_shared.os.mkdir", wraps=real_mkdir) as created:
                with inherited_temp_dir(parent, ".publish-") as stage:
                    matches = [call for call in created.call_args_list
                               if call.args and Path(call.args[0]) == stage]
                    self.assertEqual(1, len(matches))
                    self.assertEqual((stage,), matches[0].args)
                    self.assertEqual({}, matches[0].kwargs,
                                     "os.mkdir must not pass mode=0o700")
                    package = stage / "package"
                    package.mkdir()
                    (package / "file.txt").write_text("public", encoding="utf-8")
                    os.replace(package, parent / "Published")
                    readonly = stage / "readonly.txt"
                    readonly.write_bytes(b"readonly")
                    os.chmod(readonly, stat.S_IREAD)
                self.assertFalse(stage.exists())
            self.assertEqual(["file.txt"], [file.name for file in
                                             (parent / "Published").iterdir()])

    def test_cleanup_failure_reports_without_hiding_original_exception(self):
        with tempfile.TemporaryDirectory() as root:
            warning = io.StringIO()
            with mock.patch("modops_shared.shutil.rmtree",
                            side_effect=PermissionError("locked")), \
                 contextlib.redirect_stderr(warning):
                with self.assertRaisesRegex(ValueError, "body failed") as failure:
                    with inherited_temp_dir(Path(root), "fail-"):
                        raise ValueError("body failed")
            self.assertIn("could not clean inherited staging directory", warning.getvalue())
            self.assertTrue(any("could not clean inherited staging directory" in note
                                for note in failure.exception.__notes__))

    def test_taskkill_helper_uses_only_owned_pid_and_injected_runner(self):
        runner = mock.Mock(return_value="done")
        self.assertEqual("done", terminate_tree(123, runner=runner, timeout=20, text=True))
        runner.assert_called_once_with(
            ["taskkill", "/PID", "123", "/T", "/F"],
            capture_output=True, check=False, text=True, timeout=20,
            creationflags=modops.NO_WINDOW)


if __name__ == "__main__":
    unittest.main()
