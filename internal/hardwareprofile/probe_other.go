//go:build !windows

package hardwareprofile

func Collect() (Profile, error) {
	return Profile{}, ErrUnsupportedPlatform
}
