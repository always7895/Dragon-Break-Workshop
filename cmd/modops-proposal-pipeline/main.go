package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/proposalpipeline"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
}

func run() error {
	hardwarePath := flag.String("hardware", "", "path to an Event96 hardware capability profile JSON document")
	intakePath := flag.String("intake", "", "path to an Event99 candidate intake result JSON document")
	requestPath := flag.String("request", "", "path to an Event97 plan request JSON document")
	flag.Parse()
	if flag.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *hardwarePath == "" || *intakePath == "" || *requestPath == "" {
		return errors.New("--hardware, --intake, and --request are required")
	}

	hardwareBytes, err := os.ReadFile(*hardwarePath)
	if err != nil {
		return fmt.Errorf("read hardware profile: %w", err)
	}
	intakeBytes, err := os.ReadFile(*intakePath)
	if err != nil {
		return fmt.Errorf("read candidate intake: %w", err)
	}
	requestBytes, err := os.ReadFile(*requestPath)
	if err != nil {
		return fmt.Errorf("read plan request: %w", err)
	}

	result, err := proposalpipeline.Build(hardwareBytes, intakeBytes, requestBytes)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	return encoder.Encode(result)
}
