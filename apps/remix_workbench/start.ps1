$ErrorActionPreference = 'Stop'
$taskRoot = $PSScriptRoot
$runtimePython = 'C:/Users/39516/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
$appUrl = 'http://127.0.0.1:13214'
$alreadyRunning = $false
try {
    $response = Invoke-RestMethod -Uri ($appUrl + '/api/health') -TimeoutSec 2
    $alreadyRunning = ($response.status -eq 'running')
} catch {}
if (-not $alreadyRunning) {
    $taskData = Join-Path $taskRoot '.local'
    New-Item -ItemType Directory -Path $taskData -Force | Out-Null
    $serverScript = Join-Path $taskRoot 'server.py'
    $started = Start-Process -FilePath $runtimePython -ArgumentList @('-X','utf8',('"' + $serverScript + '"')) -WorkingDirectory $taskRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskData 'server.log') -RedirectStandardError (Join-Path $taskData 'server-error.log') -PassThru
    Set-Content -LiteralPath (Join-Path $taskData 'server.pid') -Value $started.Id
    $ready = $false
    for ($attempt=0; $attempt -lt 20; $attempt++) {
        try {
            $response = Invoke-RestMethod -Uri ($appUrl + '/api/health') -TimeoutSec 2
            if ($response.status -eq 'running') { $ready=$true; break }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw '工作台未启动，请查看 .local/server-error.log' }
}
$voiceReady = $false
try { $voiceReady = (Invoke-RestMethod 'http://127.0.0.1:13217/health' -TimeoutSec 2).service -eq 'remix-voice-input' } catch {}
if (-not $voiceReady) {
    Start-Process -FilePath $runtimePython -ArgumentList @('-X','utf8',('"' + (Join-Path $taskRoot 'voice_input_service.py') + '"')) -WorkingDirectory $taskRoot -WindowStyle Hidden
}
if ($env:REMIX_NO_BROWSER -ne '1') { Start-Process $appUrl }
Write-Output $appUrl
