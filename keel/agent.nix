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
#   4. Javi's accounts. Jarvis signs in with Javi's Claude account, but
#      nothing else of his comes with that login: his claude.ai connectors
#      (Gmail, Drive, calendar...), the plugins and skills on his account,
#      pages published to it, cloud tasks and remote control are all off.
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
    # Wall 4: none of Javi's account comes along with the login.
    disableClaudeAiConnectors = true;
    enableArtifact = false;
    disableRemoteControl = true;
    permissions = {
      deny = [
        "Read(/${home}/.claude/.credentials.json)"
        "Read(/${home}/.claude/channels/discord/.env)"
        "Edit(/${home}/.claude/**)" # can't edit its own settings, plugins or charter
        "Edit(/${home}/.claude.json)"
        "WebFetch" # reading the web goes through the sandboxed shell, limited to the domains below
        "Artifact" # no pages published to Javi's claude.ai account
        "RemoteTrigger" # no cloud tasks on Javi's account
      ];
      denyInsteadOfPrompting = true;
    };
    sandbox = {
      enabled = true;
      autoAllowBashIfSandboxed = true;
      allowUnsandboxedCommands = false;
      # If the sandbox can't start, stop rather than run commands without it.
      failIfUnavailable = true;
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
      network = {
        allowedDomains = cfg.allowedDomains;
        # Without this, bypass-permissions mode lets sandboxed commands reach
        # any host not on the list; with it, everything else is refused.
        strictAllowlist = true;
      };
    };
  };
  settingsFile = pkgs.writeText "jarvis-settings.json" (builtins.toJSON settings);

  # A few switches only count in Jarvis's own user settings, not in the file
  # above: the plugins and skills synced from Javi's claude.ai account. This
  # sets them before every start and keeps everything else in that file
  # (Claude Code writes to it too). Jarvis itself can't edit it.
  userSettings = {
    syncClaudeAiPlugins = false;
    syncClaudeAiSkills = false;
    disableClaudeAiConnectors = true;
    # Also in the file above; the docs list this one for user settings too.
    sandbox.network.strictAllowlist = true;
  };
  enforceUserSettings = pkgs.writeShellApplication {
    name = "jarvis-user-settings";
    runtimeInputs = [
      pkgs.jq
      pkgs.coreutils
    ];
    text = ''
      f=${home}/.claude/settings.json
      want=${lib.escapeShellArg (builtins.toJSON userSettings)}
      tmp=$(mktemp "$f.XXXXXX")
      if [ -s "$f" ] && jq --argjson want "$want" '. * $want' "$f" >"$tmp" 2>/dev/null; then
        :
      else
        # Missing, empty or unreadable: keep the old one aside, start fresh.
        if [ -e "$f" ]; then mv -f "$f" "$f.unreadable"; fi
        printf '%s\n' "$want" >"$tmp"
      fi
      chmod 0600 "$tmp"
      mv -f "$tmp" "$f"
    '';
  };

  # Pairing Javi's Discord account with the bot (install/discord-pair.sh).
  # Who may talk to Jarvis is a wall Jarvis can't move, so this runs from
  # Javi's terminal with sudo, never through Jarvis.
  discordPair = pkgs.writeShellApplication {
    name = "station-discord-pair";
    runtimeInputs = [
      pkgs.jq
      pkgs.coreutils
    ];
    text = lib.removePrefix "#!/usr/bin/env bash\n" (builtins.readFile ../install/discord-pair.sh);
  };

  launcher = pkgs.writeShellScript "jarvis-launch" ''
    set -euo pipefail
    cd ${home}/work
    exec claude \
      --model ${lib.escapeShellArg cfg.model} \
      --settings ${settingsFile} \
      --permission-mode bypassPermissions \
      --channels plugin:discord@claude-plugins-official
  '';

  # Jarvis's tools. They go on its service's PATH and in its user profile:
  # its shell commands start from a login shell, which on NixOS sets PATH
  # afresh from the profiles, so the service's PATH alone doesn't reach them.
  jarvisPath = with pkgs; [
    claude-code
    bun # the Discord plugin runs on Bun
    socat # carries the sandbox's traffic to Claude Code's proxy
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
      discordPair
    ];

    # See jarvisPath: inside its sandbox, Jarvis's shell finds tools here.
    users.users.jarvis.packages = jarvisPath;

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
        # Wall 4 again, in case a settings file is ever missed.
        ENABLE_CLAUDEAI_MCP_SERVERS = "false";
        CLAUDE_CODE_DISABLE_ARTIFACT = "1";
      };
      serviceConfig = {
        User = "jarvis";
        Group = "jarvis";
        Type = "forking";
        WorkingDirectory = "${home}/work";
        RuntimeDirectory = "jarvis";
        RuntimeDirectoryMode = "0750";
        ExecStartPre = "${enforceUserSettings}/bin/jarvis-user-settings";
        ExecStart = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock new-session -d -s jarvis -x 220 -y 50 ${launcher}";
        ExecStop = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock kill-server";
        Restart = "always";
        RestartSec = "30s";

        # The charter is mounted read-only, so Jarvis can read it but never rewrite it.
        BindReadOnlyPaths = [ "/etc/station/jarvis-charter.md:${home}/.claude/CLAUDE.md" ];

        # Walls. (No namespace or syscall filters: Claude Code's own sandbox
        # needs user namespaces to work. And nothing that covers part of
        # /proc: no ProtectKernelTunables or ProtectKernelLogs, and
        # ProtectHostname only as "private". Those lay read-only copies over
        # bits of /proc, and then the kernel won't let the sandbox mount its
        # own /proc ("can't mount /proc"), so no shell command can run.
        # tests/default.nix checks this. They only matter to root anyway:
        # Jarvis has no capabilities at all, /proc/sys is root's to change,
        # and this kernel keeps its log from non-root.)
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
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        # "private", not true: true also covers /proc/sys/kernel/hostname and
        # domainname, which stops the sandbox's /proc just the same. Private
        # still gives Jarvis its own hostname that can't reach the station's.
        ProtectHostname = "private";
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
