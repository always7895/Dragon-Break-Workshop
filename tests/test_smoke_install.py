import contextlib, hashlib, os, shutil, struct, subprocess, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree
from fixture import FakeMO2, modops
import modops_stability, modops_worldqa

def fake_plain_single_launch(ctx, **_kwargs):
    modops.game_save_backup(ctx), modops.game_launch_claim(ctx), modops.game_pid_observed(ctx, {4242})
    ctx._last_game_launch = {"booted": True, "game_closed": True, "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED"}}
    return True
def _zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for k, v in files.items(): z.writestr(k, v)
    return path
def _ab_xml():
    return "<config><installSteps><installStep name='Pick'><optionalFileGroups><group name='Variant' type='SelectExactlyOne'><plugins><plugin name='A'><files><folder source='A' destination=''/></files></plugin><plugin name='B'><files><folder source='B' destination=''/></files></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>"

def fake_pe_skse_dll(name="Demo", runtime=None, independent=False):
    runtime = (1 << 24) | (7 << 16) | (104 << 4) if runtime is None else runtime
    data = bytearray(0x1800)
    data[0:2], data[0x80:0x84], data[0x188:0x190], data[0x380:0x393] = b"MZ", b"PE\0\0", b".rdata\0\0", b"SKSEPlugin_Version\0"
    for fmt, off, vals in (("<I", 0x3C, (0x80,)), ("<HHIIIHH", 0x84, (0x8664, 1, 0, 0, 0, 0xF0, 0x2022)), ("<H", 0x98, (0x20B,)),
                           ("<I", 0x98 + 60, (0x200,)), ("<II", 0x98 + 112, (0x1100, 0x100)), ("<IIII", 0x188 + 8, (0x1000, 0x1000, 0x1000, 0x200)),
                           ("<II", 0x314, (1, 1)), ("<III", 0x31C, (0x1140, 0x1150, 0x1160)), ("<I", 0x340, (0x1200,)), ("<I", 0x350, (0x1180,)), ("<II", 0x400, (1, 7))):
        struct.pack_into(fmt, data, off, *vals)
    data[0x408:0x408 + len(name)] = name.encode("ascii")
    struct.pack_into("<II" if independent else "<I", data, 0x400 + (772 if independent else 780), *((2, 5) if independent else (runtime,)))
    return bytes(data)

