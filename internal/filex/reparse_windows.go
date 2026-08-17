//go:build windows

package filex

import (
	"fmt"
	"syscall"
	"unsafe"
)

const (
	invalidFileAttributes = 0xffffffff
	fileAttributeReparse  = 0x00000400
)

var (
	filexKernel32              = syscall.NewLazyDLL("kernel32.dll")
	filexGetFileAttributesProc = filexKernel32.NewProc("GetFileAttributesW")
)

func pathHasReparsePoint(path string) (bool, error) {
	ptr, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return false, err
	}
	r1, _, callErr := filexGetFileAttributesProc.Call(uintptr(unsafe.Pointer(ptr)))
	attrs := uint32(r1)
	if attrs == invalidFileAttributes {
		if errno, ok := callErr.(syscall.Errno); ok && errno != 0 {
			return false, errno
		}
		return false, fmt.Errorf("GetFileAttributesW failed for %s", path)
	}
	return attrs&fileAttributeReparse != 0, nil
}
