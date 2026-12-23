param(
    [Parameter(Mandatory = $true)]
    [string]$Root,
    [switch]$RequireCleanPortableLayout
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    [Console]::Error.WriteLine("[ERROR] Release folder does not exist: $Root")
    exit 1
}

$rootPath = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\', '/')
$exePath = Join-Path $rootPath 'Harmonia.exe'
$internalPath = Join-Path $rootPath '_internal'
if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
    [Console]::Error.WriteLine("[ERROR] Missing Harmonia.exe in release folder: $rootPath")
    exit 1
}
if (-not (Test-Path -LiteralPath $internalPath -PathType Container)) {
    [Console]::Error.WriteLine("[ERROR] Missing _internal runtime folder: $rootPath")
    exit 1
}

$assetPackPath = Join-Path $internalPath 'assets\mythic_pack'
$runtimeManifestPath = Join-Path $assetPackPath 'runtime_manifest.json'
if (-not (Test-Path -LiteralPath $runtimeManifestPath -PathType Leaf)) {
    [Console]::Error.WriteLine("[ERROR] Missing runtime asset manifest: $runtimeManifestPath")
    exit 1
}

try {
    $manifest = Get-Content -LiteralPath $runtimeManifestPath -Raw | ConvertFrom-Json
} catch {
    [Console]::Error.WriteLine("[ERROR] Runtime asset manifest is not valid JSON: $runtimeManifestPath")
    exit 1
}

$expectedAssetKeys = @('emblem', 'stage_1', 'stage_2', 'stage_3', 'stage_4', 'stage_5')
if ($manifest.version -ne 1 -or $manifest.path_base -ne 'manifest directory' -or
    [IO.Path]::GetFileName([string]$manifest.ico_file) -ne [string]$manifest.ico_file) {
    [Console]::Error.WriteLine("[ERROR] Runtime asset manifest has an unsupported version or unsafe relative-path layout.")
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $assetPackPath ([string]$manifest.ico_file)) -PathType Leaf)) {
    [Console]::Error.WriteLine("[ERROR] Runtime asset manifest icon is missing: $($manifest.ico_file)")
    exit 1
}

$assetKeys = @()
foreach ($asset in @($manifest.assets)) {
    $key = [string]$asset.key
    $assetKeys += $key
    foreach ($field in @('ui_alpha_file', 'dvled_black_file')) {
        $fileName = [string]$asset.$field
        if ([string]::IsNullOrWhiteSpace($fileName) -or [IO.Path]::GetFileName($fileName) -ne $fileName) {
            [Console]::Error.WriteLine("[ERROR] Runtime asset manifest contains an unsafe or empty $field entry for '$key'.")
            exit 1
        }
        if (-not (Test-Path -LiteralPath (Join-Path $assetPackPath $fileName) -PathType Leaf)) {
            [Console]::Error.WriteLine("[ERROR] Runtime asset manifest references a missing file: $fileName")
            exit 1
        }
    }
}
$actualAssetKeys = @($assetKeys | Sort-Object -Unique) -join ','
$requiredAssetKeys = @($expectedAssetKeys | Sort-Object) -join ','
if ($assetKeys.Count -ne $expectedAssetKeys.Count -or $actualAssetKeys -ne $requiredAssetKeys) {
    [Console]::Error.WriteLine("[ERROR] Runtime asset manifest must contain exactly the emblem and five Mythic stage assets.")
    exit 1
}

