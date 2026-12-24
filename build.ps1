<#
.SYNOPSIS
    Builds the standalone Windows 11 DeviceMonitor executable with embedded build metadata.

.DESCRIPTION
    Generates deterministic build metadata (device_monitor/_build_info.py) from pyproject.toml
    and Git state (including -dirty flag and UTC build timestamp), then packages the application
    into a portable Windows 11 bundle using Nuitka (--standalone, default) or PyInstaller.

.PARAMETER BuildNumber
    Optional explicit build number override (defaults to CI BUILD_NUMBER / Git commit count).

.PARAMETER Packager
    Packaging backend to use: 'Nuitka' (default, compiles to native C/MSVC) or 'PyInstaller'.

.PARAMETER Clean
    Removes previous build/ and dist/ directories before packaging (safely checks ReparsePoints).

.PARAMETER SkipPackage
    Generates device_monitor/_build_info.py only without invoking the packager.

.EXAMPLE
    .\build.ps1 -Clean
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter()]
    [string]$BuildNumber = "",

    [Parameter()]
    [ValidateSet("Nuitka", "PyInstaller")]
    [string]$Packager = "Nuitka",

    [Parameter()]
    [switch]$Clean,

    [Parameter()]
    [switch]$SkipPackage
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Format-NativeOption {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Flag,

        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    if ($PSVersionTable.PSVersion.Major -lt 7 -and $Value -match '\s') {
        return ('{0}="{1}"' -f $Flag, $Value)
    }
    return ('{0}={1}' -f $Flag, $Value)
}

