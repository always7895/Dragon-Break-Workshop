"""F4: every executable tool go runs is SHA-256 pinned; overrides and .NET are checked."""
import argparse, hashlib, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops, modops_autogen, modops_toolpins as toolpins, modops_xedit
digest = lambda data: hashlib.sha256(data).hexdigest()
class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="f4-pins-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
    def tool(self, rel, data):
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p
    def pin(self, name, data):
        p = mock.patch.dict(toolpins.TOOL_PINS, {name: dict(toolpins.TOOL_PINS[name], sha256={digest(data): "synthetic"})})
        p.start()
        self.addCleanup(p.stop)
    def ctx(self):
        mo2 = self.base / "MO2"
        (mo2 / "mods").mkdir(parents=True, exist_ok=True)
        return argparse.Namespace(mo2=mo2, tools=self.base / "tools", seven_zip=None, pandora=None)
class WrongHashAndOverrides(Base):
    def test_wrong_hashes_and_fallbacks(self):
        ctx = self.ctx()
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"tampered build")
        offline = mock.patch.object(modops, "download_verified", side_effect=modops.ModopsError("offline"))
        with offline as fetch, self.assertRaisesRegex(modops.ModopsError, "offline"): modops.find_pgpatcher(ctx)  # never the tampered one: the pinned release is fetched
        self.assertIn("hakasapl/PGPatcher/releases/download/2.6.0/", fetch.call_args.args[0])
        self.tool("MO2/mods/PGPatcher 2.5.0/PGPatcher/PGPatcher.exe", b"unknown newer build")
        good = self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"pinned build")
        for rel in ("dotnetlib/hostfxr.dll", "dotnetlib/coreclr.dll"): self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/" + rel, b"dll")
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/dotnetlib/PGMutagen.runtimeconfig.json", json.dumps({"runtimeOptions": {"includedFrameworks": [{"name": "Microsoft.NETCore.App", "version": "8.0.33"}]}}).encode())
        self.pin("pgpatcher", b"pinned build")
        self.assertEqual(good, modops.find_pgpatcher(ctx))
        self.tool("tools/pandora/v5.0.0-beta/Pandora Behaviour Engine+.exe", b"swapped")
        with offline, self.assertRaisesRegex(modops.ModopsError, "offline"): modops.ensure_pandora(ctx)
        for name, rel, data, pat in (("texgen", "DynDOLOD/TexGenx64.exe", b"other TexGen", "Alpha-221"), ("easynpc", "EasyNPC/EasyNPC.exe", b"other EasyNPC", "EasyNPC 0.9.6")):
            with self.assertRaisesRegex(toolpins.ToolPinError, pat): toolpins.require(name, self.tool(rel, data))
    def test_7zip_selection_and_env_overrides(self):
        ctx, src = self.ctx(), toolpins.SOURCES["sevenzip"]
        self.tool("pf/7-Zip/7z.exe", b"old 7-Zip")
        self.pin("7zip", b"pinned 7z")
        fetched = self.base / "tools/7zip" / src["sha256"][:12] / "7z.exe"
        with mock.patch.dict(os.environ, {"ProgramFiles": str(self.base / "pf")}) as env, mock.patch.object(modops.shutil, "which", return_value=None):
            env.pop("MODOPS_7Z", None)
            with mock.patch.object(modops, "download_verified", side_effect=lambda url, path, digest: self.assertEqual(src["sha256"], digest) or path), mock.patch.object(modops.subprocess, "run", side_effect=lambda cmd, **k: self.tool(fetched, b"pinned 7z") and mock.Mock(returncode=0)):
                self.assertEqual((fetched, fetched), (modops.ensure_7zip(ctx), ctx.seven_zip))
            fetched.unlink()
            pinned = self.tool("pf/7-Zip/7z.exe", b"pinned 7z")
            with mock.patch.object(modops, "download_verified", side_effect=AssertionError("no download")): self.assertEqual(pinned, modops.ensure_7zip(ctx))
        exe = self.tool("elsewhere/tool.exe", b"not a pinned tool")
        for var, name in (("MODOPS_7Z", "7zip"), ("MODOPS_PANDORA_EXE", "pandora"), ("MODOPS_PGPATCHER_EXE", "pgpatcher"), ("MODOPS_LOOT_EXE", "loot"), ("MODOPS_XEDIT_EXE", "xedit")):
            with mock.patch.dict(os.environ, {var: str(exe)}), self.assertRaises(toolpins.ToolPinError) as caught: toolpins.env_override(name)
            self.assertTrue(var + " override" in str(caught.exception) and toolpins.TOOL_PINS[name]["version"] in str(caught.exception))
        self.tool("MO2/mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe", b"pinned build")
        self.pin("pgpatcher", b"pinned build")
        for call, var, err in ((modops.ensure_7zip, "MODOPS_7Z", modops.ModopsError), (modops.ensure_pandora, "MODOPS_PANDORA_EXE", modops.ModopsError), (modops.find_pgpatcher, "MODOPS_PGPATCHER_EXE", modops.ModopsError), (modops.xedit_executable, "MODOPS_XEDIT_EXE", modops.ModopsError), (lambda c: modops.ensure_registry_tool(c, "loot"), "MODOPS_LOOT_EXE", modops.ModopsError)):
            with mock.patch.dict(os.environ, {var: str(exe)}), self.assertRaisesRegex(err, "not a pinned build"): call(ctx)
        with mock.patch.dict(os.environ, {"MODOPS_PGPATCHER_EXE": str(self.base / "absent.exe")}), self.assertRaisesRegex(modops.ModopsError, "is not a file"): modops.find_pgpatcher(ctx)
        loot = self.tool("elsewhere/LOOT.exe", b"pinned loot")
        self.pin("loot", b"pinned loot")
        with mock.patch.dict(os.environ, {"MODOPS_LOOT_EXE": str(loot)}): self.assertEqual(loot, modops.ensure_registry_tool(ctx, "loot"))
        repo_rules = ROOT / "config" / "modops-rules.json"
        for path, refused in ((self.tool("rules.json", b"{}"), True), (self.base / "absent.json", True), (self.tool("copy.json", repo_rules.read_bytes()), False)):
            if refused:
                with self.assertRaisesRegex(modops.ModopsError, "MODOPS_RULES override"): modops.require_pinned_rules(argparse.Namespace(rules_file=path))
            else: modops.require_pinned_rules(argparse.Namespace(rules_file=path))
