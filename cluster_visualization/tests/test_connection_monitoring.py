"""The "no browser has connected yet" message and the command it prints."""

import contextlib
import io
import os
import unittest
from datetime import timedelta
from unittest.mock import patch

from cluster_visualization.core import app as core_app
from cluster_visualization.core.app import ConnectionMonitor, access_command


class ConnectionMonitorTest(unittest.TestCase):
    def check(self, monitor):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            monitor.check_connections()
        return out.getvalue()

    def test_warns_once_when_nobody_connects(self):
        monitor = ConnectionMonitor()
        self.assertEqual(self.check(monitor), "")  # too early
        monitor.start_time -= timedelta(minutes=2)
        self.assertIn(access_command(), self.check(monitor))
        self.assertEqual(self.check(monitor), "")

    def test_silent_after_a_connection(self):
        monitor = ConnectionMonitor()
        monitor.start_time -= timedelta(minutes=2)
        monitor.record_connection("Mozilla/5.0", "<local>")
        self.assertEqual(self.check(monitor), "")


class AccessCommandTest(unittest.TestCase):
    def command(self, node, launch_cmd=None):
        env = {"CLUSTERVIZ_LAUNCH_CMD": launch_cmd} if launch_cmd else {}
        with (
            patch.dict(os.environ, env),
            patch.object(core_app.socket, "gethostbyaddr", return_value=(node, [], [])),
            patch.object(core_app, "username", return_value="alice"),
            patch.object(core_app, "socket_path", return_value="/tmp/clusterviz-alice/app.sock"),
        ):
            if not launch_cmd:
                os.environ.pop("CLUSTERVIZ_LAUNCH_CMD", None)
            return access_command()

    def test_image_launcher_and_generic_login_name(self):
        self.assertEqual(
            self.command("cca012.in2p3.fr", "/sps/shared/launch_sif.sh"),
            "ssh -t -L 8050:/tmp/clusterviz-alice/app.sock alice@cca.in2p3.fr "
            '"/sps/shared/launch_sif.sh"',
        )

    def test_repository_and_other_hosts(self):
        command = self.command("node7.example.org")
        self.assertIn("alice@node7.example.org", command)
        self.assertTrue(command.endswith(' && ./launch.sh"'))


if __name__ == "__main__":
    unittest.main()
