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
  'bool Occupied { get { return busy || autoMode || suite != null || newList != null || autopilotRunning || seriesWaiting; } }',
  'public bool StartAutopilot(AutopilotRun.Session s)',
  'if (RunModops(AutopilotRun.Arguments(s), AfterAutopilot))',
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
      return ($start -match '^public bool StartAutopilot\(AutopilotRun.Session s\)\s*\{\s*if \(Occupied \|\| AutopilotRun.PendingStop\(Places.Data\).Pending\) \{ Log\(Lang.T\("busy"\)\); return false; \}' -and
        $start -match 'if \(RunModops\(AutopilotRun.Arguments\(s\), AfterAutopilot\)\)\s*\{\s*autopilotRunning = true;' -and
        $start -notmatch 'killOnClose|JobObject\(true\)')
    }
    'job' {
      # RunProcess creates the one job of every command, the autopilot's included, without kill-on-close: the launcher's exit must not end the autopilot's children (the orphan and shutdown design).
      $run = [regex]::Match($source, '(?s)bool RunProcess\(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess, Dictionary<string, string> pinned, LineTaps taps = null\).*?(?=void LogAutopilotIdentityFailure)').Value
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
  start = 'if (Occupied || AutopilotRun.PendingStop(Places.Data).Pending) { Log(Lang.T("busy")); return false; }'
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
function Test-SeriesPins([string]$source) {
  $s = [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ')
  $region = Get-SeriesRegion $s
  if (-not $region -or $region -match 'KillRunning|ClearStop|RequestStop\(|ReadAutopilotStatus|retryTimer|RunCycleAgain|AfterCycle|Settings.Load') { return $false }
  return Test-SeriesLiterals $source
}
function Test-SeriesLiterals([string]$source) {
  $s = [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ')
  $region = Get-SeriesRegion $s
  if (-not $region) { return $false }
  # No bool overload: the member-exit path is the inMemberExit field.
  if ([regex]::Matches($s, 'EndSeries\(false\)|EndSeries\(true\)|bool refresh').Count -ne 0) { return $false }
  foreach ($required in @(
    'autopilotStartToken = new object(); EndSeries(); newList = null; StopWatching();',
    'RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false;',
    'public void RequestAutopilotStop(AutopilotRun.StopAction action = AutopilotRun.StopAction.Request) { autopilotStartToken = new object(); EndSeries();',
    'internal void CancelSeries() { autopilotStartToken = new object(); EndSeries(); }',
    'bool Occupied { get { return busy || autoMode || suite != null || newList != null || autopilotRunning || seriesWaiting; } }',
    'if (seriesWaiting || autopilotRunning || busy ||',
    'if (seriesTimer != null) { seriesTimer.Stop(); seriesTimer.Dispose(); seriesTimer = null; }',
    'series = null; seriesWaiting = false;',
    'if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); }',
    'ContinueSeries(code, stateSaved && !autopilotStateSaveFailed);',
    'if (autopilotSession == null || autopilotSession.Orphan || autopilotSession.RunId != series.RunId || !stateSaved || code != 4 ||',
    'if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; }',
    'if (!StartAutopilot(next)) { EndSeries(); return; }',
    'seriesTimer = new System.Windows.Forms.Timer { Interval = 30000 };',
    'AutopilotRun.Session next = series.Next(Places.Data, DateTime.UtcNow);',
    'autopilotStateSaveFailed = true;',
    'BeginInvoke(new Action(EndSeries));',
    'bool stateSaved = false; try { state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true; }',
    'bool hadSeries = series != null;',
    'inMemberExit = true; try { ContinueSeries(code, stateSaved && !autopilotStateSaveFailed); } finally { inMemberExit = false; }',
'if (hadSeries && !inMemberExit) { try { BeginInvoke(new Action(RefreshAutopilotPage)); } catch (Exception) { } }',
'if (hadSeries && !autopilotRunning) { try { SetState(autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession) : Lang.T("ap.series.ended")); } catch (Exception) { } }',
'autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession)',
': Lang.T("ap.series.ended")',
'series.Runs >= AutopilotSeries.SERIES_MAX_RUNS) { EndSeries(); return; }',
'protected override void OnFormClosed(FormClosedEventArgs e) { formClosed = true; base.OnFormClosed(e); }',
'base.OnFormClosing(e); if (!e.Cancel) { closingHandled = true; }',
'if (m.Msg == WM_ENDSESSION && m.WParam == IntPtr.Zero) { closingHandled = false; }',
    'if (page == "autopilot" && !IsDisposed && !Disposing && !closingHandled && !formClosed && series == null) { ShowPage("autopilot"); }',
    'autopilotSession.SeriesNext = true;', 'autopilotSession.SeriesNext = false;'
  )) { if (-not $s.Contains($required)) { return $false } }
  $tick = [regex]::Match($region, 'void SeriesTick\(\).*').Value
  if ($tick -notmatch '^void SeriesTick\(\) \{ if \(series == null \|\| !seriesWaiting\) \{ return; \} if \(!AutopilotTokenValid\(series.Ticket\) \|\| AutopilotRun.PendingStop\(Places.Data\).Pending\) \{ EndSeries\(\); return; \}' -or
      $tick -notmatch 'if \(!AutopilotTokenValid\(series.Ticket\) \|\| AutopilotRun.PendingStop\(Places.Data\).Pending\) \{ EndSeries\(\); return; \} seriesWaiting = false; seriesTimer.Stop\(\); if \(!StartAutopilot\(') { return $false }
  $decision = [regex]::Match($region, 'void ContinueSeries\(.*?(?= void SeriesTick)').Value
  if ($decision -notmatch 'AutopilotTokenValid\(series.Ticket\).*AutopilotRun.PendingStop\(Places.Data\).Pending.*series.Account\(autopilotSession\)') { return $false }
  return $true
}
if (-not (Test-SeriesPins $form)) { throw 'S6b series site pins missing' }
$seriesFlat = [regex]::Replace([regex]::Replace($form, '//[^\r\n]*', ''), '\s+', ' ')
foreach ($text in @(
  'autopilotStartToken = new object(); EndSeries(); newList = null; StopWatching();',
  'RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false;',
  'public void RequestAutopilotStop(AutopilotRun.StopAction action = AutopilotRun.StopAction.Request) { autopilotStartToken = new object(); EndSeries();',
  'internal void CancelSeries() { autopilotStartToken = new object(); EndSeries(); }',
  'seriesTimer.Stop(); seriesTimer.Dispose(); seriesTimer = null;',
  'series = null; seriesWaiting = false;',
  'if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); }',
  ' || seriesWaiting; } }', 'seriesWaiting || ',
  'ContinueSeries(code, stateSaved && !autopilotStateSaveFailed);',
  'autopilotSession.Orphan || ', 'autopilotSession.RunId != series.RunId || ', '!stateSaved || ', 'code != 4 ||',
  'if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; }',
  'seriesWaiting = false; seriesTimer.Stop();',
  'if (!StartAutopilot(next)) { EndSeries(); return; }',
  'AutopilotRun.Session next = series.Next(Places.Data, DateTime.UtcNow);',
  'autopilotStateSaveFailed = true;', 'BeginInvoke(new Action(EndSeries));',
  'bool stateSaved = false; try { state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true; }',
  'bool hadSeries = series != null;',
  'inMemberExit = true; try { ContinueSeries(code, stateSaved && !autopilotStateSaveFailed); } finally { inMemberExit = false; }',
'if (hadSeries && !inMemberExit) { try { BeginInvoke(new Action(RefreshAutopilotPage)); } catch (Exception) { } }',
'if (hadSeries && !autopilotRunning) { try { SetState(autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession) : Lang.T("ap.series.ended")); } catch (Exception) { } }',
'autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession)',
': Lang.T("ap.series.ended")',
'series.Runs >= AutopilotSeries.SERIES_MAX_RUNS) { EndSeries(); return; }',
'protected override void OnFormClosed(FormClosedEventArgs e) { formClosed = true; base.OnFormClosed(e); }',
'base.OnFormClosing(e); if (!e.Cancel) { closingHandled = true; }',
'if (m.Msg == WM_ENDSESSION && m.WParam == IntPtr.Zero) { closingHandled = false; }',
  'if (page == "autopilot" && !IsDisposed && !Disposing && !closingHandled && !formClosed && series == null) { ShowPage("autopilot"); }',
  'autopilotSession.SeriesNext = true;', 'autopilotSession.SeriesNext = false;'
)) {
  $replacement = if ($text.Contains('EndSeries();')) { $text.Replace('EndSeries();', '') } else { '' }
  $mutant = $seriesFlat.Replace($text, $replacement)
  if ($mutant -eq $seriesFlat) { throw "S6b mutation did not hit: $text" }
  if (Test-SeriesPins $mutant) { throw "S6b mutation survived: $text" }
}
foreach ($row in @(
  @('void SeriesTick() { if (series == null || !seriesWaiting) { return; } if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; }', 'void SeriesTick() { if (series == null || !seriesWaiting) { return; }'),
  @('if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; } seriesWaiting = false;', 'seriesWaiting = false;'),
  @('bool stateSaved = false; try {', 'bool stateSaved = true; try {'),
  @('LauncherState.Save(state); stateSaved = true; }', 'stateSaved = true; LauncherState.Save(state); }'),
  @('state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true;', 'stateSaved = true; state.Remove("autopilot_run"); LauncherState.Save(state);')
)) {
  $mutant = $seriesFlat.Replace($row[0], $row[1])
  if ($mutant -eq $seriesFlat -or (Test-SeriesPins $mutant)) { throw 'S6b individual tick-guard deletion survived or missed' }
}
# Stop and the close handler each rotate the start token before EndSeries(): deleting the token statement at either site is caught.
foreach ($row in @(
  @('autopilotStartToken = new object(); EndSeries(); newList = null; StopWatching();', 'EndSeries(); newList = null; StopWatching();'),
  @('RequestAutopilotStop(); return; } autopilotStartToken = new object(); EndSeries(); newList = null; autoMode = false;', 'RequestAutopilotStop(); return; } EndSeries(); newList = null; autoMode = false;')
)) {
  $mutant = $seriesFlat.Replace($row[0], $row[1])
  if ($mutant -eq $seriesFlat -or (Test-SeriesPins $mutant)) { throw 'S6b Stop/close token deletion survived or missed' }
}
foreach ($forbidden in @('KillRunning', 'ClearStop', 'RequestStop(', 'ReadAutopilotStatus', 'retryTimer', 'RunCycleAgain', 'AfterCycle', 'Settings.Load')) {
  foreach ($anchor in @(
    @('bool? guarded = null;', ($forbidden + '; bool? guarded = null;')),
    @('series = null; seriesWaiting = false; seriesQuietSince = null;', ('series = null; seriesWaiting = false; seriesQuietSince = null; ' + $forbidden + ';')))) {
    $mutant = $seriesFlat.Replace($anchor[0], $anchor[1])
    if ($mutant -eq $seriesFlat) { throw "S6b forbidden-region anchor missed: $($anchor[0])" }
    # No required literal sees the token, so the region check is the only condition that can reject it.
    if (-not (Test-SeriesLiterals $mutant)) { throw "S6b forbidden-region mutant also breaks a required literal: $forbidden" }
    if (Test-SeriesPins $mutant) { throw "S6b forbidden-region mutation survived: $forbidden at $($anchor[0])" }
  }
}
foreach ($text in @('stop.Enabled = host.AutopilotRunning || host.SeriesWaiting;',
    'cancel.Enabled = host.HasAutopilotSeries;', 'host.CancelSeries();', 'host.AutopilotSeriesText',
    'Lang.F(s.SeriesNext ? "ap.source.series" : "ap.source"')) {
  if (-not $pageSource.Contains($text)) { throw "S6b page pin missing: $text" }
}
'PASS S6b series rotation, wait/start, accounting, exclusion and page pins with deletion mutations'
# S5a-5 amends the S6b page pins, which required Spend.Zero and BeginSeries unconditionally: a series budget and BeginSeries belong to the toggle-off branch only,
# and the observed single run gets neither. Each pin below has in-memory deletion mutants that must fail it.
function Get-Flat([string]$source) { [regex]::Replace([regex]::Replace($source, '//[^\r\n]*', ''), '\s+', ' ') }
function Test-ObservedPagePins([string]$source) {
  $f = Get-Flat $source
  foreach ($required in @(
    'AutopilotRun.Session s = observedRun ? AutopilotRun.NewObservedSession(Places.Data, target, downloads.Text, DateTime.UtcNow) : AutopilotRun.NewSession(Places.Data, target, downloads.Text, DateTime.UtcNow); if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }',
    'void Dispatch(object token, AutopilotRun.Session s) { bool started = host.StartAutopilot(s); EndStart(started); if (started) { if (!s.ObservedLaunch) { host.BeginSeries(token, s); } host.ShowPage("autopilot"); } }',
    'if (!s.ObservedLaunch) { Dispatch(token, s); return; }',
    'CheckDedicated(s.Target, delegate(bool? ok) { if (!host.AutopilotTokenValid(token) || host.NewRunsBlocked || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s) || AutopilotRun.ObservedGuard(result, ok, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries) != null || !SavedRootIs(s.Target)) { EndStart(false); return; } Dispatch(token, s); });',
    'if (s.ObservedLaunch) { starting = true; startingSession = s; ApplyObservedView(); } Refresh(delegate(int exit, Dictionary<string, object> result) {',
    '|| host.AutopilotOccupied || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { EndStart(false); return; }',
    'catch (Exception ex) { EndStart(false); inputError.Text',
    'static bool SavedRootIs(string target) { try { string saved = Settings.Load().AutopilotMo2Root; return !string.IsNullOrEmpty(saved) && Settings.Relation(saved, target) == 1; } catch (Exception) { return false; } }',
    'void EndStart(bool dispatched) { if (!starting) { return; } starting = false; startingSession = null; if (!dispatched) { host.Log(Lang.T("ap.observed.notstarted")); } if (Visible) { ApplyObservedView(); UpdateLive(); } }',
    'bool view = running ? session.ObservedLaunch : starting ? startingSession.ObservedLaunch : observed.Checked;',
    '(starting ? startingSession.Target : view ? dedicatedRoot : Settings.Load().Mo2Root)',
    'if (exit == AutopilotRun.StatusBusy && continuation != null) { continuation(exit, policyStatus); }',
    'CheckDedicated(dedicatedRoot, null);',
    'string guard = ObservedGuardNow(); if (observed.Checked && guard != null && !starting) { observed.Checked = false; } observed.Enabled = guard == null;',
    'if (!Visible || host.AutopilotRunning || checking) { if (continuation != null) { EndStart(false); } return; } if (continuation == null && (starting || host.AutopilotOccupied)) { if (!starting) { status.Text = Lang.T("ap.status.busy"); } return; } int ticket = ++generation;',
    'host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) { if (!Visible || ticket != generation) { EndStart(false); return; }',
    'host.ReadDedicatedCheck(root, false, delegate(int exit, byte[] bytes) { if (!Visible || ticket != generation) { EndStart(false); return; }',
    'refresh.Enabled = !checking && !host.AutopilotOccupied && !starting;',
    'start.Enabled = !checking && !host.AutopilotOccupied && !starting && !pending.Pending &&',
    'if (host.NewRunsBlocked) { return; } if (starting) { return; } object token = host.AutopilotStartToken();',
    'restoreResult.Text = LaunchRecovery.WithBlock(host.RestoreResultText, host.NewRunsBlockKey);',
    'observed.Enabled = guard == null; if (checking || starting) { observed.Enabled = false; }',
    'checking = true; policyStatus = null; start.Enabled = false; observed.Enabled = false;',
    'try { dedicatedRoot = Settings.Load().AutopilotMo2Root; } catch (Exception) { }',
    'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }',
    'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }',
    'void FailStart(Exception ex) { host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message); if (Visible) { inputError.Text = Lang.T("ap.start.failed") + "\n" + ex.Message; host.ShowLog(); } EndStart(false); }',
    '&& !host.NewRunsBlocked && (!observed.Checked || guard == null);',
    'string ObservedGuardNow() { return AutopilotRun.ObservedGuard(policyStatus, dedicatedOk, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries); }',
    'if (host.NewRunsBlocked) { return; }',
    'restoreGuidance.Visible = LaunchRecovery.GuidanceVisible(kind);',
    'restore.Visible = LaunchRecovery.ButtonVisible(kind, host.AutopilotOccupied);',
    'restore.Click += delegate { if (Visible) { host.RestoreInstance(); } };',
    'AutopilotRun.Alarm(s) ? Theme.Bad : Theme.Text')) { if (-not $f.Contains($required)) { return $false } }
  return ([regex]::Matches($f, 'host\.BeginSeries\(').Count -eq 1 -and [regex]::Matches($f, 's\.SeriesSpent = AutopilotRun\.Spend\.Zero;').Count -eq 1)
}
if (-not (Test-ObservedPagePins $pageSource)) { throw 'S5a-5 observed page pins missing (series budget, BeginSeries, enable guards, token re-check)' }
$pageFlat = Get-Flat $pageSource
foreach ($row in @(
  @('series budget on the observed branch', 'if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }', 's.SeriesSpent = AutopilotRun.Spend.Zero;'),
  @('series budget deleted', 'if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }', ''),
  @('BeginSeries guard', 'if (!s.ObservedLaunch) { host.BeginSeries(token, s); }', 'host.BeginSeries(token, s);'),
  @('observed session factory', 'observedRun ? AutopilotRun.NewObservedSession(Places.Data, target, downloads.Text, DateTime.UtcNow) : ', ''),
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
  @('the Start button stays enabled during a start', 'start.Enabled = !checking && !host.AutopilotOccupied && !starting && ', 'start.Enabled = !checking && !host.AutopilotOccupied && '),
  @('Start accepts a second click during a start', 'if (starting) { return; } object token', 'object token'),
  @('the restore result drops the active block', 'LaunchRecovery.WithBlock(host.RestoreResultText, host.NewRunsBlockKey)', 'host.RestoreResultText ?? ""'),
  @('the checkbox stays enabled while a status is read', 'if (checking || starting) { observed.Enabled = false; }', ''),
  @('the checkbox is frozen for an observed start only', 'if (checking || starting) { observed.Enabled = false; }', 'if (starting) { observed.Enabled = false; }'),
  @('a series start leaves the checkbox enabled', 'start.Enabled = false; observed.Enabled = false;', 'start.Enabled = false;'),
  @('an unreadable settings file throws in the status callback', 'try { dedicatedRoot = Settings.Load().AutopilotMo2Root; } catch (Exception) { }', 'dedicatedRoot = Settings.Load().AutopilotMo2Root;'),
  @('the status callback exception keeps the start', 'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { checking = false; if (!starting) { throw; } }'),
  @('the status callback hides an exception outside a start', 'catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { checking = false; FailStart(ex); }'),
  @('the dedicated check exception keeps the start', 'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { if (!starting) { throw; } }'),
  @('the dedicated check hides an exception outside a start', 'catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }', 'catch (Exception ex) { FailStart(ex); }'),
  @('a failed start is not ended', 'host.ShowLog(); } EndStart(false); }', 'host.ShowLog(); } }'),
  @('a failed start says nothing', 'host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message); if (Visible)', 'if (Visible)'),
  @('checkbox guard', 'if (observed.Checked && guard != null && !starting) { observed.Checked = false; }', ''),
  @('untick frozen while starting', 'guard != null && !starting) { observed.Checked = false; }', 'guard != null) { observed.Checked = false; }'),
  @('checkbox enable', 'observed.Enabled = guard == null;', ''),
  @('start enable guard', '&& !host.NewRunsBlocked && (!observed.Checked || guard == null);', ';'),
  @('start block after a formal recovery', 'if (host.NewRunsBlocked) { return; }', ''),
  @('guidance beside the button', 'restoreGuidance.Visible = LaunchRecovery.GuidanceVisible(kind);', 'restoreGuidance.Visible = false;'),
  @('Restore button visibility', 'restore.Visible = LaunchRecovery.ButtonVisible(kind, host.AutopilotOccupied);', 'restore.Visible = true;'),
  @('Restore click', 'restore.Click += delegate { if (Visible) { host.RestoreInstance(); } };', ''),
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
  if (-not $restore.Contains('MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; }') -or
      -not $restore.Contains('RunModopsTapped(LaunchRecovery.Arguments(marker.RunDir, outDir), taps,') -or
      -not $restore.Contains('if (LaunchRecovery.BlocksNewRuns(result)) { NewRunsBlocked = true; } NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, LaunchRecovery.BlockKey(result));') -or
      -not $restore.Contains('if (LaunchRecovery.NeedsAlarm(result)) { ShowLog(); MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }') -or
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
  @('restore YesNo', 'MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; } List<string> outLines', 'MessageBoxDefaultButton.Button2) != DialogResult.Yes) { } List<string> outLines'),
  @('restore command', 'RunModopsTapped(LaunchRecovery.Arguments(marker.RunDir, outDir), taps,', 'RunModopsTapped(LaunchRecovery.Arguments(marker.RunDir, outDir) + " --runtime", taps,'),
  @('the active block of the window is lost', 'NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, LaunchRecovery.BlockKey(result));', ''),
  @('the active block is the last result only', 'NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, LaunchRecovery.BlockKey(result));', 'NewRunsBlockKey = LaunchRecovery.BlockKey(result);'),
  @('a blocked restore blocks new runs', 'if (LaunchRecovery.BlocksNewRuns(result)) { NewRunsBlocked = true; }', ''),
  @('only a formal restore blocks new runs', 'if (LaunchRecovery.BlocksNewRuns(result)) { NewRunsBlocked = true; }', 'if (result.FormalBlock) { NewRunsBlocked = true; }'),
  @('a restore alarm', 'if (LaunchRecovery.NeedsAlarm(result)) { ShowLog(); MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }', ''))) {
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
if ($PinsOnly) { 'PASS source pins only (compile and runtime tests skipped)'; return }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc" }
$out = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
        'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
$cscArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.CoreTests', "/out:$out") + ($refs | ForEach-Object { "/reference:$_" }) +
           @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'AutopilotRun.cs'), (Join-Path $PSScriptRoot 'ObservedLaunch.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'),
              (Join-Path $PSScriptRoot 'tests\CoreTests.cs'), (Join-Path $PSScriptRoot 'tests\ObservedTests.cs'))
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
                 ($refs | ForEach-Object { "/reference:$_" }) + @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'AutopilotRun.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'), (Join-Path $PSScriptRoot 'tests\NewModlistChecks.cs'))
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
  # S1b PLAN-R3: pin both complete click handlers, and count all production call sites (not tests/).
  $autonomy = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'AutonomyPage.cs')).Replace("`r`n", "`n")
  $saveHandler = @'
            saveButton.Click += delegate {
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
                if (!rooted) { return; }
                try {
                    AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Withdraw());
                    Refresh();
                } catch (Exception ex) { Refuse(Lang.T("autonomy.write_failed") + ex.Message); }
            };
'@
  $calls = 0
  foreach ($source in (Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File)) {
    $calls += [regex]::Matches([IO.File]::ReadAllText($source.FullName), 'AutonomyConsent\.Save\s*\(').Count
  }
  if ($calls -ne 2 -or -not $autonomy.Contains($saveHandler.Replace("`r`n", "`n")) -or
      -not $autonomy.Contains($withdrawHandler.Replace("`r`n", "`n")) -or
      -not $form.Contains('static readonly string[] Pages = { "home", "advisor", "newlist", "tools", "models", "autonomy", "autopilot", "qa", "settings" };') -or
      -not $form.Contains('case "autonomy": new AutonomyPage(this).Render(pageFlow, w); break;')) {
    throw 'autonomy consent must have exactly two production Save calls, both inside the pinned click handlers, and its navigation entry'
  }
  'PASS autonomy consent writes only inside the two user click handlers'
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
