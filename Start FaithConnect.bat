@echo off
rem Double-click this file to start FaithConnect. The steps are in scripts\start_app.py.
title FaithConnect
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo   FaithConnect could not start: the .venv folder is missing from
    echo   %cd%
    echo.
    pause
    exit /b 1
)
rem One block, because Windows reads it all at once and an update can replace this file.
rem 15 means that a newer FaithConnect window took over, so this one just closes.
(
    ".venv\Scripts\python.exe" scripts\start_app.py
    if errorlevel 1 if not errorlevel 15 pause
    exit
)
