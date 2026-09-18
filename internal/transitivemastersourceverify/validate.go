package transitivemastersourceverify

import (
	"path"
	"strings"
	"unicode"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
	"skyrimmodops/supervisor/internal/transitivemastersourcebinding"
)

func validateBinding(source transitivemastersourcebinding.Document, options Options) error {
	if source.SchemaVersion != transitivemastersourcebinding.SchemaVersion || source.Provider != providerNexusMods || !validGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeBinding
	}
	for _, value := range []string{source.SourceRequirementsDocumentSHA256, source.SourceTransitiveMasterRequirementsSHA256, source.SourceTransitiveMasterDispositionSHA256, source.SourceExternalMasterDependencyFrontierSHA256, source.SourceExternalMasterRequirementsSHA256, source.SourcePluginDependencySurfaceSHA256, source.ReviewDocumentSHA256, source.TransitiveMasterSourceBindingSHA256} {
		if !validUpperHex64(value) {
			return ErrUnsafeBinding
		}
	}
	if !source.ExactExternalRequirementCoverageReviewed || !source.SourceIdentityBindingsComplete || source.RawReviewRationaleSerialized || source.StagedSourceBytesVerified || !source.DependencySetAdmissible || source.ExternalMasterResolutionAuthorized || !source.ReadOnlyReview {
		return ErrUnsafeBinding
	}
	if source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeBinding
	}
	if source.DistinctTransitiveMasterCount < 0 || source.ExpectedPlatformMasterCount < 0 || source.ExpectedExternalMasterCount < 0 || source.UpstreamBlockedDependencyCount != 0 || source.BoundExternalMasterCount < 0 || source.ReviewBlockedExternalMasterCount != 0 || source.TransitiveMasterReferenceCount < 0 || source.BoundSourceBytes < 0 {
		return ErrUnsafeBinding
	}
	if source.DistinctTransitiveMasterCount > options.MaxTransitiveMasters || source.TransitiveMasterReferenceCount > options.MaxMasterReferences {
		return ErrVerificationLimit
	}
	if source.ExpectedPlatformMasterCount+source.ExpectedExternalMasterCount != source.DistinctTransitiveMasterCount || len(source.PlatformRequirements) != source.ExpectedPlatformMasterCount || len(source.ExternalBindings) != source.ExpectedExternalMasterCount || len(source.UpstreamBlockedRequirements) != 0 || source.BoundExternalMasterCount != source.ExpectedExternalMasterCount {
		return ErrSourceIdentity
	}
	seenMasters := make(map[string]struct{}, source.DistinctTransitiveMasterCount)
	references := 0
	last := ""
	for index, requirement := range source.PlatformRequirements {
		if err := validateRequirement(requirement); err != nil {
			return err
		}
		key := strings.ToLower(requirement.Name)
		if index > 0 && key <= last {
			return ErrSourceIdentity
		}
		last = key
		if _, exists := seenMasters[key]; exists {
			return ErrSourceIdentity
		}
		seenMasters[key] = struct{}{}
		if requirement.ReferenceCount > options.MaxMasterReferences-references {
			return ErrVerificationLimit
		}
		references += requirement.ReferenceCount
	}
	seenSources := make(map[string]struct{}, source.ExpectedExternalMasterCount)
	last = ""
	var boundBytes int64
	for index, binding := range source.ExternalBindings {
		if err := validateSourceBinding(binding, options.MaxSourceBytes); err != nil {
			return err
		}
		masterKey := strings.ToLower(binding.MasterName)
		if index > 0 && masterKey <= last {
			return ErrSourceIdentity
		}
		last = masterKey
		if _, exists := seenMasters[masterKey]; exists {
			return ErrSourceIdentity
		}
		seenMasters[masterKey] = struct{}{}
		sourceKey := strings.ToUpper(binding.ArtifactKey) + "\x00" + strings.ToLower(binding.RelativePath)
		if _, exists := seenSources[sourceKey]; exists {
			return ErrSourceIdentity
		}
		seenSources[sourceKey] = struct{}{}
		if binding.ReferenceCount > options.MaxMasterReferences-references || binding.SizeBytes > options.MaxTotalVerifiedBytes-boundBytes {
			return ErrVerificationLimit
		}
		references += binding.ReferenceCount
		boundBytes += binding.SizeBytes
	}
	if len(seenMasters) != source.DistinctTransitiveMasterCount || references != source.TransitiveMasterReferenceCount || boundBytes != source.BoundSourceBytes {
		return ErrSourceIdentity
	}
	expectedBindingSHA := sourceBindingSHA256(source.SourceRequirementsDocumentSHA256, source.SourceTransitiveMasterRequirementsSHA256, source.ReviewDocumentSHA256, source.DestinationID, source.PlatformRequirements, source.ExternalBindings, source.UpstreamBlockedRequirements)
	if expectedBindingSHA != source.TransitiveMasterSourceBindingSHA256 {
		return ErrBindingHash
	}
	return nil
}

