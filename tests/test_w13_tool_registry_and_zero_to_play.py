"""W13: tool registry security invariants, zero-to-play bootstrap and QA resilience."""
import contextlib, io, json, subprocess, tempfile, time, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, put
import modops_audit as audit, modops_bootstrap as boot, modops_build_pipeline as build, modops_elevate as elevate, modops_hardware as hw, modops_models as models
import modops_requirements as reqs, modops_stability as st, modops_tool_engine as te, modops_toolpins as pins, modops_uiqa as uiqa, modops_worldqa as wq
import test_m2_bootstrap_hw as _hw, test_t20_qa as _flow
SHA, ARGV = "ab" * 32, ["--auto", "-o", "{output}", "-d", "{data}", "-p", "{profile}"]
STAGES = ["loot", "conflict_patch", "compat_patch", "easynpc", "bodyslide", "pandora", "pgpatcher", "grass_cache", "texgen", "dyndolod", "cht_translate",
          "classic_mcm", "texture_qa", "bsa_pack", "shader_prewarm", "skse_audit"]
def entry(**over):
    return {"label": "Demo", "enabled": True, "exe": "Demo Tool.exe", "source": {"kind": "github", "repo": "owner/demo"}, "run": {"argv": list(ARGV), "output_mod": "Demo Output"},
            "pin": {"label": "Demo", "version": "1.0", "source": "https://github.com/owner/demo", "sha256": {SHA: "Demo Tool.exe 1.0"}}, **over}
