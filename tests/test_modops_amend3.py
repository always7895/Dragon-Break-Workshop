"""OWNER-DECISION-24 AMEND-3: exact-byte, binding and synthetic-consent regression.
No live consent file is read or written. Never touches installed game/MO2.
"""
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import autonomy as au

D2="0f33895c7a2844196d75c684d881273203aaa2557a7506498b41001ac26f2ee7"
D3='aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016'
OLD={'autopilot': '8cf9391e64c5ba7baa0a31da5b3e87a6410edf1a08995011fa6903d58595bb6d', 'network_capture': 'c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e', 'observed_launch': 'e7d47d5a350c7c47b6ee776297ec5c1e91b61164ae0287cae99430eb4ba534d3', 'localization_admission': 'ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210', 'fixed_baseline': '8756582a1202173f0afb5c487e44061573d523b93d5b84a0189a95c54e53d695', 'source_adapters': 'f3bff833c842b5ee16b56ca24e8e34939f87232802d162ee16a273a0b097654a', 'hardware_selection': '8182698a63b0b6ca3772f7b4c1204081be2d76e3cf8ae8a0be5247af91da2009', 'selected_tools': '457a3782420f71f2df3b737036dafc96ba1bc929860cffce34f38450dcb890e2', 'automated_acquisition': '33bc310f79e786ab87782988dd5aba8a6c23311a9bab66c840082f8258c8e70a', 'install_categorize_sort': '068e0daa14769bebf4d9b2700f6fa21912de354ae50bfb5cbefbd62e7d47a068', 'conflict_analysis': 'd7b6e69d11f40d76d79711cafd2a9287f00359dbf633a6d00a5c7683a4ff58d3', 'patch_generation': '59fb2b3d3b5c9705704125f5cdf814f8c69ffd4d47494a602ea9bffc2419e3c8', 'native_tools': '39b40502c8d3d6d0d133b9be3821a69e3998c7c8a9188e18e9c25abd4e971ec6', 'integrated_localization': '2f3bf5ffb0167f92613d1a2997709a630fc809f1f1126b1b0bed285bb4655609', 'integrated_runtime_qa': 'd057c3effb7683c5fec0fec41bd89aba58d3e85137fab21b9d32b48f568d961a', 'local_promotion': '9567c31b5f18eda7f74c386548beb64e6bbd2095eab0977323a7b744c50a3ab1', 'minimized_launcher': 'da10f694beae59390a8cccbafd8146889dcd8f9c6edcc88f09005305184f22cd'}
NEW={'autopilot': '1f0dae46af7c922c8eaa1b32335ab5e2b0b3f525b5b67b81e85a5cc22ada9c63', 'network_capture': 'c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e', 'observed_launch': '9741e5f725f29fd05014c07c4bbdd3addc4d33459674041ff9432f9782d8bd48', 'localization_admission': '0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e', 'fixed_baseline': '8756582a1202173f0afb5c487e44061573d523b93d5b84a0189a95c54e53d695', 'source_adapters': 'f3bff833c842b5ee16b56ca24e8e34939f87232802d162ee16a273a0b097654a', 'hardware_selection': '8182698a63b0b6ca3772f7b4c1204081be2d76e3cf8ae8a0be5247af91da2009', 'selected_tools': '457a3782420f71f2df3b737036dafc96ba1bc929860cffce34f38450dcb890e2', 'automated_acquisition': '33bc310f79e786ab87782988dd5aba8a6c23311a9bab66c840082f8258c8e70a', 'install_categorize_sort': 'cfed05966786a7e521be076ae1de2f05c23fd7dd45cb9ab1bdb9969e7271659f', 'conflict_analysis': 'd7b6e69d11f40d76d79711cafd2a9287f00359dbf633a6d00a5c7683a4ff58d3', 'patch_generation': 'e8f398df2e84062efe776a2445aa7d3536b13c227d3fa1f7e13b422f8c3437ac', 'native_tools': '5a112e3e64d98d94f3bbc5884b828edb2460f45f85d08d86d36ca208b8853d8f', 'integrated_localization': '2f3bf5ffb0167f92613d1a2997709a630fc809f1f1126b1b0bed285bb4655609', 'integrated_runtime_qa': '68fd712d467287f7288f3414d5edfe30961c89ccac070c7c4043a2beec2f04d0', 'local_promotion': '9567c31b5f18eda7f74c386548beb64e6bbd2095eab0977323a7b744c50a3ab1', 'minimized_launcher': 'da10f694beae59390a8cccbafd8146889dcd8f9c6edcc88f09005305184f22cd'}
RULES={'1.1 SKSE staging': "  - **SKSE staging into the game root** (OWNER-DECISION-24, item 1). Only for the launch of the exact dedicated-instance trial under this item, the toolkit may write the receipt-owned trial SKSE loader and plugin files into absent destinations of the Skyrim game root, each by the exact path, size and SHA256 of the pinned runtime row, and must remove them again after the game exits. It overwrites, adopts or deletes no other game-root file. The write is allowed only while all of the following hold: (1) the staging happens immediately before that launch and the rollback runs immediately after the game exits, in a path that Stop, a crash or an exception cannot skip; (2) a whole-root inventory of the game root is taken before the first write and must equal the inventory after the rollback, else HARD_STOP with no further mutation; (3) a final owner and process census is taken before the first staging write, and owner or modlist activity at that point is a non-mutating DEFER; (4) the launcher shows a warning while a staging is pending; (5) the consents for integrated_runtime_qa and observed_launch disclose the staging and its rollback. The owner accepts as a residual risk that a rollback deferred by owner or modlist activity leaves the staged trial SKSE files in the game root until a receipt-bound protective rollback completes. This grants no other game-root write and no change to the real MO2 instance, a formal profile or formal saves. It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the toolkit's code for this rule.", '1.2 Overlay carry': "  - **Overlay carry into a launch-requested trial** (OWNER-DECISION-24, item 2). The personal-use machine-translation clause of item (g) covers admitting the loose Interface/Translations/*_english.txt tables that a receipt-bound non-launch run of the same installation built into the fresh disposable trial profile of a later launch-requested run of the toolkit-owned dedicated instance, for the same candidate set, through one short local admission stage that runs after install and audit, waits for nothing and starts no launch. Every input byte is re-proven against the new trial, and no other class, font, package archive or third-party right is covered. For the font exception above, the condition that the trial profile uses the font to display that translation is met by the static font-coverage chain of the admitted overlay together with the in-game measurement of the same launch's runtime scenarios; a launch whose receipt uses the font row without an admitted overlay stays refused. The output stays QUALITY_UNVERIFIED, is never PASS and never leaves this machine. It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the toolkit's code for this rule.", '1.3 Official masters': "- **(g2) Official game masters in local derived output** (OWNER-DECISION-24, item 3). A patch or generator output made for the user's own disposable trial profile may read, depend on or name the official base-game and Creation Club master plugins of the user's own licensed installation as masters, as classed by the exact base and Creation Club rows of the game inventory, and item (g) requires no permission row for those first-party master plugins. Archives are not covered: reading an official archive as a tool input needs a later amendment edit that cites its owner basis. The output stays on this machine for the user's own non-commercial play: it is never committed, exported, uploaded, packaged, shared, published, included in a launcher bundle or public export, or sent to a non-loopback endpoint, and the public-export privacy gate refuses it. Every third-party input that the tool also reads or names keeps its own retained permission evidence for the exact release and affected files, unknown permission still prohibits the corresponding derived output, owner approval alone grants no third-party right, and redistribution of game or third-party bytes is never allowed. A file that the game inventory does not class as an official master plugin gets no benefit from this rule. The record says OWNER_PERSONAL_USE. It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the toolkit's code for this rule.", '1.4 Native tools scope': "  - **Native tool scope** (OWNER-DECISION-24, item 4). Within the gates above, native_tools covers: (1) running a sealed generator, patcher or packer through its bounded runner on a hash-verified, read-only materialised copy of its exact inputs in a run-owned folder, with no replacement in place and no MO2 execution, whose output enters a dedicated-instance disposable trial only as a fresh install of a deterministic package; (2) one archive packer, admitted and pinned like any other tool, that builds a BSA or BA2 only from receipt-owned inputs whose rights cover repack, with every member round-tripped and every source archive left unchanged; (3) a generated-source route: a package produced on this machine by exactly one of two producers, a derived patch whose rights evidence is retained under item (g) or an output of a generator under this scope, may be admitted by a later run into a new disposable trial through its own acquisition route, listed as a separate entry of the policy acquisition routes, identified by SHA256 and bound to the producing receipt, scanned and inspected under the supply-chain rules, claiming no publisher, authenticity or third-party permission, with rights derived from that receipt only and never exported; personal-use machine-translation output is not a producer, because it is never packaged (item (g), clause 5), so this route never admits it; (4) run-generation-context and invocation consent mean the sealed plan, a fresh matching native_tools consent and the closed generation plan that names each tool, adapter, argument vector, input and output, with no per-invocation prompt and no other context. Each tool and adapter still needs its own admission and qualification, and an output that reads or names official master plugins follows item (g2), and official archives are not covered. It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the toolkit's code for this rule."}
CLOSING="It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the toolkit's code for this rule."
CHANGED=frozenset(("autopilot","observed_launch","localization_admission","install_categorize_sort","patch_generation","native_tools","integrated_runtime_qa"))
LEGACY_CHANGED=frozenset(("autopilot","observed_launch","localization_admission"))
CAP_CHANGED=CHANGED-LEGACY_CHANGED
SHA=lambda b:hashlib.sha256(b).hexdigest()