def _go_patches(base, *, launch_mock=None, mock_acquire=True):
    ps = [mock.patch.object(modops.Context, "validate_live"), mock.patch.object(modops, "repair_mod_acls"),
          mock.patch.object(modops, "ensure_7zip", return_value=base / "7za.exe"), mock.patch.object(modops, "ensure_skse"),
          mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "check_skse_sources", return_value=[]),
          mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}), mock.patch("modops_mcm.apply", return_value={"blockers": []}),
          mock.patch.object(modops, "generate", return_value=False), launch_mock or mock.patch.object(modops, "launch", side_effect=fake_plain_single_launch),
          mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}), mock.patch.object(modops_stability, "tune", return_value={"status": "PASS"}),
          mock.patch.object(modops_stability, "hardware_report", return_value={"free_ram_gb": 32.0}), mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}),
          mock.patch("modops_models.detect", return_value={"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}),
          mock.patch("modops_plugincheck.time.sleep", return_value=None),
          mock.patch.object(modops_stability, "skse_scan", return_value={"disabled": []}), mock.patch.object(modops_stability, "loot_sort", return_value={"dirty_plugins": []}),
          mock.patch.object(modops_stability, "grass_precache", return_value={"status": "PREGENERATED"}),
          mock.patch.object(modops_stability, "baseline_status", return_value={"ready": True, "blockers": [], "unverified": []}),
          mock.patch.object(modops_stability, "soak", return_value={"status": "PASS"})]
    if mock_acquire: ps.append(mock.patch.object(modops, "acquire", return_value={}))
    return ps

class InstallSmoke(FakeMO2, unittest.TestCase):
    def test_zip_nexus_rules_and_preferences(self):
        arc = _zip(self.base / "fake.zip", {"Data/Smoke.esp": b"TES4" + bytes(200), "Data/textures/texture.dds": b"pixels"})
        row = self.entry("Example Mod")
        self.assertTrue(modops.install_one(self.ctx, row, arc) and (self.mo2 / "mods" / row["name"] / "Smoke.esp").is_file() and not modops.install_one(self.ctx, row, arc) and modops.sha256(arc) == modops.installed_meta(self.ctx, row)["sha256"])
        pinned = self.entry("Owner Pin", kind="nexus", modid=89496, fileid=807132, archive="unavailable.zip", plugins=["Owner.esp"])
        folder = self.mo2 / "mods" / pinned["name"]
        folder.mkdir()
        (folder / "Owner.esp").write_bytes(b"TES4")
        self.ctx.rules = {"fomod_choices": {"89496:807132": ["Pick / Choice"]}}
        with mock.patch("builtins.print") as out: self.assertFalse(modops.requires_install(self.ctx, pinned))
        out.assert_not_called()
        self.assertEqual(({}, False, b"TES4"), (modops.acquire(self.ctx, [pinned], wait_seconds=0), (self.mo2 / "downloads" / "modops-nexus-click.html").exists(), (folder / "Owner.esp").read_bytes()))
        nrow = self.entry("Nexus Pin", kind="nexus", modid=32, fileid=54, archive="nexus-pin.zip")
        narc = _zip(self.mo2 / "downloads" / nrow["archive"], {"fomod/ModuleConfig.xml": _ab_xml(), "A/selected.txt": b"A", "B/selected.txt": b"B"})
        self.ctx.rules, self.ctx.verified_nexus_md5 = {"fomod_choices": {"32:54": ["Pick / Variant / A"]}}, {nrow["name"]: modops.md5(narc)}
        self.assertTrue(modops.install_one(self.ctx, nrow, narc))
        sel = self.mo2 / "mods" / nrow["name"] / "selected.txt"
        self.assertEqual((b"A", False), (sel.read_bytes(), modops.requires_install(self.ctx, nrow)))
        self.ctx.rules["fomod_choices"]["32:54"] = ["Pick / Variant / B"]
        narc_bytes = narc.read_bytes()
        narc.unlink()
        with mock.patch("builtins.print") as out: self.assertFalse(modops.requires_install(self.ctx, nrow))
        out.assert_any_call("[install] Nexus Pin: rule change pending archive")
        self.assertEqual(({}, False, b"A"), (modops.acquire(self.ctx, [nrow], wait_seconds=0), (self.mo2 / "downloads" / "modops-nexus-click.html").exists(), sel.read_bytes()))
        narc.write_bytes(narc_bytes)
        self.assertTrue(modops.requires_install(self.ctx, nrow) and modops.install_one(self.ctx, nrow, narc, replace=True) and (sel.read_bytes(), modops.requires_install(self.ctx, nrow)) == (b"B", False))
        for kind, modid, fid, esp, msg_name in (("missing_payload", 401, 501, "Required.esp", "Broken Nexus Pin"), ("fileid_update", 402, 502, "Current.esp", "Updated Nexus Pin")):
            r = self.entry(msg_name, kind="nexus", modid=modid, fileid=fid, archive=f"missing-{kind}.zip", plugins=[esp])
            a = _zip(self.base / f"{kind}.zip", {esp: b"TES4"})
            self.ctx.rules, self.ctx.verified_nexus_md5 = {"fomod_choices": {f"{modid}:{fid}": ["Original choice"]}}, {r["name"]: modops.md5(a)}
            self.assertTrue(modops.install_one(self.ctx, r, a) and not modops.requires_install(self.ctx, r))
            if kind == "missing_payload":
                (self.mo2 / "mods" / r["name"] / esp).unlink()
                self.ctx.rules["fomod_choices"][f"{modid}:{fid}"] = ["Changed choice"]
            else: r["fileid"], self.ctx.rules = 503, {}
            with mock.patch("builtins.print") as out2: self.assertTrue(modops.requires_install(self.ctx, r))
            out2.assert_any_call(f"[install] {msg_name}: rule change pending archive")
            self.assertFalse((self.ctx.downloads / "modops-nexus-click.html").exists())
        srow, sarc = self.entry("Pin Swap", kind="direct", modid=31, fileid=52), _zip(self.base / "pin-swap.zip", {"fomod/ModuleConfig.xml": _ab_xml(), "A/selected.txt": b"A", "B/selected.txt": b"B"})
        self.ctx.rules = {"fomod_choices": {"31:52": ["Pick / Variant / A"]}}
        self.assertTrue(modops.install_one(self.ctx, srow, sarc))
        target, receipt = self.mo2 / "mods" / srow["name"], self.mo2 / "mods" / srow["name"] / ".modops-install.json"
        self.assertEqual((["Pick / Variant / A"], False), (modops.load_json(receipt)["install_rule_inputs"]["fomod_choices"], modops.requires_install(self.ctx, srow)))
        self.ctx.rules["fomod_choices"]["31:52"] = ["Pick / Variant / B"]
        self.assertTrue(modops.requires_install(self.ctx, srow) and modops.install_one(self.ctx, srow, sarc, replace=True) and ((target / "selected.txt").read_bytes(), modops.requires_install(self.ctx, srow)) == (b"B", False))
        modops.write_json(receipt, {k: v for k, v in modops.load_json(receipt).items() if k != "install_rule_inputs"})
        self.assertTrue(modops.requires_install(self.ctx, srow) and modops.install_one(self.ctx, srow, sarc, replace=True) and ((target / "selected.txt").read_bytes(), modops.requires_install(self.ctx, srow)) == (b"B", False))
        self.ctx.rules = {}  # M3: an unpinned two-way group escalates instead of taking the first option
        with self.assertRaises(modops.FomodEscalation): modops.install_one(self.ctx, srow, sarc, replace=True)
        self.assertEqual(b"B", (target / "selected.txt").read_bytes())
        modops.write_json(receipt, {k: v for k, v in modops.load_json(receipt).items() if k != "install_rule_inputs"})
        self.assertFalse(modops.requires_install(self.ctx, srow))
        vrow, varc = self.entry("Variant Swap", kind="direct", modid=33, fileid=44), _zip(self.base / "variant-swap.zip", {"A/Example.esp": b"A", "B/Example.esp": b"B"})
        self.ctx.rules = {"variant_subdir": {"33:44": "A"}}
        modops.install_one(self.ctx, vrow, varc)
        vtgt = self.mo2 / "mods" / vrow["name"]
        self.ctx.rules["variant_subdir"]["33:44"] = "missing"
        self.assertTrue(modops.requires_install(self.ctx, vrow))
        with self.assertRaisesRegex(modops.ModopsError, "variant_subdir.*found 0"): modops.install_one(self.ctx, vrow, varc, replace=True)
        self.assertEqual(b"A", (vtgt / "Example.esp").read_bytes())
        self.ctx.rules["variant_subdir"]["33:44"] = "B"
        self.assertTrue(modops.requires_install(self.ctx, vrow) and modops.install_one(self.ctx, vrow, varc, replace=True) and ((vtgt / "Example.esp").read_bytes(), modops.requires_install(self.ctx, vrow)) == (b"B", False))
        erow, body = self.entry("Flag Swap", kind="direct", modid=10, fileid=11), b"HEDR" + struct.pack("<HfII", 12, 1.71, 1, 0x800)
        earc = _zip(self.base / "flag-swap.zip", {"SimpleTaxes_Extended.esp": struct.pack("<4sIIIII", b"TES4", len(body), 0x200, 0, 0, 44) + body})
        self.ctx.rules = {}
        modops.install_one(self.ctx, erow, earc)
        dst = self.mo2 / "mods" / erow["name"] / "SimpleTaxes_Extended.esp"
        for new_rules, exp_flag in (({"clear_esl_flags": {"10:11": ["SimpleTaxes_Extended.esp"]}}, 0), ({}, 0x200)):
            self.ctx.rules = new_rules
            self.assertTrue(modops.requires_install(self.ctx, erow))
            modops.install_one(self.ctx, erow, earc, replace=True)
            self.assertEqual((exp_flag, False), (struct.unpack_from("<I", dst.read_bytes(), 8)[0], modops.requires_install(self.ctx, erow)))
        prow = self.entry("Pref Target", kind="direct", modid=45, fileid=46)
        self.ctx.rules = {"fomod_preferences": [{"mod_glob": "Pref*", "group": "Variant", "option_substring": " B"}]}
        modops.install_one(self.ctx, prow, sarc)
        ptgt = self.mo2 / "mods" / prow["name"]
        self.assertEqual((b"B", False), ((ptgt / "selected.txt").read_bytes(), modops.requires_install(self.ctx, prow)))
        self.ctx.rules["fomod_preferences"][0]["option_substring"] = " A"
        self.assertTrue(modops.requires_install(self.ctx, prow))
        modops.install_one(self.ctx, prow, sarc, replace=True)
        self.assertEqual((b"A", False), ((ptgt / "selected.txt").read_bytes(), modops.requires_install(self.ctx, prow)))

    def test_declared_variants_unicode_esl_and_go_prelaunch(self):
        from modops_compat import _plugin_header
        from modops_stability import measure_plugin_budget
        rules = modops.load_json(modops.ROOT / "config" / "modops-rules.json")
        self.ctx.rules = rules
        for modid, fileid, selected, other, plugin in ((121068, 563859, "預設（Default）", "吼聲之道（The Way of the Voice）", "Environs - Tundra Farmhouse.esp"), (121211, 563867, "Dragon Rising - Pilgrim", "Dragon Rising", "Environs - Greenwood Shack.esp")):
            with self.subTest(modid=modid):
                arc = _zip(self.base / f"variant-{modid}.zip", {f"{selected}/{plugin}": b"selected", f"{other}/{plugin}": b"other"})
                row = self.entry(f"Environs synthetic {modid}", kind="local", modid=modid, fileid=fileid, plugins=[plugin])
                self.assertTrue(modops.install_one(self.ctx, row, arc))
                tgt = self.mo2 / "mods" / row["name"]
                self.assertEqual((b"selected", False, False, False, modops.sha256(arc)), ((tgt / plugin).read_bytes(), (tgt / selected).exists(), (tgt / other).exists(), modops.install_one(self.ctx, row, arc), modops.load_json(tgt / ".modops-install.json")["sha256"]))
        self.assertEqual(["Environs - The Greenwood Shack / Main Files / Default - Pilgrim Version"], rules["fomod_choices"]["73732:529073"])
        varc = _zip(self.base / "variants.zip", {"Dragon Rising/Example.esp": b"normal", "Dragon Rising - Pilgrim/Example.esp": b"pilgrim"})
        self.ctx.rules = {"variant_subdir": {"1:2": "No such variant"}}
        with self.assertRaisesRegex(modops.ModopsError, "variant_subdir.*found 0"): modops.install_one(self.ctx, self.entry("Missing variant", kind="local", modid=1, fileid=2), varc)
        self.assertFalse((self.mo2 / "mods" / "Missing variant").exists())
        self.ctx.rules = {}
        self.assertTrue(modops.install_one(self.ctx, self.entry("No pinned variant", kind="local", modid=1, fileid=2), varc)
                        and ((self.mo2 / "mods" / "No pinned variant" / "Dragon Rising/Example.esp").read_bytes(), (self.mo2 / "mods" / "No pinned variant" / "Dragon Rising - Pilgrim/Example.esp").read_bytes()) == (b"normal", b"pilgrim"))
        aarc = _zip(self.base / "accent.zip", {"Cafe\u0301/Selected.esp": b"selected", "Other/Wrong.esp": b"wrong"})
        self.ctx.rules = {"variant_subdir": {"9:8": "CAFÉ"}}
        self.assertTrue(modops.install_one(self.ctx, self.entry("Accent", kind="local", modid=9, fileid=8), aarc) and (self.mo2 / "mods" / "Accent/Selected.esp").read_bytes() == b"selected")
        body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 1, 0x800)
        plug = struct.pack("<4sIIIII", b"TES4", len(body), 0x200, 0, 0, 44) + body
        tarc = _zip(self.base / "taxes.zip", {"SimpleTaxes_Extended.esp": plug})
        orig_sha, self.ctx.rules = modops.sha256(tarc), rules
        trow = self.entry("Synthetic Taxes", kind="local", modid=179401, fileid=760053, light=True, plugins=["SimpleTaxes_Extended.esp"])
        self.assertTrue(modops.install_one(self.ctx, trow, tarc))
        tgt = self.mo2 / "mods" / trow["name"]
        installed = tgt / "SimpleTaxes_Extended.esp"
        copy, rec, again = installed.read_bytes(), modops.load_json(tgt / ".modops-install.json")["esl_flag_clears"][0], modops.apply_declared_esl_flag_clears(tgt, rules, trow)
        with zipfile.ZipFile(tarc) as z: self.assertEqual(plug, z.read("SimpleTaxes_Extended.esp"))
        self.assertEqual((0, plug[:8], plug[12:], orig_sha, "SimpleTaxes_Extended.esp", True, hashlib.sha256(plug).hexdigest(), hashlib.sha256(copy).hexdigest(), False, rec["after_sha256"]),
                         (_plugin_header(installed)["flags"] & 0x200, copy[:8], copy[12:], modops.sha256(tarc), rec["plugin"], rec["changed"], rec["before_sha256"], rec["after_sha256"], again[0]["changed"], again[0]["after_sha256"]))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", f"+{trow['name']}\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*SimpleTaxes_Extended.esp\n")
        self.assertIs([x for x in measure_plugin_budget(self.ctx, [trow])["installed_headers_observed"] if x["plugin"] == "SimpleTaxes_Extended.esp"][0]["light"], False)
        marc = _zip(self.base / "missing-tax.zip", {"Other.esp": b"TES4" + bytes(20)})
        self.ctx.rules = {"clear_esl_flags": {"1:2": ["Missing.esp"]}}
        with self.assertRaisesRegex(modops.ModopsError, "declared ESL flag target missing"): modops.install_one(self.ctx, self.entry("Missing declared ESL", kind="local", modid=1, fileid=2), marc)
        self.assertFalse((self.mo2 / "mods" / "Missing declared ESL").exists())
        self.setUp()
        self.official_font_assets()
        arc = _zip(self.base / "fixture.zip", {"Data/Smoke.esp": b"TES4" + bytes(200)})
        self.catalog([self.entry("Fixture", kind="https", archive="fixture.zip", url="https://example.org/fixture.zip", sha256=modops.sha256(arc))])
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--backup-dir", str(self.base / "backups"), "--tools-dir", str(self.base / "tools"), "--catalog", str(self.base / "catalog.json"), "--wait-seconds", "0", "--no-world-qa"]
        (self.base / "7za.exe").write_bytes(b"fake")
        with contextlib.ExitStack() as st:
            for p in (*_go_patches(self.base, mock_acquire=False), mock.patch.object(modops, "download_verified", return_value=arc)): st.enter_context(p)
            self.assertEqual(0, modops.main(args))
        rep = modops.load_json(self.mo2 / "profiles" / "Smoke" / "modops-verify.json")
        self.assertTrue((self.mo2 / "mods" / "Fixture" / "Smoke.esp").is_file() and (self.mo2 / "profiles" / "Smoke" / "plugins.txt").is_file()
                        and (rep["schema"], rep["mode"], rep["result"], rep["launch_attempts"], rep["game_pids"], rep["game_closed"], rep["prune"]["ran"], Path(rep["backup"]["manifest"]).is_file()) == ("modops.verify.v1", "BOOT_ONLY", "BOOT_ONLY_PASS", 1, [4242], True, False, True))
        self.setUp()
        self.official_font_assets()
        self.catalog([])
        with contextlib.ExitStack() as st:
            for p in _go_patches(self.base, launch_mock=mock.patch.object(modops, "launch", return_value=False)): st.enter_context(p)
            pruned = st.enter_context(mock.patch.object(modops, "prune"))
            self.assertEqual(1, modops.main(args))
        pruned.assert_not_called()
        exe = self.mo2 / "tools" / "xEdit-4.1.5f" / "SSEEdit64.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MODOPS_XEDIT_EXE", None)
            self.assertEqual(exe, modops.xedit_executable(self.ctx))
        self.assertRegex(modops.build_identity(), r"^commit ([0-9a-f]{40} (clean|dirty)|unknown)")

