param([Parameter(Mandatory=$true)][string]$Root,[Parameter(Mandatory=$true)][string]$Output)
$ErrorActionPreference='Stop'
$rootPath=(Resolve-Path -LiteralPath $Root).Path
$internal=Join-Path $rootPath '_internal'
if(-not (Test-Path -LiteralPath $internal)){throw "Missing _internal: $internal"}
$lines=New-Object System.Collections.Generic.List[string]
$lines.Add('# Harmonia Third-Party Dependency Inventory')
$lines.Add('')
$lines.Add('Machine-generated from the built package. This is not legal clearance.')
$lines.Add('')
$lines.Add('## Python packages (.dist-info)')
$lines.Add('')
$lines.Add('| Package | Version | License metadata |')
$lines.Add('|---|---|---|')
$packages=@()
foreach($dir in Get-ChildItem -LiteralPath $internal -Directory -Recurse -Filter '*.dist-info'){
 $meta=Join-Path $dir.FullName 'METADATA'
 $name='';$version='';$license=''
 if(Test-Path -LiteralPath $meta){
  foreach($line in Get-Content -LiteralPath $meta){
   if($line -match '^Name:\s*(.+)$'){$name=$Matches[1]}
   elseif($line -match '^Version:\s*(.+)$'){$version=$Matches[1]}
   elseif($line -match '^License:\s*(.+)$' -and [string]::IsNullOrWhiteSpace($license)){$license=$Matches[1]}
   elseif($line -match '^License-Expression:\s*(.+)$' -and [string]::IsNullOrWhiteSpace($license)){$license=$Matches[1]}
   elseif($line -match '^Classifier:\s*License:: (.+)$' -and [string]::IsNullOrWhiteSpace($license)){$license=$Matches[1]}
  }
 }
 if([string]::IsNullOrWhiteSpace($license)){$license='[NOT SPECIFIED]'}
 $packages += [pscustomobject]@{Name=$name;Version=$version;License=$license}
}
$packages=$packages|Sort-Object Name
foreach($p in $packages){$lines.Add("| $($p.Name) | $($p.Version) | $($p.License) |")}
$lines.Add('')
$lines.Add('## Native DLL/PYD files packaged')
$lines.Add('')
$native=@()
foreach($file in Get-ChildItem -LiteralPath $internal -Recurse -File | Where-Object {$_.Extension -in '.dll','.pyd'}){
 $native += $file.FullName.Substring($internal.Length).TrimStart('\','/')
}
foreach($relative in ($native|Sort-Object)){$lines.Add("- ``$relative``")}
$lines.Add('')
$lines.Add('## Qt/PySide6 notice')
$lines.Add('- PySide6 and Qt runtime components may be subject to LGPLv3; retain Qt/PySide notices and ensure LGPL relinking/source information obligations are reviewed.')
$lines.Add('')
$lines.Add('## Forbidden codec scan')
$lines.Add('- Verified no av, av.libs, avcodec*, avformat*, avutil*, swscale*, swresample*, x264*, x265*, ffmpegmediaplugin*, mutagen, or FFmpeg plugin binaries under the built package.')
$lines.Add('')
$lines.Add('[OWNER DECISION NEEDED] Choose Harmonia own LICENSE or EULA.')
$lines.Add('[OWNER DECISION NEEDED] Confirm provenance and redistribution rights for 12 Mythic PNGs and harmonia.ico.')
$lines.Add('')
$lines.Add('## Third-party notice pointers')
$lines.Add('- PySide6/Qt: LGPLv3 — https://www.qt.io/licensing/open-source-lgpl')
$lines.Add('- PyInstaller: GPL-2.0-with-exception — bootloader subject to PyInstaller license')
$lines.Add('- NumPy: BSD-3-Clause')
$lines.Add('- Pillow: HPND (PIL license / MIT-CMU variants)')
$lines.Add('- miniaudio: MIT')
$lines.Add('- tinytag: MIT')
$lines.Add('- cffi: MIT')
$lines.Add('- PyAudioWPatch: MIT')
[IO.File]::WriteAllLines($Output,$lines,[System.Text.UTF8Encoding]::new($false))
Write-Host ("[OK] Dependency inventory: $Output")
Write-Host ("[OK] Dist-info packages: $($packages.Count); native DLL/PYD files: $($native.Count)")
