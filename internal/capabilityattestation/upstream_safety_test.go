package capabilityattestation

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestRejectsEvent134FilesystemReadAuthorizationDrift(t *testing.T) {
	indexRaw := fixtureEvent134(t)
	var index Event134IndexDocument
	if err := json.Unmarshal(indexRaw, &index); err != nil {
		t.Fatal(err)
	}
	index.Safety.FilesystemReadAuthorized = true
	index.IndexSHA256 = ""
	index.IndexSHA256, _ = canonicalSHA(index)
	tampered, _ := json.Marshal(index)

	_, err := BuildFromRaw(tampered, []byte(`{}`))
	if err == nil || !strings.Contains(err.Error(), "filesystem-read authorization") {
		t.Fatalf("expected inherited filesystem-read safety rejection, got %v", err)
	}
}
