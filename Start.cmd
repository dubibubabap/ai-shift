@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" 2>nul
if not errorlevel 1 (
  if "%~1"=="" (
    py -3 start.py
  ) else (
    py -3 start.py --workspace "%~f1"
  )
) else (
  python -c "import sys; sys.exit(sys.version_info < (3,10))" 2>nul
  if errorlevel 1 (
    echo Install Python 3.10 or newer from https://www.python.org/downloads/ and retry.
    pause
    exit /b 1
  )
  if "%~1"=="" (
    python start.py
  ) else (
    python start.py --workspace "%~f1"
  )
)
if errorlevel 1 pause
