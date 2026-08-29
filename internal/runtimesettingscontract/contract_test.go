package runtimesettingscontract

import (
	"encoding/json"
	"strings"
	"testing"
)

func f(v float64) *float64 { return &v }

func validFixture(t *testing.T) Contract {
	t.Helper()
	sources := []SourceSpec{
		{SourceID: "configsource_alpha0001", Format: FormatINI, PersistenceScope: PersistenceSource, ApplicationPhase: PhaseOfflinePrelaunch, EffectBoundary: EffectReloadNeeded},
		{SourceID: "configsource_beta00002", Format: FormatMCM, PersistenceScope: PersistenceProfile, ApplicationPhase: PhaseSeparateUI, EffectBoundary: EffectSessionScoped},
	}
	settings := []SettingSpec{
		{SettingID: "setting_visual_quality0001", SourceID: sources[0].SourceID, Domain: DomainVisual, Selector: "Display.Quality", ValueType: TypeInt, Constraint: ValueConstraint{Minimum: f(1), Maximum: f(5)}, Order: 0, Reversible: true, ReadbackRequired: true},
		{SettingID: "setting_camera_mode000002", SourceID: sources[1].SourceID, Domain: DomainCamera, Selector: "Camera.Mode", ValueType: TypeEnum, Constraint: ValueConstraint{Enum: []string{"Balanced", "Cinematic"}}, DependsOn: []string{"setting_visual_quality0001"}, Order: 1, Reversible: true, ReadbackRequired: true},
	}
	c, err := BuildContract(sources, settings)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestBuildAndValidateContract(t *testing.T) {
	c := validFixture(t)
	if err := ValidateContract(c); err != nil {
		t.Fatal(err)
	}
	if c.RuntimeEvidenceDefault != RuntimeEvidenceUnknown || c.RuntimeExecutionAuthorized || c.FilesystemMutationAuthorized || !c.SeparateRuntimeGateRequired {
		t.Fatal("authority widened")
	}
	raw, _ := json.Marshal(c)
	got, err := DecodeContract(raw)
	if err != nil {
		t.Fatal(err)
	}
	if got.ContractSHA256 != c.ContractSHA256 {
		t.Fatal("identity drift")
	}
}

func TestContractRejectsNonCanonicalAndUnsafeInputs(t *testing.T) {
	c := validFixture(t)
	bad := c
	bad.Settings[1].Order = 3
	if err := ValidateContract(bad); err == nil {
		t.Fatal("accepted noncontiguous order")
	}
	bad = c
	bad.Settings[1].DependsOn = []string{"setting_camera_mode000002"}
	if err := ValidateContract(bad); err == nil {
		t.Fatal("accepted self/future dependency")
	}
	bad = c
	bad.Sources[0].SourceID = "C:\\Users\\name\\settings.ini"
	if err := ValidateContract(bad); err == nil {
		t.Fatal("accepted local path as source identity")
	}
	raw, _ := json.Marshal(c)
	raw = []byte(strings.Replace(string(raw), `"planning_only":true`, `"planning_only":true,"planning_only":true`, 1))
	if _, err := DecodeContract(raw); err == nil {
		t.Fatal("accepted duplicate JSON key")
	}
	raw, _ = json.Marshal(c)
	raw = []byte(strings.Replace(string(raw), `"planning_only":true`, `"planning_only":true,"unknown":true`, 1))
	if _, err := DecodeContract(raw); err == nil {
		t.Fatal("accepted unknown JSON field")
	}
}

func TestMutationPlanBindsBytesRollbackReadbackAndSealWithoutAuthority(t *testing.T) {
	c := validFixture(t)
	proposed := []ProposedSetting{{SettingID: c.Settings[0].SettingID, Value: json.RawMessage(`3`)}, {SettingID: c.Settings[1].SettingID, Value: json.RawMessage(`"Balanced"`)}}
	p, err := BuildMutationPlan(c, "planopaque_identity0001", proposed, []byte("before bytes"), []byte("after bytes"))
	if err != nil {
		t.Fatal(err)
	}
	if p.BeforeSHA256 == p.AfterSHA256 || p.RollbackSHA256 != p.BeforeSHA256 || p.ReadbackExpectedSHA256 != p.AfterSHA256 || p.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || !p.PlanningOnly || p.RuntimeExecutionAuthorized || p.FilesystemMutationAuthorized || !p.SeparateRuntimeGateRequired {
		t.Fatal("plan boundary invalid")
	}
	if err := ValidateMutationPlan(c, p); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(p)
	if _, err := DecodeMutationPlan(raw, c); err != nil {
		t.Fatal(err)
	}
}

func TestMutationPlanRejectsTypeRangeOrderAndSealDrift(t *testing.T) {
	c := validFixture(t)
	before, after := []byte("a"), []byte("b")
	if _, err := BuildMutationPlan(c, "planopaque_identity0002", []ProposedSetting{{SettingID: c.Settings[0].SettingID, Value: json.RawMessage(`9`)}}, before, after); err == nil {
		t.Fatal("accepted out of range")
	}
	if _, err := BuildMutationPlan(c, "planopaque_identity0002", []ProposedSetting{{SettingID: c.Settings[1].SettingID, Value: json.RawMessage(`"Balanced"`)}, {SettingID: c.Settings[0].SettingID, Value: json.RawMessage(`3`)}}, before, after); err == nil {
		t.Fatal("accepted reverse order")
	}
	p, err := BuildMutationPlan(c, "planopaque_identity0002", []ProposedSetting{{SettingID: c.Settings[0].SettingID, Value: json.RawMessage(`3`)}}, before, after)
	if err != nil {
		t.Fatal(err)
	}
	p.PostWriteSealSHA256 = strings.Repeat("A", 64)
	if err := ValidateMutationPlan(c, p); err == nil {
		t.Fatal("accepted seal drift")
	}
}
