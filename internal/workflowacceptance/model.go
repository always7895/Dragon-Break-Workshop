// Package workflowacceptance qualifies development evidence, never runtime authority.
package workflowacceptance

import (
	"encoding/json"
	"errors"

	"regexp"
	"skyrimmodops/supervisor/internal/jsonx"
	"sort"
	"strings"
	"time"
)

type Policy struct {
	Repository       string `json:"repository"`
	Role             string `json:"role"`
	Head             string `json:"head"`
	CommitAt         string `json:"commit_at"`
	ReceiptCreatedAt string `json:"receipt_created_at"`
	EvaluationAt     string `json:"evaluation_at"`
	Lanes            []Lane `json:"lanes"`
}
type Lane struct {
	WorkflowID   int64    `json:"workflow_id"`
	WorkflowPath string   `json:"workflow_path"`
	WorkflowName string   `json:"workflow_name"`
	Event        string   `json:"event"`
	Jobs         []string `json:"jobs"`
	RunID        int64    `json:"run_id,omitempty"`
	RunAttempt   int64    `json:"run_attempt,omitempty"`
}
type Run struct {
	ID         int64  `json:"id"`
	Attempt    int64  `json:"run_attempt"`
	WorkflowID int64  `json:"workflow_id"`
	Path       string `json:"path"`
	Name       string `json:"name"`
	Event      string `json:"event"`
	Head       string `json:"head_sha"`
	Repository struct {
		FullName string `json:"full_name"`
	} `json:"repository"`
	Status     string `json:"status"`
	Conclusion string `json:"conclusion"`
	Created    string `json:"created_at"`
	Started    string `json:"run_started_at"`
	Updated    string `json:"updated_at"`
}
type Step struct {
	Number     int64  `json:"number"`
	Name       string `json:"name"`
	Status     string `json:"status"`
	Conclusion string `json:"conclusion"`
	Started    string `json:"started_at"`
	Completed  string `json:"completed_at"`
}
type Job struct {
	ID         int64  `json:"id"`
	RunID      int64  `json:"run_id"`
	Attempt    int64  `json:"run_attempt"`
	Head       string `json:"head_sha"`
	Name       string `json:"name"`
	Status     string `json:"status"`
	Conclusion string `json:"conclusion"`
	RunnerID   int64  `json:"runner_id"`
	RunnerName string `json:"runner_name"`
	Started    string `json:"started_at"`
	Completed  string `json:"completed_at"`
	Steps      []Step `json:"steps"`
}
type Evidence struct {
	WorkflowID     int64     `json:"workflow_id"`
	RunID          int64     `json:"run_id"`
	RunAttempt     int64     `json:"run_attempt"`
	CompletedAt    time.Time `json:"completed_at"`
	SnapshotSHA256 string    `json:"snapshot_sha256"`
}
type Result struct {
	Reason          string     `json:"reason"`
	Role            string     `json:"role"`
	Head            string     `json:"head"`
	ObservedAt      time.Time  `json:"observed_at"`
	Lanes           []Evidence `json:"lanes,omitempty"`
	FinalAcceptance bool       `json:"final_acceptance"`
}

func failure(reason string) error { return errors.New(reason) }

// Decode rejects duplicate (including case-folded) keys at every depth. API
// responses may have additional fields; policy input may not.
func Decode(data []byte, dst any, policy bool) error {
	if err := jsonx.DecodeOneUnique(data, dst, policy, true); err != nil {
		return failure("JSON_SCHEMA_INVALID")
	}
	var object map[string]json.RawMessage
	if jsonx.DecodeOne(data, &object, false) != nil || object == nil {
		return failure("JSON_OBJECT_REQUIRED")
	}
	if policy {
		if err := exactKeys(object, []string{"repository", "role", "head", "commit_at", "receipt_created_at", "evaluation_at", "lanes"}, nil); err != nil {
			return err
		}
		var lanes []map[string]json.RawMessage
		if json.Unmarshal(object["lanes"], &lanes) != nil {
			return failure("POLICY_LANES_INVALID")
		}
		for _, lane := range lanes {
			if err := exactKeys(lane, []string{"workflow_id", "workflow_path", "workflow_name", "event", "jobs"}, []string{"run_id", "run_attempt"}); err != nil {
				return err
			}
			for _, key := range []string{"run_id", "run_attempt"} {
				if value, ok := lane[key]; ok {
					var id int64
					if json.Unmarshal(value, &id) != nil || id <= 0 {
						return failure("PIN_ID_INVALID")
					}
				}
			}
		}
	}
	return nil
}
func exactKeys(object map[string]json.RawMessage, required, optional []string) error {
	allowed := map[string]bool{}
	for _, key := range required {
		allowed[key] = true
		if value, ok := object[key]; !ok || string(value) == "null" {
			return failure("POLICY_FIELD_MISSING_OR_NULL")
		}
	}
	for _, key := range optional {
		allowed[key] = true
	}
	for key := range object {
		if !allowed[key] {
			return failure("POLICY_FIELD_UNKNOWN_OR_WRONG_CASE")
		}
	}
	return nil
}

