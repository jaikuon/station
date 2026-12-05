#!/usr/bin/env bash
# Station install. Keel.
#
# Run on the NixOS live USB after joining Wi-Fi, in a terminal:
#   curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/install.sh | sudo bash
# Add `-s -- --dry-run` after `bash` to see the plan without changing anything.
#
# What it does, and what it never does:
#   - It puts the station in the empty space Windows gave up. If Windows
#     couldn't make enough room by itself (the Windows prep says so), it first
#     shrinks Windows to 100 GB with ntfsresize, the tool GParted uses.
#     Windows' files and programs stay as they are.
#   - It never deletes, moves or formats an existing partition.
#   - On the shared EFI partition it only adds systemd-boot's own files.
#   - It stops before writing anything unless you type YES.
set -euo pipefail

OWNER="${STATION_OWNER:-jaikuon}"
NAME="${STATION_REPO:-station}"
REPO_URL="https://github.com/${OWNER}/${NAME}.git"
MIN_FREE_GIB=60
# When Windows couldn't make room itself, the installer shrinks it to this size,
# as long as Windows keeps at least WINDOWS_SPARE_MIB free afterwards.
WINDOWS_MIB=$(( 100 * 1024 ))
WINDOWS_SPARE_MIB=$(( 15 * 1024 ))
DRY_RUN=0
# For rehearsing on a disk image: STATION_TEST_DISK=/dev/loopN (skips the
# live-USB checks and stops before installing), STATION_ANSWER=YES, and
# STATION_TEST_{MIN_FREE_GIB,WINDOWS_MIB,WINDOWS_SPARE_MIB} for small images.
# STATION_NTFSRESIZE picks a particular ntfsresize.
TEST_DISK="${STATION_TEST_DISK:-}"
if [ -n "$TEST_DISK" ]; then
  MIN_FREE_GIB="${STATION_TEST_MIN_FREE_GIB:-$MIN_FREE_GIB}"
  WINDOWS_MIB="${STATION_TEST_WINDOWS_MIB:-$WINDOWS_MIB}"
  WINDOWS_SPARE_MIB="${STATION_TEST_WINDOWS_SPARE_MIB:-$WINDOWS_SPARE_MIB}"
fi
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

LOG=/tmp/station-install.log
exec > >(tee -a "$LOG") 2>&1

ESP_TYPE="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MS_DATA_TYPE="ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
MiB=1048576

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
die() {
  printf '\n\033[1;31mStopped:\033[0m %s\n' "$*"
  printf 'Nothing past this point was changed. The log is in %s\n' "$LOG"
  exit 1
}
ask() { # read from the keyboard even when this script arrives through a pipe
  local reply
  if [ -n "${STATION_ANSWER:-}" ]; then printf '%s' "$STATION_ANSWER"; return; fi
  read -r -p "$1 " reply </dev/tty || reply=""
  printf '%s' "$reply"
}
settle() { udevadm settle 2>/dev/null || sleep 2; }
# Partition facts straight from the disk (blkid -p), so nothing depends on udev.
parts() { lsblk -nrpo NAME "$DISK" | tail -n +2; }
ptype() { blkid -p -o value -s PART_ENTRY_TYPE "$1" 2>/dev/null | tr '[:upper:]' '[:lower:]'; }
pname() { blkid -p -o value -s PART_ENTRY_NAME "$1" 2>/dev/null || true; }
puuid() { blkid -p -o value -s PART_ENTRY_UUID "$1" 2>/dev/null || true; }
fslabel() { blkid -p -o value -s LABEL "$1" 2>/dev/null || true; }
fstype() { blkid -p -o value -s TYPE "$1" 2>/dev/null || true; }
# Where a partition starts, in 512-byte units, as the kernel sees it.
kstart() { cat "/sys/class/block/$(basename "$1")/start"; }

# Windows' own partition: the largest NTFS partition of the Microsoft basic data type.
find_windows() {
  local part size best="" best_size=0
  while read -r part; do
    [ "$(ptype "$part")" = "$MS_DATA_TYPE" ] && [ "$(fstype "$part")" = "ntfs" ] || continue
    size=$(blockdev --getsize64 "$part")
    if [ "$size" -gt "$best_size" ]; then best="$part"; best_size="$size"; fi
  done < <(parts)
  printf '%s' "$best"
}

