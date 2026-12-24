@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set "UV_LINK_MODE=copy"
set "PYTHONUTF8=1"
where uv >nul 2>&1
if errorlevel 1 (
  echo Installing uv for the current user...
  winget install --id astral-sh.uv -e --scope user --accept-source-agreements --accept-package-agreements
  if errorlevel 1 goto fail
  set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
)
if not exist "ui\dist\index.html" (
  echo Preparing the DataLab interface...
  pushd ui
  call npm ci --no-fund --no-audit
  if errorlevel 1 goto fail
  call npm run build
  if errorlevel 1 goto fail
  popd
)
echo Starting DataLab...
uv sync --locked --no-dev --inexact --system-certs --python cpython-3.12-windows-x86_64-none
if errorlevel 1 goto fail
start "" ".venv\Scripts\pythonw.exe" -m lab.desktop
exit /b 0
:fail
echo Setup failed. Check that uv and Node.js are installed and the network is available.
pause
exit /b 1

