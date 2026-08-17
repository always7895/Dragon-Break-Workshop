package v440finalacceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

type artifact struct {
	Filename  string `json:"filename"`
	SizeBytes int64  `json:"size_bytes"`
	SHA256    string `json:"sha256"`
}

type validationRef struct {
	Filename string `json:"filename"`
	SHA256   string `json:"sha256"`
	Checks   int    `json:"checks"`
}

type payload struct {
	DeliverySHA256   string `json:"delivery_sha256"`
	Win64SHA256      string `json:"win64_sha256"`
	SourceSHA256     string `json:"source_sha256"`
	ExecutableSHA256 string `json:"executable_sha256"`
}

type Lock struct {
	SchemaVersion                string        `json:"schema_version"`
	FinalReleaseVersion          string        `json:"final_release_version"`
	AcceptedRuntimeCandidate     string        `json:"accepted_runtime_candidate"`
	PromotionMode                string        `json:"promotion_mode"`
	FinalDelivery                artifact      `json:"final_delivery"`
	PromotionDecision            artifact      `json:"promotion_decision"`
	LandingEvidence              artifact      `json:"landing_evidence"`
	FinalValidation              validationRef `json:"final_validation"`
	AcceptedPayload              payload       `json:"accepted_payload"`
	ProductionInstallScope       string        `json:"production_install_scope"`
	FormalProfileWriteAuthorized bool          `json:"formal_profile_write_authorized"`
	ModActivationAvailable       bool          `json:"mod_activation_available"`
}

type Result struct {
	Passed                    bool   `json:"passed"`
	FinalReleaseVersion       string `json:"final_release_version"`
	AcceptedRuntimeCandidate  string `json:"accepted_runtime_candidate"`
	PromotionMode             string `json:"promotion_mode"`
	FinalDeliverySHA256       string `json:"final_delivery_sha256"`
	LandingEvidenceSHA256     string `json:"landing_evidence_sha256"`
	FinalValidationChecks     int    `json:"final_validation_checks"`
	FinalValidationPassed     bool   `json:"final_validation_passed"`
	LandingDecisionMatched    bool   `json:"landing_decision_matched"`
	LandingPayloadProofPassed bool   `json:"landing_payload_proof_passed"`
}

type finalValidation struct {
	Passed        bool `json:"passed"`
	ChecksTotal   int  `json:"checks_total"`
	ChecksPassed  int  `json:"checks_passed"`
	ChecksFailed  int  `json:"checks_failed"`
	FinalDelivery struct {
		SizeBytes int64  `json:"size_bytes"`
		SHA256    string `json:"sha256"`
	} `json:"final_delivery"`
	PromotionLock struct {
		FinalReleaseVersion      string `json:"final_release_version"`
		AcceptedRuntimeCandidate string `json:"accepted_runtime_candidate"`
		PromotionMode            string `json:"promotion_mode"`
		PromotionStatus          string `json:"promotion_status"`
		PromotionBlockers        []any  `json:"promotion_blockers"`
	} `json:"promotion_lock"`
}

