# The station's host file. Keel: Jarvis can't propose changes here.
{ self, ... }:
{
  imports = [
    ../../keel
    ./hardware.nix
    ./esp.nix
  ];

  networking.hostName = "station";

  # Every generation remembers which commit of the repo it was built from.
  system.configurationRevision = self.rev or self.dirtyRev or null;

  # Never change this after install, even when upgrading NixOS.
  system.stateVersion = "26.11";

  home-manager = {
    useGlobalPkgs = true; # the deck can't swap out nixpkgs
    useUserPackages = true;
    backupFileExtension = "before-station";
    users.javi = import ../../deck/home.nix;
  };
}
