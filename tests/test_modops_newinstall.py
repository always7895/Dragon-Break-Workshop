"""install-new-modlist: a COMPLETE acquisition installed into new plan-scoped mod folders and a new disposable trial profile.
Every candidate, archive, plugin, DLL, MO2 instance, profile and save here is invented test data in a temporary folder; no
test reads or writes a real MO2 instance, game, profile, save or network service. 7-Zip is replaced by an offline fake
except in the one test of the bounded runner itself, which starts a short Python child process."""
import contextlib
import hashlib
import io
import json
import os
import random
import shutil
import struct
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run, skse_dll, tree_hashes  # noqa: E402
from test_modops_newplan import cand, dep, hardware, request, tree  # noqa: E402


def tes4(masters=(), flags=0) -> bytes:
    """A minimal plugin: a TES4 record with HEDR and one MAST/DATA pair per master."""
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800)
    for m in masters:
        name = m.encode("cp1252") + b"\0"
        body += b"MAST" + struct.pack("<H", len(name)) + name + b"DATA" + struct.pack("<H", 8) + b"\0" * 8
    return b"TES4" + struct.pack("<IIIIHH", len(body), flags, 0, 0, 44, 0) + body


def flag_encrypted(data: bytearray, encrypted) -> list:
    """Set the 'encrypted' bit (general-purpose flag bit 0) in the central-directory header of every entry named in `encrypted`; returns
    the entry names in order. The central directory is found through the end-of-central-directory record, which must be the last 22 bytes,
    and walked header by header by the lengths each one records. Member data is never scanned: a stored member that happens to contain a
    header signature (os.urandom filler did, F-2b-2) is not mistaken for one. A commented, zip64, multi-disk or otherwise unexpected
    archive is refused rather than guessed at, and the walk must visit exactly the recorded entries and end at the record."""
    end = len(data) - 22
    if end < 0 or bytes(data[end:end + 4]) != b"PK\x05\x06":
        raise AssertionError("make_zip: the last 22 bytes are not an end-of-central-directory record (a commented archive?)")
    disk, directory_disk, here, total, size, offset, comment = struct.unpack_from("<HHHHIIH", data, end + 4)
    if comment or disk or directory_disk or here != total or 0xFFFF in (here, total) or 0xFFFFFFFF in (size, offset):
        raise AssertionError("make_zip: a commented, multi-disk or zip64 archive is not expected here")
    if offset + size != end:
        raise AssertionError(f"make_zip: the central directory ({offset}+{size}) does not end at the end record ({end})")
    pos, names = offset, []
    for _ in range(total):
        if bytes(data[pos:pos + 4]) != b"PK\x01\x02":
            raise AssertionError(f"make_zip: no central-directory header at {pos} (entry {len(names)} of {total})")
        flags = struct.unpack_from("<H", data, pos + 8)[0]
        nlen, xlen, clen = struct.unpack_from("<HHH", data, pos + 28)
        names.append(bytes(data[pos + 46:pos + 46 + nlen]).decode())
        if names[-1] in encrypted:
            struct.pack_into("<H", data, pos + 8, flags | 0x1)
        pos += 46 + nlen + xlen + clen
    if pos != end:
        raise AssertionError(f"make_zip: the walk of {total} headers ended at {pos}, not at the end record ({end})")
    return names


def make_zip(path: Path, files: dict, raw=None, encrypted=()):
    """A real zip; `encrypted` names entries whose central-directory flag then says encrypted (their bytes are plain)."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        for info, data in raw or ():
            z.writestr(info, data)
    data = bytearray(path.read_bytes())
    flag_encrypted(data, encrypted)
    path.write_bytes(bytes(data))
    return path


def quiet_noise(size: int, seed: int = 0x5EED) -> bytes:
    """Deterministic, incompressible filler for an archive member. make_zip used to scan the whole finished zip for the
    central-directory signature (PK, 1, 2) and decode the bytes after every hit as a file name, so os.urandom filler (stored,
    uncompressible) broke it whenever that signature happened to occur in it (F-2b-2); flag_encrypted now walks the directory
    through the end record and never scans member data. A fixed seed still makes the archive the same bytes every run, and no
    PK pair is left in the filler."""
    return random.Random(seed).randbytes(size).replace(b"PK", b"QK")


def fomod_xml(groups, steps_order="Explicit", extra="") -> bytes:
    """groups: [(step, group, type, [(option, [file elements], type[, conditionFlags XML])])]."""
    steps = {}
    for step, group, gtype, options in groups:
        plugins = "".join(f'<plugin name="{o[0]}"><description/><files>{"".join(o[1])}</files>{o[3] if len(o) > 3 else ""}'
                          f'<typeDescriptor><type name="{o[2]}"/></typeDescriptor></plugin>' for o in options)
        steps.setdefault(step, []).append(f'<group name="{group}" type="{gtype}"><plugins order="Explicit">{plugins}</plugins></group>')
    body = "".join(f'<installStep name="{s}"><optionalFileGroups order="Explicit">{"".join(g)}</optionalFileGroups></installStep>'
                   for s, g in steps.items())
    return (f'<?xml version="1.0" encoding="UTF-8"?><config><moduleName>UI</moduleName><requiredInstallFiles>'
            f'<folder source="core" destination=""/></requiredInstallFiles>{extra}<installSteps order="{steps_order}">{body}'
            f'</installSteps></config>').encode("utf-8")


UI_GROUPS = [("Main", "Style", "SelectExactlyOne", [("Dark", ['<folder source="dark" destination="interface"/>'], "Optional"),
                                                     ("Light", ['<folder source="light" destination="interface"/>'], "Optional")]),
             ("Main", "Extras", "SelectAny", [("Icons", ['<file source="extras/icons.swf" destination="interface/icons.swf"/>'],
                                               "Optional")])]
UI_ANSWERS = ["Main / Style / Dark", "Main / Extras / (none)"]
LIB_ESM, LIB_DDS = tes4(flags=0x1), b"DDS synthetic stone" * 40
LIB_FILES = {"Lib 1.0/Lib.esm": LIB_ESM, "Lib 1.0/textures/lib/stone.dds": LIB_DDS, "readme.txt": b"outside the Data root"}
DLL_FILES = {"SKSE/Plugins/Example.dll": skse_dll("LOADS", "Example")}


def ui_files(xml=None, extra=None):
    files = {"UI Mod/fomod/ModuleConfig.xml": xml or fomod_xml(UI_GROUPS), "UI Mod/core/UI.esp": tes4(["Lib.esm"]),
             "UI Mod/dark/menu.swf": b"dark menu", "UI Mod/light/menu.swf": b"light menu", "UI Mod/extras/icons.swf": b"icons"}
    return files | (extra or {})


class Fixture(unittest.TestCase):
    """A synthetic target MO2 instance with an existing mod, a formal and a QA profile with saves, a game folder, and a
    COMPLETE acquisition of three candidates made by the real planner and acquirer from local synthetic archives."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(fake_tasklist(""))
        stack.enter_context(mock.patch.object(modops.socket, "create_connection", side_effect=AssertionError("network")))
        self.native = stack.enter_context(mock.patch.object(modops, "newinstall_native", side_effect=AssertionError("7-Zip")))
        stack.enter_context(mock.patch.object(modops, "ensure_seven_zip", return_value=Path(modops.SEVEN_ZIP)))
        game = self.dir / "Game"
        (game / "Data").mkdir(parents=True)
        (game / "SkyrimSE.exe").write_bytes(b"synthetic game")
        self.mo2 = make_mo2(self.dir / "target", mods={"Existing Mod": {"Existing.esp": tes4(), "meshes/a.nif": b"nif"}},
                            profiles={"Formal": {"modlist": "# formal\r\n+Existing Mod\r\n", "plugins": "*Existing.esp\r\n"},
                                      "QA": {"modlist": "+Existing Mod\r\n"}},
                            ini="[General]\ngamePath=@ByteArray(" + str(game).replace("\\", "\\\\") + ")\n")
        for profile in ("Formal", "QA"):
            (self.mo2 / "profiles" / profile / "saves").mkdir()
            (self.mo2 / "profiles" / profile / "saves" / f"{profile}1.ess").write_bytes(b"synthetic save " + profile.encode())
            (self.mo2 / "profiles" / profile / "settings.ini").write_bytes(b"[General]\r\nLocalSaves=true\r\n")
        (self.dir / "downloads").mkdir()
        (self.dir / "ev").mkdir()
        self.archives = {"ex.lib": ("ex.lib-1.0.0.zip", LIB_FILES), "ex.ui": ("ex.ui-1.0.0.zip", ui_files()),
                         "ex.dll": ("ex.dll-1.0.0.zip", DLL_FILES)}

    # ------------------------------------------------------------ building the plan and the acquisition

    def candidates(self, overrides=None):
        overrides = overrides or {}
        out = []
        for cid, cat, extra in (("ex.lib", "framework", {"res": {"full_plugins": 1}}),
                                ("ex.ui", "interface", {"deps": [dep("ex.lib")], "install": {"fomod": "answers", "choose": UI_ANSWERS}}),
                                ("ex.dll", "tool", {"res": {"full_plugins": 0},
                                                    "skse": {"plugins": True, "status": "documented", "evidence": ["synthetic:skse"]}})):
            name, _ = self.archives[cid]
            data = (self.dir / "downloads" / name).read_bytes()
            c = cand(cid, [cat], **extra)
            c["source"].update(file_name=name, sha256=hashlib.sha256(data).hexdigest())
            c.update(overrides.get(cid, {}))
            out.append(c)
        return out

    def build(self, overrides=None, archives=None, acquire=True, qualification="owner-reviewed", trial="Trial A"):
        for cid, (name, files) in (archives or self.archives).items():
            path = self.dir / "downloads" / name
            path.unlink(missing_ok=True)
            if isinstance(files, bytes):
                path.write_bytes(files)
            else:
                make_zip(path, files)
        cat = {"schema": modops.NEW_PLAN_CANDIDATES, "candidates": self.candidates(overrides),
               "catalogue": {"id": "test-only", "qualification": qualification, "reviewed_on": "2026-09-29",
                             "evidence": ["synthetic:test-only-review"] if qualification == "owner-reviewed" else []}}
        from test_modops_plan_seal import SyntheticSeal
        SyntheticSeal.supported_sources(cat["candidates"])
        (self.dir / "c.json").write_bytes(json.dumps(cat, indent=1).encode())
        (self.dir / "r.json").write_bytes(json.dumps(request(["framework", "interface", "tool"]), indent=1).encode())
        (self.dir / "h.json").write_bytes(json.dumps(hardware(), indent=1).encode())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = run(["plan-new-modlist", "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                        "--hardware", str(self.dir / "h.json"), "--out", str(self.dir / "plan.json"), "--target-mo2", str(self.mo2)])
            self.assertEqual(code, 0)
            self.seal = SyntheticSeal(self, self.dir / "sealed-run")
            self.seal.create({"candidates": self.dir / "c.json", "request": self.dir / "r.json",
                              "hardware": self.dir / "h.json", "plan": self.dir / "plan.json"}, target=self.mo2, trial=trial)
            if acquire:
                code = run(["acquire-new-modlist", "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
                            "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"), "--target-mo2",
                            str(self.mo2), "--cache", str(self.dir / "cache"), "--manifest", str(self.dir / "acq.json"),
                            "--local", str(self.dir / "downloads"), "--execute", *self.seal.argv])
                self.assertEqual(code, 0)
        self.plan = json.loads((self.dir / "plan.json").read_text(encoding="utf-8"))

    def install(self, *extra, execute=True, report="ev/report.json", trial="Trial A", manifest="acq.json"):
        argv = (["--report", str(self.dir / report)] if report else []) + [
            "install-new-modlist", "--manifest", str(self.dir / manifest), "--plan", str(self.dir / "plan.json"),
            "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"),
            "--target-mo2", str(self.mo2), "--trial", trial, *self.seal.argv] + (["--execute"] if execute else []) + list(extra)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(argv)
        rp = self.dir / report if report else None
        rep = json.loads(rp.read_text(encoding="utf-8")) if rp and rp.is_file() else None
        if rp and rp.is_file():
            rp.unlink()
        return code, rep, out.getvalue() + err.getvalue()

    def install_id(self, trial="Trial A"):
        sha = hashlib.sha256((self.dir / "plan.json").read_bytes()).hexdigest()
        return hashlib.sha256(json.dumps([modops.NI_RECEIPT, sha, trial, os.path.normcase(str(self.mo2))])
                              .encode("utf-8")).hexdigest()[:12]

    def names(self, trial="Trial A"):
        iid = self.install_id(trial)
        return {cid: f"Example {cid} -nm-{iid}" for cid in ("ex.lib", "ex.ui", "ex.dll")}, f"{trial} -nm-{iid}"

    def protected(self):
        """Hashes of everything the installer must never change: the existing mod, both profiles with their saves,
        ModOrganizer.ini, the cache, the downloads and the inputs."""
        out = {}
        for rel in ("mods/Existing Mod", "profiles/Formal", "profiles/QA"):
            out[rel] = tree_hashes(self.mo2 / rel)
        out["ini"] = hashlib.sha256((self.mo2 / "ModOrganizer.ini").read_bytes()).hexdigest()
        for rel in ("cache", "downloads"):
            out[rel] = tree_hashes(self.dir / rel)
        for name in ("plan.json", "c.json", "r.json", "h.json", "acq.json"):
            path = self.dir / name
            out[name] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        return out

    def target_tree(self):
        return tree(self.mo2)

    def codes(self, rep):
        return [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]

    def assert_untouched(self, before_tree, before_protected):
        self.assertEqual(self.target_tree(), before_tree)
        self.assertEqual(self.protected(), before_protected)


