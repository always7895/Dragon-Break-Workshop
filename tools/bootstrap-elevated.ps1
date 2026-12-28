[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z]:\\[^*?%"<>|\r\n]+\\task\.json$')][string]$TaskFile,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-f]{64}$')][string]$TaskSha256,
    [ValidatePattern('^[A-Za-z]:\\[^*?%"<>|\r\n]+\\Temp\\dbw-[0-9a-f]{32}$')][string]$SealedDir = '',
    [switch]$ValidateOnly,
    [switch]$Rollback
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$KeyMemory = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management'
$KeyFileSystem = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'
$KeyWer = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting'
$KeyWerDumps = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe'
$KeyBethesda = 'HKLM:\SOFTWARE\WOW6432Node\Bethesda Softworks\Skyrim Special Edition'
$Allowed = @(
    'steam', 'vcredist', 'directx', 'media_pack', 'defender_exclusions',
    'pagefile', 'long_paths', 'wer', 'bethesda_registry', 'ntfs_last_access', 'ntfs_8dot3'
)
$TaskKeys = 'actions,backup_dir,cache_root,dump_folder,exclusion_roots,game_root,installers,mo2_root,pagefile,project_root,run_id,schema,settings_sha256,steam_dir'
$env:PSModulePath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\Modules'
$MsSigners = @('Microsoft Corporation', 'Microsoft Windows', 'Microsoft Windows Publisher')
# Microsoft Root Certificate Authority 2010 / 2011, Microsoft Root Certificate Authority, Microsoft Root Authority.
$MsRoots = @('3B1EFD3A66EA28B16697394703A72CA340A05BD5', '8F43288AD272F3103B6FB1428485EA3014C0BCFE',
    'CDD4EEAE6000AC7F40C3802C171E30148030C072', 'A43489159A520F0D93D032CCAF37E7FE20A8B419')
$RunDir, $FailCode, $Acts, $Why = (Split-Path -Parent $TaskFile), 20, @(), 'INSTALLER'
$RunId = Split-Path -Leaf $RunDir
$Result = @{ schema = 'dragonbreak.elevation-result.v1' } + @{ run_id = $RunId } + @{ steps = @{} } + @{ reboot_reasons = @() } + @{ reason = $null } + @{ exit_code = $null }
function Save-Result([int]$Code, [string]$Reason) {
    $Result.exit_code, $Result.reason = $Code, $Reason
    $out = Join-Path $RunDir 'result.json'
    if (Test-Path -LiteralPath $out -PathType Leaf) { [IO.File]::WriteAllText($out, ($Result | ConvertTo-Json -Depth 6)) }
    return $Code
}
trap { exit (Save-Result $FailCode ('EXCEPTION ' + $_.FullyQualifiedErrorId)) }
function Fail([string]$Reason) { exit (Save-Result 20 $Reason) }
function Test-Under([string]$Child, [string]$Parent) { return ($Child.TrimEnd('\') -ieq $Parent.TrimEnd('\') -or $Child.ToLowerInvariant().StartsWith($Parent.TrimEnd('\').ToLowerInvariant() + '\')) }
function Test-Covered([string]$Path, $List) { return [bool](@($List) | Where-Object { $_ -and (Test-Under $Path $_) }) }
function Test-MsRoot($Cert) {
    # The certificate chain must build and end in one of the pinned Microsoft roots.
    $chain = New-Object Security.Cryptography.X509Certificates.X509Chain
    $chain.ChainPolicy.RevocationMode = 'NoCheck'
    $chain.ChainPolicy.VerificationFlags = 'IgnoreNotTimeValid' # the timestamp keeps an old signature valid, and Get-AuthenticodeSignature checked it
    if (-not $Cert -or -not $chain.Build($Cert)) { return $false }
    return $MsRoots -ccontains $chain.ChainElements[$chain.ChainElements.Count - 1].Certificate.Thumbprint
}
function Test-Signed([string]$File, [string]$Publisher = '') {
    # Valid Authenticode, a Microsoft signer name and a Microsoft root.
    $sig = Get-AuthenticodeSignature -LiteralPath $File
    if ($sig.Status -ne 'Valid' -or -not $sig.SignerCertificate) { return $false }
    $name = $sig.SignerCertificate.GetNameInfo('SimpleName', $false)
    if ($Publisher) { return $name -ceq $Publisher } # its hash is pinned as well
    return ($MsSigners -ccontains $name) -and (Test-MsRoot $sig.SignerCertificate)
}
function Test-Reparse([string]$Path) { return [bool]((Get-Item -LiteralPath $Path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) }
function Get-LinkCount([string]$File) {
    # NTFS link count (nNumberOfLinks) via fsutil, -1 when it cannot be read.
    $lines = @(& (Join-Path $env:SystemRoot 'System32\fsutil.exe') hardlink list $File 2>$null | Where-Object { $_ })
    if ($LASTEXITCODE) { return -1 }
    return $lines.Count
}
function Test-SealedDir([string]$Dir) {
    # Made by the elevated stub: Temp\dbw-<32 hex>, protected DACL with only SYSTEM and Administrators.
    $want = '^' + [regex]::Escape((Join-Path $env:SystemRoot 'Temp\dbw-')) + '[0-9a-f]{32}$'
    if ($Dir -cnotmatch $want -or -not (Test-Path -LiteralPath $Dir -PathType Container) -or (Test-Reparse $Dir)) { return $false }
    $acl = [IO.Directory]::GetAccessControl($Dir)
    $sids = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object { $_.IdentityReference.Value } | Sort-Object -Unique) -join ','
    return ($acl.AreAccessRulesProtected -and $sids -ceq 'S-1-5-18,S-1-5-32-544')
}
function Get-DefenderScanner([string]$PlatformRoot, [string]$Fallback) {
    # a.b.c.d[-rev] names only (newest version, then revision): CurrentVersion and other names ignored, reparse points refused.
    $plat = @(Get-ChildItem -LiteralPath $PlatformRoot -Directory -Force -ErrorAction SilentlyContinue | Where-Object {
            $_.Name -match '^([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)(?:-([0-9]+))?$' -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } |
        Sort-Object { [version]$_.Name.Split('-')[0] }, { if (($p = $_.Name.Split('-')).Length -gt 1) { [int]$p[1] } else { 0 } } | Select-Object -Last 1)
    $exe = if ($plat.Count) { Join-Path $plat[0].FullName 'MpCmdRun.exe' } else { $Fallback }
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf) -or (Test-Reparse $exe)) { return $null }
    return $exe
}
function Get-ScanVerdict([int]$Code) { if ($Code -eq 0) { return 'CLEAN' } else { return 'DEFENDER_SCAN_UNAVAILABLE' } }
function Test-SafeDir([string]$Path) {
    $parts = @($Path.Split('\') | Select-Object -Skip 1)
    if ($Path -notmatch '^[A-Za-z]:\\[^*?%"<>|\r\n]*$' -or $Path.Length -le 3 -or $parts -contains '.' -or $parts -contains '..') { return $false }
    if ([IO.Path]::GetFullPath($Path) -cne $Path -or (New-Object IO.DriveInfo $Path.Substring(0, 1)).DriveType -ne 'Fixed') { return $false }
    $programs = if ($Path -match '\\steamapps\\common\\[^\\]+$') { @() } else { @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramW6432) } # Steam's own default library
    foreach ($bad in @($env:SystemRoot, $env:ProgramData, $env:TEMP, $env:TMP) + $programs) { if ($bad -and ((Test-Under $Path $bad) -or (Test-Under $bad $Path))) { return $false } }
    foreach ($h in @($env:USERPROFILE, (Split-Path -Parent $env:USERPROFILE))) { if ($h -and (Test-Under $h $Path)) { return $false } }
    $item = $Path
    while ($item) {
        if ((Test-Path -LiteralPath $item) -and ((Get-Item -LiteralPath $item -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
        $item = Split-Path -Parent $item
    }
    return $true
}
# Validation phase: read-only, runs unelevated under -ValidateOnly. Every failure exits 20 with zero mutations.
if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') { Fail 'CONSTRAINED_LANGUAGE' }
$HashFile = if ($Rollback) { Join-Path $RunDir 'rollback.json' } else { $TaskFile }
if (-not (Test-Path -LiteralPath $HashFile -PathType Leaf) -or (Get-FileHash -LiteralPath $HashFile -Algorithm SHA256).Hash.ToLowerInvariant() -cne $TaskSha256) { Fail 'HASH_MISMATCH' }
if (-not $Rollback) {
    $Task = [IO.File]::ReadAllText($TaskFile) | ConvertFrom-Json
    if (Compare-Object ([string[]]@($Task.PSObject.Properties.Name)) $TaskKeys.Split(',') -CaseSensitive) { Fail 'TASK_KEYS' }
    $Acts = @($Task.actions)
    if ($Task.schema -cne 'dragonbreak.elevation-task.v1' -or $Task.run_id -cnotmatch '^[0-9a-f]{32}$' -or $Task.run_id -cne $RunId) { Fail 'TASK_SCHEMA' }
    if ($Acts.Count -eq 0 -or (@($Allowed | Where-Object { $Acts -ccontains $_ }) -join ',') -cne ($Acts -join ',')) { Fail 'TASK_ACTIONS' }
    if ($RunDir -cne (Join-Path $Task.project_root ".bootstrap\elevate\$RunId")) { Fail 'TASK_PATH' }
    foreach ($r in @($Task.project_root, $Task.game_root, $Task.mo2_root, $Task.backup_dir, $Task.dump_folder) + @($Task.cache_root, $Task.steam_dir | Where-Object { $_ })) { if (-not (Test-SafeDir ([string]$r))) { Fail 'UNSAFE_ROOT' } }
    $SettingsFile = Join-Path $Task.project_root 'config\local-settings.json'
    if ((Get-FileHash -LiteralPath $SettingsFile -Algorithm SHA256).Hash.ToLowerInvariant() -cne $Task.settings_sha256) { Fail 'SETTINGS_HASH' }
    $Settings = [IO.File]::ReadAllText($SettingsFile) | ConvertFrom-Json
    if ([IO.Path]::GetFullPath($Settings.game_root) -ine $Task.game_root -or [IO.Path]::GetFullPath($Settings.mo2_root) -ine $Task.mo2_root) { Fail 'SETTINGS_ROOTS' }
    $Exe = Join-Path $Task.game_root 'SkyrimSE.exe'
    if ((Test-Path -LiteralPath $Exe -PathType Leaf) -and -not ((Get-Item -LiteralPath $Exe).VersionInfo.FileVersion -like '1.7.104*')) { Fail 'GAME_VERSION' }
    $Mo2 = @(Get-ChildItem -LiteralPath $Task.mo2_root -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notin 'tools', 'downloads', 'profiles' }) # left by an earlier start
    if ($Mo2.Count -and -not ($Mo2 | Where-Object { $_.Name -in 'ModOrganizer.exe', 'portable.txt' })) { Fail 'MO2_ROOT' }
    $ExclRoots = @($Task.exclusion_roots)
    if ($ExclRoots.Count -gt 3 -or @($ExclRoots | Where-Object { @($Task.game_root, $Task.mo2_root, $Task.cache_root) -notcontains $_ }).Count) { Fail 'EXCLUSION_ROOTS' }
    $CfgCache = if ($Settings.PSObject.Properties['download_cache_dir']) { [string]$Settings.download_cache_dir } else { '' }
    $CacheOk = $Task.cache_root -and ((Split-Path -Leaf $Task.cache_root) -ceq 'DBW-Cache' -or ($CfgCache -and $Task.cache_root -ieq $CfgCache)) -and (Test-Path -LiteralPath (Join-Path $Task.cache_root 'dbw-cache-index.json'))
    if ($Task.cache_root -and -not $CacheOk) { $ExclRoots = @($ExclRoots | Where-Object { $_ -ne $Task.cache_root }) }
    foreach ($i in @($Task.installers)) { if ($Acts -cnotcontains $i.check -or @('steam', 'vcredist', 'directx') -cnotcontains $i.check -or (Split-Path -Parent $i.path) -cne (Join-Path $Task.project_root '.bootstrap\downloads') -or (Split-Path -Leaf $i.path) -cne $i.filename -or $i.sha256 -cnotmatch '^[0-9a-f]{64}$') { Fail 'INSTALLER_SPEC' } }
    if ($Acts -ccontains 'pagefile') {
        $Current = @((Get-ItemProperty -LiteralPath $KeyMemory).PagingFiles | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        foreach ($e in @($Task.pagefile)) {
            if ($e -notmatch '^([A-Za-z]:)\\pagefile\.sys (\d+) (\d+)$' -or [int]$Matches[2] -lt 1024 -or [int]$Matches[3] -gt 262144 -or [int]$Matches[2] -gt [int]$Matches[3]) { Fail 'PAGEFILE_SPEC' } elseif ($Matches[1] -ine $env:SystemDrive -and $Current -notcontains $e) { Fail 'PAGEFILE_OTHER_DRIVE' } }
        if (@($Current | Where-Object { $_.Substring(0, 2) -ine $env:SystemDrive -and @($Task.pagefile) -notcontains $_ }).Count) { Fail 'PAGEFILE_OTHER_DRIVE' }
        if ((Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile) { Fail 'PAGEFILE_AUTOMATIC' }
    }
}
if ($ValidateOnly) { exit (Save-Result 0 'VALIDATED') }

# Mutation phase (elevated). Each step: snapshot, mutate, read back, restore on mismatch.
$FailCode = 29
if (-not (Test-SealedDir $SealedDir) -or (Split-Path -Parent $PSCommandPath) -cne $SealedDir) { exit (Save-Result 27 'UNSEALED_SCRIPT') }
function Set-Step([string]$Name, [string]$Status, $Detail = $null) { $Result.steps[$Name] = @{ status = $Status } + @{ detail = $Detail } }
function Get-Prior([string]$Key, [string]$Name) {
    $item = Get-Item -LiteralPath $Key -ErrorAction SilentlyContinue
    if ($null -eq $item -or $null -eq $item.GetValue($Name)) { return $null }
    return @{ kind = $item.GetValueKind($Name).ToString() } + @{ value = $item.GetValue($Name, $null, 'DoNotExpandEnvironmentNames') }
}
$Fsutil = Join-Path $env:SystemRoot 'System32\fsutil.exe'
function Get-NtfsLastAccess {
    $txt = (& $Fsutil behavior query disablelastaccess 2>$null) -join "`n"
    if ($LASTEXITCODE -eq 0 -and $txt -match 'DisableLastAccess\s*=\s*(\d)') { return [int]$Matches[1] }
    return $null
}
function Has-Prop($Obj, [string]$Name) {
    return ($Obj -is [hashtable] -and $Obj.ContainsKey($Name)) -or [bool]$Obj.PSObject.Properties[$Name]
}
function Get-Ntfs8dot3([string]$Drive) {
    $lines = @(& $Fsutil 8dot3name query $Drive 2>$null | Where-Object { $_.Trim() })
    if ($LASTEXITCODE -eq 0 -and $lines.Count -ge 1 -and $lines[0] -match '([01])\s*[\uFF08(]') { return [int]$Matches[1] }
    return $null
}
function Get-Ntfs8dot3Reg([string]$Drive) {
    $lines = @(& $Fsutil 8dot3name query $Drive 2>$null | Where-Object { $_.Trim() })
    if ($LASTEXITCODE -eq 0 -and $lines.Count -ge 2 -and $lines[1] -match '([0-3])\s*[\uFF08(]') { return [int]$Matches[1] }
    return $null
}
function Restore-Values($S, [string[]]$Which) {
    if ($Which -contains 'pagefile') { Set-ItemProperty -LiteralPath $KeyMemory -Name PagingFiles -Type $S.paging.kind -Value ([string[]]$S.paging.value) }
    if ($Which -contains 'bethesda_registry') { if ($null -eq $S.bethesda) { Remove-ItemProperty -LiteralPath $KeyBethesda -Name 'Installed Path' -ErrorAction SilentlyContinue } else { Set-ItemProperty -LiteralPath $KeyBethesda -Name 'Installed Path' -Type $S.bethesda.kind -Value $S.bethesda.value } }
    if ($Which -contains 'long_paths') { if ($null -eq $S.long_paths) { Remove-ItemProperty -LiteralPath $KeyFileSystem -Name LongPathsEnabled -ErrorAction SilentlyContinue } else { Set-ItemProperty -LiteralPath $KeyFileSystem -Name LongPathsEnabled -Type $S.long_paths.kind -Value $S.long_paths.value } }
    if ($Which -contains 'wer') {
        if ($null -eq $S.dont_show_ui) { Remove-ItemProperty -LiteralPath $KeyWer -Name DontShowUI -ErrorAction SilentlyContinue } else { Set-ItemProperty -LiteralPath $KeyWer -Name DontShowUI -Type $S.dont_show_ui.kind -Value $S.dont_show_ui.value }
        if (-not $S.dumps_existed) { Remove-Item -LiteralPath $KeyWerDumps -Recurse -ErrorAction SilentlyContinue }
        foreach ($n in @(@('DumpFolder', 'DumpCount', 'DumpType') | Where-Object { $S.dumps_existed })) { if ($null -eq $S.dumps.$n) { Remove-ItemProperty -LiteralPath $KeyWerDumps -Name $n -ErrorAction SilentlyContinue } else { Set-ItemProperty -LiteralPath $KeyWerDumps -Name $n -Type $S.dumps.$n.kind -Value $S.dumps.$n.value } }
    }
    if ($Which -contains 'ntfs_last_access' -and (Has-Prop $S 'ntfs_last_access') -and $null -ne $S.ntfs_last_access) {
        & $Fsutil behavior set disablelastaccess $S.ntfs_last_access | Out-Null
    }
    if ($Which -contains 'ntfs_8dot3' -and (Has-Prop $S 'ntfs_8dot3') -and $null -ne $S.ntfs_8dot3 -and
        (Has-Prop $S 'ntfs_8dot3_drive') -and $S.ntfs_8dot3_drive) {
        & $Fsutil 8dot3name set $S.ntfs_8dot3_drive $S.ntfs_8dot3 | Out-Null
    }
    if ($Which -contains 'ntfs_8dot3' -and (Has-Prop $S 'ntfs_8dot3_reg') -and $null -ne $S.ntfs_8dot3_reg) {
        & $Fsutil 8dot3name set $S.ntfs_8dot3_reg | Out-Null
    }
}
function Invoke-Step([string]$Name, [scriptblock]$Body) {
    if ($Acts -cnotcontains $Name) { return }
    try { & $Body
        Set-Step $Name 'APPLIED' } catch { Restore-Values $Snap @($Name)
        Set-Step $Name 'FAILED_RESTORED' $_.FullyQualifiedErrorId }
}
function Invoke-PayloadScan([string]$File) {
    # Fail closed: Defender off or passive, an unsigned or missing scanner, or any non-zero exit
    # (0x8050800C when WinDefend is disabled) all mean the payload was not scanned.
    $st = Get-MpComputerStatus -ErrorAction SilentlyContinue
    if (-not $st -or -not $st.AntivirusEnabled -or $st.AMRunningMode -ne 'Normal') { return 'DEFENDER_SCAN_UNAVAILABLE' }
    $scanner = Get-DefenderScanner (Join-Path $env:ProgramData 'Microsoft\Windows Defender\Platform') (Join-Path $env:ProgramFiles 'Windows Defender\MpCmdRun.exe')
    if (-not $scanner -or -not (Test-Signed $scanner)) { return 'DEFENDER_SCAN_UNAVAILABLE' }
    if (Test-Covered $File (Get-MpPreference).ExclusionPath) { return 'NOT_CLEAN' }
    & $scanner -Scan -ScanType 3 -File $File -DisableRemediation | Out-Null
    return (Get-ScanVerdict $LASTEXITCODE)
}
function Install-Runtimes {
    # Sources are refused when reparse points or hardlinked, then copied into the sealed folder,
    # re-hashed, signature-checked and scanned there. Only the sealed copy ever runs.
    $staged, $code = @(), 0
    foreach ($i in @($Task.installers)) {
        if ((Test-Reparse $i.path) -or (Get-LinkCount $i.path) -ne 1) { $script:Why = 'INSTALLER_SOURCE_REFUSED'
            return 21 }
        $f = Join-Path $SealedDir $i.filename
        if (Test-Path -LiteralPath $f) { return 21 }
        Copy-Item -LiteralPath $i.path -Destination $f
        if ((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLowerInvariant() -cne $i.sha256 -or -not (Test-Signed $f $(if ($i.check -ceq 'steam') { 'Valve Corp.' } else { '' }))) { return 21 }
        $script:Why = Invoke-PayloadScan $f
        if ($script:Why -ne 'CLEAN') { return 24 }
        $staged += , @($i.check, $f)
    }
    foreach ($s in $staged) {
        if ($code -eq 10) { Set-Step $s[0] 'DEFERRED_REBOOT' } else {
            $dx = Join-Path $SealedDir 'directx'
            $argv = switch ($s[0]) { 'steam' { '/S', "/D=$($Task.steam_dir)" } 'directx' { '/Q', '/C', "/T:$dx" } default { '/install', '/quiet', '/norestart' } }
            $x = (Start-Process -FilePath $s[1] -ArgumentList $argv -Wait -PassThru -WindowStyle Hidden).ExitCode
            if ($s[0] -ceq 'directx' -and $x -eq 0) {
                $setup = Join-Path $dx 'DXSETUP.exe'
                $x = if (Test-Signed $setup) { (Start-Process -FilePath $setup -ArgumentList '/silent' -Wait -PassThru -WindowStyle Hidden).ExitCode } else { 1603 }
            }
            if ($x -notin 0, 1638, 3010) { Set-Step $s[0] 'FAILED' $x } elseif ($x -eq 3010) { Set-Step $s[0] 'APPLIED_REBOOT' $x } else { Set-Step $s[0] 'APPLIED' $x }
            if ($x -notin 0, 1638, 3010) { return 23 } elseif ($x -eq 3010) { $code = 10 }
        }
    }
    return $code
}
if ($Rollback) {
    $S = [IO.File]::ReadAllText($HashFile) | ConvertFrom-Json
    if ($S.schema -cne 'dragonbreak.elevation-rollback.v1' -or $S.run_id -cne $RunId) { exit 28 }
    $Added = @($S.dbw_added | Where-Object { $_ })
    $Apps = @(if ($S.PSObject.Properties['cfa_added']) { $S.cfa_added | Where-Object { $_ } })
    $Left = @(foreach ($a in @($S.actions)) { # one that cannot be undone never holds back the others
            try { Restore-Values $S @($a)
                if ($a -ceq 'defender_exclusions' -and $Added.Count) { Remove-MpPreference -ExclusionPath $Added }
                if ($a -ceq 'defender_exclusions' -and $Apps.Count) { Remove-MpPreference -ControlledFolderAccessAllowedApplications $Apps } } catch { $a } })
    [IO.File]::WriteAllText((Join-Path $RunDir 'left.txt'), ($Left -join "`n"))
    if ($Left.Count) { exit 28 }
    exit 0
}
# Step 0: rollback snapshot into the pre-created user-owned rollback.json, before any mutation.
$RollbackFile = Join-Path $RunDir 'rollback.json'
try {
    $Mo2Drive = if ($Task.mo2_root -and $Task.mo2_root -match '^(?:\\\\\?\\)?([A-Za-z]:)') {
        $Matches[1].ToUpperInvariant()
    } else { $null }
    $Snap = @{ schema = 'dragonbreak.elevation-rollback.v1' } + @{ run_id = $RunId } + @{ actions = $Acts } +
        @{ dbw_added = @() } + @{ cfa_added = @() } + @{ dumps = @{} } +
        @{ paging = Get-Prior $KeyMemory 'PagingFiles' } + @{ long_paths = Get-Prior $KeyFileSystem 'LongPathsEnabled' } +
        @{ dont_show_ui = Get-Prior $KeyWer 'DontShowUI' } + @{ dumps_existed = Test-Path -LiteralPath $KeyWerDumps } +
        @{ bethesda = Get-Prior $KeyBethesda 'Installed Path' } +
        @{ ntfs_last_access = if ($Acts -ccontains 'ntfs_last_access') { Get-NtfsLastAccess } else { $null } } +
        @{ ntfs_8dot3 = if ($Acts -ccontains 'ntfs_8dot3' -and $Mo2Drive) { Get-Ntfs8dot3 $Mo2Drive } else { $null } } +
        @{ ntfs_8dot3_reg = if ($Acts -ccontains 'ntfs_8dot3' -and $Mo2Drive) { Get-Ntfs8dot3Reg $Mo2Drive } else { $null } } +
        @{ ntfs_8dot3_drive = if ($Acts -ccontains 'ntfs_8dot3' -and $Mo2Drive) { $Mo2Drive } else { $null } }
    foreach ($n in 'DumpFolder', 'DumpCount', 'DumpType') { $Snap.dumps[$n] = Get-Prior $KeyWerDumps $n }
    [IO.File]::WriteAllText($RollbackFile, ($Snap | ConvertTo-Json -Depth 6))
} catch { exit (Save-Result 20 'ROLLBACK_SNAPSHOT') }
# Step 1: installers, sealed in the stub's admin-only folder, re-hashed, re-signed and scanned before running (D-4).
$Code = if (@($Task.installers).Count) { Install-Runtimes } else { 0 }
if ($Code -in 21, 23, 24) { exit (Save-Result $Code $Why) }
Invoke-Step 'media_pack' {
    Get-WindowsCapability -Online -Name 'Media.MediaFeaturePack*' | Where-Object { $_.State -ne 'Installed' } | Add-WindowsCapability -Online | Out-Null
    $Result.reboot_reasons += 'media_pack'
}
# Step 2: Defender path exclusions for at most the game, MO2 and DBW-Cache roots.
if ($Acts -ccontains 'defender_exclusions') {
    $st = Get-MpComputerStatus
    if (-not $st.AntivirusEnabled -or $st.AMRunningMode -ne 'Normal') { Set-Step 'defender_exclusions' 'NOT_APPLICABLE' } else {
        $Pref = Get-MpPreference
        if ($Pref.EnableControlledFolderAccess -eq 1) { # it would stop the game, MO2 and our Python from writing to Documents
            $Apps = @('SkyrimSE.exe', 'skse64_loader.exe' | ForEach-Object { Join-Path $Task.game_root $_ }) + @(Join-Path $Task.mo2_root 'ModOrganizer.exe') +
                @(Get-ChildItem -Path (Join-Path $Task.project_root '.bootstrap\python-*\python.exe') | ForEach-Object { $_.FullName })
            $Snap.cfa_added = @($Apps | Where-Object { @($Pref.ControlledFolderAccessAllowedApplications) -notcontains $_ })
        }
        $Snap.dbw_added = @($ExclRoots | Where-Object { -not (Test-Covered $_ (Get-MpPreference).ExclusionPath) })
        [IO.File]::WriteAllText($RollbackFile, ($Snap | ConvertTo-Json -Depth 6))
        if ($Snap.dbw_added.Count) { Add-MpPreference -ExclusionPath $Snap.dbw_added }
        if ($Snap.cfa_added.Count) { Add-MpPreference -ControlledFolderAccessAllowedApplications $Snap.cfa_added }
        $After = (Get-MpPreference).ExclusionPath
        $Kept = @($Snap.dbw_added | Where-Object { @($After) -contains $_ })
        if (@($ExclRoots | Where-Object { -not (Test-Covered $_ $After) }).Count) {
            if ($Kept.Count) { Remove-MpPreference -ExclusionPath $Kept }
            Set-Step 'defender_exclusions' 'BLOCKED_BY_POLICY'
        } else { Set-Step 'defender_exclusions' 'APPLIED' $Snap.dbw_added }
    }
}
# Steps 3-5. The pagefile stays a restart reason until AllocatedBaseSize shows the new size committed.
Invoke-Step 'pagefile' {
    Set-ItemProperty -LiteralPath $KeyMemory -Name PagingFiles -Type MultiString -Value ([string[]]@($Task.pagefile))
    if ((@((Get-ItemProperty -LiteralPath $KeyMemory).PagingFiles) -join '|') -cne (@($Task.pagefile) -join '|')) { throw 'READBACK' }
    $want = [int](@($Task.pagefile)[-1] -split ' ')[1]
    if ([int](@(Get-CimInstance Win32_PageFileUsage) | Measure-Object AllocatedBaseSize -Sum).Sum -lt $want) { $Result.reboot_reasons += 'pagefile' }
}
Invoke-Step 'long_paths' {
    Set-ItemProperty -LiteralPath $KeyFileSystem -Name LongPathsEnabled -Type DWord -Value 1
    if ((Get-ItemProperty -LiteralPath $KeyFileSystem).LongPathsEnabled -ne 1) { throw 'READBACK' }
}
Invoke-Step 'wer' {
    Set-ItemProperty -LiteralPath $KeyWer -Name DontShowUI -Type DWord -Value 1
    if (-not (Test-Path -LiteralPath $KeyWerDumps)) { New-Item -Path $KeyWerDumps -Force | Out-Null }
    New-ItemProperty -LiteralPath $KeyWerDumps -Name DumpFolder -PropertyType ExpandString -Value $Task.dump_folder -Force | Out-Null
    New-ItemProperty -LiteralPath $KeyWerDumps -Name DumpCount -PropertyType DWord -Value 5 -Force | Out-Null
    New-ItemProperty -LiteralPath $KeyWerDumps -Name DumpType -PropertyType DWord -Value 1 -Force | Out-Null
    $w = Get-ItemProperty -LiteralPath $KeyWerDumps
    if ($w.DumpFolder -cne $Task.dump_folder -or $w.DumpCount -ne 5 -or $w.DumpType -ne 1 -or (Get-ItemProperty -LiteralPath $KeyWer).DontShowUI -ne 1) { throw 'READBACK' }
}
Invoke-Step 'bethesda_registry' {
    # B-1: a never-launched game has no Installed Path, and SKSE and the tools resolve the game through it.
    if (-not (Test-Path -LiteralPath $KeyBethesda)) { New-Item -Path $KeyBethesda -Force | Out-Null }
    Set-ItemProperty -LiteralPath $KeyBethesda -Name 'Installed Path' -Type String -Value ($Task.game_root.TrimEnd('\') + '\')
    if ((Get-ItemProperty -LiteralPath $KeyBethesda).'Installed Path' -cne ($Task.game_root.TrimEnd('\') + '\')) { throw 'READBACK' }
}
if ($Acts -ccontains 'ntfs_last_access') {
    if ($Snap.ntfs_last_access -in 1, 3) {
        Set-Step 'ntfs_last_access' 'ALREADY_COMPLIANT' $Snap.ntfs_last_access
    } else {
        Invoke-Step 'ntfs_last_access' {
            & $Fsutil behavior set disablelastaccess 1 | Out-Null
            if ($LASTEXITCODE -ne 0 -or (Get-NtfsLastAccess) -notin 1, 3) { throw 'READBACK' }
        }
    }
}
if ($Acts -ccontains 'ntfs_8dot3') {
    $SysDrive = if ($env:SystemDrive) { $env:SystemDrive.ToUpperInvariant() } else { 'C:' }
    $NeedReg = $Snap.ntfs_8dot3_reg -eq 0 -or ($Snap.ntfs_8dot3_reg -eq 3 -and $Mo2Drive -eq $SysDrive)
    if (-not $Mo2Drive) {
        Set-Step 'ntfs_8dot3' 'NOT_APPLICABLE'
    } elseif (($Snap.ntfs_8dot3_reg -eq 1 -or ($Snap.ntfs_8dot3_reg -eq 3 -and $Mo2Drive -ne $SysDrive)) -or
              (-not $NeedReg -and $Snap.ntfs_8dot3 -eq 1)) {
        Set-Step 'ntfs_8dot3' 'ALREADY_COMPLIANT' $Mo2Drive
    } else {
        try {
            if ($NeedReg) {
                & $Fsutil 8dot3name set 2 | Out-Null
                if ($LASTEXITCODE -ne 0 -or (Get-Ntfs8dot3Reg $Mo2Drive) -ne 2) { throw 'READBACK' }
            }
            & $Fsutil 8dot3name set $Mo2Drive 1 | Out-Null
            if ($LASTEXITCODE -ne 0 -or (Get-Ntfs8dot3 $Mo2Drive) -ne 1) { throw 'READBACK' }
            Set-Step 'ntfs_8dot3' 'APPLIED' $Mo2Drive
        } catch {
            Restore-Values $Snap @('ntfs_8dot3')
            Set-Step 'ntfs_8dot3' 'FAILED_RESTORED' $_.FullyQualifiedErrorId
        }
    }
}
exit (Save-Result $Code 'DONE')
