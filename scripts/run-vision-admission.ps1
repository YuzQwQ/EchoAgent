param(
    [Parameter(Mandatory = $true)][string]$Deployment,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z0-9-]+$')][string]$ReportPrefix,
    [string]$ModelRoot = 'D:\develop\model',
    [ValidateRange(1024, 65535)][int]$Port = 8397,
    [ValidateRange(1, 10)][int]$Repeats = 3
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimePython = Join-Path $ModelRoot 'echo-vision/runtime/Scripts/python.exe'
$deploymentPath = (Resolve-Path -LiteralPath $Deployment).Path
$reportRoot = Join-Path $projectRoot 'output/vision-benchmark'
New-Item -ItemType Directory -Path $reportRoot -Force | Out-Null
$loadEvidence = Join-Path $reportRoot ($ReportPrefix + '-load.json')
$admissionReport = Join-Path $reportRoot ($ReportPrefix + '-admission.json')
if (-not (Test-Path -LiteralPath $runtimePython -PathType Leaf)) { throw 'Isolated runtime is missing.' }
if ((Test-Path -LiteralPath $loadEvidence) -or (Test-Path -LiteralPath $admissionReport)) {
    throw 'Reports already exist. Use a new ReportPrefix to preserve earlier evidence.'
}
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw 'Port is already occupied. No existing process will be stopped.'
}
$modelArgs = @('-m', 'vision_benchmark', 'serve', '--deployment', ('"' + $deploymentPath + '"'),
               '--port', [string]$Port, '--output', ('"' + $loadEvidence + '"'))
$ownedServer = Start-Process -FilePath $runtimePython -ArgumentList $modelArgs -WorkingDirectory $projectRoot `
    -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $reportRoot ($ReportPrefix + '-server.stdout.log')) `
    -RedirectStandardError (Join-Path $reportRoot ($ReportPrefix + '-server.stderr.log'))
try {
    $ready = $false
    $startupDeadline = (Get-Date).AddMinutes(5)
    while (-not $ready -and (Get-Date) -lt $startupDeadline) {
        $ownedServer.Refresh()
        if ($ownedServer.HasExited) { throw 'Owned server exited. See the typed load report and server logs.' }
        try {
            $health = Invoke-RestMethod -Uri ("http://127.0.0.1:$Port/health") -TimeoutSec 2
            $ready = $health.status -eq 'ready'
        } catch { }
        if (-not $ready) { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'Server startup timed out. This does not by itself establish OOM.' }
    Push-Location $projectRoot
    try {
        & $runtimePython -m vision_benchmark admit --deployment $deploymentPath --port $Port --repeats $Repeats `
            --output $admissionReport > (Join-Path $reportRoot ($ReportPrefix + '-admission.stdout.log')) 2>&1
        $admissionExit = $LASTEXITCODE
    } finally { Pop-Location }
    $result = Get-Content -LiteralPath $admissionReport -Raw | ConvertFrom-Json
    [PSCustomObject]@{
        status = $result.status
        image_request_succeeded = $result.image_request_succeeded
        debug_grounding_hits = $result.debug_grounding_hits
        debug_grounding_trials = $result.debug_grounding_trials
        failure_count = $result.failure_count
        warm_timing = $result.warm_success_timing
    } | ConvertTo-Json -Depth 5
    if ($admissionExit -ne 0) { throw 'Synthetic admission failed. All trials are retained in the report.' }
} finally {
    $ownedServer.Refresh()
    if (-not $ownedServer.HasExited) {
        # Only the process tree created here, including the Windows venv redirector child.
        & taskkill.exe /PID $ownedServer.Id /T /F | Out-Null
    }
}
