package modsetcompleteness

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/durablepassinvalidation"
)

func fixture() durablepassinvalidation.Blockade {
	result := durablepassinvalidation.Blockade{
		SchemaVersion: durablepassinvalidation.SchemaVersion,
		HistoricalDurablePASSAdmissionReceiptSHA256: durablepassinvalidation.HistoricalDurablePASSAdmissionReceiptSHA256,
		ManifestEvaluationUnix:                      1_800_000_000,
		LinkResolutionEvaluationUnix:                1_800_000_001,
		DevelopmentOnly:                             true,
		PlanningOnly:                                true,
		ReadOnly:                                    true,
		Blocked:                                     true,
		BlockReason:                                 durablepassinvalidation.BlockReason,
	}
	v, typ := reflect.ValueOf(&result).Elem(), reflect.TypeOf(result)
	for i := 0; i < v.NumField(); i++ {
		if v.Field(i).Kind() == reflect.String && strings.HasSuffix(typ.Field(i).Name, "SHA256") && v.Field(i).String() == "" {
			v.Field(i).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = upstreamIdentity(result)
	return result
}

func TestBlockadeRequiresClosedBindingAndDeniesAuditAuthority(t *testing.T) {
	upstream := fixture()
	inputs := Inputs{DurablePASSInvalidationBlockade: upstream}
	result, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := Validate(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.DurablePASSInvalidationBlockadeSHA256 != upstream.BindingSHA256 ||
		result.LocalizationCompletenessBlockadeSHA256 != upstream.LocalizationCompletenessBlockadeSHA256 ||
		result.HistoricalModSetCompanionCoverageReceiptSHA256 != HistoricalModSetCompanionCoverageReceiptSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SchemaVersion || result.BlockReason != BlockReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		authorityOpen(result) || result.BindingSHA256 != identity(result) {
		t.Fatal("blockade widened authority or drifted")
	}
}

func TestBlockadeRejectsDriftedPrerequisite(t *testing.T) {
	valid := fixture()
	for name, mutate := range map[string]func(*durablepassinvalidation.Blockade){
		"missing": func(value *durablepassinvalidation.Blockade) { *value = durablepassinvalidation.Blockade{} },
		"binding": func(value *durablepassinvalidation.Blockade) { value.BindingSHA256 = strings.Repeat("B", 64) },
		"open": func(value *durablepassinvalidation.Blockade) {
			value.Blocked = false
			value.BindingSHA256 = upstreamIdentity(*value)
		},
		"authority": func(value *durablepassinvalidation.Blockade) {
			value.DurablePASSInvalidationDecisionAuthorized = true
			value.BindingSHA256 = upstreamIdentity(*value)
		},
		"lineage": func(value *durablepassinvalidation.Blockade) {
			value.LocalizationCompletenessBlockadeSHA256 = ""
			value.BindingSHA256 = upstreamIdentity(*value)
		},
		"historical": func(value *durablepassinvalidation.Blockade) {
			value.HistoricalDurablePASSAdmissionReceiptSHA256 = strings.Repeat("C", 64)
			value.BindingSHA256 = upstreamIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := Build(Inputs{DurablePASSInvalidationBlockade: candidate}); err == nil {
				t.Fatal("drifted prerequisite admitted")
			}
		})
	}
}

func TestBlockadeRejectsEveryAuthorityWidening(t *testing.T) {
	inputs := Inputs{DurablePASSInvalidationBlockade: fixture()}
	valid, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	v, typ := reflect.ValueOf(&valid).Elem(), reflect.TypeOf(valid)
	for i := 0; i < v.NumField(); i++ {
		name := typ.Field(i).Name
		if v.Field(i).Kind() != reflect.Bool || name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked" {
			continue
		}
		t.Run(name, func(t *testing.T) {
			candidate := valid
			reflect.ValueOf(&candidate).Elem().FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = identity(candidate)
			if Validate(candidate, inputs) == nil {
				t.Fatal("authority widening validated")
			}
		})
	}
}

func TestBlockadeIsDeterministicAndHasOneTypedInput(t *testing.T) {
	inputs := Inputs{DurablePASSInvalidationBlockade: fixture()}
	first, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := Build(inputs)
	if err != nil || !reflect.DeepEqual(first, second) {
		t.Fatal("nondeterministic blockade")
	}
	typ := reflect.TypeOf(inputs)
	if typ.NumField() != 1 || typ.Field(0).Type != reflect.TypeOf(durablepassinvalidation.Blockade{}) {
		t.Fatal("operational input surface introduced")
	}
}
