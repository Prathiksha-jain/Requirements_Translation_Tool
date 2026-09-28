@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH=%~dp0.venv\Lib\site-packages"
set "PYTHONNOUSERSITE=1"
echo Starting IAST Requirements Translator locally.
echo Open http://127.0.0.1:8000 in your browser.
echo Keep this window open. Press Ctrl+C to stop the server.
"%~dp0.python\cpython-3.11-windows-x86_64-none\python.exe" -s -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause
endlocal
