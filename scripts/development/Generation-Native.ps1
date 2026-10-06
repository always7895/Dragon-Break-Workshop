#Requires -Version 5.1
<#
Internal native transport, NOT a generation authorization or a public command.
The execution coordinator must admit the exact tool/recipe and scoped inputs,
create a separate owned writable run, take protection snapshots and hold ownership
before starting this script in a FRESH bounded Windows PowerShell process.
Never invoke it in the controller process or against prepare-generation-context's
committed tree. A request digest is byte binding, not approval or authenticity.
Only the run-generation-context coordinator supplies this internal request.

The coordinator must bound this outer process too (including Add-Type), retain
its raw stdout/stderr and exit status, and independently check protection/output
inventories. Transport success alone cannot establish generation/runtime PASS.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$RequestPath,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$RequestSha256
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false, $true)
if ($MyInvocation.InvocationName -eq '.') { throw 'Generation transport must not be dot-sourced.' }

$handles = New-Object 'System.Collections.Generic.List[System.IDisposable]'
$native = $null
$nativeAttempted = $false
$exitStatus = 1
$result = [ordered]@{
    schema = 'modops.generation-native-transport.v1'
    request_sha256 = $RequestSha256
    state = 'REFUSED'
    reason = 'PREFLIGHT_INCOMPLETE'
    executable = $null
    argv = @()
    working_directory = $null
    environment = $null
    native = $null
    execution_attempted = $false
    executed = $false
    failure_phase = 'PREFLIGHT'
    exception_type = $null
    generation_ready = $false
    runtime_ready = $false
    accepted = $false
}

function Assert-PlainLocalPath {
    param([string]$Path, [bool]$Directory)
    # Reject aliases and alternate data streams before normalising anything.
    if ($Path -notmatch '^[A-Za-z]:\\' -or $Path.Length -gt 259 -or
        $Path.Substring(2).Contains(':') -or $Path.Contains('/') -or
        $Path -match '[\x00-\x1f]' -or $Path -match '~[0-9]') {
        throw 'Unsupported local path.'
    }
    foreach ($part in $Path.Substring(3).Split('\')) {
        if (-not $part -or $part -in @('.', '..') -or $part.EndsWith('.') -or $part.EndsWith(' ')) {
            throw 'Noncanonical path component.'
        }
    }
    $full = [IO.Path]::GetFullPath($Path)
    if (-not [string]::Equals($full, $Path, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Noncanonical path.'
    }
    $item = Get-Item -LiteralPath $full -Force
    if ([bool]$item.PSIsContainer -ne $Directory) { throw 'Unexpected path kind.' }
    while ($null -ne $item) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Reparse ancestry refused.'
        }
        if ($item -is [IO.DirectoryInfo]) { $item = $item.Parent }
        else { $item = $item.Directory }
    }
    return $full
}

