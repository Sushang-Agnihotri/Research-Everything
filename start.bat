@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call install.bat || exit /b 1
if not exist frontend\dist\index.html call install.bat || exit /b 1
.venv\Scripts\python.exe scripts\launcher.py %*
if errorlevel 1 pause
