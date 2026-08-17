package rc5acceptance

import "testing"

func TestConstantsPinned(t *testing.T) {
	if ParentVersion != "0.2.0-preview.4.4.0.rc.5" ||
		ParentDeliverySize <= 0 || ParentRuntimeSize <= 0 || ParentSourceSize <= 0 ||
		AcceptanceSize <= 0 || len(ParentDeliverySHA256) != 64 || len(AcceptanceSHA256) != 64 {
		t.Fatal("RC5 acceptance constants are not pinned")
	}
}
