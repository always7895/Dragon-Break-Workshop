//go:build !windows

package hardwareprofile

import "context"

func CollectBounded(context.Context) (Profile, error) { return Profile{}, ErrUnsupportedPlatform }
