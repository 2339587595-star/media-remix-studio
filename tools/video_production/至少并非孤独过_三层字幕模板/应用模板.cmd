@echo off
setlocal
set PYTHONUTF8=1
chcp 65001 >nul
where py >nul 2>nul
if errorlevel 1 (
    python "%~dp0生成字幕.py" %*
) else (
    py -3 "%~dp0生成字幕.py" %*
)
pause
