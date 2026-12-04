# The bar across the top: the watch, workspaces, the clock, the station's
# state, and the usual laptop things. Deck.
{
  osConfig,
  watchDir,
  ...
}:
let
  station = "${osConfig.station.tools}/bin/station";
in
{
  programs.waybar = {
    enable = true;
    systemd.enable = true;
    settings.main = {
      layer = "top";
      position = "top";
      height = 34;
      spacing = 6;
      modules-left = [
        "custom/watch"
        "niri/workspaces"
      ];
      modules-center = [ "clock" ];
      modules-right = [
        "custom/station"
        "network"
        "wireplumber"
        "battery"
        "tray"
      ];

      "custom/watch" = {
        exec = "${station} paint status --waybar";
        return-type = "json";
        interval = 60;
        signal = 8; # `station paint render` pokes the bar when the watch changes
        escape = true;
      };
      "custom/station" = {
        exec = "${station} status --waybar";
        return-type = "json";
        interval = 30;
        signal = 9;
        escape = true;
        on-click = "station-menu";
      };
      "niri/workspaces" = {
        format = "{index}";
      };
      clock = {
        format = "{:%a %d %b  %H:%M}";
        tooltip-format = "<tt>{calendar}</tt>";
      };
      network = {
        format-wifi = "  {essid}";
        format-ethernet = "󰈀  wired";
        format-disconnected = "󰖪  offline";
        tooltip-format = "{ifname} {ipaddr}";
      };
      wireplumber = {
        format = "  {volume}%";
        format-muted = "  muted";
        on-click = "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle";
      };
      battery = {
        states = {
          warning = 25;
          critical = 12;
        };
        format = "{icon}  {capacity}%";
        format-charging = "  {capacity}%";
        format-icons = [
          ""
          ""
          ""
          ""
          ""
        ];
      };
      tray = {
        spacing = 8;
      };
    };

    style = ''
      @import url("file://${watchDir}/waybar.css");

      * {
        font-family: "DM Mono", "Symbols Nerd Font";
        font-size: 13px;
        border: none;
        border-radius: 0;
        min-height: 0;
      }
      window#waybar {
        background: alpha(@bg, 0.94);
        color: @fg;
        border-bottom: 1px solid alpha(@fg, 0.14);
      }
      #custom-watch {
        font-family: "Cormorant Garamond", serif;
        font-size: 15px;
        font-weight: 600;
        letter-spacing: 2px;
        color: @accent;
        padding: 0 16px 0 18px;
      }
      #workspaces button {
        color: @muted;
        padding: 0 8px;
        background: transparent;
      }
      #workspaces button.active,
      #workspaces button.focused {
        color: @fg;
        box-shadow: inset 0 -2px @accent;
      }
      #clock {
        font-family: "Literata", serif;
      }
      #custom-station,
      #network,
      #wireplumber,
      #battery,
      #tray {
        padding: 0 10px;
      }
      #custom-station.held,
      #custom-station.rolledback,
      #battery.warning,
      #battery.critical {
        color: @warn;
      }
      #custom-station.frozen {
        color: @accent;
      }
      tooltip {
        background: @bg;
        color: @fg;
        border: 1px solid alpha(@fg, 0.2);
        border-radius: 8px;
      }
    '';
  };
}
