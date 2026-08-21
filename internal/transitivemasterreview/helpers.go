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
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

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
