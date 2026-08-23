package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/batchinstallplanner"
)

func main() {
	event134Path := flag.String("event134-index", "", "path to Event134 work-product/evidence index document")
	event135Path := flag.String("event135-attestation", "", "path to Event135 capability/compatibility attestation document")
	inputPath := flag.String("input", "", "path to Event136 deterministic batch-install planner input document")
	flag.Parse()
	if *event134Path == "" || *event135Path == "" || *inputPath == "" {
		fmt.Fprintln(os.Stderr, "--event134-index, --event135-attestation and --input are required")
		os.Exit(2)
	}
	event134Raw, err := readStableRegularFile(*event134Path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	event135Raw, err := readStableRegularFile(*event135Path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	inputRaw, err := readStableRegularFile(*inputPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	out, err := batchinstallplanner.BuildFromRaw(event134Raw, event135Raw, inputRaw)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(out); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func readStableRegularFile(path string) ([]byte, error) {
	pathInfo, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if pathInfo.Mode()&os.ModeSymlink != 0 || !pathInfo.Mode().IsRegular() {
		return nil, errors.New("control document must be a regular non-symlink file")
	}
	if pathInfo.Size() < 0 || pathInfo.Size() > int64(batchinstallplanner.MaxControlDocumentBytes) {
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
	b, readErr := io.ReadAll(io.LimitReader(f, int64(batchinstallplanner.MaxControlDocumentBytes)+1))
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
	if len(b) > batchinstallplanner.MaxControlDocumentBytes {
		return nil, errors.New("control document exceeds byte limit")
	}
	return b, nil
}
