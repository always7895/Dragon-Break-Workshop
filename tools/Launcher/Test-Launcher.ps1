# Builds the launcher's non-UI code with tests\CoreTests.cs into a console program and runs it (synthetic folders only).
# -PinsOnly runs the source pins and their in-memory mutations and stops before the compiler (the mutation campaign's fast path). The full run never
# starts while MODOPS_CORETESTS_ONLY is set, so a subset of CoreTests can never stand in for the whole test.
param([switch]$PinsOnly)
$ErrorActionPreference = 'Stop'
if (-not $PinsOnly -and $env:MODOPS_CORETESTS_ONLY) { throw 'MODOPS_CORETESTS_ONLY is set: a subset of CoreTests must not stand in for the full launcher test' }
# S6a lifecycle pins run before compilation so a missing integration cannot pass vacuously.
$form = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'MainForm.cs'))
$core = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Core.cs'))
# R3 A1/A12: identity bookkeeping must not escape into worker cleanup.
if ($form -notmatch '(?s)if \(isAutopilot\)\s*\{\s*try\s*\{\s*DateTime created = p\.CreationTimeUtc;.*?catch \(Exception ex\) \{ if \(reservation != null\) \{ state\["autopilot_run"\] = reservation; \} LogAutopilotIdentityFailure\(ex\); \}.*?catch \(Exception ex\) \{ LogAutopilotIdentityFailure\(ex\); \}\s*\}' -or
    $form -notmatch 'if \(!\(keepAfterSuccess && code == 0\) && \(!isAutopilot \|\| !started \|\| childExited\)\)\s*\{\s*cleanupProven = job.Terminate\(15000\);' -or
    -not $form.Contains('childExited = p.HasExited;') -or
    -not $core.Contains('WaitForSingleObject(process, 0) == 0') -or
    $form -notmatch '(?s)void LogAutopilotIdentityFailure\(Exception ex\).*?try \{ Log\(ex.Message\); \} catch \(Exception\) \{ \}' -or
    -not $form.Contains('if (isAutopilot && started && !childExited) { return; }') -or
    -not $core.Contains('GetProcessTimes(process, out created, out exited, out kernel, out user)')) {
  throw 'R3 A1/A12: isolate child-handle identity/save failure and never terminate a started, unproven-exited autopilot'
}
$lifecycle = @(
  'bool Occupied { get { return busy || autoMode || suite != null || newList != null || autopilotRunning; } }',
  'public bool StartAutopilot(AutopilotRun.Session s)',
  'Dispatch = delegate(string arguments) { return RunModops(arguments, AfterAutopilot); },',
  'RestoreAutopilot();',
  'LauncherState.AutopilotRecord(autopilotSession, p.Id, created)',
  'using (LauncherMutex instance = new LauncherMutex())',
  'if (!instance.Acquired)',
  'case "autopilot": new AutopilotPage(this).Render(pageFlow, w); break;'
)
$missing = @($lifecycle | Where-Object { -not $form.Contains($_) })
if ($form -notmatch 'void StopAll\(\)\s*\{\s*if \(autopilotRunning\) \{ RequestAutopilotStop\(\); return; \}') { $missing += 'StopAll first statement' }
if ($form -notmatch 'FormClosing \+= delegate\(object sender, FormClosingEventArgs e\)\s*\{\s*if \(autopilotRunning && !ConfirmAutopilotKill\(\)\) \{ e.Cancel = true; return; \}') { $missing += 'FormClosing first statement' }
if ($core -notmatch 'Local\\SkyrimModOps\.Launcher') { $missing += 'named launcher mutex' }
if ($missing.Count) { throw ('S6a lifecycle pins missing: ' + ($missing -join '; ')) }
$runSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'AutopilotRun.cs'))
$testSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'tests\CoreTests.cs'))
foreach ($required in @('"R3 A26 EXISTING phase exit refusal"', '"R3 A26 INTERRUPTED phase exit refusal"')) {
  if (-not $testSource.Contains($required)) { throw "R3 A26 phase-rule assertion missing: $required" }
}
foreach ($required in @('text.Contains(Lang.T("ap.result." + terminal.Key))',
    'noSummary.Contains(expected)', 'Lang.F("ap.earlier", "DEFER")', 'Lang.F("ap.earlier", "HARD_STOP")',
    'Lang.T("ap.lock")', 'Lang.F("ap.safety", code, AutopilotRun.FormalText("PASS"))')) {
  if (-not $testSource.Contains($required)) { throw "R3 A8 precise wording assertion missing: $required" }
}
if ($runSource.Contains('Places.') -or $testSource -match 'Places\.Data|LocalApplicationData' -or
    ([regex]::Matches($testSource, 'autopilot\.stop').Count -ne 1)) { throw 'autopilot helpers/tests must use explicit synthetic roots only' }
# DelegatedRoute.cs takes explicit roots only: no fixed launcher place, no process-ending route, no consent writer (the host passes the writer in as a delegate); the mutation rows inject each of them
$routeSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'DelegatedRoute.cs'))
function Test-RouteIsolation([string]$source) { return -not ($source -match 'Places\.' -or $source -match 'KillRunning|Terminate\(' -or $source -match 'AutonomyConsent\.Save') }
if (-not (Test-RouteIsolation $routeSource)) { throw 'DelegatedRoute.cs must take explicit roots only: no Places., no KillRunning/Terminate(, no AutonomyConsent.Save' }
foreach ($inject in @('Places.Data', 'Places.Config', 'KillRunning();', 'job.Terminate(15000);', 'AutonomyConsent.Save(path, doc);')) {
  if (Test-RouteIsolation ($routeSource + "`n// " + $inject)) { throw "ROUTE-1 isolation mutation survived: $inject" }
}
'PASS ROUTE-1 DelegatedRoute.cs names no fixed launcher place, no process-ending route and no consent writer'
$allSource = ((Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File | ForEach-Object { [IO.File]::ReadAllText($_.FullName) }) -join "`n")
if ([regex]::Matches($allSource, 'KillRunning\s*\(\s*\);').Count -ne 2 -or
    $form -notmatch '(?m)^        void KillRunning\(\)' -or $form -match '(public|internal|protected)\s+void KillRunning') { throw 'only the two private kill routes are allowed' }
# Each safeguard is checked at its own site, plus deletion mutations in memory (no production writes).
function Test-AutopilotPin([string]$source, [string]$name) {
  $start = [regex]::Match($source, '(?s)public bool StartAutopilot\(.*?(?=public void RequestAutopilotStop)').Value
  $after = [regex]::Match($source, '(?s)void AfterAutopilot\(int code\)\s*\{.*?(?=void RestoreAutopilot)').Value
  $flatSource = [regex]::Replace($source, '\s+', ' ')
  switch ($name) {
    'start' {
      return ($start -match '^public bool StartAutopilot\(AutopilotRun.Session s\)\s*\{\s*return DelegatedRoute.RunStart\(Places.Data, Places.RecoveryRoot, s, new DelegatedRoute.StartHost\s*\{\s*Occupied = delegate \{ return Occupied; \},' -and
        $start -match 'Dispatch = delegate\(string arguments\) \{ return RunModops\(arguments, AfterAutopilot\); \},\s*Dispatched = delegate \{ autopilotRunning = true; \},' -and
        $start -notmatch 'killOnClose|JobObject\(true\)')
    }
    'job' {
      # RunProcess creates the one job of every command, the autopilot's included, without kill-on-close: the launcher's exit must not end the autopilot's children (the orphan and shutdown design).
      # ROUTE-1: re-pinned to the signature with the optional eighth parameter (the child record path); the single-anchor assertion and the mutant (job = new JobObject(true);) are unchanged.
      $run = [regex]::Match($source, '(?s)bool RunProcess\(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess, Dictionary<string, string> pinned, LineTaps taps = null, string childRecord = null\).*?(?=void LogAutopilotIdentityFailure)').Value
      return ($run.Length -gt 0 -and [regex]::Matches($run, [regex]::Escape('job = new JobObject();')).Count -eq 1)
    }
    'alarm' { return ($after -match '^void AfterAutopilot\(int code\)\s*\{\s*autopilotRunning = false;' -and
      $after.Contains('bool alarm = AutopilotRun.Alarm(result, code);') -and
      $after.Contains('if ((code != 0 && code != 3 && code != 4) || alarm) { repeatTimer.Stop(); }')) }
    'modal' { return $after.Contains('if (alarm) { MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }') }
    'token' { return ($source -match 'void StopAll\(\)\s*\{\s*if \(autopilotRunning\) \{ RequestAutopilotStop\(\); return; \}\s*autopilotStartToken = new object\(\);\s*EndSeries\(\);') }
    'close' {
      $close = [regex]::Match($flatSource, 'bool ConfirmAutopilotKill\(\).*?(?=internal void ReadAutopilotStatus)').Value
      return $close.Contains('if (!shutdown && MessageBox.Show(this, Lang.T("ap.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; }')
    }
    'poll' { return $source.Contains('autopilotPoll = new System.Windows.Forms.Timer { Interval = 5000 }') }
    'restore-identity' {
      $restore = [regex]::Match($flatSource, 'void RestoreAutopilot\(\) \{.*?(?= void PollAutopilot\(\))').Value
      return $restore.Contains('autopilotOrphan = LauncherState.AutopilotProcess(record);')
    }
    'shutdown' {
      $confirm = [regex]::Match($flatSource, 'bool ConfirmAutopilotKill\(\) \{.*?(?= internal void ReadAutopilotStatus)').Value
      $closing = [regex]::Match($flatSource, 'FormClosing \+= delegate\(object sender, FormClosingEventArgs e\) \{.*?(?= \};)').Value
      $onClosing = [regex]::Match($flatSource, 'protected override void OnFormClosing\(FormClosingEventArgs e\) \{.*?(?= bool ConfirmAutopilotKill)').Value
      $stop = [regex]::Match($flatSource, 'public void RequestAutopilotStop\(.*?(?= void AfterAutopilot)').Value
      return ($onClosing -eq 'protected override void OnFormClosing(FormClosingEventArgs e) { closingEvent = e; base.OnFormClosing(e); if (!e.Cancel) { closingHandled = true; } }' -and
        $confirm.StartsWith('bool ConfirmAutopilotKill() { bool shutdown = closingEvent != null && closingEvent.CloseReason == CloseReason.WindowsShutDown; if (autopilotOrphan != null || autopilotOrphanUnknown || (autopilotSession != null && autopilotSession.Orphan)) {') -and
        $confirm.Contains('if (!shutdown && MessageBox.Show(this, Lang.T("ap.orphan.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; } RequestAutopilotStop(); return true; } if (!shutdown && MessageBox.Show(this, Lang.T("ap.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; } RequestAutopilotStop(); return true; }') -and
        $closing.StartsWith('FormClosing += delegate(object sender, FormClosingEventArgs e) { if (autopilotRunning && !ConfirmAutopilotKill()) { e.Cancel = true; return; }') -and
        $closing.Contains('if (!autopilotRunning || (e.CloseReason != CloseReason.WindowsShutDown && !autopilotOrphanUnknown && (autopilotSession == null || !autopilotSession.Orphan))) { KillRunning(); }') -and
        $stop.Contains('try { AutopilotRun.RequestStop(Places.Data); AutopilotStopMessage = Lang.T("ap.stop.requested"); }'))
    }
  }
  return $false
}
$mutations = @{
  start = 'Occupied = delegate { return Occupied; },'
  alarm = 'if ((code != 0 && code != 3 && code != 4) || alarm) { repeatTimer.Stop(); }'
  modal = 'if (alarm) { MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }'
  token = 'autopilotStartToken = new object();'
  close = 'if (!shutdown && MessageBox.Show(this, Lang.T("ap.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; }'
  poll = 'autopilotPoll = new System.Windows.Forms.Timer { Interval = 5000 }'
}
$flat = [regex]::Replace($form, '\s+', ' ')
$weak = @()
foreach ($name in @('start', 'alarm', 'modal', 'token', 'job', 'close', 'poll')) {
  if (-not (Test-AutopilotPin $form $name)) { throw "R3 safeguard missing: $name" }
  if ($name -eq 'token') {
    # StopAll's own anchor: the close delegate rotates the token too, so the shorter anchor would delete two tokens at once.
    $anchor = 'RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries();'
    if ([regex]::Matches($flat, [regex]::Escape($anchor)).Count -ne 1) { throw 'R3 token mutation anchor must hit exactly one site' }
    $mutant = $flat.Replace($anchor, 'RequestAutopilotStop(); return; } EndSeries();')
    $tokens = [regex]::Escape($mutations['token'])
    if ([regex]::Matches($flat, $tokens).Count - [regex]::Matches($mutant, $tokens).Count -ne 1) { throw 'R3 token mutation must delete exactly one token statement' }
  } elseif ($name -eq 'job') {
    $anchor = 'job = new JobObject();'
    if ([regex]::Matches($flat, [regex]::Escape($anchor)).Count -ne 1) { throw 'R3 job mutation anchor must hit exactly one site' }
    $mutant = $flat.Replace($anchor, 'job = new JobObject(true);')
  } else { $mutant = $flat.Replace($mutations[$name], '') }
  if ($mutant -eq $flat) { throw "R3 mutation did not change its site: $name" }
  if (Test-AutopilotPin $mutant $name) { $weak += $name }
}
if ($weak.Count) { throw ('R3 mutation survived: ' + ($weak -join ', ')) }
'PASS R3 seven in-memory safeguard mutations'
# ROUTE-1 (controller addition): the R3 `job` pin binds `job = new JobObject();` in RunProcess, so the autopilot job is NOT kill-on-close only while the default constructor in Core.cs stays
# `this(false)`. That text is pinned here (exactly one occurrence) and its mutant `this(true)` must fail the pin.
function Test-JobDefault([string]$coreText) { return [regex]::Matches([regex]::Replace([regex]::Replace($coreText, '//[^\r\n]*', ''), '\s+', ' '), [regex]::Escape('public JobObject() : this(false) { }')).Count -eq 1 }
$coreForJob = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Core.cs'))
if (-not (Test-JobDefault $coreForJob)) { throw 'Core.cs JobObject default constructor must be exactly `public JobObject() : this(false) { }`' }
$jobMutant = $coreForJob.Replace('public JobObject() : this(false) { }', 'public JobObject() : this(true) { }')
if ($jobMutant -eq $coreForJob -or (Test-JobDefault $jobMutant)) { throw 'JobObject default constructor mutation survived' }
'PASS JobObject default constructor pinned to this(false), with a this(true) mutation'
# R4: restore the orphan-identity and shutdown pins at their own method/event sites.
foreach ($name in @('restore-identity', 'shutdown')) {
  if (-not (Test-AutopilotPin $form $name)) { throw "R4 safeguard missing: $name" }
}
foreach ($row in @(
  @('restore-identity', 'orphan assignment', 'autopilotOrphan = LauncherState.AutopilotProcess(record);', ''),
  @('shutdown', 'event forwarding', 'closingEvent = e;', ''),
  @('shutdown', 'shutdown detection', 'bool shutdown = closingEvent != null && closingEvent.CloseReason == CloseReason.WindowsShutDown;', ''),
  @('shutdown', 'orphan prompt guard', 'if (!shutdown && MessageBox.Show(this, Lang.T("ap.orphan.close")', 'if (MessageBox.Show(this, Lang.T("ap.orphan.close")'),
  @('shutdown', 'owned prompt guard', 'if (!shutdown && MessageBox.Show(this, Lang.T("ap.close")', 'if (MessageBox.Show(this, Lang.T("ap.close")'),
  @('shutdown', 'orphan stop request', 'RequestAutopilotStop(); return true; } if (!shutdown', 'return true; } if (!shutdown'),
  @('shutdown', 'owned stop request', 'RequestAutopilotStop(); return true; } internal void ReadAutopilotStatus', 'return true; } internal void ReadAutopilotStatus'),
  @('shutdown', 'close confirmation', 'if (autopilotRunning && !ConfirmAutopilotKill()) { e.Cancel = true; return; }', ''),
  @('shutdown', 'kill guard', 'e.CloseReason != CloseReason.WindowsShutDown && ', ''),
  @('shutdown', 'stop-file write', 'AutopilotRun.RequestStop(Places.Data);', '')
)) {
  $mutant = $flat.Replace($row[2], $row[3])
  if ($mutant -eq $flat) { throw "R4 mutation did not change its site: $($row[1])" }
  if (Test-AutopilotPin $mutant $row[0]) { throw "R4 mutation survived: $($row[1])" }
  "PASS R4 in-memory mutation rejected: $($row[1]) ($($row[0]) pin fails)"
}
$pageSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'AutopilotPage.cs'))
$pageConstructor = [regex]::Match($pageSource, '(?s)public AutopilotPage\(MainForm host\).*?(?=bool Visible)').Value
if (-not $pageConstructor.Contains('AutopilotRun.DefaultDownloads(') -or
    [regex]::Matches($pageSource, 'AutopilotRun.DefaultDownloads\(').Count -ne 1 -or
    -not $pageSource.Contains('readonly string defaultDownloads;')) { throw 'R3 A21: downloads default is read once at page construction' }
if (-not $pageSource.Contains('host.IsCurrentAutopilotPage(page)') -or
    -not $pageSource.Contains('if (!Visible || host.AutopilotOccupied || checking) { return; }') -or
    $form -notmatch 'void Build\(\)\s*\{\s*DisposeAutopilotPage\(\);' -or
    $form -notmatch 'public void ShowPage\(string key\)\s*\{\s*DisposeAutopilotPage\(\);' -or
    -not $pageSource.Contains('page.Disposed += delegate { timer.Stop(); timer.Dispose(); };')) { throw 'R3 A15: stale page/timer must be revoked on navigation and language rebuild' }
$wordingMissing = @()
foreach ($row in @(
  @('A17', $pageSource, '(session == null || !session.Finished) && !Places.DevMode'),
  @('A17', $pageSource, 'Lang.T("ap.formal.prestart")'),
  @('A18', $pageSource, 'Lang.T("ap.downloads.invalid")'),
  @('A19', $form, 'Lang.T("ap.clear.failed")'),
  @('A19', $form, 'Lang.Both("ap.window")'),
  @('A19', $pageSource, 'Lang.T("ap.start.failed")'),
  @('A14', $form, 'if (Occupied) { done(AutopilotRun.StatusBusy, null); return; }'),
  @('A14', $pageSource, 'if (exit == AutopilotRun.StatusBusy) { status.Text = Lang.T("ap.status.busy"); UpdateLive(); return; }')
)) { if (-not $row[1].Contains($row[2])) { $wordingMissing += $row[0] } }
if ($wordingMissing.Count) { throw ('R3 wording pins missing: ' + ($wordingMissing -join ', ')) }
if ($pageSource -match 'host\.AutopilotStopMessage\s*=' -or
    -not $form.Contains('internal string AutopilotStopMessage { get; private set; }') -or
    -not $form.Contains('return autopilotSession == null ? null : autopilotSession.Snapshot();')) { throw 'R3 A6: host state must be private or read-only to the page' }
