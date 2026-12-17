"""
Core application module for cluster visualization.

Contains the main application coordination logic, connection monitoring,
and server startup functionality.
"""

import logging
import os
import socket
import sys
import threading
import time
from datetime import datetime, timedelta

from loguru import logger

from cluster_visualization.utils.app_socket import (
    AppSocketError,
    prepare_socket,
    socket_path,
    username,
)

LOCAL_URL = "http://localhost:8050"


def access_command() -> str:
    """The one command, run on the user's own computer, that opens the tunnel and starts the app.

    Tunnel and app share one SSH session, so they are always on the same login node.
    """
    try:
        hostname = socket.gethostbyaddr(socket.gethostname())[0]
    except OSError:
        hostname = "<cluster-address>"
    # CC-IN2P3: users log in to the generic name (cca), not to one node (cca012)
    node, dot, domain = hostname.partition(".")
    if "cc" in node:
        hostname = node.rstrip("0123456789") + dot + domain

    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    # launch_sif.sh sets the variable: inside the image the project path is not a host path
    start = os.environ.get("CLUSTERVIZ_LAUNCH_CMD") or f"cd {project_root} && ./launch.sh"
    return f'ssh -t -L 8050:{socket_path()} {username()}@{hostname} "{start}"'


class ConnectionMonitor:
    """Monitor user connections to detect if anyone has connected to the app"""

    def __init__(self):
        self.connections = set()
        self.start_time = datetime.now()
        self.warning_sent = False
        self.monitoring_active = True

    def record_connection(self, user_agent=None, ip=None):
        """Record a new connection"""
        connection_id = f"{ip or 'unknown'}:{user_agent or 'unknown'}"
        is_first_connection = len(self.connections) == 0
        self.connections.add(connection_id)

        if is_first_connection:
            # werkzeug reports "<local>" as the address of every Unix socket connection
            logger.info("First browser connected: the SSH tunnel works")
            logger.debug(f"Browser: {user_agent or 'unknown'}")

    def check_connections(self, warn_after_minutes=1):
        """Check if any connections have been made and warn if not"""
        if self.warning_sent or not self.monitoring_active:
            return

        elapsed = datetime.now() - self.start_time
        if elapsed > timedelta(minutes=warn_after_minutes) and not self.connections:
            self.warning_sent = True

            print("\n" + "=" * 70)
            print("⚠️  No browser has connected yet")
            print(f"   App has been running for {elapsed.total_seconds() / 60:.1f} minutes")
            print("")
            print(f"   Open {LOCAL_URL} in the browser on your own computer.")
            print("")
            print("   If the page does not load, this session has no SSH tunnel:")
            print("   1. Stop the app here with Ctrl+C")
            print("   2. Run this command on your own computer:")
            print(f"      {access_command()}")
            print("=" * 70 + "\n")

    def start_monitoring(self, check_interval=10):
        """Start background monitoring thread"""

        def monitor():
            while self.monitoring_active:
                self.check_connections()
                time.sleep(check_interval)

        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()

    def stop_monitoring(self):
        """Stop the monitoring"""
        self.monitoring_active = False


