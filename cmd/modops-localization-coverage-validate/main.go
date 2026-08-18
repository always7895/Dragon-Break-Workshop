package main

import (
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/localizationcoverage"
)

func main() {
	policyPath := flag.String("policy", "", "path to Event95 zh-TW localization policy")
	inventoryPath := flag.String("inventory", "", "path to byte-bound English player-visible source inventory")
	coveragePath := flag.String("coverage", "", "path to zh-TW localization coverage manifest")
	flag.Parse()

	if *policyPath == "" || *inventoryPath == "" || *coveragePath == "" {
		fmt.Fprintln(os.Stderr, "usage: modops-localization-coverage-validate --policy POLICY --inventory INVENTORY --coverage COVERAGE")
		os.Exit(2)
	}

	policyBytes, err := os.ReadFile(*policyPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "read policy: %v\n", err)
		os.Exit(1)
	}
	inventoryBytes, err := os.ReadFile(*inventoryPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "read inventory: %v\n", err)
		os.Exit(1)
	}
	coverageBytes, err := os.ReadFile(*coveragePath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "read coverage: %v\n", err)
		os.Exit(1)
	}

	report, err := localizationcoverage.Validate(policyBytes, inventoryBytes, coverageBytes)
	if err != nil {
		fmt.Fprintf(os.Stderr, "LOCALIZATION_COVERAGE=FAIL: %v\n", err)
		os.Exit(1)
	}
	fmt.Printf(
		"LOCALIZATION_COVERAGE=PASS locale=zh-TW total=%d translated=%d approved_preserve=%d coverage_percent=100\n",
		report.Total,
		report.Translated,
		report.ApprovedPreserve,
	)
}
