# The system half of the desktop. Keel. The look itself lives in the deck.
#
# Compositor: niri (scrollable tiling). Chosen over Hyprland because Hyprland
# 0.57 replaced its config language with Lua in 2026; niri's config is stable,
# checked by `niri validate` in CI, live-reloads included files (which is how
# the watches change colour), and still gives rounded corners, coloured
# shadows (the evening "lamplight" glow), blur and animation.
{ pkgs, ... }:
{
  programs.niri.enable = true;

  services.greetd = {
    enable = true;
    settings.default_session = {
      command = "${pkgs.tuigreet}/bin/tuigreet --time --remember --asterisks --greeting 'The station' --cmd niri-session";
      user = "greeter";
    };
  };
  # Keep boot messages from scribbling over the login screen.
  systemd.services.greetd.serviceConfig = {
    Type = "idle";
    StandardError = "journal";
    TTYReset = true;
    TTYVHangup = true;
    TTYVTDisallocate = true;
  };

  security.pam.services.swaylock = { }; # the lock screen needs this
  security.rtkit.enable = true;
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;
  };

  services.udisks2.enable = true; # flash drives
  services.gvfs.enable = true; # trash, phones, network shares in the file manager
  programs.dconf.enable = true;

  fonts = {
    packages = with pkgs; [
      cormorant # display: Cormorant Garamond
      literata # reading text
      dm-mono # terminal and labels
      noto-fonts
      noto-fonts-cjk-sans # kaomoji need these
      noto-fonts-color-emoji
      nerd-fonts.symbols-only # bar icons
    ];
    fontconfig.defaultFonts = {
      serif = [ "Literata" ];
      sansSerif = [ "Noto Sans" ];
      monospace = [ "DM Mono" ];
      emoji = [ "Noto Color Emoji" ];
    };
  };

  # Chrome, VS Code, Obsidian and Discord run as native Wayland apps.
  environment.sessionVariables.NIXOS_OZONE_WL = "1";
}
