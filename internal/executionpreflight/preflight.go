package executionpreflight

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/destinationadmission"
	"skyrimmodops/supervisor/internal/materializationplan"
)

const SchemaVersion = "modops.event116-read-only-execution-preflight.v1"

var (
	ErrInvalidInput          = errors.New("invalid Event116 execution preflight input")
	ErrAdmissionMismatch     = errors.New("Event115 destination admission mismatch")
	ErrUnsafeStagingRoot     = errors.New("unsafe staging root")
	ErrSourceIdentityDrift   = errors.New("materialization source identity drift")
	ErrVerificationLimit     = errors.New("execution preflight verification limit exceeded")
	ErrDestinationIDMismatch = errors.New("destination identity mismatch")
)

type Options struct {
	StagingRoot       string
	DestinationRoot   string
	DestinationID     string
	MaxOperationCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Result struct {
	SchemaVersion                      string `json:"schema_version"`
	Provider                           string `json:"provider"`
	GameDomain                         string `json:"game_domain"`
	MaterializationPlanDocumentSHA256  string `json:"materialization_plan_document_sha256"`
	DestinationAdmissionDocumentSHA256 string `json:"destination_admission_document_sha256"`
	SourceMaterializationPlanSHA256    string `json:"source_materialization_plan_sha256"`
	SourceDestinationAdmissionSHA256   string `json:"source_destination_admission_sha256"`
	DestinationID                      string `json:"destination_id"`
	VerifiedOperationCount             int    `json:"verified_operation_count"`
	VerifiedBytes                      int64  `json:"verified_bytes"`
	PlanAndAdmissionRevalidated        bool   `json:"plan_and_admission_revalidated"`
	AllSourceIdentitiesRechecked       bool   `json:"all_source_identities_rechecked"`
	SourcePathResolutionValidated      bool   `json:"source_path_resolution_validated"`
	DestinationReadmitted              bool   `json:"destination_readmitted"`
	DestinationRootAbsent              bool   `json:"destination_root_absent"`
	ExecutionPreflightSHA256           string `json:"execution_preflight_sha256"`
	PlanningOnly                       bool   `json:"planning_only"`
	SourceFilesystemReadsMade          bool   `json:"source_filesystem_reads_made"`
	DestinationFilesystemReadsMade     bool   `json:"destination_filesystem_reads_made"`
	FilesystemWritesMade               bool   `json:"filesystem_writes_made"`
	ProviderCallsMade                  bool   `json:"provider_calls_made"`
	NetworkCallsMade                   bool   `json:"network_calls_made"`
	Installation                       bool   `json:"installation_authorized"`
	FormalProfileWrite                 bool   `json:"formal_profile_write_authorized"`
	ModActivation                      bool   `json:"mod_activation_authorized"`
	LOOTApply                          bool   `json:"loot_apply_authorized"`
	LoadOrderApply                     bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation           bool   `json:"cloud_automatic_invocation"`
}

func Inspect(planBytes, admissionBytes []byte, options Options) (Result, error) {
	if len(bytes.TrimSpace(planBytes)) == 0 || len(bytes.TrimSpace(admissionBytes)) == 0 ||
		strings.TrimSpace(options.StagingRoot) == "" || strings.TrimSpace(options.DestinationRoot) == "" {
		return Result{}, ErrInvalidInput
	}
	if options.MaxOperationCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Result{}, ErrVerificationLimit
	}
	if !validDestinationID(options.DestinationID) {
		return Result{}, ErrDestinationIDMismatch
	}

	var planDoc materializationplan.Plan
	if err := decodeStrict(planBytes, &planDoc); err != nil {
		return Result{}, err
	}
	var suppliedAdmission destinationadmission.Result
	if err := decodeStrict(admissionBytes, &suppliedAdmission); err != nil {
		return Result{}, err
	}

	recomputedAdmission, err := destinationadmission.Inspect(planBytes, destinationadmission.Options{
		DestinationRoot:   options.DestinationRoot,
		MaxOperationCount: options.MaxOperationCount,
		MaxFileBytes:      options.MaxFileBytes,
		MaxTotalBytes:     options.MaxTotalBytes,
	})
	if err != nil {
		return Result{}, err
	}
	if !reflect.DeepEqual(suppliedAdmission, recomputedAdmission) {
		return Result{}, ErrAdmissionMismatch
	}
	if filepath.Base(filepath.Clean(options.DestinationRoot)) != options.DestinationID {
		return Result{}, ErrDestinationIDMismatch
	}

	root, err := validateStagingRoot(options.StagingRoot)
	if err != nil {
		return Result{}, err
	}

	verifiedCount := 0
	var verifiedBytes int64
	for _, operation := range planDoc.Operations {
		if verifiedCount >= options.MaxOperationCount || operation.SizeBytes < 0 || operation.SizeBytes > options.MaxFileBytes {
			return Result{}, ErrVerificationLimit
		}
		if operation.SizeBytes > options.MaxTotalBytes-verifiedBytes {
			return Result{}, ErrVerificationLimit
		}

		rel := path.Join(operation.StagingRelativeRoot, operation.RelativePath)
		full := filepath.Join(root, filepath.FromSlash(rel))
		contained, err := filepath.Rel(root, full)
		if err != nil || contained == "." || contained == ".." || strings.HasPrefix(contained, ".."+string(filepath.Separator)) {
			return Result{}, ErrUnsafeStagingRoot
		}
		if err := verifySourceFile(full, operation.SizeBytes, operation.SHA256); err != nil {
			return Result{}, fmt.Errorf("%w: %s", err, rel)
		}

		verifiedCount++
		verifiedBytes += operation.SizeBytes
	}
	if verifiedCount != planDoc.PlannedOperationCount || verifiedBytes != planDoc.PlannedBytes {
		return Result{}, ErrSourceIdentityDrift
	}

	planDocumentSHA := sha256Upper(planBytes)
	admissionDocumentSHA := sha256Upper(admissionBytes)
	return Result{
		SchemaVersion:                      SchemaVersion,
		Provider:                           planDoc.Provider,
		GameDomain:                         planDoc.GameDomain,
		MaterializationPlanDocumentSHA256:  planDocumentSHA,
		DestinationAdmissionDocumentSHA256: admissionDocumentSHA,
		SourceMaterializationPlanSHA256:    planDoc.MaterializationPlanSHA256,
		SourceDestinationAdmissionSHA256:   suppliedAdmission.DestinationAdmissionSHA256,
		DestinationID:                      options.DestinationID,
		VerifiedOperationCount:             verifiedCount,
		VerifiedBytes:                      verifiedBytes,
		PlanAndAdmissionRevalidated:        true,
		AllSourceIdentitiesRechecked:       true,
		SourcePathResolutionValidated:      true,
		DestinationReadmitted:              true,
		DestinationRootAbsent:              true,
		ExecutionPreflightSHA256:           executionPreflightSHA256(planDocumentSHA, admissionDocumentSHA, options.DestinationID, planDoc, suppliedAdmission),
		PlanningOnly:                       true,
		SourceFilesystemReadsMade:          true,
		DestinationFilesystemReadsMade:     true,
		FilesystemWritesMade:               false,
		ProviderCallsMade:                  false,
		NetworkCallsMade:                   false,
		Installation:                       false,
		FormalProfileWrite:                 false,
		ModActivation:                      false,
		LOOTApply:                          false,
		LoadOrderApply:                     false,
		CloudAutomaticInvocation:           false,
	}, nil
}

