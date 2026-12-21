#!/usr/bin/env python3
"""Open World Central Server: host the central server that Open World players connect to.

    open-world-central-server            opens the window
    open-world-central-server --serve    runs the server itself (the window starts it this
                                         way, in the background, so it keeps running when
                                         the window closes; also used to start at log in)

Players choose "Connect to the central Open World server" on the Server tab (Ctrl+H) of
Open World and type this server's address in "Central server address".

Open World Central Server
Copyright (C) 2026 Carol and Josh (jhdrummer3). Licensed under the GNU AGPL version 3
or later.
"""
import argparse
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import ow_apps  # noqa: E402
import ow_server  # noqa: E402

APP_NAME = "Open World Central Server"
APP_VERSION = "1.0.0"
INSTALLED_BIN = "@BIN@"          # the installed command; set by default.nix
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                          "open-world-central")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        "open-world-central")
CONFIG = os.environ.get("OPEN_WORLD_CENTRAL_CONFIG") or os.path.join(CONFIG_DIR, "config.json")
PID_FILE = os.path.join(DATA_DIR, "server.pid")
KEY_FILE = os.path.join(DATA_DIR, "admin.key")
LOG_FILE = os.path.join(DATA_DIR, "server.log")
AUTOSTART = os.path.join(CONFIG_DIR, "..", "autostart", "open-world-central-server.desktop")
APP_ROOTS = ["~/Projects", "~/sona-education"]
DEFAULTS = {"name": "Open World Central", "port": ow_server.DEFAULT_PORT, "address": "",
            "behind_proxy": False, "apps": {}, "app_folders": [], "speak": True}


# ---------------------------------------------------------------------------
# Settings, shared by the window and the server
# ---------------------------------------------------------------------------
def load_config():
    data = dict(DEFAULTS)
    try:
        with open(CONFIG) as f:
            got = json.load(f)
        if isinstance(got, dict):
            data.update(got)
    except (OSError, ValueError):
        pass
    return data


def save_config(data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, CONFIG)


def found_apps(cfg):
    return ow_apps.find_apps(APP_ROOTS + list(cfg.get("app_folders", [])))


def chosen_apps(cfg):
    return [a for a in found_apps(cfg) if cfg.get("apps", {}).get(a["folder"], True)]


def admin_key():
    """The key the window uses to remove players and reload settings (made once, mode 600)."""
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    try:
        with open(KEY_FILE) as f:
            key = f.read().strip()
        if len(key) >= 32:
            return key
    except OSError:
        pass
    key = secrets.token_hex(24)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key)
    return key