def pinned(sha): return entry(pin={**entry()["pin"], "sha256": sha})
class RegistrySecurity(unittest.TestCase):
    def load(self, tools, **top):
        with tempfile.TemporaryDirectory() as d:
            (p := Path(d) / "reg.json").write_text(json.dumps({"schema": "modops.tool-registry.v1", "tools": tools, **top}), encoding="utf-8")
            return te.load_tool_registry(p)
    def rejects(self, bad, tid="demo"):
        with self.subTest(tid=tid, bad=bad), self.assertRaises(ValueError): self.load({tid: bad})
    def test_shipped_registry_stages_and_supersedes(self):
        reg = te.load_tool_registry()
        self.assertEqual(18, len(reg))
        self.assertEqual((STAGES, STAGES), (list(build.STAGES), list(build.merge_registry_stages(build.STAGES, reg))))
        self.assertEqual(set(STAGES), set(build.topo_order()))
        self.assertEqual({"pandora": [3038, 60033]}, te.registry_supersedes())
        for tid, e in reg.items():
            if e["enabled"]: self.assertTrue(te._pin(e)[1] and all(len(s) == 64 for s in te._pin(e)[1]), tid)
            if e["enabled"] and "manifest" in e: self.assertIn({"sevenzip": "7zip"}.get(tid, tid), pins.TOOL_PINS)
    def test_ids_and_unknown_keys_are_rejected(self):
        self.assertEqual({"demo": entry()}, self.load({"demo": entry()}))
        for tid in ("../bad", "UPPER", "", "a" * 33, "a b", "bad\n"): self.rejects(entry(), tid)
        for bad in (entry(postinstall="x"), entry(source={"kind": "github", "repo": "o/r", "token": "x"}), entry(run={**entry()["run"], "shell": True}), entry(enabled=1), [], None): self.rejects(bad)
        for tools, top in (({"demo": entry()}, {"hooks": []}), ({"demo": entry()}, {"schema": "modops.tool-registry.v2"}), ([], {})):
            with self.subTest(top=top), self.assertRaises(ValueError): self.load(tools, **top)
        for url in ("http://example.com/a.zip", "https://www.nexusmods.com/f.zip"): self.rejects(entry(source={"kind": "direct", "url": url, "sha256": SHA}))
    def test_shell_traversal_and_non_exe_are_rejected(self):
        for exe in ("cmd.exe", "CMD.EXE", "powershell.exe", "python.exe", "pythonw.exe", "python3.13.exe", "pwsh.exe", "mshta.exe", "wscript.exe", "rundll32.exe", "bash.exe", "cmd .exe",
                    "../x.exe", "..\\x.exe", "sub/x.exe", "sub\\x.exe", "C:\\x.exe", "x.bat", "x.exe.cmd", "x", "", "x.exe\n", "x.exe:ads", "x..exe"): self.rejects(entry(exe=exe))
        for out in ("../Mods", "a/b", "C:\\x"): self.rejects(entry(run={**entry()["run"], "output_mod": out}))
    def test_argv_tokens_are_whole_and_never_shell_text(self):
        for tok in ("a;b", "a|b", "a&b", "%PATH%", '"x"', "'x'", "a b", "", "{output}/sub", "x{data}", "{evil}", "{output}{data}", "$(x)", "`x`", ">out", "a^b", "a\nb", "-o\n", 7):
            self.rejects(entry(run={**entry()["run"], "argv": [tok]}))
            with self.assertRaises(ValueError): te.render_tool_argv({"run": {"argv": [tok]}}, output="o", data="d", profile="p")
        paths = {"output": Path("C:/My Mods/Out & Co"), "data": Path("C:/Game/Data"), "profile": Path("C:/MO2/profiles/A;B")}
        self.assertEqual(["--auto", "-o", str(paths["output"]), "-d", str(paths["data"]), "-p", str(paths["profile"])], te.render_tool_argv(self.load({"demo": entry()})["demo"], **paths))
        for bad in ("", "--delete"):  # a path must never read as an option
            with self.assertRaises(ValueError): te.render_tool_argv(entry(), **{**paths, "output": bad})
    def test_enabled_tool_needs_exactly_one_valid_pin(self):
        for sha in ({}, {"": "x"}, {"ab" * 31: "x"}, {SHA.upper(): "x"}, {"zz" * 32: "x"}, {SHA: "x", "TODO": "y"}, SHA, None): self.rejects(pinned(sha))
        bare = {k: v for k, v in entry().items() if k != "pin"}
        for bad in (bare, entry(manifest="pandora"), {**bare, "lock": "mo2"}): self.rejects(bad)  # an archive hash never authorises an exe
        self.assertFalse(self.load({"demo": {"label": "Demo", "enabled": False, "source": {"kind": "nexus", "modid": 1}}})["demo"]["enabled"])
    def test_dag_cycles_and_unknown_stages(self):
        stage = lambda after=(), before=(), tags=("plugin",), **kw: entry(dag={"tags": list(tags), "after": list(after), "before": list(before)}, **kw)
        merge = lambda **reg: build.merge_registry_stages(build.STAGES, self.load(reg))
        order = list(got := merge(demo=stage(["loot"], ["bsa_pack"])))
        self.assertTrue(order.index("loot") < order.index("demo") < order.index("bsa_pack"))
        self.assertEqual({s: v for s, v in build.STAGES.items() if s != "bsa_pack"}, {s: v for s, v in got.items() if s not in ("demo", "bsa_pack")})
        self.assertNotIn("demo", merge(demo=stage(["loot"], enabled=False)))
        for name, reg in (("self", {"demo": stage(["demo"])}), ("pair", {"a": stage(["b"]), "b": stage(["a"])}), ("through default", {"demo": stage(["bsa_pack"], ["pandora"])}), ("unknown after", {"demo": stage(["nope"])}),
                          ("unknown before", {"demo": stage(before=["nope"])}), ("duplicate", {"loot": stage()}), ("no tag", {"demo": stage(tags=())}), ("unknown tag", {"demo": stage(tags=["nope"])})):
            with self.subTest(name), self.assertRaises(ValueError): merge(**reg)
        with self.assertRaises(ValueError): build.topo_order({"a": (("b",), ()), "b": (("a",), ())})
    def test_supersedes_is_modid_only(self):
        for bad in (["Nemesis"], ["3038"], [True], [0], [-1], 3038): self.rejects(entry(supersedes=bad))
        group, name = next(g for g in reqs._KNOWN_ALTERNATIVES if 60033 in g["modids"]), "Nemesis Creature Behaviour Compatibility"
        self.assertEqual([3038, 60033], group["modids"])
        for g in (group, {"modids": te.registry_supersedes()["pandora"]}):
            self.assertFalse(reqs._declared_group_member({"name": name, "modid": 76800}, g) or reqs._requirement_in_group(76800, name, g))
            self.assertTrue(reqs._declared_group_member({"name": "renamed", "modid": 60033}, g))
        self.assertEqual({}, te.registry_supersedes({"demo": entry(enabled=False, supersedes=[1])}))
