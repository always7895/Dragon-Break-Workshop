@echo off
setlocal
rem Expected success marker: MODOPS_V450_RC12_DEV3_RC11_1_EVENT62_ACCEPTANCE_SEAL_REVIEW=PASS_READY_FOR_EXACT_SOURCE_SEAL_REVIEW
set "ROOT=%~dp0."
if "%~1"=="" (
  echo Usage: %~nx0 ^<Event62-Evidence.zip^> [Artifact-Directory] 1>&2
  exit /b 64
)
set "OUT=%~2"
if "%OUT%"=="" (
  "%ROOT%\ModOpsSupervisor.exe" v450-rc11.1-event62-acceptance-seal-review --package-root "%ROOT%" --evidence "%~f1"
) else (
  "%ROOT%\ModOpsSupervisor.exe" v450-rc11.1-event62-acceptance-seal-review --package-root "%ROOT%" --evidence "%~f1" --out "%OUT%"
)
set "RC=%ERRORLEVEL%"
exit /b %RC%
