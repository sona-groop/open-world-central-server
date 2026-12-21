# Open World Central Server: tools for running the tests.
{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = [ (pkgs.python3.withPackages (p: [ p.pygobject3 ])) pkgs.gtk3 pkgs.gobject-introspection
               pkgs.xvfb-run pkgs.dbus ];
}