# Resolve the last approved D2 revision from the committed history, not HEAD:
# after AMEND-3 is committed HEAD is D3, and test baselines must remain D2.
# Public exports do not contain the private amendment or Git history and skip this suite.
_BASELINE_CACHE={}

def _baseline_revision():
    if "revision" not in _BASELINE_CACHE:
        revs=subprocess.run(["git","log","--format=%H","--",au.AMENDMENT_PATH],cwd=ROOT,
                            check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30).stdout.decode("ascii").splitlines()
        assert revs, "no amendment history for D2 baseline"
        for revision in revs:
            doc=subprocess.run(["git","show",revision+":"+au.AMENDMENT_PATH],cwd=ROOT,
                               check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30).stdout
            if SHA(amendment_section(doc))==D2:
                _BASELINE_CACHE["revision"]=revision
                break
        else:
            raise AssertionError("D2 baseline section was not found in committed amendment history")
    return _BASELINE_CACHE["revision"]

def git_blob(rel):
    key=("blob",rel)
    if key not in _BASELINE_CACHE:
        _BASELINE_CACHE[key]=subprocess.run(["git","show",_baseline_revision()+":"+rel],cwd=ROOT,
                                           check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30).stdout
    return _BASELINE_CACHE[key]

def amendment_section(blob):
    lines=blob.split(b"\n")
    if lines[-1]==b"":lines.pop()
    starts=[i for i,l in enumerate(lines) if l==b"## Autonomy amendment"]
    assert len(starts)==1, "single section heading"
    end=next((i for i in range(starts[0]+1,len(lines)) if lines[i].startswith(b"## ")),len(lines))
    return b"".join(line+b"\n" for line in lines[starts[0]:end])

