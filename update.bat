@echo off
cd /d "%~dp0"
call stop.bat
git remote get-url origin >nul 2>&1
if errorlevel 1 (
  echo No Git remote configured. Replace the program files yourself, keeping the data folder.
) else (
  git pull --ff-only || (echo Update failed: local changes or no network. & pause & exit /b 1)
)
call install.bat
