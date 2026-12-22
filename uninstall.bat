@echo off
cd /d "%~dp0"
call stop.bat
echo This removes the installed packages and built interface from this folder.
set /p OK=Continue? (y/N) 
if /i not "%OK%"=="y" exit /b 0
if exist .venv rmdir /s /q .venv
if exist frontend\node_modules rmdir /s /q frontend\node_modules
if exist frontend\dist rmdir /s /q frontend\dist
echo.
echo Your research, documents and saved keys are in the data folder.
set /p DEL=Type DELETE to permanently remove them too: 
if "%DEL%"=="DELETE" if exist data rmdir /s /q data
echo Done. You can now delete this folder.
pause
