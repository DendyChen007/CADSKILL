param(
  [int]$Port = 51234,
  [switch]$NoBrowser
)

# Start (or reuse) the local CAD KB search service and open it in a standalone
# browser window. ASCII-only on purpose: Windows PowerShell 5.1 reads
# BOM-less scripts using the ANSI code page, so non-ASCII text here would break.

$ErrorActionPreference = 'Stop'
$state = Join-Path $env:LOCALAPPDATA 'dsh-cad-kb'
$APP_ID = 'dsh-cad-kb-search'

function Write-LauncherLog([string]$message) {
  try {
    Add-Content -LiteralPath (Join-Path $state 'launcher.log') -Value ((Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + ' ' + $message) -Encoding UTF8
  } catch {
  }
}

function Fail([string]$message) {
  Write-LauncherLog ('ERROR ' + $message)
  try {
    $shell = New-Object -ComObject WScript.Shell
    $shell.Popup($message, 15, 'CAD KB Search', 16) | Out-Null
  } catch {
  }
  exit 1
}

function Get-Json([string]$url, [int]$timeoutMs = 800) {
  try {
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.Method = 'GET'
    $req.Timeout = $timeoutMs
    $req.ReadWriteTimeout = $timeoutMs
    $req.Proxy = $null
    $resp = $req.GetResponse()
    try {
      $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)
      $text = $reader.ReadToEnd()
      $reader.Close()
    } finally {
      $resp.Close()
    }
    return ($text | ConvertFrom-Json)
  } catch {
    return $null
  }
}

function Get-ListeningPortSet {
  $set = @{}
  try {
    $conns = Get-NetTCPConnection -State Listen -ErrorAction Stop
    foreach ($c in $conns) { $set[[int]$c.LocalPort] = $true }
    return $set
  } catch {
  }
  try {
    $lines = & "$env:SystemRoot\System32\netstat.exe" -ano -p TCP 2>$null
    foreach ($line in $lines) {
      if ($line -match '^\s*TCP\s+\S+:(\d+)\s+\S+\s+LISTENING') {
        $set[[int]$Matches[1]] = $true
      }
    }
  } catch {
  }
  return $set
}

