param(
    [string]$Root = $PSScriptRoot,
    [switch]$StrictShareable,
    [switch]$SourceAudit
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = (Get-Location).Path
}
$Root = [System.IO.Path]::GetFullPath($Root)
if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    Write-Host "[FAIL] Portability scan root does not exist: '$Root'." -ForegroundColor Red
    exit 2
}

$targets = @()
$forbiddenBinaries = @()
if ($StrictShareable) {
    $exts = @(".json", ".m3u", ".m3u8", ".bat", ".html", ".txt", ".md", ".ps1", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".toml", ".csv")
    $allFiles = Get-ChildItem -LiteralPath $Root -File -Recurse
    foreach ($f in $allFiles) {
        $relative = $f.FullName.Substring($Root.TrimEnd('\', '/').Length).TrimStart('\', '/')
        if (($f.Extension -match '^\.(dll|pyd|exe|so|dylib)$') -and
            (($f.Name -match '(?i)^(?:lib)?(?:av(?:codec|format|util)?(?:[-_.0-9]|$)|swscale|swresample|x264|x265|q?ffmpegmediaplugin)') -or
             ($relative -match '(?i)(^|[\\/])av(?:\.libs)?([\\/]|$)'))) {
            $forbiddenBinaries += $f
        }
        if ($f.FullName -like "*\_internal\*") { continue }
        if ($exts -contains $f.Extension.ToLowerInvariant()) {
            $targets += $f
        }
    }
} else {
    $settingsPath = Join-Path $Root "config\settings.json"
    if (Test-Path -LiteralPath $settingsPath) {
        $targets += Get-Item -LiteralPath $settingsPath
    }
    $presetsDir = Join-Path $Root "presets"
    if (Test-Path -LiteralPath $presetsDir) {
        $targets += Get-ChildItem -LiteralPath $presetsDir -Filter "*.json" -File -Recurse
    }
    $playlistsDir = Join-Path $Root "playlists"
    if (Test-Path -LiteralPath $playlistsDir) {
        $targets += Get-ChildItem -LiteralPath $playlistsDir -File -Recurse
    }
}

$nasNamePattern = 'TRUEN' + 'AS'
$pattern = if ($StrictShareable) { "([HJ]:[\\/]|$nasNamePattern|(?<![:\\w])(?:\\\\{2}|\\\\{4}|//)[a-z0-9][a-z0-9._-]*(?:\\\\{1,2}|/)[a-z0-9_$][a-z0-9._$-]*)" } else { "[H]:[\\/]" }
foreach ($file in $targets) {
    $matches = Select-String -LiteralPath $file.FullName -Pattern $pattern
    if ($matches) {
        $hits += $matches
    }
}

$sourceTargets = @()
if ($SourceAudit) {
    $sourceDir = Join-Path $Root "app"
    if (-not (Test-Path -LiteralPath $sourceDir -PathType Container)) {
        Write-Host "[FAIL] Source audit requested but app directory does not exist under '$Root'." -ForegroundColor Red
        exit 2
    }
    $sourceTargets = @(Get-ChildItem -LiteralPath $sourceDir -Filter "*.py" -File -Recurse)
    # Match literal UNC paths, not the standalone backslashes used by path helpers.
    $sourcePattern = '([HJ]:[\\/]|' + $nasNamePattern + '|[rRuUbBfF]{0,2}[''"](?:\\\\{2}|\\\\{4}|//)[a-z0-9][a-z0-9._-]*(?:\\\\{1,2}|/)[a-z0-9_$][a-z0-9._$-]*)'
    foreach ($file in $sourceTargets) {
        $matches = Select-String -LiteralPath $file.FullName -Pattern $sourcePattern
        if ($matches) {
            $hits += $matches
        }
    }
}

if ($hits.Count -gt 0 -or $forbiddenBinaries.Count -gt 0) {
    Write-Host ("[FAIL] Portability leaks detected under '{0}' (StrictShareable={1}, SourceAudit={2}):" -f $Root, $StrictShareable.IsPresent, $SourceAudit.IsPresent) -ForegroundColor Red
    foreach ($hit in $hits) {
        Write-Host ("  {0}:{1}: {2}" -f $hit.Path, $hit.LineNumber, $hit.Line.Trim()) -ForegroundColor Red
    }
    foreach ($binary in $forbiddenBinaries) {
        Write-Host ("  Forbidden codec binary: {0}" -f $binary.FullName) -ForegroundColor Red
    }
    exit 1
}

$label = if ($StrictShareable) { "0 development and deployment drive / personal host leaks" } else { "0 development drive leaks" }
if ($StrictShareable) { $label += "; 0 literal UNC leaks and forbidden codec binaries" }
if ($SourceAudit) { $label += "; source audit: 0 development / deployment / personal host / literal UNC leaks" }
Write-Host ("[OK] Portability check passed ({0} runtime file(s), {1} source file(s) scanned under '{2}', {3})." -f $targets.Count, $sourceTargets.Count, $Root, $label)
exit 0
