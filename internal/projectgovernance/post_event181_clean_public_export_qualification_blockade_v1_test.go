package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/releaseattestation"
)

const (
	publicExportV1Contract = "config/post-event181-clean-public-export-qualification-blockade-v1-contract.json"
	publicExportV1Receipt  = "config/post-event181-clean-public-export-qualification-blockade-v1-validation-receipt.json"
	publicExportV1Workflow = ".github/workflows/pr-post-event181-clean-public-export-qualification-blockade-v1-self-hosted-validation.yml"
	publicExportV1Scanner  = "scripts/check_public_privacy.py"
	publicExportV1PyTest   = "scripts/test_check_public_privacy.py"
	publicExportV1GovTest  = "internal/projectgovernance/post_event181_clean_public_export_qualification_blockade_v1_test.go"
	publicExportV1Pred     = "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-validation-receipt.json"
	publicExportV1PredHash = "032C84080550D86977D15A6E7872C1C7E7082C87DCA80431448AB61D3FAF6B06"
	publicExportV1PredHead = "1d110be5e8be7066c683a79a8aa3eb984f267de9"
)

type publicExportArchivePolicy struct {
	MaxFileBytes                     int  `json:"max_file_bytes"`
	MaxArchiveEntries                int  `json:"max_archive_entries"`
	MaxArchiveTotalUncompressedBytes int  `json:"max_archive_total_uncompressed_bytes"`
	PathTraversalAllowed             bool `json:"path_traversal_allowed"`
	CasefoldMemberCollisionsAllowed  bool `json:"casefold_member_collisions_allowed"`
	NestedArchivesAllowed            bool `json:"nested_archives_allowed"`
	EncryptedMembersAllowed          bool `json:"encrypted_members_allowed"`
	ArchiveSymlinkMembersAllowed     bool `json:"archive_symlink_members_allowed"`
	MalformedOrOversizeArchivesPass  bool `json:"malformed_or_oversize_archives_pass"`
	MemberNamesAndDecodedTextScanned bool `json:"member_names_and_decoded_text_scanned"`
}

type publicExportPythonRuntime struct {
	Version                 string `json:"version"`
	ExecutablePath          string `json:"executable_path"`
	ExecutableSHA256        string `json:"executable_sha256"`
	RuntimeDLLPath          string `json:"runtime_dll_path"`
	RuntimeDLLSHA256        string `json:"runtime_dll_sha256"`
	LicenseStatus           string `json:"license_status"`
	ProvisioningStatus      string `json:"provisioning_status"`
	ValidationOnly          bool   `json:"validation_only"`
	InstallationAuthorized  bool   `json:"installation_authorized"`
	RegistryWriteAuthorized bool   `json:"registry_write_authorized"`
	ReleaseAuthorityGranted bool   `json:"release_authority_granted"`
}

