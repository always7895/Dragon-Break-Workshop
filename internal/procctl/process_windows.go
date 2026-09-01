//go:build windows

package procctl

import (
	"fmt"
	"os"
	"os/exec"
	"sort"
	"strconv"
	"syscall"
	"time"
	"unsafe"
)

const (
	th32csSnapProcess             = 0x00000002
	processTreeTerminationTimeout = 3 * time.Second
)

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

func processTreeBaseline() (map[int]int, error) { return snapshotParents() }

// terminateTree first asks Windows to terminate the complete current tree, then
// kills the root through its retained process handle so it cannot create more
// descendants. It keeps a lineage set across process-table snapshots and
// explicitly reaps every still-live known descendant. Retaining dead parent
// PIDs in the lineage set is intentional: Windows descendants keep numeric
// parent IDs after a parent exits, so a one-shot ancestry walk can otherwise
// lose grandchildren during concurrent teardown.
func terminateTree(process *os.Process) error {
	if process == nil || process.Pid <= 0 {
		return fmt.Errorf("invalid process for Windows process-tree termination")
	}
	rootPID := process.Pid
	known := map[int]bool{rootPID: true}
	if parents, err := snapshotParents(); err == nil {
		expandKnownDescendants(known, parents)
	}

	_ = exec.Command("taskkill.exe", "/PID", strconv.Itoa(rootPID), "/T", "/F").Run()
	_ = process.Kill()

	deadline := time.Now().Add(processTreeTerminationTimeout)
	var last []int
	for {
		parents, err := snapshotParents()
		if err != nil {
			return fmt.Errorf("snapshot process tree during termination: %w", err)
		}
		expandKnownDescendants(known, parents)
		alive := knownProcessesAlive(known, parents)
		if len(alive) == 0 {
			return nil
		}
		last = alive
		for _, pid := range alive {
			if pid == rootPID {
				_ = process.Kill()
				continue
			}
			_ = exec.Command("taskkill.exe", "/PID", strconv.Itoa(pid), "/T", "/F").Run()
		}
		_ = process.Kill()
		if !time.Now().Before(deadline) {
			return fmt.Errorf("Windows process tree did not converge; residual_pids=%v", last)
		}
		time.Sleep(50 * time.Millisecond)
	}
}

func expandKnownDescendants(known map[int]bool, parents map[int]int) {
	for {
		added := false
		for pid, parent := range parents {
			if pid <= 0 || parent <= 0 || pid == parent || known[pid] || !known[parent] {
				continue
			}
			known[pid] = true
			added = true
		}
		if !added {
			return
		}
	}
}

func knownProcessesAlive(known map[int]bool, parents map[int]int) []int {
	alive := make([]int, 0, len(known))
	for pid := range known {
		if _, exists := parents[pid]; exists {
			alive = append(alive, pid)
		}
	}
	sort.Ints(alive)
	return alive
}

// processTreeClean independently enumerates the Windows process table and
// walks ParentProcessID chains. This is deliberately separate from taskkill so
// a successful taskkill invocation alone can never be treated as cleanup proof.
func processTreeClean(rootPID int, baseline map[int]int) (bool, []int, error) {
	parents, err := snapshotParents()
	if err != nil {
		return false, nil, err
	}
	residualSet := map[int]bool{}
	for pid := range parents {
		if pid == rootPID {
			continue
		}
		if hasAncestorCreatedAfterBaseline(pid, rootPID, parents, baseline) {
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

func hasAncestorCreatedAfterBaseline(pid, rootPID int, parents, baseline map[int]int) bool {
	seen := map[int]bool{}
	cur := pid
	for cur > 0 && !seen[cur] {
		seen[cur] = true
		parent, ok := parents[cur]
		if !ok || parent <= 0 || parent == cur {
			return false
		}
		if baselineParent, existed := baseline[cur]; existed && baselineParent == parent {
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
