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
                    "Monitor221hz/Pandora-Behaviour-Engine-Plus":"v4.4.0-beta",
                    "ModOrganizer2/modorganizer":"v2.5.0",
                    "ianpatt/skse64":"v2.3.1"}[repo]
        observed = modops.detect_updates(self.ctx, rows,
                                          nexus_lookup=nexus, github_lookup=github)
        changes = {x["name"]:x for x in observed if x["source"] in ("nexus","github")}
        self.assertEqual(5, changes["Nexus"]["fileid"])
        self.assertEqual("v2.0", changes["Github"]["tag"])
        self.assertEqual({"7-Zip","Pandora","MO2","SKSE"},
                         {x["name"] for x in observed if x["source"]=="tool"})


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