class MissingDotnetAndTable(Base):
    def setUp(self):
        super().setUp()
        self.registered = None
        p = mock.patch.object(toolpins, "registered_install_location", side_effect=lambda: self.registered)
        p.start()
        self.addCleanup(p.stop)
    def pandora(self, version="10.0.0", **options):
        exe = self.tool("pandora/Pandora Behaviour Engine+.exe", b"pandora")
        fw = {"name": "Microsoft.NETCore.App", "version": version, **options.pop("framework_options", {})}
        self.tool("pandora/Pandora Behaviour Engine+.runtimeconfig.json", json.dumps({"runtimeOptions": {"tfm": "net10.0", "framework": fw, **options}}).encode())
        return exe
    def dotnet(self, *versions, framework="Microsoft.NETCore.App", root="dotnet"):
        r = self.base / root
        modops.shutil.rmtree(r, ignore_errors=True)
        for v in versions: (r / "shared" / framework / v).mkdir(parents=True, exist_ok=True)
        r.mkdir(exist_ok=True)
        return {"DOTNET_ROOT": str(r), "ProgramFiles": str(self.base / "no-pf")}
    def test_dotnet_resolution_roll_forward_and_pin_table(self):
        exe = self.pandora()
        with self.assertRaises(toolpins.ToolPinError) as caught: toolpins.check_dotnet("pandora", exe, environ=self.dotnet("8.0.34"))
        self.assertTrue(all(s in str(caught.exception) for s in ("Microsoft.NETCore.App 10.0.0", "https://dotnet.microsoft.com/download/dotnet/10.0", "winget install Microsoft.DotNet.Runtime.10")))
        exe5 = self.pandora(version="10.0.5")
        with self.assertRaises(toolpins.ToolPinError): toolpins.check_dotnet("pandora", exe5, environ=self.dotnet("10.0.3", "11.0.0"))
        self.assertEqual("10.0.15", toolpins.check_dotnet("pandora", exe5, environ=self.dotnet("10.0.15"))["frameworks"][0]["found"])
        for name, rel, pat in (("pgpatcher", "PGPatcher/PGPatcher.exe", "dotnetlib/hostfxr.dll"), ("easynpc", "EasyNPC/EasyNPC.exe", "coreclr.dll")):
            with self.assertRaisesRegex(toolpins.ToolPinError, pat): toolpins.check_dotnet(name, self.tool(rel, b"x"))
        ctx, data = self.ctx(), b"pinned pandora"
        p_exe = self.tool("tools/pandora/v5.0.0-beta/Pandora Behaviour Engine+.exe", data)
        p_exe.with_name("Pandora Behaviour Engine+.runtimeconfig.json").write_text(json.dumps({"runtimeOptions": {"framework": {"name": "Microsoft.NETCore.App", "version": "10.0.0"}}}))
        self.pin("pandora", data)
        with mock.patch.dict(os.environ, self.dotnet(root="empty-dotnet")), mock.patch("modops_bootstrap.ensure_dotnet"), self.assertRaisesRegex(modops.ModopsError, "dotnet.microsoft.com/download/dotnet/10.0"): modops.ensure_pandora(ctx)
        exe, custom, env = self.pandora(), self.base / "custom-dotnet", {"ProgramFiles": str(self.base / "no-pf")}
        (custom / "shared" / "Microsoft.NETCore.App" / "10.0.2").mkdir(parents=True)
        with self.assertRaises(toolpins.ToolPinError): toolpins.check_dotnet("pandora", exe, environ=env)
        self.registered = str(custom)
        self.assertEqual("10.0.2", toolpins.check_dotnet("pandora", exe, environ=env)["frameworks"][0]["found"])
        env["ProgramFiles"], self.registered = str(self.base), str(self.base / "dotnet")
        self.assertEqual(1, len(toolpins.dotnet_roots(env)))
        self.registered = None
        for policy, inst, ok in (("Minor", "11.0.0", False), ("Minor", "10.1.0", True), ("Major", "11.0.0", True), ("LatestMajor", "12.0.1", True), ("LatestPatch", "10.1.0", False), ("LatestPatch", "10.0.9", True), ("Disable", "10.0.9", False), ("Disable", "10.0.5", True)):
            ep, ev = self.pandora(version="10.0.5", rollForward=policy), self.dotnet(inst, root=f"dotnet-{policy}-{inst}")
            if ok:
                fw = toolpins.check_dotnet("pandora", ep, environ=ev)["frameworks"][0]
                self.assertEqual((inst, policy), (fw["found"], fw["roll_forward"]))
            else:
                with self.assertRaisesRegex(toolpins.ToolPinError, f"rollForward {policy}"): toolpins.check_dotnet("pandora", ep, environ=ev)
        with self.assertRaisesRegex(toolpins.ToolPinError, "rollForward LatestPatch"): toolpins.check_dotnet("pandora", self.pandora(version="10.0.5", rollForward="LatestMajor", framework_options={"rollForward": "LatestPatch"}), environ=self.dotnet("11.0.0"))
        with self.assertRaisesRegex(toolpins.ToolPinError, "unknown rollForward 'Sideways'"): toolpins.check_dotnet("pandora", self.pandora(rollForward="Sideways"), environ=self.dotnet("10.0.15"))
        with self.assertRaises(toolpins.ToolPinError): toolpins.check_dotnet("pandora", self.pandora(version="10.0.0"), environ=self.dotnet("10.0.1-rc.1.25451.107"))
        self.assertEqual("11.0.0-preview.10.1", toolpins.check_dotnet("pandora", self.pandora(version="11.0.0-preview.2"), environ=self.dotnet("11.0.0-preview.10.1", "11.0.0-preview.1"))["frameworks"][0]["found"])
        self.assertTrue(toolpins._version_key("10.0.0-rc.2") < toolpins._version_key("10.0.0-rc.10") < toolpins._version_key("10.0.0"))
        cat = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        for key, sha in (("xedit", modops_xedit.PIN["exe_sha256"]), ("fasterngio", cat["grass_generator"]["exe_sha256"]), ("bodyslide", cat["build_pipeline"]["bodyslide"]["tool_sha256"])): self.assertIn(sha, toolpins.TOOL_PINS[key]["sha256"])
        for tool, name in (("pgpatcher", "PGPatcher 2.4.0"),):  # entry names stay; only the pins move
            src, e = toolpins.load_tool_registry()[tool]["source"], next(e for e in cat["entries"] if e["name"] == name)
            self.assertEqual((src["repo"], src["tag"], src["asset"], src["sha256"]), (e["repo"], e["tag"], e["archive"], e["sha256"]))
            self.assertEqual((f"https://github.com/{e['repo']}/releases/download/{e['tag']}/{e['archive']}", e["tag"].lstrip("v")), (e["url"], e["version"]))