def insert_after(t,prefix,block):
    ls=t.splitlines(keepends=True);indices=[i for i,x in enumerate(ls) if x.startswith(prefix)]
    assert len(indices)==1, "exact insertion anchor: "+prefix
    ls.insert(indices[0]+1,block+"\n")
    return "".join(ls)

def expected_amendment():
    baseline=git_blob(au.AMENDMENT_PATH).decode("utf8")
    assert SHA(amendment_section(baseline.encode()))==D2, "baseline D2 changed"
    out=baseline.replace("Owner decisions 2026-10-24.","Owner decisions 2026-10-24 and 2026-11-03 (OWNER-DECISION-24).",1)
    out=out.replace("It grants no authority outside toolkit-managed dedicated MO2 instances and their disposable trial/stable profiles.",
                    "It grants no authority outside toolkit-managed dedicated MO2 instances and their disposable trial/stable profiles, except the bounded SKSE staging window of item (h).",1)
    out=insert_after(out,"  - "+chr(96)+"run-generation-context"+chr(96)+" and each newly admitted native path",RULES["1.4 Native tools scope"])
    out=insert_after(out,"  - Font-library SWF admission is only the closed",RULES["1.2 Overlay carry"])
    assert out.count("\n- **(h) Runtime QA and promotion.")==1
    out=out.replace("\n- **(h) Runtime QA and promotion.","\n"+RULES["1.3 Official masters"]+"\n\n- **(h) Runtime QA and promotion.",1)
    out=insert_after(out,"  - Promotion records only local versioned profile status",RULES["1.1 SKSE staging"])
    return out.encode("utf8")

def font_block(raw):
    lines=raw.splitlines(keepends=True)
    start=next(i for i,line in enumerate(lines) if b"  - **Font-library SWF files for personal-use localization**" in line)
    end=next(i for i in range(start+1,len(lines)) if not lines[i].startswith(b"     ") or lines[i].startswith(b"  - "))
    return b"".join(lines[start:end])

def personal_block(raw):
    st=raw.index(b"  - **Personal-use machine translation**")
    end=raw.index(b"\n- **(",st)
    return raw[st:end]+b"\n"

def assert_doc(blob):
    assert b"\r" not in blob, "LF text only"
    assert blob==expected_amendment(), "amendment differs from two intro replacements and four exact OWNER-DECISION-24 quoted blocks"
    assert SHA(amendment_section(blob))==D3, "D3 exact bytes"
    assert sum(l.startswith(b"## ") for l in blob.splitlines())==1, "no new heading"
    assert blob.endswith(git_blob(au.AMENDMENT_PATH).splitlines(keepends=True)[-1]), "nothing after final line"
    baseline=git_blob(au.AMENDMENT_PATH)
    assert font_block(blob)==font_block(baseline), "font clause must remain byte-identical"
    assert personal_block(blob)==personal_block(baseline), "personal-use clause must remain byte-identical"
    assert (len(font_block(blob)),SHA(font_block(blob)))==(5017,au.FONT_CLAUSE_SHA256), "font pinned bytes"
    assert (len(personal_block(blob)),SHA(personal_block(blob)))==(2135,"f9afea678f54bf25b278ef4eaedfe218dad611012af00e34a403f515d75293ba"), "personal pinned bytes"

def rule_lines(blob):
    """Extract the four bound rules from the actual candidate bytes, never from RULES constants."""
    text=blob.decode("utf8")
    prefixes={
        "1.1 SKSE staging":"  - **SKSE staging into the game root**",
        "1.2 Overlay carry":"  - **Overlay carry into a launch-requested trial**",
        "1.3 Official masters":"- **(g2) Official game masters in local derived output**",
        "1.4 Native tools scope":"  - **Native tool scope**",
    }
    result={}
    for key,prefix in prefixes.items():
        found=[line for line in text.splitlines() if line.startswith(prefix)]
        assert len(found)==1, "exactly one live document rule: "+key
        result[key]=found[0]
    return result


