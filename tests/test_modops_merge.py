"""config-merge: owner-tuned INI/TOML/JSON values survive an update, decided against the stock captured at install (M06)."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes

BOM = b"\xef\xbb\xbf"


def stock(mo2, mod, files):
    """The stock record install writes: a manifest of hashes plus copies of the config files."""
    root = mo2 / "modops" / "stock" / mod
    for rel, data in files.items():
        (root / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / "files" / rel).write_bytes(data)
    (root / "manifest.json").write_text(json.dumps({"schema": "modops.stock.v1", "mod": mod, "files": {
        rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}}), encoding="utf-8")


class MergeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.set_rules()
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def set_rules(self, **extra):
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", **extra}), encoding="utf-8")

    def pair(self, old_files, new_files, old_stock=None, new_stock=True, meta=True):
        mo2 = make_mo2(self.tmp, mods={"Mod 1.0": old_files, "Mod 2.0": new_files},
                       meta={"Mod 1.0": {"modid": 7}, "Mod 2.0": {"modid": 7}} if meta else None)
        if old_stock is not None:
            stock(mo2, "Mod 1.0", old_stock)
        if new_stock:
            stock(mo2, "Mod 2.0", {k: v if isinstance(v, bytes) else v.encode() for k, v in new_files.items()})
        return mo2

    def merge(self, mo2, apply=True):
        out, log = self.tmp / "stage.json", self.tmp / "merge-log.json"
        code = run(["--mo2", str(mo2), "--rules", str(self.rules), "--report", str(out), "config-merge", "--old", "Mod 1.0",
                    "--new", "Mod 2.0", "--log", str(log), *(["--apply"] if apply else [])])
        return code, json.loads(out.read_text(encoding="utf-8")), json.loads(log.read_text(encoding="utf-8"))

    def new(self, mo2, rel):
        return (mo2 / "mods" / "Mod 2.0" / rel).read_bytes()

    def test_ini_owner_value_kept_and_new_keys_added(self):
        rel = "SKSE/Plugins/Mod.ini"
        mo2 = self.pair({rel: b"[General]\r\nSpeed = 5\r\nColor=red\r\n"}, {rel: BOM + b"; tuned\r\n[General]\r\nSpeed = 1\r\nColor=red\r\nNewKey=3\r\n"},
                        old_stock={rel: b"[General]\r\nSpeed = 1\r\nColor=red\r\n"})
        code, stage, log = self.merge(mo2)
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        self.assertEqual(self.new(mo2, rel), BOM + b"; tuned\r\n[General]\r\nSpeed = 5\r\nColor=red\r\nNewKey=3\r\n")
        row = next(r for r in log["pairs"][0]["rows"] if r["key"] == "General.Speed")
        self.assertEqual((row["old_stock"], row["old_owner"], row["new_stock"], row["result"]), ("1", "5", "1", "OWNER_VALUE_KEPT"))
        self.assertTrue(Path(stage["rollback"]["snapshot"], "mods", "Mod 2.0", "SKSE", "Plugins", "Mod.ini").is_file())
        self.assertTrue((mo2 / "modops" / "merge" / "Mod 2.0" / "merge-log.json").is_file())
        before = tree_hashes(mo2 / "mods")
        self.assertEqual(self.merge(mo2)[0], 0)  # a second run changes nothing
        self.assertEqual(tree_hashes(mo2 / "mods"), before)

    def test_both_sides_changed_the_same_key(self):
        rel = "SKSE/Plugins/Mod.ini"
        new = b"[General]\nSpeed = 2\nOther=1\n"
        mo2 = self.pair({rel: b"[General]\nSpeed = 5\nOther=9\n"}, {rel: new}, old_stock={rel: b"[General]\nSpeed = 1\nOther=1\n"})
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "CONFLICT"))
        self.assertEqual(self.new(mo2, rel), b"[General]\nSpeed = 2\nOther=9\n")  # the other tuned key is still kept
        self.set_rules(owner_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/mod.ini", "keys": ["Speed"]}])
        code, stage, _ = self.merge(mo2)
        self.assertEqual(code, 0)
        self.assertEqual(self.new(mo2, rel), b"[General]\nSpeed = 5\nOther=9\n")

    def test_toml_key_moved_to_a_sibling_file_keeps_comments(self):
        old = b"[Patches]\nEnchantmentLearned = false\t# skips the prompt\nPoison = true\n"
        extra = b"# comment kept\n[Patches]\nEnchantmentLearned = true  # inline comment\nOther = 'x' # c\n"
        mo2 = self.pair({"SKSE/Plugins/Old.toml": old, "SKSE/Plugins/a.dll": b"x"},
                        {"SKSE/Plugins/Main.toml": b"# Main\n[Patches]\nPoison = true\n", "SKSE/Plugins/Extra.toml": extra},
                        old_stock={"SKSE/Plugins/Old.toml": old.replace(b"= false", b"= true")})
        code, stage, log = self.merge(mo2)
        self.assertEqual(code, 0)
        self.assertEqual(self.new(mo2, "SKSE/Plugins/Extra.toml"), extra.replace(b"= true ", b"= false "))
        self.assertEqual(self.new(mo2, "SKSE/Plugins/Main.toml"), b"# Main\n[Patches]\nPoison = true\n")
        self.assertIn("KEY_MOVED", [r["result"] for r in log["pairs"][0]["rows"]])

    def test_two_candidate_files_need_a_human(self):
        old = b"[Patches]\nEnchantmentLearned = false\n"
        mo2 = self.pair({"SKSE/Plugins/Old.toml": old}, {"SKSE/Plugins/A.toml": b"[Patches]\nEnchantmentLearned = true\n",
                                                         "SKSE/Plugins/B.toml": b"[X]\nEnchantmentLearned = true\n"},
                        old_stock={"SKSE/Plugins/Old.toml": b"[Patches]\nEnchantmentLearned = true\n"})
        before = tree_hashes(mo2 / "mods")
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "KEY_DROPPED"))
        self.assertEqual(tree_hashes(mo2 / "mods"), before)

    def test_multi_line_toml_value_is_refused(self):
        rel = "SKSE/Plugins/Mod.toml"
        new = b"[Main]\nList = [\n  1,\n  2,\n]\nFlag = true\n"
        mo2 = self.pair({rel: b"[Main]\nList = [\n  1,\n  3,\n]\nFlag = false\n"}, {rel: new},
                        old_stock={rel: b"[Main]\nList = [\n  1,\n  2,\n]\nFlag = true\n"})
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "TOML_UNSUPPORTED"))
        self.assertEqual(self.new(mo2, rel), new.replace(b"Flag = true", b"Flag = false"))  # the single-line key is kept

    def test_json_nested_path_keeps_indent(self):
        rel = "MCM/Config/Mod/settings.json"
        stock_json = {"a": {"b": 1, "c": [1, 2]}, "top": "x"}
        new_text = json.dumps({"a": {"b": 1, "c": [1, 2], "d": 4}, "top": "x"}, indent=4).replace("\n", "\r\n") + "\r\n"
        mo2 = self.pair({rel: json.dumps({"a": {"b": 5, "c": [1, 2]}, "top": "x"}, indent=2)}, {rel: new_text},
                        old_stock={rel: json.dumps(stock_json, indent=2).encode()})
        code, stage, log = self.merge(mo2)
        self.assertEqual(code, 0)
        want = json.dumps({"a": {"b": 5, "c": [1, 2], "d": 4}, "top": "x"}, indent=4).replace("\n", "\r\n") + "\r\n"
        self.assertEqual(self.new(mo2, rel).decode(), want)
        self.assertEqual([r["key"] for r in log["pairs"][0]["rows"] if r["result"] == "OWNER_VALUE_KEPT"], ["a.b"])

    def test_no_stock_needs_preserve_keys(self):
        rel = "SKSE/Plugins/Mod.ini"
        mo2 = self.pair({rel: b"[D]\nFPS = 60\nVSync = 0\n"}, {rel: b"[D]\nFPS = 30\nVSync = 1\n"})
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, sorted(h["code"] for h in stage["human_actions"])), (3, ["NO_STOCK_DIFF", "NO_STOCK_DIFF"]))
        self.assertEqual(self.new(mo2, rel), b"[D]\nFPS = 30\nVSync = 1\n")
        self.set_rules(preserve_keys=[{"mod_glob": "Mod 1.0", "file_glob": "skse/plugins/*.ini", "keys": ["FPS"]}])
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, [h["code"] for h in stage["human_actions"]]), (3, ["NO_STOCK_DIFF"]))
        self.assertEqual(self.new(mo2, rel), b"[D]\nFPS = 60\nVSync = 1\n")

    def test_no_stock_new_wins_takes_the_new_version(self):
        # SKSE Menu Framework 3.14.1 -> 3.18 and BFCO's MCM layout had no stock copy (2026-09-26).
        rel = "SKSE/Plugins/Mod.ini"
        mo2 = self.pair({rel: b"[D]\nFPS = 60\nVSync = 0\n"}, {rel: b"[D]\nFPS = 30\nVSync = 1\n"})
        self.set_rules(preserve_keys=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/*.ini", "keys": ["FPS"]}],
                       new_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/*.ini", "keys": ["*"]}])
        code, stage, log = self.merge(mo2)
        self.assertEqual((code, stage["human_actions"]), (0, []))
        self.assertEqual(self.new(mo2, rel), b"[D]\nFPS = 60\nVSync = 1\n")  # preserve_keys still decides first
        self.assertEqual({r["key"]: r["result"] for r in log["pairs"][0]["rows"]}, {"D.FPS": "OWNER_VALUE_KEPT", "D.VSync": "NEW_VALUE_KEPT"})
        # the new file does not parse (mixed line endings): new_wins keeps it whole
        broken = b"[D]\r\nFPS = 30\nVSync = 1\r\n"
        shutil.rmtree(mo2)
        mo2 = self.pair({rel: b"[D]\r\nFPS = 60\r\n"}, {rel: broken})
        self.set_rules()
        self.assertEqual(self.merge(mo2)[1]["human_actions"][0]["code"], "TARGET_UNPARSEABLE")
        self.set_rules(new_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/mod.ini", "keys": ["FPS"]}])
        self.assertEqual(self.merge(mo2)[1]["human_actions"][0]["code"], "TARGET_UNPARSEABLE")  # a whole file needs "*"
        self.set_rules(new_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/mod.ini", "keys": ["*"]}])
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, self.new(mo2, rel), [f["code"] for f in stage["findings"] if f["code"] == "NEW_FILE_KEPT"]),
                         (0, broken, ["NEW_FILE_KEPT"]))
        # a byte-compared file without stock
        txt = "SKSE/Plugins/Mod.txt"
        shutil.rmtree(mo2)
        mo2 = self.pair({txt: b"old"}, {txt: b"new"})
        self.assertEqual(self.merge(mo2)[1]["human_actions"][0]["code"], "BYTES_NO_STOCK")
        self.set_rules(new_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/*.txt", "keys": ["*"]}])
        self.assertEqual((self.merge(mo2)[0], self.new(mo2, txt)), (0, b"new"))
        # with a stock copy the owner's tuning is known, and new_wins does not apply
        shutil.rmtree(mo2)
        mo2 = self.pair({rel: b"[D]\nFPS = 60\n"}, {rel: b"[D]\nFPS = 30\n"}, old_stock={rel: b"[D]\nFPS = 30\n"})
        self.set_rules(new_wins=[{"mod_glob": "Mod*", "file_glob": "skse/plugins/*.ini", "keys": ["*"]}])
        self.assertEqual((self.merge(mo2)[0], self.new(mo2, rel)), (0, b"[D]\nFPS = 60\n"))

    def test_dialogue_movement_enabler_keeps_the_owners_run_keys(self):
        # 2.2.1 -> 2.3.0 (2026-09-26): 2.3.0 turns running on in dialogue; the owner had both run keys off. Tracked rules.
        ini = "SKSE/Plugins/DialogueMovementEnabler.ini"
        body = "[CONTROLS_KEYBOARD]\nbAllowMovement = true\nbAllowRun = {r}\nbAllowToggleRun = {r}\nbAllowJump = {j}\n"
        mo2 = make_mo2(self.tmp, mods={"Dialogue Movement Enabler 2.2.1 AE1170": {ini: body.format(r="false", j="true")},
                                       "Dialogue Movement Enabler 2.3.0": {ini: body.format(r="true", j="false")},
                                       "Other 1.0": {ini: body.format(r="false", j="false")},
                                       "Other 2.0": {ini: body.format(r="true", j="false")}})
        rows, writes = modops.merge_pair(mo2, "Dialogue Movement Enabler 2.2.1 AE1170", "Dialogue Movement Enabler 2.3.0", modops.load_rules())
        self.assertEqual(writes, {ini: body.format(r="false", j="false").encode()})  # jump follows the new version
        results = {r["key"]: r["result"] for r in rows}
        self.assertEqual((results["CONTROLS_KEYBOARD.bAllowRun"], results["CONTROLS_KEYBOARD.bAllowToggleRun"]),
                         ("OWNER_VALUE_KEPT", "OWNER_VALUE_KEPT"))
        self.assertEqual(results["CONTROLS_KEYBOARD.bAllowJump"], "NO_STOCK_DIFF")
        rows, writes = modops.merge_pair(mo2, "Other 1.0", "Other 2.0", modops.load_rules())
        self.assertEqual(writes, {})  # the rule names only Dialogue Movement Enabler

    def test_yesimsure_rename_uses_the_tracked_preserve_keys(self):
        mo2 = make_mo2(self.tmp, mods={
            "Yes Im Sure": {"SKSE/Plugins/YesImSure.dll": b"a", "SKSE/Plugins/YesImSure/config.toml":
                            b"[Patches]\nAlchemyMenu = true\t# c\nEnchantmentLearned = false\t# c\nEnchantmentCrafted = false\t# c\n"},
            "YesImSure NG 1.8": {"SKSE/Plugins/YesImSure.dll": b"b", "SKSE/Plugins/YesImSure.toml":
                                 b"[Patches]\nAlchemyMenu = false\nEnchantmentLearned = true\nEnchantmentCrafted = true"}})
        rows, writes = modops.merge_pair(mo2, "Yes Im Sure", "YesImSure NG 1.8", modops.load_rules())
        self.assertEqual(writes, {"SKSE/Plugins/YesImSure.toml": b"[Patches]\nAlchemyMenu = false\nEnchantmentLearned = false\n"
                                                                  b"EnchantmentCrafted = false"})
        self.assertEqual({r["key"]: r["result"] for r in rows}, {"Patches.AlchemyMenu": "NO_STOCK_DIFF",
                                                                 "Patches.EnchantmentLearned": "OWNER_VALUE_KEPT",
                                                                 "Patches.EnchantmentCrafted": "OWNER_VALUE_KEPT"})

    def test_cbpc_text_byte_rule(self):
        rel = "SKSE/Plugins/CBPCollisionConfig.txt"
        stock_bytes, owner, new_changed = b"Curvy stock\r\n", b"Curvy tuned by owner\r\n", b"new release data\r\n"
        # owner untouched: the new file stands
        mo2 = self.pair({rel: stock_bytes}, {rel: new_changed}, old_stock={rel: stock_bytes})
        self.assertEqual((self.merge(mo2)[0], self.new(mo2, rel)), (0, new_changed))
        # new release did not touch it: the owner's bytes are copied
        mo2 = self.pair({rel: owner}, {rel: stock_bytes}, old_stock={rel: stock_bytes})
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, self.new(mo2, rel)), (0, owner))
        self.assertIn("OWNER_FILE_KEPT", [f["code"] for f in stage["findings"]])
        # both changed: a human decides
        mo2 = self.pair({rel: owner}, {rel: new_changed}, old_stock={rel: stock_bytes})
        code, stage, _ = self.merge(mo2)
        self.assertEqual((code, stage["human_actions"][0]["code"], self.new(mo2, rel)), (3, "BYTES_CONFLICT", new_changed))

    def test_untouched_files_stay_byte_identical(self):
        files = {"SKSE/Plugins/Mod.ini": BOM + b"[A]\r\nX = 1\r\n", "SKSE/Plugins/Other.toml": BOM + b"[B]\r\nY = 2 # c\r\n",
                 "MCM/Config/Mod/settings.json": BOM + b'{\r\n\t"z": 3\r\n}'}
        mo2 = self.pair(dict(files), {k: v.replace(b"1", b"1") for k, v in files.items()}, old_stock=dict(files))
        before = tree_hashes(mo2)
        code, stage, log = self.merge(mo2)
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        self.assertEqual(tree_hashes(mo2), before)

    def test_edited_toml_and_json_keep_bom_and_crlf(self):
        files = {"SKSE/Plugins/Other.toml": BOM + b"[B]\r\nY = 2 # c\r\nZ = \"s\"\r\n", "MCM/Config/Mod/settings.json": BOM + b'{\r\n\t"z": 3\r\n}'}
        owner = {"SKSE/Plugins/Other.toml": BOM + b"[B]\r\nY = 7 # owner\r\nZ = \"s\"\r\n",
                 "MCM/Config/Mod/settings.json": BOM + b'{\r\n\t"z": 4\r\n}'}
        mo2 = self.pair(owner, dict(files), old_stock=dict(files))
        self.assertEqual(self.merge(mo2)[0], 0)
        self.assertEqual(self.new(mo2, "SKSE/Plugins/Other.toml"), BOM + b"[B]\r\nY = 7 # c\r\nZ = \"s\"\r\n")
        self.assertEqual(self.new(mo2, "MCM/Config/Mod/settings.json"), BOM + b'{\r\n\t"z": 4\r\n}')

    def test_different_lineage_is_not_merged(self):
        mo2 = self.pair({"SKSE/Plugins/Mod.ini": b"[A]\nX=2\n"}, {"SKSE/Plugins/Mod.ini": b"[A]\nX=1\n"}, meta=False)
        before = tree_hashes(mo2)
        code, stage, log = self.merge(mo2)
        self.assertEqual((code, stage["findings"][-1]["code"], log["pairs"]), (0, "LINEAGE_DIFFERENT", []))
        self.assertEqual(tree_hashes(mo2), before)


if __name__ == "__main__":
    unittest.main()
