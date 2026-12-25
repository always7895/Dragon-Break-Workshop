"""v1.9.0 offline tests: curation cache TTL."""
from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from fixture import modops  # noqa: F401
class BackendValidationTests(unittest.TestCase):
    def test_r1_regressions_backend_validation_and_contents_ttl(self):
        with tempfile.TemporaryDirectory(prefix="dbw-v190-r1-") as d:
            import modops_sources as src, time as _t
            from types import SimpleNamespace
            base = Path(d) / "cur"
            base.mkdir()
            cat_p, slots_p, cfile = base / "cat.json", base / "slots.json", base / "shared.cache.json"
            cat_p.write_text(json.dumps({"schema": "modops.catalog.v1", "entries": [{"name": f"B{i}", "kind": "nexus", "modid": i + 1, "fileid": i + 10, "tier": 1000, "plugins": [], "enabled": True} for i in range(1500)]}), encoding="utf-8")
            slots_p.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [], "tier_expansion_categories": [{"category": "Core", "nexus_category": "Bug Fixes", "quota": 1}]}), encoding="utf-8")
            ctx = SimpleNamespace(catalogue=cat_p, mo2=base / "mo2", profile_dir=base / "prof", downloads=base / "dl", download_cache=base / "dlc", game=None, rules={})
            c_calls = [0]
            def c_fn(m, f):
                c_calls[0] += 1
                return None if c_calls[0] == 1 else []
            q1 = lambda q, _v=None: {"mods": {"nodes": [{"modId": 9901, "name": "Unindexed", "summary": "SE", "version": "1.0"}]}}
            f1 = lambda m: [{"fileId": 99010, "name": "U.7z", "category": "MAIN", "version": "1.0"}]
            src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            cdoc = json.loads(cfile.read_text(encoding="utf-8"))
            self.assertEqual(("CONTENTS_UNAVAILABLE", 99010), (cdoc["mods"]["9901"]["rejected_reason"], cdoc["mods"]["9901"]["contents_unavailable_fid"]))
            src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            self.assertEqual(1, c_calls[0])
            cdoc["mods"]["9901"]["contents_unavailable_at"] = int(_t.time()) - 8 * 86400
            cfile.write_text(json.dumps(cdoc), encoding="utf-8")
            rep = src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            self.assertEqual((2, 1), (c_calls[0], rep["count"]))
if __name__ == "__main__":
    unittest.main()