# ---------------------------------------------------------------------------
# The server itself (--serve)
# ---------------------------------------------------------------------------
def serve(host=None):
    host = host or os.environ.get("OPEN_WORLD_CENTRAL_LISTEN", "0.0.0.0")
    cfg = load_config()
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    try:
        httpd = ow_server.Server((host, int(cfg["port"])), ow_server.Store(os.path.join(DATA_DIR, "data")),
                                 cfg["name"], True, [cfg["address"]] if cfg.get("address") else None)
    except OSError as e:
        print(f"The central server could not start on port {cfg['port']}: {e.strerror or e}", flush=True)
        return 2
    httpd.central = True
    httpd.behind_proxy = bool(cfg.get("behind_proxy"))
    httpd.admin_key = admin_key()

    def reload():
        new = load_config()
        httpd.name = ow_server.clean(new["name"], 60) or "Open World Central"
        httpd.addresses = [new["address"]] if new.get("address") else None
        httpd.behind_proxy = bool(new.get("behind_proxy"))
        httpd.apps.set(chosen_apps(new))
    httpd.on_reload = reload
    httpd.apps.set(chosen_apps(cfg))
    with open(PID_FILE, "w") as f:
        f.write(f"{os.getpid()} {httpd.server_address[1]}\n")

    def stop(*_):
        threading.Thread(target=httpd.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"{APP_NAME}: \"{httpd.name}\" is running on port {httpd.server_address[1]}.", flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
        try:
            with open(PID_FILE) as f:
                if f.read().split()[0] == str(os.getpid()):
                    os.remove(PID_FILE)
        except (OSError, IndexError):
            pass
        print(f"{APP_NAME}: stopped.", flush=True)
    return 0


def running_pid():
    """The process number of the central server, if it runs (only ever one we started)."""
    try:
        with open(PID_FILE) as f:
            pid = int(f.read().split()[0])
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().split(b"\0")
    except (OSError, ValueError, IndexError):
        return None
    if b"--serve" in cmd and any(b"central" in c for c in cmd):
        return pid
    return None


def own_command():
    """How to run this program again: the installed command if there is one."""
    found = shutil.which("open-world-central-server")
    if found:
        return [found]
    if not INSTALLED_BIN.startswith("@"):
        return [INSTALLED_BIN]
    return [sys.executable, os.path.realpath(__file__)]


_children = []      # the server processes this window started (kept, so Python does not warn)


def start_background():
    """Start the server as its own process, so it keeps running when the window closes."""
    if running_pid():
        return True, "The central server is already running."
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    log = open(LOG_FILE, "a")
    try:
        _children.append(subprocess.Popen(own_command() + ["--serve"], stdout=log, stderr=log,
                                          stdin=subprocess.DEVNULL, start_new_session=True))
    except OSError as e:
        return False, f"The central server could not start. ({e})"
    finally:
        log.close()
    for _ in range(50):
        time.sleep(0.1)
        if running_pid():
            return True, "The central server is running."
    try:
        with open(LOG_FILE) as f:
            last = [line.strip() for line in f if line.strip()][-1:]
    except OSError:
        last = []
    return False, (last[0] if last else "The central server did not start.")


def stop_background():
    pid = running_pid()
    if not pid:
        return False
    os.kill(pid, signal.SIGTERM)          # only our own server, found by its pid file
    for _ in range(50):
        time.sleep(0.1)
        if not running_pid():
            return True
    return False


def call(path, body=None, port=None, timeout=2):
    port = port or load_config()["port"]
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def set_autostart(on):
    path = os.path.normpath(AUTOSTART)
    if not on:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd = " ".join(f'"{c}"' if " " in c else c for c in own_command() + ["--serve"])
    with open(path, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Open World Central Server\n"
                "Comment=Starts the central Open World server when you log in\n"
                f"Exec={cmd}\nTerminal=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n")


def autostart_on():
    return os.path.exists(os.path.normpath(AUTOSTART))


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------
def run_window():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    def name_widget(w, name, desc=None):
        acc = w.get_accessible()
        if acc is not None:
            acc.set_name(name)
            if desc:
                acc.set_description(desc)
        w.set_tooltip_text(desc or name)
        return w

    def speak(text):
        if not load_config().get("speak", True):
            return
        try:
            subprocess.Popen(["spd-say", "-P", "important", text], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            pass

    class Window(Gtk.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title=APP_NAME)
            self.set_default_size(820, 760)
            self.cfg = load_config()
            self.players = []
            self.was_running = None
            css = Gtk.CssProvider()
            css.load_from_data(b"""
                .title { font-size: 24px; font-weight: bold; }
                .heading { font-size: 18px; font-weight: bold; margin-top: 10px; }
                .status { font-size: 17px; padding: 8px; background-color: #fff7d6; color: #222;
                          border: 2px solid #d9b100; border-radius: 6px; }
                label, button, entry, checkbutton { font-size: 16px; }""")
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            sc = Gtk.ScrolledWindow()
            self.add(sc)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=14)
            box.set_focus_vadjustment(sc.get_vadjustment())
            sc.add(box)
            title = Gtk.Label(label=APP_NAME, xalign=0)
            title.get_style_context().add_class("title")
            box.pack_start(title, False, False, 0)
            intro = Gtk.Label(xalign=0, wrap=True, selectable=True, label=(
                "Host the central server for Open World. Players who do not want to host a server "
                "themselves connect to this one: on the Server tab of Open World (Ctrl+H) they choose "
                "\"Connect to the central Open World server\" and type this server's address. "
                "The server keeps running when you close this window."))
            box.pack_start(intro, False, False, 0)
            self.status = Gtk.Label(xalign=0, wrap=True, selectable=True)
            self.status.set_can_focus(True)
            self.status.get_style_context().add_class("status")
            name_widget(self.status, "Central server status")
            try:
                from gi.repository import Atk
                self.status.get_accessible().set_role(Atk.Role.NOTIFICATION)
            except Exception:  # noqa: BLE001
                pass
            box.pack_start(self.status, False, False, 0)
            self.buttons(box, [
                ("_Start the server", "Start the central server", self.start),
                ("S_top the server", "Stop the central server. Players are disconnected", self.stop),
                ("Say the _address", "Hear the address players type", self.say_address),
                ("_Copy the address", "Copy the address, to paste it in an email or a text", self.copy_address),
                ("Open the _web page", "Open the server's web page in your web browser", self.open_page),
            ])

            self.heading(box, "Settings")
            self.name_entry = self.entry(box, "Server _name:", self.cfg["name"], "The name players see")
            row = Gtk.Box(spacing=8)
            lab = Gtk.Label.new_with_mnemonic("_Port number:")
            self.port_spin = Gtk.SpinButton.new_with_range(1024, 65535, 1)
            self.port_spin.set_value(self.cfg["port"])
            lab.set_mnemonic_widget(self.port_spin)
            name_widget(self.port_spin, "Port number", f"Usually {ow_server.DEFAULT_PORT}")
            row.pack_start(lab, False, False, 0)
            row.pack_start(self.port_spin, False, False, 0)
            box.pack_start(row, False, False, 0)
            self.addr_entry = self.entry(
                box, "Address players t_ype (optional):", self.cfg["address"],
                "For a server on the internet, like https://openworld.example.com. Leave empty to use this "
                "computer's network address")
            self.proxy_check = self.check(box, "A web server on this computer passes players on (for _HTTPS)",
                                          self.cfg["behind_proxy"], "Only if nginx or another web server "
                                          "sends players to this server")
            self.autostart_check = self.check(box, "Start the central server when I _log in", autostart_on(),
                                              "The server starts by itself every time you log in")
            self.autostart_check.connect("toggled", self.on_autostart)
            self.speak_check = self.check(box, "Spea_k messages aloud", self.cfg.get("speak", True),
                                          "Say when the server starts or stops and when players come online")
            self.speak_check.connect("toggled", lambda c: self.save_settings())
            self.buttons(box, [("Sa_ve the settings", "Save the settings. A running server uses them at once; "
                                "a new port needs a restart", self.save_and_apply)])

            self.heading(box, "Players")
            self.players_title = Gtk.Label(xalign=0, wrap=True)
            box.pack_start(self.players_title, False, False, 0)
            self.player_list = Gtk.ListBox()
            name_widget(self.player_list, "Players on the central server", "Online players first")
            psc = Gtk.ScrolledWindow()
            psc.set_min_content_height(170)
            psc.add(self.player_list)
            box.pack_start(psc, False, True, 0)
            self.buttons(box, [
                ("_Remove the selected player", "Take the selected player off the server, with their texts "
                 "and friend requests", self.remove_player),
                ("Who is _online?", "Hear who is online", self.say_online),
            ])

            self.heading(box, "Apps and games to host")
            self.apps_info = Gtk.Label(xalign=0, wrap=True, selectable=True)
            box.pack_start(self.apps_info, False, False, 0)
            self.apps_list = Gtk.ListBox()
            self.apps_list.set_selection_mode(Gtk.SelectionMode.NONE)
            name_widget(self.apps_list, "Apps and games to host",
                        "Checked apps are on the server's web page. Press Space to check or uncheck")
            asc = Gtk.ScrolledWindow()
            asc.set_min_content_height(200)
            asc.add(self.apps_list)
            box.pack_start(asc, False, True, 0)
            self.buttons(box, [
                ("Host _all of them", "Check every app and game", lambda: self.apps_all(True)),
                ("Host _none of them", "Uncheck every app and game", lambda: self.apps_all(False)),
                ("Add a _folder", "Host another web app: choose a folder that has an index.html", self.add_folder),
            ])

            self.heading(box, "Good to know")
            box.pack_start(Gtk.Label(xalign=0, wrap=True, selectable=True, label=(
                "Players on the same network join with this computer's address. To reach players anywhere "
                "on the internet, run this program on a computer the internet can reach, or let your router "
                "pass the port to this computer. This computer's firewall must let the port in. "
                "Everything players' games keep stays on their own computers; the server keeps their player "
                "names, cities, vehicles, what they are doing, their texts and friend requests.")), False, False, 0)
            self.fill_apps()
            self.refresh()
            GLib.timeout_add_seconds(3, self.refresh)
            self.connect("key-press-event", self.on_key)

        # ---- small helpers -------------------------------------------------
        def heading(self, box, text):
            lab = Gtk.Label(label=text, xalign=0)
            lab.get_style_context().add_class("heading")
            box.pack_start(lab, False, False, 0)

        def entry(self, box, label, text, desc):
            row = Gtk.Box(spacing=8)
            lab = Gtk.Label.new_with_mnemonic(label)
            e = Gtk.Entry(hexpand=True)
            e.set_text(text or "")
            lab.set_mnemonic_widget(e)
            name_widget(e, label.replace("_", "").rstrip(":"), desc)
            row.pack_start(lab, False, False, 0)
            row.pack_start(e, True, True, 0)
            box.pack_start(row, False, False, 0)
            return e

        def check(self, box, label, on, desc):
            c = Gtk.CheckButton.new_with_mnemonic(label)
            c.set_active(bool(on))
            name_widget(c, label.replace("_", ""), desc)
            box.pack_start(c, False, False, 0)
            return c

        def buttons(self, box, items):
            row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, column_spacing=8)
            for label, desc, cb in items:
                b = Gtk.Button.new_with_mnemonic(label)
                name_widget(b, label.replace("_", ""), desc)
                b.connect("clicked", lambda _b, f=cb: f())
                row.add(b)
            box.pack_start(row, False, False, 0)

        def say(self, text):
            self.status.set_text(text)
            acc = self.status.get_accessible()
            if acc is not None:
                acc.set_description(text)
            speak(text)

        def on_key(self, _w, ev):
            if ev.keyval == Gdk.KEY_F5:
                self.refresh()
                self.say_status()
                return True
            return False

        # ---- server --------------------------------------------------------
        def addresses(self):
            port = int(self.cfg["port"])
            if self.cfg.get("address"):
                return [self.cfg["address"]]
            return ow_server.lan_addresses(port)

        def save_settings(self):
            self.cfg.update(name=" ".join(self.name_entry.get_text().split()) or "Open World Central",
                            port=int(self.port_spin.get_value()), address=self.addr_entry.get_text().strip(),
                            behind_proxy=self.proxy_check.get_active(), speak=self.speak_check.get_active())
            save_config(self.cfg)

        def reload_server(self):
            if not running_pid():
                return False
            try:
                call("/api/admin/reload", {"admin_key": admin_key()}, port=self.running_port())
                return True
            except (OSError, ValueError):
                return False

        def running_port(self):
            try:
                with open(PID_FILE) as f:
                    return int(f.read().split()[1])
            except (OSError, ValueError, IndexError):
                return int(self.cfg["port"])

        def save_and_apply(self):
            old_port = self.running_port() if running_pid() else None
            self.save_settings()
            if old_port and old_port != self.cfg["port"]:
                stop_background()
                ok, msg = start_background()
                self.say(("Settings saved. The server moved to port " + str(self.cfg["port"]) + ".") if ok else msg)
            else:
                self.reload_server()
                self.say("Settings saved.")
            self.refresh()

        def start(self):
            self.save_settings()
            ok, msg = start_background()
            self.refresh()
            self.say(msg + (" Players connect with " + " or ".join(
                ow_apps_spoken(a) for a in self.addresses()) + "." if ok else ""))

        def stop(self):
            if not running_pid():
                return self.say("The central server is not running.")
            ok = stop_background()
            self.refresh()
            self.say("The central server is stopped." if ok else "The central server did not stop.")

        def say_address(self):
            self.say("Players connect with " + " or ".join(ow_apps_spoken(a) for a in self.addresses()) +
                     ". In Open World, on the Server tab, they choose Connect to the central Open World "
                     "server and type it in Central server address.")

        def copy_address(self):
            addr = self.addresses()[0]
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(addr, -1)
            self.say(f"Copied {addr}. You can paste it with Ctrl+V.")

        def open_page(self):
            if not running_pid():
                return self.say("Start the server first.")
            url = f"http://127.0.0.1:{self.running_port()}/"
            try:
                Gtk.show_uri_on_window(self, url, Gdk.CURRENT_TIME)
                self.say("Opening the server's web page in your web browser.")
            except GLib.Error as e:
                self.say(f"The web browser could not open. The page is at {url}. ({e.message})")

        def on_autostart(self, chk):
            set_autostart(chk.get_active())
            self.say("The central server starts when you log in." if chk.get_active()
                     else "The central server no longer starts when you log in.")

        # ---- status and players ---------------------------------------------
        def refresh(self):
            pid = running_pid()
            port = self.running_port()
            if pid:
                def work():
                    try:
                        players = call("/api/players", port=port)["players"]
                    except (OSError, ValueError, KeyError):
                        players = None
                    GLib.idle_add(self.show_players, players)
                threading.Thread(target=work, daemon=True).start()
            else:
                self.show_players(None)
            running = bool(pid)
            if self.was_running is not None and running != self.was_running and not running:
                self.say("The central server stopped.")
            self.was_running = running
            self.status_text()
            return True

        def status_text(self):
            if running_pid():
                n = sum(1 for p in self.players if p.get("online"))
                text = (f"The central server \"{self.cfg['name']}\" is running. Players connect with "
                        + " or ".join(self.addresses()) + f". {n} of {len(self.players)} players online.")
            else:
                text = "The central server is stopped. Press Start the server."
            if self.status.get_text() != text and not self.status.get_text().startswith(("Copied", "Settings",
                                                                                          "Players connect")):
                self.status.set_text(text)

        def say_status(self):
            self.status.set_text("")
            self.status_text()
            speak(self.status.get_text())

        def show_players(self, players):
            if players is None:
                players = []
            before = {p["name"] for p in self.players if p.get("online")}
            now = {p["name"] for p in players if p.get("online")}
            if self.players and before != now:
                came = sorted(now - before)
                if came:
                    speak(", ".join(came) + (" came online." if len(came) > 1 else " came online."))
            self.players = players
            texts = [f"{p['name']}, " + ("online" if p.get("online") else "offline") +
                     f", in {p.get('city', '')}, driving {p.get('vehicle', '')}. {p.get('status', '')}"
                     f" Joined {p.get('joined', '')}." for p in players] or ["Nobody has joined yet."]
            rows = self.player_list.get_children()
            old = [r.get_child().get_text() for r in rows]
            if old != texts:
                sel = self.player_list.get_selected_row()
                idx = sel.get_index() if sel else 0
                for r in rows:
                    self.player_list.remove(r)
                for t in texts:
                    r = Gtk.ListBoxRow()
                    r.add(Gtk.Label(label=t, xalign=0, wrap=True, margin=4))
                    name_widget(r, t)
                    self.player_list.add(r)
                self.player_list.show_all()
                row = self.player_list.get_row_at_index(min(idx, len(texts) - 1))
                if row is not None:
                    self.player_list.select_row(row)
            on = sum(1 for p in players if p.get("online"))
            self.players_title.set_text(f"{len(players)} players have joined, {on} online now.")
            self.status_text()
            return False

        def say_online(self):
            on = [p["name"] for p in self.players if p.get("online")]
            if not running_pid():
                return self.say("The central server is not running.")
            self.say(("Online now: " + ", ".join(on) + ".") if on else "Nobody is online right now.")

        def remove_player(self):
            row = self.player_list.get_selected_row()
            if row is None or not self.players or row.get_index() >= len(self.players):
                return self.say("Select a player first.")
            name = self.players[row.get_index()]["name"]
            if not self.confirm(f"Remove {name} from the central server? Their texts and friend requests on "
                                "the server are removed too. They can join again later."):
                return self.say("Nothing was removed.")
            try:
                call("/api/admin/remove", {"admin_key": admin_key(), "player": name}, port=self.running_port())
            except (OSError, ValueError) as e:
                return self.say(f"{name} could not be removed. ({e})")
            self.refresh()
            self.say(f"{name} was removed from the central server.")

        def confirm(self, question):
            dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.YES_NO, text=question)
            speak(question)
            ok = dlg.run() == Gtk.ResponseType.YES
            dlg.destroy()
            return ok

        # ---- apps ----------------------------------------------------------
        def fill_apps(self):
            self.found = found_apps(self.cfg)
            for r in self.apps_list.get_children():
                self.apps_list.remove(r)
            for a in self.found:
                c = Gtk.CheckButton(label=a["name"])
                c.set_active(self.cfg["apps"].get(a["folder"], True))
                name_widget(c, a["name"], f"Host {a['name']}. Its folder is {a['folder']}")
                c.connect("toggled", lambda b, f=a["folder"], n=a["name"]: self.app_toggled(f, n, b.get_active()))
                r = Gtk.ListBoxRow()
                r.add(c)
                self.apps_list.add(r)
            if not self.found:
                r = Gtk.ListBoxRow()
                r.add(Gtk.Label(label="No apps with a web version were found. Use Add a folder.", xalign=0))
                self.apps_list.add(r)
            self.apps_list.show_all()
            self.apps_words()

        def apps_words(self):
            n = sum(1 for a in self.found if self.cfg["apps"].get(a["folder"], True))
            self.apps_info.set_text(f"{n} of {len(self.found)} apps and games are checked. They are on the "
                                    "server's web page, where anyone who opens its address can use them. Each "
                                    "app keeps its own saved progress.")

        def app_toggled(self, folder, name, on):
            self.cfg["apps"][folder] = on
            save_config(self.cfg)
            self.apps_words()
            self.reload_server()
            self.say(f"{name} is {'hosted' if on else 'not hosted'}.")

        def apps_all(self, on):
            for a in self.found:
                self.cfg["apps"][a["folder"]] = on
            save_config(self.cfg)
            self.fill_apps()
            self.reload_server()
            self.say(f"{'Every' if on else 'No'} app and game is checked.")

        def add_folder(self):
            dlg = Gtk.FileChooserDialog(title="Choose an app's web folder", transient_for=self,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER)
            dlg.add_button("_Cancel", Gtk.ResponseType.CANCEL)
            dlg.add_button("C_hoose", Gtk.ResponseType.OK)
            speak("Choose the folder of an app's web version. It has a file called index.html.")
            folder = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
            dlg.destroy()
            if folder:
                self.add_folder_path(folder)

        def add_folder_path(self, folder):
            found = ow_apps.find_apps([folder])
            if not found:
                return self.say("That folder has no index.html, and no app folders inside it.")
            real = os.path.realpath(folder)
            if real not in self.cfg["app_folders"]:
                self.cfg["app_folders"].append(real)
            for a in found:
                self.cfg["apps"][a["folder"]] = True
            save_config(self.cfg)
            self.fill_apps()
            self.reload_server()
            self.say("Added " + ", ".join(a["name"] for a in found) + ".")
            return True

    def ow_apps_spoken(addr):
        import urllib.parse
        u = urllib.parse.urlsplit(addr)
        host = (u.hostname or addr).replace(".", " dot ")
        return host + (f", port {u.port}" if u.port else "")

    class App(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="io.github.sonagroop.OpenWorldCentralServer")

        def do_activate(self):
            win = self.get_active_window() or Window(self)
            win.show_all()
            win.present()
            App.window = win

    return App


def main(argv=None):
    ap = argparse.ArgumentParser(description=f"{APP_NAME} {APP_VERSION}")
    ap.add_argument("--serve", action="store_true", help="run the central server (no window)")
    ap.add_argument("--version", action="store_true")
    a = ap.parse_args(argv)
    if a.version:
        print(f"{APP_NAME} {APP_VERSION} (Open World server {ow_server.VERSION})")
        return 0
    if a.serve:
        return serve()
    app = run_window()()
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
