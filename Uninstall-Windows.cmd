@echo off
rem Double-click me. The work is done by scripts\install.ps1
title Woban
if exist "%~dp0scripts\install.ps1" powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" uninstall
if exist "%~dp0scripts\install.ps1" exit /b %errorlevel%
if not exist "%~dp0scripts\install.ps1" echo Please unzip the whole folder first (Extract All), then double-click this file again.
if not exist "%~dp0scripts\install.ps1" pause
