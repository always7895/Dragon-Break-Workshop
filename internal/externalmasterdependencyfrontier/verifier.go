package externalmasterdependencyfrontier

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/externalmastersourceverify"
)

const SchemaVersion = "modops.event127-external-master-dependency-frontier.v1"

const (
	DependencyPlatform         = "platform"
	DependencyVerifiedExternal = "verified_external"
	DependencyUnresolved       = "unresolved_transitive"
)

var (
	ErrInvalidInput        = errors.New("invalid Event127 external master dependency frontier input")
	ErrUnsafeVerification  = errors.New("unsafe Event126 external master source verification")
	ErrSourceIdentity      = errors.New("external master source identity drift")
	ErrSourcePathRedirect  = errors.New("external master source path redirected")
	ErrPluginFormat        = errors.New("invalid external master TES4 header")
	ErrDependencyAmbiguity = errors.New("ambiguous external master dependency identity")
	ErrDependencyCycle     = errors.New("external master dependency cycle")
	ErrVerificationLimit   = errors.New("external master dependency frontier limit exceeded")
)

type Options struct {
	StagingRoot         string
	MaxExternalMasters  int
	MaxMasterBytes      int64
	MaxTotalMasterBytes int64
	MaxTES4HeaderBytes  int64
	MaxMastersPerPlugin int
	MaxFrontierMasters  int
	MaxMasterReferences int
}

type Document struct {
	SchemaVersion                          string                `json:"schema_version"`
	Provider                               string                `json:"provider"`
	GameDomain                             string                `json:"game_domain"`
	SourceVerificationDocumentSHA256       string                `json:"source_verification_document_sha256"`
	SourceExternalMasterVerificationSHA256 string                `json:"source_external_master_verification_sha256"`
	SourceExternalMasterRequirementsSHA256 string                `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256    string                `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                          string                `json:"destination_id"`
	ExternalMasters                        []ExternalMasterNode  `json:"external_masters"`
	TransitiveFrontier                     []FrontierRequirement `json:"transitive_frontier"`
	VerifiedExternalMasterCount            int                   `json:"verified_external_master_count"`
	ParsedExternalMasterBytes              int64                 `json:"parsed_external_master_bytes"`
	TotalMasterReferenceCount              int                   `json:"total_master_reference_count"`
	PlatformMasterReferenceCount           int                   `json:"platform_master_reference_count"`
	VerifiedExternalReferenceCount         int                   `json:"verified_external_reference_count"`
	UnresolvedTransitiveReferenceCount     int                   `json:"unresolved_transitive_reference_count"`
	TransitiveFrontierMasterCount          int                   `json:"transitive_frontier_master_count"`
	ExactVerifiedSourceCoverageRechecked   bool                  `json:"exact_verified_source_coverage_rechecked"`
	SourceFileIdentityRechecked            bool                  `json:"source_file_identity_rechecked"`
	TES4HeadersParsed                      bool                  `json:"tes4_headers_parsed"`
	MasterReferencesInventoried            bool                  `json:"master_references_inventoried"`
	DependencyNamesUnambiguous             bool                  `json:"dependency_names_unambiguous"`
	ExternalDependencyGraphAcyclic         bool                  `json:"external_dependency_graph_acyclic"`
	DependencyClosureComplete              bool                  `json:"dependency_closure_complete"`
	ExternalMasterDependencyFrontierSHA256 string                `json:"external_master_dependency_frontier_sha256"`
	ReadOnlyAudit                          bool                  `json:"read_only_audit"`
	FilesystemReadsMade                    bool                  `json:"filesystem_reads_made"`
	FilesystemWritesMade                   bool                  `json:"filesystem_writes_made"`
	ProviderCallsMade                      bool                  `json:"provider_calls_made"`
	NetworkCallsMade                       bool                  `json:"network_calls_made"`
	ExternalMasterResolutionAuthorized     bool                  `json:"external_master_resolution_authorized"`
	Installation                           bool                  `json:"installation_authorized"`
	FormalProfileWrite                     bool                  `json:"formal_profile_write_authorized"`
	ModActivation                          bool                  `json:"mod_activation_authorized"`
	LOOTApply                              bool                  `json:"loot_apply_authorized"`
	LoadOrderPlanning                      bool                  `json:"load_order_planning_authorized"`
	LoadOrderApply                         bool                  `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration           bool                  `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation               bool                  `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                bool                  `json:"production_scope_included"`
	DevelopmentOnly                        bool                  `json:"development_only"`
}

type ExternalMasterNode struct {
	MasterName      string          `json:"master_name"`
	CandidateID     string          `json:"candidate_id"`
	ArtifactKey     string          `json:"artifact_key"`
	RelativePath    string          `json:"relative_path"`
	SizeBytes       int64           `json:"size_bytes"`
	SHA256          string          `json:"sha256"`
	Dependencies    []DependencyRef `json:"dependencies"`
	DependencyCount int             `json:"dependency_count"`
}

type DependencyRef struct {
	Name               string `json:"name"`
	Class              string `json:"class"`
	ResolvedMasterName string `json:"resolved_master_name,omitempty"`
}

type FrontierRequirement struct {
	Name           string   `json:"name"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}

