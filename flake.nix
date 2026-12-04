{
  description = "The station: Javi's laptop, kept by Jarvis. Three Watches on NixOS.";

  # This whole file is keel: Jarvis can't propose changes to it.
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    home-manager = {
      url = "github:nix-community/home-manager/release-26.11";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      home-manager,
      ...
    }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfree = true;
      };
    in
    {
      nixosConfigurations.station = nixpkgs.lib.nixosSystem {
        specialArgs = { inherit self; };
        modules = [
          { nixpkgs.hostPlatform = system; }
          home-manager.nixosModules.home-manager
          ./hosts/station
        ];
      };

      packages.${system} = {
        station-tools = pkgs.callPackage ./tools { };
        wallpapers = pkgs.callPackage ./deck/art { };
        default = self.packages.${system}.station-tools;
      };

      # `nix flake check` runs these. CI runs them on every push.
      checks.${system} = import ./tests {
        inherit pkgs self;
      };
    };
}
