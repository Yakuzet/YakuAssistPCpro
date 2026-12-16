param(
    [string]$Python = "",
    [switch]$Portable,
    [switch]$Zip,
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $Python) {
    $venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { $Python = $venvPy } else { $Python = "python" }
}
Write-Host "Python: $Python"

if (-not $SkipInstall) {
    & $Python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
}

foreach ($d in @("build", "dist\YakuAssistPCpro")) {
    if (Test-Path $d) { Remove-Item -Recurse -Force $d }
}

& $Python -m PyInstaller --noconfirm --clean yakupc.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$out = Join-Path $PSScriptRoot "dist\YakuAssistPCpro"
if (-not (Test-Path (Join-Path $out "YakuAssistPCpro.exe"))) { throw "Build output missing" }

if ($Portable) {
    $data = Join-Path $out "data"
    New-Item -ItemType Directory -Force $data | Out-Null
    New-Item -ItemType File -Force (Join-Path $data ".portable") | Out-Null
    Write-Host "Portable mode enabled: data is stored next to the exe"
}

if ($Zip) {
    $zipPath = Join-Path $PSScriptRoot "dist\YakuAssistPCpro-win64.zip"
    if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
    Compress-Archive -Path $out -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "Archive: $zipPath"
}

$size = (Get-ChildItem $out -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host ("Built {0} ({1:N0} MB)" -f $out, $size)
