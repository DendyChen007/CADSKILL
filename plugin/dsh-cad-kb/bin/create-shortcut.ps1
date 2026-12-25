$ErrorActionPreference = 'Stop'

# Create or refresh the desktop shortcut for the local search app.
# ASCII-only on purpose; the shortcut name is built from Unicode code points:
# U+89C4 U+8303 U+56FE U+96C6 U+641C U+7D22 ("Guan Fan Tu Ji Sou Suo").

$state = Join-Path $env:LOCALAPPDATA 'dsh-cad-kb'
$launcher = Join-Path $state 'bin\open-search.ps1'
$wrapper = Join-Path $state 'bin\open-search.vbs'
if (-not (Test-Path -LiteralPath $launcher)) { exit 1 }
if (-not (Test-Path -LiteralPath $wrapper)) { exit 1 }

$desktop = $env:DSH_CAD_KB_DESKTOP
if (-not $desktop) { $desktop = [Environment]::GetFolderPath('Desktop') }
if (-not $desktop -or -not (Test-Path -LiteralPath $desktop)) { exit 1 }

$shortcutName = -join ([char[]](0x89C4, 0x8303, 0x56FE, 0x96C6, 0x641C, 0x7D22))
$lnkPath = Join-Path $desktop ($shortcutName + '.lnk')
$wscript = Join-Path $env:SystemRoot 'System32\wscript.exe'
$argLine = '//B //Nologo "' + $wrapper + '"'

$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnkPath)
$sc.TargetPath = $wscript
$sc.Arguments = $argLine
$sc.WorkingDirectory = $state
$sc.WindowStyle = 1
$sc.Description = 'Local CAD standards and atlas search'

$icon = $null
$ownIcon = Join-Path $state 'app\favicon.ico'
if (Test-Path -LiteralPath $ownIcon) {
  $icon = $ownIcon
} elseif ($env:ProgramFiles) {
  $p = Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'
  if (Test-Path -LiteralPath $p) { $icon = $p }
}
if (-not $icon -and ${env:ProgramFiles(x86)}) {
  $p = Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'
  if (Test-Path -LiteralPath $p) { $icon = $p }
}
if ($icon) {
  $sc.IconLocation = $icon + ',0'
} else {
  $sc.IconLocation = (Join-Path $env:SystemRoot 'System32\shell32.dll') + ',50'
}
$sc.Save()
try {
  $utf8 = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $state 'shortcut.txt'), $lnkPath, $utf8)
} catch {
}
Write-Output $lnkPath
exit 0