func validateStagingRoot(value string) (string, error) {
	if !filepath.IsAbs(value) || hasDotPathSegment(value) || explicitWindowsNamespaceUnsafe(value) {
		return "", ErrUnsafeStagingRoot
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", ErrUnsafeStagingRoot
	}
	root = filepath.Clean(root)
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", ErrUnsafeStagingRoot
	}
	if err := requireNoSymlinkAncestors(root); err != nil {
		return "", err
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", ErrUnsafeStagingRoot
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", ErrUnsafeStagingRoot
	}
	return root, nil
}

func verifySourceFile(filename string, expectedSize int64, expectedSHA256 string) error {
	before, err := os.Lstat(filename)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 {
		return ErrSourceIdentityDrift
	}
	if before.Size() != expectedSize {
		return ErrSourceIdentityDrift
	}
	if err := requireNoSymlinkAncestors(filepath.Dir(filename)); err != nil {
		return err
	}

	resolved, err := filepath.EvalSymlinks(filename)
	if err != nil {
		return ErrUnsafeStagingRoot
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return ErrUnsafeStagingRoot
	}

	file, err := os.Open(filename)
	if err != nil {
		return ErrSourceIdentityDrift
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(before, opened) || opened.Size() != expectedSize {
		return ErrSourceIdentityDrift
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return ErrSourceIdentityDrift
	}
	if strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != expectedSHA256 {
		return ErrSourceIdentityDrift
	}
	after, err := os.Lstat(filename)
	if err != nil || !after.Mode().IsRegular() || after.Mode()&os.ModeSymlink != 0 || after.Size() != expectedSize || !os.SameFile(before, after) {
		return ErrSourceIdentityDrift
	}
	return nil
}

func requireNoSymlinkAncestors(value string) error {
	current := filepath.Clean(value)
	for {
		info, err := os.Lstat(current)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return ErrUnsafeStagingRoot
		}
		next := filepath.Dir(current)
		if next == current {
			return nil
		}
		current = next
	}
}

func validDestinationID(value string) bool {
	const prefix = "modops-materialization-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+16 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func explicitWindowsNamespaceUnsafe(value string) bool {
	normalized := strings.ReplaceAll(value, "/", `\`)
	lower := strings.ToLower(normalized)
	return strings.HasPrefix(normalized, `\\`) ||
		strings.HasPrefix(lower, `\??\`) ||
		strings.HasPrefix(lower, `\device\`)
}

func hasDotPathSegment(value string) bool {
	normalized := strings.ReplaceAll(value, "/", `\`)
	for _, segment := range strings.Split(normalized, `\`) {
		if segment == "." || segment == ".." {
			return true
		}
	}
	return false
}

func executionPreflightSHA256(planDocumentSHA, admissionDocumentSHA, destinationID string, planDoc materializationplan.Plan, admission destinationadmission.Result) string {
	hash := sha256.New()
	writeHashField(hash, planDocumentSHA)
	writeHashField(hash, admissionDocumentSHA)
	writeHashField(hash, planDoc.MaterializationPlanSHA256)
	writeHashField(hash, admission.DestinationAdmissionSHA256)
	writeHashField(hash, destinationID)
	writeHashField(hash, strconv.Itoa(planDoc.PlannedOperationCount))
	writeHashField(hash, strconv.FormatInt(planDoc.PlannedBytes, 10))
	for _, operation := range planDoc.Operations {
		writeHashField(hash, strings.ToLower(operation.TargetRelativePath))
		writeHashField(hash, operation.CandidateID)
		writeHashField(hash, operation.ArtifactKey)
		writeHashField(hash, operation.RelativePath)
		writeHashField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		writeHashField(hash, operation.SHA256)
		writeHashField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, strconv.Itoa(len(value)))
	_, _ = io.WriteString(writer, ":")
	_, _ = io.WriteString(writer, value)
	_, _ = io.WriteString(writer, "\n")
}

func decodeStrict(data []byte, out any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(out); err != nil {
		return ErrInvalidInput
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	return nil
}
