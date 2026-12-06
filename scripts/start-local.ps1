param([switch]$Direct)

$ErrorActionPreference = 'Stop'
Write-Host '[Echo] Checking local runtimes...'

$projectRoot = Split-Path $PSScriptRoot -Parent
$pythonPath = if ($env:ECHO_PYTHON) { $env:ECHO_PYTHON } else { Join-Path $projectRoot '.venv/Scripts/python.exe' }
$runtimeRoot = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies'

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Missing .venv. Install the backend dependencies first.'
}

$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
$nodePath = if ($env:ECHO_NODE) { $env:ECHO_NODE } elseif ($nodeCommand) { $nodeCommand.Source } else { Join-Path $runtimeRoot 'node/bin/node.exe' }
if (-not (Test-Path -LiteralPath $nodePath)) {
    throw 'Node.js is unavailable. Install Node.js 22.12+ or 24+.'
}

$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
$npmPath = if ($npmCommand) { $npmCommand.Source } else { Join-Path $projectRoot '.venv/Scripts/npm.cmd' }
if (-not (Test-Path -LiteralPath $npmPath)) {
    if ($Direct) { throw 'npm is unavailable. Install npm before starting Echo.' }
    $npmPath = $null
}

$npmDirectory = if ($npmPath) { Split-Path $npmPath } else { Join-Path $projectRoot '.venv/Scripts' }
$env:Path = "$(Split-Path $nodePath);$npmDirectory;$(Split-Path $pythonPath);$env:Path"
$env:ECHO_PYTHON = $pythonPath
$env:ECHO_NODE = $nodePath
if (-not $env:ECHO_NPM_CLI -and (Test-Path -LiteralPath (Join-Path $projectRoot '.venv/npm/package/bin/npm-cli.js'))) {
    $env:ECHO_NPM_CLI = Join-Path $projectRoot '.venv/npm/package/bin/npm-cli.js'
}
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'

Push-Location $projectRoot
try {
    if ($Direct) {
        & $npmPath run launcher:start
    }
    else {
        Write-Host '[Echo] Starting the control window; this console closes when it is ready.'
        & $nodePath (Join-Path $projectRoot 'scripts/start-launcher.cjs') --detach
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Echo launcher exited with code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