# ntfsresize from ntfs-3g: the USB's own copy if it has one, otherwise the one
# from the nixpkgs the station is pinned to.
find_ntfsresize() {
  local version lock rev path dir
  if [ -n "${STATION_NTFSRESIZE:-}" ]; then printf '%s' "$STATION_NTFSRESIZE"; return 0; fi
  if command -v ntfsresize >/dev/null; then
    version=$(ntfsresize --version 2>&1 </dev/null || true)
    if [[ "$version" == *libntfs-3g* ]]; then command -v ntfsresize; return 0; fi
  fi
  lock=$(mktemp)
  curl -fsSL "https://raw.githubusercontent.com/${OWNER}/${NAME}/main/flake.lock" -o "$lock" || return 1
  rev=$(nix --extra-experimental-features 'nix-command flakes' eval --raw --impure \
    --expr "(builtins.fromJSON (builtins.readFile \"$lock\")).nodes.nixpkgs.locked.rev" </dev/null) || return 1
  while read -r path; do
    for dir in sbin bin; do
      if [ -x "$path/$dir/ntfsresize" ]; then printf '%s' "$path/$dir/ntfsresize"; return 0; fi
    done
  done < <(nix --extra-experimental-features 'nix-command flakes' build --no-link --print-out-paths \
    "github:NixOS/nixpkgs/${rev}#ntfs3g" </dev/null)
  return 1
}

# --- 1. Checks ------------------------------------------------------------------

say "1/7  Checking the basics"
[ "$(id -u)" = 0 ] || die "Run it with sudo (see the command at the top of the checklist)."
if [ -z "$TEST_DISK" ]; then
[ -d /sys/firmware/efi ] || die "The USB didn't start in UEFI mode. Restart, press F12, and pick the 'UEFI' entry for the USB stick."
command -v nixos-install >/dev/null || die "This doesn't look like the NixOS installer."
curl -fsS --max-time 20 -o /dev/null https://cache.nixos.org/nix-cache-info ||
  die "No internet. Join Wi-Fi from the top-right corner of the screen, then run this again."
info "UEFI, installer and internet: OK"
fi

# --- 2. Find the laptop's drive ---------------------------------------------------

say "2/7  Finding the laptop's drive"
if [ -n "$TEST_DISK" ]; then
  NVMES=("$TEST_DISK")
else
  mapfile -t NVMES < <(lsblk -dnpo NAME,TYPE | awk '$2 == "disk" && $1 ~ /nvme/ {print $1}')
fi
[ "${#NVMES[@]}" -eq 1 ] || die "Expected exactly one internal NVMe drive, found ${#NVMES[@]}. In the BIOS, leave Storage on 'RAID On'."
DISK="${NVMES[0]}"
info "Drive: $DISK ($(lsblk -dno SIZE,MODEL "$DISK" | xargs))"

ESPS=()
while read -r part; do
  case "$(fslabel "$part")|$(pname "$part")" in
    station\|* | STATIONBOOT\|* | *\|station | *\|STATIONBOOT)
      die "The station is already installed on this drive. If you want to reinstall, ask Claude first." ;;
  esac
  [ "$(ptype "$part")" = "$ESP_TYPE" ] && ESPS+=("$part")
done < <(parts)
[ "${#ESPS[@]}" -eq 1 ] || die "Expected one EFI system partition, found ${#ESPS[@]}."
ESP="${ESPS[0]}"
ESP_PARTUUID="$(puuid "$ESP" | tr -d '[:space:]')"
[[ "$ESP_PARTUUID" =~ ^[0-9a-fA-F-]{36}$ ]] || die "Couldn't read the EFI partition's ID."

CHECK_DIR="$(mktemp -d)"
mount -o ro "$ESP" "$CHECK_DIR" || die "Couldn't read the EFI partition ($ESP)."
if [ -f "$CHECK_DIR/EFI/Microsoft/Boot/bootmgfw.efi" ]; then WIN_OK=1; else WIN_OK=0; fi
ESP_FREE_MB=$(( $(df --output=avail -B1 "$CHECK_DIR" | tail -1) / 1048576 ))
umount "$CHECK_DIR"
rmdir "$CHECK_DIR"
[ "$WIN_OK" = 1 ] || die "Didn't find Windows Boot Manager on $ESP. Windows must be installed and working first."
[ "$ESP_FREE_MB" -ge 5 ] || [ -n "$TEST_DISK" ] || die "The EFI partition is almost full (${ESP_FREE_MB} MB free)."
info "Windows Boot Manager found on $ESP (${ESP_FREE_MB} MB free there)"

# --- 3. Windows must not be encrypted --------------------------------------------

say "3/7  Checking Windows isn't encrypted"
while read -r part; do
  [ "$(ptype "$part")" = "$MS_DATA_TYPE" ] || continue
  if [ "$(fstype "$part")" = "BitLocker" ]; then
    die "Windows is still encrypted ($part). In Windows: Settings > Privacy & security > Device encryption > Off. Wait until it says it's off, then run this again."
  fi
