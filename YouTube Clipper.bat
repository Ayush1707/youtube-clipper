@echo off
setlocal EnableDelayedExpansion
title YouTube Clipper

echo ==========================================
echo        YouTube Clipper (Windows)
echo ==========================================
echo.

set "REPO=Ayush1707/youtube-clipper"
set "APP_DIR=%~dp0"

echo Checking for updates...
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; $repo='%REPO%'; $appDir='%APP_DIR%'; $files=@('server.py','index.html','README.md','start.sh','YouTube Clipper.command','YouTube Clipper.bat'); $t=Join-Path $env:TEMP ('ytclip_' + [guid]::NewGuid()); New-Item -ItemType Directory -Path $t | Out-Null; try { $z=Join-Path $t 'main.zip'; Invoke-WebRequest -Uri ('https://github.com/' + $repo + '/archive/refs/heads/main.zip') -OutFile $z -TimeoutSec 10 -ErrorAction Stop; Expand-Archive -Path $z -DestinationPath $t -Force -ErrorAction Stop; $src=Join-Path $t 'youtube-clipper-main'; $diff=$false; foreach ($f in $files) { $sp=Join-Path $src $f; $dp=Join-Path $appDir $f; if (Test-Path $sp) { if (-not (Test-Path $dp) -or ((Get-FileHash $sp).Hash -ne (Get-FileHash $dp).Hash)) { $diff=$true; break } } }; if ($diff) { Write-Host ''; Write-Host '>>> A new update for YouTube Clipper is available! <<<'; $ans=Read-Host 'Update now? (Your saved clips in downloads\ will be kept) [Y/n]'; if ([string]::IsNullOrWhiteSpace($ans) -or $ans -match '^[Yy]') { foreach ($f in $files) { $sp=Join-Path $src $f; if (Test-Path $sp) { Copy-Item $sp -Destination $appDir -Force } }; Write-Host 'Updated successfully!'; Write-Host '' } else { Write-Host 'Skipped update - continuing with current version.'; Write-Host '' } } else { Write-Host 'You are on the latest version.'; Write-Host '' } } catch { Write-Host 'Could not check for updates (offline) - continuing.'; Write-Host '' } finally { Remove-Item $t -Recurse -Force }"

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
