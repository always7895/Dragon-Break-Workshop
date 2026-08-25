from pathlib import Path
import json
import subprocess
import textwrap

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "internal/modlistplanner/adaptive_plan.go"
HELPER = ROOT / "internal/modlistplanner/adaptive_required_goals.go"
TEST = ROOT / "internal/modlistplanner/adaptive_required_goals_test.go"
POLICY = ROOT / "config/event141-adaptive-5000-lifecycle-policy.json"
CONTRACT = ROOT / "config/event141-adaptive-5000-lifecycle-contract.json"


def restore_plan_if_needed() -> None:
    try:
        current = PLAN.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = ""
    if current.lstrip().startswith("package modlistplanner"):
        return
    revisions = subprocess.check_output(
        ["git", "rev-list", "HEAD^", "--", str(PLAN.relative_to(ROOT))],
        cwd=ROOT,
        text=True,
    ).splitlines()
    for revision in revisions:
        candidate = subprocess.run(
            ["git", "show", f"{revision}:{PLAN.relative_to(ROOT).as_posix()}"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        if candidate.returncode == 0 and candidate.stdout.lstrip().startswith("package modlistplanner"):
            PLAN.write_text(candidate.stdout, encoding="utf-8")
            return
    raise SystemExit("unable to recover a valid adaptive_plan.go from Git history")


def apply_required_goal_phase() -> None:
    source = PLAN.read_text(encoding="utf-8")
    if "requiredGoalPhase := range []bool{true, false}" in source:
        return
    anchor = "\n\tfor _, id := range ids {\n"
    start = source.find(anchor, source.find("sort.Slice(ids"))
    end = source.find("\n\tif len(state.selected) == 0 {", start)
    if start < 0 or end < 0:
        raise SystemExit("adaptive selection loop anchors not found")
    loop = source[start + 1 : end]
    dependency_gate = """\t\tif dependencyReason != \"\" {\n\t\t\tblocked[id] = dependencyReason\n\t\t\tcontinue\n\t\t}\n"""
    if dependency_gate not in loop:
        raise SystemExit("dependency closure gate anchor not found")
    required_gate = """\t\tif requiredGoalPhase && !adaptiveClosureAddsUnmetRequiredGoal(\n\t\t\tclosure,\n\t\t\tevidenceByID,\n\t\t\tstate.features,\n\t\t\tstate.domains,\n\t\t\trequest.RequiredFeatureKeys,\n\t\t\trequest.RequiredDomainKeys,\n\t\t) {\n\t\t\tcontinue\n\t\t}\n"""
    loop = loop.replace(dependency_gate, dependency_gate + required_gate, 1)
    wrapper = """\tfor _, requiredGoalPhase := range []bool{true, false} {\n\t\t// Phase one reserves the bounded frontier for still-unmet mandatory\n\t\t// feature/domain goals. Optional candidates can consume only the\n\t\t// remaining capacity after every mandatory goal has been covered.\n\t\tif !requiredGoalPhase && !adaptiveRequiredGoalsComplete(\n\t\t\tstate.features,\n\t\t\tstate.domains,\n\t\t\trequest.RequiredFeatureKeys,\n\t\t\trequest.RequiredDomainKeys,\n\t\t) {\n\t\t\tbreak\n\t\t}\n""" + textwrap.indent(loop, "\t") + "\n\t}"
    PLAN.write_text(source[: start + 1] + wrapper + source[end:], encoding="utf-8")


restore_plan_if_needed()
apply_required_goal_phase()

HELPER.write_text(
    '''package modlistplanner

// adaptiveClosureAddsUnmetRequiredGoal evaluates the complete dependency
// closure. A mandatory capability supplied by a dependency therefore reserves
// first-phase capacity even when the root candidate itself is optional.
func adaptiveClosureAddsUnmetRequiredGoal(
	closure []string,
	evidenceByID map[string]AdaptiveEvidence,
	coveredFeatures map[string]bool,
	coveredDomains map[string]bool,
	requiredFeatures []string,
	requiredDomains []string,
) bool {
	requiredFeatureSet := make(map[string]bool, len(requiredFeatures))
	for _, value := range requiredFeatures {
		requiredFeatureSet[value] = true
	}
	requiredDomainSet := make(map[string]bool, len(requiredDomains))
	for _, value := range requiredDomains {
		requiredDomainSet[value] = true
	}
	for _, id := range closure {
		evidence, ok := evidenceByID[id]
		if !ok {
			continue
		}
		for _, value := range evidence.FeatureKeys {
			if requiredFeatureSet[value] && !coveredFeatures[value] {
				return true
			}
		}
		for _, value := range evidence.DomainKeys {
			if requiredDomainSet[value] && !coveredDomains[value] {
				return true
			}
		}
	}
	return false
}

func adaptiveRequiredGoalsComplete(
	coveredFeatures map[string]bool,
	coveredDomains map[string]bool,
	requiredFeatures []string,
	requiredDomains []string,
) bool {
	for _, value := range requiredFeatures {
		if !coveredFeatures[value] {
			return false
		}
	}
	for _, value := range requiredDomains {
		if !coveredDomains[value] {
			return false
		}
	}
	return true
}
''',
    encoding="utf-8",
)

TEST.write_text(
    '''package modlistplanner

import "testing"

func TestAdaptiveRequiredGoalPhaseUsesCompleteDependencyClosure(t *testing.T) {
	evidence := map[string]AdaptiveEvidence{
		"root":       {CandidateID: "root", FeatureKeys: []string{"optional.feature"}},
		"dependency": {CandidateID: "dependency", FeatureKeys: []string{"required.feature"}},
	}
	if !adaptiveClosureAddsUnmetRequiredGoal(
		[]string{"root", "dependency"}, evidence,
		map[string]bool{}, map[string]bool{},
		[]string{"required.feature"}, nil,
	) {
		t.Fatal("dependency-provided mandatory feature must reserve first-phase capacity")
	}
}

func TestAdaptiveRequiredGoalPhaseExcludesOptionalOnlyClosure(t *testing.T) {
	evidence := map[string]AdaptiveEvidence{
		"optional": {CandidateID: "optional", FeatureKeys: []string{"optional.feature"}, DomainKeys: []string{"optional.domain"}},
	}
	if adaptiveClosureAddsUnmetRequiredGoal(
		[]string{"optional"}, evidence,
		map[string]bool{}, map[string]bool{},
		[]string{"required.feature"}, []string{"required.domain"},
	) {
		t.Fatal("optional-only closure must not consume mandatory-goal phase capacity")
	}
}

func TestAdaptiveRequiredGoalPhaseDoesNotReconsumeCoveredGoal(t *testing.T) {
	evidence := map[string]AdaptiveEvidence{
		"provider": {CandidateID: "provider", FeatureKeys: []string{"required.feature"}, DomainKeys: []string{"required.domain"}},
	}
	if adaptiveClosureAddsUnmetRequiredGoal(
		[]string{"provider"}, evidence,
		map[string]bool{"required.feature": true}, map[string]bool{"required.domain": true},
		[]string{"required.feature"}, []string{"required.domain"},
	) {
		t.Fatal("already-covered mandatory goals must not reserve capacity twice")
	}
}

func TestAdaptiveRequiredGoalsCompleteRequiresEveryFeatureAndDomain(t *testing.T) {
	if !adaptiveRequiredGoalsComplete(
		map[string]bool{"feature": true}, map[string]bool{"domain": true},
		[]string{"feature"}, []string{"domain"},
	) {
		t.Fatal("complete required goal set reported incomplete")
	}
	if adaptiveRequiredGoalsComplete(
		map[string]bool{"feature": true}, map[string]bool{},
		[]string{"feature"}, []string{"domain"},
	) {
		t.Fatal("missing required domain reported complete")
	}
}
''',
    encoding="utf-8",
)

policy = json.loads(POLICY.read_text(encoding="utf-8"))
selection = policy.setdefault("selection", {})
selection["required_goal_first_admission"] = True
selection["optional_candidates_consume_only_remaining_capacity"] = True
selection["required_goal_phase_evaluates_dependency_closure"] = True
cases = policy.setdefault("qualification_cases", [])
for case in (
    "required_goal_provider_capacity_reserved_before_optional_candidates",
    "dependency_closure_required_goal_provider_capacity_reserved",
    "covered_required_goal_does_not_consume_required_phase_again",
):
    if case not in cases:
        cases.append(case)
POLICY.write_text(json.dumps(policy, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
contract["required_goal_first_admission"] = True
contract["optional_candidates_consume_only_remaining_capacity"] = True
contract["required_goal_phase_evaluates_dependency_closure"] = True
contract["required_goal_priority_tests"] = [
    "TestAdaptiveRequiredGoalPhaseUsesCompleteDependencyClosure",
    "TestAdaptiveRequiredGoalPhaseExcludesOptionalOnlyClosure",
    "TestAdaptiveRequiredGoalPhaseDoesNotReconsumeCoveredGoal",
    "TestAdaptiveRequiredGoalsCompleteRequiresEveryFeatureAndDomain",
]
bound = contract.setdefault("bound_files", {})
bound.setdefault("internal/modlistplanner/adaptive_required_goals.go", {})
bound.setdefault("internal/modlistplanner/adaptive_required_goals_test.go", {})
CONTRACT.write_text(json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

subprocess.run(["gofmt", "-w", str(PLAN), str(HELPER), str(TEST)], check=True)
contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
for relative, metadata in contract["bound_files"].items():
    path = ROOT / relative
    if not path.exists():
        raise SystemExit(f"bound file missing: {relative}")
    metadata["git_blob_sha"] = subprocess.check_output(
        ["git", "hash-object", "--", relative], cwd=ROOT, text=True
    ).strip()
CONTRACT.write_text(json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
