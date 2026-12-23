# Build the AGS player game on Windows (used by GitHub Actions and on any Windows PC).
#
#   powershell -ExecutionPolicy Bypass -File player\build.ps1 [-Target test] [-AgsDir C:\path\to\AGS]
#
# Requirements: Windows 10/11 (x64 or ARM64) with .NET Framework 4.6+ (built in), Python 3, and the
# 32-bit Visual C++ 2015-2022 runtime, which the AGS editor's native code needs (GitHub's runners have it):
#   winget install --id Microsoft.VCRedist.2015+.x86 --exact
# AGS 3.5.1.22 is downloaded and checksum-verified into build\ags unless -AgsDir is given.
# Output: build\<Target>\Compiled (copied to build\out\<Target>).

param(
    [string]$Target = "test",
    [string]$AgsDir = "",
    [int]$TimeoutSeconds = 240,
    [string]$LogFile = ""
)

$ErrorActionPreference = "Stop"
if ($LogFile) { Start-Transcript -Path $LogFile -Force | Out-Null }
trap {
    Write-Host "ERROR: $_"
    if ($LogFile) { Stop-Transcript | Out-Null }
    exit 1
}
$Root = Split-Path -Parent $PSScriptRoot
$Build = Join-Path $Root "build"
New-Item -ItemType Directory -Force -Path $Build | Out-Null

$AgsVersion = "3.5.1.22"
$AgsZip = "AGS-$AgsVersion-P15.zip"
$AgsSha256 = "87c3f0fd95a7960b5b352d673c7b90dce25e915d0d0b22a715fd5a5b8480e881"

