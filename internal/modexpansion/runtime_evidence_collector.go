package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const (
	RuntimeEvidenceCollectorContractSchemaVersion   = "modops.event142-runtime-evidence-collector-contract.v1"
	RuntimeEvidenceCollectorAdmissionSchemaVersion  = "modops.event142-runtime-evidence-collector-contract-admission.v1"
	RuntimeEvidenceCollectorPlatformWindowsAMD64    = "windows_amd64"
	RuntimeEvidenceCollectorModeManualFutureGate    = "manual_local_windows_future_gate"
	maxRuntimeEvidenceCollectorObservationContracts = 16
)

type RuntimeEvidenceCollectorProvenance struct {
	SchemaVersion                        string   `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256         string   `json:"runtime_evidence_handoff_sha256"`
	CollectorID                          string   `json:"collector_id"`
	Platform                             string   `json:"platform"`
	CollectionMode                       string   `json:"collection_mode"`
	CollectorSourceSHA256                string   `json:"collector_source_sha256"`
	CollectorBinarySHA256                string   `json:"collector_binary_sha256"`
	BuildRecipeSHA256                    string   `json:"build_recipe_sha256"`
	ReviewEvidenceSHA256                 string   `json:"review_evidence_sha256"`
	ReproducibleBuild                    bool     `json:"reproducible_build"`
	Reviewed                             bool     `json:"reviewed"`
	ObservationRequirements              []string `json:"observation_requirements"`
	FutureLocalWindowsCaptureRequired    bool     `json:"future_local_windows_capture_required"`
	CaptureAuthorizationRequired         bool     `json:"capture_authorization_required"`
	GameOrMO2ReadRequired                bool     `json:"game_or_mo2_read_required"`
	FilesystemWriteRequired              bool     `json:"filesystem_write_required"`
	ProviderCallsRequired                bool     `json:"provider_calls_required"`
	NetworkCallsRequired                 bool     `json:"network_calls_required"`
	ProcessTerminationRequired           bool     `json:"process_termination_required"`
	FormalProfileWriteRequired           bool     `json:"formal_profile_write_required"`
	ModActivationRequired                bool     `json:"mod_activation_required"`
	LOOTExecutionRequired                bool     `json:"loot_execution_required"`
	LoadOrderApplyRequired               bool     `json:"load_order_apply_required"`
	AutomaticReplacementRequired         bool     `json:"automatic_replacement_required"`
	AutomaticDeletionRequired            bool     `json:"automatic_deletion_required"`
	RuntimeSupervisorIntegrationRequired bool     `json:"runtime_supervisor_integration_required"`
	CloudAutomaticInvocationRequired     bool     `json:"cloud_automatic_invocation_required"`
	ProvenanceSHA256                     string   `json:"provenance_sha256"`
}

type RuntimeEvidenceCollectorContractAdmission struct {
	SchemaVersion                          string `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string `json:"collector_provenance_sha256"`
	CollectorID                            string `json:"collector_id"`
	Platform                               string `json:"platform"`
	CollectionMode                         string `json:"collection_mode"`
	ProvenanceVerified                     bool   `json:"provenance_verified"`
	ReproducibleBuildVerified              bool   `json:"reproducible_build_verified"`
	ReviewVerified                         bool   `json:"review_verified"`
	ObservationCoverageComplete            bool   `json:"observation_coverage_complete"`
	FutureLocalWindowsCaptureRequired      bool   `json:"future_local_windows_capture_required"`
	CaptureAuthorizationRequired           bool   `json:"capture_authorization_required"`
	CaptureAuthorized                      bool   `json:"capture_authorized"`
	GameOrMO2ReadAuthorized                bool   `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool   `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool   `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool   `json:"process_termination_authorized"`
	RuntimeActionAuthorized                bool   `json:"runtime_action_authorized"`
	FormalProfileWriteAuthorized           bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool   `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool   `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool   `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool   `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool   `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool   `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished    bool   `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool   `json:"real_runtime_capacity_claimed"`
	ProposalOnly                           bool   `json:"proposal_only"`
	ProductionScopeIncluded                bool   `json:"production_scope_included"`
	AdmissionSHA256                        string `json:"admission_sha256"`
}

// AdmitEvent142RuntimeEvidenceCollectorContract validates an execution-neutral
// provenance and capture contract for a future local Windows evidence collector.
// It verifies identities, review/reproducibility evidence, and complete
// observation coverage. It does not execute the collector, read Game/MO2 state,
// mutate the filesystem, call providers or the network, authorize a runtime
// action, or establish real-runtime qualification or capacity.
func AdmitEvent142RuntimeEvidenceCollectorContract(handoff RuntimeEvidenceHandoff, provenance RuntimeEvidenceCollectorProvenance) (RuntimeEvidenceCollectorContractAdmission, error) {
	if err := validateRuntimeEvidenceHandoffForPacketAdmission(handoff); err != nil {
		return RuntimeEvidenceCollectorContractAdmission{}, fmt.Errorf("runtime evidence handoff: %w", err)
	}
	if err := validateRuntimeEvidenceCollectorProvenance(provenance, handoff); err != nil {
		return RuntimeEvidenceCollectorContractAdmission{}, fmt.Errorf("collector provenance: %w", err)
	}

	admission := RuntimeEvidenceCollectorContractAdmission{
		SchemaVersion:                     RuntimeEvidenceCollectorAdmissionSchemaVersion,
		RuntimeEvidenceHandoffSHA256:      handoff.HandoffSHA256,
		CollectorProvenanceSHA256:         provenance.ProvenanceSHA256,
		CollectorID:                       provenance.CollectorID,
		Platform:                          provenance.Platform,
		CollectionMode:                    provenance.CollectionMode,
		ProvenanceVerified:                true,
		ReproducibleBuildVerified:         true,
		ReviewVerified:                    true,
		ObservationCoverageComplete:       true,
		FutureLocalWindowsCaptureRequired: true,
		CaptureAuthorizationRequired:      true,
		ProposalOnly:                      true,
	}
	admission.AdmissionSHA256 = runtimeEvidenceCollectorAdmissionIdentity(admission)
	return admission, nil
}

