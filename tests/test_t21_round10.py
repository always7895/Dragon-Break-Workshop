"""T21 round 10: one recoverable native timeout per action group, CHT fill receipt check, language exception."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))

import modops
import modops_uiqa as ui
import modops_worldqa as wq
import test_action_qa as _aq


class NativeTimeoutRerun(unittest.TestCase):
    def run_with(self, fail_flames, fail_resync=False):
        real = _aq.Bridge.request
        seen = {"flames": 0, "resync_pending": False, "resync_failed": 0}

        def request(bridge, command, *, guard=None, timeout=3):
            if command == "flames":
                seen["flames"] += 1
                if seen["flames"] <= fail_flames:
                    seen["resync_pending"] = True
                    bridge.clock.sleep(timeout)
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            elif seen["resync_pending"] and command == "state":
                seen["resync_pending"] = False
                if fail_resync:
                    seen["resync_failed"] += 1
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return real(bridge, command, guard=guard, timeout=timeout)

        with mock.patch.object(_aq.Bridge, "request", request):
            result, sender, bridge = _aq.ActionQAOffline("run_actions").run_actions()
        return result, seen

    def test_one_timeout_resyncs_and_reruns_group_once(self):
        result, seen = self.run_with(1)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(2, seen["flames"])
        self.assertEqual(1, len(result["native_reruns"]))
        note = result["native_reruns"][0]
        self.assertEqual("flames", note["group"])
        self.assertEqual("NATIVE_REPLY_TIMEOUT", note["reason"])
        self.assertTrue(note["resync"]["ok"])
        self.assertEqual("NATIVE_REPLY_TIMEOUT", note["first_attempt"]["reason"])
        flames = [g for g in result["groups"] if g["name"] == "flames"]
        self.assertEqual(1, len(flames))
        self.assertEqual(2, flames[0]["attempt"])
        self.assertEqual("PASS", flames[0]["status"])
        # Same proof requirements: the rerun still proves casting natively.
        self.assertIs(flames[0]["during"]["casting_flames"], True)

    def test_second_timeout_stays_unverified_and_records_both_attempts(self):
        result, seen = self.run_with(2)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("NATIVE_REPLY_TIMEOUT", result["reason"])
        self.assertEqual(2, seen["flames"])
        self.assertEqual(1, len(result["native_reruns"]))
        flames = [g for g in result["groups"] if g["name"] == "flames"]
        self.assertEqual(1, len(flames))
        self.assertEqual(2, flames[0]["attempt"])
        self.assertEqual("UNVERIFIED", flames[0]["status"])
        self.assertTrue(result["native_reruns"][0]["first_attempt"]["reason"])

    def test_failed_resync_does_not_rerun(self):
        result, seen = self.run_with(1, fail_resync=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(1, seen["flames"])
        self.assertFalse(result["native_reruns"][0]["resync"]["ok"])
        flames = [g for g in result["groups"] if g["name"] == "flames"]
        self.assertEqual(1, len(flames))
        self.assertNotIn("attempt", flames[0])

    def test_no_note_without_timeout(self):
        result, _ = self.run_with(0)
        self.assertEqual("PASS", result["status"])
        self.assertEqual([], result["native_reruns"])


def make_fill(root, files, receipt_files=None):
    out = Path(root) / "ModOps - CHT Fill"
    out.mkdir(parents=True)
    outputs = {}
    for rel, data in files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        outputs[rel] = hashlib.sha256(data).hexdigest()
    outputs.update(receipt_files or {})
    (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1",
        "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
    return out


class FillReceiptCheck(unittest.TestCase):
    def test_matching_receipt_passes(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"Scripts/ski_configmanager.pex": b"translated", "a.txt": b"x"})
            self.assertEqual([], modops.cht_fill_receipt_mismatches(out))
            modops.check_cht_fill_receipt(out, "t")

    def test_reverted_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"Scripts/ski_configmanager.pex": b"translated", "a.txt": b"x"})
            (out / "Scripts" / "ski_configmanager.pex").write_bytes(b"original FastLean bytes")
            with self.assertRaises(modops.ModopsError) as caught:
                modops.check_cht_fill_receipt(out, "after-game")
            text = str(caught.exception)
            self.assertIn("CHT_FILL_RECEIPT_MISMATCH[after-game]", text)
            self.assertIn("ski_configmanager.pex", text)

    def test_missing_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"}, {"Scripts/gone.pex": "0" * 64})
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(out, "before-launch")

    def _invalid(self, out):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.check_cht_fill_receipt(out, "before-launch")
        self.assertIn("CHT_FILL_RECEIPT_INVALID", str(caught.exception))

    def test_existing_fill_without_receipt_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            (out / ".modops-cht-fill.json").unlink()
            self._invalid(out)

    def test_enabled_fill_missing_folder_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(Path(d) / "ModOps - CHT Fill", "after-game", True)

    def test_malformed_receipt_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            (out / ".modops-cht-fill.json").write_text("{not json", encoding="utf-8")
            self._invalid(out)

    def test_empty_output_list_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {})
            self._invalid(out)

    def test_unowned_receipt_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "other",
                "mod": "Someone Else", "outputs": {"a.txt": hashlib.sha256(b"x").hexdigest()}}), encoding="utf-8")
            self._invalid(out)

    def test_receipt_vanishing_after_validation_still_checks_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            (out / "a.txt").write_bytes(b"tampered")
            real = modops.load_json

            def vanish(path, *args, **kwargs):
                data = real(path, *args, **kwargs)
                Path(path).unlink()
                return data
            with mock.patch.object(modops, "load_json", vanish):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.check_cht_fill_receipt(out, "after-game")
            self.assertIn("CHT_FILL_RECEIPT_MISMATCH", str(caught.exception))

    def test_unsafe_or_malformed_entries_are_invalid(self):
        good = hashlib.sha256(b"x").hexdigest()
        cases = [{"../outside.txt": good}, {"/abs.txt": good}, {"C:/abs.txt": good}, {"a/../b.txt": good},
                 {"a.txt": None}, {"a.txt": good[:10]}, {"a.txt": good.upper()}, {"a" + chr(92) + "b.txt": good},
                 {"NUL": good}, {"nul.txt": good}, {"sub/COM1.log": good}, {"lpt9 .": good}, {"a:stream": good}]
        for outputs in cases:
            with self.subTest(outputs=outputs):
                with tempfile.TemporaryDirectory() as d:
                    out = make_fill(d, {"a.txt": b"x"})
                    (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1",
                        "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
                    self._invalid(out)

    def test_directory_listed_as_output_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            (out / "sub").mkdir()
            (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1",
                "mod": "ModOps - CHT Fill", "outputs": {"sub": "0" * 64}}), encoding="utf-8")
            self._invalid(out)

    def test_junction_escape_is_invalid(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            outside = Path(d) / "outside"
            outside.mkdir()
            (outside / "payload.txt").write_bytes(b"EXTERNAL")
            out = make_fill(d, {"a.txt": b"x"})
            link = out / "linked"
            made = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                                  capture_output=True, text=True) if os.name == "nt" else None
            if made is None or made.returncode != 0:
                try:
                    os.symlink(str(outside), str(link), target_is_directory=True)
                except (OSError, NotImplementedError):
                    self.skipTest("cannot create junction or symlink")
            try:
                (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1",
                    "mod": "ModOps - CHT Fill",
                    "outputs": {"linked/payload.txt": hashlib.sha256(b"EXTERNAL").hexdigest()}}), encoding="utf-8")
                self._invalid(out)
            finally:
                try:
                    link.unlink()
                except OSError:
                    link.rmdir()

    def test_control_character_key_is_invalid(self):
        good = hashlib.sha256(b"x").hexdigest()
        for key in ("a\x00b.txt", "a\x1fb.txt", "a\nb.txt"):
            with self.subTest(key=key):
                with tempfile.TemporaryDirectory() as d:
                    out = make_fill(d, {"a.txt": b"x"})
                    (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1",
                        "mod": "ModOps - CHT Fill", "outputs": {key: good}}), encoding="utf-8")
                    self._invalid(out)

    def test_path_check_value_error_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            with mock.patch.object(modops, "_fill_output_unsafe", side_effect=ValueError("embedded null")):
                self._invalid(out)

    def test_unreadable_modlist_is_invalid_and_absent_is_not_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(modops.cht_fill_enabled(d))
            (Path(d) / "modlist.txt").write_text("+ModOps - CHT Fill\n", encoding="utf-8")
            self.assertTrue(modops.cht_fill_enabled(d))
            with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.cht_fill_enabled(d)
            self.assertIn("CHT_FILL_RECEIPT_INVALID", str(caught.exception))
            (Path(d) / "modlist.txt").write_bytes(b"\xff\xfe\x00bad\x80")
            with self.assertRaises(modops.ModopsError):
                modops.cht_fill_enabled(d)

    def test_valid_receipt_passes_when_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            out = make_fill(d, {"a.txt": b"x"})
            modops.check_cht_fill_receipt(out, "after-game", True)

    def test_no_receipt_or_folder_is_not_checked(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual([], modops.cht_fill_receipt_mismatches(Path(d) / "nothing"))

    @unittest.skipUnless(os.name == "nt", "Windows sharing lock")
    def test_in_place_update_leaves_every_receipt_hash_on_disk(self):
        import ctypes
        from ctypes import wintypes
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out = make_fill(root, {"a.txt": b"old", "Scripts/ski_configmanager.pex": b"original"})
            pkg = make_fill(root / "pkg", {"a.txt": b"new", "Scripts/ski_configmanager.pex": b"translated",
                                           "Scripts/PDGAXP_playerscript.pex": b"t2"})
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateFileW.restype = wintypes.HANDLE
            handle = kernel.CreateFileW(str(out / "a.txt"), 0x80000000 | 0x40000000, 1 | 2, None, 3, 0x80, None)
            try:
                with mock.patch.object(modops, "FILL_LOCK_DELAY", 0), mock.patch("builtins.print"):
                    mode = modops._swap_fill_dir(out, pkg, root / "previous")
                self.assertEqual("inplace", mode)
                self.assertEqual([], modops.cht_fill_receipt_mismatches(out))
                self.assertEqual(b"translated", (out / "Scripts" / "ski_configmanager.pex").read_bytes())
            finally:
                kernel.CloseHandle(handle)


class LanguageException(unittest.TestCase):
    def test_exact_line_only(self):
        self.assertEqual("Rainbows Remade initialized", ui.LANGUAGE_EXCEPTION_LINE)
        for kind in ("inventory", "map", "main_menu"):
            prompt = ui.question_parts(kind)[1][1]
            self.assertIn("'Rainbows Remade initialized'", prompt)
            self.assertIn("any other wording is English", prompt)
            self.assertEqual(1, prompt.count("Rainbows"))


if __name__ == "__main__":
    unittest.main()


class Round11LanguageTests(unittest.TestCase):
    def test_mcm_exception_and_kind_notes(self):
        import modops_uiqa as ui
        lang = dict((k, p) for k, p, _, _ in ui.question_parts("mcm_list"))["language"]
        self.assertIn("MCM: Registered <N> new menu(s).", lang)
        self.assertIn("MOD NAMES", lang)
        self.assertIn("SkyUI logo", lang)   # L1 run 12: logo artwork text is not a label
        menu = dict((k, p) for k, p, _, _ in ui.question_parts("main_menu"))["language"]
        self.assertIn("news panel", menu)
        self.assertIn("must still be Traditional Chinese", menu)
        inv = dict((k, p) for k, p, _, _ in ui.question_parts("inventory"))["language"]
        self.assertNotIn("news panel", inv)
