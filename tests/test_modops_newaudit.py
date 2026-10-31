"""audit-new-trial: a read-only audit of one install-new-modlist receipt, its journal, the installed bytes, the trial
profile and loose-file overlaps. Every trial is installed first by the real planner, acquirer and installer from invented
synthetic archives in a temporary folder; no test reads or writes a real MO2 instance, game, profile, save or network
service, and every audit is checked to leave the whole temporary folder unchanged except its own report."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import make_mo2, modops, run, skse_dll  # noqa: E402
from test_modops_newinstall import DLL_FILES, LIB_ESM, LIB_FILES, Fixture, ui_files  # noqa: E402
from test_modops_newplan import tree  # noqa: E402

SKSE_DOC = {"skse": {"plugins": True, "status": "documented", "evidence": ["synthetic:skse"]}}


def key(path) -> str:
    return os.path.normcase(os.path.normpath(os.fspath(path).removeprefix("\\\\?\\")))


def denied(paths, exc=PermissionError):
    """os.lstat and os.stat that refuse the given paths, as an access-denied folder or file would."""
    keys = {key(p) for p in paths}
    real_lstat, real_stat = os.lstat, os.stat

    def wrap(original):
        def checked(path, *a, **kw):
            if key(path) in keys:
                raise exc(13, "synthetic inspection refusal")
            return original(path, *a, **kw)
        return checked
    return contextlib.ExitStack() if not keys else _both(mock.patch.object(os, "lstat", wrap(real_lstat)),
                                                          mock.patch.object(os, "stat", wrap(real_stat)))


def reparse(paths):
    """os.lstat that reports the given paths as reparse points (junctions or symbolic links), without creating a link,
    which would need a privilege the test account may not have."""
    keys = {key(p) for p in paths}
    real_lstat = os.lstat

    def checked(path, *a, **kw):
        st = real_lstat(path, *a, **kw)
        if key(path) in keys:
            return os.stat_result(tuple(st)[:10], {"st_file_attributes": st.st_file_attributes | stat.FILE_ATTRIBUTE_REPARSE_POINT,
                                                   "st_reparse_tag": 0})
        return st
    return mock.patch.object(os, "lstat", checked)


@contextlib.contextmanager
def _both(a, b):
    with a, b:
        yield


def opened(paths, action=None, on_read=None):
    """modops' open() recording every opening of the given paths (log["opens"]) and every byte read from them
    (log["read"]); action(path) runs before the opening and may raise (a read refusal) or change the file, on_read(path)
    runs at the first read (a writer racing the read)."""
    keys, log = {key(p) for p in paths}, {"opens": [], "read": 0}
    real_open = open

    class Counting:
        def __init__(self, fh, file):
            self.fh, self.file, self.first = fh, file, True

        def read(self, n=-1):
            if self.first and on_read:
                on_read(self.file)
            self.first = False
            data = self.fh.read(n)
            log["read"] += len(data)
            return data

        def fileno(self):
            return self.fh.fileno()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.fh.close()

        def __getattr__(self, name):
            return getattr(self.fh, name)

    def checked(file, *a, **kw):
        if isinstance(file, (str, os.PathLike)) and key(file) in keys:
            log["opens"].append(key(file))
            if action:
                action(file)
            return Counting(real_open(file, *a, **kw), file)
        return real_open(file, *a, **kw)
    return mock.patch.object(modops, "open", checked, create=True), log


def refused_open(paths):
    def refuse(_):
        raise PermissionError(13, "synthetic read refusal")
    return opened(paths, refuse)[0]


class AuditFixture(Fixture):
    def installed(self, overrides=None, archives=None):
        self.build(overrides, archives)
        code, _, text = self.install()
        self.assertEqual(code, 0, text)
        self.iid = self.install_id()
        self.state = self.mo2 / "modops" / "new-installs" / self.iid
        self.receipt = self.state / "receipt.json"
        self.folders, self.profile = self.names()
        self.pdir = self.mo2 / "profiles" / self.profile
        self.attempt = next(p for p in self.state.iterdir() if p.is_dir())

    def audit(self, *extra, receipt=None, target=None, report="ev/audit.json", plan=False, candidates=False, unchanged=True):
        """Run audit-new-trial; unless unchanged is False, prove that it wrote nothing anywhere but its report."""
        argv = (["--report", str(self.dir / report)] if report else []) + [
            "audit-new-trial", "--target-mo2", str(target or self.mo2), "--receipt", str(receipt or self.receipt)]
        argv += (["--plan", str(self.dir / "plan.json")] if plan else []) + (["--candidates", str(self.dir / "c.json")] if candidates else [])
        argv += list(extra)
        before = tree(self.dir) if unchanged else None  # a caller that mocks access denial compares outside its mock
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(argv)
        rp = self.dir / report if report else None
        rep = json.loads(rp.read_text(encoding="utf-8")) if rp and rp.is_file() else None
        if rp and rp.is_file():
            rp.unlink()
        if unchanged:
            self.assertEqual(tree(self.dir), before)  # the target, its receipt, the inputs, the cache: nothing written
        text = out.getvalue() + err.getvalue()
        self.assertNotIn("Traceback", text)
        return code, rep, text

    def codes(self, rep):
        return [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]

    def rewrite_receipt(self, change, journal=False):
        """Rewrite the receipt in the installer's exact serialization; with journal, also rebind the journal's digests to it
        (a consistent local forgery)."""
        data = json.loads(self.receipt.read_text(encoding="utf-8"))
        change(data)
        raw = modops.plan_json_bytes(data)
        self.receipt.write_bytes(raw)
        if journal:
            self.rebind_journal(hashlib.sha256(raw).hexdigest())

    def rebind_journal(self, digest):
        jp = self.attempt / "journal.jsonl"
        events = [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines()]
        for ev in events:
            if ev["event"] in ("VERIFIED", "COMMITTED"):
                ev["receipt_sha256"] = digest
        jp.write_bytes(b"".join((json.dumps(ev, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8") for ev in events))

    @contextlib.contextmanager
    def kept(self, *paths):
        """Restore the exact bytes of these files afterwards (the same file objects: folder ids stay)."""
        saved = {p: p.read_bytes() for p in paths}
        try:
            yield
        finally:
            for p, data in saved.items():
                p.write_bytes(data)


class AuditTests(AuditFixture):
    def test_synthetic_install_then_audit_observes_without_writing(self):
        self.installed()
        code, rep, text = self.audit(plan=True, candidates=True)
        self.assertEqual((code, rep["status"]), (3, "NEEDS_HUMAN"), text)
        audit = rep["audit"]
        self.assertEqual((audit["schema"], audit["result"], audit["accepted"], audit["runtime_ready"], audit["authorizes_write"]),
                         ("modops.new-trial-audit.v1", "NEEDS_HUMAN", False, False, False))
        self.assertEqual(audit["statuses"], {
            "input_integrity": "PASS", "content_integrity": "PASS", "profile": "PASS", "plugin_order": "PASS",
            "loose_layer": "NO_OVERLAP", "container_layer": "NOT_APPLICABLE", "record_layer": "NOT_ANALYSED",
            "plan_mapping": "CHECKED", "candidate_declarations": "CHECKED", "global_conflict_analysis": "INCOMPLETE",
            "runtime": "NOT_QUALIFIED"})
        self.assertEqual([h["code"] for h in rep["human_actions"]], ["AUDIT_RECORDS_NOT_ANALYSED"])
        receipt = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.assertEqual(audit["producer"]["sha256"], receipt["installer"]["sha256"])
        self.assertTrue(audit["auditor"]["same_build_as_producer"])
        self.assertEqual((audit["receipt"]["install_id"], audit["receipt"]["journal"]), (self.iid, "COMMITTED"))
        self.assertEqual(rep["inputs"][str(self.receipt)], hashlib.sha256(self.receipt.read_bytes()).hexdigest())
        self.assertEqual([m["meta_ini"] for m in audit["mods"]], ["IDENTICAL"] * 3)
        self.assertEqual(audit["profile"]["enabled"], receipt["modlist_priority"])
        self.assertEqual(audit["profile"]["disabled_entries"], 1)  # the installer lists the target's other mod folder (Existing Mod) as a disabled entry (FIX-RT-2)
        self.assertEqual(audit["plugin_order"]["active"], ["Lib.esm", "UI.esp"])
        gaps = [g.split(":")[0] for g in audit["gaps"]]
        for g in ("RUNTIME_NOT_QUALIFIED", "CONFLICT_RESOLUTION_NOT_PERFORMED", "GAME_DATA_NOT_INVENTORIED",
                  "RECEIPT_NOT_AUTHENTICATED", "RECORDS_NOT_ANALYSED", "NATIVE_BEHAVIOUR_NOT_ANALYSED", "PROFILE_INI_NOT_SEEDED"):
            self.assertIn(g, gaps)
        self.assertNotIn("PLAN_MAPPING_NOT_CROSS_CHECKED", gaps)
        # without the optional original inputs: the same observation, with the gaps saying what was not cross-checked
        code, rep, text = self.audit()
        self.assertEqual(code, 3, text)
        self.assertEqual((rep["audit"]["statuses"]["plan_mapping"], rep["audit"]["statuses"]["candidate_declarations"]),
                         ("NOT_SUPPLIED", "NOT_SUPPLIED"))
        self.assertTrue({"PLAN_MAPPING_NOT_CROSS_CHECKED", "CANDIDATE_DECLARATIONS_NOT_CHECKED"}
                        <= {g.split(":")[0] for g in rep["audit"]["gaps"]})
        code, rep, text = self.audit(report=None)  # no report requested: nothing is written at all
        self.assertEqual(code, 3, text)
        self.assertIn("global conflict analysis INCOMPLETE", text)

    def test_generation_input_diagnostics_bind_discovery_native_containers_and_collisions(self):
        lib = {"Lib 1.0/Lib.esm": LIB_ESM,
               "Lib 1.0/Nemesis_Engine/mod/Shared/info.ini": b"name=Nemesis\nauthor=Test\nsite=https://example.invalid\ncode=duplicate\n",
               "Lib 1.0/Nemesis_Engine/mod/Shared/animationdata/animationdatasinglefile.txt": b"anim",
               "Lib 1.0/meshes/actors/character/Behaviors/test.hkx": b"lib hkx"}
        ui = ui_files()
        dll = DLL_FILES | {"Pandora_Engine/mod/Shared/info.xml": b"<mod code=\"duplicate\"><code>ignored</code></mod>",
                           "Pandora_Engine/mod/Shared/native/Patch.dll": b"not executed",
                           "Pandora_Engine/mod/Shared/blob.unknown": b"unknown",
                           "meshes/actors/character/Behaviors/test.hkx": b"dll hkx", "SKSE/Plugins/base.bsa": b"container"}
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", lib), "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": ("ex.dll-1.0.0.zip", dll)})
        before = tree(self.dir)
        code, rep, text = self.audit()
        self.assertEqual(code, 3, text)
        section = rep["audit"]["generation_inputs"]
        self.assertEqual((section["status"], section["verification"], section["readiness"]),
                         ("NOT_READY", "UNVERIFIED", "NOT_READY"))
        self.assertEqual(section["discovery_directory_count"], 2)
        self.assertTrue(all(entry["tool_required_classification"] == "UNCERTAIN"
                            and isinstance(entry["mo2_priority_rank"], int) for entry in section["input_candidates"]))
        self.assertEqual(section["duplicate_code_count"], 0)
        by_tool = {entry["tool"]: entry for entry in section["discovery_directories"]}
        self.assertEqual(by_tool["Nemesis"]["code"], "Shared")
        self.assertEqual(by_tool["Pandora"]["code"], "duplicate")
        self.assertEqual(section["native_patch_directory_count"], 1)
        self.assertTrue(any("base.bsa" in blocker for blocker in section["blockers"]))
        self.assertTrue(any("unknown generator-layer format" in blocker and "blob.unknown" in blocker
                            for blocker in section["blockers"]))
        self.assertEqual(section["loose_input_collision_count"], 1)
        self.assertEqual(section["loose_input_collisions"][0]["outcome"], "DIFFERS")
        self.assertTrue(section["base_game_closure"].startswith("UNVERIFIED"))
        self.assertEqual(tree(self.dir), before)

    def test_generation_metadata_codes_follow_engine_sources_and_defaults(self):
        dll = DLL_FILES | {
            "Nemesis_Engine/mod/One/info.ini": b"\xff\xfe" + "name=One\nauthor=Test\nsite=url\ncode=Shared\n".encode("utf-16-le"),
            "Nemesis_Engine/mod/Two/info.ini": b"name=Two\nauthor=Test\nsite=url\ncode=One\n",
            "Nemesis_Engine/mod/NoName/info.ini": b"author=Test\nsite=url\ncode=Ignored\n",
            "Nemesis_Engine/mod/NoAuthor/info.ini": b"name=Test\nsite=url\n",
            "Pandora_Engine/mod/P1/info.xml": b"<mod code=\"one\"><code>ignored</code></mod>",
            "Pandora_Engine/mod/P2/info.xml": b"<mod code=\"One\" />",
            "Pandora_Engine/mod/P3/info.xml": b"<mod><code>ignored</code></mod>",
            "Pandora_Engine/mod/P4/info.xml": b"<mod />",
            "Pandora_Engine/mod/P5/info.xml": b"<mod code=\"UNKNOWN\" />",
            "Pandora_Engine/mod/P6/info.xml": b"<mod code=\"UNKNOWN\" />",
            "Pandora_Engine/mod/P7/info.xml": "<mod code=\"ß\" />".encode("utf-8"),
            "Pandora_Engine/mod/P8/info.xml": b"<mod code=\"ss\" />",
            "Pandora_Engine/mod/NoInfo/readme.txt": b"not discovered metadata",
        }
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", LIB_FILES),
                                 "ex.ui": ("ex.ui-1.0.0.zip", ui_files()),
                                 "ex.dll": ("ex.dll-1.0.0.zip", dll)})
        code, rep, text = self.audit()
        self.assertEqual(code, 3, text)
        section = rep["audit"]["generation_inputs"]
        codes = {(entry["tool"], entry["directory"].rsplit("/", 1)[-1]): entry["code"]
                 for entry in section["discovery_directories"]}
        self.assertEqual(codes[("Nemesis", "One")], "One")
        self.assertEqual(codes[("Nemesis", "Two")], "Two")
        self.assertEqual(codes[("Nemesis", "NoName")], "Default")
        self.assertEqual(codes[("Nemesis", "NoAuthor")], "Default")
        self.assertEqual(codes[("Pandora", "P1")], "one")
        self.assertEqual(codes[("Pandora", "P3")], "Default")
        self.assertEqual(codes[("Pandora", "P4")], "Default")
        self.assertEqual(codes[("Pandora", "P5")], "UNKNOWN")
        no_info = next(entry for entry in section["discovery_directories"]
                       if entry["tool"] == "Pandora" and entry["directory"].endswith("/NoInfo"))
        self.assertEqual((no_info["code"], no_info["code_interpreted"]), ("UNKNOWN", False))
        duplicates = {entry["code"].casefold(): len(entry["providers"])
                      for entry in section["duplicate_codes"]}
        self.assertEqual(duplicates, {"default": 4, "one": 3, "unknown": 2})
        self.assertTrue(any("non-ASCII tool code comparison unsupported" in blocker
                            and "P7" in blocker for blocker in section["blockers"]))
        self.assertFalse(any(entry["code"] in ("ß", "ss") for entry in section["duplicate_codes"]))
        self.assertEqual(section["duplicate_code_comparison"],
                         "global ASCII-only OrdinalIgnoreCase-equivalent grouping; non-ASCII codes excluded and blocked")
        one = next(entry for entry in section["duplicate_codes"] if entry["code"].casefold() == "one")
        self.assertEqual({provider["tool"] for provider in one["providers"]}, {"Nemesis", "Pandora"})

    def test_generation_xml_unsupported_encodings_and_dtds_are_not_interpreted(self):
        dll = DLL_FILES | {
            "Pandora_Engine/mod/BadEncoding/info.xml": b'<?xml version="1.0" encoding="bogus"?><mod code="same"/>',
            "Pandora_Engine/mod/Dtd/info.xml": b'<!DOCTYPE mod [<!ENTITY c "same">]><mod code="&c;"/>',
            "Pandora_Engine/mod/DtdUtf16/info.xml": ('<!DOCTYPE mod [<!ENTITY c "same">]><mod code="&c;"/>').encode("utf-16"),
            "Pandora_Engine/mod/Valid/info.xml": b'<mod code="same"/>',
        }
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", LIB_FILES),
                                 "ex.ui": ("ex.ui-1.0.0.zip", ui_files()),
                                 "ex.dll": ("ex.dll-1.0.0.zip", dll)})
        code, rep, text = self.audit()
        self.assertEqual(code, 3, text)
        section = rep["audit"]["generation_inputs"]
        entries = {entry["directory"].rsplit("/", 1)[-1]: entry
                   for entry in section["discovery_directories"] if entry["tool"] == "Pandora"}
        for name in ("BadEncoding", "Dtd", "DtdUtf16"):
            self.assertFalse(entries[name]["code_interpreted"])
            self.assertEqual(entries[name]["code"], "UNREADABLE_OR_UNSUPPORTED")
        self.assertEqual(section["duplicate_code_count"], 0)
        self.assertTrue(any("cannot be interpreted" in blocker and name in blocker
                            for name in ("BadEncoding", "Dtd", "DtdUtf16") for blocker in section["blockers"]))

    def test_generation_collision_ancestor_and_truncated_file_folder_clashes_block(self):
        verified = [{"id": "candidate", "folder": "Candidate", "path": Path("."),
                     "inventory": {"meshes/walk.hkx": [1, "0" * 64]}, "dirs": ["meshes"]},
                    {"id": "other", "folder": "Other", "inventory": {"meshes": [1, "1" * 64]}, "dirs": []}]
        sections = []
        for cap in (modops.AUDIT_OVERLAPS, 0):
            with mock.patch.object(modops, "AUDIT_OVERLAPS", cap), mock.patch.object(modops, "report", return_value=modops.StageReport("test")):
                loose = modops.audit_loose(verified, {"candidate": set(), "other": set()}, modops._AuditNotes())
            self.assertEqual(loose["listed_all"], cap != 0)
            self.assertEqual(len(loose["entries"]), 1 if cap else 0)
            # The complete handoff never leaks into JSON, even before generation diagnostics consume it.
            self.assertEqual(json.loads(json.dumps(loose)), dict(loose))
            self.assertNotIn("_generation_collisions", json.dumps(loose))
            section, _ = modops.audit_generation_inputs(self.mo2, verified, loose, [1 << 20])
            self.assertEqual(section["loose_input_collision_count"], 1)
            self.assertEqual(section["loose_input_collisions"], [
                {"path": "meshes", "outcome": "FILE_FOLDER_CLASH", "providers": ["Other"]}])
            self.assertEqual(section["blockers"], ["differing loose generator-input collision unresolved: meshes"])
            self.assertEqual((section["blocker_count"], section["container_blocker_count"], section["other_blocker_count"]), (1, 0, 1))
            self.assertEqual(section["truncated_lists"], [])
            sections.append(section)
        self.assertEqual(sections[0], sections[1])

    def test_generation_collision_lookup_does_not_scan_candidate_cartesian_product(self):
        # Deterministic operation guard, not a machine-dependent timing assertion.
        prefix_checks = [0]
        class CountedKey(str):
            def startswith(self, *args):
                prefix_checks[0] += 1
                if prefix_checks[0] > 100_000:
                    raise AssertionError("candidate/overlap Cartesian prefix scan")
                return super().startswith(*args)
        original_key = modops.ni_key
        verified = [{"id": "candidate", "folder": "Candidate", "path": Path("."),
                     "inventory": {f"meshes/{n}.hkx": [1, "0" * 64] for n in range(50_000)}, "dirs": []}]
        overlaps = [{"path": f"textures/{n}.dds", "outcome": "IDENTICAL" if n % 2 else "DIFFERS",
                     "providers": [{"folder": "A"}, {"folder": "B"}]} for n in range(20_000)]
        overlaps += [{"path": path, "outcome": "FILE_FOLDER_CLASH", "providers": [{"folder": "A"}]}
                     for path in ("meshes", "meshes/0.hkx/child", "meshes/0.hkx-other")]
        with mock.patch.object(modops, "ni_key", side_effect=lambda parts: CountedKey(original_key(parts))):
            section, _ = modops.audit_generation_inputs(self.mo2, verified, {"entries": overlaps, "listed_all": True},
                                                        [1 << 20])
        self.assertEqual(section["input_candidate_count"], 50_000)
        self.assertEqual(section["loose_input_collision_count"], 2)
        self.assertEqual({entry["path"] for entry in section["loose_input_collisions"]},
                         {"meshes", "meshes/0.hkx/child"})
        self.assertEqual(prefix_checks[0], 0)

    def test_generation_input_drift_invalidates_profile_and_receipt_dependencies(self):
        for kind in ("profile", "input"):
            with self.subTest(kind=kind):
                statuses = {name: "PASS" for own, derived in modops.AUDIT_DRIFT.values()
                            for name in ((own,) if own else ()) + derived}
                doc = {"statuses": statuses,
                       "generation_inputs": {"status": "NOT_READY", "verification": "UNVERIFIED",
                                             "readiness": "NOT_READY"}, "gaps": []}
                modops.audit_invalidate(doc, {kind: ["changed"]}, [], modops._AuditNotes())
                section = doc["generation_inputs"]
                self.assertEqual((section["status"], section["verification"], section["readiness"]),
                                 ("INVALIDATED", "INVALIDATED", "NOT_READY"))
                self.assertIn(kind, section["invalidated_by"])

    def test_generation_diagnostics_use_case_alias_input_collisions_and_postread_drift_invalidates(self):
        lib = {"Lib 1.0/Lib.esm": LIB_ESM, "Lib 1.0/Meshes/Actors/Walk.hkx": b"other"}
        ui = ui_files()
        dll = DLL_FILES | {"Nemesis_Engine/mod/Case/info.ini": b"code=case\n",
                           "meshes/actors/walk.HKX": b"first"}
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", lib), "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": ("ex.dll-1.0.0.zip", dll)})
        section_code, section_rep, text = self.audit()
        self.assertEqual(section_code, 3, text)
        section = section_rep["audit"]["generation_inputs"]
        self.assertEqual(section["loose_input_collision_count"], 1)
        self.assertEqual(section["loose_input_collisions"][0]["outcome"], "DIFFERS")

        info = self.mo2 / "mods" / self.folders["ex.dll"] / "Nemesis_Engine/mod/Case/info.ini"
        count = [0]
        def drift(path):
            count[0] += 1
            if count[0] == 3:
                info.write_bytes(b"code=drift\n")
        patch, _ = opened([info], on_read=drift)
        with patch:
            code, report, text = self.audit(unchanged=False)
        self.assertIn(code, (1, 3), text)
        section = report["audit"]["generation_inputs"]
        self.assertEqual(section["status"], "INVALIDATED")
        self.assertEqual(section["verification"], "INVALIDATED")
        self.assertIn("content", report["audit"]["invalidated"]["changed"])

    def test_generation_diagnostic_lists_obey_existing_report_bound(self):
        count = modops.AUDIT_SHOWN + 1
        metadata = b"name=Test\nauthor=Test\nsite=synthetic\n"
        dirs = [f"Nemesis_Engine/mod/Code{n:04}" for n in range(count)]
        inventory = {f"meshes/{n:04}.hkx": [1, "0" * 64] for n in range(count)}
        inventory.update({d + "/info.ini": [len(metadata), hashlib.sha256(metadata).hexdigest()] for d in dirs})
        verified = [{"id": "fixture", "folder": "Synthetic", "path": Path("."), "dir_id": (0, 0),
                     "inventory": inventory, "dirs": dirs}]
        with mock.patch.object(modops, "audit_read_verified", return_value=metadata):
            section, digests = modops.audit_generation_inputs(self.mo2, verified, {"entries": [], "listed_all": True}, [1 << 20])
        self.assertEqual(section["input_candidate_count"], count)
        self.assertEqual(len(section["input_candidates"]), modops.AUDIT_SHOWN)
        self.assertEqual(section["discovery_directory_count"], count)
        self.assertEqual(len(section["discovery_directories"]), modops.AUDIT_SHOWN)
        self.assertEqual(len(digests), count)
        self.assertEqual(section["truncated_lists"], ["candidate", "discovery"])
        self.assertEqual(section["blockers"], [])
        self.assertEqual((section["blocker_count"], section["container_blocker_count"], section["other_blocker_count"]), (0, 0, 0))
        self.assertEqual((section["status"], section["readiness"]), ("NOT_READY", "NOT_READY"))

    def test_generation_all_display_bounds_keep_exact_per_item_semantic_blockers(self):
        count = modops.AUDIT_SHOWN + 1
        metadata = {}
        verified = []
        for tool in ("Nemesis", "Pandora"):
            dirs, inventory = [], {}
            for n in range(count):
                directory = f"{tool}_Engine/mod/Code{n:04}"
                dirs.append(directory)
                rel = directory + ("/info.ini" if tool == "Nemesis" else "/info.xml")
                raw = b"name=Test\nauthor=Test\nsite=synthetic\n" if tool == "Nemesis" else f'<mod code="Code{n:04}"/>'.encode()
                metadata[rel] = raw
                inventory[rel] = [len(raw), hashlib.sha256(raw).hexdigest()]
                inventory[f"meshes/{n:04}.hkx"] = [1, ("0" if tool == "Nemesis" else "1") * 64]
                if tool == "Pandora":
                    dirs.append(directory + "/native")
            verified.append({"id": tool, "folder": tool, "path": Path("."), "dir_id": (0, 0),
                             "inventory": inventory, "dirs": dirs})
        with mock.patch.object(modops, "audit_read_verified", side_effect=lambda _m, _p, _id, rel, *_: metadata[rel]):
            loose = modops.audit_loose(verified, {"Nemesis": set(), "Pandora": set()}, modops._AuditNotes())
            section, _ = modops.audit_generation_inputs(self.mo2, verified, loose, [1 << 20])
        self.assertEqual(section["truncated_lists"], ["candidate", "collision", "directory", "discovery", "duplicate code"])
        for listed, total, expected in (("discovery_directories", "discovery_directory_count", 2 * count),
                                        ("input_candidates", "input_candidate_count", 2 * count),
                                        ("native_patch_directories", "native_patch_directory_count", count),
                                        ("duplicate_codes", "duplicate_code_count", count),
                                        ("loose_input_collisions", "loose_input_collision_count", count)):
            self.assertEqual((len(section[listed]), section[total]), (modops.AUDIT_SHOWN, expected))
        self.assertEqual((section["blocker_count"], section["container_blocker_count"], section["other_blocker_count"]),
                         (3 * count, 0, 3 * count))
        self.assertEqual(len(section["blockers"]), modops.AUDIT_SHOWN)
        self.assertFalse(any("report bound" in item or "collision listing is truncated" in item for item in section["blockers"]))

    def test_single_plugin_trial_without_overlaps_can_pass_but_claims_nothing_more(self):
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin in this variant"
        self.installed(archives=self.archives | {"ex.ui": ("ex.ui-1.0.0.zip", ui)})
        code, rep, text = self.audit(plan=True, candidates=True)
        self.assertEqual((code, rep["status"], rep["audit"]["result"]), (0, "PASS", "PASS"), text)
        st = rep["audit"]["statuses"]
        self.assertEqual((st["record_layer"], st["container_layer"], st["loose_layer"], st["global_conflict_analysis"]),
                         ("NOT_APPLICABLE", "NOT_APPLICABLE", "NO_OVERLAP", "INCOMPLETE"))
        self.assertFalse(rep["audit"]["accepted"] or rep["audit"]["runtime_ready"] or rep["audit"]["authorizes_write"])
        self.assertIn("RUNTIME_NOT_QUALIFIED", [g.split(":")[0] for g in rep["audit"]["gaps"]])

    def test_a_later_tool_build_audits_the_old_receipt_without_replanning(self):
        self.installed()
        later = self.dir / "later" / "tools" / "modops.py"
        later.parent.mkdir(parents=True)
        later.write_bytes(Path(modops.__file__).read_bytes() + b"\n# a later build of the toolkit (synthetic edit)\n")
        before = tree(self.mo2)
        rp = self.dir / "ev" / "later-audit.json"
        done = subprocess.run([sys.executable, "-B", str(later), "--report", str(rp), "audit-new-trial", "--target-mo2", str(self.mo2),
                               "--receipt", str(self.receipt), "--plan", str(self.dir / "plan.json"), "--candidates",
                               str(self.dir / "c.json")], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        rep = json.loads(rp.read_text(encoding="utf-8"))
        audit = rep["audit"]
        self.assertEqual(audit["auditor"]["sha256"], hashlib.sha256(later.read_bytes()).hexdigest())
        self.assertNotEqual(audit["auditor"]["sha256"], audit["producer"]["sha256"])
        self.assertFalse(audit["auditor"]["same_build_as_producer"])
        self.assertEqual((audit["statuses"]["input_integrity"], audit["statuses"]["content_integrity"],
                          audit["statuses"]["plan_mapping"]), ("PASS", "PASS", "CHECKED"))
        # the installer's own replay stays pinned to its build: the same later build refuses the old plan as stale
        rp2 = self.dir / "ev" / "later-install.json"
        done = subprocess.run([sys.executable, "-B", str(later), "--report", str(rp2), "install-new-modlist", "--manifest",
                               str(self.dir / "acq.json"), "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
                               "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"), "--target-mo2",
                               str(self.mo2), "--trial", "Trial A"], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("PLAN_SEAL_REQUIRED:", done.stderr)
        self.assertFalse(rp2.exists())
        # Keep the original stale-build refusal on the current synthetic sealed path.
        with mock.patch.object(modops, "sha256_file", return_value=hashlib.sha256(later.read_bytes()).hexdigest()):
            code, report, text = self.install()
        self.assertEqual(code, 1, text)
        self.assertIsNone(report)
        self.assertIn("INSTALL_PLAN_STALE:", text)
        self.assertEqual(tree(self.mo2), before)

    def test_invalid_edited_or_unsupported_receipts_are_refused(self):
        self.installed()
        original = self.receipt.read_bytes()
        folders = list(self.folders.values())

        def edit(fn):
            return lambda: self.rewrite_receipt(fn)
        cases = [
            ("json null", lambda: self.receipt.write_bytes(b"null"), "AUDIT_RECEIPT_INVALID"),
            ("not json", lambda: self.receipt.write_bytes(b"{"), "AUDIT_RECEIPT_INVALID"),
            ("a list", lambda: self.receipt.write_bytes(b"[]\n"), "AUDIT_RECEIPT_UNSUPPORTED"),
            ("other serialization", lambda: self.receipt.write_bytes(json.dumps(json.loads(original), indent=2).encode()),
             "AUDIT_RECEIPT_INVALID"),
            ("unknown schema", edit(lambda r: r.update(schema="modops.new-modlist-install.v99")), "AUDIT_RECEIPT_UNSUPPORTED"),
            ("historical v2 cannot adopt a sealed v3 receipt", edit(lambda r: r.update(schema="modops.new-modlist-install.v2")), "AUDIT_RECEIPT_INVALID"),
            ("runtime ready", edit(lambda r: r.update(runtime_ready=True)), "AUDIT_RECEIPT_INVALID"),
            ("accepted null", edit(lambda r: r.update(accepted=None)), "AUDIT_RECEIPT_INVALID"),
            ("extra field", edit(lambda r: r.update(promoted=False)), "AUDIT_RECEIPT_INVALID"),
            ("status", edit(lambda r: r.update(status="PARTIAL")), "AUDIT_RECEIPT_INVALID"),
            ("folder name", edit(lambda r: r["mods"][0].update(folder="Existing Mod")), "AUDIT_RECEIPT_INVALID"),
            ("dir id type", edit(lambda r: r["mods"][0].update(dir_id=["1", "2"])), "AUDIT_RECEIPT_INVALID"),
            ("unsafe path", edit(lambda r: r["mods"][0]["inventory"]["files"].update({"../escape.dds": [1, "0" * 64]})),
             "AUDIT_RECEIPT_INVALID"),
            ("priority", edit(lambda r: r.update(modlist_priority=folders)), "AUDIT_RECEIPT_INVALID"),
            ("install id", edit(lambda r: r.update(install_id="0" * 12)), "AUDIT_RECEIPT_INVALID"),
            ("later dependency", edit(lambda r: r["mods"][0].update(after=["ex.ui"])), "AUDIT_RECEIPT_INVALID"),
            ("synthetic catalogue", edit(lambda r: r["catalogue"].update(qualification="synthetic")), "AUDIT_RECEIPT_INVALID"),
            ("other target", edit(lambda r: r["target"].update(mo2=str(self.dir / "elsewhere"))), "AUDIT_RECEIPT_INVALID"),
            ("unbound edit", edit(lambda r: r["mods"][2].update(after=[])), "AUDIT_RECEIPT_UNBOUND"),
            ("unbound gap", edit(lambda r: r["gaps"].pop()), "AUDIT_RECEIPT_UNBOUND"),
        ]
        for name, change, expect in cases:
            with self.subTest(name), self.kept(self.receipt):
                change()
                code, rep, text = self.audit(plan=True)
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
                self.assertEqual((rep["audit"]["result"], rep["audit"]["statuses"]["input_integrity"]), ("STOPPED", "FAIL"))
        self.assertEqual(self.receipt.read_bytes(), original)

    def test_journal_binding_and_unresolved_attempts(self):
        self.installed()
        jp = self.attempt / "journal.jsonl"
        lines = jp.read_bytes().splitlines(keepends=True)

        def events_with(fn):
            def change():
                evs = [json.loads(l) for l in lines]
                fn(evs)
                jp.write_bytes(b"".join((json.dumps(e, sort_keys=True, ensure_ascii=False) + "\n").encode() for e in evs))
            return change
        stray = self.state / "attempt-20260101T000000Z-deadbeef"
        cases = [
            ("null digest", events_with(lambda e: e[-2].update(receipt_sha256=None)), "AUDIT_STATE_INVALID"),
            ("other digest", events_with(lambda e: e[-1].update(receipt_sha256="0" * 64)), "AUDIT_RECEIPT_UNBOUND"),
            ("no verify", lambda: jp.write_bytes(b"".join(lines[:-2])), "AUDIT_RECEIPT_UNBOUND"),
            ("other folder id", events_with(lambda e: e[1].update(dir_id=[1, 2])), "AUDIT_JOURNAL_MISMATCH"),
            ("other plan", events_with(lambda e: e[0].update(plan_sha256="0" * 64)), "AUDIT_JOURNAL_MISMATCH"),
            ("rolled back after commit", lambda: jp.write_bytes(b"".join(lines) + b'{"event": "ROLLED_BACK", "code": "X", '
                                                                 b'"detail": "", "removed": []}\n'), "AUDIT_RECEIPT_UNBOUND"),
        ]
        for name, change, expect in cases:
            with self.subTest(name), self.kept(jp):
                change()
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
        with self.subTest("unresolved attempt"):
            stray.mkdir()
            (stray / "journal.jsonl").write_bytes((json.dumps({"event": "BEGIN", "schema": modops.NI_JOURNAL, "install_id": self.iid,
                                                               "attempt": stray.name}) + "\n").encode())
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_ATTEMPT_UNRESOLVED", self.codes(rep))
            shutil.rmtree(stray)
        with self.subTest("commit point interrupted before COMMITTED"), self.kept(jp):
            jp.write_bytes(b"".join(lines[:-1]))
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertEqual(rep["audit"]["receipt"]["journal"], "VERIFIED")
            self.assertIn("AUDIT_COMMIT_UNRECORDED", self.codes(rep))
        with self.subTest("unknown state entry is reported, never adopted"):
            (self.state / "notes.txt").write_bytes(b"someone else's file")
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertIn("AUDIT_STATE_UNKNOWN_ENTRY", self.codes(rep))
            (self.state / "notes.txt").unlink()

    def test_a_consistent_local_forgery_is_caught_only_by_the_bound_original_plan(self):
        self.installed()
        jp = self.attempt / "journal.jsonl"
        with self.kept(self.receipt, jp):
            self.rewrite_receipt(lambda r: r["mods"][2].update(choices=["Main / Style / Light", "Main / Extras / (none)"]), journal=True)
            code, rep, text = self.audit()  # the documented threat limit: receipt and journal agree, the bytes are untouched
            self.assertEqual(code, 3, text)
            self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "PASS")
            self.assertIn("RECEIPT_NOT_AUTHENTICATED", [g.split(":")[0] for g in rep["audit"]["gaps"]])
            code, rep, text = self.audit(plan=True)
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_PLAN_MISMATCH", self.codes(rep))
        with self.kept(self.receipt, jp):  # a forged dependency is also contradicted by the installed plugin's own master
            self.rewrite_receipt(lambda r: r["mods"][2].update(after=[]), journal=True)
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_MASTER_UNDECLARED", self.codes(rep))

    def test_other_original_inputs_are_refused(self):
        self.installed()
        other = self.dir / "other.json"
        for flag, data, expect in (("--plan", b"{}", "AUDIT_PLAN_OTHER"), ("--candidates", b"{}", "AUDIT_CANDIDATES_OTHER"),
                                   ("--plan", b"{", "AUDIT_PLAN_INVALID"), ("--candidates", b"\xef\xbb\xbf{}", "AUDIT_CANDIDATES_INVALID")):
            with self.subTest(flag=flag, data=data):
                other.write_bytes(data)
                code, rep, text = self.audit(flag, str(other))
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))

    def test_receipt_location_and_target_are_computed_not_trusted(self):
        self.installed()
        elsewhere = self.dir / "elsewhere" / self.iid / "receipt.json"
        elsewhere.parent.mkdir(parents=True)
        shutil.copy2(self.receipt, elsewhere)
        other = make_mo2(self.dir / "other")
        (other / "modops" / "new-installs").mkdir(parents=True)
        shutil.copytree(self.state, other / "modops" / "new-installs" / self.iid)
        wrong_id = self.mo2 / "modops" / "new-installs" / ("0" * 12)
        shutil.copytree(self.state, wrong_id)
        backup = self.state / "receipt.json.bak"
        shutil.copy2(self.receipt, backup)
        cases = [({"receipt": elsewhere}, "AUDIT_RECEIPT_LOCATION"),
                 ({"receipt": backup}, "AUDIT_RECEIPT_LOCATION"),
                 ({"target": other}, "AUDIT_RECEIPT_LOCATION"),  # this instance's receipt, another instance named
                 ({"target": other, "receipt": other / "modops" / "new-installs" / self.iid / "receipt.json"}, "AUDIT_RECEIPT_INVALID"),
                 ({"receipt": wrong_id / "receipt.json"}, "AUDIT_RECEIPT_INVALID"),
                 ({"target": self.dir / "missing"}, "AUDIT_TARGET_INVALID")]
        for kw, expect in cases:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                code, rep, text = self.audit(**kw)
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
        backup.unlink()
        shutil.rmtree(wrong_id)
        with self.subTest("absent receipt"):
            data = self.receipt.read_bytes()
            self.receipt.unlink()
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_RECEIPT_MISSING", self.codes(rep))
            self.receipt.write_bytes(data)
        with self.subTest("receipt that cannot be inspected is not absent"):
            before = tree(self.dir)
            with denied([self.receipt]):
                code, rep, text = self.audit(unchanged=False)
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_RECEIPT_UNREADABLE", self.codes(rep))
            self.assertEqual(tree(self.dir), before)

    def test_changed_unreadable_linked_or_extra_assets_fail_integrity(self):
        self.installed()
        lib = self.mo2 / "mods" / self.folders["ex.lib"]
        dds, meta = lib / "textures" / "lib" / "stone.dds", lib / "meta.ini"

        def flip():
            data = bytearray(dds.read_bytes())
            data[0] ^= 1
            dds.write_bytes(bytes(data))
        cases = [("same size, other bytes", flip, "AUDIT_ASSET_CHANGED"),
                 ("other size", lambda: dds.write_bytes(dds.read_bytes() + b"x"), "AUDIT_ASSET_CHANGED"),
                 ("added file", lambda: (lib / "textures" / "added.dds").write_bytes(b"added"), "AUDIT_ASSET_ADDED"),
                 ("removed file", lambda: dds.unlink(), "AUDIT_ASSET_MISSING"),
                 ("hard link", lambda: os.link(dds, self.dir / "outside.dds"), "AUDIT_ASSET_UNPROVEN"),
                 ("identity lost", lambda: meta.write_bytes(meta.read_bytes().replace(b"candidate=ex.lib", b"candidate=ex.other")),
                  "AUDIT_META_IDENTITY_LOST")]
        for name, change, expect in cases:
            with self.subTest(name), self.kept(dds, meta):
                change()
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
                self.assertEqual((rep["audit"]["statuses"]["content_integrity"], rep["audit"]["statuses"]["loose_layer"]),
                                 ("FAIL", "NOT_EVALUATED"))
                (lib / "textures" / "added.dds").unlink(missing_ok=True)
                (self.dir / "outside.dds").unlink(missing_ok=True)
        with self.subTest("replaced folder object"):
            lib.rename(lib.with_name("aside"))
            shutil.copytree(lib.with_name("aside"), lib)
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_FOLDER_REPLACED", self.codes(rep))
            shutil.rmtree(lib)
            lib.with_name("aside").rename(lib)
        with self.subTest("absent folder"):
            lib.rename(lib.with_name("aside"))
            code, rep, text = self.audit()
            self.assertIn("AUDIT_ASSET_MISSING", self.codes(rep))
            lib.with_name("aside").rename(lib)
        with self.subTest("folder that cannot be inspected is not absent"):
            before = tree(self.dir)
            with denied([lib]):
                code, rep, text = self.audit(unchanged=False)
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_ASSET_UNREADABLE", self.codes(rep))
            self.assertEqual(tree(self.dir), before)
        with self.subTest("unreadable file"):
            with refused_open([dds]):  # at the open call, whichever reader the audit uses
                code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_ASSET_UNREADABLE", self.codes(rep))
        with self.subTest("rewritten meta.ini that keeps its identity is a gap, not a pass"), self.kept(meta):
            meta.write_bytes(meta.read_bytes().replace(b"\r\n", b"\n") + b"[installedFiles]\nsize=0\n")
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertEqual(rep["audit"]["statuses"]["content_integrity"], "METADATA_REWRITTEN")
            self.assertIn("AUDIT_META_REWRITTEN", [h["code"] for h in rep["human_actions"]])
            self.assertIn("METADATA_REWRITE_UNQUALIFIED", [g.split(":")[0] for g in rep["audit"]["gaps"]])
        with self.subTest("a folder with this installation's suffix is never adopted"):
            foreign = self.mo2 / "mods" / f"Stranger -nm-{self.iid}"
            foreign.mkdir()
            (foreign / "meta.ini").write_bytes(f"[modops]\nnewModlistInstall={self.iid}\n".encode())
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertIn(f"mods/{foreign.name}", rep["audit"]["instance"]["foreign_suffix_folders"])
            shutil.rmtree(foreign)

    def test_links_and_reparse_points_are_never_followed(self):
        self.installed()
        (self.mo2 / "overwrite").mkdir()
        lib = self.mo2 / "mods" / self.folders["ex.lib"]
        cases = [(self.mo2 / "mods", "AUDIT_TARGET_INVALID"), (self.state, "AUDIT_RECEIPT_LOCATION"),
                 (self.receipt, "AUDIT_RECEIPT_INVALID"), (self.pdir, "AUDIT_PROFILE_REPLACED"),
                 (self.pdir / "plugins.txt", "AUDIT_PROFILE_LINK"), (self.pdir / "saves", "AUDIT_PROFILE_LINK"),
                 (lib, "AUDIT_FOLDER_REPLACED"), (lib / "textures", "AUDIT_ASSET_UNPROVEN"),
                 (lib / "textures" / "lib" / "stone.dds", "AUDIT_ASSET_UNPROVEN"), (self.mo2 / "overwrite", "AUDIT_OVERWRITE_UNREADABLE")]
        for path, expect in cases:
            with self.subTest(path=str(path.relative_to(self.mo2))):
                before = tree(self.dir)
                with reparse([path]):
                    code, rep, text = self.audit(unchanged=False)
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
                self.assertEqual(tree(self.dir), before)

    def test_profile_rewrites_mo2_owns_are_benign(self):
        self.installed()
        lists = [self.pdir / n for n in ("modlist.txt", "plugins.txt", "loadorder.txt")]
        with self.kept(*lists):
            modlist = (self.pdir / "modlist.txt").read_text(encoding="utf-8").replace("\r\n", "\n")
            (self.pdir / "modlist.txt").write_bytes(b"\xef\xbb\xbf" + (modlist + "-Tools_separator\n*DLC: Dawnguard\n"
                                                                          "# a comment MO2 keeps\n").encode())
            plugins = (self.pdir / "plugins.txt").read_text(encoding="utf-8").replace("\r\n", "\n")
            (self.pdir / "plugins.txt").write_bytes((plugins + "Existing.esp\n").encode())
            (self.pdir / "loadorder.txt").write_bytes(b"Skyrim.esm\nUpdate.esm\nExisting.esp\nLib.esm\nDawnguard.esm\nUI.esp\n")
            (self.pdir / "Skyrim.ini").write_bytes(b"[General]\n")
            (self.pdir / "saves" / "qa1.ess").write_bytes(b"synthetic QA save")
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            prof = rep["audit"]["profile"]
            self.assertEqual((rep["audit"]["statuses"]["profile"], prof["disabled_entries"], prof["unmanaged_entries"]),
                             ("PASS", 2, ["DLC: Dawnguard"]))
            self.assertEqual((prof["ini_files"], prof["saves"]), ({"Skyrim.ini": "CREATED_AFTER_INSTALL"}, {"files": 1, "folders": 0}))
            self.assertIn("PROFILE_INI_UNQUALIFIED", [g.split(":")[0] for g in rep["audit"]["gaps"]])
            (self.pdir / "Skyrim.ini").unlink()
            (self.pdir / "saves" / "qa1.ess").unlink()

    def test_profile_changes_that_alter_the_trial_are_refused(self):
        self.installed()
        folders = self.folders
        ml, pl, lo, si = (self.pdir / n for n in ("modlist.txt", "plugins.txt", "loadorder.txt", "settings.ini"))
        hdr = modops.NI_LIST_HEADER + "\r\n"

        def write(path, *lines):
            return lambda: path.write_bytes((hdr + "".join(l + "\r\n" for l in lines)).encode())
        ui, lib, dll = (folders[c] for c in ("ex.ui", "ex.lib", "ex.dll"))
        cases = [("added active mod", write(ml, f"+{ui}", f"+{lib}", f"+{dll}", "+Existing Mod"), "AUDIT_PROFILE_EXTRA_ACTIVE"),
                 ("disabled trial mod", write(ml, f"+{ui}", f"-{lib}", f"+{dll}"), "AUDIT_PROFILE_MOD_NOT_ENABLED"),
                 ("changed priority", write(ml, f"+{lib}", f"+{ui}", f"+{dll}"), "AUDIT_PROFILE_PRIORITY_CHANGED"),
                 ("duplicate entry", write(ml, f"+{ui}", f"+{lib}", f"+{dll}", f"-{dll}"), "AUDIT_PROFILE_LIST_INVALID"),
                 ("added active plugin", write(pl, "*Lib.esm", "*UI.esp", "*Existing.esp"), "AUDIT_PROFILE_EXTRA_ACTIVE"),
                 ("inactive trial plugin", write(pl, "*Lib.esm", "UI.esp"), "AUDIT_PROFILE_PLUGIN_NOT_ACTIVE"),
                 ("plugin order", write(pl, "*UI.esp", "*Lib.esm"), "AUDIT_MASTER_ORDER"),
                 ("loadorder order", write(lo, "Skyrim.esm", "UI.esp", "Lib.esm"), "AUDIT_PROFILE_LOAD_ORDER_CHANGED"),
                 ("global saves", lambda: si.write_bytes(b"[General]\r\nLocalSaves=false\r\nLocalSettings=true\r\n"), "AUDIT_PROFILE_NOT_LOCAL"),
                 ("missing list", lambda: lo.unlink(), "AUDIT_PROFILE_LIST_MISSING")]
        for name, change, expect in cases:
            with self.subTest(name), self.kept(ml, pl, lo, si):
                change()
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))
        with self.subTest("plugin order also fails its own check"), self.kept(pl):
            write(pl, "*UI.esp", "*Lib.esm")()
            code, rep, text = self.audit()
            self.assertIn("AUDIT_PROFILE_LOAD_ORDER_CHANGED", self.codes(rep))
            self.assertEqual(rep["audit"]["statuses"]["plugin_order"], "FAIL")
        for name, change, expect in (("unmanaged entry", lambda: ml.write_bytes(ml.read_bytes() + b"*Unmanaged: Foreign\r\n"),
                                      "AUDIT_PROFILE_UNMANAGED"),
                                     ("unknown file", lambda: (self.pdir / "notes.txt").write_bytes(b"x"), "AUDIT_PROFILE_UNKNOWN_ENTRY")):
            with self.subTest(name), self.kept(ml):
                change()
                code, rep, text = self.audit()
                self.assertEqual((code, rep["audit"]["statuses"]["profile"]), (3, "NEEDS_HUMAN"), text)
                self.assertIn(expect, [h["code"] for h in rep["human_actions"]])
                (self.pdir / "notes.txt").unlink(missing_ok=True)

    def test_mutation_during_the_audit_fails_closed(self):
        self.installed()
        ml = self.pdir / "modlist.txt"
        dds = self.mo2 / "mods" / self.folders["ex.lib"] / "textures" / "lib" / "stone.dds"
        real = modops.audit_loose
        for name, touch, status in (("profile", lambda: ml.write_bytes(ml.read_bytes() + b"-Existing Mod\r\n"), "profile"),
                                    ("asset", lambda: dds.write_bytes(dds.read_bytes() + b"x"), "content_integrity")):
            before = tree(self.dir)
            with self.subTest(name), self.kept(ml, dds):
                def racing(*a, **kw):
                    touch()  # another process changes the trial while the audit reads it
                    return real(*a, **kw)
                with mock.patch.object(modops, "audit_loose", racing):
                    code, rep, text = self.audit(unchanged=False)
                self.assertEqual(code, 1, text)
                self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
                self.assertEqual(rep["audit"]["statuses"][status], "FAIL")
            self.assertEqual(tree(self.dir), before)  # only the test's own change, now undone; the audit wrote nothing

    def test_loose_overlaps_by_actual_priority_never_approve_differing_bytes(self):
        lib = LIB_FILES | {"Lib 1.0/textures/shared/same.dds": b"same bytes", "Lib 1.0/textures/shared/diff.dds": b"lib version",
                           "Lib 1.0/scripts/shared.pex": b"lib script", "Lib 1.0/SKSE/Plugins/shared.ini": b"[lib]\n",
                           "Lib 1.0/textures/clash": b"a file here", "Lib 1.0/Lib.bsa": b"BSA\0 synthetic container"}
        ui = ui_files(extra={"UI Mod/core/textures/shared/same.dds": b"same bytes", "UI Mod/core/textures/shared/diff.dds": b"ui version",
                             "UI Mod/core/scripts/shared.pex": b"ui script", "UI Mod/core/textures/clash/inner.dds": b"a folder there"})
        dll = DLL_FILES | {"SKSE/Plugins/shared.ini": b"[dll]\n"}
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", lib), "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": ("ex.dll-1.0.0.zip", dll)})
        (self.mo2 / "overwrite" / "textures" / "shared").mkdir(parents=True)
        (self.mo2 / "overwrite" / "textures" / "shared" / "diff.dds").write_bytes(b"generated later")
        code, rep, text = self.audit(plan=True, candidates=True)
        self.assertEqual(code, 3, text)
        audit = rep["audit"]
        self.assertEqual((audit["statuses"]["content_integrity"], audit["statuses"]["loose_layer"], audit["statuses"]["container_layer"]),
                         ("PASS", "NEEDS_HUMAN", "NOT_ANALYSED"))
        entries = {e["path"]: e for e in audit["loose_layer"]["entries"]}
        same, diff = entries["textures/shared/same.dds"], entries["textures/shared/diff.dds"]
        self.assertEqual((same["outcome"], same["winner"], same["class"]), ("IDENTICAL", "ex.ui", "textures"))
        self.assertEqual((diff["outcome"], diff["winner"]), ("DIFFERS", "ex.ui"))
        self.assertEqual(diff["ordering_evidence"], [{"winner": "ex.ui", "loser": "ex.lib", "relation": "winner-depends-on-loser"}])
        self.assertEqual([p["mod"] for p in diff["providers"]], ["ex.ui", "ex.lib"])  # actual MO2 priority, highest first
        script, ini = entries["scripts/shared.pex"], entries["SKSE/Plugins/shared.ini"]
        self.assertEqual((script["outcome"], script["class"]), ("DIFFERS", "script"))
        self.assertEqual((ini["outcome"], ini["class"], ini["winner"], ini["ordering_evidence"][0]["relation"]),
                         ("DIFFERS", "skse-config", "ex.lib", "undeclared"))
        self.assertEqual((entries["textures/clash"]["outcome"], entries["textures/clash"]["folder_in"]), ("FILE_FOLDER_CLASH", ["ex.ui"]))
        self.assertEqual((audit["loose_layer"]["identical"], audit["loose_layer"]["differing"],
                          audit["loose_layer"]["file_folder_clashes"]), (1, 3, 1))
        humans = {h["code"]: h["text"] for h in rep["human_actions"]}
        for c in ("AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH", "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_RECORDS_NOT_ANALYSED",
                  "AUDIT_OVERWRITE_ACTIVE"):
            self.assertIn(c, humans)
        self.assertIn("3 case(s)", humans["AUDIT_LOOSE_DIFFERS"])
        details = " ".join(f["detail"] for f in rep["findings"] if f["code"] == "AUDIT_LOOSE_DIFFERS")
        self.assertIn("not permission to override", details)
        self.assertEqual((audit["instance"]["overwrite_files"], audit["instance"]["overwrite_over_trial"]), (1, 1))
        self.assertIn("CONTAINERS_NOT_PARSED", [g.split(":")[0] for g in audit["gaps"]])
        self.assertIn("SCRIPT_SEMANTICS_NOT_ANALYSED", [g.split(":")[0] for g in audit["gaps"]])

    def dll_overlap(self, data, outcome):
        lib = LIB_FILES | {"Lib 1.0/SKSE/Plugins/Example.dll": data}
        self.installed(overrides={"ex.lib": SKSE_DOC}, archives=self.archives | {"ex.lib": ("ex.lib-1.0.0.zip", lib)})
        code, rep, text = self.audit(plan=True, candidates=True)
        self.assertEqual(code, 3, text)
        entry = next(e for e in rep["audit"]["loose_layer"]["entries"] if e["path"] == "SKSE/Plugins/Example.dll")
        self.assertEqual((entry["class"], entry["outcome"], entry["winner"], entry["ordering_evidence"][0]["relation"]),
                         ("skse-dll", outcome, "ex.lib", "undeclared"))
        self.assertEqual(rep["audit"]["statuses"]["loose_layer"], "IDENTICAL_OVERLAPS_ONLY" if outcome == "IDENTICAL" else "NEEDS_HUMAN")
        return rep

    def test_identical_skse_dll_overlap_is_redundant_at_the_loose_layer(self):
        rep = self.dll_overlap(skse_dll("LOADS", "Example"), "IDENTICAL")
        self.assertNotIn("AUDIT_LOOSE_DIFFERS", [h["code"] for h in rep["human_actions"]])

    def test_differing_skse_dll_overlap_needs_a_person_whatever_the_order(self):
        rep = self.dll_overlap(skse_dll("LOADS", "Other"), "DIFFERS")
        self.assertIn("AUDIT_LOOSE_DIFFERS", [h["code"] for h in rep["human_actions"]])

    def test_facts_are_derived_again_by_the_auditor_and_can_refuse(self):
        self.installed()
        real = modops.skse_plugin_info

        def later_view(path):  # a later auditor's SKSE model judges the same installed bytes differently
            return real(path) | {"verdict": "REJECT", "detail": "synthetic later verdict"}
        with mock.patch.object(modops, "skse_plugin_info", later_view):
            code, rep, text = self.audit()
        self.assertEqual(code, 1, text)
        self.assertTrue({"AUDIT_SKSE_REJECT", "AUDIT_FACTS_DIFFER"} <= set(self.codes(rep)))
        self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "PASS")
        with mock.patch.object(modops, "audit_plugin_facts", side_effect=ValueError("synthetic malformed header")):
            code, rep, text = self.audit()
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_PLUGIN_MALFORMED", self.codes(rep))

    def test_limits_and_arguments(self):
        self.installed()
        for extra in (("--max-files", "0"), ("--max-hash-mib", "0")):
            with self.subTest(extra=extra):  # refused before the report writer exists, like install-new-modlist's ranges
                code, rep, text = self.audit(*extra)
                self.assertEqual((code, rep), (1, None), text)
                self.assertIn("must be from", text)
        code, rep, text = self.audit("--max-files", "5")
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_LIMIT", self.codes(rep))


INVALIDATED_BY_INPUT = ("content_integrity", "profile", "plugin_order", "loose_layer", "container_layer", "record_layer")


class AuditRepairTests(AuditFixture):
    """Regressions for the review of the first audit slice (private-evidence/reviews/new-modlist-audit-20260929): the
    profile folder's identity at both readings, the active plugin set against the auditor's own discovery, the second
    reading of every observation the verdict rests on, strict journal events, input drift that invalidates derived
    verdicts, and a byte budget that covers every read."""

    def racing(self, change, after="audit_loose"):
        """Patch one audit step so that change() runs while the audit is between its two readings."""
        real = getattr(modops, after)

        def step(*a, **kw):
            if after == "audit_instance":
                out = real(*a, **kw)
                change()
                return out
            change()
            return real(*a, **kw)
        return mock.patch.object(modops, after, step)

    def assert_invalidated(self, rep, own, invalid=INVALIDATED_BY_INPUT):
        st = rep["audit"]["statuses"]
        self.assertEqual((rep["audit"]["result"], st[own]), ("FAIL", "FAIL"))
        for k in invalid:
            self.assertIn(st[k], ("INVALIDATED", "FAIL"), k)
            self.assertNotIn(st[k], ("PASS", "NO_OVERLAP", "IDENTICAL_OVERLAPS_ONLY", "NOT_APPLICABLE"), k)
        self.assertIn("OBSERVATIONS_INVALIDATED", [g.split(":")[0] for g in rep["audit"]["gaps"]])
        self.assertIn("diagnostics only", rep["audit"]["invalidated"]["note"])
        self.assertFalse(rep["audit"]["accepted"] or rep["audit"]["runtime_ready"] or rep["audit"]["authorizes_write"])

    # 1: the profile folder itself, before both readings

    def test_a_plain_copy_of_the_profile_put_in_its_place_during_the_audit_fails(self):
        self.installed()
        aside = self.pdir.with_name("aside-profile")

        def replace():
            self.pdir.rename(aside)
            shutil.copytree(aside, self.pdir)  # the same names, bytes and times in another folder object, persistently
        before = tree(self.dir)
        with self.racing(replace):
            code, rep, text = self.audit(unchanged=False)
        shutil.rmtree(self.pdir)
        aside.rename(self.pdir)
        self.assertEqual(tree(self.dir), before)
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
        self.assert_invalidated(rep, "profile", ("plugin_order", "loose_layer"))
        self.assertIn("another folder than the one published", json.dumps(rep["audit"]["invalidated"]))

    def test_a_junction_put_at_the_profile_during_the_audit_is_never_listed(self):
        self.installed()
        real_lstat, real_scandir, pkey = os.lstat, os.scandir, key(self.pdir)
        seen = {"junction": False, "listed_after": 0}

        def lstat(path, *a, **kw):
            st = real_lstat(path, *a, **kw)
            if seen["junction"] and key(path) == pkey:  # a persistent reparse point, modelled without a privileged link
                return os.stat_result(tuple(st)[:10], {"st_file_attributes": st.st_file_attributes | stat.FILE_ATTRIBUTE_REPARSE_POINT,
                                                       "st_reparse_tag": 0})
            return st

        def scandir(path=".", *a, **kw):
            if seen["junction"] and key(path) == pkey:
                seen["listed_after"] += 1
            return real_scandir(path, *a, **kw)
        before = tree(self.dir)
        with mock.patch.object(os, "lstat", lstat), mock.patch.object(os, "scandir", scandir), \
                self.racing(lambda: seen.update(junction=True)):
            code, rep, text = self.audit(unchanged=False)
        self.assertEqual(tree(self.dir), before)
        self.assertEqual(code, 1, text)
        self.assertEqual(seen["listed_after"], 0)  # refused before scandir could follow it
        self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
        self.assert_invalidated(rep, "profile", ("plugin_order", "loose_layer"))

    # 2: the active plugin set against the plugins found in the installed bytes

    def test_a_receipt_that_leaves_out_an_installed_plugin_cannot_make_it_inactive(self):
        self.installed()
        jp, pl = self.attempt / "journal.jsonl", self.pdir / "plugins.txt"

        def drop(r):
            ui = next(m for m in r["mods"] if m["id"] == "ex.ui")
            ui["plugins"] = [p for p in ui["plugins"] if p["name"] != "UI.esp"]
            r["load_order"] = [n for n in r["load_order"] if n != "UI.esp"]
        with self.kept(self.receipt, jp, pl):
            self.rewrite_receipt(drop, journal=True)  # receipt and journal digests agree: a consistent local forgery
            pl.write_bytes((modops.NI_LIST_HEADER + "\r\n*Lib.esm\r\nUI.esp\r\n").encode())
            code, rep, text = self.audit(plan=True, candidates=True)  # the bound originals do not list plugins
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_PLUGIN_NOT_ACTIVE", self.codes(rep))
            st = rep["audit"]["statuses"]
            self.assertEqual((st["input_integrity"], st["plan_mapping"], st["candidate_declarations"], st["plugin_order"]),
                             ("PASS", "CHECKED", "CHECKED", "FAIL"))
            self.assertEqual(rep["audit"]["plugin_order"]["installed"], ["Lib.esm", "UI.esp"])
        with self.kept(pl), self.subTest("an active plugin no verified trial mod has"):
            pl.write_bytes((modops.NI_LIST_HEADER + "\r\n*Lib.esm\r\n*UI.esp\r\n*Ghost.esp\r\n").encode())
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_PLUGIN_NOT_INSTALLED", self.codes(rep))

    # 3: every observation the verdict rests on is read again

    def test_state_folder_changes_during_the_audit_invalidate_it(self):
        self.installed()
        stray = self.state / "attempt-20260101T000000Z-deadbeef"
        begin = json.dumps({"event": "BEGIN", "schema": modops.NI_JOURNAL, "install_id": self.iid, "attempt": stray.name},
                           sort_keys=True) + "\n"
        rolled = json.dumps({"event": "ROLLED_BACK", "code": "X", "detail": "", "removed": []}, sort_keys=True) + "\n"

        def new_attempt():
            stray.mkdir()
            (stray / "journal.jsonl").write_bytes(begin.encode())  # an unresolved BEGIN-only attempt, persistently
        cases = [("a new BEGIN-only attempt", None, new_attempt),
                 ("a resolved attempt's journal loses ROLLED_BACK", begin + rolled,
                  lambda: (stray / "journal.jsonl").write_bytes(begin.encode())),
                 ("an attempt without a journal gets one (absent to present)", None,
                  lambda: (stray / "journal.jsonl").write_bytes(begin.encode()))]
        for name, journal, change in cases:
            with self.subTest(name):
                try:
                    if journal is not None or "absent" in name:
                        stray.mkdir()
                        if journal is not None:
                            (stray / "journal.jsonl").write_bytes(journal.encode())
                    code, rep, text = self.audit()  # before the change: resolved or abandoned, never unresolved
                    self.assertEqual(code, 3, text)
                    with self.racing(change):
                        code, rep, text = self.audit(unchanged=False)
                    self.assertEqual(code, 1, text)
                    self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
                    self.assertIn("input", rep["audit"]["invalidated"]["changed"])
                    self.assert_invalidated(rep, "input_integrity")
                finally:
                    shutil.rmtree(stray, ignore_errors=True)

    def test_instance_changes_during_the_audit_invalidate_it(self):
        self.installed()
        ow, ini = self.mo2 / "overwrite", self.mo2 / "ModOrganizer.ini"

        def add_overwrite():
            (ow / "textures").mkdir(parents=True, exist_ok=True)
            (ow / "textures" / "late.dds").write_bytes(b"written after the overwrite folder was read")
        cases = [("overwrite absent, then a file (after audit_instance)", "audit_instance", add_overwrite, "overwrite", ("loose_layer",)),
                 ("ModOrganizer.ini rewritten", "audit_instance", lambda: ini.write_bytes(ini.read_bytes() + b"[Settings]\r\n"), "mo2_ini",
                  ("content_integrity", "profile", "plugin_order", "loose_layer"))]
        for name, step, change, kind, invalid in cases:
            with self.subTest(name), self.kept(ini):
                try:
                    with self.racing(change, after=step):
                        code, rep, text = self.audit(unchanged=False)
                    self.assertEqual(code, 1, text)
                    self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
                    self.assertEqual(list(rep["audit"]["invalidated"]["changed"]), [kind])
                    st = rep["audit"]["statuses"]
                    self.assertEqual((rep["audit"]["result"], st["input_integrity"]), ("FAIL", "PASS"))
                    for k in invalid:
                        self.assertEqual(st[k], "INVALIDATED", k)
                    if kind == "overwrite":  # the first observation stays in the report, as a diagnostic only
                        self.assertEqual(rep["audit"]["instance"]["overwrite_files"], 0)
                finally:
                    shutil.rmtree(ow, ignore_errors=True)
        with self.subTest("an overwrite file added to a present overwrite folder"):
            try:
                ow.mkdir()
                with self.racing(add_overwrite, after="audit_instance"):
                    code, rep, text = self.audit(unchanged=False)
                self.assertEqual(code, 1, text)
                self.assertEqual(rep["audit"]["statuses"]["loose_layer"], "INVALIDATED")
            finally:
                shutil.rmtree(ow, ignore_errors=True)

    # 5: strict journal events

    def test_every_publish_inventory_in_every_attempt_is_strict(self):
        self.installed()
        other = self.state / "attempt-20260101T000000Z-deadbeef"
        other.mkdir()
        begin = {"event": "BEGIN", "schema": modops.NI_JOURNAL, "install_id": self.iid, "attempt": other.name}
        cases = [("negative size", {"files": {"meta.ini": [-1, "0" * 64]}, "dirs": []}),
                 ("invalid digest", {"files": {"meta.ini": [1, "x"]}, "dirs": []}),
                 ("unsafe path", {"files": {"../escape": [1, "0" * 64]}, "dirs": []})]
        for label, inventory in cases:
            with self.subTest(label=label):
                events = [begin, {"event": "PUBLISH", "kind": "mod", "name": self.folders["ex.ui"],
                                  "dir_id": [1, 2], "inventory": inventory},
                          {"event": "ROLLED_BACK", "code": "SYNTHETIC", "detail": "rolled back", "removed": []}]
                (other / "journal.jsonl").write_bytes(b"".join(
                    (json.dumps(event, sort_keys=True) + "\n").encode() for event in events))
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn("AUDIT_STATE_INVALID", self.codes(rep))
                self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "FAIL")
        shutil.rmtree(other)

    def test_journal_events_are_read_strictly(self):
        self.installed()
        jp = self.attempt / "journal.jsonl"
        lines = jp.read_bytes().splitlines(keepends=True)
        verified = next(i for i, l in enumerate(lines) if b'"VERIFIED"' in l)
        digest = json.loads(lines[verified])["receipt_sha256"]
        dup = ('{"event": "VERIFIED", "receipt_sha256": "' + "0" * 64 + '", "receipt_sha256": "' + digest + '"}\n').encode()

        def rec(**fields):
            return (json.dumps({"event": "RECOVERED", "removed": []} | fields, sort_keys=True) + "\n").encode()
        other = "attempt-20260101T000000Z-deadbeef"
        cases = [("duplicate key, correct digest last", lines[:verified] + [dup] + lines[verified + 1:]),
                 ("RECOVERED outside the state folder", lines[:1] + [b'{"event":"RECOVERED","attempt":"../outside","journal_sha256":"x"}\n']
                  + lines[1:]),
                 ("RECOVERED outside the state folder, otherwise well-formed",
                  lines[:1] + [rec(attempt="../outside", journal_sha256="0" * 64)] + lines[1:]),
                 ("RECOVERED with a malformed digest", lines[:1] + [rec(attempt=other, journal_sha256="x")] + lines[1:]),
                 ("RECOVERED of its own attempt", lines[:1] + [rec(attempt=self.attempt.name, journal_sha256="0" * 64)] + lines[1:]),
                 ("RECOVERED after PUBLISH", lines[:2] + [rec(attempt=other, journal_sha256="0" * 64)] + lines[2:]),
                 ("RECOVERED without its removed list", lines[:1] + [b'{"event": "RECOVERED", "attempt": "' + other.encode()
                                                                     + b'", "journal_sha256": "' + b"0" * 64 + b'"}\n'] + lines[1:]),
                 ("an unknown field", lines[:-1] + [lines[-1].replace(b'{"event"', b'{"extra": 1, "event"')]),
                 ("an unknown BEGIN field", [lines[0].replace(b'{"attempt"', b'{"adopt": true, "attempt"')] + lines[1:]),
                 ("NaN", lines[:-1] + [lines[-1].replace(b'{"event"', b'{"n": NaN, "event"')]),
                 ("an empty line", lines[:2] + [b"\n"] + lines[2:])]
        for name, content in cases:
            with self.subTest(name), self.kept(jp):
                jp.write_bytes(b"".join(content))
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn("AUDIT_STATE_INVALID", self.codes(rep))
                self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "FAIL")
        stray = self.state / other
        begin = (json.dumps({"event": "BEGIN", "schema": modops.NI_JOURNAL, "install_id": self.iid, "attempt": other},
                            sort_keys=True) + "\n").encode()
        with self.subTest("a RECOVERED record naming another journal's bytes"), self.kept(jp):
            stray.mkdir()
            (stray / "journal.jsonl").write_bytes(begin)
            jp.write_bytes(b"".join(lines[:1] + [rec(attempt=other, journal_sha256="0" * 64)] + lines[1:]))
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_STATE_INVALID", self.codes(rep))
        with self.subTest("a RECOVERED record naming exactly its journal resolves it"), self.kept(jp):
            jp.write_bytes(b"".join(lines[:1] + [rec(attempt=other, journal_sha256=hashlib.sha256(begin).hexdigest())] + lines[1:]))
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertEqual(rep["audit"]["state"]["recovered"], {other: self.attempt.name})
        shutil.rmtree(stray, ignore_errors=True)
        with self.subTest("a RECOVERED record of an attempt that is not there proves nothing"), self.kept(jp):
            jp.write_bytes(b"".join(lines[:1] + [rec(attempt=other, journal_sha256="0" * 64)] + lines[1:]))
            code, rep, text = self.audit()
            self.assertEqual(code, 3, text)
            self.assertIn("AUDIT_RECOVERY_UNREFERENCED", self.codes(rep))

    def test_a_recovery_the_installer_wrote_is_read_as_resolved(self):
        self.build()
        real, calls = modops.ni_rename, []

        def crash(src, dest):  # the process stops after publishing one folder and records nothing more
            calls.append(dest)
            if len(calls) == 2:
                raise modops.ModopsError("SYNTHETIC_STOP", "the process stops here")
            return real(src, dest)
        with mock.patch.object(modops, "ni_rename", crash), mock.patch.object(modops, "ni_after_failure", lambda *a: None):
            code, _, text = self.install()
        self.assertEqual(code, 1, text)
        code, _, text = self.install()  # the next run recovers the interrupted attempt and records RECOVERED
        self.assertEqual(code, 0, text)
        self.iid = self.install_id()
        self.state = self.mo2 / "modops" / "new-installs" / self.iid
        self.receipt = self.state / "receipt.json"
        self.folders, self.profile = self.names()
        self.pdir = self.mo2 / "profiles" / self.profile
        attempt = json.loads(self.receipt.read_text(encoding="utf-8"))["attempt"]
        interrupted = next(p.name for p in self.state.iterdir() if p.is_dir() and p.name != attempt)
        self.assertIn(b'"RECOVERED"', (self.state / attempt / "journal.jsonl").read_bytes())
        code, rep, text = self.audit(plan=True, candidates=True)
        self.assertEqual(code, 3, text)
        self.assertEqual(rep["audit"]["state"]["recovered"], {interrupted: attempt})
        self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "PASS")

    # 6: input drift is input_integrity FAIL, and what rests on it is invalidated

    def test_input_drift_fails_input_integrity_and_invalidates_the_layers(self):
        self.installed()
        jp = self.attempt / "journal.jsonl"
        plan = self.dir / "plan.json"
        for name, path, extra in (("receipt", self.receipt, {}), ("journal", jp, {}), ("original plan", plan, {"plan": True})):
            with self.subTest(name), self.kept(path):
                with self.racing(lambda path=path: path.write_bytes(path.read_bytes() + b" ")):
                    code, rep, text = self.audit(unchanged=False, **extra)
                self.assertEqual(code, 1, text)
                self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
                self.assert_invalidated(rep, "input_integrity")
                if extra:
                    self.assertEqual(rep["audit"]["statuses"]["plan_mapping"], "INVALIDATED")
                self.assertEqual(rep["audit"]["invalidated"]["statuses_before"]["input_integrity"], "PASS")

    # 7: every read is charged against --max-hash-mib before it is read

    def test_the_byte_budget_covers_profile_files_before_they_are_read(self):
        self.installed()
        archives = self.pdir / "archives.txt"
        archives.write_bytes(b"x" * (2 << 20))  # a file MO2 itself keeps in a profile, larger than the whole budget
        patch, log = opened([archives])
        with patch:
            code, rep, text = self.audit("--max-hash-mib", "1")
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_LIMIT", self.codes(rep))
        self.assertEqual((log["opens"], log["read"]), ([], 0))  # refused before it was opened, not after reading it
        with self.subTest("each reading is charged"):
            archives.write_bytes(b"x" * (600 << 10))  # fits once, not twice
            patch, log = opened([archives])
            with patch:
                code, rep, text = self.audit("--max-hash-mib", "1")
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_LIMIT", self.codes(rep))
            self.assertEqual((len(log["opens"]), log["read"]), (1, 600 << 10))
            self.assertEqual((rep["audit"]["result"], rep["audit"]["statuses"]["profile"]), ("FAIL", "FAIL"))
        with self.subTest("the same trial with enough budget"):
            code, rep, text = self.audit("--max-hash-mib", "4")
            self.assertEqual(code, 3, text)
        archives.unlink()

    def test_growth_and_read_failures_while_reading(self):
        self.installed()
        ml = self.pdir / "modlist.txt"
        dds = self.mo2 / "mods" / self.folders["ex.lib"] / "textures" / "lib" / "stone.dds"

        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (1 << 20))
        for name, path, when in (("a profile file grows before it is read", ml, "open"),
                                 ("a profile file grows while it is read", ml, "read"),
                                 ("an installed file grows before it is read", dds, "open"),
                                 ("an installed file grows while it is read", dds, "read")):
            with self.subTest(name), self.kept(path):
                size = path.stat().st_size
                patch, log = opened([path], grow if when == "open" else None, grow if when == "read" else None)
                with patch:
                    code, rep, text = self.audit(unchanged=False)
                self.assertEqual(code, 1, text)
                self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
                self.assertEqual(len(log["opens"]), 1)
                self.assertLessEqual(log["read"], size)  # never read past the size it was charged for
                if path == dds:  # an installed file: content integrity fails and the audit goes on
                    self.assertEqual((rep["audit"]["result"], rep["audit"]["statuses"]["content_integrity"]), ("FAIL", "FAIL"))
                else:  # the profile's first reading: the audit stops
                    self.assertEqual(rep["audit"]["result"], "STOPPED")
        with self.subTest("a profile file that cannot be read"), refused_open([ml]):
            code, rep, text = self.audit()
            self.assertEqual(code, 1, text)
            self.assertIn("AUDIT_PROFILE_UNREADABLE", self.codes(rep))

    def test_plugin_growth_is_read_only_within_the_charged_verified_size(self):
        self.installed()
        plugin = next((self.mo2 / "mods" / self.folders["ex.ui"]).glob("*.esp"))
        size = plugin.stat().st_size

        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (2 << 20))
        patch, log = opened([plugin], grow)
        before = tree(self.dir)
        with self.kept(plugin), patch:
            code, rep, text = self.audit("--max-hash-mib", "1", unchanged=False)
        self.assertEqual(tree(self.dir), before)
        self.assertEqual(len(log["opens"]), 1)
        self.assertEqual(log["read"], 0)  # the changed size is caught before reading; none of the added bytes are consumed
        self.assertLessEqual(log["read"], size)
        self.assertLess(log["read"], 1 << 20)
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
        self.assertEqual(rep["audit"]["statuses"]["content_integrity"], "FAIL")

    def test_facts_come_only_from_the_bytes_just_verified(self):
        self.installed()
        dll = self.mo2 / "mods" / self.folders["ex.dll"] / "SKSE" / "Plugins" / "Example.dll"
        st0 = dll.stat()

        def swap():  # after verification, before the facts are read: other bytes, the same size and time
            data = bytearray(dll.read_bytes())
            data[-1] ^= 1
            dll.write_bytes(bytes(data))
            os.utime(dll, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        with self.kept(dll), self.racing(swap, after="audit_profile"):
            code, rep, text = self.audit(unchanged=False)
        self.assertEqual(code, 1, text)
        self.assertIn("AUDIT_SNAPSHOT_CHANGED", self.codes(rep))
        self.assert_invalidated(rep, "content_integrity", ("plugin_order", "loose_layer", "container_layer", "record_layer"))


class AuditReportGuardTests(AuditFixture):
    def argv(self, report, receipt=None, extra=()):
        return ["--report", str(report), "audit-new-trial", "--target-mo2", str(self.mo2), "--receipt", str(receipt or self.receipt),
                *extra]

    def test_report_aliases_and_protected_roots_are_refused_before_any_write(self):
        self.installed()
        (self.dir / "ev" / "owner.txt").write_bytes(b"owner file")
        os.link(self.dir / "ev" / "owner.txt", self.dir / "ev" / "linked.json")
        other = make_mo2(self.dir / "other-mo2")
        cases = [str(self.dir / "plan.json"), str(self.dir / "c.json"), str(self.dir / "ev" / "linked.json"),
                 str(self.mo2 / "profiles" / "QA" / "r.json"), str(self.pdir / "audit.json"), str(self.state / "audit.json"),
                 str(self.dir / "Game" / "Data" / "r.json"), str(self.dir / "cache" / "r.json"), str(other / "r.json"),
                 "\\\\?\\" + str(self.dir / "ev" / "r.json"), str(self.dir / "ev" / "r.json:stream"),
                 str(self.dir / "ev" / "r.json."), str(self.dir / "ev" / "r.txt")]
        whole = tree(self.dir)
        for report in cases:
            with self.subTest(report=report):
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = run(self.argv(report, extra=("--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"))))
                self.assertEqual(code, 1, err.getvalue())
                self.assertTrue(err.getvalue().strip())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(tree(self.dir), whole)

    def test_oversized_modorganizer_ini_is_charged_before_malformed_receipt_or_report(self):
        self.installed()
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_bytes(b"; synthetic comment\\n" + b";" * (2 << 20))
        self.receipt.write_bytes(b"{")
        report = self.dir / "ev" / "must-not-be-written.json"
        patch, log = opened([ini])
        err = io.StringIO()
        with patch, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(self.argv(report, extra=("--max-hash-mib", "1")))
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn("cannot be safely read", err.getvalue())
        self.assertEqual((len(log["opens"]), log["read"]), (0, 0))
        self.assertFalse(report.exists())  # neither valid nor malformed receipts can enable the report writer

    def test_modorganizer_ini_consumes_the_audit_budget_before_receipt_reads(self):
        self.installed()
        ini = self.mo2 / "ModOrganizer.ini"
        report = self.dir / "ev" / "budget-exhausted.json"
        data = b";" * ((1 << 20) - (16 << 10))
        ini.write_bytes(data)
        self.receipt.write_bytes(b"{" + b" " * (32 << 10))
        patch, log = opened([ini])
        err = io.StringIO()
        with patch, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(self.argv(report, extra=("--max-hash-mib", "1")))
        self.assertEqual(code, 1, err.getvalue())
        self.assertTrue(report.is_file())
        rep = json.loads(report.read_text(encoding="utf-8"))
        self.assertIn("AUDIT_LIMIT", [f["code"] for f in rep["findings"]])
        self.assertEqual((len(log["opens"]), log["read"]), (1, len(data)))
        self.assertLess(log["read"], 1 << 20)
        report.unlink()

    def test_uninspectable_markers_and_roots_refuse_even_with_a_malformed_receipt(self):
        self.installed()
        original = self.receipt.read_bytes()
        for marker_name in ("SkyrimSE.exe", "ModOrganizer.ini", modops.ACQ_CACHE_MARKER, "mods", "profiles"):
            root = self.dir / ("unknown-" + marker_name.replace(".", "-"))
            (root / "Data").mkdir(parents=True)
            if marker_name in ("mods", "profiles"):
                (root / "mods").mkdir()
                (root / "profiles").mkdir()
            else:
                (root / marker_name).write_bytes(b"synthetic marker")
            rp = root / "Data" / "owner.json"
            rp.write_bytes(b'{"owner": true}')
            for malformed in (False, True):
                with self.subTest(marker=marker_name, malformed=malformed):
                    self.receipt.write_bytes(b"{" if malformed else original)
                    before = tree(self.dir)
                    err = io.StringIO()
                    with denied([root / marker_name]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                        code = run(self.argv(rp))
                    self.assertEqual(code, 1, err.getvalue())
                    self.assertIn("ancestry cannot be inspected", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    self.assertEqual(tree(self.dir), before)
                    self.assertEqual(rp.read_bytes(), b'{"owner": true}')
        self.receipt.write_bytes(original)
        with self.subTest("an implicit root that cannot be inspected"):
            before = tree(self.dir)
            err = io.StringIO()
            with denied([self.dir / "Game"]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = run(self.argv(self.dir / "ev" / "audit.json"))
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("cannot be inspected", err.getvalue())
            self.assertEqual(tree(self.dir), before)

    def test_report_keeps_logical_instance_ancestry_after_resolution(self):
        self.installed()
        other = make_mo2(self.dir / "other-instance")
        rp = other / "mods" / "redirect" / "owner.json"
        rp.parent.mkdir()
        rp.write_bytes(b'{"owner": true}')
        outside = self.dir / "outside" / "owner.json"
        outside.parent.mkdir()
        outside.write_bytes(b'{"outside_owner": true}')
        original_resolve = Path.resolve

        def resolve(path, *a, **kw):  # an outward junction, modelled without a privileged link
            return outside if path == rp else original_resolve(path, *a, **kw)
        before = tree(self.dir)
        err = io.StringIO()
        with mock.patch.object(Path, "resolve", resolve), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(self.argv(rp))
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn("MO2 instance", err.getvalue())
        self.assertEqual(tree(self.dir), before)

    def markerless_roots(self):
        """Synthetic formal-baseline and My Games folders in the temporary folder (no marker file in or above them), set
        as the protected roots for the duration of the patch."""
        formal = self.dir / "formal" / "runtime-preflight"
        games = self.dir / "Docs" / "My Games" / "Skyrim Special Edition"
        for root in (formal, games):
            (root / "redirect").mkdir(parents=True)
            (root / "redirect" / "owner.json").write_bytes(b'{"owner": true}')
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(modops, "FORMAL_BASELINE", formal / "FORMAL-SAVES.json"))
        stack.enter_context(mock.patch.object(modops, "documents_dir", lambda: self.dir / "Docs"))
        return stack, formal, games

    def refused(self, argv, redirect, text):
        """Run argv with the given {logical path: resolved path} redirections (an outward junction or an alias, modelled
        without a privileged link); the report must be refused before anything is written."""
        original_resolve = Path.resolve

        def resolve(path, *a, **kw):
            return redirect.get(path) or original_resolve(path, *a, **kw)
        before = tree(self.dir)
        err = io.StringIO()
        with mock.patch.object(Path, "resolve", resolve), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(argv)
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn(text, err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
        self.assertEqual(tree(self.dir), before)

    def test_markerless_protected_roots_keep_their_boundary_through_outward_junctions(self):
        self.installed()
        original = self.receipt.read_bytes()
        outside = self.dir / "outside" / "owner.json"
        outside.parent.mkdir()
        outside.write_bytes(b'{"outside_owner": true}')
        stack, formal, games = self.markerless_roots()
        with stack:
            for root, text in ((formal, "formal saves baseline folder"), (games, "saves and settings folder")):
                rp = root / "redirect" / "owner.json"
                for malformed in (False, True):
                    with self.subTest(root=root.name, malformed=malformed):
                        self.receipt.write_bytes(b"{" if malformed else original)
                        self.refused(self.argv(rp), {rp: outside, rp.parent: outside.parent}, text)
            with self.subTest("an alias spelling above the junction (an 8.3 short name, modelled)"):
                self.receipt.write_bytes(original)
                alias = self.dir / "FORMAL~1"
                (alias / "redirect").mkdir(parents=True)
                rp = alias / "redirect" / "owner.json"
                rp.write_bytes(b'{"owner": true}')
                self.refused(self.argv(rp), {alias: formal, rp.parent: outside.parent, rp: outside}, "formal saves baseline folder")
            with self.subTest("install-new-modlist shares the guard"):
                rp = formal / "redirect" / "owner.json"
                argv = ["--report", str(rp), "install-new-modlist", "--manifest", str(self.dir / "acq.json"), "--plan",
                        str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                        "--hardware", str(self.dir / "h.json"), "--target-mo2", str(self.mo2), "--trial", "Trial B",
                        # S6a: install names a seal before any path work; a well-formed (unverified) one lets this case keep pinning the report guard
                        "--sealed-root", str(self.dir / "no-such-seal-root"), "--seal-sha256", "a" * 64]
                self.refused(argv, {rp: outside, rp.parent: outside.parent}, "formal saves baseline folder")
        self.receipt.write_bytes(original)
        code, rep, text = self.audit()  # an ordinary report outside every root is still written
        self.assertEqual(code, 3, text)

    def test_malformed_receipt_is_reported_outside_without_traceback(self):
        self.installed()
        for data, expect in ((b"{", "AUDIT_RECEIPT_INVALID"), (b"\xff\xfe", "AUDIT_RECEIPT_INVALID"),
                             (b'{"schema": "modops.new-modlist-install.v1"}\n', "AUDIT_RECEIPT_INVALID")):
            with self.subTest(data=data), self.kept(self.receipt):
                self.receipt.write_bytes(data)
                code, rep, text = self.audit()
                self.assertEqual(code, 1, text)
                self.assertIn(expect, self.codes(rep))


class AuditUnitTests(unittest.TestCase):
    def test_declared_conflicts_families_and_skse_declarations(self):
        rep = modops.StageReport("t")
        modops._REPORTS.append(rep)
        try:
            notes = modops._AuditNotes()
            facts = {"a": {"skse": [], "plugins": []}, "b": {"skse": [{"file": "SKSE/Plugins/x.dll"}], "plugins": []}}
            cands = {"a": {"family": "f", "skse": {"plugins": False}, "conflicts": [{"candidate": "b", "reason": "r"}]},
                     "b": {"family": "f", "skse": {"plugins": False}, "conflicts": []}}
            modops.audit_declarations({"candidates": cands}, facts, notes)
        finally:
            modops._REPORTS.remove(rep)
        codes = [f["code"] for f in rep.findings]
        self.assertEqual(sorted(codes), ["AUDIT_DECLARATION_MISMATCH", "AUDIT_DECLARED_CONFLICT", "AUDIT_DECLARED_CONFLICT"])

    def test_classes_name_scripts_and_native_code_explicitly(self):
        for rel, cls in (("SKSE/Plugins/a.dll", "skse-dll"), ("SKSE/Plugins/a.ini", "skse-config"), ("scripts/a.pex", "script"),
                         ("Scripts/Source/a.psc", "script"), ("a.esp", "plugin"), ("a.bsa", "container"), ("textures/a.dds", "textures"),
                         ("interface/translations/a.txt", "interface"), ("a.json", "config"), ("x/a.dll", "native"), ("a.bin", "other")):
            self.assertEqual(modops.audit_class(rel), cls, rel)


class GenerationInputDiagnosticTests(unittest.TestCase):
    """The generation-input diagnostics of the audit report: the container blockers of `audit_generation_inputs`, the overlap truncation
    of `audit_loose` and the truncation notice of `_AuditNotes.close`. They moved here from the retired materializer gate tests (MIN-2b,
    repair round 1): the gate that consumed these diagnostics is gone, the diagnostics are part of the kept audit report. Every expected
    number and text is the one of the retired tests; the fixtures are built from receipt-shaped dictionaries and need neither the gate
    nor an installed trial."""

    @staticmethod
    def blocker(folder, rel):
        return (f"container input unresolved: {folder}/{rel}; "
                "archive contents are not inventoried as loose generator inputs")

    def setUp(self):
        self.receipt = {"mods": [
            {"folder": "First", "inventory": {"files": {"fOo.BsA": [0, "0" * 64], "meshes/a.hkx": [0, "0" * 64]}}},
            {"folder": "Second", "inventory": {"files": {"Bar.bsa": [0, "0" * 64]}}},
        ], "modlist_priority": ["First", "Second"]}
        self.nested = modops.StageReport("audit-new-trial")

    def verified(self):
        return [{"id": str(i), "folder": mod["folder"], "inventory": mod["inventory"]["files"],
                 "dirs": mod["inventory"].get("dirs", [])} for i, mod in enumerate(self.receipt["mods"])]

    def use_many_containers(self, *, extra=()):
        files = {f"Archive{i:03}.bsa": [0, "0" * 64] for i in range(125)}
        files.update({rel: [0, "0" * 64] for rel in extra})
        self.receipt["mods"][0]["inventory"]["files"] = files
        self.receipt["mods"][1]["inventory"]["files"] = {}
        verified = [{"id": f"m{i}", "folder": mod["folder"], "inventory": mod["inventory"]["files"], "dirs": []}
                    for i, mod in enumerate(self.receipt["mods"])]
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], self.receipt["modlist_priority"])
        self.assertEqual(len(gi["blockers"]), 100)
        self.assertEqual(gi["blocker_count"], gi["container_blocker_count"] + gi["other_blocker_count"])
        return gi

    def use_loose_files(self, first, second):
        for mod, files in zip(self.receipt["mods"], (first, second)):
            mod["inventory"] = {"files": files, "dirs": []}
        return self.verified()

    def test_more_than_100_containers_keep_exact_counts_and_a_truncated_display(self):
        gi = self.use_many_containers()
        self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (125, 125, 0))

    def test_a_container_hidden_beyond_the_display_cap_is_still_counted(self):
        for rel in ("zzz.ba2", "zzz.BA2", "zzz/Hidden.bsa", "zzz/Hidden.BSA", "zzz\\Hidden.bsa"):
            with self.subTest(rel=rel):
                gi = self.use_many_containers(extra=(rel,))
                self.assertEqual(gi["container_blocker_count"], 126)
                self.assertEqual(gi["other_blocker_count"], 0)
                self.assertNotIn(self.blocker("First", rel), gi["blockers"])

    def test_another_blocker_hidden_beyond_the_display_cap_is_still_counted(self):
        gi = self.use_many_containers(extra=("Pandora_Engine/mod/Code/blob.unknown",))
        self.assertEqual((gi["container_blocker_count"], gi["other_blocker_count"]), (125, 1))
        self.assertTrue(all(item.startswith("container input unresolved: ") for item in gi["blockers"]))

    def test_a_differing_top_level_bsa_is_a_container_blocker_of_both_providers(self):
        verified = self.use_loose_files({"Foo.bsa": [1, "0" * 64]}, {"Foo.bsa": [1, "1" * 64]})
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], ["First", "Second"])
        self.assertEqual((gi["container_blocker_count"], gi["other_blocker_count"]), (2, 0))

    def test_more_than_100_candidates_without_collisions_are_counted_and_truncated(self):
        for packed in (False, True):
            with self.subTest(packed=packed):
                files = {f"meshes/{n:03}.hkx": [1, "0" * 64] for n in range(125)}
                if packed:
                    files["Foo.bsa"] = [0, "0" * 64]
                self.receipt["mods"][0]["inventory"]["files"] = files
                self.receipt["mods"][1]["inventory"]["files"] = {}
                verified = [{"id": "first", "folder": "First", "inventory": files, "dirs": []}]
                gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], ["First", "Second"])
                self.assertEqual((gi["input_candidate_count"], len(gi["input_candidates"])), (125, 100))
                self.assertEqual(gi["truncated_lists"], ["candidate"])
                self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]),
                                 (int(packed), int(packed), 0))

    def test_exactly_100_candidates_are_listed_in_full_and_are_not_a_truncation(self):
        files = {f"meshes/{n:03}.hkx": [1, "0" * 64] for n in range(modops.AUDIT_SHOWN)}
        verified = [{"id": "first", "folder": "First", "inventory": files, "dirs": []}]
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], ["First", "Second"])
        self.assertEqual((gi["input_candidate_count"], len(gi["input_candidates"])), (100, 100))
        self.assertEqual(gi["truncated_lists"], [])

    def test_a_hidden_out_of_scope_collision_is_a_per_item_blocker_whatever_the_overlap_display_cap(self):
        # A real overlap beyond the actual display cap, not a fabricated truncation flag.
        common = {f"aaa/{n:05}.txt": [1, "0" * 64] for n in range(modops.AUDIT_OVERLAPS)}
        path = "zzz/walk.hkx"
        verified = []
        for i, mod in enumerate(self.receipt["mods"]):
            mod["inventory"]["files"] = common | {path: [1, str(i) * 64]}
            verified.append({"id": str(i), "folder": mod["folder"], "inventory": mod["inventory"]["files"], "dirs": []})
        sections = []
        for cap in (modops.AUDIT_OVERLAPS, modops.AUDIT_OVERLAPS + 1):
            with mock.patch.object(modops, "AUDIT_OVERLAPS", cap), mock.patch.object(modops, "report", return_value=modops.StageReport("test")):
                loose = modops.audit_loose(verified, {"0": set(), "1": set()}, modops._AuditNotes())
            self.assertEqual(loose["overlaps"], len(common) + 1)
            self.assertEqual(loose["listed_all"], cap > len(common))
            self.assertEqual(any(row["path"] == path for row in loose["entries"]), cap > len(common))
            gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
            self.assertEqual(gi["loose_input_collisions"], [{"path": path, "outcome": "DIFFERS", "providers": ["First", "Second"]}])
            self.assertEqual(gi["loose_input_collision_count"], 1)
            self.assertEqual(gi["blockers"], [f"differing loose generator-input collision unresolved: {path}"])
            self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (1, 0, 1))
            self.assertEqual(gi["truncated_lists"], [])
            sections.append(gi)
        self.assertEqual(sections[0], sections[1])

    def test_a_truncated_overlap_listing_is_announced_and_its_hidden_differences_are_counted(self):
        for case, path in (("relevant", "meshes/hidden.txt"), ("excluded", "meshes/hidden.nif"),
                           ("identical", "meshes/hidden.txt")):
            with self.subTest(case=case):
                nested = modops.StageReport("audit-new-trial")
                common = {"aaa/identical.txt": [1, "0" * 64]}
                verified = self.use_loose_files(common | {path: [1, "0" * 64]},
                                               common | {path: [1, ("0" if case == "identical" else "1") * 64]})
                with mock.patch.object(modops, "AUDIT_OVERLAPS", 1), mock.patch.object(modops, "report", return_value=nested):
                    notes = modops._AuditNotes()
                    loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
                    notes.close()
                self.assertEqual(loose["overlaps"], 2)
                self.assertFalse(loose["listed_all"])
                self.assertEqual([row["path"] for row in loose["entries"]], ["aaa/identical.txt"])
                self.assertIn("AUDIT_OVERLAPS_TRUNCATED", [row["code"] for row in nested.findings])
                self.assertEqual(loose["differing"], int(case != "identical"))
                self.assertEqual(bool(nested.human_actions), case != "identical")
                gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
                self.assertEqual((gi["blocker_count"], gi["other_blocker_count"]), (0, 0))

    def test_an_excluded_animationdata_difference_remains_a_generation_blocker(self):
        path = "meshes/animationdata/x.nif"
        verified = self.use_loose_files({path: [1, "0" * 64]}, {path: [1, "1" * 64]})
        with mock.patch.object(modops, "report", return_value=self.nested):
            notes = modops._AuditNotes()
            loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
            notes.close()
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
        self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (1, 0, 1))
        self.assertEqual(gi["blockers"], [f"differing loose generator-input collision unresolved: {path}"])

    def test_the_notes_close_counts_every_finding_and_announces_the_truncation_with_its_subject(self):
        # _AuditNotes.close emits a subject-bound truncation warning (overlap-relevance R3).
        count = 125
        self.assertGreater(count, modops.AUDIT_SHOWN)
        verified = self.use_loose_files(*({f"meshes/{n:03}.nif": [1, str(i) * 64] for n in range(count)} for i in range(2)))
        with mock.patch.object(modops, "report", return_value=self.nested):
            notes = modops._AuditNotes()
            loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
            counts = notes.close()
        self.assertEqual(counts, {"AUDIT_LOOSE_DIFFERS": count})
        self.assertEqual(loose["differing"], count)
        notice, = [row for row in self.nested.findings if row["code"] == "AUDIT_FINDINGS_TRUNCATED"]
        self.assertEqual((notice["severity"], notice["subject"]), ("warn", "AUDIT_LOOSE_DIFFERS"))
        self.assertEqual(notice["detail"], "125 findings, the first 100 are listed; the audit section counts all of them")
        self.assertEqual(sum(row["code"] == "AUDIT_LOOSE_DIFFERS" for row in self.nested.findings), modops.AUDIT_SHOWN)
        self.assertEqual([row["code"] for row in self.nested.human_actions], ["AUDIT_LOOSE_DIFFERS"])
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
        self.assertEqual((gi["blocker_count"], gi["other_blocker_count"]), (0, 0))

    def test_the_notes_close_announces_nothing_up_to_the_display_cap(self):
        verified = self.use_loose_files(*({f"meshes/{n:03}.nif": [1, str(i) * 64] for n in range(modops.AUDIT_SHOWN)} for i in range(2)))
        with mock.patch.object(modops, "report", return_value=self.nested):
            notes = modops._AuditNotes()
            modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
            counts = notes.close()
        self.assertEqual(counts, {"AUDIT_LOOSE_DIFFERS": modops.AUDIT_SHOWN})
        self.assertNotIn("AUDIT_FINDINGS_TRUNCATED", [row["code"] for row in self.nested.findings])


if __name__ == "__main__":
    unittest.main()
