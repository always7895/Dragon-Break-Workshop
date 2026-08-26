package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceManualCaptureBundleFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission, RuntimeEvidenceManualFeasibilityBundle) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission := testRuntimeEvidenceManualFeasibilityFixture(t)
	feasibility, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalEvidenceFeasibilityBundle: %v", err)
	}
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility
}

func TestRuntimeEvidenceManualCaptureBundleFailsClosedUnderStandingBoundary(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility := testRuntimeEvidenceManualCaptureBundleFixture(t)
	bundle, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalEvidenceCaptureBundle: %v", err)
	}
	if bundle.SchemaVersion != RuntimeEvidenceManualCaptureBundleSchemaVersion || bundle.ManualFeasibilityBundleSHA256 != feasibility.BundleSHA256 {
		t.Fatalf("manual capture bundle binding drift: %#v", bundle)
	}
	if !bundle.ObservationCoverageComplete || len(bundle.Items) != len(feasibility.Observations) || !bundle.DevelopmentEvidenceOnly {
		t.Fatalf("manual capture observation coverage incomplete: %#v", bundle)
	}
	if bundle.BlockedObservationCount != len(bundle.Items) || bundle.CaptureReadyUnderStandingBoundary || bundle.CaptureAttemptAuthorized || bundle.ExecutionInstructionEmissionAuthorized || bundle.EvidencePayloadIngestionAuthorized {
		t.Fatalf("manual capture bundle did not fail closed: %#v", bundle)
	}
	if bundle.CollectorExecutionAuthorized || bundle.ManualOperatorRuntimeActionAuthorized || bundle.GameOrMO2ReadAuthorized || bundle.FilesystemWriteAuthorized || bundle.ModActivationAuthorized || bundle.LOOTExecutionAuthorized || bundle.LoadOrderApplyAuthorized || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.RuntimeSupervisorIntegrationAuthorized || bundle.CloudAutomaticInvocationAuthorized || bundle.RealRuntimeQualificationEstablished || bundle.RealRuntimeCapacityClaimed || bundle.ProductionScopeIncluded {
		t.Fatalf("manual capture bundle opened execution or production authority: %#v", bundle)
	}
	for _, item := range bundle.Items {
		if item.CapturePermittedUnderStandingBoundary || !item.SeparateLocalAuthorizationRequired || !item.EvidenceSpecificationOnly || item.EvidencePayloadAccepted || len(item.BlockerCodes) == 0 {
			t.Fatalf("manual capture item did not preserve standing-boundary blockers: %#v", item)
		}
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != runtimeEvidenceManualCaptureBundleIdentity(bundle) {
		t.Fatalf("manual capture bundle identity drift: %#v", bundle)
	}
}

func TestRuntimeEvidenceManualCaptureBundleBindsEvidenceKindsAndPrivacyBoundary(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility := testRuntimeEvidenceManualCaptureBundleFixture(t)
	bundle, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalEvidenceCaptureBundle: %v", err)
	}
	expectedKinds := map[string]string{
		RuntimeEvidenceSourceManualReviewedExport: RuntimeEvidenceManualCaptureKindReviewedExport,
		RuntimeEvidenceSourceReadOnlyOSObserver:   RuntimeEvidenceManualCaptureKindOSObserverSnapshot,
		RuntimeEvidenceSourceManualRuntimeCanary:  RuntimeEvidenceManualCaptureKindRuntimeCanaryReview,
	}
	for _, item := range bundle.Items {
		if expectedKinds[item.EvidenceSource] != item.EvidenceKind {
			t.Fatalf("evidence kind drift for %#v", item)
		}
		if !item.EvidenceDigestRequired || !item.EvidenceByteSizeRequired || !item.EvidenceTimestampRequired || !item.PrivacyRedactionRequired || !item.LocalPathSerializationForbidden || !item.HostIdentitySerializationForbidden || !item.SecretMaterialForbidden {
			t.Fatalf("privacy/evidence metadata boundary incomplete: %#v", item)
		}
	}
}

func TestRuntimeEvidenceManualCaptureBundleRejectsFeasibilityDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility := testRuntimeEvidenceManualCaptureBundleFixture(t)
	feasibility.BlockedObservationCount--
	feasibility.BundleSHA256 = runtimeEvidenceManualFeasibilityBundleIdentity(feasibility)
	_, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err == nil || !strings.Contains(err.Error(), "manual feasibility bundle does not match exact validated reconstruction") {
		t.Fatalf("expected feasibility drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualCaptureBundleRejectsUnknownEvidenceSource(t *testing.T) {
	_, err := manualCaptureEvidenceKind("unreviewed_local_source")
	if err == nil || !strings.Contains(err.Error(), "unsupported manual capture evidence source") {
		t.Fatalf("expected evidence-source rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualCaptureBundleIsDeterministic(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility := testRuntimeEvidenceManualCaptureBundleFixture(t)
	first, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err != nil {
		t.Fatalf("first bundle: %v", err)
	}
	second, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err != nil {
		t.Fatalf("second bundle: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("manual capture bundle is not deterministic:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
