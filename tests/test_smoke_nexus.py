import unittest
import zipfile
import urllib.error
from unittest import mock
from fixture import FakeMO2, modops


class NexusManualSmoke(FakeMO2, unittest.TestCase):
    def test_click_page_links_and_md5_identification_no_network(self):
        row = self.entry("Target", kind="nexus", modid=12345, fileid=67890,
                         archive="old-placeholder.bin")
        page = modops.nexus_click_page([row], self.base / "click.html")
        text = page.read_text(encoding="utf-8")
        self.assertIn("mods/12345?tab=files&amp;file_id=67890", text)
        self.assertIn("Slow Download", text)
        self.assertNotIn("<script", text.lower())
        archive = self.mo2 / "downloads" / "manual-download.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/sample.esp", b"TES4")
        calls = []
        def lookup(md5):
            calls.append(md5)
            return [{"modId":12345,"fileId":67890}]
        resolved = modops.identify_nexus_downloads([row], self.mo2 / "downloads", lookup)
        self.assertEqual(archive, resolved[(12345,67890)])
        self.assertEqual([modops.md5(archive)], calls)


class NexusFileIdSmoke(FakeMO2, unittest.TestCase):
    def test_unambiguous_nexus_fileid_and_ambiguous_refusal(self):
        row = self.entry("Unknown", kind="nexus", modid=456, fileid=None,
                         file_name="Foo Release", file_version="1.2")
        files = [{"fileId": 890, "name": "Foo Release", "version": "1.2"},
                 {"fileId": 891, "name": "Other", "version": "1.2"}]
        out = modops.exact_nexus_file(row, lambda mid: files)
        self.assertEqual(890, out["fileid"])
        self.assertIsNone(row["fileid"])
        with self.assertRaisesRegex(modops.ModopsError, "exact Nexus file ID unresolved"):
            modops.exact_nexus_file(row, lambda mid: files + [{
                "fileId": 892, "name": "Foo Release - Alternative", "version": "1.2"
            }])


class CataloguePatchSmoke(FakeMO2, unittest.TestCase):
    def test_patch_selected_only_when_both_mods_installed(self):
        base = [self.entry("Mod A"), self.entry("Mod B")]
        source = {"name": "A+B Patch", "kind": "nexus", "modid": 34567, "fileid": 89012,
                  "archive": "patch.zip", "version": "1", "plugins": ["AB.esp"]}
        self.catalog(base)
        data = modops.load_json(self.base / "catalog.json")
        data["patches"] = [{"requires-all": ["Mod A", "Mod B"], "patch": source}]
        modops.write_json(self.base / "catalog.json", data)
        (self.mo2 / "mods" / "Mod A").mkdir()
        chosen, skipped = modops.patch_entries(self.ctx, ["Mod A"])
        self.assertFalse(chosen)
        self.assertEqual("PREREQUISITE_MISSING", skipped[0]["reason"])
        (self.mo2 / "mods" / "Mod B").mkdir()
        chosen, skipped = modops.patch_entries(self.ctx, ["Mod A", "Mod B"])
        self.assertEqual(["A+B Patch"], [p["name"] for p in chosen])
        self.assertEqual(["Mod A", "Mod B"], chosen[0]["after"])
        self.assertFalse(skipped)
        page = modops.nexus_click_page(chosen, self.base / "click.html")
        self.assertIn("mods/34567?tab=files&amp;file_id=89012", page.read_text(encoding="utf-8"))

    def test_fix_installs_selected_patch_and_writes_report(self):
        from unittest import mock
        import zipfile
        a = self.entry("Mod A", priority=0)
        b = self.entry("Mod B", priority=1)
        patch = self.entry("A+B Patch", priority=2, kind="direct",
                           archive="patch.zip", url="https://example.org/patch.zip",
                           sha256="f"*64)
        self.catalog([a,b])
        catalog = modops.load_json(self.base/"catalog.json")
        catalog["patches"] = [{"requires_all":["Mod A","Mod B"],"patch":patch}]
        modops.write_json(self.base/"catalog.json", catalog)
        for name in ("Mod A","Mod B"):
            folder = self.mo2 / "mods" / name
            folder.mkdir()
            (folder/"shared.dds").write_bytes(name.encode())
        modops.write_profile(self.ctx, [a,b])
        zip_path = self.base / "patch.zip"
        with zipfile.ZipFile(zip_path,"w") as z:
            z.writestr("Data/AB.esp", b"TES4"+bytes(200))
            z.writestr("Data/shared.dds", b"patched")
        with mock.patch.object(modops,"acquire",return_value={"A+B Patch":zip_path}):
            all_rows, report = modops.run_conflicts(self.ctx,[a,b],fix=True,wait_seconds=0)
        self.assertEqual(3,len(all_rows))
        self.assertTrue((self.mo2/"mods"/"A+B Patch"/"AB.esp").is_file())
        self.assertEqual("A+B Patch",report["file_overrides"][0]["winner"])
        self.assertIn("A+B Patch",report["selected_patches"])
        self.assertTrue((self.ctx.profile_dir/"modops-conflicts.json").is_file())


