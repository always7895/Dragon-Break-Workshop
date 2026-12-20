"""Synthetic TEMP-only MO2 test context. Never uses the owner's installation."""
from pathlib import Path
import argparse
import os
import sys
import tempfile
from unittest import mock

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
        patcher = mock.patch.object(modops_toolpins, name, value)
        patcher.start()
        test.addCleanup(patcher.stop)

class FakeMO2:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="minimal-smoke-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.settings = mock.patch.dict(os.environ, {
            "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json"),
            "MODOPS_RULES": str(self.base / "rules.json"),
            "MODOPS_PLUGIN_LIGHT": str(self.base / "absent-plugin-light.json"),
            "MODOPS_BROWSER_DOWNLOADS": str(self.base / "BrowserDownloads"),
            "MODOPS_SKIP_JOB_CHECK": "1",
            "MODOPS_NO_MODEL_CONFIG": "1",
            "MODOPS_DOWNLOAD_CACHE": "off",
            "DBW_NO_OPEN_PAGES": "1",
        })
        self.settings.start()
        self.addCleanup(self.settings.stop)
        # Synthetic rules (MODOPS_RULES above) are a test seam; go/update refuse them for real
        # runs (require_pinned_rules), tested on its own in test_f4_tool_pins.
        rules_gate = mock.patch.object(modops, "require_pinned_rules", lambda ctx: None)
        rules_gate.start()
        self.addCleanup(rules_gate.stop)
        # The launch headroom guard reads real RAM/VRAM and may stop LLM servers: tests never do.
        import modops_hostlock
        for name in ("guard_game_launch", "handoff_gpu_to_skyrim"):
            headroom = mock.patch.object(modops_hostlock, name, lambda *_a, **_kw: None)
            headroom.start()
            self.addCleanup(headroom.stop)
        # F-07: keyless and isolated from the host's MO2 nxm handler and Credential Manager.
        import modops_nexus_api
        for name, value in (("read_credential", lambda **_kw: None), ("mo2_handler_matches", lambda *_a, **_kw: False)):
            patch = mock.patch.object(modops_nexus_api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        trust_synthetic_tools(self)
        # F2: a fake tree carries none of the critical reports (LOOT, SKSE scan, masters, ...), so
        # go-level smoke tests hold the F2 gates open-neutral; test_f2_critical_gates covers them.
        for target, value in (("critical_gate_failures", lambda *a, **k: []),
                              ("critical_outcome", lambda report, outcome: outcome)):
            patcher = mock.patch.object(modops, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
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
                patcher = mock.patch.object(tgt, attr, side_effect=fn)
                patcher.start()
                self.addCleanup(patcher.stop)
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
