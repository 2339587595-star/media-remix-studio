@echo off
chcp 65001 >nul
setlocal
set "PREVIEW_PY=C:\Users\39516\Documents\Codex\2026-10-07\github-github-github\work\video-env\Scripts\python.exe"
set "PREVIEW_INPUT=%~1"
if not defined PREVIEW_INPUT set /p "PREVIEW_INPUT=Please enter a video file or folder path: "
if not defined PREVIEW_INPUT exit /b 1
if not exist "%PREVIEW_PY%" (
  echo Python environment not found: %PREVIEW_PY%
  pause
  exit /b 1
)
"%PREVIEW_PY%" -X utf8 -u "%~dp0skills\generate-storyboard\scripts\generate_storyboards.py" --input "%PREVIEW_INPUT%"
echo.
echo Done. Check the preview index next to the video or in the input folder.
pause
