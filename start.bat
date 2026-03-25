@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Creating virtual environment...
    python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -r requirements.txt -q
echo.
echo MediaKit starting at http://localhost:7842
echo Press Ctrl+C to stop.
echo.
start "" "http://localhost:7842"
python app.py
