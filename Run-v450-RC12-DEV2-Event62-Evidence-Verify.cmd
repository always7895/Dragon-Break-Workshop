@echo off
setlocal
rem Expected success marker: MODOPS_V450_RC12_DEV2_RC11_1_EVENT62_ACCEPTANCE_EVIDENCE_VERIFY=PASS_VERIFIED_NOT_SEALED
set "ROOT=%~dp0."
if "%~1"=="" (
  echo Usage: %~nx0 ^<Event62-Evidence.zip^> 1>&2
  set "RC=64"
  exit /b %RC%
)
"%ROOT%\ModOpsSupervisor.exe" v450-rc11.1-event62-acceptance-evidence-verify --package-root "%ROOT%" --evidence "%~1"
set "RC=%ERRORLEVEL%"
exit /b %RC%
