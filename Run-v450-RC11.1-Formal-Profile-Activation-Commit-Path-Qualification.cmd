@echo off
setlocal
rem Expected success marker: MODOPS_V450_RC11_1_FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION=PASS
set "ROOT=%~dp0."
"%ROOT%\ModOpsSupervisor.exe" v450-formal-profile-activation-commit-path-qualify --package-root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
