"""M3 crash-log sections, FG evaluator, FOMOD solver, CHT codec leaf and gates."""
import ast, contextlib, hashlib, io, re, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_autodebug as cb, modops_c1 as c1, modops_compact as compact
import modops_contracts_leaf as contracts, modops_decision_engine as pr, modops_finalscan as fs
import modops_loggates as lg, modops_size as size, modops_translate as tr
from test_smoke_install import fake_pe_skse_dll

TOOLS = ROOT / "tools"

class L3AndFgTests(unittest.TestCase):
    def test_fg_ratio_with_interop_credit(self):
        on, off = {"a": 60, "b": 60, "c": 60}, {"a": 80, "b": 70, "c": 65}
        fail = c1.fg_eval(on, off, interop_ms=1.0)
        self.assertEqual((fail["status"], fail["recommend"], fail["worst"]), ("FAIL", "fg-off", 1.253))
        ok = c1.fg_eval(on, off, interop_ms=2.0)
        self.assertEqual((ok["status"], ok["recommend"]), ("PASS", "fg-on"))

    def test_high_base_fps_falls_back_to_fg_off(self):
        on, off = {"a": 150, "b": 160, "c": 170}, {"a": 130, "b": 140, "c": 150}
        out = c1.fg_eval(on, off)
        self.assertEqual((out["status"], out["reason"], out["recommend"]), ("PASS", "FG_OFF_HIGH_BASE_FPS", "fg-off"))
        slow = {"a": 70, "b": 75, "c": 80}
        self.assertEqual(c1.fg_eval(slow, slow, refresh_hz=60)["ceiling_fps"], 60)
        self.assertEqual(c1.fg_eval(slow, slow, refresh_hz=60)["recommend"], "fg-off")
        self.assertEqual(c1.fg_eval(slow, slow)["recommend"], "fg-on")

    def test_missing_or_bogus_samples_unverified(self):
        for on in ({"a": 60, "b": 60}, {"a": 60, "b": True, "c": 60}, {"a": 60, "b": 0, "c": 1e999}):
            out = c1.fg_eval(on, {"a": 60, "b": 60, "c": 60})
            self.assertEqual((out["status"], out["recommend"]), ("UNVERIFIED", "fg-off"))

    def test_fg_ab_is_fg_eval_on_c1_trials(self):
        trial = lambda fg, fps: {"fg": fg, "vistas": [{"key": k, "frame_time": {"median_fps": v}} for k, v in fps.items()]}  # noqa: E731
        on, off = {"a": 60, "b": 60, "c": 60}, {"a": 80, "b": 70, "c": 65}
        plain = c1.fg_ab(trial(True, on), trial(False, off), 1.25)
        self.assertEqual((plain["status"], plain["worst"], plain["ceiling_fps"]), ("FAIL", 1.333, None))
        credited = c1.fg_ab(trial(True, on), trial(False, off), 1.25, interop_ms=1.0)
        self.assertEqual({k: credited[k] for k in ("status", "worst")}, {k: c1.fg_eval(on, off)[k] for k in ("status", "worst")})
        self.assertEqual(c1.fg_ab(trial(False, on), trial(False, off), 1.25)["reason"], "FG_STATE_NOT_PROVEN")

# C-1: engine/OS frames first, the mod DLL at [ 5], a column-0 register label inside the objects section
DEEP = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FFB00001234 ntdll.dll+0001234

PROBABLE CALL STACK:
\t[ 0] 0x7FFB00001234 ntdll.dll+0001234
\t[ 1] 0x7FFB00002234 KERNELBASE.dll+0002234
\t[ 2] 0x7FF71E0A1234 SkyrimSE.exe+0A1234
\t[ 3] 0x7FFB00003234 EngineFixes.dll+0003234
\t[ 4] 0x7FFB00004234 ucrtbase.dll+0004234
\t[ 5] 0x7FFB1C2D3E4F po3_Tweaks.dll+0012345
\t[ 8] 0x7FFB1C2D3E4F Late.dll+0012345

