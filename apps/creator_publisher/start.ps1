$ErrorActionPreference = 'Stop'
$publisherRoot = $PSScriptRoot
$pythonExe = (Get-Command python.exe).Source
$pythonHidden = Join-Path (Split-Path -Parent $pythonExe) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonHidden)) { throw '没有找到 pythonw.exe' }
$listener = Get-NetTCPConnection -LocalPort 13228 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) {
    Start-Process -FilePath $pythonHidden -ArgumentList @('"' + (Join-Path $publisherRoot 'server.py') + '"') -WorkingDirectory $publisherRoot -WindowStyle Hidden
}
Write-Output '本机发片台：http://127.0.0.1:13228'
