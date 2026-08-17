package parentlock

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

const (
	ParentFilename                 = "Skyrim-ModOps-TW-v0.2.0-preview.4.3.1-Final-Accepted-RC4-Delivery.zip"
	ParentSize               int64 = 10483691
	ParentSHA256                   = "3A55F25189AC556D6F509F7EEEB42BF653072729D332F0ABCC8B98800B8D8B17"
	AcceptedRuntimeSHA256          = "C2194422E25162F90451F7060057D4896E06B71781EBE9041C3D4BF20E1506B0"
	AcceptedSourceSHA256           = "B4FAAC0B47C09C8230BF06D07B9B9EF04FE9DC6271C1D5B0CA9989617F383A6F"
	AcceptedExecutableSHA256       = "BC2B12891ED8D8D599FB3716236C087CDB7097F08F45DBEFB2DC0124030E6A26"
)

type Result struct {
	Passed                   bool   `json:"passed"`
	Filename                 string `json:"filename"`
	SizeBytes                int64  `json:"size_bytes"`
	SHA256                   string `json:"sha256"`
	PromotionMode            string `json:"promotion_mode"`
	FinalVersion             string `json:"final_version"`
	AcceptedRuntimeCandidate string `json:"accepted_runtime_candidate"`
}

func Verify(root string) (Result, error) {
	var r Result
	path := filepath.Join(root, "parents", ParentFilename)
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return r, err
	}
	h, err := hashx.File(abs)
	if err != nil {
		return r, err
	}
	h = strings.ToUpper(h)
	r = Result{Filename: ParentFilename, SizeBytes: info.Size(), SHA256: h}
	if info.Size() != ParentSize || h != ParentSHA256 {
		return r, fmt.Errorf("v4.3.1 Final parent byte identity mismatch: size=%d sha=%s", info.Size(), h)
	}
	zr, err := zip.OpenReader(abs)
	if err != nil {
		return r, err
	}
	defer zr.Close()
	var lockData []byte
	for _, f := range zr.File {
		if strings.HasSuffix(strings.ReplaceAll(f.Name, "\\", "/"), "/PROMOTION-LOCK.json") {
			rc, err := f.Open()
			if err != nil {
				return r, err
			}
			lockData, err = io.ReadAll(io.LimitReader(rc, 1024*1024))
			rc.Close()
			if err != nil {
				return r, err
			}
			break
		}
	}
	if len(lockData) == 0 {
		return r, errors.New("parent PROMOTION-LOCK.json missing")
	}
	var lock struct {
		AcceptedReleaseVersion      string `json:"accepted_release_version"`
		AcceptedRuntimeCandidate    string `json:"accepted_runtime_candidate"`
		PromotionMode               string `json:"promotion_mode"`
		ProductionPromotionEligible bool   `json:"production_promotion_eligible"`
		FinalPromotionStatus        string `json:"final_promotion_status"`
	}
	if err := json.Unmarshal(lockData, &lock); err != nil {
		return r, err
	}
	if lock.AcceptedReleaseVersion != "0.2.0-preview.4.3.1" || lock.AcceptedRuntimeCandidate != "0.2.0-preview.4.3.1.rc.4" || lock.PromotionMode != "EXACT_ACCEPTED_RC4_BYTES_NO_REBUILD" || !lock.ProductionPromotionEligible || lock.FinalPromotionStatus != "PASS_PROMOTED_EXACT_RC4_BYTES" {
		return r, errors.New("parent promotion lock semantic identity mismatch")
	}
	r.Passed = true
	r.PromotionMode = lock.PromotionMode
	r.FinalVersion = lock.AcceptedReleaseVersion
	r.AcceptedRuntimeCandidate = lock.AcceptedRuntimeCandidate
	return r, nil
}
