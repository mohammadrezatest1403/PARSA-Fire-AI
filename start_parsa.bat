@echo off
chcp 65001 > nul
title PARSA AI Launcher
cd /d "%~dp0"

echo ==================================================
echo   PARSA AI - Starting Core Backend and Web UI...
echo ==================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found!
    echo Run: py -3.12 -m venv .venv ^&^& .venv\Scripts\activate ^&^& pip install -e ".[dev]"
    pause
    exit /b 1
)

start "PARSA AI - Backend (8765)" cmd /k ".venv\Scripts\python.exe -m uvicorn services.api_gateway.main:app --host 127.0.0.1 --port 8765"
start "PARSA AI - Web UI (5173)" cmd /k "cd /d clients\web_ui && npm.cmd run dev"

timeout /t 3 /nobreak > nul
start "" "http://127.0.0.1:5173"

echo.
echo [OK] PARSA AI is running at http://127.0.0.1:5173
echo Close the two server windows whenever you want to stop PARSA AI.
