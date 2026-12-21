#!/usr/bin/env python3
"""Opens the Open World Central Server window on a hidden screen and uses it.
Run only through tests/gui_check.sh (private home, hidden screen, stand-in speech).

Open World Central Server. Copyright (C) 2026 Carol and Josh (jhdrummer3). AGPL-3.0."""
import json
import os
import shutil
import socket
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, ROOT)
assert os.environ["HOME"].startswith("/tmp/"), "refusing to run with the real home folder"
assert shutil.which("spd-say").startswith("/tmp/"), "speech must be the stand-in"
import central_server as cs  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

assert cs.DATA_DIR.startswith("/tmp/") and cs.CONFIG.startswith("/tmp/")
cs.own_command = lambda: [sys.executable, os.path.join(ROOT, "central_server.py")]
errors = []


def check(cond, msg):
    if not cond:
        errors.append(msg)
        print("FAILED:", msg, flush=True)


def wait(cond, secs=8):
    end = time.time() + secs
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if cond():
            return True
        time.sleep(0.05)
    return False


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


for name, title in (("cafe", "Pretend Cafe"), ("bible", "Pretend Bible")):
    d = os.path.expanduser(f"~/Projects/{name}/www")
    os.makedirs(d)
    with open(os.path.join(d, "index.html"), "w") as f:
        f.write(f"<!doctype html><title>{title}</title>")


def spoken():
    try:
        with open(os.environ["SPOKEN"]) as f:
            return f.read()
    except OSError:
        return ""


def run(win):
    try:
        check("stopped" in win.status.get_text(), win.status.get_text())
        rows = [r.get_child() for r in win.apps_list.get_children()]
        check([c.get_label() for c in rows] == ["Pretend Bible", "Pretend Cafe"], "apps listed")
        port = free_port()
        win.port_spin.set_value(port)
        win.name_entry.set_text("Hidden Central")
        win.start()
        check(cs.running_pid() is not None, "server running: " + win.status.get_text())
        check("Players connect with" in win.status.get_text(), win.status.get_text())
        check(wait(lambda: "Players connect with" in spoken()), "start was spoken")
        check(cs.call("/api/info", port=port)["name"] == "Hidden Central", "name used")
        check(len(cs.call("/api/apps", port=port)["apps"]) == 2, "two apps hosted")
        # a player joins from Open World
        body = json.dumps({"name": "Bo", "key": "b" * 32, "city": "Sunvale", "vehicle": "Ford"}).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/hello", data=body,
                                                      headers={"Content-Type": "application/json"})).read()
        win.refresh()
        labels = lambda: [r.get_child().get_text() for r in win.player_list.get_children()]  # noqa: E731
        check(wait(lambda: any(t.startswith("Bo, online, in Sunvale") for t in labels())), f"Bo listed {labels()}")
        check("1 players have joined, 1 online now." == win.players_title.get_text(), win.players_title.get_text())
        win.say_online()
        check("Online now: Bo." in win.status.get_text(), win.status.get_text())
        # uncheck an app: the running server follows
        rows[1].set_active(False)
        check([a["name"] for a in cs.call("/api/apps", port=port)["apps"]] == ["Pretend Bible"], "uncheck applied")
        # remove Bo, saying yes
        win.player_list.select_row(win.player_list.get_row_at_index(0))
        win.confirm = lambda q: False
        win.remove_player()
        check("Nothing was removed." == win.status.get_text(), win.status.get_text())
        win.confirm = lambda q: True
        win.remove_player()
        check("Bo was removed" in win.status.get_text(), win.status.get_text())
        check(cs.call("/api/players", port=port)["players"] == [], "Bo gone")
        # settings: new name applies to the running server
        win.name_entry.set_text("Renamed Central")
        win.save_and_apply()
        check(cs.call("/api/info", port=port)["name"] == "Renamed Central", "rename applied")
        # start at log in
        win.autostart_check.set_active(True)
        check(cs.autostart_on(), "autostart on")
        win.autostart_check.set_active(False)
        check(not cs.autostart_on(), "autostart off")
        # every control has a name
        unnamed = []

        def walk(w):
            if isinstance(w, (Gtk.Button, Gtk.Entry, Gtk.SpinButton, Gtk.ListBox, Gtk.CheckButton)):
                acc = w.get_accessible()
                if not (acc and acc.get_name()):
                    unnamed.append(type(w).__name__)
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    walk(c)
        walk(win)
        check(not unnamed, f"unnamed: {unnamed}")
        # closing the window leaves the server running; Stop stops it
        pid = cs.running_pid()
        win.stop()
        check(cs.running_pid() is None and "stopped" in win.status.get_text(), win.status.get_text())
        def gone():
            try:
                with open(f"/proc/{pid}/stat") as f:
                    return f.read().rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                return True
        check(wait(gone, 5), "process gone")
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        errors.append(repr(e))
    cs.stop_background()
    print("ERRORS:", errors if errors else "none", flush=True)
    os._exit(1 if errors else 0)


App = cs.run_window()
app = App()


def go(*_):
    GLib.timeout_add(1200, lambda: run(App.window))


app.connect("activate", go)
app.run([])
