@echo off
setlocal
cd /d "%~dp0"
py -3 -X utf8 -c "import sys; sys.exit(sys.version_info < (3,10))" 2>nul
if not errorlevel 1 (
  set "runner=py -3"
  goto launch
)
where.exe uv.exe >nul 2>nul
if not errorlevel 1 (
  uv.exe run --quiet --offline --no-python-downloads --no-project --managed-python python -c "import sys; sys.exit(sys.version_info < (3,10))" 2>nul
  if not errorlevel 1 (
    set "runner=uv.exe run --quiet --offline --no-python-downloads --no-project --managed-python python"
    goto launch
  )
)
python -X utf8 -c "import sys; sys.exit(sys.version_info < (3,10))" 2>nul
if errorlevel 1 (
  echo Install Python 3.10 or newer from https://www.python.org/downloads/ and retry.
  pause
  exit /b 1
)
set "runner=python"
:launch
set "mode="
if "%AI_SHIFT_LOCAL_ONLY%"=="1" set "mode=--safe"
if "%~1"=="" (
  %runner% -X utf8 start.py %mode%
) else (
  %runner% -X utf8 start.py %mode% --workspace "%~f1"
)
if errorlevel 1 (
  pause
  exit /b 1
)
