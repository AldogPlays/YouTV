{
  description = "Local YouTV development tools";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/26f4107e47e3ad0ffd0db220469ba83b6f6d96e8";

  outputs = { nixpkgs, ... }: {
    devShells = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (system:
      let pkgs = nixpkgs.legacyPackages.${system};
      in {
        default = pkgs.mkShellNoCC {
          UI_TLS_MODULES = "${pkgs.glib-networking}/lib/gio/modules";
          UI_GST = pkgs.lib.makeSearchPath "lib/gstreamer-1.0" [ pkgs.gst_all_1.gstreamer pkgs.gst_all_1.gst-plugins-base ];
          UI_FONTS = pkgs.makeFontsConf { fontDirectories = [ pkgs.liberation_ttf pkgs.dejavu_fonts ]; };
          packages = with pkgs; [
            git
            gnumake
            (python313.withPackages (p: [ p.pygobject3 ]))
            gobject-introspection
            webkitgtk_4_1
            gtk3
            glib-networking
            xvfb-run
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
