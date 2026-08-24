package loadorderplan

import (
	"testing"

	"skyrimmodops/supervisor/internal/conflictsurface"
)

func sha(ch byte) string {
	b := make([]byte, 64)
	for i := range b {
		b[i] = ch
	}
	return string(b)
}

func baseSurface() (conflictsurface.OutputDocument, conflictsurface.InputDocument, InputDocument) {
	surface := conflictsurface.OutputDocument{
		ConflictSurfaceSHA256: sha('a'),
		Safety: conflictsurface.SafetyBoundary{
			DevelopmentOnly:                       true,
			PlanningOnly:                          true,
			ExactEvent137RebuildRequired:          true,
			ExactArchiveManifestCoverageRequired:  true,
			ExactPluginSurfaceCoverageRequired:    true,
			CaseInsensitiveAssetIdentityRequired:  true,
			PluginRecordConflictInventoryRequired: true,
			PluginBudgetChecksRequired:            true,
			NativeAndScriptRiskInventoryRequired:  true,
		},
	}
	surfaceInput := conflictsurface.InputDocument{PluginSurfaces: []conflictsurface.PluginSurface{
		{ModID: "core-mod", PluginTarget: "core.esm", PluginContentSHA256: sha('b'), ReviewSHA256: sha('c')},
		{ModID: "addon-mod", PluginTarget: "addon.esp", PluginContentSHA256: sha('d'), ReviewSHA256: sha('e')},
	}}
	input := InputDocument{SchemaVersion: InputSchemaVersion, PluginReviews: []PluginReview{
		{ModID: "addon-mod", PluginTarget: "addon.esp", PluginContentSHA256: sha('d'), ReviewSHA256: sha('f'), ReviewCompleted: true, InternalMasters: []string{"core.esm"}, After: []string{}, Before: []string{}},
		{ModID: "core-mod", PluginTarget: "core.esm", PluginContentSHA256: sha('b'), ReviewSHA256: sha('1'), ReviewCompleted: true, InternalMasters: []string{}, After: []string{}, Before: []string{}},
	}}
	return surface, surfaceInput, input
}

func TestBuildPlanDeterministicMasterOrder(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	out, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4'))
	if err != nil {
		t.Fatal(err)
	}
	if !out.CandidateOrderComplete || len(out.CandidateOrder) != 2 {
		t.Fatalf("unexpected candidate order: %#v", out.CandidateOrder)
	}
	if out.CandidateOrder[0].PluginTarget != "core.esm" || out.CandidateOrder[1].PluginTarget != "addon.esp" {
		t.Fatalf("master ordering not enforced: %#v", out.CandidateOrder)
	}
	if !out.LoadOrderPlanAdmissible {
		t.Fatalf("expected admissible plan: %#v", out.GlobalBlockers)
	}
	if !out.Safety.LoadOrderPlanningAuthorized || out.Safety.LoadOrderApplyAuthorized || out.Safety.LOOTExecutionAuthorized {
		t.Fatalf("unexpected safety boundary: %#v", out.Safety)
	}
}

func TestCycleFailsClosed(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	input.PluginReviews[1].After = []string{"addon.esp"}
	out, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4'))
	if err != nil {
		t.Fatal(err)
	}
	if out.CandidateOrderComplete || out.LoadOrderPlanAdmissible {
		t.Fatalf("cycle must fail closed: %#v", out)
	}
	if len(out.GlobalBlockers) != 1 || out.GlobalBlockers[0] != "plugin_order_cycle" {
		t.Fatalf("missing cycle blocker: %#v", out.GlobalBlockers)
	}
}

func TestDifferingRecordConflictCreatesPatchRequirement(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	surface.PluginRecordConflicts = []conflictsurface.PluginConflict{{
		RecordKey: "npc:00012345",
		Identical: false,
		Members: []conflictsurface.PluginRecordMember{
			{ModID: "core-mod", PluginTarget: "core.esm", RecordSHA256: sha('5')},
			{ModID: "addon-mod", PluginTarget: "addon.esp", RecordSHA256: sha('6')},
		},
	}}
	surface.BlockedMods = []conflictsurface.BlockedMod{
		{ModID: "core-mod", Codes: []string{"plugin_record_conflict"}},
		{ModID: "addon-mod", Codes: []string{"plugin_record_conflict"}},
	}
	out, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4'))
	if err != nil {
		t.Fatal(err)
	}
	if len(out.PatchRequirements) != 1 || out.PatchRequirements[0].RequiredAction != "reviewed_patch_required" {
		t.Fatalf("missing patch requirement: %#v", out.PatchRequirements)
	}
	if out.LoadOrderPlanAdmissible {
		t.Fatal("unresolved patch requirement must keep plan inadmissible")
	}
}

func TestAssetConflictAndGeneratorOutputBlock(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	surface.AssetConflicts = []conflictsurface.AssetConflict{{Target: "textures/a.dds", Identical: false}}
	surface.Risks = []conflictsurface.Risk{{ModID: "addon-mod", Target: "generated", Code: "generator_output_unmaterialized"}}
	out, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4'))
	if err != nil {
		t.Fatal(err)
	}
	if out.LoadOrderPlanAdmissible || len(out.GlobalBlockers) != 2 {
		t.Fatalf("expected hard blockers: %#v", out.GlobalBlockers)
	}
}

func TestReviewCoverageAndCanonicalConstraintsFailClosed(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	input.PluginReviews = input.PluginReviews[:1]
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("missing review coverage must fail closed")
	}

	_, _, input = baseSurface()
	input.PluginReviews[0].InternalMasters = []string{"CORE.ESM"}
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("noncanonical constraint identity must fail closed")
	}
}

func TestNonRootPluginAndIncompleteReviewFailClosed(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	surfaceInput.PluginSurfaces[0].PluginTarget = "subdir/core.esm"
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("non-root plugin target must fail closed")
	}

	_, surfaceInput, input = baseSurface()
	input.PluginReviews[0].ReviewCompleted = false
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("incomplete plugin review must fail closed")
	}
}

func TestUnsafeRootPluginNamesFailClosed(t *testing.T) {
	surface, surfaceInput, input := baseSurface()
	surfaceInput.PluginSurfaces[0].PluginTarget = "subdir/core.esm"
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("non-root plugin target must fail closed")
	}

	_, surfaceInput, input = baseSurface()
	surfaceInput.PluginSurfaces[0].PluginTarget = "con.esm"
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("reserved Windows plugin target must fail closed")
	}

	_, surfaceInput, input = baseSurface()
	surfaceInput.PluginSurfaces[0].PluginTarget = "café.esm"
	if _, err := buildPlanFromValidated(surface, surfaceInput, input, sha('2'), sha('3'), sha('4')); err == nil {
		t.Fatal("non-ASCII plugin identity must fail closed")
	}
}
