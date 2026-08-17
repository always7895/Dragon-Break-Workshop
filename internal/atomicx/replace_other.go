//go:build !windows

package atomicx

import (
	"os"
)

func replaceFile(src, dst string) error {
	return os.Rename(src, dst)
}

func syncDir(path string) error {
	d, err := os.Open(path)
	if err != nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}
