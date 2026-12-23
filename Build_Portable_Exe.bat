@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHON=%ROOT%.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo ERROR: Local virtual environment not found at .venv\Scripts\python.exe
    echo Create it first with:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

"%PYTHON%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: PyInstaller is not installed in .venv.
    echo Run: .venv\Scripts\python.exe -m pip install pyinstaller
    pause
    exit /b 1
)

set "LOOPBACK_ARGS="
"%PYTHON%" -c "import pyaudiowpatch" >nul 2>&1
if not errorlevel 1 (
    set "LOOPBACK_ARGS=--collect-all pyaudiowpatch"
)

set "AV_ARGS="
"%PYTHON%" -c "import av" >nul 2>&1
if not errorlevel 1 (
    set "AV_ARGS=--collect-all av"
)

set "STAGE_ASSETS=%ROOT%build\_runtime_assets"
if exist "%STAGE_ASSETS%" rmdir /S /Q "%STAGE_ASSETS%"
mkdir "%STAGE_ASSETS%\mythic_pack"

set "ROOT_NO_SLASH=%ROOT%"
if "%ROOT_NO_SLASH:~-1%"=="\" set "ROOT_NO_SLASH=%ROOT_NO_SLASH:~0,-1%"

"%PYTHON%" -c "import sys; from pathlib import Path; sys.path.insert(0, r'%ROOT_NO_SLASH%'); from app.assets import ensure_runtime_manifest, generate_emblem_ico; p = Path(r'%ROOT_NO_SLASH%\assets\mythic_pack'); ensure_runtime_manifest(p); generate_emblem_ico(p)"
if errorlevel 1 (
    echo ERROR: Failed generating runtime_manifest.json or harmonia.ico.
    exit /b 1
)

for %%F in (default_bg.png harmonia.ico harmonia_logo.png) do (
    if exist "%ROOT%assets\%%F" copy /Y "%ROOT%assets\%%F" "%STAGE_ASSETS%\%%F" >nul
)
for %%F in (harmonia_emblem.png harmonia_emblem_alpha.png icon_stage_1_ismenia.png icon_stage_1_ismenia_alpha.png icon_stage_2_sparti.png icon_stage_2_sparti_alpha.png icon_stage_3_concord.png icon_stage_3_concord_alpha.png icon_stage_4_amphisbaena.png icon_stage_4_amphisbaena_alpha.png icon_stage_5_elysium.png icon_stage_5_elysium_alpha.png harmonia.ico runtime_manifest.json manifest.json) do (
    if exist "%ROOT%assets\mythic_pack\%%F" copy /Y "%ROOT%assets\mythic_pack\%%F" "%STAGE_ASSETS%\mythic_pack\%%F" >nul
)

set "EXE_ICON=%ROOT%assets\mythic_pack\harmonia.ico"
if not exist "%EXE_ICON%" set "EXE_ICON=%ROOT%assets\harmonia.ico"

echo Building portable Harmonia bundle in dist\Harmonia\ ...
"%PYTHON%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onedir ^
    --noconsole ^
    --name Harmonia ^
    --icon "%EXE_ICON%" ^
    --add-data "%STAGE_ASSETS%;assets" ^
    --paths "%ROOT%." ^
    --hidden-import _cffi_backend ^
    --collect-all cffi ^
    --collect-all miniaudio ^
    --collect-all tinytag ^
    %LOOPBACK_ARGS% ^
    %AV_ARGS% ^
    "%ROOT%app\main.py"

if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    pause
    exit /b 1
)

echo Staging portable data folders alongside dist\Harmonia\Harmonia.exe ...
for %%D in (config presets playlists media) do (
    if not exist "%ROOT%dist\Harmonia\%%D" mkdir "%ROOT%dist\Harmonia\%%D"
    if exist "%ROOT%%%D" (
        if /I "%%D"=="config" (
            robocopy "%ROOT%%%D" "%ROOT%dist\Harmonia\%%D" /E /XD cover_cache /XF settings.json library.db library.db-shm library.db-wal library.db-journal /R:2 /W:2 /NP /NDL >nul
            if errorlevel 8 (
                echo ERROR: Failed staging config data.
                exit /b 1
            )
            if not exist "%ROOT%dist\Harmonia\config\settings.json" if exist "%ROOT%config\settings.json" (
                copy "%ROOT%config\settings.json" "%ROOT%dist\Harmonia\config\settings.json" >nul
                if errorlevel 1 (
                    echo ERROR: Failed staging config\settings.json.
                    exit /b 1
                )
            )
        ) else (
            robocopy "%ROOT%%%D" "%ROOT%dist\Harmonia\%%D" /E /XD cover_cache /R:2 /W:2 /NP /NDL >nul
            if errorlevel 8 (
                echo ERROR: Failed staging %%D data.
                exit /b 1
            )
        )
    )
)
for %%F in (library.db library.db-shm library.db-wal library.db-journal) do (
    if exist "%ROOT%dist\Harmonia\config\%%F" del /F /Q "%ROOT%dist\Harmonia\config\%%F" >nul 2>&1
    if exist "%ROOT%dist\Harmonia\config\%%F" (
        echo ERROR: Could not remove local database file "%%F" from the portable bundle.
        exit /b 1
    )
)

echo.
echo Build complete: dist\Harmonia\Harmonia.exe
echo Copy the entire dist\Harmonia\ folder to a USB drive to run on PCs without Python.
endlocal
exit /b 0
