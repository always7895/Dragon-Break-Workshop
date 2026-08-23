package capabilityattestation

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

const MaxControlDocumentBytes = 64 << 20
const MaxTotalClauses = 8192
const MaxTotalDependencies = 8192

var opaqueIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
var capabilityRE = regexp.MustCompile(`^[a-z][a-z0-9_.-]{2,95}$`)
var sha256RE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var versionRE = regexp.MustCompile(`^[0-9]+(?:\.[0-9]+){0,3}$`)
var canonicalJSONKeyRE = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)

var allowedKinds = map[string]struct{}{
	KindGameRuntime: {}, KindSKSERuntime: {}, KindAddressLibrary: {}, KindNativePlugin: {}, KindTool: {},
}
var allowedArchitectures = map[string]struct{}{ArchitectureX8664: {}, ArchitectureNotApplicable: {}}
var allowedRuntimeChannels = map[string]struct{}{RuntimeSE15: {}, RuntimeAE16: {}, RuntimeVR: {}, RuntimeTooling: {}, RuntimeAny: {}}

type decodedDocument[T any] struct {
	Value  T
	SHA256 string
}

func decodeStrict[T any](raw []byte, label string) (decodedDocument[T], error) {
	if len(raw) == 0 {
		return decodedDocument[T]{}, fmt.Errorf("%s is empty", label)
	}
	if len(raw) > MaxControlDocumentBytes {
		return decodedDocument[T]{}, fmt.Errorf("%s exceeds byte limit", label)
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("%s: %w", label, err)
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var value T
	if err := dec.Decode(&value); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return decodedDocument[T]{}, fmt.Errorf("%s contains trailing JSON", label)
		}
		return decodedDocument[T]{}, fmt.Errorf("decode trailing %s: %w", label, err)
	}
	h := sha256.Sum256(raw)
	return decodedDocument[T]{Value: value, SHA256: hex.EncodeToString(h[:])}, nil
}

func rejectDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := consumeJSONValue(dec); err != nil {
		return err
	}
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON")
		}
		return err
	}
	return nil
}

func consumeJSONValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]struct{}{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("object key is not a string")
			}
			if !canonicalJSONKeyRE.MatchString(key) {
				return fmt.Errorf("JSON object key %q must use canonical lowercase snake_case", key)
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON object key %q", key)
			}
			seen[key] = struct{}{}
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim('}') {
			return errors.New("object did not terminate correctly")
		}
	case '[':
		for dec.More() {
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim(']') {
			return errors.New("array did not terminate correctly")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delim)
	}
	return nil
}

func validateOpaqueID(label, value string) error {
	if !opaqueIDRE.MatchString(value) || strings.Contains(value, "--") {
		return fmt.Errorf("%s must be a bounded opaque identifier", label)
	}
	return nil
}

func validateSHA(label, value string) error {
	if !sha256RE.MatchString(value) {
		return fmt.Errorf("%s must be lowercase SHA-256", label)
	}
	return nil
}

func validateCapability(value string) error {
	if !capabilityRE.MatchString(value) {
		return fmt.Errorf("capability %q is invalid", value)
	}
	return nil
}

func parseVersion(value string) ([4]uint32, error) {
	var out [4]uint32
	if !versionRE.MatchString(value) {
		return out, fmt.Errorf("version %q must contain one to four numeric components", value)
	}
	parts := strings.Split(value, ".")
	for i, part := range parts {
		if len(part) > 1 && part[0] == '0' {
			return out, fmt.Errorf("version component %q has a non-canonical leading zero", part)
		}
		n, err := strconv.ParseUint(part, 10, 16)
		if err != nil {
			return out, fmt.Errorf("version component %q is out of range", part)
		}
		out[i] = uint32(n)
	}
	return out, nil
}

func compareVersion(a, b [4]uint32) int {
	for i := 0; i < len(a); i++ {
		if a[i] < b[i] {
			return -1
		}
		if a[i] > b[i] {
			return 1
		}
	}
	return 0
}

func strictlySortedUnique(values []string) bool {
	for i := 1; i < len(values); i++ {
		if values[i-1] >= values[i] {
			return false
		}
	}
	return true
}

func canonicalSHA(v any) (string, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:]), nil
}