func validateRuntimeEvidenceCollectorProvenance(provenance RuntimeEvidenceCollectorProvenance, handoff RuntimeEvidenceHandoff) error {
	if provenance.SchemaVersion != RuntimeEvidenceCollectorContractSchemaVersion {
		return fmt.Errorf("unexpected schema %q", provenance.SchemaVersion)
	}
	if provenance.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 {
		return fmt.Errorf("runtime evidence handoff binding drift")
	}
	if !validOpaqueCanaryID(provenance.CollectorID) {
		return fmt.Errorf("collector_id is invalid")
	}
	if provenance.Platform != RuntimeEvidenceCollectorPlatformWindowsAMD64 {
		return fmt.Errorf("unsupported platform %q", provenance.Platform)
	}
	if provenance.CollectionMode != RuntimeEvidenceCollectorModeManualFutureGate {
		return fmt.Errorf("unsupported collection_mode %q", provenance.CollectionMode)
	}
	for label, value := range map[string]string{
		"collector_source_sha256": provenance.CollectorSourceSHA256,
		"collector_binary_sha256": provenance.CollectorBinarySHA256,
		"build_recipe_sha256":     provenance.BuildRecipeSHA256,
		"review_evidence_sha256":  provenance.ReviewEvidenceSHA256,
	} {
		if !validUpperSHA256(value) {
			return fmt.Errorf("%s is invalid", label)
		}
	}
	if !provenance.ReproducibleBuild || !provenance.Reviewed {
		return fmt.Errorf("collector provenance is not reproducibly built and reviewed")
	}
	if !provenance.FutureLocalWindowsCaptureRequired || !provenance.CaptureAuthorizationRequired {
		return fmt.Errorf("future local capture must remain separately gated")
	}
	if provenance.GameOrMO2ReadRequired || provenance.FilesystemWriteRequired || provenance.ProviderCallsRequired || provenance.NetworkCallsRequired || provenance.ProcessTerminationRequired || provenance.FormalProfileWriteRequired || provenance.ModActivationRequired || provenance.LOOTExecutionRequired || provenance.LoadOrderApplyRequired || provenance.AutomaticReplacementRequired || provenance.AutomaticDeletionRequired || provenance.RuntimeSupervisorIntegrationRequired || provenance.CloudAutomaticInvocationRequired {
		return fmt.Errorf("collector contract requests an unauthorized runtime, filesystem, provider, network, or production capability")
	}
	if err := validateCollectorObservationCoverage(provenance.ObservationRequirements, handoff); err != nil {
		return err
	}
	if !validUpperSHA256(provenance.ProvenanceSHA256) || provenance.ProvenanceSHA256 != runtimeEvidenceCollectorProvenanceIdentity(provenance) {
		return fmt.Errorf("provenance_sha256 identity drift")
	}
	return nil
}

func validateCollectorObservationCoverage(requirements []string, handoff RuntimeEvidenceHandoff) error {
	if len(requirements) == 0 || len(requirements) > maxRuntimeEvidenceCollectorObservationContracts {
		return fmt.Errorf("observation requirement count outside bounded range")
	}
	expected := make(map[string]struct{})
	for _, candidate := range handoff.Candidates {
		for _, requirement := range candidate.ObservationRequirements {
			expected[requirement] = struct{}{}
		}
	}
	if len(requirements) != len(expected) {
		return fmt.Errorf("collector observation coverage mismatch")
	}
	seen := make(map[string]struct{}, len(requirements))
	for _, requirement := range requirements {
		if _, ok := expected[requirement]; !ok {
			return fmt.Errorf("collector declares unexpected observation requirement %q", requirement)
		}
		if _, exists := seen[requirement]; exists {
			return fmt.Errorf("collector duplicates observation requirement %q", requirement)
		}
		seen[requirement] = struct{}{}
	}
	if len(seen) != len(expected) {
		return fmt.Errorf("collector observation coverage incomplete")
	}
	return nil
}

func runtimeEvidenceCollectorProvenanceIdentity(provenance RuntimeEvidenceCollectorProvenance) string {
	copyProvenance := provenance
	copyProvenance.ProvenanceSHA256 = ""
	copyProvenance.ObservationRequirements = append([]string(nil), provenance.ObservationRequirements...)
	sort.Strings(copyProvenance.ObservationRequirements)
	return hashRuntimeEvidenceCollectorValue(copyProvenance)
}

func runtimeEvidenceCollectorAdmissionIdentity(admission RuntimeEvidenceCollectorContractAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	return hashRuntimeEvidenceCollectorValue(copyAdmission)
}

func hashRuntimeEvidenceCollectorValue(value any) string {
	encoded, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
