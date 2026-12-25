# dwg2dxf.ps1 -- convert a DWG copy to DXF with GstarCAD (gcad.exe), AutoCAD (acad.exe),
# or optional ODAFileConverter.exe fallback.
#
#   - ASCII-only on purpose (Windows PowerShell 5.1 reads BOM-less .ps1 as ANSI).
#   - Works only on a copy placed in an isolated temp subfolder of WorkDir; never
#     touches the original DWG and never closes an already-open CAD window/document.
#   - CAD executable auto-detection: -CadExe argument, %CAD_EXE%, PATH,
#     AutoCAD registry AcadLocation, common install folders, optional %ODA_EXE%.
#   - WorkDir: -WorkDir argument, %CAD_WORK%, else <skill>\work (auto-created).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\dwg2dxf.ps1 -InDwg 'D:\path\in.dwg' -OutDxf 'D:\path\out.dxf'
param(
    [Parameter(Mandatory=$true)][string]$InDwg,
    [Parameter(Mandatory=$true)][string]$OutDxf,
    [string]$CadExe = '',
    [string]$WorkDir = '',
    [int]$TimeoutSec = 300
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $InDwg)) { throw "Input DWG not found: $InDwg" }
$InDwg = (Resolve-Path -LiteralPath $InDwg).Path
$OutDxf = [IO.Path]::GetFullPath($OutDxf)

if (-not $WorkDir) {
    $WorkDir = if ($env:CAD_WORK) { $env:CAD_WORK } else { Join-Path (Split-Path $PSScriptRoot -Parent) 'work' }
}
$WorkDir = [IO.Path]::GetFullPath($WorkDir)
if (-not (Test-Path -LiteralPath $WorkDir)) { New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null }

function ConvertTo-FwdPath([string]$p) { return ($p -replace '\\', '/') }
function Escape-LispString([string]$s) { return ($s -replace '\\', '/' -replace '"', '\"') }
function Quote-IfSpace([string]$s) { if ($s -match '\s') { return '"' + $s + '"' } else { return $s } }

function Find-CadExe([string]$Hint) {
    if ($Hint) {
        if (Test-Path -LiteralPath $Hint) { return (Resolve-Path -LiteralPath $Hint).Path }
        $c = Get-Command $Hint -ErrorAction SilentlyContinue
        if ($c) { return $c.Source }
    }
    if ($env:CAD_EXE -and (Test-Path -LiteralPath $env:CAD_EXE)) { return $env:CAD_EXE }
    foreach ($n in 'gcad.exe', 'acad.exe') {
        $c = Get-Command $n -ErrorAction SilentlyContinue
        if ($c) { return $c.Source }
    }
    # AutoCAD install locations (HKLM\SOFTWARE\Autodesk\AutoCAD\<release>\<product>\AcadLocation)
    $adRoot = 'HKLM:\SOFTWARE\Autodesk\AutoCAD'
    if (Test-Path $adRoot) {
        foreach ($rel in Get-ChildItem $adRoot -ErrorAction SilentlyContinue) {
            foreach ($prod in Get-ChildItem $rel.PSPath -ErrorAction SilentlyContinue) {
                $loc = (Get-ItemProperty $prod.PSPath -ErrorAction SilentlyContinue).AcadLocation
                if ($loc) {
                    $exe = Join-Path $loc 'acad.exe'
                    if (Test-Path -LiteralPath $exe) { return $exe }
                }
            }
        }
    }
    # common install roots, shallow search
    foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if (-not $root -or -not (Test-Path -LiteralPath $root)) { continue }
        foreach ($n in 'gcad.exe', 'acad.exe') {
            $hit = Get-ChildItem -Path $root -Filter $n -Recurse -Depth 3 -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($hit) { return $hit.FullName }
        }
    }
    # Optional ODAFileConverter fallback if explicitly configured via ODA_EXE
    if ($env:ODA_EXE -and (Test-Path -LiteralPath $env:ODA_EXE)) { return $env:ODA_EXE }
    return $null
}

function Wait-DxfReady([string]$Path, [string]$ErrFile, [datetime]$Deadline) {
    $last = -1
    while ((Get-Date) -lt $Deadline) {
        if ($ErrFile -and (Test-Path -LiteralPath $ErrFile)) {
            $msg = ''
            try { $msg = (Get-Content -LiteralPath $ErrFile -Raw).Trim() } catch {}
            throw "CAD failed to open input DWG: $msg"
        }
        Start-Sleep -Milliseconds 700
        if (Test-Path -LiteralPath $Path) {
            $sz = (Get-Item -LiteralPath $Path).Length
            if ($sz -gt 0 -and $sz -eq $last) { return $true }
            $last = $sz
        }
    }
    return $false
}

