# The keel: everything that runs as root or decides who may do what.
# Bosun can't propose changes to anything under keel/, hosts/, tools/,
# agent/, install/, .github/, flake.nix, flake.lock or RULES.md. Changes here
# reach the laptop only after Javi approves them on the laptop itself
# (`sudo station approve`), so someone holding his GitHub login still can't
# get admin control of the station.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  inherit (lib) mkOption types;
  cfg = config.station;
in
{
  imports = [
    ./boot.nix
    ./disks.nix
    ./users.nix
    ./network.nix
    ./desktop.nix
    ./hardware-tweaks.nix
    ./agent.nix
    ./courier.nix
    ./deploy.nix
    ./logbook.nix
    ./local-ai.nix
  ];

  options.station = {
    captain = mkOption {
      type = types.str;
      default = "javi";
      description = "The human in charge. Owns the desktop and approves keel changes.";
    };

    repo = {
      owner = mkOption {
        type = types.str;
        default = "jaikuon";
      };
      name = mkOption {
        type = types.str;
        default = "station";
      };
      branch = mkOption {
        type = types.str;
        default = "main";
      };
      private = mkOption {
        type = types.bool;
        default = false;
        description = "Private repos are fetched with the courier's deploy key instead of anonymously.";
      };
    };

    tools = mkOption {
      type = types.package;
      default = pkgs.callPackage ../tools { };
      readOnly = true;
      description = "The station command (apply, courier, paint, logbook, ...).";
    };

    wallpapers = mkOption {
      type = types.package;
      default = pkgs.callPackage ../deck/art { };
      readOnly = true;
    };
  };

  config = {
    nixpkgs.config.allowUnfree = true; # claude-code, google-chrome, vscode, obsidian, discord

    time.timeZone = "America/New_York";
    # Windows keeps the hardware clock in local time; Linux adapts so Windows
    # never has to be changed.
    time.hardwareClockInLocalTime = true;
    i18n.defaultLocale = "en_US.UTF-8";

    nix.settings = {
      experimental-features = [
        "nix-command"
        "flakes"
      ];
      auto-optimise-store = true;
      trusted-users = [ "root" ];
    };
    nix.gc = {
      automatic = true;
      dates = "weekly";
      options = "--delete-older-than 21d";
    };

    environment.systemPackages = [
      cfg.tools
      pkgs.git
      pkgs.efibootmgr
      pkgs.btrfs-progs
      pkgs.htop
      pkgs.ripgrep
      pkgs.jq
    ];

    environment.etc = {
      "station/RULES.md".source = ../RULES.md;
      "station/repo.json".text = builtins.toJSON {
        inherit (cfg.repo)
          owner
          name
          branch
          private
          ;
        captain = cfg.captain;
      };
      # GitHub's published SSH host key (docs.github.com, "GitHub's SSH key fingerprints").
      "station/github_known_hosts".text = ''
        github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl
      '';
    };

    users.groups.station = { };

    systemd.tmpfiles.rules = [
      "d /var/lib/station 0755 root root -"
      # freeze switch: Javi and Bosun may both flip it
      "d /var/lib/station/flags 2775 root station -"
      # notes from the system to Bosun (missed shutdowns, held changes, rollbacks)
      "d /var/lib/station/notes 2770 root station -"
    ];
  };
}
