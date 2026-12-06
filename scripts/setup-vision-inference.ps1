param(
    [string]$ModelRoot = 'D:\develop\model',
    [switch]$DownloadQwen,
    [switch]$DownloadKV,
    [switch]$DownloadUITars,
    [switch]$EnableNF4,
    [switch]$EnableDesktop,
    [ValidateSet('http', 'hf-xet')][string]$DownloadTransport = 'http',
    [string]$PythonExecutable,
    [switch]$BootstrapOnly
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$projectVenvConfig = Join-Path $projectRoot '.venv/pyvenv.cfg'
$inferenceRoot = Join-Path $ModelRoot 'echo-vision'
$runtimeRoot = Join-Path $inferenceRoot 'runtime'
$runtimePython = Join-Path $runtimeRoot 'Scripts/python.exe'
$taskTemp = Join-Path $inferenceRoot 'tmp'
$wheelDirectory = Join-Path $inferenceRoot 'wheels'
$reportRoot = Join-Path $projectRoot 'output/vision-benchmark'
$savedTemp = $env:TEMP
$savedTmp = $env:TMP

function Invoke-CheckedPython {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python operation failed (exit $LASTEXITCODE). See the error immediately above."
    }
}

function Resolve-BootstrapPython {
    if ($PythonExecutable) {
        $candidate = $PythonExecutable
    } elseif (Test-Path -LiteralPath $projectVenvConfig) {
        # A repository executable can inherit a Low integrity label on Windows.
        # Running that venv redirector lowers the child even in a normal terminal.
        # Create the new venv with its original base interpreter instead.
        $entry = Get-Content -LiteralPath $projectVenvConfig |
            Where-Object { $_ -match '^executable\s*=' } | Select-Object -First 1
        if ($entry) {
            $candidate = ($entry -split '=', 2)[1].Trim()
        }
    }
    if (-not $candidate -or -not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        throw 'Base Python was not found. Pass -PythonExecutable with the absolute path to a trusted Python installation.'
    }
    return (Resolve-Path -LiteralPath $candidate).Path
}

try {
    $bootstrapPython = Resolve-BootstrapPython
    Write-Host "[vision] Base Python: $bootstrapPython"
    foreach ($directory in @($inferenceRoot, $taskTemp, $wheelDirectory, $reportRoot)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    $env:TEMP = $taskTemp
    $env:TMP = $taskTemp
    if (-not (Test-Path -LiteralPath $runtimePython)) {
        Invoke-CheckedPython -Executable $bootstrapPython -Arguments @('-m', 'venv', $runtimeRoot)
    }
    if ($BootstrapOnly) {
        Invoke-CheckedPython -Executable $runtimePython -Arguments @(
            '-c', "import sys; print('[vision] Isolated Python: ' + sys.executable)"
        )
        return
    }
    Write-Host "[vision] Installing isolated CUDA runtime: $runtimeRoot"
    $cachedTorchWheel = Join-Path $wheelDirectory 'torch-2.9.1+cu128-cp312-cp312-win_amd64.whl'
    $torchRequirement = 'torch==2.9.1+cu128'
    if (Test-Path -LiteralPath $cachedTorchWheel -PathType Leaf) {
        $torchRequirement = $cachedTorchWheel
        Write-Host '[vision] Reusing downloaded Torch wheel.'
    }
    Invoke-CheckedPython -Executable $runtimePython -Arguments @(
        '-m', 'pip', 'install', '--disable-pip-version-check', '--no-cache-dir',
        '--find-links', $wheelDirectory, $torchRequirement, 'torchvision==0.24.1+cu128',
        '--index-url', 'https://download.pytorch.org/whl/cu128'
    )
    Invoke-CheckedPython -Executable $runtimePython -Arguments @(
        '-m', 'pip', 'install', '--disable-pip-version-check', '--no-cache-dir',
        '-r', (Join-Path $projectRoot 'vision_benchmark/requirements-inference.txt')
    )
    if ($EnableNF4) {
        Invoke-CheckedPython -Executable $runtimePython -Arguments @(
            '-m', 'pip', 'install', '--disable-pip-version-check', '--no-cache-dir', '--no-deps',
            '-r', (Join-Path $projectRoot 'vision_benchmark/requirements-nf4.txt')
        )
        Invoke-CheckedPython -Executable $runtimePython -Arguments @('-m', 'pip', 'check')
    }
    if ($EnableDesktop) {
        Invoke-CheckedPython -Executable $runtimePython -Arguments @(
            '-m', 'pip', 'install', '--no-deps', '--cache-dir', (Join-Path $inferenceRoot 'cache/pip'),
            '-r', (Join-Path $projectRoot 'vision_benchmark/requirements-desktop.txt')
        )
        Invoke-CheckedPython -Executable $runtimePython -Arguments @('-m', 'pip', 'check')
    }
    if ($DownloadTransport -eq 'hf-xet' -and ($DownloadQwen -or $DownloadKV -or $DownloadUITars)) {
        Invoke-CheckedPython -Executable $runtimePython -Arguments @(
            '-m', 'pip', 'install', '--disable-pip-version-check', '--no-cache-dir',
            '-r', (Join-Path $projectRoot 'vision_benchmark/requirements-download.txt')
        )
    }
    $models = @(
        @{ Id = 'qwen'; Directory = 'Qwen3-VL-4B-Instruct'; Download = $DownloadQwen },
        @{ Id = 'kv'; Directory = 'KV-Ground-4B-BaseQw3vl'; Download = $DownloadKV },
        @{ Id = 'uitars'; Directory = 'UI-TARS-1.5-7B'; Download = $DownloadUITars }
    )
    if ($EnableNF4) {
        $models += @{ Id = 'uitars-nf4'; Directory = 'UI-TARS-1.5-7B'; Download = $false }
    }
    foreach ($model in $models) {
        $deployment = Get-Content -LiteralPath (Join-Path $projectRoot ("vision_benchmark/deployment.$($model.Id).example.json")) -Raw | ConvertFrom-Json
        $deployment.model_directory = Join-Path $ModelRoot $model.Directory
        $deploymentPath = Join-Path $reportRoot ("deployment.$($model.Id).local.json")
        [IO.File]::WriteAllText($deploymentPath, ($deployment | ConvertTo-Json -Depth 10), [Text.UTF8Encoding]::new($false))
        if ($model.Download) {
            Push-Location $projectRoot
            try {
                Invoke-CheckedPython -Executable $runtimePython -Arguments @(
                    '-m', 'vision_benchmark', 'download', '--deployment', $deploymentPath,
                    '--transport', $DownloadTransport,
                    '--output', (Join-Path $reportRoot ("$($model.Id)-download.json"))
                )
            } finally { Pop-Location }
        }
        Write-Host "[vision] Configuration: $deploymentPath"
        Write-Host "[vision] Weights: $($deployment.model_directory)"
    }
} finally {
    $env:TEMP = $savedTemp
    $env:TMP = $savedTmp
}
