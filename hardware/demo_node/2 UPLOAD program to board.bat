@echo off
title CoolTwin - 2 UPLOAD program
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\upload.ps1"
echo.
pause
