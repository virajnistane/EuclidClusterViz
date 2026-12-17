"""
Cluster modal callbacks for cluster visualization.

Handles cluster selection, modal dialog interactions, and cluster-specific actions
like cutout generation, PHZ analysis, and data export.
"""

import dash  # type: ignore[import]
from dash import Input, Output, State, callback_context, dcc, html
import dash_bootstrap_components as _dbc  # type: ignore[import]
import json
import numpy as np
import os
import pandas as pd
import time
import plotly.colors as pc  # type: ignore[import]
import plotly.graph_objs as go  # type: ignore[import]
from typing import Any, Dict, List, Optional, Tuple, cast
from loguru import logger
from cluster_visualization.callbacks.main_plot import (
    FILTER_STATES,
    MainPlotCallbacks,
    cull_settings,
)
from cluster_visualization.src.data.cluster_matcher import counterparts
from cluster_visualization.src.visualization.figures import (
    MAP_LEGEND,
    MAP_MARGIN,
    PHZ_EMPTY_HINT,
    PHZ_EMPTY_META,
    wrap_hint,
)
from cluster_visualization.src.visualization.trace_registry import (
    CUTOUT_MASK_PREFIX,
    TraceRegistry,
    TraceType,
    phz_meta,
)
from cluster_visualization.ui.tabs import CUTOUT_COLORSCALES
from cluster_visualization.utils.magnitude import Magnitude

# NOTE: Pylance can resolve dbc component symbols (Alert/Card/Row/...) as modules in some
# environments, producing false positives like "Module is not callable".
# An explicit Any-typed alias preserves runtime behavior and silences those diagnostics.
dbc: Any = _dbc


