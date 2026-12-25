$ErrorActionPreference = 'Stop'

$state = Join-Path $env:LOCALAPPDATA 'dsh-cad-kb'
$server = Join-Path $state 'lib\mcp-server.js'

$node = $null
$c = Get-Command node -ErrorAction SilentlyContinue
if ($c) { $node = $c.Source }
if (-not $node) {
  $cands = @(
    (Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'),
    'C:\Program Files\nodejs\node.exe',
    (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe')
  )
  foreach ($p in $cands) { if (Test-Path $p) { $node = $p; break } }
}
if (-not $node) {
  [Console]::Error.WriteLine('cad-kb: node.exe not found (install Node.js 18+ or check DSH runtime)')
  exit 1
}
if (-not (Test-Path $server)) {
  [Console]::Error.WriteLine("cad-kb: server not staged at $server")
  exit 1
}

& $node $server
exit $LASTEXITCODE
