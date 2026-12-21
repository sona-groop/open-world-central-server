# Primary owners: Carol Weeks and Joshua Hildebrand
"""Open World Server: host other apps and games besides Open World (2.31.0).

Two kinds of things can be hosted:

* Web apps: a folder with an index.html (the web version of an app, like
  ~/Projects/sona-cafe/www). The server shows it at /apps/NAME/. Every page
  gets a small script that keeps each app's saved progress (localStorage)
  apart from the other apps', because they all share one web address.
* Programs with their own server, like Always Talking With Sona. They keep
  running on this computer only; the Open World server passes other
  computers through to them on a port of their own.

No GTK here.

Copyright (C) 2026 Carol and Josh (jhdrummer3). Licensed under the GNU AGPL
version 3 or later.
"""
import glob
import html
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request

APP_FOLDERS = ("www", "web", "mobile/www")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("audio/ogg", ".ogg")
mimetypes.add_type("audio/ogg", ".opus")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/wasm", ".wasm")

# Run first on every hosted page: each app's localStorage keys get the app's name in front,
# so two apps that both save "settings" do not overwrite each other.
STORAGE_JS = """(function () {
  var P = %s, S = window.Storage && Storage.prototype;
  if (!S || S.__owHub) return;
  var get = S.getItem, set = S.setItem, del = S.removeItem, key = S.key;
  var lenD = Object.getOwnPropertyDescriptor(S, 'length'), len = lenD && lenD.get;
  function mine(s) { var out = [], n = len ? len.call(s) : 0; for (var i = 0; i < n; i++) { var k = key.call(s, i); if (k && k.indexOf(P) === 0) out.push(k); } return out; }
  S.getItem = function (k) { return get.call(this, P + k); };
  S.setItem = function (k, v) { return set.call(this, P + k, v); };
  S.removeItem = function (k) { return del.call(this, P + k); };
  S.clear = function () { var s = this; mine(s).forEach(function (k) { del.call(s, k); }); };
  S.key = function (i) { var k = mine(this)[i]; return k === undefined ? null : k.slice(P.length); };
  if (len) Object.defineProperty(S, 'length', { configurable: true, get: function () { return mine(this).length; } });
  S.__owHub = true;
})();
"""


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:40] or "app"


def title_of(folder):
    """The app's name, from the <title> of its index.html."""
    try:
        with open(os.path.join(folder, "index.html"), errors="ignore") as f:
            head = f.read(20000)
    except OSError:
        return os.path.basename(os.path.dirname(folder.rstrip("/"))) or "App"
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    name = " ".join(re.sub(r"<[^>]+>", "", m.group(1)).split()) if m else ""
    name = html.unescape(name)[:60]
    return name or os.path.basename(os.path.dirname(folder.rstrip("/"))).replace("-", " ").title()


def find_apps(roots):
    """Web apps in the given folders: every PROJECT/www, PROJECT/web or PROJECT/mobile/www
    with an index.html, and the root itself if it has one. Returns [{folder, name}]."""
    found = []
    for root in roots:
        root = os.path.expanduser(root)
        cands = [root] + [p for sub in APP_FOLDERS for p in sorted(glob.glob(os.path.join(root, "*", sub)))]
        cands += [os.path.join(root, sub) for sub in APP_FOLDERS]
        for c in cands:
            if os.path.isfile(os.path.join(c, "index.html")):
                real = os.path.realpath(c)
                if any(real.endswith(os.sep + p["web_folder"]) for p in PROGRAMS if p.get("web_folder")):
                    continue        # its web page needs its own server: it is shared as a program
                if real not in (f["folder"] for f in found):
                    found.append({"folder": real, "name": title_of(real)})
    return sorted(found, key=lambda a: a["name"].lower())


