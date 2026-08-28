package retentionplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"strings"
)

const (
	RuntimeOperationalExecutionPolicyChangeRequestSchemaVersion                   = "modops.event169-runtime-operational-execution-policy-change-request.v1"
	RuntimeOperationalExecutionPolicyChangeRequestEventNumber                     = 169
	RuntimeOperationalExecutionPolicyChangeRequestParentEvent                     = 168
	RuntimeOperationalExecutionPolicyChangeRequestMaxTTLSeconds             int64 = 120
	RuntimeOperationalExecutionPolicyChangeRequestMaxAdmissionAgeSeconds    int64 = 30
	RuntimeOperationalExecutionPolicyChangeRequestMaxFutureClockSkewSeconds int64 = 5
	RuntimeOperationalExecutionPolicyRequestedScope                               = "FUTURE_RUNTIME_OPERATIONAL_EXECUTION_GATE_ELIGIBILITY_ONLY"
	event168CanonicalReceiptBytes                                                 = 6277
	event168CanonicalReceiptSHA256                                                = "4ABCBB1EABD6BF438AD376DD9D59FA723CF6112EB3E63D5095DC6D56B5B93595"
)

type RuntimeOperationalExecutionPolicyChangeRequest struct {
	SchemaVersion                                     string         `json:"schema_version"`
	Event                                             int            `json:"event"`
	ParentEvent                                       int            `json:"parent_event"`
	Event168BlockadeDocumentSHA256                    string         `json:"event168_blockade_document_sha256"`
	Event168BlockadeSHA256                            string         `json:"event168_blockade_sha256"`
	PlanningSubjectSHA256                             string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                   uint64         `json:"bounded_operational_capacity_bytes"`
	RequestUnix                                       int64          `json:"request_unix"`
	ExpiresUnix                                       int64          `json:"expires_unix"`
	RequestedPolicyScope                              string         `json:"requested_policy_scope"`
	ExactEvent168BlockadeBinding                      bool           `json:"exact_event168_blockade_binding"`
	UpstreamAuthorizationFreshnessExtended            bool           `json:"upstream_authorization_freshness_extended"`
	StandingEvent90DevelopmentOnlyPolicyApplied       bool           `json:"standing_event90_development_only_policy_applied"`
	ExplicitRuntimeExecutionPolicyDecisionRequired    bool           `json:"explicit_runtime_execution_policy_decision_required"`
	FreshRuntimeUseAuthorizationStillRequired         bool           `json:"fresh_runtime_use_authorization_still_required"`
	IndependentRuntimeExecutionPolicyDecisionRequired bool           `json:"independent_runtime_execution_policy_decision_required"`
	IndependentRuntimeUseAuthorizationReviewRequired  bool           `json:"independent_runtime_use_authorization_review_required"`
	SeparateRuntimeOperationalExecutionGateRequired   bool           `json:"separate_runtime_operational_execution_gate_required"`
	RequestAdmissibleAsDevelopmentEvidence            bool           `json:"request_admissible_as_development_evidence"`
	PolicyChangeGrantedByGate                         bool           `json:"policy_change_granted_by_gate"`
	RuntimeOperationalExecutionAuthorized             bool           `json:"runtime_operational_execution_authorized"`
	RuntimeOperationalExecutionPerformed              bool           `json:"runtime_operational_execution_performed"`
	OperationalCapacityConsumed                       bool           `json:"operational_capacity_consumed"`
	CapacityUsableForInstallation                     bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                            bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                      bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate              bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                     bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                          bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                           bool           `json:"development_evidence_only"`
	PlanningOnly                                      bool           `json:"planning_only"`
	ProductionScopeIncluded                           bool           `json:"production_scope_included"`
	Safety                                            SafetyBoundary `json:"safety"`
	RequestSHA256                                     string         `json:"request_sha256"`
}

