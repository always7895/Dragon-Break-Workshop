param(
    [Parameter(Mandatory = $true)][string]$SpecPath
)
# Drives one desktop window through Windows UI Automation (System.Windows.Automation).
# PowerShell 5.1, no third-party modules. Reads a JSON spec, prints one JSON result.
# Spec: {"process": "DynDOLODx64|DynDOLOD64", "title_regex": "", "timeout": 60,
#        "steps": [{"op": "wait_window"|"check"|"select"|"click"|"set_text"|"exists"|"close",
#                   "id": "...", "name": "...", "fallbacks": ["..."],
#                   "timeout": 10, "window": "..."}]}
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

# Process ids of the launched process and all its descendants (MO2 "run" starts the tool as a
# child of ModOrganizer.exe, so the tool window never belongs to the launcher pid itself).
function Get-TreePids([int]$rootPid) {
    $all = @($rootPid)
    if ($rootPid -le 0) { return @() }
    try {
        $rows = @(Get-CimInstance Win32_Process -ErrorAction Stop | Select-Object ProcessId, ParentProcessId)
        $grew = $true
        while ($grew) {
            $grew = $false
            foreach ($r in $rows) {
                if (($all -contains [int]$r.ParentProcessId) -and ($all -notcontains [int]$r.ProcessId)) {
                    $all += [int]$r.ProcessId; $grew = $true
                }
            }
        }
    }
    catch {}
    return $all
}

function Resolve-Pids([string]$process) {
    $pids = @()
    if ($process) {
        $names = @($process -split "\|" | Where-Object { $_ })
        if ($names.Count -gt 0) {
            $pids = @(Get-Process -Name $names -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        }
    }
    if ($script:rootPid -gt 0) {
        foreach ($t in (Get-TreePids $script:rootPid)) {
            if ($pids -notcontains $t) { $pids += $t }
        }
    }
    return $pids
}

$script:rootPid = 0
$script:dialogText = ""

function Find-Windows([string]$process, [string]$titleRegex) {
    $pids = @()
    if ($process -or $script:rootPid -gt 0) {
        $pids = @(Resolve-Pids $process)
        if ($pids.Count -eq 0) { return @() }
    }
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $windows = $root.FindAll([System.Windows.Automation.TreeScope]::Children,
                             [System.Windows.Automation.Condition]::TrueCondition)
    $foundWindows = @()
    foreach ($w in $windows) {
        try {
            $current = $w.Current
            if ($pids.Count -gt 0 -and ($pids -notcontains $current.ProcessId)) { continue }
            if ($titleRegex -and ($current.Name -notmatch $titleRegex)) { continue }
            if ($current.NativeWindowHandle -eq 0) { continue }
            $foundWindows += $w
        }
        catch {
            continue
        }
    }
    return $foundWindows
}

function Test-WindowAlive($window) {
    if (-not $window) { return $false }
    try {
        return ($window.Current.NativeWindowHandle -ne 0)
    }
    catch {
        return $false
    }
}

function Find-ByProperty($window, $prop, [string]$value) {
    if (-not $value) { return $null }
    $condition = New-Object System.Windows.Automation.PropertyCondition($prop, $value)
    return $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
}

function Find-Element($window, $step) {
    $idList = @()
    if ($step.id) { $idList += [string]$step.id }
    if ($step.ids) { foreach ($i in $step.ids) { if ($i) { $idList += [string]$i } } }
    foreach ($id in $idList) {
        $el = Find-ByProperty $window ([System.Windows.Automation.AutomationElement]::AutomationIdProperty) $id
        if ($el) { return $el }
    }
    $nameList = @()
    if ($step.name) { $nameList += [string]$step.name }
    if ($step.names) { foreach ($n in $step.names) { if ($n) { $nameList += [string]$n } } }
    if ($step.fallbacks) { foreach ($n in $step.fallbacks) { if ($n) { $nameList += [string]$n } } }
    foreach ($n in $nameList) {
        $el = Find-ByProperty $window ([System.Windows.Automation.AutomationElement]::NameProperty) $n
        if ($el) { return $el }
    }
    # Delphi VCL exposes numeric AutomationIds and may keep the "&" accelerator marker in a
    # caption ("&Start"): compare names with the marker and case removed as a last resort.
    if ($nameList.Count -gt 0) {
        $wanted = @($nameList | ForEach-Object { Normalize-UiName $_ })
        $scanned = 0
        foreach ($el in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                        [System.Windows.Automation.Condition]::TrueCondition)) {
            $scanned++
            if ($scanned -gt 3000) { break }
            try {
                $have = Normalize-UiName $el.Current.Name
                if ($wanted -contains $have) { return $el }
                # DynDOLOD world list rows read "EditorID (FULL name) - plugin" (live run 31)
                foreach ($w in $wanted) { if ($have.StartsWith($w + " (")) { return $el } }
            }
            catch { continue }
        }
    }
    return $null
}