$cad = Find-CadExe $CadExe
if (-not $cad) {
    throw "CAD executable not found (gcad.exe / acad.exe / ODA_EXE). Pass -CadExe <path> or set CAD_EXE / ODA_EXE."
}
$cadName = [IO.Path]::GetFileName($cad).ToLowerInvariant()

$runTag = '.tmp_' + $PID + '_' + ([guid]::NewGuid().ToString('N').Substring(0, 8))
$runDir = Join-Path $WorkDir $runTag
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

$inCopy = Join-Path $runDir 'in.dwg'
$outTmp = Join-Path $runDir 'out.dxf'
$errFile = Join-Path $runDir 'open.err'
# GstarCAD per-profile Config keys (path enumerated dynamically: this file stays ASCII-only)
$gcadRegCfg = @()
try {
    $gcadProfiles = 'HKCU:\Software\Gstarsoft\GstarCAD\R20\zh-CN\Profiles'
    if (Test-Path -LiteralPath $gcadProfiles) {
        foreach ($p in Get-ChildItem -LiteralPath $gcadProfiles -ErrorAction SilentlyContinue) {
            $c = Join-Path $p.PSPath 'Config'
            if (Test-Path -LiteralPath $c) { $gcadRegCfg += $c }
        }
    }
} catch {}

