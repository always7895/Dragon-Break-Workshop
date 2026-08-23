package conflictsurface

import (
	"strings"
	"testing"
)

func TestNormalizeRelativePathRejectsWindowsHazards(t *testing.T) {
	tests := []string{
		"../meshes/a.nif",
		"meshes\\a.nif",
		"C:/mods/a.nif",
		"textures/CON.cache.dds",
		"textures/COM¹.payload.dds",
		"textures/bad. ",
		"textures/a?.dds",
		"textures/ſ.dds",
	}
	for _, value := range tests {
		if _, err := normalizeRelativePath(value); err == nil {
			t.Fatalf("expected unsafe path %q to be rejected", value)
		}
	}
}

func TestNormalizeRelativePathPreservesSafeUnicodeAndNormalizesCase(t *testing.T) {
	got, err := normalizeRelativePath("Textures/角色/Body.DDS")
	if err != nil {
		t.Fatal(err)
	}
	if got != "textures/角色/body.dds" {
		t.Fatalf("unexpected normalized path %q", got)
	}
}

func TestAssetConflictClass(t *testing.T) {
	if got := assetConflictClass([]AssetMember{{SourceKind: SourceLoose}, {SourceKind: SourceLoose}}); got != "loose_loose" {
		t.Fatalf("unexpected loose class %q", got)
	}
	if got := assetConflictClass([]AssetMember{{SourceKind: SourceArchive}, {SourceKind: SourceArchive}}); got != "archive_archive" {
		t.Fatalf("unexpected archive class %q", got)
	}
	if got := assetConflictClass([]AssetMember{{SourceKind: SourceLoose}, {SourceKind: SourceArchive}}); got != "loose_archive" {
		t.Fatalf("unexpected mixed class %q", got)
	}
}

func TestDecodeStrictRejectsDuplicateUnknownAndNoncanonicalKeys(t *testing.T) {
	cases := [][]byte{
		[]byte(`{"schema_version":"modops.event138-plugin-asset-conflict-input.v1","schema_version":"modops.event138-plugin-asset-conflict-input.v1","archive_manifests":[],"plugin_surfaces":[]}`),
		[]byte(`{"SchemaVersion":"modops.event138-plugin-asset-conflict-input.v1","archive_manifests":[],"plugin_surfaces":[]}`),
		[]byte(`{"schema_version":"modops.event138-plugin-asset-conflict-input.v1","archive_manifests":[],"plugin_surfaces":[],"unknown":true}`),
	}
	for _, raw := range cases {
		if _, err := decodeStrict[InputDocument](raw, "test"); err == nil {
			t.Fatalf("expected strict JSON rejection for %s", strings.TrimSpace(string(raw)))
		}
	}
}

func TestDedupeRisks(t *testing.T) {
	in := []Risk{
		{ModID: "mod-a", Target: "scripts/a.pex", Code: "papyrus_bytecode_surface"},
		{ModID: "mod-a", Target: "scripts/a.pex", Code: "papyrus_bytecode_surface"},
		{ModID: "mod-b", Target: "skse/plugins/b.dll", Code: "native_executable_surface"},
	}
	out := dedupeRisks(in)
	if len(out) != 2 {
		t.Fatalf("expected 2 risks, got %d", len(out))
	}
}
