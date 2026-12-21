@echo off
setlocal
cd /d "%~dp0"
echo LabWatch - lightweight local self-test (no install / no cloud)
where py.exe >nul 2>nul
if errorlevel 1 (
  echo Python launcher not found. Install Python 3.11+ from python.org first, or run selftest.py with your existing Python.
  pause
  exit /b 1
)
py -3 -B "%~dp0selftest.py"
set "result=%errorlevel%"
echo.
pause
exit /b %result%