func Inspect(verificationBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(verificationBytes)) == 0 || strings.TrimSpace(options.StagingRoot) == "" || !filepath.IsAbs(options.StagingRoot) {
		return Document{}, ErrInvalidInput
	}
	if options.MaxExternalMasters <= 0 || options.MaxMasterBytes <= 0 || options.MaxTotalMasterBytes <= 0 || options.MaxTES4HeaderBytes <= 0 || options.MaxMastersPerPlugin <= 0 || options.MaxFrontierMasters <= 0 || options.MaxMasterReferences <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source externalmastersourceverify.Document
	if err := decodeStrict(verificationBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateVerification(source, options); err != nil {
		return Document{}, err
	}
	root, resolvedRoot, err := validateStagingRoot(options.StagingRoot)
	if err != nil {
		return Document{}, err
	}

	platformNames := make(map[string]string, len(source.PlatformRequirements))
	for _, req := range source.PlatformRequirements {
		key := strings.ToLower(req.Name)
		if previous, exists := platformNames[key]; exists && previous != req.Name {
			return Document{}, ErrDependencyAmbiguity
		}
		platformNames[key] = req.Name
	}
	externalNames := make(map[string]string, len(source.VerifiedExternalMasters))
	for _, verified := range source.VerifiedExternalMasters {
		key := strings.ToLower(verified.MasterName)
		if _, exists := platformNames[key]; exists {
			return Document{}, ErrDependencyAmbiguity
		}
		if previous, exists := externalNames[key]; exists && previous != verified.MasterName {
			return Document{}, ErrDependencyAmbiguity
		}
		externalNames[key] = verified.MasterName
	}

	nodes := make([]ExternalMasterNode, 0, len(source.VerifiedExternalMasters))
	frontierRefs := make(map[string]map[string]bool)
	frontierNames := make(map[string]string)
	var parsedBytes int64
	totalRefs := 0
	platformRefs := 0
	externalRefs := 0
	unresolvedRefs := 0

	for _, verified := range source.VerifiedExternalMasters {
		if verified.SizeBytes > options.MaxMasterBytes || verified.SizeBytes > options.MaxTotalMasterBytes-parsedBytes {
			return Document{}, ErrVerificationLimit
		}
		full := filepath.Join(root, filepath.FromSlash(path.Join(verified.ArtifactKey, verified.RelativePath)))
		digest, masters, err := inspectPlugin(root, resolvedRoot, full, verified.SizeBytes, options.MaxTES4HeaderBytes, options.MaxMastersPerPlugin)
		if err != nil || digest != verified.SHA256 {
			return Document{}, fmt.Errorf("%w: %s", ErrSourceIdentity, verified.MasterName)
		}
		deps := make([]DependencyRef, 0, len(masters))
		seenDep := make(map[string]bool, len(masters))
		for _, master := range masters {
			key := strings.ToLower(master)
			if seenDep[key] {
				return Document{}, fmt.Errorf("%w: duplicate master %s", ErrDependencyAmbiguity, master)
			}
			seenDep[key] = true
			if strings.EqualFold(master, verified.MasterName) {
				return Document{}, fmt.Errorf("%w: self master %s", ErrDependencyCycle, master)
			}
			ref := DependencyRef{Name: master}
			if canonical, ok := platformNames[key]; ok {
				ref.Class = DependencyPlatform
				ref.ResolvedMasterName = canonical
				platformRefs++
			} else if canonical, ok := externalNames[key]; ok {
				ref.Class = DependencyVerifiedExternal
				ref.ResolvedMasterName = canonical
				externalRefs++
			} else {
				ref.Class = DependencyUnresolved
				unresolvedRefs++
				if frontierRefs[key] == nil {
					frontierRefs[key] = make(map[string]bool)
					frontierNames[key] = master
				}
				frontierRefs[key][verified.MasterName] = true
			}
			deps = append(deps, ref)
		}
		sort.Slice(deps, func(i, j int) bool { return strings.ToLower(deps[i].Name) < strings.ToLower(deps[j].Name) })
		nodes = append(nodes, ExternalMasterNode{
			MasterName: verified.MasterName, CandidateID: verified.CandidateID, ArtifactKey: verified.ArtifactKey,
			RelativePath: verified.RelativePath, SizeBytes: verified.SizeBytes, SHA256: verified.SHA256,
			Dependencies: deps, DependencyCount: len(deps),
		})
		parsedBytes += verified.SizeBytes
		totalRefs += len(deps)
		if totalRefs > options.MaxMasterReferences {
			return Document{}, ErrVerificationLimit
		}
	}
	if len(nodes) != source.VerifiedExternalMasterCount || parsedBytes != source.VerifiedSourceBytes {
		return Document{}, ErrSourceIdentity
	}
	sort.Slice(nodes, func(i, j int) bool {
		return strings.ToLower(nodes[i].MasterName) < strings.ToLower(nodes[j].MasterName)
	})
	if err := requireAcyclic(nodes); err != nil {
		return Document{}, err
	}

	frontier := make([]FrontierRequirement, 0, len(frontierRefs))
	for key, refs := range frontierRefs {
		by := make([]string, 0, len(refs))
		for name := range refs {
			by = append(by, name)
		}
		sort.Slice(by, func(i, j int) bool { return strings.ToLower(by[i]) < strings.ToLower(by[j]) })
		frontier = append(frontier, FrontierRequirement{Name: frontierNames[key], ReferencedBy: by, ReferenceCount: len(by)})
	}
	if len(frontier) > options.MaxFrontierMasters {
		return Document{}, ErrVerificationLimit
	}
	sort.Slice(frontier, func(i, j int) bool { return strings.ToLower(frontier[i].Name) < strings.ToLower(frontier[j].Name) })

	sourceDocSHA := sha256Upper(verificationBytes)
	frontierSHA := dependencyFrontierSHA256(sourceDocSHA, source.ExternalMasterSourceVerificationSHA256, nodes, frontier)
	return Document{
		SchemaVersion: SchemaVersion, Provider: source.Provider, GameDomain: source.GameDomain,
		SourceVerificationDocumentSHA256: sourceDocSHA, SourceExternalMasterVerificationSHA256: source.ExternalMasterSourceVerificationSHA256,
		SourceExternalMasterRequirementsSHA256: source.SourceExternalMasterRequirementsSHA256, SourcePluginDependencySurfaceSHA256: source.SourcePluginDependencySurfaceSHA256,
		DestinationID: source.DestinationID, ExternalMasters: nodes, TransitiveFrontier: frontier,
		VerifiedExternalMasterCount: len(nodes), ParsedExternalMasterBytes: parsedBytes, TotalMasterReferenceCount: totalRefs,
		PlatformMasterReferenceCount: platformRefs, VerifiedExternalReferenceCount: externalRefs, UnresolvedTransitiveReferenceCount: unresolvedRefs,
		TransitiveFrontierMasterCount: len(frontier), ExactVerifiedSourceCoverageRechecked: true, SourceFileIdentityRechecked: true,
		TES4HeadersParsed: true, MasterReferencesInventoried: true, DependencyNamesUnambiguous: true, ExternalDependencyGraphAcyclic: true,
		DependencyClosureComplete: len(frontier) == 0, ExternalMasterDependencyFrontierSHA256: frontierSHA, ReadOnlyAudit: true,
		FilesystemReadsMade: true, FilesystemWritesMade: false, ProviderCallsMade: false, NetworkCallsMade: false,
		ExternalMasterResolutionAuthorized: false, Installation: false, FormalProfileWrite: false, ModActivation: false, LOOTApply: false,
		LoadOrderPlanning: false, LoadOrderApply: false, RuntimeSupervisorIntegration: false, CloudAutomaticInvocation: false,
		ProductionScopeIncluded: false, DevelopmentOnly: true,
	}, nil
}

