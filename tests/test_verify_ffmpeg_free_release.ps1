$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$verifier = Join-Path $projectRoot 'tools\Verify_FFmpeg_Free_Release.ps1'
$fixture = Join-Path $env:TEMP ('harmonia-release-fixture-' + [guid]::NewGuid().ToString('N'))
$shell = (Get-Process -Id $PID).Path

function Assert-Audit {
    param([int]$Expected, [string]$ExpectedOutput = '')
    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & $shell -NoProfile -File $verifier -Root $fixture -RequireCleanPortableLayout 2>&1 | Out-String
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    if ($LASTEXITCODE -ne $Expected -or ($ExpectedOutput -and $output -notmatch $ExpectedOutput)) {
        throw "Expected exit $Expected and output '$ExpectedOutput'; got $LASTEXITCODE`: $output"
    }
}

function Write-SafeSettings {
    param([hashtable]$Overrides = @{})
    $lyrics = @{
        enabled = $false
        lyrics_only = $false
        allow_plain_txt = $false
        vocal_glow = $false
        reactive = @{
            style = 'off'
            hit_flash_enabled = $false
        }
    }
    foreach ($key in $Overrides.Keys) {
        if ($key -eq 'reactive.style') {
            $lyrics.reactive.style = $Overrides[$key]
        } elseif ($key -eq 'reactive.hit_flash_enabled') {
            $lyrics.reactive.hit_flash_enabled = $Overrides[$key]
        } else {
            $lyrics[$key] = $Overrides[$key]
        }
    }
    @{ lyrics = $lyrics } | ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath (Join-Path $fixture 'config\settings.json') -Encoding UTF8
}

try {
    New-Item -ItemType Directory -Path `
        (Join-Path $fixture '_internal\assets\mythic_pack'), `
        (Join-Path $fixture 'config\cover_cache'), `
        (Join-Path $fixture 'presets'), `
        (Join-Path $fixture 'playlists'), `
        (Join-Path $fixture 'media') -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $fixture 'Harmonia.exe') -Value 'fixture'
    $assetPack = Join-Path $fixture '_internal\assets\mythic_pack'
    $assetEntries = @()
    foreach ($key in @('emblem', 'stage_1', 'stage_2', 'stage_3', 'stage_4', 'stage_5')) {
        $assetEntries += @{
            key = $key
            ui_alpha_file = "$key-ui.png"
            dvled_black_file = "$key-dvled.png"
        }
        Set-Content -LiteralPath (Join-Path $assetPack "$key-ui.png") -Value 'fixture'
        Set-Content -LiteralPath (Join-Path $assetPack "$key-dvled.png") -Value 'fixture'
    }
    Set-Content -LiteralPath (Join-Path $assetPack 'harmonia.ico') -Value 'fixture'
    @{
        version = 1
        path_base = 'manifest directory'
        ico_file = 'harmonia.ico'
        assets = $assetEntries
    } | ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath (Join-Path $assetPack 'runtime_manifest.json') -Encoding UTF8

    Assert-Audit 0 '(?s)config\\cover_cache.*Lyrics default off'
    Write-SafeSettings
    Assert-Audit 0 'Lyrics default off'

    foreach ($override in @(
        @{ enabled = $true },
        @{ lyrics_only = $true },
        @{ allow_plain_txt = $true },
        @{ vocal_glow = $true },
        @{ 'reactive.style' = 'vocal_halo' },
        @{ 'reactive.hit_flash_enabled' = $true }
    )) {
        Write-SafeSettings $override
        Assert-Audit 1 'First-run'
    }

    @{
        lyrics = @{
            enabled = $false
            lyrics_only = $false
            allow_plain_txt = $false
            vocal_glow = $false
        }
    } | ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath (Join-Path $fixture 'config\settings.json') -Encoding UTF8
    Assert-Audit 1 'reactive lyrics defaults'

    Write-SafeSettings
    Set-Content -LiteralPath (Join-Path $fixture 'config\cover_cache\unexpected.cache') -Value 'fixture'
    Assert-Audit 1 'config\\cover_cache directory must be empty'
    Remove-Item -LiteralPath (Join-Path $fixture 'config\cover_cache\unexpected.cache') -Force

    New-Item -ItemType Directory -Path (Join-Path $fixture 'cover_cache') | Out-Null
    Assert-Audit 1 'Cover cache must be under config'
    Remove-Item -LiteralPath (Join-Path $fixture 'cover_cache') -Force

    Set-Content -LiteralPath (Join-Path $fixture 'media\unexpected.mp3') -Value 'fixture'
    Assert-Audit 1 'First-run media directory must be empty'
    Write-Host '[OK] FFmpeg-free release layout regression tests passed.'
} finally {
    if (Test-Path -LiteralPath $fixture) {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
