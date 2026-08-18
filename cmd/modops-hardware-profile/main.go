package main

import (
	"encoding/json"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

func main() {
	profile, err := hardwareprofile.Collect()
	if err != nil {
		if profile.SchemaVersion != "" {
			_ = json.NewEncoder(os.Stdout).Encode(profile)
		}
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(profile); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
