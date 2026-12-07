@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate.bat
if exist wheels\ (python -m pip install --no-index --find-links wheels -r requirements.txt) else (python -m pip install -r requirements.txt)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
