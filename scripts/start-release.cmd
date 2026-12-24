@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not exist "%~dp0DataLab.exe" (
  echo Missing DataLab.exe. Please extract the complete DataLab package.
  exit /b 1
)
if "%~1"=="" (
  start "" "%~dp0DataLab.exe"
  if errorlevel 1 exit /b 1
  exit /b 0
)
rem The launcher handles --verify, --prepare, --check and --check-managed-offline.
chcp 65001 >nul
"%~dp0DataLab.exe" "%~1"
exit /b %errorlevel%
