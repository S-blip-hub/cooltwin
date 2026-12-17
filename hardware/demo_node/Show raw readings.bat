@echo off
title CoolTwin - raw readings
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\monitor.ps1"
echo.
pause
