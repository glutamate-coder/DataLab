@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || goto folder
if "%~1"=="" (
  if not exist "DataLab.exe" goto integrity
  start "" ".\DataLab.exe"
  if errorlevel 1 goto setup
  exit /b 0
)
set "NoDefaultCurrentDirectoryInExePath=1"
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "PATH=%CD%\tools;%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\WindowsPowerShell\v1.0"
echo 正在校验 DataLab 文件…
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $m=Get-Content -LiteralPath 'manifest.json' -Raw -Encoding utf8 | ConvertFrom-Json; if(-not $m.files.'tools/uv.exe' -or -not $m.files.'DataLab.pyw') { throw '校验清单不完整' }; foreach($folder in @('examples','lab','runtime','ui','tools')) { foreach($item in (Get-ChildItem -LiteralPath $folder -Force -File -Recurse)) { $key=$item.FullName.Substring((Get-Location).Path.Length+1).Replace('\','/'); if(-not $m.files.PSObject.Properties[$key]) { throw ('发现多余文件 '+$key) } } }; $sha=[System.Security.Cryptography.SHA256]::Create(); foreach($f in $m.files.PSObject.Properties) { $s=[IO.File]::OpenRead((Join-Path (Get-Location) $f.Name)); try { $h=[BitConverter]::ToString($sha.ComputeHash($s)).Replace('-','') } finally { $s.Dispose() }; if($h -ne $f.Value) { throw ('文件校验失败 '+$f.Name) } }; [Console]::WriteLine(('DataLab '+$m.version+' 预览版'))"
if errorlevel 1 goto integrity
if /i "%~1"=="--verify" exit /b 0
if exist ".env" goto folder
if not defined LOCALAPPDATA goto folder
for /f "tokens=1 delims==" %%A in ('set UV_ 2^>nul') do set "%%A="
set "VIRTUAL_ENV="
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "UV_PROJECT_ENVIRONMENT=%CD%\.venv"
set "UV_PYTHON_INSTALL_BIN=0"
set "UV_PYTHON_INSTALL_REGISTRY=0"
set "UV_CONCURRENT_DOWNLOADS=3"
set "UV_CONCURRENT_BUILDS=1"
set "UV_CONCURRENT_INSTALLS=2"
rem Always use an x64 interpreter, including on ARM64 hosts with native Python.
set "python_request=cpython-3.12-windows-x86_64-none"
set "testmode="
if /i "%~1"=="--check" set "testmode=1"
if /i "%~1"=="--check-offline" set "testmode=1"
if /i "%~1"=="--check-offline" set "UV_OFFLINE=1"
if /i "%~1"=="--check-managed-offline" set "UV_OFFLINE=1"
if /i "%~1"=="--check-managed-offline" goto simulate
if /i "%~1"=="--check-managed" goto simulate
echo 正在检查本机的 Python 3.12 和应用依赖…
"tools\uv.exe" python find "%python_request%" --system --offline --no-config --no-python-downloads >nul 2>nul
if errorlevel 1 goto managed
set "python_mode=--no-python-downloads"
goto sync
:simulate
set "testmode=1"
set "UV_CACHE_DIR=%LOCALAPPDATA%\uv\cache"
:managed
set "UV_PYTHON_INSTALL_DIR=%LOCALAPPDATA%\DataLab\python"
set "python_mode=--managed-python"
echo 正在准备 DataLab 专用的 Python 3.12。首次下载需要网络。
:sync
echo 正在准备应用环境。首次下载依赖需要网络，完成后会自动继续。
"tools\uv.exe" sync --locked --no-dev --no-config --system-certs --link-mode copy --python "%python_request%" %python_mode%
if errorlevel 1 goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup
".venv\Scripts\python.exe" -I -B -X utf8 DataLab.pyw --check-python
if errorlevel 1 goto setup
if defined testmode (
  ".venv\Scripts\python.exe" -I -B -X utf8 DataLab.pyw --check
  if errorlevel 1 exit /b 1
  exit /b 0
)
if /i "%~1"=="--prepare" exit /b 0
echo Unknown startup option.
exit /b 2
:folder
echo 请将完整压缩包解压到新的可写本地目录，例如 D:\DataLab。请勿与开发版混用。
goto fail
:integrity
echo 校验未通过，请核对下载来源并重新解压完整压缩包。如使用受管电脑，请确认允许 Windows PowerShell 执行文件校验。
goto fail
:setup
echo 应用环境准备失败。请核对网络、剩余空间、目录写入权限和上方错误信息。恢复后可直接双击启动器重试。
:fail
if "%~1"=="" pause
exit /b 1
