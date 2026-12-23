<#
.SYNOPSIS
    Builds the standalone Windows 11 DeviceMonitor executable with embedded build metadata.

.DESCRIPTION
    Generates deterministic build metadata (device_monitor/_build_info.py) from pyproject.toml
    and Git state (including -dirty flag and UTC build timestamp), then packages the application
    into dist/DeviceMonitor.exe using PyInstaller and app.manifest (PerMonitorV2 High-DPI).

.PARAMETER BuildNumber
    Optional explicit build number override (defaults to CI BUILD_NUMBER / Git commit count).

.PARAMETER Clean
    Removes previous build/ and dist/ directories before packaging (safely checks ReparsePoints).

.PARAMETER SkipPackage
    Generates device_monitor/_build_info.py only without invoking PyInstaller.

.EXAMPLE
    .\build.ps1 -Clean
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter()]
    [string]$BuildNumber = "",

    [Parameter()]
    [switch]$Clean,

    [Parameter()]
    [switch]$SkipPackage
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-NativeCommand {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,

        [Parameter()]
        [string[]]$Arguments = @()
    )

    Write-Verbose ("Executing: {0} {1}" -f $FilePath, ($Arguments -join " "))
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("Command '{0}' failed with exit code {1}." -f $FilePath, $LASTEXITCODE)
    }
}

function Test-ReparsePoint {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$LiteralPath
    )

    if (-not (Test-Path -LiteralPath $LiteralPath)) {
        return $false
    }
    $item = Get-Item -LiteralPath $LiteralPath -Force
    # Only block actual directory symlinks / NTFS junctions (not cloud-sync placeholders like SynologyDrive/OneDrive)
    $linkTypeProp = $item.PSObject.Properties["LinkType"]
    if ($null -ne $linkTypeProp -and $linkTypeProp.Value -in @("SymbolicLink", "Junction")) {
        return $true
    }
    return $false
}

function Remove-DirectorySafely {
    [CmdletBinding(SupportsShouldProcess = $true)]
    param(
        [Parameter(Mandatory = $true)]
        [string]$LiteralPath
    )

    if (-not (Test-Path -LiteralPath $LiteralPath)) {
        return
    }
    if (Test-ReparsePoint -LiteralPath $LiteralPath) {
        throw ("Refusing to recursively remove reparse point / junction: {0}" -f $LiteralPath)
    }
    if ($PSCmdlet.ShouldProcess($LiteralPath, "Remove build directory")) {
        Remove-Item -LiteralPath $LiteralPath -Recurse -Force
    }
}

$repoRoot = $PSScriptRoot
$generatorScript = Join-Path -Path $repoRoot -ChildPath (Join-Path -Path "scripts" -ChildPath "generate_build_info.py")
$buildInfoOutput = Join-Path -Path $repoRoot -ChildPath (Join-Path -Path "device_monitor" -ChildPath "_build_info.py")
$specPath = Join-Path -Path $repoRoot -ChildPath "device_monitor.spec"
$buildDir = Join-Path -Path $repoRoot -ChildPath "build"
$distDir = Join-Path -Path $repoRoot -ChildPath "dist"
$artifactPath = Join-Path -Path $distDir -ChildPath "DeviceMonitor.exe"

if (-not (Test-Path -LiteralPath $generatorScript)) {
    throw ("Build metadata generator not found: {0}" -f $generatorScript)
}
if (-not (Test-Path -LiteralPath $specPath)) {
    throw ("PyInstaller spec file not found: {0}" -f $specPath)
}

if ($Clean) {
    Remove-DirectorySafely -LiteralPath $buildDir
    Remove-DirectorySafely -LiteralPath $distDir
}

# 1. Generate deterministic build metadata
$genArgs = @("run", $generatorScript, "--repo-root", $repoRoot, "--output", $buildInfoOutput)
if ($BuildNumber.Trim().Length -gt 0) {
    $genArgs += @("--build-number", $BuildNumber.Trim())
}

if ($PSCmdlet.ShouldProcess($buildInfoOutput, "Generate build metadata")) {
    Write-Information "Generating device_monitor/_build_info.py..." -InformationAction Continue
    Invoke-NativeCommand -FilePath "uv" -Arguments $genArgs
}

if ($SkipPackage) {
    return [PSCustomObject]@{
        ArtifactPath  = $null
        BuildInfoFile = $buildInfoOutput
        Skipped       = $true
    }
}

# 2. Build standalone Windows 11 executable via PyInstaller
$pyinstallerArgs = @(
    "run",
    "--with", "pyinstaller",
    "pyinstaller",
    "--noconfirm",
    "--clean",
    $specPath
)

