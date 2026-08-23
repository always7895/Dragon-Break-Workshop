package controlplanekernel

import (
	"encoding/json"
	"strings"
	"testing"
)

const (
	hashA  = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	hashB  = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	hashC  = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
	hashD  = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
	taskA  = "tas" + "k-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	taskB  = "tas" + "k-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	taskC  = "tas" + "k-cccccccccccccccccccccccccccccccc"
	taskD  = "tas" + "k-dddddddddddddddddddddddddddddddd"
	leaseA = "lease-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	leaseB = "lease-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
)

func TestRecoveryBeatsResumeReadyAndMonitor(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}})
	tasks := tasksJSON(t, []Task{
		{ID: taskD, Tier: TierMonitor, Priority: 1000, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"runtime"}},
		{ID: taskC, Tier: TierReady, Priority: 1000, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"archive"}},
		{ID: taskB, Tier: TierResume, Priority: 1000, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"dependency"}},
		{ID: taskA, Tier: TierRecovery, Priority: 1, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"profile"}},
	})
	decision, err := Build(state, tasks, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if decision.SelectedTier != TierRecovery || len(decision.Dispatch) != 1 || decision.Dispatch[0].TaskID != taskA {
		t.Fatalf("unexpected recovery decision: %#v", decision)
	}
	if decision.LeaseProposal == nil || decision.LeaseProposal.Action != "acquire" || decision.LeaseProposal.LeaseCommitted || decision.Dispatch[0].MutationAuthorized {
		t.Fatalf("unsafe mutation proposal: %#v %#v", decision.LeaseProposal, decision.Dispatch[0])
	}
}

func TestFailureBudgetBlocksSameEvidenceWithoutFallingThrough(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}, Failures: []FailureRecord{{TaskID: taskA, InputSHA256: hashA, EvidenceSHA256: hashB, SignatureSHA256: hashC, Attempts: 2, MaxAttempts: 2}}})
	tasks := tasksJSON(t, []Task{
		{ID: taskA, Tier: TierRecovery, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"profile"}},
		{ID: taskB, Tier: TierReady, Priority: 1000, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"archive"}},
	})
	decision, err := Build(state, tasks, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if decision.SelectedTier != TierRecovery || len(decision.Dispatch) != 0 || decision.Counts.FailureBudgetSuppressed != 1 {
		t.Fatalf("blocked recovery tier was bypassed: %#v", decision)
	}

	changed := tasksJSON(t, []Task{{ID: taskA, Tier: TierRecovery, InputSHA256: hashA, EvidenceSHA256: hashD, DirtyScopes: []string{"profile"}}})
	decision, err = Build(state, changed, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if decision.SelectedTier != TierRecovery || len(decision.Dispatch) != 1 {
		t.Fatalf("changed evidence did not reopen retry: %#v", decision)
	}
}

func TestSingleWriterAndBoundedReadOnlyDispatch(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}})
	tasks := tasksJSON(t, []Task{
		{ID: taskA, Tier: TierReady, Priority: 20, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"profile"}},
		{ID: taskB, Tier: TierReady, Priority: 19, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"promotion"}},
		{ID: taskC, Tier: TierReady, Priority: 18, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"archive"}},
		{ID: taskD, Tier: TierReady, Priority: 17, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"localization"}},
	})
	options := defaultOptions()
	options.MaxReadOnly = 1
	decision, err := Build(state, tasks, options)
	if err != nil {
		t.Fatal(err)
	}
	if decision.Counts.MutationProposed != 1 || decision.Counts.ReadOnlyDispatched != 1 || decision.Counts.Dispatched != 2 {
		t.Fatalf("unexpected dispatch counts: %#v", decision.Counts)
	}
	writers := 0
	for _, item := range decision.Dispatch {
		if item.Mutation {
			writers++
		}
	}
	if writers != 1 || !hasSuppression(decision, taskB, "single_writer_deferred") || !hasSuppression(decision, taskD, "read_only_concurrency_deferred") {
		t.Fatalf("single-writer/deferred accounting failed: %#v", decision)
	}
}

func TestForeignActiveLeaseBlocksWriterWithoutBypassingTier(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{OwnerToken: leaseB, Generation: 7, ExpiresAtUnix: 2000}})
	tasks := tasksJSON(t, []Task{
		{ID: taskA, Tier: TierResume, Priority: 10, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"profile"}},
		{ID: taskB, Tier: TierReady, Priority: 1000, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"archive"}},
	})
	options := defaultOptions()
	options.NowUnixSeconds = 1000
	decision, err := Build(state, tasks, options)
	if err != nil {
		t.Fatal(err)
	}
	if decision.SelectedTier != TierResume || len(decision.Dispatch) != 0 || decision.Counts.ForeignLeaseBlockedMutation != 1 || decision.LeaseProposal != nil {
		t.Fatalf("foreign lease handling incorrect: %#v", decision)
	}
}

func TestExpiredLeaseProducesCASGenerationIncrement(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{OwnerToken: leaseB, Generation: 9, ExpiresAtUnix: 999}})
	tasks := tasksJSON(t, []Task{{ID: taskA, Tier: TierReady, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"profile"}}})
	options := defaultOptions()
	options.NowUnixSeconds = 1000
	decision, err := Build(state, tasks, options)
	if err != nil {
		t.Fatal(err)
	}
	proposal := decision.LeaseProposal
	if proposal == nil || proposal.Action != "acquire" || proposal.ExpectedGeneration != 9 || proposal.NewGeneration != 10 || proposal.ExpectedOwnerToken != leaseB || !proposal.ExternalCASRequired || proposal.LeaseCommitted {
		t.Fatalf("unexpected expired lease proposal: %#v", proposal)
	}
}