done < <(parts)
info "No encryption: OK"

# --- 4. The empty space ------------------------------------------------------------

say "4/7  Measuring the empty space"
SECTOR=$(blockdev --getss "$DISK")
largest_free_gib() {
  local largest
  largest=$(sfdisk --list-free "$DISK" </dev/null | awk '$1 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {print $3}' | sort -n | tail -1)
  echo $(( ${largest:-0} * SECTOR / 1024 / 1024 / 1024 ))
}
FREE_GIB=$(largest_free_gib)
info "Empty space: ${FREE_GIB} GB"
SHRINK=0
if [ "$FREE_GIB" -lt "$MIN_FREE_GIB" ]; then
  # Windows couldn't make room while it was running. From here none of it is
  # running, so nothing is locked, and ntfsresize can move what Windows couldn't.
  WIN_PART=$(find_windows)
  [ -n "$WIN_PART" ] || die "Only ${FREE_GIB} GB of empty space, and no Windows partition to make room from."
  WIN_NUM=$(sed -n "s|^${DISK}p\([0-9]\+\)$|\1|p" <<<"$WIN_PART")
  [ -n "$WIN_NUM" ] || die "Couldn't tell which partition number Windows is on ($WIN_PART)."
  WIN_MIB=$(( $(blockdev --getsize64 "$WIN_PART") / MiB ))
  FREED_GIB=$(( (WIN_MIB - WINDOWS_MIB) / 1024 ))
  [ "$FREED_GIB" -ge "$MIN_FREE_GIB" ] ||
    die "Windows is $(( WIN_MIB / 1024 )) GB; shrinking it to $(( WINDOWS_MIB / 1024 )) GB wouldn't free the ${MIN_FREE_GIB} GB the station needs."
  info "Not enough, so Windows ($WIN_PART, $(( WIN_MIB / 1024 )) GB) gets shrunk to $(( WINDOWS_MIB / 1024 )) GB. Checking that it can be..."
  NTFSRESIZE=$(find_ntfsresize) || die "Couldn't get ntfsresize, the tool that shrinks Windows. Check the Wi-Fi and run this again."
  if ! NTFS_INFO=$("$NTFSRESIZE" --info --no-progress-bar "$WIN_PART" 2>&1 </dev/null); then
    printf '%s\n' "$NTFS_INFO" | sed 's/^/    /'
    die "Windows' partition isn't ready to be shrunk (see above). Start Windows once, use Start > Power > Restart to come back here, and run this again."
  fi
  printf '%s\n' "$NTFS_INFO" >>"$LOG"
  NTFS_MIN_BYTES=$(sed -n 's/.*You might resize at \([0-9]\+\) bytes.*/\1/p' <<<"$NTFS_INFO" | head -1)
  [ -n "$NTFS_MIN_BYTES" ] || die "ntfsresize didn't say how small Windows can get. The details are in $LOG."
  NTFS_MIN_MIB=$(( NTFS_MIN_BYTES / MiB + 1 ))
  [ $(( NTFS_MIN_MIB + WINDOWS_SPARE_MIB )) -le "$WINDOWS_MIB" ] ||
    die "Windows holds about $(( NTFS_MIN_MIB / 1024 )) GB, too much to shrink it to $(( WINDOWS_MIB / 1024 )) GB with room to spare."
  NEW_WIN_BYTES=$(( WINDOWS_MIB * MiB ))
  "$NTFSRESIZE" --no-action --no-progress-bar --size "$NEW_WIN_BYTES" "$WIN_PART" </dev/null >>"$LOG" 2>&1 ||
    die "A practice run of the shrink failed, so the real one wasn't tried. The details are in $LOG."
  info "Windows can be shrunk: OK (it uses about $(( NTFS_MIN_MIB / 1024 )) GB)"
  FREE_GIB=$FREED_GIB
  SHRINK=1
fi
[ "$FREE_GIB" -ge "$MIN_FREE_GIB" ] ||
  die "Only ${FREE_GIB} GB of empty space. Run the Windows prep first; it shrinks Windows to make room."
LAST=$(parts | sed -n "s|^${DISK}p\([0-9]\+\)$|\1|p" | sort -n | tail -1)
P_BOOT=$(( LAST + 1 ))
P_ROOT=$(( LAST + 2 ))

