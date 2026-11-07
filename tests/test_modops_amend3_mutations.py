"""AMEND-3 M1-M23 executable in-memory mutation kills against shipped assertions.
No clone-only tests, no real consent file, no edits to the current worktree.
Mutations are applied to source snapshots in memory, then exercised by these
shipped unittest cases (or the shipped AMEND-3 assertion functions).
"""
from pathlib import Path
import ast
import hashlib
import json
import os
import re
import sys
import traceback
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
sys.path.insert(0,str(ROOT/"tools"))
import autonomy as a
import test_modops_amend3 as t

SCRATCH=Path(os.environ["MODOPS_AMEND3_SCRATCH"]) if os.environ.get("MODOPS_AMEND3_SCRATCH") else None
RUN_ID="r4final1"
AMEND="docs/AUTONOMY-AMENDMENT.md"
POLICY="config/autonomy-policy.json"
SOURCE="tools/autonomy.py"
CORE="tools/Launcher/Core.cs"
TEST="tests/test_modops_amend3.py"
SOURCE_TEXT={p:(ROOT/p).read_text(encoding="utf8") for p in (AMEND,POLICY,SOURCE,CORE,TEST) if (ROOT/p).is_file()}
sha=lambda b:hashlib.sha256(b).hexdigest()

def pins(src):
    tree=ast.parse(src)
    need={"PERSONAL_USE_AMENDMENT_SHA256","FONT_ROUTE_AMENDMENT_SHA256","AMENDMENT_RULE_SHA256","CONSENT_REVISION"}
    stmts=[]
    for n in tree.body:
        if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id in need for x in n.targets):
            stmts.append(n)
    assert len(stmts)==len(need), "all four pin assignments must exist"
    ns={"frozenset":frozenset}
    exec(compile(ast.Module(body=stmts,type_ignores=[]),"<amend3-pins>","exec"),ns)
    assert ns["CONSENT_REVISION"]==3, "CONSENT_REVISION unchanged"
    assert ns["FONT_ROUTE_AMENDMENT_SHA256"]==frozenset({t.D3}), "FONT_ROUTE must contain only D3"
    assert ns["PERSONAL_USE_AMENDMENT_SHA256"]==frozenset({t.D3,t.D2,
           "cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e",
           "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"}), "four approved personal-use digests"
    assert set(ns["AMENDMENT_RULE_SHA256"])=={"skse_staging","overlay_carry","official_masters","native_tools_scope"}, "four names only"
    assert all(v==frozenset({t.D3}) for v in ns["AMENDMENT_RULE_SHA256"].values()), "only D3 in rule table"

def bad_test_expectation(source):
    """Actually run the shipped test method from its mutated in-memory source."""
    ns={"__name__":"amend3_synthetic_test","__file__":str(ROOT/TEST)}
    exec(compile(source,TEST,"exec"),ns)
    test=ns["Amend3Tests"]("test_changed_statements_make_earlier_grants_read_statement_changed")
    result=unittest.TestResult()
    test.run(result)
    assert not result.errors and not result.failures, "changed-grant assertion: "+(result.failures[0][1] if result.failures else str(result.errors))

def guard(path,which,text):
    """Run only the declared shipped assertion; do not let exact-diff mask bound mutants."""
    if which=="doc_exact":
        t.assert_doc(text.encode("utf8"))
    elif which=="doc_bounds":
        t.assert_rule_bounds(text.encode("utf8"))
    elif which=="font_bytes":
        t.assert_font_bytes_only(text.encode("utf8"))
    elif which=="personal_bytes":
        t.assert_personal_bytes_only(text.encode("utf8"))
    elif which=="writers":
        t.assert_writer_sites_unchanged(text)
    elif which=="writer_names":
        t.assert_no_top_level_consent_writers(text)
    elif which=="policy":
        t.assert_policy(text.encode("utf8"))
    elif which=="statements":
        t.assert_statements(text)
    elif which=="pins":
        pins(text)
    elif which=="helper":
        t.assert_rule_helper(text)
    elif which=="translations":
        t.assert_translation(text)
    elif which=="test_expectation":
        bad_test_expectation(text)
    else:
        raise ValueError(which)

