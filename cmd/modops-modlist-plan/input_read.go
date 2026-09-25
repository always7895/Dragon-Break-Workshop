package main

import (
	"fmt"
	"io"
	"os"
)

const maxPlanInputBytes int64 = 16 << 20

// readPlanInputBytes reads at most limit bytes from r. It buffers at most
// limit+1 bytes and returns at most limit bytes. limit must be within
// 0..maxPlanInputBytes; more than limit bytes or a read error is reported
// as an error; otherwise the exact bytes are preserved.
func readPlanInputBytes(r io.Reader, limit int64) ([]byte, error) {
	if limit < 0 || limit > maxPlanInputBytes {
		return nil, fmt.Errorf("input limit %d out of range 0..%d", limit, maxPlanInputBytes)
	}
	data, err := io.ReadAll(io.LimitReader(r, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, fmt.Errorf("input exceeds limit: %d bytes > %d", len(data), limit)
	}
	return data, nil
}

// readPlanInputFile opens path and reads at most limit bytes, wrapping any
// error with the file path.
func readPlanInputFile(path string, limit int64) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("open plan input %s: %w", path, err)
	}
	defer f.Close()

	data, err := readPlanInputBytes(f, limit)
	if err != nil {
		return nil, fmt.Errorf("read plan input %s: %w", path, err)
	}
	return data, nil
}
