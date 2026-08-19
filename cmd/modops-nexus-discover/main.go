package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
}

func run() error {
	mode := flag.String("mode", "trending", "discovery mode: trending or updated")
	game := flag.String("game", nexusdiscovery.DefaultGameDomain, "Nexus Mods game domain")
	period := flag.String("period", string(nexusdiscovery.Period1Day), "updated mode period: 1d, 1w, or 1m")
	apiKeyEnv := flag.String("api-key-env", "NEXUSMODS_API_KEY", "environment variable containing the Nexus Mods API key; the key itself is never accepted as a flag")
	flag.Parse()

	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}
	if strings.TrimSpace(*apiKeyEnv) == "" {
		return fmt.Errorf("api-key-env must not be empty")
	}

	client := nexusdiscovery.NewClient()
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()

	var (
		result nexusdiscovery.Discovery
		err    error
	)
	switch strings.ToLower(strings.TrimSpace(*mode)) {
	case "trending":
		result, err = client.DiscoverTrending(ctx, strings.TrimSpace(*game))
	case "updated":
		apiKey := os.Getenv(*apiKeyEnv)
		result, err = client.DiscoverUpdated(ctx, strings.TrimSpace(*game), nexusdiscovery.UpdatedPeriod(strings.TrimSpace(*period)), apiKey)
	default:
		return fmt.Errorf("unsupported mode %q", *mode)
	}
	if err != nil {
		return err
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	return encoder.Encode(result)
}
