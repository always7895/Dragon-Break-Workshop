package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/payloadadmission"
)

func main() {
	dispositionPath := flag.String("reviewed-disposition", "", "path to Event109 reviewed content disposition JSON")
	flag.Parse()
	if *dispositionPath == "" {
		fmt.Fprintln(os.Stderr, "reviewed-disposition is required")
		os.Exit(2)
	}
	bytes, err := os.ReadFile(*dispositionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event109 reviewed content disposition")
		os.Exit(1)
	}
	result, err := payloadadmission.Build(bytes)
	if err != nil {
		fmt.Fprintf(os.Stderr, "payload admission failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event110 payload admission")
		os.Exit(1)
	}
}
