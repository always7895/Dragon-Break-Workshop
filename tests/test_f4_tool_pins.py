"""F4: every executable tool go runs is SHA-256 pinned; overrides and .NET are checked."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
import modops_autogen
import modops_stability
import modops_toolpins as toolpins
import modops_xedit

LIVE_TOOLS = Path("E:/Modding/Skyrim/ModOps-Tools")
LIVE_MO2 = Path("E:/Modding/Skyrim/MO2")


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="f4-pins-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def tool(self, rel, data):
        path = self.base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def pin(self, name, data):
        """Pin the synthetic bytes in place of the real build for this test only."""
        row = dict(toolpins.TOOL_PINS[name], sha256={digest(data): "synthetic"})
        patcher = mock.patch.dict(toolpins.TOOL_PINS, {name: row})
        patcher.start()
        self.addCleanup(patcher.stop)

    def ctx(self):
        mo2 = self.base / "MO2"
        (mo2 / "mods").mkdir(parents=True, exist_ok=True)
        return argparse.Namespace(mo2=mo2, tools=self.base / "tools", seven_zip=None, pandora=None)


class WrongHash(Base):
    def test_unpinned_pgpatcher_is_refused_with_version_and_source(self):
        ctx = self.ctx()
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"tampered build")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.find_pgpatcher(ctx)
        message = str(caught.exception)
        self.assertIn("not a pinned build", message)
        self.assertIn("PGPatcher 2.4.0", message)
        self.assertIn("github.com/hakasapl/PGPatcher", message)

    def test_pinned_pgpatcher_is_preferred_over_an_unpinned_leftover(self):
        ctx = self.ctx()
        self.tool("MO2/mods/PGPatcher 2.5.0/PGPatcher/PGPatcher.exe", b"unknown newer build")
        good = self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"pinned build")
        for rel in ("dotnetlib/hostfxr.dll", "dotnetlib/coreclr.dll"):
            self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/" + rel, b"dll")
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/dotnetlib/PGMutagen.runtimeconfig.json",
                  json.dumps({"runtimeOptions": {"includedFrameworks": [
                      {"name": "Microsoft.NETCore.App", "version": "8.0.33"}]}}).encode())
        self.pin("pgpatcher", b"pinned build")
        self.assertEqual(good, modops.find_pgpatcher(ctx))

    def test_unpinned_installed_pandora_is_refused(self):
        ctx = self.ctx()
        self.tool(f"tools/pandora/{modops.PANDORA_TAG}/Pandora Behaviour Engine+.exe", b"swapped")
        with mock.patch.object(modops, "github_asset", side_effect=AssertionError("no download")), \
                self.assertRaises(modops.ModopsError) as caught:
            modops.ensure_pandora(ctx)
        self.assertIn("v5.0.0-beta", str(caught.exception))

    def test_unpinned_lod_and_easynpc_tools_are_refused(self):
        exe = self.tool("DynDOLOD/TexGenx64.exe", b"other TexGen")
        with self.assertRaises(toolpins.ToolPinError) as caught:
            toolpins.require("texgen", exe)
        self.assertIn("Alpha-221", str(caught.exception))
        npc = self.tool("EasyNPC/EasyNPC.exe", b"other EasyNPC")
        with self.assertRaisesRegex(toolpins.ToolPinError, "EasyNPC 0.9.6"):
            toolpins.require("easynpc", npc)

    def test_stale_xlodgen_copy_is_replaced_by_the_pinned_xedit(self):
        ctx = self.ctx()
        xedit = self.tool("tools/xEdit-4.1.5f/SSEEdit64.exe", b"pinned xedit")
        # Same size, different bytes: the old size-only check kept such a copy.
        self.tool("tools/xlodgen/xLODGen.exe", b"tampered xed")
        self.pin("xlodgen", b"pinned xedit")
        target = modops_autogen.prepare_xlodgen(ctx, lambda _ctx: xedit)
        self.assertEqual(b"pinned xedit", target.read_bytes())

    def test_unpinned_system_7zip_is_skipped_for_the_pinned_download(self):
        ctx = self.ctx()
        program_files = self.base / "pf"
        self.tool("pf/7-Zip/7z.exe", b"old 7-Zip")

        def fake_download(url, archive, sha):
            self.assertEqual(modops.SEVEN_ZIP["sha256"], sha)

        def fake_tar(cmd, **kwargs):
            self.tool("tools/7zip/x64/7za.exe", b"pinned 7za")
            return mock.Mock(returncode=0)

        self.pin("7zip", b"pinned 7za")
        with mock.patch.dict(os.environ, {"ProgramFiles": str(program_files)}), \
                mock.patch.dict(os.environ, {}, clear=False) as env, \
                mock.patch.object(modops.shutil, "which", return_value=None), \
                mock.patch.object(modops, "download_verified", side_effect=fake_download), \
                mock.patch.object(modops.subprocess, "run", side_effect=fake_tar), \
                mock.patch("builtins.print") as printed:
            env.pop("MODOPS_7Z", None)
            exe = modops.ensure_7zip(ctx)
        self.assertEqual(self.base / "tools/7zip/x64/7za.exe", exe)
        line = " ".join(str(c.args[0]) for c in printed.call_args_list)
        self.assertIn(f"local 7-Zip {program_files / '7-Zip' / '7z.exe'} (SHA-256 "
                      f"{digest(b'old 7-Zip')}) is unpinned", line)
        self.assertIn(f"using the pinned 7-Zip {modops.SEVEN_ZIP['version']} archive", line)
        self.assertIn(modops.SEVEN_ZIP["sha256"], line)

    def test_unpinned_local_7zip_names_the_pinned_one_used_instead(self):
        ctx = self.ctx()
        program_files = self.base / "pf"
        self.tool("tools/7zip/7za.exe", b"old 7za")
        pinned = self.tool("pf/7-Zip/7z.exe", b"pinned 7z")
        self.pin("7zip", b"pinned 7z")
        with mock.patch.dict(os.environ, {"ProgramFiles": str(program_files)}), \
                mock.patch.dict(os.environ, {}, clear=False) as env, \
                mock.patch.object(modops.shutil, "which", return_value=None), \
                mock.patch.object(modops, "download_verified", side_effect=AssertionError("no download")), \
                mock.patch("builtins.print") as printed:
            env.pop("MODOPS_7Z", None)
            self.assertEqual(pinned, modops.ensure_7zip(ctx))
        printed.assert_called_once()
        line = printed.call_args.args[0]
        self.assertIn(f"{self.base / 'tools/7zip/7za.exe'} (SHA-256 {digest(b'old 7za')}) is unpinned", line)
        self.assertIn(f"using the pinned 7-Zip {pinned}", line)


class EnvOverride(Base):
    CASES = (("MODOPS_7Z", "7zip"), ("MODOPS_PANDORA_EXE", "pandora"),
             ("MODOPS_PGPATCHER_EXE", "pgpatcher"), ("MODOPS_LOOT_EXE", "loot"),
             ("MODOPS_XEDIT_EXE", "xedit"))

    def test_every_override_with_a_wrong_hash_is_refused(self):
        exe = self.tool("elsewhere/tool.exe", b"not a pinned tool")
        for variable, name in self.CASES:
            with self.subTest(variable=variable), mock.patch.dict(os.environ, {variable: str(exe)}):
                with self.assertRaises(toolpins.ToolPinError) as caught:
                    toolpins.env_override(name)
                self.assertIn(variable + " override", str(caught.exception))
                self.assertIn(toolpins.TOOL_PINS[name]["version"], str(caught.exception))

    def test_callers_refuse_instead_of_falling_back(self):
        ctx = self.ctx()
        exe = self.tool("elsewhere/tool.exe", b"not a pinned tool")
        # A real pinned PGPatcher in mods must not be used silently when the override is wrong.
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"pinned build")
        self.pin("pgpatcher", b"pinned build")
        calls = ((modops.ensure_7zip, "MODOPS_7Z", modops.ModopsError),
                 (modops.ensure_pandora, "MODOPS_PANDORA_EXE", modops.ModopsError),
                 (modops.find_pgpatcher, "MODOPS_PGPATCHER_EXE", modops.ModopsError),
                 (modops.xedit_executable, "MODOPS_XEDIT_EXE", modops.ModopsError),
                 (modops_stability.ensure_loot, "MODOPS_LOOT_EXE", ValueError))
        for call, variable, error in calls:
            with self.subTest(variable=variable), mock.patch.dict(os.environ, {variable: str(exe)}):
                with self.assertRaisesRegex(error, "not a pinned build"):
                    call(ctx)
        missing = str(self.base / "absent.exe")
        with mock.patch.dict(os.environ, {"MODOPS_PGPATCHER_EXE": missing}), \
                self.assertRaisesRegex(modops.ModopsError, "is not a file"):
            modops.find_pgpatcher(ctx)

    def test_override_matching_a_pin_is_accepted(self):
        exe = self.tool("elsewhere/LOOT.exe", b"pinned loot")
        self.pin("loot", b"pinned loot")
        with mock.patch.dict(os.environ, {"MODOPS_LOOT_EXE": str(exe)}):
            self.assertEqual(exe, modops_stability.ensure_loot(self.ctx()))

    def test_rules_override_must_equal_the_repo_rules(self):
        pinned = ROOT / "config" / "modops-rules.json"
        other = self.tool("rules.json", b"{}")
        same = self.tool("copy.json", pinned.read_bytes())
        for path, refused in ((other, True), (self.base / "absent.json", True), (same, False)):
            ctx = argparse.Namespace(rules_file=path)
            with self.subTest(path=path.name):
                if refused:
                    with self.assertRaisesRegex(modops.ModopsError, "MODOPS_RULES override"):
                        modops.require_pinned_rules(ctx)
                else:
                    modops.require_pinned_rules(ctx)


class MissingDotnet(Base):
    def setUp(self):
        super().setUp()
        # Hermetic: the machine's registered .NET install location is not a test input.
        self.registered = None
        patcher = mock.patch.object(toolpins, "registered_install_location",
                                    side_effect=lambda: self.registered)
        patcher.start()
        self.addCleanup(patcher.stop)

    def pandora(self, version="10.0.0", **options):
        exe = self.tool("pandora/Pandora Behaviour Engine+.exe", b"pandora")
        framework = {"name": "Microsoft.NETCore.App", "version": version}
        framework.update(options.pop("framework_options", {}))
        self.tool("pandora/Pandora Behaviour Engine+.runtimeconfig.json", json.dumps(
            {"runtimeOptions": {"tfm": "net10.0", "framework": framework, **options}}).encode())
        return exe

    def dotnet(self, *versions, framework="Microsoft.NETCore.App", root="dotnet"):
        root = self.base / root
        for version in versions:
            (root / "shared" / framework / version).mkdir(parents=True, exist_ok=True)
        root.mkdir(exist_ok=True)
        return {"DOTNET_ROOT": str(root), "ProgramFiles": str(self.base / "no-program-files")}

    def test_missing_runtime_is_refused_with_the_download_step(self):
        exe = self.pandora()
        with self.assertRaises(toolpins.ToolPinError) as caught:
            toolpins.check_dotnet("pandora", exe, environ=self.dotnet("8.0.34"))
        message = str(caught.exception)
        self.assertIn("Microsoft.NETCore.App 10.0.0", message)
        self.assertIn("https://dotnet.microsoft.com/download/dotnet/10.0", message)
        self.assertIn("winget install Microsoft.DotNet.Runtime.10", message)

    def test_older_patch_of_the_same_major_is_refused_and_newer_accepted(self):
        exe = self.pandora(version="10.0.5")
        with self.assertRaises(toolpins.ToolPinError):
            toolpins.check_dotnet("pandora", exe, environ=self.dotnet("10.0.3", "11.0.0"))
        row = toolpins.check_dotnet("pandora", exe, environ=self.dotnet("10.0.15"))
        self.assertEqual("10.0.15", row["frameworks"][0]["found"])

    def test_bundled_runtime_files_missing_is_refused(self):
        exe = self.tool("PGPatcher/PGPatcher.exe", b"pg")
        with self.assertRaisesRegex(toolpins.ToolPinError, "dotnetlib/hostfxr.dll"):
            toolpins.check_dotnet("pgpatcher", exe)
        npc = self.tool("EasyNPC/EasyNPC.exe", b"npc")
        with self.assertRaisesRegex(toolpins.ToolPinError, "coreclr.dll"):
            toolpins.check_dotnet("easynpc", npc)

    def test_ensure_pandora_refuses_without_runtime(self):
        ctx = self.ctx()
        data = b"pinned pandora"
        exe = self.tool(f"tools/pandora/{modops.PANDORA_TAG}/Pandora Behaviour Engine+.exe", data)
        exe.with_name("Pandora Behaviour Engine+.runtimeconfig.json").write_text(json.dumps(
            {"runtimeOptions": {"framework": {"name": "Microsoft.NETCore.App", "version": "10.0.0"}}}))
        self.pin("pandora", data)
        with mock.patch.dict(os.environ, self.dotnet()), \
                self.assertRaisesRegex(modops.ModopsError, "dotnet.microsoft.com/download/dotnet/10.0"):
            modops.ensure_pandora(ctx)

    def test_registered_install_location_is_a_root(self):
        exe = self.pandora()
        custom = self.base / "custom-dotnet"
        (custom / "shared" / "Microsoft.NETCore.App" / "10.0.2").mkdir(parents=True)
        environ = {"ProgramFiles": str(self.base / "no-program-files")}
        with self.assertRaises(toolpins.ToolPinError):
            toolpins.check_dotnet("pandora", exe, environ=environ)
        self.registered = str(custom)
        row = toolpins.check_dotnet("pandora", exe, environ=environ)
        self.assertEqual("10.0.2", row["frameworks"][0]["found"])
        # The same folder reached twice (registry and Program Files) is one root.
        environ["ProgramFiles"] = str(self.base)
        self.registered = str(self.base / "dotnet")
        self.assertEqual(1, len(toolpins.dotnet_roots(environ)))

    def test_roll_forward_policy_is_honoured(self):
        cases = (  # (policy, installed, accepted)
            ("Minor", "11.0.0", False), ("Minor", "10.1.0", True),
            ("Major", "11.0.0", True), ("LatestMajor", "12.0.1", True),
            ("LatestPatch", "10.1.0", False), ("LatestPatch", "10.0.9", True),
            ("Disable", "10.0.9", False), ("Disable", "10.0.5", True))
        for policy, installed, accepted in cases:
            with self.subTest(policy=policy, installed=installed):
                exe = self.pandora(version="10.0.5", rollForward=policy)
                environ = self.dotnet(installed, root=f"dotnet-{policy}-{installed}")
                if accepted:
                    row = toolpins.check_dotnet("pandora", exe, environ=environ)
                    self.assertEqual(installed, row["frameworks"][0]["found"])
                    self.assertEqual(policy, row["frameworks"][0]["roll_forward"])
                else:
                    with self.assertRaisesRegex(toolpins.ToolPinError, f"rollForward {policy}"):
                        toolpins.check_dotnet("pandora", exe, environ=environ)

    def test_framework_roll_forward_overrides_the_runtime_option(self):
        exe = self.pandora(version="10.0.5", rollForward="LatestMajor",
                           framework_options={"rollForward": "LatestPatch"})
        with self.assertRaisesRegex(toolpins.ToolPinError, "rollForward LatestPatch"):
            toolpins.check_dotnet("pandora", exe, environ=self.dotnet("11.0.0"))
        bad = self.pandora(rollForward="Sideways")
        with self.assertRaisesRegex(toolpins.ToolPinError, "unknown rollForward 'Sideways'"):
            toolpins.check_dotnet("pandora", bad, environ=self.dotnet("10.0.15"))

    def test_prerelease_runtime_only_for_a_prerelease_request(self):
        exe = self.pandora(version="10.0.0")
        with self.assertRaises(toolpins.ToolPinError):
            toolpins.check_dotnet("pandora", exe, environ=self.dotnet("10.0.1-rc.1.25451.107"))
        preview = self.pandora(version="11.0.0-preview.2")
        row = toolpins.check_dotnet("pandora", preview, environ=self.dotnet(
            "11.0.0-preview.10.1", "11.0.0-preview.1"))
        self.assertEqual("11.0.0-preview.10.1", row["frameworks"][0]["found"])
        self.assertLess(toolpins._version_key("10.0.0-rc.2"), toolpins._version_key("10.0.0"))
        self.assertLess(toolpins._version_key("10.0.0-rc.2"), toolpins._version_key("10.0.0-rc.10"))


class OneTable(unittest.TestCase):
    def test_other_pins_agree_with_the_table(self):
        self.assertIn(modops_xedit.PIN["exe_sha256"], toolpins.TOOL_PINS["xedit"]["sha256"])
        self.assertIn(modops_xedit.PIN["exe_sha256"], toolpins.TOOL_PINS["xlodgen"]["sha256"])
        catalogue = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        self.assertIn(catalogue["grass_generator"]["exe_sha256"], toolpins.TOOL_PINS["fasterngio"]["sha256"])
        self.assertIn(catalogue["build_pipeline"]["bodyslide"]["tool_sha256"],
                      toolpins.TOOL_PINS["bodyslide"]["sha256"])


@unittest.skipUnless(LIVE_TOOLS.is_dir() and LIVE_MO2.is_dir(), "live ModOps-Tools not present")
class LiveToolSet(unittest.TestCase):
    """Read-only: the installed tools on this machine pass every pin and .NET check."""

    LIVE = {
        "pandora": LIVE_TOOLS / "pandora/v5.0.0-beta/Pandora Behaviour Engine+.exe",
        "loot": LIVE_TOOLS / "loot/loot_0.29.2-0-g0402143_0.29.2/LOOT.exe",
        "xedit": LIVE_TOOLS / "xEdit-4.1.5f/SSEEdit64.exe",
        "xlodgen": LIVE_TOOLS / "xlodgen/xLODGen.exe",
        "texgen": LIVE_MO2 / "mods/DynDOLOD 3 Standalone Alpha-221.1/DynDOLOD/TexGenx64.exe",
        "dyndolod": LIVE_MO2 / "mods/DynDOLOD 3 Standalone Alpha-221.1/DynDOLOD/DynDOLODx64.exe",
        "pgpatcher": LIVE_MO2 / "mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe",
        "easynpc": LIVE_MO2 / "tools/EasyNPC-0.9.6/EasyNPC.exe",
        "bodyslide": LIVE_MO2 / "mods/BodySlide and Outfit Studio 6.1.0/CalienteTools/BodySlide/BodySlide.exe",
        "7zip": Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip/7z.exe",
    }

    def test_live_tools_pass(self):
        for name, exe in self.LIVE.items():
            with self.subTest(tool=name):
                toolpins.require(name, exe)
                toolpins.check_dotnet(name, exe)


if __name__ == "__main__":
    unittest.main()
