//go:build !windows

package procctl

import (
	"errors"
	"os"
	"os/exec"
	"syscall"
)

func prepare(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
}

func terminateTree(process *os.Process) error {
	if process == nil || process.Pid <= 0 {
		return errors.New("invalid process for process-group termination")
	}
	return syscall.Kill(-process.Pid, syscall.SIGKILL)
}

func processTreeBaseline() (map[int]int, error) { return nil, nil }

// On Unix every launched command gets its own process group. A surviving
// member keeps the group addressable after the leader exits, so kill(-pgid, 0)
// is a direct cleanliness probe.
func processTreeClean(rootPID int, _ map[int]int) (bool, []int, error) {
	err := syscall.Kill(-rootPID, 0)
	if err == nil || errors.Is(err, syscall.EPERM) {
		return false, []int{rootPID}, nil
	}
	if errors.Is(err, syscall.ESRCH) {
		return true, nil, nil
	}
	return false, nil, err
}