var shaPattern = regexp.MustCompile(`^[0-9a-f]{40}$`)
var repoPattern = regexp.MustCompile(`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`)
var stampPattern = regexp.MustCompile(`^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?(Z|[+-](0[0-9]|1[0-9]|2[0-3]):[0-5][0-9])$`)

func timestamp(s string) (time.Time, error) {
	if !stampPattern.MatchString(s) {
		return time.Time{}, failure("TIMESTAMP_INVALID")
	}
	t, err := time.Parse(time.RFC3339Nano, s)
	if err != nil || t.IsZero() || t.Year() < 1970 {
		return time.Time{}, failure("TIMESTAMP_INVALID")
	}
	return t.UTC(), nil
}
func (p Policy) Validate(now time.Time) error {
	if !repoPattern.MatchString(p.Repository) || !shaPattern.MatchString(p.Head) || (p.Role != "implementation" && p.Role != "receipt") || len(p.Lanes) == 0 || len(p.Lanes) > 16 {
		return failure("POLICY_IDENTITY_INVALID")
	}
	commit, err := timestamp(p.CommitAt)
	if err != nil {
		return err
	}
	receipt, err := timestamp(p.ReceiptCreatedAt)
	if err != nil {
		return err
	}
	evaluation, err := timestamp(p.EvaluationAt)
	if err != nil {
		return err
	}
	if evaluation.After(now.Add(5*time.Second)) || now.Sub(evaluation) > 5*time.Minute || receipt.After(evaluation) || commit.After(evaluation) {
		return failure("POLICY_CLOCK_INVALID")
	}
	if (p.Role == "implementation" && !commit.Before(receipt)) || (p.Role == "receipt" && commit.Before(receipt)) {
		return failure("ROLE_CHRONOLOGY_INVALID")
	}
	ids, paths, names := map[int64]bool{}, map[string]bool{}, map[string]bool{}
	for _, lane := range p.Lanes {
		if lane.WorkflowID <= 0 || ids[lane.WorkflowID] || paths[lane.WorkflowPath] || names[lane.WorkflowName] || lane.WorkflowName == "" || !strings.HasPrefix(lane.WorkflowPath, ".github/workflows/") || strings.Contains(lane.WorkflowPath, "..") || strings.ContainsAny(lane.WorkflowPath, "?@#\\") || (!strings.HasSuffix(lane.WorkflowPath, ".yml") && !strings.HasSuffix(lane.WorkflowPath, ".yaml")) || lane.Event == "" || lane.RunID < 0 || lane.RunAttempt < 0 || (lane.RunAttempt > 0 && lane.RunID == 0) || len(lane.Jobs) == 0 || len(lane.Jobs) > 100 {
			return failure("LANE_POLICY_INVALID")
		}
		ids[lane.WorkflowID] = true
		paths[lane.WorkflowPath] = true
		names[lane.WorkflowName] = true
		jobs := map[string]bool{}
		for _, name := range lane.Jobs {
			if strings.TrimSpace(name) == "" || jobs[name] {
				return failure("JOB_POLICY_INVALID")
			}
			jobs[name] = true
		}
	}
	return nil
}
func identity(run Run, p Policy, lane Lane) error {
	if run.ID <= 0 || run.Attempt <= 0 || run.WorkflowID != lane.WorkflowID || run.Path != lane.WorkflowPath || run.Name != lane.WorkflowName || run.Event != lane.Event || run.Head != p.Head || run.Repository.FullName != p.Repository {
		return failure("RUN_IDENTITY_MISMATCH")
	}
	return nil
}

// sameRunIdentity excludes only endpoint-local update metadata. The original
// complete modeled observations remain unmodified in the bound snapshot, and
// each update envelope must independently contain the actual jobs and steps.
func sameRunIdentity(a, b Run) bool {
	a.Updated = ""
	b.Updated = ""
	return a == b
}

