#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$GoExecutable = $env:MODOPS_GO_EXECUTABLE,
    [string]$ReceiptPath = 'config/post-event181-phase-g-synthetic-d3d11-dxgi-adapter-identity-admission-v1-validation-receipt.json',
    [switch]$SkipFullGoTest
)

throw 'SUPERSEDED_USE_TAKEOVER_V2_EXPLICIT_POLICY'

# Historical implementation retained as unreachable reference, not acceptance authority.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
    Write-Host "$Name=PASS" -ForegroundColor Green
}

function Resolve-GoExecutable {
    if (-not [string]::IsNullOrWhiteSpace($GoExecutable)) {
        $candidate = [IO.Path]::GetFullPath($GoExecutable)
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw 'Configured Go executable is missing' }
        return $candidate
    }
    $commands = @(Get-Command go -CommandType Application -ErrorAction SilentlyContinue)
    if ($commands.Count -eq 0) { throw 'Go is required; set MODOPS_GO_EXECUTABLE or add go to PATH' }
    return [string]$commands[0].Source
}

function Read-JSONNoDuplicateKeys {
    param([Parameter(Mandatory = $true)][string]$Path)
    $pythonCommands = @(Get-Command python -CommandType Application -ErrorAction Stop)
    if ($pythonCommands.Count -eq 0) { throw 'Python is required for strict JSON validation' }
    $program = @'
import json, pathlib, sys

def strict_pairs(pairs):
    result = {}
    folded = set()
    for key, value in pairs:
        normalized = key.casefold()
        if normalized in folded:
            raise ValueError("duplicate or case-folded duplicate JSON key: " + key)
        folded.add(normalized)
        result[key] = value
    return result

path = pathlib.Path(sys.argv[1])
with path.open("r", encoding="utf-8-sig") as stream:
    json.load(stream, object_pairs_hook=strict_pairs)
'@
    & ([string]$pythonCommands[0].Source) -B -c $program $Path
    if ($LASTEXITCODE -ne 0) { throw "Strict JSON validation failed: $Path" }
    return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

$gitRoot = (git rev-parse --show-toplevel).Trim().Replace('\', '/')
if ($LASTEXITCODE -ne 0 -or $gitRoot -ne $Root.Replace('\', '/')) { throw 'CWD/Git root mismatch' }
$head = (git rev-parse HEAD).Trim()
$branch = (git branch --show-current).Trim()
Write-Host "HEAD=$head"
Write-Host "BRANCH=$branch"

$registry = Read-JSONNoDuplicateKeys -Path (Join-Path $Root 'config/project-event-registry.json')
$openAuthority = @($registry.safety_boundary.PSObject.Properties | Where-Object { $_.Value -ne $false })
if ($openAuthority.Count -ne 0) { throw 'Active policy is not the expected fail-closed all-false boundary' }
Write-Host 'CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE'
Write-Host 'RUNTIME_ACTIONS_EXECUTED=false'
Write-Host 'TARGET_OR_TRACE_EXECUTED=false'

$permissionConfig = Read-JSONNoDuplicateKeys -Path (Join-Path $Root '.pi/npm/node_modules/pi-permission-system/config.json')
$permissionPolicy = Read-JSONNoDuplicateKeys -Path (Join-Path $Root '.pi/agent/pi-permissions.jsonc')
if (-not $permissionConfig.enabled -or -not $permissionConfig.yoloMode -or $permissionPolicy.defaultPolicy.tools -ne 'allow') {
    throw 'Pi permission/yolo configuration is not active and allow-default'
}
Write-Host 'PI_PERMISSION_SYSTEM=PASS'
Write-Host 'YOLO_AUTO_APPROVAL=PASS'

$go = Resolve-GoExecutable
Invoke-Checked -Name 'POWERSHELL_COMPATIBILITY' -Command {
    powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File .\scripts\Test-PowerShell-Compatibility-DEV5.ps1
}
Invoke-Checked -Name 'PUBLIC_PRIVACY_REGRESSIONS' -Command { python -B .\scripts\test_check_public_privacy.py }
Invoke-Checked -Name 'GO_MOD_VERIFY' -Command { & $go mod verify }
if (-not $SkipFullGoTest) {
    Invoke-Checked -Name 'GO_TEST' -Command { & $go test -count=1 ./... }
}
Invoke-Checked -Name 'GO_VET' -Command { & $go vet ./... }
Invoke-Checked -Name 'GIT_DIFF_CHECK' -Command { git diff --check }

$receiptFullPath = Join-Path $Root $ReceiptPath
$receipt = Read-JSONNoDuplicateKeys -Path $receiptFullPath
$receiptHead = (git log -1 --format=%H -- $ReceiptPath).Trim()
$receiptParent = (git rev-parse "$receiptHead^").Trim()
if ($receiptParent -ne $receipt.implementation_validation_head) { throw 'Receipt parent does not match bound implementation head' }
if ((git rev-parse "$receiptParent^{tree}").Trim() -ne $receipt.implementation_tree_git_sha1) { throw 'Receipt implementation tree binding mismatch' }
$receiptDelta = @(git diff-tree --no-commit-id --name-only -r $receiptParent $receiptHead)
if ($receiptDelta.Count -ne 1 -or $receiptDelta[0].Replace('\', '/') -ne $ReceiptPath.Replace('\', '/')) { throw 'Receipt commit is not receipt-only' }
if (-not $receipt.non_self_validating_receipt -or $receipt.receipt_commit_validates_itself) { throw 'Receipt self-validation boundary drifted' }
Write-Host 'RECEIPT_TOPOLOGY=PASS'

$ghCommands = @(Get-Command gh -CommandType Application -ErrorAction SilentlyContinue)
if ($ghCommands.Count -eq 0) { throw 'GitHub CLI is required to verify receipt-head acceptance' }
$runs = @(& ([string]$ghCommands[0].Source) run list --commit $receiptHead --limit 20 --json conclusion,headSha,databaseId,workflowName | ConvertFrom-Json)
$acceptedRuns = @($runs | Where-Object { $_.headSha -eq $receiptHead -and $_.conclusion -eq 'success' })
if ($acceptedRuns.Count -lt 1) { throw 'No successful exact receipt-head workflow run was found' }
Write-Host 'RECEIPT_HEAD_INDEPENDENT_REVALIDATION=PASS'

$dirty = @(git status --porcelain --untracked-files=all)
if ($dirty.Count -ne 0) {
    Write-Host 'WORKTREE_CLEAN=FAIL' -ForegroundColor Red
    $dirty | ForEach-Object { Write-Host $_ }
    throw 'Working tree is not clean'
}
Write-Host 'WORKTREE_CLEAN=PASS' -ForegroundColor Green
Write-Host 'TAKEOVER_DEVELOPMENT_REVALIDATION=PASS' -ForegroundColor Green
Write-Host 'FINAL_ACCEPTANCE=FAIL_BLOCKED_BY_MACHINE_AUTHORITY' -ForegroundColor Yellow
exit 2
