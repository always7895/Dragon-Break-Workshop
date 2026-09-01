package projectgovernance

import (
	"bytes"
	"encoding/json"
	"reflect"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/localtoolattestation"
	"skyrimmodops/supervisor/internal/localtoolregistry"
)

const (
	pbqContract      = "config/post-event181-phase-b-real-local-capability-qualification-v4-contract.json"
	pbqAttestation   = "config/post-event181-phase-b-real-local-capability-qualification-v4-attestation.json"
	pbqReceipt       = "config/post-event181-phase-b-real-local-capability-qualification-v4-validation-receipt.json"
	pbqWorkflow      = ".github/workflows/pr-post-event181-phase-b-real-local-capability-qualification-v4-self-hosted-validation.yml"
	pbqTest          = "internal/projectgovernance/post_event181_phase_b_real_local_capability_qualification_v4_test.go"
	pbqPred          = "config/post-event181-machine-registry-safety-boundary-strict-closure-v1-validation-receipt.json"
	pbqPredHead      = "10df1f109d6c6f454c3874890b2c669096c79dbb"
	pbqPredHash      = "6A2CC2D5FE68BE4DA71B67DE5EB445694C290C3A2F86089F5CF947280AEC59C0"
	pbqEvidenceIndex = "F5B818129078176832A8357E8C42904A9F623115093D5697A6039112302A5D41"
)

var pbqImplementationPaths = []string{
	"AGENTS.md",
	pbqAttestation,
	pbqContract,
	"docs/PROJECT_GOVERNANCE.md",
	pbqTest,
}

var pbqBoundPaths = []string{
	pbqWorkflow,
	"AGENTS.md",
	pbqAttestation,
	"docs/PROJECT_GOVERNANCE.md",
	pbqTest,
}

