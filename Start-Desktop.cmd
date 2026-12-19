@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3,10))" 2>nul
if not errorlevel 1 if exist "%SystemRoot%\pyw.exe" (
  start "" pyw.exe -3 -I -X utf8 "%~dp0Desktop.pyw"
  exit /b
)
where.exe uv.exe >nul 2>nul
if not errorlevel 1 (
  for /f "delims=" %%P in ('uv.exe python find --managed-python --no-python-downloads 2^>nul') do (
    if exist "%%~dpPpythonw.exe" (
      start "" "%%~dpPpythonw.exe" -I -X utf8 "%~dp0Desktop.pyw"
      exit /b
    )
  )
)
python -c "import sys, tkinter; sys.exit(sys.version_info < (3,10))" 2>nul
if not errorlevel 1 (
  start "" pythonw.exe -I -X utf8 "%~dp0Desktop.pyw"
  exit /b
)
echo Install Python 3.10+ with Tk from https://www.python.org/downloads/
pause
exit /b 1
