# Builds the launcher's non-UI code with tests\CoreTests.cs into a console program and runs it (synthetic folders only).
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc" }
$out = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-tests-' + [guid]::NewGuid().ToString('N') + '.exe')
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
        'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
$cscArgs = @('/nologo', '/target:exe', '/codepage:65001', '/main:SkyrimModOps.CoreTests', "/out:$out") + ($refs | ForEach-Object { "/reference:$_" }) +
           @((Join-Path $PSScriptRoot 'Core.cs'), (Join-Path $PSScriptRoot 'tests\CoreTests.cs'))
try {
  & $csc @cscArgs
  if ($LASTEXITCODE -ne 0) { throw "csc failed with exit $LASTEXITCODE" }
  & $out
  if ($LASTEXITCODE -ne 0) { throw "launcher core tests failed (exit $LASTEXITCODE)" }
} finally {
  Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
}
