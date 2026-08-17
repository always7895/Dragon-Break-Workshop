//go:build windows

package modarchive

import (
	"sort"
	"strings"
	"syscall"
	"unsafe"
)

const th32csSnapProcess = 0x00000002
const maxPath = 260

type processEntry32 struct {
	Size            uint32
	CntUsage        uint32
	ProcessID       uint32
	DefaultHeapID   uintptr
	ModuleID        uint32
	CntThreads      uint32
	ParentProcessID uint32
	PriClassBase    int32
	Flags           uint32
	ExeFile         [maxPath]uint16
}

var (
	kernel32                     = syscall.NewLazyDLL("kernel32.dll")
	procCreateToolhelp32Snapshot = kernel32.NewProc("CreateToolhelp32Snapshot")
	procProcess32FirstW          = kernel32.NewProc("Process32FirstW")
	procProcess32NextW           = kernel32.NewProc("Process32NextW")
)

func blockedProcessNames() []string {
	return []string{"ModOrganizer.exe", "SkyrimSE.exe", "skse64_loader.exe", "loot.exe", "lootcli.exe", "SSEEdit.exe", "SSEEdit64.exe", "xEdit.exe", "xEdit64.exe", "Pandora Behaviour Engine+.exe", "BodySlide x64.exe", "EasyNPC.exe", "DynDOLODx64.exe", "TexGenx64.exe"}
}

func collectBlockedProcesses() ProcessInventory {
	names := blockedProcessNames()
	blocked := map[string]string{}
	for _, n := range names {
		blocked[strings.ToLower(n)] = n
	}
	snap, _, _ := procCreateToolhelp32Snapshot.Call(th32csSnapProcess, 0)
	if snap == uintptr(syscall.InvalidHandle) {
		return ProcessInventory{Evaluated: false, BlockedNames: names, ActiveBlocked: []string{}}
	}
	defer syscall.CloseHandle(syscall.Handle(snap))
	var pe processEntry32
	pe.Size = uint32(unsafe.Sizeof(pe))
	ok, _, _ := procProcess32FirstW.Call(snap, uintptr(unsafe.Pointer(&pe)))
	if ok == 0 {
		return ProcessInventory{Evaluated: false, BlockedNames: names, ActiveBlocked: []string{}}
	}
	active := map[string]bool{}
	for {
		exe := syscall.UTF16ToString(pe.ExeFile[:])
		if canonical, yes := blocked[strings.ToLower(exe)]; yes {
			active[canonical] = true
		}
		pe.Size = uint32(unsafe.Sizeof(pe))
		next, _, _ := procProcess32NextW.Call(snap, uintptr(unsafe.Pointer(&pe)))
		if next == 0 {
			break
		}
	}
	out := make([]string, 0, len(active))
	for n := range active {
		out = append(out, n)
	}
	sort.Strings(out)
	return ProcessInventory{Evaluated: true, BlockedNames: names, ActiveBlocked: out}
}
