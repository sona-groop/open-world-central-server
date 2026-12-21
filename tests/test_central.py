"""Open World Central Server: the background server, admin actions and settings.

Open World Central Server. Copyright (C) 2026 Carol and Josh (jhdrummer3). AGPL-3.0.
"""
import json
import os
import socket
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

TMP = tempfile.mkdtemp(prefix="owc-test-")
os.environ.update(XDG_CONFIG_HOME=os.path.join(TMP, "config"), XDG_DATA_HOME=os.path.join(TMP, "data"),
                  OPEN_WORLD_CENTRAL_LISTEN="127.0.0.1", HOME=os.path.join(TMP, "home"))
os.environ.pop("OPEN_WORLD_CENTRAL_CONFIG", None)
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import central_server as cs  # noqa: E402

cs.own_command = lambda: [sys.executable, os.path.join(ROOT, "central_server.py")]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def post(port, path, body, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.loads(e.read())


def make_app(folder, title):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "index.html"), "w") as f:
        f.write(f"<!doctype html><title>{title}</title>")


class CentralTest(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        cfg = cs.load_config()
        cfg.update(name="Test Central", port=self.port)
        cs.save_config(cfg)

    def tearDown(self):
        cs.stop_background()

    def test_start_join_remove_stop(self):
        ok, msg = cs.start_background()
        self.assertTrue(ok, msg)
        pid = cs.running_pid()
        self.assertTrue(pid)
        self.assertEqual(cs.start_background(), (True, "The central server is already running."))
        info = cs.call("/api/info", port=self.port)
        self.assertEqual(info["name"], "Test Central")
        page = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/").read().decode()
        self.assertIn("The central Open World server", page)
        self.assertIn("Connect to the central Open World server", page)
        self.assertIn("Central server address", page)
        # an Open World game joins, the way ow_net does
        key = "a" * 32
        self.assertEqual(post(self.port, "/api/hello", {"name": "Amy", "key": key, "city": "Sunvale"})[0], 200)
        self.assertEqual(post(self.port, "/api/hello", {"name": "Bo", "key": "b" * 32})[0], 200)
        post(self.port, "/api/text", {"name": "Amy", "key": key, "to": "Bo", "text": "hi"})
        # admin: only with the key, only straight from this computer
        st, res = post(self.port, "/api/admin/remove", {"admin_key": "wrong", "player": "Amy"})
        self.assertEqual(st, 403)
        st, res = post(self.port, "/api/admin/remove", {"admin_key": cs.admin_key(), "player": "Amy"},
                       {"X-Forwarded-For": "8.8.8.8"})
        self.assertEqual(st, 403)
        st, res = post(self.port, "/api/admin/remove", {"admin_key": cs.admin_key(), "player": "Amy"})
        self.assertEqual((st, res), (200, {"ok": True}))
        names = [p["name"] for p in cs.call("/api/players", port=self.port)["players"]]
        self.assertEqual(names, ["Bo"])
        st, res = post(self.port, "/api/sync", {"name": "Bo", "key": "b" * 32, "since": 0})
        self.assertEqual(res["texts"], [])               # Amy's text went with her
        self.assertEqual(oct(os.stat(cs.KEY_FILE).st_mode & 0o777), "0o600")
        self.assertTrue(cs.stop_background())
        self.assertIsNone(cs.running_pid())
        self.assertFalse(os.path.exists(cs.PID_FILE))
        with self.assertRaises(OSError):
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=2)

    def test_reload_settings_and_apps(self):
        make_app(os.path.join(TMP, "home", "Projects", "cafe", "www"), "Pretend Cafe")
        make_app(os.path.join(TMP, "elsewhere"), "Pretend Quiz")
        ok, msg = cs.start_background()
        self.assertTrue(ok, msg)
        apps = cs.call("/api/apps", port=self.port)["apps"]
        self.assertEqual([a["name"] for a in apps], ["Pretend Cafe"])
        cfg = cs.load_config()
        cfg["name"] = "Renamed"
        cfg["app_folders"] = [os.path.join(TMP, "elsewhere")]
        cfg["apps"][os.path.realpath(os.path.join(TMP, "home", "Projects", "cafe", "www"))] = False
        cs.save_config(cfg)
        st, res = post(self.port, "/api/admin/reload", {"admin_key": cs.admin_key()})
        self.assertEqual((st, res["apps"]), (200, 1))
        self.assertEqual(cs.call("/api/info", port=self.port)["name"], "Renamed")
        apps = cs.call("/api/apps", port=self.port)["apps"]
        self.assertEqual([a["name"] for a in apps], ["Pretend Quiz"])

    def test_port_in_use(self):
        s = socket.socket()
        s.bind(("127.0.0.1", self.port))
        s.listen(1)
        try:
            ok, msg = cs.start_background()
            self.assertFalse(ok)
            self.assertIn("could not start on port", msg)
        finally:
            s.close()

    def test_autostart(self):
        cs.set_autostart(True)
        self.assertTrue(cs.autostart_on())
        with open(os.path.normpath(cs.AUTOSTART)) as f:
            text = f.read()
        self.assertIn("--serve", text)
        self.assertIn("Name=Open World Central Server", text)
        cs.set_autostart(False)
        self.assertFalse(cs.autostart_on())


if __name__ == "__main__":
    unittest.main()