func Verify(root string) (Result, error) {
	var out Result
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v440-final-acceptance-lock.json"), 1024*1024, &lock, true); err != nil {
		return out, err
	}
	if lock.SchemaVersion != "modops.v440-final-acceptance-lock.v1" || lock.FinalReleaseVersion != "0.2.0-preview.4.4.0" || lock.AcceptedRuntimeCandidate != "0.2.0-preview.4.4.0.rc.7" || lock.PromotionMode != "EXACT_ACCEPTED_RC7_BYTES_NO_REBUILD" {
		return out, errors.New("v4.4.0 final lock identity mismatch")
	}
	if lock.ProductionInstallScope != "DISABLED_MOD_DIRECTORY_ONLY" || lock.FormalProfileWriteAuthorized || lock.ModActivationAvailable {
		return out, errors.New("v4.4.0 final capability boundary mismatch")
	}
	if len(lock.FinalDelivery.SHA256) != 64 || len(lock.PromotionDecision.SHA256) != 64 || len(lock.AcceptedPayload.ExecutableSHA256) != 64 {
		return out, errors.New("v4.4.0 final lock contains invalid digest")
	}
	landing := filepath.Join(root, filepath.FromSlash(lock.LandingEvidence.Filename))
	info, err := os.Stat(landing)
	if err != nil {
		return out, err
	}
	if info.Size() != lock.LandingEvidence.SizeBytes {
		return out, errors.New("v4.4.0 landing evidence size mismatch")
	}
	h, err := hashx.File(landing)
	if err != nil {
		return out, err
	}
	if !strings.EqualFold(h, lock.LandingEvidence.SHA256) {
		return out, errors.New("v4.4.0 landing evidence SHA-256 mismatch")
	}
	entries, err := readZipText(landing, []string{"DECISION.txt", "DELIVERY-COMPLETE.txt", "payload-verify.txt"})
	if err != nil {
		return out, err
	}
	decision := parseKV(entries["DECISION.txt"])
	complete := parseKV(entries["DELIVERY-COMPLETE.txt"])
	if decision["FINAL_RELEASE_VERSION"] != lock.FinalReleaseVersion || decision["ACCEPTED_RUNTIME_CANDIDATE"] != lock.AcceptedRuntimeCandidate || decision["FINAL_PROMOTION_MODE"] != lock.PromotionMode || decision["FINAL_PROMOTION"] != "PASS" || decision["PROMOTION_BLOCKERS"] != "0" || !strings.EqualFold(decision["FINAL_DELIVERY_SHA256"], lock.FinalDelivery.SHA256) {
		return out, errors.New("v4.4.0 landing decision semantics mismatch")
	}
	if complete["PRODUCTION_INSTALL_SCOPE"] != "DISABLED_MOD_DIRECTORY_ONLY" || complete["FORMAL_PROFILE_WRITE_AUTHORIZED"] != "false" || complete["MOD_ACTIVATION_AVAILABLE"] != "false" {
		return out, errors.New("v4.4.0 landing capability semantics mismatch")
	}
	payloadText := entries["payload-verify.txt"]
	for _, digest := range []string{lock.AcceptedPayload.DeliverySHA256, lock.AcceptedPayload.Win64SHA256, lock.AcceptedPayload.SourceSHA256, lock.AcceptedPayload.ExecutableSHA256} {
		if !strings.Contains(strings.ToUpper(payloadText), strings.ToUpper(digest)) {
			return out, fmt.Errorf("v4.4.0 landing payload proof missing digest %s", digest)
		}
	}
	valPath := filepath.Join(root, filepath.FromSlash(lock.FinalValidation.Filename))
	valHash, err := hashx.File(valPath)
	if err != nil {
		return out, err
	}
	if !strings.EqualFold(valHash, lock.FinalValidation.SHA256) {
		return out, errors.New("v4.4.0 final validation SHA-256 mismatch")
	}
	var val finalValidation
	if err := jsonx.ReadFile(valPath, 8*1024*1024, &val, false); err != nil {
		return out, err
	}
	if !val.Passed || val.ChecksTotal != lock.FinalValidation.Checks || val.ChecksPassed != lock.FinalValidation.Checks || val.ChecksFailed != 0 || !strings.EqualFold(val.FinalDelivery.SHA256, lock.FinalDelivery.SHA256) || val.FinalDelivery.SizeBytes != lock.FinalDelivery.SizeBytes || val.PromotionLock.FinalReleaseVersion != lock.FinalReleaseVersion || val.PromotionLock.AcceptedRuntimeCandidate != lock.AcceptedRuntimeCandidate || val.PromotionLock.PromotionMode != lock.PromotionMode || val.PromotionLock.PromotionStatus != "PASS_PROMOTED_EXACT_RC7_BYTES" || len(val.PromotionLock.PromotionBlockers) != 0 {
		return out, errors.New("v4.4.0 final validation semantics mismatch")
	}
	out = Result{Passed: true, FinalReleaseVersion: lock.FinalReleaseVersion, AcceptedRuntimeCandidate: lock.AcceptedRuntimeCandidate, PromotionMode: lock.PromotionMode, FinalDeliverySHA256: strings.ToUpper(lock.FinalDelivery.SHA256), LandingEvidenceSHA256: strings.ToUpper(lock.LandingEvidence.SHA256), FinalValidationChecks: val.ChecksTotal, FinalValidationPassed: true, LandingDecisionMatched: true, LandingPayloadProofPassed: true}
	return out, nil
}

func readZipText(path string, required []string) (map[string]string, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	wanted := map[string]bool{}
	for _, n := range required {
		wanted[n] = true
	}
	out := map[string]string{}
	seen := map[string]bool{}
	for _, f := range zr.File {
		name := strings.ReplaceAll(f.Name, "\\", "/")
		if strings.Contains(name, "../") || strings.HasPrefix(name, "/") || strings.Contains(name, ":") {
			return nil, fmt.Errorf("unsafe landing evidence entry: %s", name)
		}
		key := strings.ToLower(name)
		if seen[key] {
			return nil, fmt.Errorf("duplicate landing evidence entry: %s", name)
		}
		seen[key] = true
		if !wanted[name] {
			continue
		}
		r, err := f.Open()
		if err != nil {
			return nil, err
		}
		data, err := io.ReadAll(io.LimitReader(r, 4*1024*1024))
		closeErr := r.Close()
		if err != nil {
			return nil, err
		}
		if closeErr != nil {
			return nil, closeErr
		}
		out[name] = strings.TrimPrefix(string(data), "\ufeff")
	}
	for _, n := range required {
		if _, ok := out[n]; !ok {
			return nil, fmt.Errorf("landing evidence missing %s", n)
		}
	}
	return out, nil
}

func parseKV(text string) map[string]string {
	m := map[string]string{}
	for _, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if i := strings.IndexByte(line, '='); i > 0 {
			m[strings.TrimSpace(line[:i])] = strings.TrimSpace(line[i+1:])
		}
	}
	return m
}

var _ = json.Unmarshal
var _ = strconv.Itoa
