# Startup. Keel.
#
# The laptop's own EFI partition (shared with Windows) only gets the tiny
# systemd-boot program; kernels live on the station's own 1 GB boot partition
# (XBOOTLDR), so a small Windows EFI partition never fills up.
#
# Three ways into Windows, and the last one never depends on Linux:
#   1. the "Restart into Windows" button (firmware BootNext, no chainloading)
#   2. picking Windows in the startup menu
#   3. F12 at the Dell logo -> Windows Boot Manager
{
  config,
  pkgs,
  ...
}:
let
  tools = config.station.tools;
in
{
  boot.loader = {
    timeout = 4;
    efi = {
      canTouchEfiVariables = true;
      efiSysMountPoint = "/efi";
    };
    systemd-boot = {
      enable = true;
      xbootldrMountPoint = "/boot";
      editor = false; # no editing kernel options at the boot menu
      configurationLimit = 8;
      consoleMode = "max";
      # If device encryption ever comes back on in Windows, choosing Windows
      # in the menu reboots straight into Windows Boot Manager instead of
      # chainloading it, so there's no BitLocker recovery screen.
      rebootForBitlocker = true;
    };
  };

  # Restart into Windows: set the firmware's one-time BootNext to Windows Boot
  # Manager and reboot. Windows then starts exactly as if picked with F12.
  systemd.services.station-windows = {
    description = "Restart into Windows";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${tools}/bin/station windows --now";
    };
  };

  # Windows updates sometimes move Windows Boot Manager to the front of the
  # firmware boot order. Each time the station starts, put it back second.
  # This only reorders entries; it never deletes one.
  systemd.services.station-bootorder = {
    description = "Keep the station first in the firmware boot order";
    wantedBy = [ "multi-user.target" ];
    after = [ "local-fs.target" ];
    path = [ pkgs.efibootmgr ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${tools}/bin/station bootorder";
    };
  };

  # The captain may press "Restart into Windows" without typing a password.
  security.polkit.extraConfig = ''
    polkit.addRule(function(action, subject) {
      if (action.id == "org.freedesktop.systemd1.manage-units" &&
          action.lookup("unit") == "station-windows.service" &&
          action.lookup("verb") == "start" &&
          subject.user == "${config.station.captain}") {
        return polkit.Result.YES;
      }
    });
  '';
}
