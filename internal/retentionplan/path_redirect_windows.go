//go:build windows

package retentionplan

import (
	"fmt"
	"path/filepath"
	"syscall"
	"unsafe"
)

const (
	invalidFileAttributes     = 0xffffffff
	fileAttributeReparsePoint = 0x00000400
)

var (
	retentionKernel32              = syscall.NewLazyDLL("kernel32.dll")
	retentionGetFileAttributesProc = retentionKernel32.NewProc("GetFileAttributesW")
)

func pathHasRedirectSurface(path string) (bool, error) {
	for current := filepath.Clean(path); ; current = filepath.Dir(current) {
		ptr, err := syscall.UTF16PtrFromString(current)
		if err != nil {
			return false, err
		}
		r1, _, callErr := retentionGetFileAttributesProc.Call(uintptr(unsafe.Pointer(ptr)))
		attrs := uint32(r1)
		if attrs == invalidFileAttributes {
			if errno, ok := callErr.(syscall.Errno); ok && errno != 0 {
				return false, errno
			}
			return false, fmt.Errorf("GetFileAttributesW failed")
		}
		if attrs&fileAttributeReparsePoint != 0 {
			return true, nil
		}
		parent := filepath.Dir(current)
		if parent == current {
			break
		}
	}
	return false, nil
}