var pbqContractKeys = strings.Fields("schema_version scope status development_only phase_b_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 workflow_path attestation_path governance_test_path governance_document_path agent_instructions_path implementation_paths bound_file_sha256 private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository local_qualification_completed qualification_access_was_user_authorized qualification_execution_was_user_authorized qualification_local_filesystem_mutation_was_authorized canonical_capabilities supported_capabilities unknown_capabilities papyrus_output_reproducible duplicate_key_rejection_required strict_unknown_field_rejection_required missing_field_rejection_required exact_contract_top_level_fields_required exact_attestation_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required historical_receipt_immutability_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required windows_race_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required ongoing_operational_capacity_consumption_authorized ongoing_game_or_mo2_access_authorized ongoing_execution_authority_granted ongoing_capture_authority_granted ongoing_mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var pbqAttestationKeys = strings.Fields("schema_version scope status development_only phase_b_only consumes_event_identity qualification_completed qualification_access_was_user_authorized qualification_execution_was_user_authorized qualification_local_filesystem_mutation_was_authorized private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository registration attestation_set capability_results papyrus_output_reproducible ck_isolated_main_window_observed archive_independent_reopen_observed capability_substitution_allowed ongoing_operational_capacity_consumption_authorized ongoing_game_or_mo2_access_authorized ongoing_execution_authority_granted ongoing_capture_authority_granted ongoing_mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized safety_boundary")

var pbqReceiptKeys = strings.Fields("schema_version scope status development_only phase_b_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_validation_head implementation_validation_run implementation_file_sha256 validation_lanes capability_results private_evidence_index_sha256 papyrus_output_reproducible ongoing_operational_capacity_consumption_authorized ongoing_game_or_mo2_access_authorized ongoing_execution_authority_granted ongoing_capture_authority_granted ongoing_mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var pbqLaneKeys = strings.Fields("archive_independent_reopen archive_packaging_supported canonical_formatting clean_tree codeql_sarif duplicate_key_rejection event182_authorized exact_attestation_top_level_fields exact_contract_top_level_fields exact_head_checkout exact_receipt_top_level_fields exact_safety_boundary exact_validation_lanes full_repository_regression_without_receipt_test_skips game_or_mo2_access_authorized go_mod_verify go_vet historical_receipt_immutability implementation_first missing_field_rejection ongoing_execution_capture_or_mutation_authority_granted operational_capacity_consumption_authorized papyrus_compile_supported papyrus_full_header_manifest papyrus_output_reproducible phase_b_private_evidence_replay predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation receipt_only_child remaining_capabilities_unknown reproducible_windows_runtime_identity scheme_b_isolation source_promotion_authorized strict_unknown_field_rejection tool_authenticode_and_provenance utf16_secret_scan utf8_secret_scan windows_race zero_step_or_startup_failure_not_pass")

func TestPostEvent181PhaseBRealLocalCapabilityQualificationV4ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := pbqTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, pbqContract), pbqContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-b-real-local-capability-qualification-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_B_REAL_LOCAL_CAPABILITY_QUALIFICATION_V4" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "phase_b_only") ||
		strictRepairBool(contract, "consumes_event_identity") || !strictRepairBool(contract, "local_qualification_completed") ||
		!strictRepairBool(contract, "qualification_access_was_user_authorized") ||
		!strictRepairBool(contract, "qualification_execution_was_user_authorized") ||
		!strictRepairBool(contract, "qualification_local_filesystem_mutation_was_authorized") ||
		strictRepairString(contract, "private_evidence_index_sha256") != pbqEvidenceIndex ||
		strictRepairNumber(contract, "private_evidence_index_entry_count") != "24" ||
		!strictRepairBool(contract, "private_evidence_retained_outside_repository") ||
		strictRepairBool(contract, "papyrus_output_reproducible") {
		t.Fatal("Phase B qualification contract identity or evidence classification drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required", "missing_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_attestation_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "historical_receipt_immutability_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required",
		"utf16_secret_scan_required", "windows_race_required", "reproducible_windows_runtime_identity_required",
		"read_only_hardware_validation_required", "self_hosted_codeql_sarif_required", "receipt_only_child_required",
		"receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("Phase B qualification control disabled: %s", key)
		}
	}
	pbqRequireNoOngoingAuthority(t, contract)
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	if strictRepairString(contract, "predecessor_receipt_head") != pbqPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pbqPred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != pbqPredHash ||
		strictRepairString(contract, "workflow_path") != pbqWorkflow ||
		strictRepairString(contract, "attestation_path") != pbqAttestation ||
		strictRepairString(contract, "governance_test_path") != pbqTest ||
		strictRepairString(contract, "governance_document_path") != governanceDocPath ||
		strictRepairString(contract, "agent_instructions_path") != "AGENTS.md" {
		t.Fatal("Phase B qualification path or predecessor binding drifted")
	}
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, pbqPred)) != pbqPredHash {
		t.Fatal("Phase B predecessor receipt bytes drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, pbqImplementationPaths) {
		t.Fatalf("Phase B implementation paths = %v", got)
	}
	if got := event176NonOverlapStrings(t, contract, "canonical_capabilities"); !reflect.DeepEqual(got, localtoolattestation.CanonicalCapabilities()) {
		t.Fatalf("Phase B canonical capabilities = %v", got)
	}
	if got := event176NonOverlapStrings(t, contract, "supported_capabilities"); !reflect.DeepEqual(got, []string{localtoolregistry.CapabilityPapyrusCompile, localtoolregistry.CapabilityArchivePackaging}) {
		t.Fatalf("Phase B supported capabilities = %v", got)
	}
	if got := event176NonOverlapStrings(t, contract, "unknown_capabilities"); !reflect.DeepEqual(got, localtoolattestation.CanonicalCapabilities()[1:6]) {
		t.Fatalf("Phase B unknown capabilities = %v", got)
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, pbqBoundPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range pbqBoundPaths {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Phase B bound file drifted: %s", path)
		}
	}

	pbqValidateAttestation(t, event176GitFileBytes(t, root, bindingRef, pbqAttestation))
	doc := string(event176GitFileBytes(t, root, bindingRef, governanceDocPath))
	agents := string(event176GitFileBytes(t, root, bindingRef, "AGENTS.md"))
	for _, marker := range []string{"papyrus_compile` and `archive_packaging` are `SUPPORTED", "plugin_load_validate", "papyrus_output_reproducible"} {
		if !strings.Contains(doc+agents, marker) {
			t.Fatalf("Phase B governance marker absent: %s", marker)
		}
	}

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, pbqReceipt), pbqReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-phase-b-real-local-capability-qualification-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "phase_b_only") ||
		strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != pbqPredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != pbqPredHash ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "implementation_validation_head") != bindingRef ||
		strictRepairString(receipt, "private_evidence_index_sha256") != pbqEvidenceIndex ||
		strictRepairBool(receipt, "papyrus_output_reproducible") {
		t.Fatal("Phase B receipt identity or chronology drifted")
	}
	pbqRequireNoOngoingAuthority(t, receipt)
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	pbqRequireCapabilityResults(t, strictRepairMap(receipt, "capability_results"))

	run := strictRepairMap(receipt, "implementation_validation_run")
	if err := strictRepairExactKeys(run, []string{"all_required_jobs", "codeql_self_hosted_job_id", "exact_head_quality_job_id", "pull_request_number", "reproducible_windows_and_hardware_job_id", "workflow_run_id"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(run, "all_required_jobs") != "PASS" {
		t.Fatal("Phase B implementation jobs are not PASS")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if strictRepairNumber(run, key) == "0" {
			t.Fatalf("Phase B run identity absent: %s", key)
		}
	}
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, pbqImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range pbqImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Phase B implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, pbqLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range pbqLaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "ongoing_execution_capture_or_mutation_authority_granted",
			"operational_capacity_consumption_authorized", "papyrus_output_reproducible", "production_merge_authorized",
			"public_release_authorized", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("Phase B receipt lane widened or overstated: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("Phase B receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181PhaseBRealLocalCapabilityQualificationV4RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	for label, item := range map[string]struct {
		raw  []byte
		keys []string
	}{
		"contract duplicate key":    {event176CapabilityReadFile(t, root, pbqContract), pbqContractKeys},
		"attestation duplicate key": {event176CapabilityReadFile(t, root, pbqAttestation), pbqAttestationKeys},
	} {
		trimmed := bytes.TrimSpace(item.raw)
		if len(trimmed) < 2 || trimmed[0] != '{' {
			t.Fatalf("%s fixture is not an object", label)
		}
		malformed := append([]byte(`{"schema_version":"duplicate",`), trimmed[1:]...)
		if _, err := strictRepairObject(malformed, item.keys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
		unknown := append([]byte(`{"unknown":false,`), trimmed[1:]...)
		if _, err := strictRepairObject(unknown, item.keys); err == nil {
			t.Fatalf("%s unknown field was accepted", label)
		}
	}
	attestationRaw := event176CapabilityReadFile(t, root, pbqAttestation)
	unknownNested := []byte(strings.Replace(string(attestationRaw), `"tool_type":`, `"unknown_nested":false,"tool_type":`, 1))
	object, err := strictRepairObject(unknownNested, pbqAttestationKeys)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := pbqDecodeNested[localtoolregistry.ToolRegistration](object["registration"]); err == nil {
		t.Fatal("registration unknown field was accepted")
	}
}

func pbqValidateAttestation(t *testing.T, raw []byte) {
	t.Helper()
	object, err := strictRepairObject(raw, pbqAttestationKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(object, "schema_version") != "modops.post-event181-phase-b-real-local-capability-qualification-attestation.v1" ||
		strictRepairString(object, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_B_REAL_LOCAL_CAPABILITY_QUALIFICATION_V4" ||
		strictRepairString(object, "status") != "REAL_LOCAL_MIXED_ATTESTATION_PAPYRUS_AND_ARCHIVE_SUPPORTED_REMAINING_UNKNOWN" ||
		!strictRepairBool(object, "development_only") || !strictRepairBool(object, "phase_b_only") ||
		strictRepairBool(object, "consumes_event_identity") || !strictRepairBool(object, "qualification_completed") ||
		!strictRepairBool(object, "qualification_access_was_user_authorized") ||
		!strictRepairBool(object, "qualification_execution_was_user_authorized") ||
		!strictRepairBool(object, "qualification_local_filesystem_mutation_was_authorized") ||
		strictRepairString(object, "private_evidence_index_sha256") != pbqEvidenceIndex ||
		strictRepairNumber(object, "private_evidence_index_entry_count") != "24" ||
		!strictRepairBool(object, "private_evidence_retained_outside_repository") ||
		strictRepairBool(object, "papyrus_output_reproducible") ||
		!strictRepairBool(object, "ck_isolated_main_window_observed") ||
		!strictRepairBool(object, "archive_independent_reopen_observed") ||
		strictRepairBool(object, "capability_substitution_allowed") {
		t.Fatal("Phase B attestation classification drifted")
	}
	pbqRequireNoOngoingAuthority(t, object)
	assertStrictRepairClosed(t, strictRepairMap(object, "safety_boundary"))
	pbqRequireCapabilityResults(t, strictRepairMap(object, "capability_results"))
	lower := strings.ToLower(string(raw))
	for _, forbidden := range []string{`c:\\users`, `e:\\`, "moon9", "skyrim-modops-codex-workspace"} {
		if strings.Contains(lower, forbidden) {
			t.Fatalf("sanitized attestation leaked a private path/account marker: %s", forbidden)
		}
	}

	reg, err := pbqDecodeNested[localtoolregistry.ToolRegistration](object["registration"])
	if err != nil {
		t.Fatal(err)
	}
	if err := localtoolregistry.ValidateRegistration(reg); err != nil {
		t.Fatal(err)
	}
	if reg.ExecutableSHA256 != "F64A37D623DDF624453C269CF82CB8D7ADA8A48213D17D2B62A7D9DAC87D66C8" ||
		reg.Compiler.ExecutableSHA256 != "32281080FD8C8382CED212CD9A3D0DEBCA811954D8929CDF1A971D06B1D861A3" ||
		reg.Headers.ManifestSHA256 != "0A21E63F58CD4F98F4FED2C66B3B0373C85715A05336FDBFCEDCB0BAF18DA9EC" {
		t.Fatal("Phase B registered tool/compiler/header identity drifted")
	}
	set, err := pbqDecodeNested[localtoolattestation.AttestationSet](object["attestation_set"])
	if err != nil {
		t.Fatal(err)
	}
	if err := localtoolattestation.ValidateAttestationSet(reg, set); err != nil {
		t.Fatal(err)
	}
	for i, att := range set.Attestations {
		if att.EvidenceSHA256 != pbqEvidenceIndex {
			t.Fatalf("capability %d lost private evidence binding", i)
		}
	}
	if set.Attestations[0].Papyrus == nil ||
		set.Attestations[0].Papyrus.CompileProbeSourceSHA256 != "AAD2FD02DEEBB8E77CE6A0DEC63FAD680155459AFE3DA9B229E0CA55A8044F3D" ||
		set.Attestations[0].Papyrus.CompileProbeOutputSHA256 != "770F4AE14986C061C24683D94951B17EB6A69F5BF5F4AD5237D21B15F363BD46" ||
		!set.Attestations[0].Papyrus.WarningsAsErrors || !set.Attestations[0].Papyrus.ExternalProbeOnly {
		t.Fatal("Papyrus positive evidence drifted")
	}
	archive := set.Attestations[len(set.Attestations)-1].IsolatedOutput
	if archive == nil || archive.OutputManifestSHA256 != "51334EA3183CD6A62155DC9FA57F935EFD7B001AB65948FF7D2239EEA6AF2F3A" ||
		!archive.DisposableWorkspace || archive.SourceMutationObserved || archive.GameDataWriteObserved || !archive.PromotionRequired || !archive.ExternalProbeOnly {
		t.Fatal("Archive positive evidence drifted")
	}
}

func pbqDecodeNested[T any](value any) (T, error) {
	var out T
	raw, err := json.Marshal(value)
	if err != nil {
		return out, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&out); err != nil {
		return out, err
	}
	return out, nil
}

func pbqRequireCapabilityResults(t *testing.T, results map[string]any) {
	t.Helper()
	capabilities := localtoolattestation.CanonicalCapabilities()
	if err := strictRepairExactKeys(results, capabilities); err != nil {
		t.Fatal(err)
	}
	for i, capability := range capabilities {
		want := localtoolattestation.StateUnknown
		if i == 0 || i == len(capabilities)-1 {
			want = localtoolattestation.StateSupported
		}
		if strictRepairString(results, capability) != want {
			t.Fatalf("capability %s = %s", capability, strictRepairString(results, capability))
		}
	}
}

func pbqRequireNoOngoingAuthority(t *testing.T, object map[string]any) {
	t.Helper()
	for _, key := range []string{
		"consumes_event_identity", "ongoing_operational_capacity_consumption_authorized", "ongoing_game_or_mo2_access_authorized",
		"ongoing_execution_authority_granted", "ongoing_capture_authority_granted", "ongoing_mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(object, key) {
			t.Fatalf("Phase B checkpoint widened ongoing authority: %s", key)
		}
	}
}

func pbqTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, pbqPred)) != pbqPredHash {
		t.Fatal("Phase B predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", pbqPredHead))
	if len(predParents) != 2 || predParents[1] != "0dd2b3d41bec13011ad8a56a58ee47f1f2d0ebae" {
		t.Fatal("Phase B predecessor topology drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], pbqPredHead)); len(delta) != 1 || delta[0] != pbqPred {
		t.Fatal("Phase B predecessor is not receipt-only")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", pbqWorkflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("Phase B workflow introduction count = %d", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != pbqPredHead {
		t.Fatal("Phase B routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", pbqPredHead, routing)); len(delta) != 1 || delta[0] != pbqWorkflow {
		t.Fatal("Phase B routing is not workflow-only")
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", pbqReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("Phase B receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("Phase B receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != pbqReceipt {
			t.Fatal("Phase B receipt is not receipt-only")
		}
	}
	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("Phase B implementation is not one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), pbqImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("Phase B implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}
