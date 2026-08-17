//go:build windows

package atomicx

import (
	"os"
	"syscall"
	"unsafe"
)

const (
	movefileReplaceExisting = 0x1
	movefileWriteThrough    = 0x8
)

var (
	kernel32        = syscall.NewLazyDLL("kernel32.dll")
	procMoveFileExW = kernel32.NewProc("MoveFileExW")
)

func replaceFile(src, dst string) error {
	srcp, err := syscall.UTF16PtrFromString(src)
	if err != nil {
		return err
	}
	dstp, err := syscall.UTF16PtrFromString(dst)
	if err != nil {
		return err
	}
	r, _, e := procMoveFileExW.Call(
		uintptr(unsafe.Pointer(srcp)),
		uintptr(unsafe.Pointer(dstp)),
		uintptr(movefileReplaceExisting|movefileWriteThrough),
	)
	if r == 0 {
		if e != syscall.Errno(0) {
			return e
		}
		return os.ErrInvalid
	}
	return nil
}

func syncDir(path string) error {
	// Directory fsync is not generally available through Go on Windows.
	return nil
}
