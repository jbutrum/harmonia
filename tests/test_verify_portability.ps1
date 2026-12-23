$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$scanner = Join-Path $projectRoot "Verify_Portability.ps1"
$fixture = Join-Path $PSScriptRoot ("portability-fixture-" + [guid]::NewGuid().ToString("N"))
$shell = (Get-Process -Id $PID).Path

function Assert-Scan {
    param([int]$Expected, [string[]]$ScanArguments = @(), [string]$ExpectedOutput = "")
    $output = & $shell -NoProfile -File $scanner -Root $fixture @ScanArguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne $Expected -or ($ExpectedOutput -and $output -notmatch $ExpectedOutput)) {
        throw "Expected exit $Expected and output '$ExpectedOutput'; got $LASTEXITCODE`: $output"
    }
}

try {
    New-Item -ItemType Directory -Path $fixture, (Join-Path $fixture "config"), (Join-Path $fixture "app\ui"), (Join-Path $fixture "other") -Force | Out-Null
    $source = Join-Path $fixture "app\ui\example.py"
    $settings = Join-Path $fixture "config\settings.json"
    Set-Content -LiteralPath $source -Value 'path = "\\\\" + body.lstrip("\\")'
    Set-Content -LiteralPath (Join-Path $fixture "other\ignored.py") -Value ('TRUEN' + 'AS')
    Assert-Scan 0 @("-SourceAudit")

    foreach ($leak in @(
        ('name = "' + 'TRUEN' + 'AS"'),
        'path = r"\\private-server\music"',
        'path = "\\\\private-server\\music"',
        'path = "//private-server/music"',
        ('path = "H:' + '\Music"'),
        'path = "J:/Music"'
    )) {
        Set-Content -LiteralPath $source -Value $leak
        Assert-Scan 1 @("-SourceAudit") "example\.py:1"
        Assert-Scan 0
    }

    Set-Content -LiteralPath $source -Value 'path = "clean"'
    Set-Content -LiteralPath $settings -Value '{"path": "H:/music"}'
    Assert-Scan 1 @() "settings\.json:1"
    Assert-Scan 1 @("-SourceAudit") "settings\.json:1"
    Set-Content -LiteralPath $settings -Value '{"path": "J:/music"}'
    Assert-Scan 0
    Assert-Scan 1 @("-StrictShareable") "settings\.json:1"
    Set-Content -LiteralPath $settings -Value ('{"path": "' + 'TRUEN' + 'AS"}')
    Assert-Scan 0
    Assert-Scan 1 @("-StrictShareable") "settings\.json:1"

    Set-Content -LiteralPath $settings -Value '{"path": "\\\\private-server\\music"}'
    Assert-Scan 1 @("-StrictShareable") "settings\.json:1"
    Set-Content -LiteralPath $settings -Value '{}'
    $internal = Join-Path $fixture "_internal"
    New-Item -ItemType Directory -Path $internal -Force | Out-Null
    foreach ($name in @("avcodec-61.dll", "avformat.dll", "avutil-59.dll", "swscale-8.dll", "swresample-5.dll", "x264.dll", "x265.dll", "ffmpegmediaplugin.dll", "qffmpegmediaplugin.dll", "libavcodec.dll", "av.pyd")) {
        $binary = Join-Path $internal $name
        Set-Content -LiteralPath $binary -Value "test"
        Assert-Scan 1 @("-StrictShareable") "Forbidden codec binary"
        Remove-Item -LiteralPath $binary -Force
    }
    $avDir = Join-Path $internal "av.libs"
    New-Item -ItemType Directory -Path $avDir -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $avDir "renamed.dll") -Value "test"
    Assert-Scan 1 @("-StrictShareable") "Forbidden codec binary"
    Remove-Item -LiteralPath (Join-Path $avDir "renamed.dll") -Force
    Set-Content -LiteralPath (Join-Path $internal "avif.dll") -Value "allowed"
    Set-Content -LiteralPath (Join-Path $fixture "reference.html") -Value 'See https://example.org/license'
    Assert-Scan 0 @("-StrictShareable")

    Remove-Item -LiteralPath (Join-Path $fixture "app") -Recurse -Force
    Assert-Scan 2 @("-SourceAudit") "app directory does not exist"
    Write-Host "[OK] Portability regression tests passed."
} finally {
    if (Test-Path -LiteralPath $fixture) {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
