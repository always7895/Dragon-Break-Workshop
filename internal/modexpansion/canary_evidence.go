package modexpansion

import (
	"fmt"
	"math"
)

const maxCanaryReviewEvidenceTTLSeconds int64 = 30 * 24 * 60 * 60

// validateProviderEvidence validates the compact reviewed evidence carried by
// the execution-neutral canary proposal surface. It intentionally accepts only
// trusted provider states and a bounded freshness window. It performs no
// provider or network calls.
func validateProviderEvidence(trustState string, observedUnix, ttlSeconds int64, reviewEvidenceSHA256 string, reviewed bool, evaluationUnix int64) error {
	if trustState != "trusted_primary" && trustState != "trusted_secondary" {
		return fmt.Errorf("provider trust state %q is unknown, untrusted, or revoked", trustState)
	}
	if !reviewed {
		return fmt.Errorf("review evidence is not reviewed")
	}
	if !validUpperSHA256(reviewEvidenceSHA256) {
		return fmt.Errorf("review evidence identity is invalid")
	}
	if evaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if observedUnix <= 0 || observedUnix > evaluationUnix {
		return fmt.Errorf("observed_unix must be positive and <= evaluation_unix")
	}
	if ttlSeconds <= 0 || ttlSeconds > maxCanaryReviewEvidenceTTLSeconds {
		return fmt.Errorf("ttl_seconds must be 1..%d", maxCanaryReviewEvidenceTTLSeconds)
	}
	if observedUnix > math.MaxInt64-ttlSeconds {
		return fmt.Errorf("review evidence expiry overflows")
	}
	if evaluationUnix > observedUnix+ttlSeconds {
		return fmt.Errorf("review evidence is stale")
	}
	return nil
}
