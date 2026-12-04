# Station prep for Windows. Keel.
#
# Run in PowerShell opened with "Run as administrator":
#   irm https://raw.githubusercontent.com/jaikuon/station/main/install/prep.ps1 | iex
#
# What it does:
#   1. Makes sure Windows isn't encrypted (and turns device encryption off if it is)
#   2. Checks whether a school or work account manages this laptop
#   3. Turns off hibernation and Fast Startup (needed for sharing the laptop with Linux)
#   4. Shrinks C: to 80 GB, which leaves the rest empty for the station
#   5. Downloads and checks the NixOS installer, and downloads Rufus to write it
# It never deletes your files. If something isn't right, it stops and says why.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$TargetGB = 80
$IsoUrl = 'https://channels.nixos.org/nixos-26.11/latest-nixos-graphical-x86_64-linux.iso'
$Dest = Join-Path $env:USERPROFILE 'Downloads\station'
$Receipt = Join-Path $Dest 'prep-receipt.txt'

function Say($text) { Write-Host ''; Write-Host $text -ForegroundColor Cyan }
function Info($text) { Write-Host "  $text" }
function Warn($text) { Write-Host "  $text" -ForegroundColor Yellow }
function Stop-Prep($text) {
    Write-Host ''
    Write-Host "Stopped: $text" -ForegroundColor Red
    Write-Host 'Nothing after this point was changed.'
    throw 'Station prep stopped (see the message above).'
}
function Get-EncryptedPercent {
    try { $out = (manage-bde -status C: | Out-String) } catch { return 0 }
    if ($out -match 'Percentage Encrypted:\s*([\d.,]+)%') { return [double]($Matches[1] -replace ',', '.') }
    return 0
}

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Stop-Prep 'Open PowerShell with "Run as administrator" and paste the command again.'
}
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$notes = @()

# --- 1. Encryption -----------------------------------------------------------------
Say '1/5  Checking that Windows is not encrypted'
$pct = Get-EncryptedPercent
if ($pct -gt 0) {
    Warn "C: is $pct% encrypted. Turning device encryption off (keep the laptop plugged in)..."
    manage-bde -off C: | Out-Null
    do {
        Start-Sleep -Seconds 20
        $pct = Get-EncryptedPercent
        Info "still decrypting: $pct% left"
    } while ($pct -gt 0)
}
Info 'Not encrypted: OK'
$notes += 'Encryption: off'

# --- 2. School or work management ---------------------------------------------------
Say '2/5  Checking whether a school or work account manages this laptop'
$dsreg = (dsregcmd /status | Out-String)
$mdm = ''
if ($dsreg -match 'MdmUrl\s*:\s*(\S+)') { $mdm = $Matches[1] }
$joined = ($dsreg -match 'AzureAdJoined\s*:\s*YES')
if ($mdm -or $joined) {
    Warn 'A school or work account manages this laptop. It might require Secure Boot.'
    Warn 'Send Claude this line before turning Secure Boot off:'
    Warn "  AzureAdJoined=$joined MdmUrl=$mdm"
    $notes += "Management: joined=$joined mdm=$mdm"
} else {
    Info 'Not managed by a school or work account: OK'
    $notes += 'Management: none'
}
try { $sb = Confirm-SecureBootUEFI } catch { $sb = 'unknown' }
Info "Secure Boot is currently: $sb (you'll turn it off in the BIOS later)"
$notes += "Secure Boot: $sb"

# --- 3. Hibernation and Fast Startup --------------------------------------------------
Say '3/5  Turning off hibernation and Fast Startup'
powercfg /h off
Info 'Off: OK'

# --- 4. Shrink C: ---------------------------------------------------------------------------
Say "4/5  Shrinking C: to $TargetGB GB"
$part = Get-Partition -DriveLetter C
$vol = Get-Volume -DriveLetter C
$sizeGB = [math]::Round($part.Size / 1GB)
$usedGB = [math]::Round(($vol.Size - $vol.SizeRemaining) / 1GB)
Info "C: is $sizeGB GB, with $usedGB GB used"
if ($sizeGB -le $TargetGB + 1) {
    Info 'C: is already small enough: OK'
} else {
    if ($usedGB -gt $TargetGB - 20) {
        Stop-Prep "Windows still holds $usedGB GB of files. Reset Windows first (Settings > System > Recovery > Reset this PC > Remove everything), or delete the big stuff, then run this again."
    }
    $supported = Get-PartitionSupportedSize -DriveLetter C
    $target = [int64]$TargetGB * 1GB
    if ($supported.SizeMin -gt $target) {
        Stop-Prep ("Windows can only shrink C: to {0} GB right now (some files can't move). Restart Windows and try again; if it repeats, tell Claude this number." -f [math]::Ceiling($supported.SizeMin / 1GB))
    }
    Resize-Partition -DriveLetter C -Size $target
    Info "C: is now $TargetGB GB. The rest of the drive is empty space for the station."
}
$notes += "C: size: $TargetGB GB target"

# --- 5. Downloads -------------------------------------------------------------------------
Say '5/5  Downloading the NixOS installer and Rufus'
$iso = Join-Path $Dest 'nixos-installer.iso'
Info 'NixOS installer (about 3 GB)...'
curl.exe -fL --retry 3 -o $iso $IsoUrl
if ($LASTEXITCODE -ne 0) { Stop-Prep 'The NixOS download failed. Check the internet connection and run this again.' }
$expected = ((curl.exe -fsL "$IsoUrl.sha256") -split '\s+')[0].ToLower()
$actual = (Get-FileHash -Algorithm SHA256 $iso).Hash.ToLower()
if ($expected -ne $actual) { Stop-Prep 'The NixOS installer download is damaged (checksum mismatch). Run this again.' }
Info 'NixOS installer downloaded and checked: OK'

$release = Invoke-RestMethod -UseBasicParsing 'https://api.github.com/repos/pbatard/rufus/releases/latest'
$asset = $release.assets | Where-Object { $_.name -match '^rufus-[\d.]+p\.exe$' } | Select-Object -First 1
if (-not $asset) { Stop-Prep "Couldn't find Rufus's download. Get it from rufus.ie (the portable version) instead." }
$rufus = Join-Path $Dest $asset.name
curl.exe -fL --retry 3 -o $rufus $asset.browser_download_url
if ($LASTEXITCODE -ne 0) { Stop-Prep 'The Rufus download failed. Run this again.' }
Info "Rufus $($release.tag_name) downloaded: OK"

# Warn if the archive drive is plugged in: Rufus must only ever see the games drive.
Get-Volume | Where-Object { $_.DriveType -eq 'Removable' -and $_.DriveLetter } | ForEach-Object {
    $root = "$($_.DriveLetter):\"
    if (Get-ChildItem -Path $root -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'CoillCity*' -or $_.Name -eq 'ImpoPass' }) {
        Warn "Drive $root holds your archive (CoillCity, ImpoPass). Unplug it before opening Rufus."
    }
}

$notes | Set-Content -Path $Receipt
Say 'Prep finished.'
Info "Downloads are in $Dest"
Info 'Next, in the checklist: write the installer with Rufus onto the games drive (DD mode), then the BIOS steps.'
Start-Process explorer.exe $Dest
