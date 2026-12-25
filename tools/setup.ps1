# PowerShell 5.1, UTF-8 BOM, LF. Gives the program its own folder with shortcuts, or removes it again (-Remove).
# Without -Apply it only says what it would do. MO2, mods, backups and saves are never touched.
param([switch]$Remove, [switch]$Apply, [string]$To = "", [string]$LinkFolder = "")
$ErrorActionPreference = 'Stop'
$here = Split-Path $PSScriptRoot -Parent
$state = Join-Path $env:LOCALAPPDATA 'DragonBreak'
if (-not $To) { $To = if ($Remove) { $here } else { Join-Path $env:LOCALAPPDATA 'Programs\DragonBreak' } }
$parts = 'DragonBreak.exe', 'go.cmd', 'uninstall.cmd', 'README.md', 'LICENSE', 'LICENSE-THIRD-PARTY.md', 'tools', 'config', 'docs'
$link = 'Dragon Break Workshop.lnk'
$settings = Join-Path $To 'config\local-settings.json'
$local = if (Test-Path -LiteralPath $settings) { Get-Content -LiteralPath $settings -Raw -Encoding UTF8 | ConvertFrom-Json }
$english = if ($local.language) { $local.language -eq 'en' } else { [Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName -ne 'zh' }
function Say([string]$Zh, [string]$En) { if ($english) { $En } else { $Zh } }
$places = @(foreach ($name in 'Programs', 'Desktop', 'Startup') { if ($LinkFolder) { Join-Path $LinkFolder $name } else { [Environment]::GetFolderPath($name) } })
if ($Remove -and (Test-Path -LiteralPath (Join-Path $To '.git'))) { throw (Say "這是開發用資料夾，不能移除：$To" "This is a development folder and is not removed: $To") }
if (Get-Process DragonBreak -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($To + '\', 'OrdinalIgnoreCase') }) {
    Say '龍破工坊還開著。請先在右下角的圖示按右鍵，選「結束」，再試一次。' 'Dragon Break Workshop is still open. Right-click its tray icon, choose Exit and try again.'; exit 1
}
if ($Remove) {
    $mo2 = if ($local.mo2_root) { $local.mo2_root } else { Join-Path $To 'MO2' }
    $tools = Join-Path $To '.bootstrap' # game-before holds the owner's old game files
    $gone = @($parts + 'logs', '.update' | ForEach-Object { Join-Path $To $_ }) + $state + @($places | ForEach-Object { Join-Path $_ $link })
    if (Test-Path -LiteralPath $tools) { $gone += @(Get-ChildItem -LiteralPath $tools -Force | Where-Object Name -ne 'game-before' | ForEach-Object FullName) }
    $gone = @($gone | Where-Object { Test-Path -LiteralPath $_ })
    Say '會移除：' 'This goes:'; $gone | ForEach-Object { "  $_" }
    Say "會留下：模組與存檔都不動。Mod Organizer 2 在 $mo2，仍可直接用它玩。" "This stays: mods and saves. Mod Organizer 2 is in $mo2, and you can go on playing with it."
    $changed = (Test-Path -Path (Join-Path $tools 'elevate\*\rollback.json')) -or (Test-Path -Path (Join-Path $mo2 'profiles\*\os-optimize-backup-*.json'))
    if ($changed) { Say '會還原：這個程式改過的 Windows 設定（Defender 排除、分頁檔、電源計畫等）。Windows 最多問一次權限，請選「是」。' 'This is undone: its changes to Windows (Defender exclusions, page file, power plan). Windows asks for permission once at most; choose Yes.' }
    if (-not $Apply -and (Read-Host (Say '輸入 Y 開始移除，其他鍵取消' 'Type Y to remove, anything else to cancel')) -ne 'Y') { exit 0 }
    Set-Location $env:SystemRoot
    if ($changed) {
        $python = @(Get-ChildItem -Path (Join-Path $tools 'python-*\python.exe') -ErrorAction SilentlyContinue | ForEach-Object FullName) + 'python.exe' | Select-Object -First 1
        $left = @(& $python -B (Join-Path $To 'tools\modops_selfupdate.py') --undo-windows)
        if ($LASTEXITCODE -eq 22) { Say '沒有得到權限，所以什麼都還沒移除。請再執行一次，並在權限視窗選「是」。' 'Permission was not given, so nothing was removed. Run this again and choose Yes.'; exit 1 }
        if ($LASTEXITCODE -ne 0) {
            $names = @{ pagefile = '分頁檔'; long_paths = '長路徑'; wer = '當機記錄'; bethesda_registry = '遊戲位置'; defender_exclusions = 'Defender 排除'; power_plan = '電源計畫'; game_mode = '遊戲模式'; game_dvr = '遊戲錄影'; auto_hdr = '自動 HDR'; gpu_preference = '顯示卡偏好'; mpo = '多平面疊加'; ntfs_last_access = '檔案存取時間'; ntfs_8dot3 = '短檔名' }
            Say "這些 Windows 設定沒能還原，其他都已還原：$(@($left | ForEach-Object { if ($names[$_]) { $names[$_] } else { $_ } }) -join '、')" "These Windows settings could not be undone, all others were: $($left -join ', ')"
            if (-not $Apply -and (Read-Host (Say '輸入 Y 仍然移除程式，其他鍵取消' 'Type Y to remove the program anyway, anything else to cancel')) -ne 'Y') { exit 1 }
        }
    }
    $gone | ForEach-Object { Remove-Item -LiteralPath $_ -Recurse -Force }
    foreach ($folder in $tools, $To) { if ((Test-Path -LiteralPath $folder) -and -not (Get-ChildItem -LiteralPath $folder -Force)) { Remove-Item -LiteralPath $folder } }
    Say '已移除。' 'Removed.'; exit 0
}
$exe = Join-Path $To 'DragonBreak.exe'
if (-not ($exe, (Join-Path $To 'tools\modops.py'), (Join-Path $To 'config\modlist-catalog.json') | Where-Object { -not (Test-Path -LiteralPath $_) })) { Say "已經安裝在 $To。" "Already installed in $To."; exit 0 }
Say "程式資料夾：$To" "Program folder: $To"
$places[0..1] | ForEach-Object { Say "捷徑：$(Join-Path $_ $link)" "Shortcut: $(Join-Path $_ $link)" }
if (-not $Apply) { Say '這是預覽。加上 -Apply 才會執行。' 'This is a preview. Add -Apply to do it.'; exit 0 }
New-Item -ItemType Directory -Path $To -Force | Out-Null
foreach ($part in $parts[1..($parts.Count - 1)] + '.bootstrap' + $parts[0]) { # the exe last: without it the folder does not count as installed
    $from = Join-Path $here $part
    if (Test-Path -LiteralPath $from -PathType Container) {
        & robocopy.exe $from (Join-Path $To $part) /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP /XD __pycache__ bin /XF *.old *.pre-* *.backup-* | Out-Null
        if ($LASTEXITCODE -ge 8) { throw (Say "複製失敗：$from" "Could not copy $from") }
    } elseif (Test-Path -LiteralPath $from) { Copy-Item -LiteralPath $from -Destination $To }
}
Unblock-File -LiteralPath $exe # its owner allowed this program a moment ago
$shell = New-Object -ComObject WScript.Shell
foreach ($place in $places[0..1]) {
    New-Item -ItemType Directory -Path $place -Force | Out-Null
    $shortcut = $shell.CreateShortcut((Join-Path $place $link))
    $shortcut.TargetPath = $exe; $shortcut.WorkingDirectory = $To; $shortcut.Save()
}
Say "已安裝：$exe" "Installed: $exe"
exit 0