class Apps:
    """The web apps a server hosts: {id: {"name", "folder"}}. Thread safe."""

    def __init__(self):
        self.lock = threading.Lock()
        self.items = {}

    def set(self, apps):
        """apps: [{"folder", "name"}]. Gives every app a short, steady id from its name."""
        new = {}
        for a in apps:
            folder = os.path.realpath(os.path.expanduser(a["folder"]))
            if not os.path.isfile(os.path.join(folder, "index.html")):
                continue
            base = slug(a.get("id") or a.get("name") or title_of(folder))
            i, n = base, 2
            while i in new or i in ("api", "hub"):
                i, n = f"{base}-{n}", n + 1
            new[i] = {"name": a.get("name") or title_of(folder), "folder": folder}
        with self.lock:
            self.items = new

    def list(self):
        with self.lock:
            return [dict(v, id=k) for k, v in sorted(self.items.items(), key=lambda kv: kv[1]["name"].lower())]

    def resolve(self, app_id, rel):
        """(app, real file path), or (app, None) if there is no such file inside the app."""
        with self.lock:
            app = self.items.get(app_id)
        if not app:
            return None, None
        rel = urllib.request.url2pathname(rel.split("?", 1)[0].split("#", 1)[0]).lstrip("/")
        path = os.path.realpath(os.path.join(app["folder"], rel))
        if path != app["folder"] and not path.startswith(app["folder"] + os.sep):
            return app, None                     # ../ tricks, or a link to outside the app
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        return app, (path if os.path.isfile(path) else None)


def content_type(path):
    t = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if t.startswith("text/") or t in ("application/json", "application/manifest+json", "image/svg+xml"):
        t += "; charset=utf-8"
    return t


def with_storage_script(html_bytes):
    """Put the storage script first in the page's <head>."""
    tag = b'<script src="__hub_storage.js"></script>'
    m = re.search(rb"<head[^>]*>", html_bytes, re.I)
    if m:
        return html_bytes[:m.end()] + tag + html_bytes[m.end():]
    return tag + html_bytes


# ---------------------------------------------------------------------------
# Programs with their own server
# ---------------------------------------------------------------------------
def answers(port, path="/", timeout=1.5):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout).read(1)
        return True
    except OSError:
        return False


def find_program(command, also=()):
    exe = shutil.which(command)
    if exe:
        return exe
    for p in also:
        p = os.path.expanduser(p)
        if os.access(p, os.X_OK):
            return p
    return None


# The programs Open World knows how to share. local = where it runs on this computer,
# share = the port other computers use.
PROGRAMS = [
    {"id": "talking", "name": "Always Talking With Sona", "local": 8470, "share": 8471, "check": "/api/info",
     "command": "sona-social-server", "also": ["~/Projects/sona-social/result/bin/sona-social-server"],
     "args": ["--quiet"], "web_folder": "sona-social/web",
     "about": "The social network and messages. Everyone shares one Always Talking With Sona on this computer."},
]


def start_program(prog):
    """Start a program's own server if it is not running. It keeps running after Open World
    closes, the same way the program starts it itself. Returns (ok, message)."""
    if answers(prog["local"], prog.get("check", "/")):
        return True, f"{prog['name']} is already running."
    exe = find_program(prog["command"], prog.get("also", ()))
    if not exe:
        return False, f"{prog['name']} is not installed on this computer."
    try:
        subprocess.Popen(["setsid", "-f", exe] + prog.get("args", []),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    except OSError as e:
        return False, f"{prog['name']} could not start. ({e})"
    for _ in range(40):
        time.sleep(0.15)
        if answers(prog["local"], prog.get("check", "/")):
            return True, f"Started {prog['name']}."
    return False, f"{prog['name']} did not start."


class Forwarder:
    """Passes connections on one port straight through to a program on this computer."""

    def __init__(self, listen_port, target_port, host="0.0.0.0"):
        self.target = target_port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, int(listen_port)))
        self.sock.listen(64)
        self.port = self.sock.getsockname()[1]
        self.running = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.running:
            try:
                client, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._pair, args=(client,), daemon=True).start()

    def _pair(self, client):
        try:
            upstream = socket.create_connection(("127.0.0.1", self.target), timeout=5)
        except OSError:
            client.close()
            return
        upstream.settimeout(None)

        def pipe(a, b):
            try:
                while True:
                    data = a.recv(65536)
                    if not data:
                        break
                    b.sendall(data)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        t = threading.Thread(target=pipe, args=(upstream, client), daemon=True)
        t.start()
        pipe(client, upstream)
        t.join(5)
        client.close()
        upstream.close()

    def stop(self):
        self.running = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
