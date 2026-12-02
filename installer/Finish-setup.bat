@echo off
rem Started by the setup file when it finishes copying: downloads MAA, Python and game data
rem into this folder, then opens the app. (Same as Install.bat, without the questions.)
title Arknights Auto Daily - finishing setup
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Shortcuts no -PauseOnError
