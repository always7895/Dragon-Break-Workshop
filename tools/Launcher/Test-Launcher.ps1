# Builds the launcher's non-UI code with tests\CoreTests.cs into a console program and runs it (synthetic folders only).
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc" }
$out = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
        'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
$cscArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.CoreTests', "/out:$out") + ($refs | ForEach-Object { "/reference:$_" }) +
           @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'), (Join-Path $PSScriptRoot 'tests\CoreTests.cs'))
try {
  & $csc @cscArgs
  if ($LASTEXITCODE -ne 0) { throw "csc failed with exit $LASTEXITCODE" }
  & $out
  if ($LASTEXITCODE -ne 0) { throw "launcher core tests failed (exit $LASTEXITCODE)" }
  # Normal-path state-machine checks use a fresh synthetic evidence root; no MO2/game files are touched.
  $newListOut = Join-Path ([IO.Path]::GetTempPath()) ('modops-new-list-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
  $newListArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.NewModlistChecks', "/out:$newListOut") +
                 ($refs | ForEach-Object { "/reference:$_" }) + @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'NewModlist.cs'), (Join-Path $PSScriptRoot 'tests\NewModlistChecks.cs'))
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
      -not $form.Contains('static readonly string[] Pages = { "home", "advisor", "newlist", "tools", "models", "autonomy", "qa", "settings" };') -or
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