if (-not $runSource.Contains('Lang.T("ap.orphan.result")') -or -not $runSource.Contains('Lang.T("ap.orphan.noresult")') -or
    -not $pageSource.Contains('AutopilotRun.ResultText(s)')) { throw 'R3 A5/A20: restored results must disclose summary provenance or unobserved exit' }
if (-not $pageSource.Contains('Lang.T("ap.recovery")') -or
    -not $form.Contains('if (!AutopilotRecoveryAvailable) { return; }') -or
    -not $form.Contains('Lang.T("ap.orphan.unknown")') -or
    -not $form.Contains('state.Remove("autopilot_run"); LauncherState.Save(state);') -or
    -not $form.Contains('if (known != null && !known.HasExited) { return; }')) {
  throw 'R3 A13/A3/A30: explicit launcher-record-only recovery, unknown wording and live identity block required'
}
foreach ($source in @($pageSource, $runSource)) {
  if ($source -match 'KillRunning|Terminate\(|AutonomyConsent\.Save|autonomy-policy|autoMode|StartCycle|AfterCycle|RunCycleAgain|WaitForDownloads|ScheduleRepeat|--resume|--runtime') {
    throw 'autopilot page/helpers acquired a forbidden mutation, kill or update-cycle route'
  }
}
if ($pageSource -match 'File\.Delete|File\.Move|Directory\.Delete|run\.json' -or
    -not $pageSource.Contains('if (!host.AutopilotRunning) { Refresh(null); }') -or
    -not $pageSource.Contains('!host.AutopilotTokenValid(token) || exit != 0 || !AutopilotRun.StartAllowed(result) || host.AutopilotOccupied') -or
    -not $pageSource.Contains('AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)') -or
    -not $pageSource.Contains('host.RequestAutopilotStop(AutopilotRun.StopAction.Clear)') -or
    -not $form.Contains('AutopilotRun.ClearStop(Places.Data, autopilotRunning)')) { throw 'autopilot page lost its click/stop/status boundary' }
if (-not $runSource.Contains('return "autopilot --run "') -or ([regex]::Matches($runSource, '--report').Count -ne 1) -or
    -not $form.Contains('finally { remove(); }') -or -not $form.Contains('autopilotRunning || busy ||') -or
    -not $form.Contains('Interval = 5000') -or -not $testSource.Contains('AutopilotStops(root);') -or
    -not $testSource.Contains('AutopilotInputs(root);') -or -not $testSource.Contains('AutopilotSummaries(root,')) { throw 'autopilot argv, status cleanup, orphan exclusion or test wiring missing' }
'PASS S6a lifecycle, stop/close, orphan, synthetic-root and non-resuming dispatch pins'
# S6b R3: site-scoped checks, each tested against deletion mutations, never source writes.
function Get-SeriesRegion([string]$s) { [regex]::Match($s, 'internal void BeginSeries\(.*?(?= void RestoreAutopilot)').Value }
# Review S0-1 D7 and D8: the series is accounting plus a durable continuation binding. A member that ends at DEFER ends there; no timer, no quiet wait, no process census and no automatic
# dispatch exist, and the owner's next Start is the explicit Continue that takes the binding over. The tokens of the old wait are forbidden in the whole of MainForm.cs (they could hide
# anywhere), the required literals are checked at their own sites, and each has a deletion mutation.
$seriesForbiddenEverywhere = @('seriesWaiting', 'SeriesWaiting', 'seriesTimer', 'SeriesTick', 'seriesQuietSince', 'seriesNextCheck', 'seriesClock', 'series.Next(', 'AutopilotRun.Wait(', 'AutopilotRun.Guarded(',
  'GUARDED_TOOLS', 'WaitResult', 'SERIES_MAX_RUNS', 'SeriesNext', 'StartAutopilot(next)', 'ap.series.wait')
