@echo off
chcp 65001 >nul
rem Run the automatic tests. They use a temporary folder, never the real data.
cd /d "%~dp0"

python -c "import flask" >nul 2>nul
if errorlevel 1 (
    echo Installing Flask...
    python -m pip install flask
)

python -m unittest discover -s web\tests -v
echo.
pause
