package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/contentdisposition"
)

func main() {
	inventoryPath := flag.String("inventory", "", "path to Event108 staged content inventory JSON")
	reviewPath := flag.String("review", "", "path to Event109 content review JSON")
	flag.Parse()

	if *inventoryPath == "" || *reviewPath == "" {
		fmt.Fprintln(os.Stderr, "inventory and review are required")
		os.Exit(2)
	}
	inventoryBytes, err := os.ReadFile(*inventoryPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event108 staged content inventory")
		os.Exit(1)
	}
	reviewBytes, err := os.ReadFile(*reviewPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event109 content review")
		os.Exit(1)
	}
	result, err := contentdisposition.Build(inventoryBytes, reviewBytes)
	if err != nil {
		fmt.Fprintf(os.Stderr, "content disposition failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event109 reviewed content disposition")
		os.Exit(1)
	}
}
