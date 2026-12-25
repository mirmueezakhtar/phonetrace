@echo off
cd /d "%~dp0"
if not exist .venv\ready.txt (py -3 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt && echo ok> .venv\ready.txt)
.venv\Scripts\python -m phonetrace %*
pause
