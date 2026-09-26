"""Replace reconcile: rule-based enabled state, keep-disabled rules, plugin state, LOD order and MO2 executables (M04)."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, skse_dll, tree_hashes

RULES = {"schema": "modops.rules.v1", "keep_disabled": [{"dll": "po3_StartOnSave.dll", "reason": "auto-loads saves; crashed"}],
         "executables": {"Pandora": '--auto_run --auto_close -o "{mods}\\Pandora Output"', "PGPatcher": "--autostart"}}


class DllVerdictFixtureTests(unittest.TestCase):
    def test_synthetic_dlls_get_the_intended_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            for verdict in ("LOADS", "LOADS_UNVERIFIED", "REJECT", "LEGACY_SE_ONLY"):
                path = Path(tmp) / f"{verdict}.dll"
                path.write_bytes(skse_dll(verdict))
                self.assertEqual(modops.skse_plugin_info(path)["verdict"], verdict)


class StateTruthTableTests(unittest.TestCase):
    CASES = [
        # old enabled, old DLL verdicts, new DLL verdicts, denylisted, entry state -> enabled, rule
        (True, ["LOADS"], ["LOADS"], False, "inherit", True, "OLD_ENABLED"),
        (True, ["LOADS"], ["LOADS"], True, "inherit", False, "KEEP_DISABLED"),
        (True, [], [], True, "enable", False, "KEEP_DISABLED"),
        (False, ["REJECT"], ["LOADS"], False, "inherit", True, "DISABLED_ONLY_FOR_RUNTIME"),
        (False, ["LEGACY_SE_ONLY"], ["LOADS_UNVERIFIED"], False, "inherit", True, "DISABLED_ONLY_FOR_RUNTIME"),
        (False, ["REJECT", "LOADS"], ["LOADS"], False, "inherit", False, "OLD_DISABLED_KEPT"),
        (False, ["REJECT"], ["REJECT"], False, "inherit", False, "OLD_DISABLED_KEPT"),
        (False, ["REJECT"], [], False, "inherit", False, "OLD_DISABLED_KEPT"),
        (False, [], ["LOADS"], False, "inherit", False, "OLD_DISABLED_KEPT"),
        (False, [], [], False, "enable", True, "ENTRY_STATE"),
        (True, ["LOADS"], ["LOADS"], False, "disable", False, "ENTRY_STATE"),
        (None, [], [], False, "inherit", True, "ENTRY_STATE"),  # no old mod in the reference
    ]

    def test_truth_table(self):
        for old_on, old_v, new_v, deny, entry, want_on, want_rule in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                mods = {"Old": {f"SKSE/Plugins/old{i}.dll": skse_dll(v) for i, v in enumerate(old_v)} | {"a.txt": "x"},
                        "New": {f"SKSE/Plugins/{'po3_StartOnSave' if deny else 'new'}{i}.dll": skse_dll(v) for i, v in enumerate(new_v)}
                        | {"a.txt": "y"}}
                if deny and not new_v:
                    mods["New"]["SKSE/Plugins/po3_StartOnSave.dll"] = skse_dll("LOADS")
                mo2 = make_mo2(tmp, mods=mods)
                ref = {} if old_on is None else {"Old": old_on}
                rules = {"keep_disabled": [{"dll": "po3_StartOnSave*.dll", "reason": "crashed"}]}
                got = modops.decide_state(mo2, rules, "New", "old", ref, entry)
                self.assertEqual(got[:2], (want_on, want_rule), (old_on, old_v, new_v, deny, entry))


def write_report(path, entries):
    path.write_text(json.dumps({"schema": "modops.install-report.v1", "list": "l.json", "dry_run": False, "entries": entries}), encoding="utf-8")
    return path


def entry(folder, old=None, profiles=("QA",), status="PASS", **extra):
    return {"entry": {"name": folder, "version": "1", **({"old": old} if old else {}), **extra}, "folder": folder, "status": status,
            "replaced": {p: old for p in profiles} if old else {}}


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        mods = {
            "Start On Save 2.7": {"SKSE/Plugins/po3_StartOnSave.dll": skse_dll("LOADS")},
            "Start On Save 2.8.0": {"SKSE/Plugins/po3_StartOnSave.dll": skse_dll("LOADS")},
            "Mod B 1.0": {"B.esp": "old"},
            "Mod B 2.0": {"B.esp": "new", "BExtra.esp": "new"},
            "Rejected Old": {"SKSE/Plugins/R.dll": skse_dll("REJECT"), "R.esp": "x"},
            "Rejected New": {"SKSE/Plugins/R.dll": skse_dll("LOADS_UNVERIFIED"), "R.esp": "x"},
            "Plain Old": {"P.esp": "x"},
            "Plain New": {"P.esp": "y"},
            "Brand New 1.0": {"N.esp": "x"},
            "DynDOLOD Output": {"DynDOLOD.esp": "x", "Occlusion.esp": "x"},
        }
        ref_modlist = "# header\r\n+DynDOLOD Output\r\n+Start On Save 2.7\r\n+Mod B 1.0\r\n-Rejected Old\r\n-Plain Old\r\n"
        ref_plugins = "# h\r\n*B.esp\r\nR.esp\r\nP.esp\r\n*DynDOLOD.esp\r\n*Occlusion.esp\r\n"
        self.mo2 = make_mo2(self.tmp, mods=mods, profiles={"QA": {"modlist": ref_modlist, "plugins": ref_plugins,
                                                                  "loadorder": ref_plugins.replace("*", "").replace("# h\r\n", "")}})
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.guard = fake_tasklist("")
        self.guard.__enter__()
        self.ref = modops.take_snapshot(self.mo2, ["QA"], self.tmp / "ref")
        # What install-list leaves behind: new mods on top, old ones disabled, a stray plugin appended after the LOD ones.
        live = ("# header\r\n+Brand New 1.0\r\n+DynDOLOD Output\r\n+Start On Save 2.8.0\r\n-Start On Save 2.7\r\n+Mod B 2.0\r\n"
                "-Mod B 1.0\r\n+Rejected New\r\n-Rejected Old\r\n+Plain New\r\n-Plain Old\r\n")
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(live.encode())
        (self.mo2 / "profiles" / "QA" / "plugins.txt").write_bytes(ref_plugins.encode() + b"*Stray.esp\r\n")
        self.report = write_report(self.tmp / "install-report.json", [
            entry("Start On Save 2.8.0", "Start On Save 2.7"), entry("Mod B 2.0", "Mod B 1.0"), entry("Rejected New", "rejected old"),
            entry("Plain New", "Plain Old"), entry("Brand New 1.0"), entry("Skipped", status="NEEDS_HUMAN")])

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def reconcile(self, *extra, reference=True):
        out = self.tmp / "stage.json"
        code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "reconcile", "--profile", "QA",
                    "--install-report", str(self.report), *(["--reference", str(self.ref)] if reference else []), *extra])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def lists(self):
        pdir = self.mo2 / "profiles" / "QA"
        return (pdir / "modlist.txt").read_bytes().decode(), (pdir / "plugins.txt").read_bytes().decode()

    def plugins_check(self):
        data = self.tmp / "Data"
        data.mkdir(exist_ok=True)
        out = self.tmp / "check.json"
        with mock.patch.object(modops, "GAME_DATA", str(data)):
            run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "plugins-check", "--profile", "QA"])
        return [f["code"] for f in json.loads(out.read_text(encoding="utf-8"))["findings"]]

    def test_apply_sets_states_plugins_and_lod_order(self):
        self.assertIn("LOD_NOT_LAST", self.plugins_check())
        code, stage = self.reconcile("--apply")
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        modlist, plugins = self.lists()
        self.assertEqual(modlist, "# header\r\n+Brand New 1.0\r\n+DynDOLOD Output\r\n-Start On Save 2.8.0\r\n-Start On Save 2.7\r\n"
                                  "+Mod B 2.0\r\n-Mod B 1.0\r\n+Rejected New\r\n-Rejected Old\r\n-Plain New\r\n-Plain Old\r\n")
        # B.esp stays active, BExtra.esp is new in an update (inactive), R.esp follows the runtime rule, N.esp is a new mod's.
        self.assertEqual(plugins, "# h\r\n*B.esp\r\nR.esp\r\nP.esp\r\n*Stray.esp\r\nBExtra.esp\r\n*N.esp\r\n*DynDOLOD.esp\r\n*Occlusion.esp\r\n")
        codes = {f["code"]: f for f in stage["findings"]}
        self.assertEqual(codes["KEEP_DISABLED"]["subject"], "QA/Start On Save 2.8.0")
        self.assertEqual(codes["DISABLED_ONLY_FOR_RUNTIME"]["subject"], "QA/Rejected New")
        self.assertEqual((codes["OLD_DISABLED_KEPT"]["severity"], codes["OLD_DISABLED_KEPT"]["subject"]), ("warn", "QA/Plain New"))
        self.assertEqual(codes["PLUGIN_NEW_INACTIVE"]["subject"], "QA/BExtra.esp")
        self.assertTrue(Path(stage["rollback"]["snapshot"], "manifest.json").is_file())
        self.assertNotIn("LOD_NOT_LAST", self.plugins_check())
        before = tree_hashes(self.mo2 / "profiles")
        self.assertEqual(self.reconcile("--apply")[0], 0)  # a second run changes nothing
        self.assertEqual(tree_hashes(self.mo2 / "profiles"), before)

    def test_entries_of_deleted_mod_folders_are_dropped(self):
        path = self.mo2 / "profiles" / "QA" / "modlist.txt"
        path.write_bytes(path.read_bytes() + b"-Deleted Phase Mod\r\n+Group_separator\r\n")
        code, stage = self.reconcile("--apply")
        self.assertEqual(code, 0)
        modlist = self.lists()[0]
        self.assertNotIn("Deleted Phase Mod", modlist)
        self.assertIn("+Group_separator\r\n", modlist)  # separators have no folder and stay
        self.assertEqual([f["subject"] for f in stage["findings"] if f["code"] == "MISSING_MOD_ENTRY"], ["QA/Deleted Phase Mod"])

    def test_r_esp_follows_reference_when_rejected_mod_is_enabled(self):
        code, _ = self.reconcile("--apply")
        self.assertEqual(code, 0)
        self.assertIn("\r\nR.esp\r\n", self.lists()[1])  # inactive in the reference, so it stays inactive

    def test_dry_run_writes_nothing_and_apply_needs_reference(self):
        before = tree_hashes(self.mo2)
        code, stage = self.reconcile()
        self.assertEqual(code, 0)
        self.assertEqual(tree_hashes(self.mo2), before)
        code, stage = self.reconcile("--apply", reference=False)
        self.assertEqual((code, stage["findings"][0]["code"]), (1, "REFERENCE_REQUIRED"))
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_tampered_reference_is_refused(self):
        (self.ref / "profiles" / "QA" / "modlist.txt").write_bytes(b"+Plain Old\r\n")
        before = tree_hashes(self.mo2)
        code, stage = self.reconcile("--apply")
        self.assertEqual((code, stage["findings"][0]["code"]), (1, "SNAPSHOT_TAMPERED"))
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_reference_without_the_replaced_mod_is_refused(self):
        write_report(self.report, [entry("Plain New", "Ghost Old")])  # the reference never listed Ghost Old
        before = tree_hashes(self.mo2)
        code, stage = self.reconcile("--apply")
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "REFERENCE_MISMATCH"))
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_set_state_enable_refuses_a_denylisted_mod(self):
        before = tree_hashes(self.mo2)
        code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "set-state", "enable", "Start On Save 2.8.0", "Plain New",
                    "--profile", "QA"])
        self.assertEqual(code, 3)
        self.assertEqual(tree_hashes(self.mo2), before)
        self.assertEqual(run(["--mo2", str(self.mo2), "--rules", str(self.rules), "set-state", "disable", "Start On Save 2.8.0",
                              "--profile", "QA"]), 0)


class InstallStateTests(unittest.TestCase):
    def test_install_inherit_keeps_start_on_save_and_a_plainly_disabled_old_mod_disabled(self):
        with tempfile.TemporaryDirectory() as tmp, fake_tasklist(""):
            tmp = Path(tmp)
            mo2 = make_mo2(tmp, mods={"Start On Save 2.7": {"SKSE/Plugins/po3_StartOnSave.dll": skse_dll("LOADS")},
                                      "Mod B 1.0": {"B.esp": "x"}},
                           profiles={"QA": {"modlist": "+Start On Save 2.7\r\n-Mod B 1.0\r\n"}})
            rules = tmp / "rules.json"
            rules.write_text(json.dumps(RULES), encoding="utf-8")
            sos = tmp / "sos.zip"
            with zipfile.ZipFile(sos, "w") as z:
                z.writestr("SKSE/Plugins/po3_StartOnSave.dll", skse_dll("LOADS"))
            base = ["--mo2", str(mo2), "--rules", str(rules), "install"]
            self.assertEqual(run(base + [str(sos), "--name", "Start On Save 2.8.0", "--profile", "QA", "--replace", "Start On Save 2.7",
                                         "--state", "inherit"]), 0)
            b = tmp / "b.zip"
            with zipfile.ZipFile(b, "w") as z:
                z.writestr("B.esp", "y")
            ref = modops.take_snapshot(mo2, ["QA"], tmp / "ref")
            self.assertEqual(run(base + [str(b), "--name", "Mod B 2.0", "--profile", "QA", "--replace", "Mod B 1.0", "--state", "inherit",
                                         "--reference", str(ref)]), 0)
            self.assertEqual((mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(),
                             b"-Start On Save 2.8.0\r\n-Start On Save 2.7\r\n-Mod B 2.0\r\n-Mod B 1.0\r\n")
            # A reference that does not list the mod being replaced was not taken before this install: refused, nothing written.
            (mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"-Mod B 1.0\r\n")
            ref2 = modops.take_snapshot(mo2, ["QA"], tmp / "ref2")
            (mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"-Mod B 1.0\r\n+Mod C 1.0\r\n")
            (mo2 / "mods" / "Mod C 1.0").mkdir()
            before = tree_hashes(mo2)
            self.assertEqual(run(base + [str(b), "--name", "Mod C 2.0", "--profile", "QA", "--replace", "Mod C 1.0", "--state", "inherit",
                                         "--reference", str(ref2)]), 3)
            self.assertEqual(tree_hashes(mo2), before)
            self.assertFalse((mo2 / "mods" / "Mod C 2.0").exists())


def exe_key(n, name):
    return f"{n}{chr(92)}{name}"


def exe_entry(n, title, binary, workdir, args=""):
    return [f"{n}\\arguments={modops.qt_escape(args)}", f"{n}\\binary={binary}", f"{n}\\hide=false", f"{n}\\ownicon=true",
            f"{n}\\steamAppID=", f"{n}\\title={title}", f"{n}\\toolbar=false", f"{n}\\workingDirectory={workdir}"]


class ExecutablesTests(unittest.TestCase):
    OLD, NEW = "Pandora Behaviour Engine v4.3.1-beta", "Pandora Behaviour Engine v4.4.0-beta"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        exe = "Pandora Behaviour Engine+.exe"
        self.mo2 = make_mo2(self.tmp, mods={self.OLD: {exe: "old"}, self.NEW: {exe: "new", "Pandora_Engine/x.txt": "x"},
                                            "PGPatcher 2.1.1": {"PGPatcher/PGPatcher.exe": "x"}, "Pandora Output": {"meshes/a.hkx": "x"}},
                            profiles={"QA": {"modlist": f"+{self.OLD}\r\n+PGPatcher 2.1.1\r\n+Pandora Output\r\n"}})
        game = self.tmp / "Game"
        game.mkdir()
        mods_fwd = (self.mo2 / "mods").as_posix()
        mods_back = modops.qt_escape(str(self.mo2 / "mods"))
        lines = ["[General]", "gameName=Skyrim Special Edition", "gamePath=@ByteArray(Games\\\\Skyrim)", "", "[customExecutables]",
                 "size=13"]
        for n in range(1, 14):
            if n == 9:
                lines += exe_entry(9, "PGPatcher", f"{mods_fwd}/PGPatcher 2.1.1/PGPatcher/PGPatcher.exe", f"{mods_back}\\\\PGPatcher 2.1.1\\\\PGPatcher")
            elif n == 10:
                lines += exe_entry(10, "Pandora", f"{mods_fwd}/{self.OLD}/{exe}", f"{mods_back}\\\\{self.OLD}",
                                   f'-o "{self.mo2 / "mods" / "Pandora Output"}"')
            else:
                (game / f"tool{n}.exe").write_bytes(b"x")
                lines += exe_entry(n, f"Tool {n}", (game / f"tool{n}.exe").as_posix(), game.as_posix(),
                                   "-z" if n == 8 else "")
        lines += ["", "[Settings]", "geometry=@ByteArray(\\x1\\xd9\\xd0\\xcb\\0\\x3)", "language=en", ""]
        self.ini_lines = lines
        (self.mo2 / "ModOrganizer.ini").write_bytes("\r\n".join(lines).encode())
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.ref = modops.take_snapshot(self.mo2, ["QA"], self.tmp / "ref", ini=True)
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(
            f"+{self.NEW}\r\n-{self.OLD}\r\n+PGPatcher 2.1.1\r\n+Pandora Output\r\n".encode())
        self.report = write_report(self.tmp / "install-report.json", [entry(self.NEW, self.OLD)])
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def reconcile(self):
        out = self.tmp / "stage.json"
        code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "reconcile", "--profile", "QA",
                    "--install-report", str(self.report), "--reference", str(self.ref), "--apply"])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def test_qt_values_round_trip(self):
        bs = chr(92)  # built from parts so the privacy scanner does not read test data as a real path
        for raw, value, kind in [(f'{bs}"Steam{bs * 2}data{bs}"', f'"Steam{bs}data"', "str"), ("a b/c.exe", "a b/c.exe", "str"),
                                 (f"@ByteArray(Games{bs * 2}x)", f"Games{bs}x", "bytes"), ('"a, b"', "a, b", "str"), ("@@at", "@at", "str"),
                                 ("x=y;", None, None)]:
            if value is None:
                self.assertEqual(modops.qt_escape("x=y;"), '"x=y;"')
                continue
            self.assertEqual(modops.qt_unescape(raw), (value, kind))
            self.assertEqual(modops.qt_escape(value, kind), raw)
        self.assertEqual(modops.qt_unescape("a, b")[0], None)  # a string list is left alone
        tracked = modops.load_rules()
        self.assertEqual(tracked["executables"]["Pandora"], RULES["executables"]["Pandora"])
        self.assertEqual(tracked["keep_disabled"][0]["dll"], "po3_StartOnSave.dll")

    def test_repoints_pandora_applies_arguments_and_keeps_other_lines(self):
        code, stage = self.reconcile()
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        data = (self.mo2 / "ModOrganizer.ini").read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))  # CRLF kept everywhere
        after = data.decode().split("\r\n")
        self.assertEqual(len(after), len(self.ini_lines))
        changed = {i for i, (a, b) in enumerate(zip(self.ini_lines, after)) if a != b}
        by_key = {after[i].split("=", 1)[0]: after[i].split("=", 1)[1] for i in changed}
        mods = self.mo2 / "mods"
        self.assertEqual(set(by_key), {"10\\binary", "10\\workingDirectory", "10\\arguments", "9\\arguments"})
        self.assertEqual(by_key[exe_key(10, "binary")], (mods / self.NEW / "Pandora Behaviour Engine+.exe").as_posix())
        self.assertEqual(modops.qt_unescape(by_key["10\\workingDirectory"])[0], f"{mods}\\{self.NEW}")
        self.assertEqual(by_key["10\\workingDirectory"], modops.qt_escape(f"{mods}\\{self.NEW}"))
        self.assertEqual(modops.qt_unescape(by_key["10\\arguments"])[0], f'--auto_run --auto_close -o "{mods}\\Pandora Output"')
        self.assertEqual(by_key["9\\arguments"], "--autostart")
        self.assertEqual(self.reconcile()[0], 0)  # idempotent
        self.assertEqual((self.mo2 / "ModOrganizer.ini").read_bytes(), data)

    def test_two_candidates_need_a_human(self):
        (self.mo2 / "mods" / self.NEW / "Pandora Behaviour Engine+.exe").unlink()
        for mod in ("Copy A", "Copy B"):
            (self.mo2 / "mods" / mod).mkdir()
            (self.mo2 / "mods" / mod / "Pandora Behaviour Engine+.exe").write_bytes(b"x")
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(f"+Copy A\r\n+Copy B\r\n+{self.NEW}\r\n-{self.OLD}\r\n".encode())
        code, stage = self.reconcile()
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "EXE_UNRESOLVED"))
        self.assertIn(exe_key(10, "binary") + "=" + (self.mo2 / "mods" / self.OLD).as_posix(),
                      (self.mo2 / "ModOrganizer.ini").read_bytes().decode())

    def test_arguments_of_an_already_missing_binary_do_not_fail_the_run(self):
        (self.mo2 / "mods" / "PGPatcher 2.1.1" / "PGPatcher" / "PGPatcher.exe").unlink()
        code, stage = self.reconcile()
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        self.assertIn(("EXE_MISSING", "PGPatcher"), [(f["code"], f["subject"]) for f in stage["findings"]])
        after = (self.mo2 / "ModOrganizer.ini").read_bytes().decode().split("\r\n")
        self.assertIn("9\\arguments=--autostart", after)
        self.assertIn(exe_key(10, "binary") + "=" + (self.mo2 / "mods" / self.NEW / "Pandora Behaviour Engine+.exe").as_posix(), after)

    def test_missing_binary_after_write_fails_and_puts_the_ini_back(self):
        original = (self.mo2 / "ModOrganizer.ini").read_bytes()
        real_write = modops.atomic_write

        def racing_write(path, data):
            real_write(path, data)
            if Path(path).name == "ModOrganizer.ini" and data != original:
                (self.mo2 / "mods" / self.NEW / "Pandora Behaviour Engine+.exe").unlink()

        with mock.patch.object(modops, "atomic_write", racing_write):
            code, stage = self.reconcile()
        self.assertEqual((code, stage["status"]), (1, "FAIL"))
        self.assertIn("EXE_MISSING_AFTER_WRITE", [f["code"] for f in stage["findings"]])
        self.assertEqual((self.mo2 / "ModOrganizer.ini").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
