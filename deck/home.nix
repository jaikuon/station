# The deck: Javi's desktop and apps, as home-manager config for `javi`.
# Jarvis may propose changes to anything in deck/. Deck code runs as Javi,
# never as root, and can't change NixOS settings (home-manager keeps the two
# apart), so a deck change can't reach the keel.
{
  config,
  lib,
  osConfig,
  ...
}:
let
  watchDir = "${config.xdg.stateHome}/station/watch";
in
{
  imports = [
    ./niri.nix
    ./bar.nix
    ./terminal.nix
    ./apps.nix
  ];

  _module.args.watchDir = watchDir;

  home.stateVersion = "26.11";
  xdg.enable = true;

  # Before the first watch is painted, write the default colours so niri,
  # the bar and the terminal always have something to include.
  home.activation.stationWatchDefaults = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    if [ ! -e ${watchDir}/niri.kdl ]; then
      run ${osConfig.station.tools}/bin/station paint render --defaults-only || true
    fi
  '';
}
