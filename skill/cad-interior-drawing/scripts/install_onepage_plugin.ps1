<#
.SYNOPSIS
Install / check / uninstall the one-page multi-question ask_user_question card plugin
(dsh-ui-user-questions-onepage) shipped with the cad-interior-drawing skill.

.DESCRIPTION
Copies the bundled plugin (assets\dsh-ui-user-questions-onepage) into a DSH profile
(vendor\ and node_modules\), registers it in package.json (dependencies +
dsh.profile.bundles) and disables the built-in paged card row ui-user-questions
in cordis.patch.yml. Config files are always written as UTF-8 WITHOUT BOM
(a BOM breaks DSH config parsing). Restart DSH after install / uninstall.

This script is ASCII-only on purpose so Windows PowerShell 5.1 can read it.

.PARAMETER ProfileDir
DSH profile directory. Default: %USERPROFILE%\.dsh\profiles\desktop

.PARAMETER CheckOnly
Only report whether the plugin looks installed; exit 0 = OK, 2 = not installed.

.PARAMETER Uninstall
Remove the plugin copies and its package.json / cordis.patch.yml entries.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File install_onepage_plugin.ps1 -CheckOnly
#>
[CmdletBinding()]
param(
    [string]$ProfileDir = (Join-Path $env:USERPROFILE '.dsh\profiles\desktop'),
    [switch]$CheckOnly,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

$PluginName  = 'dsh-ui-user-questions-onepage'
$AssetDir    = Join-Path (Split-Path -Parent $PSScriptRoot) ('assets\' + $PluginName)
$PkgJson     = Join-Path $ProfileDir 'package.json'
$PatchYml    = Join-Path $ProfileDir 'cordis.patch.yml'
$VendorDir   = Join-Path $ProfileDir ('vendor\' + $PluginName)
$NMPluginDir = Join-Path $ProfileDir ('node_modules\' + $PluginName)
$MarkerStart = '# >>> ' + $PluginName + ': one-page multi-question ask_user_question card >>>'
$MarkerEnd   = '# <<< ' + $PluginName + ' <<<'

function Write-TextNoBom([string]$Path, [string]$Text) {
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Read-Text([string]$Path) {
    return [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash
}

function Test-PluginFiles([string]$Dir) {
    if (-not (Test-Path -LiteralPath $Dir)) { return $false }
    $assetClient = Join-Path $AssetDir 'lib\client.js'
    $dirClient   = Join-Path $Dir 'lib\client.js'
    if (-not (Test-Path -LiteralPath $dirClient)) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $Dir 'lib\index.js'))) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $Dir 'package.json'))) { return $false }
    $a = Get-Sha256 $assetClient
    $b = Get-Sha256 $dirClient
    return ($a -eq $b)
}

function Get-Status {
    $st = [ordered]@{}
    $st.Profile = Test-Path -LiteralPath $ProfileDir
    $st.Vendor = Test-PluginFiles $VendorDir
    $st.NodeModules = Test-PluginFiles $NMPluginDir
    $pkg = ''
    if (Test-Path -LiteralPath $PkgJson) { $pkg = Read-Text $PkgJson }
    $st.Dependency = ($pkg -match ('"' + [regex]::Escape($PluginName) + '"\s*:'))
    $st.Bundle = ($pkg -match ('"bundles"\s*:\s*\[[^\]]*"' + [regex]::Escape($PluginName) + '"'))
    $yml = ''
    if (Test-Path -LiteralPath $PatchYml) { $yml = Read-Text $PatchYml }
    $st.DisableBuiltin = ($yml -match '- id:\s*ui-user-questions\s+disabled:\s*true')
    $st.Marker = ($yml -match [regex]::Escape($MarkerStart))
    return $st
}

function Test-AllOk($st) {
    if ($st.Profile -ne $true) { return $false }
    if ($st.Vendor -ne $true) { return $false }
    if ($st.NodeModules -ne $true) { return $false }
    if ($st.Dependency -ne $true) { return $false }
    if ($st.Bundle -ne $true) { return $false }
    if ($st.DisableBuiltin -ne $true) { return $false }
    return $true
}

function Show-Status($st) {
    $map = [ordered]@{
        'profile folder'        = $st.Profile
        'vendor copy (fixed)'   = $st.Vendor
        'node_modules copy'     = $st.NodeModules
        'package.json dep'      = $st.Dependency
        'package.json bundles'  = $st.Bundle
        'disable built-in row'  = $st.DisableBuiltin
        'cordis.patch marker'   = $st.Marker
    }
    Write-Host ('Profile: ' + $ProfileDir)
    foreach ($k in $map.Keys) {
        $v = $map[$k]
        if ($v) { $label = 'OK' } else { $label = 'MISSING' }
        Write-Host ('  ' + $k.PadRight(24) + ' : ' + $label)
    }
}

