package externalmasterreview

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"strings"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func dependencySurfaceSHA256(auditDocSHA, sourceAuditSHA, destinationID string, plugins []plugindependency.PluginDependency) string {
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

func dispositionSHA256(surfaceDocumentSHA, surfaceSHA, destinationID, reviewDocumentSHA string, items []MasterDisposition) string {
	hash := sha256.New()
	writeHashField(hash, surfaceDocumentSHA)
	writeHashField(hash, surfaceSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, reviewDocumentSHA)
	for _, item := range items {
		writeHashField(hash, item.Name)
		writeHashField(hash, item.Disposition)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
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
