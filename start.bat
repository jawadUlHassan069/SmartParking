@echo off
title SmartPark
cd /d "%~dp0"
py -3.13 --version >nul 2>&1
if errorlevel 1 (
  python run.py %*
) else (
  py -3.13 run.py %*
)
if errorlevel 1 pause
