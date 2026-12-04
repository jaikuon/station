# Who lives on the station. Keel.
{
  config,
  pkgs,
  ...
}:
let
  captain = config.station.captain;
in
{
  users.mutableUsers = true; # passwords live on the laptop, never in the repo

  users.users.${captain} = {
    isNormalUser = true;
    description = "Javi";
    extraGroups = [
      "wheel" # admin, always with a password
      "networkmanager"
      "video"
      "audio"
      "station" # may freeze and thaw changes
    ];
  };

  # Jarvis: a system user with no admin rights and no way into /home.
  users.users.jarvis = {
    isSystemUser = true;
    group = "jarvis";
    description = "Jarvis, keeper of the station";
    home = "/var/lib/jarvis";
    createHome = true;
    homeMode = "750";
    shell = pkgs.bashInteractive;
    extraGroups = [
      "station" # may freeze and thaw, read notes
      "systemd-journal" # may read system logs, to look after the station
    ];
  };
  users.groups.jarvis = { };

  # Root can't log in. Admin work goes through the captain's password.
  users.users.root.hashedPassword = "!";
  security.sudo = {
    wheelNeedsPassword = true;
    execWheelOnly = true;
  };
}