class ZeroToPlay(FakeMO2, unittest.TestCase):
    def test_dotnet_pin_and_strict_probe(self):
        pin = json.loads(boot.PIN_FILE.read_text(encoding="utf-8"))["artifacts"]["dotnet"]
        self.assertEqual("10.0.16", pin["version"])
        self.assertRegex(pin["sha256"], r"\A[0-9a-f]{64}\Z")
        self.assertTrue(pin["url"].startswith("https://builds.dotnet.microsoft.com/") and pin["url"].endswith(pin["filename"]) and "10.0.16" in pin["filename"])
        for ver, ok in (("10.0.16", True), ("8.0.1", False), ("11.0.0", False), ("10.0.0-rc.1", False), ("100.0.1", False)):
            root = self.base / ver
            (root / "shared" / "Microsoft.NETCore.App" / ver).mkdir(parents=True), (root / "dotnet.exe").write_bytes(b"x")
            run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, f"Microsoft.NETCore.App {ver} [{root}\\shared\\Microsoft.NETCore.App]\n"))
            with self.subTest(ver=ver):
                with mock.patch.object(elevate.shutil, "which", return_value=None): self.assertEqual(root if ok else None, elevate.dotnet10_root(root))
                with mock.patch.object(elevate.shutil, "which", return_value="dotnet"), mock.patch.object(elevate.subprocess, "run", run): self.assertEqual(root if ok else None, elevate.dotnet10_root())
    def test_catalogue_vrr_is_never_trusted_for_an_unknown_display(self):
        plugins = self.mo2 / "mods" / "Display" / "SKSE" / "Plugins"
        plugins.mkdir(parents=True), self.ctx.profile_dir.mkdir()
        (plugins / "EngineFixes.toml").write_text("[Patches]\nbMaxStdIO = false\n"), (plugins / "SSEDisplayTweaks.ini").write_text("[Render]\nFramerateLimit=60\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Display\n"), modops.write_json(self.ctx.catalogue, {"scale": {"vrr": True}})
        for hz, cli, want in ((60, None, (None, 60)), (60, "on", (True, 57)), (60, "off", (False, 60)), (75, None, (None, 75)), (75, "on", (True, 72)), (76, None, (None, 76)), (76, "on", (True, 73))):
            gpu = {"width": 1920, "height": 1080, "refresh_hz": hz, "vrr": None, "gpu": "AMD Radeon RX 6600", "vram_mib": 8192, "cpu_cores": 8, "ram_bytes": 32 * 2**30}
            with self.subTest(hz=hz, cli=cli):
                r = st.tune(self.ctx, dry_run=True, hardware=gpu, vrr=cli)
                self.assertEqual(want, (r["policy"]["vrr"], r["framerate_limit"]))
    def test_hardware_report_names_driver_and_official_page(self):
        modops.write_json(self.ctx.catalogue, {"scale": _hw.SCALE})
        for vid, dev, host in ((0x10DE, 0x2B85, "www.nvidia.com"), (0x1002, 0x744C, "www.amd.com"), (0x8086, 0xE20B, "www.intel.com")):
            backend = _hw.FakeBackend([{**_hw.adapter(vid, dev, 16, "GPU"), "driver_version": "32.0.15.1"}], {"width": 1920, "height": 1080, "refresh_hz": 60})
            driver = hw.build_hardware_report(self.ctx, backend=backend, write=False)["driver"]
            self.assertEqual(("32.0.15.1", True), (driver["version"], driver["url"].startswith(f"https://{host}/")), host)
    def test_r5_g10_tool_update_cache_is_tolerant_and_matches_whole_ids(self):
        rows = lambda raw: te.tool_registry_status(self.ctx) if put(self.mo2 / "modops/tool-updates.json", raw) else None
        for raw in (b"[]", b'{"updates":[null,5]}', b'{"updates":"bad"}', b"null", b"\xff\x00{bad"):
            with self.subTest(raw=raw): self.assertEqual((18, set()), (len(got := rows(raw)), {r["available"] for r in got} - {None}))
        for repo, want in (("nexus/30379", {"skse": "9"}), (30379, {"skse": "9"}), ("nexus/3037", {}), ("nexus/303790", {})):
            with self.subTest(repo=repo): self.assertEqual(want, {r["id"]: r["available"] for r in rows(json.dumps({"updates": [{"name": "x", "repo": repo, "available": "9"}]}).encode()) if r["available"]})
    def test_r6_fomod_none_may_lack_its_folder_but_a_real_option_may_not(self):
        opts, root = (("A", "01 A"), ("None", "99 None"), ("B", "02 B")), self.base / "fomod-src"
        put(root / "01 A/textures/a.dds"), put(root / "textures/base.dds")
        put(root / "fomod/ModuleConfig.xml", '<config><installSteps order="Explicit"><installStep name="S"><optionalFileGroups><group name="G" type="SelectExactlyOne"><plugins order="Explicit">' + "".join(
            f'<plugin name="{n}"><files><folder source="{s}" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>' for n, s in opts) + "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        def install(choice):
            lock = {"S/G": {"candidates_sha256": modops.fomod_candidates_sha256(n for n, _ in opts), "choice": [choice]}}
            (out := self.base / f"out-{choice}").mkdir()
            modops.assemble_fomod(root, out, {"fomod_locks": {"1:2": lock}}, {"name": "X", "modid": 1, "fileid": 2})
            return sorted(p.name for p in out.rglob("*.dds"))
        self.assertEqual((["base.dds"], ["a.dds", "base.dds"]), (install("None"), install("A")))
        with self.assertRaisesRegex(modops.ModopsError, "missing or linked payload 02 B"): install("B")
class QaResilience(FakeMO2, unittest.TestCase):
    def test_g9_no_tools_flag_is_matched_whole(self):
        for out, err, ok in ((b"  --no-tools  off", b"", True), (b"", b"--no-tools\n", True), (b"--no-tools=all", b"", True), (b"--no-tools-x", b"", False), (b"--no-toolset", b"", False), (b"no-tools", b"", False), (b"", b"", False)):
            run = mock.Mock(return_value={"stdout": out, "stderr": err})
            with self.subTest(out=out, err=err): self.assertEqual((ok, ["x.exe", "run", "--help"]), (bool(models._lists_no_tools("x.exe", "opencode", run)), run.call_args.args[0]))
    def test_whereabouts_warning_needs_the_enabled_dll(self):
        for mark, dll, warn in (("+", "WHEREABOUTS.DLL", True), ("-", "Whereabouts.dll", False), ("+", "WhereaboutsLite.dll", False), ("+", "whereabouts.dll.disabled", False)):
            mod = f"W{mark}{dll}"
            put(self.mo2 / "mods" / mod / "SKSE/Plugins" / dll, b"MZ"), self.profile_files(modlist=f"{mark}{mod}\n")
            with self.subTest(mark=mark, dll=dll): self.assertIs(warn, "KNOWN_CTD_DLL_WHEREABOUTS" in audit.holistic_qa(self.ctx)["dimensions"]["patches"].get("warnings", ()))
    def test_map_waits_for_shader_compile_before_screenshot(self):
        sender, native, events = _flow.FakeSender(), _flow.FakeNative(), []
        sender.native, request = native, native.request
        native.request = lambda cmd, **kw: (events.append((cmd, kw.get("timeout"))), request(cmd, **kw))[1]
        capture = lambda label: (events.append(label), {"path": f"fake/{label}.png"})[1]
        judge = lambda path, prompt, choices, expected, **kw: {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        uiqa.run_ui_checks(sender, native, capture, judge=judge, health_check=lambda: False, sleep=lambda _: None, phase="menus")
        self.assertEqual((("state", 90), 1), (events[events.index("ui-map") - 1], events.count(("state", 90))))  # no other menu waits that long
    def test_advisor_timeout_width_and_circuit_breaker(self):
        self.assertEqual(448, wq.ADVISOR_MAX_WIDTH)
        p = lambda key, c: {"choice": c, "probabilities": {k: float(k == c) for k in wq.ADVISOR_QUESTIONS[key]["criteria"]}}
        good = {"screen": p("screen", "in_world"), "action": p("action", "none"), "render_defect": {"noul": 0.1}, "error_text": {"noul": 0.1}}
        for name, replies, live in (("timeouts", [TimeoutError("t")] * 2, False), ("unverified", [None, None], False), ("mixed", [TimeoutError("t"), {}], False), ("reset by success", [None, good, None], True)):
            client = mock.Mock(**{"state.return_value": "ready", "evaluate.side_effect": [*replies, good]})
            with self.subTest(name), mock.patch.object(wq, "_studio_client", return_value=client):
                (adv := wq.LiveAdvisor()).start()
                for n in range(1, len(replies) + 1):
                    self.assertTrue(adv.submit("a.png", {"stage": "walk"}))
                    end = time.monotonic() + 10
                    while adv.completed < n and time.monotonic() < end: time.sleep(0.002)
                self.assertEqual((live, live), (adv.running, adv.accepting()))
                if not live: self.assertFalse(adv.submit("b.png", {"stage": "walk"}))
                adv.stop(), adv.join(5)
                self.assertEqual((len(replies), {115.0}), (client.evaluate.call_count, {c.kwargs["timeout"] for c in client.evaluate.call_args_list}))
                self.assertEqual(not live, "advisor disabled" in adv.evidence()["calls"][-1]["reason"])
    def test_holistic_patches_and_nine_doctor_lines(self):
        prof = self.ctx.profile_dir
        prof.mkdir(parents=True), modops.write_text(prof / "modlist.txt", "+Where\n")
        def patches(**kw):
            modops.write_json(prof / "modops-vfs-guard.json", {"status": "PASS", "ok": True, **kw})
            return audit.holistic_qa(self.ctx)["dimensions"]["patches"]
        self.assertEqual(["PASS", "WARN"], [patches(**kw)["status"] for kw in ({"disabled": ["Old Patch.esp"]}, {"offenders": ["x.esp"]})])
        (dll := self.mo2 / "mods/Where/SKSE/Plugins/Whereabouts.dll").parent.mkdir(parents=True), dll.write_bytes(b"MZ")
        self.assertEqual(("WARN", ["KNOWN_CTD_DLL_WHEREABOUTS"]), ((got := patches())["status"], got["warnings"]))
        self.ctx.ini = self.base / "ini"
        modops.write_json(prof / "modops-capacity.json", {"counts": {"full": 1, "light": 1}, "limit_full": 254, "limit_light": 4096, "over_capacity": False})
        modops.write_json(prof / "modops-refcount.json", {"spec_count": 1, "spec_threshold": 800000})
        with contextlib.redirect_stdout(io.StringIO()): lines = audit.doctor_lines(audit.run_doctor(self.ctx, os_audit={"summary": {}}))
        self.assertEqual((9, True), (len(lines), all(isinstance(x, str) for x in lines)))
        self.assertRegex(lines[8], r"\n\[doctor\] holistic QA: .*patches WARN")
        self.assertRegex(lines[8], r"\n\[doctor\] tool registry: \{'PINNED': 15, 'METADATA_ONLY': 3\}")
