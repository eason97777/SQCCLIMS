param(
    [string]$ReleaseRoot = (Join-Path $PSScriptRoot "staging\SQCCLIMS")
)
$ErrorActionPreference = "Stop"
$SourceRoot = Split-Path -Parent $PSScriptRoot
& python (Join-Path $SourceRoot "scripts\release.py") stage $ReleaseRoot
if ($LASTEXITCODE -ne 0) { throw "Source packaging failed." }
Write-Host "Source release staged in $ReleaseRoot"