function Find-StepScope($cand, [string]$stepTitle) {
    if (-not $cand -or -not $stepTitle) { return $cand }
    try {
        if ([string]$cand.Current.Name -match $stepTitle) { return $cand }
        $winCond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
            [System.Windows.Automation.ControlType]::Window)
        foreach ($sub in $cand.FindAll([System.Windows.Automation.TreeScope]::Descendants, $winCond)) {
            try {
                if ([string]$sub.Current.Name -match $stepTitle) { return $sub }
            }
            catch { continue }
        }
    }
    catch {}
    return $cand
}

function Normalize-UiName([string]$text) {
    if (-not $text) { return "" }
    return (($text -replace "&", "") -replace "\s+", " ").Trim().ToLowerInvariant()
}

# Names, AutomationIds and control types of the process windows, kept in the failure evidence
# so the next run records what the tool really exposes (capped to 500 rows).
function Get-UiTree([string]$process) {
    $rows = @()
    try {
        $pids = @(Resolve-Pids $process)
        $root = [System.Windows.Automation.AutomationElement]::RootElement
        $tops = $root.FindAll([System.Windows.Automation.TreeScope]::Children,
                              [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($w in $tops) {
            try {
                $c = $w.Current
                if ($pids.Count -eq 0) {
                    if ($rows.Count -lt 60) { $rows += @{ depth = -1; name = [string]$c.Name; class = [string]$c.ClassName } }
                    continue
                }
                if ($pids -notcontains $c.ProcessId) { continue }
                $rows += @{ depth = 0; name = [string]$c.Name; id = [string]$c.AutomationId
                            type = [string]$c.ControlType.ProgrammaticName; class = [string]$c.ClassName
                            enabled = [bool]$c.IsEnabled; offscreen = [bool]$c.IsOffscreen
                            handle = [int]$c.NativeWindowHandle; pid = [int]$c.ProcessId }
                foreach ($k in $w.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                          [System.Windows.Automation.Condition]::TrueCondition)) {
                    if ($rows.Count -ge 500) { break }
                    try {
                        $kc = $k.Current
                        if ($kc.IsOffscreen -and ([string]$kc.ControlType.ProgrammaticName -eq "ControlType.ListItem")) { continue }
                        $rows += @{ depth = 1; name = [string]$kc.Name; id = [string]$kc.AutomationId
                                    type = [string]$kc.ControlType.ProgrammaticName; class = [string]$kc.ClassName
                                    enabled = [bool]$kc.IsEnabled; offscreen = [bool]$kc.IsOffscreen }
                    }
                    catch { continue }
                }
            }
            catch { continue }
        }
    }
    catch { $rows += @{ depth = -2; name = "tree dump failed: " + $_.Exception.Message } }
    return $rows
}

# A message box owned by the tool (class TMessageForm, or a modal window with Ignore, Abort,
# Retry or "Exit <tool>" buttons). Returns its title and text, or "" when the window is no dialog.
# It is only read, never clicked: Ignore must never be answered by automation.
function Get-ToolDialogText($window) {
    try {
        $buttons = @()
        foreach ($b in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                 (New-Object System.Windows.Automation.PropertyCondition(
                     [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
                     [System.Windows.Automation.ControlType]::Button)))) {
            $buttons += [string]$b.Current.Name
        }
        # Only a Delphi message box or a modal window; the tool's main and progress windows
        # (which may carry Abort or Exit buttons) are never dialogs.
        $modal = $false
        $wp = Use-Pattern $window ([System.Windows.Automation.WindowPattern]::Pattern)
        if ($wp) { $modal = [bool]$wp.Current.IsModal }
        $isDialog = ([string]$window.Current.ClassName -eq "TMessageForm") -or
                    ($modal -and (@($buttons | Where-Object { $_ -match "^&?(Ignore|Abort|Retry)$|^Exit " }).Count -gt 0))
        if (-not $isDialog) { return "" }
        $texts = @()
        foreach ($t in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                 (New-Object System.Windows.Automation.PropertyCondition(
                     [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
                     [System.Windows.Automation.ControlType]::Text)))) {
            $name = [string]$t.Current.Name
            if ($name) { $texts += $name }
        }
        return ([string]$window.Current.Name) + ": " + ($texts -join " ") + " [buttons: " + ($buttons -join ", ") + "]"
    }
    catch { return "" }
}

# A Win32 TaskDialog (class "#32770", MainInstruction text, content link) owned by the tool is a
# child of the tool window in the UI tree, never a top-level window. Returns the dialog and its
# children as name/id/type/class rows; modops_uia.task_dialog_text formats them. Read only.
function Get-TaskDialogRows($window) {
    $rows = @()
    try {
        $dialogs = @()
        if ([string]$window.Current.ClassName -eq "#32770") { $dialogs += $window }
        $byClass = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ClassNameProperty, "#32770")
        foreach ($d in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $byClass)) { $dialogs += $d }
        foreach ($d in $dialogs) {
            $dc = $d.Current
            $rows += @{ depth = 0; name = [string]$dc.Name; id = [string]$dc.AutomationId
                        type = [string]$dc.ControlType.ProgrammaticName; class = [string]$dc.ClassName }
            foreach ($k in $d.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                      [System.Windows.Automation.Condition]::TrueCondition)) {
                if ($rows.Count -ge 80) { break }
                try {
                    $kc = $k.Current
                    $rows += @{ depth = 1; name = [string]$kc.Name; id = [string]$kc.AutomationId
                                type = [string]$kc.ControlType.ProgrammaticName; class = [string]$kc.ClassName }
                }
                catch { continue }
            }
        }
    }
    catch { return @() }
    return $rows
}

