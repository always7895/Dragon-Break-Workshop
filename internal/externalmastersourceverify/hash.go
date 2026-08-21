package externalmastersourceverify

import (
	"crypto/sha256"
	"encoding/hex"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourcebinding"
)

func sourceBindingSHA256(source externalmastersourcebinding.Document) string {
	hash := sha256.New()
	writeHashField(hash, source.SourceRequirementsDocumentSHA256)
	writeHashField(hash, source.SourceExternalMasterRequirementsSHA256)
	writeHashField(hash, source.ReviewDocumentSHA256)
	writeHashField(hash, source.DestinationID)
	writeHashField(hash, "platform")
	for _, item := range source.PlatformRequirements {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "external_bindings")
	for _, item := range source.ExternalBindings {
		writeHashField(hash, item.MasterName)
		writeHashField(hash, item.Decision)
		writeHashField(hash, item.CandidateID)
		writeHashField(hash, item.ArtifactKey)
		writeHashField(hash, item.RelativePath)
		writeHashField(hash, decimalInt64(item.SizeBytes))
		writeHashField(hash, item.SHA256)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "upstream_blocked")
	for _, item := range source.UpstreamBlockedRequirements {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sourceVerificationSHA256(sourceDocumentSHA, sourceBindingSHA, destinationID string, platform []externalmasterrequirements.MasterRequirement, verified []VerifiedSource) string {
	hash := sha256.New()
	writeHashField(hash, sourceDocumentSHA)
	writeHashField(hash, sourceBindingSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, "platform")
	for _, item := range platform {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "verified_external")
	for _, item := range verified {
		writeHashField(hash, item.MasterName)
		writeHashField(hash, item.CandidateID)
		writeHashField(hash, item.ArtifactKey)
		writeHashField(hash, item.RelativePath)
		writeHashField(hash, decimalInt64(item.SizeBytes))
		writeHashField(hash, item.SHA256)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func writeHashField(hash interface{ Write([]byte) (int, error) }, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
}

func decimalInt64(value int64) string {
	if value == 0 {
		return "0"
	}
	var digits [20]byte
	index := len(digits)
	for value > 0 {
		index--
		digits[index] = byte('0' + value%10)
		value /= 10
	}
	return string(digits[index:])
}
