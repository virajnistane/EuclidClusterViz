"""
scripts/clusterviz_connect.sh, run on the user's own computer, with a fake ssh.

- It remembers the username of a login that worked, and passes options on.
- Started with a click, it waits before the window closes, also after an error.
- --install adds a menu entry that starts a copy of it in a terminal.
"""

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "clusterviz_connect.sh"
FAKE_SSH = """#!/bin/bash
echo "$@" >> "$HOME/ssh_calls"
exit 0
"""


@unittest.skipUnless(shutil.which("bash"), "bash not available")
class ConnectScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "my home"
        bin_dir = self.home / "bin"
        bin_dir.mkdir(parents=True)
        for name, text in (("ssh", FAKE_SSH), ("curl", "#!/bin/bash\nexit 1\n")):
            (bin_dir / name).write_text(text)
            (bin_dir / name).chmod(0o755)
        # A port of its own: 8050 may be in use where the tests run
        self.script = self.home / "connect.sh"
        text = SCRIPT.read_text().replace("\nLOCAL_PORT=8050\n", "\nLOCAL_PORT=1\n")
        self.script.write_text(text)
        self.env = {"HOME": str(self.home), "PATH": f"{bin_dir}:{os.environ['PATH']}"}

    def run_script(self, *args, typed="", script=None, **env):
        return subprocess.run(
            ["bash", str(script or self.script), *args],
            input=typed, env={**self.env, **env}, capture_output=True, text=True, timeout=30,
        )

    def ssh_calls(self):
        return (self.home / "ssh_calls").read_text().splitlines()

    def test_username_is_asked_once(self):
        out = self.run_script(typed="alice\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("/tmp/clusterviz-alice/app.sock alice@cca.in2p3.fr", self.ssh_calls()[-1])

        out = self.run_script("--config", "/a b.ini")
        self.assertIn("saved username alice", out.stdout)
        self.assertTrue(self.ssh_calls()[-1].endswith(r"launch_sif.sh --config /a\ b.ini"))

    def test_window_waits_only_when_clicked(self):
        self.assertNotIn("Press Enter", self.run_script(typed="alice\n").stderr)
        # bash shows a read prompt only on a terminal: look at what is read instead
        command = self.home / "EuclidClusterViz.command"
        shutil.copy(self.script, command)
        (self.home / "bin" / "ssh").write_text("#!/bin/bash\necho 'no route'; exit 255\n")
        for kw in ({"script": command}, {"CLUSTERVIZ_CLICKED": "1"}):
            out = self.run_script(typed="\n", **kw)
            self.assertEqual(out.returncode, 1)
            self.assertIn("no route", out.stderr)
            self.assertTrue(out.stdout.endswith("\n\n"))

    def test_install_adds_a_menu_entry(self):
        if os.uname().sysname != "Linux":
            self.skipTest("Linux only")
        out = self.run_script("--install")
        self.assertEqual(out.returncode, 0, out.stderr)
        share = self.home / ".local" / "share"
        entry = share / "applications" / "clusterviz.desktop"
        lines = dict(l.split("=", 1) for l in entry.read_text().splitlines() if "=" in l)
        self.assertEqual(lines["Terminal"], "true")
        copy = share / "clusterviz" / "clusterviz_connect.sh"
        self.assertEqual(
            shlex.split(lines["Exec"]), ["env", "CLUSTERVIZ_CLICKED=1", "bash", str(copy)]
        )
        self.assertEqual(copy.read_text(), self.script.read_text())
        # Again from the installed copy: must not copy the file onto itself
        self.assertEqual(self.run_script("--install", script=copy).returncode, 0)
        self.assertEqual(copy.read_text(), self.script.read_text())
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(entry)], check=True)


if __name__ == "__main__":
    unittest.main()
