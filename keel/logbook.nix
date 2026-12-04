# The logbook and the paint locker. Keel.
{
  config,
  pkgs,
  ...
}:
let
  tools = config.station.tools;
  captain = config.station.captain;
in
{
  # Notice shutdowns that didn't happen cleanly (battery died, frozen, power
  # button held). The next boot leaves Jarvis a note with the time and the
  # last log lines, and Jarvis tells Javi.
  systemd.services.station-logbook = {
    description = "Station logbook: record clean and missed shutdowns";
    wantedBy = [ "multi-user.target" ];
    after = [
      "local-fs.target"
      "systemd-journald.service"
      "systemd-tmpfiles-setup.service"
    ];
    path = [ pkgs.systemd ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${tools}/bin/station logbook boot";
      ExecStop = "${tools}/bin/station logbook shutdown";
    };
  };

  # The paint locker: colours, wallpapers and wording Jarvis may change on its
  # own. Data only. `station paint` validates every value before it touches
  # the desktop, and falls back to the defaults if anything is off.
  systemd.tmpfiles.rules = [
    "d /var/lib/station/paint 0755 jarvis jarvis -"
    "d /var/lib/station/paint/wallpapers 0755 jarvis jarvis -"
    "C /var/lib/station/paint/watches.json 0644 jarvis jarvis - ${../paint/watches.json}"
  ];

  # Repaint the desk when the watch changes (checked every 5 minutes and at login).
  systemd.user.services.station-watch = {
    description = "Paint the desk for the current watch";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" ];
    unitConfig.ConditionUser = captain;
    path = [
      pkgs.awww
      pkgs.glib # gsettings: light or dark apps
      pkgs.procps
      pkgs.mako
      pkgs.resvg
      tools
    ];
    environment.STATION_WALLPAPERS = "${config.station.wallpapers}";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${tools}/bin/station paint render";
    };
  };
  systemd.user.timers.station-watch = {
    wantedBy = [ "timers.target" ];
    unitConfig.ConditionUser = captain;
    timerConfig = {
      OnCalendar = "*:0/5";
      Unit = "station-watch.service";
    };
  };
}