func validateVerification(source externalmastersourceverify.Document, options Options) error {
	if source.SchemaVersion != externalmastersourceverify.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeVerification
	}
	if !validUpperHex64(source.SourceBindingDocumentSHA256) || !validUpperHex64(source.SourceExternalMasterSourceBindingSHA256) || !validUpperHex64(source.SourceExternalMasterRequirementsSHA256) || !validUpperHex64(source.SourcePluginDependencySurfaceSHA256) || !validUpperHex64(source.ExternalMasterSourceVerificationSHA256) {
		return ErrUnsafeVerification
	}
	if !source.ExactBoundSourceCoverageVerified || !source.StagedSourceBytesVerified || !source.SourcePathResolutionValidated || !source.SourceSymlinksAndSpecialFilesRejected || !source.DependencySetAdmissible || source.ExternalMasterResolutionAuthorized || !source.ReadOnlyVerification || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeVerification
	}
	if source.VerifiedExternalMasterCount != len(source.VerifiedExternalMasters) || source.ExpectedExternalMasterCount != len(source.VerifiedExternalMasters) || source.ExpectedPlatformMasterCount != len(source.PlatformRequirements) || source.VerifiedExternalMasterCount > options.MaxExternalMasters || source.VerifiedSourceBytes < 0 {
		return ErrUnsafeVerification
	}
	var bytesTotal int64
	var refs int
	seenNames := make(map[string]bool)
	seenSources := make(map[string]bool)
	lastName := ""
	for _, verified := range source.VerifiedExternalMasters {
		if !safeMasterName(verified.MasterName) || !safeCandidateID(verified.CandidateID) || !validUpperHex64(verified.ArtifactKey) || !windowsSafeRelative(verified.RelativePath) || verified.SizeBytes <= 0 || !validUpperHex64(verified.SHA256) || !verified.SourceBytesVerified || verified.ReferenceCount != len(verified.ReferencedBy) || verified.ReferenceCount <= 0 {
			return ErrUnsafeVerification
		}
		if !strings.EqualFold(path.Base(verified.RelativePath), verified.MasterName) {
			return ErrUnsafeVerification
		}
		nameKey := strings.ToLower(verified.MasterName)
		sourceKey := strings.ToLower(verified.ArtifactKey + "/" + verified.RelativePath)
		if seenNames[nameKey] || seenSources[sourceKey] || (lastName != "" && strings.ToLower(lastName) >= nameKey) {
			return ErrDependencyAmbiguity
		}
		seenNames[nameKey] = true
		seenSources[sourceKey] = true
		lastName = verified.MasterName
		if verified.SizeBytes > source.VerifiedSourceBytes-bytesTotal {
			return ErrUnsafeVerification
		}
		bytesTotal += verified.SizeBytes
		refs += verified.ReferenceCount
	}
	if bytesTotal != source.VerifiedSourceBytes || refs != source.ExternalMasterReferenceCount {
		return ErrUnsafeVerification
	}
	return nil
}

