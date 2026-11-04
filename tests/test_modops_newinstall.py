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
from test_modops_sort import PureFixture, digest, file as s7_file, root as s7_root, s7  # noqa: E402
import copy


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


class S7PureContractTests(PureFixture):
    def refused(self, call, detail, code=None):
        """The call must be a closed InstallError naming the exact failed field (and code when given)."""
        try:
            call()
        except s7.InstallError as error:
            self.assertIn(detail, error.detail)
            if code is not None:
                self.assertEqual(error.code, code)
        except Exception as error:  # a leaked low-level exception is a failed refusal, not an error
            self.fail("leaked " + type(error).__name__ + " instead of a closed refusal: " + detail)
        else:
            self.fail("accepted instead of refusing: " + detail)

    def test_category_mapping_is_complete_and_deterministic(self):
        permuted = self.category_map(selected=["core", "visual"], features={"core": ["utility"], "visual": ["interface", "textures"]})
        self.assertEqual(permuted, self.category)
        self.assertEqual(self.category["rows"], [
            {"candidate_id": "core", "category_ids": [4], "primary_category_id": 4},
            {"candidate_id": "visual", "category_ids": [3, 9], "primary_category_id": 3}])
        changed = s7_file("categories.dat", b"changed")
        for changes, detail, code in (
                ({"selected": ["core", "core"]}, "duplicate/colliding", None),
                ({"selected": ["core", "CORE"]}, "duplicate/colliding", None),
                ({"features": {"core": ["utility"]}}, "complete selected feature map", None),
                ({"features": {**self.features, "extra": ["utility"]}}, "complete selected feature map", None),
                ({"features": {**self.features, "visual": ["unknown"]}}, "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED"),
                ({"features": {**self.features, "visual": []}}, "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED"),
                ({"features": {**self.features, "visual": ["interface", "interface"]}}, "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED"),
                ({"features": {**self.features, "visual": [7]}}, "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED"),
                ({"categories": {"Utilities": 4}}, "missing MO2 category", "S7_NOT_QUALIFIED"),
                ({"categories": {**self.categories, "Audio": 0}}, "qualified category interpretation", None),
                ({"categories": {**self.categories, "Utilities": 2 ** 63}}, "qualified category interpretation", "S7_HARD_STOP"),
                ({"categories": {**self.categories, "Audio": 4}}, "qualified category interpretation", None),
                ({"categories": {**self.categories, "Audio": True}}, "qualified category interpretation", None),
                ({"categories_file": changed}, "categories.dat changed", None),
                ({"plan_sha256": "x"}, "document", "S7_HARD_STOP"),
                ({"plan_sha256": "x", "features": {**self.features, "visual": ["unknown"]}}, "document", "S7_HARD_STOP")):
            with self.subTest(changes=changes):
                self.refused(lambda: self.category_map(**changes), detail, code)
        self.assertEqual(self.category["mo2_categories"], s7_file("categories.dat"))
        self.assertEqual(self.category["taxonomy_sha256"], hashlib.sha256(s7.canonical(s7.CATEGORY_TAXONOMY)).hexdigest())

    def test_file_winner_is_receipt_bound(self):
        providers = [
            dict(kind="MOD", id="visual", file=s7_file("textures/shared.dds", b"winner"), enabled=True, asset_rank=0),
            dict(kind="MOD", id="core", file=s7_file("textures/shared.dds", b"loser"), enabled=True, asset_rank=1),
            dict(kind="BASE", id="base", file=s7_file("single.txt"), enabled=True, asset_rank=None)]
        def build(rows=providers, order=None):
            return s7.build_file_winner_map(rows, order or ["visual", "core"], plan_sha256=digest(), modlist_sha256=digest(),
                                            base_inventory=self.reference, name_key=self.name_key)
        bound = build()
        self.assertEqual([e["path"] for e in bound["entries"]], ["single.txt", "textures/shared.dds"])
        self.assertEqual(bound["entries"][1]["providers"][bound["entries"][1]["winner"]]["file"]["sha256"], digest(b"winner"))
        disabled = copy.deepcopy(providers)
        disabled[0]["enabled"] = False
        self.assertEqual(build(disabled)["entries"][1]["winner"], 1)
        self.assertNotEqual(build(disabled)["sha256"], bound["sha256"])
        changed = copy.deepcopy(providers)
        changed[0]["file"] = s7_file("textures/shared.dds", b"drift")
        self.assertNotEqual(build(changed)["sha256"], bound["sha256"])
        for rows, order in ((providers, ["core", "visual"]),
                            (providers + [dict(kind="MOD", id="core", file=s7_file("textures"), enabled=True, asset_rank=1)], None),
                            ([{**providers[0], "kind": "OVERWRITE"}], None)):
            with self.subTest(rows=rows), self.assertRaises(s7.InstallError):
                build(rows, order)

    def test_fomod_answers_are_plan_bound(self):
        binding = s7.seal(dict(schema="modops.s7-fomod-binding.v1", plan_sha256=digest(), candidate_id="visual",
            archive_sha256=digest(b"archive"), mode="answers", module_config_sha256=digest(b"xml"),
            answers=[dict(step="Main", group="Style", selected=["Blue"], explicit_none=False)],
            mapping=[dict(source="blue.dds", destination="textures/blue.dds", sha256=digest(b"blue"))],
            runtime_row_sha256=digest(b"runtime"), environment_sha256=digest(b"environment")))
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        handoff = s7.seal(dict(schema="modops.s7-installer-handoff.v1", run_id="run", trial_id="trial", plan=self.reference,
            candidate_id="visual", community="fixture", author="Fixture author", page_url="https://example.invalid/mod",
            release="1", file_id="1", version="1", archive_name="archive.zip", destination="C:/fixture/destination",
            expected=self.reference, observed=None, module_config_sha256=digest(b"xml"),
            unresolved_groups=[dict(step="Main", group="Style", options=["Blue", "Red"])],
            reason="Explicit choice required", required_action="Choose the exact option", authority="NONE"))
        def validate(value=binding, groups=None, expected=binding):
            return s7.bind_fomod_answers(value, sealed_binding=expected, groups=[group] if groups is None else groups,
                                         name_key=self.name_key, handoff=handoff)
        self.assertEqual(validate()["answers"][0]["selected"], ["Blue"])
        with self.assertRaises(s7.InstallError) as stopped:
            validate(groups=[{**group, "conditions_known": False}])
        self.assertEqual(stopped.exception.handoff["unresolved_groups"], handoff["unresolved_groups"])
        self.assertEqual((stopped.exception.handoff["archive_name"], stopped.exception.handoff["authority"]), ("archive.zip", "NONE"))
        drift_values = {
            "module_config_sha256": digest(b"drift"),
            "runtime_row_sha256": digest(b"drift"),
            "environment_sha256": digest(b"drift"),
            "archive_sha256": digest(b"drift"),
            "answers": [dict(step="Main", group="Style", selected=["Red"], explicit_none=False)],
            "mapping": [dict(source="red.dds", destination="textures/red.dds", sha256=digest(b"red"))],
        }
        for field, drifted in drift_values.items():
            with self.subTest(field=field):
                self.refused(lambda f=field, d=drifted: validate(s7.seal({**binding, f: d})), "drift", "S7_NEEDS_OWNER_ACTION")
        for groups in ([], [group, group], [{**group, "conditions_known": False}], [{**group, "options": ["Red"]}]):
            with self.subTest(groups=groups), self.assertRaises(s7.InstallError):
                validate(groups=groups)
        missing = s7.seal({**binding, "answers": []})
        with self.assertRaises(s7.InstallError):
            validate(missing, expected=missing)
        extra = s7.seal({**binding, "answers": binding["answers"] + [dict(step="Extra", group="Unused", selected=["Blue"], explicit_none=False)]})
        with self.assertRaises(s7.InstallError):
            validate(extra, expected=extra)

    def test_base_game_and_creation_club_inventory_is_bound(self):
        binding = self.staged()
        receipt = self.receipt(binding)
        def validate(expected_game):
            return s7.validate_s7_receipt(receipt, binding=binding, expected=receipt, evidence=self.evidence,
                                         name_key=self.name_key, game_inventory=expected_game)
        self.assertEqual(validate(self.game)["orders"]["plugin_earliest_first"], ["Base.esm", "CC.esl"])
        for changes in ({"masters": self.game["masters"][:1]}, {"cc_manifest": self.ref(b"changed manifest")},
                        {"complete": False}, {"masters": self.game["masters"] + [self.game["masters"][0]]}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate(s7.seal({**self.game, **changes}))

    def test_bsa_ba2_inventory_and_enabled_state_are_bound(self):
        archive = dict(provider="base", file=s7_file("Base.bsa"), format="BSA", associated_plugins=["Base.esm"],
                       profile_lists_sha256=digest(b"ini"), enabled="ENABLED", enable_basis=self.reference, member_index=self.reference)
        def validate(row, expected=None):
            self.game = s7.seal({**self.game, "archives": [row]})
            binding = self.staged()
            receipt = self.receipt(binding)
            return s7.validate_s7_receipt(receipt, binding=binding, expected=receipt, evidence=self.evidence,
                                         name_key=self.name_key, game_inventory=expected or self.game)
        self.assertEqual(validate(archive)["runtime_ready"], False)
        original = self.game
        for changes in ({"associated_plugins": ["CC.esl"]}, {"profile_lists_sha256": digest(b"changed")},
                        {"enabled": "DISABLED"}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate({**archive, **changes}, original)
        for state in ("ENABLED", "DISABLED", "UNKNOWN"):
            with self.subTest(state=state), self.assertRaises(s7.InstallError):
                validate({**archive, "format": "BA2", "enabled": state})
        unused = {**archive, "provider": "unselected", "associated_plugins": ["Unused.esp"], "file": s7_file("Unused.ba2", b"ba2")}
        self.assertEqual(validate({**unused, "format": "BA2", "enabled": "UNSUPPORTED"})["runtime_ready"], False)
        self.assertEqual(self.game["archives"][0]["enabled"], "UNSUPPORTED")
        self.assertEqual(validate({**unused, "enabled": "UNKNOWN"})["runtime_ready"], False)
        for row in ({**archive, "format": "BA2", "enabled": "UNSUPPORTED"}, {**archive, "enabled": "UNKNOWN"},
                    {**unused, "format": "BA2", "enabled": "UNSUPPORTED", "provider": "visual"},
                    {**unused, "enabled": "UNKNOWN", "associated_plugins": ["CC.esl"]}):
            with self.subTest(row=row), self.assertRaises(s7.InstallError) as refused:
                validate(row)
            self.assertEqual(refused.exception.code, "S7_NOT_QUALIFIED")

    def test_install_contract_rejects_poststage_fields_and_root_drift(self):
        def validate(value):
            return s7.validate_install_contract(value, expected=self.intent, evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(validate(self.intent)["new_profile_path"], "profiles/trial")
        for changes in ({"staged_inventory": self.reference}, {"operation_id": "other"},
                        {"new_work_root": "C:/fixture/instance/work"}, {"new_mod_paths": ["mods/core", "mods/CORE"]}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate(s7.seal({**self.intent, **changes}))
        self.evidence[self.reference["path"]] = b"changed"
        with self.assertRaises(s7.InstallError):
            validate(self.intent)

    def test_extraction_listing_requires_crc_kinds_and_complete_closure(self):
        def validate(value=self.listing, tree=None, partial=False):
            return s7.validate_extraction_listing(value, archive=self.archive, name_key=self.name_key,
                                                  inventory=self.tree if tree is None else tree, partial=partial)
        self.assertEqual(validate()["entries"][0]["crc32"], "12345678")
        for changes in ({"crc32": None}, {"bytes": True}, {"path": "../escape"}, {"crc32": "BAD!"}):
            listing = s7.seal({**self.listing, "entries": [{**self.listing["entries"][0], **changes}, self.listing["entries"][1]]})
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate(listing)
        partial = s7.seal({**self.tree, "files": [{**self.tree["files"][0], "bytes": 0, "sha256": digest(b""), "crc32": "00000000"}]})
        self.assertEqual(validate(tree=partial, partial=True)["archive"], self.archive)
        with self.assertRaises(s7.InstallError):
            validate(tree=partial)
        for files in ([{**self.tree["files"][0], "path": "meshes/foreign.nif"}],
                      [{**self.tree["files"][0], "bytes": 8}]):
            with self.subTest(files=files), self.assertRaises(s7.InstallError):
                validate(tree=s7.seal({**self.tree, "files": files}), partial=True)
        with self.assertRaises(s7.InstallError):
            validate(tree=s7.seal({**self.tree, "dirs": self.tree["dirs"][:1]}))

    def test_extraction_abort_requires_unwind_and_matching_root(self):
        intent_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=self.extract))
        aborted = dict(intent_event=intent_ref, inventory=self.ref(self.tree), termination=dict(
            backend="ZIP_STDLIB", reason="ZIP_RAISED", original_code="BadZipFile", exit_code=None,
            proof="ZIP_UNWOUND", runner_contract=None, child_exited=None, job_tree_gone=None))
        def validate(value=aborted):
            return s7.validate_extraction_abort(value, intent_event=intent_ref, intent=self.extract, listing=self.listing,
                                                evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(validate()["termination"]["proof"], "ZIP_UNWOUND")
        for changes in ({"child_exited": True}, {"proof": "RETURN_AFTER_JOB_GONE"}, {"exit_code": 0}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate({**aborted, "termination": {**aborted["termination"], **changes}})
        with self.assertRaises(s7.InstallError):
            validate({**aborted, "inventory": self.ref(s7.seal({**self.tree, "root": s7_root("foreign", "90")}))})

    def test_extraction_recovery_requires_process_and_job_end(self):
        event_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=self.extract))
        recovery = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None,
            backend="ZIP_STDLIB", installer=self.actor["installer"], installer_gone=True,
            process_query=self.ref(self.process_query()), job=None, job_state=None, job_members=None, job_query=None))
        def validate(value=recovery, intent=None):
            return s7.validate_extraction_recovery(value, intent_event=event_ref, intent=intent or self.extract, listing=self.listing,
                inventory=self.tree, evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(validate()["installer_gone"], True)
        for query in (self.process_query(signaled=False), self.process_query(observed={"pid": 999, "creation_filetime": "999"}),
                      self.process_query(state="NOT_FOUND", observed=None, signaled=None, win32_error=5)):
            with self.subTest(query=query), self.assertRaises(s7.InstallError):
                validate(s7.seal({**recovery, "process_query": self.ref(query)}))
        reused = self.process_query(state="PID_REUSED", observed={"pid": 123, "creation_filetime": "1001"}, signaled=False)
        self.assertEqual(validate(s7.seal({**recovery, "process_query": self.ref(reused)}))["installer"], self.actor["installer"])
        job = dict(name="Global\\SkyrimModOps.S7.Extract.instance.archive.nonce", nonce="nonce",
                   created_new=True, kill_on_close=True, breakaway=False, active_limit=1)
        native = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        query = s7.seal(dict(schema="modops.s7-extraction-job-end.v1", job=job, state="EMPTY", active_processes=0,
            open_error=None, limits_match=True, snapshot_complete=True, snapshot_count=0, candidates=[]))
        native_recovery = s7.seal({**recovery, "backend": "SEVEN_ZIP", "job": job, "job_state": "EMPTY", "job_members": 0, "job_query": self.ref(query)})
        self.assertEqual(validate(native_recovery, native)["job_members"], 0)
        for changes in ({"active_processes": 1}, {"limits_match": None}, {"snapshot_complete": False},
                        {"snapshot_count": 4097}, {"state": "GONE", "active_processes": None, "limits_match": None, "open_error": 5}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate(s7.seal({**native_recovery, "job_query": self.ref(s7.seal({**query, **changes}))}), native)

    def test_intent_recovery_dir_tail_never_admits_files(self):
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"], files=[dict(
            path="meshes/a.nif", bytes=7, sha256=digest(b"payload"), source=dict(kind="BYTES", content=self.ref(b"payload")))]))
        write = self.stage_write(inventory=self.ref(plan))
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        tree = s7.seal({**self.tree, "root": {"path": write["path"], "identity": ["1", "70"]}, "files": []})
        observation = self.tail(write, absent=False, identity=tree["root"]["identity"], tree=self.ref(tree))
        self.assertEqual(self.validate_tail(self.recovery(event, observation), event, observation)["kind"], "DIR")
        foreign_tree = s7.seal({**tree, "files": self.tree["files"]})
        foreign = self.tail(write, absent=False, identity=tree["root"]["identity"], tree=self.ref(foreign_tree))
        self.content[write["path"] + "/meshes/a.nif"] = b"payload"
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(event, foreign), event, foreign)

    def test_intent_recovery_file_requires_bound_prefix(self):
        source = self.ref(b"complete bytes")
        write = self.stage_write("FILE", expected_bytes=14, expected_sha256=digest(b"complete bytes"),
                                expected_content=dict(kind="BYTES", content=source))
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        def run(data):
            self.content[write["path"]] = data
            observation = self.tail(write, absent=False, identity=["1", "70"], bytes=len(data), file_sha256=digest(data))
            return self.validate_tail(self.recovery(event, observation, "FILE"), event, observation)
        self.assertEqual(run(b"com")["kind"], "FILE")
        for data in (b"wrong", b"complete bytes plus"):
            with self.subTest(data=data), self.assertRaises(s7.InstallError):
                run(data)
        self.evidence[source["path"]] = b"regenerated"
        with self.assertRaises(s7.InstallError):
            run(b"com")

    def test_intent_recovery_rejects_live_writer_and_parent_drift(self):
        write = self.stage_write()
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        observation = self.tail(write)
        self.assertEqual(self.validate_tail(self.recovery(event, observation), event, observation)["kind"], "DIR")
        recovery = self.recovery(event, observation, process_query=self.ref(self.process_query(signaled=False)))
        with self.assertRaises(s7.InstallError):
            self.validate_tail(recovery, event, observation)
        observation = s7.seal({**observation, "parent": s7_root("work/new", "999")})
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(event, observation), event, observation)

    def test_install_journal_pairs_budget_and_abort_do_not_authorize_publish(self):
        prepared = self.event("PREPARED")
        lease = dict(path="C:/fixture/lease", parent_identity=["1", "10"], bytes=self.reference["bytes"], sha256=self.reference["sha256"],
                     content=self.reference, borrowed=False, parent_receipt=None)
        intent = self.event("LEASE_INTENT", prepared, lease_intent=lease)
        held = self.event("LEASE_HELD", intent, lease_held=dict(intent_event=self.ref(intent), identity=["1", "80"]))
        root_write, root_done = self.work_root(held)
        write = self.event("STAGE_WRITE_INTENT", root_done, stage_write=self.stage_write())
        written = self.event("STAGE_WRITTEN", write, created=dict(kind="DIR", path=write["stage_write"]["path"],
                            identity=["1", "81"], bytes=None, sha256=None, inventory=None))
        events = [prepared, intent, held, root_write, root_done, write, written]
        def validate(rows=events, count=1):
            return s7.validate_install_journal(rows, intent=self.intent, intent_ref=self.intent_ref, entry_receipt=self.entry_ref,
                                               evidence=self.evidence, name_key=self.name_key, archive_count=count)
        self.assertEqual(validate()[-1]["phase"], "STAGE_WRITTEN")
        invalid = [*events[:-1], s7.seal({**written, "previous_sha256": digest(b"wrong")})]
        with self.assertRaises(s7.InstallError):
            validate(invalid)
        with self.assertRaises(s7.InstallError):
            validate([*events, self.event("PUBLISH_INTENT", written)])
        with self.assertRaises(s7.InstallError):
            validate([*events, self.event("STAGE_EXTRACTED", written, extracted=dict(intent_event=self.reference, inventory=self.reference))])
        with self.assertRaises(s7.InstallError):
            validate([prepared] * 145)
        malformed = s7.seal({**write, "created": written["created"]})
        with self.assertRaises(s7.InstallError):
            validate([prepared, intent, held, root_write, root_done, malformed])

    def test_staged_binding_refuses_missing_or_mutated_stage_prefix(self):
        binding = self.staged()
        def validate(value=binding, expected=None):
            return s7.validate_staged_binding(value, intent=self.intent, expected=expected or binding,
                                               evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(len(validate()["nodes"]), 3)
        for changes in ({"operation_id": "other"}, {"nodes": binding["nodes"][:1]},
                        {"stage_complete_journal": self.ref(self.event("PREPARED"))}):
            bad = s7.seal({**binding, **changes})
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate(bad, bad)
        self.evidence[binding["normalization"]["path"]] = b"changed"
        with self.assertRaises(s7.InstallError):
            validate()

    def test_receipt_cannot_claim_runtime_or_acceptance(self):
        binding = self.staged()
        receipt = self.receipt(binding)
        for field in ("runtime_ready", "accepted"):
            changed = s7.seal({**receipt, field: True})
            with self.subTest(field=field), self.assertRaises(s7.InstallError):
                s7.validate_s7_receipt(changed, binding=binding, expected=changed, evidence=self.evidence,
                                       name_key=self.name_key, game_inventory=self.game)

    def runner(self):
        value = s7.seal(dict(schema="modops.s7-runner-contract.v1", scope="WINDOWS_QUALIFIED",
            implementation_commit="a" * 40, checked_tree_sha256=digest(), s5_seal=self.reference, runner_sha256=digest(b"runner"),
            functions=[dict(name=n, sha256=digest(n.encode())) for n in ("WinJob", "run_cli", "newinstall_native")],
            checks=self.reference, windows_fixture=self.reference))
        return value, {k: v for k, v in value.items() if k not in ("schema", "scope", "sha256")}

    def test_runner_contract_requires_current_three_pins_and_windows_proof(self):
        runner, current = self.runner()
        self.assertEqual(s7.validate_runner_contract(runner, current=current, evidence=self.evidence)["scope"], "WINDOWS_QUALIFIED")
        for changes in ({"runner_sha256": digest(b"old")}, {"scope": "SYNTHETIC_ONLY"}, {"windows_fixture": None},
                        {"functions": runner["functions"][:2]}):
            value = s7.seal({**runner, **changes})
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                s7.validate_runner_contract(value, current=current, evidence=self.evidence)

    def test_tool_admission_requires_original_s5_and_current_runner(self):
        runner, current = self.runner()
        admission = s7.seal(dict(schema="modops.s7-tool-admission.v1", s5_admission=self.reference,
                                s5_seal=self.reference, runner_contract=self.ref(runner)))
        def validate(graph=None, original=None):
            return s7.validate_tool_admission(admission, runner=runner, current=current,
                s5_admission_bytes=original or self.evidence[self.reference["path"]], s5_seal_bytes=self.evidence[self.reference["path"]],
                current_graph=graph or {"runner_sha256": runner["runner_sha256"]}, evidence=self.evidence)
        self.assertEqual(validate()["s5_seal"], self.reference)
        with self.assertRaises(s7.InstallError):
            validate({"runner_sha256": digest(b"stale")})
        with self.assertRaises(s7.InstallError):
            validate(original=b"different original")

    def test_pending_gate_requires_literal_absence_and_never_serialized_ownership(self):
        target = self.intent["instance"]
        gate = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="NO_S7_LEDGER", target=target, authority="NONE",
            ledger_namespace=dict(path="modops/s7", ancestor=target, absent_component="modops"),
            qualification=dict(path="modops/s5a-qualification.json", ancestor=target, absent_component="modops")))
        def validate(value=gate, expected_qualification=None):
            return s7.validate_pending_gate(value, expected=value, evidence=self.evidence, name_key=self.name_key,
                                            stage="install", target=target, expected_qualification=expected_qualification)
        self.assertEqual(validate()["authority"], "NONE")
        with self.assertRaises(s7.InstallError):
            validate(expected_qualification=self.reference)
        with self.assertRaises(s7.InstallError):
            validate(s7.seal({**gate, "ledger_namespace": {**gate["ledger_namespace"], "path": "other"}}))
        for state, reason in (("OWN_OPERATION", "OWN_OPERATION"), ("HARD_STOP", "PENDING"), ("HARD_STOP", "UNREADABLE")):
            value = s7.seal(dict(schema="modops.s7-pending-gate.v1", state=state, target=target, ledger=None, qualification=None, reason=reason))
            with self.subTest(state=state), self.assertRaises(s7.InstallError):
                validate(value)

    def test_pending_temp_journal_binds_complete_bytes_and_phase_chain(self):
        pending = s7.seal(dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
            instance=self.intent["instance"], intent=self.intent_ref, intent_document=self.intent,
            entry_receipt_document=self.entry, slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"))
        raw = s7.canonical(pending)
        ledger = s7_root("ledger", "90")
        prepared = s7.seal(dict(schema="modops.s7-pending-temp.v1", instance=self.intent["instance"], operation_id="operation",
            temp=dict(path=ledger["path"] + "/" + pending["slot_source"], identity=["1", "91"], bytes=len(raw), sha256=digest(raw)),
            creator=dict(pid=123, creation_time=999), pending_document=pending, phase="TEMP_PREPARED", previous=None, absent=False))
        remove = s7.seal({**prepared, "phase": "TEMP_REMOVE_INTENT", "previous": self.ref(prepared)})
        removed = s7.seal({**remove, "phase": "TEMP_REMOVED", "previous": self.ref(remove), "absent": True})
        def validate(events):
            return s7.validate_pending_temp_journal(events, evidence=self.evidence, ledger=ledger, name_key=self.name_key)
        self.assertTrue(validate([prepared, remove, removed])[-1]["absent"])
        for events in ([prepared, removed], [s7.seal({**prepared, "creator": {"pid": 0, "creation_time": 999}})],
                       [s7.seal({**prepared, "temp": {**prepared["temp"], "bytes": len(raw) - 1}})],
                       [prepared, remove, s7.seal({**removed, "absent": False})]):
            with self.subTest(events=events), self.assertRaises(s7.InstallError):
                validate(events)


    def test_native_abort_requires_nonzero_or_deadline_and_ended_tree(self):
        runner, _ = self.runner()
        runner_ref = self.ref(runner)
        job = dict(name="Global\\SkyrimModOps.S7.Extract.instance.archive.nonce", nonce="nonce",
                   created_new=True, kill_on_close=True, breakaway=False, active_limit=1)
        intent = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        event_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=intent, actor={**self.actor, "job": job}))
        ending = dict(backend="SEVEN_ZIP", reason="NONZERO_EXIT", original_code="INSTALL_NATIVE_FAILED", exit_code=2,
                      proof="RETURN_AFTER_JOB_GONE", runner_contract=runner_ref, child_exited=True, job_tree_gone=True)
        aborted = dict(intent_event=event_ref, inventory=self.ref(self.tree), termination=ending)
        def validate(termination):
            return s7.validate_extraction_abort({**aborted, "termination": termination}, intent_event=event_ref,
                intent=intent, listing=self.listing, evidence=self.evidence, name_key=self.name_key, runner_contract=runner_ref)
        self.assertEqual(validate(ending)["termination"]["exit_code"], 2)
        deadline = {**ending, "reason": "DEADLINE", "exit_code": None, "proof": "TIMEOUT_AFTER_JOB_GONE"}
        self.assertEqual(validate(deadline)["termination"]["reason"], "DEADLINE")
        for changes in ({"exit_code": 0}, {"child_exited": False}, {"job_tree_gone": False},
                        {"proof": "TIMEOUT_AFTER_JOB_GONE"}, {"runner_contract": None}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                validate({**ending, **changes})

    def test_tree_recovery_and_removal_require_exact_owned_closure(self):
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"],
            files=[dict(path="meshes/a.nif", bytes=7, sha256=digest(b"payload"), source=dict(kind="BYTES", content=self.ref(b"payload")))]))
        write = self.stage_write("TREE", expected_root_identity=["1", "70"], inventory=self.ref(plan))
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        tree = s7.seal({**self.tree, "root": dict(path=write["path"], identity=["1", "70"])})
        self.content[write["path"] + "/meshes/a.nif"] = b"payload"
        def attempt(tree_value):
            observation = self.tail(write, absent=False, identity=tree_value["root"]["identity"], tree=self.ref(tree_value))
            return self.validate_tail(self.recovery(event, observation, "TREE"), event, observation)
        self.assertEqual(attempt(tree)["kind"], "TREE")
        for changes in ({"root": dict(path=write["path"], identity=["1", "999"])},
                        {"files": [{**tree["files"][0], "path": "meshes/foreign.nif"}]},
                        {"files": [{**tree["files"][0], "bytes": 8}]}):
            with self.subTest(changes=changes), self.assertRaises(s7.InstallError):
                attempt(s7.seal({**tree, **changes}))
        scratch = dict(root=tree["root"], ownership_event=self.ref(event), inventory=self.ref(tree), recovery=None)
        removal = self.event("STAGE_SCRATCH_REMOVE_INTENT", scratch=scratch)
        remaining = s7.seal({**tree, "files": []})
        observation = self.tail(write, absent=False, identity=["1", "70"], tree=self.ref(remaining))
        self.assertEqual(self.validate_tail(self.recovery(removal, observation, "SCRATCH_REMOVE"), removal, observation)["kind"], "SCRATCH_REMOVE")
        changed = s7.seal({**tree, "files": [{**tree["files"][0], "sha256": digest(b"changed")}]})
        observation = self.tail(write, absent=False, identity=["1", "70"], tree=self.ref(changed))
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(removal, observation, "SCRATCH_REMOVE"), removal, observation)

    def test_lease_recovery_refuses_foreign_and_borrowed_absence(self):
        lease = dict(path="C:/fixture/work/new/lease", parent_identity=["1", "23"], bytes=5,
                     sha256=digest(b"lease"), content=self.ref(b"lease"), borrowed=False, parent_receipt=None)
        event = self.event("LEASE_INTENT", lease_intent=lease)
        write = self.stage_write("FILE", path=lease["path"])
        def attempt(data):
            self.content[lease["path"]] = data
            observation = self.tail(write, absent=False, identity=["1", "70"], bytes=len(data), file_sha256=digest(data))
            return self.validate_tail(self.recovery(event, observation, "LEASE"), event, observation)
        self.assertEqual(attempt(b"le")["kind"], "LEASE")
        with self.assertRaises(s7.InstallError):
            attempt(b"foreign")
        borrowed = self.event("LEASE_INTENT", lease_intent={**lease, "borrowed": True, "parent_receipt": self.reference})
        absent = self.tail(write)
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(borrowed, absent, "LEASE"), borrowed, absent)

    def test_slot_release_recovery_preserves_committed_resolution(self):
        pending = s7.seal(dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
            instance=self.intent["instance"], intent=self.intent_ref, intent_document=self.intent,
            entry_receipt_document=self.entry, slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"))
        pending_ref = self.ref(pending)
        resolved = s7.seal(dict(schema="modops.s7-install-resolved.v1", pending=pending_ref, terminal_journal=self.reference,
            post_snapshot=self.reference, view_receipt=self.reference, resolution="COMMITTED"))
        slot = dict(path="C:/fixture/work/new/active.json", identity=["1", "90"])
        release = s7.seal(dict(schema="modops.s7-slot-release.v1", slot=slot, pending=pending_ref, resolved=self.ref(resolved),
            phase="RELEASE_INTENT", previous=None, actor=self.actor, recovery=None, absent=False))
        write = self.stage_write("FILE", path=slot["path"])
        raw = s7.canonical(pending)
        self.content[slot["path"]] = raw
        observation = self.tail(write, absent=False, identity=slot["identity"], bytes=len(raw), file_sha256=digest(raw))
        proof = self.recovery(release, observation, "SLOT_RELEASE")
        before = copy.deepcopy(release)
        self.assertEqual(self.validate_tail(proof, release, observation)["kind"], "SLOT_RELEASE")
        self.assertEqual(release, before)
        foreign = s7.seal({**observation, "identity": ["1", "999"]})
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(release, foreign, "SLOT_RELEASE"), release, foreign)

    def test_pending_clear_and_target_free_acquire_bind_qualified_evidence(self):
        target, ledger = self.intent["instance"], s7_root("ledger", "90")
        qualified = s7.seal(dict(schema="modops.s7-qualified-ledger.v1", instance=target,
                                anchor=s7_root("instance/modops/s7", "91"), ledger=ledger, s5a_qualification=self.reference))
        qualified_ref = self.ref(qualified)
        gate = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="CLEAR", target=target, ledger=ledger,
                           qualification=qualified_ref, reason="CLEAR"))
        self.assertEqual(s7.validate_pending_gate(gate, expected=gate, evidence=self.evidence, name_key=self.name_key,
            stage="install", target=target, expected_qualification=qualified_ref)["state"], "CLEAR")
        changed = s7.seal({**gate, "ledger": s7_root("ledger", "999")})
        with self.assertRaises(s7.InstallError):
            s7.validate_pending_gate(changed, expected=changed, evidence=self.evidence, name_key=self.name_key,
                stage="install", target=target, expected_qualification=qualified_ref)
        no_target = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="NO_TARGET", stage="acquire",
                                sealed_plan=self.reference, authority="NONE"))
        self.assertEqual(s7.validate_pending_gate(no_target, expected=no_target, evidence=self.evidence, name_key=self.name_key,
            stage="acquire", target=None)["state"], "NO_TARGET")
        with self.assertRaises(s7.InstallError):
            s7.validate_pending_gate(no_target, expected=no_target, evidence=self.evidence, name_key=self.name_key, stage="install", target=None)


    def test_extraction_crc_binding_preserves_empty_file_and_rejects_malformed_crc(self):
        entry = dict(path="empty.txt", kind="FILE", bytes=0, crc32=None)
        native = s7.bind_extraction_listing(self.archive, "7Z", [entry], name_key=self.name_key)
        self.assertEqual(native["entries"][0]["crc32"], "00000000")
        zipped = s7.bind_extraction_listing(self.archive, "ZIP", [{**entry, "crc32": 0xabcdef12}], name_key=self.name_key)
        self.assertEqual(zipped["entries"][0]["crc32"], "abcdef12")
        for row in ({**entry, "bytes": 1}, {**entry, "crc32": "BAD"}, {**entry, "crc32": 0}):
            with self.subTest(row=row), self.assertRaises(s7.InstallError):
                s7.bind_extraction_listing(self.archive, "7Z", [row], name_key=self.name_key)
        with self.assertRaises(s7.InstallError):
            s7.bind_extraction_listing(self.archive, "ZIP", [{**entry, "crc32": True}], name_key=self.name_key)

    def test_journal_budget_is_per_archive_not_per_member(self):
        prepared = self.event("PREPARED")
        lease = dict(path="C:/fixture/lease", parent_identity=["1", "10"], bytes=self.reference["bytes"], sha256=self.reference["sha256"],
                     content=self.reference, borrowed=False, parent_receipt=None)
        intent = self.event("LEASE_INTENT", prepared, lease_intent=lease)
        held = self.event("LEASE_HELD", intent, lease_held=dict(intent_event=self.ref(intent), identity=["1", "80"]))
        events = [prepared, intent, held, *self.work_root(held)]
        for i in range(70):
            write = self.event("STAGE_WRITE_INTENT", events[-1], stage_write=self.stage_write(path="C:/fixture/work/new/d" + str(i)))
            events.append(write)
            events.append(self.event("STAGE_WRITTEN", write, created=dict(kind="DIR", path=write["stage_write"]["path"],
                identity=["1", str(1000 + i)], bytes=None, sha256=None, inventory=None)))
        kwargs = dict(intent=self.intent, intent_ref=self.intent_ref, entry_receipt=self.entry_ref,
                      evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(len(s7.validate_install_journal(events, archive_count=2, **kwargs)), 145)
        with self.assertRaises(s7.InstallError):
            s7.validate_install_journal(events, archive_count=1, **kwargs)


    # --- journal coupling: leases, recovery proofs, extraction, scratch and TREE completion -----------------------------
    def journal(self, events, count=1, **extra):
        return s7.validate_install_journal(events, intent=self.intent, intent_ref=self.intent_ref, entry_receipt=self.entry_ref,
                                           evidence=self.evidence, name_key=self.name_key, archive_count=count, **extra)

    def lease(self):
        prepared = self.event("PREPARED")
        spec = dict(path="C:/fixture/work/new/lease", parent_identity=["1", "23"], bytes=5, sha256=digest(b"lease"),
                    content=self.ref(b"lease"), borrowed=False, parent_receipt=None)
        intent = self.event("LEASE_INTENT", prepared, lease_intent=spec)
        held = self.event("LEASE_HELD", intent, lease_held=dict(intent_event=self.ref(intent), identity=["1", "80"]))
        return prepared, intent, held

    def test_journal_lease_pair_precedes_staging_and_release_precedes_resolution(self):
        prepared, lease_intent, held = self.lease()
        release = self.event("LEASE_RELEASE_INTENT", held, lease_held=held["lease_held"])
        released = self.event("LEASE_RELEASED", release, lease_held=held["lease_held"])
        verified = self.event("PRESTAGE_VERIFIED", released)
        resolved = [prepared, lease_intent, held, release, released, verified, self.event("PRESTAGE_RESOLVED", verified)]
        self.assertEqual(self.journal(resolved)[-1]["phase"], "PRESTAGE_RESOLVED")
        unreleased = self.event("PRESTAGE_VERIFIED", held)
        other_held = dict(intent_event=held["lease_held"]["intent_event"], identity=["1", "999"])
        root = self.work_root(held)
        rooted_release = [*root, self.event("LEASE_RELEASE_INTENT", root[1], lease_held=held["lease_held"])]
        rooted_release.append(self.event("LEASE_RELEASED", rooted_release[-1], lease_held=held["lease_held"]))
        cases = {
            "resolution before release": [prepared, lease_intent, held, unreleased, self.event("PRESTAGE_RESOLVED", unreleased)],
            "rollback before release": [prepared, lease_intent, held, self.event("ROLLED_BACK", held)],
            "release names another lease": [prepared, lease_intent, held, self.event("LEASE_RELEASE_INTENT", held, lease_held=other_held)],
            "release carries a recovery proof": [prepared, lease_intent, held, self.event(
                "LEASE_RELEASE_INTENT", held, lease_held=held["lease_held"], intent_recovery=self.reference)],
            "release without a lease": [prepared, self.event("LEASE_RELEASE_INTENT", prepared, lease_held=held["lease_held"])],
            "second lease": [prepared, lease_intent, held, self.event("LEASE_INTENT", held, lease_intent=lease_intent["lease_intent"])],
            "stage write after release": [prepared, lease_intent, held, *rooted_release,
                                          self.event("STAGE_WRITE_INTENT", rooted_release[-1], stage_write=self.stage_write())],
            "stage write without a lease": [prepared, self.event("STAGE_WRITE_INTENT", prepared, stage_write=self.stage_write())],
            "released pair drift": [prepared, lease_intent, held, release, self.event("LEASE_RELEASED", release, lease_held=other_held)]}
        for label, events in cases.items():
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal(events)

    def test_journal_recovery_proofs_bind_open_intent_actor_and_kind(self):
        prepared, lease_intent, held = self.lease()
        path = lease_intent["lease_intent"]["path"]
        write = self.stage_write("FILE", path=path)
        partial = self.tail(write, absent=False, identity=["1", "70"], bytes=2, file_sha256=digest(b"le"))
        proof = self.recovery(lease_intent, partial, "LEASE")
        proof_ref = self.ref(proof)
        aborted = self.event("INTENT_ABORTED", lease_intent, actor=self.next_actor, intent_recovery=proof_ref)
        release = self.event("LEASE_RELEASE_INTENT", aborted, actor=self.next_actor, intent_recovery=proof_ref)
        released = self.event("LEASE_RELEASED", release, actor=self.next_actor, intent_recovery=proof_ref)
        rolled = self.event("ROLLED_BACK", released, actor=self.next_actor)
        self.assertEqual(self.journal([prepared, lease_intent, aborted, release, released, rolled])[-1]["phase"], "ROLLED_BACK")
        absent = self.recovery(lease_intent, self.tail(write), "LEASE")
        aborted_absent = self.event("INTENT_ABORTED", lease_intent, actor=self.next_actor, intent_recovery=self.ref(absent))
        self.assertEqual(self.journal([prepared, lease_intent, aborted_absent, self.event("ROLLED_BACK", aborted_absent, actor=self.next_actor)])[-1]["phase"],
                         "ROLLED_BACK")
        def abort_with(document):
            return [prepared, lease_intent, self.event("INTENT_ABORTED", lease_intent, actor=self.next_actor, intent_recovery=self.ref(document))]
        third = {"installer": {"pid": 125, "creation_filetime": "1001"}, "job": None}
        other_proof = self.recovery(lease_intent, partial, "LEASE", actor=third)
        cases = {
            "abort by the same actor": [prepared, lease_intent, self.event("INTENT_ABORTED", lease_intent, intent_recovery=proof_ref)],
            "proof names another event": abort_with(self.recovery(prepared, partial, "LEASE")),
            "proof of another kind": abort_with(self.recovery(lease_intent, partial, "DIR")),
            "proof by another actor": abort_with(self.recovery(lease_intent, partial, "LEASE", actor=self.actor)),
            "abort without a proof": [prepared, lease_intent, self.event("INTENT_ABORTED", lease_intent, actor=self.next_actor)],
            "partial lease never released": [prepared, lease_intent, aborted, self.event("ROLLED_BACK", aborted, actor=self.next_actor)],
            "release proof is another proof": [prepared, lease_intent, aborted, self.event(
                "LEASE_RELEASE_INTENT", aborted, actor=self.next_actor, intent_recovery=self.ref(other_proof))],
            "release names a held lease": [prepared, lease_intent, aborted, self.event(
                "LEASE_RELEASE_INTENT", aborted, actor=self.next_actor, lease_held=held["lease_held"], intent_recovery=proof_ref)],
            "stage write after abort": [prepared, lease_intent, aborted, self.event(
                "STAGE_WRITE_INTENT", aborted, actor=self.next_actor, stage_write=self.stage_write())]}
        for label, events in cases.items():
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal(events)
        # A dead writer's release tail is completed by a different actor only with its own matching proof.
        release_held = self.event("LEASE_RELEASE_INTENT", held, lease_held=held["lease_held"])
        done = self.recovery(release_held, self.tail(write), "LEASE_RELEASE")
        completed = self.event("LEASE_RELEASED", release_held, actor=self.next_actor, lease_held=held["lease_held"],
                               intent_recovery=self.ref(done))
        base = [prepared, lease_intent, held, release_held]
        self.assertEqual(self.journal(base + [completed, self.event("ROLLED_BACK", completed, actor=self.next_actor)])[-1]["phase"], "ROLLED_BACK")
        wrong_kind = self.recovery(release_held, self.tail(write), "LEASE")
        for label, replacement in (("different actor without proof", dict(actor=self.next_actor)),
                                   ("proof of another kind", dict(actor=self.next_actor, intent_recovery=self.ref(wrong_kind)))):
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal(base + [self.event("LEASE_RELEASED", release_held, lease_held=held["lease_held"], **replacement)])

    def extraction_prefix(self):
        prepared, lease_intent, held = self.lease()
        root_path = self.tree["root"]["path"]
        root_write, root_done = self.work_root(held)
        write = self.event("STAGE_WRITE_INTENT", root_done, stage_write=self.stage_write(path=root_path))
        written = self.event("STAGE_WRITTEN", write, created=dict(kind="DIR", path=root_path, identity=self.tree["root"]["identity"],
                                                                 bytes=None, sha256=None, inventory=None))
        started = self.event("STAGE_EXTRACT_INTENT", written, extract_intent=self.extract)
        return [prepared, lease_intent, held, root_write, root_done, write, written, started]

    def partial_tree(self):
        return s7.seal({**self.tree, "files": [{**self.tree["files"][0], "bytes": 0, "sha256": digest(b""), "crc32": "00000000"}]})

    def scratch(self, owner, inventory=None, tree=None):
        return dict(root=(tree or self.tree)["root"], ownership_event=self.ref(owner), inventory=self.ref(inventory or tree or self.tree), recovery=None)

    def test_journal_extraction_outcome_matches_listing_root_and_scratch_ownership(self):
        prefix = self.extraction_prefix()
        started = prefix[-1]
        extracted = self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(self.tree)))
        scratch = self.scratch(extracted)
        remove = self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=scratch)
        removed = self.event("STAGE_SCRATCH_REMOVED", remove, scratch=scratch)
        self.assertEqual(self.journal([*prefix, extracted, remove, removed])[-1]["phase"], "STAGE_SCRATCH_REMOVED")
        incomplete = s7.seal({**self.tree, "files": []})
        foreign_root = s7.seal({**self.tree, "root": s7_root("work/new/elsewhere", "99")})
        outsider = self.event("STAGE_EXTRACTED", prefix[-2], extracted=dict(intent_event=self.ref(started), inventory=self.ref(self.tree)))
        wrong_phase = self.scratch(prefix[-2])
        short = self.scratch(extracted, tree=self.tree)
        short["inventory"] = self.ref(incomplete)
        cases = {
            "extraction root never created": [*prefix[:-1], self.event("STAGE_EXTRACT_INTENT", prefix[-2], extract_intent={
                **self.extract, "root": s7_root("work/new/other", "98")})],
            "extraction root identity drift": [*prefix[:-1], self.event("STAGE_EXTRACT_INTENT", prefix[-2], extract_intent={
                **self.extract, "root": s7_root("work/new/extract", "98")})],
            "incomplete extraction": [*prefix, self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(incomplete)))],
            "extraction root drift": [*prefix, self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(foreign_root)))],
            "scratch owner outside the prefix": [*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=self.scratch(outsider))],
            "scratch owner is not an owning event": [*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=wrong_phase)],
            "scratch inventory is not the owned inventory": [*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=short)],
            "scratch removed twice": [*prefix, extracted, remove, removed, self.event("STAGE_SCRATCH_REMOVE_INTENT", removed, scratch=scratch)]}
        for label, events in cases.items():
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal(events)

    def test_journal_extraction_abort_forms_require_matching_proof(self):
        prefix = self.extraction_prefix()
        started = prefix[-1]
        partial = self.partial_tree()
        zip_abort = dict(intent_event=self.ref(started), inventory=self.ref(partial), termination=dict(
            backend="ZIP_STDLIB", reason="ZIP_RAISED", original_code="BadZipFile", exit_code=None,
            proof="ZIP_UNWOUND", runner_contract=None, child_exited=None, job_tree_gone=None))
        aborted = self.event("STAGE_EXTRACT_ABORTED", started, extract_aborted=zip_abort)
        owner_scratch = self.scratch(aborted, tree=partial)
        remove = self.event("STAGE_SCRATCH_REMOVE_INTENT", aborted, scratch=owner_scratch)
        accepted = [*prefix, aborted, remove, self.event("STAGE_SCRATCH_REMOVED", remove, scratch=owner_scratch)]
        self.assertEqual(self.journal(accepted)[-1]["phase"], "STAGE_SCRATCH_REMOVED")
        with self.assertRaises(s7.InstallError):
            self.journal([*prefix, aborted, self.event("STAGING_COMPLETE", aborted)])
        with self.assertRaises(s7.InstallError):
            self.journal([*prefix, aborted, self.event("STAGE_EXTRACT_INTENT", aborted, extract_intent=self.extract)])
        unlisted = s7.seal({**partial, "files": [{**partial["files"][0], "path": "meshes/foreign.nif"}]})
        unproven = {**zip_abort, "termination": {**zip_abort["termination"], "original_code": "CLEANUP_UNPROVEN"}}
        for label, document in (("unlisted node", {**zip_abort, "inventory": self.ref(unlisted)}), ("unproven cleanup", unproven)):
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal([*prefix, self.event("STAGE_EXTRACT_ABORTED", started, extract_aborted=document)])
        # The same abort recovered by a different process needs its own matching gone proof.
        recovered = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=self.ref(started), source_outcome=None,
            backend="ZIP_STDLIB", installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()),
            job=None, job_state=None, job_members=None, job_query=None))
        recovered_abort = dict(intent_event=self.ref(started), inventory=self.ref(partial), termination=recovered)
        by_recoverer = self.event("STAGE_EXTRACT_ABORTED", started, actor=self.next_actor, extract_aborted=recovered_abort)
        self.assertEqual(self.journal([*prefix, by_recoverer])[-1]["actor"], self.next_actor)
        with self.assertRaises(s7.InstallError):
            self.journal([*prefix, self.event("STAGE_EXTRACT_ABORTED", started, extract_aborted=recovered_abort)])
        with self.assertRaises(s7.InstallError):
            self.journal([*prefix, self.event("STAGE_EXTRACT_ABORTED", started, actor=self.next_actor, extract_aborted=zip_abort)])

    def test_journal_native_abort_requires_the_admitted_runner_contract(self):
        runner, _ = self.runner()
        runner_ref = self.ref(runner)
        job = dict(name="Global\\SkyrimModOps.S7.Extract.instance.archive.nonce", nonce="nonce",
                   created_new=True, kill_on_close=True, breakaway=False, active_limit=1)
        native = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        actor = {**self.actor, "job": job}
        prefix = self.extraction_prefix()[:-1]
        started = self.event("STAGE_EXTRACT_INTENT", prefix[-1], actor=actor, extract_intent=native)
        termination = dict(backend="SEVEN_ZIP", reason="NONZERO_EXIT", original_code="INSTALL_NATIVE_FAILED", exit_code=2,
                           proof="RETURN_AFTER_JOB_GONE", runner_contract=runner_ref, child_exited=True, job_tree_gone=True)
        aborted = self.event("STAGE_EXTRACT_ABORTED", started, actor=actor, extract_aborted=dict(
            intent_event=self.ref(started), inventory=self.ref(self.partial_tree()), termination=termination))
        events = [*prefix, started, aborted]
        self.assertEqual(self.journal(events, runner_contract=runner_ref)[-1]["phase"], "STAGE_EXTRACT_ABORTED")
        for label, kwargs in (("no admitted contract", {}), ("another contract", dict(runner_contract=self.ref(s7.seal({**runner, "scope": "SYNTHETIC_ONLY"}))))):
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal(events, **kwargs)

    def test_journal_tree_completion_equals_the_prebound_plan_and_exclusive_root(self):
        prepared, lease_intent, held = self.lease()
        path, identity = "C:/fixture/work/new/mod", ["1", "71"]
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"], files=[dict(
            path="meshes/a.nif", bytes=7, sha256=digest(b"payload"), source=dict(kind="BYTES", content=self.ref(b"payload")))]))
        work_write, work_done = self.work_root(held)
        root_write = self.event("STAGE_WRITE_INTENT", work_done, stage_write=self.stage_write(path=path))
        root_made = self.event("STAGE_WRITTEN", root_write, created=dict(kind="DIR", path=path, identity=identity, bytes=None, sha256=None, inventory=None))
        write = self.stage_write("TREE", path=path, expected_root_identity=identity, inventory=self.ref(plan))
        tree_write = self.event("STAGE_WRITE_INTENT", root_made, stage_write=write)
        base = [prepared, lease_intent, held, work_write, work_done, root_write, root_made, tree_write]
        def inventory(**changes):
            document = {**self.tree, "root": dict(path=path, identity=identity), **changes}
            return s7.seal(document)
        def completed(tree_inventory, written_identity=identity):
            return self.event("STAGE_WRITTEN", tree_write, created=dict(kind="TREE", path=path, identity=written_identity,
                                                                         bytes=None, sha256=None, inventory=self.ref(tree_inventory)))
        self.assertEqual(self.journal([*base, completed(inventory())])[-1]["phase"], "STAGE_WRITTEN")
        file_row = self.tree["files"][0]
        cases = {"missing planned file": inventory(files=[]),
                 "file bytes differ": inventory(files=[{**file_row, "sha256": digest(b"changed")}]),
                 "file size differs": inventory(files=[{**file_row, "bytes": 8}]),
                 "unplanned directory": inventory(dirs=self.tree["dirs"] + [dict(path="extra", identity=["1", "43"])]),
                 "unplanned file": inventory(files=[file_row, {**file_row, "path": "extra.txt"}]),
                 "different root": s7.seal({**inventory(), "root": dict(path=path, identity=["1", "72"])})}
        for label, tree_inventory in cases.items():
            with self.subTest(label), self.assertRaises(s7.InstallError):
                self.journal([*base, completed(tree_inventory)])
        with self.assertRaises(s7.InstallError):
            self.journal([prepared, lease_intent, held, work_write, work_done, self.event("STAGE_WRITE_INTENT", work_done, stage_write=write)])
        with self.assertRaises(s7.InstallError):
            self.journal([*base[:-1], self.event("STAGE_WRITE_INTENT", root_made, stage_write={**write, "expected_root_identity": ["1", "72"]})])

    def test_journal_binds_the_exact_intent_and_entry_receipt(self):
        prepared = self.event("PREPARED")
        self.assertEqual(len(self.journal([prepared])), 1)
        other_intent = s7.seal({**self.intent, "new_work_root": "C:/fixture/work/other"})
        unbound = s7.seal({**self.entry, "evidence_sha256": digest(b"another intent")})
        other_run = s7.seal({**self.entry, "run_id": "other"})
        with self.assertRaises(s7.InstallError):
            s7.validate_install_journal([prepared], intent=other_intent, intent_ref=self.intent_ref, entry_receipt=self.entry_ref,
                                        evidence=self.evidence, name_key=self.name_key, archive_count=1)
        for label, document in (("entry evidence", unbound), ("entry run", other_run)):
            with self.subTest(label), self.assertRaises(s7.InstallError):
                s7.validate_install_journal([self.event("PREPARED", entry_receipt=self.ref(document))], intent=self.intent, intent_ref=self.intent_ref,
                                            entry_receipt=self.ref(document), evidence=self.evidence, name_key=self.name_key, archive_count=1)

    # --- closed-document semantics and fail-closed input handling ------------------------------------------------------
    def test_closed_documents_carry_their_semantic_invariants(self):
        def invalid(spec, document):
            with self.assertRaises(s7.InstallError):
                s7._check(document, spec)
        pending = self.ref(self.entry)
        resolved = dict(schema="modops.s7-install-resolved.v1", pending=pending, terminal_journal=self.reference,
                        post_snapshot=self.reference, view_receipt=self.reference, resolution="COMMITTED")
        s7._check(s7.seal(resolved), "Resolved")
        s7._check(s7.seal({**resolved, "view_receipt": None, "resolution": "ROLLED_BACK"}), "Resolved")
        invalid("Resolved", s7.seal({**resolved, "view_receipt": None}))
        for resolution in ("ROLLED_BACK", "NO_STAGE"):
            invalid("Resolved", s7.seal({**resolved, "resolution": resolution}))
        slot = dict(schema="modops.s7-slot-release.v1", slot=dict(path="C:/fixture/work/active.json", identity=["1", "90"]), pending=pending,
                    resolved=self.reference, phase="RELEASE_INTENT", previous=None, actor=self.actor, recovery=None, absent=False)
        s7._check(s7.seal(slot), "SlotRelease")
        s7._check(s7.seal({**slot, "phase": "RELEASED", "previous": self.reference, "absent": True}), "SlotRelease")
        for changes in ({"absent": True}, {"previous": self.reference}, {"phase": "RELEASED", "previous": self.reference},
                        {"phase": "RELEASED", "absent": True}):
            invalid("SlotRelease", s7.seal({**slot, **changes}))
        write = self.stage_write("FILE", path="C:/fixture/work/new/f")
        present = self.tail(write, absent=False, identity=["1", "70"], bytes=1, file_sha256=digest())
        s7._check(present, "TailSnapshot")
        for changes in ({"absent": True}, {"tree": self.reference}, {"file_sha256": None}, {"identity": None}):
            invalid("TailSnapshot", s7.seal({**present, **changes}))
        directory = self.tail(self.stage_write(), absent=False, identity=["1", "70"], tree=self.reference)
        s7._check(directory, "TailSnapshot")
        for changes in ({"bytes": 1}, {"file_sha256": digest()}, {"tree": None}):
            invalid("TailSnapshot", s7.seal({**directory, **changes}))
        invalid("TailSnapshot", s7.seal({**self.tail(write), "bytes": 0}))
        rows = self.category["rows"]
        s7._check(self.category, "CategoryMap")
        for label, changed in (("unsorted", dict(rows=rows[::-1])), ("duplicate", dict(rows=[rows[0], rows[0]])),
                               ("primary is not a member", dict(rows=[{**rows[0], "primary_category_id": 99}, rows[1]])),
                               ("empty membership", dict(rows=[{**rows[0], "category_ids": []}, rows[1]])),
                               ("unsorted ids", dict(rows=[rows[0], {**rows[1], "category_ids": [9, 3]}])),
                               ("taxonomy drift", dict(taxonomy_sha256=digest(b"other taxonomy")))):
            with self.subTest(label):
                invalid("CategoryMap", s7.seal({**self.category, **changed}))

    def test_winner_map_documents_must_name_the_highest_enabled_provider(self):
        providers = [dict(kind="MOD", id="visual", file=s7_file("a.dds", b"a"), enabled=False, asset_rank=0),
                     dict(kind="MOD", id="core", file=s7_file("a.dds", b"b"), enabled=True, asset_rank=1),
                     dict(kind="BASE", id="base", file=s7_file("a.dds", b"c"), enabled=False, asset_rank=None)]
        winners = s7.build_file_winner_map(providers, ["visual", "core"], plan_sha256=digest(), modlist_sha256=digest(),
                                           base_inventory=self.reference, name_key=self.name_key)
        entry = winners["entries"][0]
        self.assertEqual((entry["winner"], entry["state"]), (1, "BOUND_LOOSE"))
        s7._check(winners, "WinnerMap")
        def invalid(**changes):
            with self.assertRaises(s7.InstallError):
                s7._check(s7.seal({**winners, "entries": [{**entry, **changes}]}), "WinnerMap")
        invalid(winner=2)
        invalid(winner=0)
        invalid(winner=None)
        invalid(state="UNKNOWN")
        invalid(state="FILE_FOLDER_CLASH", winner=None)
        invalid(providers=[])
        invalid(providers=[providers[1], providers[0], providers[2]], winner=0)
        invalid(providers=[providers[0], providers[2], providers[1]])
        invalid(providers=[providers[0], {**providers[1], "kind": "OVERWRITE", "asset_rank": None}, providers[2]])
        invalid(providers=[providers[0], {**providers[1], "asset_rank": 0}, providers[2]])
        with self.assertRaises(s7.InstallError):
            s7._check(s7.seal({**winners, "entries": [entry, entry]}), "WinnerMap")
        none_enabled = s7.build_file_winner_map([{**p, "enabled": False} for p in providers], ["visual", "core"], plan_sha256=digest(),
                                                modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key)
        self.assertEqual((none_enabled["entries"][0]["winner"], none_enabled["entries"][0]["state"]), (None, "UNKNOWN"))
        s7._check(none_enabled, "WinnerMap")
        with self.assertRaises(s7.InstallError):
            s7._check(s7.seal({**none_enabled, "entries": [{**none_enabled["entries"][0], "winner": 0}]}), "WinnerMap")

    def test_staged_binding_binds_taxonomy_plan_and_selected_mods(self):
        binding = self.staged()
        def validate(**changes):
            value = s7.seal({**binding, **changes})
            return s7.validate_staged_binding(value, intent=self.intent, expected=value, evidence=self.evidence, name_key=self.name_key)
        fomod = s7.seal(dict(schema="modops.s7-fomod-binding.v1", plan_sha256=digest(), candidate_id="visual",
            archive_sha256=digest(b"archive"), mode="none", module_config_sha256=None, answers=[],
            mapping=[], runtime_row_sha256=digest(b"runtime"), environment_sha256=digest(b"environment")))
        self.assertEqual(len(validate(fomod=[self.ref(fomod)])["fomod"]), 1)
        changed_file = s7_file("categories.dat", b"another categories file")
        one_mod = self.category_map(selected=["core"], features={"core": ["utility"]})
        other_taxonomy = self.category_map(categories_file=changed_file, expected_categories_file=changed_file)
        other_plan = self.category_map(plan_sha256=digest(b"another plan"))
        cases = {"categories.dat is not the Intent file": dict(categories=self.ref(other_taxonomy)),
                 "category map misses a selected mod": dict(categories=self.ref(one_mod)),
                 "category map binds another plan": dict(categories=self.ref(other_plan)),
                 "FOMOD binds another plan": dict(fomod=[self.ref(s7.seal({**fomod, "plan_sha256": digest(b"another plan")}))]),
                 "FOMOD for an unselected candidate": dict(fomod=[self.ref(s7.seal({**fomod, "candidate_id": "unselected"}))]),
                 "FOMOD binding repeated": dict(fomod=[self.ref(fomod), self.ref(fomod)])}
        for label, changes in cases.items():
            with self.subTest(label), self.assertRaises(s7.InstallError):
                validate(**changes)

    def test_pending_gate_witnesses_follow_the_literal_chain_and_anchor_is_fixed(self):
        target = self.intent["instance"]
        modops = s7_root("instance/modops", "95")
        def absent(namespace, qualification):
            return s7.seal(dict(schema="modops.s7-pending-gate.v1", state="NO_S7_LEDGER", target=target, authority="NONE",
                                ledger_namespace=namespace, qualification=qualification))
        def validate(gate):
            return s7.validate_pending_gate(gate, expected=gate, evidence=self.evidence, name_key=self.name_key, stage="install", target=target)
        deeper = absent(dict(path="modops/s7", ancestor=modops, absent_component="s7"),
                        dict(path="modops/s5a-qualification.json", ancestor=modops, absent_component="s5a-qualification.json"))
        self.assertEqual(validate(deeper)["state"], "NO_S7_LEDGER")
        top = dict(path="modops/s5a-qualification.json", ancestor=target, absent_component="modops")
        for label, namespace in (("component below the ancestor", dict(path="modops/s7", ancestor=target, absent_component="s7")),
                                 ("ancestor off the chain", dict(path="modops/s7", ancestor=s7_root("instance/other", "96"), absent_component="s7")),
                                 ("ancestor deeper than the path", dict(path="modops/s7", ancestor=s7_root("instance/modops/s7/x", "97"), absent_component="x")),
                                 ("ancestor outside the target", dict(path="modops/s7", ancestor=s7_root("elsewhere", "98"), absent_component="modops"))):
            with self.subTest(label), self.assertRaises(s7.InstallError):
                validate(absent(namespace, top))
        ledger = s7_root("ledger", "90")
        qualified_ref = None
        for label, anchor in (("fixed", s7_root("instance/modops/s7", "91")), ("elsewhere", s7_root("instance/modops/other", "91")),
                              ("ledger root", s7_root("instance", "91"))):
            binding = s7.seal(dict(schema="modops.s7-qualified-ledger.v1", instance=target, anchor=anchor, ledger=ledger, s5a_qualification=self.reference))
            qualified_ref = self.ref(binding)
            gate = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="CLEAR", target=target, ledger=ledger, qualification=qualified_ref, reason="CLEAR"))
            def clear():
                return s7.validate_pending_gate(gate, expected=gate, evidence=self.evidence, name_key=self.name_key, stage="install",
                                                target=target, expected_qualification=qualified_ref)
            if label == "fixed":
                self.assertEqual(clear()["state"], "CLEAR")
            else:
                with self.subTest(label), self.assertRaises(s7.InstallError):
                    clear()

    def test_pending_temp_journal_binds_the_entry_receipt_to_its_intent(self):
        def pending_with(entry):
            return s7.seal(dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
                instance=self.intent["instance"], intent=self.intent_ref, intent_document=self.intent,
                entry_receipt_document=entry, slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"))
        def prepared(pending):
            raw = s7.canonical(pending)
            ledger = s7_root("ledger", "90")
            return ledger, [s7.seal(dict(schema="modops.s7-pending-temp.v1", instance=self.intent["instance"], operation_id="operation",
                temp=dict(path=ledger["path"] + "/" + pending["slot_source"], identity=["1", "91"], bytes=len(raw), sha256=digest(raw)),
                creator=dict(pid=123, creation_time=999), pending_document=pending, phase="TEMP_PREPARED", previous=None, absent=False))]
        ledger, events = prepared(pending_with(self.entry))
        self.assertEqual(len(s7.validate_pending_temp_journal(events, evidence=self.evidence, ledger=ledger, name_key=self.name_key)), 1)
        exact_bytes = s7.seal({**self.entry, "evidence_sha256": hashlib.sha256(s7.canonical(self.intent)).hexdigest()})
        ledger, events = prepared(pending_with(exact_bytes))
        self.assertEqual(len(s7.validate_pending_temp_journal(events, evidence=self.evidence, ledger=ledger, name_key=self.name_key)), 1)
        for label, entry in (("another intent", s7.seal({**self.entry, "evidence_sha256": digest(b"another intent")})),
                             ("another run", s7.seal({**self.entry, "run_id": "other"}))):
            ledger, events = prepared(pending_with(entry))
            with self.subTest(label), self.assertRaises(s7.InstallError):
                s7.validate_pending_temp_journal(events, evidence=self.evidence, ledger=ledger, name_key=self.name_key)

    def test_intent_recovery_tolerates_separator_spelling_and_refuses_a_vanished_tree_root(self):
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"], files=[]))
        write = self.stage_write(inventory=self.ref(plan))
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        tree = s7.seal({**self.tree, "root": {"path": write["path"], "identity": ["1", "70"]}, "files": []})
        spelled = self.tail(write, absent=False, identity=["1", "70"], tree=self.ref(tree))
        spelled = s7.seal({**spelled, "path": write["path"].replace("/", "\\"), "parent": {**spelled["parent"], "path": spelled["parent"]["path"].replace("/", "\\")}})
        self.assertEqual(self.validate_tail(self.recovery(event, spelled), event, spelled)["kind"], "DIR")
        tree_write = self.stage_write("TREE", expected_root_identity=["1", "70"], inventory=self.ref(plan))
        tree_event = self.event("STAGE_WRITE_INTENT", stage_write=tree_write)
        vanished = self.tail(tree_write)
        with self.assertRaises(s7.InstallError):
            self.validate_tail(self.recovery(tree_event, vanished, "TREE"), tree_event, vanished)

    def test_malformed_observations_are_refusals_not_leaked_exceptions(self):
        listing_args = dict(archive=self.archive, name_key=None)
        fomod = s7.seal(dict(schema="modops.s7-fomod-binding.v1", plan_sha256=digest(), candidate_id="visual",
            archive_sha256=digest(b"archive"), mode="answers", module_config_sha256=digest(b"xml"),
            answers=[dict(step="Main", group="Style", selected=["Blue"], explicit_none=False)], mapping=[],
            runtime_row_sha256=digest(b"runtime"), environment_sha256=digest(b"environment")))
        handoff = s7.seal(dict(schema="modops.s7-installer-handoff.v1", run_id="run", trial_id="trial", plan=self.reference,
            candidate_id="visual", community="fixture", author="a", page_url="https://example.invalid/m", release="1", file_id="1",
            version="1", archive_name="a.zip", destination="C:/fixture/destination", expected=self.reference, observed=None,
            module_config_sha256=digest(b"xml"), unresolved_groups=[], reason="r", required_action="a", authority="NONE"))
        binding = self.staged()
        receipt = self.receipt(binding)
        calls = {
            "contract without a name key": lambda: s7.validate_install_contract(self.intent, expected=self.intent, evidence=self.evidence, name_key=None),
            "contract evidence": lambda: s7.validate_install_contract(self.intent, expected=self.intent, evidence=[], name_key=self.name_key),
            "category features": lambda: self.category_map(features={"visual": None, "core": ["utility"]}),
            "category taxonomy": lambda: self.category_map(categories={"User Interface": "x"}),
            "winner providers": lambda: s7.build_file_winner_map(None, [], plan_sha256=digest(), modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key),
            "fomod groups with unhashable names": lambda: s7.bind_fomod_answers(fomod, sealed_binding=fomod, name_key=self.name_key, handoff=handoff, groups=[
                dict(step=["Main"], group="Style", options=["Blue"], required=[], minimum=1, maximum=1, conditions_known=True)]),
            "listing without a name key": lambda: s7.validate_extraction_listing(self.listing, **listing_args),
            "listing binder rows": lambda: s7.bind_extraction_listing(self.archive, "ZIP", [None], name_key=self.name_key),
            "journal events": lambda: self.journal([None]),
            "journal archive count": lambda: self.journal([self.event("PREPARED")], count=None),
            "staged binding evidence": lambda: s7.validate_staged_binding(binding, intent=self.intent, expected=binding, evidence=None, name_key=self.name_key),
            "receipt game inventory": lambda: s7.validate_s7_receipt(receipt, binding=binding, expected=receipt, evidence=self.evidence, name_key=self.name_key, game_inventory=None),
            "runner current": lambda: s7.validate_runner_contract(self.runner()[0], current=None, evidence=self.evidence),
            "pending gate": lambda: s7.validate_pending_gate(None, expected=None, evidence=self.evidence, name_key=self.name_key, stage="install", target=None),
            "pending temp journal": lambda: s7.validate_pending_temp_journal([None], evidence=self.evidence, ledger=s7_root("ledger", "90"), name_key=self.name_key),
        }
        for label, call in calls.items():
            with self.subTest(label), self.assertRaises(Exception) as caught:
                call()
            self.assertIsInstance(caught.exception, s7.InstallError)


    # --- primitives, canonical bytes and evidence references -----------------------------------------------------------
    def test_closed_primitives_reject_every_malformed_value(self):
        long_path = "/".join(["a" * 200] * 6)
        cases = {
            "U": ([0, 5, 2 ** 63 - 1], [-1, True, 1.0, "1", 2 ** 63, None]),
            "P": ([1, 7], [0, -1, True, "1"]),
            "N": ([-5, 0, 5], [True, 2 ** 63, -2 ** 63 - 1, "1"]),
            "I": ([["0", "0"], ["1", "123"]], [["01", "2"], ["1"], ["1", "2", "3"], [1, 2], "12", ["-1", "2"], ["1", "1" * 40]]),
            "FT": (["1", "123456789"], ["0", "01", str(2 ** 64), "-1", 1, "1.5"]),
            "B": ([True, False], [1, 0, None, "true"]),
            "T": ([True], [False, 1]),
            "F": ([False], [True, 0]),
            "H": (["a" * 64, "0" * 64], ["a" * 63, "A" * 64, "g" * 64, "a" * 65, 1, None]),
            "C": (["a" * 40], ["a" * 39, "A" * 40, "a" * 41]),
            "CRC": (["abcdef12"], ["ABCDEF12", "abcdef1", "abcdef123", "zzzzzzzz"]),
            "ID": (["a", "A1_b.c-d", "a" * 128], ["", "-a", "a b", "a" * 129, "\u00fc", 1, ".a"]),
            "S": (["x", "a b", "\u00e9"], ["", "a\n", "x" * 4097, 1, None]),
            "R": (["a", "a/b", "dir/file.txt", "a~1"], ["", "/a", "a/", "a//b", "../a", "a/./b", "a\\b", "con", "NUL.txt", "a.", "a ", "a:b", "a*",
                                                          "COM1", "lpt\u00b2", "x" * 256, long_path, 1, "a\x01"]),
            "W": (["a/b", "ab~x"], ["a~1", "dir~2/x", "con"]),
            "A": (["C:/x", "D:\\y\\z"], ["x", "C:", "\\\\srv\\share\\x", "C:/", "C:/x/../y", "C:/a:b", "C:/PROGRA~1/x", 5]),
            "=1": ([1], [True, 2, "1"]),
            "=ZIP|7Z|RAR": (["ZIP", "RAR"], ["zip", "ZIP|7Z", 1, None]),
            "Phase": (["PREPARED", "ROLLBACK_FAILED"], ["NOPE", 1]),
            "Code": (["S7_DEFER", "ROLLBACK_FAILED"], ["BAD", None]),
            "H?": ([None, "a" * 64], ["x"]),
            "S[]": ([[], ["x"] * 4096], [["x"] * 4097, "x", None, [1]]),
            "W[]": ([["a"] * 200000], [["a"] * 200001, [".."]]),
            "Ref": ([dict(path="a", bytes=1, sha256="0" * 64)], [None, [], dict(path="a", bytes=1), dict(path="a", bytes=1, sha256="0" * 64, extra=1)]),
        }
        for spec, (good, bad) in cases.items():
            for value in good:
                with self.subTest(spec=spec, good=str(value)[:40]):
                    s7._check(value, spec)
            for value in bad:
                with self.subTest(spec=spec, bad=str(value)[:40]):
                    self.refused(lambda: s7._check(value, spec), "")
        source = dict(kind="BYTES", content=self.reference)
        s7._check(source, "ContentSource")
        for value in (None, dict(kind="LINK"), dict(kind="BYTES"), dict(kind="FILE", root=s7_root("x"), file=s7_file("a"), extra=1)):
            with self.subTest(source=str(value)[:40]):
                self.refused(lambda: s7._check(value, "ContentSource"), "")
        stale = {**self.intent, "run_id": "other"}
        self.refused(lambda: s7._check(stale, "Intent"), "self hash")
        aborted = dict(intent_event=self.reference, inventory=self.reference, termination=None)
        self.refused(lambda: s7._check(aborted, "ExtractAborted"), "")

    def test_canonical_documents_and_evidence_references_are_exact(self):
        self.assertEqual(s7.canonical({"b": 1, "a": [True, None, "\u00e9"]}), b'{"a":[true,null,"\xc3\xa9"],"b":1}')
        deep = []
        for _ in range(66):
            deep = [deep]
        for label, value in (("float", {"x": 1.5}), ("integer key", {1: 2}), ("set", {"x": {1}}), ("nesting", deep), ("bytes", {"x": b"y"})):
            with self.subTest(label):
                self.refused(lambda: s7.canonical(value), "")
        s7.canonical([[[]]] * 3)
        document = dict(path="a", bytes=1, sha256="0" * 64)
        data = s7.canonical(document)
        def ref(payload, **updates):
            return {"path": "doc.json", "bytes": len(payload), "sha256": digest(payload), **updates}
        self.assertEqual(s7._resolve(ref(data), {"doc.json": data}, "Ref"), document)
        self.assertEqual(s7._resolve(ref(data), {"doc.json": data}), data)
        spaced = b'{"bytes": 1, "path": "a", "sha256": "' + b"0" * 64 + b'"}'
        duplicate = b'{"bytes":1,"bytes":1,"path":"a","sha256":"' + b"0" * 64 + b'"}'
        cases = {
            "evidence is not a map": (ref(data), [data], "missing evidence"),
            "absent path": (ref(data), {"other.json": data}, "missing evidence"),
            "reference path": (ref(data, path="../doc.json"), {"../doc.json": data}, ""),
            "size drift": (ref(data, bytes=len(data) + 1), {"doc.json": data}, "reference bytes"),
            "hash drift": (ref(data, sha256="1" * 64), {"doc.json": data}, "reference bytes"),
            "not bytes": (ref(data), {"doc.json": data.decode()}, "reference bytes"),
            "noncanonical bytes": (ref(spaced), {"doc.json": spaced}, "noncanonical"),
            "duplicate keys": (ref(duplicate), {"doc.json": duplicate}, "duplicate JSON key"),
            "invalid utf-8": (ref(b"\xff"), {"doc.json": b"\xff"}, "invalid JSON"),
            "not json": (ref(b"{"), {"doc.json": b"{"}, "invalid JSON"),
            "oversize": (ref(b"", bytes=64 * 1024 * 1024 + 1), {"doc.json": b"x" * (64 * 1024 * 1024 + 1)}, "reference bytes"),
        }
        for label, (reference, evidence, detail) in cases.items():
            with self.subTest(label):
                self.refused(lambda: s7._resolve(reference, evidence, "Ref"), detail)
        self.refused(lambda: s7._resolve(ref(data), {"doc.json": data}, "Intent"), "")
        for label, rows, field, detail in (("duplicate", ["a", "a"], "", "duplicate/colliding"), ("collision", ["a", "A"], "", "duplicate/colliding"),
                                           ("not a list", "ab", "", "bounded observations"), ("too many", ["a"] * 200001, "", "bounded observations"),
                                           ("missing field", [{"x": 1}], "x2", "observation field"), ("not a row", [1], "x", "observation field")):
            with self.subTest(label):
                self.refused(lambda: s7._unique(rows, field, self.name_key), detail)
        self.assertEqual(list(s7._unique([{"x": "a"}, {"x": "b"}], "x", self.name_key)), ["A", "B"])
        for label, dirs, files, detail in (("clash", ["a"], [{"path": "A"}], "file/folder clash"), ("missing parent", [], [{"path": "a/b"}], "missing directory closure"),
                                           ("missing grandparent", ["a/b"], [], "missing directory closure"), ("duplicate", ["a", "A"], [], "duplicate/colliding")):
            with self.subTest(label):
                self.refused(lambda: s7._closure(dirs, files, self.name_key), detail)
        self.assertEqual(sorted(s7._closure(["a", "a/b"], [{"path": "a/b/c"}], self.name_key)[0]), ["A", "A/B"])

    # --- Intent contract, FOMOD, winner builder and listing binder families ----------------------------------------------
    def test_install_contract_refuses_each_unsafe_root_binding_and_destination(self):
        def contract(**changes):
            value = s7.seal({**self.intent, **changes})
            return s7.validate_install_contract(value, expected=value, evidence=self.evidence, name_key=self.name_key)
        self.assertEqual(contract()["operation_id"], "operation")
        inside = dict(instance=s7_root("work/new/inst", "10"), mods_root=s7_root("work/new/inst/mods", "20"),
                      profiles_root=s7_root("work/new/inst/profiles", "21"))
        for label, changes, detail in (
                ("work root outside its parent", dict(new_work_root="C:/other/work/new"), "work parent"),
                ("work root equals its parent", dict(new_work_root="C:/fixture/work"), "work parent"),
                ("work inside the instance", dict(work_parent=s7_root("instance/work", "22"), new_work_root="C:/fixture/instance/work/new"), "work overlaps instance"),
                ("work inside the mods root", dict(instance=s7_root("other-instance", "10"), work_parent=s7_root("instance/mods/w", "22"),
                                                  new_work_root="C:/fixture/instance/mods/w/new"), "work overlaps instance"),
                ("work inside the profiles root", dict(instance=s7_root("other-instance", "10"), work_parent=s7_root("instance/profiles/w", "22"),
                                                       new_work_root="C:/fixture/instance/profiles/w/new"), "work overlaps instance"),
                ("instance inside the work root", inside, "work overlaps instance"),
                ("mods root outside the instance", dict(mods_root=s7_root("elsewhere/mods", "20")), "instance roots"),
                ("profiles root outside the instance", dict(profiles_root=s7_root("elsewhere/profiles", "21")), "instance roots"),
                ("mods root equals the instance", dict(mods_root=s7_root("instance", "20")), "instance roots"),
                ("no selected mods", dict(new_mod_paths=[]), "selected mods bound"),
                ("mod path nested", dict(new_mod_paths=["mods/a/b"]), "new destination namespace"),
                ("mod path in profiles", dict(new_mod_paths=["profiles/a"]), "new destination namespace"),
                ("profile in mods", dict(new_profile_path="mods/trial"), "new destination namespace"),
                ("profile nested", dict(new_profile_path="profiles/a/b"), "new destination namespace"),
                ("colliding mods", dict(new_mod_paths=["mods/core", "mods/CORE"]), "duplicate/colliding"),
                ("short-name alias work root", dict(new_work_root="C:/fixture/work/PROGRA~1"), "short-name alias"),
                ("UNC work root", dict(new_work_root="\\\\server\\share\\work\\new"), "qualified local absolute")):
            with self.subTest(label):
                self.refused(lambda: contract(**changes), detail)

    def test_every_intent_binding_must_resolve_to_its_exact_bytes(self):
        missing = {"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}
        keys = [("bindings", name) for name in "plan seal acquisition qualification runtime_row toolchain policy amendment consent instance_doc formal_baseline".split()]
        keys += [("protection", name) for name in "formal real_mo2 game nxm_ini nxm_registry".split()] + [("normalization_qualification", None), ("pre_snapshot", None)]
        for group, name in keys:
            document = copy.deepcopy(self.intent)
            if name is None:
                document[group] = missing
            else:
                document[group][name] = missing
            document = s7.seal(document)
            with self.subTest(group=group, name=name):
                self.refused(lambda: s7.validate_install_contract(document, expected=document, evidence=self.evidence, name_key=self.name_key),
                             "missing evidence")

    def fomod_fixture(self, **changes):
        answers = [dict(step="Main", group="Style", selected=["Blue"], explicit_none=False)]
        binding = s7.seal({**dict(schema="modops.s7-fomod-binding.v1", plan_sha256=digest(), candidate_id="visual",
            archive_sha256=digest(b"archive"), mode="answers", module_config_sha256=digest(b"xml"), answers=answers,
            mapping=[dict(source="blue.dds", destination="textures/blue.dds", sha256=digest(b"blue"))],
            runtime_row_sha256=digest(b"runtime"), environment_sha256=digest(b"environment")), **changes})
        handoff = s7.seal(dict(schema="modops.s7-installer-handoff.v1", run_id="run", trial_id="trial", plan=self.reference,
            candidate_id=binding["candidate_id"], community="fixture", author="a", page_url="https://example.invalid/m", release="1", file_id="1",
            version="1", archive_name="a.zip", destination="C:/fixture/destination", expected=self.reference, observed=None,
            module_config_sha256=binding["module_config_sha256"], unresolved_groups=[], reason="r", required_action="a", authority="NONE"))
        return binding, handoff

    def test_fomod_binding_requires_every_visible_group_answered_exactly(self):
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        def bind(binding, groups, handoff=None):
            sealed_handoff = handoff or self.fomod_fixture(candidate_id=binding["candidate_id"], module_config_sha256=binding["module_config_sha256"])[1]
            return lambda: s7.bind_fomod_answers(binding, sealed_binding=binding, groups=groups, name_key=self.name_key, handoff=sealed_handoff)
        good, _ = self.fomod_fixture()
        self.assertEqual(bind(good, [group])()["mode"], "answers")
        answer = good["answers"][0]
        def answered(*rows, **changes):
            return self.fomod_fixture(answers=list(rows), **changes)[0]
        none_mode = dict(mode="none", module_config_sha256=None, answers=[])
        self.assertEqual(bind(*[self.fomod_fixture(**none_mode)[0], []])()["mode"], "none")
        for label, binding, groups, detail, code in (
                ("none mode with an XML digest", self.fomod_fixture(**{**none_mode, "module_config_sha256": digest(b"xml")})[0], [], "FOMOD none", None),
                ("none mode with answers", self.fomod_fixture(**{**none_mode, "answers": [answer]})[0], [], "FOMOD none", None),
                ("none mode with visible groups", self.fomod_fixture(**none_mode)[0], [group], "FOMOD none", None),
                ("answers without an XML digest", self.fomod_fixture(module_config_sha256=None)[0], [group], "FOMOD XML digest", None),
                ("groups not a list", good, None, "FOMOD groups", None),
                ("groups beyond the bound", good, [group] * 4097, "FOMOD groups", None),
                ("ambiguous answers", answered(answer, answer), [group], "ambiguous FOMOD group", None),
                ("duplicate selection", answered({**answer, "selected": ["Blue", "BLUE"]}), [group], "duplicate/colliding", None),
                ("explicit none contradicts a selection", answered({**answer, "explicit_none": True}), [group], "explicit FOMOD none", None),
                ("empty selection without explicit none", answered({**answer, "selected": []}), [group], "explicit FOMOD none", None),
                ("group missing a key", good, [{k: v for k, v in group.items() if k != "required"}], "FOMOD group fields", None),
                ("group with an extra key", good, [{**group, "default": "Blue"}], "FOMOD group fields", None),
                ("group not an object", good, ["Main/Style"], "FOMOD group fields", None),
                ("unmodelled predicate", good, [{**group, "conditions_known": False}], "unmodelled FOMOD predicate", "S7_NEEDS_OWNER_ACTION"),
                ("unmodelled predicate spelled truthy", good, [{**group, "conditions_known": 1}], "unmodelled FOMOD predicate", "S7_NEEDS_OWNER_ACTION"),
                ("visible group without an answer", good, [group, {**group, "group": "Extra"}], "missing/ambiguous FOMOD answer", "S7_NEEDS_OWNER_ACTION"),
                ("visible group repeated", good, [group, group], "missing/ambiguous FOMOD answer", "S7_NEEDS_OWNER_ACTION"),
                ("minimum above maximum", good, [{**group, "minimum": 2}], "FOMOD cardinality", None),
                ("maximum above the options", good, [{**group, "maximum": 3}], "FOMOD cardinality", None),
                ("negative minimum", good, [{**group, "minimum": -1}], "FOMOD cardinality", None),
                ("boolean cardinality", good, [{**group, "minimum": True}], "FOMOD cardinality", None),
                ("duplicate options", good, [{**group, "options": ["Blue", "BLUE"]}], "duplicate/colliding", None),
                ("selection outside the options", good, [{**group, "options": ["Red"]}], "FOMOD selection", "S7_NEEDS_OWNER_ACTION"),
                ("required option not selected", good, [{**group, "required": ["Red"]}], "FOMOD selection", "S7_NEEDS_OWNER_ACTION"),
                ("selection below the minimum", answered({**answer, "selected": [], "explicit_none": True}), [group], "FOMOD selection", "S7_NEEDS_OWNER_ACTION"),
                ("selection above the maximum", answered({**answer, "selected": ["Blue", "Red"]}), [group], "FOMOD selection", "S7_NEEDS_OWNER_ACTION"),
                ("unused answer", answered(answer, {**answer, "group": "Unused"}), [group], "unused FOMOD answers", "S7_NEEDS_OWNER_ACTION"),
                ("required-only with choice groups", self.fomod_fixture(mode="required-only")[0], [group], "required-only contains choice groups", None),
                ("colliding destinations", self.fomod_fixture(mapping=[dict(source="a", destination="x/a", sha256=digest()), dict(source="b", destination="X/A", sha256=digest())])[0],
                 [group], "duplicate/colliding", None)):
            with self.subTest(label):
                self.refused(bind(binding, groups), detail, code)
        required_only = self.fomod_fixture(mode="required-only", answers=[])[0]
        self.assertEqual(bind(required_only, [])()["mode"], "required-only")
        other = self.fomod_fixture(candidate_id="other")[1]
        self.refused(bind(good, [group], other), "handoff candidate/XML binding")
        self.refused(bind(good, [group], self.fomod_fixture(module_config_sha256=digest(b"other xml"))[1]), "handoff candidate/XML binding")
        with self.assertRaises(s7.InstallError) as stopped:
            bind(good, [{**group, "conditions_known": False}])()
        self.assertEqual(stopped.exception.handoff["reason"], stopped.exception.detail)
        self.assertEqual(stopped.exception.handoff["authority"], "NONE")

    def test_winner_builder_refuses_unbound_priority_overwrite_and_ambiguous_base(self):
        def build(rows, order=("visual", "core")):
            return s7.build_file_winner_map(rows, list(order), plan_sha256=digest(), modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key)
        mod = lambda cid, path="a.dds", rank=0, enabled=True: dict(kind="MOD", id=cid, file=s7_file(path, cid.encode()), enabled=enabled, asset_rank=rank)
        base = lambda kind="BASE", cid="base", path="a.dds", enabled=True, rank=None: dict(kind=kind, id=cid, file=s7_file(path, cid.encode()), enabled=enabled, asset_rank=rank)
        self.assertEqual(build([mod("visual"), mod("core", rank=1), base()])["entries"][0]["winner"], 0)
        self.assertEqual(build([mod("visual", "meta.ini"), mod("core", "META.INI", 1)])["entries"], [])
        self.assertEqual(build([mod("visual", "d/meta.ini")])["entries"][0]["path"], "d/meta.ini")
        both_disabled = build([mod("visual", enabled=False), base(enabled=False)])
        self.assertEqual((both_disabled["entries"][0]["winner"], both_disabled["entries"][0]["state"]), (None, "UNKNOWN"))
        for label, rows, order, detail in (
                ("overwrite content", [{**base(), "kind": "OVERWRITE"}], ("visual", "core"), "unexpected overwrite content"),
                ("base rank set", [base(rank=0)], ("visual", "core"), "base/CC rank must be null"),
                ("CC rank set", [base("CC", "cc", rank=1)], ("visual", "core"), "base/CC rank must be null"),
                ("unknown mod", [mod("ghost")], ("visual", "core"), "asset priority drift"),
                ("wrong rank", [mod("visual", rank=1)], ("visual", "core"), "asset priority drift"),
                ("duplicate provider", [mod("visual"), mod("visual", "A.DDS")], ("visual", "core"), "duplicate provider path"),
                ("two enabled base providers", [base(), base("CC", "cc")], ("visual", "core"), "ambiguous base/CC loose provider"),
                ("duplicate priority ids", [mod("visual")], ("visual", "VISUAL"), "duplicate/colliding"),
                ("file below a file", [mod("visual", "a"), mod("visual", "a/b", 0)], ("visual", "core"), "file/folder clash")):
            with self.subTest(label):
                self.refused(lambda: build(rows, order), detail)
        self.refused(lambda: s7.build_file_winner_map([], [], plan_sha256="x", modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key), "document")
        self.refused(lambda: s7.build_file_winner_map([], [], plan_sha256=digest(), modlist_sha256="x", base_inventory=self.reference, name_key=self.name_key), "document")
        self.refused(lambda: s7.build_file_winner_map([], [], plan_sha256=digest(), modlist_sha256=digest(), base_inventory=None, name_key=self.name_key), "")

    def test_listing_binder_and_validator_refuse_each_malformed_member(self):
        entry = dict(path="a.bin", kind="FILE", bytes=4, crc32="ABCDEF12")
        def bind(rows, kind="7Z"):
            return lambda: s7.bind_extraction_listing(self.archive, kind, rows, name_key=self.name_key)
        self.assertEqual(bind([entry])()["entries"][0]["crc32"], "abcdef12")
        self.assertEqual(bind([dict(path="d", kind="DIR", bytes=None, crc32=None)], "RAR")()["format"], "RAR")
        self.assertEqual(bind([{**entry, "crc32": 4294967295}], "ZIP")()["entries"][0]["crc32"], "ffffffff")
        for label, call, detail in (
                ("unknown format", bind([entry], "TAR"), "archive format"),
                ("rows not a list", bind(None), "listing entries bound"),
                ("too many rows", bind([entry] * 200001), "listing entries bound"),
                ("missing raw key", bind([{k: v for k, v in entry.items() if k != "crc32"}]), "raw listing fields"),
                ("extra raw key", bind([{**entry, "mode": 1}]), "raw listing fields"),
                ("unknown kind", bind([{**entry, "kind": "LINK"}]), "listing kind"),
                ("directory with a size", bind([dict(path="d", kind="DIR", bytes=0, crc32=None)]), "directory listing fields"),
                ("directory with a CRC", bind([dict(path="d", kind="DIR", bytes=None, crc32="00000000")]), "directory listing fields"),
                ("ZIP CRC below range", bind([{**entry, "crc32": -1}], "ZIP"), "ZIP CRC value"),
                ("ZIP CRC above range", bind([{**entry, "crc32": 2 ** 32}], "ZIP"), "ZIP CRC value"),
                ("ZIP CRC spelled as text", bind([entry], "ZIP"), "ZIP CRC value"),
                ("native CRC too short", bind([{**entry, "crc32": "ABCDEF1"}]), "malformed native CRC"),
                ("native CRC as integer", bind([{**entry, "crc32": 7}]), "malformed native CRC"),
                ("native nonempty file without a CRC", bind([{**entry, "crc32": None}]), "missing native CRC"),
                ("native empty-string CRC on a sized file", bind([{**entry, "crc32": ""}]), "missing native CRC"),
                ("unsafe member path", bind([{**entry, "path": "../x"}]), ""),
                ("archive not an ArchiveInput", lambda: s7.bind_extraction_listing(None, "ZIP", [], name_key=self.name_key), "")):
            with self.subTest(label):
                self.refused(call, detail)
        def validate(listing=self.listing, tree=None, archive=None):
            return lambda: s7.validate_extraction_listing(listing, archive=archive or self.archive, name_key=self.name_key, inventory=tree)
        self.assertEqual(validate()()["format"], "ZIP")
        drift = {**self.archive, "bytes": 8}
        dir_entry, file_entry = self.listing["entries"][1], self.listing["entries"][0]
        def listing_with(*rows):
            return s7.seal({**self.listing, "entries": list(rows)})
        tree_file = self.tree["files"][0]
        for label, call, detail in (
                ("archive bytes drift", validate(archive=drift), "archive identity/bytes drift"),
                ("directory with a size", validate(listing_with({**dir_entry, "bytes": 0})), "directory size/CRC"),
                ("directory with a CRC", validate(listing_with({**dir_entry, "crc32": "00000000"})), "directory size/CRC"),
                ("file without a size", validate(listing_with({**file_entry, "bytes": None})), "file size/CRC required"),
                ("file below a file", validate(listing_with(file_entry, {**file_entry, "path": "meshes/a.nif/child"})), "listing file/folder clash"),
                ("colliding members", validate(listing_with(file_entry, {**file_entry, "path": "MESHES/A.NIF"})), "duplicate/colliding"),
                ("unlisted extracted directory", validate(tree=s7.seal({**self.tree, "dirs": self.tree["dirs"] + [dict(path="extra", identity=["1", "43"])]})), "unlisted extraction node"),
                ("extracted CRC differs", validate(tree=s7.seal({**self.tree, "files": [{**tree_file, "crc32": "00000000"}]})), "extraction size/CRC"),
                ("extracted size differs", validate(tree=s7.seal({**self.tree, "files": [{**tree_file, "bytes": 6}]})), "extraction size/CRC"),
                ("extracted file listed as a directory", validate(listing_with(dir_entry, {**file_entry, "kind": "DIR", "bytes": None, "crc32": None}),
                                                                   tree=self.tree), "unlisted extraction node")):
            with self.subTest(label):
                self.refused(call, detail)
        partial = s7.seal({**self.tree, "files": [{**tree_file, "bytes": 3, "crc32": "00000000"}]})
        self.assertEqual(s7.validate_extraction_listing(self.listing, archive=self.archive, name_key=self.name_key, inventory=partial, partial=True)["format"], "ZIP")
        self.refused(lambda: s7.validate_extraction_listing(self.listing, archive=self.archive, name_key=self.name_key, inventory=partial), "extraction size/CRC")


    # --- extraction context, process/job end observations and intent-tail closures ---------------------------------------
    def native_job(self):
        return dict(name="Global\\SkyrimModOps.S7.Extract.instance.archive.nonce", nonce="nonce",
                    created_new=True, kill_on_close=True, breakaway=False, active_limit=1)

    def test_extraction_context_pins_zip_and_native_launch_facts(self):
        event_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=self.extract))
        runner, _ = self.runner()
        aborted = dict(intent_event=event_ref, inventory=self.ref(self.tree), termination=dict(
            backend="ZIP_STDLIB", reason="ZIP_RAISED", original_code="BadZipFile", exit_code=None,
            proof="ZIP_UNWOUND", runner_contract=None, child_exited=None, job_tree_gone=None))
        job = self.native_job()
        native = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        native_abort = {**aborted, "termination": dict(backend="SEVEN_ZIP", reason="NONZERO_EXIT", original_code="E", exit_code=2,
                                                       proof="RETURN_AFTER_JOB_GONE", runner_contract=self.ref(runner), child_exited=True, job_tree_gone=True)}
        def check(document, intent):
            return lambda: s7.validate_extraction_abort(document, intent_event=event_ref, intent=intent, listing=self.listing, evidence=self.evidence,
                                                         name_key=self.name_key, runner_contract=self.ref(runner))
        self.assertEqual(check(aborted, self.extract)()["termination"]["backend"], "ZIP_STDLIB")
        self.assertEqual(check(native_abort, native)()["termination"]["backend"], "SEVEN_ZIP")
        for label, document, intent, detail in (
                ("ZIP with arguments", aborted, {**self.extract, "argv": ["x"]}, "ZIP native fields"),
                ("ZIP with a timeout", aborted, {**self.extract, "timeout_ms": 5}, "ZIP native fields"),
                ("ZIP with a job", aborted, {**self.extract, "job": job}, "ZIP native fields"),
                ("native without a job", native_abort, {**native, "job": None}, "native extraction context"),
                ("native without a timeout", native_abort, {**native, "timeout_ms": None}, "native extraction context"),
                ("native zero timeout", native_abort, {**native, "timeout_ms": 0}, "native extraction context"),
                ("native timeout beyond the stage allowance", native_abort, {**native, "timeout_ms": 1800001}, "native extraction context"),
                ("native without arguments", native_abort, {**native, "argv": []}, "native extraction context"),
                ("native job outside the reserved namespace", native_abort, {**native, "job": {**job, "name": "Local\\other.nonce"}}, "prearmed job name"),
                ("native job name beyond 240 characters", native_abort, {**native, "job": {**job, "name": "Global\\SkyrimModOps.S7.Extract." + "x" * 240 + ".nonce"}}, "prearmed job name"),
                ("native job nonce not bound to its name", native_abort, {**native, "job": {**job, "nonce": "other"}}, "prearmed job name"),
                ("native job not created new", native_abort, {**native, "job": {**job, "created_new": False}}, "document"),
                ("native job allows breakaway", native_abort, {**native, "job": {**job, "breakaway": True}}, "document"),
                ("native job with a larger active limit", native_abort, {**native, "job": {**job, "active_limit": 2}}, "document")):
            with self.subTest(label):
                self.refused(check(document, intent), detail)
        self.refused(check({**aborted, "intent_event": self.reference}, self.extract), "abort intent mismatch")
        recovered = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="ZIP_STDLIB",
                                 installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()),
                                 job=None, job_state=None, job_members=None, job_query=None))
        self.refused(check({**aborted, "termination": recovered}, self.extract), "use explicit recovery validator")
        base = aborted["termination"]
        for label, termination, detail in (
                ("backend mismatch", {**base, "backend": "SEVEN_ZIP"}, "abort backend mismatch"),
                ("ZIP reason", {**base, "reason": "DEADLINE"}, "ZIP unwind proof"),
                ("ZIP with an exit code", {**base, "exit_code": 1}, "ZIP unwind proof"),
                ("ZIP with a runner contract", {**base, "runner_contract": self.reference}, "ZIP unwind proof"),
                ("ZIP with a child flag", {**base, "child_exited": True}, "ZIP unwind proof"),
                ("ZIP with a tree flag", {**base, "job_tree_gone": True}, "ZIP unwind proof"),
                ("ZIP wrong proof", {**base, "proof": "RETURN_AFTER_JOB_GONE"}, "ZIP unwind proof"),
                ("unproven cleanup", {**base, "original_code": "INSTALL_CLEANUP_UNPROVEN"}, "unproven cleanup")):
            with self.subTest(label):
                self.refused(check({**aborted, "termination": termination}, self.extract), detail)
        native_base = native_abort["termination"]
        for label, termination, detail in (
                ("ZIP reason on a native job", {**native_base, "reason": "ZIP_RAISED", "exit_code": None, "proof": "ZIP_UNWOUND"}, "deadline proof"),
                ("nonzero exit of zero", {**native_base, "exit_code": 0}, "nonzero exit proof"),
                ("nonzero exit without a code", {**native_base, "exit_code": None}, "nonzero exit proof"),
                ("nonzero exit with the deadline proof", {**native_base, "proof": "TIMEOUT_AFTER_JOB_GONE"}, "nonzero exit proof"),
                ("deadline with an exit code", {**native_base, "reason": "DEADLINE", "proof": "TIMEOUT_AFTER_JOB_GONE"}, "deadline proof"),
                ("deadline with the nonzero proof", {**native_base, "reason": "DEADLINE", "exit_code": None}, "deadline proof"),
                ("child still running", {**native_base, "child_exited": False}, "native termination proof"),
                ("child state unknown", {**native_base, "child_exited": None}, "native termination proof"),
                ("job tree unknown", {**native_base, "job_tree_gone": None}, "native termination proof"),
                ("runner contract missing", {**native_base, "runner_contract": None}, "native termination proof")):
            with self.subTest(label):
                self.refused(check({**native_abort, "termination": termination}, native), detail)
        self.refused(lambda: s7.validate_extraction_abort(native_abort, intent_event=event_ref, intent=native, listing=self.listing,
                                                           evidence=self.evidence, name_key=self.name_key), "native termination proof")
        other_listing = s7.seal({**self.listing, "entries": self.listing["entries"][:1]})
        self.refused(lambda: s7.validate_extraction_abort(aborted, intent_event=event_ref, intent=self.extract, listing=other_listing,
                                                           evidence=self.evidence, name_key=self.name_key), "referenced document drift")

    def test_process_and_job_end_observations_are_closed_forms(self):
        event_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=self.extract))
        installer = self.actor["installer"]
        def zip_recovery(query):
            recovery = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="ZIP_STDLIB",
                                    installer=installer, installer_gone=True, process_query=self.ref(query), job=None, job_state=None,
                                    job_members=None, job_query=None))
            return lambda: s7.validate_extraction_recovery(recovery, intent_event=event_ref, intent=self.extract, listing=self.listing,
                                                           inventory=self.tree, evidence=self.evidence, name_key=self.name_key)
        pid = installer["pid"]
        def query(**changes):
            return self.process_query(**changes)
        self.assertEqual(zip_recovery(query(state="NOT_FOUND", observed=None, signaled=None, win32_error=87))()["installer_gone"], True)
        reused = dict(state="PID_REUSED", observed={"pid": pid, "creation_filetime": "1001"}, signaled=False, win32_error=None)
        self.assertEqual(zip_recovery(query(**reused))()["installer_gone"], True)
        self.assertEqual(zip_recovery(query(**{**reused, "signaled": True}))()["installer_gone"], True)
        other = {"pid": pid + 1, "creation_filetime": "999"}
        for label, doc, detail in (
                ("exited with a different observation", query(observed=other), "process not ended"),
                ("exited unsignaled", query(signaled=False), "process not ended"),
                ("exited with unknown signal", query(signaled=None), "process not ended"),
                ("exited with an error", query(win32_error=5), "process not ended"),
                ("expected identity differs", query(expected={"pid": pid + 5, "creation_filetime": "999"}), "process identity mismatch"),
                ("not found with an observation", query(state="NOT_FOUND", observed=installer, signaled=None, win32_error=87), "definitive process absence"),
                ("not found with a signal", query(state="NOT_FOUND", observed=None, signaled=True, win32_error=87), "definitive process absence"),
                ("not found without the not-found error", query(state="NOT_FOUND", observed=None, signaled=None, win32_error=None), "definitive process absence"),
                ("not found with access denied", query(state="NOT_FOUND", observed=None, signaled=None, win32_error=5), "definitive process absence"),
                ("pid reused without an observation", query(**{**reused, "observed": None}), "PID reuse proof"),
                ("pid reused by another pid", query(**{**reused, "observed": other}), "PID reuse proof"),
                ("pid reused with the same creation time", query(**{**reused, "observed": installer}), "PID reuse proof"),
                ("pid reused without a signal reading", query(**{**reused, "signaled": None}), "PID reuse proof"),
                ("pid reused with an error", query(**{**reused, "win32_error": 5}), "PID reuse proof")):
            with self.subTest(label):
                self.refused(zip_recovery(doc), detail)
        job = self.native_job()
        native = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        def job_query(**changes):
            base = dict(schema="modops.s7-extraction-job-end.v1", job=job, state="EMPTY", active_processes=0, open_error=None,
                        limits_match=True, snapshot_complete=True, snapshot_count=2, candidates=[])
            return s7.seal({**base, **changes})
        def native_recovery(doc):
            recovery = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="SEVEN_ZIP",
                                    installer=installer, installer_gone=True, process_query=self.ref(self.process_query()), job=job,
                                    job_state=doc["state"], job_members=doc["active_processes"], job_query=self.ref(doc)))
            return lambda: s7.validate_extraction_recovery(recovery, intent_event=event_ref, intent=native, listing=self.listing,
                                                           inventory=self.tree, evidence=self.evidence, name_key=self.name_key)
        exited = dict(pid=9, creation_filetime="77", state="EXITED", signaled=True, win32_error=None)
        absent = dict(pid=10, creation_filetime=None, state="NOT_FOUND", signaled=None, win32_error=87)
        gone = dict(state="GONE", active_processes=None, open_error=2, limits_match=None)
        self.assertEqual(native_recovery(job_query())()["job_state"], "EMPTY")
        self.assertEqual(native_recovery(job_query(**gone))()["job_state"], "GONE")
        self.assertEqual(native_recovery(job_query(**gone, candidates=[exited, absent]))()["job_state"], "GONE")
        for label, doc, detail in (
                ("empty job with a live member", job_query(active_processes=1), "job not empty"),
                ("empty job without limit evidence", job_query(limits_match=None), "job not empty"),
                ("empty job with an open error", job_query(open_error=2), "job not empty"),
                ("gone job still counting members", job_query(**{**gone, "active_processes": 0}), "job absence proof"),
                ("gone job with limit evidence", job_query(**{**gone, "limits_match": True}), "job absence proof"),
                ("gone job without the not-found error", job_query(**{**gone, "open_error": None}), "job absence proof"),
                ("gone job with access denied", job_query(**{**gone, "open_error": 5}), "job absence proof"),
                ("another job", job_query(job={**job, "nonce": "other", "name": job["name"].replace("nonce", "other")}), "job identity mismatch"),
                ("snapshot beyond its cap", job_query(snapshot_count=4097), "process snapshot cap"),
                ("more candidates than the snapshot", job_query(snapshot_count=1, candidates=[exited, absent]), "process snapshot cap"),
                ("duplicate candidate", job_query(candidates=[exited, {**exited, "creation_filetime": "78"}]), "duplicate process query"),
                ("exited candidate without a creation time", job_query(candidates=[{**exited, "creation_filetime": None}]), "live/unknown child"),
                ("exited candidate not signaled", job_query(candidates=[{**exited, "signaled": None}]), "live/unknown child"),
                ("exited candidate with an error", job_query(candidates=[{**exited, "win32_error": 5}]), "live/unknown child"),
                ("absent candidate with a creation time", job_query(candidates=[{**absent, "creation_filetime": "5"}]), "unknown child absence"),
                ("absent candidate with a signal", job_query(candidates=[{**absent, "signaled": True}]), "unknown child absence"),
                ("absent candidate with access denied", job_query(candidates=[{**absent, "win32_error": 5}]), "unknown child absence")):
            with self.subTest(label):
                self.refused(native_recovery(doc), detail)
        doc = job_query()
        sealed = lambda **c: s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="SEVEN_ZIP",
                                          installer=installer, installer_gone=True, process_query=self.ref(self.process_query()), job=job,
                                          job_state="EMPTY", job_members=0, job_query=self.ref(doc), **c))
        for label, recovery, detail in (
                ("job state differs from its query", sealed() | {"job_state": "GONE"}, ""),
                ("members differ from the query", sealed() | {"job_members": 1}, ""),
                ("native recovery without job proof", sealed() | {"job_query": None}, "")):
            with self.subTest(label):
                self.refused(lambda: s7.validate_extraction_recovery(s7.seal(recovery), intent_event=event_ref, intent=native, listing=self.listing,
                                                                     inventory=self.tree, evidence=self.evidence, name_key=self.name_key), detail)
        zip_with_job = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="ZIP_STDLIB",
                                    installer=installer, installer_gone=True, process_query=self.ref(self.process_query()), job=None,
                                    job_state="EMPTY", job_members=0, job_query=None))
        self.refused(lambda: s7.validate_extraction_recovery(zip_with_job, intent_event=event_ref, intent=self.extract, listing=self.listing,
                                                             inventory=self.tree, evidence=self.evidence, name_key=self.name_key), "ZIP recovery job fields")

    def test_extraction_recovery_preserves_original_extracted_outcome(self):
        prefix = self.extraction_prefix()
        started = prefix[-1]
        extracted_doc = dict(intent_event=self.ref(started), inventory=self.ref(self.tree))
        extracted = self.event("STAGE_EXTRACTED", started, extracted=extracted_doc)
        source = self.ref(extracted)
        def recovery(**changes):
            base = dict(schema="modops.s7-extraction-recovery.v1", intent_event=self.ref(started), source_outcome=source, backend="ZIP_STDLIB",
                        installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()), job=None,
                        job_state=None, job_members=None, job_query=None)
            return s7.seal({**base, **changes})
        def check(document, tree=None, doc=extracted_doc, intent_event=None):
            return lambda: s7.validate_extraction_recovery(document, intent_event=intent_event or self.ref(started), intent=self.extract, listing=self.listing,
                                                           inventory=tree or self.tree, evidence=self.evidence, name_key=self.name_key, extracted=doc)
        self.assertEqual(check(recovery())()["source_outcome"], source)
        incomplete = s7.seal({**self.tree, "files": []})
        other_event = self.ref(self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(incomplete))))
        for label, call, detail in (
                ("no original outcome", check(recovery(source_outcome=None)), "document"),
                ("outcome of another extraction", check(recovery(source_outcome=other_event)), "preserve original EXTRACTED"),
                ("outcome is the intent event", check(recovery(source_outcome=self.ref(started))), "preserve original EXTRACTED"),
                ("inventory differs from the recorded one", check(recovery(), tree=incomplete), "referenced document drift"),
                ("recovery names another intent", check(recovery(intent_event=self.reference)), "recovery original bindings"),
                ("recorded outcome names another intent", check(recovery(), doc={**extracted_doc, "intent_event": self.reference}), "preserve original EXTRACTED"),
                ("recovery for an unexpected prior outcome", lambda: s7.validate_extraction_recovery(
                    recovery(), intent_event=self.ref(started), intent=self.extract, listing=self.listing, inventory=self.tree,
                    evidence=self.evidence, name_key=self.name_key), "unexpected prior extraction outcome"),
                ("recovery for another backend", check(recovery(backend="SEVEN_ZIP")), "recovery original bindings"),
                ("recovery for another installer", check(recovery(installer={"pid": 777, "creation_filetime": "5"})), "recovery original bindings"),
                ("recovery claiming a job", check(recovery(job=self.native_job())), "recovery original bindings"),
                ("recovery root drift", check(recovery(), tree=s7.seal({**self.tree, "root": s7_root("work/new/elsewhere", "99")})), "recovery root drift")):
            with self.subTest(label):
                self.refused(call, detail)

    # --- intent-tail closures: common writer proof, FILE sources, leases, scratch and slots ------------------------------
    def third_actor(self):
        return {"installer": {"pid": 125, "creation_filetime": "1001"}, "job": None}

    def test_intent_recovery_requires_the_original_writer_proof_and_a_different_recoverer(self):
        write = self.stage_write()
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        observation = self.tail(write)
        job = self.native_job()
        def attempt(source=event, obs=observation, kind="DIR", **updates):
            return lambda: self.validate_tail(self.recovery(source, obs, kind, **updates), source, obs)
        self.assertEqual(attempt()()["kind"], "DIR")
        native_event = self.event("STAGE_WRITE_INTENT", stage_write=write, actor={**self.actor, "job": job})
        job_end = s7.seal(dict(schema="modops.s7-extraction-job-end.v1", job=job, state="EMPTY", active_processes=0, open_error=None,
                               limits_match=True, snapshot_complete=True, snapshot_count=0, candidates=[]))
        live_job = s7.seal({**job_end, "active_processes": 1})
        self.assertEqual(attempt(native_event, job_query=self.ref(job_end))()["job"], job)
        for label, call, detail in (
                ("another installer", attempt(installer={"pid": 5, "creation_filetime": "9"}), "original writer identity"),
                ("a job the writer never had", attempt(job=job), "original writer identity"),
                ("recoverer is the dead writer", attempt(actor=self.actor), "recovery actor"),
                ("recoverer with the same process", attempt(actor={"installer": self.actor["installer"], "job": None}), "recovery actor"),
                ("recoverer owning a job", attempt(actor={**self.next_actor, "job": job}), "recovery actor"),
                ("job proof for a job-less writer", attempt(job_query=self.ref(job_end)), "unexpected recovery job"),
                ("job writer without job proof", attempt(native_event), "document"),
                ("job writer with a live member", attempt(native_event, job_query=self.ref(live_job)), "job not empty"),
                ("recovery of another kind", attempt(kind="FILE"), "stage recovery kind"),
                ("observation of another path", attempt(obs=self.tail(write, path="C:/fixture/work/new/other")), "original path/parent"),
                ("observation of another parent", attempt(obs=self.tail(write, parent={"path": "C:/fixture/work", "identity": ["1", "22"]})), "original path/parent"),
                ("observation of another kind", attempt(obs=self.tail(write, kind="FILE")), "tail kind drift"),
                ("observation drift from its Ref", lambda: s7.validate_intent_recovery(
                    self.recovery(event, observation), source_event=event, observation=self.tail(write, absent=False, identity=["1", "7"], tree=self.reference),
                    evidence=self.evidence, content=self.content, name_key=self.name_key), "referenced document drift"),
                ("source event drift from its Ref", lambda: s7.validate_intent_recovery(
                    self.recovery(event, observation), source_event=self.event("STAGE_WRITE_INTENT", stage_write=self.stage_write(path="C:/fixture/work/new/x")),
                    observation=observation, evidence=self.evidence, content=self.content, name_key=self.name_key), "referenced document drift"),
                ("a tail that is not an intent", attempt(self.event("PUBLISH_INTENT"), self.tail(write), "DIR"), "unsupported source intent tail"),
                ("a stage intent without its payload", attempt(self.event("STAGE_WRITE_INTENT")), "stage recovery kind")):
            with self.subTest(label):
                self.refused(call, detail)

    def test_intent_recovery_file_sources_and_tree_files_match_exact_prefixes(self):
        data = b"complete payload"
        source_root = s7_root("src", "50")
        file_content = dict(kind="FILE", root=source_root, file=s7_file("a.bin", data))
        write = self.stage_write("FILE", expected_bytes=len(data), expected_sha256=digest(data), expected_content=file_content)
        event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        self.content["C:/fixture/src/a.bin"] = data
        def attempt(observed, source=event, **tail_updates):
            self.content[write["path"]] = observed
            obs = self.tail(write, absent=False, identity=["1", "70"], bytes=len(observed), file_sha256=digest(observed), **tail_updates)
            return lambda: self.validate_tail(self.recovery(source, obs, "FILE"), source, obs)
        self.assertEqual(attempt(b"comp")()["kind"], "FILE")
        self.assertEqual(attempt(b"")()["kind"], "FILE")
        self.assertEqual(attempt(data)()["kind"], "FILE")
        self.assertEqual(self.validate_tail(self.recovery(event, self.tail(write), "FILE"), event, self.tail(write))["kind"], "FILE")
        del self.content["C:/fixture/src/a.bin"]
        self.refused(attempt(b"comp"), "unavailable immutable source")
        self.content["C:/fixture/src/a.bin"] = data
        wrong_size = self.event("STAGE_WRITE_INTENT", stage_write={**write, "expected_content": {**file_content, "file": {**file_content["file"], "bytes": 3}}})
        wrong_hash = self.event("STAGE_WRITE_INTENT", stage_write={**write, "expected_content": {**file_content, "file": s7_file("a.bin", b"other payload!!!")}})
        self.refused(attempt(b"comp", wrong_size), "source binding")
        self.refused(attempt(b"comp", wrong_hash), "source binding")
        self.content["C:/fixture/src/a.bin"] = b"changed payload!!"
        self.refused(attempt(b"comp"), "source full bytes/hash")
        self.content["C:/fixture/src/a.bin"] = data
        # observed bytes: missing, tampered after hashing, or not a prefix
        obs = self.tail(write, absent=False, identity=["1", "70"], bytes=4, file_sha256=digest(b"comp"))
        self.content.pop(write["path"], None)
        self.refused(lambda: self.validate_tail(self.recovery(event, obs, "FILE"), event, obs), "missing observed bytes")
        self.content[write["path"]] = b"xxxx"
        self.refused(lambda: self.validate_tail(self.recovery(event, obs, "FILE"), event, obs), "observed file bytes/hash")
        self.refused(attempt(b"compX"), "partial file exceeds or differs")
        self.refused(attempt(data + b"!"), "partial file exceeds or differs")
        # TREE batches: every present file is a bound prefix and its bytes are available
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"], files=[dict(
            path="meshes/a.nif", bytes=7, sha256=digest(b"payload"), source=dict(kind="BYTES", content=self.ref(b"payload")))]))
        tree_write = self.stage_write("TREE", expected_root_identity=["1", "70"], inventory=self.ref(plan))
        tree_event = self.event("STAGE_WRITE_INTENT", stage_write=tree_write)
        def tree_attempt(content_bytes, size=None, sha=None):
            tree = s7.seal({**self.tree, "root": dict(path=tree_write["path"], identity=["1", "70"]),
                            "files": [{**self.tree["files"][0], "bytes": size if size is not None else len(content_bytes or b""),
                                       "sha256": sha or digest(content_bytes or b"")}]})
            self.content.pop(tree_write["path"] + "/meshes/a.nif", None)
            if content_bytes is not None:
                self.content[tree_write["path"] + "/meshes/a.nif"] = content_bytes
            obs = self.tail(tree_write, absent=False, identity=["1", "70"], tree=self.ref(tree))
            return lambda: self.validate_tail(self.recovery(tree_event, obs, "TREE"), tree_event, obs)
        self.assertEqual(tree_attempt(b"pay")()["kind"], "TREE")
        self.assertEqual(tree_attempt(b"payload")()["kind"], "TREE")
        self.refused(tree_attempt(None, size=3, sha=digest(b"pay")), "missing tail file bytes")
        self.refused(tree_attempt(b"payXload"), "partial file exceeds or differs")
        self.refused(tree_attempt(b"payload!"), "partial file exceeds or differs")
        empty_plan_write = self.stage_write()
        empty_event = self.event("STAGE_WRITE_INTENT", stage_write=empty_plan_write)
        with_dir = s7.seal({**self.tree, "root": dict(path=empty_plan_write["path"], identity=["1", "70"]), "files": [], "dirs": self.tree["dirs"][:1]})
        obs = self.tail(empty_plan_write, absent=False, identity=["1", "70"], tree=self.ref(with_dir))
        self.refused(lambda: self.validate_tail(self.recovery(empty_event, obs), empty_event, obs), "empty-only DIR tail")
        planned = self.stage_write(inventory=self.ref(plan))
        planned_event = self.event("STAGE_WRITE_INTENT", stage_write=planned)
        outside = s7.seal({**with_dir, "root": dict(path=planned["path"], identity=["1", "70"]), "dirs": [dict(path="other", identity=["1", "44"])]})
        obs = self.tail(planned, absent=False, identity=["1", "70"], tree=self.ref(outside))
        self.refused(lambda: self.validate_tail(self.recovery(planned_event, obs), planned_event, obs), "tail outside plan")
        inside = s7.seal({**outside, "dirs": self.tree["dirs"][:1]})
        obs = self.tail(planned, absent=False, identity=["1", "70"], tree=self.ref(inside))
        self.assertEqual(self.validate_tail(self.recovery(planned_event, obs), planned_event, obs)["kind"], "DIR")
        wrong_root = s7.seal({**inside, "root": dict(path=planned["path"], identity=["1", "71"])})
        obs = self.tail(planned, absent=False, identity=["1", "70"], tree=self.ref(wrong_root))
        self.refused(lambda: self.validate_tail(self.recovery(planned_event, obs), planned_event, obs), "tail tree root")

    def test_intent_recovery_lease_release_and_abandoned_partial_are_exact(self):
        path = "C:/fixture/work/new/lease"
        spec = dict(path=path, parent_identity=["1", "23"], bytes=5, sha256=digest(b"lease"), content=self.ref(b"lease"), borrowed=False, parent_receipt=None)
        lease_intent = self.event("LEASE_INTENT", lease_intent=spec)
        held = self.event("LEASE_HELD", lease_intent, lease_held=dict(intent_event=self.ref(lease_intent), identity=["1", "80"]))
        release = self.event("LEASE_RELEASE_INTENT", held, lease_held=held["lease_held"])
        write = self.stage_write("FILE", path=path)
        payloads = {}
        def observed(data, identity=("1", "80")):
            payloads[digest(data)] = data
            return self.tail(write, absent=False, identity=list(identity), bytes=len(data), file_sha256=digest(data))
        def attempt(event, obs, kind="LEASE_RELEASE", **updates):
            def run():
                if not obs["absent"]:
                    self.content[path] = payloads[obs["file_sha256"]]
                return self.validate_tail(self.recovery(event, obs, kind, **updates), event, obs)
            return run
        self.assertEqual(attempt(release, observed(b"lease"))()["kind"], "LEASE_RELEASE")
        self.assertEqual(attempt(release, self.tail(write))()["kind"], "LEASE_RELEASE")
        self.assertEqual(attempt(lease_intent, observed(b"le"), "LEASE")()["kind"], "LEASE")
        self.assertEqual(attempt(lease_intent, observed(b"lease"), "LEASE")()["kind"], "LEASE")
        for label, call, detail in (
                ("partial bytes at release", attempt(release, observed(b"le")), "release/borrowed lease full bytes"),
                ("foreign identity at release", attempt(release, observed(b"lease", ("1", "999"))), "foreign lease identity"),
                ("creation kind for a release tail", attempt(release, observed(b"lease"), "LEASE"), "lease recovery kind"),
                ("release kind for a creation tail", attempt(lease_intent, observed(b"le"), "LEASE_RELEASE"), "lease recovery kind"),
                ("foreign creation prefix", attempt(lease_intent, observed(b"xx"), "LEASE"), "partial file exceeds or differs"),
                ("other path", attempt(release, self.tail(self.stage_write("FILE", path="C:/fixture/work/new/other"))), "lease tail binding"),
                ("other parent", attempt(release, self.tail(write, parent={"path": "C:/fixture/work/new", "identity": ["1", "24"]})), "lease tail binding"),
                ("directory at the lease path", attempt(release, self.tail(self.stage_write(path=path))), "lease tail binding")):
            with self.subTest(label):
                self.refused(call, detail)
        self.content.pop(path, None)
        obs = self.tail(write, absent=False, identity=["1", "80"], bytes=5, file_sha256=digest(b"lease"))
        self.refused(lambda: self.validate_tail(self.recovery(release, obs, "LEASE_RELEASE"), release, obs), "lease observed bytes")
        tampered = self.event("LEASE_INTENT", lease_intent={**spec, "sha256": digest(b"other")})
        self.refused(attempt(tampered, self.tail(write), "LEASE"), "lease content")
        origin = self.event("LEASE_RELEASE_INTENT", self.event("PREPARED"), lease_held=dict(intent_event=self.ref(self.event("PREPARED")), identity=["1", "80"]))
        self.refused(attempt(origin, self.tail(write)), "lease origin")
        borrowed = self.event("LEASE_INTENT", lease_intent={**spec, "borrowed": True, "parent_receipt": self.reference})
        self.assertEqual(attempt(borrowed, observed(b"lease"), "LEASE")()["kind"], "LEASE")
        self.refused(attempt(borrowed, observed(b"le"), "LEASE"), "release/borrowed lease full bytes")
        # An abandoned partial lease is released only against its exact recorded partial snapshot.
        partial = observed(b"le")
        abort_proof = self.recovery(lease_intent, partial, "LEASE")
        abandoned_release = self.event("LEASE_RELEASE_INTENT", actor=self.next_actor, intent_recovery=self.ref(abort_proof))
        third = self.third_actor()
        def abandoned(obs, **updates):
            return attempt(abandoned_release, obs, "LEASE_RELEASE", actor=third, **updates)
        self.assertEqual(abandoned(observed(b"le"))()["kind"], "LEASE_RELEASE")
        self.assertEqual(abandoned(self.tail(write))()["kind"], "LEASE_RELEASE")
        self.refused(abandoned(observed(b"le", ("1", "81"))), "abandoned lease exact partial bytes/identity")
        self.refused(abandoned(observed(b"lea")), "abandoned lease exact partial bytes/identity")
        wrong_kind = self.event("LEASE_RELEASE_INTENT", actor=self.next_actor, intent_recovery=self.ref(self.recovery(lease_intent, partial, "DIR")))
        self.refused(attempt(wrong_kind, observed(b"le"), "LEASE_RELEASE", actor=third), "abandoned lease proof")
        borrowed_abort = self.recovery(borrowed, observed(b"lease"), "LEASE")
        borrowed_release = self.event("LEASE_RELEASE_INTENT", actor=self.next_actor, intent_recovery=self.ref(borrowed_abort))
        self.refused(attempt(borrowed_release, observed(b"lease"), "LEASE_RELEASE", actor=third), "abandoned lease exact partial bytes/identity")

    def test_intent_recovery_scratch_and_slot_tails_never_adopt_replacements(self):
        write = self.stage_write()
        tree = s7.seal({**self.tree, "root": dict(path=write["path"], identity=["1", "70"])})
        scratch = dict(root=tree["root"], ownership_event=self.reference, inventory=self.ref(tree), recovery=None)
        removal = self.event("STAGE_SCRATCH_REMOVE_INTENT", scratch=scratch)
        def attempt(event, obs, kind="SCRATCH_REMOVE"):
            return lambda: self.validate_tail(self.recovery(event, obs, kind), event, obs)
        def remaining(files=None, dirs=None, identity=("1", "70"), root=None):
            current = s7.seal({**tree, "files": tree["files"] if files is None else files, "dirs": tree["dirs"] if dirs is None else dirs,
                               "root": root or tree["root"]})
            return self.tail(write, absent=False, identity=list(identity), tree=self.ref(current))
        self.assertEqual(attempt(removal, remaining())()["kind"], "SCRATCH_REMOVE")
        self.assertEqual(attempt(removal, remaining(files=[], dirs=[]))()["kind"], "SCRATCH_REMOVE")
        self.assertEqual(attempt(removal, self.tail(write))()["kind"], "SCRATCH_REMOVE")
        file_row = tree["files"][0]
        for label, call, detail in (
                ("tail of another kind", attempt(removal, remaining(), "DIR"), "scratch recovery kind"),
                ("journal without its scratch payload", attempt(self.event("STAGE_SCRATCH_REMOVE_INTENT"), self.tail(write)), "scratch recovery kind"),
                ("observation of another path", attempt(removal, self.tail(self.stage_write(path="C:/fixture/work/new/other"))), "scratch path"),
                ("observation of a file", attempt(removal, self.tail(self.stage_write("FILE"))), "scratch path"),
                ("replacement root identity", attempt(removal, remaining(identity=("1", "71"))), "scratch replacement"),
                ("replacement tree root", attempt(removal, remaining(root=dict(path=write["path"], identity=["1", "71"]))), "scratch replacement"),
                ("remaining file with other bytes", attempt(removal, remaining(files=[{**file_row, "sha256": digest(b"other")}])), "remaining scratch not exact"),
                ("remaining file with another identity", attempt(removal, remaining(files=[{**file_row, "identity": ["1", "999"]}])), "remaining scratch not exact"),
                ("remaining file never recorded", attempt(removal, remaining(files=[file_row, {**file_row, "path": "meshes/new.nif"}])), "remaining scratch not exact"),
                ("remaining directory never recorded", attempt(removal, remaining(dirs=tree["dirs"] + [dict(path="extra", identity=["1", "43"])])), "remaining scratch not exact"),
                ("remaining directory with another identity", attempt(removal, remaining(dirs=[dict(path="meshes", identity=["1", "999"])])), "remaining scratch not exact")):
            with self.subTest(label):
                self.refused(call, detail)
        other_root = self.event("STAGE_SCRATCH_REMOVE_INTENT", scratch={**scratch, "root": dict(path=write["path"], identity=["1", "71"])})
        self.refused(attempt(other_root, self.tail(write)), "scratch inventory root")
        # slot release: only the exact original slot bytes and identity, with a valid resolved companion
        pending = s7.seal(dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
            instance=self.intent["instance"], intent=self.intent_ref, intent_document=self.intent, entry_receipt_document=self.entry,
            slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"))
        pending_ref = self.ref(pending)
        resolved = s7.seal(dict(schema="modops.s7-install-resolved.v1", pending=pending_ref, terminal_journal=self.reference,
                                post_snapshot=self.reference, view_receipt=None, resolution="ROLLED_BACK"))
        slot = dict(path="C:/fixture/work/new/active.json", identity=["1", "90"])
        release = s7.seal(dict(schema="modops.s7-slot-release.v1", slot=slot, pending=pending_ref, resolved=self.ref(resolved),
                               phase="RELEASE_INTENT", previous=None, actor=self.actor, recovery=None, absent=False))
        raw = s7.canonical(pending)
        slot_write = self.stage_write("FILE", path=slot["path"])
        slot_payloads = {}
        def slot_obs(data=raw, identity=("1", "90")):
            slot_payloads[digest(data)] = data
            return self.tail(slot_write, absent=False, identity=list(identity), bytes=len(data), file_sha256=digest(data))
        def attempt(event, obs, kind="SCRATCH_REMOVE"):
            def run():
                if not obs["absent"] and obs["file_sha256"] in slot_payloads:
                    self.content[slot["path"]] = slot_payloads[obs["file_sha256"]]
                return self.validate_tail(self.recovery(event, obs, kind), event, obs)
            return run
        self.assertEqual(attempt(release, slot_obs(), "SLOT_RELEASE")()["kind"], "SLOT_RELEASE")
        self.assertEqual(attempt(release, self.tail(slot_write), "SLOT_RELEASE")()["kind"], "SLOT_RELEASE")
        other_pending = s7.seal({**pending, "operation_id": "other"})
        mismatched = s7.seal({**release, "pending": self.ref(other_pending)})
        for label, call, detail in (
                ("partial slot bytes", attempt(release, slot_obs(raw[:-3]), "SLOT_RELEASE"), "slot full pending bytes"),
                ("other slot bytes", attempt(release, slot_obs(raw[::-1]), "SLOT_RELEASE"), "partial file exceeds or differs"),
                ("replacement slot identity", attempt(release, slot_obs(identity=("1", "91")), "SLOT_RELEASE"), "replacement slot"),
                ("other slot path", attempt(release, self.tail(self.stage_write("FILE", path="C:/fixture/work/new/other.json")), "SLOT_RELEASE"), "slot release path"),
                ("slot observed as a directory", attempt(release, self.tail(self.stage_write(path=slot["path"])), "SLOT_RELEASE"), "slot release path"),
                ("resolved companion for another pending", attempt(mismatched, slot_obs(), "SLOT_RELEASE"), "slot resolved pending"),
                ("slot release already released", attempt(s7.seal({**release, "phase": "RELEASED", "previous": self.reference, "absent": True}),
                                                          self.tail(slot_write), "SLOT_RELEASE"), "unsupported source intent tail"),
                ("slot bytes not observable", attempt(release, slot_obs(), "DIR"), "")):
            with self.subTest(label):
                self.refused(call, detail)
        self.content.pop(slot["path"], None)
        obs = self.tail(slot_write, absent=False, identity=["1", "90"], bytes=len(raw), file_sha256=digest(raw))
        self.refused(lambda: self.validate_tail(self.recovery(release, obs, "SLOT_RELEASE"), release, obs), "replacement slot")


    # --- StagedBinding, receipt, runner admission, pending gate and pending-temp families ---------------------------------
    def norm_row(self, path="profiles/trial/modlist.txt", **updates):
        destination, name = path.rsplit("/", 1)
        names = ["settings.ini", "modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt", "Skyrim.ini"]
        if destination == "profiles/trial" and name in names:
            identity = str(120 + names.index(name))
        else:
            identity = {"mods/visual": "100", "mods/core": "110"}.get(destination, "1")
        row = dict(path=path, before=dict(path=path, bytes=7, sha256=digest(b"payload"), identity=["1", identity]),
                   after_bytes=3, after_sha256=digest(b"abc"), qualification=self.reference)
        row.update(updates)
        return row

    def node_variant(self, binding, index, node=None, tree=None):
        nodes = copy.deepcopy(binding["nodes"])
        resolved = s7._resolve(nodes[index]["inventory"], self.evidence, "TreeInventory")
        nodes[index] = {**nodes[index], **(node or {}), "inventory": self.ref(s7.seal({**resolved, **(tree or {})}))}
        return s7.seal({**binding, "nodes": nodes})

    def check_binding(self, binding, intent=None):
        return lambda: s7.validate_staged_binding(binding, intent=intent or self.intent, expected=binding, evidence=self.evidence, name_key=self.name_key)

    def test_staged_binding_normalization_rows_are_literal_eligible_and_prebound(self):
        rows = [self.norm_row(), self.norm_row("mods/visual/meta.ini"), self.norm_row("profiles/trial/archives.txt")]
        self.assertEqual(len(self.check_binding(self.staged(rows))()["nodes"]), 3)
        self.assertEqual(len(self.check_binding(self.staged([]))()["nodes"]), 3)
        wrong_before = lambda **c: self.norm_row(before={**self.norm_row()["before"], **c})
        for label, rows, detail in (
                ("settings file", [self.norm_row("profiles/trial/settings.ini")], "normalization exact eligible path"),
                ("game INI", [self.norm_row("profiles/trial/Skyrim.ini")], "normalization exact eligible path"),
                ("payload file", [self.norm_row("mods/visual/textures/a.dds")], "normalization exact eligible path"),
                ("other profile", [self.norm_row(path="profiles/other/modlist.txt")], "normalization exact eligible path"),
                ("before names another path", [self.norm_row(before={**self.norm_row()["before"], "path": "profiles/trial/plugins.txt"})], "normalization exact eligible path"),
                ("duplicate rows", [self.norm_row(), self.norm_row()], "duplicate/colliding"),
                ("before identity drift", [wrong_before(identity=["1", "999"])], "normalization before identity/bytes"),
                ("before size drift", [wrong_before(bytes=8)], "normalization before identity/bytes"),
                ("before hash drift", [wrong_before(sha256=digest(b"other"))], "normalization before identity/bytes"),
                ("qualification unavailable", [self.norm_row(qualification={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")})], "missing evidence")):
            with self.subTest(label):
                self.refused(self.check_binding(self.staged(rows)), detail)
        binding = self.staged([self.norm_row()])
        missing_file = self.node_variant(binding, 2, tree={"files": [f for f in s7._resolve(binding["nodes"][2]["inventory"], self.evidence, "TreeInventory")["files"]
                                                                   if f["path"] != "modlist.txt"]})
        self.refused(self.check_binding(missing_file), "normalization before identity/bytes")
        document = s7._resolve(binding["normalization"], self.evidence, "NormalizationPlan")
        for label, changes in (("instance", dict(instance=s7_root("elsewhere", "10"))), ("profile", dict(profile_path="profiles/other")),
                               ("mods", dict(mod_paths=["mods/visual"]))):
            changed = s7.seal({**document, **changes})
            with self.subTest("targets " + label):
                self.refused(self.check_binding(s7.seal({**binding, "normalization": self.ref(changed)})), "normalization targets")

    def test_staged_binding_nodes_map_one_owned_destination_each_inside_the_work_root(self):
        binding = self.staged()
        profile = binding["nodes"][2]
        def tree_root(path, identity):
            return {"root": {"path": path, "identity": identity}}
        for label, variant, detail in (
                ("staged outside the work root", self.node_variant(binding, 0, dict(staged_path="C:/fixture/other/0"), tree_root("C:/fixture/other/0", binding["nodes"][0]["identity"])),
                 "staged node outside work"),
                ("mod staged as a profile", self.node_variant(binding, 0, dict(kind="PROFILE")), "exactly one staged profile required"),
                ("profile staged as a mod", self.node_variant(binding, 2, dict(kind="MOD")), "exactly one staged profile required"),
                ("kinds swapped between a mod and the profile", s7.seal({**binding, "nodes": [{**binding["nodes"][0], "kind": "PROFILE"}, binding["nodes"][1],
                                                                                       {**binding["nodes"][2], "kind": "MOD"}]}), "staged node kind"),
                ("another volume", self.node_variant(binding, 0, dict(identity=["2", "50"]), tree_root(binding["nodes"][0]["staged_path"], ["2", "50"])),
                 "cross-volume publication"),
                ("tree root identity differs", self.node_variant(binding, 0, tree=tree_root(binding["nodes"][0]["staged_path"], ["1", "999"])), "staged root identity"),
                ("tree root path differs", self.node_variant(binding, 0, tree=tree_root("C:/fixture/work/new/elsewhere", binding["nodes"][0]["identity"])), "staged root identity"),
                ("inventory without directory closure", self.node_variant(binding, 0, tree=dict(files=[{**s7._resolve(binding["nodes"][0]["inventory"], self.evidence, "TreeInventory")["files"][0],
                                                                                                   "path": "a/b.txt"}])), "missing directory closure"),
                ("destination not planned", self.node_variant(binding, 0, dict(destination="mods/extra")), "staged destination coverage"),
                ("destination repeated", self.node_variant(binding, 1, dict(destination="mods/visual")), "duplicate/colliding"),
                ("staged path repeated", self.node_variant(binding, 1, dict(staged_path=binding["nodes"][0]["staged_path"]),
                                                           tree_root(binding["nodes"][0]["staged_path"], binding["nodes"][1]["identity"])), "duplicate/colliding"),
                ("destination missing", s7.seal({**binding, "nodes": [binding["nodes"][0], binding["nodes"][2]]}), "staged destination coverage"),
                ("extra node", s7.seal({**binding, "nodes": binding["nodes"] + [{**profile, "destination": "mods/extra", "kind": "MOD"}]}), "staged destination coverage")):
            with self.subTest(label):
                self.refused(self.check_binding(variant), detail)
        for label, changes, detail in (
                ("another run", dict(run_id="other"), "staged operation"),
                ("another trial", dict(trial_id="other"), "staged operation"),
                ("another operation", dict(operation_id="other"), "staged operation"),
                ("intent Ref of another document", dict(intent=self.ref(s7.seal({**self.intent, "new_work_root": "C:/fixture/work/other"}))), "referenced document drift"),
                ("complete journal with a binding", dict(stage_complete_journal=self.ref(self.event("STAGING_COMPLETE", staged_binding=self.reference))), "stage prefix must precede binding"),
                ("complete journal of another intent", dict(stage_complete_journal=self.ref(self.event("STAGING_COMPLETE", intent=self.reference))), "stage prefix must precede binding"),
                ("complete journal is not the stage end", dict(stage_complete_journal=self.ref(self.event("STAGE_WRITE_INTENT", stage_write=self.stage_write()))), "stage prefix must precede binding"),
                ("staged inventory unavailable", dict(staged_inventory={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}), "missing evidence"),
                ("category map unavailable", dict(categories={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}), "missing evidence"),
                ("winner map unavailable", dict(winners={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}), "missing evidence"),
                ("game inventory unavailable", dict(game_inventory={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}), "missing evidence"),
                ("normalization unavailable", dict(normalization={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}), "missing evidence"),
                ("FOMOD binding unavailable", dict(fomod=[{"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}]), "missing evidence")):
            with self.subTest(label):
                self.refused(self.check_binding(s7.seal({**binding, **changes})), detail)
        self.refused(lambda: s7.validate_staged_binding(binding, intent=self.intent, expected=s7.seal({**binding, "operation_id": "x"}),
                                                         evidence=self.evidence, name_key=self.name_key), "staged binding drift")
        self.refused(self.check_binding(binding, s7.seal({**self.intent, "new_work_root": "C:/fixture/work/other"})), "referenced document drift")

    def test_receipt_binds_every_generated_document_profile_file_and_mod(self):
        binding = self.staged()
        receipt = self.receipt(binding)
        def check(value, bound=binding, expected=None, game=None):
            return lambda: s7.validate_s7_receipt(value, binding=bound, expected=expected or value, evidence=self.evidence, name_key=self.name_key,
                                                  game_inventory=game or self.game)
        self.assertEqual(check(receipt)()["profile"]["local_saves"], True)
        sealed = lambda **changes: s7.seal({**receipt, **changes})
        gone = {"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}
        profile = receipt["profile"]
        for label, value, detail in (
                ("run", sealed(run_id="other"), "receipt/staged run_id"),
                ("trial", sealed(trial_id="other"), "receipt/staged trial_id"),
                ("operation", sealed(operation_id="other"), "receipt/staged operation_id"),
                ("intent", sealed(intent=self.entry_ref), "receipt/staged intent"),
                ("categories", sealed(categories=self.reference), "receipt/staged categories"),
                ("winners", sealed(winners=self.reference), "receipt/staged winners"),
                ("FOMOD", sealed(fomod=[self.reference]), "receipt/staged fomod"),
                ("game inventory", sealed(game_inventory=self.reference), "receipt/staged game_inventory"),
                ("orders", sealed(orders={**receipt["orders"], "rules_sha256": digest(b"other")}), "receipt/staged orders"),
                ("binding Ref of another document", sealed(staged_binding=self.ref(self.staged([self.norm_row()]))), "referenced document drift"),
                ("journal not at VERIFIED", sealed(journal_verified=self.ref(self.event("COMMITTED", staged_binding=receipt["staged_binding"]))), "receipt verified prefix"),
                ("journal naming another binding", sealed(journal_verified=self.ref(self.event("VERIFIED"))), "receipt verified prefix"),
                ("base receipt unavailable", sealed(base_install_receipt=gone), "missing evidence"),
                ("protection differs", sealed(protection_before={**receipt["protection_before"], "formal": self.entry_ref}), "receipt protection binding"),
                ("mod dropped", sealed(mods=receipt["mods"][:1]), "receipt mod coverage/identity"),
                ("mod identity", sealed(mods=[{**receipt["mods"][0], "identity": ["1", "999"]}, receipt["mods"][1]]), "receipt mod coverage/identity"),
                ("profile root path", sealed(profile={**profile, "root": {**profile["root"], "path": "C:/fixture/instance/profiles/other"}}), "published profile identity"),
                ("profile root identity", sealed(profile={**profile, "root": {**profile["root"], "identity": ["1", "999"]}}), "published profile identity"),
                ("profile file dropped", sealed(profile={**profile, "files": profile["files"][:-1]}), "profile staged inventory"),
                ("profile file changed", sealed(profile={**profile, "files": [{**profile["files"][0], "sha256": digest(b"x")}] + profile["files"][1:]}), "profile staged inventory"),
                ("saves copied in", sealed(profile={**profile, "save_files": [profile["files"][0]]}), "new empty local saves and seeded INIs required"),
                ("INI sources dropped", sealed(profile={**profile, "ini_sources": []}), "new empty local saves and seeded INIs required"),
                ("INI source unavailable", sealed(profile={**profile, "ini_sources": [gone]}), "missing evidence"),
                ("saves outside the profile", sealed(profile={**profile, "saves_root": s7_root("instance/profiles/other/saves", "61")}), "profile local saves root"),
                ("saves are the profile itself", sealed(profile={**profile, "saves_root": profile["root"]}), "profile local saves root"),
                ("runtime ready", sealed(runtime_ready=True), "document"),
                ("accepted", sealed(accepted=True), "document")):
            with self.subTest(label):
                self.refused(check(value), detail)
        self.refused(check(receipt, expected=sealed(run_id="other")), "install receipt drift")
        self.refused(check(receipt, game=self.game_without_manifest()), "base/CC inventory drift")
        without = self.node_variant(binding, 2, tree=dict(files=[f for f in s7._resolve(binding["nodes"][2]["inventory"], self.evidence, "TreeInventory")["files"] if f["path"] != "Skyrim.ini"]))
        self.refused(check(self.receipt(without), without), "effective profile lists/settings/INI missing")
        two_profiles = s7.seal({**binding, "nodes": [{**binding["nodes"][0], "kind": "PROFILE"}] + binding["nodes"][1:]})
        self.refused(check(self.receipt(two_profiles), two_profiles), "one staged profile required")

    def game_without_manifest(self):
        return s7.seal({**self.game, "cc_manifest": self.ref(b"another manifest")})

    def test_runner_contract_and_tool_admission_pin_every_current_fact(self):
        runner, current = self.runner()
        def admit(production=True, evidence=None, **changes):
            contract = s7.seal({**runner, **changes})
            observed = {k: contract[k] for k in current}
            return lambda: s7.validate_runner_contract(contract, current=observed, evidence=evidence or self.evidence, production=production)
        self.assertEqual(admit()()["scope"], "WINDOWS_QUALIFIED")
        self.assertEqual(admit(False, scope="SYNTHETIC_ONLY", windows_fixture=None)()["scope"], "SYNTHETIC_ONLY")
        fixture = {"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}
        for label, call, detail, code in (
                ("synthetic scope in production", admit(scope="SYNTHETIC_ONLY"), "Windows runner qualification required", "S7_NOT_QUALIFIED"),
                ("no Windows fixture in production", admit(windows_fixture=None), "Windows runner qualification required", "S7_NOT_QUALIFIED"),
                ("unavailable Windows fixture", admit(windows_fixture=fixture), "missing evidence", None),
                ("unavailable S5 seal", admit(s5_seal=fixture), "missing evidence", None),
                ("unavailable checks", admit(checks=fixture), "missing evidence", None),
                ("only two function pins", admit(functions=runner["functions"][:2]), "runner function pins", None),
                ("repeated function pin", admit(functions=[runner["functions"][0]] * 3), "runner function pins", None),
                ("four function pins", admit(functions=runner["functions"] + [runner["functions"][0]]), "runner function pins", None),
                ("unknown function", admit(functions=runner["functions"][:2] + [dict(name="run_cli_fast", sha256=digest())]), "document", None)):
            with self.subTest(label):
                self.refused(call, detail, code)
        drift = dict(implementation_commit="b" * 40, checked_tree_sha256=digest(b"x"), runner_sha256=digest(b"y"), functions=runner["functions"][::-1],
                     s5_seal=self.entry_ref, checks=self.entry_ref, windows_fixture=None)
        self.assertEqual(set(drift), set(current))
        for key, value in drift.items():
            drifted = {**current, key: value}
            with self.subTest(drift=key):
                self.refused(lambda: s7.validate_runner_contract(runner, current=drifted, evidence=self.evidence), "runner admission drift")
        for label, observed in (("missing key", {k: v for k, v in current.items() if k != "checks"}), ("extra key", {**current, "scope": "WINDOWS_QUALIFIED"}),
                                ("not an object", None)):
            with self.subTest(label):
                self.refused(lambda: s7.validate_runner_contract(runner, current=observed, evidence=self.evidence), "current runner observations")
        admission = s7.seal(dict(schema="modops.s7-tool-admission.v1", s5_admission=self.reference, s5_seal=self.reference, runner_contract=self.ref(runner)))
        original = self.evidence[self.reference["path"]]
        def tool(value=admission, graph=None, admission_bytes=original, seal_bytes=original, contract=runner, production=True):
            return lambda: s7.validate_tool_admission(value, runner=contract, current=current, s5_admission_bytes=admission_bytes, s5_seal_bytes=seal_bytes,
                                                      current_graph=graph or {"runner_sha256": runner["runner_sha256"]}, evidence=self.evidence, production=production)
        self.assertEqual(tool()()["s5_seal"], self.reference)
        other_seal = s7.seal({**admission, "s5_seal": self.entry_ref})
        for label, call, detail in (
                ("admission bytes drift", tool(admission_bytes=b"other"), "original S5 admission/seal drift"),
                ("seal bytes drift", tool(seal_bytes=b"other"), "original S5 admission/seal drift"),
                ("runner contract of another document", tool(contract=s7.seal({**runner, "scope": "SYNTHETIC_ONLY"})), "referenced document drift"),
                ("admission names another S5 seal", tool(other_seal), "original S5 admission/seal drift"),
                ("graph without the runner hash", tool(graph={"runner_sha256": digest(b"stale")}), "S5 full runner binding"),
                ("graph without the runner hash key", tool(graph={"x": 1}), "S5 full runner binding"),
                ("graph not an object", tool(graph="x"), "S5 full runner binding"),
                ("admission and contract name different seals", tool(s7.seal({**admission, "s5_seal": self.ref(b"another seal")}), seal_bytes=b"another seal"),
                 "S5 full runner binding")):
            with self.subTest(label):
                self.refused(call, detail)
        synthetic = s7.seal({**runner, "scope": "SYNTHETIC_ONLY"})
        synthetic_admission = s7.seal({**admission, "runner_contract": self.ref(synthetic)})
        self.refused(tool(synthetic_admission, contract=synthetic), "Windows runner qualification required", "S7_NOT_QUALIFIED")
        self.assertEqual(tool(synthetic_admission, contract=synthetic, production=False)()["runner_contract"], self.ref(synthetic))

    # --- pending gate and pending-temp families ----------------------------------------------------------------------------
    def test_pending_gate_refuses_every_unqualified_or_serialized_observation(self):
        target, ledger = self.intent["instance"], s7_root("ledger", "90")
        gone = {"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}
        def qualified(**changes):
            return s7.seal({**dict(schema="modops.s7-qualified-ledger.v1", instance=target, anchor=s7_root("instance/modops/s7", "91"),
                                   ledger=ledger, s5a_qualification=self.reference), **changes})
        qref = self.ref(qualified())
        def clear(**changes):
            return s7.seal({**dict(schema="modops.s7-pending-gate.v1", state="CLEAR", target=target, ledger=ledger, qualification=qref, reason="CLEAR"), **changes})
        def check(gate, expected=None, stage="install", tgt=target, qual=qref):
            return lambda: s7.validate_pending_gate(gate, expected=gate if expected is None else expected, evidence=self.evidence,
                                                    name_key=self.name_key, stage=stage, target=tgt, expected_qualification=qual)
        self.assertEqual(check(clear())()["state"], "CLEAR")
        other_instance = self.ref(qualified(instance=s7_root("elsewhere", "10")))
        unavailable = self.ref(qualified(s5a_qualification=gone))
        refusals = "pending/unknown/serialized ownership refuses"
        for label, call, detail in (
                ("clear with a pending reason", check(clear(reason="PENDING")), refusals),
                ("clear without a target", check(clear(target=None)), "qualified gate binding"),
                ("clear without a ledger", check(clear(ledger=None)), "qualified gate binding"),
                ("clear without qualification", check(clear(qualification=None)), "qualified gate binding"),
                ("clear naming another qualification", check(clear(qualification=self.reference)), "qualified gate binding"),
                ("caller expects no qualification", check(clear(), qual=None), "qualified gate binding"),
                ("caller has no target", check(clear(), tgt=None), "qualified gate binding"),
                ("clear for another target", check(clear(target=s7_root("elsewhere", "10"))), "qualified gate binding"),
                ("ledger root differs from its binding", check(clear(ledger=s7_root("ledger", "999"))), "ledger identity binding"),
                ("binding for another instance", check(clear(qualification=other_instance), qual=other_instance), "ledger identity binding"),
                ("S5a qualification unavailable", check(clear(qualification=unavailable), qual=unavailable), "missing evidence"),
                ("drifted observation", check(clear(), expected=clear(ledger=s7_root("ledger", "91"))), "pending observation drift"),
                ("unknown stage", check(clear(), stage="deploy"), "pending stage"),
                ("gate not an object", lambda: s7.validate_pending_gate("clear", expected="clear", evidence=self.evidence, name_key=self.name_key,
                                                                        stage="install", target=target), "pending gate object")):
            with self.subTest(label):
                self.refused(call, detail)
        for reason in ("TARGET_REQUIRED", "PENDING", "LEDGER_MISSING", "SIDECAR_MISSING", "UNREADABLE", "MALFORMED", "CAP_EXCEEDED", "BINDING_DRIFT"):
            with self.subTest(reason=reason):
                self.refused(check(clear(state="HARD_STOP", reason=reason)), refusals)
        no_target = lambda **c: s7.seal({**dict(schema="modops.s7-pending-gate.v1", state="NO_TARGET", stage="acquire", sealed_plan=self.reference, authority="NONE"), **c})
        self.assertEqual(check(no_target(), stage="acquire", tgt=None, qual=None)()["state"], "NO_TARGET")
        for label, call, detail in (
                ("target given", check(no_target(), stage="acquire", qual=None), "target-free acquire only"),
                ("qualification expected", check(no_target(), stage="acquire", tgt=None), "target-free acquire only"),
                ("install stage", check(no_target(), stage="install", tgt=None, qual=None), "target-free acquire only"),
                ("plan unavailable", check(no_target(sealed_plan=gone), stage="acquire", tgt=None, qual=None), "missing evidence")):
            with self.subTest(label):
                self.refused(call, detail)
        witness = lambda path, component: dict(path=path, ancestor=target, absent_component=component)
        absent = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="NO_S7_LEDGER", target=target, authority="NONE",
                              ledger_namespace=witness("modops/s7", "modops"), qualification=witness("modops/s5a-qualification.json", "modops")))
        self.assertEqual(check(absent, qual=None)()["state"], "NO_S7_LEDGER")
        swapped = s7.seal({**absent, "qualification": witness("modops/s7", "modops")})
        for label, call, detail in (
                ("another target", check(absent, qual=None, tgt=s7_root("elsewhere", "10")), "cannot downgrade qualified target"),
                ("qualification expected", check(absent), "cannot downgrade qualified target"),
                ("witness for the wrong path", check(swapped, qual=None), "literal absence path")):
            with self.subTest(label):
                self.refused(call, detail)

    def test_pending_temp_journal_refuses_each_inconsistent_tuple(self):
        ledger = s7_root("ledger", "90")
        def pending_with(**changes):
            return s7.seal({**dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
                instance=self.intent["instance"], intent=self.intent_ref, intent_document=self.intent, entry_receipt_document=self.entry,
                slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"), **changes})
        def temp(pending, **updates):
            raw = s7.canonical(pending)
            base = dict(schema="modops.s7-pending-temp.v1", instance=pending["instance"], operation_id=pending["operation_id"],
                        temp=dict(path=ledger["path"] + "/" + pending["slot_source"], identity=["1", "91"], bytes=len(raw), sha256=digest(raw)),
                        creator=dict(pid=123, creation_time=999), pending_document=pending, phase="TEMP_PREPARED", previous=None, absent=False)
            return s7.seal({**base, **updates})
        def check(*events, at=ledger):
            return lambda: s7.validate_pending_temp_journal(list(events), evidence=self.evidence, ledger=at, name_key=self.name_key)
        pending = pending_with()
        prepared = temp(pending)
        removing = temp(pending, phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared))
        removed = temp(pending, phase="TEMP_REMOVED", previous=self.ref(removing), absent=True)
        self.assertEqual(len(check(prepared)()), 1)
        self.assertEqual(len(check(prepared, removing)()), 2)
        self.assertEqual(len(check(prepared, removing, removed)()), 3)
        other_prepared = temp(pending_with(operation_id="other", slot_source=".pending-other-nonce.tmp"))
        elsewhere = self.ref(other_prepared)
        for label, call, detail in (
                ("no events", check(), "pending-temp phase count"),
                ("four events", check(prepared, removing, removed, removed), "pending-temp phase count"),
                ("initial event with a previous Ref", check(temp(pending, previous=self.ref(prepared))), "temp initial previous"),
                ("prepared event already absent", check(temp(pending, absent=True)), "temp phase/absence"),
                ("remove intent already absent", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared), absent=True)), "temp phase/absence"),
                ("phase out of order", check(prepared, temp(pending, phase="TEMP_REMOVED", previous=self.ref(prepared), absent=True)), "temp phase/absence"),
                ("previous Ref of another event", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT", previous=elsewhere)), "referenced document drift"),
                ("previous missing", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT")), "document"),
                ("creator changes", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared), creator=dict(pid=124, creation_time=999))), "temp tuple drift"),
                ("temp identity changes", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared),
                                                                temp={**prepared["temp"], "identity": ["1", "92"]})), "temp tuple drift"),
                ("operation changes", check(prepared, temp(pending, phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared), operation_id="other")), "temp tuple drift"),
                ("pending changes", check(prepared, temp(pending_with(trial_id="trial2"), phase="TEMP_REMOVE_INTENT", previous=self.ref(prepared))), "temp tuple drift"),
                ("event for another operation", check(temp(pending, operation_id="other")), "temp pending identity"),
                ("event for another instance", check(temp(pending, instance=s7_root("elsewhere", "10"))), "temp pending identity"),
                ("pending for another run than its intent", check(temp(pending_with(run_id="other"))), "embedded pending binding"),
                ("pending for another trial than its intent", check(temp(pending_with(trial_id="other"))), "embedded pending binding"),
                ("pending for another operation than its intent", check(temp(pending_with(operation_id="other", slot_source=".pending-other-nonce.tmp"))), "embedded pending binding"),
                ("intent for another instance", check(temp(pending_with(instance=s7_root("elsewhere", "10")))), "embedded pending binding"),
                ("entry receipt of another run", check(temp(pending_with(entry_receipt_document=s7.seal({**self.entry, "run_id": "other"})))), "embedded pending binding"),
                ("entry receipt of another intent", check(temp(pending_with(entry_receipt_document=s7.seal({**self.entry, "evidence_sha256": digest(b"x")})))),
                 "entry receipt not bound"),
                ("intent Ref of other bytes", check(temp(pending_with(intent=self.reference))), "embedded intent ref"),
                ("slot not a pending temporary", check(temp(pending_with(slot_source=".other-nonce.tmp"))), "temp source/volume"),
                ("slot of another operation", check(temp(pending_with(slot_source=".pending-another-nonce.tmp"))), "temp source/volume"),
                ("slot inside a folder", check(temp(pending_with(slot_source=".pending-operation-n/x.tmp"))), "temp source/volume"),
                ("slot not a temporary name", check(temp(pending_with(slot_source=".pending-operation-nonce.json"))), "temp source/volume"),
                ("temporary outside the ledger", check(temp(pending, temp={**prepared["temp"], "path": "C:/fixture/other/.pending-operation-nonce.tmp"})), "temp source/volume"),
                ("temporary on another volume", check(temp(pending, temp={**prepared["temp"], "identity": ["2", "91"]})), "temp source/volume"),
                ("temporary of other length", check(temp(pending, temp={**prepared["temp"], "bytes": prepared["temp"]["bytes"] + 1})), "complete pending temp bytes"),
                ("temporary of other hash", check(temp(pending, temp={**prepared["temp"], "sha256": digest(b"x")})), "complete pending temp bytes"),
                ("creator without a process", check(temp(pending, creator=dict(pid=0, creation_time=999))), "document"),
                ("creator without a creation time", check(temp(pending, creator=dict(pid=123, creation_time=0))), "document"),
                ("ledger not a root", check(prepared, at={"path": "ledger"}), "")):
            with self.subTest(label):
                self.refused(call, detail)
        self.assertEqual(len(check(prepared, at=dict(path="C:\\fixture\\ledger", identity=["1", "90"]))()), 1)


    # --- journal grammar: staging, binding, publication, commit, view, rollback and closed payloads -------------------------
    def staged_prefix(self):
        prepared, lease_intent, held = self.lease()
        root_write, root_done = self.work_root(held)
        write = self.event("STAGE_WRITE_INTENT", root_done, stage_write=self.stage_write())
        written = self.event("STAGE_WRITTEN", write, created=dict(kind="DIR", path=write["stage_write"]["path"], identity=["1", "81"],
                                                                 bytes=None, sha256=None, inventory=None))
        return [prepared, lease_intent, held, root_write, root_done, write, written, self.event("STAGING_COMPLETE", written)]

    def test_journal_grammar_orders_binding_publication_commit_view_and_lease_release(self):
        prefix = self.staged_prefix()
        complete = prefix[-1]
        held = prefix[2]
        binding = self.ref(b"staged binding")
        nodes = [dict(kind="MOD", path="mods/visual", identity=["1", "50"], inventory=self.reference)]
        bound = self.event("STAGED_BOUND", complete, staged_binding=binding)
        publish = self.event("PUBLISH_INTENT", bound, staged_binding=binding, nodes=nodes)
        published = self.event("PUBLISHED", publish, staged_binding=binding, nodes=nodes)
        verified = self.event("VERIFIED", published, staged_binding=binding)
        committed = self.event("COMMITTED", verified, staged_binding=binding)
        release = self.event("LEASE_RELEASE_INTENT", committed, staged_binding=binding, lease_held=held["lease_held"])
        released = self.event("LEASE_RELEASED", release, staged_binding=binding, lease_held=held["lease_held"])
        view = self.event("VIEW_VERIFIED", released, staged_binding=binding)
        full = [*prefix, bound, publish, published, verified, committed, release, released, view]
        self.assertEqual(self.journal(full)[-1]["phase"], "VIEW_VERIFIED")
        again = self.event("PUBLISH_INTENT", published, staged_binding=binding, nodes=nodes)
        second = self.event("PUBLISHED", again, staged_binding=binding, nodes=nodes)
        self.assertEqual(self.journal([*prefix, bound, publish, published, again, second])[-1]["phase"], "PUBLISHED")
        cases = {
            "binding before the stage is complete": [*prefix[:-1], self.event("STAGED_BOUND", prefix[-2], staged_binding=binding)],
            "binding event without a binding": [*prefix, self.event("STAGED_BOUND", complete)],
            "binding twice": [*prefix, bound, self.event("STAGED_BOUND", bound, staged_binding=binding)],
            "publication before the binding": [*prefix, self.event("PUBLISH_INTENT", complete, nodes=nodes)],
            "published nodes differ from the intent": [*prefix, bound, publish, self.event("PUBLISHED", publish, staged_binding=binding, nodes=[])],
            "verified before published": [*prefix, bound, self.event("VERIFIED", bound, staged_binding=binding)],
            "committed before verified": [*prefix, bound, publish, published, self.event("COMMITTED", published, staged_binding=binding)],
            "view before commit": [*prefix, bound, publish, published, verified, self.event("VIEW_VERIFIED", verified, staged_binding=binding)],
            "view with the lease still held": [*prefix, bound, publish, published, verified, committed, self.event("VIEW_VERIFIED", committed, staged_binding=binding)],
            "rollback after commit": [*prefix, bound, publish, published, verified, committed, self.event("ROLLBACK_INTENT", committed, staged_binding=binding)],
            "binding forgotten after it was bound": [*prefix, bound, publish, published, self.event("VERIFIED", published)],
            "another binding after it was bound": [*prefix, bound, publish, published, self.event("VERIFIED", published, staged_binding=self.reference)],
            "event after the view": [*full, self.event("HARD_STOP", view, staged_binding=binding)],
            "staging complete twice": [*prefix, self.event("STAGING_COMPLETE", complete)],
            "staging complete before any staging": [prefix[0], prefix[1], held, self.event("STAGING_COMPLETE", held)],
            "NO_STAGE after staging": [*prefix[:5], self.event("PRESTAGE_VERIFIED", prefix[4])],
            "NO_STAGE resolved without verification": [prefix[0], self.event("PRESTAGE_RESOLVED", prefix[0])]}
        for label, events in cases.items():
            with self.subTest(label):
                self.refused(lambda: self.journal(events), "")
        # Detail-level reasons for the grammar rules
        for detail, events in (
                ("binding before complete stage", cases["binding before the stage is complete"]),
                ("binding before complete stage", cases["binding event without a binding"]),
                ("binding before complete stage", cases["binding twice"]),
                ("publication before binding/after abort", cases["publication before the binding"]),
                ("publication/rollback node drift", cases["published nodes differ from the intent"]),
                ("invalid commit/view transition", cases["verified before published"]),
                ("invalid commit/view transition", cases["committed before verified"]),
                ("invalid commit/view transition", cases["view before commit"]),
                ("lease must be released", cases["view with the lease still held"]),
                ("cannot roll back committed install", cases["rollback after commit"]),
                ("staged binding changed", cases["binding forgotten after it was bound"]),
                ("staged binding changed", cases["another binding after it was bound"]),
                ("events after terminal", cases["event after the view"]),
                ("invalid staging completion", cases["staging complete twice"]),
                ("invalid staging completion", cases["staging complete before any staging"]),
                ("NO_STAGE after staging", cases["NO_STAGE after staging"]),
                ("NO_STAGE without verification", cases["NO_STAGE resolved without verification"])):
            with self.subTest(detail):
                self.refused(lambda: self.journal(events), detail)

    def test_journal_rollback_and_hard_stop_close_the_prefix(self):
        prefix = self.staged_prefix()
        held, written = prefix[2], prefix[4]
        nodes = [dict(kind="MOD", path="mods/visual", identity=["1", "50"], inventory=self.reference)]
        rolling = self.event("ROLLBACK_INTENT", written, nodes=nodes)
        removed = self.event("REMOVED", rolling, nodes=nodes)
        release = self.event("LEASE_RELEASE_INTENT", removed, lease_held=held["lease_held"])
        released = self.event("LEASE_RELEASED", release, lease_held=held["lease_held"])
        finished = self.event("ROLLED_BACK", released)
        self.assertEqual(self.journal([*prefix[:5], rolling, removed, release, released, finished])[-1]["phase"], "ROLLED_BACK")
        self.refused(lambda: self.journal([*prefix[:5], rolling, self.event("REMOVED", rolling, nodes=[])]), "publication/rollback node drift")
        self.refused(lambda: self.journal([*prefix[:5], rolling, removed, self.event("ROLLED_BACK", removed)]), "lease must be released")
        self.refused(lambda: self.journal([*prefix[:5], self.event("ROLLED_BACK", written)]), "lease must be released")
        # HARD_STOP and ROLLBACK_FAILED may close any open intent, but nothing may follow them.
        write = self.event("STAGE_WRITE_INTENT", prefix[4], stage_write=self.stage_write(path="C:/fixture/work/new/second"))
        for phase in ("HARD_STOP", "ROLLBACK_FAILED"):
            stopped = self.event(phase, write)
            with self.subTest(phase):
                self.assertEqual(self.journal([*prefix[:5], write, stopped])[-1]["phase"], phase)
                self.refused(lambda: self.journal([*prefix[:5], write, stopped, self.event("ROLLBACK_INTENT", stopped)]), "events after terminal")
        self.refused(lambda: self.journal([*prefix[:5], write, self.event("STAGING_COMPLETE", write)]), "unclosed intent")

    def test_journal_payloads_pairs_and_chain_are_closed(self):
        prepared, lease_intent, held = self.lease()
        rw, rd = self.work_root(held)
        write = self.event("STAGE_WRITE_INTENT", rd, stage_write=self.stage_write())
        def written(**created):
            made = dict(kind="DIR", path=write["stage_write"]["path"], identity=["1", "81"], bytes=None, sha256=None, inventory=None)
            return self.event("STAGE_WRITTEN", write, created={**made, **created})
        base = [prepared, lease_intent, held, rw, rd, write]
        self.assertEqual(self.journal([*base, written()])[-1]["phase"], "STAGE_WRITTEN")
        file_write = self.stage_write("FILE", expected_bytes=3, expected_sha256=digest(b"abc"), expected_content=dict(kind="BYTES", content=self.ref(b"abc")))
        file_intent = self.event("STAGE_WRITE_INTENT", rd, stage_write=file_write)
        file_done = lambda **c: self.event("STAGE_WRITTEN", file_intent, created={**dict(
            kind="FILE", path=file_write["path"], identity=["1", "82"], bytes=3, sha256=digest(b"abc"), inventory=None), **c})
        self.assertEqual(self.journal([prepared, lease_intent, held, rw, rd, file_intent, file_done()])[-1]["created"]["bytes"], 3)
        other_intent = self.ref(self.event("PREPARED"))
        other_held = self.event("LEASE_HELD", lease_intent, lease_held=dict(intent_event=self.ref(prepared), identity=["1", "80"]))
        scratch_events = self.extraction_prefix()
        for label, events, detail in (
                ("first event not PREPARED", [self.event("LEASE_INTENT", lease_intent=lease_intent["lease_intent"])], "journal must start PREPARED"),
                ("PREPARED repeated", [prepared, self.event("PREPARED", prepared)], "duplicate PREPARED"),
                ("sequence gap", [prepared, s7.seal({**lease_intent, "sequence": 5})], "journal chain gap"),
                ("previous hash wrong", [prepared, s7.seal({**lease_intent, "previous_sha256": digest(b"x")})], "journal chain gap"),
                ("first event with a previous hash", [s7.seal({**prepared, "previous_sha256": digest(b"x")})], "journal chain gap"),
                ("another run", [s7.seal({**prepared, "run_id": "other"})], "journal operation binding"),
                ("another trial", [s7.seal({**prepared, "trial_id": "other"})], "journal operation binding"),
                ("another operation", [s7.seal({**prepared, "operation_id": "other"})], "journal operation binding"),
                ("another intent Ref", [s7.seal({**prepared, "intent": self.reference})], "journal operation binding"),
                ("another entry receipt Ref", [s7.seal({**prepared, "entry_receipt": self.reference})], "journal operation binding"),
                ("PREPARED with a stage payload", [s7.seal({**prepared, "stage_write": self.stage_write()})], "journal payload: PREPARED/stage_write"),
                ("PREPARED with a lease payload", [s7.seal({**prepared, "lease_intent": lease_intent["lease_intent"]})], "journal payload: PREPARED/lease_intent"),
                ("stage intent without its payload", [prepared, lease_intent, held, rw, rd, s7.seal({**write, "stage_write": None})], "journal payload"),
                ("stage intent with an extraction payload", [prepared, lease_intent, held, rw, rd, s7.seal({**write, "extract_intent": self.extract})], "journal payload"),
                ("PREPARED with a recovery proof", [s7.seal({**prepared, "intent_recovery": self.reference})], "unexpected intent recovery"),
                ("stage intent with a recovery proof", [prepared, lease_intent, held, rw, rd, s7.seal({**write, "intent_recovery": self.reference})], "unexpected intent recovery"),
                ("completion without an intent", [prepared, self.event("LEASE_HELD", prepared, lease_held=held["lease_held"])], "completion without intent"),
                ("scratch removal without an intent", [*base, written(), self.event("STAGE_SCRATCH_REMOVED", written(), scratch=dict(
                    root=self.tree["root"], ownership_event=self.reference, inventory=self.reference, recovery=None))], "completion without intent"),
                ("intent not closed by its pair", [prepared, lease_intent, self.event("LEASE_INTENT", lease_intent, lease_intent=lease_intent["lease_intent"])], "unclosed intent"),
                ("lease held for another intent", [prepared, lease_intent, other_held], "referenced document drift"),
                ("stage pair of another kind", [*base, written(kind="FILE")], "stage pair"),
                ("stage pair of another path", [*base, written(path="C:/fixture/work/new/other")], "stage pair"),
                ("directory completion with bytes", [*base, written(bytes=0)], "directory completion fields"),
                ("directory completion with a hash", [*base, written(sha256=digest())], "directory completion fields"),
                ("file completion of other bytes", [prepared, lease_intent, held, rw, rd, file_intent, file_done(bytes=4)], "file completion bytes"),
                ("file completion of another hash", [prepared, lease_intent, held, rw, rd, file_intent, file_done(sha256=digest(b"x"))], "file completion bytes"),
                ("file completion with an inventory", [prepared, lease_intent, held, rw, rd, file_intent, file_done(inventory=self.reference)], "file completion bytes"),
                ("stage write outside the work root", [prepared, lease_intent, held, rw, rd, self.event("STAGE_WRITE_INTENT", rd, stage_write=self.stage_write(path="C:/fixture/elsewhere/x"))],
                 "stage outside work root"),
                ("stage write malformed", [prepared, lease_intent, held, rw, rd, self.event("STAGE_WRITE_INTENT", rd, stage_write=self.stage_write("FILE"))], "FILE write fields"),
                ("extraction before staging begins", [*scratch_events[:3], self.event("STAGE_EXTRACT_INTENT", scratch_events[2], extract_intent=self.extract)], "extraction outside staging"),
                ("extraction by another installer", [*scratch_events[:5], self.event("STAGE_EXTRACT_INTENT", scratch_events[4], extract_intent={
                    **self.extract, "installer": {"pid": 5, "creation_filetime": "9"}})], "extraction actor"),
                ("extraction with a malformed context", [*scratch_events[:5], self.event("STAGE_EXTRACT_INTENT", scratch_events[4], extract_intent={
                    **self.extract, "timeout_ms": 5})], "ZIP native fields"),
                ("extraction outside the work root", [*scratch_events[:5], self.event("STAGE_EXTRACT_INTENT", scratch_events[4], extract_intent={
                    **self.extract, "root": s7_root("elsewhere/extract", "40")})], "extraction root was not exclusively created"),
                ("not a list", None, "per-archive journal budget"),
                ("empty", [], "per-archive journal budget")):
            with self.subTest(label):
                if events is None:
                    self.refused(lambda: self.journal(None), detail)
                else:
                    self.refused(lambda: self.journal(events), detail)
        for count in (-1, 4097, True, None, "1"):
            with self.subTest(count=count):
                self.refused(lambda: self.journal([prepared], count=count), "archive count")
        # A pair completed with different removal payloads is a drifted pair.
        prefix = self.extraction_prefix()
        started = prefix[-1]
        extracted = self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(self.tree)))
        scratch = self.scratch(extracted)
        remove = self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=scratch)
        self.refused(lambda: self.journal([*prefix, extracted, remove, self.event("STAGE_SCRATCH_REMOVED", remove, scratch={
            **scratch, "inventory": self.ref(s7.seal({**self.tree, "files": []}))})]), "release/removal pair drift")
        recovered = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=self.ref(started), source_outcome=self.ref(extracted),
                                 backend="ZIP_STDLIB", installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()),
                                 job=None, job_state=None, job_members=None, job_query=None))
        with_recovery = {**scratch, "recovery": self.ref(recovered)}
        recovering = self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=with_recovery)
        self.assertEqual(self.journal([*prefix, extracted, recovering])[-1]["phase"], "STAGE_SCRATCH_REMOVE_INTENT")
        wrong_source = s7.seal({**recovered, "source_outcome": self.ref(started)})
        self.refused(lambda: self.journal([*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch={
            **scratch, "recovery": self.ref(wrong_source)})]), "recovery must preserve original EXTRACTED")
        no_source = s7.seal({**recovered, "source_outcome": None})
        self.refused(lambda: self.journal([*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch={
            **scratch, "recovery": self.ref(no_source)})]), "recovery must preserve original EXTRACTED")


    def test_staged_binding_orders_cover_selected_mods_and_enabled_plugins(self):
        binding = self.staged()
        orders = binding["orders"]
        masters = self.game["masters"]
        disabled = {**masters[1], "enabled": False}
        def with_orders(**changes):
            return self.check_binding(s7.seal({**binding, "orders": {**orders, **changes}}))
        self.assertEqual(with_orders(plugin_earliest_first=["BASE.ESM", "cc.esl"])()["orders"]["capacity_status"], "NOT_ADMITTED_S7A")
        self.assertEqual(with_orders(asset_highest_first=["core", "visual"])()["orders"]["capacity_status"], "NOT_ADMITTED_S7A")
        for label, changes, detail in (
                ("asset order missing a mod", dict(asset_highest_first=["visual"]), "asset order must cover"),
                ("asset order with an unselected mod", dict(asset_highest_first=["visual", "core", "extra"]), "asset order must cover"),
                ("asset order repeating a mod", dict(asset_highest_first=["visual", "visual"]), "asset order must cover"),
                ("plugin order with an unlisted plugin", dict(plugin_earliest_first=["Base.esm", "CC.esl", "Other.esp"]), "plugin order must list"),
                ("plugin order missing a plugin", dict(plugin_earliest_first=["Base.esm"]), "plugin order must list"),
                ("plugin order repeating a plugin", dict(plugin_earliest_first=["Base.esm", "BASE.ESM"]), "plugin order must list"),
                ("plugin order naming a disabled plugin", dict(plugin_metadata=[masters[0], disabled]), "plugin order must list"),
                ("duplicate plugin metadata", dict(plugin_metadata=[masters[0], masters[0], masters[1]]), "duplicate/colliding")):
            with self.subTest(label):
                self.refused(with_orders(**changes), detail)


    # --- entry points validate their own arguments; remaining families found by the mutation campaign -----------------------
    def test_entry_points_refuse_schema_violations_in_the_arguments_they_receive(self):
        extra = lambda document: s7.seal({**document, "unexpected": 1})
        fomod, handoff = self.fomod_fixture()
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        provider = lambda **c: {**dict(kind="MOD", id="visual", file=s7_file("a.dds"), enabled=True, asset_rank=0), **c}
        def winners(rows, order=("visual",)):
            return lambda: s7.build_file_winner_map(rows, list(order), plan_sha256=digest(), modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key)
        winners([provider()])()
        odd_file = {k: v for k, v in s7_file("a.dds").items() if k != "identity"}
        zip_end = dict(backend="ZIP_STDLIB", reason="ZIP_RAISED", original_code="BadZipFile", exit_code=None, proof="ZIP_UNWOUND",
                       runner_contract=None, child_exited=None, job_tree_gone=None)
        event_ref = self.ref(self.event("STAGE_EXTRACT_INTENT", extract_intent=self.extract))
        aborted = dict(intent_event=event_ref, inventory=self.ref(self.tree), termination=zip_end)
        abort = lambda document: (lambda: s7.validate_extraction_abort(document, intent_event=event_ref, intent=self.extract, listing=self.listing,
                                                                         evidence=self.evidence, name_key=self.name_key))
        recovery_doc = s7.seal(dict(schema="modops.s7-extraction-recovery.v1", intent_event=event_ref, source_outcome=None, backend="ZIP_STDLIB",
                                    installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()),
                                    job=None, job_state=None, job_members=None, job_query=None))
        recover = lambda document: (lambda: s7.validate_extraction_recovery(document, intent_event=event_ref, intent=self.extract, listing=self.listing,
                                                                              inventory=self.tree, evidence=self.evidence, name_key=self.name_key))
        write = self.stage_write()
        tail_event = self.event("STAGE_WRITE_INTENT", stage_write=write)
        tail = self.tail(write)
        proof = self.recovery(tail_event, tail)
        binding = self.staged()
        runner, current = self.runner()
        admission = s7.seal(dict(schema="modops.s7-tool-admission.v1", s5_admission=self.reference, s5_seal=self.reference, runner_contract=self.ref(runner)))
        original = self.evidence[self.reference["path"]]
        target = self.intent["instance"]
        absent = s7.seal(dict(schema="modops.s7-pending-gate.v1", state="NO_S7_LEDGER", target=target, authority="NONE",
                              ledger_namespace=dict(path="modops/s7", ancestor=target, absent_component="modops"),
                              qualification=dict(path="modops/s5a-qualification.json", ancestor=target, absent_component="modops")))
        pending = s7.seal(dict(schema="modops.s7-install-pending.v1", operation_id="operation", run_id="run", trial_id="trial",
                               instance=target, intent=self.intent_ref, intent_document=self.intent, entry_receipt_document=self.entry,
                               slot_source=".pending-operation-nonce.tmp", journal_root="operations/operation/journal"))
        ledger = s7_root("ledger", "90")
        raw = s7.canonical(pending)
        prepared = s7.seal(dict(schema="modops.s7-pending-temp.v1", instance=target, operation_id="operation",
                                temp=dict(path=ledger["path"] + "/" + pending["slot_source"], identity=["1", "91"], bytes=len(raw), sha256=digest(raw)),
                                creator=dict(pid=123, creation_time=999), pending_document=pending, phase="TEMP_PREPARED", previous=None, absent=False))
        self.assertEqual(s7.validate_pending_temp_journal([prepared], evidence=self.evidence, ledger=ledger, name_key=self.name_key)[0]["absent"], False)
        for label, call in (
                ("handoff with authority", lambda: s7.bind_fomod_answers(fomod, sealed_binding=fomod, groups=[group], name_key=self.name_key,
                                                                          handoff=s7.seal({**handoff, "authority": "ADMIN"}))),
                ("handoff with an extra key", lambda: s7.bind_fomod_answers(fomod, sealed_binding=fomod, groups=[group], name_key=self.name_key, handoff=extra(handoff))),
                ("sealed binding with an extra key", lambda: s7.bind_fomod_answers(extra(fomod), sealed_binding=extra(fomod), groups=[group],
                                                                                    name_key=self.name_key, handoff=handoff)),
                ("provider with a text flag", winners([provider(enabled="yes")])),
                ("provider file without identity", winners([provider(file=odd_file)])),
                ("provider with an extra key", winners([{**provider(), "weight": 1}])),
                ("priority list holding a malformed id", winners([provider()], ("visual", "bad id!"))),
                ("inventory with a malformed identity", lambda: s7.validate_extraction_listing(
                    self.listing, archive=self.archive, name_key=self.name_key, partial=True,
                    inventory=s7.seal({**self.tree, "files": [{**self.tree["files"][0], "identity": ["x"]}]}))),
                ("abort document with an extra key", abort({**aborted, "note": 1})),
                ("abort termination with an extra key", abort({**aborted, "termination": {**zip_end, "note": 1}})),
                ("recovery with an extra key", recover(extra(recovery_doc))),
                ("intent recovery with an extra key", lambda: self.validate_tail(extra(proof), tail_event, tail)),
                ("journal event with an extra key", lambda: self.journal([extra(self.event("PREPARED"))])),
                ("staged binding with an extra key", self.check_binding(extra(binding))),
                ("tool admission with an extra key", lambda: s7.validate_tool_admission(extra(admission), runner=runner, current=current, s5_admission_bytes=original,
                                                                                         s5_seal_bytes=original, current_graph={"runner_sha256": runner["runner_sha256"]},
                                                                                         evidence=self.evidence)),
                ("pending gate with an extra key", lambda: s7.validate_pending_gate(extra(absent), expected=extra(absent), evidence=self.evidence,
                                                                                     name_key=self.name_key, stage="install", target=target)),
                ("ledger with an extra key", lambda: s7.validate_pending_temp_journal([prepared], evidence=self.evidence, ledger={**ledger, "note": 1},
                                                                                       name_key=self.name_key))):
            with self.subTest(label):
                self.refused(call, "")
        orders = dict(asset_highest_first=["visual"], plugin_earliest_first=["A.esp"], rules_sha256=digest(), plugin_metadata=[], capacity_status="NOT_ADMITTED_S7A")
        s7._check(orders, "Orders")
        self.refused(lambda: s7._check({**orders, "plugin_earliest_first": [1]}, "Orders"), "")

    def test_extraction_recovery_and_native_abort_check_context_listing_and_runner_evidence(self):
        started = self.extraction_prefix()[-1]
        started_ref = self.ref(started)
        partial = self.partial_tree()
        def recovery(intent=None, backend="ZIP_STDLIB", **changes):
            base = dict(schema="modops.s7-extraction-recovery.v1", intent_event=started_ref, source_outcome=None, backend=backend,
                        installer=self.actor["installer"], installer_gone=True, process_query=self.ref(self.process_query()), job=None,
                        job_state=None, job_members=None, job_query=None)
            return s7.seal({**base, **changes})
        def check(document=None, intent=None, listing=None, tree=None, **kwargs):
            return lambda: s7.validate_extraction_recovery(document or recovery(), intent_event=started_ref, intent=intent or self.extract,
                                                           listing=listing or self.listing, inventory=tree or partial, evidence=self.evidence,
                                                           name_key=self.name_key, **kwargs)
        self.assertEqual(check()()["installer_gone"], True)
        other_listing = s7.seal({**self.listing, "entries": self.listing["entries"][:1]})
        unlisted = s7.seal({**partial, "files": [{**partial["files"][0], "path": "meshes/foreign.nif"}]})
        incomplete = s7.seal({**self.tree, "files": []})
        recorded = self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=started_ref, inventory=self.ref(incomplete)))
        for label, call, detail in (
                ("ZIP intent with arguments", check(intent={**self.extract, "argv": ["x"]}), "ZIP native fields"),
                ("listing of another extraction", check(listing=other_listing), "referenced document drift"),
                ("unlisted node in the partial tree", check(tree=unlisted), "unlisted extraction node"),
                ("recorded EXTRACTED tree that is not the listing", check(recovery(source_outcome=self.ref(recorded)), tree=incomplete,
                                                                            extracted=dict(intent_event=started_ref, inventory=self.ref(incomplete))),
                 "incomplete extraction")):
            with self.subTest(label):
                self.refused(call, detail)
        runner, _ = self.runner()
        job = self.native_job()
        native = {**self.extract, "backend": "SEVEN_ZIP", "argv": ["7z", "x"], "job": job, "timeout_ms": 1000}
        gone = {"path": "gone.json", "bytes": 1, "sha256": digest(b"x")}
        end = dict(backend="SEVEN_ZIP", reason="NONZERO_EXIT", original_code="E", exit_code=2, proof="RETURN_AFTER_JOB_GONE",
                   runner_contract=gone, child_exited=True, job_tree_gone=True)
        self.refused(lambda: s7.validate_extraction_abort(dict(intent_event=started_ref, inventory=self.ref(self.tree), termination=end), intent_event=started_ref,
                                                          intent=native, listing=self.listing, evidence=self.evidence, name_key=self.name_key,
                                                          runner_contract=gone), "missing evidence")
        # the same recovered abort inside a journal still needs a gone writer
        prefix = self.extraction_prefix()
        live = self.process_query(signaled=False)
        live_recovery = s7.seal({**recovery(), "process_query": self.ref(live)})
        abort = lambda document: dict(intent_event=self.ref(prefix[-1]), inventory=self.ref(partial), termination=document)
        self.refused(lambda: self.journal([*prefix, self.event("STAGE_EXTRACT_ABORTED", prefix[-1], actor=self.next_actor, extract_aborted=abort(live_recovery))]),
                     "process not ended")
        gone_recovery = s7.seal({**recovery(), "process_query": self.ref(self.process_query())})
        self.assertEqual(self.journal([*prefix, self.event("STAGE_EXTRACT_ABORTED", prefix[-1], actor=self.next_actor,
                                                           extract_aborted=abort(gone_recovery))])[-1]["phase"], "STAGE_EXTRACT_ABORTED")

    def test_journal_completions_name_their_exact_intent_and_root(self):
        prepared, lease_intent, held = self.lease()
        path, identity = "C:/fixture/work/new/mod", ["1", "71"]
        plan = s7.seal(dict(schema="modops.s7-stage-tree.v1", dirs=["meshes", "empty"], files=[dict(
            path="meshes/a.nif", bytes=7, sha256=digest(b"payload"), source=dict(kind="BYTES", content=self.ref(b"payload")))]))
        work_write, work_done = self.work_root(held)
        root_write = self.event("STAGE_WRITE_INTENT", work_done, stage_write=self.stage_write(path=path))
        root_made = self.event("STAGE_WRITTEN", root_write, created=dict(kind="DIR", path=path, identity=identity, bytes=None, sha256=None, inventory=None))
        tree_write = self.event("STAGE_WRITE_INTENT", root_made, stage_write=self.stage_write("TREE", path=path, expected_root_identity=identity, inventory=self.ref(plan)))
        other = ["1", "72"]
        inventory = s7.seal({**self.tree, "root": dict(path=path, identity=other)})
        moved = self.event("STAGE_WRITTEN", tree_write, created=dict(kind="TREE", path=path, identity=other, bytes=None, sha256=None, inventory=self.ref(inventory)))
        self.refused(lambda: self.journal([prepared, lease_intent, held, work_write, work_done, root_write, root_made, tree_write, moved]), "tree completion identity")
        prefix = self.extraction_prefix()
        started = prefix[-1]
        foreign = self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(prefix[0]), inventory=self.ref(self.tree)))
        self.refused(lambda: self.journal([*prefix, foreign]), "referenced document drift")
        self.refused(lambda: self.journal([prefix[0], self.event("LEASE_RELEASE_INTENT", prefix[0])]), "lease release without a held or abandoned lease")
        extracted = self.event("STAGE_EXTRACTED", started, extracted=dict(intent_event=self.ref(started), inventory=self.ref(self.tree)))
        wrong_root = dict(root=s7_root("work/new/elsewhere", "99"), ownership_event=self.ref(extracted), inventory=self.ref(self.tree), recovery=None)
        self.refused(lambda: self.journal([*prefix, extracted, self.event("STAGE_SCRATCH_REMOVE_INTENT", extracted, scratch=wrong_root)]), "scratch inventory root")
        with mock.patch.object(s7, "JOURNAL_BYTES_MAX", 100):
            self.refused(lambda: self.journal([self.event("PREPARED")]), "journal byte budget")
        self.assertEqual(len(self.journal([self.event("PREPARED")])), 1)
        # an Intent Ref that names another Intent is refused even when the entry receipt is bound to that other Intent
        other_intent = s7.seal({**self.intent, "new_work_root": "C:/fixture/work/other"})
        bound_entry = s7.seal({**self.entry, "evidence_sha256": other_intent["sha256"]})
        entry_ref = self.ref(bound_entry)
        self.refused(lambda: s7.validate_install_journal([self.event("PREPARED", entry_receipt=entry_ref)], intent=other_intent, intent_ref=self.intent_ref,
                                                         entry_receipt=entry_ref, evidence=self.evidence, name_key=self.name_key, archive_count=1),
                     "referenced document drift")
        # closed StageWrite shapes
        for label, write, detail in (
                ("directory with a size", self.stage_write(expected_bytes=1), "DIR write fields"),
                ("directory with a root identity", self.stage_write(expected_root_identity=["1", "5"]), "DIR write fields"),
                ("tree without a plan", self.stage_write("TREE", expected_root_identity=identity), "TREE write fields"),
                ("tree without a root identity", self.stage_write("TREE", inventory=self.ref(plan)), "TREE write fields"),
                ("tree with a size", self.stage_write("TREE", expected_root_identity=identity, inventory=self.ref(plan), expected_bytes=1), "TREE write fields"),
                ("file with a root identity", self.stage_write("FILE", expected_root_identity=identity), "FILE write fields")):
            with self.subTest(label):
                self.refused(lambda: self.journal([prepared, lease_intent, held, self.event("STAGE_WRITE_INTENT", held, stage_write=write)]), detail)
        file_event = self.event("STAGE_WRITE_INTENT", stage_write=self.stage_write("FILE", expected_root_identity=identity))
        self.refused(lambda: self.validate_tail(self.recovery(file_event, self.tail(self.stage_write("FILE")), "FILE"), file_event, self.tail(self.stage_write("FILE"))),
                     "FILE write fields")
        # a borrowed lease must name a parent receipt that resolves
        spec = dict(path="C:/fixture/work/new/lease", parent_identity=["1", "23"], bytes=5, sha256=digest(b"lease"), content=self.ref(b"lease"),
                    borrowed=True, parent_receipt={"path": "gone.json", "bytes": 1, "sha256": digest(b"x")})
        borrowed = self.event("LEASE_INTENT", lease_intent=spec)
        self.content["C:/fixture/work/new/lease"] = b"lease"
        write = self.stage_write("FILE", path=spec["path"])
        full = self.tail(write, absent=False, identity=["1", "80"], bytes=5, file_sha256=digest(b"lease"))
        self.refused(lambda: self.validate_tail(self.recovery(borrowed, full, "LEASE"), borrowed, full), "missing evidence")

    def test_receipt_and_binding_refuse_duplicate_game_rows_files_and_mods(self):
        masters = self.game["masters"]
        archive = dict(provider="base", file=s7_file("Base.bsa"), format="BSA", associated_plugins=["Base.esm"], profile_lists_sha256=digest(b"ini"),
                       enabled="ENABLED", enable_basis=self.reference, member_index=self.reference)
        def receipt_check(game):
            self.game = game
            binding = self.staged()
            receipt = self.receipt(binding)
            return lambda: s7.validate_s7_receipt(receipt, binding=binding, expected=receipt, evidence=self.evidence, name_key=self.name_key, game_inventory=game)
        original = self.game
        receipt_check(s7.seal({**original, "archives": [archive]}))()
        for label, game, detail in (
                ("duplicate base/CC master", s7.seal({**original, "masters": masters + [masters[0]]}), "duplicate/colliding"),
                ("master that is not base/CC", s7.seal({**original, "masters": [{**masters[0], "base_or_cc": False}] + masters[1:]}), "base/CC master flags"),
                ("disabled base/CC master", s7.seal({**original, "masters": [{**masters[0], "enabled": False}] + masters[1:]}), "base/CC master flags"),
                ("duplicate archive", s7.seal({**original, "archives": [archive, {**archive, "file": {**archive["file"], "path": "BASE.BSA"}}]}), "duplicate/colliding")):
            with self.subTest(label):
                self.refused(receipt_check(game), detail)
        self.game = original
        binding = self.staged()
        files = s7._resolve(binding["nodes"][2]["inventory"], self.evidence, "TreeInventory")["files"]
        twice = self.node_variant(binding, 2, tree=dict(files=files + [files[0]]))
        self.refused(lambda: s7.validate_s7_receipt(self.receipt(twice), binding=twice, expected=self.receipt(twice), evidence=self.evidence,
                                                    name_key=self.name_key, game_inventory=self.game), "duplicate/colliding")
        same_mod = self.node_variant(binding, 1, dict(destination="mods/visual"))
        self.refused(lambda: s7.validate_s7_receipt(self.receipt(same_mod), binding=same_mod, expected=self.receipt(same_mod), evidence=self.evidence,
                                                    name_key=self.name_key, game_inventory=self.game), "duplicate/colliding")
        # a category map with fewer rows than selected mods is refused by itself, not only through the asset order
        one_mod = self.category_map(selected=["core"], features={"core": ["utility"]})
        narrowed = s7.seal({**binding, "categories": self.ref(one_mod), "orders": {**binding["orders"], "asset_highest_first": ["core"]}})
        self.refused(self.check_binding(narrowed), "category map must cover")

    def test_extraction_listing_expansion_is_capped(self):
        count = 100001
        entries = [dict(path="d%d/f" % i, kind="FILE", bytes=1, crc32="00000000") for i in range(count)]
        listing = s7.seal({"schema": "modops.s7-extraction-listing.v1", "archive": self.archive, "format": "ZIP", "entries": entries})
        self.refused(lambda: s7.validate_extraction_listing(listing, archive=self.archive, name_key=self.name_key), "expanded listing cap")
        smaller = s7.seal({**listing, "entries": entries[:1000]})
        self.assertEqual(len(s7.validate_extraction_listing(smaller, archive=self.archive, name_key=self.name_key)["entries"]), 1000)


    # --- R2 repairs E-1 .. E-7 ---------------------------------------------------------------------------------------------
    def test_e1_fomod_group_projection_is_well_typed_and_required_lies_within_options(self):
        good, handoff = self.fomod_fixture()
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        def bind(binding, groups):
            return lambda: s7.bind_fomod_answers(binding, sealed_binding=binding, groups=groups, name_key=self.name_key, handoff=handoff)
        self.assertEqual(bind(good, [group])()["mode"], "answers")
        self.assertEqual(bind(good, [{**group, "required": ["Blue"]}])()["mode"], "answers")
        for label, changes, detail in (
                ("step not text", dict(step=5), "FOMOD group step"),
                ("group name not text", dict(group=5), "FOMOD group name"),
                ("options not a list", dict(options="Blue"), "FOMOD options"),
                ("option not text", dict(options=["Blue", 7]), "FOMOD options"),
                ("required not a list", dict(required="Blue"), "FOMOD required"),
                ("required empty dict", dict(required={}), "FOMOD required"),
                ("required not text", dict(required=[7]), "FOMOD required"),
                ("required repeated", dict(required=["Blue", "Blue"]), "FOMOD required options must be unique members"),
                ("required outside options", dict(required=["Green"]), "FOMOD required options must be unique members")):
            with self.subTest(label):
                self.refused(bind(good, [{**group, **changes}]), detail, "S7_HARD_STOP")

    def test_e2_stage_write_parent_is_the_work_parent_or_a_created_directory(self):
        prepared, lease_intent, held = self.lease()
        root_write, root_done = self.work_root(held)
        base = [prepared, lease_intent, held]
        work = self.intent["new_work_root"]
        self.assertEqual(self.journal([*base, root_write, root_done])[-1]["phase"], "STAGE_WRITTEN")
        wrong_root = self.event("STAGE_WRITE_INTENT", held, stage_write=self.stage_write(path=work, parent_identity=["1", "99"]))
        child = lambda **c: self.event("STAGE_WRITE_INTENT", root_done, stage_write=self.stage_write(**c))
        file_write = self.event("STAGE_WRITE_INTENT", root_done, stage_write=self.stage_write(
            "FILE", path=work + "/f", expected_bytes=3, expected_sha256=digest(b"abc"), expected_content=dict(kind="BYTES", content=self.ref(b"abc"))))
        file_done = self.event("STAGE_WRITTEN", file_write, created=dict(kind="FILE", path=work + "/f", identity=["1", "90"], bytes=3, sha256=digest(b"abc"), inventory=None))
        under_file = self.event("STAGE_WRITE_INTENT", file_done, stage_write=self.stage_write(path=work + "/f/x", parent_identity=["1", "90"]))
        self.assertEqual(self.journal([*base, root_write, root_done, child()])[-1]["phase"], "STAGE_WRITE_INTENT")
        for label, events, detail in (
                ("work root under another parent", [*base, wrong_root], "stage parent is not the Intent work parent"),
                ("child naming another parent identity", [*base, root_write, root_done, child(parent_identity=["1", "999"])], "stage parent was not created"),
                ("child of a directory never created", [*base, root_write, root_done, child(path=work + "/a/b")], "stage parent was not created"),
                ("child before the work root exists", [*base, self.event("STAGE_WRITE_INTENT", held, stage_write=self.stage_write())], "stage parent was not created"),
                ("child of a file", [*base, root_write, root_done, file_write, file_done, under_file], "stage parent was not created")):
            with self.subTest(label):
                self.refused(lambda: self.journal(events), detail)

    def test_e3_staged_binding_applies_the_archive_qualification_before_publication(self):
        archive = dict(provider="unselected", file=s7_file("Unused.bsa"), format="BSA", associated_plugins=["Unused.esp"], profile_lists_sha256=digest(b"ini"),
                       enabled="ENABLED", enable_basis=self.reference, member_index=self.reference)
        original = self.game
        def binding_with(row):
            self.game = s7.seal({**original, "archives": [row]})
            return self.check_binding(self.staged())
        self.assertEqual(len(binding_with(archive)()["nodes"]), 3)
        self.assertEqual(len(binding_with({**archive, "enabled": "UNKNOWN"})()["nodes"]), 3)
        self.assertEqual(len(binding_with({**archive, "format": "BA2", "enabled": "UNSUPPORTED"})()["nodes"]), 3)
        for label, row, detail, code in (
                ("required archive of unknown state", {**archive, "provider": "visual", "enabled": "UNKNOWN"}, "required archive loading not qualified", "S7_NOT_QUALIFIED"),
                ("archive of a plugin in the order", {**archive, "associated_plugins": ["Base.esm"], "enabled": "UNKNOWN"}, "required archive loading not qualified", "S7_NOT_QUALIFIED"),
                ("required BA2", {**archive, "provider": "core", "format": "BA2", "enabled": "UNSUPPORTED"}, "required archive loading not qualified", "S7_NOT_QUALIFIED"),
                ("BA2 labelled enabled", {**archive, "format": "BA2"}, "BA2 cannot imply enabled or disabled", None)):
            with self.subTest(label):
                self.refused(binding_with(row), detail, code)
        self.game = original

    def test_e4_staged_node_kind_follows_the_name_key_and_exactly_one_profile_exists(self):
        binding = self.staged()
        respelled = self.node_variant(binding, 2, dict(destination="PROFILES/TRIAL"))
        try:
            self.assertEqual(len(self.check_binding(respelled)()["nodes"]), 3)
        except s7.InstallError as exc:
            self.fail(str(exc))
        respelled_swap = s7.seal({**binding, "nodes": [
            {**binding["nodes"][2], "destination": "PROFILES/TRIAL", "kind": "MOD"},
            binding["nodes"][1],
            {**binding["nodes"][0], "kind": "PROFILE"}]})
        self.refused(self.check_binding(respelled_swap), "staged node kind")
        two = s7.seal({**binding, "nodes": [{**binding["nodes"][0], "kind": "PROFILE"}] + binding["nodes"][1:]})
        none = s7.seal({**binding, "nodes": binding["nodes"][:2] + [{**binding["nodes"][2], "kind": "MOD"}]})
        self.refused(self.check_binding(two), "exactly one staged profile required")
        self.refused(self.check_binding(none), "exactly one staged profile required")
        self.refused(self.check_binding(self.node_variant(binding, 2, dict(kind="MOD"))), "exactly one staged profile required")

    def test_e5_category_ids_are_bounded_and_plan_binding_precedes_taxonomy(self):
        base = dict(selected=["core"], features={"core": ["utility"]}, categories=self.categories, plan_sha256=digest(),
                    categories_file=s7_file("categories.dat"), expected_categories_file=s7_file("categories.dat"), name_key=self.name_key)
        def build(**changes):
            return lambda: s7.build_category_map(**{**base, **changes})
        self.assertEqual(build()()["rows"][0]["category_ids"], [4])
        self.assertEqual(build(categories={"Utilities": 2 ** 63 - 1})()["rows"][0]["category_ids"], [2 ** 63 - 1])
        unknown = dict(features={"core": ["unknown"]})
        bad_file = {"path": "categories.dat"}
        for label, call, detail, code in (
                ("id at 2**63", build(categories={"Utilities": 2 ** 63}), "qualified category interpretation", "S7_HARD_STOP"),
                ("plan hash malformed and unknown feature", build(plan_sha256="x", **unknown), "document", "S7_HARD_STOP"),
                ("categories file malformed and unknown feature", build(categories_file=bad_file, expected_categories_file=bad_file, **unknown), "document", "S7_HARD_STOP"),
                ("selected id malformed and unknown feature", build(selected=["bad id"], features={"bad id": ["unknown"]}), "document", "S7_HARD_STOP"),
                ("inconsistent name_key lets duplicate selected id reach closing check",
                 build(selected=["core", "core"], name_key=lambda _, it=iter(["a", "b"]): next(it)), "rows must be unique and sorted", "S7_HARD_STOP"),
                ("unknown feature alone", build(**unknown), "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED")):
            with self.subTest(label):
                self.refused(call, detail, code)

    def test_e6_a_schema_invalid_sealed_fomod_binding_is_a_hard_stop_without_handoff(self):
        good, handoff = self.fomod_fixture()
        broken = s7.seal({**good, "unexpected": 1})
        bad_mode = s7.seal({**good, "mode": "bogus"})
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        for obs, sealed in ((broken, broken), (good, broken), (good, bad_mode)):
            with self.subTest(obs=obs.get("mode"), sealed=sealed.get("mode")):
                with self.assertRaises(s7.InstallError) as stopped:
                    s7.bind_fomod_answers(obs, sealed_binding=sealed, groups=[group], name_key=self.name_key, handoff=handoff)
                self.assertEqual(stopped.exception.code, "S7_HARD_STOP")
                self.assertFalse(hasattr(stopped.exception, "handoff"))
        self.assertEqual((broken["candidate_id"], broken["module_config_sha256"]), (handoff["candidate_id"], handoff["module_config_sha256"]))

    def test_e7_answers_and_mapping_drift_need_the_owner(self):
        good, handoff = self.fomod_fixture()
        group = dict(step="Main", group="Style", options=["Blue", "Red"], required=[], minimum=1, maximum=1, conditions_known=True)
        drift = {"answers": [dict(step="Main", group="Style", selected=["Red"], explicit_none=False)],
                 "mapping": [dict(source="red.dds", destination="textures/red.dds", sha256=digest(b"red"))],
                 "module_config_sha256": digest(b"drift"), "runtime_row_sha256": digest(b"drift"),
                 "environment_sha256": digest(b"drift"), "archive_sha256": digest(b"drift"), "plan_sha256": digest(b"drift")}
        for field, value in drift.items():
            observed = s7.seal({**good, field: value})
            with self.subTest(field=field):
                self.refused(lambda: s7.bind_fomod_answers(observed, sealed_binding=good, groups=[group], name_key=self.name_key,
                                                           handoff=self.fomod_fixture(candidate_id=good["candidate_id"], module_config_sha256=good["module_config_sha256"])[1]),
                             "drift", "S7_NEEDS_OWNER_ACTION")


if __name__ == "__main__":
    unittest.main()
