# niri, the compositor. Deck.
{ watchDir, ... }:
{
  xdg.configFile."niri/config.kdl".text =
    builtins.replaceStrings [ "@WATCH_DIR@" ] [ watchDir ] (builtins.readFile ./niri/config.kdl);
}
