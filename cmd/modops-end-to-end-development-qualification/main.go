package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/e2equalification"
)

func main() {
	event135Path := flag.String("event135-attestation", "", "path to Event135 capability/compatibility attestation document")
	event136InputPath := flag.String("event136-input", "", "path to Event136 batch-install planner input document")
	event136PlanPath := flag.String("event136-plan", "", "path to Event136 deterministic batch-install plan document")
	event137InputPath := flag.String("event137-input", "", "path to Event137 installer/generator contract input document")
	event137Path := flag.String("event137-contracts", "", "path to Event137 installer/generator contracts document")
	event138InputPath := flag.String("event138-input", "", "path to Event138 plugin/asset conflict input document")
	event138Path := flag.String("event138-surface", "", "path to Event138 plugin/asset conflict surface document")
	event139InputPath := flag.String("event139-input", "", "path to Event139 load-order candidate and patch-plan input document")
	event139Path := flag.String("event139-plan", "", "path to Event139 load-order candidate and patch-plan document")
	inputPath := flag.String("input", "", "path to Event140 end-to-end development qualification input document")
	flag.Parse()
	if *event135Path == "" || *event136InputPath == "" || *event136PlanPath == "" || *event137InputPath == "" || *event137Path == "" || *event138InputPath == "" || *event138Path == "" || *event139InputPath == "" || *event139Path == "" || *inputPath == "" {
		fmt.Fprintln(os.Stderr, "all Event135-Event140 control-document paths are required")
		os.Exit(2)
	}
	paths := []string{*event135Path, *event136InputPath, *event136PlanPath, *event137InputPath, *event137Path, *event138InputPath, *event138Path, *event139InputPath, *event139Path, *inputPath}
	raw := make([][]byte, len(paths))
	for i, path := range paths {
		b, err := readStableRegularFile(path)
		if err != nil {
			fail(err)
		}
		raw[i] = b
	}
	out, err := e2equalification.BuildFromRaw(raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7], raw[8], raw[9])
	if err != nil {
		fail(err)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(out); err != nil {
		fail(err)
	}
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func readStableRegularFile(path string) ([]byte, error) {
	pathInfo, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if pathInfo.Mode()&os.ModeSymlink != 0 || !pathInfo.Mode().IsRegular() {
		return nil, errors.New("control document must be a regular non-symlink file")
	}
	if pathInfo.Size() < 0 || pathInfo.Size() > int64(e2equalification.MaxControlDocumentBytes) {
		return nil, errors.New("control document exceeds byte limit")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	openedInfo, statErr := f.Stat()
	if statErr != nil {
		_ = f.Close()
		return nil, statErr
	}
	if !openedInfo.Mode().IsRegular() || !os.SameFile(pathInfo, openedInfo) || openedInfo.Size() != pathInfo.Size() {
		_ = f.Close()
		return nil, errors.New("control document identity changed before read")
	}
	b, readErr := io.ReadAll(io.LimitReader(f, int64(e2equalification.MaxControlDocumentBytes)+1))
	finalInfo, finalStatErr := f.Stat()
	closeErr := f.Close()
	if readErr != nil {
		return nil, readErr
	}
	if finalStatErr != nil {
		return nil, finalStatErr
	}
	if closeErr != nil {
		return nil, closeErr
	}
	if !os.SameFile(openedInfo, finalInfo) || finalInfo.Size() != openedInfo.Size() || int64(len(b)) != openedInfo.Size() {
		return nil, errors.New("control document identity or size changed during read")
	}
	if len(b) > e2equalification.MaxControlDocumentBytes {
		return nil, errors.New("control document exceeds byte limit")
	}
	return b, nil
}
