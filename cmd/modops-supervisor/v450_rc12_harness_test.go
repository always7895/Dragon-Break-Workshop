package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestV450RC12Event62ProducerDoesNotUseLastExitCodeForPowerShellCompatibility(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	b, err := os.ReadFile(filepath.Join(root, "scripts", "New-v450-RC11.1-Event62-Windows-Evidence.ps1"))
	if err != nil {
		t.Fatal(err)
	}
	text := string(b)
	if strings.Contains(text, "$LASTEXITCODE -ne 0 -or -not (($compatLines") {
		t.Fatal("Event62 producer must not use child PowerShell script LASTEXITCODE as compatibility status")
	}
	if !strings.Contains(text, "$compatLines = @(& $compat *>&1") {
		t.Fatal("Event62 producer must capture all PowerShell streams so Write-Host PASS markers are observable")
	}
	if !strings.Contains(text, "$compatText = ($compatLines -join \"`n\")") || !strings.Contains(text, "$compatText.Contains('POWERSHELL_COMPATIBILITY_SELFTEST=PASS')") {
		t.Fatal("Event62 producer must require the PowerShell compatibility PASS marker")
	}
	if !strings.Contains(text, "Add-Type -AssemblyName System.IO.Compression\nAdd-Type -AssemblyName System.IO.Compression.FileSystem") {
		t.Fatal("Event62 producer must load both System.IO.Compression assemblies before ZipArchiveMode/ZipFile use")
	}
	if !strings.Contains(text, "$differences = @(Compare-Object -ReferenceObject $expectedNames -DifferenceObject $names)") || strings.Contains(text, "(Compare-Object -ReferenceObject $expectedNames -DifferenceObject $names).Count") {
		t.Fatal("Event62 producer must array-wrap Compare-Object output before Count under StrictMode")
	}
}
