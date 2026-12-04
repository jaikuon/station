# Disks. Keel.
#
# The installer only ever adds two partitions in the empty space Windows gave
# up: STATIONBOOT (1 GB, kernels) and "station" (btrfs, everything else).
# Linux never mounts the Windows partition.
{
  config,
  lib,
  ...
}:
let
  cfg = config.station.disks;
  sub = name: {
    device = "/dev/disk/by-label/station";
    fsType = "btrfs";
    options = [
      "subvol=${name}"
      "compress=zstd:1"
      "noatime"
    ];
  };
  timeline = users: {
    ALLOW_USERS = users;
    TIMELINE_CREATE = true;
    TIMELINE_CLEANUP = true;
    TIMELINE_LIMIT_HOURLY = 12;
    TIMELINE_LIMIT_DAILY = 7;
    TIMELINE_LIMIT_WEEKLY = 4;
    TIMELINE_LIMIT_MONTHLY = 0;
    TIMELINE_LIMIT_YEARLY = 0;
  };
in
{
  options.station.disks.espPartUuid = lib.mkOption {
    type = lib.types.strMatching "[0-9a-fA-F-]{36}";
    description = "PARTUUID of the laptop's EFI system partition, written by the installer.";
  };

  config = {
    fileSystems = {
      "/" = sub "@root";
      "/home" = sub "@home";
      "/nix" = sub "@nix";
      "/var/log" = sub "@log" // {
        neededForBoot = true;
      };
      # Jarvis's cabin: its notes, logbook and Claude Code state.
      "/var/lib/jarvis" = sub "@jarvis";

      "/boot" = {
        device = "/dev/disk/by-label/STATIONBOOT";
        fsType = "vfat";
        options = [
          "fmask=0077"
          "dmask=0077"
        ];
      };
      # Shared with Windows. Only systemd-boot's own files are written here.
      "/efi" = {
        device = "/dev/disk/by-partuuid/${cfg.espPartUuid}";
        fsType = "vfat";
        options = [
          "fmask=0077"
          "dmask=0077"
          "nofail" # a hiccup here must never stop the station from starting
        ];
      };
    };

    # 8 GB of RAM: compressed swap in memory instead of a swap partition.
    zramSwap = {
      enable = true;
      memoryPercent = 50;
    };

    # Snapshots of the captain's files and of Jarvis's cabin.
    # The system itself is covered by NixOS generations.
    services.snapper.configs = {
      home = timeline [ config.station.captain ] // {
        SUBVOLUME = "/home";
      };
      jarvis = timeline [ "jarvis" ] // {
        SUBVOLUME = "/var/lib/jarvis";
      };
    };
    systemd.tmpfiles.rules = [
      "v /home/.snapshots 0750 root root -"
      "v /var/lib/jarvis/.snapshots 0750 root root -"
    ];

    services.btrfs.autoScrub = {
      enable = true;
      interval = "monthly";
      fileSystems = [ "/" ];
    };
    services.fstrim.enable = true;
  };
}
