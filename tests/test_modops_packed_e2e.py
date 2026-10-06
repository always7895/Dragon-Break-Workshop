"""Packed pipelines through real CLI commands, with real NTFS-uppercase ni_key.

Only invented archives, receipt-bound installed trials and private temporary outputs.
No model, network, native generator, live MO2, game or runtime-acceptance claim.
Run from tests/: python -B -m unittest test_modops_packed_e2e
"""
import contextlib
import hashlib
import io
import json
import os
import unittest
from unittest import mock

from mo2fixture import modops, run, tree_hashes
from test_modops_materialize import MatFixture
from test_modops_newinstall import DLL_FILES, tes4, ui_files
from test_modops_packed import COMPLETE_INI, TRANSLATION, synthetic_bsa
from test_modops_zhtw import RULES


MODEL = "skyrim-se-archive-precedence.v1"
BEHAVIOR = "meshes/actors/character/behaviors/x.hkx"
SOURCE_ROWS = {"$FooOpen": "Open", "$FooTake": "Take all", "$FooEnable": "Enable"}
TARGET_ROWS = {"$FooOpen": "開啟", "$FooTake": "全部拿取", "$FooEnable": "啟用"}
TABLE = b"\xff\xfe" + (
    "; synthetic packed translation\r\n"
    + "".join(key + "\t" + value + "\r\n" for key, value in SOURCE_ROWS.items())
    + "$FooNumber\t123\r\n"
).encode("utf-16-le")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class PackedE2EFixture(MatFixture):
    def setUp(self):
        super().setUp()  # offline network/native sentinels and a synthetic MO2
        self.rules = self.dir / "translation-rules.json"
        self.rules.write_text(json.dumps(RULES, ensure_ascii=False), encoding="utf-8")
        baseline = self.dir / "formal-baseline.json"
        baseline.write_text(json.dumps({"roots": [str(self.mo2 / "profiles" / "Formal" / "saves")]}),
                            encoding="utf-8")
        guard = mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1",
                                            "MODOPS_FORMAL_SAVES_BASELINE": str(baseline)})
        guard.start()
        self.addCleanup(guard.stop)

    def install(self, *extra, **kwargs):
        # Bind a complete, explicitly empty archive-list INI through the real installer.
        ini = self.dir / "Skyrim.ini"
        ini.write_bytes(COMPLETE_INI)
        return super().install("--ini-file", str(ini), *extra, **kwargs)

    def packed_trial(self, members, *, version=105, compressed=False):
        self.archive = synthetic_bsa(members, version=version, compressed=compressed)
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        # Minimal variant of MatFixture.trial: Foo is the sole plugin, so unrelated
        # record-override diagnostics cannot mask the packed-input behavior.
        self.installed(archives={
            "ex.lib": ("ex.lib-1.0.0.zip", {"Lib 1.0/Foo.esp": tes4(), "Lib 1.0/Foo.bsa": self.archive}),
            "ex.ui": ("ex.ui-1.0.0.zip", ui),
            "ex.dll": ("ex.dll-1.0.0.zip", DLL_FILES),
        })
        self.out = self.dir / "private-inputs"
        receipt = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.assertEqual(receipt["load_order"], ["Foo.esp"])
        self.assertIn("*Foo.esp", (self.pdir / "plugins.txt").read_text(encoding="utf-8"))
        self.assertEqual((self.pdir / "Skyrim.ini").read_bytes(), COMPLETE_INI)
        catalogue = json.loads((self.dir / "c.json").read_text(encoding="utf-8"))
        rights = next(row["rights"] for row in catalogue["candidates"] if row["id"] == "ex.lib")
        self.assertEqual((rights["modify"], rights["translate"]), ("allowed", "allowed"))
        self.assertTrue(rights["evidence"])
        provider = self.mo2 / "mods" / self.folders["ex.lib"]
        self.assertEqual((provider / "Foo.bsa").read_bytes(), self.archive)
        for member in members:
            self.assertFalse((provider / member).exists(), "fixture must not supply a loose fallback")
        self.assertEqual(modops.ni_key(TRANSLATION.split("/")), TRANSLATION.upper())
        self.before = tree_hashes(self.mo2)
        self.addCleanup(self.assert_trial_unchanged)

    def assert_trial_unchanged(self):
        self.assertEqual(tree_hashes(self.mo2), self.before, "CODE DEFECT: private pipeline changed its source trial")
        self.native.assert_not_called()

    def localization(self, name, *, options=(), queue=None, translated=None):
        root, report = self.dir / name, self.dir / "ev" / (name + ".json")
        command = "export-trial-localization" if queue is None else "build-trial-localization"
        argv = ["--rules", str(self.rules), "--report", str(report), command,
                "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--candidates", str(self.dir / "c.json"), "--plan", str(self.dir / "plan.json"),
                "--translation-rules", str(self.rules), "--out-root", str(root),
                "--max-hash-mib", "1024", "--execute", *options]
        if queue is not None:
            argv += ["--queue-root", str(queue), "--translated", str(translated)]
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = run(argv)
        diagnostic = output.getvalue() + (report.read_text(encoding="utf-8") if report.is_file() else "no report")
        self.assertEqual(code, 0 if queue is None else 3,
                         "CODE DEFECT: " + command + " failed its expected completion status\n" + diagnostic)
        self.assertTrue((root / "manifest.json").is_file(), "CODE DEFECT: no published localization manifest\n" + diagnostic)
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        stage = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(stage["trial_localization"], manifest)
        self.assertEqual(stage["status"], "PASS" if queue is None else "NEEDS_HUMAN")
        self.assert_trial_unchanged()
        return root, manifest

    def assert_unaccepted(self, manifest):
        for flag in ("activated", "runtime_ready", "accepted"):
            self.assertIs(manifest[flag], False, "CODE DEFECT: localization asserted " + flag)

    def assert_packed_queue(self, root, manifest, version):
        self.assertEqual(manifest["schema"], "modops.trial-localization-queue.v" + str(version))
        self.assertEqual(manifest["status"], "QUEUE_READY", "CODE DEFECT: packed Interface option queued no work")
        self.assert_unaccepted(manifest)
        self.assertEqual(len(manifest["source_files"]), 1,
                         "CODE DEFECT: packed Interface source disappeared: " + json.dumps(manifest["gaps"]))
        source, = manifest["source_files"]
        self.assertEqual((source["path"], source["candidate"], source["mod"]),
                         (TRANSLATION, "ex.lib", self.folders["ex.lib"]))
        self.assertEqual((source["bytes"], source["sha256"], source["queued"], source["state"]),
                         (len(TABLE), sha(TABLE), len(SOURCE_ROWS), "QUEUED"))
        self.assertIn("packed", source, "CODE DEFECT: packed source lost its provenance")
        self.assertEqual(source["packed"]["container"],
                         {"mod": "ex.lib", "path": "Foo.bsa", "bytes": len(self.archive),
                          "sha256": sha(self.archive), "version": 105, "flags": 3})
        self.assertEqual(source["packed"]["member"],
                         {"path": TRANSLATION, "stored_bytes": len(TABLE), "compressed": False,
                          "codec": "stored", "bytes": len(TABLE), "sha256": sha(TABLE)})
        self.assertEqual(source["precedence"], {"model": MODEL, "outcome": "PACKED_SINGLE", "qualified": False})
        self.assertIn("INTERFACE_TRANSLATION_PRECEDENCE_MODELLED", [gap["code"] for gap in manifest["gaps"]])
        raw = (root / "queue.jsonl").read_bytes()
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(manifest["queue"], {"name": "queue.jsonl", "bytes": len(raw), "sha256": sha(raw), "rows": len(SOURCE_ROWS)})
        self.assertEqual(len(rows), len(SOURCE_ROWS), "CODE DEFECT: packed keys were not all queued")
        self.assertEqual({row["key"]: row["source"] for row in rows}, SOURCE_ROWS)
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        for row in rows:
            self.assertEqual((row["file"], row["file_sha256"], row["mod"], row["profile"], row["target"]),
                             (TRANSLATION, sha(TABLE), self.folders["ex.lib"], self.profile, ""))
        return rows