class NexusPatchWaitingSmoke(FakeMO2, unittest.TestCase):
    def test_patch_wait_page_is_generated_without_web_download(self):
        patch=self.entry("Manual Patch",kind="nexus",modid=200,fileid=300,
                         archive="old-place-holder.bin")
        with self.assertRaisesRegex(modops.ModopsError,"waiting for 1 manually clicked Nexus downloads"):
            modops.resolve_nexus(self.ctx,[patch],wait_seconds=0)
        page=self.ctx.downloads/"modops-nexus-click.html"
        self.assertTrue(page.is_file())
        self.assertIn("mods/200?tab=files&amp;file_id=300",page.read_text(encoding="utf-8"))


class NexusScaleSmoke(FakeMO2, unittest.TestCase):
    def test_twenty_five_archives_are_batched_and_cached(self):
        entries=[]
        by_digest={}
        for i in range(25):
            row=self.entry(f"Pack-{i}",kind="nexus",modid=100+i,fileid=1000+i,
                           archive="placeholder.bin")
            entries.append(row)
            archive=self.ctx.downloads/f"Manual-{i}.zip"
            archive.write_bytes(b"PK"+bytes([i])+bytes([i])*20)
            by_digest[modops.md5(archive)]=[{"modId":100+i,"fileId":1000+i}]
        calls=[]
        def batch(digests):
            self.assertLessEqual(len(digests),12)
            calls.append(list(digests))
            return {digest:by_digest[digest] for digest in digests}
        with mock.patch.object(modops,"nexus_hash_batch",side_effect=batch):
            resolved=modops.resolve_nexus(self.ctx,entries,wait_seconds=0)
        self.assertEqual(25,len(resolved))
        self.assertEqual(3,len(calls))
        self.assertEqual(25,len(self.ctx.verified_nexus_md5))
        self.assertTrue((self.ctx.downloads/".modops-nexus-cache.json").is_file())
        with mock.patch.object(modops,"nexus_hash_batch",
                               side_effect=AssertionError("should use unchanged cache")):
            again=modops.resolve_nexus(self.ctx,entries,wait_seconds=0)
        self.assertEqual(set(again),set(resolved))

    def test_nexus_archive_md5_is_rechecked_before_install(self):
        row=self.entry("Manual",kind="nexus",modid=99,fileid=111)
        archive=self.base/"Manual.zip"
        with zipfile.ZipFile(archive,"w") as z:z.writestr("Data/file.txt",b"valid")
        self.ctx.verified_nexus_md5={"Manual":modops.md5(archive)}
        archive.write_bytes(archive.read_bytes()+b"swapped")
        with self.assertRaisesRegex(modops.ModopsError,"MD5 mismatch"):
            modops.install_one(self.ctx,row,archive)

    def test_nexus_http_429_retries_then_accepts_valid_metadata(self):
        class Response:
            headers={"X-RL-Daily-Remaining":"10","X-RL-Hourly-Remaining":"4"}
            def __enter__(self): return self
            def __exit__(self,*_): return False
            def read(self,n): return b'{"data":{"ok":true}}'
        limited=urllib.error.HTTPError(modops.NEXUS_API,429,"limited",
                                       {"Retry-After":"0"},None)
        modops._nexus_next_call=0.0
        with mock.patch.object(modops.urllib.request,"urlopen",
                side_effect=[limited,Response()]) as urlopen, \
             mock.patch.object(modops.time,"sleep",return_value=None) as sleep:
            result=modops.nexus_query("query { ok }",{})
        self.assertTrue(result["ok"])
        self.assertEqual(2,urlopen.call_count)
        self.assertTrue(sleep.called)


if __name__ == "__main__":
    unittest.main()