# The tool's modal error box (DynDOLOD: a task dialog whose CCPushButton is named "Exit DynDOLOD"). Returns its title and texts, or "" when absent. Read only.
function Get-ErrorPaneText($window, [string]$paneName) {
    if (-not $paneName) { return "" }
    try {
        # Name + task-dialog button class: the live box reports it as a Button (L1 run 24 probe).
        $named = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::NameProperty, $paneName)
        $hit = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $named)
        if (-not $hit -or $hit.Current.ClassName -ne "CCPushButton") { return "" }
        $texts = @()
        foreach ($t in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                       [System.Windows.Automation.Condition]::TrueCondition)) {
            try {
                $type = $t.Current.ControlType
                if ($type -ne [System.Windows.Automation.ControlType]::Text -and
                    $type -ne [System.Windows.Automation.ControlType]::Edit) { continue }
                $name = [string]$t.Current.Name
                if (-not $name) {
                    $vp = Use-Pattern $t ([System.Windows.Automation.ValuePattern]::Pattern)
                    if ($vp) { $name = [string]$vp.Current.Value }
                }
                if ($name) { $texts += $name }
            }
            catch { continue }
        }
        # The buttons let the caller tell the tool's success prompt ("Exit TexGen, zip and exit, ...")
        # from a real error box; without them the completion prompt looked like an error (run 29).
        $buttons = @()
        foreach ($b in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                 (New-Object System.Windows.Automation.PropertyCondition(
                     [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
                     [System.Windows.Automation.ControlType]::Button)))) {
            $buttons += [string]$b.Current.Name
        }
        return ([string]$window.Current.Name) + ": " + ($texts -join " ") + " [buttons: " + ($buttons -join ", ") + "]"
    }
    catch { return "" }
}

function Use-Pattern($element, $pattern) {
    $object = $null
    if ($element.TryGetCurrentPattern($pattern, [ref]$object)) { return $object }
    return $null
}