func validateStagingRoot(root string) (string, string, error) {
	clean := filepath.Clean(root)
	info, err := os.Lstat(clean)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", "", ErrSourcePathRedirect
	}
	resolved, err := filepath.EvalSymlinks(clean)
	if err != nil {
		return "", "", ErrSourcePathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", "", ErrSourcePathRedirect
	}
	return clean, resolved, nil
}

func inspectPlugin(root, resolvedRoot, full string, expectedSize, maxHeaderBytes int64, maxMasters int) (string, []string, error) {
	before, err := os.Lstat(full)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return "", nil, ErrSourceIdentity
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil || requireContained(resolvedRoot, resolved) != nil {
		return "", nil, ErrSourcePathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return "", nil, ErrSourcePathRedirect
	}
	if rel, err := filepath.Rel(root, full); err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", nil, ErrSourcePathRedirect
	}
	file, err := os.Open(full)
	if err != nil {
		return "", nil, ErrSourceIdentity
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(before, opened) || opened.Size() != expectedSize {
		return "", nil, ErrSourceIdentity
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return "", nil, ErrSourceIdentity
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return "", nil, ErrSourceIdentity
	}
	masters, err := parseTES4Masters(file, expectedSize, maxHeaderBytes, maxMasters)
	if err != nil {
		return "", nil, err
	}
	after, err := os.Lstat(full)
	if err != nil || !after.Mode().IsRegular() || after.Mode()&os.ModeSymlink != 0 || after.Size() != expectedSize || !os.SameFile(before, after) {
		return "", nil, ErrSourceIdentity
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), masters, nil
}

