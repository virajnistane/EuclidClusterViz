"""
The Unix socket the app listens on: /tmp/clusterviz-<username>/app.sock.

SSH forwards a local port to this path (ssh -L 8050:/tmp/clusterviz-<username>/app.sock ...),
so users need no personal port number. The folder is private (0700): other users on the
same node cannot reach the app.
"""

import getpass
import os
import pwd
import signal
import socket
import stat
import struct
import time

from loguru import logger

# Parts of the command line that identify a running EuclidClusterViz
_APP_NAMES = ("cluster_dash_app", "cluster-viz")


class AppSocketError(RuntimeError):
    """The socket cannot be used; the message says what to do."""


def username() -> str:
    """Login name on this machine, the one used in the ssh command."""
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:  # UID unknown to the container's user database
        return getpass.getuser()


def socket_path() -> str:
    """Path of this user's socket. /tmp, not $TMPDIR: the ssh command must match it."""
    return f"/tmp/clusterviz-{username()}/app.sock"


def private_folder() -> str:
    """The user's own folder in /tmp (created if needed), also used for temporary files."""
    folder = os.path.dirname(socket_path())
    _prepare_folder(folder)
    return folder


def is_listening(path: str) -> bool:
    """True if a server accepts connections on the socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        try:
            s.connect(path)
        except OSError:
            return False
    return True


def prepare_socket(path: str, stop_timeout: float = 5.0) -> None:
    """Make path ready to bind: private folder, no earlier instance, no leftover file.

    A EuclidClusterViz of the same user still listening there is stopped. Raises AppSocketError
    if the folder is not ours or another program holds the socket.
    """
    _prepare_folder(os.path.dirname(path))
    pid = _listener_pid(path)
    if pid is not None:
        _stop_previous(pid, path, stop_timeout)
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _prepare_folder(folder: str) -> None:
    """Create the folder, or check that an existing one is a real folder of this user."""
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise AppSocketError(
            f"{folder} exists but is not a folder owned by you. Remove it, or ask its owner "
            "or the administrators to, then start the app again."
        )
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(folder, 0o700)


def _listener_pid(path: str):
    """PID of the process listening on the socket (0 if not visible), None if nobody does."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        try:
            s.connect(path)
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        except OSError as e:  # e.g. timeout: a server exists but does not accept
            raise AppSocketError(f"Cannot check the socket {path}: {e}") from e
        size = struct.calcsize("3i")
        pid, _uid, _gid = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size))
    return pid


def _command_line(pid: int) -> str:
    """Command line of a process, "" if it has ended."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return ""


def _stop_previous(pid: int, path: str, timeout: float) -> None:
    """Stop the EuclidClusterViz that listens on the socket; refuse if it is anything else."""
    if pid == 0:
        raise AppSocketError(
            f"Another program already uses {path}, and it cannot be identified from here. "
            "Stop your other EuclidClusterViz session on this node, then start the app again."
        )
    command = _command_line(pid)
    if not command:
        return  # its process has ended; a child still holds the socket open
    if not any(name in command for name in _APP_NAMES):
        raise AppSocketError(f"{path} is used by another program (PID {pid}: {command[:100]}).")

    logger.info(f"Stopping your previous EuclidClusterViz on this node (PID {pid})")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + timeout
    while _command_line(pid):
        if time.monotonic() > deadline:
            raise AppSocketError(
                f"Your previous EuclidClusterViz (PID {pid}) did not stop. Run: kill -9 {pid}"
            )
        time.sleep(0.1)