function Remove-PluginDir([string]$Dir) {
    if (-not (Test-Path -LiteralPath $Dir)) { return }
    $item = Get-Item -LiteralPath $Dir -Force
    $isLink = (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
    if ($isLink) {
        Remove-Item -LiteralPath $Dir -Force
    } else {
        Remove-Item -LiteralPath $Dir -Recurse -Force
    }
}

function Install-Plugin {
    if (-not (Test-Path -LiteralPath $ProfileDir)) { throw ('DSH profile folder not found: ' + $ProfileDir) }
    if (-not (Test-Path -LiteralPath $PkgJson)) { throw ('package.json not found: ' + $PkgJson) }
    if (-not (Test-Path -LiteralPath $PatchYml)) { throw ('cordis.patch.yml not found: ' + $PatchYml) }
    if (-not (Test-Path -LiteralPath (Join-Path $AssetDir 'lib\client.js'))) { throw ('bundled plugin missing: ' + $AssetDir) }

    $stamp = Get-Date -Format 'yyyyMMddHHmmss'
    $changed = $false

    foreach ($target in @($VendorDir, $NMPluginDir)) {
        $needsCopy = $true
        if (Test-PluginFiles $target) { $needsCopy = $false }
        if ($needsCopy) {
            Remove-PluginDir $target
            New-Item -ItemType Directory -Path $target -Force | Out-Null
            Copy-Item -Path (Join-Path $AssetDir '*') -Destination $target -Recurse -Force
            $changed = $true
        }
    }

    $pkgText = Read-Text $PkgJson
    $pkgNew = $pkgText
    if (-not ($pkgNew -match ('"' + [regex]::Escape($PluginName) + '"\s*:'))) {
        $m = [regex]::Match($pkgNew, '"dependencies"\s*:\s*\{')
        if (-not $m.Success) { throw 'Cannot find top-level "dependencies" block in package.json' }
        $ins = "`r`n    `"$PluginName`": `"file:vendor/$PluginName`","
        $pkgNew = $pkgNew.Insert($m.Index + $m.Length, $ins)
    }
    if (-not ($pkgNew -match ('"bundles"\s*:\s*\[[^\]]*"' + [regex]::Escape($PluginName) + '"'))) {
        $m = [regex]::Match($pkgNew, '"bundles"\s*:\s*\[')
        if (-not $m.Success) { throw 'Cannot find "bundles" array in package.json' }
        $ins = "`r`n        `"$PluginName`","
        $pkgNew = $pkgNew.Insert($m.Index + $m.Length, $ins)
    }
    if ($pkgNew -ne $pkgText) {
        try { $null = $pkgNew | ConvertFrom-Json } catch { throw ('package.json edit would produce invalid JSON: ' + $_.Exception.Message) }
        Copy-Item -LiteralPath $PkgJson -Destination ($PkgJson + '.bak-onepage-' + $stamp) -Force
        Write-TextNoBom $PkgJson $pkgNew
        $changed = $true
    }

    $ymlText = Read-Text $PatchYml
    $ymlNew = $ymlText
    $hasDisable = ($ymlNew -match '- id:\s*ui-user-questions\s+disabled:\s*true')
    if (-not $hasDisable) {
        if (-not $ymlNew.EndsWith("`n")) { $ymlNew += "`r`n" }
        $block = @(
            $MarkerStart,
            '# Disable the built-in paged question card; this bundle replaces its composer UI.',
            '- id: ui-user-questions',
            '  disabled: true',
            $MarkerEnd
        ) -join "`r`n"
        $ymlNew = $ymlNew + $block + "`r`n"
        Copy-Item -LiteralPath $PatchYml -Destination ($PatchYml + '.bak-onepage-' + $stamp) -Force
        Write-TextNoBom $PatchYml $ymlNew
        $changed = $true
    }

    $st = Get-Status
    Show-Status $st
    if (-not (Test-AllOk $st)) { throw 'Install did not reach a healthy state; check the items marked MISSING above.' }
    if ($changed) {
        Write-Host ''
        Write-Host 'Installed. Fully quit and restart DSH (including the tray icon) to load the one-page card.'
    } else {
        Write-Host ''
        Write-Host 'Already installed; nothing changed.'
    }
}

function Uninstall-Plugin {
    if (-not (Test-Path -LiteralPath $ProfileDir)) { throw ('DSH profile folder not found: ' + $ProfileDir) }

    $stamp = Get-Date -Format 'yyyyMMddHHmmss'

    if (Test-Path -LiteralPath $PatchYml) {
        $ymlText = Read-Text $PatchYml
        $pattern = '(?s)\r?\n?' + [regex]::Escape($MarkerStart) + '.*?' + [regex]::Escape($MarkerEnd) + '\r?\n?'
        $ymlNew = [regex]::Replace($ymlText, $pattern, "`r`n")
        if ($ymlNew -ne $ymlText) {
            Copy-Item -LiteralPath $PatchYml -Destination ($PatchYml + '.bak-onepage-' + $stamp) -Force
            Write-TextNoBom $PatchYml $ymlNew
        }
    }

    if (Test-Path -LiteralPath $PkgJson) {
        $pkgText = Read-Text $PkgJson
        $lines = $pkgText -split "\r?\n"
        $kept = @($lines | Where-Object { $_ -notmatch [regex]::Escape($PluginName) })
        $pkgNew = ($kept -join "`r`n")
        if ($pkgNew -ne $pkgText) {
            try { $null = $pkgNew | ConvertFrom-Json } catch { throw ('package.json edit would produce invalid JSON: ' + $_.Exception.Message) }
            Copy-Item -LiteralPath $PkgJson -Destination ($PkgJson + '.bak-onepage-' + $stamp) -Force
            Write-TextNoBom $PkgJson $pkgNew
        }
    }

    Remove-PluginDir $VendorDir
    Remove-PluginDir $NMPluginDir

    Write-Host 'Uninstalled. Restart DSH to restore the built-in paged question card.'
}

try {
    if ($CheckOnly -and $Uninstall) {
        Write-Host 'ERROR: use either -CheckOnly or -Uninstall, not both.'
        exit 1
    }
    if ($CheckOnly) {
        $st = Get-Status
        Show-Status $st
        if (Test-AllOk $st) { exit 0 } else { exit 2 }
    }
    if ($Uninstall) {
        Uninstall-Plugin
        exit 0
    }
    Install-Plugin
    exit 0
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message)
    exit 1
}