try {
    Copy-Item -LiteralPath $InDwg -Destination $inCopy -Force
    $deadline = (Get-Date).AddSeconds($TimeoutSec)

    if ($cadName -match 'gcad') {
        # ---- GstarCAD: gcad.exe /b conv.scr (isolated temp folder per run) ----
        $lspPath = Join-Path $runDir 'conv.lsp'
        $scrPath = Join-Path $runDir 'conv.scr'
        $inEsc = Escape-LispString $inCopy
        $errEsc = Escape-LispString $errFile
        $outFwd = ConvertTo-FwdPath $outTmp
        $lspFwd = ConvertTo-FwdPath $lspPath
        # IMPORTANT: FILEDIA/CMDECHO are profile-saved system variables. gcad /b
        # writes them back to the user profile (registry) on exit, so a session
        # that sets FILEDIA 0 without restoring it breaks the user's Save As
        # dialog in later sessions. Always save the old values and restore them
        # before QUIT (c:DSHRESTORE below).
        $lsp = @"
(defun c:DSHCONV (/ acad docs doc2 r fp)
  (setq *dsh-old-filedia* (getvar "FILEDIA"))
  (setq *dsh-old-cmdecho* (getvar "CMDECHO"))
  (setvar "FILEDIA" 0)
  (setvar "CMDECHO" 0)
  (vl-load-com)
  (setq acad (vlax-get-acad-object))
  (setq docs (vla-get-Documents acad))
  (setq doc2 (vl-catch-all-apply 'vla-open (list docs "$inEsc")))
  (if (vl-catch-all-error-p doc2)
    (progn
      (setq fp (open "$errEsc" "w"))
      (if fp (progn (write-line (vl-catch-all-error-message doc2) fp) (close fp)))
      (princ (strcat "\nOPENERR " (vl-catch-all-error-message doc2)))
      (princ)
    )
    (progn
      (setq r (vl-catch-all-apply 'vla-Activate (list doc2)))
      (princ)
    )
  )
  (princ)
)
(defun c:DSHRESTORE ()
  (if *dsh-old-filedia* (setvar "FILEDIA" *dsh-old-filedia*))
  (if *dsh-old-cmdecho* (setvar "CMDECHO" *dsh-old-cmdecho*))
  (princ)
)
"@
        $scr = "(load `"$lspFwd`")`n(c:DSHCONV)`n_.DXFOUT`n$(Quote-IfSpace $outFwd)`n16`n(c:DSHRESTORE)`n_.QUIT`n"
        $enc = [Text.Encoding]::Default
        try {
            $cp = [Globalization.CultureInfo]::CurrentCulture.TextInfo.ANSICodePage
            if ($cp -gt 0) { $enc = [Text.Encoding]::GetEncoding($cp) }
        } catch {}
        [IO.File]::WriteAllText($lspPath, $lsp, $enc)
        [IO.File]::WriteAllText($scrPath, $scr, $enc)

        $cadArgs = @('/b', $scrPath)
        if ($scrPath -match '\s') { $cadArgs = @('/b', ('"' + $scrPath + '"')) }
        $proc = Start-Process -FilePath $cad -ArgumentList $cadArgs -PassThru
        try {
            $ok = Wait-DxfReady $outTmp $errFile $deadline
        } catch {
            if ($proc -and -not $proc.HasExited) { try { $proc.Kill() } catch {} }
            throw
        }
        if (-not $ok -or (Get-Item -LiteralPath $outTmp -ErrorAction SilentlyContinue).Length -eq 0) {
            if ($proc -and -not $proc.HasExited) { try { $proc.Kill() } catch {} }
            throw "DXF export failed (timeout or no output). Check that CAD is not busy / the input DWG is not encrypted."
        }
        if ($proc -and -not $proc.HasExited) {
            $null = $proc.WaitForExit(20000)
            if (-not $proc.HasExited) { try { $proc.Kill() } catch {} }
        }
    }
    elseif ($cadName -match 'acad') {
        # ---- AutoCAD: COM automation on the copy ----
        $before = @(Get-Process acad -ErrorAction SilentlyContinue).Count
        $app = $null
        $doc = $null
        try {
            try { $app = New-Object -ComObject AutoCAD.Application } catch { throw "Cannot create AutoCAD.Application COM object: $($_.Exception.Message)" }
            $doc = $app.Documents.Open($inCopy)
            try { $doc.Activate() } catch {}
            Start-Sleep -Milliseconds 800
            $oldFileDia = $doc.GetVariable('FILEDIA')
            $oldCmdEcho = $doc.GetVariable('CMDECHO')
            $null = $doc.SetVariable('FILEDIA', 0)
            $null = $doc.SetVariable('CMDECHO', 0)
            $outFwd = ConvertTo-FwdPath $outTmp
            $outArg = Quote-IfSpace $outFwd
            $doc.SendCommand("_.DXFOUT`n$outArg`n16`n")
            $ok = Wait-DxfReady $outTmp '' $deadline
            if (-not $ok -or (Get-Item -LiteralPath $outTmp -ErrorAction SilentlyContinue).Length -eq 0) {
                throw "DXF export failed (timeout or no output)."
            }
        }
        finally {
            # restore profile-saved system variables before closing (see gcad note above)
            if ($doc) {
                try { $doc.SetVariable('FILEDIA', $oldFileDia) } catch {}
                try { $doc.SetVariable('CMDECHO', $oldCmdEcho) } catch {}
                try { $doc.Close($false) } catch {}
            }
            if ($app -and $before -eq 0) { try { $app.Quit() } catch {} }
        }
    }
    elseif ($cadName -match 'odafileconverter') {
        # ---- Optional ODAFileConverter headless fallback ----
        $odaIn = Join-Path $runDir 'oda_in'
        $odaOut = Join-Path $runDir 'oda_out'
        New-Item -ItemType Directory -Path $odaIn -Force | Out-Null
        New-Item -ItemType Directory -Path $odaOut -Force | Out-Null
        Copy-Item -LiteralPath $inCopy -Destination (Join-Path $odaIn 'in.dwg') -Force
        $odaArgs = @($odaIn, $odaOut, 'ACAD2018', 'DXF', '0', '1', 'in.dwg')
        $proc = Start-Process -FilePath $cad -ArgumentList $odaArgs -PassThru -WindowStyle Hidden
        $remMs = [Math]::Max(5000, [int]($TimeoutSec * 1000))
        if (-not $proc.WaitForExit($remMs)) {
            try { $proc.Kill() } catch {}
            throw "ODAFileConverter timed out."
        }
        $produced = Join-Path $odaOut 'in.dxf'
        if (-not (Test-Path -LiteralPath $produced) -or (Get-Item -LiteralPath $produced).Length -eq 0) {
            throw "ODAFileConverter did not produce in.dxf."
        }
        Copy-Item -LiteralPath $produced -Destination $outTmp -Force
    }
    else {
        throw "Unsupported CAD executable: $cad (expected gcad.exe, acad.exe, or ODAFileConverter.exe)."
    }

    $dir = Split-Path -Parent $OutDxf
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    Copy-Item -LiteralPath $outTmp -Destination $OutDxf -Force
    [pscustomobject]@{ InDwg = $InDwg; OutDxf = $OutDxf; Cad = $cad; Bytes = (Get-Item -LiteralPath $OutDxf).Length }
}
finally {
    # Safety net: gcad /b can be killed before its LISP restore runs, and an absent
    # registry value behaves like FILEDIA=0 in a fresh session. Never leave the
    # profile Config at 0/absent after a conversion.
    if ($cadName -match 'gcad') {
        foreach ($c in $gcadRegCfg) {
            try {
                $fd = (Get-ItemProperty -Path $c -Name FILEDIA -ErrorAction SilentlyContinue).FILEDIA
                if ($null -eq $fd -or [int]$fd -eq 0) {
                    Set-ItemProperty -Path $c -Name FILEDIA -Value 1 -Type DWord
                }
            } catch {}
        }
    }
    if (Test-Path -LiteralPath $runDir) {
        Remove-Item -LiteralPath $runDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
