package transitivemasterreview

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path"
	"sort"
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

const (
	ReviewSchemaVersion      = "modops.event128-transitive-master-review.v1"
	DispositionSchemaVersion = "modops.event128-transitive-master-disposition.v1"

	DispositionExpectedPlatformMaster = "expected_platform_master"
	DispositionExpectedExternalMaster = "expected_external_master"
	DispositionBlockDependency        = "block_dependency"
)

var (
	ErrInvalidInput       = errors.New("invalid Event128 transitive master review input")
	ErrUnsafeFrontier     = errors.New("unsafe Event127 external master dependency frontier")
	ErrFrontierAmbiguity  = errors.New("ambiguous transitive master identity")
	ErrReviewCoverage     = errors.New("transitive master review coverage mismatch")
	ErrReviewDecision     = errors.New("invalid transitive master review decision")
	ErrVerificationLimit  = errors.New("transitive master review verification limit exceeded")
	ErrDependencyCycle    = errors.New("external master dependency cycle")
)

type Options struct {
	MaxExternalMasters     int
	MaxFrontierMasters     int
	MaxMasterReferences    int
	MaxReviewRationaleBytes int
}

type ReviewDocument struct {
	SchemaVersion                                string           `json:"schema_version"`
	SourceDependencyFrontierDocumentSHA256       string           `json:"source_dependency_frontier_document_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string           `json:"source_external_master_dependency_frontier_sha256"`
	Decisions                                    []ReviewDecision `json:"decisions"`
}

type ReviewDecision struct {
	Name            string `json:"name"`
	Disposition     string `json:"disposition"`
	ReviewCompleted bool   `json:"review_completed"`
	Rationale       string `json:"rationale"`
}

type Document struct {
	SchemaVersion                                string                   `json:"schema_version"`
	Provider                                     string                   `json:"provider"`
	GameDomain                                   string                   `json:"game_domain"`
	DependencyFrontierDocumentSHA256             string                   `json:"dependency_frontier_document_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string                   `json:"source_external_master_dependency_frontier_sha256"`
	SourceExternalMasterRequirementsSHA256       string                   `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256          string                   `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                                string                   `json:"destination_id"`
	ReviewDocumentSHA256                         string                   `json:"review_document_sha256"`
	TransitiveDependencies                       []TransitiveDisposition  `json:"transitive_dependencies"`
	TransitiveFrontierMasterCount                int                      `json:"transitive_frontier_master_count"`
	TransitiveFrontierReferenceCount             int                      `json:"transitive_frontier_reference_count"`
	ExpectedPlatformMasterCount                  int                      `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount                  int                      `json:"expected_external_master_count"`
	BlockedDependencyCount                       int                      `json:"blocked_dependency_count"`
	ExactFrontierCoverageReviewed                bool                     `json:"exact_frontier_coverage_reviewed"`
	FrontierNameCasingUnambiguous                bool                     `json:"frontier_name_casing_unambiguous"`
	ReviewDecisionsComplete                      bool                     `json:"review_decisions_complete"`
	RawReviewRationaleSerialized                 bool                     `json:"raw_review_rationale_serialized"`
	DependencySetAdmissible                      bool                     `json:"dependency_set_admissible"`
	TransitiveMasterDispositionSHA256            string                   `json:"transitive_master_disposition_sha256"`
	FilesystemReadsMade                          bool                     `json:"filesystem_reads_made"`
	FilesystemWritesMade                         bool                     `json:"filesystem_writes_made"`
	ProviderCallsMade                            bool                     `json:"provider_calls_made"`
	NetworkCallsMade                             bool                     `json:"network_calls_made"`
	ExternalMasterResolutionAuthorized           bool                     `json:"external_master_resolution_authorized"`
	Installation                                 bool                     `json:"installation_authorized"`
	FormalProfileWrite                           bool                     `json:"formal_profile_write_authorized"`
	ModActivation                                bool                     `json:"mod_activation_authorized"`
	LOOTApply                                    bool                     `json:"loot_apply_authorized"`
	LoadOrderPlanning                            bool                     `json:"load_order_planning_authorized"`
	LoadOrderApply                               bool                     `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration                 bool                     `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                     bool                     `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                      bool                     `json:"production_scope_included"`
	DevelopmentOnly                              bool                     `json:"development_only"`
}