class PackedPipelineE2ETests(PackedE2EFixture):
    def test_materialize_more_than_100_loose_candidates_in_both_modes(self):
        payloads = {f"meshes/actors/character/behaviors/clip{n:03}.hkx": f"synthetic behavior {n}".encode()
                    for n in range(125)}
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        # This D1 display-bound case keeps its differing overlap outside the roots and candidate relevance.
        outside = "textures/outside.dds"
        self.installed(archives={
            "ex.lib": ("ex.lib-1.0.0.zip", {"Lib 1.0/Foo.esp": tes4(), "Lib 1.0/" + outside: b"lib texture"}),
            "ex.ui": ("ex.ui-1.0.0.zip", ui),
            "ex.dll": ("ex.dll-1.0.0.zip", DLL_FILES | payloads | {outside: b"dll texture"}),
        })
        self.before = tree_hashes(self.mo2)
        self.addCleanup(self.assert_trial_unchanged)
        for packed in (False, True):
            with self.subTest(packed=packed):
                self.out = self.dir / ("many-packed" if packed else "many-loose")
                options = ("--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"))
                if packed:
                    options += ("--packed-inputs",)
                code, report, text = self.mat("many-" + str(packed), extra=options)
                self.assertEqual(code, 0, "CODE DEFECT: display truncation blocked materialization\n" + text + json.dumps(report))
                self.assertEqual(report["status"], "PASS")
                materializer = report["materializer"]
                gi = materializer["projection"]["source_binding"]["generation_inputs"]
                self.assertEqual((gi["input_candidate_count"], len(gi["input_candidates"])), (125, 100))
                self.assertEqual(gi["truncated_lists"], ["candidate"])
                self.assertEqual(gi["blockers"], [])
                self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (0, 0, 0))
                loose = materializer["audit"]["audit"]["loose_layer"]
                self.assertEqual(loose["differing"], 1)
                self.assertEqual([entry["path"] for entry in loose["entries"]], [outside])
                self.assertNotIn("_generation_collisions", json.dumps(report))
                receipt = materializer["receipt"]
                self.assertEqual((receipt["schema"], receipt["status"]),
                                 ("modops.trial-winning-inputs.v3" if packed else "modops.trial-winning-inputs.v1", "COMPLETE"))
                self.assertEqual(receipt["destination"]["inventory"], {rel: [len(data), sha(data)] for rel, data in payloads.items()})
                final = self.out / receipt["destination"]["folder"]
                self.assertEqual(tree_hashes(final), {rel: sha(data) for rel, data in payloads.items()})
                for flag in ("generation_ready", "runtime_ready", "accepted", "authorizes_generation"):
                    self.assertIs(receipt[flag], False)
                self.assert_trial_unchanged()

    def test_materialize_differing_excluded_meshes_in_both_modes(self):
        # D2: excluded provider differences cannot change the lexical projection, not proof of generator irrelevance.
        excluded, payload = "meshes/a.nif", b"single-provider synthetic behavior"
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        self.installed(archives={
            "ex.lib": ("ex.lib-1.0.0.zip", {"Lib 1.0/Foo.esp": tes4(), "Lib 1.0/" + excluded: b"lib mesh"}),
            "ex.ui": ("ex.ui-1.0.0.zip", ui),
            "ex.dll": ("ex.dll-1.0.0.zip", DLL_FILES | {BEHAVIOR: payload, excluded: b"dll mesh"}),
        })
        self.before = tree_hashes(self.mo2)
        self.addCleanup(self.assert_trial_unchanged)
        for packed in (False, True):
            with self.subTest(packed=packed):
                self.out = self.dir / ("excluded-packed" if packed else "excluded-loose")
                options = ("--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"))
                if packed:
                    options += ("--packed-inputs",)
                code, report, text = self.mat("excluded-" + str(packed), extra=options)
                self.assertEqual(code, 0, "CODE DEFECT: excluded mesh differences blocked materialization\n" + text + json.dumps(report))
                self.assertEqual(report["status"], "PASS")
                materializer = report["materializer"]
                audit = materializer["audit"]
                loose = audit["audit"]["loose_layer"]
                self.assertEqual(loose["differing"], 1)
                self.assertEqual([(row["path"], row["outcome"]) for row in loose["entries"]], [(excluded, "DIFFERS")])
                self.assertIn("AUDIT_LOOSE_DIFFERS", [row["code"] for row in audit["findings"]])
                self.assertIn("AUDIT_LOOSE_DIFFERS", [row["code"] for row in audit["human_actions"]])
                gi = materializer["projection"]["source_binding"]["generation_inputs"]
                self.assertEqual((gi["input_candidate_count"], gi["blocker_count"], gi["other_blocker_count"]), (1, 0, 0))
                self.assertEqual(materializer["projection"]["excluded_counts"]["meshes:.nif"], 2)
                receipt = materializer["receipt"]
                self.assertEqual((receipt["schema"], receipt["status"]),
                                 ("modops.trial-winning-inputs.v3" if packed else "modops.trial-winning-inputs.v1", "COMPLETE"))
                self.assertEqual(receipt["destination"]["inventory"], {BEHAVIOR: [len(payload), sha(payload)]})
                entry, = receipt["entries"]
                self.assertEqual((entry["dest"], entry["outcome"], len(entry["providers"])), (BEHAVIOR, "SINGLE", 1))
                final = self.out / receipt["destination"]["folder"]
                self.assertEqual(tree_hashes(final), {BEHAVIOR: sha(payload)})
                self.assertFalse((final / excluded).exists())
                for flag in ("generation_ready", "runtime_ready", "accepted", "authorizes_generation"):
                    self.assertIs(receipt[flag], False)
                self.assert_trial_unchanged()

    def test_materialize_packed_inputs_extracts_decoded_hkx_and_default_refuses_bsa(self):
        payload = b"synthetic behavior\x00\xff" * 32
        self.packed_trial({BEHAVIOR: payload}, version=104, compressed=True)
        default_out = self.dir / "default-inputs"
        bindings = ("--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"))
        code, report, text = self.mat("materialize-default", out=default_out, extra=bindings)
        self.assertEqual(code, 1, "CODE DEFECT: flag-absent materializer accepted a BSA\n" + text)
        self.assertIn("MATERIALIZE_SCOPE_REFUSED", [row["code"] for row in report["findings"]])
        self.assertIn("Foo.bsa (container)", text + json.dumps(report))
        self.assertFalse(default_out.exists())
        self.assert_trial_unchanged()

        code, report, text = self.mat("materialize-packed", extra=bindings + ("--packed-inputs", "--max-packed-mib", "4"))
        audit = report.get("materializer", {}).get("audit", {}).get("audit", {})
        diagnostic = {"findings": report["findings"], "statuses": audit.get("statuses"),
                      "blockers": audit.get("generation_inputs", {}).get("blockers")}
        # Initial reproduction: tools/modops.py:18091 requires zero generation
        # blockers even in packed mode, before tm_nested_audit calls tm_packed_model.
        # Keep the success assertion: this must fail, not xfail or bypass the gate.
        self.assertEqual(code, 0, "CODE DEFECT: --packed-inputs failed on one loaded in-scope member\n"
                         + text + json.dumps(diagnostic))
        receipt = report["materializer"]["receipt"]
        self.assertEqual((receipt["schema"], receipt["status"]), ("modops.trial-winning-inputs.v3", "COMPLETE"))
        # The accepted source binding is in the projection, not the published receipt.
        gi = report["materializer"]["projection"]["source_binding"]["generation_inputs"]
        self.assertEqual((gi["status"], gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]),
                         ("NOT_READY", 1, 1, 0))
        self.assertEqual(gi["blockers"], [
            f"container input unresolved: {self.folders['ex.lib']}/Foo.bsa; "
            "archive contents are not inventoried as loose generator inputs"])
        for flag in ("generation_ready", "runtime_ready", "accepted", "authorizes_generation"):
            self.assertIs(receipt[flag], False, "CODE DEFECT: materialization asserted " + flag)
        self.assertIn("packed_inputs", receipt)
        for flag in ("model_qualified", "runtime_ready", "accepted", "authorizes_generation"):
            self.assertIs(receipt["packed_inputs"][flag], False, "CODE DEFECT: packed model asserted " + flag)
        self.assertEqual(receipt["packed_inputs"]["entries_packed"], 1, "CODE DEFECT: packed HKX was not projected")
        self.assertEqual(receipt["destination"]["inventory"], {BEHAVIOR: [len(payload), sha(payload)]})
        entry, = receipt["entries"]
        self.assertEqual((entry["dest"], entry["outcome"], entry["winner"]["kind"]), (BEHAVIOR, "PACKED_SINGLE", "archive"))
        final = self.out / receipt["destination"]["folder"]
        self.assertEqual(tree_hashes(final), {BEHAVIOR: sha(payload)}, "CODE DEFECT: decoded packed bytes were not materialized")
        self.assertEqual((final / BEHAVIOR).read_bytes(), payload)
        saved = self.out / modops.TM_STATE_NAME / receipt["destination"]["folder"] / "receipt.json"
        self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), receipt)
        self.assert_trial_unchanged()

    def test_export_loose_mode_packed_interface_v4_and_flag_absent_control(self):
        self.packed_trial({TRANSLATION: TABLE})
        root, manifest = self.localization("queue-default")
        self.assertEqual((manifest["schema"], manifest["status"]), ("modops.trial-localization-queue.v1", "NO_TEXT_WORK"))
        self.assertEqual(manifest["source_files"], [], "CODE DEFECT: packed translation leaked into flag-absent export")
        self.assertEqual(manifest["queue"]["rows"], 0)
        self.assertEqual((root / "queue.jsonl").read_bytes(), b"")
        self.assertNotIn("options", manifest)
        self.assert_unaccepted(manifest)

        root, manifest = self.localization("queue-packed", options=("--packed-interface",))
        self.assertEqual(manifest["options"], {"packed_interface": MODEL})
        self.assert_packed_queue(root, manifest, 4)
        self.assertFalse(any(key.startswith(("binary_", "inline_")) for key in manifest))

    def test_export_binary_strings_with_packed_interface_keeps_v2_and_source(self):
        self.packed_trial({TRANSLATION: TABLE})
        root, manifest = self.localization("queue-binary", options=("--binary-strings", "--string-source-encoding", "utf-8", "--packed-interface"))
        self.assertEqual(manifest["options"], {"binary_string_tables": True, "string_source_encoding": "utf-8", "packed_interface": MODEL})
        self.assert_packed_queue(root, manifest, 2)
        self.assertEqual(manifest["binary_sources"], [])
        container, = manifest["binary_containers"]
        self.assertEqual((container["path"], container["state"]), ("Foo.bsa", "SCANNED"))

    def test_build_packed_interface_v4_writes_translated_loose_member(self):
        self.packed_trial({TRANSLATION: TABLE})
        queue_root, queue = self.localization("queue-build", options=("--packed-interface",))
        rows = self.assert_packed_queue(queue_root, queue, 4)
        translated = self.dir / "translated.jsonl"
        translated.write_text("".join(json.dumps(row | {"target": TARGET_ROWS[row["key"]]}, ensure_ascii=False) + "\n"
                                      for row in rows), encoding="utf-8")
        queue_before = tree_hashes(queue_root)
        root, artifact = self.localization("overlay", options=("--packed-interface",), queue=queue_root, translated=translated)
        self.assertEqual((artifact["schema"], artifact["status"]), ("modops.trial-localization-artifact.v4", "BUILT_UNVERIFIED"))
        self.assertEqual(artifact["options"], {"packed_interface": MODEL})
        self.assert_unaccepted(artifact)
        self.assertEqual(artifact["source_files"], queue["source_files"])
        self.assertEqual(artifact["queue_manifest_sha256"], sha((queue_root / "manifest.json").read_bytes()))
        self.assertEqual(artifact["translated_sha256"], sha(translated.read_bytes()))
        self.assertFalse(any(key.startswith(("binary_", "inline_")) for key in artifact))
        self.assertEqual([item["path"] for item in artifact["files"]], [TRANSLATION],
                         "CODE DEFECT: packed translation build did not emit the original loose member path")
        raw = (root / TRANSLATION).read_bytes()
        self.assertTrue(raw.startswith(b"\xff\xfe"), "CODE DEFECT: source UTF-16LE BOM was lost")
        values = dict(line.split("\t", 1) for line in raw[2:].decode("utf-16-le").splitlines() if "\t" in line)
        self.assertEqual(values, TARGET_ROWS | {"$FooNumber": "123"}, "CODE DEFECT: loose output translations/untouched keys differ")
        self.assertEqual(artifact["files"], [{"path": TRANSLATION, "bytes": len(raw), "sha256": sha(raw)}])
        self.assertFalse(list(root.rglob("*.bsa")), "CODE DEFECT: localization repacked an archive")
        self.assertEqual(tree_hashes(queue_root), queue_before)
        self.assert_trial_unchanged()


if __name__ == "__main__":
    unittest.main()
