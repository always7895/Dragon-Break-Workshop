"""Synthetic TEMP-only MO2 test context. Never uses the owner's installation."""
from pathlib import Path
import argparse
import json
import os
import sys
import tempfile
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
_REAL_BUILD_IDENTITY = modops.build_identity
_BUILD_IDENTITY = None

def _cached_build_identity():
    global _BUILD_IDENTITY
    if _BUILD_IDENTITY is None:
        _BUILD_IDENTITY = _REAL_BUILD_IDENTITY()
    return _BUILD_IDENTITY

def _offline_models(*_a, **_k):
    return {"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}

def _synthetic_hw(*_a, **_k):
    return {"free_ram_gb": 32.0, "total_ram_gb": 64.0, "free_vram_gb": [24.0], "gpu": "Synthetic GPU", "disks": {}, "warnings": []}

def _synthetic_plan_hw(*_a, **_k):
    return {"cpu_name": "Synthetic CPU", "cpu_cores": 8, "ram_bytes": 64 * 2**30, "gpu_name": "Synthetic GPU", "vram_bytes": 32 * 2**30, "display_width": 3840, "display_height": 2160, "refresh_hz": 120, "mo2_free_bytes": 99 * 2**30}

def trust_synthetic_tools(test):
    """Accept synthetic tool executables (placeholder bytes) for tests of other behaviour.

    The pin table and .NET checks themselves are covered by test_f4_tool_pins."""
    import modops_toolpins
    for name, value in (("is_pinned", lambda name, sha256: True),
                        ("check_dotnet", lambda name, exe, **_: {"tool": name, "dotnet": "NOT_REQUIRED"})):
        test.enterContext(mock.patch.object(modops_toolpins, name, value))

def put(path, data=b"x", newline=None):
    """Write bytes or UTF-8 text to path, creating its folders; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data, encoding="utf-8", newline=newline)
    return path

def zip_file(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path

class FakeClock:
    def __init__(self):
        self.t = 0.0
    def now(self):
        return self.t
    def sleep(self, seconds):
        self.t += seconds

class FakeProc:
    def __init__(self, pid=4242, exits_at=None, clock=None):
        self.pid, self.exits_at, self.clock = pid, exits_at, clock
    def poll(self):
        return 0 if self.exits_at is not None and self.clock.now() >= self.exits_at else None

class FakeUia:
    def __init__(self, fail_on=None):
        self.specs, self.fail_on = [], fail_on
    def run(self, spec):
        self.specs.append(spec)
        steps = [{"op": s["op"], "name": s.get("name", ""), "ok": self.fail_on is None or s.get("name") != self.fail_on,
                  "error": "element not found: " + str(s.get("name"))} for s in spec["steps"]]
        return {"ok": all(s["ok"] for s in steps), "steps": steps}

def make_hooks(clock, *, logs=None, queue=None, uia_driver=None, proc=None, lease=None):
    import modops_gui_run
    logs, terminated = logs if logs is not None else {}, []
    hooks = modops_gui_run.Hooks(now=clock.now, sleep=clock.sleep,
                                 fetch_json=lambda u: queue() if callable(queue) else (queue or {"queue_running": [], "queue_pending": []}),
                                 lease=lease or (lambda ctx: None), launch=lambda exe, args: proc or FakeProc(clock=clock),
                                 uia=uia_driver or FakeUia(), terminate=terminated.append, read_text=lambda p: logs.get(str(p), ""))
    hooks.terminated, hooks.logs = terminated, logs
    return hooks

def easynpc_launch(mods, appdata, hooks, clock, log, masters=("Skyrim.esm",), forms=()):
    """A hooks.launch that logs `log` and leaves a fresh merge folder, as a finished EasyNPC build does."""
    from easynpc_fixture import make_plugin
    def launch(exe, args):
        hooks.logs[str(put(appdata / "Log_20261124_134855_1.txt"))] = log
        make_plugin(mods / "NPC Merge 2026-11-24" / "NPC Appearances Merged.esp", list(masters), forms)
        put(mods / "NPC Merge 2026-11-24" / "build_info.json", "{}")
        return FakeProc(clock=clock)
    return launch

def fake_xedit(data=b"xedit"):
    return lambda ctx: put(Path(ctx.tools) / "xEdit/SSEEdit64.exe", data)

XEDIT_NO_TERRAIN = fake_xedit(b"SSEEdit TfrmLODGen cbObjectsLOD cbTreesLOD")

def go_stubs(base, skip=()):
    """Patches for the tool, network and desktop steps of go; enter a test's own patches after these to override one."""
    import modops_mcm, modops_stability
    stubs = {modops.Context: {"validate_live": None},
             modops: {"repair_mod_acls": None, "ensure_7zip": base / "7za.exe", "ensure_skse": None, "ensure_engine_part2": None, "check_skse_sources": [],
                      "acquire": {}, "go_loot": {"status": "SKIPPED"}, "generate": False},
             modops_mcm: {"apply": {"blockers": []}},
             modops_stability: {"capacity": {"over_capacity": False}, "tune": {"status": "PASS"}, "disk_preflight": {"warnings": []}, "skse_scan": {"disabled": []},
                                "loot_sort": {"dirty_plugins": []}, "grass_precache": {"status": "PREGENERATED"}, "soak": {"status": "PASS"},
                                "baseline_status": {"ready": True, "blockers": [], "unverified": []}}}
    return [mock.patch.object(owner, name, return_value=value) for owner, rows in stubs.items() for name, value in rows.items() if name not in skip]

def github_release(repo, sha="ab" * 32):
    name = f"{repo.split('/')[1]}-1.0.zip"
    return {"tag_name": "v1.0", "assets": [{"name": name, "digest": "sha256:" + sha,
                                            "browser_download_url": f"https://github.com/{repo}/releases/download/v1.0/{name}"}]}

def tier_batch(count=0, auto=0, clicks=0, direct=0, error=None):
    return {"count": count, "auto_direct": auto, "click_count": clicks, "grow_ok": error is None, "grow_error": error, "api_calls": 0,
            "call_budget": "OK", "source_breakdown": {"global_auto_direct": direct}}

class FakeMO2:
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="minimal-smoke-")))
        self.enterContext(mock.patch.dict(os.environ, {
            "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json"),
            "MODOPS_RULES": str(self.base / "rules.json"),
            "MODOPS_PLUGIN_LIGHT": str(self.base / "absent-plugin-light.json"),
            "MODOPS_BROWSER_DOWNLOADS": str(self.base / "BrowserDownloads"),
            "MODOPS_SKIP_JOB_CHECK": "1",
            "MODOPS_NO_MODEL_CONFIG": "1",
            "MODOPS_DOWNLOAD_CACHE": "off",
            "DBW_NO_OPEN_PAGES": "1",
        }))
        # Synthetic rules (MODOPS_RULES above) are a test seam; go/update refuse them for real
        # runs (require_pinned_rules), tested on its own in test_f4_tool_pins.
        self.enterContext(mock.patch.object(modops, "require_pinned_rules", lambda ctx: None))
        # The launch headroom guard reads real RAM/VRAM and may stop LLM servers: tests never do.
        import modops_hostlock
        for name in ("guard_game_launch", "handoff_gpu_to_skyrim"):
            self.enterContext(mock.patch.object(modops_hostlock, name, lambda *_a, **_kw: None))
        # F-07: keyless and isolated from the host's MO2 nxm handler and Credential Manager.
        import modops_nexus_api
        for name, value in (("read_credential", lambda **_kw: None), ("mo2_handler_matches", lambda *_a, **_kw: False)):
            self.enterContext(mock.patch.object(modops_nexus_api, name, value))
        trust_synthetic_tools(self)
        # F2: a fake tree carries none of the critical reports (LOOT, SKSE scan, masters, ...), so
        # go-level smoke tests hold the F2 gates open-neutral; test_f2_critical_gates covers them.
        for target, value in (("critical_gate_failures", lambda *a, **k: []),
                              ("critical_outcome", lambda report, outcome: outcome)):
            self.enterContext(mock.patch.object(modops, target, value))
        if not getattr(self, "REAL_HOST_PROBES", False):
            import modops_autodebug, modops_models, modops_plugincheck, modops_stability
            for tgt, attr, fn in (
                (modops_stability, "hardware_report", _synthetic_hw),
                (modops_stability, "planning_hardware", _synthetic_plan_hw),
                (modops_models, "detect", _offline_models),
                (modops_plugincheck.time, "sleep", lambda *_a, **_k: None),
                (modops, "build_identity", _cached_build_identity),
                (modops_autodebug, "event_evidence", lambda *_a, **_k: None),
                (os, "fsync", lambda fd: os.fstat(fd) and None),
            ):
                self.enterContext(mock.patch.object(tgt, attr, side_effect=fn))
        self.mo2 = self.base / "MO2"
        self.game = self.base / "Game"
        self.ini = self.base / "MyGames"
        for p in [self.mo2 / "mods", self.mo2 / "profiles", self.mo2 / "downloads",
                  self.game / "Data", self.ini]:
            p.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"fake MO2")
        (self.game / "SkyrimSE.exe").write_bytes(b"fake game")
        (self.game / "runtime.version").write_text("1.7.104\n", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"fake SKSE")
        (self.game / "skse64_1_7_104.dll").write_bytes(b"fake SKSE")
        self.args = argparse.Namespace(
            mo2=str(self.mo2), game_root=str(self.game), ini_dir=str(self.ini),
            downloads=str(self.mo2 / "downloads"), backup_dir=str(self.base / "backups"),
            tools_dir=str(self.base / "tools"), profile="Smoke", catalog=str(self.base / "catalog.json"),
            dry_run=False, wait_seconds=0, launch_timeout=0, apply=False, no_world_qa=True, world_review=False)
        self.ctx = modops.Context(self.args)
        self.ctx.rules = {}

    def official_font_assets(self, missing=()):
        """Opt-in official BSA layout for go tests unrelated to font availability."""
        from _helpers import bsa_file
        resources = {
            "interface/fontconfig_cn.txt": (
                b'fontlib "Interface\\fonts_cn.swf"\n'
                b'map "$EverywhereFont" = "DFMing-B5 Otf W9" Normal\n'),
            "interface/fonts_cn.swf": b"FWSsynthetic-official-font",
        }
        for name in missing:
            del resources[name]
        path = self.game / "Data" / "Skyrim - Interface.bsa"
        path.write_bytes(bsa_file(resources, compressed=True, embedded=True))
        return path

    def entry(self, name="Example Mod", **kw):
        data = {"name": name, "enabled": True, "priority": 0, "kind": "local",
                "modid": 0, "fileid": None, "archive": "", "version": "1.0", "plugins": []}
        data.update(kw)
        return data

    def catalog(self, entries):
        modops.write_json(self.base / "catalog.json",
                          {"schema": "modops.modlist-catalog.v1", "entries": entries})

    def profile_files(self, **texts):
        """profile_files(modlist="+A\n", plugins="*A.esp\n") writes those .txt files of the Smoke profile."""
        for name, text in texts.items():
            put(self.ctx.profile_dir / f"{name}.txt", text)

    def cli_args(self):
        return ["--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--catalog", str(self.base / "catalog.json")]