func validateEvent134(index Event134IndexDocument) (map[string]Event134WorkProduct, error) {
	if index.SchemaVersion != Event134IndexSchema || index.Event != 134 || index.ParentEvent != 133 {
		return nil, errors.New("Event134 index identity mismatch")
	}
	for label, value := range map[string]string{
		"Event134 input_document_sha256":  index.InputDocumentSHA256,
		"Event134 hot evidence manifest":  index.HotEvidenceManifestSHA256,
		"Event134 cold evidence manifest": index.ColdEvidenceManifestSHA256,
		"Event134 handoff":                index.HandoffSHA256,
		"Event134 index_sha256":           index.IndexSHA256,
	} {
		if err := validateSHA(label, value); err != nil {
			return nil, err
		}
	}
	clone := index
	clone.IndexSHA256 = ""
	recomputed, err := canonicalSHA(clone)
	if err != nil {
		return nil, err
	}
	if recomputed != index.IndexSHA256 {
		return nil, errors.New("Event134 index semantic hash mismatch")
	}
	if !index.Safety.DevelopmentOnly || !index.Safety.ExactIdentityRequired || !index.Safety.HotColdEvidenceSeparated || !index.Safety.ColdEvidenceRestoreVerificationRequired || !index.Safety.ContentAddressedEvidenceRequired || !index.Safety.DeterministicHandoff || index.Safety.RawEvidenceContentSerialized || index.Safety.LocalAbsolutePathSerialized || index.Safety.FilesystemWriteAuthorized || index.Safety.ProviderCallsAuthorized || index.Safety.NetworkCallsAuthorized || index.Safety.InstallationAuthorized || index.Safety.FormalProfileWriteAuthorized || index.Safety.MODActivationAuthorized || index.Safety.LOOTExecutionAuthorized || index.Safety.LoadOrderPlanningAuthorized || index.Safety.LoadOrderApplyAuthorized || index.Safety.RuntimeSupervisorIntegrationAuthorized || index.Safety.CloudAutomaticInvocation || index.Safety.SourcePromotionToMainAuthorized {
		return nil, errors.New("Event134 safety boundary is open or inconsistent")
	}
	if len(index.WorkProducts) > 10000 || len(index.Evidence) > 20000 {
		return nil, errors.New("Event134 index count exceeds limit")
	}
	evidenceByID := make(map[string]Event134EvidenceRecord, len(index.Evidence))
	for i, ev := range index.Evidence {
		if err := validateOpaqueID("Event134 evidence id", ev.ID); err != nil {
			return nil, err
		}
		if i > 0 && index.Evidence[i-1].ID >= ev.ID {
			return nil, errors.New("Event134 evidence must be strictly sorted and unique")
		}
		if err := validateOpaqueID("Event134 evidence subject", ev.SubjectWorkProductID); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 evidence subject content", ev.SubjectContentSHA256); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 evidence content", ev.ContentSHA256); err != nil {
			return nil, err
		}
		if ev.SizeBytes == 0 {
			return nil, fmt.Errorf("Event134 evidence %q has zero size", ev.ID)
		}
		evidenceByID[ev.ID] = ev
	}
	byID := make(map[string]Event134WorkProduct, len(index.WorkProducts))
	verifiedCount := 0
	for i, wp := range index.WorkProducts {
		if err := validateOpaqueID("Event134 work product id", wp.ID); err != nil {
			return nil, err
		}
		if i > 0 && index.WorkProducts[i-1].ID >= wp.ID {
			return nil, errors.New("Event134 work products must be strictly sorted and unique")
		}
		if err := validateSHA("Event134 source identity", wp.SourceIdentitySHA256); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 content identity", wp.ContentSHA256); err != nil {
			return nil, err
		}
		if wp.SizeBytes == 0 {
			return nil, fmt.Errorf("Event134 work product %q has zero size", wp.ID)
		}
		if wp.Status == StatusVerifiedPresent {
			verifiedCount++
			if len(wp.EvidenceRefs) == 0 {
				return nil, fmt.Errorf("verified Event134 work product %q lacks evidence", wp.ID)
			}
		}
		if len(wp.EvidenceRefs) > 256 || !strictlySortedUnique(wp.EvidenceRefs) {
			return nil, fmt.Errorf("Event134 work product %q evidence refs are invalid", wp.ID)
		}
		for _, ref := range wp.EvidenceRefs {
			ev, ok := evidenceByID[ref]
			if !ok || ev.SubjectWorkProductID != wp.ID || ev.SubjectContentSHA256 != wp.ContentSHA256 {
				return nil, fmt.Errorf("Event134 work product %q evidence binding mismatch", wp.ID)
			}
		}
		byID[wp.ID] = wp
	}
	if index.Counts.WorkProducts != len(index.WorkProducts) || index.Counts.EvidenceRecords != len(index.Evidence) || index.Counts.VerifiedPresent != verifiedCount {
		return nil, errors.New("Event134 aggregate count drift")
	}
	return byID, nil
}

