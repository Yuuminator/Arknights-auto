@echo off
rem Double-click to open the control panel. Keep this window open while you use it.
title Arknights Auto Daily - control panel
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-server.ps1" -Open
if errorlevel 1 pause