class FakeEasyNpc(FakeMO2):
    """FakeMO2 with the Lux mod, an EasyNPC tool folder and its log folder."""
    SPEC, MODLIST = {"enabled": True, "idle_wait_seconds": 0}, "+Lux\n"

    def setUp(self):
        super().setUp()
        self.profile, self.appdata, self.clock, self.starts = self.ctx.profile_dir, self.base / "localappdata" / "EasyNPC", FakeClock(), 0
        self.profile_files(modlist=self.MODLIST)
        put(self.mo2 / "mods/Lux/Lux.esp")
        put(self.mo2 / "tools/EasyNPC-0.9.6/EasyNPC.exe")
        self.appdata.mkdir(parents=True)

    def autogen(self, hooks, **kw):
        import modops_autogen
        return modops_autogen.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks,
                                              **{"snapshot": lambda ctx, mods=(): self.base / "snap", "restore": lambda s: None, **kw})

    def run_easynpc(self, log, **plugin):
        hooks = make_hooks(self.clock)
        launch = easynpc_launch(self.mo2 / "mods", self.appdata, hooks, self.clock, log, **plugin)
        def counted(exe, args):
            self.starts += 1
            return launch(exe, args)
        hooks.launch = counted
        return self.autogen(hooks)

class FakeLod(FakeMO2):
    """FakeMO2 with the Lux mod and scripted TexGen, xLODGen and DynDOLOD runs."""
    def setUp(self):
        super().setUp()
        self.profile, self.clock, self.restores = self.ctx.profile_dir, FakeClock(), []
        self.add_mod("Lux", plugin="Lux.esp")
        self.profile_files(modlist="+Lux\n+DynDOLOD Output\n")

    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        for rel, data in (*(((plugin, b"P" * 10),) if plugin else ()), *((rel, b"x") for rel in files)):
            put(folder / rel, data)
        return folder

    def tools_installed(self):
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])

    def hooks_for_success(self, fail_exe=None):
        import modops_autogen as ag
        hooks, started = make_hooks(self.clock), []
        def launch(exe, args):
            exe = Path(exe)
            started.append(exe.name)
            if exe.name != fail_exe:
                put(Path(args[1][3:].rstrip("\\")) / "out.bin", exe.name.encode())
                tool = next(t for t in ("texgen", "xlodgen", "dyndolod") if t in exe.stem.lower())
                hooks.logs[str(exe.parent / ag.DEFAULT_TOOLS[tool]["log"])] = "Done\nTexGen completed successfully\nDynDOLOD plugins generated successfully\n" + "".join(
                    f"LODGen generated object LOD for {w} successfully\n" for w in ag.DEFAULT_WORLDSPACES)
            return FakeProc(clock=self.clock)
        hooks.launch, hooks.started = launch, started
        return hooks