if ($RequireCleanPortableLayout) {
    foreach ($directory in @('config', 'presets', 'playlists', 'media', 'config\cover_cache')) {
        $directoryPath = Join-Path $rootPath $directory
        if (-not (Test-Path -LiteralPath $directoryPath -PathType Container)) {
            [Console]::Error.WriteLine("[ERROR] Missing portable data directory: $directoryPath")
            exit 1
        }
    }
    $rootCachePath = Join-Path $rootPath 'cover_cache'
    if (Test-Path -LiteralPath $rootCachePath) {
        [Console]::Error.WriteLine("[ERROR] Cover cache must be under config\cover_cache, not at the package root: $rootCachePath")
        exit 1
    }

    $configPath = Join-Path $rootPath 'config'
    foreach ($entry in @(Get-ChildItem -LiteralPath $configPath -Force -ErrorAction Stop)) {
        if ($entry.Name -notin @('cover_cache', 'settings.json')) {
            [Console]::Error.WriteLine("[ERROR] Unexpected first-run config entry: $($entry.FullName)")
            exit 1
        }
        if ($entry.Name -eq 'settings.json' -and -not $entry.PSIsContainer) {
            try {
                $settings = Get-Content -LiteralPath $entry.FullName -Raw | ConvertFrom-Json
            } catch {
                [Console]::Error.WriteLine("[ERROR] First-run settings are not valid JSON: $($entry.FullName)")
                exit 1
            }
            $lyrics = $settings.lyrics
            if ($null -eq $lyrics) {
                [Console]::Error.WriteLine('[ERROR] First-run settings must explicitly contain safe lyrics defaults.')
                exit 1
            }
            foreach ($flag in @('enabled', 'lyrics_only', 'allow_plain_txt', 'vocal_glow')) {
                if (-not ($lyrics.PSObject.Properties.Name -contains $flag) -or $lyrics.$flag -ne $false) {
                    [Console]::Error.WriteLine("[ERROR] First-run lyrics setting '$flag' must be explicitly false.")
                    exit 1
                }
            }
            $reactive = $lyrics.reactive
            if ($null -eq $reactive) {
                [Console]::Error.WriteLine("[ERROR] First-run settings must explicitly contain safe reactive lyrics defaults.")
                exit 1
            }
            if (-not ($reactive.PSObject.Properties.Name -contains 'style') -or $reactive.style -ne 'off' -or
                -not ($reactive.PSObject.Properties.Name -contains 'hit_flash_enabled') -or $reactive.hit_flash_enabled -ne $false) {
                [Console]::Error.WriteLine("[ERROR] First-run reactive lyrics settings must explicitly use style 'off' and hit_flash_enabled false.")
                exit 1
            }
        } elseif ($entry.Name -eq 'settings.json') {
            [Console]::Error.WriteLine('[ERROR] config\settings.json must be a file.')
            exit 1
        }
    }

    foreach ($directory in @('playlists', 'media', 'config\cover_cache')) {
        $directoryPath = Join-Path $rootPath $directory
        if (@(Get-ChildItem -LiteralPath $directoryPath -Force -Recurse -ErrorAction Stop).Count -gt 0) {
            [Console]::Error.WriteLine("[ERROR] First-run $directory directory must be empty: $directoryPath")
            exit 1
        }
    }
    $personalDatabases = @(Get-ChildItem -LiteralPath $rootPath -File -Recurse -Force | Where-Object {
        $_.Name -match '(?i)^library\.db(?:[-.].*)?$'
    })
    if ($personalDatabases.Count -gt 0) {
        [Console]::Error.WriteLine('[ERROR] Personal library database artifacts found:')
        foreach ($file in $personalDatabases) {
            [Console]::Error.WriteLine("  $($file.FullName)")
        }
        exit 1
    }
}

$binaryExtensions = @('.dll', '.pyd', '.exe', '.so', '.dylib')
$forbidden = @(
    Get-ChildItem -LiteralPath $rootPath -File -Recurse -Force | Where-Object {
        $relativePath = $_.FullName.Substring($rootPath.Length).TrimStart('\', '/')
        $isBinary = $binaryExtensions -contains $_.Extension.ToLowerInvariant()
        $isForbiddenModule = $relativePath -match '(?i)(^|[\\/])av(?:\.|[\\/]|$)|(^|[\\/])PySide6[\\/].*QtMultimedia|(^|[\\/])QtMultimedia(?:Widgets)?(?:\.|[\\/])|(^|[\\/])plugins[\\/]multimedia(?:[\\/]|$)'
        $isForbiddenBinary = $isBinary -and $_.Name -match '(?i)ffmpeg|avcodec|avformat|avutil|avdevice|avfilter|swresample|swscale|Qt6?Multimedia'
        $isForbiddenModule -or $isForbiddenBinary
    }
)

if ($forbidden.Count -gt 0) {
    [Console]::Error.WriteLine('[ERROR] Forbidden PyAV, FFmpeg, or Qt Multimedia artifacts found:')
    foreach ($file in $forbidden) {
        [Console]::Error.WriteLine("  $($file.FullName)")
    }
    exit 1
}

Write-Host '[OK] Runtime asset manifest and all referenced assets verified.'
if ($RequireCleanPortableLayout) {
    Write-Host '[OK] Clean first-run layout verified (optional safe settings; empty media, playlists, and config\cover_cache).'
    Write-Host "[OK] Lyrics default off; lyrics-only, plain-text lyrics, vocal glow, and reactive hit flash are disabled."
}
Write-Host '[OK] No PyAV, FFmpeg, or Qt Multimedia modules or binaries found.'
exit 0
