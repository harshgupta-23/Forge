@echo off
:: Instant Browser Mode launcher (zero Rust/Tauri compile)
setlocal
set "ROOT=%~dp0.."
set "PY=%ROOT%\python_backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo Starting Forge backend on http://localhost:8765 ...
start "Forge Backend" cmd /k "cd /d "%ROOT%\python_backend" && "%PY%" app.py"

timeout /t 2 /nobreak >nul

echo Serving Forge UI on http://localhost:3000 ...
start "Forge UI" cmd /k ""%PY%" -m http.server 3000 -d "%ROOT%\src""

timeout /t 1 /nobreak >nul
start "" http://localhost:3000