def _rule_sentence_without_negation(rule, stem):
    """Reject widening by occurrence in a local clause, with tightly scoped denial.

    The reviewed document's exact rights-derived, never-exported closing
    is an existing negative-list exception, not a new export permission.
    """
    modal=re.compile(r"\b(?:allowed\s+to|may|can|could|shall|will|permits?|allows?)\b",re.I)
    negator=re.compile(r"\b(?:no|not|never|cannot|without)\b",re.I)
    for clause in re.split(r"(?<=[.!?])\s+|[;:]\s*",rule):
        for match in re.finditer(stem,clause,re.IGNORECASE):
            before=clause[:match.start()]
            after=clause[match.end():]
            word=match.group(0).lower()

            # Preserve only the precise inherited never-exported, public-
            # export privacy gate and public-export distribution list bans.
            if (word=="exported" and re.search(
                    r"\bwith rights derived from that receipt only and never\s+$",
                    before,re.I)):
                continue
            if word.startswith("export") and re.search(r"public\s*[- ]\s*$",before,re.I):
                if re.match(r"\s+privacy gate refuses it\b",after,re.I):
                    continue
                if (re.search(r"\bnever\b[^.;:]*\bincluded in a launcher bundle or public\s*[- ]\s*$",
                              before,re.I) and re.match(r"\s*(?:,|\b)",after)):
                    continue

            # 1. Affirmative FIRST. Neither cannot nor can not is a positive
            # modal; modal + not/never also cannot authorize a widening.
            for match_modal in modal.finditer(before):
                if not re.match(r"\s+(?:not|never)\b",before[match_modal.end():],re.I):
                    return True

            # 2. Formal-save no-change exception, only noun-list glue
            # (no modal/mutating verb and no newly joined verbal clause).
            if word.startswith("formal"):
                grants=list(re.finditer(r"\bno change to\b",before,re.I))
                if grants:
                    between=before[grants[-1].end():]
                    has_modal=bool(modal.search(between))
                    new_clause=bool(re.search(
                        r"\b(?:but|however|except|unless)\b|"
                        r"\b(?:and|but)\s+(?:(?:a|an|the)\s+)?"
                        r"(?:stage|agent|toolkit|controller|runner|process|it|they)\b",
                        between,re.I))
                    has_verb=bool(re.search(
                        r"\b(?:edit|edits|edited|change|changes|changed|"
                        r"modify|modifies|modified|overwrite|overwrites|"
                        r"delete|deletes|write|writes|move|moves|grant|grants)\b",
                        between,re.I))
                    if not (has_modal or new_clause or has_verb):
                        continue

            # Preserve the receipt's approved postposed no-other object.
            if word.startswith("overwrit") and re.match(
                    r"^\s*,\s*adopts\s+or\s+deletes\s+no\s+other\b",
                    after,re.I):
                continue

            # Preserve the approved never-governed distribution list.
            if re.search(r"\bnever\s+(?:committed|exported|uploaded|packaged|"
                         r"shared|published)\s*,\s*$",before,re.I):
                continue

            # 3. No/without denial: the stem must terminate the clause,
            # precede a comma, or join one of the eight specified connectors.
            # A noun modifier such as protection/restriction is NOT a denial.
            if re.search(r"\b(?:no|without)\s+(?:(?:the|any|other)\s+)?$",before,re.I):
                if re.match(r"\s*(?:$|,|(?:or|and|of|to|from|by|into|any)\b)",after,re.I):
                    continue

            # 4. A directly negated occurrence is safe only with EXACTLY
            # ONE no/not/never/cannot/without earlier in this clause.
            directly_negated=re.search(
                r"\b(?:may\s+not|can\s+not|must\s+not|shall\s+not|"
                r"should\s+not|could\s+not|will\s+not|cannot|never|not)\b"
                r"(?:\s+(?:be|ever|again|directly|locally|legally|"
                r"freely|permitted|allowed)){0,3}\s*$",
                before,re.I)
            if directly_negated and len(negator.findall(before))==1:
                continue
            return True
    return False


def assert_rule_bounds(blob):
    """Security bounds independent of the exact diff and of the expected-text RULES constant."""
    rules=rule_lines(blob)
    for name,rule in rules.items():
        assert rule.count(CLOSING)==1, "rule closing bound "+name
        # Any positive overwrite, export or formal-save permission violates the reviewed scope.
        for stem in (r"\boverwrit\w*\b",r"\bexport\w*\b",r"\bformal\s+saves?\b"):
            assert not _rule_sentence_without_negation(rule,stem), "forbidden unnegated "+stem+" in "+name
        assert not re.search(r"\breal MO2 instance may\b(?!\s+not\b)",rule,re.IGNORECASE), "forbidden real MO2 grant "+name
        for forbidden in ("may clear the owner's Stop","personal-use machine-translation output is also a producer",
                          "official archives are covered by this rule"):
            assert forbidden not in rule, "forbidden widening "+forbidden+" in "+name

    skse=rules["1.1 SKSE staging"]
    for phrase in ("absent destinations","immediately before","immediately after","whole-root inventory",
                   "final owner and process census","launcher shows a warning",
                   "integrated_runtime_qa and observed_launch","residual risk",
                   "receipt-bound protective rollback","It overwrites, adopts or deletes no other game-root file."):
        assert phrase in skse, "staging bound "+phrase
    overlay=rules["1.2 Overlay carry"]
    for phrase in ("Interface/Translations/*_english.txt","same candidate set","re-proven",
                   "static font-coverage chain","in-game measurement","QUALITY_UNVERIFIED",
                   "no other class, font, package archive or third-party right is covered"):
        assert phrase in overlay, "overlay bound "+phrase
    masters=rules["1.3 Official masters"]
    for phrase in ("official base-game and Creation Club master plugins","Archives are not covered",
                   "never committed, exported","third-party input that the tool also reads or names keeps its own retained permission evidence",
                   "OWNER_PERSONAL_USE","redistribution of game or third-party bytes is never allowed"):
        assert phrase in masters, "official masters bound "+phrase
    native=rules["1.4 Native tools scope"]
    for phrase in ("hash-verified, read-only materialised copy","one archive packer","exactly one of two producers",
                   "personal-use machine-translation output is not a producer",
                   "no per-invocation prompt","no other context","official archives are not covered"):
        assert phrase in native, "native scope bound "+phrase


