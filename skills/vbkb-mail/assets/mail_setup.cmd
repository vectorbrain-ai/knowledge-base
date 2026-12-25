@echo off
rem A double-click sets up the mail assistant for Thunderbird, or renews it.
rem Switches pass on, e.g. -Remove.
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile ^
    -ExecutionPolicy Bypass -File "%~dp0mail_setup.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
