param(
    [string]$PythonExe = "python",
    [string]$Version = "",
    [switch]$SkipTests,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Write-Step {
    param([string]$Message)
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Invoke-Checked {
    param(
        [string]$FilePath,
        [string[]]$Arguments
    )

    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed: $FilePath $($Arguments -join ' ')"
    }
}

function Copy-RequiredFile {
    param([string]$Source, [string]$Destination)
    if (-not (Test-Path -LiteralPath $Source -PathType Leaf)) {
        throw "Required release file missing: $Source"
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
}

function Find-InnoSetupCompiler {
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }

    return $null
}

# Resolve and validate the version BEFORE constructing or deleting output paths.
$SourceVersion = & $PythonExe "scripts/release_manifest.py" "version"
if ($LASTEXITCODE -ne 0) { throw "Cannot resolve application version" }
$SourceVersion = $SourceVersion.Trim()
if (-not $Version) { $Version = $SourceVersion }
if ($Version -cne $SourceVersion) {
    throw "Version must match app/src/version.py exactly: $SourceVersion"
}
$SourceCommit = & $PythonExe "scripts/release_manifest.py" "source"
if ($LASTEXITCODE -ne 0) { throw "Build from a clean, exact Git checkout" }
$SourceCommit = $SourceCommit.Trim()
Invoke-Checked -FilePath $PythonExe -Arguments @("scripts/release_manifest.py", "check-assets")

$VenvPath = Join-Path $RepoRoot ".venv-release"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
$BuildPath = Join-Path $RepoRoot "build"
$PyInstallerDist = Join-Path $RepoRoot "dist\ZONES"
$ReleaseRoot = Join-Path $RepoRoot "dist\ZONES-v$Version"
$ReleaseAppRoot = Join-Path $ReleaseRoot "app\ZONES"
$ReleaseDocsRoot = Join-Path $ReleaseRoot "docs"
$ReleaseMt4Root = Join-Path $ReleaseRoot "MQL4"
$ReleaseInstallerRoot = Join-Path $ReleaseRoot "installer"
$ReleaseZip = Join-Path $RepoRoot "dist\ZONES-v$Version.zip"
$ArtifactManifest = Join-Path $RepoRoot "dist\ZONES-v$Version-artifacts.json"

Write-Step "Cleaning previous build artifacts"
@($BuildPath, $PyInstallerDist, $ReleaseRoot, $ReleaseZip, $ArtifactManifest) | ForEach-Object {
    if (Test-Path -LiteralPath $_) {
        Remove-Item -LiteralPath $_ -Recurse -Force
    }
}

Write-Step "Creating or reusing release virtual environment"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "venv", $VenvPath)
}

Write-Step "Installing release dependencies"
Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel")
if (Test-Path -LiteralPath "requirements.txt") {
    Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "pip", "install", "-r", "requirements.txt")
}
Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "pip", "install", "-e", ".[dev,build]")

if ($SkipTests) {
    Write-Warning "Tests skipped: development-only packaging. Do not distribute or approve this candidate."
}
if (-not $SkipTests) {
    Write-Step "Running automated tests"
    Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "unittest", "discover", "-s", "tests")
}

Write-Step "Building Windows executable with PyInstaller"
Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "PyInstaller", "--clean", "--noconfirm", "ZONES.spec")

Write-Step "Creating release folder structure"
New-Item -ItemType Directory -Force -Path $ReleaseAppRoot, $ReleaseDocsRoot, $ReleaseMt4Root, $ReleaseInstallerRoot | Out-Null
Copy-Item -Path (Join-Path $PyInstallerDist "*") -Destination $ReleaseAppRoot -Recurse -Force

Write-Step "Collecting documentation"
foreach ($doc in @("README.md", "SECURITY.md", "LICENSE", "LICENSE.md")) {
    Copy-RequiredFile -Source (Join-Path $RepoRoot $doc) -Destination (Join-Path $ReleaseDocsRoot $doc)
}
Copy-Item -Path (Join-Path $RepoRoot "app\docs\*") -Destination $ReleaseDocsRoot -Recurse -Force

Write-Step "Collecting current MT4 sources (no stale compiled EA, third-party DLL, or user preset)"
$mt4Files = @(
    "Experts\ZONES.mq4",
    "Include\websocket.mqh",
    "Indicators\ZigZag.mq4"
)
foreach ($item in $mt4Files) {
    Copy-RequiredFile -Source (Join-Path $RepoRoot ("app\MQL4\" + $item)) -Destination (Join-Path $ReleaseMt4Root $item)
}
# Check the bundle before installer compilation. A failure must not create a release zip.
$StageArgs = @(
    "scripts/release_manifest.py", "stage", "--root", $ReleaseRoot,
    "--version", $Version, "--commit", $SourceCommit
)
if ($SkipTests) { $StageArgs += "--tests-skipped" }
Invoke-Checked -FilePath $VenvPython -Arguments $StageArgs

if (-not $SkipInstaller) {
    Write-Step "Building Inno Setup installer"
    $iscc = Find-InnoSetupCompiler
    if ($null -eq $iscc) {
        throw "Inno Setup 6 not found. Install it or explicitly use -SkipInstaller for a zip-only candidate."
    }
    else {
        Invoke-Checked -FilePath $iscc -Arguments @(
            "/DAppVersion=$Version",
            "/DReleaseRoot=$ReleaseRoot",
            (Join-Path $RepoRoot "installer\ZONES.iss")
        )
    }
}

Write-Step "Recording staged file checksums"
$StageArgs = @(
    "scripts/release_manifest.py", "stage", "--root", $ReleaseRoot,
    "--version", $Version, "--commit", $SourceCommit
)
if ($SkipTests) { $StageArgs += "--tests-skipped" }
Invoke-Checked -FilePath $VenvPython -Arguments $StageArgs

Write-Step "Creating release zip archive"
Compress-Archive -Path $ReleaseRoot -DestinationPath $ReleaseZip -Force
$ManifestArgs = @(
    "scripts/release_manifest.py", "artifacts", "--root", $ReleaseRoot,
    "--version", $Version, "--commit", $SourceCommit, "--archive", $ReleaseZip
)
if (-not $SkipInstaller) { $ManifestArgs += "--expect-installer" }
if ($SkipTests) { $ManifestArgs += "--tests-skipped" }
Invoke-Checked -FilePath $VenvPython -Arguments $ManifestArgs

Write-Host ""
Write-Host "Unpublished candidate complete (distribution not approved)." -ForegroundColor Green
Write-Host "Folder : $ReleaseRoot"
Write-Host "Zip    : $ReleaseZip"
Write-Host "Hashes : $ArtifactManifest"
if (-not $SkipInstaller) {
    Write-Host "Setup  : $ReleaseInstallerRoot"
}