type publicExportContract struct {
	SchemaVersion                              string                                   `json:"schema_version"`
	Scope                                      string                                   `json:"scope"`
	DevelopmentOnly                            bool                                     `json:"development_only"`
	PlanningOnly                               bool                                     `json:"planning_only"`
	ReadOnly                                   bool                                     `json:"read_only"`
	ConsumesEventIdentity                      bool                                     `json:"consumes_event_identity"`
	CanonicalGapRegisterIssue                  int                                      `json:"canonical_gap_register_issue"`
	GapItem                                    string                                   `json:"gap_item"`
	Status                                     string                                   `json:"status"`
	PublicSnapshotCreated                      bool                                     `json:"public_snapshot_created"`
	PublicSnapshotAuthorized                   bool                                     `json:"public_snapshot_authorized"`
	CurrentSourceTreePrivacyScanStatus         string                                   `json:"current_source_tree_privacy_scan_status"`
	RequiredCurrentSourceBlockers              []string                                 `json:"required_current_source_blockers"`
	CleanExportWithoutInheritedHistoryRequired bool                                     `json:"clean_export_without_inherited_git_history_required"`
	WindowsDirectoryIdentityRegressionRequired bool                                     `json:"windows_directory_identity_regression_required"`
	ZIPMemberInspectionRequired                bool                                     `json:"zip_member_inspection_required"`
	ArchivePolicy                              publicExportArchivePolicy                `json:"archive_policy"`
	PythonValidationRuntime                    publicExportPythonRuntime                `json:"python_validation_runtime"`
	DuplicateKeyRejectionRequired              bool                                     `json:"duplicate_key_rejection_required"`
	StrictUnknownFieldRejectionRequired        bool                                     `json:"strict_unknown_field_rejection_required"`
	ExactContractTopLevelFieldsRequired        bool                                     `json:"exact_contract_top_level_fields_required"`
	ExactReceiptTopLevelFieldsRequired         bool                                     `json:"exact_receipt_top_level_fields_required"`
	ExactValidationLanesRequired               bool                                     `json:"exact_validation_lanes_required"`
	ExactSafetyBoundaryRequired                bool                                     `json:"exact_safety_boundary_required"`
	FullRepositoryRegressionRequired           bool                                     `json:"full_repository_regression_required"`
	GoModVerifyRequired                        bool                                     `json:"go_mod_verify_required"`
	GoVetRequired                              bool                                     `json:"go_vet_required"`
	UTF8SecretScanRequired                     bool                                     `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                    bool                                     `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRuntimeIdentityRequired bool                                     `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareValidationRequired         bool                                     `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired              bool                                     `json:"self_hosted_codeql_sarif_required"`
	ReceiptOnlyChildRequired                   bool                                     `json:"receipt_only_child_required"`
	ReceiptHeadRevalidationRequired            bool                                     `json:"receipt_head_revalidation_required"`
	OperationalCapacityConsumptionAuthorized   bool                                     `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                  bool                                     `json:"game_or_mo2_access_authorized"`
	ExecutionAuthorityGranted                  bool                                     `json:"execution_authority_granted"`
	CaptureAuthorityGranted                    bool                                     `json:"capture_authority_granted"`
	MutationAuthorityGranted                   bool                                     `json:"mutation_authority_granted"`
	Event182Authorized                         bool                                     `json:"event182_authorized"`
	ProductionMergeAuthorized                  bool                                     `json:"production_merge_authorized"`
	PublicReleaseAuthorized                    bool                                     `json:"public_release_authorized"`
	SourcePromotionAuthorized                  bool                                     `json:"source_promotion_authorized"`
	PredecessorReceiptPath                     string                                   `json:"predecessor_receipt_path"`
	PredecessorReceiptSHA256                   string                                   `json:"predecessor_receipt_sha256"`
	WorkflowPath                               string                                   `json:"workflow_path"`
	PrivacyScannerPath                         string                                   `json:"privacy_scanner_path"`
	ScannerRegressionTestPath                  string                                   `json:"scanner_regression_test_path"`
	GovernanceTestPath                         string                                   `json:"governance_test_path"`
	BoundFileSHA256                            map[string]string                        `json:"bound_file_sha256"`
	SafetyBoundary                             releaseattestation.SafetyBoundary        `json:"safety_boundary"`
	PublicReleaseBoundary                      releaseattestation.PublicReleaseBoundary `json:"public_release_boundary"`
}

var publicExportV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var publicExportV1LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "current_source_tree_privacy_scan_status",
	"duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify",
	"go_vet", "legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "public_snapshot_created", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "strict_unknown_field_rejection", "utf16_secret_scan",
	"utf8_secret_scan", "windows_directory_identity_regression", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed", "zip_member_inspection",
}

func TestPostEvent181CleanPublicExportQualificationBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, publicExportV1Contract)
	var contract publicExportContract
	if err := jsonx.DecodeOneUnique(raw, &contract, true, true); err != nil {
		t.Fatal(err)
	}
	var object map[string]any
	if err := jsonx.DecodeOneUnique(raw, &object, false, true); err != nil {
		t.Fatal(err)
	}
	if err := strictRepairExactKeys(object, jsonFieldNames(reflect.TypeOf(contract))); err != nil {
		t.Fatal(err)
	}
	assertExactNestedKeys(t, object, "archive_policy", reflect.TypeOf(contract.ArchivePolicy))
	assertExactNestedKeys(t, object, "python_validation_runtime", reflect.TypeOf(contract.PythonValidationRuntime))
	assertExactNestedKeys(t, object, "safety_boundary", reflect.TypeOf(contract.SafetyBoundary))
	assertExactNestedKeys(t, object, "public_release_boundary", reflect.TypeOf(contract.PublicReleaseBoundary))

	if contract.SchemaVersion != "modops.post-event181-clean-public-export-qualification-blockade-contract.v1" ||
		contract.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_CLEAN_PUBLIC_EXPORT_QUALIFICATION_BLOCKADE_V1" ||
		!contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ReadOnly || contract.ConsumesEventIdentity ||
		contract.CanonicalGapRegisterIssue != 120 || contract.GapItem != "CLEAN_PUBLIC_EXPORT_QUALIFICATION" ||
		contract.Status != "PUBLIC_SNAPSHOT_BLOCKED" || contract.PublicSnapshotCreated || contract.PublicSnapshotAuthorized ||
		contract.CurrentSourceTreePrivacyScanStatus != "EXPECTED_FAIL_CLOSED" {
		t.Fatal("public-export qualification state drifted")
	}
	wantBlockers := []string{"DEPENDENCY_LICENSE_PROVENANCE_RELEASE_BLOCKADE", "DEVELOPMENT_PLATFORM_ID", "FORBIDDEN_PRIVATE_IDENTITY", "INHERITED_GIT_HISTORY", "VALIDATION_PYTHON_LICENSE_PROVENANCE_RELEASE_BLOCKADE"}
	if !reflect.DeepEqual(contract.RequiredCurrentSourceBlockers, wantBlockers) {
		t.Fatalf("current-source blockers = %v, want %v", contract.RequiredCurrentSourceBlockers, wantBlockers)
	}
	policy := contract.ArchivePolicy
	if !contract.CleanExportWithoutInheritedHistoryRequired || !contract.WindowsDirectoryIdentityRegressionRequired ||
		!contract.ZIPMemberInspectionRequired || policy.MaxFileBytes != 64<<20 || policy.MaxArchiveEntries != 4096 ||
		policy.MaxArchiveTotalUncompressedBytes != 256<<20 || policy.PathTraversalAllowed ||
		policy.CasefoldMemberCollisionsAllowed || policy.NestedArchivesAllowed || policy.EncryptedMembersAllowed ||
		policy.ArchiveSymlinkMembersAllowed || policy.MalformedOrOversizeArchivesPass || !policy.MemberNamesAndDecodedTextScanned {
		t.Fatal("archive inspection policy widened or drifted")
	}
	python := contract.PythonValidationRuntime
	if python.Version != "3.12.12" ||
		python.ExecutablePath != `C:\Program Files\NVIDIA Corporation\Nsight Systems 2026.1.3\host-windows-x64\python\bin\python.exe` ||
		python.ExecutableSHA256 != "86143319370B62B992266E65D8CFB216757348C6864CE4E9010670F2EBEFF137" ||
		python.RuntimeDLLPath != `C:\Program Files\NVIDIA Corporation\Nsight Systems 2026.1.3\host-windows-x64\python\bin\python312.dll` ||
		python.RuntimeDLLSHA256 != "B7D06B775D4F2180FBD5AFAC438A88C82E5158639A1D42159144942B26953C0D" ||
		python.LicenseStatus != "UNKNOWN_VENDOR_BUNDLE_RELEASE_BLOCKED" ||
		python.ProvisioningStatus != "PREEXISTING_READ_ONLY_NO_INSTALLATION" || !python.ValidationOnly ||
		python.InstallationAuthorized || python.RegistryWriteAuthorized || python.ReleaseAuthorityGranted {
		t.Fatal("validation-only Python runtime identity or authority drifted")
	}
	if !(contract.DuplicateKeyRejectionRequired && contract.StrictUnknownFieldRejectionRequired &&
		contract.ExactContractTopLevelFieldsRequired && contract.ExactReceiptTopLevelFieldsRequired &&
		contract.ExactValidationLanesRequired && contract.ExactSafetyBoundaryRequired &&
		contract.FullRepositoryRegressionRequired && contract.GoModVerifyRequired && contract.GoVetRequired &&
		contract.UTF8SecretScanRequired && contract.UTF16SecretScanRequired &&
		contract.ReproducibleWindowsRuntimeIdentityRequired && contract.ReadOnlyHardwareValidationRequired &&
		contract.SelfHostedCodeQLSARIFRequired && contract.ReceiptOnlyChildRequired && contract.ReceiptHeadRevalidationRequired) {
		t.Fatal("required validation control disabled")
	}
	if contract.OperationalCapacityConsumptionAuthorized || contract.GameOrMO2AccessAuthorized ||
		contract.ExecutionAuthorityGranted || contract.CaptureAuthorityGranted || contract.MutationAuthorityGranted ||
		contract.Event182Authorized || contract.ProductionMergeAuthorized || contract.PublicReleaseAuthorized ||
		contract.SourcePromotionAuthorized || contract.SafetyBoundary != (releaseattestation.SafetyBoundary{}) {
		t.Fatal("public-export contract widened authority")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized ||
		!contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequiredBeforeFuturePublicSnapshot ||
		!contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed ||
		contract.PublicReleaseBoundary.RequiredPrivacyCheck != publicExportV1Scanner {
		t.Fatal("public-release boundary widened")
	}
	if contract.PredecessorReceiptPath != publicExportV1Pred || contract.PredecessorReceiptSHA256 != publicExportV1PredHash ||
		publicExportSHA256(event176CapabilityReadFile(t, root, publicExportV1Pred)) != publicExportV1PredHash ||
		contract.WorkflowPath != publicExportV1Workflow || contract.PrivacyScannerPath != publicExportV1Scanner ||
		contract.ScannerRegressionTestPath != publicExportV1PyTest || contract.GovernanceTestPath != publicExportV1GovTest {
		t.Fatal("public-export control path or predecessor binding drifted")
	}
	wantBound := []string{publicExportV1Workflow, publicExportV1Scanner, publicExportV1PyTest, publicExportV1GovTest}
	boundKeys := make([]string, 0, len(contract.BoundFileSHA256))
	for path := range contract.BoundFileSHA256 {
		boundKeys = append(boundKeys, path)
	}
	sort.Strings(wantBound)
	sort.Strings(boundKeys)
	if !reflect.DeepEqual(boundKeys, wantBound) {
		t.Fatalf("bound paths = %v, want %v", boundKeys, wantBound)
	}
	for _, path := range wantBound {
		if publicExportSHA256(event176CapabilityReadFile(t, root, path)) != contract.BoundFileSHA256[path] {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	validatePublicExportTopologyAndOptionalReceipt(t, root)
}

func TestPostEvent181CleanPublicExportQualificationBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, publicExportV1Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"nested unknown":      []byte(strings.Replace(string(raw), `"max_file_bytes":`, `"unknown":false,"max_file_bytes":`, 1)),
	} {
		var contract publicExportContract
		if err := jsonx.DecodeOneUnique(malformed, &contract, true, true); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func validatePublicExportTopologyAndOptionalReceipt(t *testing.T, root string) {
	t.Helper()
	wfTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", publicExportV1Workflow))
	if len(wfTouches) != 1 {
		t.Fatal("public-export routing workflow introduction is not unique")
	}
	routing := wfTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != publicExportV1PredHead {
		t.Fatal("public-export routing is not a direct predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", publicExportV1PredHead, routing)); len(delta) != 1 || delta[0] != publicExportV1Workflow {
		t.Fatalf("public-export routing is not workflow-only: %v", delta)
	}

	bindingRef := strings.TrimSpace(gitOutput(t, root, "rev-parse", "HEAD"))
	receiptPath := filepath.Join(root, filepath.FromSlash(publicExportV1Receipt))
	if raw, err := os.ReadFile(receiptPath); err == nil {
		touches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", publicExportV1Receipt))
		if len(touches) != 1 {
			t.Fatal("public-export receipt introduction is not unique")
		}
		receiptCommit := touches[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
		if len(receiptParents) != 2 {
			t.Fatal("public-export receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptCommit)); len(delta) != 1 || delta[0] != publicExportV1Receipt {
			t.Fatalf("public-export receipt is not receipt-only: %v", delta)
		}
		validatePublicExportReceipt(t, root, raw)
	} else if !os.IsNotExist(err) {
		t.Fatal(err)
	}
	if bindingRef == routing { // Uncommitted candidate under local pre-commit validation.
		return
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implementationParents) != 2 || implementationParents[1] != routing {
		t.Fatal("public-export implementation is not exactly one direct routing child")
	}
	want := []string{publicExportV1Contract, publicExportV1Scanner, publicExportV1PyTest, publicExportV1GovTest}
	got := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(want)
	sort.Strings(got)
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("public-export implementation delta = %v, want %v", got, want)
	}
}

func validatePublicExportReceipt(t *testing.T, root string, raw []byte) {
	t.Helper()
	var receipt map[string]any
	if err := jsonx.DecodeOneUnique(raw, &receipt, false, true); err != nil {
		t.Fatal(err)
	}
	if err := strictRepairExactKeys(receipt, publicExportV1ReceiptKeys); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-clean-public-export-qualification-blockade-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_CLEAN_PUBLIC_EXPORT_QUALIFICATION_BLOCKADE_V1" ||
		strictRepairString(receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != publicExportV1PredHash {
		t.Fatal("public-export receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("public-export receipt widened authority: %s", key)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, publicExportV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"canonical_formatting", "clean_tree", "codeql_sarif", "duplicate_key_rejection", "exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips", "go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity", "predecessor_receipt_continuity", "read_only_hardware_validation", "reproducible_windows_runtime_identity", "scheme_b_isolation", "strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan", "windows_directory_identity_regression", "zip_member_inspection"} {
		if strictRepairString(lanes, key) != "PASS" {
			t.Fatalf("public-export lane did not pass: %s", key)
		}
	}
	if strictRepairString(lanes, "current_source_tree_privacy_scan_status") != "EXPECTED_FAIL_CLOSED" ||
		strictRepairString(lanes, "windows_race") == "PASS" || strictRepairBool(lanes, "windows_race_pass_claimed") {
		t.Fatal("public-export fail-closed or race status drifted")
	}
	for _, key := range []string{"event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "public_snapshot_created", "runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized"} {
		if strictRepairBool(lanes, key) {
			t.Fatalf("public-export lane widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	implementation := strictRepairMap(receipt, "implementation_file_sha256")
	want := []string{publicExportV1Contract, publicExportV1Scanner, publicExportV1PyTest, publicExportV1GovTest}
	if err := strictRepairExactKeys(implementation, want); err != nil {
		t.Fatal(err)
	}
	for _, path := range want {
		if strictRepairString(implementation, path) != publicExportSHA256(event176CapabilityReadFile(t, root, path)) {
			t.Fatalf("receipt implementation hash drifted: %s", path)
		}
	}
}

func publicExportSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
