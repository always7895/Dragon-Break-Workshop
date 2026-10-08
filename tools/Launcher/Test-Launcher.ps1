# Builds the launcher's non-UI code with tests\CoreTests.cs into a console program and runs it (synthetic folders only).
$ErrorActionPreference = 'Stop'
# S6a lifecycle pins run before compilation so a missing integration cannot pass vacuously.
$form = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'MainForm.cs'))
$core = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Core.cs'))
# R3 A1/A12: identity bookkeeping must not escape into worker cleanup.
if ($form -notmatch '(?s)if \(isAutopilot\)\s*\{\s*try\s*\{\s*DateTime created = p\.CreationTimeUtc;.*?catch \(Exception ex\) \{ if \(reservation != null\) \{ state\["autopilot_run"\] = reservation; \} LogAutopilotIdentityFailure\(ex\); \}.*?catch \(Exception ex\) \{ LogAutopilotIdentityFailure\(ex\); \}\s*\}' -or
    $form -notmatch 'if \(!\(keepAfterSuccess && code == 0\) && \(!isAutopilot \|\| !started \|\| childExited\)\)\s*\{\s*cleanupObserved = true;\s*cleanupProven = job.Terminate\(15000\);' -or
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
        $start -notmatch 'RunOwnedModops|RunOwnedProcess|killOnClose')
    }
    'alarm' { return ($after -match '^void AfterAutopilot\(int code\)\s*\{\s*autopilotRunning = false;' -and
      $after.Contains('bool alarm = AutopilotRun.Alarm(result, code);') -and
      $after.Contains('if ((code != 0 && code != 3 && code != 4) || alarm) { repeatTimer.Stop(); }')) }
    'modal' { return $after.Contains('if (alarm) { MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }') }
    'token' { return ($source -match 'void StopAll\(\)\s*\{\s*if \(autopilotRunning\) \{ RequestAutopilotStop\(\); return; \}\s*autopilotStartToken = new object\(\);') }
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
foreach ($name in @('start', 'alarm', 'modal', 'token', 'close', 'poll')) {
  if (-not (Test-AutopilotPin $form $name)) { throw "R3 safeguard missing: $name" }
  if ($name -eq 'token') {
    $mutant = $flat.Replace('return; } autopilotStartToken = new object(); RevokeObserve', 'return; } RevokeObserve')
  } else { $mutant = $flat.Replace($mutations[$name], '') }
  if ($mutant -eq $flat) { throw "R3 mutation did not change its site: $name" }
  if (Test-AutopilotPin $mutant $name) { $weak += $name }
}
if ($weak.Count) { throw ('R3 mutation survived: ' + ($weak -join ', ')) }
'PASS R3 six in-memory safeguard deletion mutations'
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
    'autopilotStartToken = new object(); EndSeries(); RevokeObserve',
    'RevokeObserve(NewListText("已按下停止", "Stop was pressed")); EndSeries();',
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
  'autopilotStartToken = new object(); EndSeries(); RevokeObserve',
  'RevokeObserve(NewListText("已按下停止", "Stop was pressed")); EndSeries();',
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
    's.SeriesSpent = AutopilotRun.Spend.Zero;', 'host.BeginSeries(token, s);',
    'Lang.F(s.SeriesNext ? "ap.source.series" : "ap.source"')) {
  if (-not $pageSource.Contains($text)) { throw "S6b page pin missing: $text" }
}
'PASS S6b series rotation, wait/start, accounting, exclusion and page pins with deletion mutations'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc" }
$out = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
        'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
$cscArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.CoreTests', "/out:$out") + ($refs | ForEach-Object { "/reference:$_" }) +
           @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'AutopilotRun.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'), (Join-Path $PSScriptRoot 'tests\CoreTests.cs'))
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
