<#
.SYNOPSIS
    Set up FFmpeg and projectM, rebuild Harmonia.exe with them, and optionally deploy to J.
    See README_Media_Setup.md next to this script.
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\Setup_Media.ps1
    powershell -ExecutionPolicy Bypass -File tools\Setup_Media.ps1 -Stage Exe,Deploy
#>
param(
    [string[]]$Stage = @("FFmpeg", "ProjectM", "Exe"),
    # Redo the download or build even if the files are already there.
    [switch]$Force,
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$BinDir = (Join-Path $Root "bin")
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Work = Join-Path $env:TEMP "Harmonia-media-setup"
$PmSource = Join-Path $Root "bin\libprojectM-4.1.8"
$Dist = Join-Path $Root "dist\Harmonia"
$MediaFiles = @("ffmpeg.exe", "ffmpeg-LICENSE.txt", "projectM-4.dll", "projectM-LICENSE.txt", "glew32.dll", "glew-LICENSE.txt")

function Reset-WorkFolder([string]$Name) {
    $path = Join-Path $Work $Name
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    New-Item -ItemType Directory -Force $path | Out-Null
    return $path
}

function Confirm-ExitCode([string]$What) {
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

function Install-FFmpeg {
    if ((Test-Path -LiteralPath (Join-Path $BinDir "ffmpeg.exe")) -and -not $Force) {
        Write-Host "[FFmpeg] ffmpeg.exe is already in $BinDir. Use -Force to download it again."
        return
    }
    $dir = Reset-WorkFolder "ffmpeg"
    $base = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
    $zip = "ffmpeg-n9.1-latest-win64-gpl-9.1.zip"
    Write-Host "[FFmpeg] Downloading $zip (about 200 MB)..."
    Invoke-WebRequest "$base/$zip" -OutFile "$dir\$zip" -UseBasicParsing
    Invoke-WebRequest "$base/checksums.sha256" -OutFile "$dir\checksums.sha256" -UseBasicParsing
    $line = Get-Content "$dir\checksums.sha256" | Where-Object { $_.EndsWith($zip) } | Select-Object -First 1
    if (-not $line) { throw "No checksum is published for $zip." }
    if ((Get-FileHash "$dir\$zip" -Algorithm SHA256).Hash -ne ($line -split "\s+")[0]) {
        throw "Checksum mismatch for $zip. Nothing was installed."
    }
    Expand-Archive "$dir\$zip" "$dir\unzipped"
    New-Item -ItemType Directory -Force $BinDir | Out-Null
    $exe = Get-ChildItem "$dir\unzipped" -Recurse -Filter ffmpeg.exe | Select-Object -First 1
    Copy-Item -LiteralPath $exe.FullName (Join-Path $BinDir "ffmpeg.exe") -Force
    $license = Get-ChildItem "$dir\unzipped" -Recurse -Filter LICENSE.txt | Select-Object -First 1
    if ($license) { Copy-Item -LiteralPath $license.FullName (Join-Path $BinDir "ffmpeg-LICENSE.txt") -Force }
    Write-Host "[FFmpeg] Installed."
}

function Install-ProjectM {
    if ((Test-Path -LiteralPath (Join-Path $BinDir "projectM-4.dll")) -and -not $Force) {
        Write-Host "[projectM] projectM-4.dll is already in $BinDir. Use -Force to build it again."
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $PmSource "CMakeLists.txt"))) {
        throw "projectM source not found. Unpack the libprojectM 4.1.8 release source into $PmSource."
    }
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path -LiteralPath $vswhere)) { throw "Install Visual Studio Build Tools with the C++ workload first." }
    $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) { throw "No Visual Studio C++ tools found." }
    $cmake = Join-Path $vs "Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
    $vcpkg = Join-Path $vs "VC\vcpkg\vcpkg.exe"
    foreach ($tool in $cmake, $vcpkg) {
        if (-not (Test-Path -LiteralPath $tool)) { throw "Missing $tool. Add the CMake and vcpkg components to Visual Studio." }
    }

    $dir = Reset-WorkFolder "projectm"
    $deps = Join-Path $dir "deps"
    New-Item -ItemType Directory -Force $deps | Out-Null
    $baseline = (Get-Content (Join-Path $PmSource "vcpkg-configuration.json") -Raw | ConvertFrom-Json).'default-registry'.baseline
    "{ `"name`": `"pm-deps`", `"version`": `"1`", `"dependencies`": [`"glew`"], `"builtin-baseline`": `"$baseline`" }" |
        Set-Content (Join-Path $deps "vcpkg.json") -Encoding ascii
    Write-Host "[projectM] Fetching and building GLEW..."
    Push-Location $deps
    try { & $vcpkg install --triplet x64-windows; Confirm-ExitCode "vcpkg" } finally { Pop-Location }
    $glew = Join-Path $deps "vcpkg_installed\x64-windows"

    Write-Host "[projectM] Building projectM-4.dll..."
    & $cmake -S $PmSource -B "$dir\build" -A x64 "-DCMAKE_PREFIX_PATH=$glew" "-DCMAKE_INSTALL_PREFIX=$dir\install" -DENABLE_SYSTEM_PROJECTM_EVAL=OFF -DENABLE_PLAYLIST=OFF
    Confirm-ExitCode "CMake configure"
    & $cmake --build "$dir\build" --config Release --target install --parallel
    Confirm-ExitCode "CMake build"

    New-Item -ItemType Directory -Force $BinDir | Out-Null
    Copy-Item "$dir\install\bin\projectM-4.dll", "$glew\bin\glew32.dll" $BinDir -Force
    Copy-Item (Join-Path $PmSource "LICENSE.txt") (Join-Path $BinDir "projectM-LICENSE.txt") -Force
    Copy-Item "$glew\share\glew\copyright" (Join-Path $BinDir "glew-LICENSE.txt") -Force
    Write-Host "[projectM] Installed."
}

