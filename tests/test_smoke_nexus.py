import unittest, urllib.error, zipfile
from unittest import mock
from fixture import FakeMO2, modops

class NexusManualAndFileIdSmoke(FakeMO2, unittest.TestCase):
    def test_click_page_md5_fileid_and_wait_page(self):
        row = self.entry("Target", kind="nexus", modid=12345, fileid=67890, archive="old-placeholder.bin")
        text = modops.nexus_click_page([row], self.base / "click.html").read_text(encoding="utf-8")
        self.assertTrue("mods/12345?tab=files&amp;file_id=67890" in text and "Slow Download" in text and "<script" not in text.lower())
        archive = self.mo2 / "downloads" / "manual-download.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/sample.esp", b"TES4")
        calls = []
        resolved = modops.identify_nexus_downloads([row], self.mo2 / "downloads", lambda m: calls.append(m) or [{"modId": 12345, "fileId": 67890}])
        self.assertEqual((archive, [modops.md5(archive)]), (resolved[(12345, 67890)], calls))
        unk = self.entry("Unknown", kind="nexus", modid=456, fileid=None, file_name="Foo Release", file_version="1.2")
        files = [{"fileId": 890, "name": "Foo Release", "version": "1.2"}, {"fileId": 891, "name": "Other", "version": "1.2"}]
        self.assertEqual((890, None), (modops.exact_nexus_file(unk, lambda mid: files)["fileid"], unk["fileid"]))
        with self.assertRaisesRegex(modops.ModopsError, "exact Nexus file ID unresolved"):
            modops.exact_nexus_file(unk, lambda mid: files + [{"fileId": 892, "name": "Foo Release", "version": "1.2"}])
        patch = self.entry("Manual Patch", kind="nexus", modid=200, fileid=300, archive="old-place-holder.bin")
        with mock.patch.object(modops, "nexus_hash_batch", return_value={}), \
             self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked Nexus downloads"):
            modops.resolve_nexus(self.ctx, [patch], wait_seconds=0)
        page = self.ctx.downloads / "modops-nexus-click.html"
        self.assertTrue(page.is_file() and "mods/200?tab=files&amp;file_id=300" in page.read_text(encoding="utf-8"))

class CataloguePatchSmoke(FakeMO2, unittest.TestCase):
    def test_patch_selection_and_fix_install(self):
        base = [self.entry("Mod A"), self.entry("Mod B")]
        source = {"name": "A+B Patch", "kind": "nexus", "modid": 34567, "fileid": 89012, "archive": "patch.zip", "version": "1", "plugins": ["AB.esp"]}
        self.catalog(base)
        data = modops.load_json(self.base / "catalog.json")
        data["patches"] = [{"requires-all": ["Mod A", "Mod B"], "patch": source}]
        modops.write_json(self.base / "catalog.json", data)
        (self.mo2 / "mods" / "Mod A").mkdir()
        chosen, skipped = modops.patch_entries(self.ctx, ["Mod A"])
        self.assertEqual(([], "PREREQUISITE_MISSING"), (chosen, skipped[0]["reason"]))
        (self.mo2 / "mods" / "Mod B").mkdir()
        chosen, skipped = modops.patch_entries(self.ctx, ["Mod A", "Mod B"])
        self.assertEqual((["A+B Patch"], ["Mod A", "Mod B"], []), ([p["name"] for p in chosen], chosen[0]["after"], skipped))
        self.assertIn("mods/34567?tab=files&amp;file_id=89012", modops.nexus_click_page(chosen, self.base / "click.html").read_text(encoding="utf-8"))
        a, b = self.entry("Mod A", priority=0), self.entry("Mod B", priority=1)
        patch = self.entry("A+B Patch", priority=2, kind="direct", archive="patch.zip", url="https://example.org/patch.zip", sha256="f" * 64)
        self.catalog([a, b])
        cat = modops.load_json(self.base / "catalog.json")
        cat["patches"] = [{"requires_all": ["Mod A", "Mod B"], "patch": patch}]
        modops.write_json(self.base / "catalog.json", cat)
        for n in ("Mod A", "Mod B"):
            (self.mo2 / "mods" / n).mkdir(exist_ok=True)
            (self.mo2 / "mods" / n / "shared.dds").write_bytes(n.encode())
        modops.write_profile(self.ctx, [a, b])
        zp = self.base / "patch.zip"
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("Data/AB.esp", b"TES4" + bytes(200))
            z.writestr("Data/shared.dds", b"patched")
        with mock.patch.object(modops, "acquire", return_value={"A+B Patch": zp}):
            all_rows, rep = modops.run_conflicts(self.ctx, [a, b], fix=True, wait_seconds=0)
        self.assertEqual((3, True, "A+B Patch", True, True),
                         (len(all_rows), (self.mo2 / "mods" / "A+B Patch" / "AB.esp").is_file(), rep["file_overrides"][0]["winner"], "A+B Patch" in rep["selected_patches"], (self.ctx.profile_dir / "modops-conflicts.json").is_file()))

class NexusScaleSmoke(FakeMO2, unittest.TestCase):
    def test_batching_recheck_and_429_retry(self):
        entries, by_digest, calls = [], {}, []
        for i in range(25):
            entries.append(self.entry(f"Pack-{i}", kind="nexus", modid=100 + i, fileid=1000 + i, archive="placeholder.bin"))
            arc = self.ctx.downloads / f"Manual-{i}.zip"
            arc.write_bytes(b"PK" + bytes([i]) * 21)
            by_digest[modops.md5(arc)] = [{"modId": 100 + i, "fileId": 1000 + i}]
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: (self.assertLessEqual(len(ds), 12), calls.append(list(ds)), {d: by_digest[d] for d in ds})[-1]):
            resolved = modops.resolve_nexus(self.ctx, entries, wait_seconds=0)
        self.assertEqual((25, 3, 25, True), (len(resolved), len(calls), len(self.ctx.verified_nexus_md5), (self.ctx.downloads / ".modops-nexus-cache.json").is_file()))
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("should use unchanged cache")):
            self.assertEqual(set(resolved), set(modops.resolve_nexus(self.ctx, entries, wait_seconds=0)))
        row, arc = self.entry("Manual", kind="nexus", modid=99, fileid=111), self.base / "Manual.zip"
        with zipfile.ZipFile(arc, "w") as z:
            z.writestr("Data/file.txt", b"valid")
        self.ctx.verified_nexus_md5 = {"Manual": modops.md5(arc)}
        arc.write_bytes(arc.read_bytes() + b"swapped")
        with self.assertRaisesRegex(modops.ModopsError, "MD5 mismatch"):
            modops.install_one(self.ctx, row, arc)
        resp = mock.MagicMock(headers={"X-RL-Daily-Remaining": "10", "X-RL-Hourly-Remaining": "4"}, __enter__=lambda s: s, __exit__=lambda *_: False, read=lambda n: b'{"data":{"ok":true}}')
        modops._nexus_next_call = 0.0
        with mock.patch.object(modops.urllib.request, "urlopen", side_effect=[urllib.error.HTTPError(modops.NEXUS_API, 429, "limited", {"Retry-After": "0"}, None), resp]) as uo, \
             mock.patch.object(modops.time, "sleep", return_value=None) as sl:
            self.assertTrue(modops.nexus_query("query { ok }", {})["ok"] and uo.call_count == 2 and sl.called)
