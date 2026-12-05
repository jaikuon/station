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
# Safe to run again: steps that are already done just say OK.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$TargetGB = 80
$IsoUrl = 'https://channels.nixos.org/nixos-26.11/latest-nixos-graphical-x86_64-linux.iso'
$Dest = Join-Path $env:USERPROFILE 'Downloads\station'
$Receipt = Join-Path $Dest 'prep-receipt.txt'
# Exists while the page file is paused for the shrink, and holds the setting to put back.
$PagefileMark = Join-Path $Dest 'pagefile-paused.txt'
$MemoryKey = 'HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management'

function Say($text) { Write-Host ''; Write-Host $text -ForegroundColor Cyan }
function Info($text) { Write-Host "  $text" }
function Warn($text) { Write-Host "  $text" -ForegroundColor Yellow }
function Stop-Prep($text) {
    Write-Host ''
    Write-Host "Stopped: $text" -ForegroundColor Red
    Write-Host 'Nothing after this point was changed.'
    throw 'Station prep stopped (see the message above).'
}
function Get-BdeStatus {
    try { return (manage-bde -status C: | Out-String) } catch { return '' }
}
function Get-EncryptedPercent {
    if ((Get-BdeStatus) -match 'Percentage Encrypted:\s*([\d.,]+)%') { return [double]($Matches[1] -replace ',', '.') }
    return 0
}

# How small Windows could make C: right now, in bytes. Files it can't move set the limit.
function Get-ShrinkFloor {
    try { Update-HostStorageCache } catch {}
    return (Get-PartitionSupportedSize -DriveLetter C).SizeMin
}
# When a shrink is limited, Windows logs which file is in the way (Application log, event 259).
function Get-ShrinkBlocker($since) {
    try {
        $entries = Get-WinEvent -FilterHashtable @{ LogName = 'Application'; Id = 259; StartTime = $since } -MaxEvents 10 -ErrorAction Stop
        foreach ($entry in $entries) {
            if ($entry.Message -match 'unmovable file appears to be:\s*(.+)') { return $Matches[1].Trim() }
        }
    } catch {}
    return ''
}
# Restore points live in files Windows won't move. A freshly reset Windows has nothing in them worth keeping.
function Remove-RestorePoints {
    try {
        $volumeId = (Get-CimInstance -ClassName Win32_Volume -Filter "DriveLetter='C:'").DeviceID
        $copies = @(Get-CimInstance -ClassName Win32_ShadowCopy | Where-Object { $_.VolumeName -eq $volumeId })
        if ($copies.Count) { $copies | Remove-CimInstance }
        Info "Restore points removed: $($copies.Count)"
    } catch { Info 'Restore points: none removed' }
}
# The page file can't move while Windows runs, so it's paused for one restart and put back after the shrink.
function Suspend-Pagefile {
    if (-not (Test-Path $PagefileMark)) {
        $current = [Microsoft.Win32.Registry]::GetValue($MemoryKey, 'PagingFiles', $null)
        if (-not $current) { $current = @('?:\pagefile.sys') }
        Set-Content -Path $PagefileMark -Value $current
    }
    [Microsoft.Win32.Registry]::SetValue($MemoryKey, 'PagingFiles', [string[]]@(), [Microsoft.Win32.RegistryValueKind]::MultiString)
}
function Resume-Pagefile {
    if (-not (Test-Path $PagefileMark)) { return }
    $saved = [string[]]@(Get-Content -Path $PagefileMark | Where-Object { $_ })
    if (-not $saved) { $saved = [string[]]@('?:\pagefile.sys') }
    [Microsoft.Win32.Registry]::SetValue($MemoryKey, 'PagingFiles', $saved, [Microsoft.Win32.RegistryValueKind]::MultiString)
    Remove-Item -Path $PagefileMark
    Info 'Page file: back on (Windows sets it up again at the next start)'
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
# BitLocker tidies up for a little while after the counter reaches 0%, and C: can't shrink until it's done.
for ($i = 0; $i -lt 30 -and ((Get-BdeStatus) -match 'Decryption in Progress'); $i++) {
    if ($i -eq 0) { Info 'Waiting for decryption to wrap up...' }
    Start-Sleep -Seconds 10
}
# Keep Windows from switching device encryption back on by itself.
reg.exe add 'HKLM\SYSTEM\CurrentControlSet\Control\BitLocker' /v PreventDeviceEncryption /t REG_DWORD /d 1 /f | Out-Null
Info 'Not encrypted: OK'
$notes += 'Encryption: off, and kept off'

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
    if ($usedGB -gt $TargetGB - 15) {
        Stop-Prep "Windows holds $usedGB GB of files, too many to fit in $TargetGB GB with room to spare. Free some space (Settings > System > Storage > Temporary files), then run this again."
    }
    $target = [int64]$TargetGB * 1GB
    $asked = Get-Date
    $floor = Get-ShrinkFloor
    if ($floor -gt $target) {
        Warn ('Windows can only shrink C: to {0} GB right now: something it cannot move sits near the end of the drive. Clearing the way...' -f [math]::Ceiling($floor / 1GB))
        Remove-RestorePoints
        if ((Get-ShrinkBlocker $asked) -match '\$UsnJrnl') {
            Info "Clearing Windows's file change journal (it starts a fresh one by itself)"
            fsutil usn deletejournal /d C: | Out-Null
        }
        $asked = Get-Date
        $floor = Get-ShrinkFloor
    }
    if ($floor -gt $target) {
        $blocker = Get-ShrinkBlocker $asked
        if ($blocker -match 'pagefile\.sys|swapfile\.sys') {
            Suspend-Pagefile
            Stop-Prep "Windows's page file is in the way. It's paused now and comes back on by itself when prep finishes. Restart Windows and run this again."
        }
        if (-not $blocker) { $blocker = "Windows didn't say which file" }
        Stop-Prep ("Windows can still only shrink C: to {0} GB. In the way: {1}. Restart Windows and run this again; if it stops here a second time, send Claude a photo of this screen." -f [math]::Ceiling($floor / 1GB), $blocker)
    }
    Resize-Partition -DriveLetter C -Size $target
    Info "C: is now $TargetGB GB. The rest of the drive is empty space for the station."
}
Resume-Pagefile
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
