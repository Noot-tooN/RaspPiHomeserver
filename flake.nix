{
  description = "Raspberry Pi 4 Spotify Connect and YouTube receiver";

  inputs = {
    # Follow the Pi project's exact package set to preserve its kernel cache hits.
    nixos-raspberrypi.url = "github:nvmd/nixos-raspberrypi/main";
    nixpkgs.follows = "nixos-raspberrypi/nixpkgs";
    # Match HomeServer: newer Tailscale fixes without changing the Pi kernel pin.
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";
    comin = {
      url = "github:nlewo/comin";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  nixConfig = {
    extra-substituters = [
      "https://nixos-raspberrypi.cachix.org"
      "https://github.com/Noot-tooN/RaspPiHomeserver/releases/download/nix-cache"
    ];
    extra-trusted-public-keys = [
      "rasppi-control-panel-1:t1ZQNd3ciDcQ6o9BKCiLX7c/SaIG0Bv+Kab3LHL5+vA="
      "nixos-raspberrypi.cachix.org-1:4iMO9LXa8BqhU+Rpg6LQKiGa2lsNh/j2oiYLNOQ5sPI="
    ];
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-unstable,
      nixos-raspberrypi,
      comin,
      ...
    }:
    let
      system = "aarch64-linux";
      pkgsUnstable = import nixpkgs-unstable { inherit system; };
      # Spotify Connect needs the Zeroconf clientID fix in 0.10.8 (#458).
      # Resume using the upstream cache as soon as nixpkgs catches up.
      needsSpotifyFix = pkgsUnstable.lib.versionOlder pkgsUnstable.go-librespot.version "0.10.8";
      spotifyPackage =
        if needsSpotifyFix then
          pkgsUnstable.go-librespot.overrideAttrs (final: _: {
            version = "0.10.8";
            src = pkgsUnstable.fetchFromGitHub {
              owner = "devgianlu";
              repo = "go-librespot";
              tag = "v${final.version}";
              hash = "sha256-jPoCg93PvlWGI16YE4Th27izpseAVs84oxRFTg44eDE=";
            };
          })
        else
          pkgsUnstable.go-librespot;
      host = nixos-raspberrypi.lib.nixosSystem {
        specialArgs = { inherit pkgsUnstable spotifyPackage; };
        modules = [
          nixos-raspberrypi.nixosModules.raspberry-pi-4.base
          nixos-raspberrypi.nixosModules.sd-image
          comin.nixosModules.comin
          ./hosts/rasppi
        ];
      };
      pkgs = host.pkgs;
    in
    {
      nixosConfigurations.rasppi = host;
      packages.${system} = {
        default = host.config.system.build.sdImage;
        sd-image = host.config.system.build.sdImage;
        system = host.config.system.build.toplevel;
        control-panel = pkgs.callPackage ./apps/control-panel/package.nix { };
        go-librespot = spotifyPackage;
      };
      formatter.${system} = pkgs.nixfmt-tree;
      checks.${system} = {
        spotify-command = pkgs.runCommand "spotify-command-check" { nativeBuildInputs = [ pkgs.python3 ]; } ''
          python - <<'PYTHON'
          import re, shlex, subprocess
          command = shlex.split(${builtins.toJSON host.config.systemd.user.services.spotify.serviceConfig.ExecStart})
          help_text = subprocess.check_output([command[0], "--help"], text=True, stderr=subprocess.STDOUT)
          flags = re.findall(r"(?<!-)--[a-z_]+", help_text)
          assert command[1] in flags, "Configured Spotify option is not a supported long flag"
          PYTHON
          touch $out
        '';

        dashboard = pkgs.runCommand "dashboard-config-check" { nativeBuildInputs = [ pkgs.caddy ]; } ''
          export HOME=$TMPDIR
          # Keep the actual routes/TLS settings; only move access logs into the sandbox.
          sed "s|/var/log/caddy/|$TMPDIR/caddy-logs/|g" ${host.config.services.caddy.configFile} > Caddyfile
          caddy adapt --config Caddyfile --adapter caddyfile --validate > /dev/null
          touch $out
        '';
        receiver =
          pkgs.runCommand "receiver-tests"
            {
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [ ps.websockets ]))
                pkgs.nodejs
                pkgs.networkmanager
              ];
            }
            ''
              cp -r ${./scripts} scripts
              cp -r ${./tests} tests
              cp -r ${./youtube} youtube
              python -m unittest discover -s tests -v
              node tests/receiver-name.test.cjs
              node --test tests/player-control.test.cjs tests/youtube-queue.test.cjs
              PANEL_WEB_DIR=${./apps/control-panel/web} node --test tests/panel-ui.test.cjs
              touch $out
            '';
        control-panel = self.packages.${system}.control-panel;
      };
      # These are store paths, not builds. The cache check fails before CI starts
      # an expensive compilation if one of these pinned outputs is missing.
      lib.cachePaths = {
        caddy = pkgs.caddy.outPath;
        homer = pkgs.homer.outPath;
        kernel = host.config.boot.kernelPackages.kernel.outPath;
        kernel-modules = host.config.boot.kernelPackages.kernel.modules.outPath;
        firmware = host.config.boot.loader.raspberry-pi.firmwarePackage.outPath;
        brave = pkgs.brave.outPath;
        pipewire = pkgs.pipewire.outPath;
        wireplumber = pkgs.wireplumber.outPath;
        xvfb = pkgs.xvfb.outPath;
        tailscale = host.config.services.tailscale.package.outPath;
      } // (if needsSpotifyFix then {
        go = pkgsUnstable.go.outPath;
      } else {
        go-librespot = spotifyPackage.outPath;
      });
      lib.cacheSpotify = needsSpotifyFix;
    };
}
