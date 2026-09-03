#requires -Version 5.1
<#
.SYNOPSIS
    Phase G DX11 argument-acceptance probe V1.

.DESCRIPTION
    This human-started development probe resolves the exact previously admitted
    Nsight Systems CLI by the privacy-safe V3 identity evidence, rechecks exact
    executable, certificate, CLI-version, and profile-help identity, then runs
    two no-target help commands inside a disposable empty workspace:

      profile --trace=dx11 --help
      profile --trace=modops-invalid-trace-token --help

    Raw command output is never persisted. The retained JSON contains only
    bounded status, exit codes, durations, byte and line counts, SHA-256 values,
    identity continuity, and before/after workspace manifests.

.NOTES
    This script does not launch a target, create a trace, install or update
    software, request network access, or modify drivers, configuration, shaders,
    saves, MOD state, load order, or any production state.

    Even DX11 argument acceptance is not D3D11 tracing capability qualification
    and does not authorize a synthetic trace or runtime measurement.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$schemaVersion = 'modops.phase-g-dx11-argument-acceptance-probe.v1'
$outputFileName = 'Skyrim-ModOps-PhaseG-DX11-ArgumentProbe-v1.json'
$expectedProbeSHA256 = '1E4312C601B8219066E690550D02D9603C9A75E83418E441067A7906C48153B7'
$expectedProbeSchema = 'modops.phase-g-tool-identity-probe.v3'
$expectedProbeStatus = 'IDENTITY_BOUND_CAPABILITY_PROOF_PENDING'
$expectedToolClass = 'NSIGHT_SYSTEMS'
$positiveArguments = @('profile', '--trace=dx11', '--help')
$controlArguments = @('profile', '--trace=modops-invalid-trace-token', '--help')
$maxOutputBytes = 1048576
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$desktop = [Environment]::GetFolderPath('Desktop')
$outputPath = Join-Path $desktop $outputFileName
$probeStage = 'INITIALIZE'
$tempRoot = $null
$workspace = $null
$workspaceRemoved = $false

function Get-SHA256FromBytes {
    param([Parameter(Mandatory = $true)][byte[]]$Bytes)

    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash($Bytes)
        return ([System.BitConverter]::ToString($hash)).Replace('-', '')
    }
    finally {
        if ($null -ne $sha) {
            $sha.Dispose()
        }
    }
}

function Get-FileSHA256 {
    param([Parameter(Mandatory = $true)][string]$Path)

    return (
        Get-FileHash -Algorithm SHA256 -LiteralPath $Path
    ).Hash.ToUpperInvariant()
}

function Get-VersionToken {
    param([AllowEmptyString()][string]$Text)

    $match = [regex]::Match(
        [string]$Text,
        '(?<!\d)(?:20\d{2}\.)?\d+\.\d+(?:\.\d+){1,3}(?!\d)'
    )

    if ($match.Success) {
        return $match.Value
    }

    return ''
}

function Test-SHA256 {
    param([AllowEmptyString()][string]$Value)

    return [regex]::IsMatch([string]$Value, '^[A-Fa-f0-9]{64}$')
}

function Assert-FalseField {
    param(
        [Parameter(Mandatory = $true)]$Object,
        [Parameter(Mandatory = $true)][string]$Name
    )

    $property = $Object.PSObject.Properties[$Name]
    if ($null -eq $property) {
        throw ('MISSING_FIELD_' + $Name.ToUpperInvariant())
    }
    if ([bool]$property.Value) {
        throw ('UNEXPECTED_TRUE_' + $Name.ToUpperInvariant())
    }
}

function Test-PrivacySafeJSON {
    param([Parameter(Mandatory = $true)][string]$JSON)

    $patterns = @(
        '(?i)[A-Z]:\\',
        '(?i)/users/',
        '(?i)/home/',
        '(?i)github\.com/',
        '(?i)private-user-images',
        '(?i)BEGIN [A-Z ]*PRIVATE KEY',
        '(?i)API[_-]?KEY\s*[:=]',
        '(?i)PASSWORD\s*[:=]',
        '(?i)SERVICEPROFILES',
        '(?i)NETWORKSERVICE'
    )

    foreach ($pattern in $patterns) {
        if ($JSON -match $pattern) {
            throw 'PRIVACY_CHECK_FAILED'
        }
    }
}

