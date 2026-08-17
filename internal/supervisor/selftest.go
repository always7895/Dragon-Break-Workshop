package supervisor

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
)

// VerifyHardeningContracts exercises the new v4.3.1 safety contracts without
// accessing the network or the user's game environment.
func VerifyHardeningContracts() error {
	root, err := os.MkdirTemp("", "modops-v431-hardening-*")
	if err != nil {
		return err
	}
	defer os.RemoveAll(root)

	receipt := StepReceipt{
		SchemaVersion: StepReceiptSchema, StepID: "pinned-receipt", Disposition: CouncilPass,
		Summary: "self-test pinned receipt", EvidenceRefs: []string{"evidence/self-test.json"},
		ReadOnly: true, FormalWriteAttempted: false, GeneratedAt: time.Unix(0, 0).UTC(),
	}
	data, err := json.Marshal(receipt)
	if err != nil {
		return err
	}
	path := filepath.Join(root, "receipt.json")
	if err := os.WriteFile(path, data, 0o600); err != nil {
		return err
	}
	step := ResolvedStep{Step: Step{
		ID: "pinned-receipt", AccessMode: AccessReceiptOnly, ReceiptContract: ReceiptContractStepV1,
		ExpectedReceiptSHA256: hashx.Bytes(data), MaxReceiptBytes: 4096,
	}, ResolvedReceiptPath: path}
	if result := RunStep(step, "self-test", root, 4096); !result.Passed || !result.ReceiptValidated {
		return errors.New("pinned receipt-only runtime contract failed")
	}

	obs := ModelRouteObservation{
		ObservedAt: time.Unix(0, 0).UTC(), RequestedModelID: "alias-a", RouteFound: true,
		RouteID: "alias-a", RoutePath: "/models/shared.gguf", PropsModelPath: "/models/shared.gguf",
		AttestedIdentity: "model-path:/models/shared.gguf", IdentitySource: "PROPS_MODEL_PATH", IdentityConfidence: "PATH_ATTESTED",
	}
	att := evaluateModelAttestation(true, "alias-a", "", "fixture", obs, obs)
	if !att.Qualified || !att.RouteStable {
		return errors.New("observed model route attestation contract failed")
	}

	protected := ResolvedProtected{ProtectedTarget: ProtectedTarget{ID: "fixture", Kind: "TREE", Required: true, MaxFiles: 16, MaxBytes: 1 << 20}, ResolvedPath: root, Implicit: true}
	snapshot := CaptureSnapshotsWithRetries([]ResolvedProtected{protected}, 3)
	if len(snapshot.Targets) != 1 || !snapshot.Targets[0].Stable || len(snapshot.Targets[0].Problems) != 0 {
		return errors.New("stable snapshot contract failed")
	}
	return nil
}
