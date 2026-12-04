# Laptop hardware and power. Keel.
{ pkgs, ... }:
{
  hardware.enableRedistributableFirmware = true; # Wi-Fi, Bluetooth, audio (SOF) firmware
  hardware.graphics = {
    enable = true;
    extraPackages = [ pkgs.intel-media-driver ]; # video decoding on Intel UHD
  };

  services.thermald.enable = true;
  services.power-profiles-daemon.enable = true;
  services.upower.enable = true;
  services.fwupd.enable = true; # tells you about firmware updates; never installs them by itself

  # Lid: on battery, sleep. Plugged in, keep running so Jarvis can keep watch
  # with the lid closed.
  services.logind.settings.Login = {
    HandleLidSwitch = "suspend";
    HandleLidSwitchExternalPower = "ignore";
    HandleLidSwitchDocked = "ignore";
  };

  # The battery is at about 69% of its design capacity. Charging is capped in
  # the BIOS (install checklist), which protects it under Windows too.
}
