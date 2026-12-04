# Terminal, launcher, notifications, lock screen and the station menu. Deck.
# Each app includes a colour file from the watch directory, written by
# `station paint render`.
{
  pkgs,
  watchDir,
  ...
}:
let
  stationLock = pkgs.writeShellScriptBin "station-lock" ''
    exec ${pkgs.swaylock}/bin/swaylock -f -C ${watchDir}/swaylock.conf "$@"
  '';

  # Mod+X, or click the anchor in the bar.
  stationMenu = pkgs.writeShellScriptBin "station-menu" ''
    set -u
    pick() { ${pkgs.fuzzel}/bin/fuzzel --dmenu --prompt "$1" --lines "$2"; }
    choice=$(printf '%s\n' \
      "Restart into Windows" \
      "Freeze changes (exam mode, 7 days)" \
      "Thaw changes" \
      "Station status" \
      "Lock the screen" | pick "station ❯ " 5) || exit 0
    case "$choice" in
      "Restart into Windows")
        sure=$(printf '%s\n' "No, stay here" "Yes, restart into Windows now" | pick "Sure? ❯ " 2) || exit 0
        if [ "$sure" = "Yes, restart into Windows now" ]; then
          systemctl start station-windows.service
        fi ;;
      "Freeze changes (exam mode, 7 days)")
        station freeze --days 7 --reason "exam mode" \
          && ${pkgs.libnotify}/bin/notify-send "Station frozen" "No changes for 7 days. Thaw anytime from this menu." ;;
      "Thaw changes")
        station thaw && ${pkgs.libnotify}/bin/notify-send "Station thawed" "Merged changes will apply again." ;;
      "Station status")
        ${pkgs.foot}/bin/foot --title "station status" sh -c 'station status; echo; printf "Press Enter to close."; read -r _' ;;
      "Lock the screen")
        ${stationLock}/bin/station-lock ;;
    esac
  '';
in
{
  home.packages = [
    stationLock
    stationMenu
  ];

  programs.foot = {
    enable = true;
    settings = {
      main = {
        include = "${watchDir}/foot.ini";
        font = "DM Mono:size=11";
        pad = "14x12";
      };
      mouse.hide-when-typing = "yes";
      scrollback.lines = 10000;
    };
  };

  programs.fuzzel = {
    enable = true;
    settings = {
      main = {
        include = "${watchDir}/fuzzel.ini";
        font = "DM Mono:size=12";
        terminal = "foot -e";
        prompt = "\"❯ \"";
        width = 42;
        lines = 10;
        horizontal-pad = 18;
        vertical-pad = 12;
      };
      border = {
        radius = 10;
        width = 1;
      };
    };
  };

  services.mako = {
    enable = true;
    settings = {
      font = "Literata 11";
      width = 380;
      padding = "12";
      border-size = 1;
      border-radius = 10;
      default-timeout = 8000;
    };
    # The watch's colours. Appended last so nothing after it lands in a
    # section of the included file.
    extraConfig = "include=${watchDir}/mako.ini";
  };

  services.swayidle = {
    enable = true;
    timeouts = [
      {
        timeout = 600;
        command = "${stationLock}/bin/station-lock";
      }
      {
        timeout = 900;
        command = "niri msg action power-off-monitors";
      }
    ];
    events = {
      before-sleep = "${stationLock}/bin/station-lock";
    };
  };
}