func parseTES4Masters(reader io.Reader, fileSize, maxHeaderBytes int64, maxMasters int) ([]string, error) {
	if fileSize < 24 || maxHeaderBytes < 24 {
		return nil, ErrPluginFormat
	}
	header := make([]byte, 24)
	if _, err := io.ReadFull(reader, header); err != nil || string(header[:4]) != "TES4" {
		return nil, ErrPluginFormat
	}
	payloadSize := int64(binary.LittleEndian.Uint32(header[4:8]))
	if payloadSize < 0 || payloadSize > fileSize-24 || payloadSize > maxHeaderBytes-24 {
		return nil, ErrPluginFormat
	}
	payload := make([]byte, payloadSize)
	if _, err := io.ReadFull(reader, payload); err != nil {
		return nil, ErrPluginFormat
	}
	masters := make([]string, 0)
	seen := make(map[string]bool)
	var extendedSize *uint32
	for offset := 0; offset < len(payload); {
		if len(payload)-offset < 6 {
			return nil, ErrPluginFormat
		}
		kind := string(payload[offset : offset+4])
		size16 := int(binary.LittleEndian.Uint16(payload[offset+4 : offset+6]))
		offset += 6
		if kind == "XXXX" {
			if size16 != 4 || len(payload)-offset < 4 || extendedSize != nil {
				return nil, ErrPluginFormat
			}
			value := binary.LittleEndian.Uint32(payload[offset : offset+4])
			extendedSize = &value
			offset += 4
			continue
		}
		size := size16
		if extendedSize != nil {
			if uint64(*extendedSize) > uint64(len(payload)-offset) {
				return nil, ErrPluginFormat
			}
			size = int(*extendedSize)
			extendedSize = nil
		}
		if size < 0 || size > len(payload)-offset {
			return nil, ErrPluginFormat
		}
		data := payload[offset : offset+size]
		offset += size
		if kind != "MAST" {
			continue
		}
		if len(data) < 2 || data[len(data)-1] != 0 || bytes.IndexByte(data[:len(data)-1], 0) >= 0 || !utf8.Valid(data[:len(data)-1]) {
			return nil, ErrPluginFormat
		}
		name := string(data[:len(data)-1])
		if !safeMasterName(name) {
			return nil, ErrPluginFormat
		}
		key := strings.ToLower(name)
		if seen[key] {
			return nil, ErrDependencyAmbiguity
		}
		seen[key] = true
		masters = append(masters, name)
		if len(masters) > maxMasters {
			return nil, ErrVerificationLimit
		}
	}
	if extendedSize != nil {
		return nil, ErrPluginFormat
	}
	return masters, nil
}

func requireAcyclic(nodes []ExternalMasterNode) error {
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
		for _, dep := range nodes[i].Dependencies {
			if dep.Class != DependencyVerifiedExternal {
				continue
			}
			j, ok := index[strings.ToLower(dep.ResolvedMasterName)]
			if !ok {
				return ErrDependencyAmbiguity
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

func dependencyFrontierSHA256(sourceDocSHA, sourceVerificationSHA string, nodes []ExternalMasterNode, frontier []FrontierRequirement) string {
	hash := sha256.New()
	writePart := func(value string) { _, _ = hash.Write([]byte(value)); _, _ = hash.Write([]byte{0}) }
	writePart(sourceDocSHA)
	writePart(sourceVerificationSHA)
	for _, node := range nodes {
		writePart(node.MasterName)
		writePart(node.CandidateID)
		writePart(node.ArtifactKey)
		writePart(node.RelativePath)
		writePart(fmt.Sprintf("%d", node.SizeBytes))
		writePart(node.SHA256)
		for _, dep := range node.Dependencies {
			writePart(dep.Name)
			writePart(dep.Class)
			writePart(dep.ResolvedMasterName)
		}
	}
	for _, req := range frontier {
		writePart(req.Name)
		for _, ref := range req.ReferencedBy {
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

func requireContained(root, candidate string) error {
	rel, err := filepath.Rel(root, candidate)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return ErrSourcePathRedirect
	}
	return nil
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
	if len(value) != len("modops-dev-")+32 || !strings.HasPrefix(value, "modops-dev-") {
		return false
	}
	for _, r := range value[len("modops-dev-"):] {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func safeCandidateID(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'A' && r <= 'Z') || (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || strings.ContainsRune("._-", r)) {
			return false
		}
	}
	return true
}

func safeMasterName(value string) bool {
	if value == "" || len(value) > 260 || strings.ContainsAny(value, "/\\:") || strings.TrimSpace(value) != value || strings.HasSuffix(value, ".") {
		return false
	}
	lower := strings.ToLower(value)
	return strings.HasSuffix(lower, ".esm") || strings.HasSuffix(lower, ".esp") || strings.HasSuffix(lower, ".esl")
}

func windowsSafeRelative(value string) bool {
	if value == "" || len(value) > 4096 || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." || strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
			return false
		}
	}
	return true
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

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}