class ToolsAndGeneratorsSmoke(FakeMO2, unittest.TestCase):
    def test_profile_pandora_pgpatcher_xedit_and_skse(self):
        self.catalog([self.entry()])
        self.ctx.profile_dir.mkdir()
        sentinel = self.ctx.profile_dir / "modlist.txt"
        sentinel.write_text("+DO NOT TOUCH\\n", encoding="utf-8")
        with mock.patch.object(modops, "repair_mod_acls"), self.assertRaisesRegex(modops.ModopsError, "existing MO2 profile"): modops.run_go(self.args)
        self.assertEqual("+DO NOT TOUCH\\n", sentinel.read_text(encoding="utf-8"))
        entry = self.entry("Pandora Engine")
        (self.mo2 / "mods" / entry["name"]).mkdir()
        sentinel.write_text("+Pandora Engine\\n", encoding="utf-8")
        exe = self.base / "Pandora.exe"
        exe.write_bytes(b"synthetic")
        self.ctx.pandora = exe
        with mock.patch.object(modops.subprocess, "Popen") as proc:
            proc.return_value.wait.return_value = 0
            self.assertTrue(modops.generate(self.ctx, [entry]))
        argv = proc.call_args.args[0]
        self.assertTrue((argv[3:5], argv[6]) == (["run", "--arguments"], str(exe)) and all(tok in argv[5] for tok in ("--auto_run", "--auto_close", "-o")))
        self.setUp()
        pg_entry = self.entry("PGPatcher Output", kind="generated")
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\\n", encoding="utf-8")
        pg_exe = self.base / "PGPatcher.exe"
        pg_exe.write_bytes(b"synthetic")
        with mock.patch.dict(os.environ, {"MODOPS_PGPATCHER_EXE": str(pg_exe)}), mock.patch.object(modops.subprocess, "Popen") as proc:
            proc.side_effect = lambda *a, **k: ((self.mo2 / "mods" / "PGPatcher Output" / "PGPatcher.esp").write_bytes(b"TES4"), mock.Mock(returncode=0, poll=mock.Mock(return_value=0)))[1]
            self.assertTrue(modops.generate(self.ctx, [pg_entry]))
        argv = proc.call_args.args[0]
        self.assertEqual((["run", "--arguments"], "--autostart", True), (argv[3:5], argv[5], (self.mo2 / "mods" / "PGPatcher Output" / ".modops-generate.json").is_file()))
        old = self.mo2 / "mods" / "PGPatcher 2.1.1" / "PGPatcher" / "cfg" / "settings.json"
        old.parent.mkdir(parents=True)
        old.write_text('{"params": {}}', encoding="utf-8")
        exe2 = self.mo2 / "mods" / "PGPatcher 2.4.0" / "PGPatcher" / "PGPatcher.exe"
        exe2.parent.mkdir(parents=True)
        exe2.write_bytes(b"synthetic")
        self.assertEqual(exe2, modops.find_pgpatcher(self.ctx))
        modops.carry_pgpatcher_settings(self.ctx, exe2)
        self.assertEqual(('{"params": {}}', True), ((exe2.parent / "cfg" / "settings.json").read_text(encoding="utf-8"), (self.mo2 / "modops" / "pgpatcher-settings.json").is_file()))
        out = self.mo2 / "mods" / "PGPatcher Output"
        (out / "meshes" / "armor").mkdir(parents=True)
        (out / "meshes" / "armor" / "original.nif").write_bytes(b"\\x00kept-original\\xff")
        (out / "meta.ini").write_bytes(b"[General]\\nname=original\\n")
        before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
        with mock.patch.object(modops, "find_pgpatcher", return_value=pg_exe), mock.patch.object(modops, "run_mo2_generator", side_effect=RuntimeError("injected failure")), self.assertRaisesRegex(RuntimeError, "injected failure"):
            modops.generate(self.ctx, [pg_entry])
        self.assertTrue(before == {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()} and not (self.mo2 / "mods" / "PGPatcher Output.modops-prev").exists())
        self.setUp()
        folder = self.mo2 / "mods" / "Dirty"
        folder.mkdir()
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(24))
        (folder / ".modops-install.json").write_text('{"name": "Dirty"}', encoding="utf-8")
        self.assertEqual("SKIP", modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])[0]["status"])
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        xe = self.base / "SSEEdit.exe"
        xe.write_bytes(b"fake")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(xe)}), mock.patch.object(modops.subprocess, "Popen") as ex:
            ex.return_value.wait.return_value = 0
            self.assertEqual("NOT_ALLOWLISTED", modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"])[0]["reason"])
            st = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
        cmd = ex.call_args.args[0]
        self.assertTrue((st[0]["status"], cmd[3:5]) == ("RAN", ["run", "--arguments"]) and all(tok in cmd[5] for tok in ("-qac", "-autoload", "-autoexit", "-D:", "-I:", "Dirty.esp")))
        self.setUp()
        from modops_stability import parse_skse_version, skse_scan
        ok, bad, indep = self.base / "exact.dll", self.base / "old.dll", self.base / "independent.dll"
        ok.write_bytes(fake_pe_skse_dll("Exact"))
        bad.write_bytes(fake_pe_skse_dll("Old", runtime=(1 << 24) | (6 << 16) | (1170 << 4)))
        indep.write_bytes(fake_pe_skse_dll("Indep", independent=True))
        self.assertTrue(parse_skse_version(ok)["compatible"] and parse_skse_version(ok)["exact_runtime_match"] and not parse_skse_version(bad)["compatible"] and parse_skse_version(indep)["address_library_independent"])
        self.ctx.profile_dir.mkdir()
        modlist = "+Good\n+Old\n+Unknown\n"
        modops.write_text(self.ctx.profile_dir / "modlist.txt", modlist)
        for m in ("Good", "Old", "Unknown"): (self.mo2 / "mods" / m / "SKSE" / "Plugins").mkdir(parents=True)
        wrong = fake_pe_skse_dll("Conflict", runtime=(1 << 24) | (6 << 16) | (1170 << 4))
        (self.mo2 / "mods" / "Old" / "SKSE" / "Plugins" / "old.dll").write_bytes(wrong)
        (self.mo2 / "mods" / "Good" / "SKSE" / "Plugins" / "good.dll").write_bytes(fake_pe_skse_dll("Conflict"))
        (self.mo2 / "mods" / "Unknown" / "SKSE" / "Plugins" / "unknown.dll").write_bytes(b"unreadable version data")
        snap = mock.Mock()
        rep = skse_scan(self.ctx, fix=True, snapshot_fn=snap)
        self.assertTrue((rep["duplicates"], rep["would_disable"], rep["disabled"], next(x["status"] for x in rep["dlls"] if x["mod"] == "Unknown")) == ([], [], [], "UNKNOWN") and any(x["mod"] == "Old" for x in rep["incompatible"]))
        (self.mo2 / "mods" / "Old" / "SKSE" / "Plugins" / "good.dll").write_bytes(wrong)
        rep2 = skse_scan(self.ctx, fix=True, snapshot_fn=snap)
        self.assertEqual((1, ["Good"], [], [], modlist), (len(rep2["duplicates"]), [x["mod"] for x in rep2["dlls"] if x["dll"] == "good.dll" and x["effective"]], rep2["disabled"], rep2["would_disable"], (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")))
        snap.assert_not_called()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Rejected\n+Shadow\n")
        for n in ("Rejected", "Shadow"):
            d = self.mo2 / "mods" / n / "SKSE" / "Plugins"
            d.mkdir(parents=True, exist_ok=True)
            (d / "shared.dll").write_bytes(fake_pe_skse_dll("Shared"))
            os.utime(d / "shared.dll", (10, 10))
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True)
        log.write_text("SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\nplugin shared.dll (00000001 Shared 00000007) reported as incompatible during load 0 (handle 0)\n", encoding="utf-8")
        os.utime(log, (20, 20))
        snap2 = mock.Mock(return_value=self.base / "snapshot")
        rep3 = skse_scan(self.ctx, fix=True, snapshot_fn=snap2, exempt_mods=("Rejected",))
        c = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertTrue((rep3["would_disable"], rep3["disabled"], [x["mod"] for x in rep3["incompatible"]], rep3["snapshot"]) == (["Rejected"], ["Rejected"], ["Rejected"], str(self.base / "snapshot")) and "-Rejected" in c and "+Shadow" in c)
        snap2.assert_called_once_with()
        self.setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+CBPC\n")
        plugins = self.mo2 / "mods" / "CBPC" / "SKSE" / "Plugins"
        plugins.mkdir(parents=True)
        dll, log, receipt = plugins / "cbp.dll", self.ini / "SKSE" / "skse64.log", self.mo2 / "mods" / "CBPC" / ".modops-install.json"
        dll.write_bytes(fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4)))
        os.utime(dll, (20, 20))
        log.parent.mkdir(parents=True)
        loaded = "plugin cbp.dll (00000001 CBPC 00010702) loaded correctly (handle 1)\n"
        log.write_text("SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n" + loaded, encoding="utf-8")
        receipt.write_text("{}", encoding="utf-8")
        os.utime(receipt, (1, 1))
        os.utime(log, (10, 10))
        rep1 = skse_scan(self.ctx)
        os.utime(log, (30, 30))
        rep2 = skse_scan(self.ctx)
        os.utime(dll, (40, 40))
        s3 = skse_scan(self.ctx)["dlls"][0]["status"]
        log.write_text("SKSE64 runtime: initialize (version = 2.2.6 01064920 01DC0000)\n" + loaded, encoding="utf-8")
        os.utime(log, (50, 50))
        self.assertEqual(("HEADER_BAD", [], "LOADED", [], "HEADER_BAD", "HEADER_BAD", False), (rep1["dlls"][0]["status"], rep1["would_disable"], rep2["dlls"][0]["status"], rep2["incompatible"], s3, skse_scan(self.ctx)["dlls"][0]["status"], (self.ctx.profile_dir / "modops-skse-proven.json").exists()))

class ScaleTuneCleanupSmoke(FakeMO2, unittest.TestCase):
    def test_tune_skse_repair_baseline_loot_disk_and_cleanup(self):
        from modops_stability import LOOT_PIN, baseline_status, disk_preflight, loot_sort, tune
        eng, disp = self.mo2 / "mods" / "Engine" / "SKSE" / "Plugins" / "EngineFixes.toml", self.mo2 / "mods" / "Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks.ini"
        eng.parent.mkdir(parents=True)
        disp.parent.mkdir(parents=True)
        eng.write_text("[Patches]\nbMaxStdIO = false\niSaveGameMaxSize = 64\nbCustomDefault = true\n[MemoryManager]\nbOverrideMemoryManager = false\n", encoding="utf-8")
        disp.write_text("[Render]\nFramerateLimit=240\nCustomSetting=true\n", encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Engine\n+Display\n")
        (self.ini / "Skyrim.ini").write_text("[General]\nbUseCombinedObjects=0\n[Papyrus]\nfUpdateBudgetMS=100\n", encoding="utf-8")
        (self.ini / "SkyrimPrefs.ini").write_text("[Display]\nbFull Screen=1\n", encoding="utf-8")
        old_eng = eng.read_bytes()
        res = tune(self.ctx, fps=60, hardware={"refresh_hz": 60})
        self.assertTrue(all(tok in eng.read_text(encoding="utf-8") for tok in ("bMaxStdIO = true", "iSaveGameMaxSize = 128", "bOverrideMemoryManager = true", "bCustomDefault = true"))
                        and "FramerateLimit = 60" in disp.read_text(encoding="utf-8") and "Borderless = true" in disp.read_text(encoding="utf-8")
                        and "LocalSettings = true" in (self.ctx.profile_dir / "settings.ini").read_text(encoding="utf-8")
                        and "bUseCombinedObjects = 1" in (self.ctx.profile_dir / "Skyrim.ini").read_text(encoding="utf-8") and "bAlwaysActive = 1" in (self.ctx.profile_dir / "Skyrim.ini").read_text(encoding="utf-8"))
        tune(self.ctx, fps=60, hardware={"refresh_hz": 60})
        self.assertEqual(1, (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8").count("bFull Screen"))
        modops.restore(Path(res["snapshot"]))
        self.assertEqual(old_eng, eng.read_bytes())
        for name, files, exp in (("SKSE Only", {"SKSE/Plugins/Logger.dll": b"fixture"}, "SKSE/Plugins/Logger.dll"), ("Wrapped", {"Wrapper 1.0/SKSE/Plugins/Logger.dll": b"fixture"}, "SKSE/Plugins/Logger.dll")):
            arc = _zip(self.base / f"{name}.zip", files)
            self.assertTrue(modops.install_one(self.ctx, self.entry(name, kind="direct", archive=arc.name), arc) and (self.mo2 / "mods" / name / exp).is_file())
        flat = self.mo2 / "mods" / "Flat"
        flat.mkdir(parents=True)
        (flat / "Plugin.esp").write_bytes(b"x")
        self.assertFalse(modops.flattened_install(flat))
        (flat / "Logger.dll").write_bytes(b"x")
        self.assertTrue(modops.flattened_install(flat))
        with mock.patch("builtins.print"): self.assertTrue(modops.requires_install(self.ctx, self.entry("Flat", kind="direct", archive="flat.zip", version="1.0")))
        prog = self.mo2 / "mods" / "ProgEngine"
        (prog / "Nemesis_Engine").mkdir(parents=True)
        for fn in ("Pandora Behaviour Engine+.exe", "Avalonia.dll", "FNIS.esp"): (prog / fn).write_bytes(b"x")
        self.assertTrue(not modops.flattened_install(prog) and not modops.repair_flattened_skse(prog) and (prog / "Avalonia.dll").is_file())
        fskse = self.mo2 / "mods" / "FlatSKSE"
        (fskse / "Sub").mkdir(parents=True)
        for fn in ("Logger.dll", "Logger.ini", "meta.ini"): (fskse / fn).write_bytes(b"x")
        (fskse / "Sub" / "cfg.json").write_bytes(b"x")
        with mock.patch("builtins.print"): modops.requires_install(self.ctx, self.entry("FlatSKSE", kind="nexus", archive="x.7z", version="1.0"))
        self.assertTrue((fskse / "SKSE/Plugins/Logger.dll").is_file() and (fskse / "SKSE/Plugins/Logger.ini").is_file() and (fskse / "SKSE/Plugins/Sub/cfg.json").is_file() and (fskse / "meta.ini").is_file() and not modops.flattened_install(fskse))
        gh = _zip(self.base / "gh.zip", {"SKSE/Plugins/Logger.dll": b"fixture"})
        gh_row = self.entry("GitHub Mod", kind="github", archive="gh.zip", version="1.0", sha256=modops.sha256(gh), repo="o/r", tag="v1.0")
        self.assertTrue(modops.install_one(self.ctx, gh_row, gh) and not modops.requires_install(self.ctx, gh_row))
        for f in (self.mo2 / "mods" / "GitHub Mod").rglob("*.dll"): f.unlink()
        self.assertTrue(modops.requires_install(self.ctx, gh_row) and modops.install_one(self.ctx, gh_row, gh, replace=True))
        (self.mo2 / "mods" / "GitHub Mod" / ".modops-install.json").unlink()
        self.assertFalse(modops.requires_install(self.ctx, gh_row))
        modops.write_json(self.mo2 / "mods" / "GitHub Mod" / ".modops-install.json", {"sha256": "0" * 64})
        self.assertTrue(modops.requires_install(self.ctx, gh_row))
        self.setUp()
        res_arc = _zip(self.base / "resume.zip", {"Data/file.txt": b"fixture"})
        self.assertTrue(modops.install_one(self.ctx, self.entry("Resume", kind="direct", archive="resume.zip", version="1.2"), res_arc) and not modops.requires_install(self.ctx, self.entry("Resume", kind="direct", archive="resume.zip", version="1.2")))
        states = list((self.mo2 / "modops" / "states").glob("*.json"))
        self.assertEqual((1, "COMPLETE", modops.sha256(res_arc)), (len(states), modops.load_json(states[0])["status"], modops.load_json(states[0])["archive_sha256"]))
        one = self.entry("BaseEng", version="1", kind="local")
        self.catalog([one])
        src_cat = modops.load_json(self.base / "catalog.json")
        src_cat["stability_baseline"] = [{"id": "BaseEng", "name": "BaseEng", "version": "1", "source_page": "https://example.org/", "verification": "UNVERIFIED", "install_kind": "mod", "root_files": [], "runtime": "1.7.104"}]
        modops.write_json(self.base / "catalog.json", src_cat)
        self.assertEqual((False, "MISSING"), (baseline_status(self.ctx, [one])["ready"], baseline_status(self.ctx, [one])["blockers"][0]["status"]))
        (self.mo2 / "mods" / "BaseEng").mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+BaseEng\n")
        (self.mo2 / "mods" / "BaseEng" / "meta.ini").write_text("[General]\nversion=1\n", encoding="utf-8")
        self.assertEqual((True, ["BaseEng"]), (baseline_status(self.ctx, [one])["ready"], baseline_status(self.ctx, [one])["unverified"]))
        lexe, obs, hashes = self.base / "LOOT.exe", [], iter(("old-sha", "new-sha"))
        lexe.write_bytes(b"fake")
        def popen(cmd, **kw):
            obs.append(cmd)
            (self.ctx.tools / "loot-view" / "appdata" / "plugins.txt").write_bytes(b"# sorted")
            return SimpleNamespace(returncode=0, communicate=lambda timeout: ("Plugin.esp: dirty ITM records\nRequires mod Other.esp missing master", ""))
        with mock.patch.object(modops_stability, "ensure_loot_data", return_value=self.base / "loot-data"):
            lres = loot_sort(self.ctx, exe=lexe, runner=popen, order_digest=lambda _p: next(hashes))
        self.assertTrue((lres["status"], lres["completion_evidence"], LOOT_PIN["sha256"], lres["diagnostics_available"], lres["dirty_plugins"], lres["missing_requirements"])
                        == ("PASS", "loadorder_sha256_changed", "10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0", False, [], [])
                        and all(tok in " ".join(obs[0]) for tok in ("--auto-sort", "--loot-data-path=", "--game-path=", "Skyrim Special Edition")))
        with mock.patch("modops_stability.shutil.disk_usage", return_value=SimpleNamespace(free=1000)):
            dp1 = disk_preflight(self.ctx, [self.entry("Large", kind="github", archive="large.zip", archive_size_bytes=10000)])
        self.catalog([self.entry("Missing", kind="github", archive="x.zip", repo="o/r", tag="v1")])
        dp2 = disk_preflight(self.ctx, [self.entry("Missing", kind="github")])
        self.assertTrue(dp1["required_free_bytes_at_2_5x"] == 25000 and "FREE_SPACE_BELOW_ARCHIVES_2_5X" in dp1["warnings"] and dp2["unknown_archives"] == 1 and "UNKNOWN_ARCHIVE_SIZES:1" in dp2["warnings"])
        lp = mock.Mock(pid=4101)
        lp.poll.side_effect, lp.communicate.side_effect = [None, 0], subprocess.TimeoutExpired("MO2", 150)
        with mock.patch.object(modops_stability, "ensure_loot_data", return_value=self.base / "loot-data"), mock.patch.object(modops_stability.subprocess, "Popen", return_value=lp), mock.patch.object(modops_stability.subprocess, "run") as killed:
            killed.return_value.returncode = 0
            res = modops_stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", clock=iter((0, 0, 1801)).__next__)
        self.assertTrue((res["status"], killed.call_args.args[0]) == ("FALLBACK", ["taskkill", "/PID", "4101", "/T", "/F"]) and "TimeoutExpired" in res["reason"])
        gp = mock.Mock(pid=4102, poll=mock.Mock(return_value=None))
        with mock.patch.object(modops.subprocess, "Popen", return_value=gp), mock.patch.object(modops.subprocess, "run") as killed2, mock.patch.object(modops.time, "monotonic", side_effect=[0, 1201]):
            with self.assertRaisesRegex(modops.ModopsError, "timed out"): modops.run_mo2_generator(self.ctx, self.base / "PGPatcher.exe", [], "PGPatcher", done_file=self.base / "PGPatcher.esp")
            self.assertEqual(["taskkill", "/PID", "4102", "/T", "/F"], killed2.call_args.args[0])
        with mock.patch.object(modops.subprocess, "run") as killed3:
            self.assertEqual("FALLBACK", modops.go_loot(self.ctx, lambda _c: (_ for _ in ()).throw(ValueError("bad")))["status"])
            killed3.assert_not_called()

class HotPathAndFomodSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.official_font_assets()
    def go_with_world(self, world, *, invoke=None, **flags):
        self.catalog([])
        self.args.soak_minutes, self.args.qa_save, self.args.no_world_qa = 1, None, False
        self.args.__dict__.update(flags)
        def single_world(ctx, **_kw):
            modops.game_save_backup(ctx)
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return {"startup": {"status": "PASS", "reason": "STARTUP_PASS"}, "profile_restored": True, "game_closed": True, **world}
        wqa, prune, lines = mock.Mock(side_effect=single_world), mock.Mock(), []
        with contextlib.ExitStack() as st:
            for p in _go_patches(self.base): st.enter_context(p)
            st.enter_context(mock.patch.object(modops_worldqa, "world_qa", wqa))
            st.enter_context(mock.patch.object(modops, "prune", prune))
            st.enter_context(mock.patch("builtins.print", lambda *a, **k: lines.append(" ".join(map(str, a)))))
            code = (invoke or modops.run_go)(self.args)
        return wqa, prune, lines, code
    def test_hot_path_world_outcomes_prune_and_fomod(self):
        self.catalog([])
        self.args.no_world_qa, self.args.qa_save = True, None
        with contextlib.ExitStack() as st:
            for p in _go_patches(self.base): st.enter_context(p)
            scanned, out = st.enter_context(mock.patch.object(modops, "run_conflicts")), st.enter_context(mock.patch("builtins.print"))
            self.assertEqual(0, modops.run_go(self.args))
        scanned.assert_not_called()
        out.assert_any_call("[conflicts] skipped (no patches, dirty plugins or Synthesis configured)")
        out.assert_any_call("[launch] single plain-profile BOOT_ONLY")
        with self.assertRaisesRegex(modops.ModopsError, r"NEW_CRASH_LOG\); probable mod: Dynamic String Distributor \(stack-scan frame\)"):
            self.go_with_world({"status": "CRASH", "reason": "NEW_CRASH_LOG", "attempts": [], "crash": {"mapping": {"probable_mod": "Dynamic String Distributor", "stack_source": "S"}}})
        w1, p1, l1, c1 = self.go_with_world({"status": "UNVERIFIED", "reason": "WORLD_UNCALIBRATED", "advisory": [], "attempts": [{"mode": "ini", "reason": "WORLD_UNCALIBRATED"}]})
        self.assertTrue((c1, w1.call_args.kwargs["review"]) == (1, False) and "[world] UNVERIFIED (WORLD_UNCALIBRATED; attempts ini: WORLD_UNCALIBRATED): in-world stability not proven; see modops-world.json" in l1)
        p1.assert_not_called()
        w2, p2, _, c2 = self.go_with_world({}, no_world_qa=True)
        self.assertEqual(0, c2)
        w2.assert_not_called()
        p2.assert_not_called()
        w3, p3, _, c3 = self.go_with_world({"status": "PASS", "reason": "ALIVE", "advisory": [], "attempts": []}, no_world_qa=False, world_review=True)
        self.assertEqual((True, 0, "VERIFY_PASS"), (w3.call_args.kwargs["review"], c3, modops.load_json(self.ctx.profile_dir / "modops-verify.json")["result"]))
        p3.assert_called_once()
        for missing in ("missing_bsa", "interface/fonts_cn.swf", "interface/fontconfig_cn.txt"):
            self.setUp()
            args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools), "--catalog", str(self.ctx.catalogue), "--wait-seconds", "0"]
            arc = self.official_font_assets(() if missing == "missing_bsa" else (missing,))
            if missing == "missing_bsa": arc.unlink()
            t = self.game / "Data/Interface/Translations/Example_english.txt"
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text("$Prompt\t是否開啟生存模式？\n", encoding="utf-8")
            w, p, lines, code = self.go_with_world({"status": "PASS", "reason": "WORLD_PASS", "attempts": []}, invoke=lambda _a: modops.main(args))
            self.assertEqual(1, code)
            w.assert_not_called()
            p.assert_not_called()
            rep = modops.load_json(self.ctx.profile_dir / "modops-verify.json")
            self.assertTrue((rep["mode"], rep["result"], rep["prune"]["ran"], rep["launch_attempts"]) == ("VERIFY", "FAILED", False, 0)
                            and "required CHT fonts unavailable" in rep["error"] and not (any("[launch] BOOTED" in l for l in lines) or (self.mo2 / "mods" / "ModOps - CHT Fonts").exists()))
        self.setUp()
        mods, states = self.mo2 / "mods", self.mo2 / "modops" / "states"
        for n in ("Keep", "Old 1.0", "SKSE Scripts"):
            (mods / n).mkdir()
            (mods / n / "f.txt").write_text("x", encoding="utf-8")
        os.chmod(mods / "Old 1.0" / "f.txt", 0o444)
        states.mkdir(parents=True)
        modops.write_json(states / "a.json", {"name": "Keep"})
        modops.write_json(states / "b.json", {"name": "Old 1.0"})
        (self.mo2 / "downloads" / "x.7z").write_bytes(b"a")
        (self.mo2 / "downloads" / "x.7z.meta").write_text("m", encoding="utf-8")
        (self.mo2 / "downloads" / "modops-nexus-click.html").write_text("p", encoding="utf-8")
        (mods / "Nexus Mod").mkdir()
        modops.write_json(mods / "Nexus Mod" / ".modops-install.json", {"archive": "nx.7z"})
        (self.mo2 / "downloads" / "nx.7z").write_bytes(b"n")
        for i in range(7):  # KEEP_SNAPSHOTS = KEEP_SAVES = 5: two old snapshots go, every save backup stays
            (self.base / "backups" / f"snapshot-2026110{i}T000000Z-aaa").mkdir(parents=True)
            if i < 5: (self.base / "backups" / f"saves-2026110{i}T000000Z-aaa").mkdir(parents=True)
        rep = modops.prune(self.ctx, [self.entry("Keep"), self.entry("Nexus Mod", kind="nexus")])
        left = sorted(p.name for p in (self.base / "backups").iterdir())
        self.assertTrue((rep["mods"], rep["states"], rep["archives"]) == (["Old 1.0"], ["b.json"], ["x.7z"])
                        and (self.mo2 / "downloads" / "nx.7z").is_file() and (mods / "Keep").is_dir() and (mods / "SKSE Scripts").is_dir()
                        and (self.mo2 / "downloads" / "modops-nexus-click.html").exists() and not (self.mo2 / "downloads" / "x.7z.meta").exists()
                        and len(left) == 10 and "snapshot-20261104T000000Z-aaa" in left and "snapshot-20261101T000000Z-aaa" not in left and "saves-20261100T000000Z-aaa" in left)
        def run_fomod(xml, folders, rules, entry, **kw):
            src, tgt = self.base / "src", self.base / "out"
            (src / "fomod").mkdir(parents=True, exist_ok=True)
            tgt.mkdir(exist_ok=True)
            for folder, files in folders.items():
                (src / folder).mkdir(parents=True, exist_ok=True)
                for name, data in files.items(): (src / folder / name).write_bytes(data)
            (src / "fomod" / "ModuleConfig.xml").write_text(xml, encoding="utf-8")
            try: return modops.assemble_fomod(src, tgt, rules, entry, **kw), {p.relative_to(tgt).as_posix(): p.read_bytes() for p in tgt.rglob("*") if p.is_file()}
            finally:
                shutil.rmtree(src, ignore_errors=True)
                shutil.rmtree(tgt, ignore_errors=True)
        cbbe = "<config><installSteps><installStep name='Body Types'><optionalFileGroups><group name='Female Body Type' type='SelectExactlyOne'><plugins><plugin name='CBBE'><files><folder source='A' destination=''/></files></plugin><plugin name='CBBE 3BA'><files><folder source='B' destination=''/></files></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>"
        c1, f1 = run_fomod(cbbe, {"A": {"A.esp": b"a"}, "B": {"B.esp": b"b"}}, {"fomod_choices": {"1:2": ["Body Types / Female Body Type / CBBE 3BA"]}}, self.entry("W", modid=1, fileid=2))
        c2, f2 = run_fomod(cbbe, {"A": {"A.esp": b"a"}, "B": {"B.esp": b"b"}}, {"fomod_choices": {"1:101": ["Body Types / Female Body Type / CBBE 3BA"]}}, self.entry("W", modid=1, fileid=102, fomod_choice_fileid=101))
        old, new = fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4)), fake_pe_skse_dll("CBPC")
        c3, f3 = run_fomod("<config><installSteps><installStep name='Game'><optionalFileGroups><group name='Skyrim Version' type='SelectExactlyOne'><plugins><plugin name='Skyrim 1.7'><files><folder source='B' destination='SKSE/Plugins'/></files></plugin><plugin name='Skyrim 1.6.1170'><files><folder source='A' destination='SKSE/Plugins'/></files></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>", {"A": {"cbp.dll": old}, "B": {"cbp.dll": new}}, {}, self.entry("CBPC", modid=1, fileid=2))
        c4, f4 = run_fomod("<config><installSteps><installStep name='Main'><optionalFileGroups><group name='Build' type='SelectExactlyOne'><plugins><plugin name='A old'><conditionFlags><flag name='rt'>old</flag></conditionFlags><typeDescriptor><type name='Optional'/></typeDescriptor></plugin><plugin name='B new'><conditionFlags><flag name='rt'>new</flag></conditionFlags><typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern><dependencies><gameDependency version='1.6.1130'/></dependencies><type name='Recommended'/></pattern></patterns></dependencyType></typeDescriptor></plugin></plugins></group></optionalFileGroups></installStep></installSteps><conditionalFileInstalls><patterns><pattern><dependencies><flagDependency flag='rt' value='old'/></dependencies><files><folder source='Old' destination=''/></files></pattern><pattern><dependencies><flagDependency flag='rt' value='new'/></dependencies><files><folder source='New' destination=''/></files></pattern></patterns></conditionalFileInstalls></config>", {"Old": {"old.esp": b"o"}, "New": {"new.esp": b"n"}}, {}, self.entry("UI", modid=1, fileid=2))
        c5, _ = run_fomod("<config><installSteps><installStep name='S'><optionalFileGroups><group name='Profile' type='SelectExactlyOne'><plugins><plugin name='Full'><files><folder source='F' destination=''/></files></plugin><plugin name='None'><files/></plugin></plugins></group><group name='Patch' type='SelectExactlyOne'><plugins><plugin name='Main'><files><folder source='M' destination=''/></files><typeDescriptor><type name='Recommended'/></typeDescriptor></plugin><plugin name='None of these'><files/></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>", {"F": {"f.esp": b"f"}, "M": {"m.esp": b"m"}}, {"fomod_preferences": [{"mod_glob": "W*", "group": "Profile", "option_substring": "None"}]}, self.entry("W", modid=1, fileid=2))
        _, f6 = run_fomod("<config><requiredInstallFiles><file source='High/value.txt' destination='winner.txt' priority='10'/><file source='Low/value.txt' destination='winner.txt' priority='-10'/><file source='Low/value.txt' destination='tie.txt'/><file source='High/value.txt' destination='tie.txt'/></requiredInstallFiles></config>", {"High": {"value.txt": b"high"}, "Low": {"value.txt": b"low"}}, {}, self.entry("Priority"))
        c7, f7 = run_fomod("<config><installSteps><installStep name='Choices'><optionalFileGroups><group name='Build' type='SelectExactlyOne'><plugins><plugin name='A selected'><files><file source='A/base.txt' destination='base.txt'/></files><typeDescriptor><type name='Recommended'/></typeDescriptor></plugin><plugin name='B unselected'><files><file source='B/always.txt' destination='always.txt' alwaysInstall='true'/><file source='B/usable.txt' destination='usable.txt' installIfUsable='true'/><file source='B/skip.txt' destination='skip.txt'/></files></plugin><plugin name='C unusable'><typeDescriptor><type name='NotUsable'/></typeDescriptor><files><file source='C/unusable.txt' destination='unusable.txt' installIfUsable='true'/><file source='C/required.txt' destination='required.txt' alwaysInstall='true'/></files></plugin></plugins></group></optionalFileGroups></installStep></installSteps></config>", {"A": {"base.txt": b"A"}, "B": {"always.txt": b"B", "usable.txt": b"U", "skip.txt": b"S"}, "C": {"unusable.txt": b"N", "required.txt": b"R"}}, {}, self.entry("Flags"))
        self.assertEqual(((["Female Body Type / CBBE 3BA"], {"B.esp": b"b"}, ["Female Body Type / CBBE 3BA"], {"B.esp": b"b"}), (["Skyrim Version / Skyrim 1.7"], new), (["Build / B new"], {"new.esp": b"n"}), ["Patch / Main", "Profile / None"], {"winner.txt": b"high", "tie.txt": b"high"}, (["Build / A selected"], {"base.txt": b"A", "always.txt": b"B", "usable.txt": b"U", "required.txt": b"R"})), ((c1, f1, c2, f2), (c3, f3["SKSE/Plugins/cbp.dll"]), (c4, f4), c5, f6, (c7, f7)))
        with self.assertRaisesRegex(modops.ModopsError, "FOMOD moduleDependencies not met"): run_fomod("<config><moduleDependencies><gameDependency version='9.9.9'/></moduleDependencies><requiredInstallFiles><file source='A/file.txt' destination='file.txt'/></requiredInstallFiles></config>", {"A": {"file.txt": b"x"}}, {}, self.entry("Wrong Runtime"))
        deps = lambda st: ElementTree.fromstring(f"<dependencies><fileDependency file='Data/Example.esp' state='{st}'/></dependencies>")
        absent, disabled, enabled = (lambda _f: False), (lambda _f: True), (lambda _f: True)
        for args, exp in (((deps("Active"), {}, absent, absent), False), ((deps("Inactive"), {}, absent, absent), False), ((deps("Missing"), {}, absent, absent), True), ((deps("Inactive"), {}, absent, disabled), True), ((deps("Missing"), {}, absent, disabled), False), ((deps("Active"), {}, enabled, enabled), True), ((deps("Inactive"), {}, enabled, enabled), False), ((deps("Missing"), {}, enabled, enabled), False), ((deps("Inactive"), {}, absent), False), ((deps("Missing"), {}, absent), True)):
            self.assertIs(modops._fomod_deps(*args), exp)
        xml = ("<config><installSteps><installStep name='S'><optionalFileGroups><group name='Patches' type='SelectAtMostOne'><plugins>"
               "<plugin name='First'><files><file source='A/first.txt' destination='first.txt'/></files><typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern><dependencies operator='Or'><fileDependency file='X.esp' state='Active'/><fileDependency file='X.esp' state='Inactive'/></dependencies><type name='Recommended'/></pattern></patterns></dependencyType></typeDescriptor></plugin>"
               "<plugin name='Second'><files><file source='B/second.txt' destination='second.txt'/></files><typeDescriptor><dependencyType><defaultType name='Optional'/><patterns><pattern><dependencies operator='Or'><fileDependency file='Y.esp' state='Active'/><fileDependency file='Y.esp' state='Inactive'/></dependencies><type name='Recommended'/></pattern></patterns></dependencyType></typeDescriptor></plugin>"
               "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
        for act, inst, name, exp in (({"Y.esp"}, {"Y.esp"}, "Absent", ["Patches / Second"]), (set(), {"X.esp"}, "Disabled", ["Patches / First"])):
            self.assertEqual(exp, run_fomod(xml, {"A": {"first.txt": b"1"}, "B": {"second.txt": b"2"}}, {}, self.entry(name), active_file=lambda r, a=act: r in a, installed_file=lambda r, i=inst: r in i)[0])
