@echo off
REM Start JobPilot on Windows. First run sets up .venv, Playwright Chromium and the dashboard build.
setlocal
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
  set "PYEXE="
  py -3 --version >nul 2>&1 && set "PYEXE=py -3"
  if not defined PYEXE ( python -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>&1 && set "PYEXE=python" )
  if not defined PYEXE (
    echo.
    echo ERROR: Python 3.11 or newer was not found.
    echo The "python" command on this PC is only the Microsoft Store shortcut.
    echo Install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
    echo then run run.bat again.
    echo.
    pause
    exit /b 1
  )
  call :makevenv || ( pause & exit /b 1 )
)
call .venv\Scripts\activate.bat

if not exist .venv\.deps-installed (
  echo ==^> Installing Python dependencies
  pip install -q -r requirements.txt || exit /b 1
  echo ==^> Installing Playwright Chromium
  python -m playwright install chromium || exit /b 1
  echo ok> .venv\.deps-installed
)

if not exist .env copy .env.example .env >nul

if not exist frontend\dist (
  echo ==^> Building dashboard
  pushd frontend
  if not exist node_modules call npm install --no-fund --no-audit || exit /b 1
  call npm run build || exit /b 1
  popd
)

set HOST=127.0.0.1
set PORT=8000
for /f "tokens=1,2 delims==" %%a in ('findstr /b "JOBPILOT_HOST= JOBPILOT_PORT=" .env') do (
  if "%%a"=="JOBPILOT_HOST" set HOST=%%b
  if "%%a"=="JOBPILOT_PORT" set PORT=%%b
)
echo ==^> JobPilot running at http://%HOST%:%PORT%  (Ctrl+C to stop)
cd backend
python -m uvicorn app.main:app --host %HOST% --port %PORT%
exit /b %errorlevel%

:makevenv
echo ==^> Creating virtualenv (.venv) with %PYEXE%
%PYEXE% -m venv .venv
exit /b %errorlevel%
