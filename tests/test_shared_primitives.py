"""Offline tests of shared I/O and owned-process helpers (no real process is killed)."""
import contextlib, hashlib, io, json, os, stat, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops
from modops_shared import atomic_replace_bytes, hash_file, inherited_temp_dir, read_json, terminate_tree

class SharedPrimitivesSmoke(unittest.TestCase):
    def test_hash_bom_atomic_stage_cleanup_and_taskkill(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            p, data = root / "binary", b"abc" * 100000
            p.write_bytes(data)
            self.assertEqual((hashlib.sha256(data).hexdigest(), hashlib.md5(data).hexdigest(), modops.sha256(p)), (hash_file(p), hash_file(p, "md5"), hash_file(p)))

            jp = root / "example.json"
            jp.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ok": True}).encode("utf-8"))
            self.assertEqual(({"ok": True}, {"ok": True}), (read_json(jp), modops.load_json(jp)))

            tgt = root / "nested" / "text"
            atomic_replace_bytes(tgt, b"first\n", make_parents=True)
            self.assertEqual((b"first\n", False), (tgt.read_bytes(), (tgt.parent / "text.modops-tmp").exists()))
            atomic_replace_bytes(tgt, b"second\n", durable=True)
            self.assertEqual((b"second\n", ["text"]), (tgt.read_bytes(), [x.name for x in tgt.parent.iterdir()]))

            parent = root / "pub"
            parent.mkdir()
            real_mkdir = os.mkdir
            with mock.patch("modops_shared.os.mkdir", wraps=real_mkdir) as created:
                with inherited_temp_dir(parent, ".publish-") as stage:
                    matches = [c for c in created.call_args_list if c.args and Path(c.args[0]) == stage]
                    self.assertEqual((1, (stage,), {}), (len(matches), matches[0].args, matches[0].kwargs))
                    pkg = stage / "package"
                    pkg.mkdir()
                    (pkg / "file.txt").write_text("public", encoding="utf-8")
                    os.replace(pkg, parent / "Published")
                    ro = stage / "readonly.txt"
                    ro.write_bytes(b"readonly")
                    os.chmod(ro, stat.S_IREAD)
                self.assertEqual((False, ["file.txt"]), (stage.exists(), [f.name for f in (parent / "Published").iterdir()]))

            warn = io.StringIO()
            with mock.patch("modops_shared.shutil.rmtree", side_effect=PermissionError("locked")), contextlib.redirect_stderr(warn), self.assertRaisesRegex(ValueError, "body failed") as fail:
                with inherited_temp_dir(root, "fail-"):
                    raise ValueError("body failed")
            self.assertTrue("could not clean inherited staging directory" in warn.getvalue() and any("could not clean inherited staging directory" in n for n in fail.exception.__notes__))

        runner = mock.Mock(return_value="done")
        self.assertEqual("done", terminate_tree(123, runner=runner, timeout=20, text=True))
        runner.assert_called_once_with(["taskkill", "/PID", "123", "/T", "/F"], capture_output=True, check=False, text=True, timeout=20, creationflags=modops.NO_WINDOW)

if __name__ == "__main__":
    unittest.main()