type TransitiveDisposition struct {
	Name           string   `json:"name"`
	Disposition    string   `json:"disposition"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}

func Build(frontierBytes, reviewBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(frontierBytes)) == 0 || len(bytes.TrimSpace(reviewBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxExternalMasters <= 0 || options.MaxFrontierMasters <= 0 || options.MaxMasterReferences <= 0 || options.MaxReviewRationaleBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source externalmasterdependencyfrontier.Document
	if err := decodeStrict(frontierBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateFrontier(source, options); err != nil {
		return Document{}, err
	}

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review); err != nil {
		return Document{}, err
	}
	sourceDocumentSHA := sha256Upper(frontierBytes)
	if review.SchemaVersion != ReviewSchemaVersion || review.SourceDependencyFrontierDocumentSHA256 != sourceDocumentSHA || review.SourceExternalMasterDependencyFrontierSHA256 != source.ExternalMasterDependencyFrontierSHA256 {
		return Document{}, ErrReviewCoverage
	}
	if len(review.Decisions) != len(source.TransitiveFrontier) {
		return Document{}, ErrReviewCoverage
	}

	decisions := make(map[string]ReviewDecision, len(review.Decisions))
	for _, decision := range review.Decisions {
		if !safeMasterName(decision.Name) || !decision.ReviewCompleted || strings.TrimSpace(decision.Rationale) == "" || len([]byte(decision.Rationale)) > options.MaxReviewRationaleBytes || !validDisposition(decision.Disposition) {
			return Document{}, ErrReviewDecision
		}
		key := strings.ToLower(decision.Name)
		if _, exists := decisions[key]; exists {
			return Document{}, ErrReviewCoverage
		}
		decisions[key] = decision
	}

	items := make([]TransitiveDisposition, 0, len(source.TransitiveFrontier))
	expectedPlatform := 0
	expectedExternal := 0
	blocked := 0
	referenceCount := 0
	for _, requirement := range source.TransitiveFrontier {
		decision, ok := decisions[strings.ToLower(requirement.Name)]
		if !ok || decision.Name != requirement.Name {
			return Document{}, ErrReviewCoverage
		}
		refs := append([]string(nil), requirement.ReferencedBy...)
		items = append(items, TransitiveDisposition{
			Name: requirement.Name, Disposition: decision.Disposition, ReferencedBy: refs, ReferenceCount: requirement.ReferenceCount,
		})
		referenceCount += requirement.ReferenceCount
		switch decision.Disposition {
		case DispositionExpectedPlatformMaster:
			expectedPlatform++
		case DispositionExpectedExternalMaster:
			expectedExternal++
		case DispositionBlockDependency:
			blocked++
		default:
			return Document{}, ErrReviewDecision
		}
	}
	if referenceCount != source.UnresolvedTransitiveReferenceCount {
		return Document{}, ErrUnsafeFrontier
	}

	reviewSHA := sha256Upper(reviewBytes)
	dispositionSHA := dispositionSHA256(sourceDocumentSHA, source.ExternalMasterDependencyFrontierSHA256, reviewSHA, items)
	return Document{
		SchemaVersion: DispositionSchemaVersion, Provider: source.Provider, GameDomain: source.GameDomain,
		DependencyFrontierDocumentSHA256: sourceDocumentSHA,
		SourceExternalMasterDependencyFrontierSHA256: source.ExternalMasterDependencyFrontierSHA256,
		SourceExternalMasterRequirementsSHA256: source.SourceExternalMasterRequirementsSHA256,
		SourcePluginDependencySurfaceSHA256: source.SourcePluginDependencySurfaceSHA256,
		DestinationID: source.DestinationID, ReviewDocumentSHA256: reviewSHA, TransitiveDependencies: items,
		TransitiveFrontierMasterCount: len(items), TransitiveFrontierReferenceCount: referenceCount,
		ExpectedPlatformMasterCount: expectedPlatform, ExpectedExternalMasterCount: expectedExternal, BlockedDependencyCount: blocked,
		ExactFrontierCoverageReviewed: true, FrontierNameCasingUnambiguous: true, ReviewDecisionsComplete: true,
		RawReviewRationaleSerialized: false, DependencySetAdmissible: blocked == 0,
		TransitiveMasterDispositionSHA256: dispositionSHA,
		FilesystemReadsMade: false, FilesystemWritesMade: false, ProviderCallsMade: false, NetworkCallsMade: false,
		ExternalMasterResolutionAuthorized: false, Installation: false, FormalProfileWrite: false, ModActivation: false,
		LOOTApply: false, LoadOrderPlanning: false, LoadOrderApply: false, RuntimeSupervisorIntegration: false,
		CloudAutomaticInvocation: false, ProductionScopeIncluded: false, DevelopmentOnly: true,
	}, nil
}

func validateFrontier(source externalmasterdependencyfrontier.Document, options Options) error {
	if source.SchemaVersion != externalmasterdependencyfrontier.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeFrontier
	}
	if !validUpperHex64(source.SourceVerificationDocumentSHA256) || !validUpperHex64(source.SourceExternalMasterVerificationSHA256) || !validUpperHex64(source.SourceExternalMasterRequirementsSHA256) || !validUpperHex64(source.SourcePluginDependencySurfaceSHA256) || !validUpperHex64(source.ExternalMasterDependencyFrontierSHA256) {
		return ErrUnsafeFrontier
	}
	if !source.ExactVerifiedSourceCoverageRechecked || !source.SourceFileIdentityRechecked || !source.TES4HeadersParsed || !source.MasterReferencesInventoried || !source.DependencyNamesUnambiguous || !source.ExternalDependencyGraphAcyclic || !source.ReadOnlyAudit || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.ExternalMasterResolutionAuthorized || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeFrontier
	}
	if source.VerifiedExternalMasterCount != len(source.ExternalMasters) || source.TransitiveFrontierMasterCount != len(source.TransitiveFrontier) || source.VerifiedExternalMasterCount > options.MaxExternalMasters || source.TransitiveFrontierMasterCount > options.MaxFrontierMasters || source.ParsedExternalMasterBytes < 0 {
		return ErrUnsafeFrontier
	}
	if source.DependencyClosureComplete != (len(source.TransitiveFrontier) == 0) {
		return ErrUnsafeFrontier
	}

	seenNodes := make(map[string]bool, len(source.ExternalMasters))
	lastNode := ""
	var parsedBytes int64
	totalRefs := 0
	platformRefs := 0
	externalRefs := 0
	unresolvedRefs := 0
	frontierRefs := make(map[string]map[string]bool)
	frontierNames := make(map[string]string)
	for _, node := range source.ExternalMasters {
		if !safeMasterName(node.MasterName) || !safeCandidateID(node.CandidateID) || !validUpperHex64(node.ArtifactKey) || !windowsSafeRelative(node.RelativePath) || node.SizeBytes <= 0 || !validUpperHex64(node.SHA256) || !strings.EqualFold(path.Base(node.RelativePath), node.MasterName) || node.DependencyCount != len(node.Dependencies) {
			return ErrUnsafeFrontier
		}
		key := strings.ToLower(node.MasterName)
		if seenNodes[key] || (lastNode != "" && strings.ToLower(lastNode) >= key) {
			return ErrFrontierAmbiguity
		}
		seenNodes[key] = true
		lastNode = node.MasterName
		parsedBytes += node.SizeBytes
		lastDependency := ""
		seenDependencies := make(map[string]bool, len(node.Dependencies))
		for _, dependency := range node.Dependencies {
			if !safeMasterName(dependency.Name) {
				return ErrUnsafeFrontier
			}
			depKey := strings.ToLower(dependency.Name)
			if seenDependencies[depKey] || (lastDependency != "" && strings.ToLower(lastDependency) >= depKey) || strings.EqualFold(dependency.Name, node.MasterName) {
				return ErrFrontierAmbiguity
			}
			seenDependencies[depKey] = true
			lastDependency = dependency.Name
			switch dependency.Class {
			case externalmasterdependencyfrontier.DependencyPlatform:
				if !safeMasterName(dependency.ResolvedMasterName) {
					return ErrUnsafeFrontier
				}
				platformRefs++
			case externalmasterdependencyfrontier.DependencyVerifiedExternal:
				if !safeMasterName(dependency.ResolvedMasterName) {
					return ErrUnsafeFrontier
				}
				externalRefs++
			case externalmasterdependencyfrontier.DependencyUnresolved:
				if dependency.ResolvedMasterName != "" {
					return ErrUnsafeFrontier
				}
				unresolvedRefs++
				if frontierRefs[depKey] == nil {
					frontierRefs[depKey] = make(map[string]bool)
					frontierNames[depKey] = dependency.Name
				}
				frontierRefs[depKey][node.MasterName] = true
			default:
				return ErrUnsafeFrontier
			}
			totalRefs++
			if totalRefs > options.MaxMasterReferences {
				return ErrVerificationLimit
			}
		}
	}
	if parsedBytes != source.ParsedExternalMasterBytes || totalRefs != source.TotalMasterReferenceCount || platformRefs != source.PlatformMasterReferenceCount || externalRefs != source.VerifiedExternalReferenceCount || unresolvedRefs != source.UnresolvedTransitiveReferenceCount {
		return ErrUnsafeFrontier
	}
	if err := requireAcyclic(source.ExternalMasters); err != nil {
		return err
	}

	seenFrontier := make(map[string]bool, len(source.TransitiveFrontier))
	lastFrontier := ""
	frontierReferenceCount := 0
	for _, requirement := range source.TransitiveFrontier {
		if !safeMasterName(requirement.Name) || requirement.ReferenceCount != len(requirement.ReferencedBy) || requirement.ReferenceCount <= 0 {
			return ErrUnsafeFrontier
		}
		key := strings.ToLower(requirement.Name)
		if seenFrontier[key] || (lastFrontier != "" && strings.ToLower(lastFrontier) >= key) || frontierNames[key] != requirement.Name {
			return ErrFrontierAmbiguity
		}
		seenFrontier[key] = true
		lastFrontier = requirement.Name
		refs := frontierRefs[key]
		if len(refs) != len(requirement.ReferencedBy) {
			return ErrUnsafeFrontier
		}
		lastRef := ""
		for _, ref := range requirement.ReferencedBy {
			if !safeMasterName(ref) || !refs[ref] || (lastRef != "" && strings.ToLower(lastRef) >= strings.ToLower(ref)) {
				return ErrUnsafeFrontier
			}
			lastRef = ref
		}
		frontierReferenceCount += requirement.ReferenceCount
	}
	if len(seenFrontier) != len(frontierRefs) || frontierReferenceCount != unresolvedRefs {
		return ErrUnsafeFrontier
	}

	expectedSHA := dependencyFrontierSHA256(source.SourceVerificationDocumentSHA256, source.SourceExternalMasterVerificationSHA256, source.ExternalMasters, source.TransitiveFrontier)
	if expectedSHA != source.ExternalMasterDependencyFrontierSHA256 {
		return ErrUnsafeFrontier
	}
	return nil
}

func requireAcyclic(nodes []externalmasterdependencyfrontier.ExternalMasterNode) error {
	index := make(map[string]int, len(nodes))
	for i, node := range nodes {
		index[strings.ToLower(node.MasterName)] = i
	}
	state := make([]uint8, len(nodes))
	var visit func(int) error
	visit = func(i int) error {
		if state[i] == 1 {
			return ErrDependencyCycle
		}
		if state[i] == 2 {
			return nil
		}
		state[i] = 1
		for _, dependency := range nodes[i].Dependencies {
			if dependency.Class != externalmasterdependencyfrontier.DependencyVerifiedExternal {
				continue
			}
			j, ok := index[strings.ToLower(dependency.ResolvedMasterName)]
			if !ok {
				return ErrUnsafeFrontier
			}
			if err := visit(j); err != nil {
				return err
			}
		}
		state[i] = 2
		return nil
	}
	for i := range nodes {
		if err := visit(i); err != nil {
			return err
		}
	}
	return nil
}

func dependencyFrontierSHA256(sourceDocumentSHA, sourceVerificationSHA string, nodes []externalmasterdependencyfrontier.ExternalMasterNode, frontier []externalmasterdependencyfrontier.FrontierRequirement) string {
	hash := sha256.New()
	writePart := func(value string) {
		_, _ = hash.Write([]byte(value))
		_, _ = hash.Write([]byte{0})
	}
	writePart(sourceDocumentSHA)
	writePart(sourceVerificationSHA)
	for _, node := range nodes {
		writePart(node.MasterName)
		writePart(node.CandidateID)
		writePart(node.ArtifactKey)
		writePart(node.RelativePath)
		writePart(fmt.Sprintf("%d", node.SizeBytes))
		writePart(node.SHA256)
		for _, dependency := range node.Dependencies {
			writePart(dependency.Name)
			writePart(dependency.Class)
			writePart(dependency.ResolvedMasterName)
		}
	}
	for _, requirement := range frontier {
		writePart(requirement.Name)
		for _, ref := range requirement.ReferencedBy {
			writePart(ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func dispositionSHA256(sourceDocumentSHA, sourceFrontierSHA, reviewSHA string, items []TransitiveDisposition) string {
	hash := sha256.New()
	writePart := func(value string) {
		_, _ = hash.Write([]byte(value))
		_, _ = hash.Write([]byte{0})
	}
	writePart(sourceDocumentSHA)
	writePart(sourceFrontierSHA)
	writePart(reviewSHA)
	for _, item := range items {
		writePart(item.Name)
		writePart(item.Disposition)
		for _, ref := range item.ReferencedBy {
			writePart(ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return ErrInvalidInput
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	return nil
}

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func validDisposition(value string) bool {
	return value == DispositionExpectedPlatformMaster || value == DispositionExpectedExternalMaster || value == DispositionBlockDependency
}

func validUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func safeGameDomain(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

func validDestinationID(value string) bool {
	const prefix = "modops-dev-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+32 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	return true
}

func safeCandidateID(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'A' && r <= 'Z') || (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == '-') {
			return false
		}
	}
	return true
}

func safeMasterName(value string) bool {
	if value == "" || len(value) > 260 || strings.ContainsAny(value, "/\\:") || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") {
		return false
	}
	for _, r := range value {
		if r < 32 || unicode.IsControl(r) {
			return false
		}
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}

func windowsSafeRelative(value string) bool {
	if value == "" || len(value) > 4096 || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if !windowsSafeSegment(part) {
			return false
		}
	}
	return true
}

func windowsSafeSegment(value string) bool {
	if value == "" || value == "." || value == ".." || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") {
		return false
	}
	for _, r := range value {
		if r < 32 || strings.ContainsRune(`<>:"/\\|?*`, r) {
			return false
		}
	}
	base := value
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	switch strings.ToUpper(base) {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9":
		return false
	}
	return true
}

var _ = sort.Strings
