//go:build windows

package procctl

import (
	"context"
	"io"
	"os"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

var captureKernel = syscall.NewLazyDLL("kernel32.dll")
var captureCreateJob = captureKernel.NewProc("CreateJobObjectW")
var captureSetJob = captureKernel.NewProc("SetInformationJobObject")
var captureAssignJob = captureKernel.NewProc("AssignProcessToJobObject")
var captureTerminateJob = captureKernel.NewProc("TerminateJobObject")
var captureQueryJob = captureKernel.NewProc("QueryInformationJobObject")
var captureResume = captureKernel.NewProc("ResumeThread")
var captureInitAttributes = captureKernel.NewProc("InitializeProcThreadAttributeList")
var captureUpdateAttributes = captureKernel.NewProc("UpdateProcThreadAttribute")
var captureDeleteAttributes = captureKernel.NewProc("DeleteProcThreadAttributeList")

type captureBasicLimit struct {
	PerProcessTime int64
	PerJobTime     int64
	Flags          uint32
	MinWorkingSet  uintptr
	MaxWorkingSet  uintptr
	ActiveLimit    uint32
	Affinity       uintptr
	Priority       uint32
	Scheduling     uint32
}
type captureExtendedLimit struct {
	Basic             captureBasicLimit
	IO                [6]uint64
	ProcessMemory     uintptr
	JobMemory         uintptr
	PeakProcessMemory uintptr
	PeakJobMemory     uintptr
}
type captureAccounting struct {
	Times      [4]int64
	Faults     uint32
	Total      uint32
	Active     uint32
	Terminated uint32
}
type captureStartupEx struct {
	Startup    syscall.StartupInfo
	Attributes uintptr
}

func captureActive(job uintptr) (uint32, bool) {
	var a captureAccounting
	r, _, _ := captureQueryJob.Call(job, 1, uintptr(unsafe.Pointer(&a)), unsafe.Sizeof(a), 0)
	return a.Active, r != 0
}
func capturePipe() (reader *os.File, writer syscall.Handle, err error) {
	var r, w syscall.Handle
	sa := syscall.SecurityAttributes{Length: uint32(unsafe.Sizeof(syscall.SecurityAttributes{})), InheritHandle: 1}
	if err = syscall.CreatePipe(&r, &w, &sa, 0); err != nil {
		return nil, 0, err
	}
	if err = syscall.SetHandleInformation(r, syscall.HANDLE_FLAG_INHERIT, 0); err != nil {
		syscall.CloseHandle(r)
		syscall.CloseHandle(w)
		return nil, 0, err
	}
	return os.NewFile(uintptr(r), "owned-output"), w, nil
}

// The root is created suspended with an explicit inherited-handle allowlist,
// assigned to a non-breakaway kill-on-close job, then resumed. Failure before
// containment terminates only the retained suspended process handle.
func captureOwned(ctx context.Context, o CaptureOptions) (report CaptureReport) {
	report = CaptureReport{Reason: "START_FAILED", ExitCode: -1}
	job, _, _ := captureCreateJob.Call(0, 0)
	if job == 0 {
		return report
	}
	defer syscall.CloseHandle(syscall.Handle(job))
	limits := captureExtendedLimit{}
	limits.Basic.Flags = 0x2000
	ok, _, _ := captureSetJob.Call(job, 9, uintptr(unsafe.Pointer(&limits)), unsafe.Sizeof(limits))
	if ok == 0 {
		report.Reason = "CLEANUP_UNPROVEN"
		return report
	}
	stdout, outW, err := capturePipe()
	if err != nil {
		return report
	}
	defer stdout.Close()
	defer func() {
		if outW != 0 {
			syscall.CloseHandle(outW)
		}
	}()
	stderr, errW, err := capturePipe()
	if err != nil {
		return report
	}
	defer stderr.Close()
	defer func() {
		if errW != 0 {
			syscall.CloseHandle(errW)
		}
	}()
	nul, _ := syscall.UTF16PtrFromString("NUL")
	sa := syscall.SecurityAttributes{Length: uint32(unsafe.Sizeof(syscall.SecurityAttributes{})), InheritHandle: 1}
	stdin, err := syscall.CreateFile(nul, syscall.GENERIC_READ, syscall.FILE_SHARE_READ|syscall.FILE_SHARE_WRITE, &sa, syscall.OPEN_EXISTING, 0, 0)
	if err != nil {
		return report
	}
	defer syscall.CloseHandle(stdin)
	var attributeSize uintptr
	captureInitAttributes.Call(0, 1, 0, uintptr(unsafe.Pointer(&attributeSize)))
	if attributeSize == 0 || attributeSize > 65536 {
		return report
	}
	attributes := make([]byte, attributeSize)
	attributePointer := uintptr(unsafe.Pointer(&attributes[0]))
	ok, _, _ = captureInitAttributes.Call(attributePointer, 1, 0, uintptr(unsafe.Pointer(&attributeSize)))
	if ok == 0 {
		return report
	}
	handles := []syscall.Handle{stdin, outW, errW}
	defer func() {
		captureDeleteAttributes.Call(attributePointer)
		runtime.KeepAlive(handles)
		runtime.KeepAlive(attributes)
	}()
	ok, _, _ = captureUpdateAttributes.Call(attributePointer, 0, 0x20002, uintptr(unsafe.Pointer(&handles[0])), uintptr(len(handles))*unsafe.Sizeof(handles[0]), 0, 0)
	if ok == 0 {
		return report
	}
	startup := captureStartupEx{Attributes: attributePointer}
	startup.Startup.Cb = uint32(unsafe.Sizeof(startup))
	startup.Startup.Flags = syscall.STARTF_USESTDHANDLES
	startup.Startup.StdInput = stdin
	startup.Startup.StdOutput = outW
	startup.Startup.StdErr = errW
	app, err := syscall.UTF16PtrFromString(o.Executable)
	if err != nil {
		return report
	}
	parts := []string{syscall.EscapeArg(o.Executable)}
	for _, arg := range o.Arguments {
		parts = append(parts, syscall.EscapeArg(arg))
	}
	line, err := syscall.UTF16PtrFromString(strings.Join(parts, " "))
	if err != nil {
		return report
	}
	var dir *uint16
	if o.Directory != "" {
		dir, err = syscall.UTF16PtrFromString(o.Directory)
		if err != nil {
			return report
		}
	}
	var process syscall.ProcessInformation
	if ctx.Err() != nil {
		report.Reason = "CANCELED"
		return report
	}
	err = syscall.CreateProcess(app, line, nil, nil, true, 0x4|0x80000|0x08000000, nil, dir, &startup.Startup, &process)
	if err != nil {
		return report
	}
	defer syscall.CloseHandle(process.Process)
	defer syscall.CloseHandle(process.Thread)
	// Always retain direct process ownership, including assignment failures.
	defer func() { syscall.TerminateProcess(process.Process, 1) }()
	ok, _, _ = captureAssignJob.Call(job, uintptr(process.Process))
	if ok == 0 {
		report.Reason = "CLEANUP_UNPROVEN"
		return report
	}
	report.Started = true
	syscall.CloseHandle(outW)
	outW = 0
	syscall.CloseHandle(errW)
	errW = 0
	out := &captureBuffer{limit: o.StdoutLimit}
	errout := &captureBuffer{limit: o.StderrLimit}
	drained := make(chan error, 2)
	go func() { _, err := io.Copy(out, stdout); drained <- err }()
	go func() { _, err := io.Copy(errout, stderr); drained <- err }()
	resumed, _, _ := captureResume.Call(uintptr(process.Thread))
	if resumed == 0xffffffff {
		report.Reason = "START_FAILED"
	} else {
		report.Reason = "PASS"
		for {
			if ctx.Err() != nil {
				if ctx.Err() == context.DeadlineExceeded {
					report.Reason = "DEADLINE_EXCEEDED"
				} else {
					report.Reason = "CANCELED"
				}
				break
			}
			if out.exceeded() {
				report.Reason = "STDOUT_LIMIT"
				break
			}
			if errout.exceeded() {
				report.Reason = "STDERR_LIMIT"
				break
			}
			state, e := syscall.WaitForSingleObject(process.Process, 10)
			if e != nil {
				report.Reason = "CLEANUP_UNPROVEN"
				break
			}
			if state == syscall.WAIT_OBJECT_0 {
				var code uint32
				if syscall.GetExitCodeProcess(process.Process, &code) != nil {
					report.Reason = "CLEANUP_UNPROVEN"
				} else {
					report.ExitCode = int(code)
					if code != 0 {
						report.Reason = "NONZERO_EXIT"
					}
				}
				break
			}
		}
	}
	active, known := captureActive(job)
	// Job accounting may briefly lag the signaled root process handle.
	settle := time.Now().Add(200 * time.Millisecond)
	for report.Reason == "PASS" && known && active != 0 && time.Now().Before(settle) {
		time.Sleep(10 * time.Millisecond)
		active, known = captureActive(job)
	}
	if report.Reason == "PASS" && (!known || active != 0) {
		report.Reason = "CLEANUP_UNPROVEN"
	}
	captureTerminateJob.Call(job, 1)
	until := time.Now().Add(2 * time.Second)
	for {
		active, known = captureActive(job)
		if known && active == 0 {
			report.ProcessTreeClean = true
			break
		}
		if !time.Now().Before(until) {
			report.Reason = "CLEANUP_UNPROVEN"
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	timer := time.NewTimer(time.Second)
	defer timer.Stop()
	for i := 0; i < 2; i++ {
		select {
		case err := <-drained:
			if err != nil && report.Reason == "PASS" {
				report.Reason = "DRAIN_TIMEOUT"
			}
		case <-timer.C:
			report.Reason = "DRAIN_TIMEOUT"
			stdout.Close()
			stderr.Close()
			goto finished
		}
	}
finished:
	var outOver, errOver bool
	report.Stdout, outOver, report.StdoutUTF8Valid = out.value()
	report.Stderr, errOver, report.StderrUTF8Valid = errout.value()
	if report.Reason == "PASS" {
		if outOver {
			report.Reason = "STDOUT_LIMIT"
		} else if errOver {
			report.Reason = "STDERR_LIMIT"
		} else if !report.StdoutUTF8Valid {
			report.Reason = "STDOUT_INVALID_UTF8"
		} else if !report.StderrUTF8Valid {
			report.Reason = "STDERR_INVALID_UTF8"
		}
	}
	return report
}
