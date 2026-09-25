package localizationcoverage

import (
	"fmt"
	"strings"
	"testing"
)

type requiredScopeAlterationCase struct {
	name      string
	origins   []string
	surfaces  []string
	wantLabel string
}

func reversedStrings(values []string) []string {
	reversed := make([]string, len(values))
	for index, value := range values {
		reversed[len(values)-1-index] = value
	}
	return reversed
}

func TestValidatePolicyRejectsAlteredRequiredScope(t *testing.T) {
	base := validPolicy()

	cloneScope := func() (origins, surfaces []string) {
		origins = append([]string(nil), base.RequiredOrigins...)
		surfaces = append([]string(nil), base.RequiredSurfaces...)
		return origins, surfaces
	}

	tests := []requiredScopeAlterationCase{}

	for index, origin := range base.RequiredOrigins {
		origins, surfaces := cloneScope()
		origins = append(origins[:index], origins[index+1:]...)
		tests = append(tests, requiredScopeAlterationCase{
			name:      fmt.Sprintf("omits required origin %q", origin),
			origins:   origins,
			surfaces:  surfaces,
			wantLabel: "required_origins",
		})
	}

	for index, surface := range base.RequiredSurfaces {
		origins, surfaces := cloneScope()
		surfaces = append(surfaces[:index], surfaces[index+1:]...)
		tests = append(tests, requiredScopeAlterationCase{
			name:      fmt.Sprintf("omits required surface %q", surface),
			origins:   origins,
			surfaces:  surfaces,
			wantLabel: "required_surfaces",
		})
	}

	origins, surfaces := cloneScope()
	replacedOrigins := append([]string(nil), origins...)
	replacedOrigins[0] = "unknown_replaced_origin"
	tests = append(tests, requiredScopeAlterationCase{
		name:      "replaces required origin with unknown value",
		origins:   replacedOrigins,
		surfaces:  surfaces,
		wantLabel: "required_origins",
	})

	origins, surfaces = cloneScope()
	replacedSurfaces := append([]string(nil), surfaces...)
	replacedSurfaces[0] = "unknown_replaced_surface"
	tests = append(tests, requiredScopeAlterationCase{
		name:      "replaces required surface with unknown value",
		origins:   origins,
		surfaces:  replacedSurfaces,
		wantLabel: "required_surfaces",
	})

	origins, surfaces = cloneScope()
	tests = append(tests, requiredScopeAlterationCase{
		name:      "adds unknown extra origin",
		origins:   append(origins, "unknown_extra_origin"),
		surfaces:  surfaces,
		wantLabel: "required_origins",
	})

	origins, surfaces = cloneScope()
	tests = append(tests, requiredScopeAlterationCase{
		name:      "adds unknown extra surface",
		origins:   origins,
		surfaces:  append(surfaces, "unknown_extra_surface"),
		wantLabel: "required_surfaces",
	})

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			policy := validPolicy()
			policy.RequiredOrigins = append([]string(nil), test.origins...)
			policy.RequiredSurfaces = append([]string(nil), test.surfaces...)
			err := ValidatePolicy(policy)
			if err == nil || !strings.Contains(err.Error(), test.wantLabel) {
				t.Fatalf("expected ValidatePolicy rejection mentioning %s, got %v", test.wantLabel, err)
			}
		})
	}
}

func TestValidateRejectsNarrowedCoverageDenominator(t *testing.T) {
	policy := validPolicy()
	policy.RequiredOrigins = []string{"mods"}
	policy.RequiredSurfaces = []string{"quests_objectives"}

	full := validInventory()
	inventory := SourceInventory{
		SchemaVersion:      full.SchemaVersion,
		SourceLanguage:     full.SourceLanguage,
		GameNativeLanguage: full.GameNativeLanguage,
		Entries:            []SourceEntry{full.Entries[2]},
	}
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)

	report, err := Validate(mustJSON(t, policy), inventoryBytes, mustJSON(t, coverage))
	if err == nil {
		t.Fatalf("expected narrowed coverage denominator rejection, got report %+v", report)
	}
	if report.Total != 0 || report.Translated != 0 || report.ApprovedPreserve != 0 {
		t.Fatalf("expected empty report alongside rejection, got %+v", report)
	}
}

func TestValidateAllowsReorderedRequiredScope(t *testing.T) {
	_, inventoryBytes, coverageBytes, _, _ := validInputs(t)

	policy := validPolicy()
	policy.RequiredOrigins = reversedStrings(policy.RequiredOrigins)
	policy.RequiredSurfaces = reversedStrings(policy.RequiredSurfaces)

	report, err := Validate(mustJSON(t, policy), inventoryBytes, coverageBytes)
	if err != nil {
		t.Fatalf("expected reordered required scope to be accepted, got %v", err)
	}
	if report.Total != 10 || report.Translated != 10 || report.ApprovedPreserve != 0 {
		t.Fatalf("unexpected report: %+v", report)
	}
}
