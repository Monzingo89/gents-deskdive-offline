$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
py -3.12 portable.py run --disconnected
exit $LASTEXITCODE
