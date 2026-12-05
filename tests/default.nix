# Checks run by `nix flake check` and CI. Keel.
{ pkgs, self }:
let
  system = pkgs.stdenv.hostPlatform.system;
  tools = self.packages.${system}.station-tools;
  hm = self.nixosConfigurations.station.config.home-manager.users.javi;
  niriConfig = pkgs.writeText "config.kdl" hm.xdg.configFile."niri/config.kdl".text;
in
{
  # Builds the station command and runs its unit tests (paint checks,
  # keel fingerprints, the courier's rules).
  station-tools = tools;

  wallpapers = self.packages.${system}.wallpapers;

  # niri must accept the config with each watch's colours included.
  niri-config =
    pkgs.runCommand "niri-config-check"
      {
        nativeBuildInputs = [
          pkgs.niri
          tools
        ];
      }
      ''
        export HOME=$TMPDIR XDG_STATE_HOME=$TMPDIR/state
        for w in day evening night; do
          station paint render --defaults-only --watch $w
          sed "s|^include \".*/niri.kdl\"|include \"$XDG_STATE_HOME/station/watch/niri.kdl\"|" ${niriConfig} > config.kdl
          niri validate -c config.kdl
        done
        touch $out
      '';

  # Claude Code's shell sandbox mounts its own /proc, and the kernel refuses
  # that when something covers part of the service's /proc. These options
  # do, so the keeper's service must not use them (ProtectHostname only as
  # "private").
  keeper-sandbox-proc =
    let
      services = self.nixosConfigurations.station.config.systemd.services;
      coveringIn =
        name:
        let
          sc = services.${name}.serviceConfig;
        in
        map (n: "${name}.service sets ${n}") (
          builtins.filter (n: (sc.${n} or false) == true) [
            "ProtectKernelTunables"
            "ProtectKernelLogs"
            "ProtectHostname"
          ]
          ++ builtins.filter (n: sc ? ${n}) [
            "ProtectProc"
            "ProcSubset"
          ]
        );
      covering = builtins.concatMap coveringIn [
        "jarvis"
        "jarvis-deckhand"
        "jarvis-probe"
      ];
    in
    if covering == [ ] then
      pkgs.runCommand "keeper-sandbox-proc-check" { } "touch $out"
    else
      throw "${builtins.concatStringsSep ", " covering}: that covers part of /proc and stops Claude Code's sandbox from starting";

  install-script = pkgs.runCommand "install-script-check" { nativeBuildInputs = [ pkgs.shellcheck ]; } ''
    shellcheck --severity=warning ${../install/install.sh} ${../install/first-watch.sh} ${../install/discord-pair.sh}
    touch $out
  '';
}
