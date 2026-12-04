# Network. Keel.
#
# No open ports to the outside world. Remote access is Tailscale SSH only,
# and the tailnet policy (docs/tailscale-policy.hujson) lets only Javi's
# phone in.
{ pkgs, ... }:
{
  networking.networkmanager = {
    enable = true;
    dns = "systemd-resolved";
    wifi.powersave = true;
    # Cisco-compatible VPN client (for a university VPN, if needed)
    plugins = [ pkgs.networkmanager-openconnect ];
  };
  services.resolved.enable = true;

  networking.firewall = {
    enable = true;
    interfaces.tailscale0.allowedTCPPorts = [ 22 ]; # Tailscale SSH, tailnet only
  };

  services.tailscale = {
    enable = true;
    openFirewall = true; # lets Tailscale make direct connections
    extraSetFlags = [ "--ssh" ];
  };

  # No regular SSH server. Tailscale SSH replaces it.
  services.openssh.enable = false;

  hardware.bluetooth = {
    enable = true;
    powerOnBoot = false;
  };
}
