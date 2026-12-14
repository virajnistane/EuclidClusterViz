"""
View mode toggle component (Standard / Aladin Lite).
"""

import dash_bootstrap_components as dbc
from dash import dcc, html

from cluster_visualization.src.visualization.sky_overview import GLOBE_SETTINGS


def create_view_mode_toggle() -> html.Div:
    """Return the Standard / Globe / Aladin view toggle placed in the header."""
    return html.Div(
        [
            dbc.ButtonGroup(
                [
                    dbc.Button(
                        [html.I(className="fas fa-map me-1"), "Standard View"],
                        id="view-mode-plotly-btn",
                        color="primary",
                        outline=False,
                        n_clicks=0,
                        className="view-mode-btn active",
                    ),
                    dbc.Button(
                        [html.I(className="fas fa-globe me-1"), "Globe"],
                        id="view-mode-globe-btn",
                        color="primary",
                        outline=True,
                        n_clicks=0,
                        className="view-mode-btn",
                    ),
                    dbc.Button(
                        [html.I(className="fas fa-star me-1"), "Aladin View"],
                        id="view-mode-aladin-btn",
                        color="primary",
                        outline=True,
                        n_clicks=0,
                        disabled=True,
                        className="view-mode-btn",
                    ),
                ],
                size="sm",
                id="view-mode-btn-group",
            ),
            dbc.Tooltip(
                f"Available once the map is zoomed in to {GLOBE_SETTINGS['aladin_enter_fov']:g}° "
                "or less (right-click a cluster > Zoom to cluster)",
                target="view-mode-aladin-btn",
                placement="bottom",
            ),
            dbc.Tooltip(
                "Whole-sky view: cluster density and CL tiles (also reached by zooming the map out)",
                target="view-mode-globe-btn",
                placement="bottom",
            ),
            # Browse mode: a sortable table of the filtered clusters below the map
            # (ui/layout.py #browse-panel); a row, the arrows or j / l zoom to a cluster
            html.Div(
                dbc.Switch(
                    id="browse-mode-switch",
                    value=False,
                    label="Browse",
                    class_name="browse-switch mb-0",
                ),
                id="browse-switch-wrap",
                className="browse-switch-wrap",
            ),
            dbc.Tooltip(
                "Step through clusters in table order (j previous / l next)",
                target="browse-switch-wrap",
                placement="bottom",
            ),
            dcc.Store(id="view-mode-store", data="plotly"),
        ],
        className="d-flex justify-content-center align-items-center",
    )
