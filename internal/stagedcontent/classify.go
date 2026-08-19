package stagedcontent

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"
)

func classify(relative string, peMagic bool) (category string, executableExtension bool, installerControl bool, manualReview bool, err error) {
	lower := strings.ToLower(relative)
	ext := strings.ToLower(path.Ext(lower))
	executableExtension = ext == ".dll" || ext == ".exe" || ext == ".scr" || ext == ".asi"
	if executableExtension && !peMagic {
		return "", true, false, true, ErrExecutableMagicMismatch
	}
	installerControl = lower == "fomod/moduleconfig.xml" || lower == "fomod/info.xml" || strings.HasSuffix(lower, "/fomod/moduleconfig.xml") || strings.HasSuffix(lower, "/fomod/info.xml")
	if peMagic {
		return CategoryNativePE, executableExtension, installerControl, true, nil
	}
	if installerControl {
		return CategoryInstallerControl, executableExtension, true, true, nil
	}
	switch ext {
	case ".esp", ".esm", ".esl":
		return CategoryGamePlugin, executableExtension, false, false, nil
	case ".pex":
		return CategoryPapyrusScript, executableExtension, false, false, nil
	case ".bsa", ".ba2":
		return CategoryGameArchive, executableExtension, false, false, nil
	case ".nif", ".dds", ".hkx", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".swf":
		return CategoryGameAsset, executableExtension, false, false, nil
	case ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".py":
		return CategoryHostScript, executableExtension, false, true, nil
	case ".msi", ".jar", ".reg", ".lnk", ".url":
		return CategoryHostPackage, executableExtension, false, true, nil
	case ".ini", ".json", ".toml", ".yaml", ".yml", ".xml", ".cfg":
		return CategoryConfigMetadata, executableExtension, false, false, nil
	case ".txt", ".md", ".rtf", ".pdf":
		return CategoryDocumentation, executableExtension, false, false, nil
	default:
		return CategoryUnknown, executableExtension, false, true, nil
	}
}

func countCategories(entries []EntryInventory) (nativePE, gamePlugins, installerControls, hostScripts, hostPackages, unknown, manualReview int) {
	for _, entry := range entries {
		for _, file := range entry.Files {
			switch file.Category {
			case CategoryNativePE:
				nativePE++
			case CategoryGamePlugin:
				gamePlugins++
			case CategoryInstallerControl:
				installerControls++
			case CategoryHostScript:
				hostScripts++
			case CategoryHostPackage:
				hostPackages++
			case CategoryUnknown:
				unknown++
			}
			if file.ManualReviewRequired {
				manualReview++
			}
		}
	}
	return nativePE, gamePlugins, installerControls, hostScripts, hostPackages, unknown, manualReview
}

func safeSlashRelative(value string) bool {
	if value == "" || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." {
			return false
		}
	}
	return true
}

func validUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func requireUnredirected(full string) error {
	absolute, err := filepath.Abs(full)
	if err != nil {
		return ErrStagingPathRedirect
	}
	originalInfo, err := os.Lstat(absolute)
	if err != nil || originalInfo.Mode()&(os.ModeSymlink|os.ModeIrregular) != 0 {
		return ErrStagingPathRedirect
	}
	resolved, err := filepath.EvalSymlinks(absolute)
	if err != nil {
		return ErrStagingPathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(originalInfo, resolvedInfo) {
		return ErrStagingPathRedirect
	}
	return nil
}

func inspectFile(filename string) (string, bool, error) {
	file, err := os.Open(filename)
	if err != nil {
		return "", false, err
	}
	defer file.Close()

	hash := sha256.New()
	prefix := make([]byte, 2)
	n, readErr := io.ReadFull(file, prefix)
	if readErr != nil && !errors.Is(readErr, io.EOF) && !errors.Is(readErr, io.ErrUnexpectedEOF) {
		return "", false, readErr
	}
	if n > 0 {
		_, _ = hash.Write(prefix[:n])
	}
	if _, err := io.Copy(hash, file); err != nil {
		return "", false, err
	}
	peMagic := n == 2 && prefix[0] == 'M' && prefix[1] == 'Z'
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), peMagic, nil
}

func inventorySHA256(entries []EntryInventory) string {
	hash := sha256.New()
	for _, entry := range entries {
		hashField(hash, entry.CandidateID)
		hashField(hash, strconv.FormatInt(entry.GameScopedID, 10))
		hashField(hash, strconv.FormatInt(entry.FileID, 10))
		hashField(hash, entry.ArtifactKey)
		for _, file := range entry.Files {
			hashField(hash, file.RelativePath)
			hashField(hash, strconv.FormatInt(file.SizeBytes, 10))
			hashField(hash, file.SHA256)
			hashField(hash, file.Category)
			hashField(hash, strconv.FormatBool(file.PEMagicPresent))
			hashField(hash, strconv.FormatBool(file.ExecutableExtension))
			hashField(hash, strconv.FormatBool(file.InstallerControlFile))
			hashField(hash, strconv.FormatBool(file.ManualReviewRequired))
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func hashField(hash io.Writer, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
}