function Find-Node {
  try {
    $cfgPath = Join-Path $state 'config.json'
    if (Test-Path -LiteralPath $cfgPath) {
      $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($cfg.nodePath -and (Test-Path -LiteralPath $cfg.nodePath)) {
        return [string]$cfg.nodePath
      }
    }
  } catch {
  }
  $cands = New-Object System.Collections.ArrayList
  [void]$cands.Add((Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'))
  [void]$cands.Add('C:\Program Files\nodejs\node.exe')
  [void]$cands.Add((Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe'))
  $cmd = Get-Command node -ErrorAction SilentlyContinue
  if ($cmd) { [void]$cands.Add($cmd.Source) }
  foreach ($p in $cands) {
    if ($p -and (Test-Path -LiteralPath $p)) { return [string]$p }
  }
  return $null
}

function Post-Quit([int]$port, [int]$timeoutMs = 1500) {
  try {
    $req = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$port/api/quit")
    $req.Method = 'POST'
    $req.Headers.Add('X-DSH-CAD-KB', '1')
    $req.ContentLength = 0
    $req.Timeout = $timeoutMs
    $req.ReadWriteTimeout = $timeoutMs
    $req.Proxy = $null
    $resp = $req.GetResponse()
    $resp.Close()
    return $true
  } catch {
    return $false
  }
}

function Get-ExpectedVersion {
  try {
    $cfgPath = Join-Path $state 'config.json'
    if (Test-Path -LiteralPath $cfgPath) {
      $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($cfg.version) { return [string]$cfg.version }
    }
  } catch {
  }
  return ''
}

function Find-OurService([int]$from, [int]$to, [string]$expectedVer = '') {
  $listening = Get-ListeningPortSet
  for ($p = $from; $p -le $to; $p++) {
    if (-not $listening.ContainsKey([int]$p)) { continue }
    $st = Get-Json ("http://127.0.0.1:$p/api/status") 700
    if ($st -and $st.app -eq $APP_ID) {
      if ($expectedVer -and $st.version -ne $expectedVer) {
        Write-LauncherLog ("stopping stale service on port " + $p + " (running=" + $st.version + " expected=" + $expectedVer + ")")
        $null = Post-Quit $p
        for ($w = 0; $w -lt 20; $w++) {
          Start-Sleep -Milliseconds 150
          $chk = Get-Json ("http://127.0.0.1:$p/api/status") 300
          if (-not $chk) { break }
        }
        continue
      }
      return $p
    }
  }
  return 0
}

function Find-FreePort([int]$from, [int]$to) {
  $listening = Get-ListeningPortSet
  for ($p = $from; $p -le $to; $p++) {
    if (-not $listening.ContainsKey([int]$p)) { return $p }
  }
  return 0
}

if (-not (Test-Path -LiteralPath $state)) {
  Fail ("State folder not found: " + $state + ". Start DSH once so the cad-kb plugin can stage its files.")
}

function Focus-ExistingWindow([string]$titlePart) {
  if (-not $titlePart) { return $false }
  try {
    if (-not ('DshCadKbWinFocus' -as [type])) {
      $code = @'
using System;
using System.Text;
using System.Runtime.InteropServices;

public static class DshCadKbWinFocus {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
  [DllImport("user32.dll")] public static extern int GetWindowTextLengthW(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);

  public static IntPtr FindByTitle(string needle) {
    IntPtr found = IntPtr.Zero;
    EnumWindows(delegate(IntPtr hWnd, IntPtr lParam) {
      if (!IsWindowVisible(hWnd)) return true;
      int len = GetWindowTextLengthW(hWnd);
      if (len <= 0) return true;
      var sb = new StringBuilder(len + 1);
      GetWindowTextW(hWnd, sb, sb.Capacity);
      string t = sb.ToString();
      if (t.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0) {
        found = hWnd;
        return false;
      }
      return true;
    }, IntPtr.Zero);
    return found;
  }

  public static bool Focus(string needle) {
    IntPtr hWnd = FindByTitle(needle);
    if (hWnd == IntPtr.Zero) return false;
    if (IsIconic(hWnd)) ShowWindow(hWnd, 9);
    else ShowWindow(hWnd, 5);
    return SetForegroundWindow(hWnd);
  }
}
'@
      Add-Type -TypeDefinition $code -Language CSharp -ErrorAction Stop | Out-Null
    }
    return [DshCadKbWinFocus]::Focus($titlePart)
  } catch {
    Write-LauncherLog ('focus helper skipped: ' + $_.Exception.Message)
    return $false
  }
}

$maxPort = $Port + 20
$expectedVer = Get-ExpectedVersion
$targetPort = Find-OurService $Port $maxPort $expectedVer
$reusedService = $false
if ($targetPort -gt 0) {
  $reusedService = $true
  Write-LauncherLog ("reusing service on port " + $targetPort)
} else {
  $node = Find-Node
  if (-not $node) {
    Fail 'node.exe not found. Install Node.js 18+ or run DSH once with its bundled runtime.'
  }
  $server = Join-Path $state 'app\server.mjs'
  if (-not (Test-Path -LiteralPath $server)) {
    Fail ("Search app is not staged at " + $server + ". Restart DSH so the cad-kb plugin can update its files.")
  }
  $started = $false
  $nextPort = $Port
  for ($attempt = 0; $attempt -lt 3 -and -not $started; $attempt++) {
    $targetPort = Find-FreePort $nextPort $maxPort
    if ($targetPort -le 0) { break }
    $argLine = '"' + $server + '" --port ' + $targetPort
    Write-LauncherLog ("starting service port=" + $targetPort + " node=" + $node)
    Start-Process -FilePath $node -ArgumentList $argLine -WorkingDirectory $state -WindowStyle Hidden
    for ($i = 0; $i -lt 80; $i++) {
      Start-Sleep -Milliseconds 150
      $st = Get-Json ("http://127.0.0.1:$targetPort/api/status") 600
      if ($st -and $st.app -eq $APP_ID) { $started = $true; break }
    }
    if (-not $started) {
      Write-LauncherLog ("service failed to start on port " + $targetPort + ", trying next port")
      $nextPort = $targetPort + 1
    }
  }
  if (-not $started) {
    Fail ("Search service did not start. See " + (Join-Path $state 'app.log') + " and launcher.log.")
  }
}

if ($NoBrowser) {
  Write-LauncherLog ("ready (no browser requested) port=" + $targetPort)
  exit 0
}

if ($reusedService) {
  $winTitle = -join ([char[]](0x89C4, 0x8303, 0x56FE, 0x96C6, 0x641C, 0x7D22))
  if (Focus-ExistingWindow $winTitle) {
    Write-LauncherLog ("focused existing window for port=" + $targetPort)
    exit 0
  }
}

$url = "http://127.0.0.1:$targetPort/"
$edges = New-Object System.Collections.ArrayList
if ($env:ProgramFiles) { [void]$edges.Add((Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe')) }
if (${env:ProgramFiles(x86)}) { [void]$edges.Add((Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe')) }
if ($env:LOCALAPPDATA) { [void]$edges.Add((Join-Path $env:LOCALAPPDATA 'Microsoft\Edge\Application\msedge.exe')) }
foreach ($edge in $edges) {
  if ($edge -and (Test-Path -LiteralPath $edge)) {
    Start-Process -FilePath $edge -ArgumentList @("--app=$url", '--window-size=1300,860') -WindowStyle Normal
    exit 0
  }
}
# Fallback: default browser tab.
Start-Process $url -WindowStyle Normal
exit 0
