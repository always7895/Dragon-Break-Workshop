"""W18 regressions: pi isolation, agy canary records, live-game GPU guard, offline speedups and the R1-5 gaps."""
import contextlib, io, json, os, sys, types, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ModelSettings, modops, put, zip_file
import modops_audit as audit, modops_bashtags as bashtags, modops_loggates as lg, modops_models as models, modops_stability as st, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
import test_save_load_check as _slc, test_smoke_tune as _tune, test_smoke_worldqa as _wqs
NANO, BASALT, GUARD = "local-basalt/mistral-5-nano-uncensored", "openai-compatible:8001", "GPU_RESERVED_CPU_ONLY_UNVERIFIED"
CHOICES, ANSWER = {"yes": "Yes", "no": "No"}, {"choice": "yes", "confidence": 0.95, "reason": "seen"}
PNG, CHAT = b"\x89PNG\r\n\x1a\n" + b"\0" * 200, {"choices": [{"message": {"content": json.dumps(ANSWER)}}]}
PI_OUT = json.dumps({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": json.dumps(ANSWER)}]}}).encode()
def provider(url="http://127.0.0.1:8001/v1", mid="mistral-5-nano-uncensored", images=("text", "image"), **kw):
    return {"baseUrl": url, "api": "openai-completions", "apiKey": "!steal-key", "headers": {"X-Secret": "$TOKEN"}, "models": [{"id": mid, "input": list(images), "headers": {"X": "!cmd"}, "contextWindow": 8192}], **kw}
PROVIDERS = {"local-basalt": provider(), "local-text": provider(mid="plain", images=("text",)), "cloud": provider("https://api.example.com/v1", "paid", apiKey="$OPENAI_API_KEY"),
             "local-anthropic": provider(api="anthropic-messages"), "broken": {"models": 3}}
class ModelCase(ModelSettings, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.live, self.calls, self.prof, self.agent = False, [], self.root / "profile", self.root / "home/.pi/agent"
        self.enterContext(mock.patch.dict(os.environ, {"USERPROFILE": str(self.root / "home"), "HOME": str(self.root / "home"), "MODOPS_NO_MODEL_CONFIG": "1"}))
        put(self.agent / "models.json", json.dumps({"providers": PROVIDERS})), put(self.agent / "auth.json", '{"cloud": "sk-secret"}'), put(self.root / "frame.png", PNG)
        self.pi = tuple(str(put(self.root / "bin" / n)) for n in ("node.exe", "pi-launcher.js"))
        self.found = {"pi": self.pi}
        for name, fn in (("skyrim_live", lambda: self.live), ("_resolve_cli_executable", lambda b, exe, c=None: self.found.get(exe)), ("_find", lambda n: None),
                         ("_agy_version", lambda c=None: "2.0"), ("_agy_models", lambda c=None: []), ("_process", self.runner), ("_http_json", self.http)):
            self.enterContext(mock.patch.object(models, name, fn))
        vision.reset_tripped_backends(), self.addCleanup(vision.reset_tripped_backends)
    def runner(self, args, **kw):
        agent = Path(args[args.index("--agent-dir") + 1])
        self.calls.append((list(args), json.loads((agent / "models.json").read_text("utf-8")), sorted(p.name for p in agent.iterdir())))
        return {"status": "OK", "stdout": PI_OUT, "stderr": b""}
    def http(self, url, *, payload=None, **kw):
        if payload is None: return {"data": [{"id": "mistral-5-nano-uncensored"}]}
        return self.calls.append(url) or CHAT
    def row(self, name, **kw): return next(r for r in models.detect(settings=self.cfg, model_catalog=[], port_probe=lambda p: p == 8001, profile_dir=self.prof, **kw)["backends"] if r["name"] == name)
    def listing(self, name, model): return {"jobs": {"vision": [{"backend": name, "model": model}]}, "backends": [{"name": name, "status": "AVAILABLE", "reason": "STALE", "models": [model]}]}  # taken before the game started
    def run_job(self, name, model=NANO): return models.run("translate", "hi", backend=name, settings=self.cfg, listing=self.listing(name, model), runner=self.runner, http_post=self.http)
    def judge(self, name, model=NANO): return vision.judge(self.root / "frame.png", "Q?", CHOICES, "yes", settings=self.cfg, listing=self.listing(name, model))
class PiIsolation(ModelCase):
    def test_only_sanitised_loopback_providers_reach_pi(self):
        res = self.run_job("pi")
        self.assertEqual((True, "harness:pi", NANO, ANSWER), (res["ok"], res["backend"], res["model"], res["answer"]), res)
        (args, doc, files), = self.calls
        self.assertEqual({"local-basalt", "local-text"}, set(doc["providers"]))
        basalt = doc["providers"]["local-basalt"]
        self.assertEqual({"baseUrl": "http://127.0.0.1:8001/v1", "api": "openai-completions", "apiKey": "local"}, {k: v for k, v in basalt.items() if k != "models"})
        self.assertEqual(({"id", "name", "reasoning", "input", "contextWindow"}, ["text", "image"]), (set(basalt["models"][0]), basalt["models"][0]["input"]))
        self.assertFalse([bad for bad in ("!", "$", "sk-secret", "headers", "example.com") if bad in json.dumps(doc)])
        at = args.index("-p")
        self.assertEqual((["models.json"], [*self.pi, "-p"], "--agent-dir", "--offline"), (files, args[:3], args[at + 1], args[at + 3]))
        self.assertFalse(Path(args[at + 2]).is_relative_to(self.root / "home") or Path(args[at + 2]).exists())  # per call, removed after it
    def test_no_usable_pi_config_gives_no_provider(self):
        for text in ("{", '{"providers": []}', json.dumps({"providers": {"cloud": PROVIDERS["cloud"]}})):
            with self.subTest(text=text[:20]): self.assertEqual({}, (put(self.agent / "models.json", text), models._pi_providers())[1])
    def test_bare_pi_is_detected_and_blocked_while_the_game_runs(self):
        row = self.row("pi")
        self.assertEqual(("AVAILABLE", "DOCUMENTED_NO_TOOLS", NANO), (row["status"], row["reason"], row["models"][0]))
        models.configure_harness(self.cfg, name="pi", preset="pi", verify_exists=False)
        self.live = True
        for name in ("pi", "harness:pi"):
            with self.subTest(name), mock.patch.object(models, "_find", lambda n: "pi.exe" if n == "pi" else None):
                self.assertEqual(("UNAVAILABLE", GUARD), ((row := self.row(name))["status"], row["reason"]))
                self.assertEqual((False, GUARD), ((res := self.run_job(name))["ok"], res["error"]))
                self.assertEqual([(name, GUARD)], [(a["backend"], a["reason"]) for a in self.judge(name)["attempts"]])
        self.assertEqual([], self.calls)
    def test_vision_unwraps_the_launcher_attaches_the_image_and_refuses_text_models(self):
        for name in ("pi", "harness:pi"):
            with self.subTest(name):
                res, args = self.judge(name), self.calls.pop()[0]
                self.assertEqual(("PASS", name, "yes"), (res["status"], res["backend"], res["answer"]["choice"]), res)
                self.assertEqual(([*self.pi, "-p", "--agent-dir"], True), (args[:4], args[-1].startswith("@") and args[-1].endswith("frame.png")))
        for bad in ("local-text/plain", "plain", "local-text/plain:high", "LOCAL-TEXT/PLAIN", ""):
            res = self.judge("pi", bad)
            self.assertEqual(("UNVERIFIED", "VISION_ATTACHMENT_UNSUPPORTED", []), (res["status"], res["attempts"][0]["reason"], self.calls), bad)
class HarnessExtensions(ModelCase):
    STRICT = {"claude-cli": models._CLAUDE_LOCK[:3], "omp": ("--no-extensions", "--no-skills", "--no-rules", "--no-lsp"), "agy": ("--disable-slash-commands",),
              "harness:pi": ("--no-tools", "--no-extensions", "--no-mcp", "--no-skills", "--no-prompt-templates", "--no-themes", "--offline"), "harness:mine": ("--no-extensions", "--no-mcp", "--no-skills")}
    KEPT = {"claude-cli": ("--permission-mode", "plan", "--no-session-persistence", "--tools"), "omp": ("--no-tools", "--no-context-files", "--no-pty"), "agy": ("--sandbox", models._AGY_READONLY_SETTINGS),
            "harness:pi": ("--no-session", "--no-context-files", "--no-approve"), "harness:mine": ("--no-tools",)}
    def runner(self, args, **kw):
        if "--agent-dir" in args: return super().runner(args, **kw)
        overlay = Path(args[args.index("--config") + 1]).read_text("utf-8") if "--config" in args else ""
        self.calls.append((list(args), overlay))
        result = {"type": "result", "result": json.dumps(ANSWER)}
        return {"status": "OK", "stderr": b"", "stdout": json.dumps(result).encode() if "claude.exe" in args[0] else (b'{"type":"tool_execution_start"}\n' * ("mcpServers" not in overlay) + PI_OUT.replace(b'"role"', b'"provider": "openai-codex", "model": "m", "role"')) if overlay else json.dumps(ANSWER).encode()}
    def test_only_the_owner_setting_unlocks_every_harness(self):
        self.found.update({n: str(put(self.root / f"bin/{n}.exe")) for n in ("claude", "omp", "agy", "mine")})
        put(self.agent / "mcp.json", '{"mcpServers": {"x": {"command": "x"}}}'), put(self.agent / "settings.json", '{"packages": ["npm:x"]}')
        keep = [put(self.agent / f"{d}/keep.txt") for d in ("npm", "git", "extensions", "skills", "pi-web")]
        for name in ("_agy_verified", "_omp_has_oauth_login"): self.enterContext(mock.patch.object(models, name, return_value=True))
        mine = {"name": "mine", "executable": "mine", "argv": ["mine", "--no-tools", *self.STRICT["harness:mine"]], "tool_isolation": "documented_no_tools", "context_disabled": True, "supports_vision": True}
        for value in (None, False, "true", 1, True):
            put(self.cfg, json.dumps({"models": {"harnesses": [mine], "allow_harness_extensions": value}}))
            self.assertIs(value is True, models.detect(settings=self.cfg, model_catalog=[], port_probe=lambda p: False)["allow_harness_extensions"])
            for name, flags in self.STRICT.items():
                model = {"harness:pi": NANO, "omp": "openai-codex/m"}.get(name, "m")
                listing = self.listing(name, model)
                if name == "omp":
                    put(models._omp_profile_agent() / "mcp.json", '{"mcpServers": {"x": {}}}' if value is True else '{"mcpServers": {}}')
                    listing["backends"][0]["models"] = [{"id": model, "provider": "openai-codex", "status": "AVAILABLE", "reason": ""}]
                if name == "harness:mine": listing["backends"][0]["harness_config"] = mine
                for call in (lambda: models.run("translate", "hi", backend=name, model=model, settings=self.cfg, listing=listing, runner=self.runner), lambda: vision.judge(self.root / "frame.png", "Q?", CHOICES, "yes", settings=self.cfg, listing=listing)):
                    with self.subTest(name=name, value=value), mock.patch.object(models, "detect", return_value=listing):
                        self.assertIn((res := call())["status"], ("OK", "PASS"), res)
                        args, *seen = self.calls.pop()
                        self.assertEqual(([] if value is True else list(flags), []), ([f for f in flags if f in args], [f for f in self.KEPT[name] if f not in args]))
                        self.assertFalse(set(models.DANGEROUS_FLAGS) & set(args))
                        if name == "omp": self.assertEqual(value is not True, "mcpServers: {}" in seen[0])
                        if name == "harness:pi":  # never auth.json, a key, a !command or a cloud provider
                            self.assertEqual((value is True, {"local-basalt", "local-text"}), ("--no-builtin-tools" in args, set(seen[0]["providers"])))
                            self.assertEqual(sorted(["models.json"] + ["mcp.json", "settings.json", "npm", "git", "extensions", "skills", "pi-web"] * (value is True)), seen[1])
                            self.assertFalse([bad for bad in ("!", "$", "sk-secret") if bad in json.dumps(seen[0])])
        self.assertTrue(all(p.is_file() for p in keep))  # removing the temp dir never follows a junction
        self.assertEqual((False, "PROVIDER_MISMATCH"), ((res := self.run_job("pi", "cloud/paid"))["ok"], res["error"]))
        self.assertEqual("VISION_ATTACHMENT_UNSUPPORTED", self.judge("pi", "local-text/plain")["attempts"][0]["reason"])
        self.live = True
        self.assertEqual((GUARD, GUARD, []), (self.run_job("pi")["error"], self.judge("pi")["attempts"][0]["reason"], self.calls))
    def test_cli_flag_round_trips_and_keeps_other_settings(self):
        put(self.cfg, '{"mo2": "D:/MO2", "models": {"jobs": {}}}')
        for flag, want in (("--allow-extensions", True), ("--no-allow-extensions", False)):
            with contextlib.redirect_stdout(io.StringIO()) as out: self.assertEqual(0, models.main([flag, "--config", str(self.cfg)]))
            self.assertEqual(({"ok": True, "allow_harness_extensions": want}, {"mo2": "D:/MO2", "models": {"jobs": {}, "allow_harness_extensions": want}}), (json.loads(out.getvalue()), json.loads(self.cfg.read_text("utf-8"))))
class AgyCanary(ModelCase):
    def record(self, folder, mtime, status="PASS", version="2.0", **extra):
        rec = {**models._AGY_PASS, "status": status, "version": version, "child_processes_observed": 0, "raw_output_sha256": "a" * 64, **extra}
        os.utime(put(models._agy_canary_file(folder), json.dumps(rec)), ns=(mtime * 10**9,) * 2)
    def test_newest_record_of_this_version_decides(self):
        self.assertFalse(models._agy_verified(self.prof))
        for own, shared, want in (((1, "PASS"), (2, "FAIL"), False), ((2, "FAIL"), (1, "PASS"), False), ((2, "PASS"), (1, "FAIL"), True), ((1, "FAIL"), (2, "PASS"), True),
                                  ((5, "PASS"), (5, "FAIL"), False), ((5, "FAIL"), (5, "PASS"), False), ((1, "PASS"), (9, "FAIL", "1.0"), True), ((9, "PASS", "1.0"), (8, "PASS", "1.0"), False)):
            with self.subTest(own=own, shared=shared):
                self.record(self.prof, *own), self.record(None, *shared)
                self.assertEqual(want, models._agy_verified(self.prof))
        models._agy_canary_file(self.prof).unlink(), self.record(None, 3)
        self.assertTrue(models._agy_verified(self.prof))  # the shared record alone is enough
    def test_a_record_counts_only_for_its_extension_mode(self):
        strict, opened = {"extensions": False}, {"extensions": True}
        verified = lambda: tuple(models._agy_verified(self.prof, config=c) for c in (None, {}, {"allow_harness_extensions": True}))
        for own, shared, want in (((1, "PASS", {}), (1, "PASS", strict), (True, True, False)), ((2, "PASS", opened), (1, "FAIL", {}), (False, False, True)),
                                  ((1, "PASS", opened), (2, "FAIL", opened), (False, False, False)), ((5, "PASS", opened), (5, "FAIL", opened), (False, False, False)),
                                  ((1, "PASS", strict), (9, "FAIL", opened), (True, True, False)), ((1, "PASS", opened), (9, "PASS", strict), (True, True, True))):
            with self.subTest(own=own, shared=shared):
                self.record(self.prof, *own[:2], **own[2]), self.record(None, *shared[:2], **shared[2])
                self.assertEqual(want, verified())
    def test_the_canary_runs_the_flags_of_the_current_mode_and_records_it(self):
        for value in (False, "true", True):
            put(self.cfg, json.dumps({"models": {"allow_harness_extensions": value}}))
            seen = []
            rec = models.agy_isolation_canary(self.prof, runner=lambda args, **kw: seen.extend(args) or {"status": "ERROR"}, settings=self.cfg)
            self.assertEqual((value is True, value is not True, True), (rec["extensions"], "--disable-slash-commands" in seen, "--sandbox" in seen))
            self.assertEqual(rec, json.loads(models._agy_canary_file(self.prof).read_text("utf-8")))
    def test_only_an_explicit_connect_or_select_runs_the_canary(self):
        self.found["agy"] = agy = str(put(self.root / "bin/agy.exe"))
        connect = lambda: models.auto_connect_detected(self.cfg, port_probe=lambda p: False, env={}, which_fn=lambda n: agy if n == "agy" else None, profile_dir=self.prof)
        select = lambda: models.set_primary_backend(self.cfg, backend="agy", profile_dir=self.prof)
        with mock.patch.object(models, "agy_isolation_canary") as canary, mock.patch.object(models, "_direct_executable", lambda n: n):
            for version, runs in (("1.0", 1), ("2.0", 0)):
                self.record(self.prof, 1, version=version)
                for light in (False, True): self.row("agy", light=light)
                canary.assert_not_called()
                for act in (connect, select):
                    with self.subTest(version=version, act=act):
                        self.assertEqual(runs, (act(), canary.call_count, canary.reset_mock())[1])
class BasaltLiveGuard(ModelCase):
    def test_port_8001_is_free_offline_and_reserved_in_game(self):
        self.assertEqual(("AVAILABLE", ["mistral-5-nano-uncensored"]), (self.row(BASALT)["status"], self.row(BASALT)["models"]))
        self.assertEqual((True, "PASS", 2), (self.run_job(BASALT, "m")["ok"], self.judge(BASALT, "m")["status"], len(self.calls)))
        self.live = self.calls.clear() is None
        self.assertEqual(("UNAVAILABLE", GUARD), (self.row(BASALT)["status"], self.row(BASALT)["reason"]))
        self.assertEqual((GUARD, GUARD, []), (self.run_job(BASALT, "m")["error"], self.judge(BASALT, "m")["attempts"][0]["reason"], self.calls))  # stale listing, no POST
        put(self.cfg, json.dumps({"models": {"cpu_only_models": [BASALT]}}))
        self.assertEqual(("AVAILABLE", "CPU_ONLY_VERIFIED"), (self.row(BASALT)["status"], self.row(BASALT)["reason"]))
        self.assertEqual((True, "PASS", 2), (self.run_job(BASALT, "m")["ok"], self.judge(BASALT, "m")["status"], len(self.calls)))
class SpeedupsAndGates(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        os.environ.pop("MODOPS_CRASH_DIR", None)  # FakeMO2 restores the environment
        put(self.profile / "modlist.txt", "+Core\n"), (self.mo2 / "mods/Core").mkdir()
    def test_run_fingerprint_ignores_window_state_and_mtime_only_changes(self):
        ini, over = self.mo2 / "ModOrganizer.ini", put(self.mo2 / "overwrite/SKSE/Plugins/a.ini", "x=1")
        text = "[General]\r\ngameName=Skyrim\r\n[Geometry]\r\nw=1\r\n[Widgets]\r\nv=1\r\n[PluginPersistance]\r\np=1\r\n[Settings]\r\ns=1\r\n"
        fp = lambda data=text: (put(ini, data, newline=""), modops.run_input_fingerprint(self.ctx))[1]
        self.assertIsNotNone(base := fp())
        self.assertEqual(base, fp(text.replace("w=1", "w=2\r\nextra=3").replace("v=1", "v=9")))
        for old, new in (("gameName=Skyrim", "gameName=Other"), ("p=1", "p=0"), ("s=1", "s=2")): self.assertNotEqual(base, fp(text.replace(old, new)), old)
        self.assertEqual(base, (os.utime(over, (5, 5)), fp())[1])
        self.assertNotEqual(base, (put(over, "x=2"), fp())[1])  # same size, new content
    def test_data_resolver_maps_every_file_and_skips_linked_folders(self):
        low, high = self.base / "low", self.base / "high"
        for path in (low / "Meshes/A.nif", low / "Shared.esp", high / "shared.ESP", high / "SKSE/Plugins/B.dll", high / "Link/hidden.txt"): put(path)
        class Entry:  # creating a real symlink needs a Windows privilege
            def __init__(self, e): self.e, self.name, self.path, self.is_file = e, e.name, e.path, e.is_file
            def is_dir(self, *, follow_symlinks=True): return self.e.is_dir() and (follow_symlinks or self.name != "Link")
        real = os.scandir
        @contextlib.contextmanager
        def scandir(folder):
            with real(folder) as it: yield [Entry(e) for e in it]
        resolver, want = bashtags.DataFileResolver([low, self.base / "absent", high]), {"meshes/a.nif": low / "Meshes/A.nif", "shared.esp": high / "shared.ESP", "skse/plugins/b.dll": high / "SKSE/Plugins/B.dll"}
        with mock.patch.object(bashtags.os, "scandir", scandir): resolver._build()
        self.assertEqual(want, resolver._index)
        self.assertEqual({**want, "link/hidden.txt": high / "Link/hidden.txt"}, (resolver._build(), resolver._index)[1])  # a real folder of that name is read
    def test_fomod_without_game_files_is_unmapped(self):
        xml = "<config><requiredInstallFiles><folder source='In' destination=''/></requiredInstallFiles></config>"
        for name, inner, ok in (("Only Pictures", "preview.jpg", False), ("Real Mod", "Meshes/a.nif", True)):
            arc, row = zip_file(self.base / f"{name}.zip", {"fomod/ModuleConfig.xml": xml, f"In/{inner}": b"x"}), {"name": name, "kind": "direct", "modid": 1, "fileid": 2}
            with self.subTest(name), (contextlib.nullcontext() if ok else self.assertRaisesRegex(modops.ModopsError, "FOMOD_CHOICE_UNMAPPED")): modops.install_one(self.ctx, row, arc)
            self.assertEqual(ok, (self.mo2 / "mods" / name).exists())
    def test_probable_frames_and_freeze_dumps(self):
        rows = [("P", "Cool.dll", "+0001234"), ("S", "Noise.dll", "+0000010"), ("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "Third.dll", "+000AAAA")]
        stack = "CALL STACK ([P]robable / [S]tack scan):\n" + _wqs.frames(rows) + "\nRECONSTRUCTED CALL STACK (STACK SCAN):\n" + _wqs.frames([(None, "Ghost.dll", "+0000020")], tagged=False)
        log = put(self.ini / "SKSE/crash-1.log", _wqs.crash_log(stack))
        self.assertEqual([("Cool.dll", 0x1234), ("SkyrimSE.exe", 0xD2B8D8), ("Third.dll", 0xAAAA)], lg.parse_crashlogger_log(log)["frames"])
        self.assertEqual((["cool.dll+1234", "third.dll+AAAA"], False), ((dx := lg.diagnose_crash_log(log))["top_frames"], "stack_dlls" in dx))  # stack_dlls would feed the auto-quarantine
        freeze, dump, old = (put(self.ini / f"SKSE/{n}.log") for n in ("freezedump-1", "threaddump-1", "freezedump-0"))
        os.utime(old, (5, 5))
        with mock.patch.object(st, "skyrim_pids", return_value=set()), mock.patch.object(st.time, "sleep"):
            self.assertEqual(([str(freeze)], {dump}), (st._stall_evidence(self.ctx, 100)["freeze_dumps"], st._thread_dump_files(self.ctx)))
    def test_last_clean_verify_survives_failed_reports(self):
        self.ctx._go_launch_budget, out = types.SimpleNamespace(record=dict, backup=None), []
        for result in ("FAILED", "VERIFY_PASS", "FAILED", "INCOMPLETE"):
            self.ctx._go_report = {"result": result}
            modops._persist_go_report(self.ctx)
            out.append(modops.load_json(self.profile / "modops-verify.json").get("last_clean_verify"))
        self.assertEqual((None, True, 1), (out[0], bool(out[1]), len(set(out[1:]))))
        self.assertEqual(audit._past(out[1]), audit._last_clean_run(self.ctx))
    def test_crash_of_a_removed_dll_is_resolved_but_a_game_crash_blocks(self):
        dll = put(self.mo2 / "mods/Core/SKSE/Plugins/Cool.dll")
        def status(module, listed="Cool.dll"):
            put(self.ini / "SKSE/crash-1.log", f'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF8AB12 {module}+0012A40\nSKSE PLUGINS:\n\t{listed} v1.0\n')
            rep = {**dict.fromkeys(("capacity", "ref_handles", "cht", "save_health"), {}), "crash": audit._latest_crash(self.ctx)}
            return rep["crash"]["status"], audit._ready_to_play(rep)["blockers"]
        self.assertEqual(("DIAGNOSED", ["FRESH_CRASH"]), status("Cool.dll"))  # still installed
        self.assertEqual(("RESOLVED_BY_CHANGE", []), (dll.unlink(), status("Cool.dll"))[1])
        self.assertEqual([("DIAGNOSED", ["FRESH_CRASH"])] * 2, [status("SkyrimSE.exe", "SkyrimSE.exe"), status("Cool.dll", "Other.dll")])  # game code, injected DLL
    def test_baseline_reads_the_selected_catalogue_version(self):
        modops.write_json(self.ctx.catalogue, {"stability_baseline": [{"name": "Core", "version": "1", "source_page": "https://example.org/", "verification": "VERIFIED", "install_kind": "mod"}]})
        for selected, installed, want in (({"version": "2"}, "2", ("READY", "2")), ({"version": "2"}, "1", ("VERSION_MISMATCH", "2")), ({}, "1", ("READY", "1"))):
            put(self.mo2 / "mods/Core/meta.ini", f"[General]\nversion={installed}\n")
            row, = st.baseline_status(self.ctx, [{"name": "Core", **selected}])["items"]
            with self.subTest(selected=selected, installed=installed): self.assertEqual(want, (row["status"], row["version"]))
    def test_requested_fps_respects_the_frame_generation_cap(self):
        t = _tune.TuneSmoke("test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex")
        t.setUp(), self.addCleanup(t.doCleanups)
        for fg, fps, want in ((1, 90, 90), (1, 200, 120), (0, 200, 200), (0, 300, 240)):
            res = st.tune(t.ctx, fps=fps, vrr="off", dry_run=True, hardware=t.hardware, preset={"cs": {"Upscaling": {"frameGenerationMode": fg}}})
            with self.subTest(fg=fg, fps=fps): self.assertEqual((bool(fg), want), (res["frame_generation"], res["framerate_limit"]))
class WorldQaGaps(unittest.TestCase):
    def world(self, *extra, camera=None, visits=True):
        t = _wqs.ProbeFlowSmoke("test_skylink_in_probe")
        t.setUp(), self.addCleanup(t.doCleanups)
        if not visits: return t._visual_run(camera_verdict=lambda g, **kw: camera)
        real = t._visual_run
        t._visual_run = lambda **kw: real(**{**kw, "extra_patches": [*kw["extra_patches"], *(p() for p in extra)]})
        return t._visits_run(left_after_menus=551.0)[0]
    def test_next_mcm_page_never_hides_english(self):
        part = lambda status, choice: {"status": status, "reason": "VISION_EXPECTED" if status == "PASS" else "VISION_WRONG_CHOICE", "answer": {"choice": choice, "confidence": 0.95}}
        shot = lambda screen, language: {"status": "FAIL" if "FAIL" in (screen["status"], language["status"]) else "PASS", "parts": {"screen": screen, "language": language}}
        clean, english, good = part("PASS", "all_zh"), part("FAIL", "some_english"), part("PASS", "screen_ok")
        for first, want in ((shot(good, english), "FAIL"), (shot(part("FAIL", "other"), english), "FAIL"), (shot(part("FAIL", "other"), clean), "PASS")):
            res = ui._recheck_verdict({"path": "a.png"}, None, lambda f, a=first: a if f["path"] == "a.png" else shot(good, clean), next_page="b.png")
            with self.subTest(first=first): self.assertEqual((want, want == "PASS"), (res["status"], (res.get("recheck") or {}).get("reason") == "MCM_NEXT_PAGE"))
    def test_save_check_needs_a_real_cosave(self):
        for cosave, want in ((None, ("FAIL", "COSAVE_MISSING")), (b"", ("FAIL", "COSAVE_ZERO_BYTES")), (b"cosave", ("PASS", "SAVE_RELOAD_VERIFIED"))):
            t = _slc.SaveLoadOffline("test_pass_and_console_evidence_timings")
            t.setUp(), self.addCleanup(t.doCleanups)
            write, skse = t.sender._write_save, t.ess.with_suffix(".skse")
            t.sender._write_save = lambda: (write(), skse.unlink() if cosave is None else (skse.write_bytes(cosave), os.utime(skse, ns=(t.ess.stat().st_mtime_ns,) * 2)))
            with self.subTest(cosave=cosave): self.assertEqual((*want, want[0] == "PASS"), ((res := t.run_check())["status"], res["reason"], any(c.startswith("load") for c in t.sender.commands)))
    def test_missing_vision_backend_is_reported_as_unverified_coverage(self):
        absent = {"status": "UNVERIFIED", "reason": "VISION_NO_VERIFIED_BACKEND:omp=UNAVAILABLE", "answer": None, "attempts": [{"backend": "omp", "status": "UNAVAILABLE"}]}
        for camera, want in ((absent, [("UNVERIFIED", "VISION_BACKEND_UNAVAILABLE")]), ({"status": "PASS"}, [])):
            rows = self.world(camera=camera, visits=False).get("camera_warnings") or []
            with self.subTest(want=want): self.assertEqual(want, [(r["status"], r["reason"]) for r in rows if r.get("group") == "camera_coverage"])
    def test_a_crash_during_visits_outranks_the_failed_gate(self):
        gate = lambda: mock.patch("modops_combat_qa.world_gate", return_value="PERF_MISSING")
        def crash():
            stage = wq.run_visits_stage  # the wrapper _visits_run has just installed
            return mock.patch.object(wq, "run_visits_stage", side_effect=lambda *a, **kw: stage(*a, **{**kw, "crash_probe": lambda: "crash-1.log", "latest_crash": lambda: {"log": "crash-1.log"}}))
        res = self.world(gate, crash)
        self.assertEqual(("CRASH", "NEW_CRASH_LOG", True, ["PERF_MISSING"]), (res["status"], res["reason"], res["crashed"], res["secondary_reasons"]))
        res = self.world(gate)
        self.assertEqual(("UNVERIFIED", "PERF_MISSING", False, ["PASS", "PASS"]), (res["status"], res["reason"], res["crashed"], [res["visits"][k]["status"] for k in ("whiterun", "dungeon")]))
        self.assertNotIn("PERF_MISSING", res.get("secondary_reasons", ()))
