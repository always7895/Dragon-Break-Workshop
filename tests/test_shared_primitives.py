"""Offline tests of shared I/O and owned-process helpers (no real process is killed)."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops
from modops_shared import atomic_replace_bytes, hash_file, read_json, terminate_tree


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

    def test_taskkill_helper_uses_only_owned_pid_and_injected_runner(self):
        runner = mock.Mock(return_value="done")
        self.assertEqual("done", terminate_tree(123, runner=runner, timeout=20, text=True))
        runner.assert_called_once_with(
            ["taskkill", "/PID", "123", "/T", "/F"],
            capture_output=True, check=False, text=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
