import contextlib
import io
import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops

class UpdateSmoke(FakeMO2, unittest.TestCase):
    def test_mocked_github_nexus_update_and_asset_matching(self):
        rows = [
            self.entry("Nexus", kind="nexus", modid=123, fileid=4, file_name="Nexus", version="1.0"),
            self.entry("Github", kind="github", repo="owner/repo", tag="v1.0", archive="asset.zip", version="1.0"),
        ]
        nexus = lambda mid: [{"fileId": 5, "name": "Nexus release", "version": {123: "2.0", 30379: "2.3.1", 68518: "3.0"}[mid], "category": "MAIN"}]
        github = lambda repo: {
            "owner/repo": "v2.0", "ip7z/7zip": "26.06",
            "Monitor221hz/Pandora-Behaviour-Engine-Plus": "v5.0.0-beta",
            "ModOrganizer2/modorganizer": "v2.5.0", "sheson/xLODGen": "v132", "focustense/easymod": "v0.9.7",
            "loot/loot": "0.29.2", "TES5Edit/TES5Edit": "xedit-4.1.5f", "hakasapl/PGPatcher": "2.7.0",
            "panthuncia/FasterNGIO": "1.6", "ousnius/BodySlide-and-Outfit-Studio": "v6.1.0",
        }[repo]
        observed = modops.detect_updates(self.ctx, rows, nexus_lookup=nexus, github_lookup=github)
        changes = {x["name"]: x for x in observed if x["source"] in ("nexus", "github")}
        self.assertEqual((5, "Nexus release", "2.0", "v2.0"),
                         (changes["Nexus"]["fileid"], changes["Nexus"]["file_name"],
                          changes["Nexus"]["file_version"], changes["Github"]["tag"]))
        tools = {x["name"]: x for x in observed if x["source"] == "tool"}
        self.assertEqual({e["label"] for e in modops.tool_engine.load_tool_registry().values()}, set(tools))
        self.assertEqual({"PGPatcher", "EasyNPC"}, {n for n, row in tools.items() if row["update"]})
        self.assertEqual(("nexus/30379", "2.3.1", "unknown"), (tools["SKSE64"]["repo"], tools["SKSE64"]["available"], tools["Python (embedded)"]["available"]))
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
        self.assertEqual({"SKSE64": "2.3.1"}, {r["name"]: r["installed"] for r in rows if r["name"] == "SKSE64"})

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

    def test_weekly_update_leaves_self_renewed_tools_alone_and_pins_a_clicked_one(self):
        rows = [self.entry("PGPatcher 2.4.0", kind="github", repo="hakasapl/PGPatcher"), self.entry("BodySlide", kind="nexus", modid=201)]
        self.catalog(rows)
        self.args.apply = self.args.weekly = True
        found = [{"name": e["name"], "source": e["kind"], "installed": "1.0", "available": "9.0", "tag": "9.0", "entry": e} for e in rows]
        off = {n: mock.DEFAULT for n in ("require_owned_profile", "snapshot", "install_one", "write_profile", "generate", "localize", "discard_spent", "ensure_7zip")}
        def acquire(ctx, updated, on_ready, **kw): return [on_ready(e, self.base / "a.7z") for e in updated] and {e["name"]: self.base / "a.7z" for e in updated}
        with mock.patch.multiple(modops, **off), mock.patch.object(modops, "detect_updates", return_value=found), mock.patch("modops_sources.resolve_preferred_source", return_value={}), mock.patch.object(modops, "file_version", return_value=modops.RUNTIME), \
                mock.patch.object(modops, "run_conflicts", return_value=([], {})), mock.patch.object(modops, "acquire", side_effect=acquire), mock.patch.object(modops.toolpins, "renew") as renew, mock.patch.object(modops.toolpins, "adopt") as adopt, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.run_update(self.args))
        self.assertEqual((1, [("BodySlide", "9.0")]), (renew.call_count, [(c.args[1]["name"], c.args[1]["version"]) for c in adopt.call_args_list]))

    def test_missing_dotnet_is_provisioned_once_and_other_errors_pass_through(self):
        import modops_bootstrap
        for text, runs in (("needs X 10.0.0, which is not installed; download", 1), ("SHA-256 mismatch", 0)):
            fn = mock.Mock(side_effect=[modops.ModopsError(text), "ok"])
            with self.subTest(text), mock.patch.object(modops_bootstrap, "ensure_dotnet") as ensure:
                if runs: self.assertEqual("ok", modops.with_dotnet(self.ctx, fn))
                else: self.assertRaisesRegex(modops.ModopsError, text, modops.with_dotnet, self.ctx, fn)
                self.assertEqual(runs, ensure.call_count)

    def test_registry_tool_runs_skips_restores_and_never_downloads_nexus(self):
        tool = {"label": "Tool", "enabled": True, "exe": "Tool.exe", "pin": {}, "run": {"argv": ["-o", "{output}"], "output_mod": "Tool Output", "require": ["a.txt"]},
                "source": {"kind": "github", "repo": "o/r", "tag": "v1", "asset": "Tool.zip", "sha256": "a" * 64}}
        archive, out, runs = self.base / "Tool.zip", self.mo2 / "mods" / "Tool Output", []
        with zipfile.ZipFile(archive, "w") as z: z.writestr("bin/Tool.exe", b"tool")
        main = self.entry("Main")
        (mesh := self.mo2 / "mods" / "Main" / "meshes" / "a.nif").parent.mkdir(parents=True)
        mesh.write_text("1", encoding="utf-8")
        self.catalog([main])
        def run(ctx, exe, argv, label, timeout):
            self.assertEqual([], list(out.glob("*")))  # the old output is never an input
            runs.append(argv)
            if text: Path(argv[1], "a.txt").write_text(text, encoding="utf-8")
        go = lambda version="1": (version == "1" or mesh.write_text("version " + version, encoding="utf-8"), modops.run_registry_tools(self.ctx, [main]))[1]
        with mock.patch.object(modops.tool_engine, "load_tool_registry", return_value={"tool": tool}), mock.patch.dict(modops.toolpins.TOOL_PINS, {"tool": {"label": "Tool", "version": "1", "source": "x", "sha256": {}}}), \
                mock.patch.object(modops, "download_verified", return_value=archive) as fetch, mock.patch.object(modops, "run_mo2_generator", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            modops.write_profile(self.ctx, [main])
            text = "one"
            self.assertEqual((True, False, 1, 1), (go(), go(), len(runs), fetch.call_count))
            self.assertIn("+Tool Output", modops.read_modlist_lines(self.ctx.profile_dir))
            self.assertIn("tool output", modops._prune_plan(self.ctx, [main], False)[0])
            (out / "a.txt").write_text("edited", encoding="utf-8")
            self.assertEqual((True, "one"), (go(), (out / "a.txt").read_text(encoding="utf-8")))
            text = ""
            self.assertRaisesRegex(modops.ModopsError, "output files", go, "2")
            self.assertEqual(("one", ["Main", "Tool Output"]), ((out / "a.txt").read_text(encoding="utf-8"), sorted(p.name for p in out.parent.iterdir() if not p.name.endswith("_separator"))))
            (out / ".modops-generate.json").unlink()
            self.assertRaisesRegex(modops.ModopsError, "non-owned", go)
            tool["source"] = {"kind": "nexus", "modid": 1}
            modops._rmtree(self.ctx.tools / "tool")
            self.assertRaisesRegex(modops.ModopsError, "owner click", modops.ensure_registry_tool, self.ctx, "tool", tool)
            self.assertEqual(1, fetch.call_count)
