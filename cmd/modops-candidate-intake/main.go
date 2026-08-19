package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/candidateintake"
	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
}

func run() error {
	discoveryPath := flag.String("discovery", "", "path to an Event98 discovery JSON document")
	enrichmentPath := flag.String("enrichment", "", "path to an Event99 reviewed enrichment JSON document")
	flag.Parse()
	if flag.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *discoveryPath == "" || *enrichmentPath == "" {
		return errors.New("both --discovery and --enrichment are required")
	}

	var discovery nexusdiscovery.Discovery
	if err := readJSON(*discoveryPath, &discovery); err != nil {
		return fmt.Errorf("read discovery: %w", err)
	}
	var enrichments candidateintake.EnrichmentSet
	if err := readJSON(*enrichmentPath, &enrichments); err != nil {
		return fmt.Errorf("read enrichment: %w", err)
	}

	result, err := candidateintake.Promote(discovery, enrichments)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	return encoder.Encode(result)
}

func readJSON(path string, target any) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	decoder := json.NewDecoder(file)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return err
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		if err == nil {
			return errors.New("multiple JSON values are not allowed")
		}
		return err
	}
	return nil
}