function Build-PortableLauncher {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot,

        [Parameter(Mandatory = $true)]
        [string]$OutputExe,

        [Parameter(Mandatory = $true)]
        [string]$WinFileVersion
    )

    $launcherC = Join-Path -Path $RepoRoot -ChildPath (Join-Path -Path "scripts" -ChildPath "launcher.c")
    $launcherRc = Join-Path -Path $RepoRoot -ChildPath (Join-Path -Path "scripts" -ChildPath "launcher.rc")
    if (-not (Test-Path -LiteralPath $launcherC) -or -not (Test-Path -LiteralPath $launcherRc)) {
        return $false
    }

    $verCsv = ($WinFileVersion -replace '\.', ',')
    $workDir = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath ("dm_launcher_" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $workDir -Force | Out-Null
    try {
        # 1. Prefer MSVC (preinstalled on GitHub Actions windows-latest)
        $vswhere = Join-Path -Path ${env:ProgramFiles(x86)} -ChildPath "Microsoft Visual Studio\Installer\vswhere.exe"
        $vcvars = $null
        if ($vswhere -and (Test-Path -LiteralPath $vswhere)) {
            $vsPath = (& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1)
            if ($vsPath) {
                $candidate = Join-Path -Path $vsPath -ChildPath "VC\Auxiliary\Build\vcvars64.bat"
                if (Test-Path -LiteralPath $candidate) {
                    $vcvars = $candidate
                }
            }
        }

        $assetsDir = Join-Path -Path $RepoRoot -ChildPath "assets"

        if ($vcvars) {
            Write-Information "Compiling native portable launcher via MSVC..." -InformationAction Continue
            $resFile = Join-Path -Path $workDir -ChildPath "launcher.res"
            $objFile = Join-Path -Path $workDir -ChildPath "launcher.obj"
            $batchFile = Join-Path -Path $workDir -ChildPath "build_launcher.cmd"
            $batchContent = @(
                "@echo off",
                ('call "{0}" >nul || exit /b 1' -f $vcvars),
                ('rc /nologo /i "{0}" /d APP_VER_CSV={1} /d APP_VER_RAW={2} /fo "{3}" "{4}" || exit /b 1' -f $assetsDir, $verCsv, $WinFileVersion, $resFile, $launcherRc),
                ('cl /nologo /O2 /MT /W3 /Fo"{0}" /Fe"{1}" "{2}" "{3}" user32.lib /link /SUBSYSTEM:WINDOWS || exit /b 1' -f $objFile, $OutputExe, $launcherC, $resFile)
            ) -join "`r`n"
            Set-Content -LiteralPath $batchFile -Value $batchContent -Encoding Ascii
            & cmd.exe /c $batchFile
            if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $OutputExe)) {
                return $true
            }
            throw ("MSVC launcher compilation failed with exit code {0}." -f $LASTEXITCODE)
        }

        # 2. Fallback: MinGW64 gcc/windres (from PATH or Nuitka download cache)
        $gccCmd = Get-Command gcc.exe -ErrorAction SilentlyContinue
        $windresCmd = Get-Command windres.exe -ErrorAction SilentlyContinue
        if ($null -eq $gccCmd -or $null -eq $windresCmd) {
            $nuitkaGccCache = Join-Path -Path $env:LOCALAPPDATA -ChildPath "Nuitka\Nuitka\Cache\downloads\gcc"
            if (Test-Path -LiteralPath $nuitkaGccCache) {
                $foundGcc = Get-ChildItem -LiteralPath $nuitkaGccCache -Filter "gcc.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($foundGcc) {
                    $binDir = $foundGcc.DirectoryName
                    $gccPath = $foundGcc.FullName
                    $windresPath = Join-Path -Path $binDir -ChildPath "windres.exe"
                    if (Test-Path -LiteralPath $windresPath) {
                        $gccCmd = [PSCustomObject]@{ Source = $gccPath }
                        $windresCmd = [PSCustomObject]@{ Source = $windresPath }
                    }
                }
            }
        }

        if ($null -ne $gccCmd -and $null -ne $windresCmd) {
            Write-Information "Compiling native portable launcher via MinGW64..." -InformationAction Continue
            $resObj = Join-Path -Path $workDir -ChildPath "launcher_res.o"
            Invoke-NativeCommand -FilePath $windresCmd.Source -Arguments @(
                "-I", $assetsDir,
                ("-DAPP_VER_CSV={0}" -f $verCsv),
                ("-DAPP_VER_RAW={0}" -f $WinFileVersion),
                "-i", $launcherRc,
                "-o", $resObj
            )
            Invoke-NativeCommand -FilePath $gccCmd.Source -Arguments @(
                "-O2", "-mwindows", "-municode",
                $launcherC, $resObj,
                "-o", $OutputExe,
                "-luser32"
            )
            return (Test-Path -LiteralPath $OutputExe)
        }

        Write-Warning "No C compiler (MSVC/MinGW64) found for portable launcher; packaging flat Nuitka layout."
        return $false
    }
    finally {
        if (Test-Path -LiteralPath $workDir) {
            Remove-Item -LiteralPath $workDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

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
$bundleDir = Join-Path -Path $distDir -ChildPath "DeviceMonitor"
$artifactPath = Join-Path -Path $bundleDir -ChildPath "DeviceMonitor.exe"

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

# Read VERSION from generated _build_info.py for versioned release filename & Nuitka metadata
$version = "0.0.0"
if (Test-Path -LiteralPath $buildInfoOutput) {
    $match = Select-String -LiteralPath $buildInfoOutput -Pattern "^VERSION\s*=\s*'([^']+)'" | Select-Object -First 1
    if ($null -ne $match -and $match.Matches.Count -gt 0) {
        $version = $match.Matches[0].Groups[1].Value
    }
}
$verParts = @($version.Split("-")[0].Split(".") | Where-Object { $_ -match '^\d+$' })
while ($verParts.Count -lt 4) { $verParts += "0" }
$winFileVersion = ($verParts[0..3] -join ".")

# 2. Build standalone Windows 11 bundle via Nuitka (default) or PyInstaller
if ($PSCmdlet.ShouldProcess($artifactPath, ("Package standalone Windows 11 bundle via {0}" -f $Packager))) {
    Push-Location -LiteralPath $repoRoot
    try {
        if ($Packager -eq "Nuitka") {
            Write-Information "Compiling DeviceMonitor.exe via Nuitka (--standalone)..." -InformationAction Continue
            if (Test-Path -LiteralPath $bundleDir) {
                Remove-DirectorySafely -LiteralPath $bundleDir
            }
            $nuitkaArgs = @(
                "run",
                "--with", "nuitka",
                "--with", "ordered-set",
                "--with", "zstandard",
                "python", "-m", "nuitka",
                "--standalone",
                "--enable-plugin=tk-inter",
                "--windows-console-mode=disable",
                "--windows-icon-from-ico=assets/app_icon.ico",
                "--include-data-files=mac_vendors.json=mac_vendors.json",
                "--include-data-files=assets/app_icon.ico=assets/app_icon.ico",
                "--include-data-files=LICENSE=LICENSE",
                "--include-module=device_monitor._build_info",
                (Format-NativeOption -Flag "--company-name" -Value "alos-source"),
                (Format-NativeOption -Flag "--product-name" -Value "Network Device Monitor"),
                (Format-NativeOption -Flag "--file-description" -Value "Network Device Monitor for Windows 11"),
                ("--file-version={0}" -f $winFileVersion),
                ("--product-version={0}" -f $winFileVersion),
                (Format-NativeOption -Flag "--copyright" -Value "Copyright (c) 2026 alos-source (MIT License)"),
                "--output-dir=dist",
                "--output-filename=DeviceMonitor.exe",
                "--assume-yes-for-downloads",
                "--remove-output",
                "main.py"
            )
            Invoke-NativeCommand -FilePath "uv" -Arguments $nuitkaArgs
            $nuitkaDistDir = Join-Path -Path $distDir -ChildPath "main.dist"
            if (-not (Test-Path -LiteralPath $nuitkaDistDir)) {
                throw ("Expected Nuitka output folder was not created: {0}" -f $nuitkaDistDir)
            }
            Move-Item -LiteralPath $nuitkaDistDir -Destination $bundleDir -Force
        }
        else {
            Write-Information "Packaging DeviceMonitor.exe via PyInstaller (--onedir)..." -InformationAction Continue
            $pyinstallerArgs = @(
                "run",
                "--with", "pyinstaller",
                "pyinstaller",
                "--noconfirm",
                "--clean",
                $specPath
            )
            Invoke-NativeCommand -FilePath "uv" -Arguments $pyinstallerArgs
        }
    }
    finally {
        Pop-Location
    }

    if (-not (Test-Path -LiteralPath $artifactPath)) {
        throw ("Expected build artifact was not created: {0}" -f $artifactPath)
    }

    $releaseDir = Join-Path -Path $distDir -ChildPath ("v{0}" -f $version)
    if (-not (Test-Path -LiteralPath $releaseDir)) {
        New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null
    }

    # Build portable ZIP archive (+ LICENSE & README.md) + SHA-256
    # For Nuitka builds, place runtime files neatly in .\app\ with a tiny native DeviceMonitor.exe launcher in root.
    $portableZipName = ("DeviceMonitor-v{0}-win64-portable.zip" -f $version)
    $portableZipPath = Join-Path -Path $releaseDir -ChildPath $portableZipName
    $stagingDir = Join-Path -Path $releaseDir -ChildPath "_portable_staging"
    if (Test-Path -LiteralPath $stagingDir) {
        Remove-DirectorySafely -LiteralPath $stagingDir
    }
    New-Item -ItemType Directory -Path $stagingDir -Force | Out-Null
    try {
        $usedLauncher = $false
        if ($Packager -eq "Nuitka") {
            $rootLauncherExe = Join-Path -Path $stagingDir -ChildPath "DeviceMonitor.exe"
            $usedLauncher = Build-PortableLauncher -RepoRoot $repoRoot -OutputExe $rootLauncherExe -WinFileVersion $winFileVersion
        }
        if ($usedLauncher) {
            $appSubDir = Join-Path -Path $stagingDir -ChildPath "app"
            New-Item -ItemType Directory -Path $appSubDir -Force | Out-Null
            Copy-Item -Path (Join-Path -Path $bundleDir -ChildPath "*") -Destination $appSubDir -Recurse -Force
        }
        else {
            Copy-Item -Path (Join-Path -Path $bundleDir -ChildPath "*") -Destination $stagingDir -Recurse -Force
        }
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

    $zipItem = Get-Item -LiteralPath $portableZipPath
    [PSCustomObject]@{
        Version             = $version
        ArtifactPath        = (Get-Item -LiteralPath $artifactPath).FullName
        PortableZipPath     = $portableZipPath
        PortableZipChecksum = $zipChecksumPath
        Sha256              = $zipHashObj.Hash.ToLowerInvariant()
        SizeMB              = [Math]::Round($zipItem.Length / 1MB, 2)
        BuildInfoFile       = $buildInfoOutput
        Skipped             = $false
    }
}
