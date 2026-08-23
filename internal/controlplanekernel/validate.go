package controlplanekernel

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
)

var (
	taskIDPattern = regexp.MustCompile(`^task-[0-9a-f]{32}$`)
	leasePattern  = regexp.MustCompile(`^lease-[0-9a-f]{32}$`)
	hashPattern   = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

var allowedScopes = map[string]struct{}{
	"archive": {}, "capability": {}, "conflict": {}, "dependency": {}, "evidence": {},
	"install_plan": {}, "localization": {}, "profile": {}, "promotion": {}, "runtime": {},
}

func validateOptions(options Options) error {
	if options.NowUnixSeconds < 0 {
		return errors.New("now unix seconds must be non-negative")
	}
	if !leasePattern.MatchString(options.LeaseOwnerToken) {
		return errors.New("lease owner token must be a non-identifying opaque lease token")
	}
	if options.LeaseTTLSeconds <= 0 || options.LeaseTTLSeconds > 86400 {
		return errors.New("lease ttl seconds must be in 1..86400")
	}
	if options.NowUnixSeconds > math.MaxInt64-options.LeaseTTLSeconds {
		return errors.New("lease expiry would overflow int64")
	}
	if options.MaxReadOnly <= 0 || options.MaxReadOnly > 128 {
		return errors.New("max read-only concurrency must be in 1..128")
	}
	if options.MaxTasks <= 0 || options.MaxTasks > 10000 {
		return errors.New("max tasks must be in 1..10000")
	}
	if options.MaxFailureRecords <= 0 || options.MaxFailureRecords > 10000 {
		return errors.New("max failure records must be in 1..10000")
	}
	return nil
}

func validateState(state StateDocument, options Options) error {
	if state.SchemaVersion != StateSchemaVersion {
		return fmt.Errorf("unexpected state schema version %q", state.SchemaVersion)
	}
	if len(state.Failures) > options.MaxFailureRecords {
		return errors.New("failure record limit exceeded")
	}
	if state.Lease.OwnerToken == "" {
		if state.Lease.ExpiresAtUnix != 0 {
			return errors.New("unowned lease must have zero expiry")
		}
	} else {
		if !leasePattern.MatchString(state.Lease.OwnerToken) {
			return errors.New("lease state owner token is not opaque")
		}
		if state.Lease.ExpiresAtUnix <= 0 {
			return errors.New("owned lease must have positive expiry")
		}
	}
	seen := make(map[string]struct{}, len(state.Failures))
	for _, record := range state.Failures {
		if !taskIDPattern.MatchString(record.TaskID) {
			return errors.New("failure record task id is not opaque")
		}
		if _, ok := seen[record.TaskID]; ok {
			return fmt.Errorf("duplicate failure record for %s", record.TaskID)
		}
		seen[record.TaskID] = struct{}{}
		if !hashPattern.MatchString(record.InputSHA256) || !hashPattern.MatchString(record.EvidenceSHA256) || !hashPattern.MatchString(record.SignatureSHA256) {
			return fmt.Errorf("failure record %s contains invalid sha256", record.TaskID)
		}
		if record.MaxAttempts == 0 || record.MaxAttempts > 100 {
			return fmt.Errorf("failure record %s has invalid max attempts", record.TaskID)
		}
		if record.Attempts == 0 || record.Attempts > record.MaxAttempts {
			return fmt.Errorf("failure record %s has invalid attempts", record.TaskID)
		}
	}
	return nil
}

func validateTasks(document TasksDocument, options Options) error {
	if document.SchemaVersion != TasksSchemaVersion {
		return fmt.Errorf("unexpected tasks schema version %q", document.SchemaVersion)
	}
	if len(document.Tasks) > options.MaxTasks {
		return errors.New("task limit exceeded")
	}
	seen := make(map[string]struct{}, len(document.Tasks))
	for _, task := range document.Tasks {
		if !taskIDPattern.MatchString(task.ID) {
			return errors.New("task id is not a non-identifying opaque task token")
		}
		if _, ok := seen[task.ID]; ok {
			return fmt.Errorf("duplicate task %s", task.ID)
		}
		seen[task.ID] = struct{}{}
		if !validTier(task.Tier) {
			return fmt.Errorf("task %s has unsupported tier", task.ID)
		}
		if task.Tier == TierMonitor && task.Mutation {
			return fmt.Errorf("monitor task %s must be read-only", task.ID)
		}
		if task.Priority < 0 || task.Priority > 1000 {
			return fmt.Errorf("task %s priority outside 0..1000", task.ID)
		}
		if !hashPattern.MatchString(task.InputSHA256) || !hashPattern.MatchString(task.EvidenceSHA256) {
			return fmt.Errorf("task %s contains invalid sha256", task.ID)
		}
		seenScopes := make(map[string]struct{}, len(task.DirtyScopes))
		for _, scope := range task.DirtyScopes {
			if _, ok := allowedScopes[scope]; !ok {
				return fmt.Errorf("task %s has unsupported dirty scope %q", task.ID, scope)
			}
			if _, ok := seenScopes[scope]; ok {
				return fmt.Errorf("task %s repeats dirty scope %q", task.ID, scope)
			}
			seenScopes[scope] = struct{}{}
		}
	}
	return nil
}

func validTier(value string) bool {
	switch value {
	case TierRecovery, TierResume, TierReady, TierMonitor:
		return true
	default:
		return false
	}
}

func decodeStrict(data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		if err == nil {
			return errors.New("multiple json values are not allowed")
		}
		return err
	}
	return nil
}
