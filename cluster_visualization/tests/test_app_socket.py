"""The app's Unix socket: private folder, replacing an earlier instance, serving Dash on it."""

import http.client
import json
import os
import pwd
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cluster_visualization.src.config import Config
from cluster_visualization.utils import app_socket
from cluster_visualization.utils.app_socket import AppSocketError, is_listening, prepare_socket

REPO = Path(__file__).resolve().parents[2]

# A small Dash app served through ClusterVisualizationCore.run on the socket in argv[1]
SERVER = """
import sys
import dash
from cluster_visualization.core import app as core_app

core_app.socket_path = lambda: sys.argv[1]
app = dash.Dash(__name__)
app.layout = dash.html.Div("hello from the socket")
core_app.ClusterVisualizationCore(app).run()
"""

# A program that only listens on the socket in argv[1]
LISTENER = """
import socket, sys, time
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
s.listen()
time.sleep(60)
"""


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=10)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class AppSocketTest(unittest.TestCase):
    def setUp(self):
        # Short path: a Unix socket path is limited to about 100 characters
        self.root = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.folder = os.path.join(self.root, "clusterviz-test")
        self.path = os.path.join(self.folder, "app.sock")

    def start(self, name, code):
        """Run code in a process whose command line contains name; wait until it listens."""
        script = os.path.join(self.root, name)
        Path(script).write_text(code)
        before = self.identity()
        env = {**os.environ, "PYTHONPATH": str(REPO), "HOME": self.root}
        process = subprocess.Popen(
            [sys.executable, script, self.path],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        deadline = time.time() + 60
        while time.time() < deadline and process.poll() is None:
            if self.identity() != before and is_listening(self.path):
                return process
            time.sleep(0.05)
        self.fail(f"{name} did not start listening")

    def identity(self):
        """Changes when the socket file is replaced."""
        try:
            info = os.stat(self.path)
            return (info.st_ino, info.st_ctime_ns)
        except FileNotFoundError:
            return None

    def get(self, url):
        connection = UnixConnection(self.path)
        self.addCleanup(connection.close)
        connection.request("GET", url, headers={"User-Agent": "Mozilla/5.0"})
        response = connection.getresponse()
        return response.status, response.read().decode()

    def test_path_uses_the_login_name(self):
        user = pwd.getpwuid(os.getuid()).pw_name
        with patch.dict(os.environ, {"TMPDIR": "/elsewhere", "USER": "someone", "LOGNAME": "someone"}):
            self.assertEqual(app_socket.socket_path(), f"/tmp/clusterviz-{user}/app.sock")

    def test_folder_is_private(self):
        prepare_socket(self.path)
        self.assertEqual(stat.S_IMODE(os.stat(self.folder).st_mode), 0o700)
        os.chmod(self.folder, 0o755)
        prepare_socket(self.path)
        self.assertEqual(stat.S_IMODE(os.stat(self.folder).st_mode), 0o700)

    def test_symlinked_folder_is_refused(self):
        target = os.path.join(self.root, "target")
        os.mkdir(target)
        os.symlink(target, self.folder)
        with self.assertRaises(AppSocketError):
            prepare_socket(self.path)

    def test_folder_of_another_user_is_refused(self):
        os.mkdir(self.folder, 0o700)
        with patch.object(app_socket.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaises(AppSocketError):
                prepare_socket(self.path)

    def test_leftover_socket_is_removed(self):
        os.mkdir(self.folder, 0o700)
        with socket.socket(socket.AF_UNIX) as s:
            s.bind(self.path)
            s.listen()
        self.assertTrue(os.path.exists(self.path))
        prepare_socket(self.path)
        self.assertFalse(os.path.exists(self.path))

    def test_other_program_is_not_stopped(self):
        os.mkdir(self.folder, 0o700)
        other = self.start("other_program.py", LISTENER)
        with self.assertRaises(AppSocketError):
            prepare_socket(self.path)
        self.assertIsNone(other.poll())
        self.assertTrue(is_listening(self.path))

    def test_unidentified_listener_is_refused(self):
        os.mkdir(self.folder, 0o700)
        self.start("cluster_dash_app.py", LISTENER)
        with patch.object(app_socket, "_listener_pid", return_value=0):
            with self.assertRaises(AppSocketError):
                prepare_socket(self.path)
        self.assertTrue(is_listening(self.path))

    def test_dash_app_is_served_and_a_second_start_replaces_it(self):
        first = self.start("cluster_dash_app.py", SERVER)
        status, body = self.get("/_dash-layout")
        self.assertEqual(status, 200)
        self.assertIn("hello from the socket", body)

        second = self.start("cluster_dash_app.py", SERVER)
        self.assertIsNotNone(first.wait(timeout=5))
        self.assertIsNone(second.poll())
        self.assertEqual(self.get("/_dash-layout")[0], 200)

    def test_detintile_list_is_written_to_the_private_folder(self):
        """Not to a fixed name in the shared /tmp, where another user may own the file"""

        def list_file(*xml_files):
            ini = os.path.join(self.root, "config.ini")
            Path(ini).write_text(f"[files]\ndetintile_pzwav_list = {list(xml_files)}\n")
            config = Config.__new__(Config)
            config._load_config(ini)
            config._expand_path = lambda path: path
            return config.get_detintile_list_files("PZWAV")["detintile_pzwav_list"]

        with patch.object(app_socket, "socket_path", return_value=self.path):
            first = list_file("/data/a.xml", "/data/b.xml")
            other = list_file("/data/c.xml", "/data/d.xml")
            self.assertEqual(list_file("/data/a.xml", "/data/b.xml"), first)
        self.assertEqual(os.path.dirname(first), self.folder)
        self.assertNotEqual(first, other)
        self.assertEqual(json.loads(Path(first).read_text()), ["/data/a.xml", "/data/b.xml"])
        self.assertEqual(len(os.listdir(self.folder)), 2)


if __name__ == "__main__":
    unittest.main()
