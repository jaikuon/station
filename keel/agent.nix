# Jarvis: Claude Code running around the clock as an unprivileged user,
# talking to Javi on Discord. Keel.
#
# Walls, from the outside in:
#   1. The operating system. Jarvis is the `jarvis` user: no admin rights,
#      no way into /home, no access to the home network or the tailnet,
#      and it can only write to its cabin, the paint locker, its courier
#      inbox and the freeze switch.
#   2. Claude Code's own sandbox for shell commands: network limited to the
#      domains below, credentials hidden.
#   3. Its rules (RULES.md and the charter), loaded read-only.
# Jarvis runs without permission prompts inside those walls, because an
# unattended session that stops to ask would just sit there until morning.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  inherit (lib) mkOption types;
  cfg = config.station.agent;
  tools = config.station.tools;

  home = "/var/lib/jarvis";

  # Claude Code settings for Jarvis, passed with --settings so they outrank
  # anything in its own (writable) user settings.
  settings = {
    model = cfg.model;
    enabledPlugins."discord@claude-plugins-official" = true;
    cleanupPeriodDays = 90;
    permissions = {
      deny = [
        "Read(/${home}/.claude/.credentials.json)"
        "Read(/${home}/.claude/channels/discord/.env)"
        "Edit(/${home}/.claude/**)" # can't edit its own settings, plugins or charter
        "Edit(/${home}/.claude.json)"
        "WebFetch" # reading the web goes through the sandboxed shell, limited to the domains below
      ];
      denyInsteadOfPrompting = true;
    };
    sandbox = {
      enabled = true;
      autoAllowBashIfSandboxed = true;
      allowUnsandboxedCommands = false;
      filesystem = {
        allowWrite = [
          home # its cabin (caches, clones, logbook)...
          "/var/lib/station/paint"
          "/var/lib/courier/inbox/jarvis"
          "/var/lib/station/notes"
          "/var/lib/station/flags"
        ];
        denyWrite = [
          "${home}/.claude" # ...except its own Claude settings, plugins and charter
          "${home}/.claude.json"
        ];
        denyRead = [
          "~/.claude/.credentials.json"
          "~/.claude/channels/discord/.env"
        ];
      };
      network.allowedDomains = cfg.allowedDomains;
    };
  };
  settingsFile = pkgs.writeText "jarvis-settings.json" (builtins.toJSON settings);

  launcher = pkgs.writeShellScript "jarvis-launch" ''
    set -euo pipefail
    cd ${home}/work
    exec claude \
      --model ${lib.escapeShellArg cfg.model} \
      --settings ${settingsFile} \
      --permission-mode bypassPermissions \
      --channels plugin:discord@claude-plugins-official
  '';

  jarvisPath = with pkgs; [
    claude-code
    bun # the Discord plugin runs on Bun
    tmux
    git
    nix
    coreutils
    findutils
    gnugrep
    gnused
    gawk
    diffutils
    which
    jq
    ripgrep
    curl
    python3
    snapper
    systemd
    tools
  ];

  privateRanges = [
    "10.0.0.0/8"
    "172.16.0.0/12"
    "192.168.0.0/16"
    "100.64.0.0/10" # the tailnet
    "169.254.0.0/16"
    "fc00::/7"
    "fe80::/10"
  ];

  bells = {
    morning = "*-*-* 08:30:00";
    evening = "*-*-* 18:00:00";
    night = "*-*-* 02:15:00";
  };
