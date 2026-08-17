//go:build windows

package procctl

import (
	"fmt"
	"os/exec"
	"sort"
	"strconv"
	"syscall"
	"unsafe"
)

const th32csSnapProcess = 0x00000002

var (
	kernel32                     = syscall.NewLazyDLL("kernel32.dll")
	procCreateToolhelp32Snapshot = kernel32.NewProc("CreateToolhelp32Snapshot")
	procProcess32FirstW          = kernel32.NewProc("Process32FirstW")
	procProcess32NextW           = kernel32.NewProc("Process32NextW")
)

type processEntry32 struct {
	Size            uint32
	Usage           uint32
	ProcessID       uint32
	DefaultHeapID   uintptr
	ModuleID        uint32
	Threads         uint32
	ParentProcessID uint32
	PriClassBase    int32
	Flags           uint32
	ExeFile         [syscall.MAX_PATH]uint16
}

func prepare(cmd *exec.Cmd) {}

func terminateTree(pid int) error {
	return exec.Command("taskkill.exe", "/PID", strconv.Itoa(pid), "/T", "/F").Run()
}

// processTreeClean independently enumerates the Windows process table and
// walks ParentProcessID chains. This is deliberately separate from taskkill so
// a successful taskkill invocation alone can never be treated as cleanup proof.
func processTreeClean(rootPID int) (bool, []int, error) {
	parents, err := snapshotParents()
	if err != nil {
		return false, nil, err
	}
	residualSet := map[int]bool{}
	for pid := range parents {
		if pid == rootPID {
			continue
		}
		if hasAncestor(pid, rootPID, parents) {
			residualSet[pid] = true
		}
	}
	residual := make([]int, 0, len(residualSet))
	for pid := range residualSet {
		residual = append(residual, pid)
	}
	sort.Ints(residual)
	return len(residual) == 0, residual, nil
}

func hasAncestor(pid, rootPID int, parents map[int]int) bool {
	seen := map[int]bool{}
	cur := pid
	for cur > 0 && !seen[cur] {
		seen[cur] = true
		parent, ok := parents[cur]
		if !ok || parent <= 0 || parent == cur {
			return false
		}
		if parent == rootPID {
			return true
		}
		cur = parent
	}
	return false
}

func snapshotParents() (map[int]int, error) {
	h, _, callErr := procCreateToolhelp32Snapshot.Call(th32csSnapProcess, 0)
	if h == uintptr(syscall.InvalidHandle) {
		return nil, fmt.Errorf("CreateToolhelp32Snapshot: %w", callErr)
	}
	defer syscall.CloseHandle(syscall.Handle(h))

	parents := map[int]int{}
	var entry processEntry32
	entry.Size = uint32(unsafe.Sizeof(entry))
	r1, _, err1 := procProcess32FirstW.Call(h, uintptr(unsafe.Pointer(&entry)))
	if r1 == 0 {
		return nil, fmt.Errorf("Process32FirstW: %w", err1)
	}
	for {
		parents[int(entry.ProcessID)] = int(entry.ParentProcessID)
		entry.Size = uint32(unsafe.Sizeof(entry))
		r1, _, _ = procProcess32NextW.Call(h, uintptr(unsafe.Pointer(&entry)))
		if r1 == 0 {
			break
		}
	}
	return parents, nil
}
