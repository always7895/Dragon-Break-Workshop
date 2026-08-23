package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func main() {
	inputPath := flag.String("input", "", "path to Event134 input control document")
	flag.Parse()
	if *inputPath == "" {
		fmt.Fprintln(os.Stderr, "--input is required")
		os.Exit(2)
	}

	pathInfo, err := os.Lstat(*inputPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if pathInfo.Mode()&os.ModeSymlink != 0 || !pathInfo.Mode().IsRegular() {
		fmt.Fprintln(os.Stderr, "input control document must be a regular non-symlink file")
		os.Exit(1)
	}
	if pathInfo.Size() < 0 || pathInfo.Size() > int64(workproductindex.MaxControlDocumentBytes) {
		fmt.Fprintln(os.Stderr, "input control document exceeds byte limit")
		os.Exit(1)
	}
	f, err := os.Open(*inputPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	b, readErr := io.ReadAll(io.LimitReader(f, int64(workproductindex.MaxControlDocumentBytes)+1))
	closeErr := f.Close()
	if readErr != nil {
		fmt.Fprintln(os.Stderr, readErr)
		os.Exit(1)
	}
	if closeErr != nil {
		fmt.Fprintln(os.Stderr, closeErr)
		os.Exit(1)
	}
	if len(b) > workproductindex.MaxControlDocumentBytes {
		fmt.Fprintln(os.Stderr, "input control document exceeds byte limit")
		os.Exit(1)
	}
	out, err := workproductindex.BuildBytes(b, workproductindex.DefaultOptions())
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
