package hashx

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"time"
)

func Bytes(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func String(s string) string {
	return Bytes([]byte(s))
}

func File(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// StableFileResult is a same-handle, before/after identity proof for a hashed
// regular file. It is intentionally small enough to embed in protected-state
// evidence without exposing file contents.
type StableFileResult struct {
	SHA256             string
	Size               int64
	Mode               os.FileMode
	ModTimeUnixNano    int64
	Attempts           int
	PathIdentityStable bool
}

// FileStable hashes a file while proving that the opened file and the path did
// not change during the read. The operation is retried when a concurrent writer
// is observed. It is not a substitute for an OS filesystem sandbox, but it
// prevents a mixed or path-swapped read from being accepted as a stable
// protected-state snapshot.
func FileStable(path string, retries int) (StableFileResult, error) {
	if retries < 1 {
		retries = 1
	}
	var last string
	for attempt := 1; attempt <= retries; attempt++ {
		result, retry, err := fileStableOnce(path, attempt)
		if err == nil && !retry {
			return result, nil
		}
		if err != nil {
			last = err.Error()
		} else {
			last = "file identity or metadata changed during hashing"
		}
		if attempt < retries {
			time.Sleep(time.Duration(attempt) * 10 * time.Millisecond)
		}
	}
	if last == "" {
		last = "file did not produce a stable snapshot"
	}
	return StableFileResult{}, errors.New(last)
}

func fileStableOnce(path string, attempt int) (StableFileResult, bool, error) {
	var result StableFileResult
	f, err := os.Open(path)
	if err != nil {
		return result, false, err
	}
	defer f.Close()

	before, err := f.Stat()
	if err != nil {
		return result, false, err
	}
	if !before.Mode().IsRegular() {
		return result, false, fmt.Errorf("not a regular file: %s", path)
	}

	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return result, false, err
	}
	after, err := f.Stat()
	if err != nil {
		return result, false, err
	}
	pathAfter, err := os.Lstat(path)
	if err != nil {
		return result, false, err
	}

	stable := os.SameFile(before, after) && os.SameFile(after, pathAfter) &&
		before.Size() == after.Size() &&
		before.ModTime().UnixNano() == after.ModTime().UnixNano() &&
		before.Mode() == after.Mode()
	if !stable {
		return result, true, nil
	}
	result = StableFileResult{
		SHA256:             hex.EncodeToString(h.Sum(nil)),
		Size:               after.Size(),
		Mode:               after.Mode(),
		ModTimeUnixNano:    after.ModTime().UnixNano(),
		Attempts:           attempt,
		PathIdentityStable: true,
	}
	return result, false, nil
}
