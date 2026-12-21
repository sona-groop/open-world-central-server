# Open World Central Server

Host the central server that [Open World](https://github.com/sona-groop/open-world) players connect to. Made for blind and sighted people: every control works from the keyboard and has a name for screen readers, and news is spoken.

In Open World, each player chooses how to play with others on the Server tab (Ctrl+H):

- Play on my own
- Host a server on my computer (built into the game)
- **Connect to the central Open World server** (this program runs it)
- Join a friend's server

Whoever has this program can host the central server. Everyone else just connects to it.

## Using it

1. Open **Open World Central Server**.
2. Type a **Server name** if you like. The **Port number** is usually 8475.
3. Press **Start the server**. It says the address players type.
4. Give that address to the players. In Open World, on the Server tab, they choose "Connect to the central Open World server" and type it in **Central server address**.

The server keeps running when you close the window. **Stop the server** stops it. **Start the central server when I log in** starts it by itself each time you log in.

- **Say the address**, **Copy the address** and **Open the web page** help you share it.
- **Players**: everyone who joined, online players first. **Remove the selected player** takes someone off the server, with their texts and friend requests (they can join again). **Who is online?** says who is online. F5 says how the server is doing.
- **Apps and games to host**: every app on this computer with a web version (a `www`, `web` or `mobile/www` folder with an `index.html` in `~/Projects`). Checked apps are on the server's web page, and anyone who opens the server's address in a web browser can use them. Each app keeps its own saved progress. **Add a folder** hosts any other web app.
- **Speak messages aloud** says when the server starts or stops and when players come online.

The server's web page shows who is online, how to join and the hosted apps. It is made for screen readers: headings, a skip link, large text, light and dark colors, and lists that update by themselves without moving your place.

## Players on the internet

Players on the same network join with this computer's address. To reach players anywhere, run the server on a computer the internet can reach, or let your router pass the port to this computer. The computer's firewall must let the port in.

On a NixOS server, with HTTPS through nginx:

```nix
imports = [ /path/to/open-world-central-server/nixos-module.nix ];
services.open-world-central-server = {
  enable = true;
  name = "Open World Central";
  listen = "127.0.0.1";
  behindProxy = true;
  address = "https://openworld.example.com";
};
services.nginx.virtualHosts."openworld.example.com" = {
  enableACME = true; forceSSL = true;
  locations."/".proxyPass = "http://127.0.0.1:8475";
  locations."/".extraConfig = "proxy_set_header X-Forwarded-For $remote_addr;";
};
```

Without nginx, set `openFirewall = true;` and players use `http://SERVER:8475`.

Without a window: `open-world-central-server --serve` runs the server with the settings in `~/.config/open-world-central/config.json` (or the file named by `OPEN_WORLD_CENTRAL_CONFIG`).

## Privacy

Players' games, money and things stay on their own computers. The server keeps each player's name, city, vehicle, what they are doing, their texts and friend requests, in `~/.local/share/open-world-central/data/server.json` (only you can read it). Each name is protected by a private key on the player's computer, so nobody else can use it. Removing players works only from this computer, with a key only this program knows.

## Building and tests

    nix-build                 # builds and runs the tests
    python3 -m unittest discover -s tests
    tests/gui_check.sh        # the window, on a hidden screen

`ow_server.py` and `ow_apps.py` come from Open World 2.32.0 and speak the same language as the game.

## License

Open World Central Server is free software under the GNU Affero General Public License, version 3 or later. See [LICENSE](LICENSE).

Copyright (C) 2026 Carol and Josh (jhdrummer3).
