package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func main() {
	runtimeAuditPath := flag.String("runtime-surface-audit", "", "path to Event121 runtime surface audit JSON")
	destinationRoot := flag.String("destination-root", "", "existing isolated development materialized destination root")
	maxPluginCount := flag.Int("max-plugin-count", 0, "maximum Skyrim plugin files allowed")
	maxPluginBytes := flag.Int64("max-plugin-bytes", 0, "maximum bytes allowed for any one Skyrim plugin")
	maxTotalPluginBytes := flag.Int64("max-total-plugin-bytes", 0, "maximum bytes allowed across all Skyrim plugins")
	maxTES4HeaderBytes := flag.Int64("max-tes4-header-bytes", 0, "maximum TES4 header payload bytes allowed per plugin")
	maxMastersPerPlugin := flag.Int("max-masters-per-plugin", 0, "maximum MAST references allowed per plugin")
	flag.Parse()

	if *runtimeAuditPath == "" || *destinationRoot == "" || *maxPluginCount <= 0 || *maxPluginBytes <= 0 || *maxTotalPluginBytes <= 0 || *maxTES4HeaderBytes <= 0 || *maxMastersPerPlugin <= 0 {
		fmt.Fprintln(os.Stderr, "runtime-surface-audit, destination-root, and all verification limits are required")
		os.Exit(2)
	}
	auditBytes, err := os.ReadFile(*runtimeAuditPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event121 runtime surface audit")
		os.Exit(1)
	}
	surface, err := plugindependency.Inspect(auditBytes, plugindependency.Options{
		DestinationRoot:     *destinationRoot,
		MaxPluginCount:      *maxPluginCount,
		MaxPluginBytes:      *maxPluginBytes,
		MaxTotalPluginBytes: *maxTotalPluginBytes,
		MaxTES4HeaderBytes:  *maxTES4HeaderBytes,
		MaxMastersPerPlugin: *maxMastersPerPlugin,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "plugin dependency audit failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(surface); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event122 plugin dependency surface")
		os.Exit(1)
	}
}
