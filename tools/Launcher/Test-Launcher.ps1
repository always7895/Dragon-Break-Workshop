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
} finally {
  Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
}
