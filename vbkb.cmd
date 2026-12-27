@echo off
rem Einstieg der Wissensdatenbank: vbkb <befehl> [argumente]
rem Startet das Basis-Python, auf dem die venv beruht (Schluessel "home" in .venv\pyvenv.cfg),
rem nicht die Kopie .venv\Scripts\python.exe: Das Basis-Python ist signiert, die Kopie sperrt
rem die Anwendungssteuerung (Smart App Control). Suchpfad: Code-Ordner und
rem .venv\Lib\site-packages; der aktuelle Ordner kommt nicht darauf (python -P) und bleibt
rem Bezug fuer relative Pfade. Rueckgabewert geht durch. Installiert wird mit "uv sync".
rem Es gibt keine .pth-Datei in site-packages, auf die eine Bibliothek angewiesen waere.
setlocal
set "CODE=%~dp0."
set "BASIS="
rem uv schreibt pyvenv.cfg und seine Ausgabe in UTF-8, cmd liest in der Codepage der Konsole:
rem ein Profil wie "Juergen" mit Umlaut wuerde verstuemmelt. Zum Lesen auf 65001, danach zurueck.
set "ALT="
for /f "tokens=2 delims=:." %%c in ('chcp') do set /a "ALT=%%c" 2>nul
if defined ALT chcp 65001 >nul
if exist "%CODE%\.venv\pyvenv.cfg" (
    for /f "usebackq tokens=1,* delims== " %%a in ("%CODE%\.venv\pyvenv.cfg") do (
        if /i "%%a"=="home" set "BASIS=%%b"
    )
)
if defined BASIS goto :start
rem Ohne venv (z. B. Kopie des Code-Ordners): ein Python, das uv findet.
for /f "usebackq delims=" %%i in (`uv python find --no-project 3.14`) do set "BASIS=%%~dpi."
:start
if defined ALT chcp %ALT% >nul
if not defined BASIS (
    echo vbkb: kein Python gefunden. Zuerst "uv sync" ausfuehren. 1>&2
    exit /b 3
)
set "PYTHONPATH=%CODE%;%CODE%\.venv\Lib\site-packages"
"%BASIS%\python.exe" -P -X utf8 -m vbkb.cli %*
exit /b %ERRORLEVEL%