type event168CanonicalReceipt struct {
	SchemaVersion                                          string `json:"schema_version"`
	Event                                                  int    `json:"event"`
	ParentEvent                                            int    `json:"parent_event"`
	Scope                                                  string `json:"scope"`
	DevelopmentOnly                                        bool   `json:"development_only"`
	PlanningOnly                                           bool   `json:"planning_only"`
	ProductionScopeIncluded                                bool   `json:"production_scope_included"`
	Status                                                 string `json:"status"`
	NonSelfValidatingReceipt                               bool   `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool   `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool   `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool   `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string `json:"routing_base_head"`
	WorkflowTreeSHA                                        string `json:"workflow_tree_sha"`
	ImplementationValidationRun                            struct {
		WorkflowRunID                       int64  `json:"workflow_run_id"`
		PullRequestNumber                   int64  `json:"pull_request_number"`
		ExactHeadQualityJobID               int64  `json:"exact_head_quality_job_id"`
		ReproducibleWindowsAndHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
		CodeQLSelfHostedJobID               int64  `json:"codeql_self_hosted_job_id"`
		AllRequiredJobs                     string `json:"all_required_jobs"`
	} `json:"implementation_validation_run"`
	ValidationLanes                     map[string]json.RawMessage `json:"validation_lanes"`
	RuntimeOperationalExecutionBlockade map[string]json.RawMessage `json:"runtime_operational_execution_blockade"`
	BoundFiles                          map[string]json.RawMessage `json:"bound_files"`
	ReceiptBinding                      map[string]json.RawMessage `json:"receipt_binding"`
	PublicReleaseBoundary               map[string]json.RawMessage `json:"public_release_boundary"`
	SafetyBoundary                      map[string]json.RawMessage `json:"safety_boundary"`
}

// BuildRuntimeOperationalExecutionPolicyChangeRequest creates an unadmitted candidate.
func BuildRuntimeOperationalExecutionPolicyChangeRequest(receiptRaw []byte, requestUnix, ttlSeconds int64) (RuntimeOperationalExecutionPolicyChangeRequest, error) {
	if len(receiptRaw) != event168CanonicalReceiptBytes || upperSHA256Bytes(receiptRaw) != event168CanonicalReceiptSHA256 {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("Event168 receipt is not the exact canonical receipt bytes")
	}
	if err := preflightEvent169ReceiptJSON(receiptRaw); err != nil {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, fmt.Errorf("preflight canonical Event168 receipt JSON: %w", err)
	}
	decoder := json.NewDecoder(bytes.NewReader(receiptRaw))
	decoder.DisallowUnknownFields()
	var receipt event168CanonicalReceipt
	err := decoder.Decode(&receipt)
	if err != nil {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, fmt.Errorf("decode canonical Event168 receipt: %w", err)
	}
	if err := requireJSONEOF(decoder); err != nil {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, err
	}
	if err := validateEvent168CanonicalReceipt(receiptRaw, receipt); err != nil {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, err
	}
	if requestUnix <= 0 || ttlSeconds < 1 || ttlSeconds > RuntimeOperationalExecutionPolicyChangeRequestMaxTTLSeconds || requestUnix > math.MaxInt64-ttlSeconds {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("Event169 policy-change request time or TTL is invalid")
	}
	result := RuntimeOperationalExecutionPolicyChangeRequest{SchemaVersion: RuntimeOperationalExecutionPolicyChangeRequestSchemaVersion, Event: 169, ParentEvent: 168, Event168BlockadeDocumentSHA256: upperSHA256Bytes(receiptRaw), Event168BlockadeSHA256: "C327A18C5F4F71D9EB8D77AA21272794FEE9A6D17D5364752AA94773D32B8768", PlanningSubjectSHA256: "A56D5EE05BA4428B936B97D8578F0339CF6032E38D6F6B2F3F81930B433676BE", BoundedOperationalCapacityBytes: 1, RequestUnix: requestUnix, ExpiresUnix: requestUnix + ttlSeconds, RequestedPolicyScope: RuntimeOperationalExecutionPolicyRequestedScope, ExactEvent168BlockadeBinding: true, StandingEvent90DevelopmentOnlyPolicyApplied: true, ExplicitRuntimeExecutionPolicyDecisionRequired: true, FreshRuntimeUseAuthorizationStillRequired: true, IndependentRuntimeExecutionPolicyDecisionRequired: true, IndependentRuntimeUseAuthorizationReviewRequired: true, SeparateRuntimeOperationalExecutionGateRequired: true, DevelopmentEvidenceOnly: true, PlanningOnly: true, Safety: SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true}}
	result.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(result)
	return result, nil
}