function Step-TimeoutSeconds($step, [int]$defaultTimeout) {
    if ($step.timeout -and ([int]$step.timeout) -gt 0) { return [int]$step.timeout }
    if ($step.optional) { return [Math]::Min($defaultTimeout, 10) }
    return $defaultTimeout
}

function Find-BlockingDialog($spec, $step, [string]$label) {
    $isCompletion = ($label -match "^(Save and Exit|Save & Exit|Exit DynDOLOD|Exit TexGen)$")
    foreach ($w in @(Find-Windows ([string]$spec.process) "")) {
        if ($label -ne [string]$spec.error_pane -and -not $isCompletion) {
            $paneText = Get-ErrorPaneText $w ([string]$spec.error_pane)
            if ($paneText) { return $paneText }
        }
        try {
            $dlg = Find-ByProperty $w ([System.Windows.Automation.AutomationElement]::AutomationIdProperty) "MainInstruction"
            if ($dlg -and $dlg.Current.Name -match "not allowed|cannot|can't|failed|error|invalid") {
                return [string]$dlg.Current.Name
            }
        }
        catch {}
        try {
            if (-not (Find-Element (Find-StepScope $w ([string]$step.window)) $step)) {
                $boxText = Get-ToolDialogText $w
                if ($boxText) { return $boxText }
            }
        }
        catch {}
    }
    return ""
}

function Send-ButtonClick($element) {
    if (-not $element) { return $false }
    try {
        if (-not $element.Current.IsEnabled) { return $false }
        if ($element.Current.ControlType -ne [System.Windows.Automation.ControlType]::Button) { return $false }
        $hwnd = [int]$element.Current.NativeWindowHandle
        if ($hwnd -eq 0) { return $false }
        if (-not ("ModOpsUiaNative" -as [type])) {
            Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class ModOpsUiaNative {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern bool PostMessageW(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
}
"@
        }
        if ([ModOpsUiaNative]::PostMessageW([IntPtr]$hwnd, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)) {
            Start-Sleep -Milliseconds 300
            return $true
        }
    }
    catch {}
    return $false
}

function Invoke-ClickWithRetry($element, $window, $spec, $step, [string]$stepTitle, [string]$label, [datetime]$stepDeadline) {
    $lastErr = ""
    $currentEl = $element
    $currentWin = $window
    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        if ($attempt -gt 0 -and (Get-Date) -ge $stepDeadline) { break }
        try {
            $wp = Use-Pattern $currentWin ([System.Windows.Automation.WindowPattern]::Pattern)
            if ($wp -and $wp.Current.WindowVisualState -eq [System.Windows.Automation.WindowVisualState]::Minimized) {
                $wp.SetWindowVisualState([System.Windows.Automation.WindowVisualState]::Normal)
                Start-Sleep -Milliseconds 150
            }
        }
        catch {}
        try { $currentEl.SetFocus() } catch {}
        try {
            $pattern = Use-Pattern $currentEl ([System.Windows.Automation.InvokePattern]::Pattern)
            if ($pattern) { $pattern.Invoke(); return }
            $sel = Use-Pattern $currentEl ([System.Windows.Automation.SelectionItemPattern]::Pattern)
            if ($sel) { $sel.Select(); return }
            $tog = Use-Pattern $currentEl ([System.Windows.Automation.TogglePattern]::Pattern)
            if (-not $tog) { throw "element has no InvokePattern or SelectionItemPattern" }
            $tog.Toggle(); return
        }
        catch {
            $lastErr = $_.Exception.Message
            if ($lastErr -eq "element has no InvokePattern or SelectionItemPattern") { throw }
            $blocking = Find-BlockingDialog $spec $step $label
            if ($blocking) { throw "tool dialog: " + $blocking }
            if ((Get-Date) -ge $stepDeadline) { break }
            Start-Sleep -Milliseconds 500
            $refound = $null
            foreach ($cand in @(Find-Windows ([string]$spec.process) $stepTitle)) {
                $el = Find-Element (Find-StepScope $cand $stepTitle) $step
                if ($el -and $el.Current.IsEnabled) { $refound = $el; $currentWin = $cand; break }
            }
            if (-not $refound -and $stepTitle) {
                foreach ($cand in @(Find-Windows ([string]$spec.process) "")) {
                    $el = Find-Element (Find-StepScope $cand $stepTitle) $step
                    if ($el -and $el.Current.IsEnabled) { $refound = $el; $currentWin = $cand; break }
                }
            }
            if ($refound) { $currentEl = $refound }
        }
    }
    $blocking = Find-BlockingDialog $spec $step $label
    if ($blocking) { throw "tool dialog: " + $blocking }
    if (Send-ButtonClick $currentEl) { return }
    $cls = ""; $typ = ""; $en = $false; $off = $false; $hwnd = 0
    try {
        $c = $currentEl.Current
        $cls = [string]$c.ClassName; $typ = [string]$c.ControlType.ProgrammaticName
        $en = [bool]$c.IsEnabled; $off = [bool]$c.IsOffscreen; $hwnd = [int]$c.NativeWindowHandle
    }
    catch {}
    throw "$lastErr [class=$cls type=$typ enabled=$en offscreen=$off hwnd=$hwnd]"
}