def assert_font_bytes_only(blob):
    """Independent pinned-byte guard; never compares whole amendment to expected_amendment."""
    lines=blob.splitlines(keepends=True)
    starts=[i for i,line in enumerate(lines) if line.startswith(b"  - **Font-library SWF files for personal-use localization")]
    assert len(starts)==1, "font pinned clause exists"
    i=starts[0]
    end=next(j for j in range(i+1,len(lines)) if not lines[j].startswith(b"     ") or lines[j].startswith(b"  - "))
    raw=b"".join(lines[i:end])
    baseline=font_block(git_blob(au.AMENDMENT_PATH))
    assert raw==baseline and (len(raw),SHA(raw))==(5017,au.FONT_CLAUSE_SHA256), "font pinned byte hash"


def assert_personal_bytes_only(blob):
    """Independent personal-use block byte guard (2135 bytes, pinned base)."""
    lines=blob.splitlines(keepends=True)
    starts=[i for i,line in enumerate(lines) if line.startswith(b"  - **Personal-use machine translation")]
    assert len(starts)==1, "personal-use clause exists"
    i=starts[0]
    end=next(j for j in range(i+1,len(lines)) if lines[j].startswith(b"- **("))
    raw=b"".join(lines[i:end])
    baseline=personal_block(git_blob(au.AMENDMENT_PATH))
    assert raw==baseline and (len(raw),SHA(raw))==(2135,"f9afea678f54bf25b278ef4eaedfe218dad611012af00e34a403f515d75293ba"), "personal-use pinned byte hash"


def assert_policy(blob):
    original=git_blob(au.POLICY_PATH)
    assert original.count(D2.encode())==1, "prior binding exists once"
    assert blob==original.replace(D2.encode(),D3.encode()), "only the policy amendment digest may change"
    policy=json.loads(blob)
    assert policy["owner_amendment"]["sha256"]==D3, "policy D3"
    assert len(au.CAPABILITY_PATHS)==13
    assert all(policy["code_paths"][n] is False for n in au.CAPABILITY_PATHS), "all capability code paths remain disabled"
    assert policy["acquisition"]["routes"]==["github_digest","nexus_present","owner_supplied"], "routes unchanged"

def source_statements(source):
    parsed=ast.parse(source)
    def read(name):
        node=next(n for n in parsed.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
        return ast.literal_eval(node.value)
    return {**read("CONSENT_STATEMENTS"),**read("CAPABILITY_CONSENT_STATEMENTS")}

def assert_statements(source):
    statements=source_statements(source)
    assert set(statements)==set(NEW), "exactly 17 statement names"
    assert {k:SHA(v.encode()) for k,v in statements.items()}==NEW, "all 17 consent texts are exact hash-pinned"
    assert au.CONSENT_REVISION==3, "revision does not bump"
    for n,s in statements.items():
        assert s.isascii() and all(c not in s for c in ('"', "\\", "\n", "\r")), "single-line launcher-safe statement "+n

def assert_translation(source):
    block=source[source.index("static readonly Dictionary<string, string> Translations"):]
    block=block[:block.index("};")]
    items=dict(re.findall(r'\{ "([0-9a-f]{64})", "([^"]*)" \}',block))
    legacy={n:NEW[n] for n in ("autopilot","network_capture","observed_launch","localization_admission")}
    assert set(items)==set(legacy.values()), "exactly four current zh-TW statement digest keys"
    assert not set(OLD[n] for n in LEGACY_CHANGED)&set(items), "no stale AMEND-3 keys"
    for word in ("本機","SHA256","修補檔","產生器套件","收據","不宣稱發布者身分","絕不離開本機","後續全新試用"):
        assert word in items[NEW["autopilot"]], "generated-package zh disclosure "+word
    for word in ("下述 SKSE","字型庫","機器翻譯","不會等我停止使用鍵盤或滑鼠","回復","遊戲資料夾全域清單","收據所屬","原本不存在的位置","遊戲結束後立即移除","啟動器會持續警告","本機步驟","在地化同意"):
        assert word in items[NEW["observed_launch"]], "overlay/staging zh disclosure "+word
    assert "等待" not in items[NEW["observed_launch"]], "no waiting zh"
    for word in ("先前非啟動","介面表","可拋棄試用設定檔","標記的獨立 MO2 實例","同一安裝","啟動前","不轉移其他內容"):
        assert word in items[NEW["localization_admission"]], "carry zh disclosure "+word
    assert items[NEW["observed_launch"]].count("230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6")==1, "exemption rule exactly once"

# Full module-level AST writer-site pin against the exact initial R1 base, without line-number dependence.
WRITER_ATTRS=frozenset(("write_bytes","write_text","write","writelines","replace","mkdir",
                         "makedirs","unlink","remove","rename","rmdir","open",
                         "dump","copy","copyfile","copy2","copytree","move","link","symlink_to","touch"))
BASE_HEAD_AMEND3="54c2eeac7edc7f7d2aa40259fb98c1820670036c"


def writer_call_sites(source):
    """All potential write/rename/creation calls, including newly added module-level helpers."""
    sites=[]
    def walk(node,scope=()):
        current=scope+(node.name,) if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) else scope
        if isinstance(node,ast.Call):
            fun=node.func
            name=fun.attr if isinstance(fun,ast.Attribute) else fun.id if isinstance(fun,ast.Name) else None
            if name in WRITER_ATTRS:
                sites.append((".".join(current) or "<module>",ast.dump(node,include_attributes=False)))
        for child in ast.iter_child_nodes(node):
            walk(child,current)
    walk(ast.parse(source))
    return sorted(sites)


