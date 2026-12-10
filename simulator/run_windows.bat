@echo off
REM Double-click to start the simulator (installs the libraries the first time)
python -m pip install -r requirements.txt --quiet
python run.py
pause