func TestDeterministicDecisionAndSortedDirtyScopes(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}})
	tasks := tasksJSON(t, []Task{
		{ID: taskB, Tier: TierReady, Priority: 10, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"runtime", "archive"}},
		{ID: taskA, Tier: TierReady, Priority: 10, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"dependency", "archive"}},
	})
	first, err := Build(state, tasks, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	second, err := Build(state, tasks, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if first.DecisionSHA256 != second.DecisionSHA256 || strings.Join(first.DirtyScopes, ",") != "archive,dependency,runtime" {
		t.Fatalf("decision is not canonical: %#v", first)
	}
	if len(first.Dispatch) != 2 || first.Dispatch[0].TaskID != taskA || first.Dispatch[1].TaskID != taskB {
		t.Fatalf("dispatch order not deterministic: %#v", first.Dispatch)
	}
}

func TestRejectsUnsafeOrAmbiguousControlInputs(t *testing.T) {
	baseState := StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}}
	cases := []struct {
		name  string
		state StateDocument
		tasks []Task
		opts  Options
	}{
		{name: "non-opaque task id", state: baseState, tasks: []Task{{ID: "task/not-opaque", Tier: TierReady, InputSHA256: hashA, EvidenceSHA256: hashB}}, opts: defaultOptions()},
		{name: "monitor mutation", state: baseState, tasks: []Task{{ID: taskA, Tier: TierMonitor, Mutation: true, InputSHA256: hashA, EvidenceSHA256: hashB}}, opts: defaultOptions()},
		{name: "unknown scope", state: baseState, tasks: []Task{{ID: taskA, Tier: TierReady, InputSHA256: hashA, EvidenceSHA256: hashB, DirtyScopes: []string{"secret-root"}}}, opts: defaultOptions()},
		{name: "duplicate failure", state: StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}, Failures: []FailureRecord{{TaskID: taskA, InputSHA256: hashA, EvidenceSHA256: hashB, SignatureSHA256: hashC, Attempts: 1, MaxAttempts: 1}, {TaskID: taskA, InputSHA256: hashA, EvidenceSHA256: hashB, SignatureSHA256: hashC, Attempts: 1, MaxAttempts: 1}}}, tasks: []Task{}, opts: defaultOptions()},
		{name: "identifying lease token form", state: baseState, tasks: []Task{}, opts: func() Options { o := defaultOptions(); o.LeaseOwnerToken = "developer-account"; return o }()},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := Build(stateJSON(t, tc.state), tasksJSON(t, tc.tasks), tc.opts); err == nil {
				t.Fatal("expected fail-closed rejection")
			}
		})
	}
}

func TestOutputContainsNoFailureSignatureOrUnsafeCapability(t *testing.T) {
	state := stateJSON(t, StateDocument{SchemaVersion: StateSchemaVersion, Lease: LeaseState{}, Failures: []FailureRecord{{TaskID: taskA, InputSHA256: hashA, EvidenceSHA256: hashB, SignatureSHA256: hashC, Attempts: 1, MaxAttempts: 1}}})
	tasks := tasksJSON(t, []Task{{ID: taskA, Tier: TierReady, InputSHA256: hashA, EvidenceSHA256: hashB}})
	decision, err := Build(state, tasks, defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(decision)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), hashC) {
		t.Fatal("failure signature leaked into decision output")
	}
	if decision.Safety.RawFailureTextSerialized || decision.Safety.LocalAbsolutePathSerialized || decision.Safety.GameFilesystemReadAuthorized || decision.Safety.MO2FilesystemReadAuthorized || decision.Safety.FilesystemWriteAuthorized || decision.Safety.ProcessTerminationAuthorized || decision.Safety.InstallationAuthorized || decision.Safety.FormalProfileWriteAuthorized || decision.Safety.MODActivationAuthorized || decision.Safety.LOOTApplyAuthorized || decision.Safety.LoadOrderPlanningAuthorized || decision.Safety.LoadOrderApplyAuthorized || decision.Safety.RuntimeSupervisorIntegrationAuthorized || decision.Safety.CloudAutomaticInvocation || decision.Safety.SourcePromotionToMainAuthorized {
		t.Fatalf("safety boundary opened: %#v", decision.Safety)
	}
}

func hasSuppression(decision Decision, taskID, reason string) bool {
	for _, item := range decision.Suppressed {
		if item.TaskID == taskID && item.Reason == reason {
			return true
		}
	}
	return false
}

func defaultOptions() Options {
	return Options{NowUnixSeconds: 1000, LeaseOwnerToken: leaseA, LeaseTTLSeconds: 300, MaxReadOnly: 4, MaxTasks: 100, MaxFailureRecords: 100}
}

func stateJSON(t *testing.T, state StateDocument) []byte {
	t.Helper()
	encoded, err := json.Marshal(state)
	if err != nil {
		t.Fatal(err)
	}
	return encoded
}

func tasksJSON(t *testing.T, tasks []Task) []byte {
	t.Helper()
	encoded, err := json.Marshal(TasksDocument{SchemaVersion: TasksSchemaVersion, Tasks: tasks})
	if err != nil {
		t.Fatal(err)
	}
	return encoded
}
