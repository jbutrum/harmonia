@echo off
setlocal EnableExtensions

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
set "OUT_DIR=%ROOT%\dist\Harmonia-Portable"
set "OUT_ZIP=%ROOT%\dist\Harmonia-Portable.zip"
set "WORK_DIR=%ROOT%\build\_portable-release-%RANDOM%-%RANDOM%"
set "STAGE_DIR=%WORK_DIR%\package"

if not "%~1"=="" if /I not "%~1"=="--check-only" (
    echo [ERROR] Unsupported argument "%~1". Use --check-only or run without arguments.
    exit /b 1
)
if not exist "%PYTHON%" (
    echo [ERROR] Local virtual environment not found at .venv\Scripts\python.exe.
    exit /b 1
)
"%PYTHON%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] PyInstaller is not installed in .venv.
    exit /b 1
)
if exist "%OUT_DIR%" (
    echo [ERROR] Refusing to overwrite existing release folder "%OUT_DIR%".
    echo Move or rename it before creating another shareable release.
    exit /b 1
)
if exist "%OUT_ZIP%" (
    echo [ERROR] Refusing to overwrite existing release ZIP "%OUT_ZIP%".
    echo Move or rename it before creating another shareable release.
    exit /b 1
)
for %%F in (app\main.py Start_Harmonia.bat docs\Quick_Start_Guide.html Verify_Portability.ps1 tools\Verify_FFmpeg_Free_Release.ps1) do (
    if not exist "%ROOT%\%%F" (
        echo [ERROR] Required release input is missing: "%ROOT%\%%F".
        exit /b 1
    )
)
if exist "%WORK_DIR%" (
    echo [ERROR] Temporary build path already exists: "%WORK_DIR%".
    echo No files were changed. Run the build again to get a new temporary path.
    exit /b 1
)
if /I "%~1"=="--check-only" (
    echo [OK] Shareable release preflight passed. No files were created or changed.
    exit /b 0
)

mkdir "%WORK_DIR%\runtime_assets\mythic_pack"
if errorlevel 1 (
    echo [ERROR] Could not create isolated temporary build folders.
    exit /b 1
)
set "ROOT_NO_SLASH=%ROOT%"
if "%ROOT_NO_SLASH:~-1%"=="\" set "ROOT_NO_SLASH=%ROOT_NO_SLASH:~0,-1%"

echo [1/6] Preparing isolated runtime assets...
for %%F in (default_bg.png harmonia.ico harmonia_logo.png) do (
    if exist "%ROOT%\assets\%%F" copy /Y "%ROOT%\assets\%%F" "%WORK_DIR%\runtime_assets\%%F" >nul
)
for %%F in (harmonia_emblem.png harmonia_emblem_alpha.png icon_stage_1_ismenia.png icon_stage_1_ismenia_alpha.png icon_stage_2_sparti.png icon_stage_2_sparti_alpha.png icon_stage_3_concord.png icon_stage_3_concord_alpha.png icon_stage_4_amphisbaena.png icon_stage_4_amphisbaena_alpha.png icon_stage_5_elysium.png icon_stage_5_elysium_alpha.png) do (
    if exist "%ROOT%\assets\mythic_pack\%%F" copy /Y "%ROOT%\assets\mythic_pack\%%F" "%WORK_DIR%\runtime_assets\mythic_pack\%%F" >nul
)
copy /Y "%ROOT%\assets\mythic_pack\manifest.json" "%WORK_DIR%\runtime_assets\mythic_pack\manifest.json" >nul
if errorlevel 1 (
    echo [ERROR] Could not stage the source asset manifest.
    exit /b 1
)
"%PYTHON%" -c "import sys; from pathlib import Path; sys.path.insert(0, r'%ROOT_NO_SLASH%'); from app.assets import ensure_runtime_manifest, generate_emblem_ico; p = Path(r'%WORK_DIR%\runtime_assets\mythic_pack'); ensure_runtime_manifest(p); generate_emblem_ico(p)"
if errorlevel 1 (
    echo [ERROR] Failed generating isolated runtime_manifest.json or harmonia.ico.
    exit /b 1
)
if not exist "%WORK_DIR%\runtime_assets\mythic_pack\runtime_manifest.json" (
    echo [ERROR] Isolated runtime asset manifest was not generated.
    exit /b 1
)
if not exist "%WORK_DIR%\runtime_assets\mythic_pack\harmonia.ico" (
    echo [ERROR] Isolated application icon was not generated.
    exit /b 1
)
del /Q "%WORK_DIR%\runtime_assets\mythic_pack\manifest.json"
if errorlevel 1 (
    echo [ERROR] Could not remove the build-only source asset manifest.
    exit /b 1
)

set "LOOPBACK_ARGS="
"%PYTHON%" -c "import pyaudiowpatch" >nul 2>&1
if not errorlevel 1 set "LOOPBACK_ARGS=--collect-all pyaudiowpatch"
set "EXE_ICON=%WORK_DIR%\runtime_assets\mythic_pack\harmonia.ico"
if not exist "%EXE_ICON%" set "EXE_ICON=%WORK_DIR%\runtime_assets\harmonia.ico"

