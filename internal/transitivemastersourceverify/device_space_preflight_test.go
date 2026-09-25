package transitivemastersourceverify

import (
	"errors"
	"strings"
	"testing"

	binding "skyrimmodops/supervisor/internal/transitivemastersourcebinding"
)

// TestVerifierDeviceSpacePreflight is a pure preflight test: it exercises
// validateSourceBinding only and NEVER calls Verify or touches the filesystem.
func TestVerifierDeviceSpacePreflight(t *testing.T) {
	b := binding.SourceBinding{
		MasterName:     "safe.esm",
		RelativePath:   "payload/safe.esm",
		ReferencedBy:   []string{"safe.esm"},
		ReferenceCount: 1,
		Decision:       binding.DecisionBindStagedSource,
		SourceBound:    true,
		CandidateID:    "synthetic",
		ArtifactKey:    strings.Repeat("A", 64),
		SHA256:         strings.Repeat("B", 64),
		SizeBytes:      1,
	}

	if err := validateSourceBinding(b, 1); err != nil {
		t.Fatalf("baseline validateSourceBinding(b, 1) = %v, want nil", err)
	}

	b.MasterName = "CON .esm"
	b.RelativePath = "payload/CON .esm"

	if err := validateSourceBinding(b, 1); !errors.Is(err, ErrUnsafeBinding) {
		t.Errorf("validateSourceBinding(%q) = %v, want ErrUnsafeBinding", b.MasterName, err)
	}
}