// AdmitRuntimeOperationalExecutionPolicyChangeRequest is the trusted-clock gate.
// It allows an age of exactly 30 seconds and future skew of exactly 5 seconds.
func AdmitRuntimeOperationalExecutionPolicyChangeRequest(candidate RuntimeOperationalExecutionPolicyChangeRequest, observedUnix int64) (RuntimeOperationalExecutionPolicyChangeRequest, error) {
	if observedUnix <= 0 || !validRuntimeOperationalExecutionPolicyChangeRequestCandidate(candidate) {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("invalid Event169 candidate")
	}
	if candidate.RequestUnix > observedUnix && candidate.RequestUnix-observedUnix > RuntimeOperationalExecutionPolicyChangeRequestMaxFutureClockSkewSeconds {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("candidate request is too far in the future")
	}
	if observedUnix > candidate.RequestUnix && observedUnix-candidate.RequestUnix > RuntimeOperationalExecutionPolicyChangeRequestMaxAdmissionAgeSeconds {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("candidate request is stale")
	}
	if observedUnix >= candidate.ExpiresUnix {
		return RuntimeOperationalExecutionPolicyChangeRequest{}, errors.New("candidate request is expired")
	}
	admitted := candidate
	admitted.RequestAdmissibleAsDevelopmentEvidence = true
	admitted.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(admitted)
	return admitted, nil
}

func validRuntimeOperationalExecutionPolicyChangeRequestCandidate(candidate RuntimeOperationalExecutionPolicyChangeRequest) bool {
	return candidate.RequestSHA256 == runtimeOperationalExecutionPolicyChangeRequestIdentity(candidate) && !candidate.RequestAdmissibleAsDevelopmentEvidence && candidate.SchemaVersion == RuntimeOperationalExecutionPolicyChangeRequestSchemaVersion && candidate.Event == RuntimeOperationalExecutionPolicyChangeRequestEventNumber && candidate.ParentEvent == RuntimeOperationalExecutionPolicyChangeRequestParentEvent && candidate.Event168BlockadeDocumentSHA256 == event168CanonicalReceiptSHA256 && candidate.Event168BlockadeSHA256 == "C327A18C5F4F71D9EB8D77AA21272794FEE9A6D17D5364752AA94773D32B8768" && candidate.PlanningSubjectSHA256 == "A56D5EE05BA4428B936B97D8578F0339CF6032E38D6F6B2F3F81930B433676BE" && candidate.BoundedOperationalCapacityBytes == 1 && candidate.RequestUnix > 0 && candidate.ExpiresUnix > candidate.RequestUnix && candidate.ExpiresUnix-candidate.RequestUnix <= RuntimeOperationalExecutionPolicyChangeRequestMaxTTLSeconds && candidate.RequestedPolicyScope == RuntimeOperationalExecutionPolicyRequestedScope && candidate.ExactEvent168BlockadeBinding && !candidate.UpstreamAuthorizationFreshnessExtended && candidate.StandingEvent90DevelopmentOnlyPolicyApplied && candidate.ExplicitRuntimeExecutionPolicyDecisionRequired && candidate.FreshRuntimeUseAuthorizationStillRequired && candidate.IndependentRuntimeExecutionPolicyDecisionRequired && candidate.IndependentRuntimeUseAuthorizationReviewRequired && candidate.SeparateRuntimeOperationalExecutionGateRequired && !candidate.PolicyChangeGrantedByGate && !candidate.RuntimeOperationalExecutionAuthorized && !candidate.RuntimeOperationalExecutionPerformed && !candidate.OperationalCapacityConsumed && !candidate.CapacityUsableForInstallation && !candidate.RuntimeCapacityClaimed && !candidate.ProductionCapacityAuthorized && !candidate.FilesystemObservationPerformedByGate && !candidate.FilesystemMutationAuthorizedByGate && !candidate.RuntimeActionAuthorizedByGate && !candidate.DeletionAuthorizedByGate && candidate.DevelopmentEvidenceOnly && candidate.PlanningOnly && !candidate.ProductionScopeIncluded && !safetyBoundaryOpened(candidate.Safety)
}

