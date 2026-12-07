@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip download --only-binary=:all: -r requirements.txt --dest wheels
python -m pip install --no-index --find-links wheels -r requirements.txt
