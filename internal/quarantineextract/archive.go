package quarantineextract

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

func inspectZIP(archivePath string, entry quarantineverify.Entry, options Options) (archivePlan, error) {
	file, reader, err := openVerifiedZIP(archivePath, entry.SizeBytes, entry.SHA256)
	if err != nil {
		return archivePlan{}, err
	}
	defer file.Close()

	if len(reader.File) == 0 || len(reader.File) > options.MaxEntriesPerArchive {
		return archivePlan{}, ErrExpansionLimitExceeded
	}

	seen := make(map[string]bool, len(reader.File))
	kind := make(map[string]bool, len(reader.File)) // true means directory
	files := make([]filePlan, 0, len(reader.File))
	var archiveExpanded int64

	for _, item := range reader.File {
		isDir := item.FileInfo().IsDir()
		relative, err := normalizeArchivePath(item.Name, isDir, options.MaxRelativePathBytes)
		if err != nil {
			return archivePlan{}, err
		}
		key := strings.ToLower(relative)
		if seen[key] {
			return archivePlan{}, fmt.Errorf("%w: %q", ErrArchiveCollision, relative)
		}
		if collidesWithParentOrChild(key, isDir, kind) {
			return archivePlan{}, fmt.Errorf("%w: %q", ErrArchiveCollision, relative)
		}
		seen[key] = true
		kind[key] = isDir

		mode := item.Mode()
		if mode&os.ModeSymlink != 0 {
			return archivePlan{}, fmt.Errorf("%w: symlink %q", ErrUnsafeArchivePath, relative)
		}
		if !isDir && mode.Type() != 0 && !mode.IsRegular() {
			return archivePlan{}, fmt.Errorf("%w: special file %q", ErrUnsafeArchivePath, relative)
		}
		if item.NonUTF8 {
			return archivePlan{}, fmt.Errorf("%w: non-UTF-8 name %q", ErrUnsafeArchivePath, relative)
		}
		if item.Flags&0x1 != 0 {
			return archivePlan{}, fmt.Errorf("%w: encrypted ZIP entry %q", ErrUnsafeArchivePath, relative)
		}
		if isDir {
			if item.UncompressedSize64 != 0 {
				return archivePlan{}, fmt.Errorf("%w: directory with payload %q", ErrUnsafeArchivePath, relative)
			}
			continue
		}
		if item.Method != zip.Store && item.Method != zip.Deflate {
			return archivePlan{}, fmt.Errorf("%w: unsupported ZIP method for %q", ErrUnsafeArchivePath, relative)
		}
		if item.UncompressedSize64 > uint64(math.MaxInt64) || item.CompressedSize64 > uint64(math.MaxInt64) {
			return archivePlan{}, ErrExpansionLimitExceeded
		}
		uncompressed := int64(item.UncompressedSize64)
		compressed := int64(item.CompressedSize64)
		if uncompressed > options.MaxFileBytes {
			return archivePlan{}, ErrExpansionLimitExceeded
		}
		if archiveExpanded > options.MaxArchiveExpandedBytes-uncompressed {
			return archivePlan{}, ErrExpansionLimitExceeded
		}
		archiveExpanded += uncompressed
		if uncompressed > 0 {
			if compressed <= 0 {
				return archivePlan{}, ErrExpansionLimitExceeded
			}
			if compressed <= math.MaxInt64/options.MaxCompressionRatio && uncompressed > compressed*options.MaxCompressionRatio {
				return archivePlan{}, ErrExpansionLimitExceeded
			}
		}
		files = append(files, filePlan{
			RelativePath: relative,
			SizeBytes:    uncompressed,
			Compressed:   compressed,
			Method:       item.Method,
		})
	}

	if len(files) == 0 {
		return archivePlan{}, errors.New("ZIP archive contains no regular files")
	}
	sort.Slice(files, func(i, j int) bool { return files[i].RelativePath < files[j].RelativePath })
	return archivePlan{Seal: entry, Files: files, Bytes: archiveExpanded}, nil
}

func collidesWithParentOrChild(key string, isDir bool, kind map[string]bool) bool {
	for parent := path.Dir(key); parent != "." && parent != "/"; parent = path.Dir(parent) {
		if dir, exists := kind[parent]; exists && !dir {
			return true
		}
	}
	if !isDir {
		prefix := key + "/"
		for existing := range kind {
			if strings.HasPrefix(existing, prefix) {
				return true
			}
		}
	}
	return false
}