if (-not $AgsDir) {
    $AgsDir = Join-Path $Build "ags"
    if (-not (Test-Path (Join-Path $AgsDir "AGSEditor.exe"))) {
        $zip = Join-Path $Build $AgsZip
        if (-not (Test-Path $zip)) {
            Write-Host "Downloading AGS $AgsVersion"
            Invoke-WebRequest -UseBasicParsing -OutFile $zip `
                "https://github.com/adventuregamestudio/ags/releases/download/v.$AgsVersion/$AgsZip"
        }
        $hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
        if ($hash -ne $AgsSha256) { throw "AGS zip checksum mismatch: $hash" }
        Expand-Archive -Force -Path $zip -DestinationPath $AgsDir
    }
}
$Editor = Join-Path $AgsDir "AGSEditor.exe"

# Generate the project
$Project = Join-Path $Build $Target
switch ($Target) {
    "test" {
        python (Join-Path $Root "player\tools\make_project.py") (Join-Path $AgsDir "Templates") $Project `
            OsmoTest (Join-Path $Root "player\test\runtime_test.asc") --clip aTestSnd --nibble-font
    }
    { $_ -in "player", "release", "player-cd", "release-cd", "player-floppy", "release-floppy", "player-cd1991", "release-cd1991", "player-spelunx1", "release-spelunx1", "player-spelunx2", "release-spelunx2", "player-spelunx2j", "release-spelunx2j" } {
        # One player for every edition, built with each edition's own identity (what ScummVM
        # shows, the GUID and unique ID, the save folder); "release" leaves out the debug log.
        # Each game's editions: converter/osmoconv/games.py names them (Edition.id, .folder)
        $Game = "osmo"; $GameTitle = "Cosmic Osmo"
        if ($Target -like "*spelunx1") {
            $Game = "spelunx"; $GameTitle = "Spelunx"
            $Title = "Spelunx 1.0"; $Guid = "a55de43c-99ff-435f-96b2-b599b181aa52"; $UniqueId = 150713
        } elseif ($Target -like "*spelunx2j") {
            $Game = "spelunx"; $GameTitle = "Spelunx"
            $Title = "Spelunx 2.01J"; $Guid = "1bfd53f1-7442-485d-b578-5356c0faa02f"; $UniqueId = 435169
        } elseif ($Target -like "*spelunx2") {
            $Game = "spelunx"; $GameTitle = "Spelunx"
            $Title = "Spelunx 2.01"; $Guid = "697d2773-e8c7-4a3c-81a5-c9527d7f33a0"; $UniqueId = 423620
        } elseif ($Target -like "*floppy") {
            $Title = "Cosmic Osmo (Floppy)"; $Guid = "708dda4d-fdbb-4d2f-9c47-b4f1a5e10beb"; $UniqueId = 262110
            $Edition = "floppy disk"
        } elseif ($Target -like "*cd1991") {
            $Title = "Cosmic Osmo (CD 1991)"; $Guid = "426d88be-4391-4544-9b2b-b39e8bc4c5c6"; $UniqueId = 640445
            $Edition = "1991 CD-ROM"
        } else {
            $Title = "Cosmic Osmo (CD)"; $Guid = "22461caa-d8de-43f6-a76b-1b43acd8d9b2"; $UniqueId = 563728
            $Edition = "CD-ROM"
        }
        if ($Game -eq "spelunx") {
            $Desc = "Cyan's Spelunx and the Caves of Mr. Seudo ($Title), played from data converted from your own copy"
        } else {
            $Desc = "Cyan's Cosmic Osmo and the Worlds Beyond the Mackerel ($Edition edition), played from data converted from your own copy"
        }
        $Extra = @("--define", "OSMO_GAME=$Game", "--define", "OSMO_TITLE=$GameTitle")
        # release: no debug log, and AGS's debug mode off (it writes warnings.log)
        if ($Target -like "release*") { $Extra += @("--define", "OSMO_NOLOG", "--no-debug") }
        python (Join-Path $Root "player\tools\make_project.py") (Join-Path $AgsDir "Templates") $Project `
            Osmo (Join-Path $Root "player\src\PlayerGlobal.asc") --nibble-font --vmspec-header `
            --src (Join-Path $Root "player\src") --module Osmo --clip-slots 4000 `
            --title $Title --guid $Guid --unique-id $UniqueId --save-folder $Title --description $Desc @Extra
    }
    default { throw "Unknown target '$Target'" }
}
if ($LASTEXITCODE -ne 0) { throw "Project generation failed" }

function Save-Screenshot($path) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}

# Compile headlessly: the editor exits by itself on success; on errors it stays open.
$agf = Join-Path $Project "Game.agf"
Write-Host "Compiling $agf"
$p = Start-Process -FilePath $Editor -ArgumentList "/compile", "`"$agf`"" -WorkingDirectory $AgsDir -PassThru
# Wait for the editor to exit. If it sits idle (no CPU use for IdleSeconds) it is showing a
# dialog, usually compile errors: screenshot it and stop instead of waiting for the timeout.
$IdleSeconds = 45
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$lastCpu = [TimeSpan]::Zero
$idleSince = Get-Date
while (-not $p.WaitForExit(5000)) {
    $p.Refresh()
    $cpu = $p.TotalProcessorTime
    if ($cpu -ne $lastCpu) { $lastCpu = $cpu; $idleSince = Get-Date }
    $why = $null
    if ((Get-Date) -gt $deadline) { $why = "did not finish within $TimeoutSeconds s" }
    elseif (((Get-Date) - $idleSince).TotalSeconds -gt $IdleSeconds) { $why = "is waiting on a dialog (idle $IdleSeconds s)" }
    if ($why) {
        Save-Screenshot (Join-Path $Build "editor-timeout.png")
        Stop-Process -Id $p.Id -Force
        throw "AGS editor $why (see build\editor-timeout.png)"
    }
}

$Compiled = Join-Path $Project "Compiled"
if (-not (Test-Path $Compiled)) {
    Save-Screenshot (Join-Path $Build "editor-noresult.png")
    throw "No Compiled folder produced"
}
Get-ChildItem -Recurse $Compiled | Format-Table FullName, Length -AutoSize | Out-String -Width 200 | Write-Host
$Out = Join-Path $Build "out\$Target"
if (Test-Path $Out) { Remove-Item -Recurse -Force $Out }
New-Item -ItemType Directory -Force -Path $Out | Out-Null
Copy-Item -Recurse -Path (Join-Path $Compiled "*") -Destination $Out
Write-Host "Build output: $Out"
if ($LogFile) { Stop-Transcript | Out-Null }