func validateObservation(obs Observation, workProducts map[string]Event134WorkProduct) error {
	if err := validateOpaqueID("observation id", obs.ID); err != nil {
		return err
	}
	if _, ok := allowedKinds[obs.Kind]; !ok {
		return fmt.Errorf("observation %q has unsupported kind %q", obs.ID, obs.Kind)
	}
	if _, err := parseVersion(obs.Version); err != nil {
		return fmt.Errorf("observation %q: %w", obs.ID, err)
	}
	if _, ok := allowedArchitectures[obs.Architecture]; !ok {
		return fmt.Errorf("observation %q has unsupported architecture %q", obs.ID, obs.Architecture)
	}
	if _, ok := allowedRuntimeChannels[obs.RuntimeChannel]; !ok || obs.RuntimeChannel == RuntimeAny {
		return fmt.Errorf("observation %q has unsupported runtime channel %q", obs.ID, obs.RuntimeChannel)
	}
	if obs.Kind == KindTool {
		if obs.RuntimeChannel != RuntimeTooling {
			return fmt.Errorf("tool observation %q must use tooling runtime channel", obs.ID)
		}
	} else if obs.RuntimeChannel == RuntimeTooling {
		return fmt.Errorf("non-tool observation %q cannot use tooling runtime channel", obs.ID)
	}
	if (obs.Kind == KindGameRuntime || obs.Kind == KindSKSERuntime || obs.Kind == KindNativePlugin) && obs.Architecture != ArchitectureX8664 {
		return fmt.Errorf("runtime/native observation %q must attest x86_64 architecture", obs.ID)
	}
	if len(obs.Capabilities) == 0 || len(obs.Capabilities) > 256 || !strictlySortedUnique(obs.Capabilities) {
		return fmt.Errorf("observation %q capabilities must be non-empty, bounded, strictly sorted, and unique", obs.ID)
	}
	for _, capability := range obs.Capabilities {
		if err := validateCapability(capability); err != nil {
			return fmt.Errorf("observation %q: %w", obs.ID, err)
		}
	}
	if err := validateOpaqueID("evidence work product id", obs.EvidenceWorkProductID); err != nil {
		return err
	}
	if err := validateSHA("evidence content identity", obs.EvidenceContentSHA256); err != nil {
		return err
	}
	wp, ok := workProducts[obs.EvidenceWorkProductID]
	if !ok {
		return fmt.Errorf("observation %q references unknown Event134 work product %q", obs.ID, obs.EvidenceWorkProductID)
	}
	if wp.Status != StatusVerifiedPresent {
		return fmt.Errorf("observation %q evidence work product is not verified_present", obs.ID)
	}
	if wp.Kind != "validation_receipt" && wp.Kind != "sidecar_summary" {
		return fmt.Errorf("observation %q evidence work product kind %q is not capability-attestation evidence", obs.ID, wp.Kind)
	}
	if wp.ContentSHA256 != obs.EvidenceContentSHA256 {
		return fmt.Errorf("observation %q evidence content identity mismatch", obs.ID)
	}
	return nil
}

func validateClause(reqID string, clause RequirementClause) error {
	if err := validateOpaqueID("requirement clause id", clause.ID); err != nil {
		return err
	}
	if _, ok := allowedKinds[clause.ProviderKind]; !ok {
		return fmt.Errorf("requirement %q clause %q has unsupported provider kind", reqID, clause.ID)
	}
	if err := validateCapability(clause.Capability); err != nil {
		return fmt.Errorf("requirement %q clause %q: %w", reqID, clause.ID, err)
	}
	if clause.ExactVersion != "" && (clause.MinVersion != "" || clause.MaxVersion != "") {
		return fmt.Errorf("requirement %q clause %q mixes exact and range version constraints", reqID, clause.ID)
	}
	for label, value := range map[string]string{"exact_version": clause.ExactVersion, "min_version": clause.MinVersion, "max_version": clause.MaxVersion} {
		if value != "" {
			if _, err := parseVersion(value); err != nil {
				return fmt.Errorf("requirement %q clause %q %s: %w", reqID, clause.ID, label, err)
			}
		}
	}
	if clause.MinVersion != "" && clause.MaxVersion != "" {
		minv, _ := parseVersion(clause.MinVersion)
		maxv, _ := parseVersion(clause.MaxVersion)
		if compareVersion(minv, maxv) > 0 {
			return fmt.Errorf("requirement %q clause %q has min_version above max_version", reqID, clause.ID)
		}
	}
	if clause.Architecture != "" {
		if _, ok := allowedArchitectures[clause.Architecture]; !ok {
			return fmt.Errorf("requirement %q clause %q has unsupported architecture", reqID, clause.ID)
		}
	}
	if clause.RuntimeChannel != "" {
		if _, ok := allowedRuntimeChannels[clause.RuntimeChannel]; !ok {
			return fmt.Errorf("requirement %q clause %q has unsupported runtime channel", reqID, clause.ID)
		}
	}
	return nil
}

