package progressiveqa

import (
	"fmt"
	"regexp"
	"strings"
	"time"
)

type Lane string

const (
	PerModStatic       Lane = "PER_MOD_STATIC"
	PerBatchAggregate  Lane = "PER_BATCH_AGGREGATE"
	MilestoneSmoke     Lane = "MILESTONE_SMOKE"
	ModSetFreezeGlobal Lane = "MOD_SET_FREEZE_GLOBAL"
)

type Status string

const (
	StaticPass           Status = "STATIC_PASS"
	AutomatedRuntimePass Status = "AUTOMATED_RUNTIME_PASS"
	RuntimeUnknown       Status = "RUNTIME_UNKNOWN"
	AutomationGap        Status = "AUTOMATION_GAP"
	RuntimeFail          Status = "RUNTIME_FAIL"
)

var sha256Pattern = regexp.MustCompile(`^[0-9A-Fa-f]{64}$`)

var lanes = []Lane{PerModStatic, PerBatchAggregate, MilestoneSmoke, ModSetFreezeGlobal}

type Identity struct {
	SourceSHA256  string `json:"source_sha256"`
	ToolSHA256    string `json:"tool_sha256"`
	RuntimeSHA256 string `json:"runtime_sha256"`
	ConfigSHA256  string `json:"config_sha256"`
	OutputSHA256  string `json:"output_sha256"`
}

type RuntimeSignal struct {
	SourceSHA256   string `json:"source_sha256"`
	EvidenceSHA256 string `json:"evidence_sha256"`
}

type Evidence struct {
	Lane                      Lane            `json:"lane"`
	Status                    Status          `json:"status"`
	Identity                  Identity        `json:"identity"`
	CompletedAt               time.Time       `json:"completed_at"`
	ReusableUntil             time.Time       `json:"reusable_until"`
	RuntimeAuthorized         bool            `json:"runtime_authorized"`
	IndependentRuntimeSignals int             `json:"independent_runtime_signals"`
	RuntimeSignals            []RuntimeSignal `json:"runtime_signals,omitempty"`
	SyntheticOnly             bool            `json:"synthetic_only"`
}

type Request struct {
	TargetLane      Lane       `json:"target_lane"`
	EvaluationAt    time.Time  `json:"evaluation_at"`
	CurrentIdentity Identity   `json:"current_identity"`
	Evidence        []Evidence `json:"evidence"`
}

type Decision struct {
	Admitted     bool   `json:"admitted"`
	ReusedLanes  []Lane `json:"reused_lanes"`
	NextRequired Lane   `json:"next_required,omitempty"`
	Reason       string `json:"reason"`
}

func Evaluate(req Request) Decision {
	target := laneIndex(req.TargetLane)
	if target < 0 {
		return reject("unknown target lane", "")
	}
	if req.EvaluationAt.IsZero() || req.EvaluationAt.Location() != time.UTC {
		return reject("evaluation time must be nonzero UTC", lanes[0])
	}
	current, ok := canonicalIdentity(req.CurrentIdentity)
	if !ok {
		return reject("current identity is incomplete or malformed", lanes[0])
	}
	if len(req.Evidence) != target+1 {
		return reject("evidence cardinality does not exactly cover the target ladder", lanes[0])
	}
	reused := make([]Lane, 0, target+1)
	for i := 0; i <= target; i++ {
		record := req.Evidence[i]
		expectedLane := lanes[i]
		if record.Lane != expectedLane {
			return rejectWith(reused, "evidence lanes must be exact, unique, and ordered", expectedLane)
		}
		identity, valid := canonicalIdentity(record.Identity)
		if !valid || identity != current {
			return rejectWith(reused, "complete evidence identity drifted", expectedLane)
		}
		if record.CompletedAt.IsZero() || record.ReusableUntil.IsZero() ||
			record.CompletedAt.Location() != time.UTC || record.ReusableUntil.Location() != time.UTC ||
			record.CompletedAt.After(req.EvaluationAt) || !record.ReusableUntil.After(record.CompletedAt) ||
			!req.EvaluationAt.Before(record.ReusableUntil) {
			return rejectWith(reused, "evidence is future-dated, expired, or has an invalid reuse interval", expectedLane)
		}
		if i < 2 {
			if record.Status != StaticPass || record.RuntimeAuthorized || record.IndependentRuntimeSignals != 0 || len(record.RuntimeSignals) != 0 {
				return rejectWith(reused, "static lane does not contain an admissible static PASS", expectedLane)
			}
		} else if record.Status != AutomatedRuntimePass || !record.RuntimeAuthorized ||
			record.SyntheticOnly || !validIndependentRuntimeSignals(record) {
			return rejectWith(reused, "runtime lane lacks authorized non-synthetic multi-signal runtime PASS", expectedLane)
		}
		reused = append(reused, expectedLane)
	}
	return Decision{Admitted: true, ReusedLanes: reused, Reason: "exact progressive QA evidence remains reusable"}
}

func validIndependentRuntimeSignals(record Evidence) bool {
	if record.IndependentRuntimeSignals < 2 || record.IndependentRuntimeSignals != len(record.RuntimeSignals) || len(record.RuntimeSignals) > 16 {
		return false
	}
	sources := make(map[string]struct{}, len(record.RuntimeSignals))
	evidence := make(map[string]struct{}, len(record.RuntimeSignals))
	for _, signal := range record.RuntimeSignals {
		source := strings.ToUpper(signal.SourceSHA256)
		identity := strings.ToUpper(signal.EvidenceSHA256)
		if !sha256Pattern.MatchString(source) || !sha256Pattern.MatchString(identity) {
			return false
		}
		if _, exists := sources[source]; exists {
			return false
		}
		if _, exists := evidence[identity]; exists {
			return false
		}
		sources[source] = struct{}{}
		evidence[identity] = struct{}{}
	}
	return true
}

func laneIndex(lane Lane) int {
	for i, candidate := range lanes {
		if lane == candidate {
			return i
		}
	}
	return -1
}

func canonicalIdentity(identity Identity) (Identity, bool) {
	values := []*string{&identity.SourceSHA256, &identity.ToolSHA256, &identity.RuntimeSHA256, &identity.ConfigSHA256, &identity.OutputSHA256}
	for _, value := range values {
		if !sha256Pattern.MatchString(*value) {
			return Identity{}, false
		}
		*value = strings.ToUpper(*value)
	}
	return identity, true
}

func reject(reason string, next Lane) Decision {
	return Decision{NextRequired: next, Reason: reason}
}

func rejectWith(reused []Lane, reason string, next Lane) Decision {
	return Decision{ReusedLanes: append([]Lane(nil), reused...), NextRequired: next, Reason: fmt.Sprintf("%s: %s", next, reason)}
}