$spec = Get-Content -LiteralPath $SpecPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($spec.root_pid) { $script:rootPid = [int]$spec.root_pid }
$defaultTimeout = [int]$spec.timeout
if ($defaultTimeout -le 0) { $defaultTimeout = 60 }
$results = @()
$ok = $true
$window = $null
foreach ($step in $spec.steps) {
    $op = [string]$step.op
    $label = if ($step.name) { [string]$step.name } elseif ($step.id) { [string]$step.id } else { "" }
    $entry = @{ op = $op; name = $label; ok = $false; error = "" }
    $stepTimeout = Step-TimeoutSeconds $step $defaultTimeout
    $script:dialogText = ""
    $stepDeadline = (Get-Date).AddSeconds($stepTimeout)
    $stepTitle = if ($step.window) { [string]$step.window } elseif ($step.title_regex) { [string]$step.title_regex } else { [string]$spec.title_regex }
    try {
        if ($op -eq "dialog") {
            $entry.ok = $true
            foreach ($w in @(Find-Windows ([string]$spec.process) "")) {
                $text = Get-ErrorPaneText $w ([string]$spec.error_pane)
                if (-not $text) { $text = Get-ToolDialogText $w }
                if ($text) { $entry.ok = $false; $entry.error = "tool dialog: " + $text; $ok = $false; break }
                $taskRows = @(Get-TaskDialogRows $w)
                if ($taskRows.Count -gt 0) {
                    $entry.ok = $false; $entry.error = "tool dialog: #32770"; $entry.dialog_rows = $taskRows
                    $ok = $false; break
                }
            }
        }
        elseif ($op -eq "wait_window") {
            while ((Get-Date) -lt $stepDeadline) {
                $found = @(Find-Windows ([string]$spec.process) $stepTitle)
                if ($found.Count -gt 0) { $window = $found[0]; break }
                Start-Sleep -Milliseconds 500
            }
            if (-not $window) { throw "window not found before the deadline" }
            $wp = Use-Pattern $window ([System.Windows.Automation.WindowPattern]::Pattern)
            if ($wp) { try { $null = $wp.WaitForInputIdle(5000) } catch {} }
            $entry.ok = $true
        }
        else {
            if ($op -eq "close") {
                if (-not (Test-WindowAlive $window) -or $step.window -or $step.title_regex) {
                    $found = @(Find-Windows ([string]$spec.process) $stepTitle)
                    if ($found.Count -gt 0) { $window = $found[0] } else { $window = $null }
                }
                if (-not $window) { throw "window not found" }
                $pattern = Use-Pattern $window ([System.Windows.Automation.WindowPattern]::Pattern)
                if (-not $pattern) { throw "window has no WindowPattern" }
                $pattern.Close()
                $entry.ok = $true
            }
            else {
                $element = $null
                $needEnabled = ($op -ne "exists")
                while ((Get-Date) -lt $stepDeadline) {
                    if ($step.unless -and @(Find-Windows ([string]$spec.process) "" | Where-Object { [string](Find-StepScope $_ ([string]$step.unless)).Current.Name -match [string]$step.unless }).Count -gt 0) { throw "not needed, the window after it is open" }
                    $candidates = @()
                    if (-not ($step.window -or $step.title_regex) -and (Test-WindowAlive $window)) {
                        $candidates += $window
                    }
                    $top = @(Find-Windows ([string]$spec.process) $stepTitle)
                    foreach ($w in $top) { $candidates += $w }
                    if ($candidates.Count -eq 0 -and $stepTitle -and -not $step.unless) {
                        $allTop = @(Find-Windows ([string]$spec.process) "")
                        foreach ($w in $allTop) { $candidates += $w }
                    }
                    # The error box is a child of the main window, not of the step's window (L1 run 23).
                    # Clicking the pane's own button (the completion prompt's "Exit <tool>") must not abort on it.
                    if ($label -ne [string]$spec.error_pane) {
                        foreach ($cand in @(Find-Windows ([string]$spec.process) "")) {
                            $paneText = Get-ErrorPaneText $cand ([string]$spec.error_pane)
                            if ($paneText) { $script:dialogText = $paneText; break }
                        }
                    }
                    if ($script:dialogText) { break }
                    foreach ($cand in $candidates) {
                        try {
                            $dlg = Find-ByProperty $cand ([System.Windows.Automation.AutomationElement]::AutomationIdProperty) "MainInstruction"
                            if ($dlg -and $dlg.Current.Name -match "not allowed|cannot|can't|failed|error|invalid") {
                                $script:dialogText = [string]$dlg.Current.Name
                                break
                            }
                            $el = Find-Element (Find-StepScope $cand $stepTitle) $step
                            if ($el -and (-not $needEnabled -or $el.Current.IsEnabled)) {
                                $element = $el
                                $window = $cand
                                break
                            }
                            $boxText = Get-ToolDialogText $cand
                            if ($boxText) { $script:dialogText = $boxText; break }
                        }
                        catch {
                            continue
                        }
                    }
                    if ($element -or $script:dialogText) { break }
                    Start-Sleep -Milliseconds 500
                }
                if ($script:dialogText) { throw "tool dialog: " + $script:dialogText }
                if (-not (Test-WindowAlive $window) -and (@(Find-Windows ([string]$spec.process) "").Count -eq 0)) {
                    throw "window not found"
                }
                if (-not $element) { throw "element not found: " + $label }
                if ($op -eq "exists") { $entry.ok = $true }
                elseif ($op -eq "click") {
                    Invoke-ClickWithRetry $element $window $spec $step $stepTitle $label $stepDeadline
                    $entry.ok = $true
                }
                elseif ($op -eq "select") {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
                    if (-not $pattern) { throw "element has no SelectionItemPattern" }
                    $pattern.Select(); $entry.ok = $true
                }
                elseif ($op -eq "check") {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.TogglePattern]::Pattern)
                    if (-not $pattern) {
                        # DynDOLOD's worldspace list is a multi-select list box: "checked" means selected (run 31).
                        $sel = Use-Pattern $element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
                        if (-not $sel) { throw "element has no TogglePattern or SelectionItemPattern" }
                        if ($step.state) { $sel.AddToSelection() } else { $sel.RemoveFromSelection() }
                        if ([bool]$sel.Current.IsSelected -ne [bool]$step.state) { throw "selection did not reach the requested state" }
                        $entry.ok = $true
                    }
                    else {
                        $want = [System.Windows.Automation.ToggleState]::Off
                        if ($step.state) { $want = [System.Windows.Automation.ToggleState]::On }
                        $guard = 0
                        while ($pattern.Current.ToggleState -ne $want -and $guard -lt 3) { $pattern.Toggle(); $guard++ }
                        if ($pattern.Current.ToggleState -ne $want) { throw "toggle did not reach the requested state" }
                        $entry.ok = $true
                    }
                }
                elseif ($op -eq "set_text") {
                    $pattern = Use-Pattern $element ([System.Windows.Automation.ValuePattern]::Pattern)
                    if (-not $pattern) { throw "element has no ValuePattern" }
                    $pattern.SetValue([string]$step.value); $entry.ok = $true
                }
                else { throw "unknown op: " + $op }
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
$report = @{ ok = $ok; steps = $results }
if (-not $ok) { $report.tree = @(Get-UiTree ([string]$spec.process)) }
$report | ConvertTo-Json -Depth 5 -Compress
if (-not $ok) { exit 2 }
