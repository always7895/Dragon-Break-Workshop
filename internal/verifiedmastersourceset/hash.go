package verifiedmastersourceset

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func externalVerificationSHA256(source externalmastersourceverify.Document) string {
	hash := sha256.New()
	writeHashField(hash, source.SourceBindingDocumentSHA256)
	writeHashField(hash, source.SourceExternalMasterSourceBindingSHA256)
	writeHashField(hash, source.DestinationID)
	writeHashField(hash, "platform")
	for _, item := range source.PlatformRequirements {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "verified_external")
	for _, item := range source.VerifiedExternalMasters {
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

func transitiveVerificationSHA256(source transitivemastersourceverify.Document) string {
	hash := sha256.New()
	writeHashField(hash, source.SourceBindingDocumentSHA256)
	writeHashField(hash, source.SourceTransitiveMasterSourceBindingSHA256)
	writeHashField(hash, source.DestinationID)
	writeHashField(hash, "platform")
	for _, item := range source.PlatformRequirements {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "verified_external")
	for _, item := range source.VerifiedExternalMasters {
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

func dependencyFrontierSHA256(sourceDocSHA, sourceVerificationSHA string, nodes []externalmasterdependencyfrontier.ExternalMasterNode, frontier []externalmasterdependencyfrontier.FrontierRequirement) string {
	hash := sha256.New()
	writeHashField(hash, sourceDocSHA)
	writeHashField(hash, sourceVerificationSHA)
	for _, node := range nodes {
		writeHashField(hash, node.MasterName)
		writeHashField(hash, node.CandidateID)
		writeHashField(hash, node.ArtifactKey)
		writeHashField(hash, node.RelativePath)
		writeHashField(hash, decimalInt64(node.SizeBytes))
		writeHashField(hash, node.SHA256)
		for _, dep := range node.Dependencies {
			writeHashField(hash, dep.Name)
			writeHashField(hash, dep.Class)
			writeHashField(hash, dep.ResolvedMasterName)
		}
	}
	for _, req := range frontier {
		writeHashField(hash, req.Name)
		for _, ref := range req.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sourceSetSHA256(externalDocSHA, frontierDocSHA, transitiveDocSHA, externalVerificationSHA, frontierSHA, transitiveVerificationSHA, destinationID string, platform []MasterRequirement, verified []VerifiedMaster) string {
	hash := sha256.New()
	for _, value := range []string{externalDocSHA, frontierDocSHA, transitiveDocSHA, externalVerificationSHA, frontierSHA, transitiveVerificationSHA, destinationID} {
		writeHashField(hash, value)
	}
	writeHashField(hash, "platform")
	for _, item := range platform {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "verified_masters")
	for _, item := range verified {
		writeHashField(hash, item.MasterName)
		writeHashField(hash, item.SourceClass)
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

func writeHashField(hash io.Writer, value string) {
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