function Test-SeriesPins([string]$source) {
  $s = [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ')
  $region = Get-SeriesRegion $s
  if (-not $region -or $region -match 'KillRunning|ClearStop|RequestStop\(|ReadAutopilotStatus|retryTimer|RunCycleAgain|AfterCycle|Settings.Load|System\.Windows\.Forms\.Timer|StartAutopilot\(') { return $false }
  foreach ($token in $seriesForbiddenEverywhere) { if ($s.Contains($token)) { return $false } }
  return Test-SeriesLiterals $source
}
function Test-SeriesLiterals([string]$source) {
  $s = [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ')
  $region = Get-SeriesRegion $s
  if (-not $region) { return $false }
  # No bool overload: the member-exit path is the inMemberExit field.
  if ([regex]::Matches($s, 'EndSeries\(false\)|EndSeries\(true\)|bool refresh').Count -ne 0) { return $false }
  foreach ($required in $seriesRequired) { if (-not $s.Contains($required)) { return $false } }
  return $true
}
$seriesRequired = @(
  'autopilotStartToken = new object(); EndSeries(); newList = null; StopWatching();',
  'RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false;',
  'public void RequestAutopilotStop(AutopilotRun.StopAction action = AutopilotRun.StopAction.Request) { autopilotOwnerEnded = true; autopilotStartToken = new object(); EndSeries();',
  'internal void CancelSeries() { autopilotOwnerEnded = true; autopilotStartToken = new object(); EndSeries(); if (!AutopilotRun.ClearContinuation(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "CONTINUATION_UNCLEARED")); ShowLog(); return; } if (!AutopilotRun.ClearTransfer(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); ShowLog(); } }',
  'bool Occupied { get { return busy || autoMode || suite != null || newList != null || autopilotRunning; } }',
  'if (autopilotRunning || busy ||',
  'series = null; if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); }',
  'ContinueSeries(code, stateSaved && !autopilotStateSaveFailed);',
  'void ContinueSeries(int code, bool stateSaved) { if (autopilotSession != null && !autopilotSession.ObservedLaunch) {',
  'string unsettled = AutopilotRun.SettleEnd(Places.Data, autopilotSession, autopilotOwnerEnded, stateSaved); if (unsettled != null) { Log(Lang.F("ap.continuation.invalid", unsettled)); } } EndSeries(); }',
  'void RestoreSeries() { AutopilotRun.Session held; if (autopilotSession.ObservedLaunch || AutopilotRun.ReadTransfer(Places.Data, out held) != null || held == null || held.RunId != autopilotSession.RunId) { return; } autopilotSession.SeriesSpent = held.SeriesSpent; series = new AutopilotSeries(AutopilotStartToken(), autopilotSession); }',
  'autopilotSession = LauncherState.AutopilotSession(record, Places.Data); RestoreSeries(); autopilotOrphan = LauncherState.AutopilotProcess(record);',
  'if (!AutopilotRun.ClearTransfer(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); ShowLog(); } autopilotOrphanUnknown = false;',
  'autopilotStateSaveFailed = true;', 'BeginInvoke(new Action(EndSeries));',
  'bool stateSaved = false; try { state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true; }',
  'bool hadSeries = series != null;',
  'inMemberExit = true; try { ContinueSeries(code, stateSaved && !autopilotStateSaveFailed); } finally { inMemberExit = false; }',
  'if (hadSeries && !inMemberExit) { try { BeginInvoke(new Action(RefreshAutopilotPage)); } catch (Exception) { } }',
  'if (hadSeries && !autopilotRunning) { try { SetState(autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession) : Lang.T("ap.series.ended")); } catch (Exception) { } }',
  'autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession)',
  ': Lang.T("ap.series.ended")',
  'protected override void OnFormClosed(FormClosedEventArgs e) { formClosed = true; base.OnFormClosed(e); }',
  'base.OnFormClosing(e); if (!e.Cancel) { closingHandled = true; }',
  'if (m.Msg == WM_ENDSESSION && m.WParam == IntPtr.Zero) { closingHandled = false; }',
  'if (page == "autopilot" && !IsDisposed && !Disposing && !closingHandled && !formClosed && series == null) { ShowPage("autopilot"); }',
  # review S0-2 E2, E5, E6: every start passes the gate first (the Stop history; for the owner's click start also the earlier run's transfer, the strictly read binding and its own transfer);
  # a start that does not dispatch releases the transfer it wrote
  'Begin = delegate(AutopilotRun.Session started) { autopilotOwnerEnded = false; },',
  'return DelegatedRoute.RunStart(Places.Data, Places.RecoveryRoot, s, new DelegatedRoute.StartHost {',
  # the press of a running Stop names the run (review S0-1 D1); every press is the owner's (review S0-2 E1), the run id is history only
  'bool recorded = DelegatedRoute.RecordPress(Places.Data, "stop", autopilotSession != null && autopilotRunning ? autopilotSession.RunId : null), entryFailed = false;'
)
if (-not (Test-SeriesPins $form)) { throw 'S6b series site pins missing' }
$seriesFlat = [regex]::Replace([regex]::Replace($form, '//[^\r\n]*', ''), '\s+', ' ')
foreach ($text in $seriesRequired) {
  $replacement = if ($text.Contains('EndSeries();')) { $text.Replace('EndSeries();', '') } else { '' }
  $mutant = $seriesFlat.Replace($text, $replacement)
  if ($mutant -eq $seriesFlat) { throw "S6b mutation did not hit: $text" }
  if (Test-SeriesPins $mutant) { throw "S6b mutation survived: $text" }
}
foreach ($row in @(
  @('bool stateSaved = false; try {', 'bool stateSaved = true; try {'),
  @('LauncherState.Save(state); stateSaved = true; }', 'stateSaved = true; LauncherState.Save(state); }'),
  @('state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true;', 'stateSaved = true; state.Remove("autopilot_run"); LauncherState.Save(state);'),
  # review S0-2 E6: the end of a member is settled from the durable transfer. An end the launcher did not record, or the owner's Stop or Cancel, is told to the settle; nothing else decides
  @('AutopilotRun.SettleEnd(Places.Data, autopilotSession, autopilotOwnerEnded, stateSaved)', 'AutopilotRun.SettleEnd(Places.Data, autopilotSession, autopilotOwnerEnded, true)'),
  @('AutopilotRun.SettleEnd(Places.Data, autopilotSession, autopilotOwnerEnded, stateSaved)', 'AutopilotRun.SettleEnd(Places.Data, autopilotSession, false, stateSaved)'),
  # review S0-3 H2: the owner's end is never inferred from the series object or its token (a failed launcher-state write ends the series without any owner act)
  @('AutopilotRun.SettleEnd(Places.Data, autopilotSession, autopilotOwnerEnded, stateSaved)', 'AutopilotRun.SettleEnd(Places.Data, autopilotSession, series == null || !AutopilotTokenValid(series.Ticket), stateSaved)'),
  @('autopilotSession, autopilotOwnerEnded, stateSaved); if (unsettled != null)', 'autopilotSession, autopilotOwnerEnded, stateSaved); if (false)'),
  @('{ if (autopilotSession != null && !autopilotSession.ObservedLaunch) {', '{ if (autopilotSession != null) {'),
  @('if (unsettled != null) { Log(Lang.F("ap.continuation.invalid", unsettled)); } } EndSeries(); }', '} EndSeries(); }'),
  # E6: the owner's Cancel drops the binding and the transfer, and a drop that fails is told, never silent
  @('if (!AutopilotRun.ClearContinuation(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "CONTINUATION_UNCLEARED")); ShowLog(); return; } if (!AutopilotRun.ClearTransfer(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); ShowLog(); } } void ContinueSeries', 'if (!AutopilotRun.ClearContinuation(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "CONTINUATION_UNCLEARED")); ShowLog(); return; } } void ContinueSeries'),
  @('if (!AutopilotRun.ClearContinuation(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "CONTINUATION_UNCLEARED")); ShowLog(); return; } if (!AutopilotRun.ClearTransfer(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); ShowLog(); } } void ContinueSeries', 'if (!AutopilotRun.ClearTransfer(Places.Data)) { Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); ShowLog(); } } void ContinueSeries'),
  @('AutopilotRun.ReadTransfer(Places.Data, out held) != null || held == null || held.RunId != autopilotSession.RunId) { return; }', 'AutopilotRun.ReadTransfer(Places.Data, out held) != null || held == null) { return; }'),
  @('autopilotSession.SeriesSpent = held.SeriesSpent; series = new AutopilotSeries(AutopilotStartToken(), autopilotSession);', 'autopilotSession.SeriesSpent = held.SeriesSpent;')
  # E2, E5, E6, H4: the gate and the release of the start's own transfer are pinned and mutated in DelegatedRoute.RunStart (the route list below)
)) {
  $mutant = $seriesFlat.Replace($row[0], $row[1])
  if ($mutant -eq $seriesFlat -or (Test-SeriesPins $mutant)) { throw "S6b alteration survived or missed: $($row[0])" }
}
# Stop and the close handler each rotate the start token before EndSeries(): deleting the token statement at either site is caught.
foreach ($row in @(
  @('autopilotStartToken = new object(); EndSeries(); newList = null; StopWatching();', 'EndSeries(); newList = null; StopWatching();'),
  @('RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false;', 'RequestAutopilotStop(); return; } EndSeries(); newList = null; autoMode = false;')
)) {
  $mutant = $seriesFlat.Replace($row[0], $row[1])
  if ($mutant -eq $seriesFlat -or (Test-SeriesPins $mutant)) { throw 'S6b Stop/close token deletion survived or missed' }
}
# The series region keeps its forbidden tokens out, and the old wait stays out of MainForm.cs altogether: each token is injected at a site that no required literal sees.
foreach ($forbidden in @('KillRunning', 'ClearStop', 'RequestStop(', 'ReadAutopilotStatus', 'retryTimer', 'RunCycleAgain', 'AfterCycle', 'Settings.Load', 'System.Windows.Forms.Timer', 'StartAutopilot(') + $seriesForbiddenEverywhere) {
  foreach ($anchor in @(
    @('bool hadSeries = series != null;', ($forbidden + '; bool hadSeries = series != null;')),
    @('void RefreshAutopilotPage() {', ($forbidden + '; void RefreshAutopilotPage() {')))) {
    $mutant = $seriesFlat.Replace($anchor[0], $anchor[1])
    if ($mutant -eq $seriesFlat) { throw "S6b forbidden-region anchor missed: $($anchor[0])" }
    # No required literal sees the token, so the forbidden-token check is the only condition that can reject it.
    if (-not (Test-SeriesLiterals $mutant)) { throw "S6b forbidden-region mutant also breaks a required literal: $forbidden" }
    if (Test-SeriesPins $mutant) { throw "S6b forbidden-region mutation survived: $forbidden at $($anchor[0])" }
  }
}
# AutopilotRun.cs and the page: the continuation binding exists, the wait and the guarded-process list do not (review S0-1 D7, D8).
function Get-RunFlat([string]$source) { [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ') }
$deferForbidden = @('enum WaitResult', 'WaitResult Wait(', 'GUARDED_TOOLS', 'bool Guarded(', 'SERIES_MAX_RUNS', 'public AutopilotRun.Session Next(', 'SeriesNext', 'SeriesWaiting', 'ap.series.wait')
$deferRequired = @('public const string ContinuationSchema = "modops.autopilot-continuation.v2";', 'public static string ReadContinuation(string dataRoot, string target, string downloads, out Binding carried)',
  'public static void WriteContinuation(string dataRoot, Session session, Spend spent, Dictionary<string, object> prior)', 'public static bool ClearContinuation(string dataRoot)',
  'public static readonly string[] SERIES_EXTRA = { "download_bytes", "attempts", "exclusions", "stage_seconds" };',
  'public static string ContinuationPath(string dataRoot) { return Path.Combine(Path.Combine(dataRoot, "autopilot"), "continuation.json"); }',
  'Ticket = ticket; first = session.Snapshot(); RunId = first.RunId; Runs = 1; Total = session.SeriesSpent;',
  'public const string TransferSchema = "modops.autopilot-transfer.v2";', 'public static string SettleTransfer(string dataRoot, Session ended, bool ownerEnded, bool endRecorded)',
  'public static bool TryReadExact(Dictionary<string, object> d, out Spend value)',
  'if (!Spend.TryReadExact(Object(d, "spent"), out spent)) { return "CONTINUATION_INVALID"; }', '!Spend.TryReadExact(Object(d, "spent"), out baseline)) { return "TRANSFER_INVALID"; }',
  'WriteContinuation(dataRoot, baseline, tally.Total, prior);',
  # review S0-3 H2: only a validated outcome settles a transfer, and the owner's end is told to the settle explicitly
  'if (member.Outcome == null) { return "TRANSFER_RUN_UNRESOLVED"; }',
  # review S0-4 K1 and K2: one validator for both binding readers (every identity a nonempty string, the run id in its syntax), the replay keeps this run's own binding unchanged
  # and only retries the removal of the transfer, and the run's end is the one durable value of its summary for live and restored members, never the time of the settlement
  'static string ReadBinding(string dataRoot, out Binding binding)', 'Str(d, "schema") != ContinuationSchema || !Absolute(Str(d, "target")) || !Absolute(Str(d, "downloads")) || !RunId(Str(d, "series_run_id"))',
  'ValidatePrior(dataRoot, prior);',
  'if (binding != null && string.Equals(binding.Target, target, StringComparison.OrdinalIgnoreCase) && string.Equals(binding.Downloads, downloads, StringComparison.OrdinalIgnoreCase)) { carried = binding; }',
  'if (binding != null && string.Equals(binding.RunId, runId, StringComparison.Ordinal))',
  # review S0-5 L2: this run's completed settlement is a binding whose run id, target and downloads all name the transfer; review S0-5 L1: an automatic end that drops the binding
  # validates it first
  '(target != null && !string.Equals(binding.Target, target, StringComparison.OrdinalIgnoreCase)) ||',
  '(downloads != null && !string.Equals(binding.Downloads, downloads, StringComparison.OrdinalIgnoreCase))) { return "CONTINUATION_INVALID"; }',
  'string persistedProblem = ReadBinding(dataRoot, out persisted);',
  'string existingProblem = ReadBinding(dataRoot, out existing);', 'if (existingProblem != null) { return existingProblem; }',
  'if (persisted != null && persisted.RunId == baseline.RunId)', 'if (!TryRunEnded(baseline, observedUtc, out runEnded)) { return "TRANSFER_RUN_UNRESOLVED"; }',
  'if (!tally.Account(counted, runEnded)) { return "TRANSFER_ACCOUNTING"; }',
  'public static string ReadContinuationOfRun(string dataRoot, string runId, out Spend spent)', 'public static string SettleEnd(string dataRoot, Session ended, bool ownerCancelled, bool stateSaved)',
  'return SettleTransfer(dataRoot, ended, ownerCancelled || PendingStop(dataRoot).Pending, stateSaved);')
function Test-DeferEndsPins([string]$run, [string]$formText, [string]$page, [string]$coreText) {
  $r = Get-RunFlat $run
  foreach ($token in $deferForbidden) { foreach ($text in @($r, (Get-RunFlat $formText), (Get-RunFlat $page), (Get-RunFlat $coreText))) { if ($text.Contains($token)) { return $false } } }
  foreach ($required in $deferRequired) { if (-not $r.Contains($required)) { return $false } }
  return $true
}
if (-not (Test-DeferEndsPins $runSource $form $pageSource $core)) { throw 'S6b D7/D8: AutopilotRun.cs must hold the continuation binding and none of the old wait' }
foreach ($token in $deferForbidden) {
  foreach ($which in 0..3) {
    $parts = @($runSource, $form, $pageSource, $core)
    $parts[$which] = $parts[$which] + "`n" + $token + "`n"
    if (Test-DeferEndsPins $parts[0] $parts[1] $parts[2] $parts[3]) { throw "S6b D7 forbidden token survived in source $which : $token" }
  }
}
foreach ($required in $deferRequired) {
  $mutant = $runSource.Replace($required, '')
  if ($mutant -ceq $runSource) { throw "S6b D8 mutation did not hit: $required" }
  if (Test-DeferEndsPins $mutant $form $pageSource $core) { throw "S6b D8 mutation survived: $required" }
}
foreach ($text in @('cancel.Enabled = host.HasAutopilotSeries || host.HasCarriedBudget;', 'host.CancelSeries();', 'host.AutopilotSeriesText',
    'Lang.F(s.SeriesSpent != null && !s.ObservedLaunch ? "ap.source.series" : "ap.source"')) {
  if (-not $pageSource.Contains($text)) { throw "S6b page pin missing: $text" }
}
# ROUTE-1 replaces the old S6b pin `stop.Enabled = host.AutopilotRunning || host.SeriesWaiting;`: Stop is always enabled and always leaves the kill-switch entry (this changes the owner's click on purpose).
# The exact text is pinned, the old condition must not come back, and the mutants (the old condition restored, the statement deleted, another condition) must fail the pin.
function Test-StopEnabledPin([string]$source) {
  return ([regex]::Matches($source, [regex]::Escape('stop.Enabled = true;')).Count -eq 1 -and -not $source.Contains('host.AutopilotRunning || host.SeriesWaiting') -and
    [regex]::Matches($source, 'stop\.Enabled\s*=').Count -eq 1)
}
if (-not (Test-StopEnabledPin $pageSource)) { throw 'ROUTE-1: the autopilot page Stop must be enabled always (stop.Enabled = true;)' }
foreach ($row in @(
  @('the old S6b condition restored', 'stop.Enabled = true;', 'stop.Enabled = host.AutopilotRunning || host.SeriesWaiting;'),
  @('the statement deleted', 'stop.Enabled = true;', ''),
  @('another condition', 'stop.Enabled = true;', 'stop.Enabled = host.AutopilotRunning;'),
  @('the old condition added beside it', 'stop.Enabled = true;', 'stop.Enabled = true; stop.Enabled = host.SeriesWaiting;'))) {
  $mutant = $pageSource.Replace($row[1], $row[2])
  if ($mutant -ceq $pageSource) { throw "ROUTE-1 stop mutation did not change its site: $($row[0])" }
  if (Test-StopEnabledPin $mutant) { throw "ROUTE-1 stop mutation survived: $($row[0])" }
}
'PASS S6b series rotation, continuation binding (no wait, no automatic start), accounting, exclusion and page pins with deletion mutations'
# S5a-5 amends the S6b page pins, which required Spend.Zero and BeginSeries unconditionally: a series budget and BeginSeries belong to the toggle-off branch only,
# and the observed single run gets neither. Each pin below has in-memory deletion mutants that must fail it.
function Get-Flat([string]$source) { [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ') }
function Test-ObservedPagePins([string]$source) {
  $f = Get-Flat $source
  foreach ($required in @(
    'AutopilotRun.Session s = ownerSession ?? (observedRun ? AutopilotRun.NewObservedSession(Places.Data, target, sourceDownloads, DateTime.UtcNow) : AutopilotRun.NewSession(Places.Data, target, sourceDownloads, DateTime.UtcNow)); if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }',
    'void Dispatch(object token, AutopilotRun.Session s) { bool started = host.StartAutopilot(s); EndStart(started); if (started) { if (!s.ObservedLaunch && s.OwnerHandoffSha256 == null) { host.BeginSeries(token, s); } host.ShowPage("autopilot"); } }',
    'if (!s.ObservedLaunch) { Dispatch(token, s); return; }',
    'CheckDedicated(s.Target, delegate(bool? ok) { if (!host.AutopilotTokenValid(token) || host.NewRunsBlocked || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s) || AutopilotRun.ObservedGuard(result, ok, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries) != null || !SavedRootIs(s.Target)) { EndStart(false); return; } Dispatch(token, s); });',
    'if (s.ObservedLaunch || s.OwnerHandoffSha256 != null) { starting = true; startingSession = s; ApplyObservedView(); } Refresh(delegate(int exit, Dictionary<string, object> result) {',
    '|| host.AutopilotOccupied || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { EndStart(false); return; }',
    'catch (Exception ex) { EndStart(false); inputError.Text',
    'static bool SavedRootIs(string target) { try { string saved = Settings.Load().AutopilotMo2Root; return !string.IsNullOrEmpty(saved) && Settings.Relation(saved, target) == 1; } catch (Exception) { return false; } }',
    'void EndStart(bool dispatched) { if (!starting) { return; } starting = false; startingSession = null; if (!dispatched) { host.Log(Lang.T("ap.observed.notstarted")); } if (Visible) { ApplyObservedView(); UpdateLive(); } }',
    'bool view = running ? session.ObservedLaunch : starting ? startingSession.ObservedLaunch : observed.Checked;',
    '(starting ? startingSession.Target : view ? dedicatedRoot : Settings.Load().Mo2Root)',
    'if (exit == AutopilotRun.StatusBusy && continuation != null) { continuation(exit, policyStatus); }',
    'CheckDedicated(dedicatedRoot, null);',
    'string guard = ObservedGuardNow(); StagingPending.LiveState state = StagingPending.EvaluateLiveState(',
    'checking: checking, occupied: host.AutopilotOccupied, starting: starting, pendingStop: pending.Pending,',
    'staging: stagingState, policyStatus: policyStatus,',
    'newRunsBlocked: host.NewRunsBlocked, observedChecked: observed.Checked,',
    'guard: guard, restoreDispatched: explicitRestoreDispatched);',
    'observed.Checked = state.ObservedChecked; observed.Enabled = state.ObservedEnabled;',
    'if (!Visible || host.AutopilotRunning || checking) { if (continuation != null) { EndStart(false); } return; } if (continuation == null && (starting || host.AutopilotOccupied)) { if (!starting) { status.Text = Lang.T("ap.status.busy"); } return; } int ticket = ++generation;',
    'host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) { if (!Visible || ticket != generation) { EndStart(false); return; }',
    'host.ReadDedicatedCheck(root, false, delegate(int exit, byte[] bytes) { if (!Visible || ticket != generation) { EndStart(false); return; }',
    'refresh.Enabled = !checking && !host.AutopilotOccupied && !starting;',
    'start.Enabled = state.StartEnabled;',
    'if (host.NewRunsBlocked) { return; } if (starting) { return; } object token = host.AutopilotStartToken();',
    'restoreResult.Text = LaunchRecovery.WithBlock(host.RestoreResultText, host.NewRunsBlockKey);',
    'checking = true; policyStatus = null; start.Enabled = false; observed.Enabled = false;',
    'try { dedicatedRoot = Settings.Load().AutopilotMo2Root; } catch (Exception) { }',
    'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }',
    'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }',
    'void FailStart(Exception ex) { host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message); if (Visible) { inputError.Text = Lang.T("ap.start.failed") + "\n" + ex.Message; host.ShowLog(); } EndStart(false); }',
    'string ObservedGuardNow() { return AutopilotRun.ObservedGuard(policyStatus, dedicatedOk, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries); }',
    'if (host.NewRunsBlocked) { return; }',
    'restoreGuidance.Visible = LaunchRecovery.GuidanceVisible(kind);',
    'restore.Visible = LaunchRecovery.ButtonVisible(kind, host.AutopilotOccupied);',
    'restore.Click += delegate { if (Visible) { explicitRestoreDispatched = StagingPending.DispatchExplicitLaunchRecovery(',
    'delegate { host.RestoreInstance(); }); UpdateLive(); } };',
    'AutopilotRun.Alarm(s) ? Theme.Bad : Theme.Text')) { if (-not $f.Contains($required)) { return $false } }
  return ([regex]::Matches($f, 'host\.BeginSeries\(').Count -eq 1 -and [regex]::Matches($f, 's\.SeriesSpent = AutopilotRun\.Spend\.Zero;').Count -eq 1)
}
if (-not (Test-ObservedPagePins $pageSource)) { throw 'S5a-5 observed page pins missing (series budget, BeginSeries, enable guards, token re-check)' }
$pageFlat = Get-Flat $pageSource
foreach ($row in @(
  @('series budget on the observed branch', 'if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }', 's.SeriesSpent = AutopilotRun.Spend.Zero;'),
  @('series budget deleted', 'if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }', ''),
  @('BeginSeries guard', 'if (!s.ObservedLaunch && s.OwnerHandoffSha256 == null) { host.BeginSeries(token, s); }', 'host.BeginSeries(token, s);'),
  @('observed session factory', 'observedRun ? AutopilotRun.NewObservedSession(Places.Data, target, sourceDownloads, DateTime.UtcNow) : ', ''),
  @('observed dispatch', 'if (!s.ObservedLaunch) { Dispatch(token, s); return; }', 'Dispatch(token, s); return;'),
  @('enable guard re-check', ' || AutopilotRun.ObservedGuard(result, ok, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries) != null', ''),
  @('token re-check after the dedicated check', '!host.AutopilotTokenValid(token) || host.NewRunsBlocked || ', ''),
  @('baseline in the re-check', 'AutopilotRun.ObservedGuard(result, ok, File.Exists(Places.Baseline),', 'AutopilotRun.ObservedGuard(result, ok, true,'),
  @('dedicated re-check', 'CheckDedicated(s.Target, delegate(bool? ok) {', 'Action<bool?> unused = (delegate(bool? ok) {'),
  @('captured target checked', 'CheckDedicated(s.Target, delegate(bool? ok) {', 'CheckDedicated(Settings.Load().AutopilotMo2Root, delegate(bool? ok) {'),
  @('saved root equals the captured target', ' || !SavedRootIs(s.Target)', ''),
  @('saved root relation', 'Settings.Relation(saved, target) == 1', 'true'),
  @('saved root unset', '!string.IsNullOrEmpty(saved) && ', ''),
  @('second abort ends the start', '!SavedRootIs(s.Target)) { EndStart(false); return; }', '!SavedRootIs(s.Target)) { return; }'),
  @('first abort ends the start', '|| !AutopilotRun.Fresh(s)) { EndStart(false); return; }', '|| !AutopilotRun.Fresh(s)) { return; }'),
  @('exception ends the start', 'catch (Exception ex) { EndStart(false); inputError.Text', 'catch (Exception ex) { inputError.Text'),
  @('dispatch ends the start', 'EndStart(started); ', ''),
  @('start state taken', 'starting = true; startingSession = s; ', ''),
  @('start view from the captured run', 'startingSession = s; ApplyObservedView(); }', 'startingSession = s; }'),
  @('end state cleared', 'starting = false; startingSession = null; ', ''),
  @('abort says so', 'if (!dispatched) { host.Log(Lang.T("ap.observed.notstarted")); }', ''),
  @('view from the captured run', 'starting ? startingSession.ObservedLaunch : ', ''),
  @('target line from the captured run', 'starting ? startingSession.Target : ', ''),
  @('busy status ends the start', 'if (exit == AutopilotRun.StatusBusy && continuation != null) { continuation(exit, policyStatus); } ', ''),
  @('refresh checks the refresh root', 'CheckDedicated(dedicatedRoot, null);', 'CheckDedicated(null, null);'),
  @('refresh supersedes a start in progress', 'continuation == null && (starting || host.AutopilotOccupied)', 'continuation == null && (host.AutopilotOccupied)'),
  @('refresh ignores a busy host', 'continuation == null && (starting || host.AutopilotOccupied)', 'continuation == null && (starting)'),
  @('refresh refuses the start itself', 'if (continuation == null && (starting || host.AutopilotOccupied))', 'if ((starting || host.AutopilotOccupied))'),
  @('a refused refresh keeps the start', 'if (continuation != null) { EndStart(false); } return; }', 'return; }'),
  @('the status callback drop keeps the start', 'host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) { if (!Visible || ticket != generation) { EndStart(false); return; }', 'host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) { if (!Visible || ticket != generation) { return; }'),
  @('the dedicated check drop keeps the start', 'host.ReadDedicatedCheck(root, false, delegate(int exit, byte[] bytes) { if (!Visible || ticket != generation) { EndStart(false); return; }', 'host.ReadDedicatedCheck(root, false, delegate(int exit, byte[] bytes) { if (!Visible || ticket != generation) { return; }'),
  @('the Refresh button stays enabled during a start', 'refresh.Enabled = !checking && !host.AutopilotOccupied && !starting;', 'refresh.Enabled = !checking && !host.AutopilotOccupied;'),
  @('the Start button ignores shared live gate', 'start.Enabled = state.StartEnabled;', 'start.Enabled = true;'),
  @('Start accepts a second click during a start', 'if (starting) { return; } object token', 'object token'),
  @('the restore result drops the active block', 'LaunchRecovery.WithBlock(host.RestoreResultText, host.NewRunsBlockKey)', 'host.RestoreResultText ?? ""'),
  @('the checkbox ignores shared observed enablement', 'observed.Enabled = state.ObservedEnabled;', 'observed.Enabled = guard == null;'),
  @('the checkbox ignores evaluated checked state', 'observed.Checked = state.ObservedChecked;', 'observed.Checked = true;'),
  @('a series start leaves the checkbox enabled', 'start.Enabled = false; observed.Enabled = false;', 'start.Enabled = false;'),
  @('an unreadable settings file throws in the status callback', 'try { dedicatedRoot = Settings.Load().AutopilotMo2Root; } catch (Exception) { }', 'dedicatedRoot = Settings.Load().AutopilotMo2Root;'),
  @('the status callback exception keeps the start', 'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { checking = false; if (!starting) { throw; } }'),
  @('the status callback hides an exception outside a start', 'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { checking = false; FailStart(ex); }'),
  @('the dedicated check exception keeps the start', 'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { if (!starting) { throw; } }'),
  @('the dedicated check hides an exception outside a start', 'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { FailStart(ex); }'),
  @('a failed start is not ended', 'host.ShowLog(); } EndStart(false); }', 'host.ShowLog(); } }'),
  @('a failed start says nothing', 'host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message); if (Visible)', 'if (Visible)'),
  @('observed guard omitted at page call', 'guard: guard, restoreDispatched: explicitRestoreDispatched);', 'guard: null, restoreDispatched: explicitRestoreDispatched);'),
  @('observed checked value omitted at page call', 'newRunsBlocked: host.NewRunsBlocked, observedChecked: observed.Checked,', 'newRunsBlocked: host.NewRunsBlocked, observedChecked: false,'),
  @('observed enabled forced despite a pending stage', 'observed.Enabled = state.ObservedEnabled;', 'observed.Enabled = true;'),
  @('new-runs policy block omitted at page call', 'newRunsBlocked: host.NewRunsBlocked, observedChecked: observed.Checked,', 'newRunsBlocked: false, observedChecked: observed.Checked,'),
  @('live staging omitted at page call', 'staging: stagingState, policyStatus: policyStatus,', 'staging: null, policyStatus: policyStatus,'),
  @('pending stop omitted at page call', 'starting: starting, pendingStop: pending.Pending,', 'starting: starting, pendingStop: false,'),
  @('busy launcher omitted at page call', 'checking: checking, occupied: host.AutopilotOccupied,', 'checking: checking, occupied: false,'),
  @('restore dispatched bypassed at page call', 'guard: guard, restoreDispatched: explicitRestoreDispatched);', 'guard: guard, restoreDispatched: false);'),
  @('start block after a formal recovery', 'if (host.NewRunsBlocked) { return; }', ''),
  @('guidance beside the button', 'restoreGuidance.Visible = LaunchRecovery.GuidanceVisible(kind);', 'restoreGuidance.Visible = false;'),
  @('Restore button visibility', 'restore.Visible = LaunchRecovery.ButtonVisible(kind, host.AutopilotOccupied);', 'restore.Visible = true;'),
  @('Restore click cannot bypass explicit dispatch', 'delegate { host.RestoreInstance(); }); UpdateLive(); } };', 'delegate { }); UpdateLive(); } };'),
  @('alarm colouring', 'AutopilotRun.Alarm(s) ? Theme.Bad : Theme.Text', 'AutopilotRun.Alarm(d, s.ExitCode) ? Theme.Bad : Theme.Text'))) {
  $mutant = $pageFlat.Replace($row[1], $row[2])
  if ($mutant -eq $pageFlat) { throw "S5a-5 page mutation did not change its site: $($row[0])" }
  if (Test-ObservedPagePins $mutant) { throw "S5a-5 page mutation survived: $($row[0])" }
}
'PASS S5a-5 observed page pins with deletion mutations'
function Test-ObservedFormPins([string]$formSource, [string]$others) {
  $f = Get-Flat $formSource
  foreach ($required in @(
    'bool alarm = AutopilotRun.Alarm(result, code); alarm = alarm || AutopilotRun.ObservedNoSummary(autopilotSession, code); if ((code != 0 && code != 3 && code != 4) || alarm) { repeatTimer.Stop(); }',
    'ChildEnvironment.Scrub(psi.EnvironmentVariables);',
    'ChildProcess.Pump(p.Output, Tap(taps == null ? null : taps.Out)), errPump = ChildProcess.Pump(p.Error, Tap(taps == null ? null : taps.Err));')) { if (-not $f.Contains($required)) { return $false } }
  # the marker has exactly one writer: behind the YesNo whose default is No, and followed by the CLI's own check
  $mark = [regex]::Match($f, 'internal void MarkDedicated\(\).*?(?=internal LaunchRecovery\.MarkerKind RestoreMarker)').Value
  if (-not $mark.Contains('MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; } if (Occupied) { MarkFailed(Lang.T("busy")); return; } try { DedicatedMark.WriteMarker(root, marker); }') -or
      -not $mark.Contains('ReadDedicatedCheck(root, false,') -or -not $mark.Contains('DedicatedMark.RemoveOwn(root, marker);')) { return $false }
  if (([regex]::Matches($f, 'DedicatedMark\.WriteMarker\(').Count + [regex]::Matches($others, 'DedicatedMark\.WriteMarker\(').Count) -ne 1) { return $false }
  # Restore: a confirmation whose default is No, then the one recovery command; no kill, stop or delete route of its own
  $restore = [regex]::Match($f, 'internal void RestoreInstance\(\).*?(?=public bool StartAutopilot)').Value
  if (-not $restore.Contains('MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;') -or
      -not $restore.Contains('return RunModopsTapped(arguments, new LineTaps { Out = outTap, Err = errTap }, onExit, childRecord);') -or
      -not $restore.Contains('if (end.BlocksNewRuns) { NewRunsBlocked = true; } NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, end.BlockKey);') -or
      -not $restore.Contains('if (end.Alarm) { ShowLog(); MessageBox.Show(this, end.Text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }') -or
      $restore -match 'KillRunning|RequestAutopilotStop|ClearStop|RequestStop|File\.Delete|Directory\.Delete') { return $false }
  return $true
}
$others = ((Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File | Where-Object { $_.Name -ne 'MainForm.cs' } | ForEach-Object { [IO.File]::ReadAllText($_.FullName) }) -join "`n")
if (-not (Test-ObservedFormPins $form $others)) { throw 'S5a-5 observed form pins missing (alarm line, scrub list, output tap, the one marker writer, Restore)' }
$formFlat = Get-Flat $form
foreach ($row in @(
  @('observed no-summary alarm', ' alarm = alarm || AutopilotRun.ObservedNoSummary(autopilotSession, code);', ''),
  @('scrub list', 'ChildEnvironment.Scrub(psi.EnvironmentVariables);', ''),
  @('output tap', 'Tap(taps == null ? null : taps.Out)', 'Log'),
  @('mark YesNo', 'MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; } if (Occupied) { MarkFailed(Lang.T("busy")); return; } try { DedicatedMark.WriteMarker(root, marker); }', 'MessageBoxDefaultButton.Button2) != DialogResult.Yes) { } if (Occupied) { MarkFailed(Lang.T("busy")); return; } try { DedicatedMark.WriteMarker(root, marker); }'),
  @('mark default button', 'MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; } if (Occupied)', 'MessageBoxIcon.Warning, MessageBoxDefaultButton.Button1) != DialogResult.Yes) { return; } if (Occupied)'),
  @('mark busy re-check', 'if (Occupied) { MarkFailed(Lang.T("busy")); return; } try { DedicatedMark.WriteMarker', 'try { DedicatedMark.WriteMarker'),
  @('mark check after the write', 'ReadDedicatedCheck(root, false,', 'ReadDedicatedCheck(root, true,'),
  @('mark undo', 'DedicatedMark.RemoveOwn(root, marker);', ''),
  @('restore YesNo', 'MessageBoxDefaultButton.Button2) == DialogResult.Yes;', 'MessageBoxDefaultButton.Button2) != DialogResult.Yes;'),
  @('restore default button', 'MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;', 'MessageBoxIcon.Warning, MessageBoxDefaultButton.Button1) == DialogResult.Yes;'),
  @('restore command', 'return RunModopsTapped(arguments, new LineTaps { Out = outTap, Err = errTap }, onExit, childRecord);', 'return RunModopsTapped(arguments + " --runtime", new LineTaps { Out = outTap, Err = errTap }, onExit, childRecord);'),
  @('the active block of the window is lost', 'NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, end.BlockKey);', ''),
  @('the active block is the last result only', 'NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, end.BlockKey);', 'NewRunsBlockKey = end.BlockKey;'),
  @('a blocked restore blocks new runs', 'if (end.BlocksNewRuns) { NewRunsBlocked = true; }', ''),
  @('only a formal restore blocks new runs', 'if (end.BlocksNewRuns) { NewRunsBlocked = true; }', 'if (end.Result.FormalBlock) { NewRunsBlocked = true; }'),
  @('a restore alarm', 'if (end.Alarm) { ShowLog(); MessageBox.Show(this, end.Text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }', ''))) {
  $mutant = $formFlat.Replace($row[1], $row[2])
  if ($mutant -eq $formFlat) { throw "S5a-5 form mutation did not change its site: $($row[0])" }
  if (Test-ObservedFormPins $mutant $others) { throw "S5a-5 form mutation survived: $($row[0])" }
}
if (Test-ObservedFormPins $form ($others + "`nDedicatedMark.WriteMarker(a, b);")) { throw 'S5a-5 form mutation survived: a second marker writer' }
'PASS S5a-5 observed form pins with deletion mutations'
function Test-ObservedSettingsPagePins([string]$pagesSource) {
  $f = Get-Flat $pagesSource
  foreach ($required in @(
    's.AutopilotMo2Root = dedicated.Text.Trim(); try { s.Save(Occupied); } catch (InvalidOperationException ex) {',
    'ex.Message == "PENDING_MARKER" ? "ap.dedicated.root.pending" : ex.Message == "BUSY" ? "ap.dedicated.root.busy" : "ap.dedicated.root.bad"',
    'markButton.Enabled = markState == "ap.dedicated.state.unmarked" && !s.Invalid && !Occupied; markButton.Click += delegate { MarkDedicated(); };')) { if (-not $f.Contains($required)) { return $false } }
  return $true
}
$pagesSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Pages.cs'))
if (-not (Test-ObservedSettingsPagePins $pagesSource)) { throw 'S5a-5 Settings page pins missing (dedicated root save refusal, mark button)' }
$pagesFlat = Get-Flat $pagesSource
foreach ($row in @(
  @('save refusal', 'try { s.Save(Occupied); } catch (InvalidOperationException ex) {', 'try { s.Save(Occupied); } catch (IOException ex) {'),
  @('pending marker text', 'ex.Message == "PENDING_MARKER" ? "ap.dedicated.root.pending" : ', ''),
  @('busy text', 'ex.Message == "BUSY" ? "ap.dedicated.root.busy" : ', ''),
  @('root locked while busy', 'try { s.Save(Occupied); }', 'try { s.Save(false); }'),
  @('root lock removed', 'try { s.Save(Occupied); }', 'try { s.Save(); }'),
  @('mark button enable', '!s.Invalid && !Occupied; markButton.Click', '!s.Invalid; markButton.Click'),
  @('mark click', 'markButton.Click += delegate { MarkDedicated(); };', ''))) {
  $mutant = $pagesFlat.Replace($row[1], $row[2])
  if ($mutant -eq $pagesFlat) { throw "S5a-5 Settings page mutation did not change its site: $($row[0])" }
  if (Test-ObservedSettingsPagePins $mutant) { throw "S5a-5 Settings page mutation survived: $($row[0])" }
}
'PASS S5a-5 Settings page pins with deletion mutations'
function Test-ObservedCorePins([string]$coreSource) {
  $f = Get-Flat $coreSource
  foreach ($required in @(
    'string problem = AutopilotRootProblem(Mo2Root, dedicated); if (problem != null) { throw new InvalidOperationException(problem); }',
    'if (busy && RootMoves(previous, dedicated)) { throw new InvalidOperationException("BUSY"); }',
    'if (previous.Length > 0 && (dedicated.Length == 0 || Relation(previous, dedicated) != 1) && HoldsPendingMarker(previous)) { throw new InvalidOperationException("PENDING_MARKER"); } } catch (InvalidOperationException) { throw; } catch (Exception) { throw new InvalidOperationException("ABSOLUTE"); }',
    'if (!FullLocalPath(autopilotRoot)) { return "ABSOLUTE"; }',
    'public void Save() { Save(false); }',
    'static void AddIf(List<string> list, string dir, string dedicated) { if (IsMo2(dir) && !Excluded(dir, dedicated) &&',
    'if (s.ObservedLaunch) { record["observed_launch"] = true; }')) { if (-not $f.Contains($required)) { return $false } }
  return $true
}
if (-not (Test-ObservedCorePins $core)) { throw 'S5a-5 settings pins missing (dedicated root problem, pending marker, DetectMo2 filter, record key)' }
$coreFlat = Get-Flat $core
foreach ($row in @(
  @('dedicated root problem', 'string problem = AutopilotRootProblem(Mo2Root, dedicated); if (problem != null) { throw new InvalidOperationException(problem); }', ''),
  @('pending marker refusal', 'if (previous.Length > 0 && (dedicated.Length == 0 || Relation(previous, dedicated) != 1) && HoldsPendingMarker(previous)) { throw new InvalidOperationException("PENDING_MARKER"); }', ''),
  @('root locked while busy', 'if (busy && RootMoves(previous, dedicated)) { throw new InvalidOperationException("BUSY"); }', ''),
  @('path exceptions are ABSOLUTE', 'catch (Exception) { throw new InvalidOperationException("ABSOLUTE"); }', ''),
  @('full local drive path only', 'if (!FullLocalPath(autopilotRoot)) { return "ABSOLUTE"; }', ''),
  @('Save() is the idle save', 'public void Save() { Save(false); }', 'public void Save() { Save(true); }'),
  @('DetectMo2 filter', 'IsMo2(dir) && !Excluded(dir, dedicated) &&', 'IsMo2(dir) &&'),
  @('record key', 'if (s.ObservedLaunch) { record["observed_launch"] = true; }', ''))) {
  $mutant = $coreFlat.Replace($row[1], $row[2])
  if ($mutant -eq $coreFlat) { throw "S5a-5 settings mutation did not change its site: $($row[0])" }
  if (Test-ObservedCorePins $mutant) { throw "S5a-5 settings mutation survived: $($row[0])" }
}
'PASS S5a-5 settings pins with deletion mutations'
# F-0b-1 / F-2b-3: the exemption rule document is in the bundle payload (both path lists) and the build refuses anything but rule v1.
$buildSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Build-Launcher.ps1'))
function Test-BuildPins([string]$text) {
  $name = "'docs/development/dedicated-instance-exemption.md'"
  return ([regex]::Matches($text, [regex]::Escape("'tools/system_one_client.py'")).Count -eq 2 -and [regex]::Matches($text, [regex]::Escape("'tools/system_one.py'")).Count -eq 2 -and
    [regex]::Matches($text, [regex]::Escape($name)).Count -eq 2 -and $text.Contains("`$ruleSha = '230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6'") -and
    $text.Contains('-cne $ruleSha) { throw ') -and $text.IndexOf('$ruleSha') -lt $text.IndexOf('$stampOutput = @('))
}
if (-not (Test-BuildPins $buildSource)) { throw 'S5a-5 bundle pins missing: the exemption rule document, its digest check' }
foreach ($row in @(
  @('first path list', "'config/autonomy-policy.json', 'docs/development/dedicated-instance-exemption.md'", "'config/autonomy-policy.json'"),
  @('required list', "'scripts/development/Bounded-Native.ps1', 'docs/development/dedicated-instance-exemption.md')", "'scripts/development/Bounded-Native.ps1')"),
  @('digest check', '-cne $ruleSha) { throw ', '-cne $ruleSha) { Write-Host '),
  @('System One client, first path list', "'tools/system_one.py', 'tools/system_one_client.py', 'scripts/runtime'", "'tools/system_one.py', 'scripts/runtime'"),
  @('System One client, required list', "'tools/system_one.py', 'tools/system_one_client.py', 'config/autonomy-policy.json'", "'tools/system_one.py', 'config/autonomy-policy.json'"),
  @('System One module, first path list', "'tools/autopilot.py', 'tools/system_one.py', 'tools/system_one_client.py', 'scripts/runtime'", "'tools/autopilot.py', 'tools/system_one_client.py', 'scripts/runtime'"),
  @('System One module, required list', "'tools/autopilot.py', 'tools/system_one.py', 'tools/system_one_client.py', 'config/autonomy-policy.json'", "'tools/autopilot.py', 'tools/system_one_client.py', 'config/autonomy-policy.json'"),
  @('digest literal', "`$ruleSha = '230e4a58", "`$ruleSha = '330e4a58"))) {
  $mutant = $buildSource.Replace($row[1], $row[2])
  if ($mutant -eq $buildSource) { throw "S5a-5 bundle mutation did not change its site: $($row[0])" }
  if (Test-BuildPins $mutant) { throw "S5a-5 bundle mutation survived: $($row[0])" }
}
'PASS S5a-5 bundle payload pins with deletion mutations'
# MIN-2b: the native generation and admission track, the input materializer and the semantic patch stage are gone from the fresh-list state machine.
# A saved run that still carries one of their keys, phases or schemas is refused whole at the head of ValidateBindings (every Load, PrepareStep and
# CompleteStep reaches it), and Load accepts only the four live schemas. NewModlistChecks tests the behaviour; these pins keep its sites in the source.
$newListFlat = Get-Flat ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'NewModlist.cs')))
function Test-RemovedTrackPins([string]$flat) {
  foreach ($required in @(
    'void ValidateBindings(bool verifyArtifacts) { RefuseRemovedTrackState();',
    'static readonly string[] RemovedStateKeys = { "prepare_inputs", "patch_rules", "patch_rules_sha256", "game_data_provider", "materializer_packed_inputs", "materialized_root" };',
    'static readonly string[] RemovedStatePrefixes = { "admission_", "native_", "semantic_", "materializer_" };',
    'if (phase == "admission" || phase == "materialize" || phase == "semantic" || phase.StartsWith("native-", StringComparison.Ordinal)) throw new InvalidOperationException(',
    'if (schema == SchemaRemovedGameData || schema == SchemaRemovedPackedGameData) throw new InvalidOperationException(',
    'if (removed && !IsEmptyRemovedValue(item.Value)) throw new InvalidOperationException(',
    'GetString(d, "schema") != SchemaPacked && GetString(d, "schema") != SchemaPackedInterface)) { throw new InvalidOperationException("Not a supported launcher new-list state file."); }',
    'if (d != null && (GetString(d, "schema") == SchemaRemovedGameData || GetString(d, "schema") == SchemaRemovedPackedGameData)) throw new InvalidOperationException(')) {
    if (-not $flat.Contains($required)) { return $false }
  }
  return $true
}
if (-not (Test-RemovedTrackPins $newListFlat)) { throw 'MIN-2b pins missing: the refusal of saved runs of the removed native generation and admission track' }
foreach ($row in @(
  @('the refusal call', 'void ValidateBindings(bool verifyArtifacts) { RefuseRemovedTrackState();', 'void ValidateBindings(bool verifyArtifacts) {'),
  @('a removed key', '"game_data_provider", "materializer_packed_inputs", "materialized_root" };', '"materializer_packed_inputs", "materialized_root" };'),
  @('the prepare_inputs key', '{ "prepare_inputs", "patch_rules", "patch_rules_sha256",', '{ "patch_rules", "patch_rules_sha256",'),
  @('the native prefix', '{ "admission_", "native_", "semantic_", "materializer_" };', '{ "admission_", "semantic_", "materializer_" };'),
  @('the admission prefix', '{ "admission_", "native_", "semantic_", "materializer_" };', '{ "native_", "semantic_", "materializer_" };'),
  @('the materialize phase', 'phase == "materialize" ||', ''),
  @('the native phases', '|| phase.StartsWith("native-", StringComparison.Ordinal)) throw', ') throw'),
  @('the removed schemas', 'if (schema == SchemaRemovedGameData || schema == SchemaRemovedPackedGameData) throw', 'if (false) throw'),
  @('the value test', 'if (removed && !IsEmptyRemovedValue(item.Value)) throw', 'if (false) throw'),
  @('the Load schema list', 'GetString(d, "schema") != SchemaPacked && GetString(d, "schema") != SchemaPackedInterface))', 'GetString(d, "schema") != SchemaPacked))'))) {
  $mutant = $newListFlat.Replace($row[1], $row[2])
  if ($mutant -ceq $newListFlat) { throw "MIN-2b mutation did not change its site: $($row[0])" }
  if (Test-RemovedTrackPins $mutant) { throw "MIN-2b mutation survived: $($row[0])" }
}
'PASS MIN-2b pins: saved runs of the removed track are refused, with deletion mutations'
$observedLaunchSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ObservedLaunch.cs'))
$observedTestSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'tests\ObservedTests.cs'))
if ($observedLaunchSource.Contains('Places.') -or $observedTestSource -match 'Places\.Data|LocalApplicationData|KillRunning' -or $observedTestSource -match 'autopilot.stop' -or
    $testSource -notmatch 'ObservedTests\.Run\(root, args\[0\], self, wanted\)' -or
    $observedLaunchSource -match 'KillRunning|Terminate\(|AutonomyConsent\.Save') { throw 'S5a-5 helpers and tests must use explicit synthetic roots only and no kill or consent route' }
# D2: the launcher claims nothing about the nxm startup box or the report-only keys; REPORT.md carries them (Python validates the evidence).
foreach ($source in @($pageSource, $runSource, $observedLaunchSource)) {
  if ($source -match '(?i)nxm|startup box' -or $source -cmatch 'runtime_evidence|prepare_reason|feedback_reason') { throw 'S5a-5: the launcher must not claim the nxm box or the report-only runtime evidence' }
}
'PASS S5a-5 helper isolation and no report-only claims'
# SX2: the launcher is on the xor 1.2 sidecar. The decider's names are gone from the launcher sources and each integration point is pinned at its own site
# (the logic itself is tested in CoreTests: SystemOneOk, the URL rule, ChildEnvironment and the sidecar check).
function Test-SystemOnePins([hashtable]$flat, [string]$allText) {
  $required = [ordered]@{
    'Pages.cs' = @(
      'string normalizedUrl = SystemOneUrl.FromField(systemOneUrl.Text); if (normalizedUrl == null) { Log(Lang.T("settings.system_one_url.bad")); ShowLog(); return; }',
      's.SystemOneDir = systemOne.Text.Trim(); s.SystemOneUrl = normalizedUrl; s.AutopilotMo2Root = dedicated.Text.Trim(); try { s.Save(Occupied); }',
      'TextBox systemOneUrl = new TextBox { Text = s.SystemOneUrl ?? "",')
    'ModelTab.cs' = @(
      'Button check = Theme.Secondary(Lang.T("model.vision.check")); check.Click += delegate { CheckSidecar(); };',
      'try { text = SystemOneSidecar.Run(python, root, settingsFile).Text(); }',
      'vision.Controls.Add(Theme.Muted(Lang.T("model.vision.check.note"), inner));',
      'Settings.SystemOneParts(dir, out hasFolder, out hasModel, out hasProjector);',
      'current.SystemOneDir = d.SelectedPath;')
    'MainForm.cs' = @(
      'ChildEnvironment.Scrub(psi.EnvironmentVariables);',
      'internal string PythonExe { get { return python; } }',
      'bool runtime = Flag("runtime", true) && Settings.SystemOneOk(s.SystemOneDir) && File.Exists(Places.Baseline);')
  }
  foreach ($file in $required.Keys) { foreach ($r in $required[$file]) { if (-not $flat[$file].Contains($r)) { return $false } } }
  if ([regex]::Matches($flat['MainForm.cs'], [regex]::Escape('Settings.SystemOneOk(s.SystemOneDir)')).Count -ne 5) { return $false }
  # the fresh-list page starts no game and so holds no System One precondition
  if ([regex]::Matches($flat['NewModlistPage.cs'], [regex]::Escape('Settings.SystemOneOk(')).Count -ne 0) { return $false }
  # the URL field keeps no trim of its own: the rule (SystemOneUrl.FromField) takes the raw text, white space around a URL included
  if ($flat['Pages.cs'].Contains('systemOneUrl.Text.Trim()')) { return $false }
  # nothing of the decider is left in the launcher sources (the three retired MODOPS_DECIDER_* names stay in ChildEnvironment only, as variable names)
  if ($allText -match 'DeciderOk|DeciderDir|"decider_dir"|check\.decider|settings\.decider|model\.vision\.python|"model\.vision\.model"|\.venv') { return $false }
  if ([regex]::Matches($allText, '"MODOPS_DECIDER_[A-Z]+"').Count -ne 3) { return $false }
  return $true
}
$sx2Flat = @{}
foreach ($name in @('NewModlistPage.cs', 'Pages.cs', 'ModelTab.cs', 'MainForm.cs')) { $sx2Flat[$name] = Get-Flat ([IO.File]::ReadAllText((Join-Path $PSScriptRoot $name))) }
if (-not (Test-SystemOnePins $sx2Flat $allSource)) { throw 'SX2 pins missing: the System One folder and URL at the settings page, the model page, the check row and the QA buttons, or a trace of the decider' }
foreach ($row in @(
  @('NewModlistPage.cs', 'a System One precondition on the fresh-list page', 'bool NewListReady() { ', 'bool NewListReady() { if (!Settings.SystemOneOk(Settings.Load().SystemOneDir)) { return false; } '),
  @('Pages.cs', 'the URL field goes through the rule with its raw text', 'string normalizedUrl = SystemOneUrl.FromField(systemOneUrl.Text);', 'string normalizedUrl = SystemOneUrl.Normalize(systemOneUrl.Text.Trim());'),
  @('Pages.cs', 'a trim of the URL text beside the rule', 'string normalizedUrl = SystemOneUrl.FromField(systemOneUrl.Text);', 'string normalizedUrl = SystemOneUrl.FromField(systemOneUrl.Text); systemOneUrl.Text = systemOneUrl.Text.Trim();'),
  @('Pages.cs', 'the URL refusal', 'if (normalizedUrl == null) { Log(Lang.T("settings.system_one_url.bad")); ShowLog(); return; }', ''),
  @('Pages.cs', 'the URL is saved', 's.SystemOneUrl = normalizedUrl;', ''),
  @('Pages.cs', 'the URL row', 'TextBox systemOneUrl = new TextBox { Text = s.SystemOneUrl ?? "",', 'TextBox systemOneUrl = new TextBox { Text = "",'),
  @('ModelTab.cs', 'the Check sidecar button', 'check.Click += delegate { CheckSidecar(); };', ''),
  @('ModelTab.cs', 'the bounded check', 'SystemOneSidecar.Run(python, root, settingsFile).Text()', '"ready"'),
  @('ModelTab.cs', 'the read-only note', 'vision.Controls.Add(Theme.Muted(Lang.T("model.vision.check.note"), inner));', ''),
  @('ModelTab.cs', 'the parts lines', 'Settings.SystemOneParts(dir, out hasFolder, out hasModel, out hasProjector);', 'hasFolder = hasModel = hasProjector = true;'),
  @('ModelTab.cs', 'the folder picker', 'current.SystemOneDir = d.SelectedPath;', ''),
  @('MainForm.cs', 'the child environment cleanup', 'ChildEnvironment.Scrub(psi.EnvironmentVariables);', ''),
  @('MainForm.cs', 'the Python accessor', 'internal string PythonExe { get { return python; } }', ''),
  @('MainForm.cs', 'a QA precondition', 'Settings.SystemOneOk(s.SystemOneDir)', 'true'))) {
  $mutant = $sx2Flat.Clone()
  $mutant[$row[0]] = $sx2Flat[$row[0]].Replace($row[2], $row[3])
  if ($mutant[$row[0]] -ceq $sx2Flat[$row[0]]) { throw "SX2 mutation did not change its site: $($row[1])" }
  if (Test-SystemOnePins $mutant $allSource) { throw "SX2 mutation survived: $($row[1])" }
}
foreach ($trace in @(@('DeciderOk(', 'the old precondition'), @('"decider_dir"', 'the old settings key'), @('model.vision.python', 'the .venv line'), @('"MODOPS_DECIDER_DIR"', 'a fourth retired name'))) {
  if (Test-SystemOnePins $sx2Flat ($allSource + "`n" + $trace[0])) { throw "SX2 mutation survived: a trace of the decider ($($trace[1]))" }
}
'PASS SX2 pins: the launcher is on the System One folder and URL, with deletion mutations'
# ROUTE-1 (the delegated launcher route; private-evidence/reviews/delegated-route-20261019, DESIGN-ROUTE.r16): DelegatedRoute.cs is compiled into CoreTests, which tests its logic on synthetic roots. The UI code that CoreTests
# cannot compile (MainForm.cs, AutopilotPage.cs, AutonomyPage.cs) and the sites in AutopilotRun.cs are pinned here, at their own sites, and every pin has in-memory mutants that must fail it (never source writes):
# each pinned text is deleted on its own, adjacent texts are swapped, and a list of alterations (moved statements, swapped box texts, a direct MessageBox, an argument changed) is applied. A new statement never sits between
# two statements that a pin or a mutation text binds as adjacent: the S6a, S6b, R3, R4 and S5a-5 pins above are unchanged, apart from the two that the design replaces (the R3 `job` signature and the S6b `stop.Enabled` text).
function Get-Region([string]$flat, [string]$pattern) { if ($pattern) { return [regex]::Match($flat, $pattern).Value } else { return $flat } }
# every text appears in the region, in this order
function Test-RouteOrder([string]$region, [string[]]$texts) {
  if (-not $region) { $script:routeWhy = 'the region is absent'; return $false }
  $at = 0
  foreach ($text in $texts) {
    $i = $region.IndexOf($text, $at, [StringComparison]::Ordinal)
    if ($i -lt 0) { $script:routeWhy = "missing or out of order: $text"; return $false }
    $at = $i + $text.Length
  }
  return $true
}
$routePins = @(
  @{ File = 'MainForm.cs'; Name = 'Main: the delegated switch, the refusals before the mutex and the early result'; Region = '(?s)static string DelegatedArgument.*$'; Texts = @(
    'if (string.Equals(args[i], "--delegate", StringComparison.Ordinal)) { return i + 1 < args.Length ? args[i + 1] : ""; }',
    'if (Places.FindCheckout() != null) { refusal = "DEV_MODE"; }',
    'if (expected == null) { refusal = "ENVIRONMENT"; }',
    'names = DelegatedRoute.EnvironmentDifferences(DelegatedRoute.CurrentEnvironment(), expected); if (names.Count > 0) { refusal = "ENVIRONMENT"; }',
    'if (refusal == null && !DelegatedRoute.NotInJob()) { refusal = "JOB"; }',
    'string fileRefusal = DelegatedRoute.ReadRequestFile(Places.Data, requestPath, out bytes);',
    'DelegatedRoute.Request request = refusal == null && fileRefusal == null ? DelegatedRoute.ParseRequest(bytes) : null; if (refusal == null && request == null) { refusal = "REQUEST"; }',
    'DelegatedRoute.TryWriteSideResult(Places.Data, bytes == null ? null : DelegatedRoute.PeekRequestId(bytes), "early", "REFUSED:" + refusal, refusal == "ENVIRONMENT" ? names : null); Environment.ExitCode = 4; return null;',
    'string requestPath = DelegatedArgument(Environment.GetCommandLineArgs()); if (requestPath != null) { startup = DelegatedStartup(requestPath); if (startup == null) { return; } }',
    'if (startup != null) { DelegatedRoute.TryWriteSideResult(Places.Data, startup.Request.RequestId, "busy", "REFUSED:BUSY"); Environment.ExitCode = 3; return; }',
    'Application.Run(new MainForm(startup));') }
  @{ File = 'MainForm.cs'; Name = 'Prepare: no AutoConfigure, no repeat timer, no box; the request starts after Shown and Prepare'; Region = '(?s)void Prepare\(\) \{.*?(?= void AutoConfigure)'; Texts = @(
    'if (!autopilotRunning && delegated == null && !File.Exists(Places.SettingsFile)) { AutoConfigure(); }',
    'if (python == null && delegated == null && MessageBox.Show(this, Lang.T("python.missing")',
    'ShowPage(autopilotRunning ? "autopilot" : "home");',
    'if (!autopilotRunning && delegated == null) { ScheduleRepeat(); }',
    'if (delegated != null) { ComputeAuditFacts(); BeginInvoke(new Action(BeginDelegatedRequest)); }') }
  @{ File = 'MainForm.cs'; Name = 'constructor and FormClosing: the run record, the close hook as the second statement'; Region = '(?s)public MainForm\(\) : this\(null\).*?(?= void DisposeAutopilotPage)'; Texts = @(
    'public MainForm(DelegatedRoute.Startup startup) { delegated = startup;',
    'if (autopilotRunning && !ConfirmAutopilotKill()) { e.Cancel = true; return; } DelegatedClose(e); autopilotStartToken = new object(); EndSeries();',
    'runRecordFound = delegated != null && state.ContainsKey("autopilot_run"); RestoreAutopilot(); Build();') }
  @{ File = 'DelegatedRoute.cs'; Name = 'RunStart (review S0-3 H4): the busy and Stop check, the gate, the begin, Prepare, the base after Prepare, then the start record and the host record, all before the dispatch; started false on the false path and in the catch'; Region = '(?s)public static bool RunStart\(.*?(?=public sealed class RestoreHost)'; Texts = @(
    'if (host.Occupied() || AutopilotRun.PendingStop(dataRoot).Pending) { host.Log(Lang.T("busy")); return false; }',
    'string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }',
    'host.Begin(s);',
    'bool carries = !s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart;',
    'AutopilotRun.Prepare(s);',
    'if (s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase = TryBase(dataRoot, recoveryRoot); }',
    'WriteStart(dataRoot, s);',
    'host.Recorded(s);',
    'if (host.Dispatch(AutopilotRun.Arguments(s))) { host.Dispatched(); return true; }',
    'TryWriteNotStarted(RunChildPath(dataRoot, s.RunId), host.Log); host.NotDispatched();',
    'host.ShowLog(); TryWriteNotStartedAfterFailure(dataRoot, s.RunId, host.Log); }',
    'if (carries && !AutopilotRun.ClearTransfer(dataRoot)) { host.Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); host.ShowLog(); } return false; }') }
  @{ File = 'MainForm.cs'; Name = 'StartAutopilot hands the host effects to RunStart (the session before the state record, the dispatch of the child, the running flag)'; Region = '(?s)public bool StartAutopilot\(.*?(?=public void RequestAutopilotStop)'; Texts = @(
    'return DelegatedRoute.RunStart(Places.Data, Places.RecoveryRoot, s, new DelegatedRoute.StartHost {',
    'Begin = delegate(AutopilotRun.Session started) { autopilotOwnerEnded = false; },',
    'autopilotSession = recorded.Snapshot();',
    'state["autopilot_run"] = LauncherState.AutopilotRecord(recorded, 0, DateTime.UtcNow); LauncherState.Save(state); repeatTimer.Stop();',
    'Dispatch = delegate(string arguments) { return RunModops(arguments, AfterAutopilot); },',
    'Dispatched = delegate { autopilotRunning = true; },',
    'NotDispatched = delegate { state.Remove("autopilot_run"); LauncherState.Save(state); },') }
  @{ File = 'MainForm.cs'; Name = 'RunProcess: the optional parameter, the autopilot child path, the child record after the started lock block, started false after the last catch'; Region = '(?s)bool RunProcess\(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess, Dictionary<string, string> pinned, LineTaps taps = null, string childRecord = null\).*?(?=void LogAutopilotIdentityFailure)'; Texts = @(
    'bool isAutopilot = onExit == (Action<int>)AfterAutopilot;',
    'if (isAutopilot) { childRecord = DelegatedRoute.RunChildPath(Places.Data, autopilotSession.RunId); }',
    'ThreadPool.QueueUserWorkItem(delegate',
    'running = p; started = true; }',
    'if (childRecord != null) { DelegatedRoute.TryWriteChild(childRecord, p, Log); }',
    'if (isAutopilot) { try { DateTime created = p.CreationTimeUtc;',
    'catch (Exception ex) { Log(ex.Message); } if (!started && childRecord != null) { DelegatedRoute.TryWriteNotStarted(childRecord, Log); } bool cleanupProven = false;') }
  @{ File = 'MainForm.cs'; Name = 'RunModopsTapped passes the child record on to RunProcess'; Region = '(?s)internal bool RunModopsTapped\(.*?(?= internal sealed class LineTaps)'; Texts = @(
    'internal bool RunModopsTapped(string args, LineTaps taps, Action<int> onExit, string childRecord = null)',
    'onExit, false, null, taps, childRecord);') }
  @{ File = 'DelegatedRoute.cs'; Name = 'RunRestore (review S0-3 H4): busy, marker, out folder and the owner before the intent; the intent before the call, the child path after the delegate, NOT_STARTED when the child did not start'; Region = '(?s)public static bool RunRestore\(.*?(?=public static string ClearStopAction)'; Texts = @(
    'if (host.Occupied()) { host.Log(Lang.T("busy")); host.ShowLog(); return false; }',
    'LaunchRecovery.Marker marker = host.Marker(); if (marker == null) { return false; }',
    'string refusal = LaunchRecovery.OutProblem(outDir, marker.RunDir, host.ProtectedRoots());',
    'if (!host.Confirm(marker.RunId, outDir)) { return false; }',
    'string restoreStem = TryWriteRestoreIntent(dataRoot, marker.RunId, outDir, host.Log); if (restoreStem == null) { host.ShowLog(); return false; }',
    'bool started = host.Dispatch(LaunchRecovery.Arguments(marker.RunDir, outDir), outTap, errTap, delegate(int exit) {',
    'host.Finished(FinishRestore(dataRoot, restoreStem, marker.RunId, outDir, exit, outLines, errLines, host.Log));',
    '}, RestoreChildPath(dataRoot, restoreStem));',
    'if (!started) { TryWriteRestoreNotStarted(dataRoot, restoreStem, marker.RunId, outDir, host.Log); host.Log(Lang.T("busy")); }') }
  @{ File = 'DelegatedRoute.cs'; Name = 'FinishRestore: the parse, the result record before the text, the reading of the result'; Region = '(?s)public static RestoreEnd FinishRestore\(.*?(?=public static bool RunRestore)'; Texts = @(
    'end.Result = LaunchRecovery.Parse(outLines.ToArray(), errLines.ToArray(), exit);',
    'end.ResultUnrecorded = !TryWriteRestoreResult(dataRoot, stem, runId, exit, end.Result, outDir, log);',
    'end.Text = LaunchRecovery.Text(end.Result);',
    'end.Alarm = LaunchRecovery.NeedsAlarm(end.Result);') }
  @{ File = 'MainForm.cs'; Name = 'RestoreInstance hands the host effects to RunRestore (the marker, the question whose default is No, the child, the reading of the end)'; Region = '(?s)internal void RestoreInstance\(\).*?(?=public bool StartAutopilot)'; Texts = @(
    'DelegatedRoute.RunRestore(Places.Data, Places.RecoveryRoot, new DelegatedRoute.RestoreHost {',
    'Marker = delegate { LaunchRecovery.Marker found; return RestoreMarker(out found) == LaunchRecovery.MarkerKind.Present ? found : null; },',
    'MessageBoxDefaultButton.Button2) == DialogResult.Yes;',
    'return RunModopsTapped(arguments, new LineTaps { Out = outTap, Err = errTap }, onExit, childRecord);',
    'if (end.ResultUnrecorded) { NewRunsBlocked = true; BeginInvoke(new Action(ShowRestoreUnrecordedBox)); }',
    'RestoreResultText = end.Text;',
    'Log(end.Text); SetState(end.Text);') }
  @{ File = 'DelegatedRoute.cs'; Name = 'StartGate (review S0-2 E2, E5, E6, S0-3 H2): the Stop history first and the earlier unresolved handoff second, for every start observed and route starts included; then for the owner click start the strict binding and its own transfer'; Region = '(?s)public static string StartGate\(.*?(?=public static string ClearStopAction)'; Texts = @(
    'public static string StartGate(string dataRoot, AutopilotRun.Session s) { string[] names; string problem;',
    'if (!TryListPresses(dataRoot, out names, out problem)) { return "STOP_STATE"; }',
    'string unsettled = AutopilotRun.SettleTransfer(dataRoot, null, false, true); if (unsettled != null) { return unsettled; }',
    'if (s.ObservedLaunch || s.StartedBy != AutopilotRun.ClickStart) { return null; }',
    'string unreadable = AutopilotRun.ReadContinuation(dataRoot, s.Target, s.Downloads, out carried); if (unreadable != null) { return unreadable; }',
    'string bindingProblem = AutopilotRun.AdoptBinding(dataRoot, s, carried); if (bindingProblem != null) { return bindingProblem; }',
    'try { AutopilotRun.WriteTransfer(dataRoot, s); } catch (Exception) { return "TRANSFER_UNWRITTEN"; }') }
  @{ File = 'DelegatedRoute.cs'; Name = 'ClearStopAction (review S0-2 E1): the same state checks as before, then a refusal; it deletes, audits and binds nothing'; Region = '(?s)public static string ClearStopAction\(.*?(?=public static string ResumeAction)'; Texts = @(
    'public static string ClearStopAction(Context c, ActionSpec a) { string late = c.LateCheck(); if (late != null) { return late; }',
    'if (!TryEntryBinding(c.DataRoot, out ticks, out id)) { return "REFUSED:NOT_PENDING"; }',
    'if (!TryListPresses(c.DataRoot, out names, out problem)) { return "REFUSED:STOP_STATE"; }',
    'if (ticks != a.StopTicks || id != a.StopFileId || PressesSha256(names) != a.PressesSha) { return "REFUSED:STOP_CHANGED"; }',
    'return "REFUSED:OWNER_ORIGIN_STOP"; }') }
  @{ File = 'MainForm.cs'; Name = 'RequestAutopilotStop: the cancel before the Clear branch and before the no-run line, the stop entry on both Stop paths, the Clear record, the press record on the running path'; Region = '(?s)public void RequestAutopilotStop\(.*?(?= void AfterAutopilot)'; Texts = @(
    'public void RequestAutopilotStop(AutopilotRun.StopAction action = AutopilotRun.StopAction.Request) { autopilotOwnerEnded = true; autopilotStartToken = new object(); EndSeries();',
    'if (action == AutopilotRun.StopAction.Clear) { CancelDelegated(); if (autopilotRunning) { return; }',
    'ShowLog(); } RecordClear(); return; }',
    'autopilotOrphanUnknown = false; autopilotRunning = false; autopilotSession = null; AutopilotStopMessage = ""; if (page == "autopilot") { ShowPage("autopilot"); } return; } CancelDelegated(); if (!autopilotRunning) { WriteStopEntry(); return; }',
    'try { AutopilotRun.RequestStop(Places.Data); AutopilotStopMessage = Lang.T("ap.stop.requested"); } catch (Exception ex) { AutopilotStopMessage = Lang.T("ap.stop.failed") + "\n" + ex.Message; } RecordStopPress(); Log(AutopilotStopMessage);') }
  @{ File = 'MainForm.cs'; Name = 'StopAll writes the stop entry between autoMode = false; and retryTimer.Stop();'; Region = '(?s)void StopAll\(\) \{.*?(?= protected override void WndProc)'; Texts = @(
    'void StopAll() { if (autopilotRunning) { RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false; WriteStopEntry(); retryTimer.Stop();') }
  @{ File = 'MainForm.cs'; Name = 'AfterAutopilot: the anchor right after the result text, before the alarm box'; Region = '(?s)void AfterAutopilot\(int code\) \{.*?(?= internal void BeginSeries)'; Texts = @(
    'Log(text); SetState(text); DelegatedRoute.TryWriteAnchor(Places.Data, autopilotSession, code, Log); if (alarm) { MessageBox.Show(this, text,') }
  @{ File = 'MainForm.cs'; Name = 'CancelDelegated and ConsentClicked'; Region = '(?s)void CancelDelegated\(\) \{.*?(?= void ShowUnrecordedBox)'; Texts = @(
    'void CancelDelegated() { if (RequestActive) { requestCancelled = true; } }') }
  @{ File = 'MainForm.cs'; Name = 'the stop writers: the cancel first, the press mark, the entry, the press record, the flags, the posted box'; Region = '(?s)void WriteStopEntry\(.*?(?= void RecordStopPress)'; Texts = @(
    'void WriteStopEntry(bool suppressBox = false, bool recordPress = true) { CancelDelegated(); if (recordPress) { pressClose = closingEvent; }',
    'DelegatedRoute.WriteStop(Places.Data, recordPress, out entryWritten, out pressRecorded);',
    'lastEntryWritten = entryWritten; lastPressRecorded = pressRecorded;',
    'if (!entryWritten) { stopEntryFailed = true; }',
    'if (!pressRecorded) { pressUnrecorded = true; DelegatedRoute.RecordPressFailure(Places.Data, "stop"); }',
    'Log(Lang.T("ap.stop.failed"));',
    'if (!suppressBox) { try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { } }') }
  @{ File = 'MainForm.cs'; Name = 'RecordStopPress'; Region = '(?s)void RecordStopPress\(\) \{.*?(?= void RecordClear)'; Texts = @(
    'void RecordStopPress() { CancelDelegated(); pressClose = closingEvent;',
    'bool recorded = DelegatedRoute.RecordPress(Places.Data, "stop", autopilotSession != null && autopilotRunning ? autopilotSession.RunId : null), entryFailed = false;',
    'if (!recorded) { pressUnrecorded = true; DelegatedRoute.RecordPressFailure(Places.Data, "stop"); }',
    'if (DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(Places.Data))) {',
    'stopEntryFailed = true; entryFailed = true; }',
    'Log(Lang.T("ap.stop.failed")); try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { }') }
  @{ File = 'MainForm.cs'; Name = 'RecordClear'; Region = '(?s)void RecordClear\(\) \{.*?(?= internal void ConsentClicked)'; Texts = @(
    'void RecordClear() { CancelDelegated(); if (DelegatedRoute.RecordPress(Places.Data, "clear")) { return; }',
    'pressUnrecorded = true; DelegatedRoute.RecordPressFailure(Places.Data, "clear");',
    'try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(false); })); } catch (Exception) { }') }
  @{ File = 'MainForm.cs'; Name = 'ConsentClicked'; Region = '(?s)internal void ConsentClicked\(\) \{.*?(?= void DelegatedClose)'; Texts = @(
    'internal void ConsentClicked() { CancelDelegated(); if (RequestActive) { DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "consent_click", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(); }, StopResult); } }',
    'DelegatedRoute.Audit ProtectiveAudit() { if (routeContext != null && routeContext.Audit != null) { return routeContext.Audit; } DelegatedRoute.Audit audit = new DelegatedRoute.Audit(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256); ApplyAuditFacts(audit); return audit; }',
    'void ApplyAuditFacts(DelegatedRoute.Audit audit) { audit.ExeSha256 = auditExe; audit.SourceHead = auditHead; audit.EnvironmentSha256 = auditEnv; }',
    'auditExe = DelegatedRoute.Sha(File.ReadAllBytes(Application.ExecutablePath));',
    'DelegatedRoute.ProtectiveResult StopResult() { return new DelegatedRoute.ProtectiveResult { Outcome = !lastEntryWritten ? "FAILED:ENTRY" : !lastPressRecorded ? "FAILED:PRESS" : "OK", ProcessStopEntryFailed = stopEntryFailed, ProcessPressUnrecorded = pressUnrecorded }; }') }
  @{ File = 'MainForm.cs'; Name = 'RequestActive and StopUnrecorded (the getters the cancel flag, the gate, the abort predicate and the close timer rely on)'; Region = '(?s)bool RequestActive \{.*?(?= sealed class AutopilotStartTicket)'; Texts = @(
    'bool RequestActive { get { return delegated != null && !requestResultWritten; } }',
    'bool StopUnrecorded { get { return stopEntryFailed || pressUnrecorded; } }') }
  @{ File = 'MainForm.cs'; Name = 'FinishRequest: the result, then the route close only when the result was written'; Region = '(?s)void FinishRequest\(string code\) \{.*?(?= void ScheduleRouteClose)'; Texts = @(
    'Log)) { requestResultWritten = true; }',
    'SetState(code); if (requestResultWritten) { ScheduleRouteClose(); }') }
  @{ File = 'MainForm.cs'; Name = 'the two box texts'; Region = '(?s)void ShowUnrecordedBox\(.*?(?= void ShowRestoreUnrecordedBox)'; Texts = @(
    'MessageBox.Show(this, Lang.T(entryFailed ? "ap.stop.unrecorded.entry" : "ap.stop.unrecorded.record"),') }
  @{ File = 'MainForm.cs'; Name = 'the close hook: only before the result, one press per close, the result with the dispatched flag and both flags'; Region = '(?s)void DelegatedClose\(.*?(?= void BeginDelegatedRequest)'; Texts = @(
    'if (!RequestActive || routeClosing) { return; }',
    'CancelDelegated(); DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "close", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(true, !ReferenceEquals(pressClose, e)); }, StopResult);',
    'DelegatedRoute.TryWriteCloseResult(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256, routeDispatched, pressUnrecorded, stopEntryFailed, Log);',
    'requestResultWritten = true;') }
  @{ File = 'MainForm.cs'; Name = 'the request: the late check, the claim, the refusals of the window, then the actions'; Region = '(?s)void BeginDelegatedRequest\(\) \{.*?(?= void RouteGuard)'; Texts = @(
    'Late = delegate { return requestCancelled || StopUnrecorded ? "REFUSED:OWNER_STOP" : null; } };',
    'ApplyAuditFacts(routeContext.Audit);',
    'string claim = DelegatedRoute.Claim(Places.Data, request, pid, routeContext.Audit);',
    'if (claim == "REPLAY") { requestResultWritten = true; requestFinished = true;',
    'if (runRecordFound) { FinishRequest("REFUSED:RUN_RECORD"); return; }',
    'if (!File.Exists(Places.SettingsFile)) { FinishRequest("REFUSED:SETTINGS_ABSENT"); return; }',
    'if (python == null) { FinishRequest("REFUSED:PYTHON_MISSING"); return; }',
    'RunRouteActions(0);') }
  @{ File = 'MainForm.cs'; Name = 'the gate: the late check, an idle launcher, a fresh status that honours owner_delegation, the late check again'; Region = '(?s)void RouteGate\(.*?(?= void RunRouteActions)'; Texts = @(
    'string late = routeContext.LateCheck(); if (late != null) { then(late, null); return; }',
    'if (Occupied || series != null || autopilotOrphan != null || autopilotOrphanUnknown) { then("REFUSED:BUSY", null); return; }',
    'ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> status) {',
    'exit != 0 ? "REFUSED:STATUS" : DelegatedRoute.GateStatus(status);',
    'if (problem == null) { problem = routeContext.LateCheck(); } then(problem, status);') }
  @{ File = 'MainForm.cs'; Name = 'the actions run in the request order through the gate'; Region = '(?s)void RunRouteActions\(.*?(?= void RouteActionDone)'; Texts = @(
    'if (!RequestActive || requestFinished) { return; }',
    'if (index >= request.Actions.Count) { FinishRequest("OK"); return; }',
    'RouteGate(delegate(string refusal, Dictionary<string, object> status) {',
    'if (a.Name == "grant_consent") { RouteGrant(index, a, status); return; }',
    'if (a.Name == "start_observed") { RouteStart(index, a); return; }',
    'DelegatedRoute.ResolveRun(routeContext, a)',
    'DelegatedRoute.ClearStopAction(routeContext, a)',
    'DelegatedRoute.ResumeAction(routeContext, a)') }
  @{ File = 'MainForm.cs'; Name = 'grant_consent: the checks, the write through the third consent site, the verification by a second status read'; Region = '(?s)void RouteGrant\(.*?(?= bool RouteAbort)'; Texts = @(
    'string code = DelegatedRoute.GrantPrepare(routeContext, a, status, out plan);',
    'code = DelegatedRoute.GrantWrite(routeContext, plan, delegate(Dictionary<string, object> doc) { AutonomyConsent.Save(AutonomyConsent.Path, doc); });',
    'ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> after) {',
    'exit == 0 ? DelegatedRoute.GrantVerify(plan, after) : "FAILED:CONSENT_VERIFY"') }
  @{ File = 'MainForm.cs'; Name = 'the abort predicate'; Region = '(?s)bool RouteAbort\(object ticket\).*?(?= static bool RouteSavedRootIs)'; Texts = @(
    'bool RouteAbort(object ticket) { return requestCancelled || StopUnrecorded || !AutopilotTokenValid(ticket); }') }
  @{ File = 'MainForm.cs'; Name = 'RouteStart: the guard order of the click chain, the host-side dedicated check, the clean-start rule, the final check, then the dispatch'; Region = '(?s)void RouteStart\(int index.*?(?= void FinishRequest)'; Texts = @(
    'if (Occupied || series != null || autopilotOrphan != null || autopilotOrphanUnknown) { done("REFUSED:BUSY"); return; }',
    'if (NewRunsBlocked) { done("REFUSED:NEW_RUNS_BLOCKED"); return; }',
    'string target = saved.AutopilotMo2Root; if (saved.Invalid || string.IsNullOrEmpty(target) || !Path.IsPathRooted(target) || !Settings.IsMo2(target)) { done("REFUSED:TARGET"); return; }',
    'if (!Path.IsPathRooted(a.Downloads) || !Directory.Exists(a.Downloads)) { throw new IOException(); } AutopilotRun.PlainFolders(a.Downloads, false);',
    'string seven = Environment.GetEnvironmentVariable("MODOPS_7Z_ROOT");',
    'AutopilotRun.Session s = AutopilotRun.NewObservedSession(Places.Data, target, a.Downloads, DateTime.UtcNow);',
    'if (AutopilotRun.PendingStop(Places.Data).Pending) { done("REFUSED:OWNER_STOP"); return; }',
    'if (!AutopilotRun.Fresh(s)) { done("REFUSED:ROUTE_STATE"); return; } object ticket = AutopilotStartToken();',
    'ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> status) { RouteGuard(delegate { string problem = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();',
    '!AutopilotRun.StartAllowed(status) ? "REFUSED:NOT_HONOURED" : AutopilotOccupied ? "REFUSED:BUSY" : AutopilotRun.PendingStop(Places.Data).Pending ? "REFUSED:OWNER_STOP" : !AutopilotRun.Fresh(s) ? "REFUSED:ROUTE_STATE" : DelegatedRoute.GateStatus(status);',
    'RunModops("route-state --data " + Quote(Places.Data) + " --json " + Quote(stateFile)',
    'string refusal = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();',
    'verdict = DelegatedRoute.RouteCheck(routeContext, doc); refusal = verdict.Code;',
    'ReadDedicatedCheck(target, false, delegate(int dedicatedExit, byte[] dedicatedBytes) { RouteGuard(delegate { string stop = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();',
    'if (stop == null && dedicatedExit == AutopilotRun.StatusBusy) { stop = "REFUSED:ROUTE_STATE"; }',
    'bool dedicatedOk = dedicatedExit == 0 && DedicatedMark.CheckPassed(dedicatedBytes, target); if (stop == null && !dedicatedOk) { stop = "REFUSED:DEDICATED"; }',
    'stop = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck(); if (stop == null) { stop = NewRunsBlocked ? "REFUSED:NEW_RUNS_BLOCKED" :',
    'AutopilotRun.ObservedGuard(status, dedicatedOk, File.Exists(Places.Baseline), AutopilotOccupied, HasAutopilotSeries) != null ? "REFUSED:GUARD" :',
    '!RouteSavedRootIs(target) ? "REFUSED:TARGET" :',
    'LaunchRecovery.ReadMarker(target, out pending) != LaunchRecovery.MarkerKind.Absent ? "REFUSED:RESTORE_PENDING" : null;',
    'if (!routeContext.Intent(number, "start_observed", checks, s.RunDir, "absent", null)) { done("FAILED:AUDIT"); return; }',
    's.StartedBy = AutopilotRun.RouteStart;',
    's.RequestId = delegated.Request.RequestId;',
    's.AnchorBase = verdict.Base;',
    'if (StartAutopilot(s)) { routeDispatched = true; routeContext.Outcome(') }
  @{ File = 'MainForm.cs'; Name = 'the result carries both process-wide flags; exit_when_done closes through Close() only when nothing is open'; Region = '(?s)void FinishRequest\(string code\).*?(?= bool RuntimeWanted)'; Texts = @(
    'if (DelegatedRoute.TryWriteResult(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256, code, routeCodes, routeDispatched, pressUnrecorded, stopEntryFailed, Log)) { requestResultWritten = true; }',
    'int others = DelegatedRoute.OtherVisibleWindows(DelegatedRoute.WindowApi, DelegatedRoute.CurrentThreadId(), Handle);',
    'if (!DelegatedRoute.CloseAllowed(Occupied, live, alarm, others)) { return; }',
    'routeClosing = true; Close();') }
  @{ File = 'AutonomyPage.cs'; Name = 'the consent hook is the first statement of both handlers'; Region = ''; Texts = @(
    'saveButton.Click += delegate { host.ConsentClicked(); if (!rooted || statements == null || !saveButton.Enabled) { return; }',
    'withdrawButton.Click += delegate { host.ConsentClicked(); if (!rooted) { return; }') }
  @{ File = 'AutopilotRun.cs'; Name = 'the session fields and the start kinds'; Region = ''; Texts = @(
    'public bool ObservedLaunch;',
    'public string StartedBy = ClickStart;',
    'public string RequestId;',
    'public RouteBase AnchorBase;',
    'public const string ClickStart = "click", SeriesStart = "series", RouteStart = "route";',
    'public sealed class RouteBase { public readonly SortedDictionary<string, string> Runs = new SortedDictionary<string, string>(StringComparer.Ordinal); public readonly SortedDictionary<string, string> Restores = new SortedDictionary<string, string>(StringComparer.Ordinal); public string[] PressNames; public string PressesSha256; }') }
  @{ File = 'DelegatedRoute.cs'; Name = 'DelegatedRoute: the child record reads the process itself; the stop entry first and the press in a finally; the press list before the anchor'; Region = ''; Texts = @(
    'public static bool TryWriteChild(string path, ChildProcess p, Action<string> log) { try { long created = p.CreationTimeUtc.ToFileTimeUtc();',
    'try { try { AutopilotRun.RequestStop(dataRoot); entryWritten = true; } catch (Exception) { entryWritten = false; } } finally { if (recordPress) { pressRecorded = RecordPress(dataRoot, "stop"); } }',
    'CreateOnly(PressListPath(dataRoot, s.RunId), list, true); CreateOnly(AnchorPath(dataRoot, s.RunId), anchorBytes, true);') }
)
# texts that must not appear in a region (a direct box in the stop writers; the click chain gains no route statement; no process exit)
$routeAbsent = @(
  @{ File = 'MainForm.cs'; Name = 'WriteStopEntry posts its box'; Region = '(?s)void WriteStopEntry\(.*?(?= void RecordStopPress)'; Texts = @('MessageBox.Show'); Present = @('BeginInvoke') }
  @{ File = 'MainForm.cs'; Name = 'RecordStopPress posts its box'; Region = '(?s)void RecordStopPress\(\) \{.*?(?= void RecordClear)'; Texts = @('MessageBox.Show'); Present = @('BeginInvoke') }
  @{ File = 'MainForm.cs'; Name = 'RecordClear posts its box'; Region = '(?s)void RecordClear\(\) \{.*?(?= internal void ConsentClicked)'; Texts = @('MessageBox.Show'); Present = @('BeginInvoke') }
  @{ File = 'MainForm.cs'; Name = 'the Restore result failure posts its box'; Region = '(?s)internal void RestoreInstance\(\).*?(?=public bool StartAutopilot)'; Texts = @('Lang.T("ap.restore.unrecorded")'); Present = @('BeginInvoke(new Action(ShowRestoreUnrecordedBox))') }
  @{ File = 'MainForm.cs'; Name = 'the route closes through Close() and never exits the process'; Region = '(?s)void ScheduleRouteClose\(\).*?(?= bool RuntimeWanted)'; Texts = @('Environment.Exit', 'Application.Exit'); Present = @('Close();') }
  @{ File = 'AutopilotPage.cs'; Name = 'the click start chain gains no route statement'; Region = ''; Texts = @('DelegatedRoute', 'StartedBy', 'AnchorBase', 'RequestId', 'RouteStart', 'routeContext'); Present = @('host.StartAutopilot(s)') }
)
function Test-RoutePins([hashtable]$flats) {
  foreach ($pin in $routePins) {
    if (-not (Test-RouteOrder (Get-Region $flats[$pin.File] $pin.Region) $pin.Texts)) { $script:routeWhy = "$($pin.Name): $script:routeWhy"; return $false }
  }
  foreach ($pin in $routeAbsent) {
    $region = Get-Region $flats[$pin.File] $pin.Region
    if (-not $region) { $script:routeWhy = "$($pin.Name): the region is absent"; return $false }
    foreach ($text in $pin.Texts) { if ($region.Contains($text)) { $script:routeWhy = "$($pin.Name): must not contain $text"; return $false } }
    foreach ($text in $pin.Present) { if (-not $region.Contains($text)) { $script:routeWhy = "$($pin.Name): must contain $text"; return $false } }
  }
  # the route's own parameters: Environment.ExitCode only, never an exit of the process from the route code
  if ([regex]::Matches($flats['MainForm.cs'], 'Environment\.Exit\s*\(').Count -ne 0) { return $false }
  return $true
}
$routeFlats = @{}
foreach ($name in @('MainForm.cs', 'AutopilotPage.cs', 'AutonomyPage.cs', 'AutopilotRun.cs', 'DelegatedRoute.cs')) { $routeFlats[$name] = Get-Flat ([IO.File]::ReadAllText((Join-Path $PSScriptRoot $name))) }
if (-not (Test-RoutePins $routeFlats)) { throw "ROUTE-1 site pins missing (the stop, close, consent, start, child-record, Restore-record, anchor and RouteStart sites): $script:routeWhy" }
$routeMutants = 0
foreach ($pin in $routePins) {
  $flat = $routeFlats[$pin.File]
  $m = if ($pin.Region) { [regex]::Match($flat, $pin.Region) } else { [regex]::Match($flat, '(?s).*') }
  $region = $m.Value
  for ($i = 0; $i -lt $pin.Texts.Count; $i++) {
    $text = $pin.Texts[$i]
    if ([regex]::Matches($region, [regex]::Escape($text)).Count -ne 1) { throw "ROUTE-1 pinned text must occur exactly once in its region ($($pin.Name)): $text" }
    $mutant = $routeFlats.Clone()
    $mutant[$pin.File] = $flat.Substring(0, $m.Index) + $region.Replace($text, '') + $flat.Substring($m.Index + $region.Length)
    if (Test-RoutePins $mutant) { throw "ROUTE-1 deletion mutation survived ($($pin.Name)): $text" }
    $routeMutants++
    if ($i + 1 -lt $pin.Texts.Count) {
      $next = $pin.Texts[$i + 1]
      $mutant[$pin.File] = $flat.Substring(0, $m.Index) + $region.Replace($text, '@@SWAP@@').Replace($next, $text).Replace('@@SWAP@@', $next) + $flat.Substring($m.Index + $region.Length)
      if (Test-RoutePins $mutant) { throw "ROUTE-1 swap mutation survived ($($pin.Name)): $text <-> $next" }
      $routeMutants++
    }
  }
}
foreach ($pin in $routeAbsent) {
  $flat = $routeFlats[$pin.File]
  foreach ($text in $pin.Present) {
    if ([regex]::Matches($flat, [regex]::Escape($text)).Count -lt 1) { throw "ROUTE-1 required text absent ($($pin.Name)): $text" }
  }
}
# alterations: each row is (file, label, then pairs of find/replace applied in order); every find must hit exactly one site
foreach ($row in @(
  @('MainForm.cs', 'RUN_RECORD is decided after RestoreAutopilot again (the dead-orphan case)', 'runRecordFound = delegated != null && state.ContainsKey("autopilot_run"); RestoreAutopilot(); Build();', 'RestoreAutopilot(); runRecordFound = delegated != null && autopilotRunning; Build();'),
  @('MainForm.cs', 'the stop outcome is the sticky process flags again', 'Outcome = !lastEntryWritten ? "FAILED:ENTRY" : !lastPressRecorded ? "FAILED:PRESS" : "OK"', 'Outcome = stopEntryFailed ? "FAILED:ENTRY" : pressUnrecorded ? "FAILED:PRESS" : "OK"'),
  @('MainForm.cs', 'the outcome ignores a failed entry of this write', '!lastEntryWritten ? "FAILED:ENTRY" : !lastPressRecorded ? "FAILED:PRESS" : "OK"', '!lastPressRecorded ? "FAILED:PRESS" : "OK"'),
  @('MainForm.cs', 'the outcome ignores a failed press record of this write', '!lastEntryWritten ? "FAILED:ENTRY" : !lastPressRecorded ? "FAILED:PRESS" : "OK"', '!lastEntryWritten ? "FAILED:ENTRY" : "OK"'),
  @('MainForm.cs', 'the process flags are not recorded', 'ProcessStopEntryFailed = stopEntryFailed, ProcessPressUnrecorded = pressUnrecorded }', 'ProcessStopEntryFailed = false, ProcessPressUnrecorded = false }'),
  @('MainForm.cs', 'the pre-claim audit carries no build facts', 'ApplyAuditFacts(audit); return audit; }', 'return audit; }'),
  @('MainForm.cs', 'the build facts are not computed at startup', 'if (delegated != null) { ComputeAuditFacts(); BeginInvoke(new Action(BeginDelegatedRequest)); }', 'if (delegated != null) { BeginInvoke(new Action(BeginDelegatedRequest)); }'),
  @('MainForm.cs', 'the consent audit has no target', 'ProtectiveStop(ProtectiveAudit(), "consent_click", AutopilotRun.StopPath(Places.Data), delegate', 'ProtectiveStop(ProtectiveAudit(), "consent_click", null, delegate'),
  @('MainForm.cs', 'the close audit has no target', 'ProtectiveStop(ProtectiveAudit(), "close", AutopilotRun.StopPath(Places.Data), delegate', 'ProtectiveStop(ProtectiveAudit(), "close", null, delegate'),
  @('MainForm.cs', 'the last stop write result is not kept', 'lastEntryWritten = entryWritten; lastPressRecorded = pressRecorded;', ''),
  @('MainForm.cs', 'the consent click writes no audit', 'DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "consent_click", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(); }, StopResult);', 'WriteStopEntry();'),
  @('MainForm.cs', 'the close writes no audit', 'DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "close", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(true, !ReferenceEquals(pressClose, e)); }, StopResult);', 'WriteStopEntry(true, !ReferenceEquals(pressClose, e));'),
  @('MainForm.cs', 'the audit before the claim is taken from the request context only', 'DelegatedRoute.Audit audit = new DelegatedRoute.Audit(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256); ApplyAuditFacts(audit); return audit; }', 'return routeContext.Audit; }'),
  @('MainForm.cs', 'the route close runs after a failed result write', 'if (requestResultWritten) { ScheduleRouteClose(); }', 'ScheduleRouteClose();'),
  @('MainForm.cs', 'RequestActive ignores the written result', 'return delegated != null && !requestResultWritten;', 'return delegated != null;'),
  @('MainForm.cs', 'RequestActive ignores the delegated startup', 'return delegated != null && !requestResultWritten;', 'return !requestResultWritten;'),
  @('MainForm.cs', 'StopUnrecorded drops the press record flag', 'return stopEntryFailed || pressUnrecorded;', 'return stopEntryFailed;'),
  @('MainForm.cs', 'StopUnrecorded drops the entry flag', 'return stopEntryFailed || pressUnrecorded;', 'return pressUnrecorded;'),
  @('MainForm.cs', 'the Stop box texts swapped', '"ap.stop.unrecorded.entry" : "ap.stop.unrecorded.record"', '"ap.stop.unrecorded.record" : "ap.stop.unrecorded.entry"'),
  @('MainForm.cs', 'a direct MessageBox in WriteStopEntry', 'if (!suppressBox) { try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { } }', 'if (!suppressBox) { MessageBox.Show(this, "x"); }'),
  @('MainForm.cs', 'a direct MessageBox in RecordStopPress', 'Log(Lang.T("ap.stop.failed")); try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { }', 'Log(Lang.T("ap.stop.failed")); MessageBox.Show(this, "x");'),
  @('MainForm.cs', 'a direct MessageBox in RecordClear', 'try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(false); })); } catch (Exception) { }', 'MessageBox.Show(this, "x");'),
  @('MainForm.cs', 'the close hook records a second press (recordPress true)', 'WriteStopEntry(true, !ReferenceEquals(pressClose, e));', 'WriteStopEntry(true, true);'),
  @('MainForm.cs', 'the close hook drops the dispatched branch', 'delegated.Request.Sha256, routeDispatched, pressUnrecorded, stopEntryFailed, Log);', 'delegated.Request.Sha256, false, pressUnrecorded, stopEntryFailed, Log);'),
  @('MainForm.cs', 'the close hook drops the stop_unwritten flag', 'routeDispatched, pressUnrecorded, stopEntryFailed, Log);', 'routeDispatched, pressUnrecorded, false, Log);'),
  @('MainForm.cs', 'the close hook drops the press_unrecorded flag', 'routeDispatched, pressUnrecorded, stopEntryFailed, Log);', 'routeDispatched, false, stopEntryFailed, Log);'),
  @('MainForm.cs', 'the result drops a flag', 'code, routeCodes, routeDispatched, pressUnrecorded, stopEntryFailed, Log)', 'code, routeCodes, routeDispatched, pressUnrecorded, false, Log)'),
  @('MainForm.cs', 'the close hook runs after the result too', 'if (!RequestActive || routeClosing) { return; }', 'if (routeClosing) { return; }'),
  @('MainForm.cs', 'the child record gets the creation time as an argument', 'DelegatedRoute.TryWriteChild(childRecord, p, Log);', 'DelegatedRoute.TryWriteChild(childRecord, p.CreationTimeUtc, Log);'),
  @('MainForm.cs', 'the child record is written after the identity block', 'if (childRecord != null) { DelegatedRoute.TryWriteChild(childRecord, p, Log); } if (isAutopilot) { try {', 'if (isAutopilot) { try {', 'Thread outPump = ChildProcess.Pump(', 'if (childRecord != null) { DelegatedRoute.TryWriteChild(childRecord, p, Log); } Thread outPump = ChildProcess.Pump('),
  @('DelegatedRoute.cs', 'the start record is written after the run starts', 'WriteStart(dataRoot, s); host.Recorded(s);', 'host.Recorded(s);', 'return true; } TryWriteNotStarted(', 'return true; } WriteStart(dataRoot, s); TryWriteNotStarted('),
  @('DelegatedRoute.cs', 'the base is captured after the run starts', 'if (s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase = TryBase(dataRoot, recoveryRoot); } WriteStart(dataRoot, s);', 'WriteStart(dataRoot, s);', 'return true; } TryWriteNotStarted(', 'return true; } s.AnchorBase = TryBase(dataRoot, recoveryRoot); TryWriteNotStarted('),
  # review S0-2 E2: the gate moves behind each statement it must precede (Prepare, the start record, the run itself): the ordered pin rejects every one
  # review S0-3 H2: an observed or route start may not return before the unresolved-handoff check
  @('DelegatedRoute.cs', 'the observed start returns before the unresolved-handoff check', 'string unsettled = AutopilotRun.SettleTransfer(dataRoot, null, false, true); if (unsettled != null) { return unsettled; } if (s.ObservedLaunch || s.StartedBy != AutopilotRun.ClickStart) { return null; }', 'if (s.ObservedLaunch || s.StartedBy != AutopilotRun.ClickStart) { return null; } string unsettled = AutopilotRun.SettleTransfer(dataRoot, null, false, true); if (unsettled != null) { return unsettled; }'),
  @('DelegatedRoute.cs', 'the observed start skips the unresolved-handoff check', 'string unsettled = AutopilotRun.SettleTransfer(dataRoot, null, false, true); if (unsettled != null) { return unsettled; } if (s.ObservedLaunch', 'if (s.ObservedLaunch'),
  @('DelegatedRoute.cs', 'the gate runs after Prepare', 'string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }', '', 'AutopilotRun.Prepare(s);', 'AutopilotRun.Prepare(s); string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }'),
  @('DelegatedRoute.cs', 'the gate runs after the start record', 'string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }', '', 'WriteStart(dataRoot, s);', 'WriteStart(dataRoot, s); string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }'),
  @('DelegatedRoute.cs', 'the gate runs after the child is dispatched', 'string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }', '', 'if (host.Dispatch(AutopilotRun.Arguments(s))) {', 'string gate = StartGate(dataRoot, s); if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; } if (host.Dispatch(AutopilotRun.Arguments(s))) {'),
  @('DelegatedRoute.cs', 'a refused gate does not stop the start', 'host.ShowLog(); return false; } host.Begin(s);', 'host.ShowLog(); } host.Begin(s);'),
  @('DelegatedRoute.cs', 'the transfer is not released when the run does not start', 'host.ShowLog(); TryWriteNotStartedAfterFailure(dataRoot, s.RunId, host.Log); } if (carries && !AutopilotRun.ClearTransfer(dataRoot)) { host.Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); host.ShowLog(); } return false; }', 'host.ShowLog(); TryWriteNotStartedAfterFailure(dataRoot, s.RunId, host.Log); } return false; }'),
  @('DelegatedRoute.cs', 'the base is captured for every start kind', 's.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase', 's.ObservedLaunch) { s.AnchorBase'),
  @('DelegatedRoute.cs', 'the base is captured for a non-observed run too', 'if (s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase', 'if (s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase'),
  @('MainForm.cs', 'the no-run Stop line writes nothing again', 'CancelDelegated(); if (!autopilotRunning) { WriteStopEntry(); return; }', 'if (!autopilotRunning) { return; }'),
  @('MainForm.cs', 'the Stop press is not recorded on the running path', 'RecordStopPress(); Log(AutopilotStopMessage);', 'Log(AutopilotStopMessage);'),
  @('MainForm.cs', 'StopAll writes the entry before autoMode', 'autoMode = false; WriteStopEntry(); retryTimer.Stop();', 'WriteStopEntry(); autoMode = false; retryTimer.Stop();'),
  @('MainForm.cs', 'the close hook moves behind the token line', 'DelegatedClose(e); autopilotStartToken = new object(); EndSeries();', 'autopilotStartToken = new object(); DelegatedClose(e); EndSeries();'),
  @('MainForm.cs', 'the anchor is written before the result text', 'Log(text); SetState(text); DelegatedRoute.TryWriteAnchor(Places.Data, autopilotSession, code, Log);', 'DelegatedRoute.TryWriteAnchor(Places.Data, autopilotSession, code, Log); Log(text); SetState(text);'),
  @('MainForm.cs', 'RunModopsTapped drops the child record', 'onExit, false, null, taps, childRecord);', 'onExit, false, null, taps);'),
  @('MainForm.cs', 'RouteStart sets the request id after the dispatch', 's.RequestId = delegated.Request.RequestId; s.AnchorBase = verdict.Base; if (StartAutopilot(s)) { routeDispatched = true;', 's.AnchorBase = verdict.Base; if (StartAutopilot(s)) { routeDispatched = true; s.RequestId = delegated.Request.RequestId;'),
  @('MainForm.cs', 'RouteStart sets routeDispatched after the audit outcome', 'if (StartAutopilot(s)) { routeDispatched = true; routeContext.Outcome(number, "start_observed", checks, s.RunDir, "absent", null, null, "DISPATCHED");', 'if (StartAutopilot(s)) { routeContext.Outcome(number, "start_observed", checks, s.RunDir, "absent", null, null, "DISPATCHED"); routeDispatched = true;'),
  @('MainForm.cs', 'the final check drops the token', 'stop = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck(); if (stop == null) { stop = NewRunsBlocked', 'stop = routeContext.LateCheck(); if (stop == null) { stop = NewRunsBlocked'),
  @('MainForm.cs', 'the status step drops the token', 'RouteGuard(delegate { string problem = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();', 'RouteGuard(delegate { string problem = routeContext.LateCheck();'),
  @('DelegatedRoute.cs', 'the Restore intent is written after the call', 'string restoreStem = TryWriteRestoreIntent(dataRoot, marker.RunId, outDir, host.Log); if (restoreStem == null) { host.ShowLog(); return false; } bool started = host.Dispatch(', 'bool started = host.Dispatch('),
  @('DelegatedRoute.cs', 'the Restore intent failure is silent', 'if (restoreStem == null) { host.ShowLog(); return false; }', 'if (restoreStem == null) { return false; }'),
  @('MainForm.cs', 'the Restore result failure does not block new runs', 'if (end.ResultUnrecorded) { NewRunsBlocked = true; BeginInvoke', 'if (end.ResultUnrecorded) { BeginInvoke'),
  @('DelegatedRoute.cs', 'the Restore result is written after the text', 'end.ResultUnrecorded = !TryWriteRestoreResult(dataRoot, stem, runId, exit, end.Result, outDir, log); end.Text = LaunchRecovery.Text(end.Result);', 'end.Text = LaunchRecovery.Text(end.Result); end.ResultUnrecorded = !TryWriteRestoreResult(dataRoot, stem, runId, exit, end.Result, outDir, log);'),
  @('MainForm.cs', 'a direct MessageBox for the unrecorded Restore result', 'BeginInvoke(new Action(ShowRestoreUnrecordedBox));', 'MessageBox.Show(this, Lang.T("ap.restore.unrecorded"));'),
  @('MainForm.cs', 'the route exits the process', 'routeClosing = true; Close();', 'routeClosing = true; Environment.Exit(0);'),
  @('MainForm.cs', 'the route exits the application', 'routeClosing = true; Close();', 'routeClosing = true; Application.Exit();'),
  @('MainForm.cs', 'the route closes without the window predicate', 'if (!DelegatedRoute.CloseAllowed(Occupied, live, alarm, others)) { return; }', ''),
  @('MainForm.cs', 'the route ignores the other windows', 'DelegatedRoute.CloseAllowed(Occupied, live, alarm, others)', 'DelegatedRoute.CloseAllowed(Occupied, live, alarm, 0)'),
  @('AutonomyPage.cs', 'the hook moves behind the guard in the Save handler', 'saveButton.Click += delegate { host.ConsentClicked(); if (!rooted || statements == null || !saveButton.Enabled) { return; }', 'saveButton.Click += delegate { if (!rooted || statements == null || !saveButton.Enabled) { return; } host.ConsentClicked();'),
  @('AutonomyPage.cs', 'the hook moves behind the guard in the Withdraw handler', 'withdrawButton.Click += delegate { host.ConsentClicked(); if (!rooted) { return; }', 'withdrawButton.Click += delegate { if (!rooted) { return; } host.ConsentClicked();'),
  @('AutopilotPage.cs', 'the click chain names the route', 'void Dispatch(object token, AutopilotRun.Session s) { bool started = host.StartAutopilot(s);', 'void Dispatch(object token, AutopilotRun.Session s) { s.RequestId = null; bool started = host.StartAutopilot(s);'),
  @('DelegatedRoute.cs', 'the anchor is created before the press list', 'CreateOnly(PressListPath(dataRoot, s.RunId), list, true); CreateOnly(AnchorPath(dataRoot, s.RunId), anchorBytes, true);', 'CreateOnly(AnchorPath(dataRoot, s.RunId), anchorBytes, true); CreateOnly(PressListPath(dataRoot, s.RunId), list, true);'),
  @('DelegatedRoute.cs', 'the stop entry is written without the press in a finally', 'finally { if (recordPress) { pressRecorded = RecordPress(dataRoot, "stop"); } }', 'if (recordPress) { pressRecorded = RecordPress(dataRoot, "stop"); }'),
  @('DelegatedRoute.cs', 'the child record reads the creation time outside the try', 'try { long created = p.CreationTimeUtc.ToFileTimeUtc();', 'long created = p.CreationTimeUtc.ToFileTimeUtc(); try {')
)) {
  $mutant = $routeFlats.Clone()
  $flat = $routeFlats[$row[0]]
  for ($i = 2; $i + 1 -lt $row.Count; $i += 2) {
    if ([regex]::Matches($flat, [regex]::Escape($row[$i])).Count -ne 1) { throw "ROUTE-1 alteration anchor must hit exactly one site ($($row[1])): $($row[$i])" }
    $flat = $flat.Replace($row[$i], $row[$i + 1])
  }
  $mutant[$row[0]] = $flat
  if (Test-RoutePins $mutant) { throw "ROUTE-1 alteration survived: $($row[1])" }
  $routeMutants++
}
"PASS ROUTE-1 site pins ($($routePins.Count) site groups) with $routeMutants deletion, swap and alteration mutations"
# S1b PLAN-R3, extended by ROUTE-1: both complete click handlers are pinned (each now starts with host.ConsentClicked();), and every production call site of the consent writer outside tests/ is counted: the
# two clicks of the consent page and, behind the delegated route's gate, the third site in MainForm.cs (DelegatedRoute.cs takes the writer as a delegate and never names it). Each site has a deletion mutant, and a
# fourth site anywhere must fail the count.
$saveHandler = @'
            saveButton.Click += delegate {
                host.ConsentClicked();
                if (!rooted || statements == null || !saveButton.Enabled) { return; }
                try {
                    HashSet<string> granted = new HashSet<string>(StringComparer.Ordinal);
                    foreach (string name in AutonomyConsent.Names) { if (boxes[name].Checked) { granted.Add(name); } }
                    AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Build(statements, granted, DateTime.UtcNow));
                    Refresh();
                } catch (Exception ex) { Refuse(Lang.T("autonomy.write_failed") + ex.Message); }
            };
