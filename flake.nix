# SPDX-License-Identifier: GPL-3.0-or-later
{
  description = "OS Tracker: download operating system images from their official sources and archive old versions";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      # `nix build` / `nix run . -- --help`
      packages = forAll (pkgs: rec {
        ostracker = pkgs.callPackage ./packaging/nix/package.nix { };
        default = ostracker;
      });

      overlays.default = final: prev: {
        ostracker = final.callPackage ./packaging/nix/package.nix { };
      };

      # `nix develop`: a shell for running ostracker.py and the tests from source
      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = [
            pkgs.python3
            pkgs.sequoia-sqv
            pkgs.gnupg
            pkgs.signify
            pkgs.openssl
            pkgs.actionlint
          ];
        };
      });
    };
}
