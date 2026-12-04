#!/usr/bin/env bash
# Station install. Keel.
#
# Run on the NixOS live USB after joining Wi-Fi, in a terminal:
#   curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/install.sh | sudo bash
# Add `-s -- --dry-run` after `bash` to see the plan without changing anything.
#
# What it does, and what it never does:
#   - It only uses the empty space Windows gave up (the Windows prep makes it).
#   - It never deletes, moves, resizes or formats an existing partition.
#   - On the shared EFI partition it only adds systemd-boot's own files.
#   - It stops before writing anything unless you type YES.
set -euo pipefail

OWNER="${STATION_OWNER:-jaikuon}"
NAME="${STATION_REPO:-station}"
REPO_URL="https://github.com/${OWNER}/${NAME}.git"
MIN_FREE_GIB=60
DRY_RUN=0
# For rehearsing on a disk image: STATION_TEST_DISK=/dev/loopN (skips the
# live-USB checks and stops before installing), STATION_ANSWER=YES.
TEST_DISK="${STATION_TEST_DISK:-}"
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

LOG=/tmp/station-install.log
exec > >(tee -a "$LOG") 2>&1

ESP_TYPE="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MS_DATA_TYPE="ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"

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
LARGEST=$(sfdisk --list-free "$DISK" | awk '$1 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {print $3}' | sort -n | tail -1)
LARGEST=${LARGEST:-0}
FREE_GIB=$(( LARGEST * SECTOR / 1024 / 1024 / 1024 ))
[ "$FREE_GIB" -ge "$MIN_FREE_GIB" ] ||
  die "Only ${FREE_GIB} GB of empty space. Run the Windows prep first; it shrinks Windows to make room."
LAST=$(parts | sed -n "s|^${DISK}p\([0-9]\+\)$|\1|p" | sort -n | tail -1)
P_BOOT=$(( LAST + 1 ))
P_ROOT=$(( LAST + 2 ))
info "Empty space: ${FREE_GIB} GB"

say "Here is the plan"
lsblk -o NAME,SIZE,FSTYPE,LABEL,PARTLABEL "$DISK" | sed 's/^/  /'
cat <<EOF

  Stays exactly as it is: every partition listed above, including Windows.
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

# --- 5. Partitions and filesystems ----------------------------------------------------

say "5/7  Making the station's partitions"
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
say "Done."
cat <<EOF
  Take the USB stick out, then press Enter to restart.
  The station starts by default. Windows is in the startup menu, and F12 at
  the Dell logo always reaches Windows Boot Manager directly.
EOF
ask "Press Enter to restart." >/dev/null
umount -R /mnt
reboot