function Build-Exe {
    foreach ($file in $MediaFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $BinDir $file))) {
            throw "Missing $file in $BinDir. Run the FFmpeg and ProjectM stages first."
        }
    }
    if (Get-Process Harmonia -ErrorAction SilentlyContinue) { throw "Close Harmonia first." }

    # The build wipes dist\Harmonia, so keep the data folders and put them back.
    $backup = Join-Path $Root ("build\dist-backup-" + (Get-Date -Format "yyyy-MM-dd-HHmmss"))
    $saved = @("config", "presets", "playlists", "media" | Where-Object { Test-Path -LiteralPath (Join-Path $Dist $_) })
    foreach ($name in $saved) {
        New-Item -ItemType Directory -Force $backup | Out-Null
        Copy-Item -LiteralPath (Join-Path $Dist $name) (Join-Path $backup $name) -Recurse -Force
    }
    if ($saved) { Write-Host "[Exe] Saved $($saved -join ', ') to $backup" }

    try {
        Write-Host "[Exe] Building (a minute or two)..."
        cmd /c "`"$Root\Build_Portable_Exe.bat`" < nul"
        Confirm-ExitCode "Build_Portable_Exe.bat"
    }
    finally {
        foreach ($name in $saved) {
            $target = Join-Path $Dist $name
            New-Item -ItemType Directory -Force $target | Out-Null
            Copy-Item (Join-Path $backup "$name\*") $target -Recurse -Force
        }
    }

    $out = Join-Path $Dist "bin"
    New-Item -ItemType Directory -Force "$out\libprojectM-4.1.8" | Out-Null
    foreach ($file in $MediaFiles) { Copy-Item -LiteralPath (Join-Path $BinDir $file) (Join-Path $out $file) -Force }
    if (Test-Path -LiteralPath "$PmSource\presets") {
        Copy-Item "$PmSource\presets" "$out\libprojectM-4.1.8" -Recurse -Force
    }
    Write-Host "[Exe] Built $Dist\Harmonia.exe with FFmpeg and projectM."
}

function Publish-ToJ {
    if (-not (Test-Path -LiteralPath (Join-Path $Dist "Harmonia.exe"))) { throw "Run the Exe stage first." }
    cmd /c "`"$Root\Deploy_To_J.bat`" < nul"
    Confirm-ExitCode "Deploy_To_J.bat"
}

# "powershell -File" passes "Exe,Deploy" as one string, so split it here.
$Stage = @($Stage -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$unknown = @($Stage | Where-Object { $_ -notin "FFmpeg", "ProjectM", "Exe", "Deploy" })
if ($unknown) { throw "Unknown stage: $($unknown -join ', '). Use FFmpeg, ProjectM, Exe or Deploy." }

# Fixed order, whatever order -Stage was typed in.
if ($Stage -contains "FFmpeg") { Install-FFmpeg }
if ($Stage -contains "ProjectM") { Install-ProjectM }
if ($Stage -contains "Exe") { Build-Exe }
if ($Stage -contains "Deploy") { Publish-ToJ }
Write-Host "Done."
