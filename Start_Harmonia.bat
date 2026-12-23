@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if exist "%ROOT%\Harmonia.exe" (
    start "" "%ROOT%\Harmonia.exe" %*
    exit /b 0
)

if exist "%ROOT%\dist\Harmonia\Harmonia.exe" (
    start "" "%ROOT%\dist\Harmonia\Harmonia.exe" %*
    exit /b 0
)

if exist "%ROOT%\.venv\Scripts\python.exe" (
    "%ROOT%\.venv\Scripts\python.exe" "%ROOT%\app\main.py" %*
    exit /b %ERRORLEVEL%
)

echo [ERROR] No runnable Harmonia build or .venv found in "%ROOT%".
echo Ensure Harmonia.exe is in this folder (or run Build_Portable_Exe.bat from source).
pause
exit /b 1
