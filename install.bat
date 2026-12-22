@echo off
setlocal
cd /d "%~dp0"
echo Installing Research Everything...

set "PY="
py -3 -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.11 or newer is required. Install it with:  winget install Python.Python.3.12
  echo Then open this file again.
  goto :fail
)
where npm >nul 2>&1
if errorlevel 1 (
  echo Node.js 20 or newer is required to build the interface. Install it with:  winget install OpenJS.NodeJS.LTS
  echo Then open this file again.
  goto :fail
)

if not exist .venv\Scripts\python.exe (
  echo Creating Python environment...
  %PY% -m venv .venv || goto :fail
)
if not exist .venv\Scripts\pip.exe .venv\Scripts\python.exe -m ensurepip >nul || goto :fail
echo Installing Python packages...
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r backend\requirements.txt || goto :fail

echo Building the interface...
pushd frontend
call npm ci --no-audit --no-fund || (popd & goto :fail)
call npm run build || (popd & goto :fail)
popd

if not exist .env copy .env.example .env >nul
if not exist data mkdir data
echo.
echo Installed. Run start.bat to open the app. AI and search providers are set up on the Settings page.
if not "%~1"=="--quiet" pause
exit /b 0

:fail
echo.
echo Installation failed. Read the message above, fix it, and run install.bat again.
if not "%~1"=="--quiet" pause
exit /b 1