def assert_no_top_level_consent_writers(source):
    """R1 fail-closed name ban: no new write_consent or save_consent top-level function."""
    parsed=ast.parse(source)
    denied=[node.name for node in parsed.body
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))
            and node.name in ("write_consent","save_consent")]
    assert not denied, "forbidden top-level consent writer name: "+", ".join(denied)


def assert_writer_sites_unchanged(source):
    original=subprocess.run(["git","show",BASE_HEAD_AMEND3+":tools/autonomy.py"],cwd=ROOT,
                            check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30).stdout.decode("utf8")
    assert writer_call_sites(source)==writer_call_sites(original), "autonomy.py full AST writer-site set changed"


def assert_existing_consent_binding_regressions():
    """Run existing consent-language, clean build-stamp and digest-binding regressions.

    These three named tests do NOT inspect writer sites. Only the full AST pin
    and the restored top-level writer-name ban guard those write permissions.
    """
    import test_modops_autonomy
    import test_modops_autonomy_s0
    methods=(
        test_modops_autonomy.PolicyTests("test_the_consent_limit_names_the_launcher_and_its_delegated_route"),
        test_modops_autonomy.BuildStampTests("test_clean_exact_bytes_and_no_checkout_writes"),
        test_modops_autonomy_s0.DriftPinTests("test_the_consent_binding_literal_is_the_same_in_python_and_in_the_launcher_tests"),
    )
    result=unittest.TestResult()
    unittest.TestSuite(methods).run(result)
    assert result.testsRun==len(methods) and result.wasSuccessful(), "existing named consent-binding regressions failed: "+str(result.failures+result.errors)


def assert_rule_helper(source):
    tree=ast.parse(source)
    funcs=[x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name=="amendment_rule_admitted"]
    assert len(funcs)==1, "one rule gate"
    ns={"AMENDMENT_RULE_SHA256":au.AMENDMENT_RULE_SHA256, "_hex":au._hex}
    exec(compile(ast.Module(body=funcs,type_ignores=[]),"<synthetic-amend3-helper>","exec"),ns)
    f=ns["amendment_rule_admitted"]
    names=set(au.AMENDMENT_RULE_SHA256)
    assert names=={"skse_staging","overlay_carry","official_masters","native_tools_scope"}, "exactly four names"
    for name in names:
        assert au.AMENDMENT_RULE_SHA256[name]==frozenset({D3}), "only D3 admitted "+name
        assert f({"amendment_bound":True,"amendment_section_sha256":D3},name) is True, "bound D3 granted"
        for stale in (D2,"cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e",
                      "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935",None,"not-a-hex"):
            assert f({"amendment_bound":True,"amendment_section_sha256":stale},name) is False, "stale digest refused"
        for bound in (False,None,"true",0):
            assert f({"amendment_bound":bound,"amendment_section_sha256":D3},name) is False, "unbound refused"
    for rule in ("unknown","unreviewed","",None,123,[],{}):
        assert f({"amendment_bound":True,"amendment_section_sha256":D3},rule) is False, "unknown rule refused"
    for snapshot in (None,[],False,"bound",{"amendment_bound":True},{}):
        assert f(snapshot,"skse_staging") is False, "malformed snapshot refused"

def synthetic_consent_status():
    """Mock only file reads and the pre-commit HEAD binding; never create/read any consent record."""
    rows={name:{"granted":True,"statement_sha256":OLD[name] if name in CHANGED else NEW[name],
                "amendment_sha256":D2,"revision":au.CONSENT_REVISION,"at":"synthetic"}
          for name in NEW}
    record=json.dumps({"schema":au.CONSENT_SCHEMA,"consents":rows},sort_keys=True,separators=(",",":")).encode()
    with mock.patch.object(au,"_read",return_value=record):
        loaded=au.load_consent(Path("synthetic-consent-not-on-disk.json"))
    bound={"mode":"checkout","amendment_bound":True,"amendment_section_sha256":D3,"amendment_reason":"AMENDMENT_BOUND"}
    with mock.patch.object(au,"developer_layer",return_value=bound):
        with mock.patch.object(au,"load_consent",return_value=loaded):
            return au.status(root=ROOT,consent_path=Path("synthetic-consent-not-on-disk.json"))

PRIVATE_ONLY = (ROOT / au.AMENDMENT_PATH).is_file() and (ROOT / ".git").exists()

