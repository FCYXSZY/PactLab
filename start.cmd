@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if exist "..\Win64\python.exe" (
  "..\Win64\python.exe" -X utf8 app.py
  goto end
)
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if errorlevel 1 goto end
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto end
".venv\Scripts\python.exe" -X utf8 app.py
:end
pause
