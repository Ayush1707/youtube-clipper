@echo off
setlocal EnableDelayedExpansion
title YouTube Clipper

echo ==========================================
echo        YouTube Clipper (Windows)
echo ==========================================
echo.

set "REPO=Ayush1707/youtube-clipper"
set "APP_DIR=%~dp0"
set "VER_FILE=%APP_DIR%.version"

REM Check for updates from GitHub (skips silently if offline)
for /f "usebackq delims=" %%S in (`powershell -NoProfile -Command "try { (Invoke-RestMethod -Uri 'https://api.github.com/repos/%REPO%/commits/main' -TimeoutSec 4).sha } catch {}"`) do set "REMOTE_SHA=%%S"

if not "%REMOTE_SHA%"=="" (
    if not exist "%VER_FILE%" (
        >"%VER_FILE%" echo %REMOTE_SHA%
    ) else (
        set /p LOCAL_SHA=<"%VER_FILE%"
        if not "!LOCAL_SHA!"=="%REMOTE_SHA%" (
            echo A new update for YouTube Clipper is available!
            set /p "DO_UPDATE=Update now? (Your saved clips in downloads\ will be kept) [Y/n]: "
            if "!DO_UPDATE!"=="" set "DO_UPDATE=Y"
            if /i "!DO_UPDATE!"=="Y" (
                echo Downloading update...
                powershell -NoProfile -Command "try { $t = Join-Path $env:TEMP ('ytclip_' + [guid]::NewGuid()); New-Item -ItemType Directory -Path $t | Out-Null; $z = Join-Path $t 'main.zip'; Invoke-WebRequest -Uri 'https://github.com/%REPO%/archive/refs/heads/main.zip' -OutFile $z -TimeoutSec 30; Expand-Archive -Path $z -DestinationPath $t -Force; $src = Join-Path $t 'youtube-clipper-main'; foreach ($f in @('server.py','index.html','README.md','start.sh','YouTube Clipper.command','YouTube Clipper.bat')) { $p = Join-Path $src $f; if (Test-Path $p) { Copy-Item $p -Destination '%APP_DIR%' -Force } }; Remove-Item $t -Recurse -Force; exit 0 } catch { exit 1 }"
                if not errorlevel 1 (
                    >"%VER_FILE%" echo %REMOTE_SHA%
                    echo Updated! Launching latest version...
                    echo.
                ) else (
                    echo Update download failed - continuing with current version.
                    echo.
                )
            )
        )
    )
)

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
