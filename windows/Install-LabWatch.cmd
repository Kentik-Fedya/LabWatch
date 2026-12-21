@echo off
setlocal
cd /d "%~dp0"
echo LabWatch - authorized IT administrator installation
powershell.exe -NoProfile -File "%~dp0Install-LabWatch.ps1"
if errorlevel 1 echo Installation stopped. Check the message above.
pause
