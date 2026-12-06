"""M3 FOMOD auto-solver (D7): forced answers or a keyed Phase S escalation, never usable[:1]."""
import hashlib, re, tempfile, unittest
from pathlib import Path
from xml.etree import ElementTree
from fixture import modops
import modops_contracts_leaf
from test_smoke_install import fake_pe_skse_dll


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
        self.assertEqual({k: esc[k] for k in modops_contracts_leaf.FOMOD_KEY_FIELDS},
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


if __name__ == "__main__":
    unittest.main()
