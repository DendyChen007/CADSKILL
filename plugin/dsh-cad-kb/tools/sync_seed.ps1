# Sync runtime data (%LOCALAPPDATA%\dsh-cad-kb\data) back to plugin seed data/.
# ASCII-only on purpose (Windows PowerShell 5.1 reads BOM-less .ps1 as ANSI).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\sync_seed.ps1 [-Src <dataDir>] [-Dst <seedDataDir>]
param(
  [string]$Src = (Join-Path $env:LOCALAPPDATA 'dsh-cad-kb\data'),
  [string]$Dst = (Join-Path (Split-Path $PSScriptRoot -Parent) 'data')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath (Join-Path $Src 'collections.json'))) {
  throw "Runtime data not found: $Src"
}
New-Item -ItemType Directory -Force -Path $Dst | Out-Null
robocopy $Src $Dst /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) {
  throw "robocopy failed exit=$LASTEXITCODE"
}
$files = Get-ChildItem -LiteralPath $Dst -Recurse -File
$n = ($files | Measure-Object).Count
$mb = [math]::Round((($files | Measure-Object Length -Sum).Sum) / 1MB, 1)
Write-Output "synced seed: $Dst ($n files, $mb MB)"
