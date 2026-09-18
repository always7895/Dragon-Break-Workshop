package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

func main() {
	hardwarePath := flag.String("hardware", "", "Event96 hardware capability profile JSON (maximum 16 MiB)")
	catalogPath := flag.String("catalog", "", "Event97 mod candidate catalog JSON (maximum 16 MiB)")
	requestPath := flag.String("request", "", "Event97 modlist plan request JSON (maximum 16 MiB)")
	flag.Parse()
	if flag.NArg() != 0 || *hardwarePath == "" || *catalogPath == "" || *requestPath == "" {
		fmt.Fprintln(os.Stderr, "usage: modops-modlist-plan --hardware <profile.json> --catalog <catalog.json> --request <request.json>")
		os.Exit(2)
	}

	hardwareBytes := mustRead(*hardwarePath)
	catalogBytes := mustRead(*catalogPath)
	requestBytes := mustRead(*requestPath)

	proposal, err := buildProposal(hardwareBytes, catalogBytes, requestBytes)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(proposal); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func mustRead(path string) []byte {
	data, err := readPlanInputFile(path, maxPlanInputBytes)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	return data
}

// buildProposal is the CLI's byte-input boundary, not a source-trust receipt.
// Tests exercise the real decode/plan/hash path without probes or process exit.
func buildProposal(hardwareBytes, catalogBytes, requestBytes []byte) (modlistplanner.Proposal, error) {
	var profile hardwareprofile.Profile
	var catalog modlistplanner.Catalog
	var request modlistplanner.Request
	for _, input := range []struct {
		label string
		data  []byte
		dst   any
	}{
		{"hardware profile", hardwareBytes, &profile},
		{"candidate catalog", catalogBytes, &catalog},
		{"plan request", requestBytes, &request},
	} {
		if err := decodePlanDocument(input.data, input.dst); err != nil {
			return modlistplanner.Proposal{}, fmt.Errorf("%s: %w", input.label, err)
		}
	}
	if err := validateRequestFields(requestBytes); err != nil {
		return modlistplanner.Proposal{}, fmt.Errorf("plan request: %w", err)
	}
	proposal, err := modlistplanner.Plan(profile, catalog, request)
	if err != nil {
		return modlistplanner.Proposal{}, err
	}
	modlistplanner.BindInputHashes(&proposal, hardwareBytes, catalogBytes, requestBytes)
	return proposal, nil
}

func decodePlanDocument(data []byte, dst any) error {
	// Reject duplicate/fold-equivalent keys and lossy Unicode before struct
	// decoding. Hashing ambiguous bytes does not make their meaning unique.
	return jsonx.DecodeOneUnique(data, dst, true, true)
}
