# The courier: the only thing on the station that can write to GitHub. Keel.
#
# It holds a deploy key (added once, by Javi, in the repo's settings). Jarvis
# never sees that key. Jarvis drops a proposal (a git bundle plus a short
# plain-English note) in its inbox; the courier checks it only touches
# deck/, paint/, docs/ or README.md, then pushes it as a `jarvis/...` branch.
# A GitHub ruleset stops anyone, the deploy key included, from pushing to
# main directly. Merging stays with Javi.
{
  config,
  pkgs,
  ...
}:
let
  tools = config.station.tools;
  hardening = {
    NoNewPrivileges = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    PrivateTmp = true;
    PrivateDevices = true;
    ProtectKernelTunables = true;
    ProtectKernelModules = true;
    ProtectControlGroups = true;
    RestrictSUIDSGID = true;
    LockPersonality = true;
    CapabilityBoundingSet = "";
    ReadWritePaths = [ "/var/lib/courier" ];
  };
in
{
  users.users.courier = {
    isSystemUser = true;
    group = "courier";
    home = "/var/lib/courier";
    createHome = true;
    homeMode = "751"; # Jarvis may pass through to its inbox, nothing more
  };
  users.groups.courier = { };

  systemd.tmpfiles.rules = [
    "d /var/lib/courier 0751 courier courier -"
    "d /var/lib/courier/.ssh 0700 courier courier -"
    "d /var/lib/courier/inbox 0755 courier courier -"
    # setgid: whatever lands in an inbox belongs to the courier's group, so it
    # can read it (without this, root's and Jarvis's files were unreadable).
    "d /var/lib/courier/inbox/jarvis 2770 jarvis courier -"
    "d /var/lib/courier/inbox/captain 2770 root courier -"
    "d /var/lib/courier/outbox 0755 courier courier -"
    "d /var/lib/courier/rejected 0750 courier courier -"
  ];

  # Make the deploy key on first boot. The welcome wizard shows the public half.
  systemd.services.courier-keygen = {
    description = "Make the courier's GitHub deploy key";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-tmpfiles-setup.service" ];
    unitConfig.ConditionPathExists = "!/var/lib/courier/.ssh/id_ed25519";
    path = [ pkgs.openssh ];
    serviceConfig = hardening // {
      Type = "oneshot";
      User = "courier";
      Group = "courier";
      ExecStart = "${pkgs.openssh}/bin/ssh-keygen -q -t ed25519 -N '' -C station-courier -f /var/lib/courier/.ssh/id_ed25519";
    };
  };

  systemd.services.courier = {
    description = "Courier: deliver proposals to GitHub";
    path = [
      pkgs.git
      pkgs.openssh
    ];
    serviceConfig = hardening // {
      Type = "oneshot";
      User = "courier";
      Group = "courier";
      ExecStart = "${tools}/bin/station courier";
    };
  };
  systemd.paths.courier = {
    wantedBy = [ "paths.target" ];
    pathConfig.PathModified = [
      "/var/lib/courier/inbox/jarvis"
      "/var/lib/courier/inbox/captain"
    ];
  };
  systemd.timers.courier = {
    wantedBy = [ "timers.target" ];
    timerConfig.OnCalendar = "*:0/5"; # safety net if a path event is missed
  };
}
