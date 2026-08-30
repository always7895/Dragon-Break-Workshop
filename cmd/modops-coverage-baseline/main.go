package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/coveragebaseline"
)

func main() {
	contractPath := flag.String("contract", "", "strict baseline contract")
	packagesPath := flag.String("packages", "", "go list -json ./... output")
	profilePath := flag.String("profile", "", "go test coverage profile")
	generate := flag.Bool("generate", false, "emit deterministic package baseline and summary")
	flag.Parse()
	if *packagesPath == "" || *profilePath == "" || (!*generate && *contractPath == "") {
		fatal("required flags: --packages, --profile, and either --generate or --contract")
	}
	packages := read(*packagesPath)
	profile := read(*profilePath)
	if *generate {
		baseline, summary, err := coveragebaseline.Generate(packages, profile)
		if err != nil {
			fatal(err.Error())
		}
		out := struct {
			Packages []coveragebaseline.PackageBaseline `json:"packages"`
			Summary  coveragebaseline.Summary           `json:"summary"`
		}{baseline, summary}
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		if err := enc.Encode(out); err != nil {
			fatal(err.Error())
		}
		return
	}
	contract, err := coveragebaseline.DecodeContract(read(*contractPath))
	if err != nil {
		fatal(err.Error())
	}
	summary, err := coveragebaseline.Verify(contract, packages, profile)
	if err != nil {
		fatal(err.Error())
	}
	fmt.Printf("PASS packages=%d covered_statements=%d total_statements=%d direct_tests=%d command_delegates=%d no_direct_tests=%d test_only=%d\n",
		summary.PackageCount, summary.CoveredStatements, summary.TotalStatements, summary.DirectTestsCount,
		summary.CommandDelegatesInternalCount, summary.NoDirectTestsCount, summary.TestOnlyCount)
}

func read(path string) []byte {
	raw, err := os.ReadFile(path)
	if err != nil {
		fatal(err.Error())
	}
	return raw
}

func fatal(message string) {
	fmt.Fprintln(os.Stderr, "FAIL:", message)
	os.Exit(1)
}
