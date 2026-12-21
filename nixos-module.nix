# Run Open World Central Server on a NixOS computer that the internet can reach.
#
#   imports = [ /path/to/open-world-central-server/nixos-module.nix ];
#   services.open-world-central-server = {
#     enable = true;
#     name = "Open World Central";
#     address = "https://openworld.example.com";
#     openFirewall = true;          # or put it behind nginx with HTTPS (see README.md)
#   };
#
# Open World Central Server
# Copyright (C) 2026 Carol and Josh (jhdrummer3). AGPL-3.0-or-later.
{ config, lib, pkgs, ... }:
let
  cfg = config.services.open-world-central-server;
  settings = pkgs.writeText "open-world-central.json" (builtins.toJSON {
    inherit (cfg) name port;
    address = if cfg.address == null then "" else cfg.address;
    behind_proxy = cfg.behindProxy;
    apps = { };
    app_folders = map toString cfg.appFolders;
    speak = false;
  });
in {
  options.services.open-world-central-server = {
    enable = lib.mkEnableOption "Open World Central Server";
    package = lib.mkOption {
      type = lib.types.package;
      default = import ./default.nix { inherit pkgs; };
      description = "The Open World Central Server package.";
    };
    port = lib.mkOption { type = lib.types.port; default = 8475; description = "Port players connect to."; };
    listen = lib.mkOption { type = lib.types.str; default = "0.0.0.0";
      description = "Address to listen on. Use 127.0.0.1 behind nginx."; };
    name = lib.mkOption { type = lib.types.str; default = "Open World Central"; description = "The server's name."; };
    address = lib.mkOption { type = lib.types.nullOr lib.types.str; default = null;
      description = "The address players type, shown on the web page."; };
    appFolders = lib.mkOption { type = lib.types.listOf lib.types.path; default = [ ];
      description = "Folders with web apps (an index.html, or app folders inside) to host too."; };
    behindProxy = lib.mkOption { type = lib.types.bool; default = false;
      description = "nginx or another web server on this computer passes players on."; };
    openFirewall = lib.mkOption { type = lib.types.bool; default = false; description = "Open the port."; };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.open-world-central-server = {
      description = "Open World Central Server";
      wantedBy = [ "multi-user.target" ];
      after = [ "network.target" ];
      environment = {
        OPEN_WORLD_CENTRAL_CONFIG = "${settings}";
        OPEN_WORLD_CENTRAL_LISTEN = cfg.listen;
        XDG_DATA_HOME = "/var/lib/open-world-central-server";
        HOME = "/var/lib/open-world-central-server";
      };
      serviceConfig = {
        ExecStart = "${cfg.package}/bin/open-world-central-server --serve";
        DynamicUser = true;
        StateDirectory = "open-world-central-server";
        Restart = "on-failure";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
      };
    };
    networking.firewall.allowedTCPPorts = lib.mkIf cfg.openFirewall [ cfg.port ];
  };
}
