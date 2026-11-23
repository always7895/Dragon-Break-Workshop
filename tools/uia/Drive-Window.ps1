param(
    [Parameter(Mandatory = $true)][string]$SpecPath
)
# Drives one desktop window through Windows UI Automation (System.Windows.Automation).
# PowerShell 5.1, no third-party modules. Reads a JSON spec, prints one JSON result.
# Spec: {"process": "DynDOLOD64", "title_regex": "", "timeout": 60,
#        "steps": [{"op": "wait_window"|"check"|"select"|"click"|"set_text"|"exists"|"close", "name": "..."}]}
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function Find-Window([string]$process, [string]$titleRegex) {
    $pids = @()
    if ($process) {
        $pids = @(Get-Process -Name $process -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        if ($pids.Count -eq 0) { return $null }
    }
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $windows = $root.FindAll([System.Windows.Automation.TreeScope]::Children,
                             [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($w in $windows) {
        $current = $w.Current
        if ($pids.Count -gt 0 -and ($pids -notcontains $current.ProcessId)) { continue }
        if ($titleRegex -and ($current.Name -notmatch $titleRegex)) { continue }
        return $w
    }
    return $null
}

function Find-Element($window, [string]$name) {
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, $name)
    return $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
}

function Use-Pattern($element, $pattern) {
    $object = $null
    if ($element.TryGetCurrentPattern($pattern, [ref]$object)) { return $object }
    return $null
}

$spec = Get-Content -LiteralPath $SpecPath -Raw -Encoding UTF8 | ConvertFrom-Json
$timeout = [int]$spec.timeout
if ($timeout -le 0) { $timeout = 60 }
$deadline = (Get-Date).AddSeconds($timeout)
$results = @()
$ok = $true
$window = $null
foreach ($step in $spec.steps) {
    $op = [string]$step.op
    $name = [string]$step.name
    $entry = @{ op = $op; name = $name; ok = $false; error = '' }
    try {
        if ($op -eq 'wait_window') {
            while ((Get-Date) -lt $deadline) {
                $window = Find-Window ([string]$spec.process) ([string]$spec.title_regex)
                if ($window) { break }
                Start-Sleep -Milliseconds 500
            }
            if (-not $window) { throw 'window not found before the deadline' }
            $entry.ok = $true
        }
        else {
            if (-not $window) { $window = Find-Window ([string]$spec.process) ([string]$spec.title_regex) }
            if (-not $window) { throw 'window not found' }
            if ($op -eq 'close') {
                $pattern = Use-Pattern $window ([System.Windows.Automation.WindowPattern]::Pattern)
                if (-not $pattern) { throw 'window has no WindowPattern' }
                $pattern.Close()
                $entry.ok = $true
            }
            else {
                $element = $null
                while ((Get-Date) -lt $deadline) {
                    $element = Find-Element $window $name
                    if ($element) { break }
                    Start-Sleep -Milliseconds 500
                }
                if (-not $element) { throw 'element not found: ' + $name }
                if ($op -eq 'exists') { $entry.ok = $true }
                elseif ($op -eq 'click') {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.InvokePattern]::Pattern)
                    if (-not $pattern) { throw 'element has no InvokePattern' }
                    $pattern.Invoke(); $entry.ok = $true
                }
                elseif ($op -eq 'select') {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
                    if (-not $pattern) { throw 'element has no SelectionItemPattern' }
                    $pattern.Select(); $entry.ok = $true
                }
                elseif ($op -eq 'check') {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.TogglePattern]::Pattern)
                    if (-not $pattern) { throw 'element has no TogglePattern' }
                    $want = [System.Windows.Automation.ToggleState]::Off
                    if ($step.state) { $want = [System.Windows.Automation.ToggleState]::On }
                    $guard = 0
                    while ($pattern.Current.ToggleState -ne $want -and $guard -lt 3) { $pattern.Toggle(); $guard++ }
                    if ($pattern.Current.ToggleState -ne $want) { throw 'toggle did not reach the requested state' }
                    $entry.ok = $true
                }
                elseif ($op -eq 'set_text') {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.ValuePattern]::Pattern)
                    if (-not $pattern) { throw 'element has no ValuePattern' }
                    $pattern.SetValue([string]$step.value); $entry.ok = $true
                }
                else { throw 'unknown op: ' + $op }
            }
        }
    }
    catch {
        $entry.error = $_.Exception.Message
        if ($step.optional) { $entry.ok = $true; $entry.skipped = $true }
        else { $ok = $false }
    }
    $results += $entry
    if (-not $ok) { break }
}
@{ ok = $ok; steps = $results } | ConvertTo-Json -Depth 5 -Compress
if (-not $ok) { exit 2 }
