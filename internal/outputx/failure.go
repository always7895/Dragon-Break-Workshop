package outputx

// FailureSnapshot is a defensive copy of recorded diagnostics, not a current
// filesystem observation, cleanup capability, or publication authorization.
// Error text can contain private paths; callers must redact persisted output.
type FailureSnapshot struct {
	Phase       string   `json:"phase"`
	Publication string   `json:"publication"`
	Cleanup     string   `json:"cleanup"`
	Primary     string   `json:"primary"`
	Secondary   []string `json:"secondary,omitempty"`
}

// TransactionFailure carries Commit diagnostics through error-only wrappers.
// It is returned as a value: use var f TransactionFailure; errors.As(err, &f).
// Snapshot text and slice storage are copied. Underlying error objects retain
// their original identities for errors.Is/As and are not deep-frozen.
type TransactionFailure struct {
	snapshot FailureSnapshot
	causes   []error
	message  string
}

var _ error = TransactionFailure{}

func newTransactionFailure(phase, publication, cleanup string, primary error, secondary ...error) TransactionFailure {
	f := TransactionFailure{
		snapshot: FailureSnapshot{Phase: phase, Publication: publication, Cleanup: cleanup},
		message:  "artifact transaction failed",
	}
	if primary != nil {
		f.message = primary.Error()
		f.snapshot.Primary = f.message
		f.causes = append(f.causes, primary)
	}
	for _, cause := range secondary {
		if cause != nil {
			f.snapshot.Secondary = append(f.snapshot.Secondary, cause.Error())
			f.causes = append(f.causes, cause)
		}
	}
	return f
}

// Error preserves the primary error text, including an empty primary message.
// A zero value still reports failure and does not imply a clean outcome.
func (f TransactionFailure) Error() string {
	if len(f.causes) == 0 {
		return "artifact transaction failed"
	}
	return f.message
}

// Unwrap returns a new slice in primary-then-secondary order, without nils.
// Mutating that slice cannot replace the causes stored by this failure value.
func (f TransactionFailure) Unwrap() []error {
	return append([]error(nil), f.causes...)
}

// Snapshot returns copied diagnostics. Unknown state fails closed rather than
// being interpreted as no publication or verified cleanup. Recognized labels
// describe supplied observations; the labels themselves prove no postcondition.
func (f TransactionFailure) Snapshot() FailureSnapshot {
	s := f.snapshot
	s.Secondary = append([]string(nil), s.Secondary...)
	switch s.Phase {
	case "ADMISSION", "PREPARE", "ZIP_CREATE", "ZIP_AUDIT", "MOVE_DIRECTORY", "MOVE_ZIP", "FINAL_VERIFY", "ABORT":
	default:
		s.Phase = "UNKNOWN"
	}
	switch s.Publication {
	case "NOT_PUBLISHED", "DIRECTORY_TRANSITION_RECORDED", "BOTH_TRANSITIONS_RECORDED":
	default:
		s.Publication = "UNKNOWN"
	}
	switch s.Cleanup {
	case "NOT_ATTEMPTED", "VERIFIED_CLEAN", "RETAINED", "UNPROVEN":
	default:
		s.Cleanup = "UNPROVEN"
	}
	return s
}
