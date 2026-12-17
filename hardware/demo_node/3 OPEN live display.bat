@echo off
title CoolTwin - 3 OPEN live display
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\open_display.ps1"
timeout /t 5 >nul
