@echo off
setlocal
rem RC8 official Windows target gate. Writes only the package-local harmless candidate and exact formal modlist bytes, then mandatory rollback.
rem Expected success marker: MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY=PASS
"%~dp0ModOpsSupervisor.exe" v450-formal-profile-activation-canary --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
