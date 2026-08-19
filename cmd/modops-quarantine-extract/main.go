package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/quarantineextract"
)

func main() {
	sealPath := flag.String("archive-seal", "", "path to Event105 quarantine archive seal JSON")
	quarantineRoot := flag.String("quarantine-root", "", "existing Event104/105 quarantine transaction root")
	stagingRoot := flag.String("staging-root", "", "new isolated staging root to create")
	maxEntries := flag.Int("max-entries-per-archive", 0, "maximum ZIP entries allowed in any one archive")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum uncompressed bytes allowed for any one staged file")
	maxArchiveBytes := flag.Int64("max-archive-expanded-bytes", 0, "maximum uncompressed bytes allowed for any one ZIP archive")
	maxTotalBytes := flag.Int64("max-total-expanded-bytes", 0, "maximum uncompressed bytes allowed across the complete extraction set")
	maxPathBytes := flag.Int("max-relative-path-bytes", 0, "maximum UTF-8 byte length allowed for an archive-relative path")
	maxRatio := flag.Int64("max-compression-ratio", 0, "maximum allowed uncompressed-to-compressed ratio for a ZIP entry")
	flag.Parse()

	if *sealPath == "" || *quarantineRoot == "" || *stagingRoot == "" || *maxEntries <= 0 || *maxFileBytes <= 0 || *maxArchiveBytes <= 0 || *maxTotalBytes <= 0 || *maxPathBytes <= 0 || *maxRatio <= 0 {
		fmt.Fprintln(os.Stderr, "archive-seal, quarantine-root, staging-root, and all extraction limits are required")
		os.Exit(2)
	}
	sealBytes, err := os.ReadFile(*sealPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event105 archive seal")
		os.Exit(1)
	}
	receipt, err := quarantineextract.Execute(sealBytes, quarantineextract.Options{
		QuarantineRoot:          *quarantineRoot,
		StagingRoot:             *stagingRoot,
		MaxEntriesPerArchive:    *maxEntries,
		MaxFileBytes:            *maxFileBytes,
		MaxArchiveExpandedBytes: *maxArchiveBytes,
		MaxTotalExpandedBytes:   *maxTotalBytes,
		MaxRelativePathBytes:    *maxPathBytes,
		MaxCompressionRatio:     *maxRatio,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "quarantine staging extraction failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(receipt); err != nil {
		fmt.Fprintln(os.Stderr, "encode quarantine staging extraction receipt")
		os.Exit(1)
	}
}
