# Javi's apps. Deck: Bosun may propose additions here.
# Chosen from what the laptop's Windows side showed in use (VS Code, Python
# and Jupyter, .NET, Java), plus everyday desktop basics. Canvas, Office and
# OneDrive work in the browser.
{ pkgs, ... }:
{
  programs.firefox.enable = true;

  programs.vscode = {
    enable = true;
    package = pkgs.vscode;
  };

  home.packages = with pkgs; [
    # browsing and school
    google-chrome
    libreoffice
    papers # PDFs
    obsidian

    # code
    (python3.withPackages (
      ps: with ps; [
        ipython
        jupyterlab
        numpy
        pandas
        scikit-learn
        matplotlib
        seaborn
      ]
    ))
    dotnet-sdk_8
    jdk21
    git

    # talking
    discord

    # local AI: a chat app for the laptop's own Ollama (keel/local-ai.nix),
    # for when the internet's out
    alpaca

    # desktop basics
    nautilus
    imv # images
    mpv # video
    xwayland-satellite # older X11 apps
    wl-clipboard
    playerctl
    brightnessctl
    networkmanagerapplet
    libnotify
    awww # wallpapers
  ];

  programs.git = {
    enable = true;
    settings.init.defaultBranch = "main";
  };

  xdg.mimeApps = {
    enable = true;
    defaultApplications = {
      "text/html" = "firefox.desktop";
      "x-scheme-handler/http" = "firefox.desktop";
      "x-scheme-handler/https" = "firefox.desktop";
      "application/pdf" = "org.gnome.Papers.desktop";
      "inode/directory" = "org.gnome.Nautilus.desktop";
      "image/png" = "imv.desktop";
      "image/jpeg" = "imv.desktop";
    };
  };
}
