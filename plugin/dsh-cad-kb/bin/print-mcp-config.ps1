param(
  [ValidateSet('all', 'json', 'toml')]
  [string]$Format = 'all'
)

# Print copy-pasteable MCP configuration snippets for Antigravity / Claude Code /
# Cursor (JSON) and Codex (TOML). ASCII-only on purpose (Windows PowerShell 5.1).

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pkgDir = Split-Path -Parent $scriptDir
$state = Join-Path $env:LOCALAPPDATA 'dsh-cad-kb'

function Find-Node {
  try {
    $cfgPath = Join-Path $state 'config.json'
    if (Test-Path -LiteralPath $cfgPath) {
      $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($cfg.nodePath -and (Test-Path -LiteralPath $cfg.nodePath)) {
        return [string]$cfg.nodePath
      }
    }
  } catch {}
  $cands = @(
    (Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'),
    'C:\Program Files\nodejs\node.exe',
    (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe')
  )
  $cmd = Get-Command node -ErrorAction SilentlyContinue
  if ($cmd) { $cands += $cmd.Source }
  foreach ($p in $cands) { if ($p -and (Test-Path -LiteralPath $p)) { return [string]$p } }
  return 'node'
}

$node = Find-Node
$stagedMcp = Join-Path $state 'lib\mcp-server.js'
$pkgMcp = Join-Path $pkgDir 'lib\mcp-server.js'
if (Test-Path -LiteralPath $stagedMcp) {
  $mcp = $stagedMcp
} else {
  $mcp = $pkgMcp
}

$nodeJson = ($node -replace '\\', '\\')
$mcpJson = ($mcp -replace '\\', '\\')
$nodeToml = ($node -replace '\\', '\\')
$mcpToml = ($mcp -replace '\\', '\\')

if ($Format -eq 'all' -or $Format -eq 'json') {
  Write-Output '# JSON (Antigravity / Claude Code / Cursor / Windsurf)'
  Write-Output '{'
  Write-Output '  "mcpServers": {'
  Write-Output '    "cad-kb": {'
  Write-Output ('      "command": "' + $nodeJson + '",')
  Write-Output ('      "args": ["' + $mcpJson + '"]')
  Write-Output '    }'
  Write-Output '  }'
  Write-Output '}'
}

if ($Format -eq 'all') {
  Write-Output ''
}

if ($Format -eq 'all' -or $Format -eq 'toml') {
  Write-Output '# TOML (Codex ~/.codex/config.toml)'
  Write-Output '[mcp_servers.cad-kb]'
  Write-Output ('command = "' + $nodeToml + '"')
  Write-Output ('args = ["' + $mcpToml + '"]')
}
