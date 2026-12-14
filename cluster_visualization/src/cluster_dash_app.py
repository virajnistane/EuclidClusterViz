#!/usr/bin/env python3
"""
Cluster Visualization Dash App

A self-contained Dash application for interactive cluster detection data visualization.
This app runs as a web server and automatically opens in browser without manual intervention.

Features:
- Algorithm switching (PZWAV/AMICO)
- Manual render control with interactive button
- Always-visible polygon outlines with fill toggle
- MER tile display (only available with outline polygons for better visibility)
- Configurable aspect ratio: free (flexible zoom, default) or equal (astronomical accuracy)
- Responsive plot sizing with 1200x900 dimensions
- Custom configuration file support via command-line argument

USAGE:
- Default config: python cluster_dash_app.py
- Custom config:  python cluster_dash_app.py --config /path/to/custom_config.ini
- External access: python cluster_dash_app.py --external
- Combined:        python cluster_dash_app.py --config /path/to/config.ini --external
"""

import argparse
# import json
import os
# import pickle
import sys
import threading
import time
import webbrowser
# from datetime import datetime, timedelta

_T0 = time.perf_counter()

# dash._jupyter imports IPython/ipykernel when installed (dev extra); the app never runs in
# Jupyter. On a cold Ceph page cache that chain costs ~20 s. None in sys.modules makes the
# import raise ImportError, which dash catches and disables Jupyter mode.
sys.modules.setdefault("IPython", None)

import dash
import dash_bootstrap_components as dbc
import diskcache
from dash import DiskcacheManager
import numpy as np
import pandas as pd
import plotly.graph_objs as go
from dash import Input, Output, State, callback, dcc, html
from flask import request


def check_environment():
    """Check required package availability."""
    import importlib.metadata

    required = ["dash", "dash-bootstrap-components", "plotly", "numpy", "pandas", "astropy", "shapely", "loguru"]
    missing = []
    for pkg in required:
        try:
            importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(pkg)

    if missing:
        print("⚠️  ERROR: Missing required packages: " + ", ".join(missing))
        print("   Solutions:")
        print("   1. Use virtual environment: ./cluster_visualization/scripts/run_dash_app_venv.sh")
        print("   2. Setup virtual environment: ./setup_venv.sh")
        print("   3. Install manually: pip install " + " ".join(missing))
        print("")
        return False

    return True


# Check environment before imports
if not check_environment():
    sys.exit(1)

# Add project root to path for configuration import
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# Add src directory to path for config import
src_path = os.path.dirname(os.path.abspath(__file__))
if src_path not in sys.path:
    sys.path.insert(0, src_path)

# Import configuration
from config import get_config
from loguru import logger

from cluster_visualization.utils.hips_routes import register_hips_routes
from cluster_visualization.utils.log import ENV_VAR, LEVELS, choose_level, setup_logging


