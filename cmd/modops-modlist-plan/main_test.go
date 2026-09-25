package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

func planInputFixture(t *testing.T) (hardware, catalog, request []byte) {
	t.Helper()
	const gib = uint64(1024 * 1024 * 1024)
	// Synthetic metadata only. DeriveEnvelope does arithmetic, not probing.
	profile := hardwareprofile.Profile{
		SchemaVersion: hardwareprofile.SchemaVersion, Complete: true,
		Collector: hardwareprofile.CollectorInfo{Platform: "windows", ReadOnly: true},
		OS:        hardwareprofile.OSInfo{Version: "10.0", BuildNumber: "26100"},
		CPU:       hardwareprofile.CPUInfo{Name: "Synthetic CPU", PhysicalCores: 4, LogicalProcessors: 8},
		RAM:       hardwareprofile.RAMInfo{TotalBytes: 32 * gib},
		GPUs:      []hardwareprofile.GPUInfo{{Name: "Synthetic GPU", VRAMBytes: 8 * gib, VRAMConfidence: "HIGH"}},
		Displays:  []hardwareprofile.DisplayInfo{{Width: 1920, Height: 1080, PixelCount: 1920 * 1080}},
		Volumes:   []hardwareprofile.VolumeInfo{{DeviceID: "SYNTHETIC", FreeBytes: 128 * gib}},
	}
	profile.Envelope = hardwareprofile.DeriveEnvelope(profile)
	var err error
	hardware, err = json.Marshal(profile)
	if err != nil {
		t.Fatal(err)
	}
	catalog, err = os.ReadFile(filepath.Join("..", "..", "examples", "community-mod-catalog.json"))
	if err != nil {
		t.Fatal(err)
	}
	request, err = json.Marshal(modlistplanner.Request{
		SchemaVersion: modlistplanner.RequestSchemaVersion, Mode: modlistplanner.ModeUserScale,
		TargetEnabledMods: 3, FullPluginBudget: 254, LightPluginBudget: 4096,
	})
	if err != nil {
		t.Fatal(err)
	}
	return
}

func replaceInput(t *testing.T, raw []byte, old, replacement string) []byte {
	t.Helper()
	if !bytes.Contains(raw, []byte(old)) {
		t.Fatalf("fixture does not contain %q", old)
	}
	return bytes.Replace(raw, []byte(old), []byte(replacement), 1)
}

func TestRejectAmbiguousInputs(t *testing.T) {
	cases := []struct {
		name, label, old, replacement string
		input                         int
	}{
		{"hardware-duplicate", "hardware profile", `"read_only":true`, `"read_only":false,"read_only":true`, 0},
		{"request-duplicate", "plan request", `"target_enabled_mods":3`, `"target_enabled_mods":1,"target_enabled_mods":3`, 2},
		{"catalog-duplicate", "candidate catalog", `"id": "forum:synthetic-core"`, `"id":"other","id": "forum:synthetic-core"`, 1},
		{"catalog-ascii-alias", "candidate catalog", `"id": "forum:synthetic-core"`, `"ID":"other","id": "forum:synthetic-core"`, 1},
		{"catalog-folded-escape", "candidate catalog", `"install_bytes": 4096`, `"in\u017ftall_bytes":1,"install_bytes":4096`, 1},
		{"catalog-invalid-utf8", "candidate catalog", "Synthetic community forum core", "Synthetic\xff community forum core", 1},
		{"catalog-replacement", "candidate catalog", "Synthetic community forum core", `Synthetic\ufffd community forum core`, 1},
		{"catalog-lone-surrogate", "candidate catalog", "Synthetic community forum core", `Synthetic\ud800 community forum core`, 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			h, c, r := planInputFixture(t)
			if _, err := buildProposal(h, c, r); err != nil {
				t.Fatalf("valid baseline failed: %v", err)
			}
			inputs := [][]byte{h, c, r}
			inputs[tc.input] = replaceInput(t, inputs[tc.input], tc.old, tc.replacement)
			proposal, err := buildProposal(inputs[0], inputs[1], inputs[2])
			if err == nil {
				t.Fatal("ambiguous or lossy JSON admitted")
			}
			if !strings.HasPrefix(err.Error(), tc.label+": ") || !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
				t.Fatalf("error label or empty failure result changed: %v, %+v", err, proposal)
			}
		})
	}
}

func TestValidCommunityProposalBindsExactInputBytes(t *testing.T) {
	h, c, r := planInputFixture(t)
	before := [][]byte{bytes.Clone(h), bytes.Clone(c), bytes.Clone(r)}
	proposal, err := buildProposal(h, c, r)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.EnabledModCount != 3 || !proposal.ProposalOnly || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutoInvocation {
		t.Fatalf("valid proposal shape or safety changed: %+v", proposal)
	}
	hash := func(raw []byte) string { sum := sha256.Sum256(raw); return strings.ToUpper(hex.EncodeToString(sum[:])) }
	if proposal.HardwareProfileSHA != hash(h) || proposal.CatalogSHA != hash(c) || proposal.RequestSHA != hash(r) {
		t.Fatal("proposal did not bind exact input bytes")
	}
	padded := append([]byte(" \n"), c...)
	again, err := buildProposal(h, padded, r)
	if err != nil {
		t.Fatal(err)
	}
	if again.CatalogSHA != hash(padded) || again.CatalogSHA == proposal.CatalogSHA {
		t.Fatal("raw input identity was replaced by a semantic/reserialized hash")
	}
	again.CatalogSHA = proposal.CatalogSHA
	if !reflect.DeepEqual(again, proposal) {
		t.Fatal("JSON whitespace changed proposal semantics")
	}
	for i, raw := range [][]byte{h, c, r} {
		if !bytes.Equal(raw, before[i]) {
			t.Fatal("input bytes were mutated")
		}
	}
}

func TestInputIntegrityPreservesOtherFailures(t *testing.T) {
	for _, fault := range []string{"unknown-field", "trailing-value", "malformed", "null", "infeasible"} {
		t.Run(fault, func(t *testing.T) {
			h, c, r := planInputFixture(t)
			switch fault {
			case "unknown-field":
				r = append([]byte(`{"unexpected":true,`), r[1:]...)
			case "trailing-value":
				r = append(r, []byte(" {}")...)
			case "malformed":
				r = []byte("{")
			case "null":
				r = []byte("null")
			case "infeasible":
				r = replaceInput(t, r, `"target_enabled_mods":3`, `"target_enabled_mods":4`)
			}
			proposal, err := buildProposal(h, c, r)
			if err == nil || !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
				t.Fatalf("invalid request returned a usable proposal: %v, %+v", err, proposal)
			}
		})
	}
}
