@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%ROOT%\ModOpsSupervisor.exe" package-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
"%ROOT%\ModOpsSupervisor.exe" self-test --root "%ROOT%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
"%ROOT%\ModOpsSupervisor.exe" v431-final-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
echo V440_RC1_PREFLIGHT=PASS
echo TRANSACTION_NOT_AUTORUN=true
echo REAL_MO2_WRITE_ATTEMPTED=false
echo PERMANENT_MOD_INSTALL_ATTEMPTED=false
exit /b 0