func extractZIP(quarantineRoot, stagingRoot string, planned archivePlan, options Options) (ArchiveEntry, error) {
	archivePath, err := safeJoin(quarantineRoot, planned.Seal.FinalRelativePath)
	if err != nil {
		return ArchiveEntry{}, err
	}
	file, reader, err := openVerifiedZIP(archivePath, planned.Seal.SizeBytes, planned.Seal.SHA256)
	if err != nil {
		return ArchiveEntry{}, fmt.Errorf("%w: %v", ErrArchiveIdentityDrift, err)
	}
	defer file.Close()

	actual := make(map[string]*zip.File, len(reader.File))
	for _, item := range reader.File {
		isDir := item.FileInfo().IsDir()
		relative, err := normalizeArchivePath(item.Name, isDir, options.MaxRelativePathBytes)
		if err != nil {
			return ArchiveEntry{}, ErrArchiveIdentityDrift
		}
		key := strings.ToLower(relative)
		if _, exists := actual[key]; exists {
			return ArchiveEntry{}, ErrArchiveIdentityDrift
		}
		actual[key] = item
	}
	for _, expected := range planned.Files {
		item, ok := actual[strings.ToLower(expected.RelativePath)]
		if !ok || item.FileInfo().IsDir() || item.UncompressedSize64 != uint64(expected.SizeBytes) || item.CompressedSize64 != uint64(expected.Compressed) || item.Method != expected.Method {
			return ArchiveEntry{}, ErrArchiveIdentityDrift
		}
	}

	artifactRoot := filepath.Join(stagingRoot, planned.Seal.ArtifactKey)
	if err := os.Mkdir(artifactRoot, 0o700); err != nil {
		return ArchiveEntry{}, errors.New("create artifact staging root")
	}

	files := make([]FileEntry, 0, len(planned.Files))
	var extractedBytes int64
	for _, expected := range planned.Files {
		item := actual[strings.ToLower(expected.RelativePath)]
		destination, err := safeJoin(artifactRoot, filepath.FromSlash(expected.RelativePath))
		if err != nil {
			return ArchiveEntry{}, err
		}
		if err := os.MkdirAll(filepath.Dir(destination), 0o700); err != nil {
			return ArchiveEntry{}, errors.New("create staging directory")
		}
		out, err := os.OpenFile(destination, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err != nil {
			return ArchiveEntry{}, errors.New("create staged file")
		}
		source, err := item.Open()
		if err != nil {
			_ = out.Close()
			return ArchiveEntry{}, errors.New("open ZIP entry")
		}
		hash := sha256.New()
		written, copyErr := io.Copy(io.MultiWriter(out, hash), io.LimitReader(source, options.MaxFileBytes+1))
		closeSourceErr := source.Close()
		syncErr := out.Sync()
		closeOutErr := out.Close()
		if copyErr != nil || closeSourceErr != nil || syncErr != nil || closeOutErr != nil {
			return ArchiveEntry{}, errors.New("extract staged file")
		}
		if written != expected.SizeBytes || written > options.MaxFileBytes {
			return ArchiveEntry{}, ErrArchiveIdentityDrift
		}
		extractedBytes += written
		files = append(files, FileEntry{
			RelativePath: expected.RelativePath,
			SizeBytes:    written,
			SHA256:       strings.ToUpper(hex.EncodeToString(hash.Sum(nil))),
		})
	}

	return ArchiveEntry{
		CandidateID:         planned.Seal.CandidateID,
		GameScopedID:        planned.Seal.GameScopedID,
		FileID:              planned.Seal.FileID,
		ArtifactKey:         planned.Seal.ArtifactKey,
		ArchiveSHA256:       planned.Seal.SHA256,
		ArchiveSizeBytes:    planned.Seal.SizeBytes,
		StagingRelativeRoot: planned.Seal.ArtifactKey,
		Files:               files,
		ExtractedFileCount:  len(files),
		ExtractedBytes:      extractedBytes,
	}, nil
}

func openVerifiedZIP(archivePath string, expectedSize int64, expectedSHA string) (*os.File, *zip.Reader, error) {
	info, err := os.Lstat(archivePath)
	if err != nil {
		return nil, nil, errors.New("inspect quarantine archive")
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() || info.Size() != expectedSize {
		return nil, nil, ErrArchiveIdentityDrift
	}
	file, err := os.Open(archivePath)
	if err != nil {
		return nil, nil, errors.New("open quarantine archive")
	}
	hash := sha256.New()
	written, err := io.Copy(hash, file)
	if err != nil {
		_ = file.Close()
		return nil, nil, errors.New("hash quarantine archive")
	}
	if written != expectedSize || strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != expectedSHA {
		_ = file.Close()
		return nil, nil, ErrArchiveIdentityDrift
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		_ = file.Close()
		return nil, nil, errors.New("rewind quarantine archive")
	}
	reader, err := zip.NewReader(file, expectedSize)
	if err != nil {
		_ = file.Close()
		return nil, nil, errors.New("open ZIP central directory")
	}
	return file, reader, nil
}