POSSIBLE RELEVANT OBJECTS:
RAX:
\t[  12]\tTESObjectREFR(Name: `Chest`, FormID: 0x0A001234, File: `E.esp`)

REGISTERS:
\tRAX 0x0
"""

class AnchoredBisectTests(unittest.TestCase):
    def test_c1_frames_0_to_7_skip_engine_and_register_labels(self):
        self.assertEqual((cb.section_header("RAX:"), cb.section_header("R8:"), cb.section_header("\tSTACK:")), (None, None, None))
        self.assertEqual((cb.section_header("RFLAGS:"), cb.section_header("EFLAGS:"), cb.section_header("FLAGS:")), (None, None, None))
        self.assertEqual(cb.section_header("POSSIBLE RELEVANT OBJECTS:"), "POSSIBLE RELEVANT OBJECTS")
        parsed = lg.parse_crashlogger_log(DEEP)
        self.assertEqual((parsed["files"], parsed["formids"], len(parsed["frames"])), (["E.esp"], ["0A001234"], 7))


# M3 FOMOD auto-solver (D7): forced answers or a keyed Phase S escalation, never usable[:1].
def plugin(name, kind="Optional", files=None, flags=""):
    files = files if files is not None else f"<file source='{name}/{name}.esp' destination='{name}.esp'/>"
    return f"<plugin name='{name}'><files>{files}</files>{flags}<typeDescriptor><type name='{kind}'/></typeDescriptor></plugin>"

def group(kind, *plugins, name="G"):
    return f"<group name='{name}' type='{kind}'><plugins order='Explicit'>{''.join(plugins)}</plugins></group>"

def step(*groups, name="S", visible=""):
    return f"<installStep name='{name}'>{visible}<optionalFileGroups>{''.join(groups)}</optionalFileGroups></installStep>"

def module(*steps, extra=""):
    return f"<config><moduleName>T</moduleName><installSteps order='Explicit'>{''.join(steps)}</installSteps><requiredInstallFiles><file source='core.esm' destination='core.esm'/></requiredInstallFiles>{extra}</config>"

class FomodSolverTests(unittest.TestCase):
    def run_fomod(self, xml, rules=None, blobs=None, entry=None, encoding="utf-8", **kw):
        with tempfile.TemporaryDirectory() as tmp:
            src, tgt = Path(tmp, "src"), Path(tmp, "out")
            (src / "fomod").mkdir(parents=True)
            tgt.mkdir()
            for rel in blobs or set(re.findall(r"source='([^']+)'", xml if isinstance(xml, str) else "")):
                (src / rel).parent.mkdir(parents=True, exist_ok=True)
                (src / rel).write_bytes((blobs or {}).get(rel, rel.encode()))
            (src / "fomod" / "ModuleConfig.xml").write_bytes(xml if isinstance(xml, bytes) else xml.encode(encoding))
            answers = modops.assemble_fomod(src, tgt, rules or {}, entry or {"name": "Mod", "modid": 1, "fileid": 2, "sha256": "c" * 64}, **kw)
            return answers, sorted(p.relative_to(tgt).as_posix() for p in tgt.rglob("*") if p.is_file() and p.name != "core.esm")

    def escalation(self, xml, **kw):
        with self.assertRaises(modops.FomodEscalation) as cm: self.run_fomod(xml, **kw)
        return cm.exception.payload

    def test_dtd_entities_and_size_refused(self):
        xxe = "<!DOCTYPE c [<!ENTITY x SYSTEM 'file:///c:/windows/win.ini'>]><config>&x;</config>"
        for doc in (xxe, "<!doctype c><config/>", "<!ENTITY a 'b'><config/>"):
            for enc in ("utf-8", "utf-8-sig", "utf-16"):
                with self.assertRaisesRegex(modops.ModopsError, "DTD_FORBIDDEN"): self.run_fomod(doc, encoding=enc)
        with self.assertRaisesRegex(modops.ModopsError, "XML_TOO_LARGE"): self.run_fomod(b"<config>" + b" " * (4 << 20) + b"</config>")

    def test_select_exactly_one_forced_or_escalated(self):
        self.assertEqual(["G / B"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A"), plugin("B", "Recommended")))))[0])
        self.assertEqual(["G / B"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "NotUsable"), plugin("B")))))[0])
        self.assertEqual(["G / A"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A"), plugin("B", "CouldBeUsable")))))[0])
        with self.assertRaisesRegex(modops.ModopsError, "CONTRADICTORY_REQUIRED"):
            self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "Required"), plugin("B", "Required")))))
        with self.assertRaisesRegex(modops.ModopsError, "NO_USABLE_OPTION"): self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "NotUsable")))))

    def test_escalation_payload_is_keyed_over_the_full_group(self):
        xml = module(step(group("SelectAll", plugin("Core")), name="A"),
                     step(group("SelectExactlyOne", plugin("CBBE"), plugin("UNP"), plugin("X", "CouldBeUsable"), name="Body"), name="B"))
        esc = self.escalation(xml)
        self.assertEqual({k: esc[k] for k in contracts.FOMOD_KEY_FIELDS},
                         {"archive_sha256": "c" * 64, "step_idx": 1, "group_name": "Body", "candidates_sha256": hashlib.sha256(b"CBBE\nUNP\nX").hexdigest()})
        self.assertEqual((esc["phase"], esc["kind"], esc["group_type"], [c["name"] for c in esc["candidates"]]), ("S", "fomod_choice", "SelectExactlyOne", ["CBBE", "UNP"]))

    def test_phase_r_lock_binds_full_group_and_may_pick_optional(self):
        xml = module(step(group("SelectExactlyOne", plugin("A", "Recommended"), plugin("B")), name="S"))
        sha = modops.fomod_candidates_sha256(["A", "B"])
        locked = lambda lock: {"fomod_locks": {"1:2": {"S/G": lock}}}
        self.assertEqual((["G / B"], ["B.esp"]), self.run_fomod(xml, locked({"candidates_sha256": sha, "choice": ["B"]})))
        with self.assertRaisesRegex(modops.ModopsError, "PRESET_STALE"): self.run_fomod(xml, locked({"candidates_sha256": "d" * 64, "choice": ["B"]}))
        for bad in (["A", "B"], ["Z"], []):
            with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(xml, locked({"candidates_sha256": sha, "choice": bad}))

    def test_at_most_at_least_all_any(self):
        self.assertEqual([], self.run_fomod(module(step(group("SelectAtMostOne", plugin("A"), plugin("B")))))[0])
        self.assertEqual(["G / A", "G / B"], self.run_fomod(module(step(group("SelectAtLeastOne", plugin("A", "Recommended"), plugin("B", "Recommended"), plugin("C")))))[0])
        self.escalation(module(step(group("SelectAtLeastOne", plugin("A"), plugin("B")))))
        self.escalation(module(step(group("SelectAtMostOne", plugin("A", "Recommended"), plugin("B", "Recommended")))))
        self.assertEqual(["A.esp", "B.esp"], self.run_fomod(module(step(group("SelectAll", plugin("A"), plugin("B")))))[1])
        self.assertEqual(["G / B", "G / C"], self.run_fomod(module(step(group("SelectAny", plugin("A"), plugin("B", "Required"), plugin("C", "Recommended")))))[0])

    def test_runtime_compatible_dll_picks_1_7_104_instead_of_escalating(self):
        old, new = fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4)), fake_pe_skse_dll("CBPC")
        xml = module(step(group("SelectExactlyOne", plugin("Skyrim 1.6.1170", files="<folder source='Old' destination='SKSE/Plugins'/>"),
                                plugin("Skyrim 1.7", files="<folder source='New' destination='SKSE/Plugins'/>"), name="Version")))
        answers, files = self.run_fomod(xml, blobs={"Old/cbp.dll": old, "New/cbp.dll": new, "core.esm": b"x"})
        self.assertEqual((["Version / Skyrim 1.7"], ["SKSE/Plugins/cbp.dll"]), (answers, files))

    def test_at_most_one_lock_may_choose_nothing(self):
        xml = module(step(group("SelectAtMostOne", plugin("A", "Recommended"), plugin("B")), name="S"))
        sha = modops.fomod_candidates_sha256(["A", "B"])
        locked = lambda choice: {"fomod_locks": {"1:2": {"S/G": {"candidates_sha256": sha, "choice": choice}}}}
        self.assertEqual(([], []), self.run_fomod(xml, locked([])))
        self.assertEqual((["G / B"], ["B.esp"]), self.run_fomod(xml, locked(["B"])))
        for bad in (["A", "B"], ["B", "B"], "B", [1]):
            with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(xml, locked(bad))
        req = module(step(group("SelectAny", plugin("A", "Required"), plugin("B")), name="S"))
        with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(req, locked(["B"]))
        self.assertEqual(["G / A"], self.run_fomod(req, locked([]) | {"fomod_locks": {"1:2": {"S/G": {"candidates_sha256": sha, "choice": ["A"]}}}})[0])

    def test_runtime_compatible_dlls_escalate_or_skip(self):
        old, new = fake_pe_skse_dll("X", runtime=(1 << 24) | (6 << 16) | (1179 << 4)), fake_pe_skse_dll("X")
        dll = lambda d: f"<folder source='{d}' destination='SKSE/Plugins'/>"
        blobs = {"Old/x.dll": old, "N1/x.dll": new, "N2/x.dll": new, "core.esm": b"x"}
        xml = module(step(group("SelectExactlyOne", plugin("Old", files=dll("Old")), plugin("New 1", files=dll("N1")), plugin("New 2", files=dll("N2")), name="Version")))
        esc = self.escalation(xml, blobs=blobs, archive_sha256="e" * 64)
        self.assertEqual((["New 1", "New 2"], modops.fomod_candidates_sha256(["Old", "New 1", "New 2"]), "e" * 64),
                         ([c["name"] for c in esc["candidates"]], esc["candidates_sha256"], esc["archive_sha256"]))
        self.assertEqual("c" * 64, self.escalation(xml, blobs=blobs)["archive_sha256"])
        opt = module(step(group("SelectAtMostOne", plugin("Old", files=dll("Old")), plugin("New 1", files=dll("N1")), name="Version")))
        self.assertEqual(([], []), self.run_fomod(opt, blobs={k: v for k, v in blobs.items() if not k.startswith("N2")}))

    def test_locks_resolve_through_choice_fileid_and_name(self):
        xml = module(step(group("SelectExactlyOne", plugin("A"), plugin("B")), name="S"))
        lock = {"S/G": {"candidates_sha256": modops.fomod_candidates_sha256(["A", "B"]), "choice": ["B"]}}
        for key, entry in (("1:7", {"name": "Mod", "modid": 1, "fileid": 2, "fomod_choice_fileid": 7}), ("Mod", {"name": "Mod", "modid": 1, "fileid": 2})):
            self.assertEqual({"fomod_locks": lock}, modops.install_rule_inputs({"fomod_locks": {key: lock}}, entry))
            self.assertEqual(["G / B"], self.run_fomod(xml, {"fomod_locks": {key: lock}}, entry=entry)[0])
        self.assertEqual({}, modops.install_rule_inputs({"fomod_locks": {"1:9": lock}}, {"name": "Mod", "modid": 1, "fileid": 2}))

    def test_pre_lock_receipt_stays_current_only_when_answers_match(self):
        lock = {"S/G": {"candidates_sha256": "a" * 64, "choice": ["B"]}, "T/G": {"candidates_sha256": "b" * 64, "choice": ["B"]},
                "A/B/Sheath/Type": {"candidates_sha256": "d" * 64, "choice": ["X"]}, "Pick a/b": {"candidates_sha256": "f" * 64, "choice": ["Y"]}}
        expected = {"fomod_plugins": ["p.esp"], "fomod_locks": lock}
        good = {"install_rule_inputs": {"fomod_plugins": ["p.esp"]}, "fomod": ["G / B", "Other / Z", "G / B", "B/Sheath/Type / X", "Pick a/b / Y"]}
        current = modops.install_rule_inputs_current
        self.assertTrue(current(good, expected))
        self.assertTrue(current({"install_rule_inputs": expected}, expected))
        for bad in ({**good, "fomod": ["G / B", "B/Sheath/Type / X", "Pick a/b / Y"]},  # missing repeated group count
                    {**good, "fomod": good["fomod"] + ["G / B"]},  # extra repeated group count
                    {**good, "fomod": good["fomod"] + ["G / D"]}, {**good, "fomod": None}, {**good, "fomod": [123]},
                    {**good, "install_rule_inputs": {}}, {**good, "install_rule_inputs": {**expected, "fomod_locks": {}}}, {**good, "install_rule_inputs": None}):
            self.assertFalse(current(bad, expected))
        distinct_dup = {"S/G": {"candidates_sha256": "a" * 64, "choice": ["B"]}, "T/G": {"candidates_sha256": "b" * 64, "choice": ["C"]}}
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["G / B", "G / C"]}, {"fomod_locks": distinct_dup}))
        for bad_lock in (None, {}, {"choice": ["B"]}, {"candidates_sha256": "Z" * 64, "choice": ["B"]},
                         {"candidates_sha256": "a" * 64, "choice": None}, {"candidates_sha256": "a" * 64, "choice": {}},
                         {"candidates_sha256": "a" * 64, "choice": [1]}, {"candidates_sha256": "a" * 64, "choice": ["A", "A"]}):
            self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": {"S/G": bad_lock}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["Options / Wrong"]},
                                 {"fomod_locks": {"Buffs/Debuffs/Options": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertTrue(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": {"S/G": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["G / X"]}, {"fomod_locks": {"S/G": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": []}))
        self.assertFalse(current(good, {**expected, "fomod_locks": {**lock, "S/G": {"candidates_sha256": "a" * 64, "choice": ["Q"]}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_choices": ["G / B"]}))

    def test_preferences_and_wanted_plugins_resolve_before_escalation(self):
        xml = module(step(group("SelectExactlyOne", plugin("CBBE"), plugin("UNP"), name="Body")))
        self.escalation(xml)
        self.assertEqual(["Body / UNP"], self.run_fomod(xml, {"fomod_preferences": [{"mod_glob": "Mod", "group": "Body", "option_substring": "UNP"}]})[0])
        self.assertEqual(["Body / CBBE"], self.run_fomod(xml, {"fomod_plugins": {"Mod": ["CBBE.esp"]}})[0])
        self.assertEqual(["Body / UNP"], self.run_fomod(xml, {"fomod_choices": {"1:2": ["S / Body / UNP"]}})[0])

    def test_invisible_step_never_queues_always_install(self):
        setf = "<conditionFlags><flag name='hd'>On</flag></conditionFlags>"
        hidden = plugin("H", files="<file source='H/always.txt' destination='always.txt' alwaysInstall='true'/><file source='H/usable.txt' destination='usable.txt' installIfUsable='true'/>")
        vis = "<visible><flagDependency flag='hd' value='On'/></visible>"
        xml = module(step(group("SelectExactlyOne", plugin("Base", "Required", flags=setf)), name="One"), step(group("SelectAtMostOne", hidden, name="Hd"), name="Two", visible=vis))
        self.assertEqual(["Base.esp", "always.txt", "usable.txt"], self.run_fomod(xml)[1])
        self.assertEqual(["Base.esp"], self.run_fomod(xml.replace("value='On'/></visible>", "value='Off'/></visible>"))[1])

    def test_thin_wrappers_keep_their_seams(self):
        deps = ElementTree.fromstring("<dependencies operator='Or'><flagDependency flag='a' value='1'/><compositeDependency operator='And'>"
                                      "<flagDependency flag='b' value='1'/><fileDependency file='X.esp' state='Active'/></compositeDependency></dependencies>")
        self.assertEqual((False, True, True), tuple(modops._fomod_deps(deps, flags, active) for flags, active in
                                                    (({"b": "1"}, lambda r: False), ({"a": "1"}, lambda r: False), ({"b": "1"}, lambda r: r == "X.esp"))))
        with tempfile.TemporaryDirectory() as tmp:
            (path := Path(tmp, "ModuleConfig.xml")).write_bytes(b"\xff\xfe" + "<config><moduleName>T</moduleName></config>".encode("utf-16-le"))
            self.assertEqual("T", modops.read_fomod_xml(path).findtext("moduleName"))
            path.write_text("<!DOCTYPE l [<!ENTITY a 'lol'>]><config>&a;</config>", encoding="utf-8")
            with self.assertRaisesRegex(modops.ModopsError, "DTD_FORBIDDEN"): modops.read_fomod_xml(path)

# M3 Part B offline tests: CHT codec leaf, KR/JA/CHS/glyph gates and save locks.

MODEL_MODULES = ("modops_models", "modops_model_translate")

def imported(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        (n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}

class RunAndReplayTests(unittest.TestCase):
    def test_decision_engine_has_no_model_or_network_imports(self):
        tree = ast.parse(Path(pr.__file__).read_text(encoding="utf-8"))
        self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in ("eval", "exec", "__import__")])
        self.assertEqual({"struct", "modops_conflicts", "modops_lstring"}, imported(pr.__file__))
        self.assertFalse(imported(pr.__file__) & {*MODEL_MODULES, "urllib", "http", "modops_translate"})

    def test_leaf_imports_only_re_and_hosts_share_it(self):
        self.assertEqual({"re"}, imported(contracts.__file__))
        self.assertIn("fomod_choice", contracts.PHASE_SR_KINDS)
        self.assertEqual(("faulting_dll", "formid_owner", "asset_winner"), tuple(a[0] for a in contracts.CRASH_PARSE_ANCHORS))
        self.assertTrue(all(isinstance(a, tuple) and len(a) == 3 for a in contracts.CRASH_PARSE_ANCHORS))
        self.assertIs(fs.cc, contracts)
        self.assertIs(tr._TAG, contracts.TAG)  # D3: one placeholder regex for translate and Phase R
        self.assertIs(tr._KANA, contracts.KANA)
        self.assertIs(fs.load_order_master_digest, size.load_order_master_digest)  # D2: one canonical digest

    def test_c1_faulting_dll_anchor_matches_frames_0_to_7(self):
        rx = re.compile(contracts.CRASH_PARSE_ANCHORS[0][2])
        for frame in ("[0]", "[ 0]", "[ 2]", "[7]"):
            with self.subTest(frame):
                self.assertEqual("BadMod.dll", rx.match(f"\t{frame} 0x7FF6A1B2C3D4 BadMod.dll+0012345").group("mod"))
        self.assertIsNone(rx.match("\t[ 8] 0x7FF6A1B2C3D4 Deep.dll+0012345"))
        self.assertIsNone(rx.match("\t[12] 0x7FF6A1B2C3D4 Deep.dll+0012345"))

class KoreanAndSaveLockTests(unittest.TestCase):
    def test_hangul_is_kr_not_other(self):
        for text in ("檔案 저장", "ᄀ", "ㄱ", "ꥠ", "ힰ"):
            self.assertEqual("KR", contracts.script_class(text))
            self.assertTrue(contracts.has_hangul(text))
        self.assertIsNone(contracts.script_class("<font face='가'>龍裔 %s"))
        self.assertEqual(("JA", "CHS", None), (contracts.script_class("ドラゴン"), contracts.script_class("龙", frozenset("龙")),
                                               contracts.script_class("龍")))
        counts = contracts.leak_counts(["龍", "용", "ア", "龙", "가나"], frozenset("龙"))
        self.assertEqual({"korean_left": 2, "japanese_left": 1, "simplified_left": 1}, counts)
        with self.assertRaisesRegex(RuntimeError, "KOREAN_LEFT: 2"):
            fs.script_leak_gate(counts)

    def test_ce5_translate_classify_keeps_hangul_other(self):
        self.assertEqual("OTHER", tr.classify("한국어"))
        self.assertEqual("KR", contracts.script_class("한국어"))

    def test_save_lock_on_any_plugin_removal_direction(self):
        tier1000 = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "Old Patch", "plugins": ["OldPatch.esp"]}]
        upward = [{"name": "Keep"}] + [{"name": f"New {i}"} for i in range(500)]
        same = [{"name": "Keep"}, {"name": "New Patch", "plugins": ["NewPatch.esp"]}]
        downward = [{"name": "Keep"}]
        save = ["keep.esp", "oldpatch.esp"]
        for label, new in (("upward", upward), ("same-tier", same), ("downward", downward)):
            with self.subTest(label):
                self.assertEqual("QUARANTINED_SAVE_LOCK: oldpatch.esp", size.resize_save_lock(tier1000, new, save))
                self.assertIsNone(size.resize_save_lock(tier1000, new, save, allow_save_loss=True))
                self.assertIsNone(size.resize_save_lock(tier1000, new, save, has_saves=False))
        self.assertIsNone(size.resize_save_lock(tier1000, tier1000 + [{"name": "Extra"}], save))
        self.assertIsNone(size.resize_save_lock(tier1000, downward, ["keep.esp"]))
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", size.resize_save_lock(tier1000, downward, ["keep.esp"], uncertain=["x.ess"]))

    def test_c5_upward_resize_that_drops_a_save_plugin_is_refused(self):
        old = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "Old Patch", "plugins": ["OldPatch.esp"]}]
        new = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "New Patch", "plugins": ["NewPatch.esp"]}]
        ctx = SimpleNamespace(size=1500, profile_dir=None)
        def resize(saves, after=1500, **kw):
            with mock.patch.object(size, "profile_size", return_value=1000), mock.patch.object(size, "selected_size", return_value=after), \
                    mock.patch("modops.read_catalogue", return_value=old), \
                    mock.patch("modops_saverefs.newest_save_plugin_sets", return_value=saves), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                return size.describe_go_resize(ctx, {}, new, **kw), out.getvalue()
        with self.assertRaisesRegex(modops.ModopsError, "size 1500 would disable save plugins: oldpatch.esp; use go --size 1500"):
            resize(({"oldpatch.esp"}, []))
        with self.assertRaisesRegex(modops.ModopsError, "would disable save plugins: unverified save headers"):
            resize((set(), ["a.ess"]))
        got, out = resize(({"oldpatch.esp"}, []), allow_save_loss=True)
        self.assertEqual((["New Patch"], ["Old Patch"]), (got["enabled"], got["disabled"]))
        self.assertNotIn("UNVERIFIED", out)  # 1500 is the audited VERIFIED_MAX
        out = resize((set(), []), after=2000)[1]
        self.assertIn(f"(UNVERIFIED: above the audited {size.VERIFIED_MAX} tier)", out)

    def test_ess_master_digest_lock(self):
        ess = ["Skyrim.esm", "Update.esm", "Keep.esp"]
        self.assertIsNone(fs.ess_master_lock(ess, ["Skyrim.esm", "update.esm", "New.esp", "Keep.esp"]))
        self.assertEqual("ESS_MASTER_DIGEST_MISMATCH", fs.ess_master_lock(ess, ["Skyrim.esm", "Keep.esp"]))
        self.assertEqual("ESS_MASTER_DIGEST_MISMATCH", fs.ess_master_lock(ess, ["Skyrim.esm", "Keep.esp", "Update.esm"]))
        self.assertEqual(size.load_order_master_digest(["A.esp"]), size.load_order_master_digest(["a.ESP"]))

    def test_formid_changing_esl_ops_lock_active_saves(self):
        save = ["Skyrim.esm", "Patch.esp"]
        for op in ("compact", "merge", "esl_flag"):
            with self.subTest(op):
                self.assertEqual(f"QUARANTINED_SAVE_LOCK: FORMID_{op.upper()} patch.esp",
                                 compact.formid_change_save_lock(["Patch.esp", "Other.esp"], op, save))
                self.assertIsNone(compact.formid_change_save_lock(["Patch.esp"], op, save, allow_save_loss=True))
                self.assertIsNone(compact.formid_change_save_lock(["Patch.esp"], op, save, has_saves=False))
        self.assertIsNone(compact.formid_change_save_lock(["Other.esp"], "compact", save))
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", compact.formid_change_save_lock(["Other.esp"], "merge", save, uncertain=["a.ess"]))
        with self.assertRaisesRegex(ValueError, "FORMID_OP_UNKNOWN"):
            compact.formid_change_save_lock(["Patch.esp"], "rename", save)

class GateTests(unittest.TestCase):
    def test_kana_chs_and_glyph_gates(self):
        counts = contracts.leak_counts(["龍", "ア", "龙"], frozenset("龙"))
        with self.assertRaisesRegex(RuntimeError, "KANA_LEFT: 1"):
            fs.script_leak_gate(counts)
        with self.assertRaisesRegex(RuntimeError, "SIMPLIFIED_LEFT: 1"):
            fs.script_leak_gate(dict(counts, japanese_left=0))
        with self.assertRaisesRegex(RuntimeError, "KOREAN_LEFT: 1"):
            fs.script_leak_gate(dict(counts, korean_left=1))
        self.assertIsNone(fs.script_leak_gate({"korean_left": 0, "japanese_left": 0, "simplified_left": 0}))
        glyphs = frozenset("龍裔造成點傷害的")
        self.assertIsNone(fs.font_glyph_gate(["龍裔 <font face='$Ｘ'> %d", "造成[pagebreak]傷害"], glyphs))
        with self.assertRaisesRegex(RuntimeError, "CHT_GLYPH_MISSING: 2 glyphs: 劍盾"):
            fs.font_glyph_gate(["龍裔的劍", "盾"], glyphs)
        with self.assertRaisesRegex(RuntimeError, "CHT_GLYPH_MISSING"):
            fs.font_glyph_gate(["龍"], frozenset())  # no table: fail closed
        self.assertEqual(["劍"], contracts.missing_glyphs("<b>劍</b> %s", glyphs))

    def test_default_simplified_set_excludes_tw_valid_characters(self):
        self.assertTrue({"点", "伤", "龙"} <= tr.SIMPLIFIED_ONLY)
        self.assertFalse({"龍", "點", "傷", "的"} & tr.SIMPLIFIED_ONLY)

    def test_final_scan_reports_leaks_and_missing_glyphs(self):
        texts = [("Skyrim.esm", i, "WEAP", "FULL", 0, t.encode("utf-8")) for i, t in enumerate(("龍裔", "검", "点"))]
        plugin = {"name": "X.esp", "mod": "X", "path": "X.esp", "record": {"texts": texts, "records": [t[:2] for t in texts]}}
        sc = SimpleNamespace(gaps=[], parsed=[plugin], fill_record_winners={}, winners={}, providers={}, strings=None)
        scan = lambda sc, **kw: fs.verify_final_winners(SimpleNamespace(profile="P"), scan=sc, allowlist_path="missing.json", **kw)
        got = scan(sc, glyphs=frozenset("龍"))
        self.assertEqual((1, 1), (got["counts"]["korean_left"], got["counts"]["simplified_left"]))
        self.assertFalse(got["ok"])
        self.assertEqual(["KOREAN_LEFT: 1 winning strings leak", "CHT_GLYPH_MISSING: 3 glyphs: 点裔검"], got["gate_problems"])
        self.assertEqual(["KOREAN_LEFT: 1 winning strings leak"], scan(sc)["gate_problems"])  # no glyph table: glyph gate off
        self.assertEqual([], scan(SimpleNamespace(**{**vars(sc), "parsed": []}))["gate_problems"])

class CompactionTests(unittest.TestCase):
    def test_touched_tools_stay_compact(self):
        for name in ("modops_contracts_leaf", "modops_decision_engine", "modops_finalscan", "modops_translate", "modops_size", "modops_compact"):
            data = (TOOLS / f"{name}.py").read_bytes()
            with self.subTest(name):
                self.assertNotIn(b"\r", data)
                self.assertLess(len(data) / len(data.splitlines()), 85.0)
