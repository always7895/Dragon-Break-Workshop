package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"

	"skyrimmodops/supervisor/internal/releaseattestation"
)

func main() {
	root := flag.String("root", ".", "repository root")
	contractPath := flag.String("contract", "", "release-blockade contract JSON")
	inventoryPath := flag.String("inventory", "", "dependency and archive inventory JSON")
	sbomPath := flag.String("sbom", "", "SPDX 2.3 evidence JSON")
	flag.Parse()
	if *contractPath == "" || *inventoryPath == "" || *sbomPath == "" {
		fmt.Fprintln(os.Stderr, "--contract, --inventory and --sbom are required")
		os.Exit(2)
	}

	contractRaw, err := readBounded(*contractPath)
	if err != nil {
		fail(err)
	}
	inventoryRaw, err := readBounded(*inventoryPath)
	if err != nil {
		fail(err)
	}
	sbomRaw, err := readBounded(*sbomPath)
	if err != nil {
		fail(err)
	}
	contract, err := releaseattestation.DecodeContract(contractRaw)
	if err != nil {
		fail(fmt.Errorf("contract: %w", err))
	}
	inventory, err := releaseattestation.DecodeInventory(inventoryRaw)
	if err != nil {
		fail(fmt.Errorf("inventory: %w", err))
	}
	sbom, err := releaseattestation.DecodeSPDX(sbomRaw)
	if err != nil {
		fail(fmt.Errorf("SPDX: %w", err))
	}
	absRoot, err := filepath.Abs(*root)
	if err != nil {
		fail(err)
	}
	if err := releaseattestation.Verify(absRoot, contract, inventory, sbom); err != nil {
		fail(err)
	}
	fmt.Println("POST_EVENT181_DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION=RELEASE_BLOCKED")
	fmt.Println("UNKNOWN_LICENSE_OR_PROVENANCE_FAILS_CLOSED=true")
	fmt.Println("VULNERABILITY_SCANNER_AND_ADVISORY_DATA_IDENTITY=NOT_CONFIGURED")
	fmt.Println("SIGNING_AND_ATTESTATION_POLICY=REVIEW_REQUIRED_RELEASE_BLOCKED")
	fmt.Println("PUBLIC_RELEASE_AUTHORIZED=false")
}

func readBounded(path string) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	raw, err := io.ReadAll(io.LimitReader(f, releaseattestation.MaxRawBytes+1))
	if err != nil {
		return nil, err
	}
	if len(raw) == 0 || len(raw) > releaseattestation.MaxRawBytes {
		return nil, fmt.Errorf("%s size %d is outside 1..%d", path, len(raw), releaseattestation.MaxRawBytes)
	}
	return raw, nil
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}