func validateEvent168CanonicalReceipt(raw []byte, receipt event168CanonicalReceipt) error {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil {
		return err
	}
	if !exactJSONKeys(object, event168ReceiptFields) {
		return errors.New("Event168 receipt fields are not exact")
	}
	if receipt.SchemaVersion != "modops.event168-runtime-operational-execution-blockade-validation-receipt.v1" || receipt.Event != 168 || receipt.ParentEvent != 167 || receipt.Scope != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_BLOCKADE" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation || receipt.ImplementationValidationHead != "71bd8bfca0581bee334ef59b58a4d64be1950bd8" || receipt.ImplementationTreeSHA != "c2618b6ef6998dc4d69b2a52e9ebf00244075af6" || receipt.RoutingBaseHead != "5ed76d1088fb610c660557245f218f444793cf31" || receipt.WorkflowTreeSHA != "5821e30eab9c3a101c3513f7811ece28a9c746d1" {
		return errors.New("Event168 receipt semantic authority is invalid")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID != 33132794640 || run.PullRequestNumber != 130 || run.ExactHeadQualityJobID != 98725915218 || run.ReproducibleWindowsAndHardwareJobID != 98726219517 || run.CodeQLSelfHostedJobID != 98726219540 || run.AllRequiredJobs != "PASS" {
		return errors.New("Event168 receipt run evidence is invalid")
	}
	if !exactJSONKeys(receipt.ValidationLanes, event168LaneFields) || !exactJSONKeys(receipt.RuntimeOperationalExecutionBlockade, event168BlockadeFields) || !exactJSONKeys(receipt.BoundFiles, event168BoundFileFields) || !exactJSONKeys(receipt.ReceiptBinding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"}) || !exactJSONKeys(receipt.PublicReleaseBoundary, []string{"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot", "required_privacy_check", "privacy_or_secret_finding_fails_closed"}) || !exactJSONKeys(receipt.SafetyBoundary, event168SafetyFields) {
		return errors.New("Event168 receipt nested evidence fields are not exact")
	}
	for key, value := range receipt.ValidationLanes {
		var text string
		if json.Unmarshal(value, &text) == nil && text == "PASS" {
			continue
		}
		if key == "windows_race" && string(value) == `"DEFERRED_NO_GCC"` {
			continue
		}
		if (key == "windows_race_tests_executed" || key == "windows_race_pass_claimed") && string(value) == "false" {
			continue
		}
		return fmt.Errorf("Event168 receipt lane %s is invalid", key)
	}
	for key, value := range receipt.RuntimeOperationalExecutionBlockade {
		if (key == "upstream_runtime_use_commit_recorded" || key == "standing_event90_development_only_policy_applied" || key == "explicit_runtime_execution_policy_change_required" || key == "fresh_runtime_use_authorization_required" || key == "separate_runtime_operational_execution_gate_required") && string(value) == "true" {
			continue
		}
		if string(value) == "false" {
			continue
		}
		return fmt.Errorf("Event168 blockade evidence %s is invalid", key)
	}
	for path, value := range receipt.BoundFiles {
		var binding map[string]json.RawMessage
		if err := json.Unmarshal(value, &binding); err != nil || !exactJSONKeys(binding, []string{"git_blob_sha"}) || len(binding["git_blob_sha"]) != 42 {
			return fmt.Errorf("Event168 bound file %s is invalid", path)
		}
	}
	if string(receipt.ReceiptBinding["receipt_path"]) != `"config/event168-runtime-operational-execution-blockade-validation-receipt.json"` || string(receipt.ReceiptBinding["receipt_may_not_bind_itself"]) != "true" || string(receipt.ReceiptBinding["implementation_evidence_is_bound_to_pre_receipt_head"]) != "true" || string(receipt.ReceiptBinding["independent_receipt_head_revalidation_required"]) != "true" {
		return errors.New("Event168 receipt binding evidence is invalid")
	}
	if string(receipt.PublicReleaseBoundary["public_snapshot_authorized"]) != "false" || string(receipt.PublicReleaseBoundary["clean_export_without_inherited_git_history_required_before_future_public_snapshot"]) != "true" || string(receipt.PublicReleaseBoundary["required_privacy_check"]) != `"scripts/check_public_privacy.py"` || string(receipt.PublicReleaseBoundary["privacy_or_secret_finding_fails_closed"]) != "true" {
		return errors.New("Event168 public-release evidence is invalid")
	}
	for key, value := range receipt.SafetyBoundary {
		if string(value) != "false" {
			return fmt.Errorf("Event168 safety boundary %s is open", key)
		}
	}
	return nil
}