'@
$withdrawHandler = @'
            withdrawButton.Click += delegate {
                host.ConsentClicked();
                if (!rooted) { return; }
                try {
                    AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Withdraw());
                    Refresh();
                } catch (Exception ex) { Refuse(Lang.T("autonomy.write_failed") + ex.Message); }
            };
'@
function Test-ConsentSites([hashtable]$src) {
  $calls = 0
  foreach ($name in $src.Keys) { $calls += [regex]::Matches($src[$name], 'AutonomyConsent\.Save\s*\(').Count }
  $autonomy = $src['AutonomyPage.cs'].Replace("`r`n", "`n")
  $mainFlat = Get-Flat $src['MainForm.cs']
  return ($calls -eq 3 -and
    [regex]::Matches($autonomy, 'AutonomyConsent\.Save\s*\(').Count -eq 2 -and
    $autonomy.Contains($saveHandler.Replace("`r`n", "`n")) -and $autonomy.Contains($withdrawHandler.Replace("`r`n", "`n")) -and
    [regex]::Matches($src['MainForm.cs'], 'AutonomyConsent\.Save\s*\(').Count -eq 1 -and
    $mainFlat.Contains('code = DelegatedRoute.GrantWrite(routeContext, plan, delegate(Dictionary<string, object> doc) { AutonomyConsent.Save(AutonomyConsent.Path, doc); });') -and
    $mainFlat.Contains('static readonly string[] Pages = { "home", "advisor", "newlist", "tools", "models", "autonomy", "autopilot", "qa", "settings" };') -and
    $mainFlat.Contains('case "autonomy": new AutonomyPage(this).Render(pageFlow, w); break;'))
}
$consentSources = @{}
foreach ($file in (Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File)) { $consentSources[$file.Name] = [IO.File]::ReadAllText($file.FullName) }
if (-not (Test-ConsentSites $consentSources)) {
  throw 'autonomy consent must have exactly three production Save calls (the two pinned click handlers and the delegated route behind its gate), and its navigation entry'
}
foreach ($row in @(
  @('AutonomyPage.cs', 'the Save click write', 'AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Build(statements, granted, DateTime.UtcNow));', ''),
  @('AutonomyPage.cs', 'the Withdraw click write', 'AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Withdraw());', ''),
  @('MainForm.cs', 'the route write', 'AutonomyConsent.Save(AutonomyConsent.Path, doc);', ''),
  @('MainForm.cs', 'a second write in the route', 'AutonomyConsent.Save(AutonomyConsent.Path, doc);', 'AutonomyConsent.Save(AutonomyConsent.Path, doc); AutonomyConsent.Save(AutonomyConsent.Path, doc);'),
  @('DelegatedRoute.cs', 'a write in DelegatedRoute.cs', 'public static string Sha(byte[] bytes)', 'static void Writer() { AutonomyConsent.Save(null, null); } public static string Sha(byte[] bytes)'),
  @('AutopilotPage.cs', 'a write in the autopilot page', 'host.RequestAutopilotStop(AutopilotRun.StopAction.Clear);', 'host.RequestAutopilotStop(AutopilotRun.StopAction.Clear); AutonomyConsent.Save(null, null);'),
  @('AutopilotRun.cs', 'a write in the autopilot helpers', 'public const string ClickStart = "click"', 'static void W() { AutonomyConsent.Save(null, null); } public const string ClickStart = "click"'),
  @('AutonomyPage.cs', 'the Save handler loses its consent hook', "host.ConsentClicked();`n                if (!rooted || statements == null", 'if (!rooted || statements == null'),
  @('AutonomyPage.cs', 'the Withdraw handler loses its consent hook', "host.ConsentClicked();`n                if (!rooted) { return; }", 'if (!rooted) { return; }'),
  @('AutonomyPage.cs', 'the Save handler hook moves behind the guard', "host.ConsentClicked();`n                if (!rooted || statements == null || !saveButton.Enabled) { return; }", "if (!rooted || statements == null || !saveButton.Enabled) { return; }`n                host.ConsentClicked();"),
  @('AutonomyPage.cs', 'the Withdraw handler hook moves behind the guard', "host.ConsentClicked();`n                if (!rooted) { return; }", "if (!rooted) { return; }`n                host.ConsentClicked();"),
  @('MainForm.cs', 'the navigation entry', 'case "autonomy": new AutonomyPage(this).Render(pageFlow, w); break;', '')
)) {
  $mutant = $consentSources.Clone()
  $original = $consentSources[$row[0]].Replace("`r`n", "`n")
  if ([regex]::Matches($original, [regex]::Escape($row[2])).Count -lt 1) { throw "S1b mutation did not hit its site: $($row[1])" }
  $mutant[$row[0]] = $original.Replace($row[2], $row[3])
  if (Test-ConsentSites $mutant) { throw "S1b mutation survived: $($row[1])" }
}
'PASS autonomy consent writes only inside the two user click handlers and, behind its gate, the delegated route (three production sites), with deletion mutations'
# The owner-result surface may only render inert evidence and dispatch the existing fresh Start.
function Test-OwnerContinuationSurface([string]$source) {
  $flat = Get-Flat $source
  $reportStart = 'Process.Start(new ProcessStartInfo(report) { UseShellExecute = true });'
  if ([regex]::Matches($flat, 'Process\s*\.\s*Start\s*\(').Count -ne 1 -or
      [regex]::Matches($flat, [regex]::Escape($reportStart)).Count -ne 1 -or
      -not $flat.Contains('string report = Path.Combine(s.RunDir, "REPORT.md");')) { return $false }
  $begin = $flat.IndexOf('AutopilotRun.AcquisitionEvidence evidence =')
  $end = $flat.IndexOf('if ((d == null || Json.Str(d, "phase") == "REFUSED")')
  if ($begin -lt 0 -or $end -le $begin) { return $false }
  $display = $flat.Substring($begin, $end - $begin)
  if ($display -match 'LinkLabel|Process\.Start|Location|[?&]token=|Resume') { return $false }
  foreach ($required in @(
    'AutopilotRun.ReadAcquisitionEvidence(Places.Data, binding)',
    'Theme.Muted(handoff.Value, inner)',
    'supplied.Click += delegate { if (Visible) { Start(selected); } };',
    'Theme.Muted(evidence.QuotaText, inner)')) {
    if (-not $display.Contains($required)) { return $false }
  }
  return $flat.Contains('if (ok != true || !SavedRootIs(s.Target) || !host.AutopilotTokenValid(token) || host.NewRunsBlocked || host.AutopilotOccupied || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { EndStart(false); return; }')
}
if (-not (Test-OwnerContinuationSurface $pageSource)) { throw 'S6b-2 owner continuation surface permits an unsafe action or loses its guard' }
foreach ($row in @(
  @('render-secret-location', 'Theme.Muted(handoff.Value, inner)', 'Theme.Muted(handoff.Value + "Location: https://example.org/file?token=SECRET_SENTINEL", inner)'),
  @('open-page-url', 'string selected = handoff.Key;', 'string selected = handoff.Key; Process.Start(handoff.Value);'),
  @('open-page-url-indirect', 'void ShowResult(FlowLayoutPanel flow, int width, AutopilotRun.Session s)', 'void UnsafeOpen(string url) { Process.Start(url); } void ShowResult(FlowLayoutPanel flow, int width, AutopilotRun.Session s)'),
  @('legacy-resume', 'Start(selected);', 'ResumeAcquisition(selected);'),
  @('drop-owner-target-guard', 'if (ok != true || !SavedRootIs(s.Target) ||', 'if ('))) {
  $original = Get-Flat $pageSource
  $count = [regex]::Matches($original, [regex]::Escape($row[1])).Count
  if ($count -ne 1) { throw "S6b-2 owner UI mutation site count: $($row[0])=$count" }
  if (Test-OwnerContinuationSurface ($original.Replace($row[1], $row[2]))) { throw "S6b-2 owner UI mutation survived: $($row[0])" }
  $record = [ordered]@{ file = 'tools/Launcher/AutopilotPage.cs'; id = $row[0]; search = $row[1]; replacement = $row[2]; occurrence_count = $count; control = 'PASS'; mutant = 'KILLED'; killing_test = 'Test-OwnerContinuationSurface'; mode = 'in-memory source safety boundary; unsafe action not executed' }
  'S6B2_MUTATION ' + ($record | ConvertTo-Json -Compress)
}
'PASS S6b-2 inert owner evidence, explicit fresh dispatch and target guards'
if ($PinsOnly) { 'PASS source pins only (compile and runtime tests skipped)'; return }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc" }
$out = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
        'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
$cscArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.CoreTests', "/out:$out") + ($refs | ForEach-Object { "/reference:$_" }) +
           @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'AutopilotRun.cs'), (Join-Path $PSScriptRoot 'ObservedLaunch.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'),
              (Join-Path $PSScriptRoot 'DelegatedRoute.cs'), (Join-Path $PSScriptRoot 'tests\CoreTests.cs'), (Join-Path $PSScriptRoot 'tests\ObservedTests.cs'))
try {
  & $csc @cscArgs
  if ($LASTEXITCODE -ne 0) { throw "csc failed with exit $LASTEXITCODE" }
  $withoutGoldens = @(& $out)
  $missingGoldenExit = $LASTEXITCODE
  if ($missingGoldenExit -ne 1 -or -not ($withoutGoldens -contains 'FAIL golden folder supplied')) { throw 'R3 A31: CoreTests must fail, not skip, without the golden folder' }
  'PASS R3 A31 missing-golden invocation refuses'
  & $out (Join-Path $PSScriptRoot 'tests')
  if ($LASTEXITCODE -ne 0) { throw "launcher core tests failed (exit $LASTEXITCODE)" }
  # Normal-path state-machine checks use a fresh synthetic evidence root; no MO2/game files are touched.
  $newListOut = Join-Path ([IO.Path]::GetTempPath()) ('modops-new-list-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
  $newListArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.NewModlistChecks', "/out:$newListOut") +
                 ($refs | ForEach-Object { "/reference:$_" }) + @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'AutopilotRun.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'), (Join-Path $PSScriptRoot 'DelegatedRoute.cs'), (Join-Path $PSScriptRoot 'ObservedLaunch.cs'), (Join-Path $PSScriptRoot 'tests\NewModlistChecks.cs'))
  try {
    & $csc @newListArgs
    if ($LASTEXITCODE -ne 0) { throw "new-list launcher checks failed to compile (exit $LASTEXITCODE)" }
    & $newListOut
    if ($LASTEXITCODE -ne 0) { throw "new-list launcher checks failed (exit $LASTEXITCODE)" }
  } finally {
    Remove-Item -LiteralPath $newListOut -Force -ErrorAction SilentlyContinue
  }
  # Review 2026-09-28: the QA page keeps the legacy single observed launch next to the automated checks, a button that calls
  # RunQa, which writes the binding and arguments QaObserved builds (tested above); without it no new folder could be synced.
  $pages = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Pages.cs'))
  $form = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'MainForm.cs'))
  if (-not $pages.Contains('observe.Click += delegate { ShowLog(); RunQa(); };') -or -not $form.Contains('void RunQa()') -or
      -not $form.Contains('QaObserved.Binding(root, qa, Rules.Profiles()[1])') -or -not $form.Contains('QaObserved.Arguments(script, qa, outDir, Places.Baseline)') -or
      -not $pages.Contains('QaObserved.Bound(binding, s.Mo2Root, prof[0], prof[1])')) {
    throw 'the QA page lost the legacy observed launch route or its binding check'
  }
  'PASS the QA page keeps the legacy observed launch route and the sync checks its binding'
  $build = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Build-Launcher.ps1'))
  foreach ($required in @('if ($stampExit -eq 0)', '} elseif ($stampExit -eq 3)', 'throw "autonomy build-stamp failed',
                         'if ($stamp.policy_sha256 -cne $stagedPolicyHash)', 'payload/config/autonomy-build.json',
                         '[void]$manifest.Append("config/autonomy-build.json`t$stampHash`n")',
                         '--root $repo --stage $stage --payload-list $payloadList --out $stampFile',
                         '"autonomy: not bound ($($Matches[1]))"')) {
    if (-not $build.Contains($required)) { throw "autonomy build stamp lost its binding or exit handling: $required" }
  }
  if ($build.IndexOf('$stampOutput = @(') -gt $build.IndexOf('$manifestFile = Join-Path')) { throw 'autonomy stamp must precede the manifest write' }
  foreach ($script in @('Build-Launcher.ps1', 'Test-Launcher.ps1')) {
    $bytes = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot $script))
    if ($bytes.Length -lt 3 -or $bytes[0] -ne 0xef -or $bytes[1] -ne 0xbb -or $bytes[2] -ne 0xbf) { throw "$script lost its UTF-8 BOM" }
  }
  'PASS autonomy build stamp branches, staged policy hash and manifest order; PowerShell BOMs retained'
} finally {
  Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
}