// Newer run creation supersedes older run IDs, even if an old ID is rerun later.
// The run endpoint's attempt must agree with discovery and the exact attempt URL.
func latest(runs []Run, p Policy, lane Lane) (Run, error) {
	if len(runs) == 0 {
		return Run{}, failure("RUNS_MISSING")
	}
	seen := map[int64]bool{}
	var selected Run
	var selectedAt time.Time
	for _, run := range runs {
		if err := identity(run, p, lane); err != nil {
			return Run{}, err
		}
		if seen[run.ID] {
			return Run{}, failure("DUPLICATE_RUN")
		}
		seen[run.ID] = true
		created, err := timestamp(run.Created)
		if err != nil {
			return Run{}, err
		}
		commit, _ := timestamp(p.CommitAt)
		evaluation, _ := timestamp(p.EvaluationAt)
		if created.Before(commit) || created.After(evaluation) {
			return Run{}, failure("RUN_CREATION_CHRONOLOGY")
		}
		if selected.ID == 0 || created.After(selectedAt) || (created.Equal(selectedAt) && run.ID > selected.ID) {
			selected = run
			selectedAt = created
		}
	}
	if (lane.RunID > 0 && selected.ID != lane.RunID) || (lane.RunAttempt > 0 && selected.Attempt != lane.RunAttempt) {
		return Run{}, failure("PIN_NOT_AUTHORITATIVE_LATEST")
	}
	return selected, nil
}
func qualify(run Run, jobs []Job, p Policy, lane Lane) (time.Time, error) {
	if run.Status != "completed" || run.Conclusion != "success" {
		return time.Time{}, failure("RUN_NOT_COMPLETED_SUCCESS")
	}
	created, err := timestamp(run.Created)
	if err != nil {
		return time.Time{}, err
	}
	started, err := timestamp(run.Started)
	if err != nil {
		return time.Time{}, err
	}
	updated, err := timestamp(run.Updated)
	if err != nil {
		return time.Time{}, err
	}
	evaluation, _ := timestamp(p.EvaluationAt)
	receipt, _ := timestamp(p.ReceiptCreatedAt)
	if started.Before(created) || updated.Before(started) || updated.After(evaluation) {
		return time.Time{}, failure("RUN_TIME_REVERSED_OR_FUTURE")
	}
	if len(jobs) != len(lane.Jobs) {
		return time.Time{}, failure("JOB_SET_MISMATCH")
	}
	expected := map[string]bool{}
	for _, name := range lane.Jobs {
		expected[name] = true
	}
	ids := map[int64]bool{}
	var completion time.Time
	for _, job := range jobs {
		if job.ID <= 0 || ids[job.ID] || !expected[job.Name] || job.RunID != run.ID || job.Attempt != run.Attempt || job.Head != p.Head {
			return time.Time{}, failure("JOB_IDENTITY_MISMATCH")
		}
		ids[job.ID] = true
		delete(expected, job.Name)
		if job.Status != "completed" || job.Conclusion != "success" || job.RunnerID <= 0 || job.RunnerName == "" || len(job.Steps) == 0 {
			return time.Time{}, failure("JOB_NOT_QUALIFIED")
		}
		js, err := timestamp(job.Started)
		if err != nil {
			return time.Time{}, err
		}
		jc, err := timestamp(job.Completed)
		if err != nil {
			return time.Time{}, err
		}
		if js.Before(started) || jc.Before(js) || jc.After(updated) || jc.After(evaluation) {
			return time.Time{}, failure("JOB_TIME_INVALID")
		}
		numbers := map[int64]bool{}
		sort.Slice(job.Steps, func(i, j int) bool { return job.Steps[i].Number < job.Steps[j].Number })
		prior := js
		for _, step := range job.Steps {
			if step.Number <= 0 || numbers[step.Number] || step.Name == "" || step.Status != "completed" || step.Conclusion != "success" {
				return time.Time{}, failure("STEP_NOT_QUALIFIED")
			}
			numbers[step.Number] = true
			ss, err := timestamp(step.Started)
			if err != nil {
				return time.Time{}, err
			}
			sc, err := timestamp(step.Completed)
			if err != nil {
				return time.Time{}, err
			}
			if ss.Before(prior) || sc.Before(ss) || sc.After(jc) {
				return time.Time{}, failure("STEP_TIME_INVALID")
			}
			prior = sc
		}
		if jc.After(completion) {
			completion = jc
		}
	}
	if completion.IsZero() || completion.Before(started) {
		return time.Time{}, failure("COMPLETION_MISSING")
	}
	if p.Role == "implementation" && !completion.Before(receipt) {
		return time.Time{}, failure("IMPLEMENTATION_NOT_COMPLETED_BEFORE_RECEIPT")
	}
	return completion, nil
}
