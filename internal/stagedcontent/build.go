package stagedcontent

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

func Build(stagingSealBytes []byte, options Options) (Inventory, error) {
	if len(stagingSealBytes) == 0 || strings.TrimSpace(options.StagingRoot) == "" {
		return Inventory{}, ErrInvalidStagingSeal
	}
	if options.MaxFileCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Inventory{}, ErrInventoryLimit
	}

	seal, err := decodeSeal(stagingSealBytes)
	if err != nil {
		return Inventory{}, err
	}
	if err := validateSealBoundary(seal, options); err != nil {
		return Inventory{}, err
	}

	root, err := filepath.Abs(options.StagingRoot)
	if err != nil {
		return Inventory{}, ErrUnsafeStagingSeal
	}
	root = filepath.Clean(root)
	rootInfo, err := os.Lstat(root)
	if err != nil || !rootInfo.IsDir() || rootInfo.Mode()&os.ModeSymlink != 0 {
		return Inventory{}, ErrUnsafeStagingSeal
	}
	if err := requireUnredirected(root); err != nil {
		return Inventory{}, err
	}

	expectedFiles, expectedDirs, totalExpected, err := buildExpected(seal, options)
	if err != nil {
		return Inventory{}, err
	}

	classified := make(map[string]FileInventory, len(expectedFiles))
	seen := make(map[string]bool, len(expectedFiles))
	var verifiedBytes int64
	verifiedCount := 0
	err = filepath.WalkDir(root, func(full string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return ErrStagingIdentityDrift
		}
		rel, err := filepath.Rel(root, full)
		if err != nil {
			return ErrUnsafeStagingSeal
		}
		if rel == "." {
			return nil
		}
		rel = filepath.ToSlash(rel)
		info, err := entry.Info()
		if err != nil {
			return ErrStagingIdentityDrift
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return ErrStagingPathRedirect
		}
		if err := requireUnredirected(full); err != nil {
			return err
		}
		if entry.IsDir() {
			if !expectedDirs[rel] {
				return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
			}
			return nil
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
		}
		expected, ok := expectedFiles[rel]
		if !ok {
			return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
		}
		if seen[rel] {
			return fmt.Errorf("%w: duplicate %s", ErrUnexpectedStagingEntry, rel)
		}
		if info.Size() != expected.SizeBytes || info.Size() > options.MaxFileBytes {
			return fmt.Errorf("%w: %s", ErrStagingIdentityDrift, rel)
		}
		verifiedBytes += info.Size()
		verifiedCount++
		if verifiedCount > options.MaxFileCount || verifiedBytes > options.MaxTotalBytes {
			return ErrInventoryLimit
		}
		digest, peMagic, err := inspectFile(full)
		if err != nil || digest != expected.SHA256 {
			return fmt.Errorf("%w: %s", ErrStagingIdentityDrift, rel)
		}
		logicalRel, ok := logicalRelativePath(seal, rel)
		if !ok {
			return ErrUnsafeStagingSeal
		}
		category, executableExtension, installerControl, manualReview, err := classify(logicalRel, peMagic)
		if err != nil {
			return fmt.Errorf("%w: %s", err, logicalRel)
		}
		classified[rel] = FileInventory{
			RelativePath:         logicalRel,
			SizeBytes:            info.Size(),
			SHA256:               digest,
			Category:             category,
			PEMagicPresent:       peMagic,
			ExecutableExtension:  executableExtension,
			InstallerControlFile: installerControl,
			ManualReviewRequired: manualReview,
		}
		seen[rel] = true
		return nil
	})
	if err != nil {
		return Inventory{}, err
	}
	if verifiedCount != len(expectedFiles) || verifiedBytes != totalExpected {
		return Inventory{}, ErrStagingIdentityDrift
	}
	for rel := range expectedFiles {
		if !seen[rel] {
			return Inventory{}, fmt.Errorf("%w: missing %s", ErrStagingIdentityDrift, rel)
		}
	}

	entries := make([]EntryInventory, 0, len(seal.Entries))
	for _, source := range seal.Entries {
		files := make([]FileInventory, 0, len(source.Files))
		for _, file := range source.Files {
			key := path.Join(source.StagingRelativeRoot, file.RelativePath)
			inventoryFile, ok := classified[key]
			if !ok {
				return Inventory{}, ErrStagingIdentityDrift
			}
			files = append(files, inventoryFile)
		}
		sort.Slice(files, func(i, j int) bool { return files[i].RelativePath < files[j].RelativePath })
		entries = append(entries, EntryInventory{
			CandidateID:         source.CandidateID,
			GameScopedID:        source.GameScopedID,
			FileID:              source.FileID,
			ArtifactKey:         source.ArtifactKey,
			StagingRelativeRoot: source.StagingRelativeRoot,
			Files:               files,
		})
	}
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].CandidateID != entries[j].CandidateID {
			return entries[i].CandidateID < entries[j].CandidateID
		}
		return entries[i].FileID < entries[j].FileID
	})

	nativePE, gamePlugins, installerControls, hostScripts, hostPackages, unknown, manualReview := countCategories(entries)
	sealHash := sha256.Sum256(stagingSealBytes)
	return Inventory{
		SchemaVersion:                         SchemaVersion,
		Provider:                              seal.Provider,
		GameDomain:                            seal.GameDomain,
		StagingTreeSealSHA256:                 strings.ToUpper(hex.EncodeToString(sealHash[:])),
		SourceStagingTreeSHA256:               seal.StagingTreeSHA256,
		Entries:                               entries,
		VerifiedFileCount:                     verifiedCount,
		VerifiedBytes:                         verifiedBytes,
		NativePEFileCount:                     nativePE,
		GamePluginFileCount:                   gamePlugins,
		InstallerControlFileCount:             installerControls,
		HostScriptFileCount:                   hostScripts,
		HostPackageFileCount:                  hostPackages,
		UnknownFileCount:                      unknown,
		ManualReviewFileCount:                 manualReview,
		ContentInventorySHA256:                inventorySHA256(entries),
		ExactCoverageVerified:                 true,
		FileIdentityRechecked:                 true,
		NativePEMagicChecked:                  true,
		ExecutableExtensionConsistencyChecked: true,
		InstallerControlMetadataChecked:       true,
		FilesystemReadsMade:                   true,
		FilesystemWritesMade:                  false,
		ProviderCallsMade:                     false,
		NetworkCallsMade:                      false,
		Installation:                          false,
		FormalProfileWrite:                    false,
		ModActivation:                         false,
		LOOTApply:                             false,
		LoadOrderApply:                        false,
		CloudAutomaticInvocation:              false,
	}, nil
}
