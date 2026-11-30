@echo off
title LinguaLearn Launcher
cd /d "%~dp0"
set LINGUALEARN_NO_BROWSER=1

rem Check whether the service is already running
powershell -NoProfile -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:5000/health' -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel% equ 0 (
    echo LinguaLearn is already running. Opening browser...
    start "" "http://127.0.0.1:5000/"
    ping -n 3 127.0.0.1 >nul
    exit /b
)

echo ==========================================
echo   Starting LinguaLearn...
echo   English: CET-6 / IELTS / TOEFL / GRE
echo   Japanese: JLPT N5 - N1
echo ==========================================

if exist "release\LinguaLearn\LinguaLearn.exe" (
    start "" "release\LinguaLearn\LinguaLearn.exe"
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] LinguaLearn.exe not found and Python is not available.
        pause
        exit /b 1
    )
    start "LinguaLearn Service" cmd /k python app.py
)

echo Waiting for service...
set /a tries=0

:wait
powershell -NoProfile -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:5000/health' -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel% equ 0 goto ready
set /a tries+=1
if %tries% geq 25 goto failed
ping -n 2 127.0.0.1 >nul
goto wait

:ready
echo Service is ready. Opening browser...
start "" "http://127.0.0.1:5000/"
ping -n 2 127.0.0.1 >nul
exit /b

:failed
echo.
echo [ERROR] Service failed to start. Recent log:
if exist "storage\logs\app.log" powershell -NoProfile -Command "Get-Content 'storage\logs\app.log' -Tail 12"
echo.
echo Please report the message above. This window will stay open.
pause
exit /b 1
