param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}$')]
    [string]$ReleaseVersion,
    [string]$InnoSetupCompiler = ""
)

$ErrorActionPreference = "Stop"

$InstallerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PackagingDir = Split-Path -Parent $InstallerDir
$SourceRoot = Split-Path -Parent $PackagingDir
$OutputRoot = Join-Path $PackagingDir "output"

if (-not $InnoSetupCompiler) {
    $candidatePaths = @(
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        "F:\soft\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $candidatePaths) {
        if (Test-Path -LiteralPath $candidate) {
            $InnoSetupCompiler = $candidate
            break
        }
    }
}

if (-not $InnoSetupCompiler) {
    $command = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($command) {
        $InnoSetupCompiler = $command.Source
    }
}

if (-not $InnoSetupCompiler -or -not (Test-Path -LiteralPath $InnoSetupCompiler)) {
    throw "Inno Setup compiler not found. Install Inno Setup 6, then rerun this script."
}

$ReleaseTool = Join-Path $SourceRoot "scripts\release.py"
$Revision = & python $ReleaseTool revision
if ($LASTEXITCODE -ne 0) { throw "Use a clean, committed checkout." }
$StagingRoot = Join-Path $PackagingDir ("staging\" + [guid]::NewGuid().ToString("N"))
$OutputRoot = Join-Path $OutputRoot $ReleaseVersion
if (Test-Path -LiteralPath $OutputRoot) { throw "Output version already exists: $OutputRoot" }
New-Item -ItemType Directory -Path $OutputRoot | Out-Null
Push-Location $SourceRoot
try {
    & python scripts/verify.py --install
    if ($LASTEXITCODE -ne 0) { throw "Quality checks failed." }
    & (Join-Path $PackagingDir "build-source-release.ps1") -ReleaseRoot $StagingRoot
    foreach ($Kind in @("Setup", "Update")) {
        $Script = Join-Path $InstallerDir ("SQCCLIMS_" + $Kind + ".iss")
        & $InnoSetupCompiler "/DMyAppVersion=$ReleaseVersion" "/DMyReleaseRoot=$StagingRoot" "/O$OutputRoot" $Script
        if ($LASTEXITCODE -ne 0) { throw "Installer build failed: $Kind" }
    }
    & python $ReleaseTool record $ReleaseVersion $OutputRoot $Revision
    if ($LASTEXITCODE -ne 0) { throw "Candidate manifest failed." }
    Write-Host "Candidate only, no publication: $OutputRoot"
} finally {
    Pop-Location
}
