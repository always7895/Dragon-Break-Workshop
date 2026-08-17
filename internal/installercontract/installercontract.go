package installercontract

import (
	"bytes"
	"fmt"
	"os"
	"regexp"
	"strings"
)

var unsafeForeachInBracket = regexp.MustCompile(`(?i)\bforeach\s*\([^\r\n)]*\bin\[`)

// ValidateTemplate checks the source installer contract without executing PowerShell.
func ValidateTemplate(path string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	text := string(bytes.TrimPrefix(data, []byte{0xEF, 0xBB, 0xBF}))
	for _, marker := range []string{
		"[IO.Compression.ZipFile]",
		"$unixEntryType -ne 0x4000",
		"$unixEntryType -ne 0x8000",
		"CreateNew",
		"MAX_EXTRACTED_PATH_LENGTH",
		"EXTERNAL_ATTRIBUTES_SIGNED_INT32_REINTERPRETATION=PASS",
		"SECURE_EXTRACTION_PREFLIGHT=PASS",
		"DOTNET_ZIPARCHIVE_SECURE_PREFLIGHT_EXISTING_EXACT_RUNTIME",
		"V431_FINAL_EXACT_PARENT_LOCK=PASS",
		"TRANSACTION_NOT_AUTORUN=true",
		"REAL_MO2_WRITE_ATTEMPTED=false",
		"PERMANENT_MOD_INSTALL_ATTEMPTED=false",
		"FORMAL_PROFILE_WRITE_ATTEMPTED=false",
		"CLOUD_AUTOMATIC_INVOCATION=false",
	} {
		if !strings.Contains(text, marker) {
			return fmt.Errorf("installer marker missing: %s", marker)
		}
	}
	for _, forbidden := range []string{
		"ExternalAttributes -band 0xF0000000",
		"Expand-Archive",
		"Compress-Archive",
		"Unblock-File",
		"Set-MpPreference",
		" v440-synthetic-canary ",
		" v440-failure-injection ",
		" discover --package-root ",
	} {
		if strings.Contains(text, forbidden) {
			return fmt.Errorf("installer prohibited pattern: %s", forbidden)
		}
	}
	if unsafeForeachInBracket.MatchString(text) {
		return fmt.Errorf("installer PowerShell foreach grammar hazard")
	}
	return nil
}
