@echo off
rem Double-click to install (or update) everything into this folder.
title Arknights Auto Daily - install
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
if errorlevel 1 (
  echo.
  echo Setup stopped because of the error above. Fix it and double-click Install.bat again.
  pause
  exit /b 1
)
echo.
pause