if ($PSCmdlet.ShouldProcess($artifactPath, "Package standalone Windows 11 executable")) {
    Write-Information "Packaging DeviceMonitor.exe via PyInstaller..." -InformationAction Continue
    Push-Location -LiteralPath $repoRoot
    try {
        Invoke-NativeCommand -FilePath "uv" -Arguments $pyinstallerArgs
    }
    finally {
        Pop-Location
    }

    if (-not (Test-Path -LiteralPath $artifactPath)) {
        throw ("Expected build artifact was not created: {0}" -f $artifactPath)
    }

    # Read VERSION from generated _build_info.py for versioned release filename
    $version = "0.0.0"
    if (Test-Path -LiteralPath $buildInfoOutput) {
        $match = Select-String -LiteralPath $buildInfoOutput -Pattern "^VERSION\s*=\s*'([^']+)'" | Select-Object -First 1
        if ($null -ne $match -and $match.Matches.Count -gt 0) {
            $version = $match.Matches[0].Groups[1].Value
        }
    }

    $releaseDir = Join-Path -Path $distDir -ChildPath ("v{0}" -f $version)
    if (-not (Test-Path -LiteralPath $releaseDir)) {
        New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null
    }

    $releaseFileName = ("DeviceMonitor-v{0}-win64.exe" -f $version)
    $releaseArtifactPath = Join-Path -Path $releaseDir -ChildPath $releaseFileName
    Copy-Item -LiteralPath $artifactPath -Destination $releaseArtifactPath -Force

    $hashObj = Get-FileHash -LiteralPath $releaseArtifactPath -Algorithm SHA256
    $checksumFileName = ("{0}.sha256" -f $releaseFileName)
    $checksumPath = Join-Path -Path $releaseDir -ChildPath $checksumFileName
    $checksumLine = ("{0}  {1}" -f $hashObj.Hash.ToLowerInvariant(), $releaseFileName)
    Set-Content -LiteralPath $checksumPath -Value $checksumLine -Encoding ASCII

    # Also build portable ZIP archive (DeviceMonitor.exe + LICENSE + README.md) + SHA-256
    $portableZipName = ("DeviceMonitor-v{0}-win64-portable.zip" -f $version)
    $portableZipPath = Join-Path -Path $releaseDir -ChildPath $portableZipName
    $stagingDir = Join-Path -Path $releaseDir -ChildPath "_portable_staging"
    if (Test-Path -LiteralPath $stagingDir) {
        Remove-DirectorySafely -LiteralPath $stagingDir
    }
    New-Item -ItemType Directory -Path $stagingDir -Force | Out-Null
    try {
        Copy-Item -LiteralPath $artifactPath -Destination (Join-Path -Path $stagingDir -ChildPath "DeviceMonitor.exe") -Force
        foreach ($docName in @("LICENSE", "README.md")) {
            $docSrc = Join-Path -Path $repoRoot -ChildPath $docName
            if (Test-Path -LiteralPath $docSrc) {
                Copy-Item -LiteralPath $docSrc -Destination (Join-Path -Path $stagingDir -ChildPath $docName) -Force
            }
        }
        if (Test-Path -LiteralPath $portableZipPath) {
            Remove-Item -LiteralPath $portableZipPath -Force
        }
        Compress-Archive -Path (Join-Path -Path $stagingDir -ChildPath "*") -DestinationPath $portableZipPath -CompressionLevel Optimal
    }
    finally {
        Remove-DirectorySafely -LiteralPath $stagingDir
    }

    $zipHashObj = Get-FileHash -LiteralPath $portableZipPath -Algorithm SHA256
    $zipChecksumPath = Join-Path -Path $releaseDir -ChildPath ("{0}.sha256" -f $portableZipName)
    Set-Content -LiteralPath $zipChecksumPath -Value ("{0}  {1}" -f $zipHashObj.Hash.ToLowerInvariant(), $portableZipName) -Encoding ASCII

    $artifactItem = Get-Item -LiteralPath $artifactPath
    [PSCustomObject]@{
        Version             = $version
        ArtifactPath        = $artifactItem.FullName
        ReleaseArtifactPath = $releaseArtifactPath
        ChecksumFile        = $checksumPath
        PortableZipPath     = $portableZipPath
        PortableZipChecksum = $zipChecksumPath
        Sha256              = $hashObj.Hash.ToLowerInvariant()
        SizeMB              = [Math]::Round($artifactItem.Length / 1MB, 2)
        BuildInfoFile       = $buildInfoOutput
        Skipped             = $false
    }
}
