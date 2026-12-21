# Open World Central Server
# Copyright (C) 2026 Carol and Josh (jhdrummer3). AGPL-3.0-or-later.
{ pkgs ? import <nixpkgs> {} }:
let py = pkgs.python3.withPackages (p: [ p.pygobject3 ]);
in pkgs.stdenv.mkDerivation {
  pname = "open-world-central-server";
  version = "1.0.0";
  src = pkgs.lib.cleanSource ./.;
  nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection ];
  buildInputs = [ pkgs.gtk3 py ];
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    HOME=$TMPDIR ${py}/bin/python3 -m unittest discover -s tests -p 'test_*.py'
  '';
  installPhase = ''
    lib=$out/lib/open-world-central-server
    install -Dm755 central_server.py $lib/central_server.py
    install -Dm644 ow_server.py $lib/ow_server.py
    install -Dm644 ow_apps.py $lib/ow_apps.py
    substituteInPlace $lib/central_server.py \
      --replace-fail "#!/usr/bin/env python3" "#!${py}/bin/python3" \
      --replace-fail '"@BIN@"' "\"$out/bin/open-world-central-server\""
    mkdir -p $out/bin
    ln -s $lib/central_server.py $out/bin/open-world-central-server
    install -Dm644 data/open-world-central-server.desktop $out/share/applications/open-world-central-server.desktop
  '';
  dontWrapGApps = true;
  postFixup = ''
    rm $out/bin/open-world-central-server
    makeWrapper $out/lib/open-world-central-server/central_server.py $out/bin/open-world-central-server \
      "''${gappsWrapperArgs[@]}" --suffix PATH : ${pkgs.lib.makeBinPath [ pkgs.speechd pkgs.xdg-utils ]}
  '';
  meta = {
    description = "Host the central server that Open World players connect to";
    license = pkgs.lib.licenses.agpl3Plus;
    mainProgram = "open-world-central-server";
  };
}