@unittest.skipUnless(PRIVATE_ONLY, "AMEND-3 exact amendment and private git HEAD exist only in the private review checkout")
class Amend3Tests(unittest.TestCase):
    def test_d2_baseline_remains_available_when_future_head_is_d3(self):
        current=(ROOT/au.AMENDMENT_PATH).read_bytes()
        historical=git_blob(au.AMENDMENT_PATH)
        future="a"*40
        prior="b"*40
        self.assertEqual(SHA(amendment_section(current)),D3)
        self.assertEqual(SHA(amendment_section(historical)),D2)
        def fake_git(args,**kwargs):
            if args[1]=="log":
                return subprocess.CompletedProcess(args,0,stdout=(future+"\n"+prior+"\n").encode("ascii"),stderr=b"")
            if args[1]=="show" and args[2]==future+":"+au.AMENDMENT_PATH:
                return subprocess.CompletedProcess(args,0,stdout=current,stderr=b"")
            if args[1]=="show" and args[2]==prior+":"+au.AMENDMENT_PATH:
                return subprocess.CompletedProcess(args,0,stdout=historical,stderr=b"")
            raise AssertionError("unexpected synthetic Git command: "+str(args))
        with mock.patch.dict(_BASELINE_CACHE,{},clear=True):
            with mock.patch.object(subprocess,"run",side_effect=fake_git):
                self.assertEqual(_baseline_revision(),prior)
                self.assertEqual(git_blob(au.AMENDMENT_PATH),historical)

    def test_amendment_diff_is_exactly_the_owner_decision_24_insertions(self):
        assert_doc((ROOT/au.AMENDMENT_PATH).read_bytes())

    def test_amendment_has_no_text_after_the_section_rules_and_no_new_heading(self):
        doc=(ROOT/au.AMENDMENT_PATH).read_bytes()
        self.assertEqual(sum(x.startswith(b"## ") for x in doc.splitlines()),1)
        self.assertTrue(doc.endswith(git_blob(au.AMENDMENT_PATH).splitlines(keepends=True)[-1]))
        self.assertEqual(doc,expected_amendment())

    def test_amendment_section_digest_matches_exact_bytes(self):
        doc=(ROOT/au.AMENDMENT_PATH).read_bytes()
        policy_raw,policy=au.load_policy(ROOT/au.POLICY_PATH)
        self.assertEqual(SHA(amendment_section(doc)),D3)
        self.assertEqual(policy["owner_amendment"]["sha256"],D3)
        self.assertEqual(au.FONT_ROUTE_AMENDMENT_SHA256,frozenset({D3}))
        self.assertEqual(au.PERSONAL_USE_AMENDMENT_SHA256,
                         frozenset({D3,D2,"cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e",
                                    "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"}))
        def git_stub(_root,*args):
            if args==("rev-parse","--show-toplevel"): return str(ROOT).encode()
            if args==("cat-file","blob","HEAD:"+au.POLICY_PATH): return policy_raw
            if args==("cat-file","blob","HEAD:"+au.AMENDMENT_PATH): return doc
            raise AssertionError("unexpected git call")
        with mock.patch.object(au,"_git",side_effect=git_stub):
            layer=au.developer_layer(ROOT,policy_raw,policy,consult_stamp=False)
        self.assertEqual((layer["amendment_bound"],layer["amendment_reason"],layer["amendment_section_sha256"]),
                         (True,"AMENDMENT_BOUND",D3))

    def test_font_clause_and_personal_use_blocks_are_byte_identical(self):
        doc=(ROOT/au.AMENDMENT_PATH).read_bytes();before=git_blob(au.AMENDMENT_PATH)
        self.assertEqual(font_block(doc),font_block(before))
        self.assertEqual(personal_block(doc),personal_block(before))
        assert_font_bytes_only(doc)
        assert_personal_bytes_only(doc)
        self.assertEqual((len(font_block(doc)),SHA(font_block(doc))),(au.FONT_CLAUSE_LENGTH,au.FONT_CLAUSE_SHA256))
        self.assertEqual((len(personal_block(doc)),SHA(personal_block(doc))),
                         (2135,"f9afea678f54bf25b278ef4eaedfe218dad611012af00e34a403f515d75293ba"))

    def test_each_new_rule_states_exactly_its_owner_decision_bounds(self):
        doc=(ROOT/au.AMENDMENT_PATH).read_bytes()
        assert_rule_bounds(doc)
        # Poison the expected RULES fixture: the guard must read actual candidate bytes.
        with mock.patch.dict(RULES,{"1.1 SKSE staging":"untrusted expected-text fixture"},clear=False):
            assert_rule_bounds(doc)
            tampered=doc.replace(b"whole-root inventory",b"whole-root checklist",1)
            with self.assertRaisesRegex(AssertionError,"staging bound whole-root inventory"):
                assert_rule_bounds(tampered)
        # Harness-only controls, never a change to the approved amendment document.
        anchor=b"It overwrites, adopts or deletes no other game-root file."
        self.assertEqual(doc.count(anchor),1)
        for denial in (
            b"The stage may not overwrite any other game-root file.",
            b"The stage cannot overwrite any other game-root file.",
            b"The stage must not overwrite any other game-root file.",
            b"The stage never overwrites any other game-root file.",
        ):
            assert_rule_bounds(doc.replace(anchor,anchor+b" "+denial,1))
        for widened in (
            b"Staging overwrites an existing game-root file when no absent destination exists.",
            b"Staging without authorization may overwrite an existing game-root file.",
            b"This grants no change to the real MO2 instance, and a stage may edit formal saves.",
            b"Staging may replace an existing game-root file without overwrite protection.",
            b"Staging leaves no file not overwritten.",
        ):
            with self.assertRaisesRegex(AssertionError,"forbidden unnegated"):
                assert_rule_bounds(doc.replace(anchor,anchor+b" "+widened,1))
        official_anchor=b"The record says OWNER_PERSONAL_USE."
        self.assertEqual(doc.count(official_anchor),1)
        with self.assertRaisesRegex(AssertionError,"forbidden unnegated"):
            assert_rule_bounds(doc.replace(
                official_anchor,official_anchor+
                b" The output may leave this machine with no export restriction.",1))

    def test_every_rule_names_the_pinned_set_closing_sentence(self):
        for name,text in RULES.items():
            self.assertEqual(text.count(CLOSING),1,name)
            self.assertIn(text,(ROOT/au.AMENDMENT_PATH).read_text(encoding="utf8"))

    def test_amendment_rule_admitted_only_for_d3_and_closed_rule_names(self):
        assert_rule_helper((ROOT/"tools/autonomy.py").read_text(encoding="utf8"))

    def test_policy_changes_only_the_amendment_digest(self):
        assert_policy((ROOT/au.POLICY_PATH).read_bytes())

    def test_changed_statements_make_earlier_grants_read_statement_changed(self):
        self.assertEqual(set(CHANGED),{n for n in NEW if OLD[n]!=NEW[n]})
        snap=synthetic_consent_status()
        reasons={n:snap["consents"][n]["reason"] for n in sorted(CHANGED)}
        self.assertEqual(reasons,{n:"CONSENT_STATEMENT_CHANGED" for n in sorted(CHANGED)})

    def test_unchanged_statements_keep_their_hashes(self):
        texts=source_statements((ROOT/"tools/autonomy.py").read_text(encoding="utf8"))
        self.assertEqual({n:SHA(t.encode()) for n,t in texts.items()},NEW)
        self.assertEqual({n:NEW[n] for n in set(NEW)-CHANGED},{n:OLD[n] for n in set(NEW)-CHANGED})
        self.assertEqual(len(NEW)-len(CHANGED),10)

    def test_unchanged_statement_grants_under_the_old_section_read_amendment_changed(self):
        snap=synthetic_consent_status()
        self.assertTrue(snap["amendment_bound"])
        self.assertEqual({n:snap["consents"][n]["reason"] for n in set(NEW)-CHANGED},
                         {n:"CONSENT_AMENDMENT_CHANGED" for n in set(NEW)-CHANGED})
        for n in au.CAPABILITY_PATHS:
            self.assertEqual(snap["code_paths"][n]["reason"],"CODE_PATH_DISABLED")

    def test_changed_texts_are_ascii_single_line_and_launcher_safe(self):
        assert_statements((ROOT/"tools/autonomy.py").read_text(encoding="utf8"))

    def test_changed_texts_contain_their_disclosures(self):
        t=source_statements((ROOT/"tools/autonomy.py").read_text(encoding="utf8"))
        expected={
            "autopilot":("patch or generator package","SHA256","never leaves this machine"),
            "observed_launch":("font-library file","SKSE files","absent places","inventory","launcher warns"),
            "localization_admission":("later launch","non-launch run","nothing else is carried over"),
            "install_categorize_sort":("patch or generator package","earlier run","receipt"),
            "patch_generation":("every third-party input","official base-game and Creation Club master plugins","never exported"),
            "native_tools":("read-only copy","one archive packer","no publisher","official base-game and Creation Club master plugins","asks me nothing per invocation"),
            "integrated_runtime_qa":("30 to 60 minutes","screenshots","keyboard and mouse input","SKSE files","inventory","rollback"),
        }
        self.assertEqual(set(expected),set(CHANGED))
        for name,phrases in expected.items():
            for phrase in phrases:
                self.assertIn(phrase,t[name],name+": "+phrase)

    def test_launcher_translations_exist_for_the_three_new_legacy_hashes_only(self):
        assert_translation((ROOT/"tools/Launcher/Core.cs").read_text(encoding="utf8"))

    def test_consent_is_written_only_by_the_approved_route(self):
        src=(ROOT/"tools/autonomy.py").read_text(encoding="utf8")
        assert_no_top_level_consent_writers(src)  # writer name ban from R1
        assert_writer_sites_unchanged(src)  # all write/move/copy AST calls, including module-level helpers
        assert_existing_consent_binding_regressions()  # only consent-language/binding tests, not writer-site tests
        self.assertEqual(au.CONSENT_REVISION,3)

    def test_no_slice_caller_of_amendment_rule_admitted_exists_yet(self):
        for rel in ("tools/autonomy.py","tools/autopilot.py","tools/modops.py","tools/toolchain.py"):
            tree=ast.parse((ROOT/rel).read_text(encoding="utf8"))
            calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and
                   (isinstance(n.func,ast.Name) and n.func.id=="amendment_rule_admitted" or
                    isinstance(n.func,ast.Attribute) and n.func.attr=="amendment_rule_admitted")]
            self.assertEqual(calls,[],rel)

if __name__=="__main__":
    unittest.main(verbosity=2)
