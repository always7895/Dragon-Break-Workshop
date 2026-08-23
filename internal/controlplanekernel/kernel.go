package controlplanekernel

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"sort"
)

func Build(stateBytes, tasksBytes []byte, options Options) (Decision, error) {
	if err := validateOptions(options); err != nil {
		return Decision{}, err
	}

	var state StateDocument
	if err := decodeStrict(stateBytes, &state); err != nil {
		return Decision{}, fmt.Errorf("decode state document: %w", err)
	}
	var tasks TasksDocument
	if err := decodeStrict(tasksBytes, &tasks); err != nil {
		return Decision{}, fmt.Errorf("decode tasks document: %w", err)
	}
	if err := validateState(state, options); err != nil {
		return Decision{}, err
	}
	if err := validateTasks(tasks, options); err != nil {
		return Decision{}, err
	}

	failureByTask := make(map[string]FailureRecord, len(state.Failures))
	for _, record := range state.Failures {
		failureByTask[record.TaskID] = record
	}

	pendingByTier := map[string][]Task{
		TierRecovery: {},
		TierResume:   {},
		TierReady:    {},
		TierMonitor:  {},
	}
	for _, task := range tasks.Tasks {
		pendingByTier[task.Tier] = append(pendingByTier[task.Tier], task)
	}

	selectedTier := "idle"
	var selected []Task
	for _, tier := range []string{TierRecovery, TierResume, TierReady, TierMonitor} {
		if len(pendingByTier[tier]) > 0 {
			selectedTier = tier
			selected = append(selected, pendingByTier[tier]...)
			break
		}
	}
	sortTasks(selected)

	suppressed := make([]SuppressedTask, 0)
	eligible := make([]Task, 0, len(selected))
	for _, task := range selected {
		if record, ok := failureByTask[task.ID]; ok && sameEvidence(record, task) && record.Attempts >= record.MaxAttempts {
			suppressed = append(suppressed, SuppressedTask{TaskID: task.ID, Reason: "failure_budget_exhausted_same_evidence"})
			continue
		}
		eligible = append(eligible, task)
	}

	activeForeignLease := state.Lease.OwnerToken != "" && state.Lease.ExpiresAtUnix > options.NowUnixSeconds && state.Lease.OwnerToken != options.LeaseOwnerToken
	activeOwnedLease := state.Lease.OwnerToken == options.LeaseOwnerToken && state.Lease.ExpiresAtUnix > options.NowUnixSeconds

	var mutationCandidate *Task
	readOnly := make([]Task, 0)
	for i := range eligible {
		task := eligible[i]
		if task.Mutation {
			if mutationCandidate == nil {
				copyTask := task
				mutationCandidate = &copyTask
			} else {
				suppressed = append(suppressed, SuppressedTask{TaskID: task.ID, Reason: "single_writer_deferred"})
			}
			continue
		}
		readOnly = append(readOnly, task)
	}

	dispatch := make([]DispatchItem, 0)
	foreignBlocked := 0
	var leaseProposal *LeaseProposal
	if mutationCandidate != nil {
		if activeForeignLease {
			foreignBlocked = 1
			suppressed = append(suppressed, SuppressedTask{TaskID: mutationCandidate.ID, Reason: "active_foreign_lease"})
		} else {
			proposal, err := buildLeaseProposal(state.Lease, options, activeOwnedLease)
			if err != nil {
				return Decision{}, err
			}
			leaseProposal = &proposal
			dispatch = append(dispatch, dispatchItem(*mutationCandidate, true))
		}
	}

	readLimit := options.MaxReadOnly
	if selectedTier == TierRecovery && readLimit > 1 {
		readLimit = 1
	}
	for _, task := range readOnly {
		if selectedTier == TierRecovery && mutationCandidate != nil {
			suppressed = append(suppressed, SuppressedTask{TaskID: task.ID, Reason: "recovery_serialization_deferred"})
			continue
		}
		if lenReadOnly(dispatch) >= readLimit {
			suppressed = append(suppressed, SuppressedTask{TaskID: task.ID, Reason: "read_only_concurrency_deferred"})
			continue
		}
		dispatch = append(dispatch, dispatchItem(task, false))
	}

	sort.Slice(suppressed, func(i, j int) bool {
		if suppressed[i].TaskID == suppressed[j].TaskID {
			return suppressed[i].Reason < suppressed[j].Reason
		}
		return suppressed[i].TaskID < suppressed[j].TaskID
	})

	dirtyScopes := collectDirtyScopes(dispatch, selected)
	counts := DecisionCounts{
		InputTasks:                  len(tasks.Tasks),
		FailureRecords:              len(state.Failures),
		EligibleSelectedTier:        len(eligible),
		Dispatched:                  len(dispatch),
		ReadOnlyDispatched:          lenReadOnly(dispatch),
		FailureBudgetSuppressed:     countSuppressedReason(suppressed, "failure_budget_exhausted_same_evidence"),
		ForeignLeaseBlockedMutation: foreignBlocked,
	}
	for _, item := range dispatch {
		if item.Mutation {
			counts.MutationProposed++
		}
	}

	decision := Decision{
		SchemaVersion:       DecisionSchemaVersion,
		Event:               133,
		ParentEvent:         132,
		StateDocumentSHA256: sha256Hex(stateBytes),
		TasksDocumentSHA256: sha256Hex(tasksBytes),
		SelectedTier:        selectedTier,
		Dispatch:            dispatch,
		Suppressed:          suppressed,
		LeaseProposal:       leaseProposal,
		DirtyScopes:         dirtyScopes,
		Counts:              counts,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			ResumeFirstMonitorLast:                 true,
			TransactionRecoveryPriority:            true,
			SingleWriterDispatch:                   true,
			ExternalCASRequiredForMutation:         true,
			BoundedReadOnlyConcurrency:             true,
			DeterministicDispatch:                  true,
			RawFailureTextSerialized:               false,
			LocalAbsolutePathSerialized:            false,
			GameFilesystemReadAuthorized:           false,
			MO2FilesystemReadAuthorized:            false,
			FilesystemWriteAuthorized:              false,
			ProcessTerminationAuthorized:           false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTApplyAuthorized:                    false,
			LoadOrderPlanningAuthorized:            false,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	decision.DecisionSHA256 = decisionHash(decision)
	return decision, nil
}

func sameEvidence(record FailureRecord, task Task) bool {
	return record.InputSHA256 == task.InputSHA256 && record.EvidenceSHA256 == task.EvidenceSHA256
}

func sortTasks(tasks []Task) {
	sort.Slice(tasks, func(i, j int) bool {
		if tasks[i].Priority != tasks[j].Priority {
			return tasks[i].Priority > tasks[j].Priority
		}
		return tasks[i].ID < tasks[j].ID
	})
}

func buildLeaseProposal(lease LeaseState, options Options, activeOwnedLease bool) (LeaseProposal, error) {
	if lease.Generation == math.MaxUint64 {
		return LeaseProposal{}, errors.New("lease generation overflow")
	}
	action := "acquire"
	expectedOwner := lease.OwnerToken
	if activeOwnedLease {
		action = "renew"
	}
	return LeaseProposal{
		Action:              action,
		ExpectedGeneration:  lease.Generation,
		NewGeneration:       lease.Generation + 1,
		ExpectedOwnerToken:  expectedOwner,
		ProposedOwnerToken:  options.LeaseOwnerToken,
		ExpiresAtUnix:       options.NowUnixSeconds + options.LeaseTTLSeconds,
		ExternalCASRequired: true,
		LeaseCommitted:      false,
	}, nil
}

func dispatchItem(task Task, mutation bool) DispatchItem {
	return DispatchItem{
		TaskID:             task.ID,
		Tier:               task.Tier,
		Priority:           task.Priority,
		Mutation:           mutation,
		InputSHA256:        task.InputSHA256,
		EvidenceSHA256:     task.EvidenceSHA256,
		RequiresLeaseCAS:   mutation,
		MutationAuthorized: false,
	}
}

func lenReadOnly(items []DispatchItem) int {
	count := 0
	for _, item := range items {
		if !item.Mutation {
			count++
		}
	}
	return count
}

func collectDirtyScopes(dispatch []DispatchItem, selected []Task) []string {
	byID := make(map[string]Task, len(selected))
	for _, task := range selected {
		byID[task.ID] = task
	}
	set := make(map[string]struct{})
	for _, item := range dispatch {
		for _, scope := range byID[item.TaskID].DirtyScopes {
			set[scope] = struct{}{}
		}
	}
	result := make([]string, 0, len(set))
	for scope := range set {
		result = append(result, scope)
	}
	sort.Strings(result)
	return result
}

func countSuppressedReason(items []SuppressedTask, reason string) int {
	count := 0
	for _, item := range items {
		if item.Reason == reason {
			count++
		}
	}
	return count
}

func decisionHash(decision Decision) string {
	copyDecision := decision
	copyDecision.DecisionSHA256 = ""
	encoded, err := json.Marshal(copyDecision)
	if err != nil {
		panic(err)
	}
	return sha256Hex(encoded)
}

func sha256Hex(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}