function Open-PinnedFile {
    param([string]$Path, [long]$Size, [string]$Sha256)
    $full = Assert-PlainLocalPath $Path $false
    # Hold read-only sharing until child cleanup; disallow writes/deletion while
    # bytes are being consumed. Full sibling/input identity admission belongs to
    # the coordinator, not just this entry-executable pin.
    $stream = [IO.File]::Open($full, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $handles.Add($stream)
    if ($stream.Length -ne $Size) { throw 'Pinned file size mismatch.' }
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
    if ($actual -cne $Sha256) { throw 'Pinned file digest mismatch.' }
    $stream.Position = 0
    return $stream
}

try {
    $requestFile = Assert-PlainLocalPath $RequestPath $false
    $requestInfo = Get-Item -LiteralPath $requestFile -Force
    if ($requestInfo.Length -lt 2 -or $requestInfo.Length -gt 16384) { throw 'Request size out of bounds.' }
    $requestStream = Open-PinnedFile $requestFile $requestInfo.Length $RequestSha256
    $reader = New-Object IO.StreamReader($requestStream, (New-Object Text.UTF8Encoding($false, $true)), $false, 4096, $true)
    try { $requestText = $reader.ReadToEnd() } finally { $reader.Dispose() }
    $request = $requestText | ConvertFrom-Json
    $keys = @($request.PSObject.Properties.Name | Sort-Object)
    if (($keys -join ',') -cne 'admission,engine_request,max_output_bytes,recipe,run_root,schema,timeout_seconds') {
        throw 'Unexpected transport request fields.'
    }
    # The official desktop entry has no authoritative completion producer.
    # Legacy transport requests refuse here before any native launch.
    if ($request.schema -cne 'modops.generation-host-native-request.v1' -or
        $request.recipe -cne 'pandora-4.4.0-beta-modops-host-v1' -or
        $request.run_root -isnot [string] -or
        ($request.timeout_seconds -isnot [int] -and $request.timeout_seconds -isnot [long]) -or
        ($request.max_output_bytes -isnot [int] -and $request.max_output_bytes -isnot [long]) -or
        $request.timeout_seconds -lt 1 -or $request.timeout_seconds -gt 1800 -or
        $request.max_output_bytes -lt 1 -or $request.max_output_bytes -gt 1048576) {
        throw 'Unsupported transport request.'
    }
    $run = Assert-PlainLocalPath $request.run_root $true
    if ($requestFile.StartsWith($run + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Request must be outside native-writable run.'
    }
    $dirs = @{}
    foreach ($rel in @('app', 'host', 'game', 'game\Data', 'output', 'cwd', 'temp', 'home', 'home\local', 'home\roaming', 'bundle')) {
        $dirs[$rel] = Assert-PlainLocalPath ([IO.Path]::Combine($run, $rel)) $true
    }
    foreach ($binding in @($request.engine_request, $request.admission)) {
        if ((@($binding.PSObject.Properties.Name | Sort-Object) -join ',') -cne 'bytes,path,sha256' -or
            $binding.path -isnot [string] -or $binding.sha256 -isnot [string] -or
            $binding.sha256 -cnotmatch '^[0-9a-f]{64}$' -or
            ($binding.bytes -isnot [int] -and $binding.bytes -isnot [long]) -or
            $binding.bytes -lt 2 -or $binding.bytes -gt 8388608) { throw 'Invalid host binding.' }
        if ($binding.path.StartsWith($run + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Host request/admission must be outside native-writable run.'
        }
    }
    $attempt = [IO.Directory]::GetParent($run).FullName
    if (-not [string]::Equals($request.engine_request.path, [IO.Path]::Combine($attempt, 'engine-request.json'), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Engine request ownership differs.'
    }
    $null = Open-PinnedFile $request.engine_request.path ([long]$request.engine_request.bytes) $request.engine_request.sha256
    if ($request.admission.bytes -gt 2097152) { throw 'Admission bound exceeded.' }
    $admissionStream = Open-PinnedFile $request.admission.path ([long]$request.admission.bytes) $request.admission.sha256
    $admissionReader = New-Object IO.StreamReader($admissionStream, (New-Object Text.UTF8Encoding($false, $true)), $false, 4096, $true)
    try { $admission = $admissionReader.ReadToEnd() | ConvertFrom-Json } finally { $admissionReader.Dispose() }
    if ($admission.schema -cne 'modops.engine-host-admission.v1' -or
        $admission.recipe -cne 'pandora-4.4.0-beta-modops-host-v1' -or
        $admission.entry -cne 'Modops.GenerationHost.exe' -or
        $admission.managed_entry -cne 'Modops.GenerationHost.dll' -or
        $admission.engine_commit -cne '8a5a2018188f1b2776ba5434dfe9bc50e1f51d6a' -or
        $admission.api_commit -cne '09fb502677e35daba2faaa86959c5c801d1e7184' -or
        $admission.loader.windows_system_boundary -cne 'qualified-windows-system32-only') {
        throw 'Distinct admitted host identity/loader boundary differs.'
    }
    # Outer coordinator verified this manifest against its registered digest,
    # and retains all file/ancestor pins until its independent postflight. These
    # child pins are an additional check, never a host-reported substitution.
    $members = @($admission.inventory.PSObject.Properties)
    if ($members.Count -lt 1 -or $members.Count -gt 4096) { throw 'Deployment member bound exceeded.' }
    $total = [long]0
    foreach ($member in $members) {
        $rel = [string]$member.Name
        $pair = @($member.Value)
        if ($rel.Contains('\') -or $rel.Contains(':') -or $rel.StartsWith('/') -or
            $pair.Count -ne 2 -or ($pair[0] -isnot [int] -and $pair[0] -isnot [long]) -or
            $pair[0] -lt 1 -or $pair[0] -gt 1073741824 -or $pair[1] -isnot [string] -or
            $pair[1] -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid deployment member.' }
        $total += [long]$pair[0]
        if ($total -gt 2147483648) { throw 'Deployment aggregate bound exceeded.' }
        $file = [IO.Path]::Combine($dirs['host'], $rel.Replace('/', '\'))
        if (-not $file.StartsWith($dirs['host'] + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Deployment escape.' }
        $null = Open-PinnedFile $file ([long]$pair[0]) ([string]$pair[1])
    }
    $exe = [IO.Path]::Combine($dirs['host'], 'Modops.GenerationHost.exe')
    $null = Assert-PlainLocalPath $exe $false
    $helper = [IO.Path]::Combine($PSScriptRoot, 'Bounded-Native.ps1')
    if ($helper.StartsWith($run + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Transport/helper must be outside native-writable run.'
    }
    $helperInfo = Get-Item -LiteralPath $helper -Force
    $null = Open-PinnedFile $helper $helperInfo.Length '98c0bf3757818324828264a275a19ff44e0a79fa49b7a04b4757e6cb1737fdab'
    # Derive Windows directories from the OS API, not an inherited PATH or
    # SystemRoot. No arbitrary request environment or command-line tokens.
    $system = Assert-PlainLocalPath ([Environment]::SystemDirectory) $true
    $windows = Assert-PlainLocalPath ([IO.Directory]::GetParent($system).FullName) $true
    $envBlock = [ordered]@{
        SystemRoot = $windows
        windir = $windows
        SystemDrive = [IO.Path]::GetPathRoot($windows).TrimEnd('\')
        OS = 'Windows_NT'
        PROCESSOR_ARCHITECTURE = 'AMD64'
        PATH = $system + ';' + $windows
        TEMP = $dirs['temp']
        TMP = $dirs['temp']
        LOCALAPPDATA = $dirs['home\local']
        APPDATA = $dirs['home\roaming']
        USERPROFILE = $dirs['home']
        HOME = $dirs['home']
        DOTNET_CLI_HOME = $dirs['home']
        XDG_CACHE_HOME = $dirs['home\local']
        DOTNET_BUNDLE_EXTRACT_BASE_DIR = $dirs['bundle']
        DOTNET_NOLOGO = '1'
        DOTNET_CLI_TELEMETRY_OPTOUT = '1'
        DOTNET_MULTILEVEL_LOOKUP = '0'
        DOTNET_ROLL_FORWARD = 'Disable'
        DOTNET_EnableDiagnostics = '0'
    }
    if (-not [Environment]::Is64BitProcess -or -not [Environment]::Is64BitOperatingSystem) {
        throw 'The pinned recipe requires a 64-bit Windows host.'
    }
    $argv = @('--request', $request.engine_request.path, '--sha256', $request.engine_request.sha256)
    $result.executable = $exe
    $result.argv = $argv
    $result.working_directory = $dirs['cwd']
    $result.environment = $envBlock

    $result.failure_phase = 'ENVIRONMENT_CLOSURE'
    # This process is disposable. Never restore the inherited environment and
    # accidentally allow a later child to inherit credentials/profilers/hooks.
    foreach ($key in @([Environment]::GetEnvironmentVariables('Process').Keys)) {
        [Environment]::SetEnvironmentVariable([string]$key, $null, 'Process')
    }
    foreach ($key in $envBlock.Keys) {
        [Environment]::SetEnvironmentVariable($key, [string]$envBlock[$key], 'Process')
    }
    $observed = [Environment]::GetEnvironmentVariables('Process')
    if ($observed.Count -ne $envBlock.Count) { throw 'Environment closure failed.' }
    foreach ($key in $envBlock.Keys) {
        if ([string]$observed[$key] -cne [string]$envBlock[$key]) { throw 'Environment readback mismatch.' }
    }
    # Add-Type may spawn the platform compiler. It must inherit the closed
    # environment too; the outer coordinator owns/bounds that process tree.
    $result.failure_phase = 'HELPER_LOAD'
    . $helper
    $result.failure_phase = 'NATIVE_EXECUTION'
    $nativeAttempted = $true
    $result.execution_attempted = $true
    $result.executed = $null  # unknown until the bounded helper returns
    $native = Invoke-BoundedNative -FilePath $exe -ArgumentList $argv -WorkingDirectory $dirs['cwd'] `
        -TimeoutSeconds ([int]$request.timeout_seconds) -MaxOutputBytes ([int]$request.max_output_bytes)
    $result.native = $native
    $result.executed = ($native.RootProcessId -gt 0)
    $result.reason = $native.Reason
    # Natural descendant exit must be proven, not merely forced job cleanup.
    if ($native.Reason -ceq 'PASS' -and $native.ExitCode -eq 0 -and
        $native.RootProcessExited -and $native.ProcessTreeClean -and
        $native.PostExitAccounting -ceq 'POST_EXIT_EMPTY' -and
        $native.FinalCleanupAccounting -ceq 'FINAL_CLEANUP_EMPTY' -and
        $native.StdoutUTF8Valid -and $native.StderrUTF8Valid) {
        $result.state = 'TRANSPORT_COMPLETE_UNVERIFIED'
        $result.failure_phase = $null
        $exitStatus = 0
    } else {
        $result.state = 'RETAINED'
        $exitStatus = 5
    }
} catch {
    # Do not echo inherited data or unbounded exception output. The coordinator
    # retains all run bytes on any refusal/interruption, never retries in place.
    $result.reason = 'TRANSPORT_REFUSED_OR_INTERRUPTED'
    $result.exception_type = $_.Exception.GetType().FullName
    if ($nativeAttempted) { $result.state = 'RETAINED'; $exitStatus = 5 }
} finally {
    foreach ($handle in $handles) { $handle.Dispose() }
}
[Console]::Out.WriteLine(($result | ConvertTo-Json -Depth 12 -Compress))
exit $exitStatus
