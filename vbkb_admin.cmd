@echo off
rem Administration page of the channels: a double-click opens it in the browser.
rem Only reachable on this computer; it closes with the button on the page, when this window
rem is closed or after some minutes without use. Arguments pass on (e.g. --no-browser).
setlocal
call "%~dp0vbkb.cmd" admin %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