in
{
  options.station.agent = {
    enable = mkOption {
      type = types.bool;
      default = true;
    };
    model = mkOption {
      type = types.str;
      default = "sonnet";
      description = "Model for Jarvis's standing session. Sonnet keeps it light on Javi's plan.";
    };
    dailyBudgetTokens = mkOption {
      type = types.ints.positive;
      default = 600000;
      description = ''
        Tokens (input + output + cache writes, not cache reads) Jarvis may use
        per day before its own scheduled work stops. Javi's messages are always
        answered.
      '';
    };
    allowedDomains = mkOption {
      type = types.listOf types.str;
      default = [
        "github.com"
        "api.github.com"
        "raw.githubusercontent.com"
        "objects.githubusercontent.com"
        "codeload.github.com"
        "nixos.org"
        "search.nixos.org"
        "wiki.nixos.org"
        "discourse.nixos.org"
        "cache.nixos.org"
        "channels.nixos.org"
        "status.nixos.org"
        "niri-wm.github.io"
        "nix-community.github.io"
        "code.claude.com"
        "docs.claude.com"
      ];
    };
  };

  config = lib.mkIf cfg.enable {
    # Javi can use Claude Code on the station too; the welcome wizard needs it.
    environment.systemPackages = [
      pkgs.claude-code
      pkgs.bun
      pkgs.tmux
    ];

    environment.etc = {
      "station/jarvis-settings.json".source = settingsFile;
      "station/jarvis.json".text = builtins.toJSON {
        inherit (cfg) model dailyBudgetTokens;
        bells = builtins.attrNames bells;
      };
      "station/jarvis-charter.md".source = ../agent/CHARTER.md;
    };

    systemd.tmpfiles.rules = [
      "d ${home}/work 0750 jarvis jarvis -"
      "d ${home}/.claude 0700 jarvis jarvis -"
      "d ${home}/.claude/channels 0700 jarvis jarvis -"
      "d ${home}/.claude/channels/discord 0700 jarvis jarvis -"
      "f ${home}/.claude/CLAUDE.md 0644 jarvis jarvis -"
      # Jarvis's working notes start from the template; after that they're its own.
      "C ${home}/work/CLAUDE.md 0640 jarvis jarvis - ${../agent/WORKSPACE.md}"
    ];

    systemd.services.jarvis = {
      description = "Jarvis, keeper of the station";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [
        "network-online.target"
        "systemd-tmpfiles-setup.service"
      ];
      # Jarvis only starts once the welcome wizard has given it a Discord bot.
      unitConfig.ConditionPathExists = "${home}/.claude/channels/discord/.env";
      path = jarvisPath;
      environment = {
        HOME = home;
        LANG = "C.UTF-8";
        TERM = "xterm-256color";
      };
      serviceConfig = {
        User = "jarvis";
        Group = "jarvis";
        Type = "forking";
        WorkingDirectory = "${home}/work";
        RuntimeDirectory = "jarvis";
        RuntimeDirectoryMode = "0750";
        ExecStart = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock new-session -d -s jarvis -x 220 -y 50 ${launcher}";
        ExecStop = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock kill-server";
        Restart = "always";
        RestartSec = "30s";

        # The charter is mounted read-only, so Jarvis can read it but never rewrite it.
        BindReadOnlyPaths = [ "/etc/station/jarvis-charter.md:${home}/.claude/CLAUDE.md" ];

        # Walls. (No namespace or syscall filters: Claude Code's own sandbox
        # needs user namespaces to work.)
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ReadWritePaths = [
          home
          "/var/lib/station/paint"
          "/var/lib/station/notes"
          "/var/lib/station/flags"
          "/var/lib/courier/inbox/jarvis"
          "/nix/var/nix/daemon-socket"
        ];
        PrivateTmp = true;
        PrivateDevices = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectKernelLogs = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        ProtectHostname = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        RestrictRealtime = true;
        CapabilityBoundingSet = "";
        AmbientCapabilities = "";
        IPAddressDeny = privateRanges; # no home network, no tailnet

        # Manners on an 8 GB laptop.
        MemoryHigh = "2G";
        MemoryMax = "3G";
        CPUWeight = 40;
        IOWeight = 40;
        Nice = 5;
      };
    };

    # The ship's bells: three times a day the station nudges Jarvis to keep
    # its watch. Each bell checks the usage budget and the freeze first.
    systemd.services."jarvis-bell@" = {
      description = "Ring the %i bell for Jarvis";
      path = [
        pkgs.tmux
        tools
      ];
      environment.HOME = home;
      serviceConfig = {
        Type = "oneshot";
        User = "jarvis";
        Group = "jarvis";
        ExecStart = "${tools}/bin/station bell %i";
      };
    };
    systemd.timers = lib.mapAttrs' (
      name: when:
      lib.nameValuePair "jarvis-bell-${name}" {
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = when;
          RandomizedDelaySec = "3min";
          Unit = "jarvis-bell@${name}.service";
        };
      }
    ) bells;
  };
}
