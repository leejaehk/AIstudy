@echo off
chcp 65001 >nul
rem Start the AI Study Mate web server (PC + phone).
rem If the server stops because of an error, it starts again by itself.
rem   (this file) auto   -> used when Windows starts: no browser window
rem Exit codes from web\app.py:
rem   0 = stopped with the "server off" button  -> stay off
rem   3 = "restart server" button               -> start again now
rem   4 = port already in use (already running) -> stop
rem   other = error                             -> start again in 5 seconds
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo [!] Python not found on PATH.
    echo     https://www.python.org/downloads/
    echo.
    if /i not "%~1"=="auto" pause
    exit /b
)

python -c "import flask" >nul 2>nul
if errorlevel 1 (
    echo Installing Flask...
    python -m pip install flask
    python -c "import flask" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo [!] Could not install Flask. Check the internet connection and try again.
        if /i not "%~1"=="auto" pause
        exit /b 1
    )
)

set AISTUDY_SUPERVISED=1
if /i "%~1"=="auto" set AISTUDY_NO_BROWSER=1

:run
python "web\app.py"
set CODE=%errorlevel%
if "%CODE%"=="0" goto stopped
if "%CODE%"=="4" goto busy
set AISTUDY_NO_BROWSER=1
if "%CODE%"=="3" goto run
echo.
echo  [!] The server stopped with an error (code %CODE%). Starting again in 5 seconds...
echo      (close this window to stop it)
timeout /t 5 /nobreak >nul
goto run

:busy
echo.
echo  [!] Port is already in use. The server seems to be running already.
echo      Close the other server window first if you want to start a new one.
echo.
if /i not "%~1"=="auto" pause
exit /b

:stopped
echo.
echo  Server stopped.