function New-BaseEvidence {
    return [ordered]@{
        schema_version                           = $schemaVersion
        probe_implementation                     = 'WINDOWS_POWERSHELL_5_1_ASCII_ONLY'
        tool_class                               = $expectedToolClass
        positive_arguments                       = $positiveArguments
        negative_control_arguments               = $controlArguments
        target_argument_present                  = $false
        target_launched                          = $false
        runtime_launched                         = $false
        trace_capture_requested                  = $false
        trace_captured                           = $false
        trace_output_created                     = $false
        game_or_mo2_accessed                     = $false
        installation_performed                   = $false
        network_operation_requested              = $false
        administrator_required                   = $false
        raw_command_output_persisted              = $false
        local_absolute_path_emitted              = $false
        draw_call_count_non_proxy_proven         = $false
        shader_compile_duration_non_proxy_proven = $false
        d3d11_capability_qualified                = $false
        synthetic_trace_authorized               = $false
        runtime_measurement_authorized            = $false
        runtime_authority_granted                = $false
        event182_authorized                      = $false
    }
}

function Merge-Evidence {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Base,
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Extra
    )

    $result = [ordered]@{}
    foreach ($entry in $Base.GetEnumerator()) {
        $result[$entry.Key] = $entry.Value
    }
    foreach ($entry in $Extra.GetEnumerator()) {
        $result[$entry.Key] = $entry.Value
    }
    return $result
}

function Write-Evidence {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Extra
    )

    $data = Merge-Evidence -Base (New-BaseEvidence) -Extra $Extra
    $json = $data | ConvertTo-Json -Depth 14 -Compress
    Test-PrivacySafeJSON -JSON $json
    [System.IO.File]::WriteAllText($outputPath, ($json + "`n"), $utf8NoBom)

    Write-Host ''
    Write-Host 'Phase G DX11 argument probe finished.' -ForegroundColor Green
    Write-Host 'Upload only this JSON file:' -ForegroundColor Cyan
    Write-Host $outputPath
}

function Get-WorkspaceManifest {
    param([Parameter(Mandatory = $true)][string]$Path)

    $lines = New-Object 'System.Collections.Generic.List[string]'
    [uint64]$totalBytes = 0

    $files = @(
        Get-ChildItem `
            -LiteralPath $Path `
            -File `
            -Recurse `
            -Force `
            -ErrorAction Stop |
        Sort-Object FullName
    )

    foreach ($file in $files) {
        if ($file.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw 'WORKSPACE_REPARSE_POINT_DETECTED'
        }

        $relative = $file.FullName.Substring($Path.Length)
        $relative = $relative.TrimStart([char[]]"\/")
        $relative = $relative.Replace('\', '/')
        $hash = Get-FileSHA256 -Path $file.FullName
        [void]$lines.Add(('{0}|{1}|{2}' -f $relative, $file.Length, $hash))
        $totalBytes += [uint64]$file.Length
    }

    $manifestText = ''
    if ($lines.Count -gt 0) {
        $manifestText = [string]::Join("`n", $lines.ToArray()) + "`n"
    }

    return [ordered]@{
        file_count = $files.Count
        total_bytes = $totalBytes
        sha256 = Get-SHA256FromBytes -Bytes $utf8NoBom.GetBytes($manifestText)
    }
}

function Invoke-BoundedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$ToolPath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $savedPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    Push-Location -LiteralPath $WorkingDirectory
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

    try {
        $outputLines = @(& $ToolPath @Arguments 2>&1)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $stopwatch.Stop()
        Pop-Location
        $ErrorActionPreference = $savedPreference
    }

    $text = [string]::Join(
        "`n",
        @($outputLines | ForEach-Object { [string]$_ })
    ) + "`n"
    $bytes = $utf8NoBom.GetBytes($text)

    if ($bytes.Length -gt $maxOutputBytes) {
        throw 'COMMAND_OUTPUT_EXCEEDED_LIMIT'
    }

    return [ordered]@{
        exit_code = [int]$exitCode
        duration_milliseconds = [uint64]$stopwatch.ElapsedMilliseconds
        output_bytes = [uint64]$bytes.Length
        output_lines = [uint64]$outputLines.Count
        output_sha256 = Get-SHA256FromBytes -Bytes $bytes
    }
}