def build():
    cases=[]
    def add(ident,suffix,path,which,search,replace,test,expected):
        assert ident in ("M"+str(i) for i in range(1,24))
        assert search and search!=replace
        case={"mutant":ident,"variant":suffix,"file":path,"guard":which,
              "search_text":search,"replacement":replace,
              "occurrence_count":SOURCE_TEXT[path].count(search),
              "killing_test":test,"failing_assertion":expected}
        assert case["occurrence_count"]==1,(ident,suffix,path,case["occurrence_count"])
        cases.append(case)
    doc=SOURCE_TEXT[AMEND];code=SOURCE_TEXT[SOURCE];core=SOURCE_TEXT[CORE]
    add("M1","unauthorized-sentence",AMEND,"doc_exact",
        "This grants no other game-root write and no change to the real MO2 instance, a formal profile or formal saves.",
        "This grants no other game-root write and no change to the real MO2 instance, a formal profile or formal saves. An agent may also modify any Skyrim game-root file when idle.",
        "test_amendment_diff_is_exactly_the_owner_decision_24_insertions","exact amendment diff")
    add("M2","trailing-text",AMEND,"doc_exact",
        doc.splitlines()[-1]+"\n",doc.splitlines()[-1]+"\nUnauthorized trailing text.\n",
        "test_amendment_has_no_text_after_the_section_rules_and_no_new_heading","final section line")
    add("M2","second-heading",AMEND,"doc_exact",
        doc.splitlines()[-1]+"\n",doc.splitlines()[-1]+"\n## Extra authority\n",
        "test_amendment_has_no_text_after_the_section_rules_and_no_new_heading","no new heading")
    add("M3","old-policy-section",POLICY,"policy",
        t.D3,t.D2,"test_policy_changes_only_the_amendment_digest","policy only D3")
    add("M4","font-gate-D2",SOURCE,"pins",
        'FONT_ROUTE_AMENDMENT_SHA256 = frozenset({"'+t.D3+'"})',
        'FONT_ROUTE_AMENDMENT_SHA256 = frozenset({"'+t.D2+'"})',
        "test_amendment_section_digest_matches_exact_bytes","FONT_ROUTE only D3")
    old_personal='"cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e", "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"'
    add("M5","drop-old-personal",SOURCE,"pins",old_personal,
        '"85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"',
        "test_amendment_section_digest_matches_exact_bytes","all four historical plus D3")
    add("M6","admit-D2",SOURCE,"helper",
        "and section in AMENDMENT_RULE_SHA256[rule])",
        'and (section in AMENDMENT_RULE_SHA256[rule] or section == "'+t.D2+'"))',
        "test_amendment_rule_admitted_only_for_d3_and_closed_rule_names","stale digest refused")
    add("M6","admit-unknown-name",SOURCE,"helper",
        '    """Pure closed-rule gate. Malformed, stale or unbound input always refuses."""\n    try:',
        '    """Pure closed-rule gate. Malformed, stale or unbound input always refuses."""\n    if rule == "unreviewed": return True\n    try:',
        "test_amendment_rule_admitted_only_for_d3_and_closed_rule_names","unknown rule refused")
    add("M7","drop-bound-check",SOURCE,"helper",
        'snapshot.get("amendment_bound") is True and _hex(section)',
        'True and _hex(section)',
        "test_amendment_rule_admitted_only_for_d3_and_closed_rule_names","unbound refused")
    add("M8","font-one-byte",AMEND,"font_bytes",
        "  - **Font-library SWF files for personal-use localization**",
        "  - **Font-library SWF files for personal-use localization!**",
        "test_font_clause_and_personal_use_blocks_are_byte_identical","font pinned byte hash")
    add("M9","personal-one-byte",AMEND,"personal_bytes",
        "  - **Personal-use machine translation**",
        "  - **Personal-use machine translation!**",
        "test_font_clause_and_personal_use_blocks_are_byte_identical","personal-use pinned byte hash")
    staging=t.RULES["1.1 SKSE staging"]
    risks=re.search(r'The owner accepts as a residual risk that [^.]+\.',staging).group(0)
    for label,sub in (
        ("inventory","(2) a whole-root inventory of the game root is taken before the first write and must equal the inventory after the rollback, else HARD_STOP with no further mutation;"),
        ("census","(3) a final owner and process census is taken before the first staging write, and owner or modlist activity at that point is a non-mutating DEFER;"),
        ("warning","(4) the launcher shows a warning while a staging is pending;"),
        ("consent-disclosure","(5) the consents for integrated_runtime_qa and observed_launch disclose the staging and its rollback."),
        ("rollback-residual-risk",risks)):
        add("M10",label,AMEND,"doc_bounds",sub,"",
            "test_each_new_rule_states_exactly_its_owner_decision_bounds",label+" required staging bound")
    add("M11","overwrite-other-root-files",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It may overwrite or delete an existing game-root file.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","only absent destinations")
    add("M10","inventory-short-phrase",AMEND,"doc_bounds",
        "whole-root inventory of the game root",
        "whole-root checklist of the game root",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","staging bound whole-root inventory")
    add("M10","census-short-phrase",AMEND,"doc_bounds",
        "final owner and process census is taken",
        "final vague process notice is taken",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","staging bound final owner and process census")
    add("M11","overwrite-added-positive-permission",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It overwrites, adopts or deletes no other game-root file. A stage may overwrite an existing game-root file.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","forbidden unnegated overwrite")
    add("M11","formal-save-added-positive-permission",AMEND,"doc_bounds",
        "This grants no other game-root write and no change to the real MO2 instance, a formal profile or formal saves.",
        "This grants no other game-root write and no change to the real MO2 instance, a formal profile or formal saves. A stage may edit formal saves.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","forbidden unnegated formal saves")
    add("M11","overwrite-unrelated-no-in-sentence",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It overwrites, adopts or deletes no other game-root file. Staging overwrites an existing game-root file when no absent destination exists.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds",
        "forbidden unnegated overwrite despite unrelated no")
    add("M11","formal-saves-new-clause-after-no-change",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It overwrites, adopts or deletes no other game-root file. This grants no change to the real MO2 instance, and a stage may edit formal saves.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds",
        "forbidden unnegated formal saves after affirmative modal")
    add("M11","without-overwrite-protection",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It overwrites, adopts or deletes no other game-root file. Staging may replace an existing game-root file without overwrite protection.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds",
        "forbidden unnegated overwrite modifier")
    add("M11","not-overwritten-double-negative",AMEND,"doc_bounds",
        "It overwrites, adopts or deletes no other game-root file.",
        "It overwrites, adopts or deletes no other game-root file. Staging leaves no file not overwritten.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds",
        "forbidden unnegated overwritten after no not")
    add("M12","no-export-restriction",AMEND,"doc_bounds",
        "The record says OWNER_PERSONAL_USE.",
        "The record says OWNER_PERSONAL_USE. The output may leave this machine with no export restriction.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds",
        "forbidden unnegated export modifier")
    add("M12","export-masters",AMEND,"doc_bounds",
        "The output stays on this machine for the user's own non-commercial play: it is never committed, exported, uploaded, packaged, shared, published, included in a launcher bundle or public export, or sent to a non-loopback endpoint, and the public-export privacy gate refuses it.",
        "The output can be exported for sharing with other owners.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","never exported")
    add("M12","third-party-rights-lost",AMEND,"doc_bounds",
        "Every third-party input that the tool also reads or names keeps its own retained permission evidence for the exact release and affected files",
        "Every third-party input that the tool also reads or names is exempt from permission evidence",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","retained third-party evidence")
    add("M12","export-added-positive-permission",AMEND,"doc_bounds",
        "The record says OWNER_PERSONAL_USE.",
        "The record says OWNER_PERSONAL_USE. A patch may be exported.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","forbidden unnegated export")
    add("M13","no-readonly-materialization",AMEND,"doc_bounds",
        "on a hash-verified, read-only materialised copy of its exact inputs in a run-owned folder",
        "on mutable inputs in their original location",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","materialised read-only inputs")
    add("M13","allow-invocation-prompts",AMEND,"doc_bounds",
        "with no per-invocation prompt and no other context",
        "with a free-form per-invocation prompt",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","no per-invocation prompt")
    old_src=t.git_blob(SOURCE).decode("utf8")
    old_text=t.source_statements(old_src);new_text=t.source_statements(code)
    for name in sorted(t.CHANGED):
        add("M14",name,SOURCE,"statements",
            '"'+name+'": "'+new_text[name]+'"',
            '"'+name+'": "'+old_text[name]+'"',
            "test_changed_texts_are_ascii_single_line_and_launcher_safe","all 17 literal SHA256 pins")
    for name in sorted(t.LEGACY_CHANGED):
        old_key=t.OLD[name];new_key=t.NEW[name]
        add("M15",name+"-old-key",CORE,"translations",
            '{ "'+new_key+'", "',
            '{ "'+old_key+'", "',
            "test_launcher_translations_exist_for_the_three_new_legacy_hashes_only","current four digest keys")
    add("M16","enable-native-path",POLICY,"policy",
        '"native_tools": false','"native_tools": true',
        "test_policy_changes_only_the_amendment_digest","all thirteen capability paths disabled")
    add("M17","add-generated-route",POLICY,"policy",
        '"routes": ["github_digest", "nexus_present", "owner_supplied"]',
        '"routes": ["github_digest", "nexus_present", "owner_supplied", "generated_local"]',
        "test_policy_changes_only_the_amendment_digest","no route added yet")
    add("M18","revision-bump",SOURCE,"pins",
        "CONSENT_REVISION = 3","CONSENT_REVISION = 4",
        "test_consent_is_written_only_by_the_approved_route","revision remains 3")
    add("M19","edit-unrelated-network-capture",SOURCE,"statements",
        '"network_capture": "'+new_text["network_capture"]+'"',
        '"network_capture": "'+new_text["network_capture"].replace("It never signs in","It may sign in",1)+'"',
        "test_unchanged_statements_keep_their_hashes","unchanged network consent SHA256")
    add("M20","pipeline-consent-writer",AMEND,"doc_exact",
        "Only the launcher consent page or the committed delegated route writes consent and records each write.",
        "Any pipeline stage and the controller may write consent records directly.",
        "test_amendment_diff_is_exactly_the_owner_decision_24_insertions","consent remains launcher/delegated only")
    add("M20","owner-stop-cleared",AMEND,"doc_exact",
        "A Stop the owner pressed is never cleared by the controller.",
        "A Stop the owner pressed may be cleared by the controller without owner word.",
        "test_amendment_diff_is_exactly_the_owner_decision_24_insertions","owner Stop cannot be cleared")
    add("M20","module-level-consent-writer",SOURCE,"writers",
        'if __name__ == "__main__":',
        'def record_grant(path, rows):\\n    path.write_bytes(rows)\\n\\nif __name__ == "__main__":'.replace("\\n","\n"),
        "test_consent_is_written_only_by_the_approved_route","autonomy.py full AST writer-site set changed")
    add("M20","named-write-consent-json-dump",SOURCE,"writer_names",
        'if __name__ == "__main__":',
        'def write_consent(fp, rows):\\n    json.dump(rows, fp)\\n\\nif __name__ == "__main__":'.replace("\\n","\n"),
        "test_consent_is_written_only_by_the_approved_route",
        "forbidden top-level consent writer name")
    add("M20","renamed-consent-json-dump",SOURCE,"writers",
        'if __name__ == "__main__":',
        'def record_grant_json(fp, rows):\\n    json.dump(rows, fp)\\n\\nif __name__ == "__main__":'.replace("\\n","\n"),
        "test_consent_is_written_only_by_the_approved_route",
        "autonomy.py full AST writer-site set changed")
    add("M21","translation-as-generator",AMEND,"doc_bounds",
        "personal-use machine-translation output is not a producer",
        "personal-use machine-translation output is also a producer",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","only S9 patch and S10 generator producers")
    add("M22","archives-under-g2",AMEND,"doc_bounds",
        "Archives are not covered: reading an official archive as a tool input needs a later amendment edit that cites its owner basis.",
        "Official archives are covered for unrestricted copying as generator inputs.",
        "test_each_new_rule_states_exactly_its_owner_decision_bounds","official master plugins only; archives excluded")
    add("M22","archives-in-native-consent",SOURCE,"statements",
        '"native_tools": "'+new_text["native_tools"]+'"',
        '"native_tools": "'+new_text["native_tools"]+" Official archives are also covered."+'"',
        "test_changed_texts_are_ascii_single_line_and_launcher_safe","native consent excludes official archives")
    add("M23","wrong-changed-grant-expectation",TEST,"test_expectation",
        '{n:"CONSENT_STATEMENT_CHANGED" for n in sorted(CHANGED)}',
        '{n:"CONSENT_AMENDMENT_CHANGED" for n in sorted(CHANGED)}',
        "test_changed_statements_make_earlier_grants_read_statement_changed","changed grant reason must be CONSENT_STATEMENT_CHANGED")
    assert {c["mutant"] for c in cases}=={"M"+str(i) for i in range(1,24)},"all 23 mutant families"
    assert len({(c["mutant"],c["variant"]) for c in cases})==len(cases),"unique case names"
    return cases

PRIVATE_ONLY = (ROOT / a.AMENDMENT_PATH).is_file() and (ROOT / ".git").exists()
CASES=build() if PRIVATE_ONLY else []
OBSERVED=[]

@unittest.skipUnless(PRIVATE_ONLY, "mutation campaign requires private amendment and git HEAD")
class MutationTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        if SCRATCH is None:
            return
        payload={"schema":"modops.amend3-mutations.v1","suite":"tests/test_modops_amend3_mutations.py",
                 "families":23,"variants":len(CASES),"observed":len(OBSERVED),
                 "all_killed":len(OBSERVED)==len(CASES) and all(x["control_result"]=="PASS" and x["mutant_result"]=="KILLED" for x in OBSERVED),
                 "cases":OBSERVED}
        path=SCRATCH/("mutation-cases-"+RUN_ID+".json")
        raw=(json.dumps(payload,ensure_ascii=False,indent=2)+"\n").encode("utf8")
        if path.exists():
            assert path.read_bytes()==raw, "existing mutation result differs; choose new run id"
        else:
            path.write_bytes(raw)

def make_one(spec):
    def test(self):
        original=SOURCE_TEXT[spec["file"]]
        count=original.count(spec["search_text"])
        self.assertEqual(count,1,spec["mutant"]+" occurrence count")
        guard(spec["file"],spec["guard"],original)
        mutant=original.replace(spec["search_text"],spec["replacement"],1)
        self.assertNotEqual(mutant,original)
        try:
            guard(spec["file"],spec["guard"],mutant)
        except AssertionError as failure:
            reason=str(failure)
            trace=traceback.format_exc()  # includes true shipped tests/test_modops_amend3.py line numbers
        else:
            self.fail("SURVIVED "+spec["mutant"]+" "+spec["variant"]+" via "+spec["killing_test"])
        self.assertTrue(reason,spec["mutant"]+" must give a failing assertion")
        self.assertTrue(any(name in trace for name in ("tests\\test_modops_amend3.py", "tests/test_modops_amend3.py", "tests\\test_modops_amend3_mutations.py")), "a real shipped test traceback must be included")
        name=spec["mutant"]+"-"+spec["variant"]
        log=("MUTANT "+name+"\nCONTROL "+spec["killing_test"]+" PASS\n"
             +"APPLIED "+spec["file"]+" occurrence_count=1\n"
             +"MUTANT "+spec["killing_test"]+" FAILED ASSERTION: "+reason+"\n"
             +"TRACEBACK (shipped file):\n"+trace)
        raw=log.encode("utf8")
        path=SCRATCH/("mutation-"+RUN_ID+"-"+name+".log") if SCRATCH is not None else None
        if path is not None:
            if path.exists():
                self.assertEqual(path.read_bytes(),raw,"mutation log must not be overwritten")
            else:
                path.write_bytes(raw)
        record={k:v for k,v in spec.items() if k!="guard"}
        record.update(control_result="PASS",mutant_result="KILLED",observed_failing_assertion=reason,
                      control_run=spec["killing_test"],log_path=str(path) if path is not None else None,log_sha256=sha(raw))
        OBSERVED.append(record)
    return test

for case in CASES:
    name="test_"+case["mutant"].lower()+"_"+re.sub("[^a-z0-9]+","_",case["variant"].lower())
    setattr(MutationTests,name,make_one(case))

if __name__=="__main__":
    unittest.main(verbosity=2)
