package destinationadmission

import (
	"errors"
	"testing"
)

func TestInspectRejectsRelativeDestinationRoot(t *testing.T) {
	_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
		DestinationRoot:   "relative/fresh-destination",
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrDestinationUnsafe) {
		t.Fatalf("error = %v, want ErrDestinationUnsafe", err)
	}
}

func TestInspectRejectsExplicitNetworkDestinationNamespace(t *testing.T) {
	_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
		DestinationRoot:   `\\server\share\fresh-destination`,
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrDestinationUnsafe) {
		t.Fatalf("error = %v, want ErrDestinationUnsafe", err)
	}
}

func TestInspectRejectsWindowsDeviceDestinationNamespace(t *testing.T) {
	_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
		DestinationRoot:   `\\?\C:\staging\fresh-destination`,
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrDestinationUnsafe) {
		t.Fatalf("error = %v, want ErrDestinationUnsafe", err)
	}
}
