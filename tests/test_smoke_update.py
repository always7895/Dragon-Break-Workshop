import contextlib
import io
import json
import unittest
from unittest import mock

from fixture import FakeMO2, modops

class UpdateSmoke(FakeMO2, unittest.TestCase):
    def test_mocked_github_nexus_update_and_asset_matching(self):
        rows = [
            self.entry("Nexus", kind="nexus", modid=123, fileid=4, file_name="Nexus", version="1.0"),
            self.entry("Github", kind="github", repo="owner/repo", tag="v1.0", archive="asset.zip", version="1.0"),
        ]
        nexus = lambda mid: (self.assertEqual(123, mid),
                             [{"fileId": 5, "name": "Nexus release", "version": "2.0", "category": "MAIN"}])[1]
        github = lambda repo: {
            "owner/repo": "v2.0", "ip7z/7zip": "26.06",
            "Monitor221hz/Pandora-Behaviour-Engine-Plus": "v5.0.0-beta",
            "ModOrganizer2/modorganizer": "v2.5.0", "ianpatt/skse64": "v2.3.1",
            "loot/loot": "0.29.2", "TES5Edit/TES5Edit": "xedit-4.1.5f", "hakasapl/PGPatcher": "2.5.0",
            "panthuncia/FasterNGIO": "1.6", "ousnius/BodySlide-and-Outfit-Studio": "v6.1.0", "Mutagen-Modding/Synthesis": "0.36.6",
        }[repo]
        observed = modops.detect_updates(self.ctx, rows, nexus_lookup=nexus, github_lookup=github)
        changes = {x["name"]: x for x in observed if x["source"] in ("nexus", "github")}
        self.assertEqual((5, "Nexus release", "2.0", "v2.0"),
                         (changes["Nexus"]["fileid"], changes["Nexus"]["file_name"],
                          changes["Nexus"]["file_version"], changes["Github"]["tag"]))
        tools = {x["name"]: x for x in observed if x["source"] == "tool"}
        self.assertEqual({"7-Zip", "Pandora", "MO2", "SKSE", "LOOT", "xEdit", "PGPatcher", "FasterNGIO", "BodySlide", "Synthesis"}, set(tools))
        self.assertTrue(tools["PGPatcher"]["update"])
        self.catalog([])
        self.args.include_tools, self.args.apply = True, False
        with mock.patch.object(modops, "detect_updates", return_value=observed), contextlib.redirect_stdout(io.StringIO()):
            modops.run_update(self.args)
        self.assertIn("PGPatcher", {x["name"] for x in modops.load_json(self.mo2 / "modops" / "tool-updates.json")["updates"]})
        fake = {"tag_name": "v2.0", "assets": [
            {"name": f"{p}-v2.0.7z", "digest": f"sha256:{c * 64}",
             "browser_download_url": f"https://github.com/owner/repo/releases/download/v2.0/{p}-v2.0.7z"}
            for p, c in (("tool", "a"), ("other", "b"))]}
        with mock.patch.object(modops, "request_json", return_value=fake):
            chosen = modops.github_asset("owner/repo", "v2.0", previous="tool-v1.0.7z")
        self.assertEqual(("tool-v2.0.7z", "a" * 64), (chosen["name"], chosen["sha256"]))

    def test_version_newer_orders_trailing_patch_letters(self):
        for new, old, expected in (("xedit-4.1.5g", "4.1.5f", True), ("4.1.5f", "4.1.5g", False), ("4.1.5f", "4.1.5", True),
                                   ("4.1.5f", "4.1.5f", False), ("4.1.6", "4.1.5g", True), ("1.7.104", "1.7.99", True),
                                   ("v2.5.2", "2.5.1", True), ("5.0.0-beta", "5.0.0", False), ("0.6.3rc2", "0.6.3rc1", True)):
            with self.subTest(new=new, old=old): self.assertIs(expected, modops.version_newer(new, old))
        files = [{"fileId": i, "name": "Mod", "version": v, "category": "MAIN"} for i, v in ((5, "1.0b"), (6, "1.0c"))]
        rows = modops.detect_updates(self.ctx, [self.entry("Mod", kind="nexus", modid=1, fileid=4, version="1.0a")],
                                     nexus_lookup=lambda _mid: files, github_lookup=lambda _repo: "0")
        self.assertEqual([6], [r["fileid"] for r in rows if r["source"] == "nexus"])
        self.assertEqual({"SKSE": "2.3.1", "Synthesis": "0.36.6"}, {r["name"]: r["installed"] for r in rows if r["name"] in ("SKSE", "Synthesis")})

    def test_apply_update_persists_new_metadata_with_catalogue_serializer(self):
        old = self.entry("Nexus", kind="nexus", modid=123, fileid=4,
                         file_name="Nexus 2K", file_version="1.0", version="1.0", archive="old-2k.7z")
        self.catalog([old])
        original = self.ctx.catalogue.read_bytes()
        self.args.apply = True
        change = {"name": "Nexus", "source": "nexus", "installed": "1.0", "available": "2.0",
                  "modid": 123, "fileid": 5, "file_name": "Nexus 4K", "file_version": "2.0", "entry": old}
        patches = (
            ("detect_updates", {"return_value": [change]}), ("require_owned_profile", {}),
            ("file_version", {"return_value": modops.RUNTIME}), ("ensure_7zip", {"return_value": self.base / "7z.exe"}),
            ("needs_pandora", {"return_value": False}), ("snapshot", {"return_value": self.base / "snapshot"}),
            ("acquire", {"return_value": {"Nexus": self.base / "incoming.7z"}}), ("install_one", {}),
            ("write_profile", {}), ("run_conflicts", {"return_value": ([old], {})}),
            ("generate", {"return_value": False}), ("localize", {}),
        )
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            for name, kw in patches:
                stack.enter_context(mock.patch.object(modops, name, **kw))
            self.assertEqual(0, modops.run_update(self.args))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertEqual((5, "2.0", "Nexus 4K", "2.0", ""),
                         tuple(saved[k] for k in ("fileid", "version", "file_name", "file_version", "archive")))
        self.assertEqual(json.dumps(modops.load_json(self.ctx.catalogue), indent=1, ensure_ascii=False) + "\n",
                         self.ctx.catalogue.read_text(encoding="utf-8"))
        backups = list(self.ctx.catalogue.parent.glob(self.ctx.catalogue.name + ".backup-*"))
        self.assertEqual((1, original), (len(backups), backups[0].read_bytes()))
