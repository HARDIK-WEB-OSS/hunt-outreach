@echo off
rem One-command start on Windows: creates .venv, installs everything, starts Hunt at http://127.0.0.1:8000
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^)
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv || goto :fail
)
set PY=.venv\Scripts\python.exe

echo Installing Python packages...
%PY% -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :fail

echo Installing the Playwright browser for Auto-fill apply...
%PY% -m playwright install chromium
if errorlevel 1 echo WARNING: Playwright browser install failed. Everything works except Auto-fill apply.

%PY% scripts\ensure_env.py || goto :fail

if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo The UI is not built and Node.js is not installed. Install Node 20+ from https://nodejs.org and run again.
    goto :fail
  )
  echo Building the UI...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & goto :fail)
  call npm run build || (popd & goto :fail)
  popd
)

echo.
echo Starting Hunt. Keep this window open; close it to stop.
%PY% server.py
exit /b %errorlevel%

:fail
echo.
echo Setup failed. See the message above.
pause
exit /b 1
