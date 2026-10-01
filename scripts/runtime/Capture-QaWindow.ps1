#Requires -Version 5.1
param(
  [Parameter(Mandatory = $true)][int]$TargetPid,
  [Parameter(Mandatory = $true)][long]$CreationFiletime,
  [Parameter(Mandatory = $true)][string]$WindowHex,
  [Parameter(Mandatory = $true)][string]$OutputPath
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
$process = Get-Process -Id $TargetPid -ErrorAction Stop
$window = [IntPtr]::new([Convert]::ToInt64($WindowHex, 16))
if ($process.StartTime.ToUniversalTime().ToFileTimeUtc() -ne $CreationFiletime -or
    [IntPtr]$process.MainWindowHandle -ne $window) { throw 'TARGET_UNAVAILABLE: capture worker target identity changed' }
try {
  Save-QaScreen $OutputPath $process $window | Out-Null
  if ($process.StartTime.ToUniversalTime().ToFileTimeUtc() -ne $CreationFiletime -or
      [IntPtr]$process.MainWindowHandle -ne $window) { throw 'TARGET_LOST: capture worker target identity changed after capture' }
  exit 0
} catch {
  [IO.File]::WriteAllText(($OutputPath + '.error'), $_.Exception.Message, (New-Object Text.UTF8Encoding $false))
  exit 1
}