class InstallTests(Fixture):
    def test_execute_installs_zip_and_fomod_into_a_new_trial_profile(self):
        self.build()
        before = self.protected()
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        folders, profile = self.names()
        self.assertEqual(self.protected(), before)  # existing mod, profiles, saves, ini, cache, downloads, inputs
        self.assertEqual(sorted(p.name for p in (self.mo2 / "mods").iterdir()), sorted(["Existing Mod", *folders.values()]))
        self.assertEqual(sorted(p.name for p in (self.mo2 / "profiles").iterdir()), sorted(["Formal", "QA", profile]))
        lib, ui, dll = (self.mo2 / "mods" / folders[c] for c in ("ex.lib", "ex.ui", "ex.dll"))
        self.assertEqual(sorted(tree_hashes(lib)), ["Lib.esm", "meta.ini", "textures/lib/stone.dds"])  # readme.txt is outside
        self.assertEqual(sorted(tree_hashes(ui)), ["UI.esp", "interface/menu.swf", "meta.ini"])
        self.assertEqual((ui / "interface" / "menu.swf").read_bytes(), b"dark menu")  # the plan's explicit answer, not a default
        self.assertEqual(sorted(tree_hashes(dll)), ["SKSE/Plugins/Example.dll", "meta.ini"])
        prof = self.mo2 / "profiles" / profile
        self.assertEqual(sorted(p.name for p in prof.iterdir()), ["loadorder.txt", "modlist.txt", "plugins.txt", "saves", "settings.ini"])
        self.assertEqual(list((prof / "saves").iterdir()), [])  # no save was copied
        self.assertIn(b"LocalSaves=true", (prof / "settings.ini").read_bytes())
        self.assertIn(b"LocalSettings=true", (prof / "settings.ini").read_bytes())
        modlist = (prof / "modlist.txt").read_bytes().decode().split("\r\n")
        self.assertEqual(modlist, [modops.NI_LIST_HEADER, "-Existing Mod", "+" + folders["ex.ui"], "+" + folders["ex.lib"], "+" + folders["ex.dll"], ""])
        self.assertEqual((prof / "plugins.txt").read_bytes().decode().split("\r\n")[1:3], ["*Lib.esm", "*UI.esp"])
        self.assertNotIn("Existing", (prof / "plugins.txt").read_text())  # the other mod is listed, disabled, in modlist.txt only (OtherModFolderTests)
        iid = self.install_id()
        receipt = json.loads((self.mo2 / "modops" / "new-installs" / iid / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual((receipt["stage"], receipt["status"], receipt["runtime_ready"], receipt["accepted"]),
                         ("install", "COMPLETE", False, False))
        self.assertEqual({m["id"]: m["folder"] for m in receipt["mods"]}, folders)
        ui_rec = next(m for m in receipt["mods"] if m["id"] == "ex.ui")
        self.assertEqual((ui_rec["choices"], ui_rec["after"]), (UI_ANSWERS, ["ex.lib"]))
        self.assertEqual(ui_rec["plugins"], [{"name": "UI.esp", "masters": ["Lib.esm"], "esm": False, "light": False}])
        self.assertEqual(receipt["load_order"], ["Lib.esm", "UI.esp"])
        self.assertTrue(any(g.startswith("RUNTIME_NOT_QUALIFIED") for g in receipt["gaps"]))
        self.assertTrue(any(g.startswith("PROFILE_INI_NOT_SEEDED") for g in receipt["gaps"]))
        self.assertEqual(ui_rec["inventory"]["files"]["interface/menu.swf"], [9, hashlib.sha256(b"dark menu").hexdigest()])
        # the report: mapping, choices, completion and its limits; never runtime-ready or accepted
        codes = self.codes(rep)
        for c in ("INSTALL_COMPLETE", "INSTALL_MAPPING", "FOMOD_PICK", "RUNTIME_NOT_QUALIFIED", "CONFLICTS_NOT_ANALYSED"):
            self.assertIn(c, codes)
        complete = next(f for f in rep["findings"] if f["code"] == "INSTALL_COMPLETE")
        self.assertIn("not runtime-ready", complete["detail"])
        self.assertEqual({f["subject"] for f in rep["findings"] if f["code"] == "FOMOD_PICK"},
                         {"Main / Style / Dark", "Main / Extras / (none)"})
        # the work area and the lock are gone; the attempt's journal and prestate stay as evidence
        state = self.mo2 / "modops" / "new-installs"
        self.assertFalse((state / modops.NI_LOCK).exists())
        attempts = [p for p in (state / iid).iterdir() if p.is_dir()]
        self.assertEqual(len(attempts), 1)
        self.assertEqual(sorted(p.name for p in attempts[0].iterdir()), ["journal.jsonl", "prestate.json"])
        events = [json.loads(l)["event"] for l in (attempts[0] / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events, ["BEGIN"] + ["PUBLISH", "PUBLISHED"] * 4 + ["VERIFIED", "COMMITTED"])
        self.assertEqual(self.native.call_count, 0)

    def test_check_mode_extracts_and_writes_nothing(self):
        self.build()
        whole = tree(self.dir)
        with mock.patch.object(zipfile, "ZipFile", side_effect=AssertionError("extraction in check mode")):
            code, rep, text = self.install(execute=False)
        self.assertEqual((code, rep["status"]), (0, "SKIPPED"), text)
        self.assertEqual(tree(self.dir), whole)  # the report was removed again by install(); nothing else appeared
        self.assertIn("INSTALL_CHECK_ONLY", self.codes(rep))
        self.assertEqual(len([f for f in rep["findings"] if f["code"] == "INSTALL_MAPPING"]), 3)
        self.assertIn("nothing was extracted or written", text)

    def test_second_execute_is_a_verified_noop_and_drift_is_refused(self):
        self.build()
        self.assertEqual(self.install()[0], 0)
        folders, profile = self.names()
        after = self.target_tree()
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        self.assertIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
        self.assertEqual(self.target_tree(), after)  # no new attempt, journal, lock or folder
        code, rep, _ = self.install(execute=False)
        self.assertEqual((code, rep["status"]), (0, "SKIPPED"))
        menu = self.mo2 / "mods" / folders["ex.ui"] / "interface" / "menu.swf"
        for change, undo in ((lambda: menu.write_bytes(b"edited"), lambda: menu.write_bytes(b"dark menu")),
                             (lambda: (menu.parent / "new.swf").write_bytes(b"x"), lambda: (menu.parent / "new.swf").unlink()),
                             (lambda: (self.mo2 / "profiles" / profile / "saves" / "q.ess").write_bytes(b"s"),
                              lambda: (self.mo2 / "profiles" / profile / "saves" / "q.ess").unlink())):
            with self.subTest(change=change):
                change()
                changed = self.target_tree()
                code, rep, text = self.install()
                self.assertEqual((code, rep["status"]), (1, "FAIL"), text)
                self.assertIn("INSTALL_DRIFT", self.codes(rep))
                self.assertEqual(self.target_tree(), changed)  # nothing removed or rewritten
                undo()
        self.assertEqual(self.install()[0], 0)

    def test_unrelated_namespace_drift_makes_the_plan_stale(self):
        self.build()
        self.assertEqual(self.install()[0], 0)
        (self.mo2 / "mods" / "Someone Else").mkdir()
        before = self.target_tree()
        code, rep, text = self.install()
        self.assertEqual((code, rep), (1, None))
        self.assertIn("PLAN_SEAL_PROJECTION_MISMATCH:", text)
        self.assertEqual(self.target_tree(), before)

    def test_ini_files_seed_the_profile_with_bindings(self):
        self.build()
        (self.dir / "ini").mkdir()
        for name in ("Other.ini", "Skyrim.ini.bak"):
            (self.dir / "ini" / name).write_bytes(b"x")
            before = self.target_tree()
            code, rep, _ = self.install("--ini-file", str(self.dir / "ini" / name))
            self.assertEqual(code, 1)
            self.assertIn("INSTALL_INI_INVALID", self.codes(rep))
            self.assertEqual(self.target_tree(), before)
        (self.dir / "ini" / "skyrimprefs.ini").write_bytes(b"[Display]\r\niSize W=2560\r\n")
        code, rep, _ = self.install("--ini-file", str(self.dir / "ini" / "skyrimprefs.ini"), str(self.dir / "ini" / "SKYRIMPREFS.INI"))
        self.assertEqual(code, 1)  # one file per name
        code, rep, text = self.install("--ini-file", str(self.dir / "ini" / "skyrimprefs.ini"))
        self.assertEqual(code, 0, text)
        _, profile = self.names()
        self.assertEqual((self.mo2 / "profiles" / profile / "SkyrimPrefs.ini").read_bytes(), b"[Display]\r\niSize W=2560\r\n")
        receipt = json.loads((self.mo2 / "modops" / "new-installs" / self.install_id() / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["profile"]["ini_files"], [{"name": "SkyrimPrefs.ini", "source": "skyrimprefs.ini", "bytes": 25,
                                                            "sha256": hashlib.sha256(b"[Display]\r\niSize W=2560\r\n").hexdigest()}])
        self.assertFalse(any(g.startswith("PROFILE_INI_NOT_SEEDED") for g in receipt["gaps"]))
        # A seal binds one trial; changing its label never authorizes another installation.
        before = self.target_tree()
        code, rep, text = self.install(trial="Trial B")
        self.assertEqual((code, rep), (1, None))
        self.assertIn("PLAN_SEAL_PROJECTION_MISMATCH:", text)
        self.assertEqual(self.target_tree(), before)


    def test_replay_binds_the_full_normalized_ini_inputs(self):
        """Review finding 7: a changed, added or removed --ini-file is never accepted as a no-op."""
        self.build()
        ini = self.dir / "ini"
        ini.mkdir()
        prefs, skyrim, custom = ini / "SkyrimPrefs.ini", ini / "Skyrim.ini", ini / "SkyrimCustom.ini"
        prefs.write_bytes(b"[Display]\r\niSize W=2560\r\n")
        skyrim.write_bytes(b"[General]\r\nsLanguage=CHINESE\r\n")
        custom.write_bytes(b"[Custom]\r\n")
        code, rep, text = self.install("--ini-file", str(prefs), str(skyrim))
        self.assertEqual(code, 0, text)
        _, profile = self.names()
        receipt = json.loads((self.mo2 / "modops" / "new-installs" / self.install_id() / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual([e["name"] for e in receipt["profile"]["ini_files"]], ["Skyrim.ini", "SkyrimPrefs.ini"])  # sorted
        code, rep, text = self.install("--ini-file", str(skyrim), str(prefs))  # the same inputs in another argument order
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
        good = prefs.read_bytes()
        for label, argv, change, undo in (
                ("changed source bytes", (str(prefs), str(skyrim)), lambda: prefs.write_bytes(b"[Display]\r\niSize W=1280\r\n"),
                 lambda: prefs.write_bytes(good)),
                ("removed input", (str(prefs),), lambda: None, lambda: None),
                ("added input", (str(prefs), str(skyrim), str(custom)), lambda: None, lambda: None)):
            with self.subTest(label):
                change()
                before, prot = self.target_tree(), self.protected()
                code, rep, text = self.install("--ini-file", *argv)
                self.assertEqual((code, rep["status"]), (1, "FAIL"), text)
                self.assertIn("INSTALL_RECEIPT_OTHER_INPUT", self.codes(rep))
                self.assertNotIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
                self.assertEqual(self.target_tree(), before)
                self.assertEqual(self.protected(), prot)
                self.assertEqual((self.mo2 / "profiles" / profile / "SkyrimPrefs.ini").read_bytes(), good)
                undo()
        code, rep, text = self.install()  # no --ini-file at all: both removed
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_RECEIPT_OTHER_INPUT", self.codes(rep))
        self.assertEqual(self.install("--ini-file", str(prefs), str(skyrim))[0], 0)
        # the review's exact example: one SkyrimPrefs.ini, its source changed, the same command again
        self.setUp()
        self.build()
        (self.dir / "ini").mkdir()
        one = self.dir / "ini" / "SkyrimPrefs.ini"
        one.write_bytes(b"[Display]\r\niSize W=2560\r\n")
        self.assertEqual(self.install("--ini-file", str(one))[0], 0)
        one.write_bytes(b"[Display]\r\niSize W=3840\r\n")
        code, rep, text = self.install("--ini-file", str(one))
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_RECEIPT_OTHER_INPUT", self.codes(rep))
        # and an install made without INI files never accepts one added later
        self.setUp()
        self.build()
        self.assertEqual(self.install()[0], 0)
        (self.dir / "ini").mkdir()
        (self.dir / "ini" / "Skyrim.ini").write_bytes(b"[General]\r\n")
        code, rep, text = self.install("--ini-file", str(self.dir / "ini" / "Skyrim.ini"))
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_RECEIPT_OTHER_INPUT", self.codes(rep))


class RefusalTests(Fixture):
    def refused(self, finding, *extra, code=1, execute=True, trial="Trial A", manifest="acq.json"):
        before, prot = self.target_tree(), self.protected()
        got, rep, text = self.install(*extra, execute=execute, trial=trial, manifest=manifest)
        self.assertEqual(got, code, text)
        if finding.startswith("PLAN_SEAL_") or finding == "INSTALL_PLAN_STALE":
            self.assertIsNone(rep)
            self.assertIn(finding + ":", text)
        else:
            self.assertIn(finding, self.codes(rep) if rep else [], text)
        self.assert_untouched(before, prot)
        return rep, text

    def test_existing_destinations_are_never_adopted(self):
        self.build()
        folders, profile = self.names()
        (self.mo2 / "profiles" / profile).mkdir()
        (self.mo2 / "profiles" / profile / "mine.txt").write_bytes(b"owner file")
        self.refused("INSTALL_DESTINATION_EXISTS")
        self.refused("INSTALL_DESTINATION_EXISTS", execute=False)
        (self.mo2 / "profiles" / profile / "mine.txt").unlink()
        (self.mo2 / "profiles" / profile).rmdir()
        (self.mo2 / "mods" / folders["ex.ui"]).mkdir()
        self.refused("INSTALL_DESTINATION_EXISTS")

    def test_tampered_stale_partial_or_foreign_manifests_are_refused(self):
        self.build()
        good = (self.dir / "acq.json").read_bytes()
        man = json.loads(good)

        def edited(fn):
            m = json.loads(good)
            fn(m)
            return json.dumps(m, indent=1).encode()
        cases = [(b"not json", "PLAN_INPUT_INVALID"), (b'{"schema": "other"}', "INSTALL_MANIFEST_UNSUPPORTED"),
                 (edited(lambda m: m.update(status="INCOMPLETE")), "INSTALL_MANIFEST_INCOMPLETE"),
                 (edited(lambda m: m.update(extra=1)), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["items"][0].update(note="x")), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["items"][0].update(bytes=m["items"][0]["bytes"] + 1)), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["install_inputs"][0].update(archive_path=str(self.dir / "downloads" / "x.zip"))),
                  "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["install_inputs"][1].update(choose=["Main / Style / Light", "Main / Extras / (none)"])),
                  "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["plan"].update(sha256="0" * 64)), "INSTALL_MANIFEST_OTHER_PLAN"),
                 (edited(lambda m: m.update(seal_sha256="0" * 64)), "INSTALL_MANIFEST_OTHER_SEAL"),
                 (edited(lambda m: m["acquirer"].update(sha256="0" * 64)), "INSTALL_MANIFEST_STALE"),
                 (edited(lambda m: m["cache"].update(root=str(self.dir / "downloads"))), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["cache"].update(root=str(self.dir / "cache" / ".." / "cache"))), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m.update(items=m["items"][:-1])), "INSTALL_MANIFEST_INVALID"),
                 (edited(lambda m: m["items"][0].update(state="LOCAL_AVAILABLE")), "INSTALL_MANIFEST_INVALID")]
        self.assertEqual(man["status"], "COMPLETE")
        for raw, finding in cases:
            with self.subTest(finding=finding, raw=raw[:60]):
                (self.dir / "acq.json").write_bytes(raw)
                self.refused(finding)
        (self.dir / "acq.json").write_bytes(good)
        self.assertEqual(self.install(execute=False)[0], 0)

    def test_tampered_stale_or_synthetic_plans_are_refused(self):
        for mutation in ("choice", "newline", "request"):
            with self.subTest(mutation=mutation):
                self.build()
                good = (self.dir / "plan.json").read_bytes()
                if mutation == "choice":
                    plan = json.loads(good)
                    plan["install_inputs"][1]["choose"] = ["Main / Style / Light", "Main / Extras / (none)"]
                    (self.dir / "plan.json").write_bytes(modops.plan_json_bytes(plan))
                elif mutation == "newline":
                    (self.dir / "plan.json").write_bytes(good.replace(b"\n", b"\r\n"))
                else:
                    req = (self.dir / "r.json").read_bytes()
                    (self.dir / "r.json").write_bytes(req + b"\n")
                self.refused("PLAN_SEAL_PROJECTION_MISMATCH")
                (self.dir / "plan.json").write_bytes(good)
                if mutation == "request":
                    (self.dir / "r.json").write_bytes(req)
                self.refused("PLAN_SEAL_INVALIDATED")
        self.build()
        real = modops.sha256_file
        with mock.patch.object(modops, "sha256_file", lambda p: "f" * 64 if Path(p).name == "modops.py" else real(p)):
            _, text = self.refused("INSTALL_PLAN_STALE")
        self.assertIn("another planner build", text)
        for raw in (b'{"schema": "modops.new-modlist-plan.v1", "target": {"inspected": false}}', b"[",
                    b'{"schema": "modops.new-modlist-plan.v1", "target": {"inspected": true}, "install_order": 5}',
                    b'{"schema": "modops.new-modlist-plan.v1", "target": {"inspected": true}, "install_order": ["a"], '
                    b'"install_inputs": [{"id": "a", "name": "../x"}]}'):
            with self.subTest(raw=raw):
                self.build()
                (self.dir / "plan.json").write_bytes(raw)
                _, text = self.refused("PLAN_SEAL_PROJECTION_MISMATCH")
                self.assertNotIn("Traceback", text)

    def test_synthetic_catalogue_is_checked_but_never_installed(self):
        self.build()
        cat = json.loads((self.dir / "c.json").read_bytes())
        cat["catalogue"].update(qualification="synthetic", evidence=[])
        (self.dir / "c.json").write_bytes(json.dumps(cat, indent=1).encode())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run(["plan-new-modlist", "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                 "--hardware", str(self.dir / "h.json"), "--out", str(self.dir / "plan.json"), "--target-mo2", str(self.mo2)])
        self.refused("PLAN_SEAL_PROJECTION_MISMATCH")

    def test_sealed_synthetic_catalogue_preserves_install_refusal(self):
        self.build(qualification="synthetic", acquire=False)
        self.refused("INSTALL_CATALOGUE_SYNTHETIC")

    def test_install_requires_current_seal_without_report_or_target_writes(self):
        for mutation, expected in (
                ("missing", "PLAN_SEAL_REQUIRED"), ("stale", "PLAN_SEAL_STALE"),
                ("invalidated", "PLAN_SEAL_INVALIDATED"), ("proposal", "PLAN_SEAL_INVALID"),
                ("manual", "PLAN_SEAL_PROJECTION_MISMATCH")):
            with self.subTest(mutation=mutation):
                self.build(acquire=False)
                if mutation == "missing":
                    self.seal.argv = []
                elif mutation == "stale":
                    self.seal.argv[-1] = "f" * 64
                elif mutation == "invalidated":
                    self.seal.current.invalidate()
                elif mutation == "proposal":
                    path = self.seal.root / "proposal.json"
                    proposal = json.loads(path.read_bytes())
                    proposal["status"] = "UNKNOWN"
                    path.write_bytes(json.dumps(proposal).encode())
                else:
                    plan = json.loads((self.dir / "plan.json").read_bytes())
                    plan["acquisition"][0]["retrieval"] = {"route": "manual"}
                    (self.dir / "plan.json").write_bytes(json.dumps(plan).encode())
                self.refused(expected)
                self.assertFalse((self.dir / "acq.json").exists())

    def test_internal_install_cannot_reuse_a_cached_context_without_a_seal(self):
        from types import SimpleNamespace
        self.build(acquire=False)
        before, protected = self.target_tree(), self.protected()
        writer = mock.Mock(side_effect=AssertionError("unsealed report write"))
        args = SimpleNamespace(target_mo2=str(self.mo2), automated_install_context={"cached": True},
                               _install_destinations_checked=True, write_report=writer)
        with self.assertRaises(modops.ModopsError) as raised:
            modops.ni_command(args)
        self.assertEqual(raised.exception.code, "PLAN_SEAL_REQUIRED")
        self.assertIsNone(args.write_report)
        writer.assert_not_called()
        self.assert_untouched(before, protected)

    def test_tampered_or_linked_cache_archives_are_refused(self):
        self.build()
        item = next(i for i in json.loads((self.dir / "acq.json").read_bytes())["items"] if i["id"] == "ex.lib")
        path = self.dir / "cache" / item["path"]
        good = path.read_bytes()
        path.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
        self.refused("INSTALL_ARCHIVE_MISMATCH")
        path.write_bytes(good)
        os.link(path, self.dir / "alias.zip")
        self.refused("INSTALL_ARCHIVE_UNSAFE")
        (self.dir / "alias.zip").unlink()
        marker = (self.dir / "cache" / modops.ACQ_CACHE_MARKER)
        marker.write_bytes(b"{}")
        self.refused("INSTALL_ARCHIVE_UNSAFE")
        marker.write_bytes(modops.ACQ_CACHE_ID)
        self.assertEqual(self.install(execute=False)[0], 0)

    def test_report_aliases_and_path_spellings_are_refused_before_any_write(self):
        self.build()
        (self.dir / "ev" / "owner.txt").write_bytes(b"owner file")
        os.link(self.dir / "ev" / "owner.txt", self.dir / "ev" / "linked.json")
        cases = [(str(self.dir / "acq.json"), "INSTALL_OUTPUT_UNSAFE"), (str(self.dir / "plan.json"), "INSTALL_OUTPUT_UNSAFE"),
                 (str(self.dir / "r.json"), "INSTALL_OUTPUT_UNSAFE"), (str(self.dir / "ev" / "linked.json"), "INSTALL_OUTPUT_UNSAFE"),
                 (str(self.dir / "cache" / "report.json"), "INSTALL_OUTPUT"), (str(self.dir / "cache" / "archives" / "r.json"), "INSTALL_OUTPUT"),
                 (str(self.mo2 / "profiles" / "QA" / "r.json"), "INSTALL_OUTPUT_IN_TARGET"),
                 (str(self.dir / "Game" / "Data" / "r.json"), "INSTALL_OUTPUT_IN_TARGET"),
                 ("\\\\?\\" + str(self.dir / "ev" / "r.json"), "PLAN_PATH_UNSUPPORTED"),
                 (str(self.dir / "ev" / "r.json:stream"), "PLAN_PATH_UNSUPPORTED"),
                 (str(self.dir / "ev" / "r.json."), "PLAN_PATH_UNSUPPORTED"),
                 (str(self.dir / "downloads" / "ex.lib-1.0.0.zip"), "INSTALL_OUTPUT_UNSAFE")]  # not a .json report
        other = self.dir / "other-mo2"
        make_mo2(other)  # an MO2 instance the run does not name: inferred from its mods and profiles folders
        cases.append((str(other / "MO2" / "r.json"), "INSTALL_OUTPUT_IN_TARGET"))
        whole = tree(self.dir)
        for report, expect in cases:
            with self.subTest(report=report):
                argv = ["--report", report, "install-new-modlist", "--manifest", str(self.dir / "acq.json"), "--plan",
                        str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                        "--hardware", str(self.dir / "h.json"), "--target-mo2", str(self.mo2), "--trial", "Trial A", "--execute", *self.seal.argv]
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = run(argv)
                self.assertEqual(code, 1, err.getvalue())
                self.assertTrue(err.getvalue().strip(), report)
                self.assertEqual(tree(self.dir), whole)  # nothing written anywhere, the refused report included

    def test_uninspectable_report_ancestor_markers_refuse_without_writes(self):
        self.build()
        original_plan = (self.dir / "plan.json").read_bytes()
        real_stat, real_lstat = os.stat, os.lstat
        def key(path):
            return os.path.normcase(os.path.normpath(os.fspath(path).removeprefix("\\\\?\\")))
        for marker_name in ("SkyrimSE.exe", "ModOrganizer.ini", modops.ACQ_CACHE_MARKER, "mods", "profiles"):
            root = self.dir / ("unknown-" + marker_name.replace(".", "-"))
            (root / "Data").mkdir(parents=True)
            marker = root / marker_name
            if marker_name in ("mods", "profiles"):
                (root / "mods").mkdir()
                (root / "profiles").mkdir()
            else:
                marker.write_bytes(b"synthetic marker")
            rp = root / "Data" / "owner.json"
            rp.write_bytes(b'{"owner": true}')
            denied = key(marker)
            def stat_probe(original):
                def checked(path, *a, **kw):
                    if key(path) == denied:
                        raise PermissionError(13, "synthetic inspection refusal")
                    return original(path, *a, **kw)
                return checked
            for malformed in (False, True):
                with self.subTest(marker=marker_name, malformed=malformed):
                    (self.dir / "plan.json").write_bytes(b"{" if malformed else original_plan)
                    before = tree(self.dir)
                    argv = ["--report", str(rp), "install-new-modlist", "--manifest", str(self.dir / "acq.json"),
                            "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
                            "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"),
                            "--target-mo2", str(self.mo2), "--trial", "Trial A", *self.seal.argv]  # check mode must not clobber either
                    err = io.StringIO()
                    with mock.patch.object(os, "lstat", stat_probe(real_lstat)), mock.patch.object(os, "stat", stat_probe(real_stat)), \
                            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                        code = run(argv)
                    self.assertEqual(code, 1, err.getvalue())
                    self.assertIn("ancestry cannot be inspected", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    self.assertEqual(tree(self.dir), before)
                    self.assertEqual(rp.read_bytes(), b'{"owner": true}')
            (self.dir / "plan.json").write_bytes(original_plan)

    def test_report_keeps_logical_instance_ancestry_after_resolution(self):
        self.build()
        other = make_mo2(self.dir / "other-instance")
        rp = other / "mods" / "redirect" / "owner.json"
        rp.parent.mkdir()
        rp.write_bytes(b'{"owner": true}')
        outside = self.dir / "outside" / "owner.json"
        outside.parent.mkdir()
        outside.write_bytes(b'{"outside_owner": true}')
        original_resolve = Path.resolve
        def resolve(path, *a, **kw):
            # Model an outward junction without creating a privileged link. Both logical and resolved ancestry matter.
            return outside if path == rp else original_resolve(path, *a, **kw)
        before = tree(self.dir)
        argv = ["--report", str(rp), "install-new-modlist", "--manifest", str(self.dir / "acq.json"),
                "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
                "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"),
                "--target-mo2", str(self.mo2), "--trial", "Trial A", *self.seal.argv]
        err = io.StringIO()
        with mock.patch.object(Path, "resolve", resolve), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(argv)
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn("MO2 instance", err.getvalue())
        self.assertEqual(tree(self.dir), before)

    def test_malformed_arguments_are_stable_refusals(self):
        self.build()
        for extra, trial in ((("--max-ratio", "0"), "Trial A"), ((), "../escape"), ((), "CON"), ((), "x" * 41), ((), "Trial.")):
            with self.subTest(extra=extra, trial=trial):
                before = self.target_tree()
                code, rep, text = self.install(*extra, trial=trial)
                self.assertEqual(code, 1, text)
                self.assertNotIn("Traceback", text)
                self.assertEqual(self.target_tree(), before)

    def test_lock_and_running_tools_refuse_before_any_change(self):
        self.build()
        state = self.mo2 / "modops" / "new-installs"
        state.mkdir(parents=True)
        (state / modops.NI_LOCK).write_bytes(b"held by another run")
        self.refused("INSTALL_LOCKED")
        self.assertEqual((state / modops.NI_LOCK).read_bytes(), b"held by another run")
        (state / modops.NI_LOCK).unlink()
        with fake_tasklist('"ModOrganizer.exe","1","Console","1","10 K"\r\n'):
            self.refused("TOOLS_RUNNING")


    def test_malformed_plan_identifier_types_are_stable_refusals(self):
        """Invalid identifiers are refused before dictionary use, in both execution modes."""
        head = '{"schema": "modops.new-modlist-plan.v1", "target": {"inspected": true}, '
        for body in ('"install_order": ["X"], "install_inputs": [{"id": [], "name": "X"}]}',
                     '"install_order": [{}], "install_inputs": [{"id": "a", "name": "A"}]}',
                     '"install_order": [["a"]], "install_inputs": [{"id": "a", "name": "A"}]}',
                     '"install_order": [1], "install_inputs": [{"id": "a", "name": "A"}]}',
                     '"install_order": ["a"], "install_inputs": [{"id": {"k": 1}, "name": "A"}]}',
                     '"install_order": ["a"], "install_inputs": [{"id": "a", "name": ["A"]}]}',
                     '"install_order": ["a"], "install_inputs": ["a"]}',
                     '"install_order": ["a"], "install_inputs": {"a": "A"}}'):
            for execute in (True, False):
                with self.subTest(body=body, execute=execute):
                    self.build()
                    good = (self.dir / "plan.json").read_bytes()
                    (self.dir / "plan.json").write_bytes((head + body).encode())
                    _, text = self.refused("PLAN_SEAL_PROJECTION_MISMATCH", execute=execute)
                    self.assertNotIn("Traceback", text)
                    (self.dir / "plan.json").write_bytes(good)
                    self.refused("PLAN_SEAL_INVALIDATED", execute=execute)


class ArchiveSafetyTests(Fixture):
    def failing_ui(self, files=None, raw=None, finding="INSTALL_ARCHIVE_UNSAFE", overrides=None, extra=(), encrypted=()):
        """Build the plan with a hostile or wrong ex.ui archive and require a refusal before anything is published."""
        if raw is not None:
            path = make_zip(self.dir / "downloads" / "ex.ui-1.0.0.zip", {}, raw, encrypted)
            self.archives["ex.ui"] = ("ex.ui-1.0.0.zip", path.read_bytes())
        elif files is not None:
            self.archives["ex.ui"] = ("ex.ui-1.0.0.zip", files)
        self.build(overrides=overrides)
        before, prot = self.target_tree(), self.protected()
        code, rep, text = self.install(*extra)
        self.assertEqual(code, 1, text)
        self.assertIn(finding, self.codes(rep), text)
        folders, profile = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertFalse((self.mo2 / "profiles" / profile).exists())
        self.assertEqual(self.protected(), prot)
        attempts = [p for p in (self.mo2 / "modops" / "new-installs" / self.install_id()).iterdir() if p.is_dir()]
        self.assertEqual([sorted(q.name for q in a.iterdir()) for a in attempts], [["journal.jsonl", "prestate.json"]])
        events = [json.loads(l) for l in (attempts[0] / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((events[-1]["event"], events[-1]["code"]), ("ROLLED_BACK", finding))
        return before, rep

    def test_path_attacks_are_refused(self):
        base = ui_files()
        for name in ("../evil.txt", "UI Mod/../../evil.txt", "/abs.txt", "C:/drive.txt", "UI Mod/a:stream", "UI Mod/con.txt",
                     "UI Mod/CONOUT$", "UI Mod/trail. ", "UI Mod/trail.", "UI Mod/core/UI.ESP", "UI Mod/core/UI.esp/child",
                     "UI Mod/core/TEXTUR~1/x.dds", "UI Mod/core/x\x01.txt"):
            with self.subTest(name=name):
                self.setUp()
                self.failing_ui(files=base | {name: b"x"})

    def test_link_encrypted_and_bomb_entries_are_refused(self):
        link = zipfile.ZipInfo("UI Mod/core/link.esp")
        link.external_attr = (0o120777 << 16)
        enc = zipfile.ZipInfo("UI Mod/core/secret.txt")
        for raw in ([(link, "target")], [(enc, "x")]):
            with self.subTest(raw=raw[0][0].filename):
                self.setUp()
                self.failing_ui(raw=[(zipfile.ZipInfo(n), d) for n, d in ui_files().items()] + raw,
                                encrypted=("UI Mod/core/secret.txt",))
        self.setUp()
        self.failing_ui(files=ui_files(extra={"UI Mod/zeros.bin": b"\0" * (4 << 20)}), finding="INSTALL_ARCHIVE_LIMIT",
                        extra=("--max-ratio", "50"))
        self.setUp()
        self.failing_ui(files=ui_files(extra={f"UI Mod/many/{i}.txt": b"" for i in range(40)}), finding="INSTALL_ARCHIVE_LIMIT",
                        extra=("--max-files", "20"))
        self.setUp()
        self.failing_ui(files=ui_files(extra={"UI Mod/big.bin": quiet_noise(3 << 20)}), finding="INSTALL_ARCHIVE_LIMIT",
                        extra=("--max-extract-mib", "2"))

    def test_big_member_filler_is_deterministic_and_leaves_no_stray_zip_signature(self):
        """F-2b-2: the filler of the two size-limit tests is the same bytes every run, has no PK pair, stays incompressible (so
        the ratio limit cannot be what those tests hit) and leaves make_zip only the real central-directory headers to find."""
        for size in (3 << 20, 256 << 10, 4096):
            data = quiet_noise(size)
            self.assertEqual(len(data), size)
            self.assertEqual(data, quiet_noise(size))
            self.assertNotIn(b"PK", data)
        self.assertGreater(len(zlib.compress(quiet_noise(3 << 20), 6)), (3 << 20) * 99 // 100)
        for files in (ui_files(extra={"UI Mod/big.bin": quiet_noise(3 << 20)}), self.explosion_files()):
            raw = make_zip(self.dir / "noise.zip", files).read_bytes()
            self.assertEqual(raw.count(b"PK\x01\x02"), len(files))

    @staticmethod
    def fake_directory_header(name: bytes) -> bytes:
        """46 bytes of a central-directory file header followed by `name`: what the old whole-file scan took for a real entry."""
        return struct.pack("<4s6H3I5HII", b"PK\x01\x02", 20, 20, 0, 0, 0, 0, 0, 5, 5, len(name), 0, 0, 0, 0, 0, 0) + name

    def test_make_zip_never_scans_member_data_for_a_directory_header(self):
        """F-2b-2, repair 1: a stored member embedding directory-header signatures (one with the name of the entry to flag, one with a
        name that is not even UTF-8) used to break the scan in make_zip (an exception, or the flag set inside the member's bytes). The
        directory is now found through the end record, so the archive opens, the member comes back byte for byte and only the named
        entry carries the flag."""
        secret = "UI Mod/core/secret.txt"
        files = ui_files(extra={secret: b"plain"})
        payload = b"head" + self.fake_directory_header(secret.encode()) + b"mid" + self.fake_directory_header(b"\xff\xfe\xfd") + b"tail"
        member = zipfile.ZipInfo("UI Mod/core/stored.bin")  # a ZipInfo is stored as it is: the signatures are in the archive verbatim
        path = make_zip(self.dir / "pin.zip", files, raw=[(member, payload)], encrypted=(secret,))
        self.assertEqual(path.read_bytes().count(b"PK\x01\x02"), len(files) + 1 + 2, "the two fake headers really are in the archive")
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), list(files) + ["UI Mod/core/stored.bin"])
            self.assertEqual({i.filename for i in z.infolist() if i.flag_bits & 0x1}, {secret})
            self.assertEqual(z.read("UI Mod/core/stored.bin"), payload, "the member's bytes are untouched")

    def test_make_zip_refuses_an_archive_it_does_not_expect_instead_of_guessing(self):
        """The walk must account for exactly the recorded entries and end at the end record; a commented or zip64 archive is refused."""
        path = make_zip(self.dir / "good.zip", ui_files())
        good = path.read_bytes()
        end = len(good) - 22
        entries = len(ui_files())
        self.assertEqual(flag_encrypted(bytearray(good), ()), list(ui_files()), "control: the unmodified archive is walked completely")
        with zipfile.ZipFile(self.dir / "commented.zip", "w") as z:
            z.writestr("a.txt", b"a")
            z.comment = b"a comment"
        patched = {name: bytearray(good) for name in ("zip64", "more", "fewer", "length")}
        struct.pack_into("<I", patched["zip64"], end + 16, 0xFFFFFFFF)  # the directory offset field says 'see the zip64 record'
        struct.pack_into("<HH", patched["more"], end + 8, entries + 1, entries + 1)
        struct.pack_into("<HH", patched["fewer"], end + 8, entries - 1, entries - 1)
        first = struct.unpack_from("<I", good, end + 16)[0]
        struct.pack_into("<H", patched["length"], first + 28, struct.unpack_from("<H", good, first + 28)[0] + 1)  # a name length that lies
        for label, data, message in (("a comment", bytearray((self.dir / "commented.zip").read_bytes()), "end-of-central-directory"),
                                     ("zip64", patched["zip64"], "zip64"), ("more entries than headers", patched["more"], "no central-directory header"),
                                     ("fewer entries than headers", patched["fewer"], "ended at"), ("a lying name length", patched["length"], "no central-directory header")):
            with self.subTest(label):
                with self.assertRaises(AssertionError) as caught:
                    flag_encrypted(data, ())
                self.assertIn(message, str(caught.exception))
        unchanged = bytearray(good)  # a name that is not an entry flags nothing (the link case of the bomb test passes the other case's name)
        flag_encrypted(unchanged, ("UI Mod/not-there.txt",))
        self.assertEqual(bytes(unchanged), good)

    def test_fomod_answers_must_be_explicit_and_complete(self):
        cases = [
            ({"choose": ["Main / Style / Dark"]}, None, "INSTALL_FOMOD_CHOICE_MISSING"),
            ({"choose": ["Main / Style / Dark", "Main / Style / Light", "Main / Extras / (none)"]}, None, "INSTALL_FOMOD_CHOICE_INVALID"),
            ({"choose": ["Main / Style / Purple", "Main / Extras / (none)"]}, None, "INSTALL_FOMOD_CHOICE_STALE"),
            ({"choose": ["Main / Style / (none)", "Main / Extras / (none)"]}, None, "INSTALL_FOMOD_CHOICE_INVALID"),
            ({"choose": UI_ANSWERS + ["Other / Group / X"]}, None, "INSTALL_FOMOD_CHOICE_STALE"),
            (None, fomod_xml([UI_GROUPS[0], ("Main", "Extras", "SelectAny", [("Icons", ['<file source="extras/icons.swf" '
                             'destination="interface/icons.swf"/>'], "Required")])]), "INSTALL_FOMOD_CHOICE_INVALID"),
            (None, fomod_xml(UI_GROUPS, extra='<moduleDependencies operator="And"><fileDependency file="Other.esp" state="Active"/>'
                             '</moduleDependencies>'), "INSTALL_FOMOD_AMBIGUOUS"),
            (None, fomod_xml(UI_GROUPS + [("Aardvark", "G", "SelectAny", [("X", [], "Optional")])], steps_order="Ascending"),
             "INSTALL_FOMOD_UNMODELLED"),
            (None, fomod_xml([UI_GROUPS[0], ("Main", "Extras", "SelectAny", [("Icons", ['<file source="extras/icons.swf" '
                             'destination="interface/icons.swf" alwaysInstall="true"/>'], "Optional")])]), "INSTALL_FOMOD_UNMODELLED"),
            (None, b'<?xml version="1.0"?><!DOCTYPE config [<!ENTITY a "aaaa">]><config>&a;</config>', "INSTALL_FOMOD_INVALID"),
            ({"choose": UI_ANSWERS[:1] + ["Main / Extras / Icons", "Main / Extras / Glyphs"]},
             fomod_xml([UI_GROUPS[0], ("Main", "Extras", "SelectAny", [
                 ("Icons", [], "Optional", '<conditionFlags><flag name="look">a</flag></conditionFlags>'),
                 ("Glyphs", [], "Optional", '<conditionFlags><flag name="look">b</flag></conditionFlags>')])]),
             "INSTALL_FOMOD_UNMODELLED"),
            (None, fomod_xml([("Main", "Style", "SelectExactlyOne", [("Dark", ['<folder source="dark" destination="../x"/>'],
                                                                       "Optional")])] + UI_GROUPS[1:]), "INSTALL_ARCHIVE_UNSAFE"),
        ]
        for install, xml, finding in cases:
            with self.subTest(finding=finding, install=install):
                self.setUp()
                over = {"ex.ui": {"install": {"fomod": "answers", **install}}} if install else None
                self.failing_ui(files=ui_files(xml) if xml else None, overrides=over, finding=finding)

    def test_fomod_metadata_must_match_the_plan(self):
        self.failing_ui(overrides={"ex.ui": {"install": {"fomod": "none", "choose": []}}}, finding="INSTALL_FOMOD_MISMATCH")
        self.setUp()
        plain = {"UI.esp": tes4(["Lib.esm"]), "interface/menu.swf": b"m"}
        self.failing_ui(files=plain, finding="INSTALL_FOMOD_MISMATCH")

    def test_two_data_roots_are_ambiguous_not_guessed(self):
        self.failing_ui(files={"A/UI.esp": tes4(["Lib.esm"]), "B/interface/x.swf": b"x"}, finding="INSTALL_LAYOUT_AMBIGUOUS",
                        overrides={"ex.ui": {"install": {"fomod": "none", "choose": []}}})

    def test_missing_undeclared_cyclic_or_misordered_masters_fail_closed(self):
        none = {"install": {"fomod": "none", "choose": []}}
        cases = [({"UI.esp": tes4(["Absent.esm"])}, none, "INSTALL_MISSING_MASTER"),
                 ({"UI.esp": tes4(["Lib.esm"])}, none | {"dependencies": []}, "INSTALL_MASTER_UNDECLARED"),
                 ({"UI.esp": tes4(["UI2.esp"]), "UI2.esp": tes4(["UI.esp"])}, none | {"resources": "x"}, "INSTALL_MASTER_CYCLE"),
                 ({"UI.esm": tes4(["UI2.esp"], flags=1), "UI2.esp": tes4()}, none | {"resources": "x"}, "INSTALL_MASTER_ORDER"),
                 ({"UI.esp": b"TES4\xff\xff"}, none, "INSTALL_PLUGIN_MALFORMED"),
                 ({"UI.esp": tes4(["Lib.esm"]), "UI2.esp": tes4()}, none, "INSTALL_PLUGIN_COUNT"),
                 ({"UI.esp": tes4(["Lib.esm"]), "SKSE/Plugins/Old.dll": skse_dll("REJECT", "Old")}, none, "INSTALL_SKSE_REJECT"),
                 ({"UI.esp": tes4(["Lib.esm"]), "SKSE/Plugins/New.dll": skse_dll("LOADS", "New")}, none, "INSTALL_SKSE_MISMATCH")]
        for files, over, finding in cases:
            with self.subTest(finding=finding):
                self.setUp()
                if over.get("resources") == "x":
                    over = {k: v for k, v in over.items() if k != "resources"}
                    over["resources"] = cand("ex.ui", ["interface"], res={"full_plugins": 2})["resources"]
                self.failing_ui(files=files, overrides={"ex.ui": over}, finding=finding)


    def explosion_files(self, copies=24, size=256 << 10):
        """One small source file that the chosen Dark option maps to many destinations."""
        dark = ['<folder source="dark" destination="interface"/>'] + [
            f'<file source="extras/big.bin" destination="big/copy{i}.bin"/>' for i in range(copies)]
        xml = fomod_xml([("Main", "Style", "SelectExactlyOne", [("Dark", dark, "Optional"), UI_GROUPS[0][3][1]]), UI_GROUPS[1]])
        return ui_files(xml, extra={"UI Mod/extras/big.bin": quiet_noise(size)})

    def test_fomod_mapping_explosion_is_bounded_before_staging(self):
        """Review finding 5: the expanded installer mapping is bounded (bytes, files, free space) before anything is copied."""
        self.failing_ui(files=self.explosion_files(), finding="INSTALL_ARCHIVE_LIMIT", extra=("--max-extract-mib", "2"))
        self.setUp()
        self.failing_ui(files=self.explosion_files(), finding="INSTALL_ARCHIVE_LIMIT", extra=("--max-files", "20"))
        self.setUp()
        real = modops.shutil.disk_usage
        free = (4096 << 20) + (3 << 20)  # the default reserve plus 3 MiB: enough to unpack twice, not to stage 6 MiB

        def usage(path):
            return mock.Mock(free=free) if "new-installs" in str(path) else real(path)
        copies = []
        real_copy = modops.ni_copy

        def counting_copy(src, dest):
            copies.append(dest)
            return real_copy(src, dest)
        with mock.patch.object(modops.shutil, "disk_usage", usage), mock.patch.object(modops, "ni_copy", counting_copy):
            self.failing_ui(files=self.explosion_files(), finding="INSTALL_DISK_SPACE")
        self.assertFalse([c for c in copies if "big" in Path(c).parent.name], "no expanded copy before the bound is checked")
        # the same kind of mapping within the limits installs every destination
        self.setUp()
        self.archives["ex.ui"] = ("ex.ui-1.0.0.zip", self.explosion_files(copies=6, size=4096))
        self.build()
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        folders, _ = self.names()
        self.assertEqual(len(list((self.mo2 / "mods" / folders["ex.ui"] / "big").iterdir())), 6)

    def test_shipped_base_master_replacement_is_refused(self):
        """Review finding 6: a mod that ships a base game master is refused, never skipped and enabled."""
        self.archives["ex.lib"] = ("ex.lib-1.0.0.zip", LIB_FILES | {"Lib 1.0/Skyrim.esm": tes4(["Absent.esm"], flags=1)})
        self.failing_ui(finding="INSTALL_BASE_MASTER_OVERRIDE")  # the review's example, in the library archive
        self.setUp()
        self.failing_ui(files={"UI.esp": tes4(["Lib.esm"]), "update.ESM": tes4(flags=1)}, finding="INSTALL_BASE_MASTER_OVERRIDE",
                        overrides={"ex.ui": {"install": {"fomod": "none", "choose": []}}})

    def test_xml_schema_booleans_refuse_unmodelled_or_invalid_files(self):
        """Review finding 9: xs:boolean true or 1 (whitespace collapsed) refuses as unmodelled; other values are invalid."""
        def xml(attrs):
            return fomod_xml([UI_GROUPS[0], ("Main", "Extras", "SelectAny", [("Icons", [
                f'<file source="extras/icons.swf" destination="interface/icons.swf" {attrs}/>'], "Optional")])])
        for attrs, finding in (('alwaysInstall="1"', "INSTALL_FOMOD_UNMODELLED"),  # the review's example
                               ('installIfUsable="1"', "INSTALL_FOMOD_UNMODELLED"),
                               ('alwaysInstall=" true "', "INSTALL_FOMOD_UNMODELLED"),
                               ('alwaysInstall="yes"', "INSTALL_FOMOD_INVALID"),
                               ('alwaysInstall="True"', "INSTALL_FOMOD_INVALID"),
                               ('installIfUsable=""', "INSTALL_FOMOD_INVALID")):
            with self.subTest(attrs=attrs):
                self.setUp()
                self.failing_ui(files=ui_files(xml(attrs)), finding=finding)
        for attrs in ('alwaysInstall="0"', 'alwaysInstall="false" installIfUsable=" 0"'):
            with self.subTest(attrs=attrs):
                self.setUp()
                self.archives["ex.ui"] = ("ex.ui-1.0.0.zip", ui_files(xml(attrs)))
                self.build()
                code, rep, text = self.install()
                self.assertEqual(code, 0, text)
                folders, _ = self.names()
                self.assertFalse((self.mo2 / "mods" / folders["ex.ui"] / "interface" / "icons.swf").exists())


class TransactionTests(Fixture):
    def attempts(self):
        root = self.mo2 / "modops" / "new-installs" / self.install_id()
        return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []

    def events(self, attempt):
        return [json.loads(l) for l in (attempt / "journal.jsonl").read_text(encoding="utf-8").splitlines()]

    def assert_rolled_back(self, code, rep, finding, before, prot):
        self.assertEqual(code, 1)
        self.assertIn(finding, self.codes(rep))
        self.assertEqual(self.protected(), prot)
        folders, profile = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertFalse((self.mo2 / "profiles" / profile).exists())
        self.assertFalse((self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).exists())
        self.assertFalse((self.mo2 / "modops" / "new-installs" / self.install_id() / "receipt.json").exists())
        last = self.events(self.attempts()[-1])[-1]
        self.assertEqual((last["event"], last["code"]), ("ROLLED_BACK", finding))

    def test_injected_failures_before_during_and_after_publication_roll_back(self):
        real_rename, real_stage, real_write = modops.ni_rename, modops.ni_stage, modops.ni_write_new
        calls = {"n": 0}

        def stage_fails(*a, **k):
            if a[0]["id"] == "ex.ui":
                raise modops.ModopsError("INJECTED_STAGE", "injected")
            return real_stage(*a, **k)

        def rename_fails(src, dest):
            calls["n"] += 1
            if calls["n"] == 3:
                raise modops.ModopsError("INJECTED_PUBLISH", "injected")
            return real_rename(src, dest)

        def write_fails(path, data):
            raise modops.ModopsError("INJECTED_RECEIPT", "injected")
        for patch, finding in (((modops, "ni_stage", stage_fails), "INJECTED_STAGE"),
                               ((modops, "ni_rename", rename_fails), "INJECTED_PUBLISH"),
                               ((modops, "ni_write_new", write_fails), "INJECTED_RECEIPT")):
            with self.subTest(finding=finding):
                self.setUp()
                calls["n"] = 0
                self.build()
                before, prot = self.target_tree(), self.protected()
                with mock.patch.object(*patch):
                    code, rep, text = self.install()
                self.assert_rolled_back(code, rep, finding, before, prot)
                removed = rep["rollback"]["removed"]
                self.assertEqual(len(removed), {"INJECTED_STAGE": 0, "INJECTED_PUBLISH": 2, "INJECTED_RECEIPT": 4}[finding], text)
                # the failed attempt stays as evidence; a clean rerun then installs
                code, rep, text = self.install()
                self.assertEqual(code, 0, text)
                self.assertEqual(sorted(self.events(a)[-1]["event"] for a in self.attempts()), ["COMMITTED", "ROLLED_BACK"])
        self.assertIs(modops.ni_write_new, real_write)

    def test_interruption_right_after_a_move_is_still_taken_back(self):
        self.build()
        prot = self.protected()
        real = modops.ni_rename
        calls = {"n": 0}

        def moved_then_interrupted(src, dest):
            calls["n"] += 1
            real(src, dest)
            if calls["n"] == 2:
                raise KeyboardInterrupt  # after the second folder was moved into place, before it was recorded as published
        with mock.patch.object(modops, "ni_rename", moved_then_interrupted), self.assertRaises(KeyboardInterrupt), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            modops.main(["install-new-modlist", "--manifest", str(self.dir / "acq.json"), "--plan", str(self.dir / "plan.json"),
                         "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"), "--hardware",
                         str(self.dir / "h.json"), "--target-mo2", str(self.mo2), "--trial", "Trial A", "--execute", *self.seal.argv])
        folders, _ = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertEqual(self.protected(), prot)
        last = self.events(self.attempts()[0])[-1]
        self.assertEqual((last["event"], len(last["removed"])), ("ROLLED_BACK", 2))

    def test_interruption_during_publication_rolls_back_and_reraises(self):
        self.build()
        before, prot = self.target_tree(), self.protected()
        real = modops.ni_rename
        calls = {"n": 0}

        def interrupted(src, dest):
            calls["n"] += 1
            if calls["n"] == 2:
                raise KeyboardInterrupt
            return real(src, dest)
        with mock.patch.object(modops, "ni_rename", interrupted), self.assertRaises(KeyboardInterrupt), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            modops.main(["--report", str(self.dir / "ev" / "report.json"), "install-new-modlist", "--manifest",
                         str(self.dir / "acq.json"), "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
                         "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"), "--target-mo2",
                         str(self.mo2), "--trial", "Trial A", "--execute", *self.seal.argv])
        rep = json.loads((self.dir / "ev" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("INTERRUPTED", self.codes(rep))
        folders, profile = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertEqual(self.protected(), prot)
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLED_BACK")

    def test_concurrent_change_elsewhere_stops_publication_and_is_kept(self):
        self.build()
        real = modops.ni_stage

        def stage_while_owner_plays(*a, **k):
            (self.mo2 / "profiles" / "Formal" / "saves" / "new.ess").write_bytes(b"written meanwhile")
            return real(*a, **k)
        with mock.patch.object(modops, "ni_stage", stage_while_owner_plays):
            code, rep, text = self.install()
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_TARGET_CHANGED", self.codes(rep))
        self.assertEqual((self.mo2 / "profiles" / "Formal" / "saves" / "new.ess").read_bytes(), b"written meanwhile")
        folders, profile = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertFalse((self.mo2 / "profiles" / profile).exists())

    def test_a_published_folder_changed_before_rollback_stays_in_place(self):
        self.build()
        folders, _ = self.names()
        ui = self.mo2 / "mods" / folders["ex.ui"]

        def receipt_fails(path, data):
            (ui / "owner-note.txt").write_bytes(b"written into the new folder meanwhile")
            raise modops.ModopsError("INJECTED_RECEIPT", "injected")
        with mock.patch.object(modops, "ni_write_new", receipt_fails):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertEqual((ui / "owner-note.txt").read_bytes(), b"written into the new folder meanwhile")  # in place, not moved
        self.assertEqual((ui / "interface" / "menu.swf").read_bytes(), b"dark menu")
        self.assertEqual([f for f in folders.values() if (self.mo2 / "mods" / f).exists()], [folders["ex.ui"]])
        self.assertEqual(len(rep["rollback"]["removed"]), 3)
        self.assertTrue(any(folders["ex.ui"] in k for k in rep["rollback"]["kept"]))

    def test_rollback_failure_keeps_data_and_is_rollback_failed(self):
        self.build()
        prot = self.protected()
        real = modops.ni_rename
        calls = {"n": 0}

        def rename(src, dest):
            calls["n"] += 1
            if calls["n"] == 3:
                raise modops.ModopsError("INJECTED_PUBLISH", "injected")
            if calls["n"] > 3:  # taking back cannot move anything out
                raise OSError(13, "locked")
            return real(src, dest)
        with mock.patch.object(modops, "ni_rename", rename):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn("INSTALL_ROLLBACK_FAILED", self.codes(rep))
        folders, _ = self.names()
        present = [f for f in folders.values() if (self.mo2 / "mods" / f).exists()]
        self.assertEqual(len(present), 2)  # kept, not deleted
        self.assertEqual(self.protected(), prot)
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLBACK_FAILED")
        # the next run proves the leftovers are exactly that attempt's bytes, takes them back and installs
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_RECOVERED", self.codes(rep))

    def hard_kill_after_first_publication(self):
        """A process killed right after publishing its first folder: no rollback, no terminal event, the lock left."""
        real = modops.ni_rename
        calls = {"n": 0}

        class Killed(BaseException):
            pass

        def rename(src, dest):
            calls["n"] += 1
            if calls["n"] == 2:
                raise Killed
            return real(src, dest)
        with mock.patch.object(modops, "ni_rename", rename), mock.patch.object(modops, "ni_after_failure", lambda *a: None), \
                mock.patch.object(modops, "ni_unlock", lambda *a: None), self.assertRaises(Killed), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            modops.main(["install-new-modlist", "--manifest", str(self.dir / "acq.json"), "--plan", str(self.dir / "plan.json"),
                         "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"), "--hardware",
                         str(self.dir / "h.json"), "--target-mo2", str(self.mo2), "--trial", "Trial A", "--execute", *self.seal.argv])

    def test_hard_kill_is_recovered_only_from_proven_own_bytes(self):
        self.build()
        prot = self.protected()
        self.hard_kill_after_first_publication()
        folders, profile = self.names()
        orphan = self.mo2 / "mods" / folders["ex.dll"]
        self.assertTrue(orphan.is_dir())
        old = self.attempts()[0]
        old_journal = (old / "journal.jsonl").read_bytes()
        # the lock of the killed run stays until a person removes it
        before = self.target_tree()
        code, rep, _ = self.install()
        self.assertEqual(code, 1)
        self.assertIn("INSTALL_LOCKED", self.codes(rep))
        self.assertEqual(self.target_tree(), before)
        code, rep, _ = self.install(execute=False)  # check mode names the held lock and changes nothing
        self.assertEqual(code, 0)
        self.assertIn("INSTALL_LOCK_PRESENT", self.codes(rep))
        self.assertEqual(self.target_tree(), before)
        (self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).unlink()
        # check mode names the pending recovery and changes nothing
        before = self.target_tree()
        code, rep, _ = self.install(execute=False)
        self.assertEqual(code, 0)
        self.assertIn("INSTALL_RECOVERY_PENDING", self.codes(rep))
        self.assertEqual(self.target_tree(), before)
        # an owner file added to the orphan, or a second name of one of its files, makes it unprovable: kept, nothing
        # changes, no new attempt
        dll = orphan / "SKSE" / "Plugins" / "Example.dll"
        for change, undo in ((lambda: (orphan / "owner.txt").write_bytes(b"mine"), lambda: (orphan / "owner.txt").unlink()),
                             (lambda: os.link(dll, self.dir / "elsewhere.dll"), lambda: (self.dir / "elsewhere.dll").unlink())):
            change()
            before = self.target_tree()
            code, rep, _ = self.install()
            self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"))
            self.assertIn("INSTALL_RECOVERY_UNSAFE", self.codes(rep))
            self.assertEqual(self.target_tree(), before)
            undo()
        # exactly its own bytes: taken back, then installed once; the killed attempt's journal is untouched evidence
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_RECOVERED", self.codes(rep))
        self.assertEqual((old / "journal.jsonl").read_bytes(), old_journal)
        new = next(a for a in self.attempts() if a != old)
        recovered = [e for e in self.events(new) if e["event"] == "RECOVERED"]
        self.assertEqual([(e["attempt"], e["journal_sha256"]) for e in recovered],
                         [(old.name, hashlib.sha256(old_journal).hexdigest())])
        self.assertEqual(sorted(p.name for p in (self.mo2 / "mods").iterdir()), sorted(["Existing Mod", *folders.values()]))
        self.assertEqual(self.protected(), prot)
        self.assertEqual(self.install()[0], 0)  # and the next run is the verified no-op

    def test_corrupt_journal_is_kept_and_stops(self):
        self.build()
        self.hard_kill_after_first_publication()
        (self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).unlink()
        journal = self.attempts()[0] / "journal.jsonl"
        lines = journal.read_bytes().split(b"\n")
        journal.write_bytes(b"\n".join(lines[:1] + [b"not a journal event"] + lines[1:]))
        before = self.target_tree()
        code, rep, _ = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"))
        self.assertIn("INSTALL_STATE_INVALID", self.codes(rep))
        self.assertEqual(self.target_tree(), before)


class ReviewRepairTests(Fixture):
    """Regressions for the transaction findings of the independent review of the first implementation, with its examples."""
    attempts = TransactionTests.attempts
    events = TransactionTests.events

    def argv(self, trial="Trial A", report=None):
        return (["--report", str(self.dir / report)] if report else []) + [
            "install-new-modlist", "--manifest", str(self.dir / "acq.json"), "--plan", str(self.dir / "plan.json"),
            "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"),
            "--target-mo2", str(self.mo2), "--trial", trial, "--execute", *self.seal.argv]

    def kill_at_rename(self, n, after_move=False, trial="Trial A"):
        """A process killed at its n-th folder move (right after it with after_move): no rollback, no terminal event. The
        lock it leaves is then removed, as a person would after checking."""
        real = modops.ni_rename
        calls = {"n": 0}

        class Killed(BaseException):
            pass

        def rename(src, dest):
            calls["n"] += 1
            if calls["n"] == n and not after_move:
                raise Killed
            real(src, dest)
            if calls["n"] == n:
                raise Killed
        with mock.patch.object(modops, "ni_rename", rename), mock.patch.object(modops, "ni_after_failure", lambda *a: None), \
                mock.patch.object(modops, "ni_unlock", lambda *a: None), self.assertRaises(Killed), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            modops.main(self.argv(trial))
        (self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).unlink()

    def receipt_path(self, trial="Trial A"):
        return self.mo2 / "modops" / "new-installs" / self.install_id(trial) / "receipt.json"

    # ------------------------------------------------------------ finding 1: an interrupted attempt's work folder
    def test_old_work_folder_with_unproven_contents_is_kept(self):
        """Review finding 1: recovery never deletes an interrupted attempt's work folder, whose identity and complete
        contents nothing records; an added owner file (the review's example) or a replaced folder stays byte for byte."""
        for variant in ("added file", "replaced folder"):
            with self.subTest(variant):
                self.setUp()
                self.build()
                self.kill_at_rename(2)
                old = self.attempts()[0]
                work = old / "work"
                self.assertTrue(work.is_dir())
                if variant == "added file":
                    (work / "owner.txt").write_bytes(b"owner bytes")
                else:
                    work.rename(old / "work-original")
                    work.mkdir()
                    (work / "other.bin").write_bytes(b"another folder's bytes")
                kept = tree(old)
                code, rep, text = self.install()
                self.assertEqual(code, 0, text)
                self.assertIn("INSTALL_RECOVERED", self.codes(rep))
                self.assertIn("INSTALL_WORK_KEPT", self.codes(rep))
                self.assertEqual(tree(old), kept)  # the whole old attempt, its work folder included, byte for byte
                self.assertEqual(self.install()[0], 0)

    # ------------------------------------------------------------ finding 2: the receipt-publication commit point
    def assert_committed_and_replayable(self, folders, profile):
        self.assertTrue(all((self.mo2 / "mods" / f).is_dir() for f in folders.values()))
        self.assertTrue((self.mo2 / "profiles" / profile).is_dir())
        self.assertTrue(self.receipt_path().is_file())
        events = [e["event"] for e in self.events(self.attempts()[0])]
        self.assertEqual(events[-1], "VERIFIED")
        self.assertNotIn("ROLLED_BACK", events)
        after = self.target_tree()
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        self.assertIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
        self.assertIn("INSTALL_COMMIT_UNRECORDED", self.codes(rep))
        self.assertEqual(self.target_tree(), after)

    def test_failure_after_the_commit_point_never_takes_the_install_back(self):
        """Review finding 2: COMMITTED cannot be recorded (the review's example) while receipt.json is COMPLETE: nothing is
        taken back, and the next run verifies the receipt through the journal's VERIFIED SHA256."""
        for exc in (OSError(28, "disk full"), modops.ModopsError("INJECTED_COMMITTED", "injected")):
            with self.subTest(exc=type(exc).__name__):
                self.setUp()
                self.build()
                prot = self.protected()
                real = modops._NiJournal.add

                def add(journal, event, **fields):
                    if event == "COMMITTED":
                        raise exc
                    return real(journal, event, **fields)
                with mock.patch.object(modops._NiJournal, "add", add):
                    code, rep, text = self.install()
                self.assertEqual((code, rep["status"]), (0, "PASS"), text)
                self.assertIn("INSTALL_COMMIT_UNRECORDED", self.codes(rep))
                self.assertEqual(rep["rollback"], {})
                self.assertEqual(self.protected(), prot)
                self.assert_committed_and_replayable(*self.names())

    def test_interrupt_or_kill_right_after_the_receipt_rename_keeps_the_install(self):
        """Review finding 2: an interruption immediately after receipt.json was renamed into place (before ni_write_new
        returned), and a hard kill there, both leave the committed install and its receipt; no rollback runs."""
        for kill in (False, True):
            with self.subTest(kill=kill):
                self.setUp()
                self.build()
                real = modops._acq_publish

                class Killed(BaseException):
                    pass
                stop = Killed if kill else KeyboardInterrupt

                def publish(part, final):
                    real(part, final)
                    if Path(final).name == "receipt.json":
                        raise stop
                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(modops, "_acq_publish", publish))
                    stack.enter_context(mock.patch.object(modops, "ni_after_failure",
                                                          side_effect=AssertionError("rollback after the commit point")))
                    if kill:
                        stack.enter_context(mock.patch.object(modops, "ni_unlock", lambda *a: None))
                    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                    with self.assertRaises(stop):
                        modops.main(self.argv(report="ev/report.json"))
                rep = json.loads((self.dir / "ev" / "report.json").read_text(encoding="utf-8"))
                (self.dir / "ev" / "report.json").unlink()
                self.assertIn("INSTALL_COMMIT_UNRECORDED", self.codes(rep))
                self.assertEqual(rep["rollback"], {})
                if kill:
                    (self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).unlink()
                self.assertFalse((self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).exists())
                self.assert_committed_and_replayable(*self.names())

    def test_a_receipt_that_is_not_this_attempts_keeps_everything(self):
        """Review finding 2: when receipt.json holds other bytes at the commit point, nothing is taken back
        (ROLLBACK_FAILED, exit 5), and the next run keeps it all as well."""
        self.build()
        real = modops.ni_write_new

        def other(path, data):
            real(path, b'{"other": "bytes"}\n')
            raise modops.ModopsError("INJECTED_OTHER_RECEIPT", "injected")
        with mock.patch.object(modops, "ni_write_new", other):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn("INSTALL_ROLLBACK_FAILED", self.codes(rep))
        self.assertEqual((rep["rollback"]["removed"], len(rep["rollback"]["kept"])), ([], 4))
        folders, profile = self.names()
        self.assertTrue(all((self.mo2 / "mods" / f).is_dir() for f in folders.values()))
        self.assertTrue((self.mo2 / "profiles" / profile).is_dir())
        self.assertEqual(self.receipt_path().read_bytes(), b'{"other": "bytes"}\n')
        before = self.target_tree()
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertEqual(self.target_tree(), before)

    # ------------------------------------------------------------ finding 3: unreadable published files
    def unreadable(self, folder):
        real = modops.sha256_file

        def sha(path):
            if folder in str(path) and "new-installs" not in str(path):
                raise PermissionError(13, "Access is denied")
            return real(path)
        return mock.patch.object(modops, "sha256_file", sha)

    def test_unreadable_published_file_is_unproven_ownership_and_rollback_failed(self):
        """Review finding 3 (its example): a published file that cannot be hashed makes that folder unproven. It is kept and
        recorded, the other publications are still checked and taken back, and the run ends ROLLBACK_FAILED (exit 5)."""
        self.build()
        prot = self.protected()
        folders, profile = self.names()
        lib = self.mo2 / "mods" / folders["ex.lib"]
        with self.unreadable(folders["ex.lib"]):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn("INSTALL_ROLLBACK_FAILED", self.codes(rep))
        self.assertNotIn("INSTALL_IO_FAILED", self.codes(rep))
        self.assertNotIn("Traceback", text)
        self.assertEqual(len(rep["rollback"]["removed"]), 3)  # the other three were checked and taken back
        self.assertEqual(len(rep["rollback"]["kept"]), 1)
        self.assertIn("cannot be read", rep["rollback"]["kept"][0])
        self.assertIn(f"mods/{folders['ex.lib']}", rep["rollback"]["kept"][0])
        self.assertEqual((lib / "Lib.esm").read_bytes(), LIB_ESM)  # kept in place
        self.assertEqual([f for f in folders.values() if (self.mo2 / "mods" / f).exists()], [folders["ex.lib"]])
        self.assertFalse((self.mo2 / "profiles" / profile).exists())
        self.assertEqual(self.protected(), prot)
        last = self.events(self.attempts()[0])[-1]
        self.assertEqual((last["event"], last["code"]), ("ROLLBACK_FAILED", "INSTALL_VERIFY_FAILED"))
        # still unreadable at recovery: kept, exit 5, nothing changed
        before = self.target_tree()
        with self.unreadable(folders["ex.lib"]):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn("INSTALL_RECOVERY_UNSAFE", self.codes(rep))
        self.assertEqual(self.target_tree(), before)
        # readable again and exactly the published bytes: recovered, then installed
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_RECOVERED", self.codes(rep))
        # an unreadable installed file at replay is drift: nothing is removed
        after = self.target_tree()
        with self.unreadable(folders["ex.ui"]):
            code, rep, text = self.install()
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_DRIFT", self.codes(rep))
        self.assertEqual(self.target_tree(), after)

    # ------------------------------------------------------------ finding 4: one basename in two namespaces
    def test_same_basename_for_a_mod_and_the_profile_keeps_distinct_records(self):
        """Review finding 4: --trial "Example ex.ui" (the review's example) gives the profile and the UI mod one basename;
        the receipt, the journal claims and recovery keep them apart by (kind, name)."""
        trial = "Example ex.ui"
        self.build(trial=trial)
        folders, profile = self.names(trial)
        self.assertEqual(profile, folders["ex.ui"])
        code, rep, text = self.install(trial=trial)
        self.assertEqual(code, 0, text)
        receipt = json.loads(self.receipt_path(trial).read_text(encoding="utf-8"))
        ui = next(m for m in receipt["mods"] if m["id"] == "ex.ui")
        self.assertEqual(ui["dir_id"], modops.ni_file_id(self.mo2 / "mods" / profile))
        self.assertEqual(receipt["profile"]["dir_id"], modops.ni_file_id(self.mo2 / "profiles" / profile))
        after = self.target_tree()
        code, rep, text = self.install(trial=trial)
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
        self.assertEqual(self.target_tree(), after)
        # killed right after the profile (the last folder) was moved: both same-named folders are claimed and taken back
        self.setUp()
        self.build(trial=trial)
        folders, profile = self.names(trial)  # this new instance's names
        self.kill_at_rename(4, after_move=True, trial=trial)
        self.assertTrue((self.mo2 / "mods" / profile).is_dir() and (self.mo2 / "profiles" / profile).is_dir())
        code, rep, text = self.install(execute=False, trial=trial)
        self.assertEqual(code, 0, text)
        pending = [f["subject"] for f in rep["findings"] if f["code"] == "INSTALL_RECOVERY_PENDING"]
        self.assertEqual(sorted(pending), sorted([*folders.values(), profile]))
        code, rep, text = self.install(trial=trial)
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_RECOVERED", self.codes(rep))
        state = self.receipt_path(trial).parent
        recovered = [e for a in sorted(p for p in state.iterdir() if p.is_dir()) for e in self.events(a) if e["event"] == "RECOVERED"]
        self.assertEqual(len(recovered), 1)
        self.assertIn(f"mods/{profile}", recovered[0]["removed"])
        self.assertIn(f"profiles/{profile}", recovered[0]["removed"])
        self.assertEqual(self.install(trial=trial)[0], 0)

    # ------------------------------------------------------------ finding 8: receipt semantics and digest
    def test_replay_refuses_semantically_tampered_receipts(self):
        """Review finding 8: a receipt whose plan-derived fields or false flags changed is refused (exit 5, kept), whether or
        not the journal's digests were forged to match; a journal that ends at VERIFIED is the safe pre-COMMITTED window."""
        self.build()
        self.assertEqual(self.install()[0], 0)
        path = self.receipt_path()
        good = path.read_bytes()
        journal = self.attempts()[0] / "journal.jsonl"
        good_journal = journal.read_bytes()
        sha = hashlib.sha256(good).hexdigest()

        def ui(r):
            return next(m for m in r["mods"] if m["id"] == "ex.ui")
        cases = [
            ("Light instead of Dark", lambda r: ui(r).update(choices=["Main / Style / Light", "Main / Extras / (none)"]), False,
             "INSTALL_RECEIPT_UNBOUND"),  # the review's example
            ("Light instead of Dark", lambda r: ui(r).update(choices=["Main / Style / Light", "Main / Extras / (none)"]), True,
             "INSTALL_RECEIPT_INVALID"),
            ("runtime_ready", lambda r: r.update(runtime_ready=True), False, "INSTALL_RECEIPT_INVALID"),  # the review's example
            ("accepted", lambda r: r.update(accepted=True), True, "INSTALL_RECEIPT_INVALID"),
            ("runtime_ready 0", lambda r: r.update(runtime_ready=0), True, "INSTALL_RECEIPT_INVALID"),
            ("dependencies", lambda r: ui(r).update(after=[]), True, "INSTALL_RECEIPT_INVALID"),
            ("plugin masters", lambda r: ui(r)["plugins"][0].update(masters=[]), True, "INSTALL_RECEIPT_INVALID"),
            ("load order", lambda r: r.update(load_order=r["load_order"][::-1]), True, "INSTALL_RECEIPT_INVALID"),
            ("gaps", lambda r: r.update(gaps=r["gaps"][1:]), True, "INSTALL_RECEIPT_INVALID"),
            ("trial", lambda r: r.update(trial="Trial B"), True, "INSTALL_RECEIPT_INVALID"),
            ("stage", lambda r: r.update(stage="runtime"), True, "INSTALL_STATE_INVALID")]
        for label, change, forge, finding in cases:
            with self.subTest(label, forge=forge):
                r = json.loads(good)
                change(r)
                data = modops.plan_json_bytes(r)
                path.write_bytes(data)
                if forge:  # the journal's VERIFIED and COMMITTED digests rewritten to the tampered receipt
                    journal.write_bytes(good_journal.replace(sha.encode(), hashlib.sha256(data).hexdigest().encode()))
                before = self.target_tree()
                try:
                    code, rep, text = self.install()
                    self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                    self.assertIn(finding, self.codes(rep))
                    self.assertNotIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
                    self.assertEqual(rep["outputs"], {})  # the tampered receipt's hash is never published as verified
                    self.assertEqual(self.target_tree(), before)
                finally:
                    path.write_bytes(good)
                    journal.write_bytes(good_journal)
        lines = good_journal.split(b"\n")
        verified = next(i for i, l in enumerate(lines) if b'"VERIFIED"' in l)
        committed = next(i for i, l in enumerate(lines) if b'"COMMITTED"' in l)
        zero = (sha.encode(), b"0" * 64)
        for label, raw in (("VERIFIED digest", b"\n".join(lines[:verified] + [lines[verified].replace(*zero)] + lines[verified + 1:])),
                           ("COMMITTED digest", b"\n".join(lines[:committed] + [lines[committed].replace(*zero)] + lines[committed + 1:])),
                           ("no VERIFIED", b"\n".join(lines[:verified] + lines[verified + 1:])),
                           ("rolled back after commit", good_journal + b'{"code": "X", "detail": "", "event": "ROLLED_BACK", '
                                                                      b'"removed": []}\n')):
            with self.subTest(label):
                journal.write_bytes(raw)
                before = self.target_tree()
                try:
                    code, rep, text = self.install()
                    self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                    self.assertIn("INSTALL_RECEIPT_UNBOUND", self.codes(rep))
                    self.assertEqual(self.target_tree(), before)
                finally:
                    journal.write_bytes(good_journal)
        # COMMITTED never recorded (the pre-COMMITTED window): the VERIFIED digest binds the receipt, a verified no-op
        journal.write_bytes(b"\n".join(lines[:committed] + lines[committed + 1:]))
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        self.assertIn("INSTALL_COMMIT_UNRECORDED", self.codes(rep))
        self.assertEqual(rep["outputs"], {str(path): sha})
        journal.write_bytes(good_journal)
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertNotIn("INSTALL_COMMIT_UNRECORDED", self.codes(rep))

    # ------------------------------------------------------------ finding 10: element types in the journal as well
    def test_malformed_journal_name_types_are_stable_refusals(self):
        """Review finding 10 (the same class of defect in the journal): a PUBLISH name of the wrong type is a kept, invalid
        journal, not a traceback."""
        self.build()
        self.kill_at_rename(2)
        journal = self.attempts()[0] / "journal.jsonl"
        good = journal.read_bytes()
        for name in (b"[]", b"{}", b"1"):
            with self.subTest(name=name):
                journal.write_bytes(good + b'{"dir_id": [1, 2], "event": "PUBLISH", "inventory": {"dirs": [], "files": {}}, '
                                    b'"kind": "mod", "name": ' + name + b"}\n")
                before = self.target_tree()
                code, rep, text = self.install()
                self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                self.assertIn("INSTALL_STATE_INVALID", self.codes(rep))
                self.assertNotIn("Traceback", text)
                self.assertEqual(self.target_tree(), before)
        journal.write_bytes(good)


class ResidualRepairTests(Fixture):
    """Regressions for the three residual findings of the independent review of the repair, with its examples."""
    attempts = TransactionTests.attempts
    events = TransactionTests.events
    argv = ReviewRepairTests.argv
    receipt_path = ReviewRepairTests.receipt_path

    def kill_after_receipt(self):
        """A process killed right after receipt.json was renamed into place: the journal ends at VERIFIED (the
        post-publication, pre-COMMITTED window). The lock it leaves is then removed, as a person would after checking."""
        real = modops._acq_publish

        class Killed(BaseException):
            pass

        def publish(part, final):
            real(part, final)
            if Path(final).name == "receipt.json":
                raise Killed
        with mock.patch.object(modops, "_acq_publish", publish), mock.patch.object(modops, "ni_unlock", lambda *a: None), \
                mock.patch.object(modops, "ni_after_failure", side_effect=AssertionError("rollback after the commit point")), \
                self.assertRaises(Killed), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            modops.main(self.argv())
        (self.mo2 / "modops" / "new-installs" / modops.NI_LOCK).unlink()
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "VERIFIED")

    def assert_refused_unchanged(self, finding, execute=True):
        before, prot = self.target_tree(), self.protected()
        code, rep, text = self.install(execute=execute)
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn(finding, self.codes(rep))
        self.assertNotIn("Traceback", text)
        self.assertNotIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))
        self.assertNotIn("INSTALL_RECOVERED", self.codes(rep))
        self.assertEqual(rep["outputs"], {})
        self.assertEqual(rep["rollback"], {})
        self.assertEqual(self.target_tree(), before)  # no recovery, no new attempt, no receipt: byte for byte
        self.assertEqual(self.protected(), prot)
        return rep

    # ------------------------------------------------------------ residual 1: a present receipt is never "no receipt"
    NON_OBJECTS = [("null", b"null\n"), ("false", b"false\n"), ("zero", b"0\n"), ("string", b'"COMPLETE"\n'),
                   ("empty list", b"[]\n"), ("list", b"[{}]\n"), ("empty object", b"{}\n")]

    def test_present_non_object_receipt_refuses_before_recovery_or_writes(self):
        """Residual finding 1 (its example): killed after the receipt was published and before COMMITTED, then receipt.json
        replaced with JSON null (and false, 0, a string, lists, an empty object). The run refuses before recovery or any
        target write (exit 5) and the target stays byte-identical, in check mode as well."""
        for label, raw in self.NON_OBJECTS:
            with self.subTest(label):
                self.setUp()
                self.build()
                self.kill_after_receipt()
                folders, profile = self.names()
                self.receipt_path().write_bytes(raw)
                self.assert_refused_unchanged("INSTALL_STATE_INVALID")
                self.assert_refused_unchanged("INSTALL_STATE_INVALID", execute=False)
                self.assertEqual(self.receipt_path().read_bytes(), raw)
                self.assertTrue(all((self.mo2 / "mods" / f).is_dir() for f in folders.values()))
                self.assertTrue((self.mo2 / "profiles" / profile).is_dir())
                self.assertEqual(len(self.attempts()), 1)

    def test_present_non_object_receipt_after_commit_is_state_invalid(self):
        """Residual finding 1: after a COMMITTED install, a receipt.json replaced with null or another non-object is a kept,
        invalid state (exit 5), not a destination this installation has no record of."""
        self.build()
        self.assertEqual(self.install()[0], 0)
        good = self.receipt_path().read_bytes()
        for label, raw in self.NON_OBJECTS[:5]:
            with self.subTest(label):
                self.receipt_path().write_bytes(raw)
                try:
                    self.assert_refused_unchanged("INSTALL_STATE_INVALID")
                finally:
                    self.receipt_path().write_bytes(good)
        self.assertEqual(self.install()[0], 0)

    def test_receipt_that_cannot_be_inspected_or_read_refuses_before_any_write(self):
        """Residual finding 1: inability to inspect (lstat) or read receipt.json is neither absence nor content. Both keep
        everything in the pre-COMMITTED window (exit 5); nothing is recovered or written."""
        real_lstat, real_read = os.lstat, Path.read_bytes

        def lstat(path, *a, **k):
            if os.path.basename(str(path)) == "receipt.json":
                raise PermissionError(13, "Access is denied")
            return real_lstat(path, *a, **k)

        def read_bytes(path):
            if path.name == "receipt.json":
                raise PermissionError(13, "Access is denied")
            return real_read(path)
        for label, patch in (("lstat", mock.patch.object(modops.os, "lstat", lstat)),
                             ("read", mock.patch.object(Path, "read_bytes", read_bytes))):
            with self.subTest(label):
                self.setUp()
                self.build()
                self.kill_after_receipt()
                before, prot = self.target_tree(), self.protected()
                with patch:
                    code, rep, text = self.install()
                self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                self.assertIn("INSTALL_STATE_INVALID", self.codes(rep))
                self.assertNotIn("INSTALL_RECOVERED", self.codes(rep))
                self.assertNotIn("Traceback", text)
                self.assertEqual(self.target_tree(), before)
                self.assertEqual(self.protected(), prot)

    # ------------------------------------------------------------ residual 2: a destination that cannot be inspected
    def uninspectable(self, folder, after_published=None):
        """os.lstat of mods/<folder> itself raises PermissionError (os.path.lexists() then says absent). With
        after_published, only once the journal recorded that folder as PUBLISHED."""
        real_lstat, real_add = os.lstat, modops._NiJournal.add
        state = {"on": after_published is None}

        def lstat(path, *a, **k):
            parts = str(path).replace("/", "\\").rstrip("\\").split("\\")
            if state["on"] and parts[-1] == folder and parts[-2] == "mods":
                raise PermissionError(13, "Access is denied")
            return real_lstat(path, *a, **k)

        def add(journal, event, **fields):
            real_add(journal, event, **fields)
            if event == "PUBLISHED" and fields.get("name") == after_published:
                state["on"] = True
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(modops.os, "lstat", lstat))
        stack.enter_context(mock.patch.object(modops._NiJournal, "add", add))
        return stack

    def test_published_destination_that_cannot_be_inspected_is_kept_and_rollback_failed(self):
        """Residual finding 2 (its example): a published folder whose lstat fails with PermissionError during
        post-publication verification is unproven ownership, never absent. It is kept and recorded, the other publications
        are still checked and taken back, and the run ends ROLLBACK_FAILED (exit 5), not ROLLED_BACK."""
        self.build()
        prot = self.protected()
        folders, profile = self.names()
        lib = self.mo2 / "mods" / folders["ex.lib"]
        with self.uninspectable(folders["ex.lib"], after_published=folders["ex.lib"]):
            code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
        self.assertIn("INSTALL_ROLLBACK_FAILED", self.codes(rep))
        self.assertNotIn("Traceback", text)
        self.assertEqual(len(rep["rollback"]["removed"]), 3)  # the other three were checked and taken back
        self.assertEqual(len(rep["rollback"]["kept"]), 1)
        self.assertIn(f"mods/{folders['ex.lib']}", rep["rollback"]["kept"][0])
        self.assertIn("cannot be inspected", rep["rollback"]["kept"][0])
        self.assertEqual((lib / "Lib.esm").read_bytes(), LIB_ESM)  # kept in place
        self.assertEqual([f for f in folders.values() if (self.mo2 / "mods" / f).exists()], [folders["ex.lib"]])
        self.assertFalse((self.mo2 / "profiles" / profile).exists())
        self.assertFalse(self.receipt_path().exists())
        self.assertEqual(self.protected(), prot)
        last = self.events(self.attempts()[0])[-1]
        self.assertEqual((last["event"], last["code"]), ("ROLLBACK_FAILED", "INSTALL_VERIFY_FAILED"))
        # still not inspectable at recovery: kept, exit 5, nothing changed (execute and check mode)
        for execute in (True, False):
            with self.subTest(execute=execute):
                before = self.target_tree()
                with self.uninspectable(folders["ex.lib"]):
                    code, rep, text = self.install(execute=execute)
                self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                self.assertIn("INSTALL_RECOVERY_UNSAFE", self.codes(rep))
                self.assertEqual(self.target_tree(), before)
        # inspectable again and exactly the published bytes: recovered, then installed
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_RECOVERED", self.codes(rep))

    def test_unowned_destination_that_cannot_be_inspected_refuses_before_any_write(self):
        """Residual finding 2 (adjacent decision): a computed destination this installation has no record of, whose lstat
        fails, is unknown ownership: refused before any write (exit 5), never read as absent."""
        self.build()
        folders, _ = self.names()
        foreign = self.mo2 / "mods" / folders["ex.lib"]
        foreign.mkdir()
        (foreign / "owner.txt").write_bytes(b"owner bytes")
        before, prot = self.target_tree(), self.protected()
        for execute in (True, False):
            with self.subTest(execute=execute):
                with self.uninspectable(folders["ex.lib"]):
                    code, rep, text = self.install(execute=execute)
                self.assertEqual((code, rep["status"]), (5, "ROLLBACK_FAILED"), text)
                self.assertIn("INSTALL_DESTINATION_UNKNOWN", self.codes(rep))
                self.assertEqual(self.target_tree(), before)
                self.assertEqual(self.protected(), prot)

    # ------------------------------------------------------------ residual 3: malformed journal receipt digests
    def test_malformed_tail_receipt_digest_is_a_stable_refusal(self):
        """Residual finding 3 (its example): after a successful install, VERIFIED's or COMMITTED's receipt_sha256 replaced
        with [] or {} (and other non-SHA256 values), or missing, is a kept invalid journal (exit 5), never a traceback;
        in the pre-COMMITTED window (a journal ending at VERIFIED) as well. Nothing is written."""
        self.build()
        self.assertEqual(self.install()[0], 0)
        journal = self.attempts()[0] / "journal.jsonl"
        good = journal.read_bytes()
        events = [json.loads(l) for l in good.decode("utf-8").splitlines()]
        tails = {e["event"]: i for i, e in enumerate(events) if e["event"] in ("VERIFIED", "COMMITTED")}
        self.assertEqual(sorted(tails), ["COMMITTED", "VERIFIED"])
        sha = events[tails["VERIFIED"]]["receipt_sha256"]
        missing = object()
        values = [[], {}, [sha], {"sha": sha}, None, 1, True, "", sha.upper(), sha[:63], missing]

        def encode(evs):
            return b"".join((json.dumps(e, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8") for e in evs)
        self.assertEqual(encode(events), good)
        for window, tampered in (("committed", ("VERIFIED", "COMMITTED")), ("pre-COMMITTED", ("VERIFIED",))):
            for event in tampered:
                for value in values:
                    with self.subTest(window=window, event=event, value="missing" if value is missing else value):
                        evs = [dict(e) for e in events]
                        if value is missing:
                            del evs[tails[event]]["receipt_sha256"]
                        else:
                            evs[tails[event]]["receipt_sha256"] = value
                        if window == "pre-COMMITTED":
                            del evs[tails["COMMITTED"]]
                        journal.write_bytes(encode(evs))
                        try:
                            for execute in (True, False):
                                rep = self.assert_refused_unchanged("INSTALL_STATE_INVALID", execute=execute)
                                self.assertNotIn("UNHANDLED", self.codes(rep))
                        finally:
                            journal.write_bytes(good)
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertIn("INSTALL_ALREADY_COMPLETE", self.codes(rep))


class SevenZipTests(Fixture):
    """The .7z path with an offline fake 7-Zip: argv shape, listing checks and the extracted-tree comparison. This is not a
    qualification of the real 7-Zip binary."""

    def fake(self, entries, extracted=None, kind="7z", code=0):
        calls = []

        def native(argv, timeout, cwd):
            calls.append(list(argv))
            if argv[1] == "l":
                blocks = "\n\n".join("\n".join(f"{k} = {v}" for k, v in e.items()) for e in entries)
                return code, (f"\n7-Zip (a) 26.02\n\n--\nPath = x\nType = {kind}\n\n----------\n{blocks}\n").encode("utf-8")
            dest = Path(next(a[2:] for a in argv if a.startswith("-o")))
            for rel, data in (extracted or {}).items():
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                (dest / rel).write_bytes(data)
            return 0, b"Everything is Ok\n"
        self.native.side_effect = native
        return calls

    def build7z(self):
        self.archives = dict(self.archives)
        self.archives["ex.lib"] = ("ex.lib-1.0.0.7z", b"7z\xbc\xaf\x27\x1c synthetic, never opened by a real 7-Zip")
        self.build()

    def lib_entries(self, **over):
        rows = [{"Path": "Lib.esm", "Size": str(len(LIB_ESM)), "Attributes": "A", "Encrypted": "-"},
                {"Path": "textures", "Size": "0", "Attributes": "D", "Encrypted": "-"},
                {"Path": "textures\\lib", "Size": "0", "Attributes": "D", "Encrypted": "-"},
                {"Path": "textures\\lib\\stone.dds", "Size": str(len(LIB_DDS)), "Attributes": "A -rw-r--r--",
                 "Encrypted": "-"}]
        for row in rows:
            row.update(over.get(row["Path"], {}))
        return rows

    def lib_files(self):
        return {"Lib.esm": LIB_ESM, "textures/lib/stone.dds": LIB_DDS}

    def test_7z_is_listed_checked_and_extracted_by_the_bounded_runner(self):
        self.build7z()
        calls = self.fake(self.lib_entries(), self.lib_files())
        code, rep, text = self.install()
        self.assertEqual(code, 0, text)
        archive = str(self.dir / "cache" / "archives" / self.plan["install_inputs"][1]["sha256"] / "ex.lib-1.0.0.7z")
        self.assertEqual(calls[0], [modops.SEVEN_ZIP, "l", "-slt", "-sccUTF-8", "-t7z", "--", archive])
        self.assertEqual(calls[1][:7], [modops.SEVEN_ZIP, "x", "-y", "-bd", "-sccUTF-8", "-sns-", "-snl-"])
        self.assertEqual((calls[1][7], calls[1][9:]), ("-t7z", ["--", archive]))
        folders, _ = self.names()
        self.assertEqual(sorted(tree_hashes(self.mo2 / "mods" / folders["ex.lib"])), ["Lib.esm", "meta.ini", "textures/lib/stone.dds"])

    def test_7z_listing_and_tree_checks_fail_closed(self):
        cases = [({"Lib.esm": {"Attributes": "AL"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({"Lib.esm": {"Attributes": "A lrwxrwxrwx"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({"Lib.esm": {"Encrypted": "+"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({"Lib.esm": {"Symbolic Link": "C:\\Windows"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({"Lib.esm": {"Path": "..\\Lib.esm"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({"Lib.esm": {"Path": "Lib.esm:ads"}}, None, "INSTALL_ARCHIVE_UNSAFE"),
                 ({}, {"extra.dll": b"unlisted"}, "INSTALL_ARCHIVE_UNSAFE"),
                 ({}, {"Lib.esm": b"short"}, "INSTALL_ARCHIVE_UNSAFE")]
        for over, extra_files, finding in cases:
            with self.subTest(over=over, extra=extra_files):
                self.setUp()
                self.build7z()
                files = self.lib_files() | (extra_files or {})
                self.fake(self.lib_entries(**over), files)
                before, prot = self.target_tree(), self.protected()
                code, rep, text = self.install()
                self.assertEqual(code, 1, text)
                self.assertIn(finding, self.codes(rep), text)
                self.assertEqual(self.protected(), prot)
                self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in self.names()[0].values()))
        self.setUp()
        self.build7z()
        self.fake(self.lib_entries(), self.lib_files(), kind="Tar")
        code, rep, _ = self.install()
        self.assertEqual(code, 1)
        self.assertIn("INSTALL_ARCHIVE_INVALID", self.codes(rep))


ATTEMPT4_STAR_LINES = ["*Creation Club: _ResourcePack", "*Creation Club: ccBGSSSE001-Fish", "*Creation Club: ccBGSSSE025-AdvDSGS", "*Creation Club: ccBGSSSE037-Curios",
                       "*Creation Club: ccQDRSSE001-SurvivalMode", "*DLC: Dawnguard", "*DLC: Dragonborn", "*DLC: HearthFires", "*Unmanaged: EasierRidersDungeonPackSSE.esm"]
LIST_ALLOWED_SHA256 = "a5842f47024f7a4b2b013796cfe651195c4b9f1c1dbabdeb279457e51d424548"  # tools/autopilot.py LaunchRestore.list_allowed at b57cba0d: FIX-RT-2 leaves it byte for byte


class OtherModFolderTests(Fixture):
    """FIX-RT-2 (MODLIST-DIFF P1): the new trial profile's modlist.txt lists every OTHER directory of the target's mods/ as a disabled `-` entry above the trial's
    own `+` lines, descending by NTFS name order, so that MO2 has nothing to add but its `*` pseudo-mods (QS5 attempt 4 added the two stale trial folders as `-` entries
    and the measured LIST_REWRITE rule refused that)."""

    def other_mods(self, dirs=(), files=(), keep_existing=False):
        """Make the target's mods/ hold exactly `dirs` (folders) and `files` (plain files), before the plan is made."""
        mods = self.mo2 / "mods"
        if not keep_existing:
            shutil.rmtree(mods / "Existing Mod")
        for name in dirs:
            (mods / name).mkdir()
        for name in files:
            (mods / name).write_bytes(b"not a mod folder")

    def trial_order(self):
        folders, _ = self.names()
        return [folders["ex.ui"], folders["ex.lib"], folders["ex.dll"]]

    def expected(self, others):
        return "\r\n".join([modops.NI_LIST_HEADER] + ["-" + n for n in others] + ["+" + f for f in self.trial_order()] + [""]).encode("utf-8")

    def installed(self):
        return (self.mo2 / "profiles" / self.names()[1] / "modlist.txt").read_bytes()

    def install_ok(self):
        code, rep, text = self.install()
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        return rep

    def refused(self, finding, execute=True):
        before, prot = self.target_tree(), self.protected()
        code, rep, text = self.install(execute=execute)
        self.assertEqual(code, 1, text)
        self.assertIn(finding, self.codes(rep) if rep else [], text)
        self.assert_untouched(before, prot)
        return rep, text

    # ---- the exact bytes
    def test_no_other_folder_writes_the_trials_lines_alone(self):
        self.other_mods()
        self.build()
        self.install_ok()
        self.assertEqual(self.installed(), self.expected([]))

    def test_one_other_folder_is_a_disabled_entry_above_the_trials_lines(self):
        self.build()
        self.install_ok()
        self.assertEqual(self.installed(), self.expected(["Existing Mod"]))

    def test_three_other_folders_are_listed_descending_ignoring_case_and_files_are_ignored(self):
        self.other_mods(["bravo mod", "Alpha Mod", "Charlie Mod"], files=["notes.txt", "pack.zip"])
        self.build()
        self.install_ok()
        want = self.expected(["Charlie Mod", "bravo mod", "Alpha Mod"])  # c > b > a whatever the case; a plain byte sort would put "bravo mod" first
        self.assertEqual(self.installed(), want)
        self.assertNotIn(b"notes", want + self.installed())
        folders, profile = self.names()
        self.assertEqual(sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.is_file()), ["notes.txt", "pack.zip"])  # still there, untouched
        iid = self.install_id()
        receipt = json.loads((self.mo2 / "modops" / "new-installs" / iid / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["modlist_priority"], self.trial_order())  # the receipt's enabled order is the `+` lines alone
        self.assertEqual(receipt["profile"]["inventory"]["files"]["modlist.txt"], [len(want), hashlib.sha256(want).hexdigest()])
        self.assertEqual(sorted(receipt["target"]["prestate_mod_folders"]), ["Alpha Mod", "Charlie Mod", "bravo mod", "notes.txt", "pack.zip"])  # unchanged meaning: every entry

    def test_files_alone_list_nothing(self):
        self.other_mods(files=["notes.txt"])
        self.build()
        self.install_ok()
        self.assertEqual(self.installed(), self.expected([]))

    def test_the_other_files_of_the_profile_do_not_depend_on_the_other_folders(self):
        folders = ["F one", "F two"]
        plain = modops.ni_profile_files(folders, ["A.esp"], [], [])
        listed = modops.ni_profile_files(folders, ["A.esp"], [], ["x", "Y"])
        self.assertEqual({k for k in plain if plain[k] != listed[k]}, {"modlist.txt"})
        self.assertEqual(listed["modlist.txt"], "\r\n".join([modops.NI_LIST_HEADER, "-Y", "-x", "+F two", "+F one", ""]).encode("utf-8"))
        import inspect
        parameters = inspect.signature(modops.ni_profile_files).parameters
        self.assertEqual(list(parameters), ["folders", "load_order", "ini", "others"])
        self.assertIs(parameters["others"].default, inspect.Parameter.empty)  # required: a caller cannot forget the target's other folders

    # ---- names a modlist line cannot hold
    def test_a_folder_name_that_a_line_cannot_hold_refuses_the_install_before_anything_is_written(self):
        for name in ("+Plus Mod", "-Dash Mod"):
            with self.subTest(name=name):
                self.setUp()
                self.other_mods([name], keep_existing=True)
                self.build()
                for execute in (False, True):  # the check-only run says so as well; neither takes the lock or writes a state folder
                    rep, text = self.refused("INSTALL_MOD_FOLDER_UNLISTABLE", execute=execute)
                    self.assertIn(name, text + json.dumps(rep))
                self.assertFalse((self.mo2 / "modops" / "new-installs").exists())

    def test_every_unlistable_name_refuses_and_a_safe_set_is_sorted(self):
        bad = {"leading plus": "+x", "leading minus": "-x", "leading star": "*x", "empty": "", "leading space": " x", "trailing space": "x ", "line feed": "a\nb",
               "carriage return": "a\rb", "tab": "a\tb", "nul": "a\x00b", "delete": "a\x7fb", "next line": "a\x85b", "line separator": "a\u2028b", "paragraph separator": "a\u2029b",
               "lone surrogate": "a\ud800b", "not text": 5, "the same name as a trial folder, ignoring case": "UI MOD"}
        for label, name in bad.items():
            with self.subTest(label):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.ni_other_mod_lines(["fine", name], ["ui mod"])
                self.assertEqual(caught.exception.code, "INSTALL_MOD_FOLDER_UNLISTABLE")
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.ni_profile_files(["ui mod"], [], [], ["fine", name])
                self.assertEqual(caught.exception.code, "INSTALL_MOD_FOLDER_UNLISTABLE")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_other_mod_lines(["Same", "SAME"])  # two other folders equal under NTFS: ambiguous, never dropped
        self.assertEqual(caught.exception.code, "INSTALL_MOD_FOLDER_UNLISTABLE")
        self.assertEqual(modops.ni_other_mod_lines(["bravo", "Alpha", "charlie", "Delta", "a b", "a-b", "a_b"]), ["Delta", "charlie", "bravo", "a_b", "Alpha", "a-b", "a b"])
        self.assertEqual(modops.ni_other_mod_lines(["bravo", "Alpha", "charlie", "Delta"]), ["Delta", "charlie", "bravo", "Alpha"])
        self.assertEqual(modops.ni_other_mod_lines(["Éclair", "eclair"]), ["Éclair", "eclair"] if modops.name_key("Éclair") > modops.name_key("eclair") else ["eclair", "Éclair"])
        self.assertEqual(modops.ni_other_mod_lines([]), [])

    # ---- the races of the exclusive window still refuse
    def raced(self, stage_action):
        """Install while stage_action runs inside the first staging call (after the target was checked and before anything is published)."""
        real = modops.ni_stage

        done = []

        def stage(*a, **k):
            if not done:
                done.append(1)
                stage_action()
            return real(*a, **k)
        with mock.patch.object(modops, "ni_stage", stage):
            return self.install()

    def assert_nothing_published(self):
        folders, profile = self.names()
        self.assertFalse(any((self.mo2 / "mods" / f).exists() for f in folders.values()))
        self.assertFalse((self.mo2 / "profiles" / profile).exists())

    def test_a_folder_that_appears_during_the_install_refuses(self):
        self.build()
        code, rep, text = self.raced(lambda: (self.mo2 / "mods" / "Late Mod").mkdir())
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_TARGET_CHANGED", self.codes(rep))
        self.assert_nothing_published()
        self.assertTrue((self.mo2 / "mods" / "Late Mod").is_dir())  # the owner's folder stays

    def test_a_folder_that_disappears_during_the_install_refuses(self):
        self.build()
        code, rep, text = self.raced(lambda: shutil.rmtree(self.mo2 / "mods" / "Existing Mod"))
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_TARGET_CHANGED", self.codes(rep))
        self.assert_nothing_published()

    def test_a_file_replaced_by_a_folder_of_the_same_name_refuses(self):
        self.other_mods(files=["Swap"], keep_existing=True)
        self.build()

        def swap():
            (self.mo2 / "mods" / "Swap").unlink()
            (self.mo2 / "mods" / "Swap").mkdir()
        code, rep, text = self.raced(swap)  # the names of mods/ are the same before and after: only the directory list shows it
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_TARGET_CHANGED", self.codes(rep))
        self.assert_nothing_published()

    def test_a_folder_that_appears_between_the_check_and_the_prestate_refuses_before_the_first_write(self):
        self.build()
        real = modops.ni_prestate
        calls = []

        def prestate(*a, **k):
            if not calls:
                (self.mo2 / "mods" / "Raced Mod").mkdir()
            calls.append(1)
            return real(*a, **k)
        with mock.patch.object(modops, "ni_prestate", prestate):
            code, rep, text = self.install()
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_TARGET_CHANGED", self.codes(rep))
        self.assertEqual(len(calls), 1)  # it stopped at the first prestate
        self.assertFalse((self.mo2 / "modops" / "new-installs" / self.install_id()).exists())
        self.assert_nothing_published()

    def test_a_folder_that_appears_after_publishing_fails_the_verification_and_takes_the_publication_back(self):
        self.build()
        real = modops.ni_rename
        calls = []

        def rename(src, dest):
            real(src, dest)
            calls.append(dest)
            if len(calls) == 4:  # the profile, the last of the four, is in place
                (self.mo2 / "mods" / "Very Late Mod").mkdir()
        with mock.patch.object(modops, "ni_rename", rename):
            code, rep, text = self.install()
        self.assertEqual(code, 1, text)
        self.assertIn("INSTALL_VERIFY_FAILED", self.codes(rep))
        self.assert_nothing_published()
        self.assertTrue((self.mo2 / "mods" / "Very Late Mod").is_dir())

    # ---- MO2's rewrite of attempt 4 is now a measured LIST_REWRITE
    def test_attempt_4s_mo2_rewrite_is_a_list_rewrite_when_the_stale_folders_were_listed(self):
        import inspect
        ap = modops.toolkit_sibling("autopilot")
        self.assertEqual(hashlib.sha256(inspect.getsource(ap.LaunchRestore.list_allowed).encode("utf-8")).hexdigest(), LIST_ALLOWED_SHA256)  # the rule is not touched
        stale = ["Glowing Ore Veins 300 SSE - Optimized -nm-3f881075d11a", "Glowing Ore Veins 300 SSE - Optimized -nm-a98689fb74a6"]
        self.other_mods(stale)
        self.build()
        self.install_ok()
        old = self.installed()
        self.assertEqual(old, self.expected(sorted(stale, reverse=True)))  # a986 above 3f88: the order MO2 itself wrote in attempt 4
        star = ("\r\n".join(ATTEMPT4_STAR_LINES) + "\r\n").encode("utf-8")
        new = old + star  # MO2's launch rewrite: the nine `*` pseudo-mods below the trial's lines, nothing else (MODLIST-DIFF.md)
        row = lambda data: ["profile/modlist.txt", "file", len(data), 1, hashlib.sha256(data).hexdigest()]

        def rule(before, after):
            return ap.LaunchRestore.rewrite_rule("profile/modlist.txt", row(before), row(after), {"modlist.txt": before}, {"MODLIST.TXT": after})
        self.assertTrue(ap.LaunchRestore.list_allowed("modlist", ap.LaunchRestore.list_entries("modlist", old), ap.LaunchRestore.list_entries("modlist", new), None))
        self.assertEqual(rule(old, new), "LIST_REWRITE")
        # the control: the profile as the installer wrote it before this change, and the same MO2 rewrite of it (the two `-` entries added above) is refused, as in attempt 4
        before_fix = modops.ni_profile_files([f for f in reversed(self.trial_order())], [], [], [])["modlist.txt"]
        lines_before = before_fix.decode("utf-8").split("\r\n")
        after_mo2 = "\r\n".join([lines_before[0]] + ["-" + n for n in sorted(stale, reverse=True)] + lines_before[1:-1] + ATTEMPT4_STAR_LINES + [""]).encode("utf-8")
        self.assertFalse(ap.LaunchRestore.list_allowed("modlist", ap.LaunchRestore.list_entries("modlist", before_fix), ap.LaunchRestore.list_entries("modlist", after_mo2), None))
        self.assertIsNone(rule(before_fix, after_mo2))
        # MO2 keeps the order of the entries it finds; if it ever reordered them the rewrite is not excused (fail closed)
        swapped = old.decode("utf-8").split("\r\n")
        swapped[1], swapped[2] = swapped[2], swapped[1]
        self.assertIsNone(rule(old, "\r\n".join(swapped).encode("utf-8") + star))


class NativeRunnerTests(unittest.TestCase):
    def test_native_runner_has_a_hard_deadline_and_ends_its_process_tree(self):
        if os.name != "nt":
            self.skipTest("job objects are Windows only")
        with tempfile.TemporaryDirectory() as tmp:
            start = time.monotonic()
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.newinstall_native([sys.executable, "-c", "import time; time.sleep(60)"], 1, Path(tmp))
            self.assertEqual(ctx.exception.code, "INSTALL_NATIVE_TIMEOUT")
            self.assertLess(time.monotonic() - start, 20)
            code, out = modops.newinstall_native([sys.executable, "-c", "print('ok')"], 30, Path(tmp))
            self.assertEqual((code, out.strip()), (0, b"ok"))


if __name__ == "__main__":
    unittest.main()