func validateInput(input InputDocument, workProducts map[string]Event134WorkProduct) error {
	if input.SchemaVersion != InputSchemaVersion {
		return errors.New("input schema version mismatch")
	}
	if len(input.Observations) == 0 || len(input.Observations) > 4096 {
		return errors.New("observation count must be within bounds")
	}
	if len(input.Requirements) == 0 || len(input.Requirements) > 4096 {
		return errors.New("requirement count must be within bounds")
	}
	obsIDs := map[string]struct{}{}
	evidenceWorkProducts := map[string]string{}
	for _, obs := range input.Observations {
		if err := validateObservation(obs, workProducts); err != nil {
			return err
		}
		if _, exists := obsIDs[obs.ID]; exists {
			return fmt.Errorf("duplicate observation id %q", obs.ID)
		}
		obsIDs[obs.ID] = struct{}{}
		if prior, exists := evidenceWorkProducts[obs.EvidenceWorkProductID]; exists {
			return fmt.Errorf("observations %q and %q reuse the same evidence work product", prior, obs.ID)
		}
		evidenceWorkProducts[obs.EvidenceWorkProductID] = obs.ID
	}
	reqIDs := map[string]struct{}{}
	totalClauses := 0
	totalDependencies := 0
	for _, req := range input.Requirements {
		if err := validateOpaqueID("requirement id", req.ID); err != nil {
			return err
		}
		if _, exists := reqIDs[req.ID]; exists {
			return fmt.Errorf("duplicate requirement id %q", req.ID)
		}
		reqIDs[req.ID] = struct{}{}
		if len(req.Clauses) == 0 || len(req.Clauses) > 256 {
			return fmt.Errorf("requirement %q clause count must be within bounds", req.ID)
		}
		totalClauses += len(req.Clauses)
		if totalClauses > MaxTotalClauses {
			return errors.New("aggregate requirement clause limit exceeded")
		}
		if len(req.DependsOn) > 256 || !strictlySortedUnique(req.DependsOn) {
			return fmt.Errorf("requirement %q dependencies must be bounded, strictly sorted, and unique", req.ID)
		}
		totalDependencies += len(req.DependsOn)
		if totalDependencies > MaxTotalDependencies {
			return errors.New("aggregate requirement dependency limit exceeded")
		}
		clauseIDs := map[string]struct{}{}
		for _, clause := range req.Clauses {
			if err := validateClause(req.ID, clause); err != nil {
				return err
			}
			if _, exists := clauseIDs[clause.ID]; exists {
				return fmt.Errorf("requirement %q has duplicate clause id %q", req.ID, clause.ID)
			}
			clauseIDs[clause.ID] = struct{}{}
		}
	}
	for _, req := range input.Requirements {
		for _, dep := range req.DependsOn {
			if dep == req.ID {
				return fmt.Errorf("requirement %q depends on itself", req.ID)
			}
			if _, ok := reqIDs[dep]; !ok {
				return fmt.Errorf("requirement %q depends on unknown requirement %q", req.ID, dep)
			}
		}
	}
	if err := rejectRequirementCycles(input.Requirements); err != nil {
		return err
	}
	return nil
}

func rejectRequirementCycles(requirements []Requirement) error {
	deps := make(map[string][]string, len(requirements))
	for _, req := range requirements {
		deps[req.ID] = req.DependsOn
	}
	state := map[string]uint8{}
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case 1:
			return fmt.Errorf("requirement dependency cycle contains %q", id)
		case 2:
			return nil
		}
		state[id] = 1
		for _, dep := range deps[id] {
			if err := visit(dep); err != nil {
				return err
			}
		}
		state[id] = 2
		return nil
	}
	ids := make([]string, 0, len(deps))
	for id := range deps {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		if err := visit(id); err != nil {
			return err
		}
	}
	return nil
}
