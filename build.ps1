param([string]$AnalysisOutput)

$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$distributionRoot = Join-Path $projectRoot "dist"
$temporaryRoot = Join-Path ([System.IO.Path]::GetTempPath()) "SteamDealDashboard-onefile-$([guid]::NewGuid())"
$stagedDist = Join-Path $temporaryRoot "dist"
$stagedWork = Join-Path $temporaryRoot "build"
$pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue

if (-not $pythonCommand) {
    throw "Python was not found. Activate the project environment before building."
}

& $pythonCommand.Source -m PyInstaller --version
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller was not found. Install it with: python -m pip install -e ".[build]"'
}

New-Item -ItemType Directory -Path $temporaryRoot -Force | Out-Null

try {
    $buildArguments = @(
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        "SteamDealDashboard",
        "--paths",
        (Join-Path $projectRoot "src"),
        "--distpath",
        $stagedDist,
        "--workpath",
        $stagedWork,
        "--specpath",
        $temporaryRoot,
        (Join-Path $projectRoot "main.py")
    )
    & $pythonCommand.Source @buildArguments
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed to create the one-file executable."
    }

    $stagedExecutable = Join-Path $stagedDist "SteamDealDashboard.exe"
    if (-not (Test-Path -LiteralPath $stagedExecutable -PathType Leaf)) {
        throw "PyInstaller completed without producing SteamDealDashboard.exe."
    }

    & $stagedExecutable --help | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "The staged executable failed its startup check."
    }

    if ($AnalysisOutput) {
        $analysisPath = Join-Path $stagedWork "SteamDealDashboard\Analysis-00.toc"
        Copy-Item -LiteralPath $analysisPath -Destination $AnalysisOutput -ErrorAction Stop
    }

    New-Item -ItemType Directory -Path $distributionRoot -Force | Out-Null
    $outputPath = Join-Path $distributionRoot "SteamDealDashboard.exe"
    $replacementPath = Join-Path $distributionRoot "SteamDealDashboard-$([guid]::NewGuid()).tmp"
    try {
        Copy-Item -LiteralPath $stagedExecutable -Destination $replacementPath
        if (Test-Path -LiteralPath $outputPath -PathType Leaf) {
            [System.IO.File]::Replace(
                $replacementPath, $outputPath, [System.Management.Automation.Language.NullString]::Value
            )
        }
        else {
            [System.IO.File]::Move($replacementPath, $outputPath)
        }
    }
    finally {
        if (Test-Path -LiteralPath $replacementPath -PathType Leaf) {
            Remove-Item -LiteralPath $replacementPath -Force
        }
    }

    Write-Host "One-file executable created at: $outputPath"
}
finally {
    if (Test-Path -LiteralPath $temporaryRoot) {
        Remove-Item -LiteralPath $temporaryRoot -Recurse -Force
    }
}
