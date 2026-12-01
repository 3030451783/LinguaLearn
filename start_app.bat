@echo off
title LinguaLearn Launcher
cd /d "%~dp0"

rem 直接启动已经打好的桌面版程序；程序自己会开窗口，不再打开浏览器。
if exist "release\LinguaLearn\LinguaLearn.exe" (
    start "" "release\LinguaLearn\LinguaLearn.exe"
    exit /b
)

if exist "release\LinguaLearn.exe" (
    start "" "release\LinguaLearn.exe"
    exit /b
)

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] LinguaLearn.exe not found and Python is not available.
    pause
    exit /b 1
)

start "LinguaLearn Service" cmd /k python app.py