func validateRequirement(requirement transitivemasterrequirements.MasterRequirement) error {
	if !windowsSafePluginName(requirement.Name) || requirement.ReferenceCount <= 0 || len(requirement.ReferencedBy) != requirement.ReferenceCount {
		return ErrUnsafeBinding
	}
	return validateReferences(requirement.ReferencedBy)
}

func validateSourceBinding(binding transitivemastersourcebinding.SourceBinding, maxSourceBytes int64) error {
	if !windowsSafePluginName(binding.MasterName) || binding.Decision != transitivemastersourcebinding.DecisionBindStagedSource || !binding.SourceBound || !validCandidateID(binding.CandidateID) || !validUpperHex64(binding.ArtifactKey) || !windowsSafeRelative(binding.RelativePath) || binding.SizeBytes <= 0 || binding.SizeBytes > maxSourceBytes || !validUpperHex64(binding.SHA256) {
		return ErrUnsafeBinding
	}
	if !strings.EqualFold(path.Base(binding.RelativePath), binding.MasterName) || binding.ReferenceCount <= 0 || len(binding.ReferencedBy) != binding.ReferenceCount {
		return ErrSourceIdentity
	}
	return validateReferences(binding.ReferencedBy)
}

func validateReferences(references []string) error {
	last := ""
	seen := make(map[string]struct{}, len(references))
	for index, ref := range references {
		if !windowsSafePluginName(ref) {
			return ErrUnsafeBinding
		}
		key := strings.ToLower(ref)
		if index > 0 && key <= last {
			return ErrSourceIdentity
		}
		last = key
		if _, exists := seen[key]; exists {
			return ErrSourceIdentity
		}
		seen[key] = struct{}{}
	}
	return nil
}

func validCandidateID(value string) bool {
	if len(value) == 0 || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == '-') {
			return false
		}
	}
	return true
}

func validGameDomain(value string) bool {
	if value == "" || len(value) > 128 || strings.HasPrefix(value, "-") || strings.HasSuffix(value, "-") {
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
	if len(value) != len(prefix)+32 || !strings.HasPrefix(value, prefix) {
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
	if len(value) > 255 || !windowsSafeSegment(value) {
		return false
	}
	switch strings.ToLower(path.Ext(value)) {
	case ".esm", ".esp", ".esl":
		return true
	default:
		return false
	}
}

func windowsSafeRelative(value string) bool {
	if value == "" || len(value) > 1024 || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if !windowsSafeSegment(segment) {
			return false
		}
	}
	return true
}

func windowsSafeSegment(value string) bool {
	if value == "" || len(value) > 255 || value == "." || value == ".." || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") || !utf8.ValidString(value) {
		return false
	}
	for _, r := range value {
		if r < 32 || unicode.IsControl(r) || strings.ContainsRune(`<>:"/\\|?*`, r) {
			return false
		}
	}
	base := strings.ToUpper(value)
	if i := strings.IndexByte(base, '.'); i >= 0 {
		base = base[:i]
	}
	base = strings.TrimRight(base, " ")
	switch base {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9", "COM¹", "COM²", "COM³", "LPT¹", "LPT²", "LPT³":
		return false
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
