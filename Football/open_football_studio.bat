@echo off
setlocal
cd /d "%~dp0"
set "PORT=5000"
set "STUDIO_URL=http://127.0.0.1:5000/"

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found on PATH. Install Python 3.11 or newer, then try again.
    pause
    exit /b 1
)

python -c "import flask, requests" >nul 2>nul
if errorlevel 1 (
    echo The app dependencies are not installed.
    echo Open this folder in a terminal and run: python -m pip install -e .
    pause
    exit /b 1
)

call :probe
if not errorlevel 1 goto open_browser

start "Football Match Intelligence Studio" /min python app.py
for /L %%I in (1,1,15) do (
    timeout /t 1 /nobreak >nul
    call :probe
    if not errorlevel 1 goto open_browser
)

echo The local web server did not become ready.
echo Check config.json, the automation.log file, and whether port 5000 is available.
pause
exit /b 1

:open_browser
start "" "%STUDIO_URL%"
exit /b 0

:probe
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; try { $health=Invoke-RestMethod -Uri 'http://127.0.0.1:5000/api/health' -TimeoutSec 1; if ($health.status -eq 'ok' -and $health.source -eq 'ESPN') { exit 0 } } catch {}; exit 1" >nul 2>nul
exit /b %errorlevel%