class ClusterModalCallbacks:
    """Handles cluster modal and action callbacks"""

    def __init__(
        self, app, data_loader, catred_handler, mosaic_handler, trace_creator, figure_manager,
        richcl_maglim_handler=None,
    ):
        """
        Initialize cluster modal callbacks.

        Args:
            app: Dash application instance
            data_loader: DataLoader instance for data operations
            trace_creator: TraceCreator instance for trace creation
            figure_manager: FigureManager instance for figure layout
        """
        self.app = app
        self.data_loader = data_loader
        self.catred_handler = catred_handler
        self.mosaic_handler = mosaic_handler
        self.trace_creator = trace_creator
        self.figure_manager = figure_manager
        self.richcl_maglim_handler = richcl_maglim_handler

        # Store selected cluster data
        self.selected_cluster = None

        self.setup_callbacks()

    def setup_callbacks(self):
        """Setup all cluster modal callbacks"""
        self._setup_cluster_click_callback()
        self._setup_tab_callbacks()  # 🆕 Add tab callbacks
        self._setup_cluster_tagging_callbacks()
        self._setup_parameter_sync_callbacks()
        self._setup_trace_management_callbacks()  # 🆕 Add trace management callbacks
        self._setup_selection_box_callback()
        self._setup_cluster_members_callback()
        self._setup_members_pending_callbacks()
        self._setup_tag_highlight_callback()

    def _setup_cluster_click_callback(self):
        """Setup callback to detect cluster clicks and show in cluster tab."""

        @self.app.callback(
            [
                Output("cluster-no-selection", "style"),
                Output("cluster-selected-content", "style"),
                Output("cluster-info-display-tab", "children"),
                Output("analysis-tabs", "active_tab"),
                Output("selected-cluster-merged-record", "data"),
                Output("selected-cluster-box-coords", "data"),
                # Browse mode highlights this cluster in its table
                Output("plot-selection-store", "data"),
            ],
            [Input("cluster-plot", "clickData"),
             Input("aladin-click-store", "data")],
            [State("algorithm-dropdown", "value"), State("cluster-plot", "figure")],
            prevent_initial_call=True,
        )
        def handle_cluster_click(clickData, aladin_click, algorithm, figure):
            """Handle cluster point clicks from Plotly figure or Aladin Lite."""
            ctx = callback_context
            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else None

            no_change = (dash.no_update,) * 7

            # --- Aladin Lite click ---
            if triggered_id == "aladin-click-store" and aladin_click:
                ra = aladin_click.get("ra")
                dec = aladin_click.get("dec")
                name = aladin_click.get("name", "")
                if ra is None or dec is None:
                    return no_change

                synthetic_point = {"x": ra, "y": dec, "customdata": [None, None, None, name]}
                merged_record, resolution_note = self._resolve_merged_record_for_click(
                    synthetic_point, algorithm
                )
                merged_cluster_id = (
                    merged_record.get("ID_UNIQUE_CLUSTER") if merged_record is not None else None
                )
                snr = merged_record.get("SNR_CLUSTER", "N/A") if merged_record else "N/A"
                redshift = merged_record.get("Z_CLUSTER", "N/A") if merged_record else "N/A"

                self.selected_cluster = {
                    "ra": ra, "dec": dec, "snr": snr, "redshift": redshift,
                    "algorithm": algorithm, "trace_name": "Aladin",
                    "merged_record": merged_record, "merged_cluster_id": merged_cluster_id,
                    "resolution_note": resolution_note,
                }
                logger.info(f"Cluster clicked (Aladin): RA={ra:.3f}, Dec={dec:.3f}")

                snr_str = f"{snr:.2f}" if isinstance(snr, float) else str(snr)
                z_str = f"{redshift:.2f}" if isinstance(redshift, float) else str(redshift)
                tab_content = self._build_cluster_tab_content(
                    ra, dec, snr_str, z_str, algorithm, merged_cluster_id, resolution_note,
                    merged_record=merged_record,
                )
                return (
                    {"display": "none"}, {"display": "block"},
                    tab_content, "cluster-tab", merged_record,
                    {"ra": ra, "dec": dec},
                    self._plot_selection(merged_cluster_id, algorithm),
                )

            # --- Plotly figure click ---
            if not clickData or not clickData.get("points"):
                return no_change
            point = clickData["points"][0]
            curve_number = point.get("curveNumber", 0)

            # Only cluster traces open the card. The clicked trace is looked up in the figure
            # by curve number; CATRED, members, ovals and polygons are handled elsewhere.
            traces = figure.get("data", []) if isinstance(figure, dict) else []
            clicked_trace = traces[curve_number] if 0 <= curve_number < len(traces) else {}
            if TraceRegistry.classify_trace(clicked_trace) != TraceType.CLUSTER:
                return no_change

            ra, dec = point.get("x"), point.get("y")
            if ra is None or dec is None:
                return no_change

            # Cluster markers carry only the cluster ID as customdata (TraceCreator
            # ._cluster_customdata). Normalise it to the [snr, z, det, id] row the resolver
            # reads; older list rows still work. Without an ID the merged catalogue is
            # matched by RA/Dec.
            row = self._cluster_click_row(point)
            point = dict(point, customdata=row)

            merged_record, resolution_note = self._resolve_merged_record_for_click(point, algorithm)
            merged_cluster_id = (
                merged_record.get("ID_UNIQUE_CLUSTER") if merged_record is not None else None
            )
            # SNR / z from the resolved catalogue row (no longer sent with each marker)
            snr = merged_record.get("SNR_CLUSTER", "N/A") if merged_record else (
                row[0] if len(row) > 0 and row[0] is not None else "N/A")
            redshift = merged_record.get("Z_CLUSTER", "N/A") if merged_record else (
                row[1] if len(row) > 1 and row[1] is not None else "N/A")
            tile = self._tile_for_cluster(algorithm, merged_cluster_id)

            trace_name = f"Curve {curve_number}"
            if "text" in point and point["text"] and "Tile" in str(point["text"]):
                trace_name = "Individual Tile Cluster"

            self.selected_cluster = {
                "ra": ra, "dec": dec, "snr": snr, "redshift": redshift,
                "algorithm": algorithm, "trace_name": trace_name,
                "curve_number": curve_number, "point_data": point,
                "merged_record": merged_record, "merged_cluster_id": merged_cluster_id,
                "resolution_note": resolution_note,
            }
            logger.info(f"Cluster clicked: RA={ra}, Dec={dec}, merged ID={merged_cluster_id}")

            snr_str = f"{snr:.2f}" if isinstance(snr, float) else str(snr)
            z_str = f"{redshift:.2f}" if isinstance(redshift, float) else str(redshift)
            tab_content = self._build_cluster_tab_content(
                ra, dec, snr_str, z_str, algorithm, merged_cluster_id, resolution_note,
                merged_record=merged_record, tile=tile,
            )
            return (
                {"display": "none"}, {"display": "block"},
                tab_content, "cluster-tab", merged_record,
                {"ra": ra, "dec": dec},
                self._plot_selection(merged_cluster_id, algorithm),
            )

        # Browse mode: a row picked or stepped to selects its cluster as a click would.
        # A callback of its own: the table also follows clicks on the plot, and a shared
        # one would make a dependency cycle (click -> table -> focus -> click).
        @self.app.callback(
            [
                Output("cluster-no-selection", "style", allow_duplicate=True),
                Output("cluster-selected-content", "style", allow_duplicate=True),
                Output("cluster-info-display-tab", "children", allow_duplicate=True),
                Output("analysis-tabs", "active_tab", allow_duplicate=True),
                Output("selected-cluster-merged-record", "data", allow_duplicate=True),
                Output("selected-cluster-box-coords", "data", allow_duplicate=True),
            ],
            Input("browse-focus-store", "data"),
            State("algorithm-dropdown", "value"),
            prevent_initial_call=True,
        )
        def select_browsed_cluster(browse_focus, algorithm):
            return self._browse_selection(browse_focus, algorithm) or (dash.no_update,) * 6

    @staticmethod
    def _plot_selection(cluster_id, algorithm):
        """plot-selection-store value of a clicked cluster; no update without an ID."""
        if cluster_id is None:
            return dash.no_update
        return {"id": int(cluster_id), "algorithm": algorithm, "ts": time.time()}

    def _browse_selection(self, focus, algorithm):
        """select_browsed_cluster outputs for a browse-focus-store value, or None.

        Same synthetic point as an Aladin click ([snr, z, det, id] row with only the ID),
        so the merged record is found by ID_UNIQUE_CLUSTER (RA/Dec as the fallback).
        """
        if not focus:
            return None
        ra, dec, cluster_id = focus.get("ra"), focus.get("dec"), focus.get("id")
        if ra is None or dec is None:
            return None

        point = {"x": ra, "y": dec, "customdata": [None, None, None, cluster_id]}
        merged_record, resolution_note = self._resolve_merged_record_for_click(point, algorithm)
        merged_cluster_id = merged_record.get("ID_UNIQUE_CLUSTER") if merged_record else None
        snr = merged_record.get("SNR_CLUSTER", "N/A") if merged_record else "N/A"
        redshift = merged_record.get("Z_CLUSTER", "N/A") if merged_record else "N/A"
        tile = self._tile_for_cluster(algorithm, merged_cluster_id)

        self.selected_cluster = {
            "ra": ra, "dec": dec, "snr": snr, "redshift": redshift,
            "algorithm": algorithm, "trace_name": "Browse",
            "merged_record": merged_record, "merged_cluster_id": merged_cluster_id,
            "resolution_note": resolution_note,
        }
        logger.info(f"Cluster selected (Browse): ID={cluster_id}, RA={ra:.3f}, Dec={dec:.3f}")

        snr_str = f"{snr:.2f}" if isinstance(snr, float) else str(snr)
        z_str = f"{redshift:.2f}" if isinstance(redshift, float) else str(redshift)
        tab_content = self._build_cluster_tab_content(
            ra, dec, snr_str, z_str, algorithm, merged_cluster_id, resolution_note,
            merged_record=merged_record, tile=tile,
        )
        return (
            {"display": "none"}, {"display": "block"},
            tab_content, "cluster-tab", merged_record,
            {"ra": ra, "dec": dec},
        )

    def _tile_for_cluster(self, algorithm, cluster_id):
        """CL tile of a merged cluster (shown in the card; markers no longer carry it)."""
        trace_creator = getattr(self, "trace_creator", None)
        if cluster_id is None or not self.data_loader or trace_creator is None:
            return None
        try:
            return trace_creator.tile_id_for(self.data_loader.load_data(algorithm), cluster_id)
        except Exception:
            return None

    MEMBER_FILTER_IDS = [
        "tab-members-filter-mode",
        "tab-members-pmem-slider",
        "tab-members-mag-filter-switch",
        "tab-members-radius-filter-mode",
    ]

    def _setup_members_pending_callbacks(self):
        """'Not applied' tags on member filters that differ from the members drawn."""
        ids = self.MEMBER_FILTER_IDS

        # Snapshot the filter values whenever members are drawn or re-filtered
        self.app.clientside_callback(
            """
            function(showClicks, applyClicks, mode, pmem, mag, radius) {
                return {mode: mode, pmem: pmem, mag: mag, radius: radius};
            }
            """,
            Output("members-applied-filters", "data"),
            [Input("tab-view-cluster-members", "n_clicks"), Input("tab-members-apply-filter", "n_clicks")],
            [State(i, "value") for i in ids],
            prevent_initial_call=True,
        )

        self.app.clientside_callback(
            """
            function(mode, pmem, mag, radius, applied) {
                var hide = {display: 'none'}, show = {display: 'inline-block'};
                if (!applied) { return [hide, hide, hide, hide]; }
                // PMEM threshold only matters while a PMEM branch is chosen
                var pmemChanged = mode !== 'none' && applied.mode !== 'none' && pmem !== applied.pmem;
                return [
                    mode !== applied.mode ? show : hide,
                    pmemChanged ? show : hide,
                    mag !== applied.mag ? show : hide,
                    radius !== applied.radius ? show : hide
                ];
            }
            """,
            [Output(f"{i}-pending", "style") for i in ids],
            [Input(i, "value") for i in ids] + [Input("members-applied-filters", "data")],
        )

    def _setup_tag_highlight_callback(self):
        """Show the selected cluster's existing tag in both the quick-tag bar and the
        tagging panel's dropdown, so the two never disagree."""
        self.app.clientside_callback(
            """
            function(record, rows) {
                var tags = ['good', 'bad', 'dubious'];
                var current = null;
                var id = record ? record.ID_UNIQUE_CLUSTER : null;
                if (id !== null && id !== undefined && Array.isArray(rows)) {
                    rows.forEach(function(row) {
                        if (String(row.ID_UNIQUE_CLUSTER) === String(id)) { current = row.cluster_tag; }
                    });
                }
                // Tagged button fills in its meaning colour: good green, bad red, dubious yellow
                var fill = {good: 'success', bad: 'danger', dubious: 'warning'};
                var out = [];
                tags.forEach(function(tag) {
                    var on = tag === current;
                    out.push(on ? false : true);               // outline
                    out.push(on ? fill[tag] : 'secondary');    // color
                });
                out.push(current ? 'Tagged ' + current + '. Press it again to remove the tag.' : '');
                out.push(current || 'none');                  // tagging panel dropdown
                return out;
            }
            """,
            [
                Output("tab-quick-tag-good", "outline"),
                Output("tab-quick-tag-good", "color"),
                Output("tab-quick-tag-bad", "outline"),
                Output("tab-quick-tag-bad", "color"),
                Output("tab-quick-tag-dubious", "outline"),
                Output("tab-quick-tag-dubious", "color"),
                Output("tag-quick-status", "children", allow_duplicate=True),
                Output("tab-tag-value", "value"),
            ],
            [Input("selected-cluster-merged-record", "data"), Input("tagged-clusters-store", "data")],
            prevent_initial_call="initial_duplicate",
        )

    @classmethod
    def _resolve_tag_action(cls, trigger_id, selected_tag, current_tag):
        """Tag to apply, or "none" to remove: a quick-tag button pressed on the
        cluster's current tag toggles it off."""
        tag = cls._tag_from_trigger(trigger_id, selected_tag)
        if trigger_id.startswith("tab-quick-tag-") and tag == current_tag:
            return "none"
        return tag

    def _current_tag(self, tagged_rows, record):
        """Tag already stored for ``record``, or None."""
        if not record or not isinstance(tagged_rows, list):
            return None
        key = self._record_identity(record)
        for row in tagged_rows:
            if self._record_identity(row) == key:
                return row.get("cluster_tag")
        return None

    def _remove_tagged_row(self, tagged_rows, record):
        """Tagged rows without ``record``."""
        key = self._record_identity(record)
        return [row for row in tagged_rows if self._record_identity(row) != key]

    @staticmethod
    def _cluster_click_row(point):
        """A clicked cluster marker's customdata as the [snr, z, det, id] row the merged
        record resolver reads. Markers carry only the cluster ID; older list rows still
        work; without an ID the merged catalogue is matched by RA/Dec."""
        raw = point.get("customdata") if isinstance(point, dict) else None
        if isinstance(raw, dict):
            raw = [raw[k] for k in sorted(raw, key=int)]
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return [None, None, None, raw]
        if isinstance(raw, (list, tuple)):
            return list(raw)
        return []

    def _context_menu_record(self, payload, algorithm):
        """Merged record of the cluster a right-click menu tag names (payload point)."""
        point = (payload or {}).get("point") if isinstance(payload, dict) else None
        if not isinstance(point, dict) or point.get("x") is None or point.get("y") is None:
            return None
        point = dict(point, customdata=self._cluster_click_row(point))
        record, _note = self._resolve_merged_record_for_click(point, algorithm)
        return record

    @staticmethod
    def _tag_from_trigger(trigger_id, selected_tag):
        """Quick-tag buttons carry their own tag; the panel button uses the select."""
        quick = {
            "tab-quick-tag-good": "good",
            "tab-quick-tag-bad": "bad",
            "tab-quick-tag-dubious": "dubious",
        }
        return quick.get(trigger_id, selected_tag)

    @staticmethod
    def _richness_text(record, estimate):
        """'12.34 (flag 0)' for RICHNESS_<estimate>, or 'N/A'."""
        if not record:
            return "N/A"
        value = record.get(f"RICHNESS_{estimate}")
        flag = record.get(f"FLAG_QUALITY_{estimate}")
        try:
            value = float(value)
        except (TypeError, ValueError):
            return "N/A"
        if value != value:  # NaN
            return "N/A"
        text = f"{value:.2f}"
        if flag is not None:
            try:
                text += f" (flag {int(flag)})"
            except (TypeError, ValueError):
                pass
        return text

    # Counterparts listed per cluster catalog in the card; the rest are counted
    COUNTERPARTS_SHOWN = 5

    @staticmethod
    def _counterpart_text(spec, row) -> str:
        """'SPT-CL J0337-5046, z 0.750, 0.50′, Δz/(1+z) 0.006, mass 3.74 [1e+14solMass]'."""

        def number(role):
            try:
                value = float(row[role]) if role in row.index else float("nan")
            except (TypeError, ValueError):
                return None
            return value if np.isfinite(value) else None

        name = row["SOURCE_ID"] if "SOURCE_ID" in row.index else f"#{row.name}"
        parts = [str(name)]
        if number("Z") is not None:
            parts.append(f"z {number('Z'):.3f}")
        parts.append(f"{row['SEP_ARCMIN']:.2f}′")
        dz = number("DZ")
        parts.append(f"Δz/(1+z) {dz:.3f}" if dz is not None else "by position")
        for role, label in (("MASS", "mass"), ("RICHNESS", "richness"), ("SNR", "SNR")):
            value = number(role)
            if value is not None:
                unit = (spec.units or {}).get(role, "")
                parts.append(f"{label} {value:.3g}" + (f" [{unit}]" if unit else ""))
        return ", ".join(parts)

    def _counterparts_item(self, ra, dec, merged_record):
        """'Known counterparts' entry of the card: the clusters of every cluster catalog
        within its radius and Δz of this cluster ([] when there is no cluster catalog)."""
        registry = getattr(getattr(self, "trace_creator", None), "catalog_registry", None)
        specs = registry.with_capability("cluster_match") if registry is not None else []
        if not specs:
            return []
        try:
            z = float((merged_record or {}).get("Z_CLUSTER"))
        except (TypeError, ValueError):
            z = None
        if z is not None and not np.isfinite(z):
            z = None
        lines = []
        for spec in specs:
            catalog = registry.catalog(spec.id)
            if catalog is None:
                continue
            if not catalog.is_available():
                lines.append(html.Div(f"{spec.name}: {catalog.status}", className="control-help"))
                continue
            try:
                rows = counterparts(catalog, float(ra), float(dec), z)
            except Exception as e:
                logger.opt(exception=e).warning(f"Counterparts in '{spec.name}' failed: {e}")
                lines.append(
                    html.Div(f"{spec.name}: could not be searched", className="control-help")
                )
                continue
            if len(rows) == 0:
                lines.append(
                    html.Div(
                        f"{spec.name}: none within {spec.match_radius_arcmin:g}′",
                        className="control-help",
                    )
                )
                continue
            for _, row in rows.head(self.COUNTERPARTS_SHOWN).iterrows():
                lines.append(html.Div(f"{spec.name}: {self._counterpart_text(spec, row)}"))
            if len(rows) > self.COUNTERPARTS_SHOWN:
                more = len(rows) - self.COUNTERPARTS_SHOWN
                lines.append(html.Div(f"{spec.name}: +{more} more", className="control-help"))
        return [html.Dt("Known counterparts"), html.Dd(lines)]

    def _build_cluster_tab_content(
        self, ra, dec, snr_str, z_str, algorithm, merged_cluster_id, resolution_note,
        merged_record=None, tile=None,
    ):
        """Build the selected-cluster summary (shared by Plotly and Aladin clicks)."""
        is_number = isinstance(ra, (int, float)) and isinstance(dec, (int, float))
        coords = f"{ra:.5f}  {dec:.5f}" if is_number else f"{ra}  {dec}"

        def item(term, value):
            return [html.Dt(term), html.Dd(value)]

        return [
            html.Dl(
                item(
                    "RA, Dec (°)",
                    html.Span(
                        [
                            html.Span(coords, className="tool-coords"),
                            dcc.Clipboard(
                                content=coords,
                                title="Copy RA, Dec",
                                className="tool-copy",
                            ),
                        ]
                    ),
                )
                + item("Redshift z", z_str)
                + item("SNR", snr_str)
                + item("Algorithm", f"{algorithm}")
                + item(
                    "Merged ID",
                    str(merged_cluster_id) if merged_cluster_id is not None else "Not resolved",
                )
                + (item("CL tile", tile) if tile else [])
                + item("Richness ZP", self._richness_text(merged_record, "ZP"))
                + item("Richness RS", self._richness_text(merged_record, "RS"))
                + self._counterparts_item(ra, dec, merged_record),
                className="tool-facts",
            ),
            html.Small(resolution_note, className="control-help"),
        ]

    def _setup_selection_box_callback(self):
        """Setup clientside callback to overplot selected cluster as a square-open marker."""
        self.app.clientside_callback(
            """
            function(box_coords, figure) {
                if (!figure || !figure.data) return window.dash_clientside.no_update;

                var TRACE_NAME = "__selected_cluster__";
                var traces = figure.data.filter(function(t) { return t.name !== TRACE_NAME; });

                if (box_coords && box_coords.ra !== undefined) {
                    traces = traces.concat([{
                        type: "scatter",
                        x: [box_coords.ra],
                        y: [box_coords.dec],
                        mode: "markers",
                        marker: {
                            symbol: "square-open",
                            size: 18,
                            color: "yellow",
                            line: { color: "yellow", width: 2 }
                        },
                        name: TRACE_NAME,
                        showlegend: false,
                        hoverinfo: "skip"
                    }]);
                }

                var out = Object.assign({}, figure, { data: traces });
                // Keep the RA scale the map has now (it follows the Dec of the view; the
                // stored figure may still carry the render-time ratio)
                var host = document.getElementById("cluster-plot");
                var gd = host && (host.classList.contains("js-plotly-plot") ? host : host.querySelector(".js-plotly-plot"));
                var fx = gd && gd._fullLayout && gd._fullLayout.xaxis;
                if (fx && fx.scaleanchor === "y" && figure.layout && figure.layout.xaxis) {
                    out.layout = Object.assign({}, figure.layout, {
                        xaxis: Object.assign({}, figure.layout.xaxis, { scaleratio: fx.scaleratio })
                    });
                }
                return out;
            }
            """,
            Output("cluster-plot", "figure", allow_duplicate=True),
            Input("selected-cluster-box-coords", "data"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

    def _setup_tab_callbacks(self):
        """Setup tab switching and tab-specific callbacks"""

        # Tab content switching
        @self.app.callback(
            [
                Output("phz-tab-content", "style"),
                Output("cluster-tab-content", "style"),
            ],
            [Input("analysis-tabs", "active_tab")],
            prevent_initial_call=True,
        )
        def switch_tab_content(active_tab):
            """Switch between PHZ and cluster analysis tab content"""
            if active_tab == "phz-tab":
                return {"display": "block"}, {"display": "none"}
            elif active_tab == "cluster-tab":
                return {"display": "none"}, {"display": "block"}
            return dash.no_update, dash.no_update

        # Toggle tab options - only one collapse open at a time
        @self.app.callback(
            [
                Output("tab-cutout-options", "is_open"),
                Output("tab-catred-box-options", "is_open"),
                Output("tab-mask-cutout-options", "is_open"),
                Output("tab-tagging-options", "is_open"),
                Output("tab-cluster-members-options", "is_open"),
            ],
            [
                Input("tab-cutout-button", "n_clicks"),
                Input("tab-catred-box-button", "n_clicks"),
                Input("tab-mask-cutout-button", "n_clicks"),
                Input("tab-tag-panel-button", "n_clicks"),
                Input("tab-cluster-members-button", "n_clicks"),
            ],
            [
                State("tab-cutout-options", "is_open"),
                State("tab-catred-box-options", "is_open"),
                State("tab-mask-cutout-options", "is_open"),
                State("tab-tagging-options", "is_open"),
                State("tab-cluster-members-options", "is_open"),
            ],
            prevent_initial_call=True,
        )
        def toggle_tab_options(
            cutout_clicks, catred_clicks, mask_clicks, tagging_clicks, members_clicks,
            cutout_open, catred_open, mask_open, tagging_open, members_open,
        ):
            """Toggle tab options - only one collapse open at a time"""
            ctx = dash.callback_context
            if not ctx.triggered:
                return cutout_open, catred_open, mask_open, tagging_open, members_open

            button_id = ctx.triggered[0]["prop_id"].split(".")[0]

            if button_id == "tab-cutout-button":
                return not cutout_open, False, False, False, False
            elif button_id == "tab-catred-box-button":
                return False, not catred_open, False, False, False
            elif button_id == "tab-mask-cutout-button":
                return False, False, not mask_open, False, False
            elif button_id == "tab-tag-panel-button":
                return False, False, False, not tagging_open, False
            elif button_id == "tab-cluster-members-button":
                return False, False, False, False, not members_open

            return cutout_open, catred_open, mask_open, tagging_open, members_open

        # Handle tab action buttons
        @self.app.callback(
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("phz-pdf-plot", "figure", allow_duplicate=True),
                Output("cluster-analysis-results", "children"),
                Output("status-info", "children", allow_duplicate=True),
            ],
            [
                Input("tab-generate-cutout", "n_clicks"),
                Input("tab-view-catred-box", "n_clicks"),
                Input("tab-generate-mask-cutout", "n_clicks"),
            ],
            #
            [
                State("algorithm-dropdown", "value"),
                State("polygon-switch", "value"),
                State("mer-switch", "value"),
                State("aspect-ratio-switch", "value"),
                State("unmerged-clusters-switch", "value"),
                State("cltile-info-switch", "value"),
                #
                State("tab-cutout-size", "value"),
                State("tab-cutout-type", "value"),
                State("tab-cutout-opacity", "value"),
                State("tab-cutout-colorscale", "value"),
                #
                State("tab-catred-box-size", "value"),
                State("tab-catred-redshift-bin-width", "value"),
                State("tab-catred-mask-threshold", "value"),
                State("tab-catred-maglim", "value"),
                State("tab-catred-marker-size", "value"),
                State("tab-catred-marker-size-custom", "value"),
                State("tab-catred-marker-color-picker", "value"),
                #
                State("tab-mask-cutout-size", "value"),
                State("tab-mask-cutout-opacity", "value"),
                # Mask type and inverted come from the sidebar's HEALPix mask controls
                State("mask-type-selector", "value"),
                State("mask-binary-inverted-toggle", "value"),
                #
                State("catred-mode-switch", "value"),
                State("catred-threshold-slider", "value"),
                State("magnitude-limit-slider", "value"),
                State("cluster-plot", "relayoutData"),
                State("cluster-plot", "figure"),
                *FILTER_STATES,
                State("matching-clusters-switch", "value"),
                State("view-bounds-store", "data"),
            ],
            prevent_initial_call=True,
            background=True,
            running=[
                (
                    Output("tab-action-progress-container", "style"),
                    {"display": "block"},
                    {"display": "none"},
                ),
                (Output("tab-generate-cutout", "disabled"), True, False),
                (Output("tab-view-catred-box", "disabled"), True, False),
                (Output("tab-generate-mask-cutout", "disabled"), True, False),
            ],
            progress=[
                Output("tab-action-progress", "value"),
                Output("tab-action-label", "children"),
            ],
        )
        def handle_tab_actions(
            set_progress,
            cutout_clicks,
            catred_box_clicks,
            mask_cutout_clicks,
            algorithm,
            show_polygons,
            show_mer_tiles,
            free_aspect_ratio,
            show_unmerged_clusters,
            show_cltile_info,
            cutout_size,
            cutout_type,
            cutout_opacity,
            cutout_colorscale,
            catred_box_size,
            catred_redshift_bin_width,
            catred_mask_threshold,
            catred_maglim,
            catred_marker_size_option,
            catred_marker_size_custom,
            catred_marker_color,
            mask_cutout_size,
            mask_cutout_opacity,
            mask_type,
            mask_binary_inverted,
            catred_masked,
            threshold,
            maglim,
            relayout_data,
            current_figure,
            *filters_and_view,
        ):
            """Handle tab action button clicks"""
            # The sidebar's cluster filters (main_plot FILTER_STATES), the matching switch
            # and the culling window: the CATRED box redraws the clusters as a render would
            *filter_values, matching_clusters, view_store = filters_and_view
            set_progress((5, "Initializing..."))
            ctx = callback_context
            if not ctx.triggered:
                return dash.no_update, dash.no_update, dash.no_update, dash.no_update

            button_id = ctx.triggered[0]["prop_id"].split(".")[0]

            if not self.selected_cluster:
                return (
                    dash.no_update,
                    dash.no_update,
                    html.P("Select a cluster on the map first.", className="text-muted small"),
                    dash.no_update,
                )

            cluster = self.selected_cluster

            set_progress((20, f"Loading {algorithm} data..."))
            data = self.data_loader.load_data(select_algorithm=algorithm)
            set_progress((50, "Processing..."))

            if button_id == "tab-generate-cutout":
                # Analysis results for the tab
                results_content = dbc.Card(
                    [
                        dbc.CardHeader(
                            [
                                html.H6(
                                    [html.I(className="fas fa-crop me-2"), "Cutout Generation"],
                                    className="mb-0 text-primary",
                                )
                            ]
                        ),
                        dbc.CardBody(
                            [
                                html.P(
                                    [
                                        html.Strong("Target: "),
                                        f"RA {cluster['ra']:.3f}°, Dec {cluster['dec']:.3f}°",
                                        html.Br(),
                                        html.Strong("Size: "),
                                        f"{cutout_size} arcmin",
                                        html.Br(),
                                        html.Strong("Type: "),
                                        cutout_type.title(),
                                        html.Br(),
                                        html.Strong("Status: "),
                                        html.Span("In Progress...", className="text-info"),
                                    ]
                                )
                            ]
                        ),
                    ]
                )

                clickdata = {
                    "cluster_ra": cluster["ra"],
                    "cluster_dec": cluster["dec"],
                    "cutout_size": cutout_size,  # cutout size in arcmin
                    "cutout_type": cutout_type,
                    #  'cutout_opacity': cutout_opacity,
                    #  'cutout_colorscale': cutout_colorscale,
                    "nclicks": cutout_clicks,
                }

                if cutout_type == "mermosaic":
                    if self.mosaic_handler:
                        set_progress((65, "Fetching mosaic cutout tiles..."))
                        mosaic_cutout_trace = self.mosaic_handler.create_mosaic_cutout_trace(
                            data=data,
                            clickdata=clickdata,
                            opacity=cutout_opacity,
                            colorscale=cutout_colorscale,
                        )

                        if mosaic_cutout_trace:
                            # Add mosaic traces to current figure with proper layering
                            if current_figure and "data" in current_figure:
                                # Remove existing mosaic cutout traces, then categorize and reassemble
                                existing_traces = [
                                    trace
                                    for trace in current_figure["data"]
                                    if not (trace.get("name", "").startswith("MER-Mosaic cutout"))
                                ]

                                # Categorize all remaining traces by type
                                categorized: dict[TraceType, list] = {tt: [] for tt in TraceType}
                                uncategorized: list[Any] = []

                                for trace in existing_traces:
                                    classified = TraceRegistry.classify_trace(trace)

                                    if classified in categorized:
                                        categorized[classified].append(trace)
                                    else:
                                        uncategorized.append(trace)

                                # Insert new mosaic cutout into MOSAIC bucket
                                categorized[TraceType.MOSAIC].append(mosaic_cutout_trace)

                                # Reassemble in layer order
                                current_figure["data"] = TraceRegistry.assemble_in_layer_order(categorized)

                                logger.debug("Added mosaic cutout trace")
                            else:
                                logger.warning("No current figure data to update")
                        else:
                            logger.info("No mosaic image found for this cluster's cutout")
                    else:
                        logger.warning("No mosaic handler available")

                # if self.figure_manager:
                #     fig = self.figure_manager.create_figure(traces, algorithm, free_aspect_ratio)
                # else:
                #     fig = self._create_fallback_figure(traces, algorithm, free_aspect_ratio)

                # # Preserve zoom state
                # if self.figure_manager:
                #     self.figure_manager.preserve_zoom_state(fig, relayout_data)
                # else:
                #     self._preserve_zoom_state_fallback(fig, relayout_data)

                empty_phz_fig = self._create_empty_phz_plot()

                # Status message
                status_msg = dbc.Alert(
                    [
                        html.H6("🔬 Cutout generated", className="mb-2"),
                        html.P(
                            f"📍 RA {cluster['ra']:.3f}°, Dec {cluster['dec']:.3f}° | 📏 {cutout_size} arcmin"
                        ),
                    ],
                    color="info",
                )

                logger.info(
                    f"Tab cutout: RA={cluster['ra']:.3f}°, Dec={cluster['dec']:.3f}°, size={cutout_size}, type={cutout_type}"
                )
                return current_figure, empty_phz_fig, results_content, status_msg

            elif button_id == "tab-view-catred-box":
                results_content = dbc.Card(
                    [
                        dbc.CardHeader(
                            [
                                html.H6(
                                    [
                                        html.I(className="fas fa-magnifying-glass me-2"),
                                        "CATRED Box View",
                                    ],
                                    className="mb-0 text-primary",
                                )
                            ]
                        ),
                        dbc.CardBody(
                            [
                                html.P(
                                    [
                                        html.Strong("Target: "),
                                        f"RA {cluster['ra']:.3f}°, Dec {cluster['dec']:.3f}°",
                                        html.Br(),
                                        html.Strong("Box Size: "),
                                        f"{catred_box_size} arcmin",
                                        html.Br(),
                                        html.Strong("Redshift Bin Width: "),
                                        f"{catred_redshift_bin_width}",
                                        html.Br(),
                                        html.Strong("Status: "),
                                        html.Span("Loading CATRED Box...", className="text-info"),
                                    ]
                                )
                            ]
                        ),
                    ]
                )

                # Cluster filters as in a render; the box uses the same redshift range
                filter_kw = MainPlotCallbacks._resolve_filter_kwargs(*filter_values)
                redshift_lower = filter_kw["z_threshold_lower"]
                redshift_upper = filter_kw["z_threshold_upper"]

                logger.debug(f"catred_redshift_bin_width received: {catred_redshift_bin_width!r}")
                
                # Extract existing traces to preserve across re-render
                _preserved = TraceRegistry.extract_traces(
                    current_figure,
                    {
                        TraceType.CATRED,
                        TraceType.MOSAIC,
                        TraceType.MASK_OVERLAY,
                        TraceType.MEMBERS,
                        TraceType.GALAXY_CATALOG,
                        TraceType.CATALOG_MATCH,
                    },
                )
                existing_catred_traces = _preserved[TraceType.CATRED]
                existing_mosaic_traces = _preserved[TraceType.MOSAIC]
                existing_mask_overlay_traces = _preserved[TraceType.MASK_OVERLAY]
                members_traces = _preserved[TraceType.MEMBERS]
                existing_catalog_traces = _preserved[TraceType.GALAXY_CATALOG]
                existing_catalog_match_traces = _preserved[TraceType.CATALOG_MATCH]

                # Load CATRED Box data
                box_params = self.catred_handler._extract_box_data_from_cluster_click(
                    click_data={
                        "ra": cluster["ra"],
                        "dec": cluster["dec"],
                        "redshift": cluster["redshift"],
                        "redshift_lim_lower": redshift_lower,
                        "redshift_lim_upper": redshift_upper,
                        "catred_box_size": (catred_box_size or 2.0) / 60,  # Convert arcmin to degrees; default 2 arcmin
                        "catred_redshift_bin_width": catred_redshift_bin_width,
                        "trace_marker": {
                            "size_option": catred_marker_size_option,  # 'set_size_custom' or 'set_size_kron'
                            "size_custom_value": catred_marker_size_custom,
                            "color": catred_marker_color,
                        },
                    }
                )

                # data = self.data_loader.load_data(select_algorithm=algorithm)
                set_progress((65, "Loading CATRED box data..."))
                catred_box_data = self.catred_handler.load_catred_data_clusterbox(
                    box=box_params, data=data, threshold=catred_mask_threshold, maglim=catred_maglim
                )

                set_progress((80, "Building figure..."))
                traces: List[Any] = []
                if self.trace_creator:
                    traces = self.trace_creator.create_traces(
                        data,
                        show_polygons,
                        show_mer_tiles,
                        relayout_data,
                        catred_masked,
                        catred_box_data=catred_box_data,
                        # CATRED loaded from the sidebar stays; a new box replaces the old box
                        existing_catred_traces=[
                            t
                            for t in existing_catred_traces
                            if "Boxed" not in (getattr(t, "name", None) or "")
                        ],
                        existing_mosaic_traces=existing_mosaic_traces,
                        existing_mask_overlay_traces=existing_mask_overlay_traces,
                        existing_catalog_traces=existing_catalog_traces,
                        existing_catalog_match_traces=existing_catalog_match_traces,
                        threshold=catred_mask_threshold,
                        show_unmerged_clusters=show_unmerged_clusters,
                        show_cltile_info=show_cltile_info,
                        matching_clusters=matching_clusters,
                        view_bounds=cull_settings(self.trace_creator, data, view_store)[0],
                        **filter_kw,
                    )

                if self.figure_manager:
                    fig = self.figure_manager.create_figure(traces, algorithm, free_aspect_ratio)
                else:
                    fig = self._create_fallback_figure(traces, algorithm, free_aspect_ratio)

                # Preserve zoom state
                if self.figure_manager:
                    self.figure_manager.preserve_zoom_state(fig, relayout_data)
                else:
                    self._preserve_zoom_state_fallback(fig, relayout_data)

                # Re-inject mosaic layout.images from the previous figure.
                # Mosaics are stored in fig.layout.images (not fig.data), so
                # _extract_existing_mosaic_traces cannot see them.  Copy them
                # directly from the current figure's layout before returning.
                if current_figure and isinstance(current_figure, dict):
                    prev_images = (
                        current_figure.get("layout", {}).get("images") or []
                    )
                    mosaic_images = [
                        img for img in prev_images
                        if isinstance(img, dict) and img.get("name", "").startswith("Mosaic")
                    ]
                    if mosaic_images:
                        existing_layout_images = list(
                            # fig.layout.images or []
                            fig.to_plotly_json().get("layout", {}).get("images", []) or []
                        )
                        fig.update_layout(images=existing_layout_images + mosaic_images)
                        logger.debug(f"Re-injected {len(mosaic_images)} mosaic layout images after CATRED box rebuild")

                # Re-inject Members traces dropped by the full figure rebuild
                for t in members_traces:
                    fig.add_trace(t)
                if members_traces:
                    logger.debug(f"Re-injected {len(members_traces)} Members trace(s) after CATRED box rebuild")

                empty_phz_fig = self._create_empty_phz_plot()

                status_msg = dbc.Alert(
                    [
                        html.H6("🖼️ CATRED Box loaded", className="mb-2"),
                        html.P(f"📍 RA {cluster['ra']:.3f}°, Dec {cluster['dec']:.3f}°"),
                    ],
                    color="primary",
                )

                return fig, empty_phz_fig, results_content, status_msg

            elif button_id == "tab-generate-mask-cutout":
                results_content = dbc.Card(
                    [
                        dbc.CardHeader(
                            [
                                html.H6(
                                    [
                                        html.I(className="fas fa-layer-group me-2"),
                                        "Healpix Mask Cutout",
                                    ],
                                    className="mb-0 text-success",
                                )
                            ]
                        ),
                        dbc.CardBody(
                            [
                                html.P(
                                    [
                                        html.Strong("Current z: "),
                                        f"{cluster['redshift']:.3f}",
                                        html.Br(),
                                        html.Strong("SNR: "),
                                        f"{cluster['snr']:.3f}",
                                        html.Br(),
                                        html.Strong("Status: "),
                                        html.Span("Analysis Complete", className="text-success"),
                                    ]
                                )
                            ]
                        ),
                    ]
                )

                clickdata = {
                    "cluster_ra": cluster["ra"],
                    "cluster_dec": cluster["dec"],
                    "mask_cutout_size": mask_cutout_size,  # cutout size in arcmin
                    #  'mask_cutout_opacity': cutout_opacity,
                    "nclicks": cutout_clicks,
                }

                set_progress((65, "Creating mask overlay..."))
                if not self.mosaic_handler:
                    logger.warning("No mosaic handler available")
                elif not (current_figure and "data" in current_figure):
                    logger.warning("No current figure data to update")
                else:
                    # Same mechanism as the sidebar's viewport mask, over a box
                    # around the cluster; its own layer (CUTOUT_MASK_PREFIX names)
                    mask_cutout_traces = self.mosaic_handler.create_mask_overlay_cutout_trace(
                        data,
                        clickdata,
                        opacity=mask_cutout_opacity if mask_cutout_opacity is not None else 0.3,
                        mask_type=mask_type or "corrected",
                        binary_inverted=bool(mask_binary_inverted),
                    )
                    if mask_cutout_traces:
                        categorized: dict[TraceType, list] = {tt: [] for tt in TraceType}
                        for trace in current_figure["data"]:
                            if trace.get("name", "").startswith(CUTOUT_MASK_PREFIX):
                                continue  # replaced by the new cutout
                            classified = TraceRegistry.classify_trace(trace)
                            categorized.setdefault(classified, []).append(trace)
                        categorized[TraceType.MASK_OVERLAY].extend(mask_cutout_traces)
                        current_figure["data"] = TraceRegistry.assemble_in_layer_order(categorized)
                        logger.debug(f"Added {len(mask_cutout_traces)} mask cutout traces")
                    else:
                        logger.info("No mask overlay found for the selected cluster")

                empty_phz_fig = self._create_empty_phz_plot()

                status_msg = dbc.Alert(
                    [
                        html.H6("🗺️ Healpix Mask Cutout Complete", className="mb-2"),
                        html.P(f"🎯 z={cluster['redshift']:.2f} | SNR={cluster['snr']:.2f}"),
                    ],
                    color="success",
                )

                return current_figure, empty_phz_fig, results_content, status_msg

            return dash.no_update, dash.no_update, dash.no_update, dash.no_update

    def _setup_cluster_tagging_callbacks(self):
        """Setup callbacks for cluster candidate tagging and CSV save workflow."""

        @self.app.callback(
            Output("tag-panel-cluster-preview", "children"),
            [Input("selected-cluster-merged-record", "data")],
            prevent_initial_call=True,
        )
        def update_tag_panel_preview(record):
            if record is None:
                return html.Small("No cluster selected.", className="text-muted")
            cid = record.get("ID_UNIQUE_CLUSTER", "?")
            ra = record.get("RIGHT_ASCENSION_CLUSTER", "?")
            dec = record.get("DECLINATION_CLUSTER", "?")
            snr = record.get("SNR_CLUSTER", "?")
            z = record.get("Z_CLUSTER", "?")
            try:
                ra = f"{float(ra):.3f}°"
                dec = f"{float(dec):.3f}°"
                snr = f"{float(snr):.2f}"
                z = f"{float(z):.2f}"
            except (TypeError, ValueError):
                pass
            return html.Div([
                html.Span("Tagging: ", className="fw-bold text-warning me-1"),
                html.Span(f"ID {cid}", className="fw-bold me-2"),
                html.Span(f"RA {ra}  Dec {dec}", className="me-2 text-muted"),
                html.Span(f"SNR {snr}  z {z}", className="text-muted"),
            ])

        @self.app.callback(
            [
                Output("tagged-clusters-store", "data"),
                Output("tagged-clusters-summary", "children"),
                Output("status-info", "children", allow_duplicate=True),
                Output("tag-quick-status", "children"),
            ],
            [
                Input("tab-tag-button", "n_clicks"),
                Input("tab-quick-tag-good", "n_clicks"),
                Input("tab-quick-tag-bad", "n_clicks"),
                Input("tab-quick-tag-dubious", "n_clicks"),
                Input("cluster-context-tag", "data"),
            ],
            [
                State("tab-tag-value", "value"),
                State("tab-tag-dataset-label", "value"),
                State("selected-cluster-merged-record", "data"),
                State("tagged-clusters-store", "data"),
                State("algorithm-dropdown", "value"),
            ],
            prevent_initial_call=True,
        )
        def tag_selected_cluster(
            tag_clicks, good_clicks, bad_clicks, dubious_clicks, context_tag,
            selected_tag, dataset_label, selected_record, tagged_rows, algorithm=None,
        ):
            """Tag the selected merged cluster as good/bad/dubious, or remove its tag.

            The quick-tag buttons (and their G/B/D keys) carry the tag themselves and
            toggle: pressing the cluster's current tag again removes it. "Add / update
            tag" uses the panel's dropdown, where "None" removes the tag. The right-click
            menu on a map cluster names the cluster and the tag itself (no toggle); its
            cluster is resolved here, not read from the selection, which may still be
            updating.
            """
            ctx = callback_context
            if not ctx.triggered or not ctx.triggered[0]["value"]:
                return dash.no_update, dash.no_update, dash.no_update, dash.no_update
            trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]
            if trigger_id == "cluster-context-tag":
                selected_record = self._context_menu_record(context_tag, algorithm)
                selected_tag = (context_tag or {}).get("tag")
            tagged_rows = tagged_rows if isinstance(tagged_rows, list) else []
            current_tag = self._current_tag(tagged_rows, selected_record)
            selected_tag = self._resolve_tag_action(trigger_id, selected_tag, current_tag)

            if selected_record is None:
                message = "No merged cluster was resolved for this click, so it can't be tagged."
                return (
                    dash.no_update,
                    dash.no_update,
                    dbc.Alert(message, color="warning"),
                    message,
                )

            cluster_id = selected_record.get("ID_UNIQUE_CLUSTER", "unknown")
            if selected_tag == "none":
                if current_tag is None:
                    message = f"Cluster {cluster_id} has no tag."
                    return dash.no_update, dash.no_update, dash.no_update, message
                updated_rows = self._remove_tagged_row(tagged_rows, selected_record)
                message = f"Tag removed from cluster {cluster_id}."
                return (
                    updated_rows,
                    self._build_tagged_summary(updated_rows),
                    dbc.Alert(message, color="secondary"),
                    message,
                )

            if selected_tag not in {"good", "bad", "dubious"}:
                message = "Choose Good, Bad, Dubious or None."
                return dash.no_update, dash.no_update, dbc.Alert(message, color="warning"), message

            updated_record = dict(selected_record)
            updated_record["cluster_tag"] = selected_tag
            updated_record["dataset_label"] = (dataset_label or "").strip().lower()
            updated_rows = self._upsert_tagged_rows(tagged_rows, updated_record)

            cluster_id = updated_record.get("ID_UNIQUE_CLUSTER", "unknown")
            message = f"Cluster {cluster_id} tagged {selected_tag}."
            return (
                updated_rows,
                self._build_tagged_summary(updated_rows),
                dbc.Alert(message, color="success"),
                message,
            )

        # Tag button stays disabled only if the dropdown is somehow empty ("None" removes a tag)
        self.app.clientside_callback(
            """
            function(value) { return !value; }
            """,
            Output("tab-tag-button", "disabled"),
            Input("tab-tag-value", "value"),
        )

        # G / B / D tag the selected cluster unless the user is typing in a field
        self.app.clientside_callback(
            """
            function(style) {
                if (!window.cvQuickTagKeys) {
                    window.cvQuickTagKeys = true;
                    document.addEventListener('keydown', function(event) {
                        if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) { return; }
                        var target = event.target;
                        var tag = target && target.tagName;
                        if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' ||
                            (target && target.isContentEditable)) { return; }
                        var panel = document.getElementById('cluster-selected-content');
                        if (!panel || panel.offsetParent === null) { return; }
                        var ids = {g: 'tab-quick-tag-good', b: 'tab-quick-tag-bad', d: 'tab-quick-tag-dubious'};
                        var id = ids[(event.key || '').toLowerCase()];
                        if (!id) { return; }
                        var button = document.getElementById(id);
                        if (button && !button.disabled) { event.preventDefault(); button.click(); }
                    });
                }
                return window.dash_clientside.no_update;
            }
            """,
            Output("quick-tag-keys", "children"),
            Input("cluster-selected-content", "style"),
        )

        # Deselect: back to the empty state and remove the selection marker
        self.app.clientside_callback(
            """
            function(n, figure) {
                var NO = window.dash_clientside.no_update;
                if (!n) { return [NO, NO, NO, NO, NO, NO]; }
                var fig = NO;
                if (figure && figure.data) {
                    fig = Object.assign({}, figure, {
                        data: figure.data.filter(function(t) { return t.name !== '__selected_cluster__'; })
                    });
                }
                return [{display: 'block'}, {display: 'none'}, null, null, fig, ''];
            }
            """,
            [
                Output("cluster-no-selection", "style", allow_duplicate=True),
                Output("cluster-selected-content", "style", allow_duplicate=True),
                Output("selected-cluster-merged-record", "data", allow_duplicate=True),
                Output("selected-cluster-box-coords", "data", allow_duplicate=True),
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tag-quick-status", "children", allow_duplicate=True),
            ],
            Input("cluster-deselect-button", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        @self.app.callback(
            [
                Output("tagged-clusters-save-conflict-modal", "is_open"),
                Output("tagged-clusters-pending-save", "data"),
                Output("tagged-clusters-save-conflict-message", "children"),
                Output("status-info", "children", allow_duplicate=True),
            ],
            [
                Input("tab-save-tagged-clusters-button", "n_clicks"),
                Input("tagged-clusters-overwrite-button", "n_clicks"),
                Input("tagged-clusters-save-suffix-button", "n_clicks"),
                Input("tagged-clusters-append-button", "n_clicks"),
                Input("tagged-clusters-cancel-save-button", "n_clicks"),
            ],
            [
                State("tagged-clusters-output-path", "value"),
                State("tagged-clusters-store", "data"),
                State("tagged-clusters-pending-save", "data"),
            ],
            prevent_initial_call=True,
        )
        def save_tagged_clusters(
            save_clicks,
            overwrite_clicks,
            suffix_clicks,
            append_clicks,
            cancel_clicks,
            output_path,
            tagged_rows,
            pending_save,
        ):
            """Save tagged merged-catalog rows with overwrite/suffix/append behavior."""
            ctx = callback_context
            if not ctx.triggered:
                return dash.no_update, dash.no_update, dash.no_update, dash.no_update

            trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]
            tagged_rows = tagged_rows if isinstance(tagged_rows, list) else []

            if trigger_id == "tab-save-tagged-clusters-button":
                if not tagged_rows:
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert("⚠️ No tagged clusters to save.", color="warning"),
                    )

                resolved_path = os.path.expanduser((output_path or "").strip())
                if not resolved_path:
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert("⚠️ Enter a valid CSV output path.", color="warning"),
                    )

                if os.path.exists(resolved_path):
                    return (
                        True,
                        {"path": resolved_path},
                        html.Small(f"Existing file: {resolved_path}", className="text-muted"),
                        dbc.Alert("⚠️ File exists. Choose overwrite, suffix, or append.", color="warning"),
                    )

                _, total_rows = self._write_tagged_rows_to_csv(
                    resolved_path, tagged_rows, mode="overwrite"
                )
                return (
                    False,
                    None,
                    "",
                    dbc.Alert(
                        f"✅ Saved {total_rows} tagged clusters to {resolved_path}",
                        color="success",
                    ),
                )

            if trigger_id == "tagged-clusters-cancel-save-button":
                return False, None, "", dbc.Alert("Save cancelled.", color="secondary")

            if trigger_id in {
                "tagged-clusters-overwrite-button",
                "tagged-clusters-save-suffix-button",
                "tagged-clusters-append-button",
            }:
                pending_path = (
                    pending_save.get("path")
                    if isinstance(pending_save, dict)
                    else os.path.expanduser((output_path or "").strip())
                )
                if not pending_path:
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert("⚠️ Missing pending save path.", color="warning"),
                    )

                if trigger_id == "tagged-clusters-overwrite-button":
                    _, total_rows = self._write_tagged_rows_to_csv(
                        pending_path, tagged_rows, mode="overwrite"
                    )
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert(
                            f"✅ Overwrote {pending_path} with {total_rows} tagged rows.",
                            color="success",
                        ),
                    )

                if trigger_id == "tagged-clusters-save-suffix-button":
                    suffixed_path = self._get_suffixed_output_path(pending_path)
                    _, total_rows = self._write_tagged_rows_to_csv(
                        suffixed_path, tagged_rows, mode="overwrite"
                    )
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert(
                            f"✅ Saved {total_rows} tagged rows to {suffixed_path}",
                            color="success",
                        ),
                    )

                if trigger_id == "tagged-clusters-append-button":
                    appended_rows, total_rows = self._write_tagged_rows_to_csv(
                        pending_path, tagged_rows, mode="append"
                    )
                    return (
                        False,
                        None,
                        "",
                        dbc.Alert(
                            f"✅ Appended {appended_rows} rows into {pending_path} (total: {total_rows}).",
                            color="success",
                        ),
                    )

            return dash.no_update, dash.no_update, dash.no_update, dash.no_update

    def _resolve_merged_record_for_click(
        self, point: Dict[str, Any], algorithm: str
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Resolve a clicked plot point to a row in data_detcluster_mergedcat."""
        try:
            data = self.data_loader.load_data(select_algorithm=algorithm)
        except Exception as exc:
            return None, f"Failed to load merged catalog: {exc}"

        merged_catalog = data.get("data_detcluster_mergedcat") if isinstance(data, dict) else None
        if merged_catalog is None or len(merged_catalog) == 0:
            return None, "Merged catalog unavailable."

        customdata = point.get("customdata", [])
        if not isinstance(customdata, (list, tuple, np.ndarray)):
            customdata = [customdata]

        if len(customdata) >= 4:
            by_id = self._find_merged_record_by_cluster_id(merged_catalog, customdata[3])
            if by_id is not None:
                return by_id, f"Resolved from ID_UNIQUE_CLUSTER={by_id.get('ID_UNIQUE_CLUSTER')}"

        record, distance_arcsec = self._match_merged_record_by_proximity(
            merged_catalog,
            ra=point.get("x"),
            dec=point.get("y"),
            snr=customdata[0] if len(customdata) > 0 else None,
            redshift=customdata[1] if len(customdata) > 1 else None,
            det_code=customdata[2] if len(customdata) > 2 else None,
        )
        if record is None:
            return None, "Could not resolve merged row for selected point."

        confidence = "high" if distance_arcsec <= 5.0 else "low"
        return (
            record,
            f"Resolved by nearest RA/Dec + SNR/z ({distance_arcsec:.2f} arcsec, confidence: {confidence}).",
        )

    def _find_merged_record_by_cluster_id(
        self, merged_catalog: np.ndarray, cluster_id: Any
    ) -> Optional[Dict[str, Any]]:
        """Find merged row by ID_UNIQUE_CLUSTER."""
        if "ID_UNIQUE_CLUSTER" not in merged_catalog.dtype.names:
            return None
        try:
            cluster_id_int = int(cluster_id)
        except (TypeError, ValueError):
            return None

        matches = merged_catalog[merged_catalog["ID_UNIQUE_CLUSTER"] == cluster_id_int]
        if len(matches) == 0:
            return None
        return self._structured_row_to_dict(matches[0])

    def _match_merged_record_by_proximity(
        self,
        merged_catalog: np.ndarray,
        ra: Any,
        dec: Any,
        snr: Any,
        redshift: Any,
        det_code: Any,
    ) -> Tuple[Optional[Dict[str, Any]], float]:
        """Match click coordinates to merged rows using RA/Dec and property tie-breakers."""
        try:
            ra_val = float(ra)
            dec_val = float(dec)
        except (TypeError, ValueError):
            return None, float("inf")

        candidates = merged_catalog
        if "DET_CODE_NB" in merged_catalog.dtype.names:
            try:
                det_code_int = int(det_code)
                det_filtered = merged_catalog[merged_catalog["DET_CODE_NB"] == det_code_int]
                if len(det_filtered) > 0:
                    candidates = det_filtered
            except (TypeError, ValueError):
                pass

        if len(candidates) == 0:
            return None, float("inf")

        ra_arr = np.asarray(candidates["RIGHT_ASCENSION_CLUSTER"], dtype=float)
        dec_arr = np.asarray(candidates["DECLINATION_CLUSTER"], dtype=float)
        dist_deg = np.sqrt((ra_arr - ra_val) ** 2 + (dec_arr - dec_val) ** 2)

        try:
            snr_val = float(snr)
            snr_diff = np.abs(np.asarray(candidates["SNR_CLUSTER"], dtype=float) - snr_val)
        except (TypeError, ValueError):
            snr_diff = np.zeros(len(candidates), dtype=float)

        try:
            z_val = float(redshift)
            z_diff = np.abs(np.asarray(candidates["Z_CLUSTER"], dtype=float) - z_val)
        except (TypeError, ValueError):
            z_diff = np.zeros(len(candidates), dtype=float)

        best_index = int(np.lexsort((z_diff, snr_diff, dist_deg))[0])
        best_row = candidates[best_index]
        return self._structured_row_to_dict(best_row), float(dist_deg[best_index] * 3600.0)

    def _structured_row_to_dict(self, row: Any) -> Dict[str, Any]:
        """Convert numpy structured-array row to plain Python dict."""
        row_dict: Dict[str, Any] = {}
        for field_name in row.dtype.names:
            value = row[field_name]
            if isinstance(value, np.generic):
                value = value.item()
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="ignore")
            row_dict[field_name] = value
        return row_dict

    def _record_identity(self, record: Dict[str, Any]) -> Tuple[Any, Any, Any, Any]:
        """Build identity key for upsert behavior in tagged cluster store."""
        if record.get("ID_UNIQUE_CLUSTER") is not None:
            return ("id", record.get("ID_UNIQUE_CLUSTER"), None, None)
        return (
            "coords",
            record.get("RIGHT_ASCENSION_CLUSTER"),
            record.get("DECLINATION_CLUSTER"),
            record.get("SNR_CLUSTER"),
        )

    def _upsert_tagged_rows(
        self, tagged_rows: List[Dict[str, Any]], updated_record: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Insert/replace tagged row by identity key."""
        target_key = self._record_identity(updated_record)
        updated_rows: List[Dict[str, Any]] = []
        replaced = False

        for row in tagged_rows:
            if self._record_identity(row) == target_key:
                updated_rows.append(updated_record)
                replaced = True
            else:
                updated_rows.append(row)

        if not replaced:
            updated_rows.append(updated_record)
        return updated_rows

    def _build_tagged_summary(self, tagged_rows: List[Dict[str, Any]]):
        """Build summary UI for current tagged rows in session."""
        if not tagged_rows:
            return html.Small("No tagged clusters yet.", className="text-muted")

        counts = {"good": 0, "bad": 0, "dubious": 0}
        for row in tagged_rows:
            tag_value = row.get("cluster_tag")
            if tag_value in counts:
                counts[tag_value] += 1

        return html.Div(
            [
                html.Strong(f"Tagged clusters: {len(tagged_rows)}"),
                html.Div(
                    f"good={counts['good']}, bad={counts['bad']}, dubious={counts['dubious']}",
                    className="small text-muted",
                ),
            ]
        )

    def _reorder_tag_column(self, df: pd.DataFrame) -> pd.DataFrame:
        """Place cluster_tag and dataset_label immediately after ID_UNIQUE_CLUSTER when present."""
        df = df.copy()
        if "cluster_tag" not in df.columns:
            df["cluster_tag"] = ""
        if "dataset_label" not in df.columns:
            df["dataset_label"] = ""

        tag_cols = ["cluster_tag", "dataset_label"]
        cols = [col for col in df.columns if col not in tag_cols]
        if "ID_UNIQUE_CLUSTER" in cols:
            insert_at = cols.index("ID_UNIQUE_CLUSTER") + 1
            for i, tc in enumerate(tag_cols):
                cols.insert(insert_at + i, tc)
        else:
            cols.extend(tag_cols)
        return df[cols]

    def _rows_to_tagged_dataframe(self, tagged_rows: List[Dict[str, Any]]) -> pd.DataFrame:
        """Convert tagged row dictionaries to dataframe with required column order."""
        if not tagged_rows:
            return pd.DataFrame()
        df = pd.DataFrame(tagged_rows)
        return self._reorder_tag_column(df)

    def _merge_tagged_dataframes(self, existing_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
        """Append new tagged rows, replacing duplicates by (ID_UNIQUE_CLUSTER, dataset_label)."""
        existing_df = self._reorder_tag_column(existing_df)
        new_df = self._reorder_tag_column(new_df)

        all_cols: List[str] = list(existing_df.columns)
        for col in new_df.columns:
            if col not in all_cols:
                all_cols.append(col)

        existing_df = existing_df.reindex(columns=all_cols)
        new_df = new_df.reindex(columns=all_cols)

        has_id = "ID_UNIQUE_CLUSTER" in existing_df.columns and "ID_UNIQUE_CLUSTER" in new_df.columns
        has_label = "dataset_label" in existing_df.columns and "dataset_label" in new_df.columns

        if has_id:
            existing_ids = pd.to_numeric(existing_df["ID_UNIQUE_CLUSTER"], errors="coerce")
            new_ids = pd.to_numeric(new_df["ID_UNIQUE_CLUSTER"], errors="coerce")

            if has_label:
                new_keys = set(
                    zip(new_ids.dropna().astype(int), new_df.loc[new_ids.notna(), "dataset_label"].fillna(""))
                )
                existing_keys = list(
                    zip(existing_ids.fillna(-1).astype(int), existing_df["dataset_label"].fillna(""))
                )
                keep_mask = [key not in new_keys for key in existing_keys]
                existing_df = existing_df[keep_mask]
            else:
                existing_df = existing_df[~existing_ids.isin(new_ids.dropna())]

        merged_df = pd.concat([existing_df, new_df], ignore_index=True)
        return self._reorder_tag_column(merged_df)

    def _get_suffixed_output_path(self, output_path: str) -> str:
        """Generate next available suffixed output path."""
        root, ext = os.path.splitext(output_path)
        if not ext:
            ext = ".csv"
        suffix = 1
        while True:
            candidate = f"{root}_{suffix}{ext}"
            if not os.path.exists(candidate):
                return candidate
            suffix += 1

    def _write_tagged_rows_to_csv(
        self, output_path: str, tagged_rows: List[Dict[str, Any]], mode: str
    ) -> Tuple[int, int]:
        """Write tagged rows to CSV and return (written_rows, final_total_rows)."""
        tagged_df = self._rows_to_tagged_dataframe(tagged_rows)
        if tagged_df.empty:
            return 0, 0

        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        if mode == "append" and os.path.exists(output_path):
            existing_df = pd.read_csv(output_path)
            merged_df = self._merge_tagged_dataframes(existing_df, tagged_df)
            merged_df.to_csv(output_path, index=False)
            return len(tagged_df), len(merged_df)

        tagged_df.to_csv(output_path, index=False)
        return len(tagged_df), len(tagged_df)


    def _create_fallback_figure(
        self, 
        traces: list, 
        algorithm: str, 
        free_aspect_ratio: bool
    ) -> go.Figure:
        """Fallback figure creation method"""
        fig = go.Figure(traces)

        xaxis_config, yaxis_config = self.figure_manager._get_axis_config(
            free_aspect_ratio,
            dec_center=self.figure_manager._extract_dec_center(traces),
        )

        fig.update_layout(
            title=f"Cluster Detection Visualization - {algorithm}",
            xaxis_title="Right Ascension (degrees)",
            yaxis_title="Declination (degrees)",
            legend=MAP_LEGEND,
            hovermode="closest",
            margin=MAP_MARGIN,
            xaxis=xaxis_config,
            yaxis=yaxis_config,
            autosize=True,
        )

        return fig

    def _create_empty_phz_plot(self, message=PHZ_EMPTY_HINT):
        """Create empty PHZ_PDF plot with message"""
        empty_phz_fig = go.Figure()
        empty_phz_fig.update_layout(
            meta=PHZ_EMPTY_META,
            title="PHZ_PDF Plot",
            xaxis_title="Redshift",
            yaxis_title="Probability Density",
            margin=dict(l=40, r=20, t=40, b=40),
            showlegend=False,
            annotations=[
                dict(
                    text=wrap_hint(message),
                    xref="paper",
                    yref="paper",
                    x=0.5,
                    y=0.5,
                    xanchor="center",
                    yanchor="middle",
                    showarrow=False,
                    font=dict(size=14, color="gray"),
                )
            ],
        )
        return empty_phz_fig

    def _preserve_zoom_state_fallback(self, fig, relayout_data):
        """Fallback zoom state preservation method"""
        if relayout_data:
            if "xaxis.range[0]" in relayout_data and "xaxis.range[1]" in relayout_data:
                fig.update_xaxes(
                    range=[relayout_data["xaxis.range[0]"], relayout_data["xaxis.range[1]"]],
                    autorange=False,
                )
            elif "xaxis.range" in relayout_data:
                fig.update_xaxes(range=relayout_data["xaxis.range"], autorange=False)

            if "yaxis.range[0]" in relayout_data and "yaxis.range[1]" in relayout_data:
                fig.update_yaxes(
                    range=[relayout_data["yaxis.range[0]"], relayout_data["yaxis.range[1]"]]
                )
            elif "yaxis.range" in relayout_data:
                fig.update_yaxes(range=relayout_data["yaxis.range"])

    def _setup_parameter_sync_callbacks(self):
        """Setup callbacks to sync parameters between tab inputs and sliders"""

        # Bidirectional sync for magnitude limit
        @self.app.callback(
            [
                Output("magnitude-limit-slider", "value", allow_duplicate=True),
                Output("tab-catred-maglim", "value", allow_duplicate=True),
            ],
            [Input("magnitude-limit-slider", "value"), Input("tab-catred-maglim", "value")],
            prevent_initial_call=True,
        )
        def sync_magnitude_limit_bidirectional(slider_value, tab_value):
            """Bidirectionally sync magnitude limit between slider and tab input"""
            ctx = callback_context
            if not ctx.triggered:
                return dash.no_update, dash.no_update

            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0]

            if triggered_id == "magnitude-limit-slider" and slider_value is not None:
                # Slider changed, update tab input
                return dash.no_update, slider_value
            elif triggered_id == "tab-catred-maglim" and tab_value is not None:
                # Tab input changed, update slider
                return tab_value, dash.no_update

            return dash.no_update, dash.no_update

        # Bidirectional sync for threshold
        @self.app.callback(
            Output("tab-catred-mask-threshold", "value", allow_duplicate=True),
            [Input("catred-threshold-slider", "value")],
            prevent_initial_call=True,
        )
        def sync_threshold_slider_to_tab(slider_value):
            """Update tab input when threshold slider changes"""
            if slider_value is not None:
                return slider_value
            return dash.no_update

        @self.app.callback(
            Output("catred-threshold-slider", "value", allow_duplicate=True),
            [Input("tab-catred-mask-threshold", "value")],
            prevent_initial_call=True,
        )
        def sync_threshold_tab_to_slider(tab_value):
            """Update threshold slider when tab input changes"""
            if tab_value is not None:
                return tab_value
            return dash.no_update

    def _setup_trace_management_callbacks(self):
        """Setup callbacks for managing cluster modal traces (visibility and clear)"""

        # Mosaic Cutout visibility toggle (clientside)
        self.app.clientside_callback(
            """
            function(n_clicks, figure) {
                const noUpdate = window.dash_clientside.no_update;
                if (!figure || !figure.data) {
                    return [noUpdate, noUpdate, noUpdate];
                }
                const isCutout = function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    return name.indexOf('MER-Mosaic cutout') >= 0;
                };
                const cutouts = figure.data.filter(isCutout);
                if (cutouts.length === 0) {
                    return [noUpdate, noUpdate, true];
                }

                const allVisible = cutouts.every(function(trace) {
                    return trace.visible !== false && trace.visible !== 'legendonly';
                });
                const visible = !allVisible;
                const data = figure.data.map(function(trace) {
                    return isCutout(trace) ? Object.assign({}, trace, {visible: visible}) : trace;
                });

                const label = [
                    {namespace: 'dash_html_components', type: 'I', props: {className: 'fas fa-eye me-1'}},
                    visible ? 'Hide' : 'Show'
                ];
                return [Object.assign({}, figure, {data: data}), label, false];
            }
            """,
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-cutout-toggle-visibility", "children"),
                Output("tab-cutout-toggle-visibility", "disabled"),
            ],
            Input("tab-cutout-toggle-visibility", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        # Mosaic Cutout clear (clientside)
        self.app.clientside_callback(
            """
            function(n_clicks, figure) {
                if (!n_clicks) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }
                if (!figure || !figure.data) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }

                const filtered = (figure.data || []).filter(function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    const meta = (trace && trace.meta) || {};
                    if ((meta.kind === 'catalog' || meta.kind === 'catalog_match')) return true;  // galaxy catalogs stay, whatever their name
                    return name.indexOf('MER-Mosaic cutout') < 0;
                });

                const newFigure = Object.assign({}, figure, {data: filtered});
                return [newFigure, true, true];
            }
            """,
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-cutout-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-cutout-clear", "disabled"),
            ],
            Input("tab-cutout-clear", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        # Mosaic Cutout opacity and colour scale (clientside): restyle the cutouts
        # already on the map without a server round trip. Plotly.js lacks some of
        # the offered names (plasma, gray), so the scales are sent as explicit lists.
        cutout_scales = {name: pc.get_colorscale(name) for name in CUTOUT_COLORSCALES}
        self.app.clientside_callback(
            """
            function(opacity, colorscale, figure) {
                const noUpdate = window.dash_clientside.no_update;
                if (!figure || !figure.data) {
                    return noUpdate;
                }
                const scales = %s;
                const alpha = (opacity === null || opacity === undefined || opacity === '')
                    ? NaN : Number(opacity);
                let changed = false;
                const data = figure.data.map(function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    if (name.indexOf('MER-Mosaic cutout') < 0) {
                        return trace;
                    }
                    const restyled = Object.assign({}, trace);
                    if (!isNaN(alpha)) {
                        restyled.opacity = Math.min(1, Math.max(0, alpha));
                    }
                    if (colorscale) {
                        restyled.colorscale = scales[colorscale] || colorscale;
                    }
                    changed = true;
                    return restyled;
                });
                if (!changed) {
                    return noUpdate;
                }
                return Object.assign({}, figure, {data: data});
            }
            """
            % json.dumps(cutout_scales),
            Output("cluster-plot", "figure", allow_duplicate=True),
            Input("tab-cutout-opacity", "value"),
            Input("tab-cutout-colorscale", "value"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        # CATRED Box visibility toggle
        @self.app.callback(
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-catred-box-toggle-visibility", "children"),
                Output("tab-catred-box-toggle-visibility", "disabled"),
            ],
            [Input("tab-catred-box-toggle-visibility", "n_clicks")],
            [State("cluster-plot", "figure")],
            prevent_initial_call=True,
        )
        def toggle_catred_box_visibility(n_clicks, current_figure):
            """Toggle visibility of CATRED box traces"""
            if not current_figure or "data" not in current_figure:
                return dash.no_update, dash.no_update, dash.no_update

            # Find CATRED box traces
            catred_box_traces_exist = False
            all_boxes_visible = True

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if "CATRED" in trace_name and "Boxed" in trace_name:
                    catred_box_traces_exist = True
                    if trace.get("visible", True) == False or trace.get("visible") == "legendonly":
                        all_boxes_visible = False

            if not catred_box_traces_exist:
                return dash.no_update, dash.no_update, True

            # Toggle visibility
            new_visibility = False if all_boxes_visible else True

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if "CATRED" in trace_name and "Boxed" in trace_name:
                    trace["visible"] = new_visibility

            # Update button text
            button_text = [
                html.I(className="fas fa-eye me-1"),
                "Hide" if new_visibility else "Show",
            ]

            return current_figure, button_text, False

        # CATRED Box clear (clientside)
        self.app.clientside_callback(
            """
            function(n_clicks, figure) {
                if (!n_clicks) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }
                if (!figure || !figure.data) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }

                const filtered = (figure.data || []).filter(function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    const meta = (trace && trace.meta) || {};
                    if ((meta.kind === 'catalog' || meta.kind === 'catalog_match')) return true;  // galaxy catalogs stay, whatever their name
                    if (name.indexOf('CATRED') >= 0 && name.indexOf('Boxed') >= 0) return false;
                    if (name.indexOf('in CATRED region') >= 0) return false;
                    if (name.indexOf('near CATRED') >= 0 && name.indexOf('clusters') < 0) return false;
                    return true;
                });

                const newFigure = Object.assign({}, figure, {data: filtered});
                return [newFigure, true, true];
            }
            """,
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-catred-box-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-catred-box-clear", "disabled"),
            ],
            Input("tab-catred-box-clear", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        @self.app.callback(
            Output("tab-catred-box-clear", "title"),
            Input("tab-catred-box-clear", "n_clicks"),
            prevent_initial_call=True,
        )
        def clear_catred_box_server_state(n_clicks):
            """Clear cached CATRED state when the box overlay is removed."""
            if not n_clicks:
                return dash.no_update

            if self.catred_handler:
                self.catred_handler.clear_traces_cache()
                self.catred_handler.current_catred_data = None

            if self.trace_creator:
                self.trace_creator.clear_catred_data()

            logger.debug(f"CATRED box server state cleared (click #{n_clicks})")
            return dash.no_update

        # Mask Cutout visibility toggle
        @self.app.callback(
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-mask-cutout-toggle-visibility", "children"),
                Output("tab-mask-cutout-toggle-visibility", "disabled"),
            ],
            [Input("tab-mask-cutout-toggle-visibility", "n_clicks")],
            [State("cluster-plot", "figure")],
            prevent_initial_call=True,
        )
        def toggle_mask_cutout_visibility(n_clicks, current_figure):
            """Toggle visibility of mask cutout traces"""
            if not current_figure or "data" not in current_figure:
                return dash.no_update, dash.no_update, dash.no_update

            # Find mask cutout traces
            mask_cutout_traces_exist = False
            all_masks_visible = True

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if trace_name.startswith(CUTOUT_MASK_PREFIX):
                    mask_cutout_traces_exist = True
                    if trace.get("visible", True) == False or trace.get("visible") == "legendonly":
                        all_masks_visible = False

            if not mask_cutout_traces_exist:
                return dash.no_update, dash.no_update, True

            # Toggle visibility
            new_visibility = False if all_masks_visible else True

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if trace_name.startswith(CUTOUT_MASK_PREFIX):
                    trace["visible"] = new_visibility

            # Update button text
            button_text = [
                html.I(className="fas fa-eye me-1"),
                "Hide" if new_visibility else "Show",
            ]

            return current_figure, button_text, False

        # Mask Cutout clear (clientside)
        self.app.clientside_callback(
            """
            function(n_clicks, figure) {
                if (!n_clicks) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }
                if (!figure || !figure.data) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }

                const filtered = (figure.data || []).filter(function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    const meta = (trace && trace.meta) || {};
                    if ((meta.kind === 'catalog' || meta.kind === 'catalog_match')) return true;  // galaxy catalogs stay, whatever their name
                    return name.indexOf('Cutout ') !== 0;  // CUTOUT_MASK_PREFIX
                });

                const newFigure = Object.assign({}, figure, {data: filtered});
                return [newFigure, true, true];
            }
            """,
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-mask-cutout-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-mask-cutout-clear", "disabled"),
            ],
            Input("tab-mask-cutout-clear", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        # Members clear (clientside)
        self.app.clientside_callback(
            """
            function(n_clicks, figure) {
                if (!n_clicks) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }
                if (!figure || !figure.data) {
                    return [window.dash_clientside.no_update, window.dash_clientside.no_update, window.dash_clientside.no_update];
                }

                const filtered = (figure.data || []).filter(function(trace) {
                    const name = (trace && trace.name) ? trace.name : '';
                    const meta = (trace && trace.meta) || {};
                    if ((meta.kind === 'catalog' || meta.kind === 'catalog_match')) return true;  // galaxy catalogs stay, whatever their name
                    return name.indexOf('Members (ID') < 0;
                });

                const radiusColors = new Set(['#FF8C00', '#00BFFF']);
                const filteredShapes = ((figure.layout || {}).shapes || []).filter(function(s) {
                    return !(s.type === 'circle' && s.line && radiusColors.has(s.line.color));
                });
                const newLayout = Object.assign({}, figure.layout, {shapes: filteredShapes});
                const newFigure = Object.assign({}, figure, {data: filtered, layout: newLayout});
                return [newFigure, true, true];
            }
            """,
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-members-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-members-clear", "disabled", allow_duplicate=True),
            ],
            Input("tab-members-clear", "n_clicks"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

        @self.app.callback(
            Output("tab-members-clear", "title"),
            Input("tab-members-clear", "n_clicks"),
            prevent_initial_call=True,
        )
        def clear_members_server_state(n_clicks):
            if not n_clicks:
                return dash.no_update
            if self.catred_handler and self.catred_handler.current_catred_data:
                keys_to_remove = [k for k in self.catred_handler.current_catred_data if k.startswith("Members (ID")]
                for k in keys_to_remove:
                    del self.catred_handler.current_catred_data[k]
                logger.debug(f"Cleared {len(keys_to_remove)} Members entry(ies) from current_catred_data")
            return dash.no_update

        # Members visibility toggle
        @self.app.callback(
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-members-toggle-visibility", "children"),
                Output("tab-members-toggle-visibility", "disabled", allow_duplicate=True),
            ],
            [Input("tab-members-toggle-visibility", "n_clicks")],
            [State("cluster-plot", "figure")],
            prevent_initial_call=True,
        )
        def toggle_members_visibility(n_clicks, current_figure):
            if not current_figure or "data" not in current_figure:
                return dash.no_update, dash.no_update, dash.no_update

            members_exist = False
            all_visible = True

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if "Members (ID" in trace_name:
                    members_exist = True
                    if trace.get("visible", True) in (False, "legendonly"):
                        all_visible = False

            if not members_exist:
                return dash.no_update, dash.no_update, dash.no_update

            new_visible = not all_visible
            new_data = []
            for trace in current_figure["data"]:
                if "Members (ID" in trace.get("name", ""):
                    updated = dict(trace)
                    updated["visible"] = new_visible
                    new_data.append(updated)
                else:
                    new_data.append(trace)

            updated_figure = dict(current_figure)
            updated_figure["data"] = new_data
            button_label = [html.I(className="fas fa-eye-slash me-2"), "Show"] if all_visible else [html.I(className="fas fa-eye me-2"), "Hide"]
            return updated_figure, button_label, False

        # Enable buttons when traces are generated
        @self.app.callback(
            [
                Output("tab-cutout-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-cutout-clear", "disabled", allow_duplicate=True),
                Output("tab-catred-box-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-catred-box-clear", "disabled", allow_duplicate=True),
                Output("tab-mask-cutout-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-mask-cutout-clear", "disabled", allow_duplicate=True),
            ],
            [Input("cluster-plot", "figure")],
            prevent_initial_call=True,
        )
        def enable_trace_buttons(current_figure):
            """Enable/disable trace management buttons based on trace existence"""
            if not current_figure or "data" not in current_figure:
                return True, True, True, True, True, True

            has_cutouts = False
            has_catred_boxes = False
            has_mask_cutouts = False

            for trace in current_figure["data"]:
                trace_name = trace.get("name", "")
                if "MER-Mosaic cutout" in trace_name:
                    has_cutouts = True
                if "CATRED" in trace_name and "Boxed" in trace_name:
                    has_catred_boxes = True
                if trace_name.startswith(CUTOUT_MASK_PREFIX):
                    has_mask_cutouts = True

            return (
                not has_cutouts,
                not has_cutouts,  # cutout buttons
                not has_catred_boxes,
                not has_catred_boxes,  # CATRED box buttons
                not has_mask_cutouts,
                not has_mask_cutouts,  # mask cutout buttons
            )

    def _fetch_member_radec(self, member_object_ids, data, matched=None):
        """Look up RA/DEC, PHZ and PMEM columns for member galaxy OBJECT_IDs from nearby CATRED FITS tiles.

        Returns (ra, dec, phz_pdf, phz_mode_1, phz_median, phz_70_int, pmem_zp, pmem_rs).
        May be shorter than input if some IDs are not found in the searched tiles.
        """
        _empty: tuple[
            np.ndarray, np.ndarray, list, list, list, list, list, list, list
        ] = (
            np.array([]), np.array([]), [], [], [], [], [], [], []
        )

        if not self.selected_cluster:
            return _empty

        catred_info = data.get("catred_info")
        if catred_info is None or catred_info.empty or not self.catred_handler:
            return _empty

        ra_center = self.selected_cluster["ra"]
        dec_center = self.selected_cluster["dec"]
        half_deg = 0.5
        ra_min = ra_center - half_deg
        ra_max = ra_center + half_deg
        dec_min = dec_center - half_deg
        dec_max = dec_center + half_deg

        tile_ids = self.catred_handler._find_intersecting_tiles(data, ra_min, ra_max, dec_min, dec_max)
        if not tile_ids:
            return _empty

        # Build OBJECT_ID → (PMEM_ZP, PMEM_RS) lookup from members catalog row
        pmem_lookup = {}
        if matched is not None and len(matched) > 0:
            names = matched.dtype.names or []
            has_zp = "PMEM_ZP" in names
            has_rs = "PMEM_RS" in names
            for row in matched:
                oid = int(row["OBJECT_ID"])
                pmem_lookup[oid] = (
                    float(row["PMEM_ZP"]) if has_zp else float("nan"),
                    float(row["PMEM_RS"]) if has_rs else float("nan"),
                )

        found = self.catred_handler.lookup_by_object_id(member_object_ids, data, tile_ids)
        if len(found["object_id"]) == 0:
            return _empty
        nan_pair = (float("nan"), float("nan"))
        pmem = [pmem_lookup.get(int(oid), nan_pair) for oid in found["object_id"]]
        return (
            found["ra"],
            found["dec"],
            found["phz_pdf"],
            found["phz_mode_1"],
            found["phz_median"],
            found["phz_70_int"],
            [zp for zp, _ in pmem],
            [rs for _, rs in pmem],
            found["flux_h_unif"],
        )

    def _build_members_trace(self, ra, dec, cluster_id, color="#000000", size=10,
                             pmem_zp=None, pmem_rs=None, phz_median=None):
        """Build a Scattergl trace for member galaxies; ``phz_median`` (one per member)
        goes in ``meta`` for the Galaxy z histogram and in the hover."""
        n = len(ra)
        zp = pmem_zp if pmem_zp is not None and len(pmem_zp) == n else [float("nan")] * n
        rs = pmem_rs if pmem_rs is not None and len(pmem_rs) == n else [float("nan")] * n
        phz = list(phz_median) if phz_median is not None and len(phz_median) == n else None

        def _fmt(v):
            try:
                return "N/A" if v != v else f"{v:.3f}"  # v != v → isnan
            except Exception:
                return "N/A"

        customdata = [
            [_fmt(z), _fmt(r), _fmt(p)]
            for z, r, p in zip(zp, rs, phz if phz is not None else [float("nan")] * n)
        ]
        return go.Scattergl(
            x=ra.tolist(),
            y=dec.tolist(),
            mode="markers",
            marker=dict(symbol="diamond-wide-open", size=size, color=color, line=dict(width=1.5, color=color)),
            name=f"Members (ID {int(cluster_id)})",
            customdata=customdata,
            hovertemplate=(
                "RA: %{x:.4f}<br>"
                "Dec: %{y:.4f}<br>"
                "PMEM ZP: %{customdata[0]}<br>"
                "PMEM RS: %{customdata[1]}<br>"
                "PHZ_MEDIAN: %{customdata[2]}<br>"
                "<extra></extra>"
            ),
            meta=phz_meta(phz),
        )

    def _build_radius_shapes(self, existing_shapes):
        """Return updated shapes list: preserve non-radius shapes, add RADIUS_ZP/RS circles."""
        import math
        rec = (self.selected_cluster or {}).get("merged_record") if self.selected_cluster else None
        ra = (self.selected_cluster or {}).get("ra") if self.selected_cluster else None
        dec = (self.selected_cluster or {}).get("dec") if self.selected_cluster else None

        # Strip old radius circles (identified by their colors)
        radius_colors = {"#FF8C00", "#00BFFF"}
        base = [s for s in (existing_shapes or [])
                if not (s.get("type") == "circle" and s.get("line", {}).get("color") in radius_colors)]

        if rec is None or ra is None or dec is None:
            return base

        cos_dec = math.cos(math.radians(float(dec))) or 1.0
        for key, color, label in [("RADIUS_ZP", "#FF8C00", "Radius ZP"), ("RADIUS_RS", "#00BFFF", "Radius RS")]:
            v = rec.get(key)
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if fv != fv or fv <= 0:  # isnan or non-positive
                continue
            r_deg = fv / 60.0
            base.append(dict(
                type="circle", xref="x", yref="y",
                x0=ra - r_deg / cos_dec, x1=ra + r_deg / cos_dec,
                y0=dec - r_deg, y1=dec + r_deg,
                line=dict(color=color, width=1.5, dash="dash"),
                fillcolor="rgba(0,0,0,0)",
                layer="above",
                # Legend entry (Plotly >= 5.15 shapes); a click on it hides the circle
                name=f"{label} ({fv:.2f}′)",
                showlegend=True,
            ))
        return base

    def _setup_cluster_members_callback(self):
        """Setup callbacks for Cluster Members buttons in modal and tab."""

        MEMBER_Z_COL = "phz_median"  # cache key for per-member redshift; change here to switch column

        def _query_members(algorithm):
            """Return (matched_array, data_dict, error_msg_or_None)."""
            if not self.selected_cluster:
                return None, None, "No cluster selected."
            cluster_id = self.selected_cluster.get("merged_cluster_id")
            if cluster_id is None:
                return None, None, "Cluster ID not resolved for selected point."
            try:
                data = self.data_loader.load_data(select_algorithm=algorithm)
            except Exception as exc:
                return None, None, f"Failed to load data: {exc}"
            members = self.data_loader.get_gluematchcat_members(data)
            if members is None:
                return None, None, "Members catalog not available. Set gluematchcat_members in config.ini."
            if "ID_UNIQUE_CLUSTER" not in members.dtype.names:
                return None, None, "Members catalog missing ID_UNIQUE_CLUSTER column."
            try:
                matched = self.data_loader.members_for_cluster(members, int(cluster_id))
            except (TypeError, ValueError) as exc:
                return None, None, f"Invalid cluster ID: {exc}"
            return matched, data, None

        def _members_alert(n_table, n_plotted, cluster_id):
            logger.info(f"Members of cluster {int(cluster_id)}: {n_table} in catalog, {n_plotted} plotted")
            content = [
                html.Div([
                    html.Span("In catalog: ", className="fw-bold"),
                    html.Span(f"{n_table} {'galaxy' if n_table == 1 else 'galaxies'}"),
                ]),
                html.Div([
                    html.Span("Plotted: ", className="fw-bold"),
                    html.Span(f"{n_plotted}"),
                    html.Span(
                        " (some members outside queried CATRED tiles / filtered)" if n_plotted < n_table else "",
                        className="text-muted small ms-1",
                    ),
                ]),
            ]
            return dbc.Alert(
                [html.Strong(f"Cluster ID {int(cluster_id)} — "), *content],
                color="success" if n_table > 0 else "info",
                className="py-2",
            )

        @self.app.callback(
            [
                Output("tab-cluster-members-output", "children"),
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-members-toggle-visibility", "disabled", allow_duplicate=True),
                Output("tab-members-clear", "disabled", allow_duplicate=True),
                Output("tab-members-apply-filter", "disabled", allow_duplicate=True),
            ],
            [Input("tab-view-cluster-members", "n_clicks")],
            [
                State("algorithm-dropdown", "value"),
                State("cluster-plot", "figure"),
                State("tab-members-marker-color-picker", "value"),
                State("tab-members-marker-size", "value"),
                State("tab-members-filter-mode", "value"),
                State("tab-members-pmem-slider", "value"),
                State("tab-members-mag-filter-switch", "value"),
                State("tab-members-radius-filter-mode", "value"),
            ],
            prevent_initial_call=True,
        )
        def show_tab_cluster_members(n_clicks, algorithm, current_figure, marker_color, marker_size,
                                     filter_mode, pmem_threshold, mag_filter_on, radius_filter_mode):
            if not n_clicks:
                return dash.no_update, dash.no_update, dash.no_update, dash.no_update, dash.no_update
            matched, data, err = _query_members(algorithm)
            if err:
                logger.warning(f"Cluster members: {err}")
                return dbc.Alert(err, color="warning"), dash.no_update, dash.no_update, dash.no_update, dash.no_update

            if self.selected_cluster is None or matched is None or data is None:
                return dbc.Alert("No cluster selected.", color="warning"), dash.no_update, dash.no_update, dash.no_update, dash.no_update

            cluster_id = self.selected_cluster.get("merged_cluster_id")
            if cluster_id is None:
                return dbc.Alert("Cluster ID not resolved for selected point.", color="warning"), dash.no_update, dash.no_update, dash.no_update, dash.no_update

            matched_arr = cast(np.ndarray, matched)
            n_table = len(matched_arr)
            if n_table == 0 or "OBJECT_ID" not in (matched_arr.dtype.names or ()): 
                return _members_alert(n_table, 0, cluster_id), dash.no_update, dash.no_update, dash.no_update, dash.no_update
            ra, dec, phz_pdf, phz_mode1, z_member, phz_70int, pmem_zp, pmem_rs, flux_h_unif = self._fetch_member_radec(matched_arr["OBJECT_ID"], data, matched=matched_arr)
            trace_name = f"Members (ID {int(cluster_id)})"
            if self.catred_handler:
                if self.catred_handler.current_catred_data is None:
                    self.catred_handler.current_catred_data = {}
                self.catred_handler.current_catred_data[trace_name] = {
                    "ra": ra.tolist(), "dec": dec.tolist(),
                    "phz_pdf": phz_pdf, "phz_mode_1": phz_mode1,
                    MEMBER_Z_COL: list(z_member), "phz_70_int": phz_70int,
                    "pmem_zp": list(pmem_zp),
                    "pmem_rs": list(pmem_rs),
                    "flux_h_unif": list(flux_h_unif),
                }
            # Apply PMEM filter
            if filter_mode in ("zp", "rs") and pmem_threshold is not None:
                pmem_vals = pmem_zp if filter_mode == "zp" else pmem_rs
                keep = np.array([
                    i for i, v in enumerate(pmem_vals)
                    if not (v != v) and v > pmem_threshold
                ], dtype=int)
                if len(keep) > 0:
                    ra = ra[keep]
                    dec = dec[keep]
                    pmem_zp = [pmem_zp[i] for i in keep]
                    pmem_rs = [pmem_rs[i] for i in keep]
                    flux_h_unif = [flux_h_unif[i] for i in keep]
                    z_member = [z_member[i] for i in keep]
                    phz_pdf = [phz_pdf[i] for i in keep]
                    phz_mode1 = [phz_mode1[i] for i in keep]
                    phz_70int = [phz_70int[i] for i in keep]
                else:
                    ra = np.array([])
            # Apply magnitude filter (per-member redshift)
            if len(ra) > 0 and mag_filter_on and self.richcl_maglim_handler and self.richcl_maglim_handler.available:
                flux_arr = np.array(flux_h_unif)
                mags = Magnitude.flux_to_magnitude(flux_arr.copy(), "H", "muJy")
                mag_keep = np.array([
                    i for i, (m, z) in enumerate(zip(mags, z_member))
                    if not (m != m) and not (z != z)
                    and m <= self.richcl_maglim_handler.get_maglim(float(z))
                ], dtype=int)
                if len(mag_keep) > 0:
                    ra = ra[mag_keep]
                    dec = dec[mag_keep]
                    pmem_zp = [pmem_zp[i] for i in mag_keep]
                    pmem_rs = [pmem_rs[i] for i in mag_keep]
                    flux_h_unif = [flux_h_unif[i] for i in mag_keep]
                    z_member = [z_member[i] for i in mag_keep]
                    phz_pdf = [phz_pdf[i] for i in mag_keep]
                    phz_mode1 = [phz_mode1[i] for i in mag_keep]
                    phz_70int = [phz_70int[i] for i in mag_keep]
                else:
                    ra = np.array([])
            # Apply radius filter
            if len(ra) > 0 and radius_filter_mode in ("zp", "rs") and self.selected_cluster:
                import math
                r_key = "RADIUS_ZP" if radius_filter_mode == "zp" else "RADIUS_RS"
                rec = self.selected_cluster.get("merged_record") or {}
                r_arcmin = rec.get(r_key)
                cl_ra = self.selected_cluster.get("ra")
                cl_dec = self.selected_cluster.get("dec")
                if r_arcmin is not None and cl_ra is not None and cl_dec is not None:
                    try:
                        r_deg = float(r_arcmin) / 60.0
                    except (TypeError, ValueError):
                        r_deg = None
                    if r_deg and r_deg == r_deg and r_deg > 0:
                        cos_dec = math.cos(math.radians(float(cl_dec))) or 1.0
                        dra = (ra - float(cl_ra)) * cos_dec
                        ddec = dec - float(cl_dec)
                        dist = np.sqrt(dra**2 + ddec**2)
                        r_keep = np.where(dist <= r_deg)[0]
                        if len(r_keep) > 0:
                            ra = ra[r_keep]
                            dec = dec[r_keep]
                            pmem_zp = [pmem_zp[i] for i in r_keep]
                            pmem_rs = [pmem_rs[i] for i in r_keep]
                            flux_h_unif = [flux_h_unif[i] for i in r_keep]
                            z_member = [z_member[i] for i in r_keep]
                            phz_pdf = [phz_pdf[i] for i in r_keep]
                            phz_mode1 = [phz_mode1[i] for i in r_keep]
                            phz_70int = [phz_70int[i] for i in r_keep]
                        else:
                            ra = np.array([])
            n_plotted = len(ra)
            alert = _members_alert(n_table, n_plotted, cluster_id)
            if n_plotted == 0:
                return alert, dash.no_update, dash.no_update, dash.no_update, dash.no_update
            color = marker_color or "#000000"
            size = int(marker_size) if marker_size is not None else 10
            fig = go.Figure(current_figure)
            # Replace, don't stack: drop any members trace already plotted for this cluster
            fig.data = tuple(t for t in fig.data if not (getattr(t, "name", "") or "").startswith(trace_name))
            fig.add_trace(self._build_members_trace(
                ra, dec, cluster_id, color=color, size=size, pmem_zp=pmem_zp, pmem_rs=pmem_rs,
                phz_median=z_member,
            ))
            existing_shapes = (current_figure or {}).get("layout", {}).get("shapes") or []
            fig.update_layout(shapes=self._build_radius_shapes(existing_shapes))
            return alert, fig.to_dict(), False, False, False

        self.app.clientside_callback(
            """
            function(mode) {
                return mode !== 'none';
            }
            """,
            Output("tab-members-pmem-slider-collapse", "is_open"),
            Input("tab-members-filter-mode", "value"),
        )

        @self.app.callback(
            [
                Output("cluster-plot", "figure", allow_duplicate=True),
                Output("tab-cluster-members-output", "children", allow_duplicate=True),
            ],
            Input("tab-members-apply-filter", "n_clicks"),
            [
                State("cluster-plot", "figure"),
                State("tab-members-filter-mode", "value"),
                State("tab-members-pmem-slider", "value"),
                State("tab-members-mag-filter-switch", "value"),
                State("tab-members-radius-filter-mode", "value"),
                State("tab-members-marker-color-picker", "value"),
                State("tab-members-marker-size", "value"),
            ],
            prevent_initial_call=True,
        )
        def apply_members_filter(n_clicks, current_figure, filter_mode, pmem_threshold, mag_filter_on,
                                 radius_filter_mode, marker_color, marker_size):
            if not n_clicks or not self.selected_cluster:
                return dash.no_update, dash.no_update
            cluster_id = self.selected_cluster.get("merged_cluster_id")
            if cluster_id is None:
                return dash.no_update, dash.no_update
            trace_name = f"Members (ID {int(cluster_id)})"
            cache = (self.catred_handler.current_catred_data or {}) if self.catred_handler else {}
            entry = cache.get(trace_name)
            if not entry:
                return dash.no_update, dash.no_update
            ra = np.array(entry["ra"])
            dec = np.array(entry["dec"])
            pmem_zp = list(entry.get("pmem_zp", [float("nan")] * len(ra)))
            pmem_rs = list(entry.get("pmem_rs", [float("nan")] * len(ra)))
            flux_h_unif = list(entry.get("flux_h_unif", [float("nan")] * len(ra)))
            z_member = list(entry.get(MEMBER_Z_COL, [float("nan")] * len(ra)))
            if filter_mode in ("zp", "rs") and pmem_threshold is not None:
                pmem_vals = pmem_zp if filter_mode == "zp" else pmem_rs
                keep = np.array([
                    i for i, v in enumerate(pmem_vals)
                    if not (v != v) and v > pmem_threshold
                ], dtype=int)
                if len(keep) > 0:
                    ra = ra[keep]
                    dec = dec[keep]
                    pmem_zp = [pmem_zp[i] for i in keep]
                    pmem_rs = [pmem_rs[i] for i in keep]
                    flux_h_unif = [flux_h_unif[i] for i in keep]
                    z_member = [z_member[i] for i in keep]
                else:
                    ra = np.array([])
            if len(ra) > 0 and mag_filter_on and self.richcl_maglim_handler and self.richcl_maglim_handler.available:
                flux_arr = np.array(flux_h_unif)
                mags = Magnitude.flux_to_magnitude(flux_arr.copy(), "H", "muJy")
                mag_keep = np.array([
                    i for i, (m, z) in enumerate(zip(mags, z_member))
                    if not (m != m) and not (z != z)
                    and m <= self.richcl_maglim_handler.get_maglim(float(z))
                ], dtype=int)
                if len(mag_keep) > 0:
                    ra = ra[mag_keep]
                    dec = dec[mag_keep]
                    pmem_zp = [pmem_zp[i] for i in mag_keep]
                    pmem_rs = [pmem_rs[i] for i in mag_keep]
                    flux_h_unif = [flux_h_unif[i] for i in mag_keep]
                    z_member = [z_member[i] for i in mag_keep]
                else:
                    ra = np.array([])
            # Apply radius filter
            if len(ra) > 0 and radius_filter_mode in ("zp", "rs") and self.selected_cluster:
                import math
                r_key = "RADIUS_ZP" if radius_filter_mode == "zp" else "RADIUS_RS"
                rec = self.selected_cluster.get("merged_record") or {}
                r_arcmin = rec.get(r_key)
                cl_ra = self.selected_cluster.get("ra")
                cl_dec = self.selected_cluster.get("dec")
                if r_arcmin is not None and cl_ra is not None and cl_dec is not None:
                    try:
                        r_deg = float(r_arcmin) / 60.0
                    except (TypeError, ValueError):
                        r_deg = None
                    if r_deg and r_deg == r_deg and r_deg > 0:
                        cos_dec = math.cos(math.radians(float(cl_dec))) or 1.0
                        dra = (ra - float(cl_ra)) * cos_dec
                        ddec = dec - float(cl_dec)
                        dist = np.sqrt(dra**2 + ddec**2)
                        r_keep = np.where(dist <= r_deg)[0]
                        if len(r_keep) > 0:
                            ra = ra[r_keep]
                            dec = dec[r_keep]
                            pmem_zp = [pmem_zp[i] for i in r_keep]
                            pmem_rs = [pmem_rs[i] for i in r_keep]
                            z_member = [z_member[i] for i in r_keep]
                        else:
                            ra = np.array([])
            fig = go.Figure(current_figure)
            old_traces = [t for t in fig.data if (getattr(t, "name", "") or "").startswith(trace_name)]
            # Keep the plotted trace's colour/size; fall back to the pickers if it's gone
            # (e.g. the previous filter left no members).
            old_marker = old_traces[0].marker if old_traces else None
            color = (old_marker.color if old_marker is not None else None) or marker_color or "#000000"
            size = (old_marker.size if old_marker is not None else None) or marker_size or 10
            fig.data = tuple(t for t in fig.data if all(t is not o for o in old_traces))
            if len(ra) > 0:
                fig.add_trace(self._build_members_trace(
                    ra, dec, cluster_id, color=color, size=int(size), pmem_zp=pmem_zp, pmem_rs=pmem_rs,
                    phz_median=z_member,
                ))
            n_total = len(entry["ra"])
            alert = _members_alert(n_total, len(ra), cluster_id)
            return fig.to_dict(), alert

