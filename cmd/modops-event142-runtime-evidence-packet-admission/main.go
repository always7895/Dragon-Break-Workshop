package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/modexpansion"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	handoffPath := flag.String("handoff", "", "Event142 validated future-runtime-evidence handoff JSON")
	packetPath := flag.String("packet", "", "Event142 future runtime evidence packet JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	handoff, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceHandoff](*handoffPath)
	if err != nil {
		return fmt.Errorf("runtime evidence handoff input: %w", err)
	}
	packet, err := modexpansion.ReadStrictJSONFile[modexpansion.FutureRuntimeEvidencePacket](*packetPath)
	if err != nil {
		return fmt.Errorf("future runtime evidence packet input: %w", err)
	}
	admission, err := modexpansion.AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(admission, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 runtime evidence packet admission: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
