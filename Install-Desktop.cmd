@echo off
setlocal
set "AISHIFT_INSTALL_DESKTOP=yes"
call "%~dp0Start-Desktop.cmd"
exit /b %errorlevel%
