package installcontractplanner

import "testing"

func TestWindowsRelativePathRejectsReservedAndUnstableCaseFold(t *testing.T) {
	bad := []string{
		"CON.cache.esm",
		"folder/COM¹.payload.bin",
		"folder/LPT³.txt",
		"folder/ſcript.txt",
		"folder/ςcript.txt",
	}
	for _, path := range bad {
		if _, err := windowsRelativePathKey(path); err == nil {
			t.Fatalf("expected unsafe Windows path rejection for %q", path)
		}
	}
	good := []string{"meshes/actors/a.nif", "textures/árbol.dds"}
	for _, path := range good {
		if _, err := windowsRelativePathKey(path); err != nil {
			t.Fatalf("unexpected rejection for %q: %v", path, err)
		}
	}
}
