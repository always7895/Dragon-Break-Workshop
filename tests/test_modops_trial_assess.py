"""S5a-4a: the automated assessor (tf_assess_automated), the pure Table F and the seeded-INI binding of tf_preaudit (ASTRA-6, ASTRA-9).

Pure Python, no PowerShell. One real offline automated trial (acquire, install, audit; seeded INIs and a packed archive, so the real pre-audit is NEEDS_HUMAN with
passable codes only) is built once for the class; every launch folder is written around it, with verdicts assembled from the real judge_launch. Nothing here starts MO2,
the game or Steam, enables a code path, writes consent or a marker, or reads a real instance, formal save, baseline or %APPDATA%/%LOCALAPPDATA% toolkit folder.
"""
import ast
import contextlib
import copy
import hashlib
import inspect
import io
import itertools
import json
import os
import re
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot as apt

ROOT = Path(__file__).resolve().parents[1]
ap = apt.ap
DRIVE = "C" + ":"  # kept out of the literal text: the public-export privacy gate rejects drive paths
DROP = object()
SESSION = "0123456789abcdef0123456789abcdef"
GAME_PID, GAME_CREATED = 4242, 123  # the game process make() records (result.json, launch-identity.json.game.json) and the lineage names


def lineage_record(folder, pid=GAME_PID, created=GAME_CREATED) -> dict:
    """A game_lineage record the producer could write for a launch whose game (pid, created) was started by an SKSE loader of `folder`: the producer's host, MO2, the loader and the
    game, reported in that order by the owned job, every process read completely and in the job, and the packets received equal to the processes the job counted."""
    def member(seq, member_pid, member_created, parent, image):
        return {"seq": seq, "pid": member_pid, "creation_filetime": member_created, "parent_pid": parent, "image": image, "in_job": 1, "error": 0}
    return {"source": modops.QA_LINEAGE_SOURCE,
            "events": {"received": 4, "expected": 4, "ignored": 0, "overflow": False, "settled": True, "port_error": 0, "counter_error": 0},
            "members": [member(1, 5000, 40, 4000, DRIVE + "\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"),
                        member(2, 4241, 90, 5000, DRIVE + "\\Dedicated\\ModOrganizer.exe"),
                        member(3, 100, 100, 4241, str(folder) + "\\skse64_loader.exe"),
                        member(4, pid, created, 100, str(folder) + "\\SkyrimSE.exe")]}
SKSE_OK = "SKSE64 runtime: initialize (version = 2.3.1 01070680)\nplugin A.dll (00000001 A 00000001) loaded correctly (handle 1)\n"
LISTS = ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt")
NO_LISTS = {leaf: [None, None] for leaf in LISTS}  # trial_lists of a launch that changed no list (S5a-3m)
ORDER = ["F1", "F1b", "F0", "F2", "F3", "F4", "F5", "F7", "F7b", "F8", "F6", "F9", "F10", "F11"]  # the evaluation order, written out independently of the table
WHOLE = {"F0": "RUNTIME_INSTANCE_UNPROVEN", "F1": "FORMAL_SAVE_CHANGED", "F1b": "FORMAL_SAVE_PROTECTION_FAILED", "F2": "RUNTIME_CRASH", "F3": "RUNTIME_STEAM_IN_JOB",
         "F4": "RUNTIME_MEMBERSHIP_UNKNOWN", "F5": "RUNTIME_PROCESSES_REMAINING", "F6": "RUNTIME_OWNER_INTERFERED", "F7": "RUNTIME_SIGNAL_UNQUALIFIED",
         "F7b": "RUNTIME_TRIAL_PROFILE_CHANGED", "F8": "RUNTIME_VERDICT_INCOMPLETE", "F9": "TRIAL_CODE_SIGNALS_ONLY", "F10": "RUNTIME_REGRESSION",
         "F11": "RUNTIME_OUTCOME_UNLISTED"}