def parse_arguments():
    """Parse command-line arguments"""
    parser = argparse.ArgumentParser(
        description="Cluster Visualization Dash App",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                                    # Use default config (config_local.ini or config.ini)
  %(prog)s --config /path/to/custom.ini       # Use custom config file
  %(prog)s --external                         # Allow external access (0.0.0.0)
  %(prog)s --config custom.ini --external     # Custom config with external access
        """,
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to custom configuration file (default: auto-detect config_local.ini or config.ini)",
    )
    parser.add_argument(
        "--external",
        action="store_true",
        help="Allow external access to the app (binds to 0.0.0.0 instead of 127.0.0.1)",
    )
    parser.add_argument(
        "--remote", action="store_true", help="Alias for --external (for backward compatibility)"
    )
    parser.add_argument(
        "--debug", action="store_true", help="Run the app in debug mode with hot-reloading"
    )
    parser.add_argument(
        "--log-level",
        type=str.upper,
        choices=LEVELS,
        default=None,
        help="Terminal log level (default: $CLUSTERVIZ_LOG_LEVEL, else [logging] level "
        "in the config file, else INFO)",
    )
    return parser.parse_args()


# Parse arguments first
_user_env_level = os.environ.get(ENV_VAR)  # read before setup_logging writes it
args = parse_arguments()
# Early setup (config loading logs too); the config file's level is applied below
setup_logging(choose_level(args.log_level, _user_env_level)[0])

# Load configuration with custom file if specified
if args.config:
    logger.debug(f"Custom configuration file: {args.config}")
    config = get_config(config_file=args.config)
else:
    logger.debug("Default configuration (auto-detect)")
    config = get_config()
logger.debug("Configuration loaded")

# Final level: --log-level > CLUSTERVIZ_LOG_LEVEL > [logging] level > INFO
_log_level, _log_problem = choose_level(args.log_level, _user_env_level, config.get_log_level())
setup_logging(_log_level)
if _log_problem:
    logger.warning(_log_problem)

# Add local data modules path
data_modules_path = os.path.join(os.path.dirname(__file__), "data")
if data_modules_path not in sys.path:
    sys.path.append(data_modules_path)

from data.catred_handler import CATREDHandler
from cluster_visualization.src.data.catalog_registry import CatalogRegistry

# Import data handling modules
from data.loader import DataLoader
from mermosaic import MOSAICHandler

logger.debug("Data modules loaded")

from visualization.figures import FigureManager

# Import visualization modules
# Same module path the globe callbacks import, so they see these settings
from cluster_visualization.src.visualization.sky_overview import configure_globe
from visualization.traces import TraceCreator

# Before any background worker forks, so they inherit the settings
TraceCreator.configure_view(**config.get_view_settings())
configure_globe(**config.get_globe_settings())

logger.debug("Visualization modules loaded")

# Import callback modules
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from callbacks.aladin_callbacks import AladinCallbacks
from callbacks.browse_callbacks import BrowseCallbacks
from callbacks.catalog_callbacks import CatalogCallbacks
from callbacks.catred_callbacks import CATREDCallbacks
from callbacks.cluster_modal_callbacks import ClusterModalCallbacks
from callbacks.main_plot import MainPlotCallbacks
from callbacks.mosaic_callback import MOSAICCallbacks
from callbacks.phz_callbacks import PHZCallbacks
from callbacks.sky_overview_callbacks import SkyOverviewCallbacks
from callbacks.ui_callbacks import UICallbacks

logger.debug("Callback modules loaded")

# Import UI and core modules
from ui.layout import AppLayout

logger.debug("UI layout module loaded")

from core.app import ClusterVisualizationCore

logger.debug("Core module loaded")

# Add local utils path
parent_dir = os.path.dirname(os.path.dirname(__file__))
utils_path = os.path.join(parent_dir, "utils")

if utils_path not in sys.path:
    sys.path.append(utils_path)

from cluster_visualization.utils.colordefinitions import colors_list, colors_list_transparent

# Import utilities
from cluster_visualization.utils.myutils import get_xml_element
from cluster_visualization.utils.magnitude import RichCLMagLimHandler

logger.debug(f"Utilities loaded from: {utils_path}")
logger.info(f"Imports done in {time.perf_counter() - _T0:.1f}s")


class ClusterVisualizationApp:
    def __init__(self):
        # Custom CSS file path
        css_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "ui", "enhanced_styles.css"
        )

        # Initialize Dash app with Bootstrap and custom CSS
        external_stylesheets = [
            dbc.themes.BOOTSTRAP,
            "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css",
        ]

        # Background callback manager for long_callback / background=True support
        _bg_cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "clusterviz_bg")
        _bg_cache = diskcache.Cache(_bg_cache_dir)
        bg_callback_manager = DiskcacheManager(_bg_cache)

        # gzip responses: viewport marker patches are ~1 MB of base64 JSON and the SSH
        # tunnel is the bottleneck. Needs flask-compress (dash[compress]); without it the
        # app still runs, uncompressed.
        import importlib.util

        compress = importlib.util.find_spec("flask_compress") is not None
        if not compress:
            logger.warning("flask-compress not installed: responses are not gzipped "
                           "(run: uv pip install -e . to get dash[compress])")

        self.app = dash.Dash(
            __name__,
            external_stylesheets=external_stylesheets,
            background_callback_manager=bg_callback_manager,
            compress=compress,
        )

        # Serve HiPS tile directories as static files so Aladin Lite can load them via HTTP:
        # /hips/mask (corrected mask) and /hips/rgb (MER colour tiles).
        register_hips_routes(self.app.server, config)

        # Custom CSS and the standard-view script (right-click cluster menu, zoom to
        # cluster, Aladin zoom cue) are inlined into the page; this works however the app
        # is started, unlike an assets/ folder found from the module name
        custom_css = self._read_ui_file(css_path, "custom CSS")
        context_js = self._read_ui_file(
            os.path.join(os.path.dirname(css_path), "cluster_context_menu.js"),
            "right-click menu script",
        )
        galaxy_z_js = self._read_ui_file(
            os.path.join(os.path.dirname(css_path), "galaxy_z_hist.js"),
            "galaxy z histogram script",
        )
        self.app.index_string = f"""
        <!DOCTYPE html>
        <html>
            <head>
                {{%metas%}}
                <title>{{%title%}}</title>
                {{%favicon%}}
                {{%css%}}
                <style>
                    {custom_css}
                </style>
            </head>
            <body>
                {{%app_entry%}}
                <footer>
                    {{%config%}}
                    {{%scripts%}}
                    {{%renderer%}}
                    <script>
                    {context_js}
                    </script>
                    <script>
                    {galaxy_z_js}
                    </script>
                </footer>
            </body>
        </html>
        """

        # Initialize connection monitoring
        self.connection_monitor = None

        # Application state attributes
        self.data_cache = {}
        self.mer_traces_cache = []
        self.current_catred_data = None

        # Initialize data handling modules
        self.data_loader = DataLoader(config)
        self.catred_handler = CATREDHandler()

        # Initialize mosaic handler
        self.mosaic_handler = MOSAICHandler(config)

        # The user's galaxy catalogs (~/.config/clusterviz/catalogs.json); a catalog set
        # in the old [paths] ned_specz_fits key is added to it once
        self.catalog_registry = CatalogRegistry()
        self.catalog_registry.import_legacy(config.get_legacy_ned_specz_fits())

        # Initialize visualization modules
        self.trace_creator = TraceCreator(
            colors_list, colors_list_transparent, self.catred_handler, self.catalog_registry
        )
        self.figure_manager = FigureManager()

        # Initialize UI layout
        self.app.layout = AppLayout.create_layout()

        # Initialize callbacks
        self.setup_callbacks()

        # Initialize core application manager
        self.core = ClusterVisualizationCore(self.app)

    @staticmethod
    def _read_ui_file(path, what):
        """Text of a file inlined into the page, or "" (with a warning) if unreadable."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            logger.warning(f"Could not load {what} from {path}: {e}")
            return ""
        logger.debug(f"Loaded {what} from {path}")
        return text

    def setup_callbacks(self):
        """Setup Dash callbacks using modular approach"""
        # Use modular callbacks now that imports are working
        if (
            MainPlotCallbacks
            and CATREDCallbacks
            and UICallbacks
            and PHZCallbacks
            and ClusterModalCallbacks
        ):
            # Use modular callback setup
            # Initialize callback handlers
            self.main_plot_callbacks = MainPlotCallbacks(
                self.app,
                self.data_loader,
                self.catred_handler,
                self.trace_creator,
                self.figure_manager,
            )

            self.catred_callbacks = CATREDCallbacks(
                self.app,
                self.data_loader,
                self.catred_handler,
                self.trace_creator,
                self.figure_manager,
            )

            self.mosaic_callbacks = MOSAICCallbacks(
                self.app,
                self.data_loader,
                self.mosaic_handler,
                self.trace_creator,
                self.figure_manager,
            )

            self.ui_callbacks = UICallbacks(self.app, config, self.data_loader)

            self.phz_callbacks = PHZCallbacks(
                self.app, self.catred_handler, self.data_loader, self.catalog_registry
            )

            richcl_maglim_handler = RichCLMagLimHandler(getattr(config, "richcl_params_file", None))

            # 🆕 Initialize cluster modal callbacks
            self.cluster_modal_callbacks = ClusterModalCallbacks(
                app=self.app,
                data_loader=self.data_loader,
                catred_handler=self.catred_handler,
                mosaic_handler=self.mosaic_handler,
                trace_creator=self.trace_creator,
                figure_manager=self.figure_manager,
                richcl_maglim_handler=richcl_maglim_handler,
            )

            # Aladin Lite overlay callbacks
            self.aladin_callbacks = AladinCallbacks(
                app=self.app,
                data_loader=self.data_loader,
                catred_handler=self.catred_handler,
            )

            # Globe overview (HEALPix density + CL-tile outlines)
            self.sky_overview_callbacks = SkyOverviewCallbacks(
                self.app, self.data_loader, self.trace_creator
            )

            # Browse mode: sortable table of the filtered clusters, steps select them
            self.browse_callbacks = BrowseCallbacks(
                self.app, self.data_loader, self.trace_creator
            )

            # Galaxy catalogs section: catalog markers and CATRED near them
            self.catalog_callbacks = CatalogCallbacks(
                app=self.app,
                registry=self.catalog_registry,
                catred_handler=self.catred_handler,
                data_loader=self.data_loader,
            )

            logger.debug("All callbacks registered")

        else:
            # All modular components should be available - this should not happen
            raise ImportError("Required callback modules not available")

    def open_browser(self, port=8050, delay=1.5):
        """Open browser after a short delay"""

        def open_browser_delayed():
            time.sleep(delay)
            webbrowser.open(f"http://localhost:{port}")

        browser_thread = threading.Thread(target=open_browser_delayed)
        browser_thread.daemon = True
        browser_thread.start()

    def run(self, host="localhost", port=8050, debug=False, auto_open=True, external_access=False):
        """Run the Dash app using modular core"""
        if self.core:
            # Use modular core
            return self.core.run(host, port, debug, auto_open, external_access)
        else:
            # Core module should always be available - this should not happen
            raise ImportError("Required core module not available")


def main():
    """Main function to run the app"""
    # Arguments are already parsed globally as 'args'

    # Check for external access flag
    external_access = args.external or args.remote
    debug = args.debug
    
    if external_access:
        logger.info("External access enabled (binding to 0.0.0.0)")
    else:
        logger.debug("Local access only (binding to 127.0.0.1)")

    app = ClusterVisualizationApp()
    logger.info(f"App initialized {time.perf_counter() - _T0:.1f}s after start")

    # Derive per-user ports from UID so multiple users on same node never collide.
    # UID is stable across all cluster nodes (set at account creation).
    uid_offset = os.getuid() % 1000
    user_ports = [
        8050 + uid_offset,
        8050 + uid_offset + 1000,
        8050 + uid_offset + 2000,
    ]

    # Preload the default algorithm once the server accepts connections, so startup
    # is not slowed down; load_data is lock-protected, so early requests just wait.
    def _preload_default_data():
        import socket

        deadline = time.time() + 120
        while time.time() < deadline:
            for port in user_ports:
                with socket.socket() as sock:
                    sock.settimeout(0.2)
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        break
            else:
                time.sleep(0.1)
                continue
            break
        try:
            app.data_loader.load_data(select_algorithm="PZWAV")
            logger.info("Preloaded default data (PZWAV)")
        except Exception as e:
            logger.warning(f"Preload failed (will load on first request): {e}")

    # Import scipy.spatial once, before requests are served in parallel threads.
    # scipy.spatial and scipy.spatial.distance import each other, so two threads doing
    # the lazy first import at the same time (globe callback, data preload, scipy.stats
    # in the p(z) callback) can fail with importlib's _DeadlockError.
    _t = time.perf_counter()
    import scipy.spatial  # noqa: F401

    logger.debug(f"scipy.spatial imported in {time.perf_counter() - _t:.1f}s")

    threading.Thread(target=_preload_default_data, daemon=True).start()

    if app.core:
        app.core.try_multiple_ports(
            ports=user_ports,
            debug=debug,
            auto_open=False,
            external_access=external_access,
        )
    else:
        for port in user_ports:
            try:
                app.run(port=port, debug=debug, auto_open=False, external_access=external_access)
                break
            except SystemExit:
                logger.warning(f"Port {port} is busy, trying next port...")
                continue
            except OSError as e:
                if "Address already in use" in str(e):
                    logger.warning(f"Port {port} is busy, trying next port...")
                    continue
                else:
                    raise e


if __name__ == "__main__":
    main()