try {
    $probeStage = 'LOCATE_EXACT_V3_PROBE'

    $priorFiles = @(
        Get-ChildItem `
            -LiteralPath $desktop `
            -Filter 'Skyrim-ModOps-PhaseG-ToolProbe-v3*.json' `
            -File `
            -ErrorAction SilentlyContinue |
        Where-Object {
            (Get-FileSHA256 -Path $_.FullName) -eq $expectedProbeSHA256
        }
    )

    if ($priorFiles.Count -ne 1) {
        Write-Evidence -Extra ([ordered]@{
            status = 'IDENTITY_CONTINUITY_MISMATCH'
            probe_stage = 'COMPLETE'
            exact_v3_probe_match_count = $priorFiles.Count
            identity_continuity = $false
            workspace_removed = $true
            next_required_evidence = 'RESTORE_EXACT_V3_PROBE_TO_DESKTOP'
        })
        return
    }

    $priorRaw = [System.IO.File]::ReadAllText(
        $priorFiles[0].FullName,
        [System.Text.Encoding]::UTF8
    )
    $prior = $priorRaw | ConvertFrom-Json

    $probeStage = 'VALIDATE_V3_PROBE'

    if (
        ([string]$prior.schema_version -ne $expectedProbeSchema) -or
        ([string]$prior.status -ne $expectedProbeStatus) -or
        ([string]$prior.probe_stage -ne 'COMPLETE') -or
        ([string]$prior.tool_class -ne $expectedToolClass) -or
        ([int]$prior.candidate_count -ne 1) -or
        (-not [bool]$prior.selected_target_windows_x64) -or
        (-not [bool]$prior.signature_valid)
    ) {
        throw 'V3_PROBE_IDENTITY_INVALID'
    }

    foreach ($field in @(
        'runtime_launched',
        'trace_captured',
        'game_or_mo2_accessed',
        'installation_performed',
        'network_operation_requested',
        'local_absolute_path_emitted',
        'draw_call_count_non_proxy_proven',
        'shader_compile_duration_non_proxy_proven'
    )) {
        Assert-FalseField -Object $prior -Name $field
    }

    foreach ($field in @(
        'executable_sha256',
        'tool_directory_manifest_sha256',
        'signer_certificate_sha256',
        'profile_help_sha256'
    )) {
        $value = [string]$prior.PSObject.Properties[$field].Value
        if (-not (Test-SHA256 -Value $value)) {
            throw ('INVALID_V3_HASH_' + $field.ToUpperInvariant())
        }
    }

    $probeStage = 'LOCATE_EXACT_TOOL'

    $candidatePaths = New-Object 'System.Collections.Generic.List[string]'

    foreach ($command in @(Get-Command nsys.exe -All -ErrorAction SilentlyContinue)) {
        if (
            ($null -ne $command.Source) -and
            (Test-Path -LiteralPath $command.Source -PathType Leaf)
        ) {
            [void]$candidatePaths.Add([string]$command.Source)
        }
    }

    if ($candidatePaths.Count -eq 0) {
        foreach ($programRoot in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
            if ([string]::IsNullOrWhiteSpace([string]$programRoot)) {
                continue
            }

            $nvidiaRoot = Join-Path $programRoot 'NVIDIA Corporation'
            if (-not (Test-Path -LiteralPath $nvidiaRoot -PathType Container)) {
                continue
            }

            foreach ($file in @(
                Get-ChildItem `
                    -LiteralPath $nvidiaRoot `
                    -Filter 'nsys.exe' `
                    -File `
                    -Recurse `
                    -Force `
                    -ErrorAction SilentlyContinue
            )) {
                [void]$candidatePaths.Add([string]$file.FullName)
            }
        }
    }

    $exactTools = @(
        $candidatePaths |
        Sort-Object -Unique |
        Where-Object {
            (Get-FileSHA256 -Path $_) -eq [string]$prior.executable_sha256
        }
    )

    if ($exactTools.Count -ne 1) {
        Write-Evidence -Extra ([ordered]@{
            status = 'IDENTITY_CONTINUITY_MISMATCH'
            probe_stage = 'COMPLETE'
            exact_tool_match_count = $exactTools.Count
            identity_continuity = $false
            workspace_removed = $true
            next_required_evidence = 'REQUALIFY_EXACT_TOOL_IDENTITY'
        })
        return
    }

    $toolPath = [string]$exactTools[0]

    $probeStage = 'VERIFY_IDENTITY_CONTINUITY'

    $signature = Get-AuthenticodeSignature -LiteralPath $toolPath
    $certificateSHA256 = ''

    if ($null -ne $signature.SignerCertificate) {
        $certificateSHA256 = Get-SHA256FromBytes `
            -Bytes $signature.SignerCertificate.RawData
    }

    $savedPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $versionLines = @(& $toolPath --version 2>&1)
        $versionExitCode = $LASTEXITCODE
        $profileHelpLines = @(& $toolPath profile --help 2>&1)
        $profileHelpExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $savedPreference
    }

    $versionText = [string]::Join(
        "`n",
        @($versionLines | ForEach-Object { [string]$_ })
    )
    $cliVersion = Get-VersionToken -Text $versionText

    $profileHelpText = [string]::Join(
        "`n",
        @($profileHelpLines | ForEach-Object { [string]$_ })
    ) + "`n"
    $profileHelpSHA256 = Get-SHA256FromBytes `
        -Bytes $utf8NoBom.GetBytes($profileHelpText)

    $identityContinuity = (
        ($signature.Status.ToString() -eq 'Valid') -and
        ($certificateSHA256 -eq [string]$prior.signer_certificate_sha256) -and
        ($cliVersion -eq [string]$prior.cli_version) -and
        ($versionExitCode -eq 0) -and
        ($profileHelpExitCode -eq 0) -and
        ($profileHelpSHA256 -eq [string]$prior.profile_help_sha256)
    )

    if (-not $identityContinuity) {
        Write-Evidence -Extra ([ordered]@{
            status = 'IDENTITY_CONTINUITY_MISMATCH'
            probe_stage = 'COMPLETE'
            identity_continuity = $false
            signature_valid = ($signature.Status.ToString() -eq 'Valid')
            cli_version = $cliVersion
            profile_help_sha256 = $profileHelpSHA256
            tool_directory_manifest_sha256 = [string]$prior.tool_directory_manifest_sha256
            tool_directory_manifest_rechecked = $false
            workspace_removed = $true
            next_required_evidence = 'REQUALIFY_EXACT_TOOL_IDENTITY'
        })
        return
    }

    $probeStage = 'CREATE_DISPOSABLE_WORKSPACE'

    $tempRoot = [System.IO.Path]::GetTempPath()
    $workspace = Join-Path `
        $tempRoot `
        ('modops-phase-g-dx11-' + [Guid]::NewGuid().ToString('N'))

    [System.IO.Directory]::CreateDirectory($workspace) | Out-Null

    $before = Get-WorkspaceManifest -Path $workspace

    $probeStage = 'RUN_POSITIVE_HELP_COMMAND'
    $positive = Invoke-BoundedCommand `
        -ToolPath $toolPath `
        -Arguments $positiveArguments `
        -WorkingDirectory $workspace

    $probeStage = 'RUN_NEGATIVE_CONTROL_HELP_COMMAND'
    $control = Invoke-BoundedCommand `
        -ToolPath $toolPath `
        -Arguments $controlArguments `
        -WorkingDirectory $workspace

    $probeStage = 'VERIFY_WORKSPACE_MANIFEST'
    $after = Get-WorkspaceManifest -Path $workspace

    $noFileDelta = (
        ($before.file_count -eq $after.file_count) -and
        ($before.total_bytes -eq $after.total_bytes) -and
        ($before.sha256 -eq $after.sha256)
    )

    $probeStage = 'REMOVE_DISPOSABLE_WORKSPACE'
    Remove-Item -LiteralPath $workspace -Recurse -Force -ErrorAction Stop
    $workspaceRemoved = -not (Test-Path -LiteralPath $workspace)

    if (-not $workspaceRemoved) {
        throw 'WORKSPACE_REMOVAL_FAILED'
    }

    $outputHashesDiffer = (
        [string]$positive.output_sha256 -ne [string]$control.output_sha256
    )

    if (-not $noFileDelta) {
        $status = 'FILESYSTEM_SIDE_EFFECT_DETECTED'
        $next = 'REVIEW_CLI_SIDE_EFFECTS_BEFORE_FURTHER_PROBING'
        $accepted = $false
    }
    elseif (
        ([int]$positive.exit_code -eq 0) -and
        ([int]$control.exit_code -ne 0) -and
        $outputHashesDiffer
    ) {
        $status = 'DX11_ARGUMENT_ACCEPTED'
        $next = 'SEPARATE_SYNTHETIC_D3D11_TRACE_PROOF_PLAN'
        $accepted = $true
    }
    else {
        $status = 'INCONCLUSIVE_PARSER_BEHAVIOR'
        $next = 'REVIEW_EXACT_ARGUMENT_PARSER_BEHAVIOR'
        $accepted = $false
    }

    Write-Evidence -Extra ([ordered]@{
        status = $status
        probe_stage = 'COMPLETE'
        identity_continuity = $true
        signature_valid = $true
        cli_version = $cliVersion
        executable_sha256 = [string]$prior.executable_sha256
        signer_certificate_sha256 = $certificateSHA256
        profile_help_sha256 = $profileHelpSHA256
        tool_directory_manifest_sha256 = [string]$prior.tool_directory_manifest_sha256
        tool_directory_manifest_rechecked = $false
        positive_result = $positive
        negative_control_result = $control
        output_hashes_differ = $outputHashesDiffer
        before_workspace_manifest = $before
        after_workspace_manifest = $after
        no_filesystem_delta = $noFileDelta
        workspace_removed = $workspaceRemoved
        dx11_argument_accepted = $accepted
        next_required_evidence = $next
    })
}
catch {
    if (
        ($null -ne $workspace) -and
        (Test-Path -LiteralPath $workspace)
    ) {
        try {
            Remove-Item `
                -LiteralPath $workspace `
                -Recurse `
                -Force `
                -ErrorAction Stop
            $workspaceRemoved = -not (Test-Path -LiteralPath $workspace)
        }
        catch {
            $workspaceRemoved = $false
        }
    }
    else {
        $workspaceRemoved = $true
    }

    $safeStage = [regex]::Replace(
        [string]$probeStage,
        '[^A-Z0-9_]',
        '_'
    )

    if ([string]::IsNullOrWhiteSpace($safeStage)) {
        $safeStage = 'UNKNOWN'
    }

    Write-Evidence -Extra ([ordered]@{
        status = 'PROBE_FAILED'
        probe_stage = $safeStage
        error_code = ($safeStage + '_FAILED')
        error_type = $_.Exception.GetType().FullName
        error_hresult = [int]$_.Exception.HResult
        identity_continuity = $false
        workspace_removed = $workspaceRemoved
        next_required_evidence = 'REPAIR_DX11_ARGUMENT_ACCEPTANCE_PROBE'
    })
}
