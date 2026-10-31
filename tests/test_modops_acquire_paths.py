"""Normal cache publication/reuse under a launcher-sized evidence path; no live files or network."""
import hashlib
from pathlib import Path
import shutil
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops


class LauncherCachePaths(unittest.TestCase):
    def test_publish_and_reuse_archive_beneath_nested_run_evidence(self):
        # S6a: every cache folder operation is sealed (_Acquirer.guard). This shipped test pins only the nested-path cache behaviour, so it
        # stubs the seal gate; the same scenario under a real current seal is test_modops_acquire (an unshipped module the shipped tests
        # may not import): test_nested_run_evidence_cache_paths_work_under_a_current_seal.
        with mock.patch.object(modops, "require_plan_seal", lambda args, stage: None), tempfile.TemporaryDirectory() as root:
            cache = Path(root) / ("run-" + "x" * 125) / "cache"
            try:
                modops.acquire_cache_root(cache, create=True)
                data = b"ordinary synthetic archive payload" * 100
                item = {"sha256": hashlib.sha256(data).hexdigest(), "file_name": "Example-world-map-" + "a" * 70 + ".zip"}
                args = SimpleNamespace(execute=True, max_mib=8, deadline_s=60, min_free_mib=0)
                runner = modops._Acquirer(cache, args, {})
                path, size = runner.store(item, iter([data]), len(data))
                self.assertGreater(len(str(path)), 260)
                self.assertEqual((path, size), (cache / "archives" / item["sha256"] / item["file_name"], len(data)))
                self.assertEqual(runner.cached(item), (path, size))
                self.assertEqual(b"".join(modops._acq_file_chunks(path)), data)
                admitted = modops.ni_archive(cache, item | {"id": "example.map", "bytes": size})
                self.assertEqual(admitted.read_bytes(), data)
                self.assertFalse(str(path).startswith("\\\\?\\"))  # external receipt spelling stays ordinary
                self.assertEqual(list((cache / "partial").iterdir()), [])
            finally:
                if cache.exists():
                    shutil.rmtree(modops.win_long(cache))


if __name__ == "__main__":
    unittest.main()