# One recipe per row: make() keywords. result edits use DROP to delete a key; orig_extra adds findings to the original verdict only.
RECIPES = {
    "F0": {"captured": {"instance_line": None}},
    "F1": {"result": {"formal_root_new_files": [DRIVE + "\\formal\\new.ess"]}},
    "F1b": {"result": {"formal_saves_after": DROP}},
    "F2": {"result": {"crash_logs": ["crash-1.log"]}},
    "F3": {"result": {"steam_in_job": ["steam.exe:5"]}},
    "F4": {"result": {"remaining_unknown": ["census:incomplete"]}},
    "F5": {"result": {"remaining": ["SkyrimSE:123"], "remaining_owned": ["SkyrimSE:123"]}},
    "F7": {"result": {"game_stop": "forced", "game_exit_code": None}},
    "F7b": {"captured": {"trial_changes": ["profile:{name}/Notes.txt"]}},
    "F8": {"verdict": "absent"},
    "F6": {"result": {"owner_input_at_s": 7}},
    "F9": {},
    "F10": {"result": {"dialogs": [{"at_s": 3, "text": "Skyrim|a dialog"}]}},
    "F11": {"orig_extra": [("FRAME_STATS", "info")]},
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# QS5 attempt 4 (run-20261024T131814252Z-0cfe2fc3, FIX-RT-1), minimised to the facts that decided Table F: the producer recorded no game parent and an empty steam_in_job, MO2 rewrote the
# trial profile's modlist.txt beside the measured rewrites, the owner touched the PC 52 s into the run and -NoVision left VISION_UNAVAILABLE. The hashes are the captured ones.
A4_RESULT = {"owner_input_at_s": 52, "steam_in_job": [], "nxm_box": {"evaluations": 0, "entries": [], "action_count": 0}}
A4_REWRITE = [("Skyrim.ini", "SEED_INI_APPEND", "61c151bc60d5d737dad3d65a99a48d9bb8b50812b6b9f1f993323f0337813fa8", "d3c99fd9eafb0d5006254f017e0cefacf9dd0155e72a7ff46bb9106c74683dd5"),
              ("SkyrimCustom.ini", "CUSTOM_INI_LOCAL_SAVES", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
               "8366576f9fd230224a93fe943f4bdd2e0ec7759f65434dc3e83493d0e06a291e"),
              ("SkyrimPrefs.ini", "PREFS_REWRITE", "670ed944afdd5ab7d402370d0670e9d8df98b9b731c0f0e89133fab9c2bfb5cc", "667fdd1dfd82505bdaba6dc85b5e3060b6645e0b23e320775bdeed034495b880"),
              ("initweaks.ini", "ADDED_PINNED", None, "c35e72b526cf46723f3559435de33c388f431966e48f66dfb6556283609cd27c"),
              ("loadorder.txt", "LIST_REWRITE", "9649c8722c0debf46f205e706d45bd50cc40cb9abbc1aad249988e7c0cd22292", "07bf11accd609dc045d94921532fb927d96ae4144fecf487682ce59865512756"),
              ("lockedorder.txt", "ADDED_PINNED", None, "9962fbb07e4c40c4c39b6fe7cedf3f1527cdda5ad0a60d7d53a872b5ae52812d"),
              ("plugins.txt", "LIST_REWRITE", "9962fbb07e4c40c4c39b6fe7cedf3f1527cdda5ad0a60d7d53a872b5ae52812d", "c340a11119d02896db8eda98a5c7842f1eff8df17700bcd1c7484538a234fbe5"),
              ("settings.ini", "CONTENT_EQUAL", "40196cc186af865412c5ef0f629355ad7bf96dcc61907d41df8c00ebfaf2c7fb", "40196cc186af865412c5ef0f629355ad7bf96dcc61907d41df8c00ebfaf2c7fb")]
A4_MODLIST = ("f09d20736a6cd8c47699bc15505843f2627126d86ef1e0e15965ad667bfb055f", "f1d84554137ea2a961773a547808a313e1f70cf41006f12c8f4476439152c56e")
A4_LISTS = {"archives.txt": [None, None], "loadorder.txt": [A4_REWRITE[4][2], A4_REWRITE[4][3]], "modlist.txt": list(A4_MODLIST), "plugins.txt": [A4_REWRITE[6][2], A4_REWRITE[6][3]]}


def a4_captured(lists, changes):
    """The captured facts of attempt 4 (changes: its trial_changes; lists: its trial_lists), with the rewrite entries it measured."""
    return {"crash_dumps": [], "trial_changes": list(changes), "trial_lists": lists,
            "trial_rewrite": [entry(leaf, rule, before, after, "{name}") for leaf, rule, before, after in A4_REWRITE]}


def renumber(record):
    for number, member in enumerate(record["members"], 1):
        member["seq"] = number


def swapped_order(record, folder):
    record["members"][2], record["members"][3] = record["members"][3], record["members"][2]
    renumber(record)


# One entry per clause of modops.tf_game_lineage that can refuse: label -> (edit(record, folder), a text of the problem it must state). The record is lineage_record(folder), valid.
LINEAGE_REFUSALS = {
    "an error of the event queue": (lambda r, f: r["events"].update(port_error=5), "event source reported an error"),
    "an error of the job counter": (lambda r, f: r["events"].update(counter_error=5), "event source reported an error"),
    "an observation that was never settled against the counter": (lambda r, f: r["events"].update(settled=False), "not settled"),
    "an observation that is unsettled although every count agrees": (lambda r, f: r["events"].update(settled=False, received=4, expected=4), "not settled"),
    "more processes than the record holds": (lambda r, f: r["events"].update(overflow=True), "more processes joined"),
    "a packet that is not a process event": (lambda r, f: r["events"].update(ignored=1), "not a process event"),
    "a lost event": (lambda r, f: r["events"].update(expected=5), "events lost or surplus"),
    "a surplus event": (lambda r, f: r["events"].update(received=5), "events lost or surplus"),
    "a member missing from the record": (lambda r, f: r["members"].pop(0), "does not hold every process event"),
    "the last member missing from the record": (lambda r, f: r["members"].pop(), "does not hold every process event"),
    "events out of order": (lambda r, f: r["members"][1].update(seq=7), "consecutive order"),
    "a repeated process id": (lambda r, f: r["members"][0].update(pid=4241), "repeats"),
    "a member read with an error": (lambda r, f: r["members"][0].update(error=5), "not read completely"),
    "a member not in the job": (lambda r, f: r["members"][0].update(in_job=0), "not read completely"),
    "a member whose job membership is unknown": (lambda r, f: r["members"][0].update(in_job=-1), "not read completely"),
    "a member without an image": (lambda r, f: r["members"][0].update(image=None), "not read completely"),
    "a member without a creation time": (lambda r, f: r["members"][0].update(creation_filetime=None), "not read completely"),
    "a member without a creator": (lambda r, f: r["members"][0].update(parent_pid=None), "not read completely"),
    "a Steam member": (lambda r, f: r["members"][0].update(image=DRIVE + "\\Steam\\steamwebhelper.exe"), "Steam"),
    "a Steam overlay member": (lambda r, f: r["members"][0].update(image=DRIVE + "\\Steam\\GameOverlayUI.exe"), "Steam"),
    "a member whose image is no absolute path": (lambda r, f: r["members"][0].update(image="powershell.exe"), "not an absolute path"),
    "no loader": (lambda r, f: r["members"][2].update(image=str(f) + "\\skse64_loader.exe.bak"), "0 skse64_loader.exe"),
    "a file name that only ends like the loader": (lambda r, f: r["members"][2].update(image=str(f) + "\\xskse64_loader.exe"), "0 skse64_loader.exe"),
    "a second loader": (lambda r, f: r["members"][1].update(image=str(f) + "\\skse64_loader.exe"), "2 skse64_loader.exe"),
    "no game": (lambda r, f: r["members"][3].update(image=str(f) + "\\SkyrimSE.exe.bak"), "0 SkyrimSE.exe"),
    "a second game": (lambda r, f: r["members"][1].update(image=str(f) + "\\SkyrimSE.exe"), "2 SkyrimSE.exe"),
    "another game process than the result's": (lambda r, f: r["members"][3].update(pid=9999), "not the game process of the result"),
    "another creation time than the result's": (lambda r, f: r["members"][3].update(creation_filetime=GAME_CREATED + 1), "not the game process of the result"),
    "a creator that is not the loader": (lambda r, f: r["members"][3].update(parent_pid=4241), "creator is not"),
    "a loader created after the game": (lambda r, f: r["members"][2].update(creation_filetime=GAME_CREATED + 1), "before the game"),
    "a loader created with the game's own creation time": (lambda r, f: r["members"][2].update(creation_filetime=GAME_CREATED), "before the game"),
    "a loader reported after the game": (swapped_order, "before the game"),
    "a loader of another folder": (lambda r, f: r["members"][2].update(image=DRIVE + "\\Elsewhere\\skse64_loader.exe"), "bound game folder"),
    "a game of another folder": (lambda r, f: r["members"][3].update(image=DRIVE + "\\Elsewhere\\SkyrimSE.exe"), "bound game folder"),
    "a loader in a subfolder of the game's": (lambda r, f: r["members"][2].update(image=str(f) + "\\sub\\skse64_loader.exe"), "bound game folder"),
    "a loader of a sibling folder with the same prefix": (lambda r, f: r["members"][2].update(image=str(f) + "2\\skse64_loader.exe"), "bound game folder"),
}
# Spellings of the same files that still prove the lineage: the comparison is by name and folder, case-insensitive and separator-insensitive.
LINEAGE_SPELLINGS = {
    "upper case": lambda r, f: (r["members"][2].update(image=str(f).upper() + "\\SKSE64_LOADER.EXE"), r["members"][3].update(image=str(f).upper() + "\\SKYRIMSE.EXE")),
    "forward slashes": lambda r, f: (r["members"][2].update(image=str(f).replace("\\", "/") + "/skse64_loader.exe"), r["members"][3].update(image=str(f).replace("\\", "/") + "/SkyrimSE.exe")),
    "a doubled separator": lambda r, f: r["members"][2].update(image=str(f) + "\\\\skse64_loader.exe"),
}
# Shapes the reader refuses outright (RESULT_INVALID), whatever they would prove: label -> edit(record).
LINEAGE_MALFORMED = {
    "an extra key of the record": lambda r: r.update(extra=1), "another source": lambda r: r.update(source="CIM"), "no events": lambda r: r.pop("events"),
    "an events key missing": lambda r: r["events"].pop("ignored"), "an extra events key": lambda r: r["events"].update(extra=0),
    "an overflow that is no boolean": lambda r: r["events"].update(overflow=0), "a negative count": lambda r: r["events"].update(received=-1),
    "a settled flag that is no boolean": lambda r: r["events"].update(settled=1), "a settled flag that is text": lambda r: r["events"].update(settled="true"),
    "no settled flag": lambda r: r["events"].pop("settled"),
    "a count that is text": lambda r: r["events"].update(expected="4"), "a count that is a boolean": lambda r: r["events"].update(ignored=True),
    "a count past 32 bits": lambda r: r["events"].update(port_error=1 << 32), "members that are no list": lambda r: r.update(members="x"),
    "too many members": lambda r: r.update(members=[dict(r["members"][0], seq=n + 1, pid=n + 1) for n in range(modops.QA_LINEAGE_MAX + 1)]),
    "an extra member key": lambda r: r["members"][0].update(extra=1), "a member key missing": lambda r: r["members"][0].pop("error"),
    "a job membership that is a boolean": lambda r: r["members"][0].update(in_job=True), "a job membership of 2": lambda r: r["members"][0].update(in_job=2),
    "a sequence of 0": lambda r: r["members"][0].update(seq=0), "a pid of 0": lambda r: r["members"][0].update(pid=0), "a pid past 32 bits": lambda r: r["members"][0].update(pid=1 << 32),
    "a creation time of 0": lambda r: r["members"][0].update(creation_filetime=0), "a creation time past 63 bits": lambda r: r["members"][0].update(creation_filetime=1 << 63),
    "a creator of 0": lambda r: r["members"][0].update(parent_pid=0), "an empty image": lambda r: r["members"][0].update(image=""),
    "an image that is no text": lambda r: r["members"][0].update(image=5), "an image past 1024 characters": lambda r: r["members"][0].update(image="x" * 1025),
    "a negative error": lambda r: r["members"][0].update(error=-1), "an error past 32 bits": lambda r: r["members"][0].update(error=1 << 32),
    "the old game_parent shape": lambda r: (r.clear(), r.update(pid=321, image="skse64_loader.exe")),
}


def compact(value) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def entry(leaf, rule, before, after, name="T"):
    """One trial_rewrite entry (PLAN-S5a-3m section 3 item 6)."""
    return {"path": f"profile:{name}/{leaf}", "rule": rule, "before": before, "after": after}


def merged(*recipes):
    out = {"result": {}, "captured": {}, "orig_extra": []}
    for recipe in recipes:
        out["result"].update(recipe.get("result", {}))
        out["captured"].update(recipe.get("captured", {}))
        out["orig_extra"] += recipe.get("orig_extra", [])
        out.update({k: v for k, v in recipe.items() if k not in out})
    return out


@contextlib.contextmanager
def no_writes():
    """Fail on any write: a write-mode open through builtins.open or io.open (pathlib's write_bytes and write_text go through io.open), os.open with a write flag, and
    every mutation of the file system by os (L4F1)."""
    real_open, real_os_open = open, os.open
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

    def guarded(file, mode="r", *args, **kwargs):
        if set(mode) & set("wax+"):
            raise AssertionError(f"write open of {file}")
        return real_open(file, mode, *args, **kwargs)

    def guarded_os_open(path, flags, *args, **kwargs):
        if flags & write_flags:
            raise AssertionError(f"os.open of {path} with write flags")
        return real_os_open(path, flags, *args, **kwargs)
    forbidden = [mock.patch.object(os, n, side_effect=AssertionError(n)) for n in ("replace", "rename", "remove", "unlink", "rmdir", "mkdir", "makedirs", "utime")]
    forbidden += [mock.patch("builtins.open", guarded), mock.patch("io.open", guarded), mock.patch.object(os, "open", guarded_os_open)]
    for patch in forbidden:
        patch.start()
    try:
        yield
    finally:
        for patch in reversed(forbidden):
            patch.stop()


class AssessTests(apt.ProtectionFixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        f = cls()
        f.class_fixture = True
        f.setUp()
        try:
            (f.game_data.parent / "Skyrim_Default.ini").write_bytes(apt.S34N_INI)
            f.add(1, members={"One.esp": apt.plugin(), "One.bsa": apt.s34n_bsa()})
            rows = f.intake()
            planned = f.plan_downloads([f.inspect(row) for row in rows], {r["intake"]["id"]: r["requirements"] for r in rows})
            f.trial = ap.TrialStages(f.store, planned["plan_path"], "hardware.json", f.mo2, "AssessTrial", f.policy, before_mutation=f.before, owner_active=f.active)
            installed = f.trial.install_trial(f.trial.acquire("as/acquire")["manifest_path"], "as/install")
            audited = f.audit_trial(installed["receipt_path"], "as/audit")
            outcome = json.loads(f.store.read(audited["outcome"]))
            receipt = installed["document"]
            cls.st = types.SimpleNamespace(
                report=json.loads(f.store.read(outcome["report"])), mo2=f.mo2, root=f.root, receipt=receipt, name=receipt["profile"]["name"], iid=receipt["install_id"],
                profile=f.mo2 / "profiles" / receipt["profile"]["name"], toolkit={rel: {"path": str(ROOT / rel), "bytes": (ROOT / rel).stat().st_size,
                                                                                         "sha256": sha((ROOT / rel).read_bytes())}
                                                                               for rel in ("tools/modops.py", "scripts/runtime/qa_pilot.py")})
            cls.st.receipt_path = f.mo2 / "modops/new-installs" / cls.st.iid / "receipt.json"
            cls.start_seed_children(f.root)
            cls.st.receipt_row = {"path": str(cls.st.receipt_path), "bytes": cls.st.receipt_path.stat().st_size, "sha256": sha(cls.st.receipt_path.read_bytes()),
                                  "install_id": cls.st.iid}
        finally:
            if not f.doCleanups():
                raise AssertionError("prepared fixture cleanup failed")

    @classmethod
    def start_seed_children(cls, root):
        """L4F1: two Python processes with fixed, different hash seeds import tools/modops.py now (several seconds without a bytecode cache) and wait on stdin for the
        arguments of one assessment, so the test that needs them does not wait for the import."""
        script = ("import json, sys\nfrom pathlib import Path\nsys.path.insert(0, %r)\nimport modops\nargs = json.load(sys.stdin)\n"
                  "documents = args.pop('documents')\nmodops.documents_dir = lambda: Path(documents)\nprint(json.dumps(modops.tf_assess_automated(**args)))\n" % str(ROOT / "tools"))
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(MODOPS_NO_MODEL_CONFIG="1", MODOPS_LOCAL_SETTINGS=str(root / "no-settings.json"), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        cls.seed_children = []
        for seed in ("1", "2"):
            child = subprocess.Popen([sys.executable, "-B", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env={**env, "PYTHONHASHSEED": seed}, text=True, encoding="utf-8")
            cls.seed_children.append(child)
            cls.addClassCleanup(cls.stop_child, child)

    @staticmethod
    def stop_child(child):
        if child.poll() is None:
            child.kill()
        child.communicate()

    def setUp(self):
        super().setUp()
        self.n = 0
        self.configure_baseline()
        self.baseline_row = self.row(self.baseline)
        pins = self.root / "pins"
        (pins / "sources").mkdir(parents=True)
        for kind in ("plan", "candidates", "request", "facts"):
            (pins / f"{kind}.json").write_bytes(compact({"pinned": kind}))
        self.pins = {kind: self.row(pins / f"{kind}.json") for kind in ("plan", "candidates", "request", "facts")}

    # ------------------------------------------------------------------------------------------------------------ builder
    def row(self, path):
        data = Path(path).read_bytes()
        return {"path": str(path), "bytes": len(data), "sha256": sha(data)}

    def make(self, result=None, *, captured=None, orig_extra=(), verdict="real", log=SKSE_OK, report_edit=None, inputs_edit=None, binding_edit=None, argv_edit=None,
             timeout=600, files=None, omit=(), known_rejected=(), where=None, drift=(), tamper=None, late=None, exit_code=None, manifest_edit=None):
        """One launch folder, its manifest and the digest of the manifest: everything an automated run leaves, for a clean launch unless edited."""
        st, root = self.st, self.root
        self.n += 1
        launch = root / (where or f"launches/launch-{self.n}")
        launch.mkdir(parents=True)
        out = {}  # the bytes of every file written, by name

        def put(name, data):
            out[name] = data if isinstance(data, bytes) else compact(data)
            (launch / name).write_bytes(out[name])
        report = copy.deepcopy(st.report)
        if report_edit:
            report_edit(report)
        put("trial-preaudit.json", report)
        pins = root / "pins"
        verdict_kind = "LAUNCHABLE_INCOMPLETE" if report["human_actions"] else "LAUNCHABLE_PASS"
        owner = os.stat(st.mo2)
        inputs = {"schema": modops.QA_AUTOMATED_INPUTS_SCHEMA, **self.pins,
                  "sources": {"dir": str(pins / "sources"), "listing_sha256": modops.qa_automated_listing_sha256([]), "files": []},
                  "audit": {"report_sha256": "0" * 64, "verdict": verdict_kind, "findings": [{"code": c, "severity": s} for c, s in
                                                                                             sorted({(f["code"], f["severity"]) for f in report["findings"]})],
                            "human_codes": sorted({h["code"] for h in report["human_actions"]})},
                  "dedicated": {"root": str(st.mo2), "root_id": [str(owner.st_dev), str(owner.st_ino)], "marker_sha256": "1" * 64, "program_sha256": "2" * 64,
                                "real_instance": str(self.mo2)},
                  "exempt": [], "rule_sha256": "3" * 64, "game_data": str(self.game_data), "mo2_ini": {"sha256": "4" * 64, "bytes": 10}, "portable_sha256": "5" * 64,
                  "mo2_exe_sha256": "6" * 64, "autonomy": {"policy_sha256": "7" * 64, "consent_sha256": "8" * 64, "rule_sha256": "3" * 64}}
        if inputs_edit:
            inputs_edit(inputs)
        inputs_path, inputs_raw = pins / f"launch-inputs-{self.n}.json", compact(inputs)
        inputs_path.write_bytes(inputs_raw)
        modops_py = st.toolkit["tools/modops.py"]["path"]
        argv = ["-B", modops_py, "--mo2", str(st.mo2), "--report", str(launch / "trial-preaudit.json"), "audit-new-trial"]
        for flag, value in (("--plan", inputs["plan"]["path"]), ("--candidates", inputs["candidates"]["path"]), ("--request", inputs["request"]["path"]),
                            ("--facts", inputs["facts"]["path"]), ("--sources", inputs["sources"]["dir"]), ("--target-mo2", str(st.mo2)), ("--receipt", str(st.receipt_path))):
            argv += [flag, value]
        argv += ["--record-overrides", "--container-layer"]
        if argv_edit:
            argv_edit(argv)
        code = 3 if verdict_kind == "LAUNCHABLE_INCOMPLETE" else 0
        native = lambda argv, timeout, code: {"executable": "python", "argv": argv, "timeout_seconds": timeout, "native_result": {
            "Reason": "NONZERO_EXIT" if code else "PASS", "ExitCode": code, "RootProcessExited": True, "ProcessTreeClean": True}}
        put("trial-preaudit.native.json", native(argv, timeout, code))
        drifted = lambda name: out[name] + b" " if name in drift else out[name]  # the bytes the binding names: for L2F1 not the bytes the manifest pins
        binding = {"schema": modops.QA_BINDING_V2_SCHEMA, "mo2_root": str(st.mo2), "receipt": dict(st.receipt_row),
                   "profile": {"name": st.name, "dir_id": st.receipt["profile"]["dir_id"]}, "admission": None,
                   "audit_report": {"path": str(launch / "trial-preaudit.json"), "bytes": len(drifted("trial-preaudit.json")), "sha256": sha(drifted("trial-preaudit.json"))},
                   "native_record": {"path": str(launch / "trial-preaudit.native.json"), "sha256": sha(drifted("trial-preaudit.native.json"))},
                   "formal_baseline": dict(self.baseline_row), "scenarios": [], "toolkit": st.toolkit, "profile_lists_match_audit": True, "runtime_ready": False,
                   "accepted": False, "authorizes_write": False, "note": "unsigned local evidence", "automated_inputs": {"path": str(inputs_path), "sha256": sha(inputs_raw)},
                   "preaudit": {"verdict": verdict_kind, "blocking_codes": []}, "exempt": [], "rule_sha256": "3" * 64,
                   "dedicated": {**inputs["dedicated"], "portable_sha256": "5" * 64, "mo2_ini": {"sha256": "4" * 64, "bytes": 10}, "mo2_exe_sha256": "6" * 64}}
        if binding_edit:
            binding_edit(binding)
        base = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": st.name,
                "started": "2026-10-10T00:00:00Z", "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False,
                "formal_saves_before": {"pass": True, "count": 1}, "profile_lists_sha256": {k: v for k, v in report["audit"]["profile"]["sha256"].items() if k in LISTS},
                "trial_binding": binding, "lifecycle_errors": [], "launch_record": str(launch / "launch-identity.json"), "finished": "2026-10-10T00:02:00Z",
                "screenshots_skipped": "NO_VISION_AUTOMATED", "stray_save_move": "SKIPPED_AUTOMATED", "pid": 4242, "creation_filetime": 123, "remaining": [],
                "game_stop": "closed", "game_exit_code": 0, "stray_save_files_moved": [], "formal_root_new_files": [],
                "formal_saves_after": {"pass": True, "count": 1, "added": [], "removed": [], "changed": []}, "crash_logs": [], "vision": "UNAVAILABLE",
                "remaining_owned": [], "remaining_foreign": [], "remaining_unknown": [], "steam_in_job": [], "game_lineage": lineage_record(self.game_data.parent)}
        for key, value in (result or {}).items():
            base.pop(key, None) if value is DROP else base.__setitem__(key, value)
        if log is not None:
            put("skse64.log", log.encode("utf-8"))
        for name in base.get("crash_logs") or []:
            put(name, b"Unhandled exception\n")
        put("launch-identity.json", {"pid": 4241, "creation_filetime": "9", "executable": str(st.mo2 / "ModOrganizer.exe"), "profile": st.name,
                                     "argv": ["-p", f'"{st.name}"', "run", "-e", '"SKSE"']})
        put("launch-identity.json.game.json", {"pid": 4242, "creation_filetime": "123", "executable": str(self.game_data.parent / "SkyrimSE.exe"), "profile": st.name, "mo2_pid": 4241,
                                               "mo2_creation_filetime": "9"})
        for name, data in (files or {}).items():
            put(name, data)
        status = None
        if verdict != "absent":
            rep = modops.StageReport("qa-verdict")
            modops.judge_launch(rep, {k: base[k] for k in modops.TF_JUDGED if k in base}, log, [], None, {}, dict(modops.RULES_DEFAULTS, known_rejected=list(known_rejected)), None)
            for code_, severity in orig_extra:
                rep.human(code_, "added by the test") if severity == "human" else rep.add(code_, severity, "launch", "added by the test")
            if verdict == "pass":  # a PASS that derives from its own findings (no vision error) and is recorded consistently everywhere
                rep.findings[:] = [f for f in rep.findings if f["code"] != "VISION_UNAVAILABLE"]
            status = rep.status
            doc = {"schema": "modops.qa-verdict.v1", "status": status, "profile": st.name, "created": "2026-10-10T00:01:00Z", "lists_sha256": base["profile_lists_sha256"],
                   "launch": str(launch / "result.json"), "pilots": [], "frames": None, "findings": rep.findings, "human_actions": rep.human_actions}
            put("verdict.pending.json" if verdict == "pending" else "verdict.json", doc)
            put("verdict.native.json", native(["-B", modops_py, "--mo2", str(st.mo2), "qa-verdict", "--launch", str(launch / "result.json"), "--profile", st.name,
                                               "--out", str(launch / "verdict.pending.json")], 120, modops.EXIT_CODES[status]))
        if "verdict" not in (result or {}):
            base["verdict"] = status or "INVALID"
        if "vision" not in (result or {}):  # the producer's rule (Invoke-QaLaunch.ps1:913), set BEFORE its verdict step; the one verdict error (:926-931), the last entry and only with the verdict INVALID, comes after it
            errors = base["lifecycle_errors"]
            verdict_at = [i for i, e in enumerate(errors) if e.startswith(("verdict: ", "verdict publication: "))]
            early = errors[:-1] if verdict_at == [len(errors) - 1] and base.get("verdict") == "INVALID" else errors  # any other list is malformed evidence that the assessor refuses before the vision
            base["vision"] = "LIFECYCLE_INCOMPLETE" if early or base.get("remaining") else "UNAVAILABLE"
        put("result.json", base)
        for name in omit:
            out.pop(name)
            (launch / name).unlink()
        if tamper:
            tamper(launch)
            out = {p.name: p.read_bytes() for p in launch.iterdir()}
        listing = [{"name": n, "bytes": len(out[n]), "sha256": sha(out[n])} for n in sorted(out)]
        manifest = {"schema": modops.QA_EVIDENCE_SCHEMA, "session": SESSION, "exit": exit_code if exit_code is not None else (modops.EXIT_CODES[status] if status else 1),
                    "files": listing, "dirs": [], "unreadable": []}
        if manifest_edit:
            manifest_edit(manifest)
        raw = compact(manifest)
        (launch / "evidence-manifest.json").write_bytes(raw)
        if late:
            late(launch)
        return types.SimpleNamespace(dir=launch, manifest=manifest, sha=sha(raw), result=base, binding=binding, status=status)

    def fill(self, value):
        """The {name} of a recipe is the trial profile's name."""
        return (value.replace("{name}", self.st.name) if isinstance(value, str) else [self.fill(v) for v in value] if isinstance(value, list)
                else {k: self.fill(v) for k, v in value.items()} if isinstance(value, dict) else value)

    def assess(self, launch, *, captured=None, **over):
        cap = {"instance_line": str(self.st.mo2), "crash_dumps": [], "trial_changes": [], "trial_rewrite": [], "trial_lists": {leaf: [None, None] for leaf in LISTS}}
        cap.update({k: self.fill(v) for k, v in (captured or {}).items()})
        args = dict(launch_dir=launch.dir, manifest=launch.manifest, expect_sha=launch.sha, formal_baseline=self.baseline, target=self.st.mo2, default_mo2=self.mo2,
                    game_data=self.game_data, captured=cap)
        args.update(over)
        return modops.tf_assess_automated(**args)

    def recipe_doc(self, spec):
        return self.assess(self.make(spec["result"], orig_extra=spec["orig_extra"], **{k: v for k, v in spec.items() if k in ("verdict", "log", "omit")}), captured=spec["captured"])

    def recipe(self, *rows):
        return self.recipe_doc(merged(*(RECIPES[r] for r in rows)))

    def refused(self, code, call, *args, **kw):
        with self.assertRaises(modops.ModopsError) as caught:
            call(*args, **kw)
        self.assertEqual(caught.exception.code, "TRIALFEEDBACK_" + code, str(caught.exception))

    @contextlib.contextmanager
    def changed(self, path, data):
        original = Path(path).read_bytes()
        try:
            Path(path).write_bytes(data)
            yield
        finally:
            Path(path).write_bytes(original)

    # ------------------------------------------------------------------------------------------------------------ the clean launch, purity
    def test_a_clean_launch_is_code_signals_only_and_never_a_pass(self):
        launch = self.make()
        doc = self.assess(launch)
        self.assertEqual((doc["row"], doc["terminal"], doc["code"], doc["exit"], doc["clean"], doc["alarm"], doc["safety"]),
                         ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3, True, False, []))
        self.assertEqual(doc["schema"], "modops.trial-assessment.v1")
        self.assertEqual(doc["flags"], dict.fromkeys(modops.TF_FLAGS, False))
        self.assertEqual(doc["bound_by"], f"producer manifest sha256 {launch.sha}")
        self.assertNotIn("CALLER_INPUTS_UNPINNED", json.dumps(doc))
        self.assertEqual((launch.status, doc["facts"]["errors"], doc["facts"]["launchable"], doc["facts"]["seed_ini"]),
                         ("FAIL", {"original": ["VISION_UNAVAILABLE"], "reassessed": ["VISION_UNAVAILABLE"]}, "LAUNCHABLE_INCOMPLETE", None))
        verdict = launch.dir / "verdict.json"
        self.assertEqual(json.loads(verdict.read_bytes())["status"], "FAIL")
        with self.assertRaises(modops.ModopsError) as caught:  # load_verdict never sees a PASS
            modops.load_verdict(verdict, self.st.name)
        self.assertEqual(caught.exception.code, "VERDICT_NOT_PASS")
        for terminal in modops.TF_ASSESS_EXITS:
            self.assertNotEqual(terminal, "PASS")
        self.assertNotIn(0, modops.TF_ASSESS_EXITS.values())
        for spelling in (str(self.st.mo2).upper(), str(self.st.mo2) + "\\", str(self.st.mo2).replace("\\", "/")):  # the same folder, however it is spelled
            self.assertEqual(self.assess(launch, captured={"instance_line": spelling})["row"], "F9")

    # ------------------------------------------------------------------------------------------------------------ Table F
    def test_every_row_is_reachable_and_the_runtime_consumer_reads_it(self):
        for row in ORDER:
            with self.subTest(row=row):
                doc = self.recipe(row)
                self.assertEqual((doc["row"], doc["code"]), (row, WHOLE[row]))
                if row != "F9":
                    self.assertEqual(doc["matched"][0]["row"], row)
                pre = {"table": doc["table"], "row": doc["row"], "terminal": doc["terminal"], "code": doc["code"]}
                self.assertEqual(ap.LaunchRestore.pre_restore_row(pre), (row, doc["terminal"], doc["code"], row in ("F6", "F9")))
                self.assertIs(doc["clean"], row in ("F6", "F9"))
                outcome = {"schema": ap.OUTCOME_SCHEMA, "launch_plan_sha256": "a" * 64, "marker_descriptor": {"run": "r", "snapshot_sha256": "b" * 64, "root_id": ["1", "2"]},
                           "session": SESSION, "pre_restore": {k: pre[k] for k in ("table", "row", "code")}, "marker_disposition": "RETAINED", "restore_record_sha256": None,
                           "facts": {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False}, "reasons": doc["reasons"], "codes": doc["codes"], "paths": doc["paths"]}
                self.assertIsNone(ap.runtime_outcome_problem(outcome), row)

    def test_each_trigger_of_a_row_holds_by_itself(self):
        triggers = {
            "F1": [{"result": {"formal_saves_after": {"pass": False, "count": 1, "added": [], "removed": [], "changed": ["a.ess"]}}},
                   {"result": {"formal_saves_after": {"pass": True, "count": 1, "added": [], "removed": [], "changed": []}, "formal_root_new_files": [DRIVE + "\\f\\x.ess"]}},
                   {"binding_edit": lambda b: b["formal_baseline"].update(sha256="9" * 64)}],
            "F1b": [{"result": {"formal_saves_after": DROP}}, {"result": {"formal_saves_after": DROP, "formal_unverified_reason": "DEADLINE"}}],
            "F2": [{"result": {"exited_after_s": 40, "exit_code": 0}}, {"captured": {"crash_dumps": ["crashDumps/x.dmp"]}}, {"files": {"crash-9.log": b"x"}, "result": {"crash_logs": DROP}}],
            "F3": [{"result": {"game_lineage": self.lineage(lambda r: r["members"][2].update(image=str(self.game_data.parent / "steam.exe")))}},
                   {"result": {"game_lineage": self.lineage(lambda r: r["events"].update(expected=5))}}, {"result": {"game_lineage": DROP}}],
            "F4": [{"result": {"remaining": ["SkyrimSE:1"], "remaining_foreign": []}}],
            "F7": [{"orig_extra": [("LISTS_CHANGED_SINCE_LAUNCH", "warn")]}, {"result": {"skipped_screenshots_not_ready": 2}},
                   {"result": {"target_capture_error": "TARGET_CAPTURE_NOT_READY: x"}}, {"captured": {"trial_changes": ["profile:{name}/modlist.txt"]}}],
            "F7b": [{"captured": {"trial_changes": ["profile:{name}/Skyrim.ini"]}}, {"captured": {"trial_changes": ["tree:mods/Other -nm-1"]}},
                    {"captured": {"trial_changes": ["profile:{name}/SkyrimPrefs.ini"]}}, {"captured": {"trial_changes": ["profile:Other/modlist.txt"]}}],
            "F8": [{"verdict": "pending"}, {"result": {"verdict": DROP}}, {"result": {"verdict": "INVALID"}, "exit_code": 1}, {"files": {"verdict.pending.json": b"{}"}},
                   {"verdict": "absent", "result": {"verdict": "FAIL"}}],
            "F6": [{"result": {"remaining": ["SkyrimSE:9"], "remaining_foreign": ["SkyrimSE:9"]}}],
            "F0": [{"captured": {"instance_line": "relative\\path"}}, {"captured": {"instance_line": str(self.st.mo2) + "-sibling"}},
                   {"captured": {"instance_line": str(self.st.mo2 / "profiles")}}, {"captured": {"instance_line": "x\\..\\" + str(self.st.mo2)}},
                   {"captured": {"instance_line": ".\\" + str(self.st.mo2)}}],
        }
        for row, cases in triggers.items():
            for number, case in enumerate(cases):
                with self.subTest(row=row, trigger=number):
                    case = dict(case)
                    spec = merged(case)
                    launch = self.make(spec["result"], orig_extra=spec["orig_extra"], **{k: v for k, v in case.items() if k not in ("result", "captured", "orig_extra")})
                    self.assertEqual(self.assess(launch, captured=spec["captured"])["row"], row)

    def test_the_first_row_that_holds_wins_pairwise(self):
        exceptions = {("F6", "F10"): "F10", ("F6", "F11"): "F11"}  # F10 and F11 never hold together with F6 or F9
        rows = [row for row in ORDER if row not in ("F9", "F10", "F11")]  # F9 is the recipe that changes nothing: with F9 a recipe stands alone
        pairs = list(itertools.combinations(rows, 2))  # all 55 (L1F0, L2F0: a neighbours-only set lets a formal fact hide behind a later row)
        pairs += [("F5", "F10"), ("F7", "F10"), ("F8", "F10"), ("F6", "F10"), ("F6", "F11"), ("F8", "F11"), ("F10", "F11")]
        safety = {"F1": "FORMAL_SAVE_CHANGED", "F1b": "FORMAL_SAVE_PROTECTION_FAILED"}
        for a, b in pairs:
            with self.subTest(pair=(a, b)):
                doc = self.recipe(a, b)
                self.assertEqual(doc["row"], exceptions.get((a, b), a))
                self.assertEqual(doc["safety"], [safety[row] for row in ("F1", "F1b") if row in (a, b)])  # a formal-safety fact is never lost behind another row, whichever row wins (F0 is no formal-safety row: it adds none)
                if {a, b} & {"F1", "F0", "F2"}:  # the alarming rows (Table F gives F1b none)
                    self.assertTrue(doc["alarm"])

    def test_the_evaluation_order_is_the_global_precedence(self):
        order = [row[0] for row in modops.TF_ASSESS_ROWS]
        self.assertEqual(order, ORDER)
        rank = [modops.TF_PRECEDENCE.index(modops.TF_ASSESS_TABLE[r][2]) for r in order[:-2]]  # F10 and F11 are fallbacks
        self.assertEqual(rank, sorted(rank))
        self.assertEqual(modops.TF_PRECEDENCE[:3], ("rollback-failed", "formal-safety", "evidence-integrity"))
        self.assertEqual(modops.TF_PRECEDENCE[-2:], ("owner-defer", "code-signals"))
        both = self.recipe("F0", "F1")  # the formal fact outranks an unproven instance, and neither is lost
        self.assertEqual((both["row"], both["code"], both["safety"], both["alarm"]), ("F1", "FORMAL_SAVE_CHANGED", ["FORMAL_SAVE_CHANGED"], True))
        self.assertEqual([m["row"] for m in both["matched"]], ["F1", "F0"])
        masked = self.recipe("F1b", "F0")  # the alarm of a masked row is not lost
        self.assertEqual((masked["row"], masked["alarm"], masked["safety"]), ("F1b", True, ["FORMAL_SAVE_PROTECTION_FAILED"]))

    def test_the_table_equals_the_plan(self):
        for row, (terminal, code, klass, alarm, why) in modops.TF_ASSESS_TABLE.items():
            self.assertRegex(code, r"[A-Z][A-Z0-9_]{0,63}")
            self.assertLessEqual(len(why), 1024)
            self.assertEqual(modops.TF_ASSESS_EXITS[terminal], {"HARD_STOP": 1, "DEFER": 4, "TRIAL_CODE_SIGNALS_ONLY": 3}[terminal])
            self.assertEqual(alarm, row in ("F0", "F1", "F2"))
            self.assertEqual(code, WHOLE[row])
        self.assertEqual(set(modops.TF_ASSESS_CLEAN), {("F6", "DEFER", "RUNTIME_OWNER_INTERFERED"), ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")})
        self.assertLessEqual(set(modops.TF_ASSESS_CLEAN), set(ap.CLEAN_OUTCOMES))  # the rows after which autopilot may restore

    # ------------------------------------------------------------------------------------------------------------ ASTRA-6
    def test_owner_interference_defers_only_when_the_evidence_is_otherwise_complete(self):
        self.assertEqual(self.recipe("F6")["terminal"], "DEFER")
        mixed = {
            "a DIALOG error": ("F10", {"result": {"dialogs": [{"at_s": 3, "text": "x"}]}}),
            "an abnormal game stop": ("F7", {"result": {"game_stop": "forced", "game_exit_code": None}}),
            "a changed trial INI": ("F7b", {"captured": {"trial_changes": ["profile:{name}/SkyrimCustom.ini"]}}),
            "an incomplete verdict": ("F8", {"verdict": "absent"}),
            "a forbidden warning": ("F7", {"orig_extra": [("LISTS_CHANGED_SINCE_LAUNCH", "warn")]}),
            "missing evidence": ("F11", {"result": {"crash_logs": DROP}}),
            "a missing SKSE log": ("F10", {"log": None}),
            "a missing game identity": ("F11", {"omit": ("launch-identity.json.game.json",)}),
            "a crash": ("F2", {"result": {"crash_logs": ["crash-1.log"]}}),
            "a crash dump": ("F2", {"captured": {"crash_dumps": ["crashDumps/a.dmp"]}}),
            "an unknown membership": ("F4", {"result": {"remaining": ["SkyrimSE:1"], "remaining_unknown": ["SkyrimSE:1"]}}),
            "owned processes": ("F5", {"result": {"remaining": ["SkyrimSE:1"], "remaining_owned": ["SkyrimSE:1"]}}),
            "a foreign and an owned process": ("F5", {"result": {"remaining": ["a:1", "b:2"], "remaining_foreign": ["a:1"], "remaining_owned": ["b:2"]}}),
            "a foreign and an unknown process": ("F4", {"result": {"remaining": ["a:1", "b:2"], "remaining_foreign": ["a:1"], "remaining_unknown": ["b:2"]}}),
            "a process in no partition": ("F4", {"result": {"remaining": ["a:1"]}}),
            "an unproven instance": ("F0", {"captured": {"instance_line": DRIVE + "\\elsewhere\\MO2"}}),
            "a changed formal save": ("F1", {"result": {"formal_saves_after": {"pass": False, "count": 1, "added": [], "removed": [], "changed": ["a.ess"]}}}),
            "a Steam process": ("F3", {"result": {"steam_in_job": ["steam:probe-failed"]}}),
        }
        for label, (row, spec) in mixed.items():
            with self.subTest(label):
                spec = merged(spec, {"result": {"owner_input_at_s": 5}})
                doc = self.recipe_doc(spec)
                self.assertEqual((doc["row"], doc["terminal"]), (row, "HARD_STOP"))
                self.assertFalse(doc["clean"])
                self.assertNotEqual(doc["terminal"], "DEFER")

    def test_only_foreign_remaining_processes_defer(self):
        foreign = {"remaining": ["SkyrimSE:9", "ModOrganizer:8"], "remaining_foreign": ["ModOrganizer:8", "SkyrimSE:9"]}
        doc = self.assess(self.make(foreign))
        self.assertEqual((doc["row"], doc["terminal"], doc["clean"], doc["exit"]), ("F6", "DEFER", True, 4))
        self.assertEqual(doc["facts"]["errors"]["reassessed"], ["PROCESSES_REMAINING", "VISION_UNAVAILABLE"])
        for label, extra, row in (("an owned process", {"remaining_owned": ["SkyrimSE:1"]}, "F5"), ("an unknown one", {"remaining_unknown": ["x:1"]}, "F4"),
                                  ("a remaining process outside the foreign partition", {"remaining_foreign": ["ModOrganizer:8"]}, "F4"),
                                  ("a clean stop that is not closed", {"game_stop": "forced", "game_exit_code": None}, "F7")):
            with self.subTest(label):
                self.assertEqual(self.assess(self.make({**foreign, **extra, "owner_input_at_s": 3}))["row"], row)
        stray = self.assess(self.make({"remaining_foreign": ["xedit:5"]}))  # a foreign guarded tool outside the game's remaining processes is no interference (L0F1, L3F1)
        self.assertEqual((stray["row"], stray["terminal"], stray["facts"]["errors"]["reassessed"]), ("F9", "TRIAL_CODE_SIGNALS_ONLY", ["VISION_UNAVAILABLE"]))
        extra = self.assess(self.make({"remaining": ["SkyrimSE:9"], "remaining_foreign": ["SkyrimSE:9", "xedit:5"]}))  # the equality of the plan: a superset proves nothing
        self.assertEqual((extra["row"], extra["terminal"]), ("F10", "HARD_STOP"))

    def test_a_refused_evidence_beats_every_row_even_with_owner_input(self):
        refusals = {
            "a changed byte": ("HASH_MISMATCH", {"late": lambda d: (d / "skse64.log").write_bytes(b"changed")}),
            "an unlisted file": ("MANIFEST_MISMATCH", {"manifest_edit": lambda m: m["files"].pop(0)}),
            "an unreadable file": ("MANIFEST_INVALID", {"manifest_edit": lambda m: m["unreadable"].append("x")}),
            "a folder": ("MANIFEST_INVALID", {"manifest_edit": lambda m: m["dirs"].append("x")}),
            "an unknown result key": ("RESULT_UNMODELLED", {"result": {"surprise": 1}}),
            "a telemetry key": ("RESULT_TELEMETRY", {"result": {"frames": {}}}),
            "a wrong type": ("RESULT_INVALID", {"result": {"owner_input_at_s": "7"}}),
            "boolean false outside its variant": ("RESULT_INVALID", {"result": {"formal_saves_before": {"pass": False, "count": 1}}}),
            "an unknown enum": ("RESULT_INVALID", {"result": {"game_stop": "vanished"}}),
            "a binding of another root": ("BINDING_MISMATCH", {"binding_edit": lambda b: b.update(mo2_root=str(self.mo2))}),
            "a binding of another receipt digest": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["receipt"].update(sha256="9" * 64)}),
            "a v1 binding": ("BINDING_INVALID", {"binding_edit": lambda b: b.update(schema="modops.qa-trial-binding.v1")}),
            "a binding with an admission": ("BINDING_INVALID", {"binding_edit": lambda b: b.update(admission={"path": DRIVE + "\\a", "bytes": 1, "sha256": "a" * 64})}),
            "pre-audit inputs of another rule": ("BINDING_MISMATCH", {"inputs_edit": lambda i: (i.update(rule_sha256="9" * 64), i["autonomy"].update(rule_sha256="9" * 64))}),
            "a pre-audit timeout of 900": ("NATIVE_INVALID", {"timeout": 900}),
            "a pre-audit argv with --admission": ("NATIVE_INVALID", {"argv_edit": lambda a: a.extend(["--admission", DRIVE + "\\a.json"])}),
            "a pre-audit with another finding": ("PREAUDIT_INVALID", {"report_edit": lambda r: (r["findings"].append({"code": "AUDIT_OVERWRITE_ACTIVE", "severity": "warn", "subject": "s",
                                                                                                                   "detail": "d", "rule": None}),
                                                                                      r["human_actions"].append({"code": "AUDIT_OVERWRITE_ACTIVE", "text": "t"}))}),
            "a pre-audit whose INI is no longer unchanged": ("PREAUDIT_INVALID", {"report_edit": lambda r: r["audit"]["profile"]["ini_files"].update({"Skyrim.ini": "SEEDED_CHANGED"})}),
            "a forged PASS verdict": ("VERDICT_INVALID", {"verdict": "real", "tamper": self.forge_pass}),
            "a binding of another profile id": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["profile"].update(dir_id=[1, 2])}),
            "pinned inputs of another schema": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i.update(schema="modops.other.v1")}),
            "pinned inputs that exempt a profile": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i.update(exempt=[{
                "profile": "Old -nm-0f0e0d0c0b0a", "receipt": "modops/new-installs/0f0e0d0c0b0a/receipt.json", "receipt_sha256": "a" * 64, "dir_id": ["1", "2"]}])}),
            "pinned inputs of another MO2 INI": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i["mo2_ini"].update(sha256="9" * 64)}),
            "pinned inputs of another portable.txt": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i.update(portable_sha256="9" * 64)}),
            "pinned inputs of another ModOrganizer.exe": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i.update(mo2_exe_sha256="9" * 64)}),
            "pinned inputs of another game folder": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i.update(game_data=DRIVE + "\\other\\Data")}),
            "a binding of another marker": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["dedicated"].update(marker_sha256="9" * 64)}),
            "a binding of another program": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["dedicated"].update(program_sha256="9" * 64)}),
            "a binding of another root identity": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["dedicated"].update(root_id=["1", "2"])}),
            "a binding of another instance": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["dedicated"].update(root=str(self.mo2))}),
            "a binding of another real instance": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["dedicated"].update(real_instance=str(self.root / "elsewhere"))}),
            "a binding of another audit report path": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["audit_report"].update(path=str(self.root / "trial-preaudit.json"))}),
            "a binding of another native record path": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["native_record"].update(path=str(self.root / "x.native.json"))}),
            "a binding of another receipt path": ("BINDING_MISMATCH", {"binding_edit": lambda b: b["receipt"].update(path=str(self.st.receipt_path.parent / "other.json"))}),
            "a pre-audit argv without --container-layer": ("NATIVE_INVALID", {"argv_edit": lambda a: a.remove("--container-layer")}),
            "a pre-audit argv of another sources folder": ("NATIVE_INVALID", {"argv_edit": lambda a: a.__setitem__(a.index("--sources") + 1, DRIVE + "\\wrong")}),
            "a binding that records another audit verdict": ("PREAUDIT_INVALID", {"binding_edit": lambda b: b["preaudit"].update(verdict="LAUNCHABLE_PASS")}),
            "pinned inputs that record another audit verdict": ("PREAUDIT_INVALID", {"inputs_edit": lambda i: i["audit"].update(verdict="LAUNCHABLE_PASS")}),
            "pinned inputs that record other audit findings": ("PREAUDIT_INVALID", {"inputs_edit": lambda i: i["audit"].update(findings=[])}),
            "pinned inputs that record other human codes": ("PREAUDIT_INVALID", {"inputs_edit": lambda i: i["audit"].update(human_codes=[])}),
            "a manifest with a malformed session": ("MANIFEST_INVALID", {"manifest_edit": lambda m: m.update(session="XYZ")}),
            "a manifest with unsorted files": ("MANIFEST_INVALID", {"manifest_edit": lambda m: m["files"].reverse()}),
            "a manifest row of another size": ("MANIFEST_MISMATCH", {"manifest_edit": lambda m: m["files"][0].update(bytes=m["files"][0]["bytes"] + 1)}),
            "a result of another profile than the binding": ("BINDING_MISMATCH", {"result": {"profile": "Other"}}),
            "pinned inputs and binding that agree on another root": ("BINDING_MISMATCH", {"inputs_edit": lambda i: i["dedicated"].update(root=str(self.mo2))}),
            "pinned inputs and binding that agree on another real instance": ("BINDING_MISMATCH", {
                "inputs_edit": lambda i: i["dedicated"].update(real_instance=str(self.root / "elsewhere"))}),
            "pinned inputs whose bytes changed after the binding": ("HASH_MISMATCH", {"late": lambda d: (self.root / "pins" / f"launch-inputs-{self.n}.json").write_bytes(
                (self.root / "pins" / f"launch-inputs-{self.n}.json").read_bytes() + b" ")}),
            "result lists other than the audit's": ("BINDING_MISMATCH", {"result": {"profile_lists_sha256": {
                **{k: v for k, v in self.st.report["audit"]["profile"]["sha256"].items() if k in LISTS}, "modlist.txt": "9" * 64}}}),
            "a PASS verdict that is consistent everywhere": ("VERDICT_INVALID", {"verdict": "pass"}),
            "a verdict of another profile": ("VERDICT_INVALID", {"tamper": self.verdict_edit(lambda v: v.update(profile="Other"))}),
            "no native record of the verdict": ("INPUT_MISSING", {"omit": ("verdict.native.json",)}),
            "a verdict native argv with an expectation": ("NATIVE_INVALID", {"tamper": self.native_edit(lambda n: n["argv"].extend(["--expect-loaded", "X.dll"]))}),
            "a result verdict other than verdict.json": ("VERDICT_INVALID", {"result": {"verdict": "NEEDS_HUMAN"}}),
            "a native exit code other than the status": ("VERDICT_INVALID", {"tamper": self.native_edit(lambda n: n["native_result"].update(Reason="NONZERO_EXIT", ExitCode=3)),
                                                                              "exit_code": 3}),
            "a manifest exit other than the native one": ("VERDICT_INVALID", {"exit_code": 4}),
            "an incomplete verdict that exits otherwise": ("MANIFEST_MISMATCH", {"verdict": "absent", "exit_code": 4}),
            "more crash logs than the producer copies": ("CRASH_LOG_LISTING", {"files": {f"crash-{n:02}.log": b"x" for n in range(17)}, "result": {"crash_logs": DROP}}),
            "an audit without INI states": ("PREAUDIT_INVALID", {"report_edit": lambda r: r["audit"]["profile"].pop("ini_files")}),
            "a crash log nobody records": ("CRASH_LOG_LISTING", {"files": {"crash-9.log": b"x"}, "result": {"crash_logs": ["crash-1.log"]}}),
            "an identity of another profile": ("IDENTITY_CONTRADICTION", {"files": {"launch-identity.json.game.json": compact({
                "pid": 4242, "creation_filetime": "123", "executable": str(self.game_data.parent / "SkyrimSE.exe"), "profile": "Other", "mo2_pid": 4241, "mo2_creation_filetime": "9"})}}),
        }
        for label, (code, spec) in refusals.items():
            with self.subTest(label):
                spec = dict(spec)
                result = {"owner_input_at_s": 5, **spec.pop("result", {})}
                launch = self.make(result, **spec)
                self.refused(code, self.assess, launch)
        launch = self.make({"owner_input_at_s": 5})
        self.refused("HASH_MISMATCH", self.assess, launch, expect_sha="0" * 64)
        self.refused("MANIFEST_INVALID", self.assess, launch, manifest={**launch.manifest, "exit": 4})
        for label, captured in (("none", None), ("a key short", {"instance_line": "x", "crash_dumps": []}), ("a string dump list", {"instance_line": None, "crash_dumps": "x", "trial_changes": [], "trial_rewrite": [], "trial_lists": NO_LISTS}),
                                ("a number for a line", {"instance_line": 5, "crash_dumps": [], "trial_changes": [], "trial_rewrite": [], "trial_lists": NO_LISTS}),
                                ("the S5a-4a form of three facts", {"instance_line": None, "crash_dumps": [], "trial_changes": []})):
            with self.subTest(captured=label):
                self.refused("CAPTURED_INVALID", modops.tf_assess_automated, launch.dir, launch.manifest, launch.sha, self.baseline, self.st.mo2, self.mo2, self.game_data, captured=captured)

    def rewrite(self, launch, doc):
        """The launch folder with result.json replaced by doc, its manifest and digest rebuilt."""
        (launch.dir / "result.json").write_bytes(compact(doc))
        listing = [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha(p.read_bytes())} for p in sorted(launch.dir.iterdir()) if p.name != "evidence-manifest.json"]
        manifest = {**launch.manifest, "files": listing}
        (launch.dir / "evidence-manifest.json").write_bytes(compact(manifest))
        return types.SimpleNamespace(dir=launch.dir, manifest=manifest, sha=sha(compact(manifest)))

    @contextlib.contextmanager
    def swapped(self, names):
        """The race of L2F1: just before tf_preaudit reads it, the folder's file is replaced by the bytes the binding names (the pinned bytes and one space)."""
        roles = {"trial-preaudit.json": "preaudit_report", "trial-preaudit.native.json": "preaudit_native"}
        real = modops.tf_read

        def racing(run, path, limit, what, role, digest=None):
            for name in names:
                if role == roles[name] and Path(path).name == name:
                    Path(path).write_bytes(Path(path).read_bytes().rstrip(b" ") + b" ")
            return real(run, path, limit, what, role, digest)
        with mock.patch.object(modops, "tf_read", racing):
            yield

    def native_edit(self, edit):
        """A tamper hook that rewrites verdict.native.json."""
        def hook(launch):
            doc = json.loads((launch / "verdict.native.json").read_bytes())
            edit(doc)
            (launch / "verdict.native.json").write_bytes(compact(doc))
        return hook

    def verdict_edit(self, edit):
        def hook(launch):
            doc = json.loads((launch / "verdict.json").read_bytes())
            edit(doc)
            (launch / "verdict.json").write_bytes(compact(doc))
        return hook

    def forge_pass(self, launch):
        """A verdict.json without the vision error: a PASS that derives from its own findings, judged an earlier copy of the result."""
        doc = json.loads((launch / "verdict.json").read_bytes())
        doc["findings"] = [f for f in doc["findings"] if f["code"] != "VISION_UNAVAILABLE"]
        doc["status"] = "PASS"
        (launch / "verdict.json").write_bytes(compact(doc))

    def test_the_arguments_are_checked_before_anything_is_read(self):
        launch = self.make()
        self.refused("TARGET_IS_REAL_INSTANCE", self.assess, launch, default_mo2=self.st.mo2 / "profiles")
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, default_mo2=launch.dir)
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, game_data=launch.dir / "Data")
        self.refused("ARGS_INVALID", self.assess, launch, expect_sha="ABC")
        self.refused("ARGS_INVALID", self.assess, launch, launch_dir=5)
        self.refused("PATH_UNSUPPORTED", self.assess, launch, launch_dir="relative\\folder")
        self.refused("BINDING_MISMATCH", self.assess, launch, game_data=self.root / "other-game" / "Data")
        self.refused("BINDING_MISMATCH", self.assess, launch, default_mo2=self.root / "elsewhere")
        other = self.baseline.with_name("OTHER.json")  # a baseline the binding does not name is the formal fact F1, not a refusal
        other.write_bytes(self.baseline.read_bytes())
        self.assertEqual(self.assess(launch, formal_baseline=other)["row"], "F1")

    def test_a_started_form_that_is_not_a_launch_is_unlisted_never_deferred(self):
        early = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": self.st.name,
                 "started": "2026-10-10T00:00:00Z", "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False,
                 "formal_saves_before": {"pass": True, "count": 1}, "not_started": "OWNER_ACTIVE", "owner_idle_s": 1.5, "finished": "2026-10-10T00:00:01Z"}
        doc = self.assess(self.rewrite(self.make(), early))
        self.assertEqual((doc["row"], doc["terminal"], doc["code"]), ("F11", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED"))
        refusal = self.make({"startup_refusal": "OWNER_PROCESS_RUNNING", "pid": DROP, "creation_filetime": DROP, "game_lineage": DROP, "verdict": DROP}, verdict="absent")
        self.assertEqual(self.assess(refusal)["row"], "F11")

    def test_a_formal_precheck_failure_that_could_not_be_completed_is_f1b_not_f1(self):
        """F-xr-3: the producer's early formal-precheck failure holds F1 (the formal saves changed) when the check proved a change, and F1b (unverified) when it states why it could not
        be completed; the autopilot's R8b makes the same distinction, so Table F does not contradict it."""
        early = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": self.st.name,
                 "started": "2026-10-10T00:00:00Z", "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False,
                 "formal_saves_before": {"pass": False, "count": 1}, "not_started": "FORMAL_PRECHECK_FAILED", "owner_idle_s": 1.5, "finished": "2026-10-10T00:00:01Z"}
        for extra, row, code in (({}, "F1", "FORMAL_SAVE_CHANGED"), ({"formal_unverified_reason": "FILE_LIMIT"}, "F1b", "FORMAL_SAVE_PROTECTION_FAILED"),
                                 ({"formal_unverified_reason": "DEADLINE"}, "F1b", "FORMAL_SAVE_PROTECTION_FAILED"), ({"formal_unverified_reason": "ERROR"}, "F1b", "FORMAL_SAVE_PROTECTION_FAILED")):
            with self.subTest(extra=extra):
                doc = self.assess(self.rewrite(self.make(), {**early, **extra}))
                self.assertEqual((doc["row"], doc["terminal"], doc["code"]), (row, "HARD_STOP", code))

    def test_only_an_automated_policy_trial_receipt_is_accepted(self):
        real_json = modops.tf_json

        def forged(run, raw, what, bom=False):
            doc = real_json(run, raw, what, bom)
            if what == "the install receipt":
                doc["review"]["trial_only"] = False
            return doc
        launch = self.make()
        with mock.patch.object(modops, "tf_json", forged), mock.patch.object(modops, "plan_json_bytes", side_effect=lambda doc: self.st.receipt_path.read_bytes()),                 mock.patch.object(modops, "audit_receipt_problem", return_value=None):
            with self.assertRaises(modops.ModopsError) as caught:
                self.assess(launch)
        self.assertEqual(caught.exception.code, "TRIALFEEDBACK_RECEIPT_INVALID")
        self.assertIn("automated-policy trial-only", str(caught.exception))

    def test_the_reassessment_uses_no_owner_rules_and_the_receipt_declared_plugins(self):
        refused = SKSE_OK + "plugin Legacy.dll (00000001 Legacy 00000001) must be recompiled for this version of the runtime\n"
        for known in ((), ("Legacy.dll",)):  # the owner's rules excuse the DLL in the original verdict; the reassessment has none, so it is an error there
            with self.subTest(known_rejected=known):
                launch = self.make(log=refused, known_rejected=known)
                doc = self.assess(launch)
                self.assertEqual((doc["row"], "SKSE_REJECTED" in doc["facts"]["errors"]["reassessed"]), ("F10", True))
                self.assertEqual("KNOWN_REJECTED" in doc["codes"], bool(known))
        declared = {"x.dll": [{"dll": "X.dll", "mod_id": "m", "folder": "f", "file": "SKSE/Plugins/X.dll", "verdict": "LOADS"}]}
        with mock.patch.object(modops, "tf_declared_skse", return_value=declared):
            doc = self.assess(self.make())
            self.assertEqual((doc["row"], doc["facts"]["errors"]["reassessed"]), ("F10", ["EXPECTED_DLL_NOT_LOADED", "VISION_UNAVAILABLE"]))
            self.assertEqual(self.assess(self.make(log=SKSE_OK + "plugin X.dll (00000001 X 00000001) loaded correctly (handle 2)\n"))["row"], "F9")

    # ------------------------------------------------------------------------------------------------------------ the classifier on its own
    def clean_facts(self):
        """The facts of a real clean assessment, as the assessor hands them to the classifier."""
        with mock.patch.object(modops, "tf_assess_classify", wraps=modops.tf_assess_classify) as spy:
            self.assess(self.make())
        return copy.deepcopy(spy.call_args[0][0])

    @staticmethod
    def held(base, edits):
        facts = copy.deepcopy(base)
        for path, value in edits.items():
            *keys, last = path.split("__")
            target = facts
            for key in keys:
                target = target[key]
            target.pop(last) if value is DROP else target.__setitem__(last, value)
        return [row for row, _ in modops.tf_assess_classify(facts)]

    def test_every_clause_of_f9_and_f6_is_necessary_on_its_own(self):
        base = self.clean_facts()
        self.assertEqual(self.held(base, {}), ["F9"])
        vu = {"VISION_UNAVAILABLE"}
        clauses = {
            "no original verdict": ({"orig": None}, ["F11"]),
            "the original lacks the vision error": ({"orig__error": set()}, ["F11"]),
            "the original has another error": ({"orig__error": vu | {"DIALOG"}}, ["F10"]),
            "the reassessment lacks the vision error": ({"re__error": set()}, ["F11"]),
            "the reassessment has another error": ({"re__error": vu | {"SKSE_REJECTED"}}, ["F10"]),
            "screenshots not skipped by NoVision": ({"result__screenshots_skipped": "X"}, ["F11"]),
            "another vision state": ({"result__vision": "FAILED"}, ["F11"]),
            "a lifecycle error": ({"result__lifecycle_errors": ["x"]}, ["F11"]),
            "a remaining process": ({"result__remaining": ["a:1"], "result__remaining_foreign": ["a:1"]}, ["F6"]),
            "a game stop that is not closed": ({"result__game_stop": "forced"}, ["F11"]),
            "a game exit code": ({"result__game_exit_code": 3}, ["F11"]),
            "the game exited on its own": ({"result__exited_after_s": 5}, ["F11"]),
            "a dialog blocked the game": ({"result__dialog_blocked_s": 5}, ["F11"]),
            "a capture error": ({"result__target_capture_error": "x"}, ["F11"]),
            "no SKSE log": ({"skse": False}, ["F11"]),
            "an original warning": ({"orig__warn": {"X"}}, ["F11"]),
            "a reassessed warning": ({"re__warn": {"X"}}, ["F11"]),
            "an original info outside the allowed set": ({"orig__info": {"FRAME_STATS"}}, ["F11"]),
            "a reassessed info outside the allowed set": ({"re__info": {"FRAME_STATS"}}, ["F11"]),
            "an original human action": ({"orig__human": {"X"}}, ["F11"]),
            "a reassessed human action": ({"re__human": {"X"}}, ["F11"]),
            "a consumer finding": ({"consumer": ["RESULT_FIELD_MISSING"]}, ["F11"]),
            "a stray-save move recorded": ({"result__stray_save_move": "X"}, ["F11"]),
            "stray save files moved": ({"result__stray_save_files_moved": ["a"]}, ["F11"]),
            "an original KNOWN_REJECTED info (none is allowed, L1F1)": ({"orig__info": {"KNOWN_REJECTED"}}, ["F11"]),
            "a foreign-only remaining set on the producer's vision": ({"result__remaining": ["a:1"], "result__remaining_foreign": ["a:1"], "result__vision": "LIFECYCLE_INCOMPLETE"}, ["F6"]),
            "the producer's vision without a remaining process": ({"result__vision": "LIFECYCLE_INCOMPLETE"}, ["F11"]),
            "the producer's vision with a lifecycle error": ({"result__vision": "LIFECYCLE_INCOMPLETE", "result__lifecycle_errors": ["x"], "result__remaining": ["a:1"],
                                                              "result__remaining_foreign": ["a:1"]}, ["F11"]),
        }
        for label, (edits, rows) in clauses.items():
            with self.subTest(label):
                self.assertEqual(self.held(base, edits), rows)
        owner = {"result__owner_input_at_s": 3}
        self.assertEqual(self.held(base, owner), ["F6", "F9"])
        for label, (edits, rows) in clauses.items():  # F6 relaxes exactly two clauses of F9, so every other clause stops it as well
            if label not in ("a remaining process", "a foreign-only remaining set on the producer's vision"):
                with self.subTest("owner interference and " + label):
                    self.assertEqual(self.held(base, {**edits, **owner}), ["F6", "F9"] if rows == ["F9"] else rows)
        foreign = {"result__remaining": ["a:1"], "result__remaining_foreign": ["a:1"]}
        both = {"re__error": vu | {"PROCESSES_REMAINING"}, "orig__error": vu | {"PROCESSES_REMAINING"}}
        self.assertEqual(self.held(base, {**foreign, **both}), ["F6"])
        self.assertEqual(self.held(base, {**foreign, "re__error": vu | {"PROCESSES_REMAINING"}}), ["F6"])
        self.assertEqual(self.held(base, {"result__remaining": ["a:1"], "result__remaining_foreign": ["x:5"], **both}), ["F4", "F10"])
        self.assertEqual(self.held(base, {**foreign, **both, "result__remaining_owned": ["b:2"]}), ["F5", "F10"])  # an owned process breaks the foreign-only proof
        self.assertEqual(self.held(base, {**foreign, **both, "result__remaining_unknown": ["x:9"]}), ["F4", "F10"])  # so does an unknown one
        self.assertEqual(self.held(base, both), ["F10"])  # PROCESSES_REMAINING without a remaining process proves nothing
        self.assertEqual(self.held(base, {**both, "result__remaining_foreign": ["x:5"]}), ["F10"])  # nor does a foreign process beside it
        self.assertEqual(self.held(base, {**both, "result__owner_input_at_s": 1}), ["F10"])  # owner input alone does not allow PROCESSES_REMAINING either

    def test_nxm_box_is_recorded_and_never_relaxes_a_row(self):
        """Rule NXM-1 (S5a-2c): the record joins the facts of the assessment; an entry nothing resolved is an error of its own (F10) and keeps F6 and F9 from holding."""
        entry = {"seen_at_s": 3.0, "hwnd": 100, "pid": 4241, "title": "Failed", "class": "Qt671QWindowIcon", "owner_hwnd": 0, "applicability": {"root_kind": "dedicated", "nxmhandler_error": 2},
                 "log": {"root_string": "C:/ded", "line_sha256": "a" * 64, "line_utc": "2026-10-11T05:17:05.944Z", "creation_utc": "2026-10-11T05:17:03.256Z"}, "action": "WM_CLOSE",
                 "reason": "matched"}
        good = {"evaluations": 1, "entries": [entry], "action_count": 1}
        none = {"evaluations": 2, "entries": [dict(entry, action="none", reason="class_not_qt")], "action_count": 0}
        grace = {"evaluations": 1, "entries": [dict(entry, reason="grace_expired")], "action_count": 1}
        doc = self.assess(self.make(result={"nxm_box": good}))
        self.assertEqual((doc["row"], doc["clean"]), ("F9", True), "a resolved box changes no verdict")
        self.assertEqual(doc["facts"]["nxm_box"], good)
        self.assertNotIn("nxm_box", self.assess(self.make())["facts"], "a launch without the key records none")
        for label, box in (("an entry nothing resolved", none), ("an acted box past its grace", grace)):
            with self.subTest(label):
                doc = self.assess(self.make(result={"nxm_box": box}))
                self.assertEqual((doc["row"], doc["code"], doc["clean"]), ("F10", "RUNTIME_REGRESSION", False))
                self.assertEqual(doc["facts"]["nxm_box"], box)
        base = self.clean_facts()
        owner = {"result__owner_input_at_s": 3}
        self.assertEqual(self.held(base, {"result__nxm_box": good}), ["F9"])
        self.assertEqual(self.held(base, {**owner, "result__nxm_box": good}), ["F6", "F9"])
        self.assertEqual(self.held(base, {"result__nxm_box": none}), ["F10"])
        self.assertEqual(self.held(base, {**owner, "result__nxm_box": none}), ["F10"], "owner interference cannot turn an unresolved box into a DEFER")
        for edits in ({"result__lifecycle_errors": ["startup : NXM_BOX_UNRESOLVED: x"]}, {"result__lifecycle_errors": ["MO2 killed (window: Failed)"]}):
            self.assertNotIn("F9", self.held(base, edits))
            self.assertNotIn("F6", self.held(base, {**owner, **edits}))
        self.assertEqual(self.held(base, {"result__nxm_box": none, "result__crash_logs": ["crash-1.log"]})[:1], ["F2"], "a crash still outranks it")

    def test_every_trigger_of_every_row_holds_on_its_own(self):
        base = self.clean_facts()
        vu = {"VISION_UNAVAILABLE"}
        triggers = {
            "F1": [{"orig__error": vu | {"FORMAL_SAVES_CHANGED"}}, {"re__error": vu | {"FORMAL_SAVES_CHANGED"}}, {"orig__human": {"FORMAL_ROOT_NEW_FILE"}},
                   {"re__human": {"FORMAL_ROOT_NEW_FILE"}}, {"result__formal_root_new_files": ["x"]},
                   {"result__formal_saves_after": {"pass": False, "count": 1, "added": [], "removed": [], "changed": ["a"]}}, {"formal_unbound": True}],
            "F1b": [{"orig__error": vu | {"FORMAL_SAVES_UNVERIFIED"}}, {"re__error": vu | {"FORMAL_SAVES_UNVERIFIED"}}, {"result__formal_saves_after": DROP},
                    {"result__formal_unverified_reason": "ERROR"}],
            "F0": [{"instance_ok": False}],
            "F2": [{"orig__error": vu | {"CRASH_LOG"}}, {"re__error": vu | {"CRASH_LOG"}}, {"orig__error": vu | {"GAME_EXITED"}}, {"re__error": vu | {"GAME_EXITED"}},
                   {"result__crash_logs": ["crash-1.log"]}, {"crash_dumps": ["crashDumps/a.dmp"]}, {"crash_disk": ["crash-1.log"]}],
            "F3": [{"result__steam_in_job": ["steam:probe-failed"]}, {"lineage_problem": "the process-event source reported an error"}],
            "F4": [{"result__remaining_unknown": ["x:1"]}, {"result__remaining": ["x:1"]}],
            "F5": [{"result__remaining_owned": ["x:1"]}],
            "F7": [{f"{side}__warn": {code}} for side in ("orig", "re") for code in sorted(modops.TF_ASSESS_FORBIDDEN_WARNS)]
                  + [{"result__target_capture_error": "TARGET_CAPTURE_NOT_READY: x"}, {"result__skipped_screenshots_not_ready": 1}, {"trial__lists": ["profile:T/modlist.txt"]}, {"lists_differ": True}],
            "F7b": [{"seed": "SKYRIM_INI_CHANGED"}, {"trial__inis": ["profile:T/Skyrim.ini"]}, {"trial__other": ["profile:T/x"]}],
            "F8": [{"incomplete": True, "orig": None}],
            "F10": [{"orig__error": vu | {"DIALOG"}}, {"re__error": vu | {"DIALOG"}}],
        }
        for row, cases in triggers.items():
            for number, edits in enumerate(cases):
                with self.subTest(row=row, trigger=number):
                    self.assertEqual(self.held(base, edits)[0], row)
        self.assertEqual(set(modops.TF_ASSESS_FORBIDDEN_WARNS), {"GAME_STOP_ABNORMAL", "GAME_LEFT_RUNNING", "LISTS_CHANGED_SINCE_LAUNCH", "LISTS_HASHED_AFTER_LAUNCH"})
        self.assertEqual(base["lineage_problem"], None)  # the clean launch proves its lineage; the file names of the loader and the game are tf_game_lineage's (GameLineageTests)
        self.assertEqual(self.held(base, {"result__remaining": ["a:1", "b:2"], "result__remaining_foreign": ["a:1", "b:2"]}), ["F6"])
        self.assertEqual(self.held(base, {"result__remaining_foreign": ["x:5"]}), ["F9"])  # the plan's trigger: a foreign guarded process outside remaining is no interference

    def test_the_trial_owned_changes_and_the_captured_facts(self):
        changes = ["profile:T/modlist.txt", "profile:T/PLUGINS.TXT", "profile:T/loadorder.txt", "profile:T/archives.txt", "profile:T/skyrim.ini", "profile:T/SkyrimCustom.ini",
                   "profile:T/SkyrimPrefs.ini", "profile:T/saves/a.ess", "profile:T/sub/modlist.txt", "profile:Other/modlist.txt", "tree:mods/M -nm-1", "profile:T", "profile:U/modlist.txt"]
        sorted_ = modops.tf_assess_trial(changes, "T")
        self.assertEqual(sorted_["lists"], changes[:4])
        self.assertEqual(sorted_["inis"], changes[4:6])
        self.assertEqual(sorted_["other"], changes[6:])
        self.assertEqual(modops.TF_TRIAL_ALLOWED, ())  # the rewrites a launch measurably makes are recognized in LaunchRestore.trial_changes (S5a-3m); every other change is F7b
        form = lambda **edits: {"instance_line": None, "crash_dumps": [], "trial_changes": [], "trial_rewrite": [], "trial_lists": NO_LISTS, **edits}
        self.assertEqual(modops.tf_assess_captured(form(crash_dumps=["a"], trial_changes=["b"])), (None, ["a"], ["b"], [], NO_LISTS))
        for bad in (None, {}, form(extra=1), form(instance_line=1), form(crash_dumps=[1]), form(trial_changes=["x" * 1025]), form(instance_line="x" * 2000), form(crash_dumps=["x"] * 257)):
            with self.assertRaises(modops.ModopsError):
                modops.tf_assess_captured(bad)

    # ------------------------------------------------------------------------------------------------------------ S5a-3m: MO2's measured launch rewrite
    def test_the_captured_trial_facts_are_closed_and_agree_with_each_other(self):
        a, b, c = "a" * 64, "b" * 64, "c" * 64
        pinned, empty, custom = modops.TF_ADDED_PINNED, modops.TF_EMPTY_SHA256, modops.TF_CUSTOM_INI_SHA256
        good = [entry("Skyrim.ini", "SEED_INI_APPEND", a, b), entry("SkyrimCustom.ini", "CUSTOM_INI_LOCAL_SAVES", empty, custom), entry("SkyrimPrefs.ini", "PREFS_REWRITE", a, b),
                entry("initweaks.ini", "ADDED_PINNED", None, pinned["initweaks.ini"]), entry("loadorder.txt", "LIST_REWRITE", a, b),
                entry("lockedorder.txt", "ADDED_PINNED", None, pinned["lockedorder.txt"]), entry("modlist.txt", "LIST_REWRITE", a, b), entry("plugins.txt", "LIST_REWRITE", c, a),
                entry("settings.ini", "CONTENT_EQUAL", a, a)]
        lists = {"modlist.txt": [a, b], "plugins.txt": [c, a], "loadorder.txt": [a, b], "archives.txt": [None, None]}

        def facts(rewrite=good, lists_=lists, changes=(), **more):
            return {"instance_line": None, "crash_dumps": [], "trial_changes": list(changes), "trial_rewrite": copy.deepcopy(rewrite), "trial_lists": copy.deepcopy(lists_), **more}

        def bad(label, *args, **kw):
            with self.subTest(label):
                self.refused("CAPTURED_INVALID", modops.tf_assess_captured, facts(*args, **kw))
        self.assertEqual(modops.tf_assess_captured(facts()), (None, [], [], good, lists))
        self.assertEqual(modops.tf_assess_captured(facts(changes=["profile:T"]))[2], ["profile:T"], "the profile folder's own row has no leaf: valid")
        self.assertEqual(modops.tf_assess_captured(facts(rewrite=[], lists_=NO_LISTS))[3:], ([], NO_LISTS))
        self.assertEqual(modops.tf_assess_captured(facts(lists_={**lists, "archives.txt": [b, "NOT_HASHED"]}, changes=["profile:T/archives.txt"]))[4]["archives.txt"], [b, "NOT_HASHED"])
        for label, doc in (("no trial_rewrite", {k: v for k, v in facts().items() if k != "trial_rewrite"}), ("no trial_lists", {k: v for k, v in facts().items() if k != "trial_lists"}),
                           ("a sixth key", facts(extra=1)), ("the three facts of S5a-4a", {"instance_line": None, "crash_dumps": [], "trial_changes": []})):
            with self.subTest(label):
                self.refused("CAPTURED_INVALID", modops.tf_assess_captured, doc)
        # a rule on a leaf its rule does not allow
        for label, wrong in (("LIST_REWRITE on archives.txt", entry("archives.txt", "LIST_REWRITE", a, b)), ("SEED_INI_APPEND on saves/x.ess", entry("saves/x.ess", "SEED_INI_APPEND", a, b)),
                             ("PREFS_REWRITE on Skyrim.ini", entry("Skyrim.ini", "PREFS_REWRITE", a, b)), ("ADDED_PINNED on settings.ini", entry("settings.ini", "ADDED_PINNED", None, pinned["initweaks.ini"])),
                             ("CUSTOM_INI_LOCAL_SAVES on Skyrim.ini", entry("Skyrim.ini", "CUSTOM_INI_LOCAL_SAVES", empty, custom)),
                             ("LIST_REWRITE on a nested modlist.txt", entry("sub/modlist.txt", "LIST_REWRITE", a, b)), ("an unknown rule", entry("Skyrim.ini", "ANYTHING", a, b)),
                             ("CONTENT_EQUAL on a leaf with a .. segment", entry("a/../b.txt", "CONTENT_EQUAL", a, a)), ("CONTENT_EQUAL on a leaf with an empty segment", entry("a//b.txt", "CONTENT_EQUAL", a, a)),
                             ("CONTENT_EQUAL on a leaf with a . segment", entry("./b.txt", "CONTENT_EQUAL", a, a))):
            bad(label, rewrite=[wrong], lists_=NO_LISTS)
        # the path form: profile:<name>/<leaf>, both parts non-empty
        for label, path in (("no profile: prefix", "tree:T/settings.ini"), ("an empty profile name", "profile:/settings.ini"), ("an empty leaf", "profile:T/"), ("no leaf", "profile:T"),
                            ("a long path", "profile:T/" + "x" * 1100)):
            bad(label, rewrite=[dict(entry("settings.ini", "CONTENT_EQUAL", a, a), path=path)], lists_=NO_LISTS)
        # the order and the identity of the entries
        bad("unsorted", rewrite=[good[1], good[0], *good[2:]])
        bad("a path twice", rewrite=[good[0], good[0], *good[1:]])
        bad("a path twice in another case", rewrite=[entry("Settings.ini", "CONTENT_EQUAL", a, a), entry("settings.ini", "CONTENT_EQUAL", a, a)], lists_=NO_LISTS)
        bad("an entry also in trial_changes", changes=["profile:T/settings.ini"])
        bad("an entry also in trial_changes in another case", changes=["profile:T/SETTINGS.INI"])
        bad("too many entries", rewrite=[entry(f"f{n:05d}.txt", "CONTENT_EQUAL", a, a) for n in range(50001)], lists_=NO_LISTS)
        for label, edit in (("an extra key", lambda e: e.update(extra=1)), ("no before", lambda e: e.pop("before")), ("a number for a path", lambda e: e.update(path=5))):
            changed = copy.deepcopy(good)
            edit(changed[-1])
            bad(label, rewrite=changed)
        # the sha256 values
        for label, wrong in (("a short sha256", entry("Skyrim.ini", "SEED_INI_APPEND", "a" * 63, b)), ("an upper-case sha256", entry("Skyrim.ini", "SEED_INI_APPEND", "A" * 64, b)),
                             ("a number for a sha256", entry("Skyrim.ini", "SEED_INI_APPEND", 5, b)), ("a pinned file with other bytes", entry("initweaks.ini", "ADDED_PINNED", None, a)),
                             ("a pinned file with the other file's bytes", entry("initweaks.ini", "ADDED_PINNED", None, pinned["lockedorder.txt"])),
                             ("a pinned file that existed before", entry("initweaks.ini", "ADDED_PINNED", a, pinned["initweaks.ini"])),
                             ("an empty seed that is not the empty file", entry("SkyrimCustom.ini", "CUSTOM_INI_LOCAL_SAVES", a, custom)),
                             ("local saves with other bytes", entry("SkyrimCustom.ini", "CUSTOM_INI_LOCAL_SAVES", empty, a)), ("PREFS_REWRITE with equal values", entry("SkyrimPrefs.ini", "PREFS_REWRITE", a, a)),
                             ("SEED_INI_APPEND with equal values", entry("Skyrim.ini", "SEED_INI_APPEND", a, a)), ("CONTENT_EQUAL with different values", entry("settings.ini", "CONTENT_EQUAL", a, b)),
                             ("CONTENT_EQUAL with null and null", entry("settings.ini", "CONTENT_EQUAL", None, None)), ("LIST_REWRITE with a null after", entry("modlist.txt", "LIST_REWRITE", a, None)),
                             ("PREFS_REWRITE with a null before", entry("SkyrimPrefs.ini", "PREFS_REWRITE", None, b)), ("SEED_INI_APPEND with a null before", entry("Skyrim.ini", "SEED_INI_APPEND", None, b))):
            bad(label, rewrite=[wrong], lists_=NO_LISTS)
        # trial_lists: exactly the four leaves, each [before, after] of a sha256, null or NOT_HASHED
        bad("a missing leaf", lists_={k: v for k, v in lists.items() if k != "archives.txt"})
        bad("an extra leaf", lists_={**lists, "saves": [None, None]})
        for label, pair in (("a pair of three", [a, b, c]), ("a text for a pair", "ab"), ("a number", [a, 1]), ("an upper-case sha256", [a, "B" * 64]), ("another word", [a, "UNKNOWN"]), ("true", [a, True])):
            bad("a value that is " + label, lists_={**lists, "archives.txt": pair})
        # the agreement: a LIST_REWRITE entry equals its trial_lists pair; a CONTENT_EQUAL entry of a list has an equal pair; a list that differs is accounted for
        bad("a LIST_REWRITE entry that disagrees with trial_lists", lists_={**lists, "modlist.txt": [a, c]})
        bad("a CONTENT_EQUAL entry of a list whose trial_lists differ", rewrite=[entry("archives.txt", "CONTENT_EQUAL", a, a)], lists_={**NO_LISTS, "archives.txt": [a, b]})
        bad("a list that differs and is nowhere", rewrite=good[:-3] + good[-1:], lists_=lists)
        self.assertEqual(modops.tf_assess_captured(facts(rewrite=[entry("archives.txt", "CONTENT_EQUAL", a, a)], lists_={**NO_LISTS, "archives.txt": [a, a]}))[3][0]["rule"], "CONTENT_EQUAL")
        self.assertEqual(modops.tf_assess_captured(facts(rewrite=[], lists_={**NO_LISTS, "plugins.txt": [a, b]}, changes=["profile:Other/plugins.txt"]))[2], ["profile:Other/plugins.txt"],
                         "a list that differs and stands in trial_changes (of any profile) is accounted for; the profile-dependent step does not look at it")
        bad("a trial_changes path with an empty profile name", changes=["profile:/modlist.txt"])
        bad("a trial_changes path with an empty leaf", changes=["profile:T/"])

    def lineage(self, edit=None, **kwargs):
        """A valid game_lineage record for this fixture's game folder, edited in place by `edit(record)`."""
        record = lineage_record(self.game_data.parent, **kwargs)
        if edit:
            edit(record)
        return record

    def facts_for(self, launch, *, rewritten=("modlist.txt", "plugins.txt", "loadorder.txt"), before=None, extra=(), changes=(), dumps=()):
        """The captured facts of a launch in which MO2 rewrote `rewritten` lists, for the launch `launch` (its recorded pre-launch list hashes are the before values)."""
        recorded = launch.result["profile_lists_sha256"]
        old = recorded if before is None else before
        new = {leaf: sha(leaf.encode("ascii") + b" after") for leaf in LISTS}
        rewrite = sorted([entry(leaf, "LIST_REWRITE", old[leaf], new[leaf], "{name}") for leaf in rewritten] + list(extra), key=lambda e: e["path"])
        lists = {leaf: [old.get(leaf), new[leaf] if leaf in rewritten else old.get(leaf)] for leaf in LISTS}
        return {"crash_dumps": list(dumps), "trial_changes": list(changes), "trial_rewrite": rewrite, "trial_lists": lists}

    def test_the_warn_of_a_list_change_is_excused_only_by_the_measured_rewrite_of_the_lists(self):
        warn = [("LISTS_CHANGED_SINCE_LAUNCH", "warn")]
        launch = self.make(orig_extra=warn)
        recorded = launch.result["profile_lists_sha256"]
        self.assertEqual(sorted(recorded), ["loadorder.txt", "modlist.txt", "plugins.txt"])
        rows = lambda doc: [m["row"] for m in doc["matched"]]
        doc = self.assess(launch, captured=self.facts_for(launch))
        self.assertEqual((doc["row"], rows(doc), doc["clean"], doc["terminal"]), ("F9", ["F9"], True, "TRIAL_CODE_SIGNALS_ONLY"), "a rewrite-only launch: F9 alone")
        owner = self.make({"owner_input_at_s": 5}, orig_extra=warn)
        doc = self.assess(owner, captured=self.facts_for(owner))
        self.assertEqual((doc["row"], rows(doc)), ("F6", ["F6", "F9"]), "owner input beside the rewrite: F6")
        # (b) a list must differ: the same warn with nothing rewritten is a forbidden warn
        doc = self.assess(launch, captured=self.facts_for(launch, rewritten=()))
        self.assertEqual((doc["row"], rows(doc)), ("F7", ["F7"]), "F9 is not held beside it")
        # (a) the lists before the launch are the producer's hashes
        other = {leaf: sha(b"another " + leaf.encode("ascii")) for leaf in recorded}
        self.assertEqual(rows(self.assess(launch, captured=self.facts_for(launch, before=other))), ["F7"], "trial_lists before values that are not profile_lists_sha256")
        self.assertEqual(rows(self.assess(launch, captured=self.facts_for(launch, before={**recorded, "modlist.txt": other["modlist.txt"]}))), ["F7"], "one list is enough")
        # (c) every list that differs has a LIST_REWRITE entry
        facts = self.facts_for(launch, rewritten=("modlist.txt", "loadorder.txt"))
        facts["trial_lists"]["plugins.txt"] = [recorded["plugins.txt"], sha(b"plugins after")]
        self.assertEqual(rows(self.assess(launch, captured=dict(facts, trial_changes=["profile:{name}/plugins.txt"]))), ["F7"], "a list in trial_changes of the trial profile")
        doc = self.assess(launch, captured=dict(facts, trial_changes=["profile:Other/plugins.txt"]))
        self.assertEqual((doc["row"], rows(doc)), ("F7", ["F7", "F7b"]), "a list in the trial_changes of another profile is accounted for structurally and excused by nothing")
        # LISTS_HASHED_AFTER_LAUNCH is never excused, and the verdict that records it is refused as before; nor is any other warn
        self.refused("VERDICT_INVALID", self.assess, self.make(orig_extra=[("LISTS_HASHED_AFTER_LAUNCH", "warn")]), captured=self.facts_for(launch))
        self.assertEqual(self.assess(self.make(orig_extra=[*warn, ("GAME_LEFT_RUNNING", "warn")]), captured=self.facts_for(launch))["row"], "F7")
        # the predicate itself, clause by clause
        filled = self.fill(self.facts_for(launch))
        excused = lambda lists=filled["trial_lists"], rewrite=filled["trial_rewrite"], trial={"lists": []}, recorded_=recorded: modops.tf_lists_warn_excused(lists, rewrite, trial, recorded_)
        self.assertTrue(excused())
        self.assertFalse(excused(recorded_={**recorded, "plugins.txt": "0" * 64}), "(a)")
        self.assertFalse(excused(lists={**filled["trial_lists"], "archives.txt": [None, "NOT_HASHED"]}), "(c): an archives.txt change is never excused")
        self.assertFalse(excused(lists={leaf: [pair[0], pair[0]] for leaf, pair in filled["trial_lists"].items()}, rewrite=[]), "(b)")
        self.assertFalse(excused(rewrite=[e for e in filled["trial_rewrite"] if not e["path"].endswith("/plugins.txt")]), "(c)")
        self.assertFalse(excused(trial={"lists": ["profile:T/plugins.txt"]}), "(d)")

    def test_a_list_difference_without_the_warn_is_f7_whatever_the_predicate_says(self):
        """Plan amendment A1 (exact-diff review 1, L0F0): a list difference is excused only when the warn LISTS_CHANGED_SINCE_LAUNCH is present AND the predicate holds. With no warn the
        difference is unmeasured (MO2's rewrite always raises it, but a writer other than MO2, or an unmeasured order, would not), so F7 holds even when clause (a) holds."""
        warn = [("LISTS_CHANGED_SINCE_LAUNCH", "warn")]
        quiet, warned = self.make(), self.make(orig_extra=warn)
        recorded = quiet.result["profile_lists_sha256"]
        rows = lambda doc: [m["row"] for m in doc["matched"]]
        # 1. the reviewer's scenario: lists differ by LIST_REWRITE entries, no warn, before values that are not the producer's
        other = {leaf: sha(b"another " + leaf.encode("ascii")) for leaf in recorded}
        doc = self.assess(quiet, captured=self.facts_for(quiet, before=other))
        self.assertEqual((doc["row"], rows(doc)[0], doc["clean"]), ("F7", "F7", False), "F7, not F9")
        # 2. lists differ, no warn, and clause (a) holds: still F7
        doc = self.assess(quiet, captured=self.facts_for(quiet))
        self.assertEqual((doc["row"], rows(doc)[0], doc["clean"]), ("F7", "F7", False))
        filled = self.fill(self.facts_for(quiet))
        self.assertTrue(modops.tf_lists_warn_excused(filled["trial_lists"], filled["trial_rewrite"], {"lists": []}, recorded), "the predicate itself holds there")
        # 3. run-5 with the warn: F9 alone (also pinned by test_the_warn_of_a_list_change_is_excused_only_by_the_measured_rewrite_of_the_lists)
        doc = self.assess(warned, captured=self.facts_for(warned))
        self.assertEqual((doc["row"], rows(doc), doc["clean"]), ("F9", ["F9"], True))
        # 4. D empty with no warn is unchanged (also pinned by test_a_clean_launch_is_code_signals_only_and_never_a_pass)
        doc = self.assess(quiet, captured=self.facts_for(quiet, rewritten=()))
        self.assertEqual((doc["row"], rows(doc), doc["clean"]), ("F9", ["F9"], True))
        # the classifier on its own: the key is required, and only the pair (warn, predicate) excuses a difference
        base = self.clean_facts()
        self.assertEqual(self.held(base, {"lists_differ": True, "lists_excused": True})[0], "F7", "no warn")
        self.assertEqual(self.held(base, {"lists_differ": True, "lists_excused": False})[0], "F7")
        self.assertEqual(self.held(base, {"lists_differ": True, "lists_excused": True, "orig__warn": {"LISTS_CHANGED_SINCE_LAUNCH"}}), ["F9"], "the warn and the predicate")
        self.assertEqual(self.held(base, {"lists_differ": True, "lists_excused": False, "orig__warn": {"LISTS_CHANGED_SINCE_LAUNCH"}})[0], "F7")
        self.assertEqual(self.held(base, {"lists_differ": False, "lists_excused": False}), ["F9"])
        self.assertEqual(base["lists_differ"], False)
        with self.assertRaises(KeyError):
            modops.tf_assess_classify({k: v for k, v in base.items() if k != "lists_differ"})

    def test_a_seeded_ini_in_its_measured_post_launch_state_is_no_trial_change_and_every_other_state_is(self):
        st, ini, custom = self.st, self.st.profile / "Skyrim.ini", self.st.profile / "SkyrimCustom.ini"
        seed = ini.read_bytes()
        self.assertTrue(seed.endswith(b"\r\n") and custom.read_bytes() == b"")
        problem = lambda **kw: modops.seed_ini_launch_problem(st.receipt, st.report["audit"], st.profile, **kw)
        self.assertIsNone(problem())
        self.assertIsNone(problem(after_launch=True))
        with self.changed(ini, seed + modops.MO2_SKYRIM_INI_APPEND):
            self.assertEqual(problem(), "SKYRIM_INI_CHANGED", "without the keyword the pre-launch gate stays exact")
            self.assertIsNone(problem(after_launch=True))
            self.assertIsNone(self.assess(self.make())["facts"]["seed_ini"], "the automated assessor's post-launch call passes it")
        with self.changed(custom, modops.MO2_SKYRIM_CUSTOM_INI):
            self.assertEqual(problem(), "SKYRIM_CUSTOM_INI_CHANGED")
            self.assertIsNone(problem(after_launch=True))
        suffix = modops.MO2_SKYRIM_INI_APPEND
        for label, data in (("the suffix with LF only", seed + suffix.replace(b"\r\n", b"\n")), ("the suffix twice", seed + suffix * 2), ("another key", seed + b"[Launcher]\r\nbX=1\r\n"),
                            ("a different 36-byte suffix", seed + suffix.replace(b"=1", b"=0")), ("the suffix without its CRLF", seed + suffix[:-2]), ("a text before the suffix", seed + b"x" + suffix),
                            ("a changed seed", seed.replace(b"ENGLISH", b"FRENCH") + suffix), ("only the suffix", suffix)):
            with self.subTest(label), self.changed(ini, data):
                self.assertEqual(problem(after_launch=True), "SKYRIM_INI_CHANGED")
                self.assertEqual(self.assess(self.make())["row"], "F7b")
        for label, data in (("one byte different", modops.MO2_SKYRIM_CUSTOM_INI.replace(b"=1", b"=0")), ("LF only", modops.MO2_SKYRIM_CUSTOM_INI.replace(b"\r\n", b"\n")),
                            ("another key appended", modops.MO2_SKYRIM_CUSTOM_INI + b"x=1\r\n"), ("the Skyrim.ini suffix", suffix)):
            with self.subTest("custom: " + label), self.changed(custom, data):
                self.assertEqual(problem(after_launch=True), "SKYRIM_CUSTOM_INI_CHANGED")
        # a seed that is not CRLF-terminated, and a custom seed that is not empty, never reach the measured states (the receipt's seeds are what the states are measured against)
        for name, token, seeded, live in (("Skyrim.ini", "SKYRIM_INI", seed[:-2], seed[:-2] + suffix), ("SkyrimCustom.ini", "SKYRIM_CUSTOM_INI", b"; seed\r\n", modops.MO2_SKYRIM_CUSTOM_INI)):
            receipt = copy.deepcopy(st.receipt)
            row = next(r for r in receipt["profile"]["ini_files"] if r["name"] == name)
            row.update(bytes=len(seeded), sha256=sha(seeded))
            with self.subTest("receipt: " + name), self.changed(st.profile / name, live):
                self.assertEqual(modops.seed_ini_launch_problem(receipt, st.report["audit"], st.profile, after_launch=True), token + "_CHANGED")
        empty_seed = copy.deepcopy(st.receipt)  # an empty Skyrim.ini seed is a CRLF-terminated seed: seed + suffix is the measured state
        row = next(r for r in empty_seed["profile"]["ini_files"] if r["name"] == "Skyrim.ini")
        row.update(bytes=0, sha256=sha(b""))
        with self.changed(ini, suffix):
            self.assertIsNone(modops.seed_ini_launch_problem(empty_seed, st.report["audit"], st.profile, after_launch=True))

    def test_the_captured_forms_on_a_started_and_on_a_not_started_result(self):
        refusal = lambda: self.make({"startup_refusal": "OWNER_PROCESS_RUNNING", "pid": DROP, "creation_filetime": DROP, "game_lineage": DROP, "verdict": DROP}, verdict="absent")
        a = "a" * 64
        wrong = [{"trial_rewrite": [entry("archives.txt", "LIST_REWRITE", a, "b" * 64, "{name}")], "trial_lists": {**NO_LISTS, "archives.txt": [a, "b" * 64]}},
                 {"trial_rewrite": [entry("saves/x.ess", "SEED_INI_APPEND", a, "b" * 64, "{name}")]}]
        for label, make in (("a started result", self.make), ("a not-started result", refusal)):
            with self.subTest(label):
                for captured in wrong:  # the leaf split and every leaf-per-rule check: the structural step
                    self.refused("CAPTURED_INVALID", self.assess, make(), captured=captured)
                self.refused("CAPTURED_INVALID", self.assess, make(), captured={"trial_rewrite": [dict(entry("settings.ini", "CONTENT_EQUAL", a, a, "{name}"), path="profile:/settings.ini")]})
                self.refused("CAPTURED_INVALID", self.assess, make(), captured={"trial_rewrite": [dict(entry("settings.ini", "CONTENT_EQUAL", a, a, "{name}"), path="profile:{name}/")]})
                self.refused("CAPTURED_INVALID", self.assess, make(), captured={"trial_rewrite": [dict(entry("settings.ini", "CONTENT_EQUAL", a, a), path="settings.ini")]})
        self.refused("CAPTURED_INVALID", self.assess, self.make(), captured={"trial_rewrite": [entry("settings.ini", "CONTENT_EQUAL", a, a, "OtherProfile")]})  # the profile-dependent step, after the binding
        doc = self.assess(refusal(), captured={"trial_rewrite": [entry("settings.ini", "CONTENT_EQUAL", a, a, "OtherProfile")]})
        self.assertEqual(doc["row"], "F11", "a not-started result returns before the binding: the profile-dependent step is for started results")
        doc = self.assess(self.make(), captured={"trial_changes": ["profile:OtherProfile/modlist.txt"]})  # a foreign profile's change is not refused: it is F7b
        self.assertEqual(doc["row"], "F7b")
        # the trial profile folder removed after the launch: its own row is valid, and the run holds F7 (the lists) and F7b, not CAPTURED_INVALID
        launch = self.make(orig_extra=[("LISTS_CHANGED_SINCE_LAUNCH", "warn")])
        recorded = launch.result["profile_lists_sha256"]
        gone = {"trial_changes": ["profile:{name}", *(f"profile:{{name}}/{leaf}" for leaf in sorted(recorded))], "trial_rewrite": [],
                "trial_lists": {leaf: [recorded.get(leaf), None] for leaf in LISTS}}
        doc = self.assess(launch, captured=gone)
        self.assertEqual((doc["row"], [m["row"] for m in doc["matched"]]), ("F7", ["F7", "F7b"]))

    def test_every_exempted_rewrite_stays_visible_in_the_document_of_a_started_and_of_a_not_started_result(self):
        a = "a" * 64
        captured = {"crash_dumps": ["crashDumps/a.dmp"], "trial_changes": ["profile:{name}/notes.txt"],
                    "trial_rewrite": [entry("settings.ini", "CONTENT_EQUAL", a, a, "{name}"), entry("zzz.txt", "CONTENT_EQUAL", "b" * 64, "b" * 64, "{name}")]}
        want_paths = ["crashDumps/a.dmp", f"profile:{self.st.name}/notes.txt", f"profile:{self.st.name}/settings.ini", f"profile:{self.st.name}/zzz.txt"]
        want_facts = [dict(e, path=e["path"].replace("{name}", self.st.name)) for e in captured["trial_rewrite"]]
        refusal = self.make({"startup_refusal": "OWNER_PROCESS_RUNNING", "pid": DROP, "creation_filetime": DROP, "game_lineage": DROP, "verdict": DROP}, verdict="absent")
        for label, launch, row in (("started", self.make(), "F2"), ("not started", refusal, "F11")):
            with self.subTest(label):
                doc = self.assess(launch, captured=captured)
                self.assertEqual(doc["row"], row)
                self.assertEqual(doc["paths"], want_paths, "the crash dumps, then trial_changes, then the trial_rewrite paths")
                self.assertEqual(doc["facts"]["trial_rewrite"], want_facts)
        many = {"trial_rewrite": [entry(f"f{n:03d}.txt", "CONTENT_EQUAL", a, a, "{name}") for n in range(300)]}
        self.assertEqual(len(self.assess(self.make(), captured=many)["paths"]), 256)

    def test_an_unchanged_log_gives_no_instance_line_and_the_assessment_holds_f0(self):
        root = self.root / "log-instance"
        (root / "logs").mkdir(parents=True)
        raw = ("[2026-10-12 10:41:21.330 I] starting Mod Organizer version 2.5.2 revision 9c130cbf in " + DRIVE + "/ModOpsTest/MO2-Dedicated, usvfs: 0.5.6.1\r\n").encode("ascii")
        (root / "logs" / "mo_interface.log").write_bytes(raw)
        manifest = {"files": [{"path": "logs/mo_interface.log", "bytes": len(raw), "sha256": sha(raw), "offset": 0, "mtime_ns": 1}]}
        line = ap.instance_line(root, manifest)
        self.assertIsNone(line, "the snapshot's own log")
        self.assertEqual(self.assess(self.make(), captured={"instance_line": line})["row"], "F0")
        self.assertEqual(ap.instance_line(root, {"files": []}), DRIVE + "/ModOpsTest/MO2-Dedicated")

    def test_the_legacy_forms_of_the_pre_audit_and_the_identity_reader_are_unchanged(self):
        st = self.st
        launch = self.make()
        errors, again = [], []
        blobs = {p.name: p.read_bytes() for p in launch.dir.iterdir()}
        legacy = modops.tf_identity(modops._TfRun(), launch.dir, launch.result, launch.binding, errors)
        self.assertEqual((legacy, errors), (modops.tf_identity(modops._TfRun(), launch.dir, launch.result, launch.binding, again, blobs=blobs), again))
        self.assertEqual(sorted(legacy), ["game_process", "mo2_process", "recorded_only"])
        (launch.dir / "launch-identity.json.game.json").unlink()
        modops.tf_identity(modops._TfRun(), launch.dir, launch.result, launch.binding, errors)
        self.assertEqual([e["code"] for e in errors], ["GAME_IDENTITY_MISSING"])  # a missing file stays a consumer finding when the folder is read
        # a PASS audit with the legacy argv and exit 0 is accepted exactly as before, with exactly the legacy summary keys
        report = copy.deepcopy(st.report)
        report.update(status="PASS", findings=[], human_actions=[])
        report["audit"]["result"] = "PASS"
        folder = self.root / "legacy"
        folder.mkdir()
        (folder / "trial-preaudit.json").write_bytes(compact(report))
        rows = launch.binding
        argv = ["-B", rows["toolkit"]["tools/modops.py"]["path"], "--mo2", str(st.mo2), "--report", str(folder / "trial-preaudit.json"), "audit-new-trial", "--target-mo2", str(st.mo2),
                "--receipt", str(st.receipt_path)]
        native = {"executable": "python", "argv": argv, "timeout_seconds": 900, "native_result": {"Reason": "PASS", "ExitCode": 0, "RootProcessExited": True, "ProcessTreeClean": True}}
        (folder / "trial-preaudit.native.json").write_bytes(compact(native))
        binding = dict(rows, audit_report={"path": str(folder / "trial-preaudit.json"), "bytes": len(compact(report)), "sha256": sha(compact(report))},
                       native_record={"path": str(folder / "trial-preaudit.native.json"), "sha256": sha(compact(native))})
        lists, summary = modops.tf_preaudit(modops._TfRun(), binding, folder, st.receipt)
        self.assertEqual(sorted(summary), ["attempt", "audit_result", "journal", "stage_status", "trial"])
        self.assertEqual((summary["stage_status"], summary["audit_result"]), ("PASS", "PASS"))
        self.assertEqual(lists, {k.lower(): v for k, v in st.report["audit"]["profile"]["sha256"].items()})
        for label, edit in (("exit 3", lambda n: n["native_result"].update(Reason="NONZERO_EXIT", ExitCode=3)), ("the automated timeout", lambda n: n.update(timeout_seconds=600)),
                            ("the automated argv", lambda n: n["argv"].extend(["--record-overrides", "--container-layer"]))):
            with self.subTest(label):
                other = copy.deepcopy(native)
                edit(other)
                (folder / "trial-preaudit.native.json").write_bytes(compact(other))
                self.refused("NATIVE_INVALID", modops.tf_preaudit, modops._TfRun(), dict(binding, native_record={
                    "path": str(folder / "trial-preaudit.native.json"), "sha256": sha(compact(other))}), folder, st.receipt)

    def test_nothing_is_read_where_the_launch_may_have_written_or_the_owner_keeps(self):
        launch = self.make()
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, launch_dir=self.st.mo2)
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, launch_dir=self.mo2)
        folder = self.baseline.parent
        inside_real = self.mo2 / "baseline-copy.json"
        inside_real.write_bytes(self.baseline.read_bytes())
        self.refused("INPUT_IN_PROTECTED", self.assess, launch, formal_baseline=inside_real)
        beside = launch.dir.parent / "baseline-beside.json"  # a baseline whose folder holds the launch folder
        beside.write_bytes(self.baseline.read_bytes())
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, formal_baseline=beside)
        rooted = folder / "ROOTED.json"  # a baseline with a root that holds the launch folder
        rooted.write_bytes(compact({"roots": [str(launch.dir.parent).lower()], "count": 0, "files": []}))
        self.refused("LAUNCH_IN_PROTECTED", self.assess, launch, formal_baseline=rooted)
        saves = self.make(where="documents/My Games/Skyrim Special Edition/launch")  # the game's own saves and settings folder
        self.refused("LAUNCH_IN_PROTECTED", self.assess, saves)

    def test_only_a_canonical_automated_policy_trial_receipt_passes_every_check(self):
        launch = self.make()
        with mock.patch.object(modops, "plan_json_bytes", return_value=b"{}"):
            self.refused("RECEIPT_INVALID", self.assess, launch)
        real_json = modops.tf_json
        for label, edit in (("a review kind", lambda d: d["review"].update(kind="owner")), ("a review that is not trial-only", lambda d: d["review"].update(trial_only=False)),
                            ("a review that is no object", lambda d: d.update(review=None)),
                            ("an owner-reviewed catalogue", lambda d: d["catalogue"].update(qualification="owner-reviewed"))):
            def forged(run, raw, what, bom=False, edit=edit):
                doc = real_json(run, raw, what, bom)
                if what == "the install receipt":
                    edit(doc)
                return doc
            with self.subTest(label), mock.patch.object(modops, "tf_json", forged), mock.patch.object(modops, "audit_receipt_problem", return_value=None), \
                    mock.patch.object(modops, "plan_json_bytes", side_effect=lambda doc: self.st.receipt_path.read_bytes()):
                self.refused("RECEIPT_INVALID", self.assess, launch)
        with mock.patch.object(modops, "audit_receipt_problem", return_value="is rejected by the validator"):
            self.refused("RECEIPT_INVALID", self.assess, launch)
        with mock.patch.object(modops, "audit_receipt_problem", wraps=modops.audit_receipt_problem) as spy:
            self.assess(launch)
        self.assertIs(spy.call_args.kwargs["allow_automated"], True)
        receipt = copy.deepcopy(self.st.receipt)
        receipt["profile"].pop("ini_files")
        info = {"inputs": json.loads(Path(launch.binding["automated_inputs"]["path"]).read_bytes()), "profile_dir": self.st.profile}
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), launch.binding, launch.dir, receipt, automated=info)

    def test_a_file_that_changes_while_the_assessment_runs_refuses(self):
        launch = self.make()
        judge = modops.judge_launch

        def racing(*args, **kwargs):
            (launch.dir / "skse64.log").write_bytes(b"changed while judging")
            return judge(*args, **kwargs)
        with mock.patch.object(modops, "judge_launch", racing):
            self.refused("INPUT_CHANGED", self.assess, launch)

    def test_every_byte_comes_from_the_pinned_reads_and_the_deadline_is_checked_last(self):
        launch = self.make()
        with mock.patch.object(modops, "tf_maybe_read", side_effect=AssertionError("an unpinned read")):
            self.assertEqual(self.assess(launch)["row"], "F9")
        state = {"rechecked": False}
        recheck, tick = modops.tf_recheck, modops._TfRun.tick

        def seen(run):
            recheck(run)
            state["rechecked"] = True

        def checked(run):
            if state["rechecked"]:
                modops.tf_fail("DEADLINE", "after the last read")
            return tick(run)
        with mock.patch.object(modops, "tf_recheck", seen), mock.patch.object(modops._TfRun, "tick", checked):
            self.refused("DEADLINE", self.assess, launch)

    # ------------------------------------------------------------------------------------------------------------ R2 repair: one test per finding of the Opus review
    def test_L0F0_L3F0_a_foreign_only_remaining_process_defers_on_the_producers_real_vision(self):
        foreign = {"remaining": ["ModOrganizer:8"], "remaining_foreign": ["ModOrganizer:8"]}
        launch = self.make(foreign)
        self.assertEqual(launch.result["vision"], "LIFECYCLE_INCOMPLETE")  # what Invoke-QaLaunch.ps1 writes when a process remains
        doc = self.assess(launch)
        self.assertEqual((doc["row"], doc["terminal"], doc["code"], doc["clean"], doc["exit"]), ("F6", "DEFER", "RUNTIME_OWNER_INTERFERED", True, 4))
        self.assertEqual(doc["facts"]["errors"], {"original": ["PROCESSES_REMAINING", "VISION_UNAVAILABLE"], "reassessed": ["PROCESSES_REMAINING", "VISION_UNAVAILABLE"]})
        self.assertEqual(self.assess(self.make({**foreign, "owner_input_at_s": 4}))["row"], "F6")
        for label, extra, row in (("an owned process", {"remaining_owned": ["SkyrimSE:1"]}, "F5"), ("an unknown one", {"remaining_unknown": ["x:1"]}, "F4"),
                                  ("a foreign superset", {"remaining_foreign": ["ModOrganizer:8", "x:5"]}, "F10"), ("a lifecycle error", {"lifecycle_errors": ["cleanup: x"]}, "F10")):
            with self.subTest(label):
                self.assertEqual(self.assess(self.make({**foreign, **extra}))["row"], row)
        # the relaxation is F6's alone: F9 never accepts the producer's vision, with or without a remaining process, and neither does F6 without a proven foreign-only set
        base = self.clean_facts()
        for edits, rows in (({"result__vision": "LIFECYCLE_INCOMPLETE"}, ["F11"]), ({"result__vision": "LIFECYCLE_INCOMPLETE", "result__owner_input_at_s": 3}, ["F11"]),
                            ({"result__vision": "LIFECYCLE_INCOMPLETE", "result__remaining": ["a:1"], "result__remaining_foreign": ["a:1", "b:2"]}, ["F11"]),
                            ({"result__vision": "LIFECYCLE_INCOMPLETE", "result__remaining": ["a:1"], "result__remaining_foreign": ["a:1"]}, ["F6"])):
            with self.subTest(edits=edits):
                self.assertEqual(self.held(base, edits), rows)

    def test_L0F0_L3F0_a_vision_the_producer_cannot_write_refuses(self):
        remaining = {"remaining": ["SkyrimSE:9"], "remaining_foreign": ["SkyrimSE:9"]}
        for label, result in (("a remaining process on the vision of a clean run", {**remaining, "vision": "UNAVAILABLE"}),
                              ("the vision of a failed run without any failure", {"vision": "LIFECYCLE_INCOMPLETE"}),
                              ("a lifecycle error on the vision of a clean run", {"lifecycle_errors": ["cleanup: x"], "vision": "UNAVAILABLE"}),
                              ("a vision value of the legacy launch", {"vision": "NO_FRAMES"})):
            with self.subTest(label):
                self.refused("RESULT_INVALID", self.assess, self.make({"owner_input_at_s": 5, **result}))
        # the verdict step comes after the vision line: its errors do not change the vision, and the result is the incomplete verdict F8, not a refusal
        late = self.assess(self.make({"lifecycle_errors": ["verdict: native verdict did not finish cleanly: DEADLINE_EXCEEDED"], "verdict": "INVALID"}, verdict="absent"))
        self.assertEqual((late["row"], late["facts"]["original"]), ("F8", None))
        publication = self.assess(self.make({"lifecycle_errors": ["verdict publication: x"], "verdict": "INVALID"}, verdict="absent"))
        self.assertEqual(publication["row"], "F8")

    def test_L0F0_R3_R4_one_last_verdict_error_beside_the_verdict_invalid_is_the_only_producer_shape(self):
        """R4: the producer writes AT MOST ONE verdict-prefixed lifecycle error (Invoke-QaLaunch.ps1:926-931), the last entry, and only with the verdict INVALID.
        Any other list with a verdict-prefixed entry is evidence the producer cannot write: RESULT_INVALID, whatever the vision says."""
        late = "verdict: native verdict did not finish cleanly: DEADLINE_EXCEEDED"
        other = "verdict publication: the verdict file could not be published"
        for label, errors in (("one", [late]), ("a publication error alone", [other]), ("after an early error", ["cleanup: x", late])):
            with self.subTest("accepted: " + label):  # the vision is set before the verdict step: UNAVAILABLE only when nothing came before it
                doc = self.assess(self.make({"lifecycle_errors": errors, "verdict": "INVALID"}, verdict="absent"))
                self.assertEqual(doc["row"], "F8")
        for label, result in (("a FAIL verdict", {}), ("a NEEDS_HUMAN verdict", {"verdict": "NEEDS_HUMAN"}), ("no verdict", {"verdict": DROP}), ("a DEFER verdict", {"verdict": "DEFER"})):
            for vision in ("UNAVAILABLE", "LIFECYCLE_INCOMPLETE"):
                with self.subTest(f"refused: the one last verdict error beside {label}, vision {vision}"):
                    self.refused("RESULT_INVALID", self.assess, self.make({"lifecycle_errors": [late], "vision": vision, **result}))
        for label, errors in (("two verdict entries", [late, other]), ("two verdict entries around an early error", [late, "cleanup: x", other]), ("a verdict entry that is not last", [late, "cleanup: x"]),
                              ("a verdict entry that is not last, a second one after an early error", ["cleanup: y", late, "cleanup: x", other]), ("two entries of the same kind", [late, late])):
            for vision in ("UNAVAILABLE", "LIFECYCLE_INCOMPLETE"):
                for verdict_label, result, kwargs in (("INVALID", {"verdict": "INVALID"}, {"verdict": "absent"}), ("a FAIL verdict", {}, {})):
                    with self.subTest(f"refused: {label}, vision {vision}, beside {verdict_label}"):
                        self.refused("RESULT_INVALID", self.assess, self.make({"lifecycle_errors": errors, "vision": vision, **result}, **kwargs))

    def test_L0F1_L3F1_the_f6_trigger_is_the_plans_literal_one(self):
        foreign = {"remaining": ["SkyrimSE:9"], "remaining_foreign": ["SkyrimSE:9"]}
        for label, result, row in (("owner input", {"owner_input_at_s": 3}, "F6"), ("a foreign-only remaining set", foreign, "F6"),
                                   ("a foreign tool the game's remaining list never shows", {"remaining_foreign": ["xedit:5"]}, "F9"),
                                   ("such a tool and a foreign-only remaining set that is not equal to it", {**foreign, "remaining_foreign": ["SkyrimSE:9", "xedit:5"]}, "F10")):
            with self.subTest(label):
                self.assertEqual(self.assess(self.make(result))["row"], row)
        base = self.clean_facts()
        self.assertEqual(self.held(base, {"result__remaining_foreign": ["x:5"]}), ["F9"])
        self.assertEqual(self.held(base, {"result__remaining_foreign": ["x:5"], "result__owner_input_at_s": 1}), ["F6", "F9"])

    def test_L2F0_a_game_process_without_a_creation_time_refuses(self):
        self.refused("RESULT_INVALID", self.assess, self.make({"creation_filetime": DROP}))
        self.refused("RESULT_INVALID", self.assess, self.make({"creation_filetime": DROP, "owner_input_at_s": 5}))

    def test_L2F0_L1F0_a_preaudit_report_without_status_or_result_refuses_as_a_modops_error(self):
        for label, edit in (("no status", lambda r: r.pop("status")), ("no nested result", lambda r: r["audit"].pop("result")),
                            ("no status and no result", lambda r: (r.pop("status"), r["audit"].pop("result")))):
            with self.subTest(label):
                self.refused("PREAUDIT_INVALID", self.assess, self.make(report_edit=edit))
        launch = self.make(report_edit=lambda r: r.pop("status"))
        info = {"inputs": json.loads(Path(launch.binding["automated_inputs"]["path"]).read_bytes()), "profile_dir": self.st.profile}
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), launch.binding, launch.dir, self.st.receipt, automated=info)

    def test_L4F0_an_instance_line_that_normalizes_to_the_root_is_not_a_proven_root(self):
        root = str(self.st.mo2)
        for line in ("x\\..\\" + root, ".\\" + root, ".\\x\\..\\" + root):
            with self.subTest(line=line):
                self.assertEqual(modops.tf_key(line), modops.tf_key(root))  # normpath makes them equal, so only the record-path shape check stops them
                doc = self.assess(self.make(), captured={"instance_line": line})
                self.assertEqual((doc["row"], doc["code"], doc["alarm"]), ("F0", "RUNTIME_INSTANCE_UNPROVEN", True))
        self.assertEqual(self.assess(self.make(), captured={"instance_line": root})["row"], "F9")

    def test_L1F1_no_info_finding_is_allowed(self):
        self.assertEqual(modops.JUDGE_INFO_ALLOWED, frozenset())
        doc = self.assess(self.make(orig_extra=[("KNOWN_REJECTED", "info")]))
        self.assertEqual((doc["row"], doc["code"], doc["clean"]), ("F11", "RUNTIME_OUTCOME_UNLISTED", False))
        self.assertEqual(self.held(self.clean_facts(), {"orig__info": {"KNOWN_REJECTED"}, "re__info": {"KNOWN_REJECTED"}}), ["F11"])

    def legacy_case(self, name, *, admission):
        """A PASS audit, its native record (exit 0, 900 s, the legacy argv) and a v1-style binding in a private folder; with admission, the admission-bound form."""
        st = self.st
        launch = self.make()
        folder = self.root / name
        folder.mkdir()
        report = copy.deepcopy(st.report)
        report.update(status="PASS", findings=[], human_actions=[])
        report["audit"]["result"] = "PASS"
        argv = ["-B", launch.binding["toolkit"]["tools/modops.py"]["path"], "--mo2", str(st.mo2), "--report", str(folder / "trial-preaudit.json"), "audit-new-trial",
                "--target-mo2", str(st.mo2), "--receipt", str(st.receipt_path)]
        adm = None
        if admission:
            (folder / "admission.json").write_bytes(compact({"admission": "reviewed"}))
            adm = self.row(folder / "admission.json")
            report["inputs"][adm["path"]] = adm["sha256"]
            report["audit"]["generated_loose_intent"] = {"admission_sha256": adm["sha256"], "review_assertions_authenticated": False, "runtime_ready": False, "accepted": False}
            argv += ["--admission", adm["path"]]
        native = {"executable": "python", "argv": argv, "timeout_seconds": 900, "native_result": {"Reason": "PASS", "ExitCode": 0, "RootProcessExited": True, "ProcessTreeClean": True}}
        (folder / "trial-preaudit.json").write_bytes(compact(report))
        (folder / "trial-preaudit.native.json").write_bytes(compact(native))
        binding = dict(launch.binding, admission=adm, audit_report=self.row(folder / "trial-preaudit.json"),
                       native_record={"path": str(folder / "trial-preaudit.native.json"), "sha256": sha((folder / "trial-preaudit.native.json").read_bytes())})
        return folder, binding, native

    def test_L1F2_the_pre_audit_models_no_admission(self):
        """P-L0F0 (MIN-2b): -TrialAdmission is gone, so tf_preaudit binds no admission. The plain form passes and its summary has no admission field; a report that claims an
        admission intent and an argv that carries --admission are refused, alone and together, whatever the launch binding says."""
        plain, plain_binding, plain_native = self.legacy_case("legacy-plain", admission=False)
        lists, summary = modops.tf_preaudit(modops._TfRun(), plain_binding, plain, self.st.receipt)
        self.assertEqual(sorted(summary), ["attempt", "audit_result", "journal", "stage_status", "trial"])
        self.assertEqual(lists, {k.lower(): v for k, v in self.st.report["audit"]["profile"]["sha256"].items()})
        both, both_binding, _ = self.legacy_case("legacy-admission", admission=True)  # intent, --admission and an admission row in the binding
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), both_binding, both, self.st.receipt)
        report = json.loads((plain / "trial-preaudit.json").read_bytes())  # the intent alone, in an otherwise plain report
        report["audit"]["generated_loose_intent"] = {"admission_sha256": "a" * 64, "review_assertions_authenticated": False, "runtime_ready": False, "accepted": False}
        (plain / "trial-preaudit.json").write_bytes(compact(report))
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), dict(plain_binding, audit_report=self.row(plain / "trial-preaudit.json")), plain, self.st.receipt)
        alone, alone_binding, alone_native = self.legacy_case("legacy-argv", admission=False)  # --admission alone, in the argv of the plain form
        other = copy.deepcopy(alone_native)
        other["argv"] += ["--admission", str(alone / "admission.json")]
        (alone / "trial-preaudit.native.json").write_bytes(compact(other))
        self.refused("NATIVE_INVALID", modops.tf_preaudit, modops._TfRun(), dict(alone_binding, native_record={
            "path": str(alone / "trial-preaudit.native.json"), "sha256": sha(compact(other))}), alone, self.st.receipt)

    def test_L2F1_the_preaudit_report_and_native_record_are_the_manifest_pinned_bytes(self):
        for name in ("trial-preaudit.json", "trial-preaudit.native.json"):
            with self.subTest(name):
                launch = self.make(drift=(name,))  # the binding names the pinned bytes and one space; the manifest pins the bytes
                with self.swapped((name,)):  # and the folder's file is replaced by what the binding names just before the pre-audit reader opens it
                    self.refused("BINDING_MISMATCH", self.assess, launch)
        launch = self.make(drift=("trial-preaudit.json",))  # without the swap the pre-audit reader refuses the bytes as well
        self.refused("BINDING_MISMATCH", self.assess, launch)
        self.assertEqual(self.assess(self.make())["row"], "F9")

    def test_L2F1_R3_a_blocked_audit_is_refused_by_tf_preaudit_itself(self):
        blocked = lambda r: (r["findings"].append({"code": "AUDIT_OVERWRITE_ACTIVE", "severity": "warn", "subject": "s", "detail": "d", "rule": None}),
                             r["human_actions"].append({"code": "AUDIT_OVERWRITE_ACTIVE", "text": "t"}))
        launch = self.make(report_edit=blocked, binding_edit=lambda b: b["preaudit"].update(verdict="BLOCKED"), inputs_edit=lambda i: i["audit"].update(verdict="BLOCKED"))
        inputs = json.loads(Path(launch.binding["automated_inputs"]["path"]).read_bytes())
        self.assertEqual((launch.binding["preaudit"]["verdict"], inputs["audit"]["verdict"]), ("BLOCKED", "BLOCKED"))  # the binding and the pinned inputs agree on BLOCKED
        self.assertEqual(modops.audit_launch_gate(json.loads((launch.dir / "trial-preaudit.json").read_bytes()), 3)[0], "BLOCKED")
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), launch.binding, launch.dir, self.st.receipt, automated={"inputs": inputs, "profile_dir": self.st.profile})
        self.refused("BINDING_INVALID", self.assess, launch)  # the assessor stops the same binding earlier, in tf_binding_v2

    def test_L2F2_the_early_branch_keeps_the_formal_safety_facts(self):
        started = self.make({"pid": DROP, "creation_filetime": DROP, "game_lineage": DROP})
        self.assertEqual(self.assess(started)["row"], "F11")
        for label, result, row, safety, alarm in (
                ("new files in a formal root", {"formal_root_new_files": [DRIVE + "\\formal\\new.ess"]}, "F1", ["FORMAL_SAVE_CHANGED"], True),
                ("a changed formal check after the launch", {"formal_saves_after": {"pass": False, "count": 1, "added": [], "removed": [], "changed": ["a.ess"]}}, "F1",
                 ["FORMAL_SAVE_CHANGED"], True),
                ("no formal check after the launch", {"formal_saves_after": DROP}, "F1b", ["FORMAL_SAVE_PROTECTION_FAILED"], False),
                ("an unverified reason", {"formal_saves_after": DROP, "formal_unverified_reason": "DEADLINE"}, "F1b", ["FORMAL_SAVE_PROTECTION_FAILED"], False),
                ("both", {"formal_root_new_files": [DRIVE + "\\formal\\new.ess"], "formal_saves_after": DROP}, "F1", ["FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED"], True)):
            with self.subTest(label):
                doc = self.assess(self.make({"pid": DROP, "creation_filetime": DROP, "game_lineage": DROP, **result}))
                self.assertEqual((doc["row"], doc["safety"], doc["alarm"], doc["matched"][-1]["row"]), (row, safety, alarm, "F11"))
        early = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": self.st.name,
                 "started": "2026-10-10T00:00:00Z", "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False,
                 "formal_saves_before": {"pass": True, "count": 1}, "not_started": "OWNER_ACTIVE", "owner_idle_s": 1.5, "finished": "2026-10-10T00:00:01Z"}
        plain = self.assess(self.rewrite(self.make(), early))  # a result that never started has no formal check after the launch to miss
        self.assertEqual((plain["row"], plain["safety"], plain["alarm"], [m["row"] for m in plain["matched"]]), ("F11", [], False, ["F11"]))
        failed = self.assess(self.rewrite(self.make(), {**early, "not_started": "FORMAL_PRECHECK_FAILED", "formal_saves_before": {"pass": False, "count": 1}}))
        self.assertEqual((failed["row"], failed["safety"], failed["alarm"]), ("F1", ["FORMAL_SAVE_CHANGED"], True))

    def test_the_purity_is_pinned_L4F1_over_pathlib_os_open_the_whole_tree_and_hash_seeds(self):
        mixes = {("F9",): "F9", ("F6",): "F6", ("F2",): "F2", ("F11",): "F11", ("F7b", "F3"): "F3", ("F1", "F0"): "F1"}
        runs = []
        for rows, row in mixes.items():
            spec = merged(*(RECIPES[r] for r in rows))
            runs.append((rows, row, self.make(spec["result"], orig_extra=spec["orig_extra"]), spec["captured"]))

        def tree():
            return {str(p): (p.stat().st_size, sha(p.read_bytes())) for base in (self.root, self.st.root) for p in base.rglob("*") if p.is_file()}
        before = tree()
        with no_writes():
            for rows, row, launch, captured in runs:
                with self.subTest(rows=rows):
                    first, second = self.assess(launch, captured=captured), self.assess(launch, captured=captured)
                    self.assertEqual((first["row"], first), (row, second))
                    self.assertEqual(json.dumps(first), json.dumps(second))
        self.assertEqual(tree(), before)  # the whole fixture, the class's real trial and the baseline included
        # the spy itself sees what it is meant to see
        for write in (lambda: (self.root / "x.txt").write_bytes(b"x"), lambda: (self.root / "x.txt").write_text("x"), lambda: os.close(os.open(self.root / "x.txt", os.O_WRONLY | os.O_CREAT)),
                      lambda: open(self.root / "x.txt", "w"), lambda: os.mkdir(self.root / "dir")):
            with no_writes(), self.assertRaises(AssertionError):
                write()
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name in ("x.txt", "dir")), [])
        # the same document under other hash seeds: no set order leaks into it (several codes, so an unsorted list would differ)
        extra = [("W_ONE", "warn"), ("I_TWO", "info"), ("H_THREE", "human"), ("W_FOUR", "warn"), ("E_FIVE", "info"), ("I_SIX", "info"), ("W_SEVEN", "warn"), ("I_EIGHT", "info"),
                 ("W_NINE", "warn")]
        launch = self.make(orig_extra=extra)
        args = {"launch_dir": str(launch.dir), "manifest": launch.manifest, "expect_sha": launch.sha, "formal_baseline": str(self.baseline), "target": str(self.st.mo2),
                "default_mo2": str(self.mo2), "game_data": str(self.game_data), "documents": str(self.root / "documents"),
                "captured": {"instance_line": str(self.st.mo2), "crash_dumps": [], "trial_changes": [], "trial_rewrite": [], "trial_lists": NO_LISTS}}
        outputs = [child.communicate(json.dumps(args), timeout=180) for child in self.seed_children]
        self.assertEqual([child.returncode for child in self.seed_children], [0, 0], [o[1][-400:] for o in outputs])
        in_process = self.assess(launch, captured={})
        self.assertEqual(len(in_process["codes"]), 10)
        self.assertEqual([json.loads(o[0]) for o in outputs], [in_process, in_process])
        self.assertEqual(outputs[0][0], outputs[1][0])
        self.assertEqual(json.dumps(in_process) + "\n", outputs[0][0])

    def test_the_document_is_bounded_for_the_runtime_outcome(self):
        doc = self.assess(self.make(), captured={"crash_dumps": [f"crashDumps/{n}.dmp" for n in range(256)], "trial_changes": [f"profile:{{name}}/{n}.txt" for n in range(300)]})
        self.assertEqual((doc["row"], len(doc["paths"])), ("F2", 256))
        self.assertLessEqual((len(doc["reasons"]), len(doc["codes"])), (64, 64))
        self.assertTrue(all(len(p) <= 1024 for p in doc["paths"]))

    # ------------------------------------------------------------------------------------------------------------ ASTRA-9, info census
    def test_the_seeded_ini_binding_in_the_pre_audit(self):
        st = self.st
        ini = st.profile / "Skyrim.ini"
        custom = st.profile / "SkyrimCustom.ini"
        clean = self.assess(self.make())
        self.assertIsNone(clean["facts"]["seed_ini"])
        with self.changed(ini, ini.read_bytes() + b"\r\n[Added]\r\n"):
            doc = self.assess(self.make())
            self.assertEqual((doc["row"], doc["code"], doc["facts"]["seed_ini"]), ("F7b", "RUNTIME_TRIAL_PROFILE_CHANGED", "SKYRIM_INI_CHANGED"))
        with self.changed(custom, b"; a byte in the empty SkyrimCustom.ini\r\n"):
            self.assertEqual(self.assess(self.make())["facts"]["seed_ini"], "SKYRIM_CUSTOM_INI_CHANGED")
        os.rename(ini, ini.with_name("Skyrim.ini.moved"))
        try:
            doc = self.assess(self.make())
            self.assertEqual((doc["row"], doc["facts"]["seed_ini"]), ("F7b", "SKYRIM_INI_MISSING"))
        finally:
            os.rename(ini.with_name("Skyrim.ini.moved"), ini)
        self.assertIsNone(self.assess(self.make())["facts"]["seed_ini"])
        launch = self.make()
        binding, run = launch.binding, modops._TfRun()
        receipt = copy.deepcopy(st.receipt)
        automated = {"inputs": json.loads(Path(binding["automated_inputs"]["path"]).read_bytes()), "profile_dir": st.profile}
        lists, summary = modops.tf_preaudit(run, binding, launch.dir, receipt, automated=automated)
        self.assertEqual((summary["launchable"], summary["seed_ini"], summary["stage_status"], sorted(lists)[:2]), ("LAUNCHABLE_INCOMPLETE", None, "NEEDS_HUMAN", ["loadorder.txt", "modlist.txt"]))
        receipt["profile"]["ini_files"] = []  # a receipt that seeded neither file
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), binding, launch.dir, receipt, automated=automated)
        self.assertEqual(modops.tf_preaudit(modops._TfRun(), binding, launch.dir, st.receipt, automated={**automated, "profile_dir": st.profile / "missing"})[1]["seed_ini"],
                         "PROFILE_NOT_PLAIN")  # an absent profile folder is a live finding (F7b), not a refusal of the evidence
        self.refused("PREAUDIT_INVALID", modops.tf_preaudit, modops._TfRun(), binding, launch.dir, st.receipt, automated=None)  # the legacy form refuses a NEEDS_HUMAN audit as before
        for status in ("SEEDED_CHANGED", "CREATED_AFTER_INSTALL", "SEEDED_MISSING"):
            with self.subTest(status=status):
                self.refused("PREAUDIT_INVALID", self.assess, self.make(report_edit=lambda r, s=status: r["audit"]["profile"]["ini_files"].update({"SkyrimCustom.ini": s})))

    def test_the_info_census_and_the_allowed_set(self):
        found = set()
        for function in (modops.judge_launch, modops.cmd_qa_verdict):
            for node in ast.walk(ast.parse(inspect.getsource(function).lstrip())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add" and len(node.args) >= 2:
                    code, severity = node.args[0], node.args[1]
                    if isinstance(code, ast.Constant) and isinstance(severity, ast.Constant) and severity.value == "info":
                        found.add(code.value)
        census = {"KNOWN_REJECTED", "STRAY_SAVE_FILE_MOVED", "PILOT_PASS", "FRAME_STATS", "PERF_NO_BASELINE", "AUTO_FRAMES_VALIDATED"}
        self.assertEqual(found, census)
        self.assertEqual(modops.JUDGE_INFO_ALLOWED, frozenset())
        for code in sorted(census):
            with self.subTest(code=code):
                doc = self.assess(self.make(orig_extra=[(code, "info")]))
                self.assertEqual(doc["row"], "F9" if code in modops.JUDGE_INFO_ALLOWED else "F11")
        for severity, row in (("warn", "F11"), ("error", "F10")):
            self.assertEqual(self.assess(self.make(orig_extra=[("KNOWN_REJECTED", severity)]))["row"], row)

    def test_the_original_verdict_is_the_one_the_real_cli_writes(self):
        launch = self.make()
        out = self.root / "cli-verdict.json"
        mo2 = self.st.mo2
        argv = ["--mo2", str(mo2), "qa-verdict", "--launch", str(launch.dir / "result.json"), "--profile", self.st.name, "--out", str(out)]
        with mock.patch.object(modops, "list_hashes", return_value=launch.result["profile_lists_sha256"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.run_cli(argv), 1)
        cli, mine = json.loads(out.read_bytes()), json.loads((launch.dir / "verdict.json").read_bytes())
        self.assertEqual([(f["code"], f["severity"]) for f in cli["findings"]], [(f["code"], f["severity"]) for f in mine["findings"]])
        self.assertEqual((cli["status"], cli["human_actions"], cli["pilots"]), (mine["status"], mine["human_actions"], mine["pilots"]))

    # ------------------------------------------------------------------------------------------------------------ FIX-RT-1: the game's process-start lineage (row F3)
    def a4_measured(self, launch):
        """Attempt 4's captured facts for `launch` with the modlist.txt MO2 did not rewrite: the other lists keep the measured rewrite, their before values the launch's recorded hashes."""
        recorded = launch.result["profile_lists_sha256"]
        lists = {"archives.txt": [None, None], "modlist.txt": [recorded["modlist.txt"]] * 2, "loadorder.txt": [recorded["loadorder.txt"], A4_REWRITE[4][3]],
                 "plugins.txt": [recorded["plugins.txt"], A4_REWRITE[6][3]]}
        facts = a4_captured(lists, [])
        for item in facts["trial_rewrite"]:
            leaf = item["path"].rsplit("/", 1)[1]
            if leaf in ("loadorder.txt", "plugins.txt"):
                item["before"] = recorded[leaf]
        return facts

    def test_attempt_4_read_f3_and_f7_and_reads_f6_then_f9_once_the_lineage_is_proven_and_the_lists_are_measured(self):
        warn = [("LISTS_CHANGED_SINCE_LAUNCH", "warn")]
        rows = lambda doc: [m["row"] for m in doc["matched"]]
        unmeasured = a4_captured(A4_LISTS, ["profile:{name}/modlist.txt"])
        # 1. as it ran: no parent recorded and an empty Steam list stays F3 (missing evidence is not success), beside F7 for the modlist.txt nobody measured
        launch = self.make({**A4_RESULT, "game_lineage": DROP}, orig_extra=warn)
        doc = self.assess(launch, captured=unmeasured)
        self.assertEqual((doc["row"], doc["terminal"], doc["code"], doc["exit"], rows(doc)), ("F3", "HARD_STOP", "RUNTIME_STEAM_IN_JOB", 1, ["F3", "F7"]))
        self.assertEqual(doc["facts"]["steam_in_job"], [])
        self.assertEqual(doc["facts"]["game_lineage"]["problem"], "result.json records no game_lineage")
        self.assertNotIn("game_parent", doc["facts"])
        # 2. the proven lineage alone clears F3 and leaves F7 for the modlist.txt that is in no measured rewrite
        launch = self.make(dict(A4_RESULT), orig_extra=warn)
        doc = self.assess(launch, captured=unmeasured)
        self.assertEqual((doc["row"], rows(doc), doc["clean"]), ("F7", ["F7"], False))
        self.assertEqual(doc["facts"]["game_lineage"]["problem"], None)
        # 3. the lineage proven and the lists measured (or untouched): the owner's input at 52 s is the one thing left, F6 and its DEFER, exit 4
        for label, captured in (("the measured rewrite of loadorder.txt and plugins.txt", self.a4_measured(launch)), ("no list changed at all", None)):
            with self.subTest(label):
                doc = self.assess(launch if captured else self.make(dict(A4_RESULT)), captured=captured or {"trial_rewrite": [e for e in a4_captured(NO_LISTS, [])["trial_rewrite"] if e["rule"] != "LIST_REWRITE"]})
                self.assertEqual((doc["row"], doc["terminal"], doc["code"], doc["exit"], rows(doc), doc["clean"]), ("F6", "DEFER", "RUNTIME_OWNER_INTERFERED", 4, ["F6", "F9"], True))
        # 4. without the owner's input the same evidence is F9 alone: the missing vision verdict is the one error, exit 3, never a PASS
        quiet = {k: v for k, v in A4_RESULT.items() if k != "owner_input_at_s"}
        launch = self.make(quiet, orig_extra=warn)
        doc = self.assess(launch, captured=self.a4_measured(launch))
        self.assertEqual((doc["row"], doc["terminal"], doc["code"], doc["exit"], rows(doc), doc["clean"]), ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3, ["F9"], True))
        self.assertEqual(doc["facts"]["errors"], {"original": ["VISION_UNAVAILABLE"], "reassessed": ["VISION_UNAVAILABLE"]})
        self.assertEqual(doc["facts"]["game_lineage"]["problem"], None)
        self.assertEqual({k: doc["facts"]["game_lineage"][k] for k in ("received", "expected", "members")}, {"received": 4, "expected": 4, "members": 4})
        self.assertEqual((doc["facts"]["game_lineage"]["game"]["pid"], doc["facts"]["game_lineage"]["loader"]["pid"]), (GAME_PID, 100))
        # 5. a Steam member beside a perfect chain still holds F3, with the Steam list empty
        steam = self.make({**quiet, "game_lineage": self.lineage(lambda r: r["members"][0].update(image=str(self.game_data.parent / "steam.exe")))}, orig_extra=warn)
        self.assertEqual(self.assess(steam, captured=self.a4_measured(steam))["row"], "F3")

    def test_f3_holds_on_every_refusal_of_the_lineage_and_a_spelling_of_the_same_files_does_not(self):
        folder = self.game_data.parent
        for label, (edit, problem) in LINEAGE_REFUSALS.items():
            with self.subTest(label):
                doc = self.assess(self.make({"game_lineage": self.lineage(lambda r: edit(r, folder))}))
                self.assertEqual((doc["row"], doc["code"], doc["terminal"]), ("F3", "RUNTIME_STEAM_IN_JOB", "HARD_STOP"))
                self.assertIn(problem, doc["facts"]["game_lineage"]["problem"])
                self.assertEqual(doc["facts"]["steam_in_job"], [])
        for label, edit in LINEAGE_SPELLINGS.items():
            with self.subTest(label):
                doc = self.assess(self.make({"game_lineage": self.lineage(lambda r: edit(r, folder))}))
                self.assertEqual((doc["row"], doc["facts"]["game_lineage"]["problem"]), ("F9", None))

    def test_a_lineage_of_another_game_folder_than_the_pinned_one_holds_f3(self):
        elsewhere = self.assess(self.make({"game_lineage": lineage_record(self.game_data.parent.parent / "Elsewhere")}))
        self.assertEqual((elsewhere["row"], "bound game folder" in elsewhere["facts"]["game_lineage"]["problem"]), ("F3", True))
        self.assertEqual(self.assess(self.make({"game_lineage": lineage_record(str(self.game_data.parent) + "\\")}))["row"], "F9")  # a trailing separator is the same folder

    def test_the_reader_refuses_a_malformed_lineage_and_the_old_parent_before_any_row(self):
        for label, edit in LINEAGE_MALFORMED.items():
            with self.subTest(label):
                record = self.lineage()
                edit(record)
                self.assertFalse(modops._qa_game_lineage(record))
                self.refused("RESULT_INVALID", self.assess, self.make({"game_lineage": record}))
        self.refused("RESULT_UNMODELLED", self.assess, self.make({"game_parent": {"pid": 100, "image": str(self.game_data.parent / "skse64_loader.exe")}}))  # no shim for the old key
        self.assertTrue(modops._qa_game_lineage(self.lineage()))
        self.assertTrue(modops._qa_game_lineage(self.lineage(lambda r: r.update(members=[]))))  # an empty record is well formed; it proves nothing

    def run_cli(self, argv):
        try:
            modops.main(argv)
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 1
        return 0


class GameLineageTests(unittest.TestCase):
    """modops.tf_game_lineage on its own (FIX-RT-1): the clauses that prove the game's parent from the producer's record, each refused alone, and the spellings that still prove it."""
    FOLDER = DRIVE + "\\Games\\Skyrim Special Edition"
    RESULT = {"pid": GAME_PID, "creation_filetime": GAME_CREATED}

    def prove(self, record, folder=None, result=None):
        return modops.tf_game_lineage(record, self.RESULT if result is None else result, self.FOLDER if folder is None else folder)

    def test_a_complete_lineage_proves_the_game_and_the_loader(self):
        record = lineage_record(self.FOLDER)
        problem, summary = self.prove(record)
        self.assertIsNone(problem)
        self.assertEqual(summary, {"problem": None, "received": 4, "expected": 4, "members": 4,
                                   "game": {"pid": GAME_PID, "creation_filetime": GAME_CREATED, "image": self.FOLDER + "\\SkyrimSE.exe"},
                                   "loader": {"pid": 100, "creation_filetime": 100, "image": self.FOLDER + "\\skse64_loader.exe"}})
        self.assertTrue(modops._qa_game_lineage(record))
        self.assertEqual(record, lineage_record(self.FOLDER))  # the check reads and does not edit

    def test_every_clause_refuses_alone_and_states_why(self):
        problems = set()
        for label, (edit, expected) in LINEAGE_REFUSALS.items():
            with self.subTest(label):
                record = lineage_record(self.FOLDER)
                edit(record, self.FOLDER)
                self.assertTrue(modops._qa_game_lineage(record), "a refusal of the clause, not of the shape")
                problem, summary = self.prove(record)
                self.assertIsNotNone(problem)
                self.assertIn(expected, problem)
                self.assertEqual((summary["problem"], summary["game"], summary["loader"]), (problem, None, None))
                problems.add(problem)
        self.assertGreaterEqual(len(problems), 14)  # the clauses are told apart
        self.assertEqual(self.prove(None)[0], "result.json records no game_lineage")

    def test_the_spellings_of_the_same_files_prove(self):
        for label, edit in LINEAGE_SPELLINGS.items():
            with self.subTest(label):
                record = lineage_record(self.FOLDER)
                edit(record, self.FOLDER)
                self.assertIsNone(self.prove(record)[0])
        self.assertIsNone(self.prove(lineage_record(self.FOLDER), folder=self.FOLDER.lower() + "\\")[0])
        self.assertIsNone(self.prove(lineage_record(self.FOLDER), folder=self.FOLDER.replace("\\", "/"))[0])

    def test_the_result_names_the_game_by_pid_and_creation_time_not_the_record(self):
        record = lineage_record(self.FOLDER)
        for other in ({"pid": GAME_PID + 1, "creation_filetime": GAME_CREATED}, {"pid": GAME_PID, "creation_filetime": GAME_CREATED + 1}):
            with self.subTest(other):
                self.assertIn("not the game process of the result", self.prove(record, result=other)[0])

    def test_the_bounds_of_the_record(self):
        record = lineage_record(self.FOLDER)
        self.assertEqual(modops.QA_LINEAGE_MAX, 128)
        full = [dict(record["members"][0], seq=n + 1, pid=1000 + n, creation_filetime=1 + n, image=self.FOLDER + f"\\helper{n}.exe") for n in range(modops.QA_LINEAGE_MAX - 4)]
        full += record["members"]
        for number, member in enumerate(full, 1):
            member["seq"] = number
        big = dict(record, members=full, events=dict(record["events"], received=len(full), expected=len(full)))
        self.assertTrue(modops._qa_game_lineage(big))
        self.assertIsNone(self.prove(big)[0])  # exactly the bound is a record like any other
        self.assertEqual(len(big["members"]), 128)


if __name__ == "__main__":
    unittest.main()
