{
  description = "Local YouTV development tools";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/26f4107e47e3ad0ffd0db220469ba83b6f6d96e8";

  outputs = { nixpkgs, ... }: {
    devShells = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (system:
      let pkgs = nixpkgs.legacyPackages.${system};
      in {
        default = pkgs.mkShellNoCC {
          packages = with pkgs; [
            git
            gnumake
            python313
            python311
            openssl
            ruff
            nodejs_22
            docker-compose
            ffmpeg
          ];
        };
      });
  };
}
