@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH=%~dp0.venv\Lib\site-packages"
set "PYTHONNOUSERSITE=1"
"%~dp0.python\cpython-3.11-windows-x86_64-none\python.exe" -s -m pytest -q
pause
endlocal
