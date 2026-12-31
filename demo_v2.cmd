@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PACT_MODE=evm"
set "PACT_DSN="
set "PACT_HOME=%~dp0runtime\session-%RANDOM%-%RANDOM%"
if exist "%PACT_HOME%" goto stop
echo New local EVM run. Close previous server first.
echo %PACT_HOME%
call start.cmd
exit /b
:stop
echo Session directory already exists. Please retry.
pause