class FakeBodySlide(FakeMO2):
    """FakeMO2 with a BodySlide tool mod and one SliderSet source mod per GROUPS row; the last group is the one built."""
    TOOL, GROUPS = "BodySlide and Outfit Studio 6.1.0", {"CBBE": "CBBE", "3BA": "CBBE Bodies"}

    def setUp(self):
        super().setUp()
        self.slides = lambda mod: self.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        self.profile_files(modlist="".join(f"+{mod}\n" for mod in (self.TOOL, *self.GROUPS)))
        exe = put(self.slides(self.TOOL) / "BodySlide.exe", b"pinned-body-fixture")
        put(exe.with_name("Config.xml"), "<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath><OutputDataPath></OutputDataPath><GameDataPaths><SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>")
        for mod, name in self.GROUPS.items():
            for rel, text in ((f"SliderSets/{mod}.osp", "<SliderSet/>"), (f"SliderGroups/{mod}.xml", f'<SliderGroups><Group name="{name}"/></SliderGroups>'), ("ShapeData/shape.nif", "shape v1"),
                              ("SliderPresets/p.xml", '<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset><Preset name="CBBE Slim"><Group name="CBBE"/></Preset></SliderPresets>')):
                put(self.slides(mod) / rel, text)
        self.config = {"enabled": True, "tool_mod": self.TOOL, "source_mods": list(self.GROUPS), "preset": "CBBE Curvy", "groups": [name], "output_mod": "BodySlide Output",
                       "tool_sha256": modops.sha256(exe), "timeout_seconds": 30}
        self.target = self.mo2 / "mods" / "BodySlide Output"
        for name in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            self.enterContext(mock.patch(name, return_value=False))

