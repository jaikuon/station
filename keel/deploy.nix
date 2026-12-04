# How merged changes reach the laptop. Keel.
#
# Every 10 minutes `station apply` looks at GitHub's main branch:
#   - nothing new, frozen, or a commit marked bad: do nothing
#   - only deck/paint/docs changed: build, switch, health check, roll back if
#     anything broke
#   - keel changed: hold it until Javi runs `sudo station approve` on the
#     laptop (official NixOS updates in flake.lock pass on their own once the
#     commit is confirmed to be on the official release branch)
{
  config,
  pkgs,
  ...
}:
let
  tools = config.station.tools;
in
{
  systemd.tmpfiles.rules = [
    "d /var/lib/station/apply 0755 root root -"
  ];

  systemd.services.station-apply = {
    description = "Apply merged changes from GitHub";
    path = [
      config.system.build.nixos-rebuild
      config.nix.package
      pkgs.git
      pkgs.openssh
      pkgs.curl
      pkgs.systemd
      pkgs.coreutils
      pkgs.util-linux
    ];
    environment.HOME = "/root";
    # This unit runs the switch itself; it must never be restarted by it.
    restartIfChanged = false;
    stopIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${tools}/bin/station apply";
      TimeoutStartSec = "3h";
      Nice = 10;
      IOSchedulingClass = "idle";
    };
  };

  systemd.timers.station-apply = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "5min";
      OnUnitInactiveSec = "10min";
    };
  };
}
