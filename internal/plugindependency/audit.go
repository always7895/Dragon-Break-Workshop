package plugindependency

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

	"skyrimmodops/supervisor/internal/materializedaudit"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const SchemaVersion = "modops.event122-plugin-dependency-surface.v1"

var (
	ErrInvalidInput          = errors.New("invalid Event122 plugin dependency input")
	ErrUnsafeRuntimeAudit    = errors.New("unsafe Event121 runtime surface audit")
	ErrUnsafeDestination     = errors.New("unsafe materialized destination")
	ErrPluginIdentityDrift   = errors.New("materialized plugin identity drift")
	ErrPluginFormat          = errors.New("invalid Skyrim plugin TES4 header")
	ErrDependencyAmbiguity   = errors.New("ambiguous plugin dependency identity")
	ErrDependencyCycle       = errors.New("internal plugin dependency cycle")
	ErrVerificationLimit     = errors.New("plugin dependency verification limit exceeded")
)

type Options struct {
	DestinationRoot     string
	MaxPluginCount      int
	MaxPluginBytes      int64
	MaxTotalPluginBytes int64
	MaxTES4HeaderBytes  int64
	MaxMastersPerPlugin int
}

type Surface struct {
	SchemaVersion                         string             `json:"schema_version"`
	Provider                              string             `json:"provider"`
	GameDomain                            string             `json:"game_domain"`
	RuntimeSurfaceAuditDocumentSHA256     string             `json:"runtime_surface_audit_document_sha256"`
	SourceRuntimeSurfaceAuditSHA256       string             `json:"source_runtime_surface_audit_sha256"`
	DestinationID                         string             `json:"destination_id"`
	Plugins                               []PluginDependency `json:"plugins"`
	VerifiedPluginCount                   int                `json:"verified_plugin_count"`
	VerifiedPluginBytes                   int64              `json:"verified_plugin_bytes"`
	TotalMasterReferenceCount             int                `json:"total_master_reference_count"`
	InternalMasterReferenceCount          int                `json:"internal_master_reference_count"`
	ExternalMasterReferenceCount          int                `json:"external_master_reference_count"`
	ExactPluginCoverageRechecked          bool               `json:"exact_plugin_coverage_rechecked"`
	PluginFileIdentityRechecked           bool               `json:"plugin_file_identity_rechecked"`
	TES4HeadersParsed                     bool               `json:"tes4_headers_parsed"`
	MasterReferencesInventoried           bool               `json:"master_references_inventoried"`
	PluginBasenamesUnambiguous            bool               `json:"plugin_basenames_unambiguous"`
	InternalDependencyGraphAcyclic        bool               `json:"internal_dependency_graph_acyclic"`
	PluginDependencySurfaceSHA256         string             `json:"plugin_dependency_surface_sha256"`
	ReadOnlyAudit                         bool               `json:"read_only_audit"`
	FilesystemReadsMade                   bool               `json:"filesystem_reads_made"`
	FilesystemWritesMade                  bool               `json:"filesystem_writes_made"`
	ProviderCallsMade                     bool               `json:"provider_calls_made"`
	NetworkCallsMade                      bool               `json:"network_calls_made"`
	Installation                          bool               `json:"installation_authorized"`
	FormalProfileWrite                    bool               `json:"formal_profile_write_authorized"`
	ModActivation                         bool               `json:"mod_activation_authorized"`
	LOOTApply                             bool               `json:"loot_apply_authorized"`
	LoadOrderPlanning                     bool               `json:"load_order_planning_authorized"`
	LoadOrderApply                        bool               `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration          bool               `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation              bool               `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded               bool               `json:"production_scope_included"`
	DevelopmentOnly                       bool               `json:"development_only"`
}

type PluginDependency struct {
	TargetRelativePath string            `json:"target_relative_path"`
	PluginName         string            `json:"plugin_name"`
	SizeBytes          int64             `json:"size_bytes"`
	SHA256             string            `json:"sha256"`
	Masters            []MasterReference `json:"masters"`
	MasterCount        int               `json:"master_count"`
}

type MasterReference struct {
	Name                       string `json:"name"`
	Internal                   bool   `json:"internal"`
	ResolvedTargetRelativePath string `json:"resolved_target_relative_path,omitempty"`
}

type expectedPlugin struct {
	Audit materializedaudit.FileAudit
}

func Inspect(runtimeAuditBytes []byte, options Options) (Surface, error) {
	if len(bytes.TrimSpace(runtimeAuditBytes)) == 0 || strings.TrimSpace(options.DestinationRoot) == "" {
		return Surface{}, ErrInvalidInput
	}
	if options.MaxPluginCount <= 0 || options.MaxPluginBytes <= 0 || options.MaxTotalPluginBytes <= 0 || options.MaxTES4HeaderBytes <= 0 || options.MaxMastersPerPlugin <= 0 {
		return Surface{}, ErrVerificationLimit
	}

	var runtimeAudit materializedaudit.Audit
	if err := decodeStrict(runtimeAuditBytes, &runtimeAudit); err != nil {
		return Surface{}, err
	}
	expected, nameIndex, expectedBytes, err := validateRuntimeAudit(runtimeAudit, options)
	if err != nil {
		return Surface{}, err
	}
	root, resolvedRoot, err := validateDestinationRoot(options.DestinationRoot, runtimeAudit.DestinationID)
	if err != nil {
		return Surface{}, err
	}

	plugins := make([]PluginDependency, 0, len(expected))
	var verifiedBytes int64
	totalMasters := 0
	internalMasters := 0
	externalMasters := 0
	seen := make(map[string]bool, len(expected))

	paths := make([]string, 0, len(expected))
	for key := range expected {
		paths = append(paths, key)
	}
	sort.Strings(paths)
	for _, key := range paths {
		exp := expected[key]
		rel := exp.Audit.TargetRelativePath
		full := filepath.Join(root, filepath.FromSlash(rel))
		digest, masters, err := inspectPlugin(root, resolvedRoot, full, exp.Audit.SizeBytes, options.MaxTES4HeaderBytes, options.MaxMastersPerPlugin)
		if err != nil {
			return Surface{}, fmt.Errorf("%w: %s: %v", ErrPluginIdentityDrift, rel, err)
		}
		if digest != exp.Audit.SHA256 {
			return Surface{}, fmt.Errorf("%w: %s", ErrPluginIdentityDrift, rel)
		}
		pluginName := path.Base(rel)
		masterRefs := make([]MasterReference, 0, len(masters))
		for _, master := range masters {
			if strings.EqualFold(master, pluginName) {
				return Surface{}, fmt.Errorf("%w: self master %s", ErrDependencyCycle, pluginName)
			}
			resolved, internal := nameIndex[strings.ToLower(master)]
			ref := MasterReference{Name: master, Internal: internal}
			if internal {
				ref.ResolvedTargetRelativePath = resolved
				internalMasters++
			} else {
				externalMasters++
			}
			masterRefs = append(masterRefs, ref)
		}
		plugins = append(plugins, PluginDependency{
			TargetRelativePath: rel,
			PluginName:         pluginName,
			SizeBytes:          exp.Audit.SizeBytes,
			SHA256:             exp.Audit.SHA256,
			Masters:            masterRefs,
			MasterCount:        len(masterRefs),
		})
		seen[key] = true
		verifiedBytes += exp.Audit.SizeBytes
		totalMasters += len(masterRefs)
	}
	if len(seen) != len(expected) || verifiedBytes != expectedBytes {
		return Surface{}, ErrPluginIdentityDrift
	}
	if err := requireAcyclic(plugins); err != nil {
		return Surface{}, err
	}

	runtimeAuditDocSHA := sha256Upper(runtimeAuditBytes)
	surfaceSHA := dependencySurfaceSHA256(runtimeAuditDocSHA, runtimeAudit.RuntimeSurfaceAuditSHA256, runtimeAudit.DestinationID, plugins)
	return Surface{
		SchemaVersion:                     SchemaVersion,
		Provider:                          runtimeAudit.Provider,
		GameDomain:                        runtimeAudit.GameDomain,
		RuntimeSurfaceAuditDocumentSHA256: runtimeAuditDocSHA,
		SourceRuntimeSurfaceAuditSHA256:   runtimeAudit.RuntimeSurfaceAuditSHA256,
		DestinationID:                     runtimeAudit.DestinationID,
		Plugins:                           plugins,
		VerifiedPluginCount:               len(plugins),
		VerifiedPluginBytes:               verifiedBytes,
		TotalMasterReferenceCount:         totalMasters,
		InternalMasterReferenceCount:      internalMasters,
		ExternalMasterReferenceCount:      externalMasters,
		ExactPluginCoverageRechecked:      true,
		PluginFileIdentityRechecked:       true,
		TES4HeadersParsed:                 true,
		MasterReferencesInventoried:       true,
		PluginBasenamesUnambiguous:        true,
		InternalDependencyGraphAcyclic:    true,
		PluginDependencySurfaceSHA256:     surfaceSHA,
		ReadOnlyAudit:                     true,
		FilesystemReadsMade:               true,
		FilesystemWritesMade:              false,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderPlanning:                 false,
		LoadOrderApply:                    false,
		RuntimeSupervisorIntegration:      false,
		CloudAutomaticInvocation:          false,
		ProductionScopeIncluded:           false,
		DevelopmentOnly:                   true,
	}, nil
}

func validateRuntimeAudit(source materializedaudit.Audit, options Options) (map[string]expectedPlugin, map[string]string, int64, error) {
	if source.SchemaVersion != materializedaudit.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) || !validUpperHex64(source.RuntimeSurfaceAuditSHA256) {
		return nil, nil, 0, ErrUnsafeRuntimeAudit
	}
	if !source.AllTargetCategoriesConcordant || !source.ExecutableSurfaceReviewed || !source.ExactDestinationCoverageRechecked || !source.FileIdentityRechecked || !source.TargetPathSemanticsChecked || !source.PEMagicChecked || !source.ExecutableExtensionConsistencyChecked || !source.ReadOnlyAudit || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return nil, nil, 0, ErrUnsafeRuntimeAudit
	}
	if source.VerifiedFileCount != len(source.Files) || source.VerifiedFileCount < 0 || source.VerifiedBytes < 0 || source.NativePEFileCount < 0 {
		return nil, nil, 0, ErrUnsafeRuntimeAudit
	}

	expected := make(map[string]expectedPlugin)
	nameIndex := make(map[string]string)
	var allBytes int64
	nativeCount := 0
	var pluginBytes int64
	for _, file := range source.Files {
		if !windowsSafeRelative(file.TargetRelativePath) || file.SizeBytes < 0 || !validUpperHex64(file.SHA256) || !file.CategoryConcordant || file.SourceCategory != file.ObservedCategory {
			return nil, nil, 0, ErrUnsafeRuntimeAudit
		}
		if file.SourceCategory == stagedcontent.CategoryNativePE {
			if file.SourceHandlingClass != payloadadmission.HandlingNativePEReviewed || !file.NativePEReviewInherited {
				return nil, nil, 0, ErrUnsafeRuntimeAudit
			}
			nativeCount++
		} else if file.SourceHandlingClass != payloadadmission.HandlingStaticData || file.NativePEReviewInherited {
			return nil, nil, 0, ErrUnsafeRuntimeAudit
		}
		if file.SizeBytes > source.VerifiedBytes-allBytes {
			return nil, nil, 0, ErrUnsafeRuntimeAudit
		}
		allBytes += file.SizeBytes
		if file.SourceCategory != stagedcontent.CategoryGamePlugin {
			continue
		}
		if file.SizeBytes > options.MaxPluginBytes || file.SizeBytes > options.MaxTotalPluginBytes-pluginBytes {
			return nil, nil, 0, ErrVerificationLimit
		}
		key := strings.ToLower(file.TargetRelativePath)
		if _, exists := expected[key]; exists {
			return nil, nil, 0, ErrDependencyAmbiguity
		}
		nameKey := strings.ToLower(path.Base(file.TargetRelativePath))
		if previous, exists := nameIndex[nameKey]; exists && previous != file.TargetRelativePath {
			return nil, nil, 0, ErrDependencyAmbiguity
		}
		nameIndex[nameKey] = file.TargetRelativePath
		expected[key] = expectedPlugin{Audit: file}
		pluginBytes += file.SizeBytes
	}
	if allBytes != source.VerifiedBytes || nativeCount != source.NativePEFileCount {
		return nil, nil, 0, ErrUnsafeRuntimeAudit
	}
	if len(expected) > options.MaxPluginCount {
		return nil, nil, 0, ErrVerificationLimit
	}
	return expected, nameIndex, pluginBytes, nil
}

func inspectPlugin(root, resolvedRoot, full string, expectedSize, maxHeaderBytes int64, maxMasters int) (string, []string, error) {
	before, err := os.Lstat(full)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return "", nil, ErrPluginIdentityDrift
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil || requireContained(resolvedRoot, resolved) != nil {
		return "", nil, ErrUnsafeDestination
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return "", nil, ErrUnsafeDestination
	}
	if rel, err := filepath.Rel(root, full); err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", nil, ErrUnsafeDestination
	}

	file, err := os.Open(full)
	if err != nil {
		return "", nil, ErrPluginIdentityDrift
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(before, opened) || opened.Size() != expectedSize {
		return "", nil, ErrPluginIdentityDrift
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return "", nil, ErrPluginIdentityDrift
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return "", nil, ErrPluginIdentityDrift
	}
	masters, err := parseTES4Masters(file, expectedSize, maxHeaderBytes, maxMasters)
	if err != nil {
		return "", nil, err
	}
	after, err := os.Lstat(full)
	if err != nil || !after.Mode().IsRegular() || after.Mode()&os.ModeSymlink != 0 || after.Size() != expectedSize || !os.SameFile(before, after) {
		return "", nil, ErrPluginIdentityDrift
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), masters, nil
}

func parseTES4Masters(reader io.Reader, fileSize, maxHeaderBytes int64, maxMasters int) ([]string, error) {
	if fileSize < 24 {
		return nil, ErrPluginFormat
	}
	header := make([]byte, 24)
	if _, err := io.ReadFull(reader, header); err != nil || string(header[:4]) != "TES4" {
		return nil, ErrPluginFormat
	}
	dataSize := int64(binary.LittleEndian.Uint32(header[4:8]))
	if dataSize <= 0 || dataSize > maxHeaderBytes || dataSize > fileSize-24 {
		return nil, ErrPluginFormat
	}
	payload := make([]byte, int(dataSize))
	if _, err := io.ReadFull(reader, payload); err != nil {
		return nil, ErrPluginFormat
	}
	masters := make([]string, 0)
	seen := make(map[string]bool)
	offset := 0
	hedrSeen := false
	for offset < len(payload) {
		if len(payload)-offset < 6 {
			return nil, ErrPluginFormat
		}
		typeName := string(payload[offset : offset+4])
		size := uint32(binary.LittleEndian.Uint16(payload[offset+4 : offset+6]))
		offset += 6
		if typeName == "XXXX" {
			if size != 4 || len(payload)-offset < 4 {
				return nil, ErrPluginFormat
			}
			size = binary.LittleEndian.Uint32(payload[offset : offset+4])
			offset += 4
			if len(payload)-offset < 6 {
				return nil, ErrPluginFormat
			}
			typeName = string(payload[offset : offset+4])
			offset += 6
		}
		if uint64(size) > uint64(len(payload)-offset) {
			return nil, ErrPluginFormat
		}
		data := payload[offset : offset+int(size)]
		offset += int(size)
		switch typeName {
		case "HEDR":
			if hedrSeen || len(data) != 12 || len(masters) != 0 {
				return nil, ErrPluginFormat
			}
			hedrSeen = true
		case "MAST":
			if !hedrSeen || len(data) < 2 || len(data) > 260 || data[len(data)-1] != 0 || bytes.IndexByte(data[:len(data)-1], 0) >= 0 {
				return nil, ErrPluginFormat
			}
			nameBytes := data[:len(data)-1]
			if !utf8.Valid(nameBytes) {
				return nil, ErrPluginFormat
			}
			name := string(nameBytes)
			if !windowsSafePluginName(name) {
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
	}
	if !hedrSeen {
		return nil, ErrPluginFormat
	}
	return masters, nil
}

func requireAcyclic(plugins []PluginDependency) error {
	byPath := make(map[string]PluginDependency, len(plugins))
	for _, plugin := range plugins {
		byPath[strings.ToLower(plugin.TargetRelativePath)] = plugin
	}
	state := make(map[string]uint8, len(plugins))
	var visit func(string) error
	visit = func(key string) error {
		switch state[key] {
		case 1:
			return ErrDependencyCycle
		case 2:
			return nil
		}
		state[key] = 1
		plugin, ok := byPath[key]
		if ok {
			for _, master := range plugin.Masters {
				if !master.Internal {
					continue
				}
				if err := visit(strings.ToLower(master.ResolvedTargetRelativePath)); err != nil {
					return err
				}
			}
		}
		state[key] = 2
		return nil
	}
	for key := range byPath {
		if err := visit(key); err != nil {
			return err
		}
	}
	return nil
}

func validateDestinationRoot(value, destinationID string) (string, string, error) {
	if !filepath.IsAbs(value) || hasDotPathSegment(value) || explicitWindowsNamespaceUnsafe(value) || filepath.Base(filepath.Clean(value)) != destinationID {
		return "", "", ErrUnsafeDestination
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", "", ErrUnsafeDestination
	}
	root = filepath.Clean(root)
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", "", ErrUnsafeDestination
	}
	if err := requireNoSymlinkAncestors(root); err != nil {
		return "", "", err
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", "", ErrUnsafeDestination
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", "", ErrUnsafeDestination
	}
	return root, filepath.Clean(resolved), nil
}

func requireNoSymlinkAncestors(value string) error {
	current := filepath.Clean(value)
	for {
		info, err := os.Lstat(current)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return ErrUnsafeDestination
		}
		next := filepath.Dir(current)
		if next == current {
			return nil
		}
		current = next
	}
}

func requireContained(root, value string) error {
	rel, err := filepath.Rel(root, value)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return ErrUnsafeDestination
	}
	return nil
}

func dependencySurfaceSHA256(auditDocSHA, sourceAuditSHA, destinationID string, plugins []PluginDependency) string {
	hash := sha256.New()
	writeHashField(hash, auditDocSHA)
	writeHashField(hash, sourceAuditSHA)
	writeHashField(hash, destinationID)
	for _, plugin := range plugins {
		writeHashField(hash, plugin.TargetRelativePath)
		writeHashField(hash, plugin.PluginName)
		writeHashField(hash, fmt.Sprintf("%d", plugin.SizeBytes))
		writeHashField(hash, plugin.SHA256)
		for _, master := range plugin.Masters {
			writeHashField(hash, master.Name)
			if master.Internal {
				writeHashField(hash, "internal")
				writeHashField(hash, master.ResolvedTargetRelativePath)
			} else {
				writeHashField(hash, "external")
			}
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, value)
	_, _ = writer.Write([]byte{0})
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

func validDestinationID(value string) bool {
	const prefix = "modops-dev-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+32 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func windowsSafePluginName(value string) bool {
	if value == "" || !utf8.ValidString(value) || strings.ContainsAny(value, `/\\:`) || strings.TrimRight(value, ". ") != value || windowsReservedSegment(value) {
		return false
	}
	for _, r := range value {
		if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
			return false
		}
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}

func windowsSafeRelative(value string) bool {
	if !safeSlashRelative(value) || !utf8.ValidString(value) || len(value) > 4096 {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if segment == "" || strings.TrimRight(segment, ". ") != segment || windowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
				return false
			}
		}
	}
	return true
}

func windowsReservedSegment(segment string) bool {
	base := strings.ToUpper(segment)
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	switch base {
	case "CON", "PRN", "AUX", "NUL":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
}

func safeSlashRelative(value string) bool {
	if value == "" || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." {
			return false
		}
	}
	return true
}

func safeGameDomain(value string) bool {
	if value == "" {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

func hasDotPathSegment(value string) bool {
	normalized := strings.ReplaceAll(value, "\\", "/")
	for _, segment := range strings.Split(normalized, "/") {
		if segment == "." || segment == ".." {
			return true
		}
	}
	return false
}

func explicitWindowsNamespaceUnsafe(value string) bool {
	lower := strings.ToLower(strings.ReplaceAll(value, "/", "\\"))
	return strings.HasPrefix(lower, `\\?\\`) || strings.HasPrefix(lower, `\\.\\`) || strings.HasPrefix(lower, `\\??\\`)
}
