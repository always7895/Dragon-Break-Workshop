"""T21 round 10: one recoverable native timeout per action group, CHT fill receipt check, language exception."""
import ctypes, hashlib, json, os, subprocess, sys, tempfile, unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import modops, modops_uiqa as ui, modops_worldqa as wq, test_action_qa as _aq  # noqa: E402

def make_fill(root, files, receipt_files=None):
    out = Path(root) / "ModOps - CHT Fill"
    out.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for rel, data in files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        outputs[rel] = hashlib.sha256(data).hexdigest()
    outputs.update(receipt_files or {})
    (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
    return out

class Round10And11Tests(unittest.TestCase):
    def run_with(self, fail_flames, fail_resync=False):
        real, seen = _aq.Bridge.request, {"flames": 0, "resync_pending": False, "resync_failed": 0}
        def request(bridge, cmd, *, guard=None, timeout=3):
            if cmd == "flames":
                seen["flames"] += 1
                if seen["flames"] <= fail_flames:
                    seen["resync_pending"] = True
                    bridge.clock.sleep(timeout)
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            elif seen["resync_pending"] and cmd == "state":
                seen["resync_pending"] = False
                if fail_resync:
                    seen["resync_failed"] += 1
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return real(bridge, cmd, guard=guard, timeout=timeout)
        with mock.patch.object(_aq.Bridge, "request", request):
            return _aq.ActionQAOffline("run_actions").run_actions()[0], seen

    def test_timeout_reruns_and_language_exceptions(self):
        r0, _ = self.run_with(0)
        r1, s1 = self.run_with(1)
        note, fl1 = r1["native_reruns"][0], [g for g in r1["groups"] if g["name"] == "flames"]
        self.assertEqual((("PASS", []), ("PASS", 2, 1, "flames", "NATIVE_REPLY_TIMEOUT", True, "NATIVE_REPLY_TIMEOUT", 1, 2, "PASS", True)),
                         ((r0["status"], r0["native_reruns"]),
                          (r1["status"], s1["flames"], len(r1["native_reruns"]), note["group"], note["reason"], note["resync"]["ok"],
                           note["first_attempt"]["reason"], len(fl1), fl1[0]["attempt"], fl1[0]["status"], fl1[0]["during"]["casting_flames"])))
        r2, s2 = self.run_with(2)
        fl2 = [g for g in r2["groups"] if g["name"] == "flames"]
        r3, s3 = self.run_with(1, fail_resync=True)
        fl3 = [g for g in r3["groups"] if g["name"] == "flames"]
        self.assertTrue((r2["status"], r2["reason"], s2["flames"], len(r2["native_reruns"]), fl2[0]["attempt"], fl2[0]["status"])
                        == ("UNVERIFIED", "NATIVE_REPLY_TIMEOUT", 2, 1, 2, "UNVERIFIED") and r2["native_reruns"][0]["first_attempt"]["reason"])
        self.assertEqual(("UNVERIFIED", 1, False, False), (r3["status"], s3["flames"], r3["native_reruns"][0]["resync"]["ok"], "attempt" in fl3[0]))
        self.assertEqual("Rainbows Remade initialized", ui.LANGUAGE_EXCEPTION_LINE)
        for kind in ("inventory", "map", "main_menu"):
            prompt = ui.question_parts(kind)[1][1]
            self.assertTrue("'Rainbows Remade initialized'" in prompt and "any other wording is English" in prompt and prompt.count("Rainbows") == 1)
        lang = dict((k, p) for k, p, _, _ in ui.question_parts("mcm_list"))["language"]
        menu = dict((k, p) for k, p, _, _ in ui.question_parts("main_menu"))["language"]
        self.assertTrue(all(s in lang for s in ("MCM: Registered <N> new menu(s).", "MOD NAMES", "SkyUI logo"))
                        and "news panel" in menu and "must still be Traditional Chinese" in menu
                        and "news panel" not in dict((k, p) for k, p, _, _ in ui.question_parts("inventory"))["language"])

    def test_fill_receipt_security_junctions_and_inplace_swap(self):
        def inv(out):
            with self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_INVALID"):
                modops.check_cht_fill_receipt(out, "before-launch")
        good = hashlib.sha256(b"x").hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual([], modops.cht_fill_receipt_mismatches(root / "nothing"))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(root / "ModOps - CHT Fill", "after-game", True)
            out = make_fill(root, {"Scripts/ski_configmanager.pex": b"translated", "a.txt": b"x"})
            self.assertEqual([], modops.cht_fill_receipt_mismatches(out))
            modops.check_cht_fill_receipt(out, "t")
            modops.check_cht_fill_receipt(out, "after-game", True)
            (out / "Scripts/ski_configmanager.pex").write_bytes(b"original FastLean bytes")
            with self.assertRaises(modops.ModopsError) as c_rev:
                modops.check_cht_fill_receipt(out, "after-game")
            self.assertTrue("CHT_FILL_RECEIPT_MISMATCH[after-game]" in str(c_rev.exception) and "ski_configmanager.pex" in str(c_rev.exception))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(make_fill(root / "m", {"a.txt": b"x"}, {"Scripts/gone.pex": "0" * 64}), "before-launch")
            o2 = make_fill(root / "inv", {"a.txt": b"x"})
            (o2 / ".modops-cht-fill.json").unlink()
            inv(o2)
            (o2 / ".modops-cht-fill.json").write_text("{not json", encoding="utf-8")
            inv(o2)
            inv(make_fill(root / "empty", {}))
            (o2 / ".modops-cht-fill.json").write_text(json.dumps({"schema": "other", "mod": "Someone Else", "outputs": {"a.txt": good}}), encoding="utf-8")
            inv(o2)
            (o2 / "sub").mkdir()
            for outputs in ({"../outside.txt": good}, {"/abs.txt": good}, {"C:/abs.txt": good}, {"a/../b.txt": good}, {"a.txt": None},
                            {"a.txt": good[:10]}, {"a.txt": good.upper()}, {"a\\b.txt": good}, {"NUL": good}, {"nul.txt": good},
                            {"sub/COM1.log": good}, {"lpt9 .": good}, {"a:stream": good}, {"sub": "0" * 64}, {"a\x00b.txt": good}, {"a\x1fb.txt": good}, {"a\nb.txt": good}):
                (o2 / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
                inv(o2)
            with mock.patch.object(modops, "_fill_output_unsafe", side_effect=ValueError("embedded null")):
                inv(make_fill(root / "ve", {"a.txt": b"x"}))
            o_van = make_fill(root / "van", {"a.txt": b"x"})
            (o_van / "a.txt").write_bytes(b"tampered")
            real_load = modops.load_json
            with mock.patch.object(modops, "load_json", lambda p, *a, **k: (res := real_load(p, *a, **k), Path(p).unlink())[0]), \
                 self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_MISMATCH"):
                modops.check_cht_fill_receipt(o_van, "after-game")
            ml = root / "ml"
            ml.mkdir()
            self.assertFalse(modops.cht_fill_enabled(ml))
            (ml / "modlist.txt").write_text("+ModOps - CHT Fill\n", encoding="utf-8")
            self.assertTrue(modops.cht_fill_enabled(ml))
            with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")), self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_INVALID"):
                modops.cht_fill_enabled(ml)
            (ml / "modlist.txt").write_bytes(b"\xff\xfe\x00bad\x80")
            with self.assertRaises(modops.ModopsError):
                modops.cht_fill_enabled(ml)
            outside, out_j = root / "outside", make_fill(root / "j", {"a.txt": b"x"})
            outside.mkdir()
            (outside / "payload.txt").write_bytes(b"EXTERNAL")
            link = out_j / "linked"
            made = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True, text=True) if os.name == "nt" else None
            ok = made is not None and made.returncode == 0
            if not ok:
                try:
                    os.symlink(str(outside), str(link), target_is_directory=True)
                    ok = True
                except (OSError, NotImplementedError):
                    pass
            if ok:
                try:
                    (out_j / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill",
                                                                             "outputs": {"linked/payload.txt": hashlib.sha256(b"EXTERNAL").hexdigest()}}), encoding="utf-8")
                    inv(out_j)
                finally:
                    try:
                        link.unlink()
                    except OSError:
                        link.rmdir()
            if os.name == "nt":
                o_sw = make_fill(root / "sw", {"a.txt": b"old", "Scripts/ski_configmanager.pex": b"original"})
                pkg = make_fill(root / "pkg", {"a.txt": b"new", "Scripts/ski_configmanager.pex": b"translated", "Scripts/PDGAXP_playerscript.pex": b"t2"})
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateFileW.restype = wintypes.HANDLE
                handle = kernel.CreateFileW(str(o_sw / "a.txt"), 0x80000000 | 0x40000000, 1 | 2, None, 3, 0x80, None)
                try:
                    with mock.patch.object(modops, "FILL_LOCK_DELAY", 0), mock.patch("builtins.print"):
                        self.assertEqual("inplace", modops._swap_fill_dir(o_sw, pkg, root / "previous"))
                    self.assertEqual(([], b"translated"), (modops.cht_fill_receipt_mismatches(o_sw), (o_sw / "Scripts/ski_configmanager.pex").read_bytes()))
                finally:
                    kernel.CloseHandle(handle)

if __name__ == "__main__":
    unittest.main()
