//go:build !windows

package modarchive

func collectBlockedProcesses() ProcessInventory {
	return ProcessInventory{Evaluated: false, BlockedNames: blockedProcessNames(), ActiveBlocked: []string{}}
}
func blockedProcessNames() []string {
	return []string{"ModOrganizer.exe", "SkyrimSE.exe", "skse64_loader.exe", "loot.exe", "lootcli.exe", "SSEEdit.exe", "SSEEdit64.exe", "xEdit.exe", "xEdit64.exe", "Pandora Behaviour Engine+.exe", "BodySlide x64.exe", "EasyNPC.exe", "DynDOLODx64.exe", "TexGenx64.exe"}
}
