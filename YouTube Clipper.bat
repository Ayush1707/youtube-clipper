@echo off
setlocal EnableDelayedExpansion
title YouTube Clipper

echo ==========================================
echo        YouTube Clipper (Windows)
echo ==========================================
echo.

set "NEED_RESTART=0"

where python >nul 2>&1
if errorlevel 1 (
    echo First-time setup: installing Python...
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    set "NEED_RESTART=1"
)

where yt-dlp >nul 2>&1
if errorlevel 1 (
    echo First-time setup: installing yt-dlp...
    winget install --id yt-dlp.yt-dlp -e --source winget --accept-package-agreements --accept-source-agreements
    set "NEED_RESTART=1"
)

where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo First-time setup: installing ffmpeg...
    winget install --id Gyan.FFmpeg -e --source winget --accept-package-agreements --accept-source-agreements
    set "NEED_RESTART=1"
)

if "%NEED_RESTART%"=="1" (
    echo.
    echo ==========================================
    echo  First-time setup finished!
    echo  Please close this window and double-click
    echo  "YouTube Clipper.bat" one more time.
    echo ==========================================
    pause
    exit /b 0
)

if "%PORT%"=="" set "PORT=8765"

echo Starting YouTube Clipper at http://127.0.0.1:%PORT%
echo Keep this window open while using the tool. Close this window to stop.
echo.

start "" "http://127.0.0.1:%PORT%"
python "%~dp0server.py"
pause