echo [2/6] Building FFmpeg-free onedir runtime with PyInstaller...
"%PYTHON%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onedir ^
    --noconsole ^
    --name Harmonia ^
    --icon "%EXE_ICON%" ^
    --distpath "%WORK_DIR%\dist" ^
    --workpath "%WORK_DIR%\work" ^
    --specpath "%WORK_DIR%" ^
    --add-data "%WORK_DIR%\runtime_assets;assets" ^
    --paths "%ROOT%" ^
    --hidden-import _cffi_backend ^
    --collect-all cffi ^
    --collect-all miniaudio ^
    --collect-all tinytag ^
    --exclude-module av ^
    --exclude-module PySide6.QtMultimedia ^
    --exclude-module PySide6.QtMultimediaWidgets ^
    %LOOPBACK_ARGS% ^
    "%ROOT%\app\main.py"
if errorlevel 1 (
    echo [ERROR] FFmpeg-free PyInstaller build failed.
    echo Temporary files were kept for diagnosis at "%WORK_DIR%".
    exit /b 1
)
if not exist "%WORK_DIR%\dist\Harmonia\Harmonia.exe" (
    echo [ERROR] PyInstaller completed without producing Harmonia.exe.
    echo Temporary files were kept for diagnosis at "%WORK_DIR%".
    exit /b 1
)

echo [3/6] Rejecting PyAV, FFmpeg, and Qt Multimedia artifacts...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\Verify_FFmpeg_Free_Release.ps1" -Root "%WORK_DIR%\dist\Harmonia"
if errorlevel 1 (
    echo [ERROR] The built runtime contains a forbidden multimedia module or binary.
    echo No release folder or ZIP was created. Temporary files were kept at "%WORK_DIR%".
    exit /b 1
)

echo [4/6] Staging clean shareable folder...
mkdir "%STAGE_DIR%"
if errorlevel 1 (
    echo [ERROR] Could not create temporary release folder "%STAGE_DIR%".
    exit /b 1
)
robocopy "%WORK_DIR%\dist\Harmonia" "%STAGE_DIR%" /E /R:2 /W:2 /NP /NDL >nul
if errorlevel 8 (
    echo [ERROR] Runtime copy failed. Temporary files were kept at "%WORK_DIR%".
    exit /b 1
)
copy /Y "%ROOT%\Start_Harmonia.bat" "%STAGE_DIR%\Start_Harmonia.bat" >nul
if errorlevel 1 (
    echo [ERROR] Could not copy Start_Harmonia.bat.
    exit /b 1
)
copy /Y "%ROOT%\docs\Quick_Start_Guide.html" "%STAGE_DIR%\Quick_Start_Guide.html" >nul
if errorlevel 1 (
    echo [ERROR] Could not copy Quick_Start_Guide.html.
    exit /b 1
)

echo [5/6] Seeding clean starter data (no personal settings, library, media, or cover cache)...
for %%D in (config config\cover_cache presets playlists media) do (
    if not exist "%STAGE_DIR%\%%D" mkdir "%STAGE_DIR%\%%D"
    if errorlevel 1 (
        echo [ERROR] Could not create starter folder %%D.
        exit /b 1
    )
)
"%PYTHON%" -c "import sys; from pathlib import Path; sys.path.insert(0, r'%ROOT_NO_SLASH%'); from app.state import ensure_default_presets, ensure_mythic_presets; p = Path(r'%STAGE_DIR%\presets'); ensure_default_presets(p); ensure_mythic_presets(p)"
if errorlevel 1 (
    echo [ERROR] Failed seeding starter presets.
    exit /b 1
)

echo [6/6] Running portability, asset, and multimedia audits...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\Verify_Portability.ps1" -Root "%STAGE_DIR%" -StrictShareable
if errorlevel 1 (
    echo [ERROR] Shareable release failed the portability leak check.
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\Verify_FFmpeg_Free_Release.ps1" -Root "%STAGE_DIR%" -RequireCleanPortableLayout
if errorlevel 1 (
    echo [ERROR] Portable release failed the package-content audit.
    exit /b 1
)
if exist "%OUT_DIR%" (
    echo [ERROR] Refusing to overwrite release folder created during this build: "%OUT_DIR%".
    exit /b 1
)
if exist "%OUT_ZIP%" (
    echo [ERROR] Refusing to overwrite ZIP created during this build: "%OUT_ZIP%".
    exit /b 1
)
mkdir "%OUT_DIR%" >nul
if errorlevel 1 (
    echo [ERROR] Could not create the audited release destination.
    echo The staged release remains at "%STAGE_DIR%".
    exit /b 1
)
robocopy "%STAGE_DIR%" "%OUT_DIR%" /E /R:2 /W:2 /NP /NDL >nul
if errorlevel 8 (
    rmdir /S /Q "%OUT_DIR%" >nul 2>&1
    echo [ERROR] Could not copy the audited release folder into place.
    echo The staged release remains at "%STAGE_DIR%".
    exit /b 1
)
rmdir /S /Q "%STAGE_DIR%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; [System.IO.Compression.ZipFile]::CreateFromDirectory('%OUT_DIR%', '%OUT_ZIP%')"
if errorlevel 1 (
    echo [ERROR] ZIP archive creation failed. The audited release folder was preserved.
    exit /b 1
)
if not exist "%OUT_ZIP%" (
    echo [ERROR] ZIP archive was not created.
    exit /b 1
)

rmdir /S /Q "%WORK_DIR%"
echo [OK] WMF-enabled portable release ready:
echo      Folder: "%OUT_DIR%"
echo      ZIP:    "%OUT_ZIP%"
exit /b 0