class ClusterVisualizationCore:
    """Core application coordination and server startup"""

    def __init__(self, app):
        """
        Initialize core application.

        Args:
            app: Dash application instance
        """
        self.app = app
        self.connection_monitor = ConnectionMonitor()

        # Debug log endpoint — browser JS can POST messages to /log
        if not hasattr(app.server, "_debug_log_setup"):
            import os as _os, datetime as _dt

            # tmp/ under the project root, else the user's cache directory: in the Apptainer
            # image /app/tmp is the node's shared /tmp, where the file may belong to
            # another user. Writing this log must never fail a request.
            _cache_home = _os.environ.get("XDG_CACHE_HOME") or _os.path.expanduser("~/.cache")
            _log_path = None
            for _candidate in (
                _os.path.join(
                    _os.path.dirname(_os.path.dirname(_os.path.dirname(__file__))),
                    "tmp", "browser_debug.log"
                ),
                _os.path.join(_cache_home, "clusterviz", "browser_debug.log"),
            ):
                try:
                    _os.makedirs(_os.path.dirname(_candidate), exist_ok=True)
                    with open(_candidate, "a"):
                        pass
                    _log_path = _candidate
                    break
                except OSError:
                    continue

            def _append_log(line):
                if _log_path is None:
                    return
                try:
                    with open(_log_path, "a") as _f:
                        _f.write(line)
                except OSError as exc:
                    logger.debug(f"Browser debug log not written: {exc}")

            @app.server.route("/log", methods=["POST"])
            def browser_log():
                from flask import request as _req, jsonify
                msg = (_req.get_data(as_text=True) or "").strip()
                ts = _dt.datetime.now().strftime("%H:%M:%S.%f")[:-3]
                _append_log(f"[{ts}] {msg}\n")
                return jsonify(ok=True)

            # Large callback responses (e.g. viewport marker patches): size and server time,
            # including Dash's JSON serialisation, next to the browser's network timings
            @app.server.before_request
            def _time_callback_start():
                from flask import g as _g
                _g._cv_t0 = _dt.datetime.now()

            @app.server.after_request
            def _time_callback_end(response):
                from flask import g as _g, request as _req
                t0 = getattr(_g, "_cv_t0", None)
                size = response.calculate_content_length() or 0
                if t0 is not None and _req.path.endswith("_dash-update-component") and size > 50_000:
                    ms = (_dt.datetime.now() - t0).total_seconds() * 1000
                    ts = _dt.datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    _append_log(f"[{ts}] server HTTP {size}B in {ms:.0f}ms\n")
                return response

            app.server._debug_log_setup = True
            logger.debug(f"Browser debug log: {_log_path}")

        # Set up Flask middleware to track connections if not already set up
        if not hasattr(app.server, "_connection_tracking_setup"):

            @app.server.before_request
            def track_connections():
                from flask import request

                user_agent = request.headers.get("User-Agent", "")
                ip = request.environ.get("REMOTE_ADDR", "unknown")
                # Only track browser connections (not internal Dash requests)
                if (
                    "Mozilla" in user_agent
                    or "Chrome" in user_agent
                    or "Safari" in user_agent
                    or "Firefox" in user_agent
                ):
                    self.connection_monitor.record_connection(user_agent, ip)

            app.server._connection_tracking_setup = True

    def run(self, debug=False):
        """Serve the app on the user's socket (see utils/app_socket.py) until it is stopped"""
        path = socket_path()
        try:
            prepare_socket(path)
        except AppSocketError as e:
            logger.error(str(e))
            sys.exit(1)

        print("=== Cluster Visualization Dash App ===")
        print("")
        print(f"  Open in the browser on your own computer:  {LOCAL_URL}")
        print("")
        print("  Page does not load? This session has no SSH tunnel. Stop the app (Ctrl+C)")
        print("  and run this one command on your own computer:")
        print("")
        print(f"  {access_command()}")
        print("")
        print("Loading data and setting up visualization...")
        print("Press Ctrl+C to stop the server")
        print("")
        # Suppress Dash/Flask/werkzeug startup banners: they show the socket path, which
        # confuses users who should open localhost:8050 via the SSH tunnel.
        logging.getLogger("dash").setLevel(logging.WARNING)
        logging.getLogger("dash.dash").setLevel(logging.WARNING)
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        # Flask CLI banner uses click.echo(), not logging — patch it out directly.
        try:
            import flask.cli as _flask_cli
            _flask_cli.show_server_banner = lambda *a, **kw: None
        except Exception:
            pass

        self.connection_monitor.start_monitoring()
        logger.debug("Connection monitoring started: warns if no browser connects within 1 minute")

        # werkzeug serves on a Unix socket for a unix:// host and ignores the port, but Dash
        # requires a valid port number.
        host, port = f"unix://{path}", 8050
        # Dash >= 2.16 lets the HOST / PORT environment variables override the arguments
        # (conda toolchains export HOST=x86_64-conda-linux-gnu). Pin both to the values
        # chosen here (process-local; the user's shell is unaffected).
        os.environ["HOST"] = host
        os.environ["PORT"] = str(port)

        try:
            # use_reloader=False: Werkzeug's file-watcher restart forks a second process that
            # reruns all module-level init (data loading) and fights over the same socket.
            self.app.run_server(
                host=host,
                port=port,
                debug=debug,
                use_reloader=False,
                dev_tools_hot_reload=debug,
                # dev_tools_ui off: its callback-graph panel crashes ("g.node(...) is undefined")
                # on apps using ALL/MATCH pattern-matching callback ids, which this app has.
                dev_tools_ui=False,
                dev_tools_props_check=debug,
            )
        finally:
            self.connection_monitor.stop_monitoring()