say "Here is the plan"
lsblk -o NAME,SIZE,FSTYPE,LABEL,PARTLABEL "$DISK" | sed 's/^/  /'
echo
if [ "$SHRINK" = 1 ]; then
  cat <<EOF
  Windows (${WIN_PART}) shrinks from $(( WIN_MIB / 1024 )) GB to $(( WINDOWS_MIB / 1024 )) GB. Its files and
    programs stay as they are. The next time Windows starts, it checks its
    drive once; let it finish.
  Stays exactly as it is: every other partition listed above.
EOF
else
  echo "  Stays exactly as it is: every partition listed above, including Windows."
fi
cat <<EOF
  New, in the empty space:
    ${DISK}p${P_BOOT}   1 GB          STATIONBOOT (the station's startup files)
    ${DISK}p${P_ROOT}   about $(( FREE_GIB - 1 )) GB  station (everything else)
  On the shared EFI partition: systemd-boot's own small files, beside Windows'.
EOF
if [ "$DRY_RUN" = 1 ]; then
  say "Dry run: stopping here. Nothing was changed."
  exit 0
fi
[ "$(ask 'Type YES to go ahead:')" = "YES" ] || die "You didn't type YES."

# --- 5. Room, partitions and filesystems ---------------------------------------------

if [ "$SHRINK" = 1 ]; then
  say "5/7  Shrinking Windows to $(( WINDOWS_MIB / 1024 )) GB (a few minutes; keep the laptop plugged in)"
  shrink_failed() {
    printf '\n\033[1;31mStopped while shrinking Windows:\033[0m %s\n' "$1"
    printf "Don't start Windows yet. Send Claude a photo of this screen. The log is in %s,\n" "$LOG"
    printf 'and the partition table from before is in /tmp/station-partitions-before.txt\n'
    exit 1
  }
  sfdisk --dump "$DISK" </dev/null >/tmp/station-partitions-before.txt
  cat /tmp/station-partitions-before.txt >>"$LOG"
  OLD_START=$(kstart "$WIN_PART")
  OLD_ID="$(ptype "$WIN_PART") $(puuid "$WIN_PART") $(pname "$WIN_PART")"
  # The file system first, then its partition. In between, Windows simply has
  # a smaller volume inside a bigger partition, which is safe.
  printf 'y\n' | "$NTFSRESIZE" --size "$NEW_WIN_BYTES" "$WIN_PART" ||
    shrink_failed "ntfsresize reported a problem (see above)."
  printf ',%s\n' $(( NEW_WIN_BYTES / SECTOR )) |
    sfdisk --no-reread --no-tell-kernel --wipe never --wipe-partitions never -N "$WIN_NUM" "$DISK" >>"$LOG" 2>&1 ||
    shrink_failed "Windows' file system is smaller now, but its partition couldn't be resized to match."
  partx -u "$DISK" 2>/dev/null || partprobe "$DISK" 2>/dev/null || true
  settle
  [ "$(kstart "$WIN_PART")" = "$OLD_START" ] || shrink_failed "Windows' partition doesn't start where it did."
  [ "$(blockdev --getsize64 "$WIN_PART")" = "$NEW_WIN_BYTES" ] || shrink_failed "Windows' partition isn't the expected size."
  [ "$(ptype "$WIN_PART") $(puuid "$WIN_PART") $(pname "$WIN_PART")" = "$OLD_ID" ] ||
    shrink_failed "Windows' partition details changed."
  # ntfsresize leaves Windows a note to check the drive at its next start, hence --force.
  "$NTFSRESIZE" --info --force --no-progress-bar "$WIN_PART" </dev/null >>"$LOG" 2>&1 ||
    shrink_failed "Windows' file system doesn't read back cleanly."
  FREE_GIB=$(largest_free_gib)
  [ "$FREE_GIB" -ge "$MIN_FREE_GIB" ] || shrink_failed "The freed space isn't where it should be (${FREE_GIB} GB)."
  info "Windows is now $(( WINDOWS_MIB / 1024 )) GB, and ${FREE_GIB} GB is free for the station."
  info "(ntfsresize's advice above, about recreating the partition, is for doing it by hand."
  info " The installer just did that part, and checked it.)"
  info "Making the station's partitions"
else
  say "5/7  Making the station's partitions"
fi
# Start 0 = the start of the largest empty block. Nothing else is touched.
sgdisk -n "${P_BOOT}:0:+1G" -t "${P_BOOT}:ea00" -c "${P_BOOT}:STATIONBOOT" "$DISK"
sgdisk -n "${P_ROOT}:0:0" -t "${P_ROOT}:8304" -c "${P_ROOT}:station" "$DISK"
partprobe "$DISK" || true
settle
BOOT_DEV="${DISK}p${P_BOOT}"
ROOT_DEV="${DISK}p${P_ROOT}"
for _ in 1 2 3 4 5; do [ -b "$ROOT_DEV" ] && break; sleep 1; done
[ "$(pname "$BOOT_DEV")" = "STATIONBOOT" ] || die "The new boot partition isn't where expected."
[ "$(pname "$ROOT_DEV")" = "station" ] || die "The new station partition isn't where expected."

mkfs.vfat -F 32 -n STATIONBOOT "$BOOT_DEV" >/dev/null
mkfs.btrfs -q -f -L station "$ROOT_DEV"
settle

mount -o subvolid=5 "$ROOT_DEV" /mnt
for sv in @root @home @nix @log @jarvis; do btrfs -q subvolume create "/mnt/$sv"; done
umount /mnt

opts="compress=zstd:1,noatime"
mount -o "subvol=@root,$opts" "$ROOT_DEV" /mnt
mkdir -p /mnt/home /mnt/nix /mnt/var/log /mnt/var/lib/jarvis /mnt/boot /mnt/efi
mount -o "subvol=@home,$opts" "$ROOT_DEV" /mnt/home
mount -o "subvol=@nix,$opts" "$ROOT_DEV" /mnt/nix
mount -o "subvol=@log,$opts" "$ROOT_DEV" /mnt/var/log
mount -o "subvol=@jarvis,$opts" "$ROOT_DEV" /mnt/var/lib/jarvis
mount -o fmask=0077,dmask=0077 "$BOOT_DEV" /mnt/boot
mount -o fmask=0077,dmask=0077 "$ESP" /mnt/efi
info "Partitions ready"
if [ -n "$TEST_DISK" ]; then
  say "Test disk: stopping before the install."
  umount -R /mnt
  exit 0
fi

# --- 6. Get the station and install it ----------------------------------------------

say "6/7  Installing the station (20 to 60 minutes; keep the laptop plugged in)"
REPO=/mnt/var/lib/station/repo
mkdir -p /mnt/var/lib/station
git clone --quiet "$REPO_URL" "$REPO"
cat >"$REPO/hosts/station/esp.nix" <<EOF
# Which partition is the laptop's EFI system partition (shared with Windows).
# Written by the installer on $(date +%Y-%m-%d).
{
  station.disks.espPartUuid = "${ESP_PARTUUID}";
}
EOF
if ! nixos-generate-config --root /mnt --no-filesystems --show-hardware-config 2>/dev/null | grep -q '"vmd"'; then
  info "Note: the hardware scan didn't mention the vmd module; the station's own hardware file includes it anyway."
fi
(
  cd "$REPO"
  nix --extra-experimental-features 'nix-command flakes' flake lock
  git -c user.name="Station installer" -c user.email="installer@station.invalid" add hosts/station/esp.nix flake.lock
  git -c user.name="Station installer" -c user.email="installer@station.invalid" \
    commit --quiet -m "First watch: this laptop's EFI partition and pinned versions"
)
nixos-install --no-root-passwd --no-channel-copy --flake "git+file://${REPO}#station"

# Carry over the Wi-Fi you joined here, so the station comes up online.
mkdir -p /mnt/etc/NetworkManager/system-connections
shopt -s nullglob
for conn in /etc/NetworkManager/system-connections/*.nmconnection; do
  install -m 600 "$conn" /mnt/etc/NetworkManager/system-connections/
  grep -q '^psk=' "$conn" || info "Note: $(basename "$conn" .nmconnection) will ask for its Wi-Fi password once after you log in."
done
shopt -u nullglob

# --- 7. Your password -----------------------------------------------------------------

say "7/7  Choose your password"
info "This is the password for logging in to the station and for approving protected changes."
until nixos-enter --root /mnt -c 'passwd javi' </dev/tty; do
  info "Let's try that again."
done

cp "$LOG" /mnt/var/log/station-install.log 2>/dev/null || true
# Everything is written and let go of before the USB stick comes out: the
# live system runs from the stick and may fall over the moment it's pulled.
sync
umount -R /mnt 2>/dev/null || true
sync
say "Done."
cat <<EOF
  Take the USB stick out, then press Enter to restart.
  The station starts by default. Windows is in the startup menu, and F12 at
  the Dell logo always reaches Windows Boot Manager directly.
EOF
if [ "$SHRINK" = 1 ]; then
  cat <<EOF
  The first time you start Windows, it checks its drive once because it was
  shrunk. That's expected; let it finish.
EOF
fi
ask "Press Enter to restart." >/dev/null
reboot
