package verifiedmastersourceset

import "testing"

func TestWindowsSafeSegmentRejectsReservedDeviceWithMultipleExtensions(t *testing.T) {
	for _, value := range []string{
		"CON.cache.esm",
		"nul.backup.txt",
		"COM1.payload.bin",
		"lpt9.archive.dat",
		"COM¹.cache.bin",
		"LPT³.payload.bin",
	} {
		if windowsSafeSegment(value) {
			t.Fatalf("reserved Windows device segment accepted: %q", value)
		}
	}
}

func TestWindowsSafeRelativeRejectsReservedIntermediateDeviceComponent(t *testing.T) {
	for _, value := range []string{
		"CON.cache/Plugin.esm",
		"payload/COM1.cache/Plugin.esm",
		"payload/LPT².cache/Plugin.esm",
	} {
		if windowsSafeRelative(value) {
			t.Fatalf("reserved Windows device path accepted: %q", value)
		}
	}
}

func TestWindowsSafeSegmentRejectsUnicodeSimpleFoldLowerAmbiguity(t *testing.T) {
	for _, value := range []string{
		"ſource.esm",
		"ςigma.esm",
	} {
		if windowsSafeSegment(value) {
			t.Fatalf("Unicode simple-fold ambiguity accepted: %q", value)
		}
	}
}

func TestWindowsSafeSegmentAllowsOrdinaryDottedNames(t *testing.T) {
	for _, value := range []string{
		"Content.cache.esm",
		"compile.output.bin",
		"communication1.cache",
	} {
		if !windowsSafeSegment(value) {
			t.Fatalf("ordinary Windows segment rejected: %q", value)
		}
	}
}