var event168ReceiptFields = []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "status", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "implementation_tree_sha", "routing_base_head", "workflow_tree_sha", "implementation_validation_run", "validation_lanes", "runtime_operational_execution_blockade", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary"}
var event168LaneFields = []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "full_repository_regression", "utf8_secret_scan", "utf16_secret_scan", "event168_runtime_operational_execution_blockade", "event167_continuity", "event166_continuity", "event165_continuity", "event164_continuity", "event163_continuity", "event162_continuity", "event161_continuity", "event160_continuity", "event159_continuity", "event158_continuity", "event157_continuity", "event156_continuity", "event155_continuity", "event154_continuity", "event153_continuity", "event152_continuity", "event151_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "windows_race", "windows_race_tests_executed", "windows_race_pass_claimed", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"}
var event168BlockadeFields = []string{"upstream_runtime_use_commit_recorded", "upstream_authorization_freshness_extended", "standing_event90_development_only_policy_applied", "explicit_runtime_execution_policy_change_required", "fresh_runtime_use_authorization_required", "separate_runtime_operational_execution_gate_required", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "operational_capacity_consumed", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized"}
var event168BoundFileFields = []string{"config/event168-runtime-operational-execution-blockade-contract.json", ".github/workflows/pr-event168-runtime-operational-execution-blockade-self-hosted-validation.yml", "config/event168-runtime-operational-execution-blockade-policy.json", "internal/retentionplan/runtime_operational_execution_blockade.go", "internal/retentionplan/runtime_operational_execution_blockade_test.go", "internal/retentionplan/runtime_operational_execution_blockade_contract_test.go", "internal/retentionplan/runtime_operational_execution_blockade_receipt_test.go", "validation/checkpoints/event168-runtime-operational-execution-blockade-v1.json", "config/event167-operational-capacity-runtime-use-commit-validation-receipt.json", "config/event167-operational-capacity-runtime-use-commit-contract.json", "internal/retentionplan/operational_capacity_runtime_use_commit.go"}
var event168SafetyFields = []string{"game_mo2_filesystem_read_authorized", "filesystem_write_authorized", "provider_calls_authorized", "network_calls_authorized", "process_termination_authorized", "installation_authorized", "formal_profile_write_authorized", "mod_activation_authorized", "loot_execution_authorized", "load_order_apply_authorized", "patch_generation_authorized", "runtime_action_authorized", "runtime_supervisor_integration_authorized", "cloud_automatic_invocation", "source_promotion_to_main_authorized", "production_merge_authorized", "public_snapshot_authorized", "automatic_mod_deletion_authorized", "automatic_replacement_authorized"}

func exactJSONKeys(object map[string]json.RawMessage, expected []string) bool {
	if len(object) != len(expected) {
		return false
	}
	for _, key := range expected {
		if _, ok := object[key]; !ok {
			return false
		}
	}
	return true
}

// preflightEvent169ReceiptJSON performs only the recursive duplicate-key and
// one-complete-value check before Event168 or Event169 typed receipt decoding.
// Field-name authority remains with the typed strict decoders and exact key
// sets because bound_files intentionally uses dynamic path keys.
func preflightEvent169ReceiptJSON(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	first, err := decoder.Token()
	if err != nil {
		return fmt.Errorf("read JSON value: %w", err)
	}
	if err := rejectDuplicateJSONValueKeys(decoder, first); err != nil {
		return err
	}
	if _, err := decoder.Token(); !errors.Is(err, io.EOF) {
		if err == nil {
			return errors.New("JSON contains more than one value")
		}
		return fmt.Errorf("read trailing JSON content: %w", err)
	}
	return nil
}

func rejectDuplicateJSONValueKeys(decoder *json.Decoder, token json.Token) error {
	delimiter, isDelimiter := token.(json.Delim)
	if !isDelimiter {
		return nil
	}
	switch delimiter {
	case '{':
		seen := make(map[string]struct{})
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("read JSON object key: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON object key %q", key)
			}
			seen[key] = struct{}{}
			value, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("read JSON object value for %q: %w", key, err)
			}
			if err := rejectDuplicateJSONValueKeys(decoder, value); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("JSON object is not complete")
		}
	case '[':
		for decoder.More() {
			value, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("read JSON array value: %w", err)
			}
			if err := rejectDuplicateJSONValueKeys(decoder, value); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("JSON array is not complete")
		}
	default:
		return errors.New("unexpected JSON closing delimiter")
	}
	return nil
}

func runtimeOperationalExecutionPolicyChangeRequestIdentity(value RuntimeOperationalExecutionPolicyChangeRequest) string {
	value.RequestSHA256 = ""
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
