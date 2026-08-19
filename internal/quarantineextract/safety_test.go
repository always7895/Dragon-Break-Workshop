package quarantineextract

import (
	"archive/zip"
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestExecuteRejectsTraversalBeforeCreatingStagingRoot(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{{Name: "../escape.txt", Data: []byte("no"), Method: zip.Store}})
	stagingRoot := filepath.Join(root, "staging")

	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), defaultOptions(quarantineRoot, stagingRoot))
	if !errors.Is(err, ErrUnsafeArchivePath) {
		t.Fatalf("expected unsafe path error, got %v", err)
	}
	if _, statErr := os.Stat(stagingRoot); !errors.Is(statErr, os.ErrNotExist) {
		t.Fatalf("staging root must not be created on preflight failure: %v", statErr)
	}
	if _, statErr := os.Stat(filepath.Join(root, "escape.txt")); !errors.Is(statErr, os.ErrNotExist) {
		t.Fatalf("path traversal target was created: %v", statErr)
	}
}

func TestExecuteRejectsSymlinkEntry(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{{
		Name:   "Data/link",
		Data:   []byte("target"),
		Mode:   os.ModeSymlink | 0o777,
		Method: zip.Store,
	}})
	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), defaultOptions(quarantineRoot, filepath.Join(root, "staging")))
	if !errors.Is(err, ErrUnsafeArchivePath) {
		t.Fatalf("expected unsafe path error, got %v", err)
	}
}

func TestExecuteRejectsWindowsCaseCollision(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{
		{Name: "Data/File.txt", Data: []byte("a"), Method: zip.Store},
		{Name: "data/file.TXT", Data: []byte("b"), Method: zip.Store},
	})
	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), defaultOptions(quarantineRoot, filepath.Join(root, "staging")))
	if !errors.Is(err, ErrArchiveCollision) {
		t.Fatalf("expected collision error, got %v", err)
	}
}

func TestExecuteRejectsWindowsReservedName(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{{Name: "Data/CON.txt", Data: []byte("x"), Method: zip.Store}})
	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), defaultOptions(quarantineRoot, filepath.Join(root, "staging")))
	if !errors.Is(err, ErrUnsafeArchivePath) {
		t.Fatalf("expected unsafe path error, got %v", err)
	}
}

func TestExecuteRejectsExcessiveCompressionRatio(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{{
		Name:   "Data/repeated.bin",
		Data:   bytes.Repeat([]byte("A"), 256*1024),
		Method: zip.Deflate,
	}})
	options := defaultOptions(quarantineRoot, filepath.Join(root, "staging"))
	options.MaxCompressionRatio = 2
	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), options)
	if !errors.Is(err, ErrExpansionLimitExceeded) {
		t.Fatalf("expected expansion limit error, got %v", err)
	}
}
