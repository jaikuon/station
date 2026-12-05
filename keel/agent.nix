# Bosun: Claude Code running around the clock as an unprivileged user,
# talking to Javi on Discord. Keel.
#
# Walls, from the outside in:
#   1. The operating system. Bosun is the `jarvis` user: no admin rights,
#      no way into /home, no access to the home network or the tailnet,
#      and it can only write to its cabin, the paint locker, the shelf, its courier
#      inbox and the freeze switch.
#   2. Claude Code's own sandbox for shell commands: network limited to the
#      domains below, credentials hidden.
#   3. Its rules (RULES.md and the charter), loaded read-only.
#   4. Javi's accounts. Bosun signs in with Javi's Claude account, but
#      nothing else of his comes with that login: his claude.ai connectors
#      (Gmail, Drive, calendar...), the plugins and skills on his account,
#      pages published to it, cloud tasks and remote control are all off.
#      The backup brain's NanoGPT key is readable only by Claude Code's key
#      helper, never by Bosun's tools.
#
# Two brains: Claude on Javi's plan, and a backup (GLM through NanoGPT) run
# by the deckhand. `station brain` (root, every two minutes) moves Bosun to
# the backup when Claude's usage runs out and back when it returns. The
# deckhand also takes work Bosun hands it, so bulk work skips Javi's plan.
# Bosun runs without permission prompts inside those walls, because an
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
  glmConfig = "${home}/.claude-glm"; # the backup brain's Claude Code folder: no Claude login in it
  keyFile = "/var/lib/station/brain/nanogpt.key";

  # Claude Code settings for Bosun, passed with --settings so they outrank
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
        "Edit(/${glmConfig}/**)"
        # Project settings could carry hooks or a key helper that run outside
        # the sandbox. Claude Code guards these already; this says it twice.
        "Edit(/${home}/work/.claude/settings.json)"
        "Edit(/${home}/work/.claude/settings.local.json)"
        "Read(/${keyFile})"
        "Edit(/${keyFile})"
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
          "/var/lib/station/shelf"
          "/var/lib/courier/inbox/jarvis"
          "/var/lib/station/notes"
          "/var/lib/station/flags"
        ];
        denyWrite = [
          "${home}/.claude" # ...except its own Claude settings, plugins and charter
          "${home}/.claude.json"
          glmConfig
          "${home}/work/.claude/settings.json"
          "${home}/work/.claude/settings.local.json"
        ];
        denyRead = [
          "~/.claude/.credentials.json"
          "~/.claude/channels/discord/.env"
          keyFile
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

  # The deckhand: the same walls, no Discord plugin (it talks to Discord
  # itself), and the NanoGPT key fed in by a helper Claude Code runs outside
  # the sandbox, so the key never sits in an environment variable.
  deckhandSettings = removeAttrs settings [ "model" ] // {
    enabledPlugins."discord@claude-plugins-official" = false;
    apiKeyHelper = "${pkgs.coreutils}/bin/cat ${keyFile}";
  };
  # The probe asks Claude one tiny question to see if its usage is back.
  probeSettings = settings // {
    enabledPlugins."discord@claude-plugins-official" = false;
  };

  # A few switches only count in Bosun's own user settings, not in the file
  # above: the plugins and skills synced from Javi's claude.ai account. This
  # sets them before every start and keeps everything else in that file
  # (Claude Code writes to it too). Bosun itself can't edit it.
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
  # Who may talk to Bosun is a wall Bosun can't move, so this runs from
  # Javi's terminal with sudo, never through Bosun.
  discordPair = pkgs.writeShellApplication {
    name = "station-discord-pair";
    runtimeInputs = [
      pkgs.jq
      pkgs.coreutils
    ];
    text = lib.removePrefix "#!/usr/bin/env bash\n" (builtins.readFile ../install/discord-pair.sh);
  };

  # Walls shared by everything that runs as Bosun: the keeper, the deckhand
  # and the probe. (No namespace or syscall filters: Claude Code's own
  # sandbox needs user namespaces to work. And nothing that covers part of
  # /proc: no ProtectKernelTunables or ProtectKernelLogs, and ProtectHostname
  # only as "private". Those lay read-only copies over bits of /proc, and
  # then the kernel won't let the sandbox mount its own /proc ("can't mount
  # /proc"), so no shell command can run. tests/default.nix checks this. They
  # only matter to root anyway: Bosun has no capabilities at all, /proc/sys
  # is root's to change, and this kernel keeps its log from non-root.)
  walls = {
    User = "jarvis";
    Group = "jarvis";
    WorkingDirectory = "${home}/work";
    # The charter is mounted read-only, so Bosun can read it but never rewrite it.
    BindReadOnlyPaths = [
      "/etc/station/jarvis-charter.md:${home}/.claude/CLAUDE.md"
      "/etc/station/jarvis-charter.md:${glmConfig}/CLAUDE.md"
    ];
    NoNewPrivileges = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    ReadWritePaths = [
      home
      "/var/lib/station/paint"
      "/var/lib/station/shelf"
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
    # still gives Bosun its own hostname that can't reach the station's.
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

  bosunEnv = {
    HOME = home;
    LANG = "C.UTF-8";
    # Wall 4 again, in case a settings file is ever missed.
    ENABLE_CLAUDEAI_MCP_SERVERS = "false";
    CLAUDE_CODE_DISABLE_ARTIFACT = "1";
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

  # Bosun's tools. They go on its service's PATH and in its user profile:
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
      description = "Model for Bosun's standing session. Sonnet keeps it light on Javi's plan.";
    };
    deckhand = {
      weeklyTokens = mkOption {
        type = types.ints.positive;
        default = 40000000;
        description = ''
          NanoGPT tokens the deckhand may use per week (Monday to Monday,
          UTC) before it stops its own work: jobs and watches. Javi's
          subscription allows about 60M; the rest stays his. Javi's messages
          are always answered.
        '';
      };
      jobTokens = mkOption {
        type = types.ints.positive;
        default = 20000000;
        description = "Of those, how many the jobs Bosun hands over may use.";
      };
      compactWindow = mkOption {
        type = types.ints.positive;
        default = 100000;
        description = "Tokens of conversation before the backup brain summarizes and carries on.";
      };
    };
    dailyBudgetTokens = mkOption {
      type = types.ints.positive;
      default = 600000;
      description = ''
        Tokens (input + output + cache writes, not cache reads) Bosun may use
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

    # See jarvisPath: inside its sandbox, Bosun's shell finds tools here.
    users.users.jarvis.packages = jarvisPath;

    environment.etc = {
      "station/jarvis-settings.json".source = settingsFile;
      "station/jarvis.json".text = builtins.toJSON {
        inherit (cfg) model dailyBudgetTokens;
        bells = builtins.attrNames bells;
      };
      "station/jarvis-charter.md".source = ../agent/CHARTER.md;
      "station/deckhand-settings.json".text = builtins.toJSON deckhandSettings;
      "station/jarvis-probe-settings.json".text = builtins.toJSON probeSettings;
      "station/deckhand.json".text = builtins.toJSON {
        inherit (cfg.deckhand) weeklyTokens jobTokens compactWindow;
      };
    };

    systemd.tmpfiles.rules = [
      "d ${home}/work 0750 jarvis jarvis -"
      "d ${home}/.claude 0700 jarvis jarvis -"
      "d ${home}/.claude/channels 0700 jarvis jarvis -"
      "d ${home}/.claude/channels/discord 0700 jarvis jarvis -"
      "f ${home}/.claude/CLAUDE.md 0644 jarvis jarvis -"
      # Bosun's working notes start from the template; after that they're its own.
      "C ${home}/work/CLAUDE.md 0640 jarvis jarvis - ${../agent/WORKSPACE.md}"
      # the backup brain
      "d /var/lib/station/brain 0755 root root -"
      "d ${glmConfig} 0700 jarvis jarvis -"
      "f ${glmConfig}/CLAUDE.md 0644 jarvis jarvis -"
      "d ${home}/deckhand 0750 jarvis jarvis -"
      "d ${home}/deckhand/queue 0750 jarvis jarvis -"
      "d ${home}/deckhand/done 0750 jarvis jarvis -"
      "d ${home}/deckhand/bells 0750 jarvis jarvis -"
      "d ${home}/deckhand/log 0750 jarvis jarvis -"
    ];

    systemd.services.jarvis = {
      description = "Bosun, keeper of the station";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [
        "network-online.target"
        "systemd-tmpfiles-setup.service"
      ];
      # Bosun only starts once the welcome wizard has given it a Discord bot.
      unitConfig.ConditionPathExists = "${home}/.claude/channels/discord/.env";
      path = jarvisPath;
      environment = bosunEnv // {
        TERM = "xterm-256color";
      };
      serviceConfig = walls // {
        Type = "forking";
        RuntimeDirectory = "jarvis";
        RuntimeDirectoryMode = "0750";
        # While the backup brain is on, Claude-Bosun stays down (the deckhand
        # is Bosun then); `station brain` starts it again when Claude's back.
        ExecCondition = "${tools}/bin/station brain wants-claude";
        ExecStartPre = "${enforceUserSettings}/bin/jarvis-user-settings";
        ExecStart = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock new-session -d -s jarvis -x 220 -y 50 ${launcher}";
        ExecStop = "${pkgs.tmux}/bin/tmux -S /run/jarvis/tmux.sock kill-server";
        Restart = "always";
        RestartSec = "30s";
      };
    };

    # The deckhand: the backup brain, and Bosun's helper the rest of the time.
    systemd.services.jarvis-deckhand = {
      description = "The deckhand, Bosun's backup brain and helper";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [
        "network-online.target"
        "systemd-tmpfiles-setup.service"
      ];
      # Starts once Javi has given it a NanoGPT key (`station brain setup`).
      unitConfig.ConditionPathExists = keyFile;
      path = jarvisPath;
      environment = bosunEnv // {
        TERM = "dumb";
        PYTHONUNBUFFERED = "1";
      };
      serviceConfig = walls // {
        ExecStart = "${tools}/bin/station deckhand";
        Restart = "always";
        RestartSec = "30s";
      };
    };

    # One tiny question to Claude on Bosun's own login: is its usage back?
    systemd.services.jarvis-probe = {
      description = "Ask Claude whether Bosun's usage is back";
      path = jarvisPath;
      environment = bosunEnv // {
        TERM = "dumb";
      };
      serviceConfig = walls // {
        Type = "oneshot";
        ExecStart = "${tools}/bin/station brain probe";
        TimeoutStartSec = "300s";
      };
    };

    # Which brain: every two minutes root looks at Claude-Bosun's screen for
    # the usage-limit message, or (on the backup) asks the probe.
    systemd.services.station-brain = {
      description = "Move Bosun between Claude and the backup brain";
      path = [
        pkgs.tmux
        pkgs.systemd
        tools
      ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${tools}/bin/station brain tick";
      };
    };
    # The ship's bells: three times a day the station nudges Bosun to keep
    # its watch. Each bell checks the usage budget and the freeze first.
    systemd.services."jarvis-bell@" = {
      description = "Ring the %i bell for Bosun";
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
    ) bells
    // {
      station-brain = {
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnBootSec = "3min";
          OnUnitActiveSec = "2min";
        };
      };
    };
  };
}
