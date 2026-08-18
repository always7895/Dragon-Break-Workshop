package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

func main() {
	hardwarePath := flag.String("hardware", "", "Event96 hardware capability profile JSON")
	catalogPath := flag.String("catalog", "", "Event97 mod candidate catalog JSON")
	requestPath := flag.String("request", "", "Event97 modlist plan request JSON")
	flag.Parse()
	if flag.NArg() != 0 || *hardwarePath == "" || *catalogPath == "" || *requestPath == "" {
		fmt.Fprintln(os.Stderr, "usage: modops-modlist-plan --hardware <profile.json> --catalog <catalog.json> --request <request.json>")
		os.Exit(2)
	}

	hardwareBytes := mustRead(*hardwarePath)
	catalogBytes := mustRead(*catalogPath)
	requestBytes := mustRead(*requestPath)

	var profile hardwareprofile.Profile
	mustDecodeStrict("hardware profile", hardwareBytes, &profile)
	var catalog modlistplanner.Catalog
	mustDecodeStrict("candidate catalog", catalogBytes, &catalog)
	var request modlistplanner.Request
	mustDecodeStrict("plan request", requestBytes, &request)

	proposal, err := modlistplanner.Plan(profile, catalog, request)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	modlistplanner.BindInputHashes(&proposal, hardwareBytes, catalogBytes, requestBytes)
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(proposal); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func mustRead(path string) []byte {
	data, err := os.ReadFile(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	return data
}

func mustDecodeStrict(label string, data []byte, dst any) {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(dst); err != nil {
		fmt.Fprintf(os.Stderr, "%s: %v\n", label, err)
		os.Exit(1)
	}
	if err := decoder.Decode(&struct{}{}); err != io.EOF {
		if err == nil {
			fmt.Fprintf(os.Stderr, "%s: multiple JSON values\n", label)
		} else {
			fmt.Fprintf(os.Stderr, "%s: %v\n", label, err)
		}
		os.Exit(1)
	}
}
