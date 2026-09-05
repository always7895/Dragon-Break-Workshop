//go:build !windows

package procctl

import "context"

// The successor currently requires Windows Job Object containment. Do not
// substitute process-group best effort for the advertised owned-tree proof.
func captureOwned(_ context.Context, _ CaptureOptions) CaptureReport {
	return CaptureReport{Reason: "CONTAINMENT_UNSUPPORTED", ExitCode: -1}
}
