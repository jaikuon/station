# The shelf: finished apps Bosun builds, served to Javi's devices over the
# tailnet only, at http://station:8080. Keel.
#
# Bosun puts apps in /var/lib/station/shelf (its own locker, like paint: no
# pull request, live at once). A separate web server with no rights of its
# own only reads it. Pages can run their own scripts but can't load or send
# anything to other sites, so an app on Javi's phone can't phone home.
{ ... }:
let
  shelf = "/var/lib/station/shelf";
  port = 8080;
in
{
  systemd.tmpfiles.rules = [ "d ${shelf} 0755 jarvis jarvis -" ];

  services.static-web-server = {
    enable = true;
    listen = "[::]:${toString port}";
    root = shelf;
    configuration = {
      general = {
        directory-listing = true; # a plain menu until Bosun writes its own index.html
        cache-control-headers = false; # Bosun updates apps often
        compression = true;
      };
      advanced.headers = [
        {
          source = "**";
          headers = {
            Content-Security-Policy = "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:; connect-src 'self'; form-action 'none'; base-uri 'self'; frame-ancestors 'self'";
            X-Content-Type-Options = "nosniff";
            Referrer-Policy = "no-referrer";
            Cache-Control = "no-cache";
          };
        }
      ];
    };
  };

  # Reachable from the tailnet only (Javi's phone and PC), never from the
  # Wi-Fi the laptop happens to be on.
  networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ port ];
}
