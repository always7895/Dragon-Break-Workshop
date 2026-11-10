import unittest
from fixture import FakeMO2, modops


class UpdateSmoke(FakeMO2, unittest.TestCase):
    def test_mocked_github_nexus_update_detection(self):
        rows = [self.entry("Nexus", kind="nexus", modid=123, fileid=4,
                           file_name="Nexus", version="1.0"),
                self.entry("Github", kind="github", repo="owner/repo", tag="v1.0",
                           archive="asset.zip", version="1.0")]
        def nexus(mid):
            self.assertEqual(123, mid)
            return [{"fileId":5,"name":"Nexus release","version":"2.0","category":"MAIN"}]
        def github(repo):
            return {"owner/repo":"v2.0",
                    "ip7z/7zip":"26.06",
                    "Monitor221hz/Pandora-Behaviour-Engine-Plus":"v5.0.0-beta",
                    "ModOrganizer2/modorganizer":"v2.5.0",
                    "ianpatt/skse64":"v2.3.1"}[repo]
        observed = modops.detect_updates(self.ctx, rows,
                                          nexus_lookup=nexus, github_lookup=github)
        changes = {x["name"]:x for x in observed if x["source"] in ("nexus","github")}
        self.assertEqual(5, changes["Nexus"]["fileid"])
        self.assertEqual(("Nexus release", "2.0"),
                         (changes["Nexus"]["file_name"], changes["Nexus"]["file_version"]))
        self.assertEqual("v2.0", changes["Github"]["tag"])
        self.assertEqual({"7-Zip","Pandora","MO2","SKSE"},
                         {x["name"] for x in observed if x["source"]=="tool"})


    def test_apply_update_persists_new_metadata_with_catalogue_serializer(self):
        import contextlib
        import io
        import json
        from unittest import mock

        old = self.entry("Nexus", kind="nexus", modid=123, fileid=4,
                         file_name="Nexus 2K", file_version="1.0", version="1.0",
                         archive="old-2k.7z")
        self.catalog([old])
        original = self.ctx.catalogue.read_bytes()
        self.args.apply = True
        change = {"name": "Nexus", "source": "nexus", "installed": "1.0",
                  "available": "2.0", "modid": 123, "fileid": 5,
                  "file_name": "Nexus 4K", "file_version": "2.0", "entry": old}
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            for name, kwargs in [
                ("detect_updates", {"return_value": [change]}),
                ("require_owned_profile", {}),
                ("file_version", {"return_value": modops.RUNTIME}),
                ("ensure_7zip", {"return_value": self.base / "7z.exe"}),
                ("needs_pandora", {"return_value": False}),
                ("snapshot", {"return_value": self.base / "snapshot"}),
                ("acquire", {"return_value": {"Nexus": self.base / "incoming.7z"}}),
                ("install_one", {}),
                ("write_profile", {}),
                ("run_conflicts", {"return_value": ([old], {})}),
                ("generate", {"return_value": False}),
                ("localize", {}),
            ]:
                stack.enter_context(mock.patch.object(modops, name, **kwargs))
            self.assertEqual(0, modops.run_update(self.args))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertEqual((5, "2.0", "Nexus 4K", "2.0", ""),
                         tuple(saved[k] for k in ("fileid", "version",
                                                  "file_name", "file_version", "archive")))
        self.assertEqual(
            json.dumps(modops.load_json(self.ctx.catalogue), indent=1, ensure_ascii=False) + "\n",
            self.ctx.catalogue.read_text(encoding="utf-8"))
        backups = list(self.ctx.catalogue.parent.glob(self.ctx.catalogue.name + ".backup-*"))
        self.assertEqual(1, len(backups))
        self.assertEqual(original, backups[0].read_bytes())

    def test_github_release_update_asset_is_version_matched_and_hashed(self):
        from unittest import mock
        fake = {"tag_name": "v2.0",
                "assets": [
                    {"name": "tool-v2.0.7z", "digest": "sha256:" + "a"*64,
                     "browser_download_url": "https://github.com/owner/repo/releases/download/v2.0/tool-v2.0.7z"},
                    {"name": "other-v2.0.7z", "digest": "sha256:" + "b"*64,
                     "browser_download_url": "https://github.com/owner/repo/releases/download/v2.0/other-v2.0.7z"},
                ]}
        with mock.patch.object(modops, "request_json", return_value=fake):
            chosen = modops.github_asset("owner/repo", "v2.0", previous="tool-v1.0.7z")
        self.assertEqual("tool-v2.0.7z", chosen["name"])
        self.assertEqual("a"*64, chosen["sha256"])


if __name__ == "__main__":
    unittest.main()
