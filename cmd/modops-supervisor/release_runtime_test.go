package main

import (
    "crypto/sha256"
    "encoding/hex"
    "fmt"
    "io"
    "os"
    "path/filepath"
    "sort"
    "testing"
)

const releaseRuntimeRoot = "/mnt/data/rc111-release/runtime-root/ModOps-v450-RC11.1"

func releaseTreeDigest(t *testing.T, root string) string {
    t.Helper()
    var rows []string
    err := filepath.WalkDir(root, func(path string, d os.DirEntry, err error) error {
        if err != nil { return err }
        if d.IsDir() { return nil }
        info, err := d.Info(); if err != nil { return err }
        if !info.Mode().IsRegular() { return fmt.Errorf("non-regular file: %s", path) }
        f, err := os.Open(path); if err != nil { return err }
        h := sha256.New(); _, err = io.Copy(h, f); _ = f.Close(); if err != nil { return err }
        rel, err := filepath.Rel(root, path); if err != nil { return err }
        rows = append(rows, fmt.Sprintf("%s\x00%d\x00%s", filepath.ToSlash(rel), info.Size(), hex.EncodeToString(h.Sum(nil))))
        return nil
    })
    if err != nil { t.Fatal(err) }
    sort.Strings(rows)
    h := sha256.New(); for _, r := range rows { _, _ = io.WriteString(h, r+"\n") }
    return hex.EncodeToString(h.Sum(nil))
}

func TestReleaseRuntimeFinal(t *testing.T) {
    before := releaseTreeDigest(t, releaseRuntimeRoot)
    if err := cmdPackageVerify([]string{"--root", releaseRuntimeRoot}); err != nil { t.Fatal(err) }
    if err := cmdSelfTest([]string{"--root", releaseRuntimeRoot}); err != nil { t.Fatal(err) }
    if err := cmdV450RC11StaticFailureRegressionVerify([]string{"--root", releaseRuntimeRoot}); err != nil { t.Fatal(err) }
    if err := cmdV450RC10WindowsParentVerify([]string{"--root", releaseRuntimeRoot}); err != nil { t.Fatal(err) }
    out := t.TempDir()
    if err := cmdV450FormalProfileActivationCommitPathQualify([]string{"--package-root", releaseRuntimeRoot, "--out", out}); err != nil { t.Fatal(err) }
    if _, err := os.Stat(filepath.Join(out, "formal-profile-activation-commit-path-qualification.json")); err != nil { t.Fatal(err) }
    after := releaseTreeDigest(t, releaseRuntimeRoot)
    if before != after { t.Fatalf("runtime mutated: before=%s after=%s", before, after) }
}