class FakeRenewal(FakeMO2):
    """FakeMO2 with an active OldMod and a downloaded NewMod archive to renew it with."""
    def setUp(self):
        super().setUp()
        from _helpers import group, plugin_bytes
        self.prof, self.state, esp = self.ctx.profile_dir, self.base / "state", plugin_bytes([group("DIAL", b"")])
        (self.prof / "saves").mkdir(parents=True)
        self.profile_files(modlist="+OldMod\n", plugins="*Skyrim.esm\n*OldMod.esp\n", loadorder="Skyrim.esm\nOldMod.esp\n")
        put(self.mo2 / "mods/OldMod/OldMod.esp", esp)
        self.catalog([self.entry("OldMod", kind="nexus", category="Animation", modid=1111, fileid=2222, plugins=["OldMod.esp"], priority=1)])
        self.sha = modops.sha256(zip_file(self.mo2 / "downloads/NewMod-1.0.zip", {"NewMod.esp": esp}))
        for name in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            self.enterContext(mock.patch(name, return_value=False))

    def renew(self, spec, execute=True, **kw):
        import modops_size
        return modops_size.execute_renewal(self.ctx, spec, execute=execute, **{"save_mode": "clean_save", "state_dir": self.state, "snap_root": self.base / "snaps",
                                                                               "store_root": self.base / "store", **kw})

class FakeCuration(FakeMO2):
    """FakeMO2 with one catalogue row, one Nexus category slot and SOURCES as the pinned GitHub mods."""
    SOURCES, PAGE = [], 6

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots = put(self.base / "slots.json", json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                                                               "tier_expansion_categories": [{"nexus_category": "Alpha", "category": "Core", "quota": 1}]}))
        self.gsrc = put(self.base / "global.json", json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [
            {"kind": "github", "platform": "github", "repo": "auth/" + row["name"], "category": "Core", "plugins": [], **row} for row in self.SOURCES]}))
        self.queries, self.next_id = [], 5000

    def query(self, q, _v=None):
        self.queries.append(q)
        nodes = [{"modId": self.next_id + i, "name": f"Nx {self.next_id + i}", "summary": "SE", "version": "1.0"} for i in range(self.PAGE)]
        self.next_id += self.PAGE
        return {"mods": {"nodes": nodes}}

class ModelSettings:
    """A temporary local-settings.json holding DOC, with no API key in the environment."""
    DOC = {"models": {}}

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="dbw-models-")))
        self.cfg = put(self.root / "local-settings.json", json.dumps(self.DOC))
        self.enterContext(mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")}))
        for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "MODOPS_ALLOW_PAID_API"):
            os.environ.pop(name, None)

    def doc(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))
