@echo off
setlocal
if "%~1"=="" (
  echo Usage: %~nx0 ^<RC11.1-Package-Root^> [Output-Directory]
  exit /b 2
)
set "PKG=%~f1"
set "OUT=%~2"
set "ROOT=%~dp0."
if "%OUT%"=="" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\New-v450-RC11.1-Event62-Windows-Evidence.ps1" -PackageRoot "%PKG%"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\New-v450-RC11.1-Event62-Windows-Evidence.ps1" -PackageRoot "%PKG%" -OutputDirectory "%OUT%"
)
set "RC=%ERRORLEVEL%"
exit /b %RC%
