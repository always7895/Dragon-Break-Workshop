package rc3regression

import "testing"

func TestPins(t *testing.T) {
	if FailureSize != 9394 || len(FailureSHA256) != 64 || RC3DeliverySize <= 0 || len(RC3DeliverySHA256) != 64 {
		t.Fatal("RC3 regression pins incomplete")
	}
}
